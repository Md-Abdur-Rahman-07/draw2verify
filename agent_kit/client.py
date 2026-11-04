"""Meta model API adapter (Milestone 3, step 1).

CONFIRMED contract (owner playground export + working prototype):
POST {META_API_BASE_URL}/responses with Bearer auth, body {"model", "input",
"stream": false, "max_output_tokens", "reasoning": {"effort"}}; user content
parts input_text/input_image (base64 data URL); text output in output items of
type "message" -> content parts of type "output_text" -> "text".

CONFIRMED by a live probe on 2026-10-31 with muse-spark-1.3: the function
tool request shape, function_call output items, usage fields (input_tokens,
output_tokens, total_tokens), the top-level "instructions" field, and a
request ID being returned.

CONFIRMED by a live continuation probe on 2026-10-31 with muse-spark-1.3:
sending the turn-1 messages + output_items + a function_call_output whose
"output" is a JSON string returns a normal reply (function_call_output_item).
Still UNCONFIRMED: response status/incomplete_details handling beyond the
"completed" value seen so far (parse_completed_response).

Model IDs always come from settings.model(role). Never log the API key, the
Authorization header, or base64 image data; error text never includes the
request body. Every call prints one console line (model, role, tokens,
duration, request id); failures print the error type only.
"""
import base64
import json
import random
import time
from dataclasses import dataclass
from pathlib import Path

import requests

from agent_kit import settings
from agent_kit.errors import (
    ModelResponseError,
    ModelServiceError,
)

REASONING_EFFORTS = ('low', 'medium', 'high')
RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})
IMAGE_SUFFIXES = {
    '.png': 'image/png',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.webp': 'image/webp',
}
MAX_IMAGE_BYTES = 10 * 1024 * 1024
_BACKOFF_BASE_S = 1.0
_BACKOFF_CAP_S = 30.0
_RETRY_AFTER_CAP_S = 60.0
# UNCONFIRMED: request-ID header name; tried in order, may all be absent.
_REQUEST_ID_HEADERS = ('x-request-id', 'x-requestid', 'request-id')
_SENSITIVE_KEYS = frozenset({'authorization', 'api_key', 'model_api_key', 'x-api-key'})

_SESSION = None


@dataclass
class ToolCall:
    call_id: str
    name: str
    arguments: dict


@dataclass
class ModelResponse:
    text: str
    tool_calls: list
    output_items: list
    usage: dict
    request_id: (str | None)
    model: str
    status: (str | None)
    duration_s: float
    role: str
    http_status: (int | None)
    attempts: int
    raw: dict

    def log_record(self):
        """Sanitized record: safe to log, no key/headers/base64."""
        return {
            'role': self.role,
            'model': self.model,
            'http_status': self.http_status,
            'request_id': self.request_id,
            'usage': dict(self.usage or {}),
            'attempts': self.attempts,
            'duration_s': self.duration_s,
        }


def image_part(path):
    """Build an input_image content part for a png/jpg/jpeg/webp file (<=10 MB)."""
    image = Path(path)
    if not image.is_file():
        raise FileNotFoundError(f'Image not found: {image}')
    mime = IMAGE_SUFFIXES.get(image.suffix.lower())
    if not mime:
        raise ValueError('Use a PNG, JPG, JPEG, or WebP image.')
    if image.stat().st_size > MAX_IMAGE_BYTES:
        raise ValueError('Use an image smaller than 10 MB.')
    encoded = base64.b64encode(image.read_bytes()).decode('ascii')
    return {'type': 'input_image', 'image_url': f'data:{mime};base64,{encoded}'}


def build_responses_body(*, model, instructions, messages, tool_definitions=None,
                         reasoning_effort='medium', max_output_tokens=None,
                         extra_body=None):
    """Build the POST /responses JSON body (CONFIRMED shape).

    extra_body merges extra top-level fields (e.g. parallel_tool_calls).
    """
    body = {
        'model': model,
        'input': messages,
        'stream': False,
        'reasoning': {'effort': reasoning_effort},
    }
    if instructions:
        body['instructions'] = instructions
    if max_output_tokens is not None:
        body['max_output_tokens'] = max_output_tokens
    if tool_definitions:
        body['tools'] = build_function_tools(tool_definitions)
    if extra_body:
        body.update(extra_body)
    return body


