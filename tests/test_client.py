"""Offline tests for the Meta model adapter. No network: the HTTP session is mocked."""
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

from agent_kit import client
from agent_kit.errors import (
    ConfigError,
    ModelResponseError,
    ModelServiceError,
)

FIXTURES = Path(__file__).resolve().parent / 'fixtures'

GOOD_ENV = {
    'MODEL_API_KEY': 'test-key-123',
    'META_API_BASE_URL': 'https://api.test/v1',
    'AGENT_MODEL': 'test-agent-model',
    'READER_MODEL': 'test-reader-model',
    'VERIFIER_MODEL': 'test-verifier-model',
    'API_CONNECT_TIMEOUT': '10',
    'API_READ_TIMEOUT': '180',
    'MAX_API_RETRIES': '3',
}


def make_http(status=200, payload=None, headers=None, bad_json=False):
    http = MagicMock()
    http.status_code = status
    http.headers = dict(headers or {})
    http.reason = 'reason'
    if bad_json:
        http.json.side_effect = ValueError('No JSON here')
        http.text = 'not json'
    else:
        http.json.return_value = payload if payload is not None else {}
        http.text = json.dumps(payload) if payload is not None else '{}'
    return http


def text_payload(text='hello', **extra):
    payload = {
        'status': 'completed',
        'output': [{'type': 'message',
                    'content': [{'type': 'output_text', 'text': text}]}],
        'usage': {'input_tokens': 3, 'output_tokens': 5},
    }
    payload.update(extra)
    return payload


