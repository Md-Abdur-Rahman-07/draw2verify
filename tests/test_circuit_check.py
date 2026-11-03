"""Offline tests for the pre-analysis circuit check. Fake model only."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from agent import circuit_check
from agent import loop as agent_loop
from agent_kit import client, progress
from agent_kit.errors import ModelServiceError
from agent_kit.tools.context import ToolContext
from tests.test_loop import FakeModel, make_response


def verdict_response(is_circuit, confidence, reason='A cat photo.'):
    return make_response(text=json.dumps({'is_circuit': is_circuit,
                                          'confidence': confidence,
                                          'reason': reason}))


class CheckCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = patch.object(progress, 'RUNS', Path(self.tmp.name))
        runs.start()
        self.addCleanup(runs.stop)
        env = patch.dict(os.environ, {'MAX_AGENT_TURNS': '30',
                                      'MAX_RESUME_TURNS': '15'})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('AGENT_CIRCUIT_CHECK', None)
        self.fake = FakeModel([])
        responder = patch.object(client, 'respond', self.fake)
        responder.start()
        self.addCleanup(responder.stop)
        self.case = progress.create('Explain the divider circuit')
        self.ctx = ToolContext(self.case['id'])
        Image.new('RGB', (64, 48), 'white').save(
            self.ctx.case_dir / 'original.png')

    def clarify_script(self):
        return [make_response(
            [('c1', 'request_clarification', {'question': 'Q?', 'options': ['Yes', 'No']})])]


class CircuitCheckTests(CheckCase):
    def test_high_confidence_false_rejects_without_agent_turn(self):
        self.fake.script = [verdict_response(False, 'high')]
        out = agent_loop.run_agent(self.case['id'])
        self.assertEqual(out['status'], 'not_a_circuit')
        self.assertFalse(out.get('turns'))
        self.assertEqual(len(self.fake.calls), 1)
        call = self.fake.calls[0]
        self.assertEqual(call['role'], 'reader')
        self.assertEqual(call['reasoning_effort'], 'low')
        self.assertEqual(call['max_output_tokens'], 300)
        self.assertIn('Reply ONLY JSON', call['instructions'])
        purposes = [entry['purpose'] for entry in out['model_calls']]
        self.assertEqual(purposes, ['circuit check'])
        stored = out['circuit_check']
        self.assertFalse(stored['is_circuit'])
        self.assertEqual(stored['confidence'], 'high')
        self.assertEqual(stored['reason'], 'A cat photo.')

    def test_true_proceeds_to_analysis(self):
        self.fake.script = [verdict_response(True, 'high')] \
            + self.clarify_script()
        out = agent_loop.run_agent(self.case['id'])
        self.assertEqual(out['status'], 'needs_input')
        self.assertEqual(len(self.fake.calls), 2)
        self.assertEqual(self.fake.calls[1]['role'], 'agent')

    def test_low_confidence_false_proceeds(self):
        self.fake.script = [verdict_response(False, 'low')] \
            + self.clarify_script()
        out = agent_loop.run_agent(self.case['id'])
        self.assertEqual(out['status'], 'needs_input')
        self.assertEqual(len(self.fake.calls), 2)

    def test_malformed_reply_proceeds(self):
        self.fake.script = [make_response(text='not json at all')] \
            + self.clarify_script()
        out = agent_loop.run_agent(self.case['id'])
        self.assertEqual(out['status'], 'needs_input')
        self.assertEqual(len(self.fake.calls), 2)

    def test_api_error_proceeds(self):
        self.fake.script = [ModelServiceError('down', status_code=503,
                                              retryable=True)] \
            + self.clarify_script()
        out = agent_loop.run_agent(self.case['id'])
        self.assertEqual(out['status'], 'needs_input')
        self.assertEqual(len(self.fake.calls), 2)

    def test_disabled_by_setting_skips_check(self):
        with patch.dict(os.environ, {'AGENT_CIRCUIT_CHECK': 'false'}):
            self.fake.script = self.clarify_script()
            out = agent_loop.run_agent(self.case['id'])
        self.assertEqual(out['status'], 'needs_input')
        self.assertEqual(len(self.fake.calls), 1)
        self.assertEqual(self.fake.calls[0]['role'], 'agent')
        self.assertNotIn('circuit_check', out)

    def test_cached_verdict_makes_no_second_call(self):
        self.fake.script = [verdict_response(False, 'high')]
        self.assertTrue(circuit_check.maybe_reject(self.case['id']))
        self.assertEqual(len(self.fake.calls), 1)
        self.fake.script = []
        self.fake.calls = []
        self.assertTrue(circuit_check.maybe_reject(self.case['id']))
        self.assertEqual(self.fake.calls, [])

    def test_missing_image_proceeds(self):
        (self.ctx.case_dir / 'original.png').unlink()
        self.assertFalse(circuit_check.maybe_reject(self.case['id']))
        self.assertEqual(self.fake.calls, [])


if __name__ == '__main__':
    unittest.main()