def build_function_tools(tool_definitions):
    """Build the request "tools" list. Confirmed by live probe 2026-10-31."""
    tools = []
    for definition in tool_definitions:
        name = definition.get('name') if isinstance(definition, dict) else None
        if not name or not isinstance(name, str):
            raise ValueError('Each tool definition needs a text name')
        tools.append({
            'type': 'function',
            'name': name,
            'description': definition.get('description', ''),
            'parameters': definition.get(
                'parameters', {'type': 'object', 'properties': {}}),
        })
    return tools


def function_call_output_item(call_id, output):
    """Build a continuation input item for a finished tool call.

    CONFIRMED by the live continuation probe (2026-10-31, muse-spark-1.3);
    pass "output" as a JSON string.
    """
    return {'type': 'function_call_output', 'call_id': call_id, 'output': output}


def extract_text(output_items):
    """Join output_text parts of message items (CONFIRMED shape)."""
    return '\n'.join(
        part['text']
        for item in output_items
        if isinstance(item, dict) and item.get('type') == 'message'
        for part in item.get('content', [])
        if isinstance(part, dict) and part.get('type') == 'output_text' and part.get('text')
    )


def extract_tool_calls(output_items):
    """Parse function_call items. Confirmed by live probe 2026-10-31."""
    calls = []
    for item in output_items:
        if not isinstance(item, dict) or item.get('type') != 'function_call':
            continue
        call_id = item.get('call_id')
        name = item.get('name')
        if not call_id or not name or not isinstance(call_id, str) or not isinstance(name, str):
            raise ModelResponseError('Model response has a malformed function call')
        arguments = item.get('arguments')
        if isinstance(arguments, dict):
            parsed = arguments
        elif isinstance(arguments, str):
            try:
                parsed = json.loads(arguments)
            except ValueError:
                raise ModelResponseError(
                    f"Tool call '{name}' arguments are not valid JSON")
            if not isinstance(parsed, dict):
                raise ModelResponseError(
                    f"Tool call '{name}' arguments are not a JSON object")
        else:
            raise ModelResponseError(
                f"Tool call '{name}' arguments are not valid JSON")
        calls.append(ToolCall(call_id=call_id, name=name, arguments=parsed))
    return calls


def extract_usage(data):
    """Return the usage mapping. Field names confirmed by live probe 2026-10-31."""
    usage = data.get('usage')
    return dict(usage) if isinstance(usage, dict) else {}


def response_request_id(http_response):
    """Best-effort request ID from headers. Return of an ID confirmed 2026-10-31."""
    headers = getattr(http_response, 'headers', None) or {}
    try:
        get = headers.get
    except AttributeError:
        return None
    for name in _REQUEST_ID_HEADERS:
        value = get(name)
        if value:
            return str(value)
    return None


def parse_retry_after(value):
    """Parse a Retry-After header value to seconds, or None when unusable."""
    if value is None:
        return None
    try:
        seconds = float(str(value).strip())
    except ValueError:
        return None
    if seconds != seconds or seconds == float('inf') or seconds < 0:
        return None
    return min(seconds, _RETRY_AFTER_CAP_S)


def backoff_delay(attempt):
    """Exponential backoff with jitter for retry attempt counting from 1."""
    return min(_BACKOFF_BASE_S * (2 ** (attempt - 1)) + random.uniform(0, 1.0),
               _BACKOFF_CAP_S)


def sanitize_json(obj):
    """Redact credential keys and base64 data URLs from a JSON structure."""
    if isinstance(obj, dict):
        return {key: ('***redacted***' if str(key).lower() in _SENSITIVE_KEYS
                      else sanitize_json(value))
                for key, value in obj.items()}
    if isinstance(obj, list):
        return [sanitize_json(value) for value in obj]
    if isinstance(obj, str) and obj.startswith('data:') and ';base64,' in obj:
        return obj.split(';base64,', 1)[0] + ';base64,***redacted***'
    return obj


def _wait(seconds):
    time.sleep(seconds)


def _get_session():
    global _SESSION
    if _SESSION is None:
        _SESSION = requests.Session()
    return _SESSION


def _reset_session():
    global _SESSION
    _SESSION = None


def _auth_headers(api_key):
    return {'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json'}


def _retry_delay(http_response, attempt):
    headers = getattr(http_response, 'headers', None) or {}
    try:
        retry_after = parse_retry_after(headers.get('Retry-After'))
    except AttributeError:
        retry_after = None
    if retry_after is not None:
        return retry_after
    return backoff_delay(attempt)


