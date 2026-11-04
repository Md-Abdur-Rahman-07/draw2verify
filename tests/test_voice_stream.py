"""Milestone 7 step 4: realtime voice streaming (stub sockets, no network).

The upstream Meta socket is always a stub object; the browser socket is a
fake. No test opens a real connection.
"""
import json
import tempfile
import os
import re
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from websockets.exceptions import ConnectionClosedError, ConnectionClosedOK
from websockets.frames import Close

from agent_kit import transcriptions
from agent_kit.client import parse_transcript
from agent_kit.errors import ConfigError, ModelServiceError
from agent_kit.voice_stream import (
    VoiceStream,
    realtime_url,
    relay_voice_stream,
)
from ui.app import app, handle_voice_stream

FIXTURES = Path(__file__).resolve().parent / 'fixtures'

VOICE_ENV = {
    'MODEL_API_KEY': 'test-key-123',
    'META_API_BASE_URL': 'https://api.test/v1',
    'TRANSCRIBE_MODEL': 'test-transcribe-model',
}


def clean_close():
    return ConnectionClosedOK(Close(1000, 'done'), Close(1000, 'done'), True)


def broken_close():
    return ConnectionClosedError(Close(1011, 'fault'), Close(1011, 'fault'),
                                 True)


class StubSocket:
    """Upstream socket double: scripted recv, recorded send."""

    def __init__(self, replies=()):
        self.sent = []
        self.replies = list(replies)
        self.closed = False

    def send(self, message):
        self.sent.append(message)

    def recv(self):
        if not self.replies:
            raise clean_close()
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def close(self):
        self.closed = True


class StubUpstream:
    """VoiceStream double for relay tests."""

    def __init__(self, events=(), open_error=None, send_error=None):
        self.events = list(events)
        self.open_error = open_error
        self.send_error = send_error
        self.sent_audio = []
        self.end_stream_calls = 0
        self.closed = False
        self.opened = False

    def open(self):
        if self.open_error is not None:
            raise self.open_error
        self.opened = True

    def send_audio(self, frame):
        if self.send_error is not None:
            raise self.send_error
        self.sent_audio.append(frame)

    def read_events(self):
        for item in self.events:
            if isinstance(item, Exception):
                raise item
            yield item

    def end_stream(self):
        self.end_stream_calls += 1

    def close(self):
        self.closed = True


class FakeBrowser:
    """Browser socket double: scripted receive, recorded send."""

    def __init__(self, script=()):
        self.script = list(script)
        self.sent = []
        self.closed = False

    def receive(self):
        if not self.script:
            return None
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def send(self, text):
        self.sent.append(text)

    def close(self):
        self.closed = True


class VoiceStreamTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, VOICE_ENV)
        env.start()
        self.addCleanup(env.stop)

    def test_realtime_url_derives_host(self):
        url = realtime_url(session_id='stream-fixed')
        self.assertEqual(
            url, 'wss://api.test/v1/asr/realtime?sessionId=stream-fixed')
        with patch.dict(os.environ,
                        {'META_API_BASE_URL': 'http://localhost:9999/custom/'}):
            url = realtime_url(session_id='stream-fixed')
        self.assertEqual(
            url, 'ws://localhost:9999/custom/asr/realtime?sessionId=stream-fixed')

    def test_handshake_frame_exact_and_first(self):
        seen = []
        replies = ['{"sessionId": "s-1"}']

        def connect(url):
            seen.append(url)
            return StubSocket(replies)

        stream = VoiceStream(connect=connect)
        stream.open()
        self.assertEqual(len(seen), 1)
        match = re.fullmatch(
            r'wss://api\.test/v1/asr/realtime\?sessionId=(stream-\S+)', seen[0])
        self.assertIsNotNone(match, seen[0])
        uuid.UUID(match.group(1)[len('stream-'):], version=4)
        sock = stream._ws
        self.assertEqual(len(sock.sent), 1)
        self.assertEqual(json.loads(sock.sent[0]), {
            'authorization': {'accessToken': 'Bearer test-key-123'},
            'audioEncoding': 'PCM_24KHZ',
            'model': 'test-transcribe-model',
            'mode': 'PUSH_TO_TALK',
        })
        self.assertEqual(stream.session_id, 's-1')
        self.assertTrue(stream.connected)

    def test_handshake_without_session_id_fails(self):
        for replies in (['{"type": "hello"}'], ['not json'],
                        [b'\x00\x01'], [RuntimeError('boom')]):
            with self.subTest(replies=replies):
                sock = StubSocket(replies)
                stream = VoiceStream(connect=lambda url: sock)
                with self.assertRaises(ModelServiceError) as raised:
                    stream.open()
                self.assertEqual(str(raised.exception),
                                 'Voice session handshake failed')
                self.assertNotIn('test-key-123', str(raised.exception))
                self.assertTrue(sock.closed)
                self.assertFalse(stream.connected)

    def test_connect_failure_is_service_error(self):
        def connect(url):
            raise ConnectionError('refused')

        stream = VoiceStream(connect=connect)
        with self.assertRaises(ModelServiceError) as raised:
            stream.open()
        self.assertEqual(str(raised.exception),
                         'Voice session failed to connect')

    def test_audio_forwarded_unchanged(self):
        sock = StubSocket(['{"sessionId": "s-1"}'])
        stream = VoiceStream(connect=lambda url: sock)
        stream.open()
        frame = bytes(range(256)) * 15
        stream.send_audio(frame)
        self.assertEqual(sock.sent[1], frame)
        self.assertIsInstance(sock.sent[1], bytes)

    def test_end_stream_frame(self):
        sock = StubSocket(['{"sessionId": "s-1"}'])
        stream = VoiceStream(connect=lambda url: sock)
        stream.open()
        stream.end_stream()
        self.assertEqual(json.loads(sock.sent[-1]), {'type': 'endStream'})

    def test_transcript_events_skips_noise(self):
        sock = StubSocket([
            '{"sessionId": "s-1"}',
            b'\x00\x01binary-is-ignored',
            'not json at all',
            '{"type": "transcript", "transcript": "he", "final": false}',
            '{"type": "something-else"}',
            '["not", "an", "object"]',
            '{"type": "transcript", "transcript": "", "final": true}',
            '{"type": "transcript", "transcript": "hello", "final": true}',
        ])
        stream = VoiceStream(connect=lambda url: sock)
        stream.open()
        self.assertEqual(list(stream.read_events()),
                         [('transcript', 'he', False),
                          ('transcript', 'hello', True)])

    def test_error_event_raises(self):
        sock = StubSocket(['{"sessionId": "s-1"}'])
        stream = VoiceStream(connect=lambda url: sock)
        stream.open()
        stream._ws = StubSocket(
            ['{"type": "error", "message": "bad audio"}'])
        with self.assertRaises(ModelServiceError) as raised:
            list(stream.read_events())
        self.assertEqual(str(raised.exception),
                         'Voice session error: bad audio')

    def test_abnormal_close_raises(self):
        sock = StubSocket(['{"sessionId": "s-1"}'])
        stream = VoiceStream(connect=lambda url: sock)
        stream.open()
        stream._ws = StubSocket([broken_close()])
        with self.assertRaises(ModelServiceError) as raised:
            list(stream.read_events())
        self.assertEqual(str(raised.exception),
                         'Voice session closed unexpectedly')

    def test_close_is_quiet(self):
        stream = VoiceStream(connect=lambda url: StubSocket())
        stream.close()
        stream.close()

        class BadClose(StubSocket):
            def close(self):
                raise RuntimeError('already gone')

        stream._ws = BadClose()
        stream.close()
        self.assertFalse(stream.connected)


class _AnyId:
    def __eq__(self, other):
        return isinstance(other, str) and bool(
            re.fullmatch(r'[0-9a-f]{32}', other))

    def __repr__(self):
        return '<any transcription id>'


class RelayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = patch.object(transcriptions, 'DIR',
                               Path(self.tmp.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        env = patch.dict(os.environ,
                         {'TRANSCRIBE_MODEL': 'test-transcribe-model'})
        env.start()
        self.addCleanup(env.stop)
    def test_stop_flow_forwards_and_drains(self):
        upstream = StubUpstream(events=[('transcript', 'hel', False),
                                        ('transcript', 'hello', True)])
        browser = FakeBrowser([b'PCM1', '{"type": "stop"}'])
        relay_voice_stream(browser, upstream=upstream)
        self.assertEqual(upstream.sent_audio, [b'PCM1'])
        self.assertEqual(upstream.end_stream_calls, 1)
        self.assertTrue(upstream.closed)
        self.assertEqual(
            [json.loads(text) for text in browser.sent],
            [{'type': 'partial', 'text': 'hel'},
             {'type': 'final', 'text': 'hello'},
             {'type': 'done', 'transcription_id': _AnyId()}])
        files = list(Path(self.tmp.name).glob('*.json'))
        self.assertEqual(len(files), 1)
        record = json.loads(files[0].read_text(encoding='utf-8'))
        self.assertEqual(record['mode'], 'realtime')
        self.assertIsNone(record['usage'])
        self.assertEqual(record['model'], 'test-transcribe-model')

    def test_error_event_forwarded_to_browser(self):
        upstream = StubUpstream(
            events=[ModelServiceError('Voice session error: bad audio')])
        browser = FakeBrowser()
        relay_voice_stream(browser, upstream=upstream)
        self.assertTrue(upstream.closed)
        self.assertEqual(
            [json.loads(text) for text in browser.sent],
            [{'type': 'error', 'message': 'Voice session error: bad audio'}])

    def test_disconnect_closes_upstream(self):
        upstream = StubUpstream()
        browser = FakeBrowser()
        relay_voice_stream(browser, upstream=upstream)
        self.assertTrue(upstream.closed)
        self.assertEqual(browser.sent, [])

    def test_oversize_frame_rejected(self):
        upstream = StubUpstream()
        browser = FakeBrowser([b'x' * (16 * 1024 + 1)])
        relay_voice_stream(browser, upstream=upstream)
        self.assertTrue(upstream.closed)
        self.assertEqual(upstream.end_stream_calls, 0)
        self.assertEqual(
            [json.loads(text) for text in browser.sent],
            [{'type': 'error', 'message': 'Audio frame too large'}])

    def test_audio_limit_enforced(self):
        upstream = StubUpstream()
        frame = b'x' * (16 * 1024)
        needed = (120 * 24000 * 2) // len(frame) + 1
        browser = FakeBrowser([frame] * needed)
        relay_voice_stream(browser, upstream=upstream)
        self.assertTrue(upstream.closed)
        self.assertEqual(
            [json.loads(text) for text in browser.sent],
            [{'type': 'error', 'message': 'Audio exceeds 120 seconds'}])

    def test_unknown_messages_ignored(self):
        upstream = StubUpstream()
        browser = FakeBrowser(['not json', '{"type": "hello"}', 12345,
                               '{"type": "stop"}'])
        relay_voice_stream(browser, upstream=upstream)
        self.assertEqual(upstream.sent_audio, [])
        self.assertEqual(
            [json.loads(text) for text in browser.sent],
            [{'type': 'done', 'transcription_id': _AnyId()}])

    def test_open_config_error_reported(self):
        upstream = StubUpstream(
            open_error=ConfigError('Set TRANSCRIBE_MODEL in .env'))
        browser = FakeBrowser()
        relay_voice_stream(browser, upstream=upstream)
        self.assertFalse(upstream.opened)
        self.assertEqual(
            [json.loads(text) for text in browser.sent],
            [{'type': 'error',
              'message': 'Voice transcription is not configured'}])

    def test_open_service_error_reported(self):
        upstream = StubUpstream(
            open_error=ModelServiceError('Voice session failed to connect'))
        browser = FakeBrowser()
        relay_voice_stream(browser, upstream=upstream)
        self.assertEqual(
            [json.loads(text) for text in browser.sent],
            [{'type': 'error',
              'message': 'Voice session failed to connect'}])


class OriginTests(unittest.TestCase):
    def run_handler(self, base_url, origin):
        browser = FakeBrowser()
        headers = {}
        if origin is not None:
            headers['Origin'] = origin
        with app.test_request_context('/api/transcribe/stream',
                                      base_url=base_url, headers=headers):
            with patch.dict(os.environ, {'TRANSCRIBE_MODEL': '',
                                         'MODEL_API_KEY': 'test-key-123'}):
                handle_voice_stream(browser)
        return browser

    def test_accepts_loopback_origins(self):
        for base_url, origin in (
                ('http://127.0.0.1:5000', 'http://127.0.0.1:5000'),
                ('http://localhost:5000', 'http://localhost:5000'),
                ('http://127.0.0.1:5000', 'http://localhost:5000')):
            with self.subTest(base_url=base_url, origin=origin):
                browser = self.run_handler(base_url, origin)
                self.assertFalse(browser.closed)
                self.assertEqual(
                    [json.loads(text) for text in browser.sent],
                    [{'type': 'error', 'message':
                      'Voice transcription is not configured'}])

    def test_rejects_other_origins(self):
        cases = [
            ('http://127.0.0.1:5000', 'http://evil.example:5000'),
            ('http://127.0.0.1:5000', None),
            ('http://127.0.0.1:5000', 'https://127.0.0.1:5000'),
            ('http://127.0.0.1:5000', 'http://127.0.0.1:9999'),
            ('http://127.0.0.1:5000', 'not-a-url'),
            ('http://evil.example:5000', 'http://evil.example:5000'),
        ]
        for base_url, origin in cases:
            with self.subTest(base_url=base_url, origin=origin):
                browser = self.run_handler(base_url, origin)
                self.assertTrue(browser.closed)
                self.assertEqual(browser.sent, [])


class FixtureTests(unittest.TestCase):
    def test_live_upload_reply_parses(self):
        data = json.loads(
            (FIXTURES / 'live_transcribe_response.json').read_text(
                encoding='utf-8'))
        self.assertEqual(parse_transcript(data), 'Hello. Can you hear me?')


class Step4PageTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def page(self):
        with self.client.get('/') as response:
            return response.text

    def script(self, name):
        with self.client.get('/static/%s' % name) as response:
            return response.text

    def test_voice_live_elements_present(self):
        page = self.page()
        for marker in ('id="task-mirror"', 'id="voice-note"',
                       'id="voice-status"', 'id="mic-btn"'):
            self.assertIn(marker, page)
        self.assertNotIn('voice-partial', page)

    def test_streaming_markers_in_script(self):
        script = self.script('app.js')
        for marker in ('pcm-capture', 'Muse Voice listening…',
                       'Muse Voice transcribing…',
                       'Live transcription unavailable; recording instead.',
                       '{"type":"stop"}', 'task-mirror',
                       'showMirror', 'renderMirror', 'commitVoiceText',
                       'startStreamVoice', 'fallbackToUpload',
                       'endStreamSession'):
            self.assertIn(marker, script)
        self.assertNotIn('voice-partial', script)

    def test_friendly_names_including_voice(self):
        script = self.script('app.js')
        for marker in ("'muse-spark'", "'Muse Spark'",
                       "'muse-wonder'", "'Muse Wonder'",
                       "'muse-voice'", "'Muse Voice'"):
            self.assertIn(marker, script)

    def test_model_working_labels_and_dot(self):
        script = self.script('app.js')
        for marker in ("+' analyzing'", "+' verifying'", 'pulse-dot',
                       'setLabelWithDot'):
            self.assertIn(marker, script)
        with self.client.get('/static/style.css') as response:
            css = response.text
        self.assertIn('.pulse-dot', css)
        self.assertIn('@keyframes pulse-dot', css)

    def test_worklet_served_without_inner_html(self):
        with self.client.get('/static/pcm-worklet.js') as response:
            self.assertEqual(response.status_code, 200)
            body = response.text
        self.assertIn('pcm-capture', body)
        self.assertIn('3840', body)
        self.assertNotIn('innerHTML', body)

    def test_scripts_have_no_inner_html(self):
        for name in ('app.js', 'schematic.js', 'plots.js'):
            self.assertNotIn('innerHTML', self.script(name))


if __name__ == '__main__':
    unittest.main()
