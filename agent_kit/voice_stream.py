"""Muse Voice real-time transcription relay (Milestone 7, step 4).

CONFIRMED contract (owner's Meta dashboard example):
wss://<host>/v1/asr/realtime?sessionId=stream-<uuid4>, where the host is
derived from META_API_BASE_URL (https -> wss). The FIRST frame is a JSON
text handshake {"authorization": {"accessToken": "Bearer <key>"},
"audioEncoding": "PCM_24KHZ", "model": <TRANSCRIBE_MODEL>, "mode":
"PUSH_TO_TALK"}; the Authorization header is ignored. The first server
reply must contain "sessionId", otherwise the handshake failed. Then
binary frames of 16-bit little-endian mono PCM at 24 kHz, about 80 ms
each (3840 bytes), paced at about real time. Server text events are
{"type": "transcript", "transcript": str, "final": bool} and {"type":
"error", "message": str}; binary messages from the server are ignored.
To finish, send the text frame {"type": "endStream"} and keep reading
until the server closes the socket (close code 1000).

Live-tested by the owner on 2026-11-01.

The API key and audio never reach logs or error records.
"""
import json
import threading
import time
import uuid
from urllib.parse import urlparse

from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect as _ws_connect

from agent_kit import settings, transcriptions
from agent_kit.errors import ConfigError, ModelServiceError

REALTIME_PATH = '/asr/realtime'
AUDIO_ENCODING = 'PCM_24KHZ'
TRANSCRIBE_MODE = 'PUSH_TO_TALK'
OPEN_TIMEOUT_S = 30
READER_JOIN_TIMEOUT_S = 30
PCM_BYTES_PER_SECOND = 24000 * 2
STREAM_MAX_SECONDS = 120
STREAM_MAX_FRAME = 16 * 1024


def realtime_url(*, session_id=None):
    """Upstream realtime URL; host derived from META_API_BASE_URL."""
    raw = settings.base_url()
    parts = urlparse(raw if '://' in raw else 'https://' + raw)
    scheme = 'ws' if parts.scheme == 'http' else 'wss'
    path = (parts.path or '').rstrip('/') + REALTIME_PATH
    sid = session_id or ('stream-' + str(uuid.uuid4()))
    return f'{scheme}://{parts.netloc}{path}?sessionId={sid}'


def handshake_frame(*, model, api_key):
    """First upstream frame (JSON text). The header auth is ignored."""
    return json.dumps({
        'authorization': {'accessToken': 'Bearer ' + api_key},
        'audioEncoding': AUDIO_ENCODING,
        'model': model,
        'mode': TRANSCRIBE_MODE,
    }, sort_keys=True)


def _default_connect(url):
    return _ws_connect(url, open_timeout=OPEN_TIMEOUT_S)


class VoiceStream:
    """One upstream realtime session. Socket factory injectable for tests.

    The socket needs send/recv/close like websockets.sync.client: send
    takes text or bytes, recv returns text/bytes and raises
    ConnectionClosed on close.
    """

    def __init__(self, *, connect=None):
        self._connect = connect or _default_connect
        self._ws = None
        self.session_id = None

    @property
    def connected(self):
        return self._ws is not None

    def open(self):
        """Connect and handshake. Raises ConfigError or ModelServiceError."""
        model = settings.model('transcribe')
        key = settings.api_key()
        url = realtime_url()
        try:
            ws = self._connect(url)
        except Exception as exc:
            raise ModelServiceError(
                'Voice session failed to connect') from exc
        self._ws = ws
        try:
            ws.send(handshake_frame(model=model, api_key=key))
            reply = ws.recv()
        except Exception as exc:
            self.close()
            raise ModelServiceError(
                'Voice session handshake failed') from exc
        session = None
        if isinstance(reply, str):
            try:
                data = json.loads(reply)
            except ValueError:
                data = None
            if isinstance(data, dict):
                candidate = data.get('sessionId')
                if isinstance(candidate, str) and candidate:
                    session = candidate
        if session is None:
            self.close()
            raise ModelServiceError('Voice session handshake failed')
        self.session_id = session

    def send_audio(self, frame):
        """Forward one binary PCM frame. Raises ModelServiceError on failure."""
        if self._ws is None:
            raise ModelServiceError('Voice session is not open')
        try:
            self._ws.send(bytes(frame))
        except Exception as exc:
            raise ModelServiceError(
                'Voice session failed to send audio') from exc

    def read_events(self):
        """Yield ('transcript', text, final) until the server closes cleanly.

        Binary messages and malformed/unknown text events are ignored. An
        error event or an abnormal close raises ModelServiceError.
        """
        if self._ws is None:
            raise ModelServiceError('Voice session is not open')
        while True:
            try:
                message = self._ws.recv()
            except ConnectionClosed as exc:
                rcvd = getattr(exc, 'rcvd', None)
                code = getattr(rcvd, 'code', None)
                if code == 1000:
                    return
                raise ModelServiceError(
                    'Voice session closed unexpectedly') from exc
            except Exception as exc:
                raise ModelServiceError(
                    'Voice session interrupted') from exc
            if not isinstance(message, str):
                continue
            try:
                event = json.loads(message)
            except ValueError:
                continue
            if not isinstance(event, dict):
                continue
            kind = event.get('type')
            if kind == 'transcript':
                text = event.get('transcript')
                if isinstance(text, str) and text:
                    yield ('transcript', text, bool(event.get('final')))
            elif kind == 'error':
                detail = event.get('message')
                if isinstance(detail, str) and detail:
                    raise ModelServiceError('Voice session error: %s' % detail)
                raise ModelServiceError('Voice session error')
            # Unknown event types are ignored.

    def end_stream(self):
        """Send endStream. Raises ModelServiceError on failure."""
        if self._ws is None:
            return
        try:
            self._ws.send(json.dumps({'type': 'endStream'}))
        except Exception as exc:
            raise ModelServiceError(
                'Voice session failed to finish') from exc

    def close(self):
        """Best-effort close; never raises."""
        ws, self._ws = self._ws, None
        if ws is not None:
            try:
                ws.close()
            except Exception:
                pass


