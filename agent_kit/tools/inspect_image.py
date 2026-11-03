"""Inspect original image or bounded crop; return evidence ID and reading, not a verdict.

Sends one reader-model request per new (crop, question) pair and stores the
reading as immutable image_reading evidence. An identical repeat is served
from case evidence (reused: true) without another API call. Only
runtime/runs/<case_id>/original.png is ever read.
"""
import hashlib
import io
import json

from PIL import Image, UnidentifiedImageError

from agent_kit import client, progress, settings
from agent_kit.errors import ModelResponseError
from agent_kit.tools import context
from agent_kit.tools.context import ToolError

READER_INSTRUCTIONS = (
    'Describe only what is visibly drawn in this crop. Do not guess hidden '
    'or cut-off parts. Do not compute values or judge the circuit. Say when '
    'text is unreadable or when a wire crossing has no junction dot. Return '
    'ONLY one JSON object: {"observation": str, "confidence": '
    '"high"|"medium"|"low", "uncertainty": str|null}.'
)

_MAX_QUESTION_CHARS = 500
_MIN_REGION_FRACTION = 0.02
_MIN_LONG_SIDE_PX = 768
_MAX_LONG_SIDE_PX = 2048
_CONFIDENCES = ('high', 'medium', 'low')


def _validate_question(question):
    if not isinstance(question, str) or not question.strip():
        raise ToolError('invalid_question', 'question must be non-empty text')
    if len(question) > _MAX_QUESTION_CHARS:
        raise ToolError('invalid_question',
                        f'question must be at most {_MAX_QUESTION_CHARS} chars')


def _validate_region(region):
    if region is None:
        return
    if not isinstance(region, list) or len(region) != 4:
        raise ToolError('invalid_region', 'region must be [x0, y0, x1, y1] or null')
    for value in region:
        if (not isinstance(value, (int, float)) or isinstance(value, bool)
                or not 0 <= value <= 1):
            raise ToolError('invalid_region',
                            'region bounds must be numbers in 0..1')
    x0, y0, x1, y1 = region
    if not x0 < x1 or not y0 < y1:
        raise ToolError('invalid_region',
                        f'region must satisfy x0<x1 and y0<y1 (got {region})')
    if (x1 - x0 < _MIN_REGION_FRACTION or y1 - y0 < _MIN_REGION_FRACTION):
        raise ToolError('invalid_region',
                        'region must cover at least 2% of the image width and height')


def _pixel_box(region, width, height):
    if region is None:
        return (0, 0, width, height)
    x0, y0, x1, y1 = region
    left = max(0, min(int(round(x0 * width)), width - 1))
    top = max(0, min(int(round(y0 * height)), height - 1))
    right = max(left + 1, min(int(round(x1 * width)), width))
    bottom = max(top + 1, min(int(round(y1 * height)), height))
    return (left, top, right, bottom)


def _fit_crop(crop):
    longest = max(crop.width, crop.height)
    if longest < _MIN_LONG_SIDE_PX:
        factor = _MIN_LONG_SIDE_PX / longest
    elif longest > _MAX_LONG_SIDE_PX:
        factor = _MAX_LONG_SIDE_PX / longest
    else:
        return crop
    size = (max(1, int(round(crop.width * factor))),
            max(1, int(round(crop.height * factor))))
    return crop.resize(size, Image.Resampling.LANCZOS)


def _save_crop(ctx, png_bytes):
    digest = hashlib.sha256(png_bytes).hexdigest()
    path = ctx.resolve('evidence', 'crops', f'{digest}.png')
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, 'xb') as handle:
            handle.write(png_bytes)
    except FileExistsError:
        pass
    return path, digest