def user_messages(text='hi'):
    return [{'role': 'user', 'content': [{'type': 'input_text', 'text': text}]}]


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, GOOD_ENV)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.session = MagicMock()
        session_patch = patch.object(client, '_get_session', return_value=self.session)
        session_patch.start()
        self.addCleanup(session_patch.stop)
        waiter = patch.object(client, '_wait')
        self.mock_wait = waiter.start()
        self.addCleanup(waiter.stop)
        quiet = redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def respond(self, **kwargs):
        params = {'role': 'agent', 'instructions': 'be brief',
                  'messages': user_messages()}
        params.update(kwargs)
        return client.respond(**params)

    def posted(self):
        args, kwargs = self.session.post.call_args
        return args, kwargs

    def test_text_parsing_and_request_shape(self):
        self.session.post.return_value = make_http(200, text_payload('line1'))
        response = self.respond()
        self.assertEqual(response.text, 'line1')
        self.assertEqual(response.tool_calls, [])
        self.assertEqual(response.model, 'test-agent-model')
        self.assertEqual(response.usage, {'input_tokens': 3, 'output_tokens': 5})
        self.assertEqual(response.http_status, 200)
        self.assertEqual(response.attempts, 1)
        self.assertGreaterEqual(response.duration_s, 0)
        args, kwargs = self.posted()
        self.assertEqual(args[0], 'https://api.test/v1/responses')
        self.assertEqual(kwargs['headers']['Authorization'], 'Bearer test-key-123')
        self.assertEqual(kwargs['headers']['Content-Type'], 'application/json')
        self.assertEqual(kwargs['timeout'], (10.0, 180.0))
        body = kwargs['json']
        self.assertEqual(body['model'], 'test-agent-model')
        self.assertEqual(body['input'], user_messages())
        self.assertIs(body['stream'], False)
        self.assertEqual(body['reasoning'], {'effort': 'medium'})
        self.assertEqual(body['instructions'], 'be brief')
        self.assertNotIn('max_output_tokens', body)
        self.assertNotIn('tools', body)

    def test_extra_body_merged_into_request(self):
        self.session.post.return_value = make_http(200, text_payload('ok'))
        self.respond(extra_body={'parallel_tool_calls': False})
        body = self.posted()[1]['json']
        self.assertIs(body['parallel_tool_calls'], False)
        self.assertEqual(body['model'], 'test-agent-model')
        with self.assertRaises(ValueError):
            self.respond(extra_body=['nope'])

    def test_text_parsing_skips_non_message_items(self):
        payload = text_payload('a')
        payload['output'].insert(0, {'type': 'reasoning', 'summary': []})
        payload['output'][1]['content'].append({'type': 'output_text', 'text': 'b'})
        payload['output'][1]['content'].append({'type': 'refusal', 'refusal': 'x'})
        self.session.post.return_value = make_http(200, payload)
        self.assertEqual(self.respond().text, 'a\nb')

    def test_request_id_and_log_record(self):
        http = make_http(200, text_payload(), headers={'x-request-id': 'req-1'})
        self.session.post.return_value = http
        response = self.respond()
        self.assertEqual(response.request_id, 'req-1')
        self.assertEqual(response.log_record(), {
            'role': 'agent', 'model': 'test-agent-model', 'http_status': 200,
            'request_id': 'req-1', 'usage': {'input_tokens': 3, 'output_tokens': 5},
            'attempts': 1, 'duration_s': response.duration_s,
        })

    def test_tool_call_parsing_with_fixture(self):
        payload = json.loads((FIXTURES / 'tool_call_response.json').read_text())
        self.session.post.return_value = make_http(200, payload)
        response = self.respond(tool_definitions=[{
            'name': 'get_answer', 'description': 'd',
            'parameters': {'type': 'object', 'properties': {}}}])
        self.assertEqual(response.text, '')
        self.assertEqual(len(response.tool_calls), 1)
        call = response.tool_calls[0]
        self.assertEqual(call.call_id, 'call_abc123')
        self.assertEqual(call.name, 'get_answer')
        self.assertEqual(call.arguments, {'x': 2})
        self.assertEqual(response.output_items, payload['output'])
        body = self.posted()[1]['json']
        self.assertEqual(body['tools'], [{
            'type': 'function', 'name': 'get_answer', 'description': 'd',
            'parameters': {'type': 'object', 'properties': {}}}])

    def test_live_probe_fixture_parses(self):
        payload = json.loads(
            (FIXTURES / 'live_tool_call_response.json').read_text(encoding='utf-8'))
        self.session.post.return_value = make_http(200, payload)
        response = self.respond()
        self.assertEqual(len(response.tool_calls), 1)
        call = response.tool_calls[0]
        self.assertEqual(call.name, 'get_answer')
        self.assertEqual(call.arguments, {'x': 2})
        self.assertTrue(call.call_id)
        for key in ('input_tokens', 'output_tokens', 'total_tokens'):
            self.assertIn(key, response.usage)

    def test_live_continuation_fixture_parses_as_text_reply(self):
        payload = json.loads(
            (FIXTURES / 'live_continuation_response.json').read_text(encoding='utf-8'))
        self.session.post.return_value = make_http(200, payload)
        response = self.respond()
        self.assertEqual(response.status, 'completed')
        self.assertTrue(response.text)
        self.assertEqual(response.tool_calls, [])
        self.assertIn('total_tokens', response.usage)

    def test_invalid_tool_arguments_raise(self):
        payload = text_payload('x')
        payload['output'].append({'type': 'function_call', 'call_id': 'c1',
                                  'name': 'get_answer', 'arguments': 'not-json{'})
        self.session.post.return_value = make_http(200, payload)
        with self.assertRaises(ModelResponseError):
            self.respond()

    def test_malformed_function_call_raises(self):
        payload = text_payload('x')
        payload['output'].append({'type': 'function_call', 'name': 'get_answer'})
        self.session.post.return_value = make_http(200, payload)
        with self.assertRaises(ModelResponseError):
            self.respond()

    def test_missing_config_raises(self):
        with patch.dict(os.environ, {'MODEL_API_KEY': ''}):
            with self.assertRaises(ConfigError) as ctx:
                self.respond()
            self.assertIn('MODEL_API_KEY', str(ctx.exception))
        with patch.dict(os.environ, {'AGENT_MODEL': ''}):
            with self.assertRaises(ConfigError) as ctx:
                self.respond()
            self.assertIn('AGENT_MODEL', str(ctx.exception))
        self.session.post.assert_not_called()

    def test_retry_503_then_success(self):
        self.session.post.side_effect = [
            make_http(503, {'error': 'busy'}), make_http(200, text_payload('ok'))]
        response = self.respond()
        self.assertEqual(response.text, 'ok')
        self.assertEqual(response.attempts, 2)
        self.assertEqual(self.session.post.call_count, 2)
        self.assertEqual(self.mock_wait.call_count, 1)

    def test_retry_connection_error_then_success(self):
        self.session.post.side_effect = [
            requests.ConnectionError('down'), make_http(200, text_payload('ok'))]
        self.assertEqual(self.respond().text, 'ok')
        self.assertEqual(self.session.post.call_count, 2)

    def test_retry_after_honoured(self):
        self.session.post.side_effect = [
            make_http(429, {}, headers={'Retry-After': '7'}),
            make_http(200, text_payload('ok'))]
        self.assertEqual(self.respond().text, 'ok')
        self.mock_wait.assert_called_once_with(7)

    def test_bad_retry_after_falls_back_to_backoff(self):
        self.session.post.side_effect = [
            make_http(503, {}, headers={'Retry-After': 'not-a-number'}),
            make_http(200, text_payload('ok'))]
        self.assertEqual(self.respond().text, 'ok')
        self.mock_wait.assert_called_once()
        delay = self.mock_wait.call_args[0][0]
        self.assertGreaterEqual(delay, 1.0)
        self.assertLessEqual(delay, 2.0)

    def test_400_not_retried(self):
        self.session.post.return_value = make_http(400, {'error': 'bad'})
        with self.assertRaises(ModelServiceError) as ctx:
            self.respond()
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertFalse(ctx.exception.retryable)
        self.assertEqual(self.session.post.call_count, 1)
        self.mock_wait.assert_not_called()

    def test_other_4xx_not_retried(self):
        for status in (401, 403, 404, 422):
            with self.subTest(status=status):
                self.session.post.reset_mock()
                self.mock_wait.reset_mock()
                self.session.post.return_value = make_http(status, {})
                with self.assertRaises(ModelServiceError) as ctx:
                    self.respond()
                self.assertEqual(ctx.exception.status_code, status)
                self.assertFalse(ctx.exception.retryable)
                self.assertEqual(self.session.post.call_count, 1)
                self.mock_wait.assert_not_called()

    def test_retries_exhausted(self):
        with patch.dict(os.environ, {'MAX_API_RETRIES': '2'}):
            self.session.post.return_value = make_http(503, {})
            with self.assertRaises(ModelServiceError) as ctx:
                self.respond()
            self.assertEqual(ctx.exception.status_code, 503)
            self.assertTrue(ctx.exception.retryable)
            self.assertEqual(self.session.post.call_count, 3)
            self.assertEqual(self.mock_wait.call_count, 2)
            self.assertEqual(ctx.exception.record['attempts'], 3)

    def test_incomplete_status_raises(self):
        payload = {'status': 'incomplete',
                   'incomplete_details': {'reason': 'max_output_tokens'},
                   'output': []}
        self.session.post.return_value = make_http(200, payload)
        with self.assertRaises(ModelResponseError) as ctx:
            self.respond()
        self.assertIn('max_output_tokens', str(ctx.exception))

    def test_failed_status_raises(self):
        payload = {'status': 'failed', 'output': []}
        self.session.post.return_value = make_http(200, payload)
        with self.assertRaises(ModelResponseError):
            self.respond()

    def test_malformed_json_raises(self):
        self.session.post.return_value = make_http(200, bad_json=True)
        with self.assertRaises(ModelResponseError):
            self.respond()

    def test_missing_output_raises(self):
        self.session.post.return_value = make_http(200, {'status': 'completed'})
        with self.assertRaises(ModelResponseError):
            self.respond()

    def test_secrets_and_body_never_leak(self):
        marker = 'INSTRUCTION-MARKER-xyz-12345'
        fake_b64 = 'QUJDREVGR0gtaW1hZ2UtbWFya2Vy'
        messages = [{'role': 'user', 'content': [
            {'type': 'input_text', 'text': marker},
            {'type': 'input_image',
             'image_url': f'data:image/png;base64,{fake_b64}'},
        ]}]
        self.session.post.return_value = make_http(400, {'error': 'bad'})
        with self.assertRaises(ModelServiceError) as ctx:
            self.respond(messages=messages, instructions=marker)
        leaked = str(ctx.exception) + json.dumps(ctx.exception.record)
        self.assertNotIn('test-key-123', leaked)
        self.assertNotIn('Bearer', leaked)
        self.assertNotIn(marker, leaked)
        self.assertNotIn(fake_b64, leaked)
        self.session.post.return_value = make_http(200, text_payload('ok'))
        record_text = json.dumps(self.respond(messages=messages).log_record())
        self.assertNotIn('test-key-123', record_text)
        self.assertNotIn(fake_b64, record_text)

    def test_console_line_reports_call(self):
        self.session.post.return_value = make_http(
            200, text_payload('ok', usage={'total_tokens': 8412}),
            headers={'x-request-id': 'req-1'})
        buf = io.StringIO()
        with redirect_stdout(buf):
            with patch.dict(os.environ, {'AGENT_MODEL': 'muse-spark-1.3'}):
                self.respond()
        line = buf.getvalue().strip()
        self.assertIn('[Meta API] Muse Spark (muse-spark-1.3)', line)
        self.assertIn('· agent ·', line)
        self.assertIn('8,412 tokens', line)
        self.assertRegex(line, r'\d+\.\d s')
        self.assertIn('request req-1', line)
        self.assertNotIn('test-key-123', line)
        self.assertNotIn('Bearer', line)

    def test_console_line_reports_failure_once(self):
        self.session.post.return_value = make_http(500, {})
        buf = io.StringIO()
        with redirect_stdout(buf):
            with patch.dict(os.environ, {'AGENT_MODEL': 'muse-spark-1.3'}):
                with self.assertRaises(ModelServiceError):
                    self.respond()
        line = buf.getvalue().strip()
        self.assertEqual(line.count('[Meta API]'), 1)
        self.assertIn('[Meta API] Muse Spark · agent · '
                      'failed: ModelServiceError', line)
        self.assertNotIn('test-key-123', line)

    def test_model_id_always_read_from_settings(self):
        self.session.post.return_value = make_http(200, text_payload('ok'))
        self.respond()
        first = self.posted()[1]['json']['model']
        with patch.dict(os.environ, {'AGENT_MODEL': 'swapped-model'}):
            self.respond()
            second = self.posted()[1]['json']['model']
        self.assertEqual(first, 'test-agent-model')
        self.assertEqual(second, 'swapped-model')

    def test_invalid_arguments_do_not_call_http(self):
        self.session.post.return_value = make_http(200, text_payload('ok'))
        with self.assertRaises(ValueError):
            self.respond(reasoning_effort='extreme')
        with self.assertRaises(ValueError):
            self.respond(max_output_tokens=0)
        with self.assertRaises(ValueError):
            self.respond(messages=[])
        self.session.post.assert_not_called()

    def test_image_part(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / 'shot.png'
            good.write_bytes(b'\x89PNG-fake-bytes')
            part = client.image_part(good)
            self.assertEqual(part['type'], 'input_image')
            self.assertTrue(part['image_url'].startswith('data:image/png;base64,'))
            bad_ext = Path(tmp) / 'shot.gif'
            bad_ext.write_bytes(b'GIF-fake')
            with self.assertRaises(ValueError):
                client.image_part(bad_ext)
            big = Path(tmp) / 'big.jpg'
            big.write_bytes(b'x' * (10 * 1024 * 1024 + 1))
            with self.assertRaises(ValueError):
                client.image_part(big)
            with self.assertRaises(FileNotFoundError):
                client.image_part(Path(tmp) / 'missing.webp')


if __name__ == '__main__':
    unittest.main()