def _call_record(*, role, model, http_status, request_id, usage, attempts, started):
    return {
        'role': role,
        'model': model,
        'http_status': http_status,
        'request_id': request_id,
        'usage': dict(usage or {}),
        'attempts': attempts,
        'duration_s': time.monotonic() - started,
    }


def _display_name(model_id):
    """Friendly name mirroring the UI friendlyModel (prefix match)."""
    text = model_id if isinstance(model_id, str) else ''
    if text.startswith('muse-spark'):
        return 'Muse Spark'
    if text.startswith('muse-wonder'):
        return 'Muse Wonder'
    if text.startswith('muse-voice'):
        return 'Muse Voice'
    return text or 'Meta model'


def _total_tokens(usage):
    """Total tokens when known: total_tokens, else input+output."""
    if not isinstance(usage, dict):
        return None
    total = usage.get('total_tokens')
    if isinstance(total, bool):
        return None
    if isinstance(total, (int, float)):
        return int(total)
    inputs = usage.get('input_tokens')
    outputs = usage.get('output_tokens')
    if (isinstance(inputs, (int, float))
            and isinstance(outputs, (int, float))
            and not isinstance(inputs, bool)
            and not isinstance(outputs, bool)):
        return int(inputs + outputs)
    return None


def _emit_success(*, role, model_id, usage, duration_s, request_id):
    """One console line per model call (safe fields only)."""
    parts = ['[Meta API]', '%s (%s)' % (_display_name(model_id), model_id),
             '·', str(role)]
    total = _total_tokens(usage)
    if total is not None:
        parts += ['·', '%s tokens' % f'{total:,}']
    parts += ['·', '%.1f s' % duration_s]
    if request_id:
        parts += ['·', 'request %s' % request_id]
    print(' '.join(parts), flush=True)


def _emit_failure(record, error_type):
    """One console line per failed model call (type only, no body)."""
    print('[Meta API] %s · %s · failed: %s'
          % (_display_name(record.get('model')), record.get('role'),
             error_type),
          flush=True)


def _fail_service(message, *, status_code, retryable, record):
    _emit_failure(record, 'ModelServiceError')
    error = ModelServiceError(message, status_code=status_code, retryable=retryable)
    error.record = record
    raise error


def _fail_response(message, *, record):
    _emit_failure(record, 'ModelResponseError')
    error = ModelResponseError(message)
    error.record = record
    raise error


def parse_completed_response(data):
    """Validate a 2xx response body; return (status, output_items).

    The "status"/"incomplete_details" handling is an UNCONFIRMED candidate.
    """
    if not isinstance(data, dict):
        raise ModelResponseError('Model API returned an unexpected response shape')
    status = data.get('status')
    if status == 'incomplete':
        details = data.get('incomplete_details')
        reason = details.get('reason') if isinstance(details, dict) else None
        raise ModelResponseError(
            f'Model response incomplete: {reason or "unknown reason"}')
    if status == 'failed':
        raise ModelResponseError('Model response failed')
    output = data.get('output')
    if not isinstance(output, list) or not output:
        raise ModelResponseError('Model response is missing output')
    return status, output