def _parse_reading(text):
    if not isinstance(text, str):
        raise ToolError('reader_malformed', 'Reader reply is not text')
    body = text.strip()
    if body.startswith('```'):
        if not body.startswith('```json') or not body.endswith('```'):
            raise ToolError('reader_malformed',
                            'Reader reply is not a JSON object')
        body = body[len('```json'):-len('```')]
    try:
        data = json.loads(body)
    except ValueError:
        raise ToolError('reader_malformed', 'Reader reply is not valid JSON')
    if not isinstance(data, dict):
        raise ToolError('reader_malformed', 'Reader reply is not a JSON object')
    observation = data.get('observation')
    confidence = data.get('confidence')
    if ('observation' not in data or 'confidence' not in data
            or 'uncertainty' not in data):
        raise ToolError('reader_malformed',
                        'Reader reply must hold observation, confidence, uncertainty')
    if not isinstance(observation, str) or not observation.strip():
        raise ToolError('reader_malformed', 'Reader observation must be text')
    if confidence not in _CONFIDENCES:
        raise ToolError('reader_malformed',
                        'Reader confidence must be high, medium, or low')
    if data['uncertainty'] is not None and not isinstance(data['uncertainty'], str):
        raise ToolError('reader_malformed', 'Reader uncertainty must be text or null')
    return observation, confidence, data['uncertainty']


def _find_cached(ctx, crop_sha256, question):
    for evidence_id in ctx.evidence_ids():
        try:
            record = json.loads(ctx.resolve('evidence', f'{evidence_id}.json')
                                .read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if (isinstance(record, dict) and record.get('kind') == 'image_reading'
                and record.get('crop_sha256') == crop_sha256
                and record.get('question') == question):
            return record
    return None


def _record_reading(ctx, response):
    """Count the reader call in the case books (cache reuses skip this)."""
    case = ctx.load_case()
    progress.record_model_call(
        case, model=response.model, purpose='inspect_image reading',
        usage=response.usage, duration_s=response.duration_s,
        request_id=response.request_id)
    ctx.save_case(case)


def _reader_respond(messages):
    """One reader call; retry once with a doubled cap when cut off.

    Returns (response, output_retried). Only a reply cut off at the
    output-token limit is retried; anything else raises as before.
    """
    output_budget = settings.reader_max_output_tokens()
    try:
        response = client.respond(
            role='reader', instructions=READER_INSTRUCTIONS,
            messages=messages, reasoning_effort='medium',
            max_output_tokens=output_budget)
    except ModelResponseError as exc:
        if 'max_output_tokens' not in str(exc):
            raise
        response = client.respond(
            role='reader', instructions=READER_INSTRUCTIONS,
            messages=messages, reasoning_effort='medium',
            max_output_tokens=output_budget * 2)
        return response, True
    return response, False


def run(ctx, question, region=None):
    _validate_question(question)
    _validate_region(region)
    original_path = ctx.resolve('original.png')
    if not original_path.is_file():
        raise ToolError('no_image', 'This case has no original.png image')
    try:
        with Image.open(original_path) as image:
            image.load()
            box = _pixel_box(region, image.width, image.height)
            crop = _fit_crop(image.crop(box))
    except (UnidentifiedImageError, OSError) as exc:
        raise ToolError('no_image', f'original.png is unreadable: {exc}')
    buffer = io.BytesIO()
    crop.save(buffer, format='PNG')
    png_bytes = buffer.getvalue()
    crop_path, crop_sha256 = _save_crop(ctx, png_bytes)
    crop_size = [crop.width, crop.height]

    cached = _find_cached(ctx, crop_sha256, question)
    if cached is not None:
        stored_region = cached.get('region')
        return {
            'evidence_id': cached.get('id'),
            'observation': cached.get('observation'),
            'confidence': cached.get('confidence'),
            'uncertainty': cached.get('uncertainty'),
            'region': list(stored_region) if stored_region is not None else None,
            'reused': True,
        }

    messages = [{'role': 'user', 'content': [
        {'type': 'input_text', 'text': question},
        client.image_part(crop_path),
    ]}]
    response, output_retried = _reader_respond(messages)
    _record_reading(ctx, response)
    observation, confidence, uncertainty = _parse_reading(response.text)
    evidence_id, _ = context.write_evidence(
        ctx.case_dir, kind='image_reading', source_image='original',
        region=region, observation=observation, confidence=confidence,
        uncertainty=uncertainty,
        extra={'question': question, 'crop_sha256': crop_sha256,
               'crop_size': crop_size, 'reader_model': response.model,
               'request_id': response.request_id,
               'output_retry': output_retried})
    return {
        'evidence_id': evidence_id,
        'observation': observation,
        'confidence': confidence,
        'uncertainty': uncertainty,
        'region': list(region) if region is not None else None,
        'reused': False,
    }
