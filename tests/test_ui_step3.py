"""Milestone 7 step 3: transcribe adapter, voice route, usage hooks, UI fixes.

No network: the HTTP session and client.transcribe are mocked; WAV bytes
are crafted with the wave module.
"""
import io
import json
import os
import tempfile
import unittest
import wave
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

from PIL import Image

from agent_kit import client, progress, settings, transcriptions
from agent_kit.errors import ConfigError, ModelResponseError, ModelServiceError
from agent.loop import run_agent
from scripts import preflight
from tests.test_jobs import JobsCase, full_script
from tests.test_loop import FakeModel, make_response
from tests.test_verification import (
    ModelCase,
    divider_reading,
    judge_all_supported,
)
from ui.app import _image_name, app

TRANSCRIBE_ENV = {
    'MODEL_API_KEY': 'test-key-123',
    'META_API_BASE_URL': 'https://api.test/v1',
    'TRANSCRIBE_MODEL': 'test-transcribe-model',
    'API_CONNECT_TIMEOUT': '10',
    'API_READ_TIMEOUT': '180',
    'MAX_API_RETRIES': '3',
}

LAST_REPLY = settings.ROOT / 'runtime' / 'last_transcribe_response.json'


def make_http(status=200, payload=None, headers=None, bad_json=False):
    http = MagicMock()
    http.status_code = status
    http.headers = dict(headers or {})
    if bad_json:
        http.json.side_effect = ValueError('No JSON here')
    else:
        http.json.return_value = payload if payload is not None else {}
    return http


def wav_bytes(channels=1, width=2, rate=8000, seconds=1):
    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(width)
        handle.setframerate(rate)
        handle.writeframes(b'\x00' * width * channels * rate * seconds)
    return buffer.getvalue()


def png_buffer():
    buffer = io.BytesIO()
    Image.new('RGB', (20, 20), 'white').save(buffer, format='PNG')
    buffer.seek(0)
    return buffer


class TranscribeClientTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, TRANSCRIBE_ENV)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.session = MagicMock()
        session_patch = patch.object(client, '_get_session',
                                     return_value=self.session)
        session_patch.start()
        self.addCleanup(session_patch.stop)
        waiter = patch.object(client, '_wait')
        waiter.start()
        self.addCleanup(waiter.stop)
        self.addCleanup(lambda: LAST_REPLY.unlink(missing_ok=True))
        quiet = redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def test_multipart_has_request_and_audio_parts(self):
        self.session.post.return_value = make_http(
            200, {'transcript': 'hello circuit'})
        wav = b'RIFF' + b'\x00' * 100
        self.assertEqual(client.transcribe(wav_bytes=wav), 'hello circuit')
        self.session.post.assert_called_once()
        args, kwargs = self.session.post.call_args
        self.assertEqual(args[0], 'https://api.test/v1/asr/transcribe')
        self.assertEqual(kwargs['headers']['Authorization'],
                         'Bearer test-key-123')
        self.assertEqual(kwargs['headers']['Accept'], 'application/json')
        self.assertEqual(kwargs['timeout'], (10, 180))
        files = kwargs['files']
        self.assertEqual(len(files), 2)
        self.assertEqual(files[0][0], 'request')
        name, payload, content_type = files[0][1]
        self.assertIsNone(name)
        self.assertEqual(content_type, 'application/json')
        self.assertEqual(json.loads(payload),
                         {'model': 'test-transcribe-model',
                          'audioEncoding': 'WAV', 'mode': 'PUSH_TO_TALK'})
        self.assertEqual(files[1][0], 'audio')
        filename, body, audio_type = files[1][1]
        self.assertEqual(filename, 'recording.wav')
        self.assertEqual(audio_type, 'audio/wav')
        self.assertEqual(body, wav)

    def test_model_from_settings(self):
        self.session.post.return_value = make_http(200, {'text': 'hi'})
        with patch.dict(os.environ,
                        {'TRANSCRIBE_MODEL': 'muse-voice-transcribe-1.0'}):
            client.transcribe(wav_bytes=b'RIFF' + b'\x00' * 10)
        _args, kwargs = self.session.post.call_args
        payload = json.loads(kwargs['files'][0][1][1])
        self.assertEqual(payload['model'], 'muse-voice-transcribe-1.0')

    def test_reply_shapes(self):
        cases = [
            ({'transcript': '  hello  '}, 'hello'),
            ({'text': 'plain text'}, 'plain text'),
            ({'segments': [{'transcript': 'first'},
                            {'text': 'second'}]}, 'first second'),
            ({'segments': [{'text': 'a'}, 'junk', {},
                            {'transcript': 'b'}]}, 'a b'),
        ]
        for payload, expected in cases:
            with self.subTest(payload=payload):
                self.session.post.return_value = make_http(200, payload)
                self.assertEqual(
                    client.transcribe(wav_bytes=b'RIFF' + b'\x00' * 10),
                    expected)

    def test_unrecognised_reply_lists_keys(self):
        self.session.post.return_value = make_http(200, {'foo': 1, 'bar': 2})
        with self.assertRaises(ModelResponseError) as raised:
            client.transcribe(wav_bytes=b'RIFF' + b'\x00' * 10)
        self.assertIn('unrecognised transcription reply', str(raised.exception))
        self.assertIn('bar, foo', str(raised.exception))
        self.assertEqual(raised.exception.record['role'], 'transcribe')

    def test_non_dict_reply_rejected(self):
        self.session.post.return_value = make_http(200, ['not', 'a', 'dict'])
        with self.assertRaises(ModelResponseError):
            client.transcribe(wav_bytes=b'RIFF' + b'\x00' * 10)

    def test_empty_text_never_success(self):
        for payload in ({'transcript': '   '}, {'text': ''},
                        {'segments': [{'text': '  '}]}, {'segments': []}):
            with self.subTest(payload=payload):
                self.session.post.return_value = make_http(200, payload)
                with self.assertRaises(ModelResponseError):
                    client.transcribe(wav_bytes=b'RIFF' + b'\x00' * 10)

    def test_key_and_audio_never_in_records(self):
        wav = b'RIFF-wav-bytes-marker'
        self.session.post.return_value = make_http(200, {'nope': True})
        with self.assertRaises(ModelResponseError) as raised:
            client.transcribe(wav_bytes=wav)
        record = raised.exception.record
        self.assertEqual(set(record),
                         {'role', 'model', 'http_status', 'request_id',
                          'usage', 'attempts', 'duration_s'})
        blob = json.dumps(record)
        self.assertNotIn('test-key-123', blob)
        self.assertNotIn('wav-bytes-marker', blob)

    def test_sanitized_reply_saved(self):
        self.session.post.return_value = make_http(
            200, {'transcript': 'hi', 'api_key': 'should-vanish'})
        client.transcribe(wav_bytes=b'RIFF' + b'\x00' * 10)
        saved = json.loads(LAST_REPLY.read_text(encoding='utf-8'))
        self.assertEqual(saved['transcript'], 'hi')
        self.assertEqual(saved['api_key'], '***redacted***')

    def test_retries_then_success(self):
        self.session.post.side_effect = [
            make_http(503, {}), make_http(200, {'text': 'recovered'})]
        self.assertEqual(client.transcribe(wav_bytes=b'RIFF' + b'\x00' * 10),
                         'recovered')
        self.assertEqual(self.session.post.call_count, 2)

    def test_retryable_exhaustion_raises_service_error(self):
        self.session.post.return_value = make_http(503, {})
        with self.assertRaises(ModelServiceError) as raised:
            client.transcribe(wav_bytes=b'RIFF' + b'\x00' * 10)
        self.assertTrue(raised.exception.retryable)
        self.assertEqual(raised.exception.status_code, 503)
        self.assertEqual(self.session.post.call_count, 4)

    def test_client_error_not_retried(self):
        self.session.post.return_value = make_http(400, {})
        with self.assertRaises(ModelServiceError) as raised:
            client.transcribe(wav_bytes=b'RIFF' + b'\x00' * 10)
        self.assertFalse(raised.exception.retryable)
        self.assertEqual(self.session.post.call_count, 1)

    def test_malformed_json_rejected(self):
        self.session.post.return_value = make_http(bad_json=True)
        with self.assertRaises(ModelResponseError):
            client.transcribe(wav_bytes=b'RIFF' + b'\x00' * 10)

    def test_empty_bytes_rejected(self):
        with self.assertRaises(ValueError):
            client.transcribe(wav_bytes=b'')
        self.session.post.assert_not_called()

    def test_console_line_reports_transcribe(self):
        self.session.post.return_value = make_http(
            200, {'transcript': 'hello circuit'},
            headers={'x-request-id': 'req-9'})
        buf = io.StringIO()
        with redirect_stdout(buf):
            with patch.dict(os.environ, {
                    'TRANSCRIBE_MODEL': 'muse-voice-transcribe-1.0'}):
                client.transcribe(wav_bytes=b'RIFF' + b'\x00' * 10)
        line = buf.getvalue().strip()
        self.assertIn('[Meta API] Muse Voice '
                      '(muse-voice-transcribe-1.0)', line)
        self.assertIn('· transcribe ·', line)
        self.assertRegex(line, r'\d+\.\d s')
        self.assertIn('request req-9', line)
        self.assertNotIn('tokens', line)
        self.assertNotIn('test-key-123', line)