def respond(*, role, instructions, messages, tool_definitions=None,
            reasoning_effort='medium', max_output_tokens=None, extra_body=None):
    """Send one Responses request; return a ModelResponse.

    Raises ConfigError (local setup), ModelServiceError (transport/HTTP), or
    ModelResponseError (unusable body). Retries connection errors, timeouts,
    and 429/500/502/503/504 up to MAX_API_RETRIES; never retries 4xx.
    extra_body merges extra top-level request fields when given.
    """
    started = time.monotonic()
    if extra_body is not None and not isinstance(extra_body, dict):
        raise ValueError('extra_body must be an object')
    if reasoning_effort not in REASONING_EFFORTS:
        raise ValueError('reasoning_effort must be low, medium, or high')
    if max_output_tokens is not None and (
            isinstance(max_output_tokens, bool)
            or not isinstance(max_output_tokens, int)
            or max_output_tokens < 1):
        raise ValueError('max_output_tokens must be a positive integer')
    if instructions is not None and not isinstance(instructions, str):
        raise ValueError('instructions must be text')
    if not isinstance(messages, list) or not messages:
        raise ValueError('messages must be a non-empty list')
    model_id = settings.model(role)
    key = settings.api_key()
    url = settings.base_url() + '/responses'
    timeout = (settings.connect_timeout(), settings.read_timeout())
    max_retries = settings.max_retries()
    body = build_responses_body(
        model=model_id, instructions=instructions, messages=messages,
        tool_definitions=tool_definitions, reasoning_effort=reasoning_effort,
        max_output_tokens=max_output_tokens, extra_body=extra_body)
    headers = _auth_headers(key)
    session = _get_session()

    attempts = 0
    http_status = None
    while True:
        attempts += 1
        try:
            http = session.post(url, headers=headers, json=body, timeout=timeout)
        except (requests.ConnectionError, requests.Timeout) as exc:
            record = _call_record(role=role, model=model_id, http_status=None,
                                  request_id=None, usage={}, attempts=attempts,
                                  started=started)
            if attempts > max_retries:
                _fail_service(
                    f'Model API unreachable after {attempts} attempt(s): '
                    f'{type(exc).__name__}',
                    status_code=None, retryable=True, record=record)
            _wait(backoff_delay(attempts))
            continue
        http_status = http.status_code
        if http_status in RETRYABLE_STATUSES:
            record = _call_record(role=role, model=model_id, http_status=http_status,
                                  request_id=response_request_id(http), usage={},
                                  attempts=attempts, started=started)
            if attempts > max_retries:
                _fail_service(
                    f'Model API returned HTTP {http_status} after {attempts} attempt(s)',
                    status_code=http_status, retryable=True, record=record)
            _wait(_retry_delay(http, attempts))
            continue
        if not 200 <= http_status < 300:
            record = _call_record(role=role, model=model_id, http_status=http_status,
                                  request_id=response_request_id(http), usage={},
                                  attempts=attempts, started=started)
            _fail_service(f'Model API returned HTTP {http_status}',
                          status_code=http_status, retryable=False, record=record)
        try:
            data = http.json()
        except ValueError:
            record = _call_record(role=role, model=model_id, http_status=http_status,
                                  request_id=response_request_id(http), usage={},
                                  attempts=attempts, started=started)
            _fail_response('Model API returned malformed JSON', record=record)
        record_usage = extract_usage(data) if isinstance(data, dict) else {}
        record = _call_record(role=role, model=model_id, http_status=http_status,
                              request_id=response_request_id(http), usage=record_usage,
                              attempts=attempts, started=started)
        try:
            status, output = parse_completed_response(data)
            text = extract_text(output)
            tool_calls = extract_tool_calls(output)
        except ModelResponseError as exc:
            exc.record = record
            _emit_failure(record, 'ModelResponseError')
            raise
        duration_s = time.monotonic() - started
        _emit_success(role=role, model_id=model_id, usage=record_usage,
                      duration_s=duration_s, request_id=record['request_id'])
        return ModelResponse(
            text=text, tool_calls=tool_calls, output_items=output,
            usage=record_usage, request_id=record['request_id'], model=model_id,
            status=status, duration_s=duration_s, role=role,
            http_status=http_status, attempts=attempts, raw=data)


TRANSCRIBE_PATH = '/asr/transcribe'
TRANSCRIBE_AUDIO_FILENAME = 'recording.wav'
TRANSCRIBE_REQUEST = {'audioEncoding': 'WAV', 'mode': 'PUSH_TO_TALK'}


def parse_transcript(data):
    """Extract transcript text from a reply (CONFIRMED live 2026-11-01).

    Tries a top-level "transcript"/"text" string, then a segments list of
    objects with "transcript"/"text". Never returns an empty string.
    """
    if not isinstance(data, dict):
        raise ModelResponseError('Transcription reply is not a JSON object')
    for key in ('transcript', 'text'):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    segments = data.get('segments')
    if isinstance(segments, list):
        parts = []
        for segment in segments:
            if not isinstance(segment, dict):
                continue
            for key in ('transcript', 'text'):
                value = segment.get(key)
                if isinstance(value, str) and value.strip():
                    parts.append(value.strip())
                    break
        if parts:
            return ' '.join(parts)
    keys = ', '.join(sorted(str(key) for key in data))
    raise ModelResponseError(
        f'unrecognised transcription reply; top-level keys: {keys}')


