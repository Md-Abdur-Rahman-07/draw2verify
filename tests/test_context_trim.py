"""Milestone 8 step 1: count reader calls, trim re-sent context.

Fake model only; the live previous-response probe never runs here.
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from agent import loop as agent_loop
from agent_kit import client, progress, settings
from agent_kit.errors import ConfigError
from agent_kit.tools import registry
from agent_kit.tools.context import ToolContext, ToolError
from scripts import live_probe
from tests.test_loop import (FakeModel, checklist_supported, evidence_obs,
                             graph_v1, make_response, report_v1)


def clear_env(*names):
    stack = patch.dict(os.environ)
    stack.start()
    for name in names:
        os.environ.pop(name, None)
    return stack


class TrimSettingsTests(unittest.TestCase):
    NAMES = ('AGENT_TRIM_CONTEXT', 'AGENT_KEEP_FULL_TURNS',
             'AGENT_TRIM_OUTPUT_CHARS', 'AGENT_USE_PREVIOUS_RESPONSE')

    def test_defaults(self):
        stack = clear_env(*self.NAMES)
        self.addCleanup(stack.stop)
        self.assertFalse(settings.trim_context_enabled())
        self.assertEqual(settings.keep_full_turns(), 6)
        self.assertEqual(settings.trim_output_chars(), 300)
        self.assertFalse(settings.use_previous_response())

    def test_bool_parsing(self):
        for raw, want in (('true', True), ('1', True), ('yes', True),
                          ('false', False), ('0', False), ('off', False)):
            with self.subTest(raw=raw):
                with patch.dict(os.environ,
                                {'AGENT_TRIM_CONTEXT': raw}):
                    self.assertEqual(settings.trim_context_enabled(),
                                     want)
        with patch.dict(os.environ, {'AGENT_TRIM_CONTEXT': 'maybe'}):
            with self.assertRaises(ConfigError):
                settings.trim_context_enabled()

    def test_keep_full_turns_bounds(self):
        with patch.dict(os.environ, {'AGENT_KEEP_FULL_TURNS': '0'}):
            self.assertEqual(settings.keep_full_turns(), 0)
        for raw in ('-1', 'lots'):
            with self.subTest(raw=raw):
                with patch.dict(os.environ,
                                {'AGENT_KEEP_FULL_TURNS': raw}):
                    with self.assertRaises(ConfigError):
                        settings.keep_full_turns()

    def test_trim_output_chars_bounds(self):
        with patch.dict(os.environ, {'AGENT_TRIM_OUTPUT_CHARS': '50'}):
            self.assertEqual(settings.trim_output_chars(), 50)
        for raw in ('-1', 'lots'):
            with self.subTest(raw=raw):
                with patch.dict(os.environ,
                                {'AGENT_TRIM_OUTPUT_CHARS': raw}):
                    with self.assertRaises(ConfigError):
                        settings.trim_output_chars()


class ReaderUsageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = patch.object(progress, 'RUNS', Path(self.tmp.name))
        runs.start()
        self.addCleanup(runs.stop)
        self.case = progress.create('Read the circuit')
        self.ctx = ToolContext(self.case['id'])
        Image.new('RGB', (60, 60), 'white').save(
            self.ctx.case_dir / 'original.png')
        responder = patch('agent_kit.client.respond')
        self.respond_mock = responder.start()
        self.addCleanup(responder.stop)

    def reader_response(self, text):
        return SimpleNamespace(
            text=text, model='reader-model', request_id='req-r1',
            usage={'input_tokens': 100, 'output_tokens': 20,
                   'total_tokens': 120},
            duration_s=1.5)

    def test_reader_call_recorded(self):
        self.respond_mock.return_value = self.reader_response(json.dumps(
            {'observation': 'R2 reads 3.3k.', 'confidence': 'high',
             'uncertainty': None}))
        result = registry.dispatch('inspect_image', self.ctx,
                                   {'question': 'Read R2.'})
        self.assertFalse(result['reused'])
        stored = progress.load(self.case['id'])
        self.assertEqual(len(stored['model_calls']), 1)
        call = stored['model_calls'][0]
        self.assertEqual(call['purpose'], 'inspect_image reading')
        self.assertEqual(call['model'], 'reader-model')
        self.assertEqual(call['usage']['total_tokens'], 120)
        self.assertEqual(call['duration_s'], 1.5)
        self.assertEqual(call['request_id'], 'req-r1')
        row = stored['usage_by_model']['reader-model']
        self.assertEqual((row['calls'], row['total_tokens']), (1, 120))
        self.assertEqual(stored['usage_total']['turns'], 1)
        self.assertEqual(stored['usage_total']['total_tokens'], 120)

    def test_cache_reuse_records_nothing(self):
        self.respond_mock.return_value = self.reader_response(json.dumps(
            {'observation': 'R2 reads 3.3k.', 'confidence': 'high',
             'uncertainty': None}))
        registry.dispatch('inspect_image', self.ctx,
                          {'question': 'Read R2.'})
        result = registry.dispatch('inspect_image', self.ctx,
                                   {'question': 'Read R2.'})
        self.assertTrue(result['reused'])
        self.assertEqual(self.respond_mock.call_count, 1)
        stored = progress.load(self.case['id'])
        self.assertEqual(len(stored['model_calls']), 1)
        self.assertEqual(stored['usage_total']['turns'], 1)

    def test_malformed_reply_still_counted(self):
        self.respond_mock.return_value = self.reader_response('not json')
        with self.assertRaises(ToolError):
            registry.dispatch('inspect_image', self.ctx,
                              {'question': 'Read R2.'})
        stored = progress.load(self.case['id'])
        self.assertEqual(len(stored['model_calls']), 1)
        self.assertEqual(stored['model_calls'][0]['purpose'],
                         'inspect_image reading')


def user_item(text='Do the thing'):
    return {'role': 'user',
            'content': [{'type': 'input_text', 'text': text}]}


def call_item(call_id, name='update_graph'):
    return {'type': 'function_call', 'call_id': call_id, 'name': name,
            'arguments': '{}'}


def output_item(call_id, payload):
    return {'type': 'function_call_output', 'call_id': call_id,
            'output': json.dumps(payload)}


def big_result(tag):
    return {'ok': True,
            'result': {'note': tag + ' ' + 'x' * 500,
                       'evidence_ids': ['E7', 'E2'],
                       'sim_ids': ['ab12cd34ef56ab78'],
                       'version': 3,
                       'question_id': 'Q9'}}


class TrimUnitTests(unittest.TestCase):
    def conversation(self, turns=8):
        items = [user_item()]
        for number in range(1, turns + 1):
            cid = 'c%d' % number
            items.append(call_item(cid))
            items.append(output_item(cid, big_result('turn%d' % number)))
        return items

    def outputs_by_call(self, messages):
        return {item['call_id']: item['output'] for item in messages
                if isinstance(item, dict)
                and item.get('type') == 'function_call_output'}

    def test_window_keeps_last_turns_full(self):
        conv = self.conversation()
        sent, trimmed = agent_loop.trim_conversation(
            conv, keep_call_ids={'c6', 'c7', 'c8'}, max_chars=300)
        self.assertTrue(trimmed)
        self.assertEqual(len(sent), len(conv))
        self.assertIs(sent[0], conv[0])
        outputs = self.outputs_by_call(sent)
        for cid in ('c1', 'c2', 'c3', 'c4', 'c5'):
            payload = json.loads(outputs[cid])
            self.assertTrue(payload['trimmed'])
        for cid, original in (('c6', conv[12]), ('c7', conv[14]),
                             ('c8', conv[16])):
            self.assertIs(outputs[cid], original['output'])

    def test_call_ids_stay_paired(self):
        conv = self.conversation()
        conv.insert(3, {'type': 'message', 'content': []})
        sent, _ = agent_loop.trim_conversation(conv, keep_call_ids={'c8'})
        calls = {item['call_id'] for item in sent
                 if isinstance(item, dict)
                 and item.get('type') == 'function_call'}
        for item in sent:
            if isinstance(item, dict) and item.get('type') \
                    == 'function_call_output':
                self.assertIn(item['call_id'], calls)

    def test_trimmed_payload_shape_and_ids(self):
        conv = self.conversation(turns=2)
        sent, trimmed = agent_loop.trim_conversation(conv, keep_call_ids=set(),
                                                     max_chars=50)
        self.assertTrue(trimmed)
        payload = json.loads(self.outputs_by_call(sent)['c1'])
        self.assertEqual(payload['ok'], True)
        self.assertLessEqual(len(payload['summary']), 50)
        self.assertIn('turn1', payload['summary'])
        self.assertEqual(payload['note'], agent_loop.TRIM_NOTE)
        self.assertEqual(payload['ids']['evidence_ids'], ['E2', 'E7'])
        self.assertEqual(payload['ids']['sim_ids'], ['ab12cd34ef56ab78'])
        self.assertEqual(payload['ids']['graph_versions'], [3])
        self.assertEqual(payload['ids']['question_ids'], ['Q9'])

    def test_protected_latest_stays_full(self):
        conv = [user_item(),
                call_item('c1', 'set_checklist'),
                output_item('c1', big_result('old checklist')),
                call_item('c2', 'update_graph'),
                output_item('c2', big_result('graph work'))]
        sent, trimmed = agent_loop.trim_conversation(
            conv, keep_call_ids=set(), protected_call_ids={'c2'})
        self.assertTrue(trimmed)
        outputs = self.outputs_by_call(sent)
        self.assertNotIn('trimmed', outputs['c2'])
        self.assertTrue(json.loads(outputs['c1'])['trimmed'])

    def test_unparseable_outputs_kept(self):
        conv = [user_item(),
                call_item('c1'),
                {'type': 'function_call_output', 'call_id': 'c1',
                 'output': 'not json'},
                {'type': 'function_call_output', 'call_id': 'c2',
                 'output': json.dumps(['a', 'list'])},
                {'type': 'function_call_output', 'output': json.dumps(
                    {'ok': True, 'result': {}})}]
        sent, trimmed = agent_loop.trim_conversation(conv, keep_call_ids=set())
        self.assertFalse(trimmed)
        self.assertEqual(sent, conv)


class TrimLoopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = patch.object(progress, 'RUNS', Path(self.tmp.name))
        runs.start()
        self.addCleanup(runs.stop)
        env = patch.dict(os.environ, {'MAX_AGENT_TURNS': '30',
                                      'MAX_RESUME_TURNS': '15',
                                      'AGENT_CIRCUIT_CHECK': 'false'})
        env.start()
        self.addCleanup(env.stop)
        trim_env = patch.dict(os.environ)
        trim_env.start()
        self.addCleanup(trim_env.stop)
        for name in ('AGENT_TRIM_CONTEXT', 'AGENT_KEEP_FULL_TURNS',
                     'AGENT_TRIM_OUTPUT_CHARS',
                     'AGENT_USE_PREVIOUS_RESPONSE'):
            os.environ.pop(name, None)
        self.fake = FakeModel([])
        responder = patch.object(client, 'respond', self.fake)
        responder.start()
        self.addCleanup(responder.stop)
        self.case = progress.create('Explain the divider circuit')
        self.ctx = ToolContext(self.case['id'])
        Image.new('RGB', (64, 48), 'white').save(
            self.ctx.case_dir / 'original.png')

    def eight_turn_script(self):
        script = [
            make_response([('c1', 'record_evidence',
                            {'evidence': evidence_obs('first')})]),
            make_response([('c2', 'set_checklist',
                            {'items': checklist_supported()})]),
            make_response([('c3', 'update_graph',
                            {'graph': graph_v1()})]),
        ]
        for number, cid in enumerate(('c4', 'c5', 'c6', 'c7'), start=4):
            script.append(make_response(
                [(cid, 'record_evidence',
                  {'evidence': evidence_obs('more %d' % number)})]))
        script.append(make_response([('c8', 'submit_report',
                                      {'report': report_v1()})]))
        return script

    def outputs_by_call(self, messages):
        return {item['call_id']: item['output'] for item in messages
                if isinstance(item, dict)
                and item.get('type') == 'function_call_output'}

    def disk_conversation(self):
        raw = (self.ctx.case_dir / 'conversation.json').read_text(
            encoding='utf-8')
        return raw, json.loads(raw)

    def test_old_outputs_trimmed_in_request_only(self):
        self.fake.script = self.eight_turn_script()
        with patch.dict(os.environ, {'AGENT_TRIM_CONTEXT': 'true',
                                     'AGENT_KEEP_FULL_TURNS': '2'}):
            case = agent_loop.run_agent(self.case['id'])
        self.assertEqual(case['status'], 'draft_ready')
        sent = self.fake.calls[-1]['messages']
        kinds = [part['type'] for part in sent[0]['content']]
        self.assertEqual(kinds, ['input_text', 'input_image', 'input_text'])
        outputs = self.outputs_by_call(sent)
        for cid in ('c1', 'c3', 'c4', 'c5'):
            self.assertIn('"trimmed": true', outputs[cid])
        for cid in ('c2', 'c6', 'c7'):
            self.assertNotIn('trimmed', outputs[cid])
        calls = {item['call_id'] for item in sent
                 if isinstance(item, dict)
                 and item.get('type') == 'function_call'}
        for cid in outputs:
            self.assertIn(cid, calls)
        raw, disk = self.disk_conversation()
        self.assertNotIn('"trimmed": true', raw)
        first = json.loads(self.outputs_by_call(disk)['c1'])
        self.assertEqual(first['result']['evidence_id'], 'E1')
        self.assertFalse(case['turns'][0]['trimmed'])
        self.assertTrue(case['turns'][-1]['trimmed'])
        self.assertEqual(case['turns'][-1]['input_items'], len(sent))

    def test_trim_disabled_sends_full_history(self):
        self.fake.script = self.eight_turn_script()
        with patch.dict(os.environ, {'AGENT_TRIM_CONTEXT': 'false'}):
            case = agent_loop.run_agent(self.case['id'])
        sent = self.fake.calls[-1]['messages']
        _raw, disk = self.disk_conversation()
        self.assertEqual(sent, disk[:len(sent)])
        for call in self.fake.calls:
            for output in self.outputs_by_call(call['messages']).values():
                self.assertNotIn('trimmed', output)
        self.assertTrue(all(t['trimmed'] is False
                            for t in case['turns']))

    def test_short_history_never_trims(self):
        self.fake.script = [
            make_response([('c1', 'record_evidence',
                            {'evidence': evidence_obs()})]),
            make_response([('c2', 'set_checklist',
                            {'items': checklist_supported()})]),
            make_response([('c3', 'update_graph',
                            {'graph': graph_v1()})]),
            make_response([('c4', 'submit_report',
                            {'report': report_v1()})]),
        ]
        case = agent_loop.run_agent(self.case['id'])
        self.assertEqual(case['status'], 'draft_ready')
        self.assertTrue(all(t['trimmed'] is False
                            for t in case['turns']))
        sent = self.fake.calls[-1]['messages']
        for output in self.outputs_by_call(sent).values():
            self.assertNotIn('trimmed', output)

    def test_keep_zero_trims_everything_old(self):
        self.fake.script = self.eight_turn_script()
        with patch.dict(os.environ, {'AGENT_TRIM_CONTEXT': 'true',
                                     'AGENT_KEEP_FULL_TURNS': '0'}):
            case = agent_loop.run_agent(self.case['id'])
        sent = self.fake.calls[-1]['messages']
        outputs = self.outputs_by_call(sent)
        for cid in ('c1', 'c3', 'c4', 'c5', 'c6', 'c7'):
            self.assertIn('"trimmed": true', outputs[cid])
        self.assertNotIn('trimmed', outputs['c2'])
        self.assertTrue(case['turns'][-1]['trimmed'])


class ProbeGuardTests(unittest.TestCase):
    def test_previous_response_needs_confirm(self):
        self.assertEqual(live_probe.main(['--previous-response']), 2)

    def test_previous_response_refused_on_ci(self):
        with patch.dict(os.environ, {'CI': '1'}):
            self.assertEqual(live_probe.main(
                ['--confirm', '--previous-response']), 2)

    def test_loop_never_uses_previous_response(self):
        root = Path(__file__).resolve().parents[1]
        source = (root / 'agent' / 'loop.py').read_text(encoding='utf-8')
        self.assertNotIn('previous_response', source)


class TrimProtectionTests(unittest.TestCase):
    def request(self, conversation, call_ids, keep='1'):
        case = {'turns': [{'turn': number + 1, 'call_id': cid}
                          for number, cid in enumerate(call_ids)]}
        with patch.dict(os.environ, {'AGENT_TRIM_CONTEXT': 'true',
                                     'AGENT_KEEP_FULL_TURNS': keep,
                                     'AGENT_TRIM_OUTPUT_CHARS': '300'}):
            return agent_loop._request_messages(conversation, case)

    def outputs_by_call(self, messages):
        return {item['call_id']: item['output'] for item in messages
                if isinstance(item, dict)
                and item.get('type') == 'function_call_output'}

    def test_latest_of_each_protected_tool_stays_full(self):
        tools = [
            ('a0', 'set_checklist',
             {'ok': True,
              'result': {'items': [{'id': 'C1', 'status': 'open'}]}}),
            ('a1', 'submit_report',
             {'ok': True,
              'result': {'report_id': 'r0', 'summary': 'first draft'}}),
            ('a2', 'set_checklist',
             {'ok': True, 'result': {'items': [{'id': 'C1'},
                                              {'id': 'C2'}]}}),
            ('a3', 'record_evidence', big_result('evidence')),
            ('a4', 'submit_report',
             {'ok': True,
              'result': {'report_id': 'r1', 'summary': 'second draft'}}),
            ('a5', 'update_graph', big_result('graph')),
        ]
        conv = [user_item('task')]
        for cid, name, payload in tools:
            conv.append(call_item(cid, name))
            conv.append(output_item(cid, payload))
        sent, trimmed = self.request(
            conv, ['a0', 'a1', 'a2', 'a3', 'a4', 'a5'])
        self.assertTrue(trimmed)
        outputs = self.outputs_by_call(sent)
        for cid in ('a2', 'a4', 'a5'):
            self.assertNotIn('trimmed', outputs[cid])
        for cid in ('a0', 'a1', 'a3'):
            self.assertTrue(json.loads(outputs[cid])['trimmed'])
        old_checklist = json.loads(outputs['a0'])
        self.assertEqual(old_checklist['ids']['checklist_ids'], ['C1'])
        old_report = json.loads(outputs['a1'])
        self.assertEqual(old_report['ids']['report_ids'], ['r0'])


if __name__ == '__main__':
    unittest.main()