class Step3Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = patch.object(progress, 'RUNS', Path(self.tmp.name))
        runs.start()
        self.addCleanup(runs.stop)
        self.client = app.test_client()
        self.h = {'X-Draw2Verify': 'local-ui'}

    def post(self, url, **kw):
        return self.client.post(url, headers=self.h, **kw)


class TranscribeRouteTests(Step3Case):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, TRANSCRIBE_ENV)
        env.start()
        self.addCleanup(env.stop)
        patcher = patch.object(transcriptions, 'DIR',
                               Path(self.tmp.name) / 'voices')
        patcher.start()
        self.addCleanup(patcher.stop)
    def test_success_returns_text(self):
        with patch('agent_kit.client.transcribe',
                   return_value='turn it up') as mocked:
            response = self.post('/api/transcribe',
                                 data={'audio': (io.BytesIO(wav_bytes()),
                                                 'recording.wav')})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['text'], 'turn it up')
        record_id = response.json['transcription_id']
        self.assertRegex(record_id, r'\A[0-9a-f]{32}\Z')
        saved = json.loads((Path(self.tmp.name) / 'voices' / (
            record_id + '.json')).read_text(encoding='utf-8'))
        self.assertEqual(saved['mode'], 'upload')
        self.assertIsNone(saved['usage'])
        self.assertEqual(saved['audio_seconds'], 1.0)
        sent = mocked.call_args[1]['wav_bytes']
        self.assertTrue(sent.startswith(b'RIFF'))

    def test_rejects_bad_audio(self):
        cases = [
            ('not audio at all', 400),
            (wav_bytes(channels=2), 400),
            (wav_bytes(width=1), 400),
            (wav_bytes(rate=8000, seconds=121), 400),
            (b'\x00' * (10 * 1024 * 1024 + 1), 400),
        ]
        for body, status in cases:
            with self.subTest(status=status):
                if isinstance(body, str):
                    body = body.encode('utf-8')
                response = self.post(
                    '/api/transcribe',
                    data={'audio': (io.BytesIO(body), 'recording.wav')})
                self.assertEqual(response.status_code, status)
                self.assertIn('error', response.json)

    def test_missing_audio_rejected(self):
        response = self.post('/api/transcribe', data={})
        self.assertEqual(response.status_code, 400)

    def test_service_problem_is_502(self):
        with patch('agent_kit.client.transcribe',
                   side_effect=ModelServiceError('down', status_code=503,
                                                 retryable=True)):
            response = self.post(
                '/api/transcribe',
                data={'audio': (io.BytesIO(wav_bytes()), 'recording.wav')})
        self.assertEqual(response.status_code, 502)
        self.assertIn('Transcription service problem', response.json['error'])

    def test_unrecognised_reply_is_502(self):
        with patch('agent_kit.client.transcribe',
                   side_effect=ModelResponseError(
                       'unrecognised transcription reply; top-level keys: x')):
            response = self.post(
                '/api/transcribe',
                data={'audio': (io.BytesIO(wav_bytes()), 'recording.wav')})
        self.assertEqual(response.status_code, 502)

    def test_unconfigured_is_502(self):
        with patch.dict(os.environ, {'TRANSCRIBE_MODEL': ''}):
            response = self.post(
                '/api/transcribe',
                data={'audio': (io.BytesIO(wav_bytes()), 'recording.wav')})
        self.assertEqual(response.status_code, 502)
        self.assertIn('not configured', response.json['error'])

    def test_header_required(self):
        response = self.client.post(
            '/api/transcribe',
            data={'audio': (io.BytesIO(wav_bytes()), 'recording.wav')})
        self.assertEqual(response.status_code, 403)