def _browser_send(browser_ws, payload):
    try:
        browser_ws.send(json.dumps(payload))
    except Exception:
        pass


def relay_voice_stream(browser_ws, *, upstream=None,
                       max_seconds=STREAM_MAX_SECONDS):
    """Relay one browser socket to one upstream session.

    Browser -> server: binary PCM frames and a final {"type": "stop"}
    text message. Server -> browser: {"type": "partial"/"final", "text"},
    {"type": "error", "message"} and a terminal {"type": "done",
    "transcription_id"} (usage record id) after a
    clean stop. Limits: max_seconds of audio, 16 KB per frame. The
    upstream connection is always closed before returning.
    """
    started = time.monotonic()
    stream = upstream if upstream is not None else VoiceStream()
    try:
        stream.open()
    except ConfigError:
        _browser_send(browser_ws, {'type': 'error', 'message':
                                   'Voice transcription is not configured'})
        return
    except ModelServiceError as exc:
        _browser_send(browser_ws, {'type': 'error', 'message': str(exc)})
        return
    failed = []

    def reader():
        try:
            for _kind, text, final in stream.read_events():
                _browser_send(browser_ws, {'type': 'final' if final else 'partial',
                                           'text': text})
        except ModelServiceError as exc:
            failed.append(str(exc))
            _browser_send(browser_ws, {'type': 'error', 'message': str(exc)})
        except Exception:
            pass

    worker = threading.Thread(target=reader, daemon=True)
    worker.start()
    audio_bytes = 0
    limit = max_seconds * PCM_BYTES_PER_SECOND
    outcome = 'stop'
    detail = ''
    try:
        while True:
            try:
                message = browser_ws.receive()
            except Exception:
                outcome = 'disconnect'
                break
            if message is None:
                outcome = 'disconnect'
                break
            if isinstance(message, bytes):
                if len(message) > STREAM_MAX_FRAME:
                    outcome, detail = 'error', 'Audio frame too large'
                    break
                audio_bytes += len(message)
                if audio_bytes > limit:
                    outcome, detail = 'error', 'Audio exceeds 120 seconds'
                    break
                try:
                    stream.send_audio(message)
                except ModelServiceError as exc:
                    outcome, detail = 'error', str(exc)
                    break
            elif isinstance(message, str):
                try:
                    data = json.loads(message)
                except ValueError:
                    continue
                if isinstance(data, dict) and data.get('type') == 'stop':
                    break
                # Unknown text messages are ignored.
            if failed:
                outcome, detail = 'error', ''
                break
    finally:
        if outcome == 'stop':
            try:
                stream.end_stream()
            except ModelServiceError:
                pass
            worker.join(timeout=READER_JOIN_TIMEOUT_S)
            stream.close()
            worker.join(timeout=5)
            if not failed:
                transcription_id = None
                try:
                    record = transcriptions.save_record(
                        model=settings.model('transcribe'),
                        mode='realtime',
                        audio_seconds=audio_bytes / PCM_BYTES_PER_SECOND,
                        duration_s=time.monotonic() - started,
                        usage=None)
                    transcription_id = record['id']
                except Exception:
                    transcription_id = None
                _browser_send(browser_ws, {'type': 'done',
                                           'transcription_id':
                                           transcription_id})
        else:
            stream.close()
            worker.join(timeout=5)
            if outcome == 'error' and detail and not failed:
                _browser_send(browser_ws, {'type': 'error', 'message': detail})