def _save_transcribe_reply(data):
    """Save a sanitized copy of the raw reply for owner confirmation.

    Best effort only; never fails the transcription call. Only the JSON
    body is stored (redacted): no headers, key or audio.
    """
    try:
        path = settings.ROOT / 'runtime' / 'last_transcribe_response.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(sanitize_json(data), indent=2,
                                   sort_keys=True, default=str) + '\n',
                        encoding='utf-8')
    except OSError:
        pass


class Transcript(str):
    """Transcribed text carrying the reply's token usage ({} when absent).

    A plain str for every existing caller; the upload route reads .usage
    for the transcription record.
    """

    def __new__(cls, text, usage):
        self = super().__new__(cls, text)
        self.usage = usage if isinstance(usage, dict) else {}
        return self


def transcribe(*, wav_bytes):
    """Transcribe WAV audio with Muse Transcribe; return the text.

    POST {base}/asr/transcribe (CONFIRMED request shape) with multipart
    "request" JSON + "audio" WAV parts. Same timeouts, bounded retries
    and safe records as respond(). The reply shape is CONFIRMED live
    (fixture tests/fixtures/live_transcribe_response.json). Raises ConfigError,
    ModelServiceError or ModelResponseError on failure.
    """
    if not isinstance(wav_bytes, (bytes, bytearray)) or not wav_bytes:
        raise ValueError('wav_bytes must be non-empty bytes')
    started = time.monotonic()
    model_id = settings.model('transcribe')
    key = settings.api_key()
    url = settings.base_url() + TRANSCRIBE_PATH
    timeout = (settings.connect_timeout(), settings.read_timeout())
    max_retries = settings.max_retries()
    payload = json.dumps(dict(TRANSCRIBE_REQUEST, model=model_id),
                         sort_keys=True)
    headers = {'Authorization': f'Bearer {key}', 'Accept': 'application/json'}
    session = _get_session()

    attempts = 0
    http_status = None
    while True:
        attempts += 1
        files = [('request', (None, payload, 'application/json')),
                 ('audio', (TRANSCRIBE_AUDIO_FILENAME, bytes(wav_bytes),
                             'audio/wav'))]
        try:
            http = session.post(url, headers=headers, files=files,
                                timeout=timeout)
        except (requests.ConnectionError, requests.Timeout) as exc:
            record = _call_record(role='transcribe', model=model_id,
                                  http_status=None, request_id=None, usage={},
                                  attempts=attempts, started=started)
            if attempts > max_retries:
                _fail_service(
                    f'Transcription API unreachable after {attempts} '
                    f'attempt(s): {type(exc).__name__}',
                    status_code=None, retryable=True, record=record)
            _wait(backoff_delay(attempts))
            continue
        http_status = http.status_code
        if http_status in RETRYABLE_STATUSES:
            record = _call_record(role='transcribe', model=model_id,
                                  http_status=http_status,
                                  request_id=response_request_id(http),
                                  usage={}, attempts=attempts, started=started)
            if attempts > max_retries:
                _fail_service(
                    f'Transcription API returned HTTP {http_status} after '
                    f'{attempts} attempt(s)',
                    status_code=http_status, retryable=True, record=record)
            _wait(_retry_delay(http, attempts))
            continue
        if not 200 <= http_status < 300:
            record = _call_record(role='transcribe', model=model_id,
                                  http_status=http_status,
                                  request_id=response_request_id(http),
                                  usage={}, attempts=attempts, started=started)
            _fail_service(f'Transcription API returned HTTP {http_status}',
                          status_code=http_status, retryable=False,
                          record=record)
        try:
            data = http.json()
        except ValueError:
            record = _call_record(role='transcribe', model=model_id,
                                  http_status=http_status,
                                  request_id=response_request_id(http),
                                  usage={}, attempts=attempts, started=started)
            _fail_response('Transcription API returned malformed JSON',
                           record=record)
        _save_transcribe_reply(data)
        record = _call_record(role='transcribe', model=model_id,
                              http_status=http_status,
                              request_id=response_request_id(http),
                              usage=extract_usage(data)
                              if isinstance(data, dict) else {},
                              attempts=attempts, started=started)
        try:
            transcript = Transcript(parse_transcript(data),
                                    extract_usage(data)
                                    if isinstance(data, dict) else {})
        except ModelResponseError as exc:
            exc.record = record
            _emit_failure(record, 'ModelResponseError')
            raise
        _emit_success(role='transcribe', model_id=model_id,
                      usage=record['usage'],
                      duration_s=time.monotonic() - started,
                      request_id=record['request_id'])
        return transcript