class ImageNameTests(Step3Case):
    def upload(self, filename, task='Explain'):
        return self.post('/api/cases', data={
            'image': (png_buffer(), filename), 'task': task})

    def test_stored_and_listed(self):
        response = self.upload('dev_04_loaded_lowpass.png')
        self.assertEqual(response.status_code, 201)
        case_id = response.json['id']
        self.assertEqual(progress.load(case_id)['image_name'],
                         'dev_04_loaded_lowpass.png')
        rows = self.client.get('/api/cases').json
        self.assertEqual(rows[0]['image_name'], 'dev_04_loaded_lowpass.png')

    def test_sanitized_to_basename(self):
        response = self.upload('../../etc/evil.png')
        self.assertEqual(progress.load(response.json['id'])['image_name'],
                         'evil.png')
        response = self.upload('a/b/c/shot.jpg')
        self.assertEqual(progress.load(response.json['id'])['image_name'],
                         'shot.jpg')
        self.assertEqual(_image_name('C:\\fakepath\\shot.jpg'), 'shot.jpg')
        self.assertEqual(_image_name('  spaced.png  '), 'spaced.png')
        self.assertIsNone(_image_name(''))
        self.assertIsNone(_image_name(None))

    def test_truncated_to_120_chars(self):
        response = self.upload('a' * 200 + '.png')
        name = progress.load(response.json['id'])['image_name']
        self.assertEqual(len(name), 120)

    def test_shown_in_history_script(self):
        with self.client.get('/static/app.js') as response:
            script = response.text
        self.assertIn('image_name', script)
        self.assertIn('(no file name)', script)


class UsageLoopTests(JobsCase):
    def test_usage_by_model_sums_equal_total(self):
        case, _ctx = self.make_live_case()
        self.fake.script = full_script()
        stored = run_agent(case['id'])
        total = stored['usage_total']
        by_model = stored['usage_by_model']
        self.assertEqual(set(by_model), {'fake-model'})
        entry = by_model['fake-model']
        self.assertEqual(entry['calls'], 4)
        for key in ('input_tokens', 'output_tokens', 'total_tokens'):
            self.assertEqual(sum(e[key] for e in by_model.values()),
                             total[key])
        self.assertEqual(sum(e['calls'] for e in by_model.values()),
                         total['turns'])
        self.assertAlmostEqual(sum(e['duration_s'] for e in by_model.values()),
                               total['duration_s'])
        calls = stored['model_calls']
        self.assertEqual([c['n'] for c in calls], [1, 2, 3, 4])
        self.assertEqual([c['purpose'] for c in calls],
                         ['record_evidence', 'set_checklist', 'update_graph',
                          'submit_report'])
        self.assertTrue(all(c['model'] == 'fake-model' for c in calls))
        self.assertTrue(all(c['created_at'] for c in calls))

    def test_no_tool_call_purpose_recorded(self):
        case, _ctx = self.make_live_case()
        self.fake.script = [make_response(), make_response(), make_response()]
        stored = run_agent(case['id'])
        self.assertEqual(stored['status'], 'paused')
        self.assertEqual(stored['pause_reason'], 'no_tool_call')
        self.assertEqual([c['purpose'] for c in stored['model_calls']],
                         ['no tool call'] * 3)


class UsageVerificationTests(ModelCase):
    def test_verification_calls_appear_with_purpose(self):
        self.setup_clean_draft()
        image_usage = {'input_tokens': 10, 'output_tokens': 5,
                       'total_tokens': 15}
        claims_usage = {'input_tokens': 20, 'output_tokens': 7,
                        'total_tokens': 27}
        image = self.reading_response(divider_reading(), usage=image_usage)
        image.duration_s = 1.0
        judge = self.judge_response(judge_all_supported(), usage=claims_usage)
        judge.duration_s = 2.0
        self.fake.script = [image, judge]
        from verification import service as verification_service
        case = verification_service.verify_case(self.case['id'])
        self.assertEqual(case['status'], 'verified')
        self.assertEqual([c['purpose'] for c in case['model_calls']],
                         ['blind image reading', 'claims review'])
        total = case['usage_total']
        by_model = case['usage_by_model']
        for key in ('input_tokens', 'output_tokens', 'total_tokens'):
            self.assertEqual(sum(e[key] for e in by_model.values()),
                             total[key])
        self.assertEqual(sum(e['calls'] for e in by_model.values()),
                         total['turns'])
        self.assertEqual(total['input_tokens'], 30)
        self.assertEqual(total['turns'], 2)


class Step3PageTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def page(self):
        with self.client.get('/') as response:
            return response.text

    def script(self, name):
        with self.client.get('/static/%s' % name) as response:
            return response.text

    def test_page_loads(self):
        for path in ('/', '/evaluation', '/static/app.js',
                     '/static/schematic.js', '/static/plots.js',
                     '/static/style.css'):
            with self.client.get(path) as response:
                self.assertEqual(response.status_code, 200)

    def test_plot_outside_technical_details(self):
        page = self.page()
        start = page.index('<section id="tab-technical"')
        end = page.index('</section>', start)
        technical = page[start:end]
        self.assertIn('id="plot"', page)
        self.assertIn('id="plot-sim"', page)
        self.assertNotIn('id="plot"', technical)
        self.assertNotIn('id="plot-sim"', technical)
        self.assertIn('<h2>Simulation results</h2>', page)
        self.assertIn('id="simulations"', technical)

    def test_no_investigate_label_in_ui_text(self):
        page = self.page()
        self.assertNotIn('Investigate', page)
        for name in ('app.js', 'schematic.js', 'plots.js'):
            self.assertNotIn('Investigate', self.script(name))
        self.assertIn('Analyze circuit', page)
        self.assertIn('Analyze circuit', self.script('app.js'))

    def test_mic_button_present_and_old_voice_block_gone(self):
        page = self.page()
        self.assertIn('id="mic-btn"', page)
        self.assertIn('Record voice instruction', page)
        self.assertIn('id="voice-status"', page)
        for gone in ('id="audio"', 'id="transcribe"', 'id="transcript"',
                     'id="use-transcript"', 'Use a voice instruction'):
            self.assertNotIn(gone, page)
        script = self.script('app.js')
        for marker in ('mic-btn', 'toggleVoice', 'encodeWav',
                       'recordingToWav', 'Muse Voice transcribing…',
                       'Microphone permission was denied.',
                       'No speech was recognised.'):
            self.assertIn(marker, script)
        self.assertNotIn('innerHTML', script)

    def test_model_calls_and_usage_tables_present(self):
        page = self.page()
        for marker in ('Model calls', 'id="model-calls"',
                       'Model usage for this case', 'id="usage-summary"',
                       'id="usage-turns"', '<th>Calls</th>'):
            self.assertIn(marker, page)
        script = self.script('app.js')
        for marker in ('renderModelCalls', 'usageByModel', 'modelCallRows'):
            self.assertIn(marker, script)

    def test_status_line_format(self):
        script = self.script('app.js')
        for marker in ("' · turn '", 'tokens in ', "'Verification'"):
            self.assertIn(marker, script)

    def test_preflight_reports_transcribe_model(self):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            preflight.main()
        self.assertIn('TRANSCRIBE_MODEL', buffer.getvalue())


if __name__ == '__main__':
    unittest.main()
