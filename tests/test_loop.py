"""Offline tests for the agentic loop and submit_report. Fake model only."""
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from agent import loop as agent_loop
from agent_kit import client, progress
from agent_kit.errors import ModelResponseError, ModelServiceError
from agent_kit.tools import registry, submit_report
from agent_kit.tools.context import ToolContext, ToolError

ROOT = Path(__file__).resolve().parents[1]


def make_response(calls=(), text='', usage=None, request_id='req-1'):
    tool_calls = []
    output_items = []
    if text:
        output_items.append({'type': 'message', 'content': [
            {'type': 'output_text', 'text': text}]})
    for call_id, name, arguments in calls:
        tool_calls.append(client.ToolCall(call_id=call_id, name=name,
                                          arguments=arguments))
        output_items.append({'type': 'function_call', 'call_id': call_id,
                             'name': name, 'arguments': json.dumps(arguments)})
    return SimpleNamespace(
        text=text, tool_calls=tool_calls, output_items=output_items,
        usage=dict(usage or {'input_tokens': 10, 'output_tokens': 5}),
        request_id=request_id, model='fake-model', status='completed',
        duration_s=0.01, role='agent', http_status=200, attempts=1, raw={})


class FakeModel:
    """Scripted stand-in for client.respond; entries may be responses or
    exceptions to raise."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def __call__(self, **kwargs):
        self.calls.append(kwargs)
        if not self.script:
            raise AssertionError('fake model script exhausted')
        entry = self.script.pop(0)
        if isinstance(entry, Exception):
            raise entry
        return entry


def graph_v1(note='first'):
    return {
        'created_by': 'agent', 'note': note,
        'nodes': [{'id': 'n1', 'labels': []}, {'id': 'n0', 'labels': []}],
        'ground_node': 'n0',
        'components': [
            {'id': 'R1', 'type': 'resistor', 'value': 1000, 'unit': 'ohm',
             'nodes': ['n1', 'n0'], 'evidence_ids': [], 'origin': 'drawn',
             'model': None, 'notes': ''},
        ],
        'assumptions': [], 'uncertainties': [],
    }


def evidence_obs(text='R1 reads 1k'):
    return {'kind': 'image_reading', 'source_image': 'original', 'region': None,
            'observation': text, 'confidence': 'high', 'uncertainty': None}


def checklist_supported(eid='E1'):
    return [{'id': 'C1', 'question': 'Is R1 1k?', 'status': 'supported',
             'evidence_ids': [eid], 'note': ''}]


def report_v1():
    return {
        'summary': 'R1 is a 1k resistor to ground.',
        'analysis_status': 'complete',
        'original': {'graph_version': 1, 'goal_status': 'not_applicable',
                     'sim_ids': []},
        'alternatives': [],
        'findings': [{'id': 'F1', 'claim': 'R1 is 1k to ground.',
                      'kind': 'observed', 'evidence_ids': ['E1'],
                      'sim_ids': [], 'checklist_ids': ['C1']}],
        'assumptions': [],
        'unresolved': [],
    }


class LoopCase(unittest.TestCase):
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
        self.fake = FakeModel([])
        responder = patch.object(client, 'respond', self.fake)
        responder.start()
        self.addCleanup(responder.stop)
        self.case = progress.create('Explain the divider circuit')
        self.ctx = ToolContext(self.case['id'])
        Image.new('RGB', (64, 48), 'white').save(self.ctx.case_dir / 'original.png')

    def fresh_case(self, task='Another task'):
        case = progress.create(task)
        ctx = ToolContext(case['id'])
        Image.new('RGB', (64, 48), 'white').save(ctx.case_dir / 'original.png')
        return case, ctx


class LoopTests(LoopCase):
    def test_full_sequence_to_draft_ready(self):
        self.fake.script = [
            make_response([('call_1', 'record_evidence',
                            {'evidence': evidence_obs()})], request_id='req-1'),
            make_response([('call_2', 'set_checklist',
                            {'items': checklist_supported()})], request_id='req-2'),
            make_response([('call_3', 'update_graph', {'graph': graph_v1()})],
                          request_id='req-3'),
            make_response([('call_4', 'submit_report', {'report': report_v1()})],
                          request_id='req-4'),
        ]
        case = agent_loop.run_agent(self.case['id'])
        self.assertEqual(case['status'], 'draft_ready')
        self.assertEqual(case['report']['graph_version'], 1)
        self.assertEqual(case['findings'], ['R1 is 1k to ground.'])
        self.assertIsNone(case['verification'])
        stored = json.loads((self.ctx.case_dir / 'reports' / 'r1.json')
                            .read_text(encoding='utf-8'))
        self.assertEqual(stored['label'], 'draft: not independently verified')
        self.assertEqual([t['tool'] for t in case['turns']],
                         ['record_evidence', 'set_checklist', 'update_graph',
                          'submit_report'])
        self.assertTrue(all(t['ok'] for t in case['turns']))
        self.assertEqual([t['turn'] for t in case['turns']], [1, 2, 3, 4])
        self.assertEqual(case['turns'][0]['request_id'], 'req-1')
        self.assertEqual(case['turns'][0]['usage'], {'input_tokens': 10,
                                                    'output_tokens': 5})
        self.assertEqual(case['budget'], {'segment': 1, 'limit': 30, 'used': 4})
        first = self.fake.calls[0]
        self.assertEqual(first['role'], 'agent')
        self.assertEqual(first['reasoning_effort'], 'medium')
        self.assertEqual(first['extra_body'], {'parallel_tool_calls': False})
        self.assertEqual(len(first['tool_definitions']), 8)
        self.assertEqual(first['instructions'],
                         agent_loop._instructions())
        opening = first['messages'][0]
        self.assertEqual(opening['role'], 'user')
        kinds = [part['type'] for part in opening['content']]
        self.assertEqual(kinds, ['input_text', 'input_image', 'input_text'])
        self.assertIn('Explain the divider', opening['content'][0]['text'])
        self.assertIn('Limits:', opening['content'][2]['text'])

    def test_turn_records_carry_model_duration_and_usage_totals(self):
        first = make_response(
            [('call_1', 'record_evidence', {'evidence': evidence_obs()})],
            usage={'input_tokens': 10, 'output_tokens': 5,
                   'total_tokens': 15})
        first.duration_s = 1.5
        second = make_response(
            [('call_2', 'request_clarification', {'question': 'Help?', 'options': ['Yes', 'No']})],
            usage={'input_tokens': 20, 'output_tokens': 7,
                   'total_tokens': 27})
        second.duration_s = 2.5
        self.fake.script = [first, second]
        case = agent_loop.run_agent(self.case['id'])
        self.assertEqual(case['status'], 'needs_input')
        self.assertEqual(case['turns'][0]['model'], 'fake-model')
        self.assertEqual(case['turns'][0]['duration_s'], 1.5)
        self.assertEqual(case['turns'][1]['duration_s'], 2.5)
        total = case['usage_total']
        self.assertEqual(total['input_tokens'], 30)
        self.assertEqual(total['output_tokens'], 12)
        self.assertEqual(total['total_tokens'], 42)
        self.assertEqual(total['turns'], 2)
        self.assertAlmostEqual(total['duration_s'], 4.0)

    def test_loop_sets_and_clears_activity(self):
        seen = {}

        def spy(**kwargs):
            if not seen:
                seen.update(
                    progress.load(self.case['id']).get('activity') or {})
            return self.fake(**kwargs)

        self.fake.script = [make_response(
            [('call_1', 'request_clarification', {'question': 'Q?', 'options': ['Yes', 'No']})])]
        with patch.dict(os.environ, {'AGENT_MODEL': ''}):
            with patch.object(client, 'respond', side_effect=spy):
                case = agent_loop.run_agent(self.case['id'])
        self.assertEqual(seen, {'phase': 'investigating', 'turn': 1,
                                'model': None})
        self.assertIsNone(case.get('activity'))

    def test_clarification_pause_and_resume(self):
        registry.dispatch('record_evidence', self.ctx,
                          {'evidence': evidence_obs()})
        registry.dispatch('set_checklist', self.ctx,
                          {'items': checklist_supported()})
        registry.dispatch('update_graph', self.ctx, {'graph': graph_v1()})
        self.fake.script = [make_response(
            [('call_1', 'request_clarification',
              {'question': 'What is the supply?',
               'options': ['5 V', '9 V'], 'checklist_ids': ['C1']})])]
        paused = agent_loop.run_agent(self.case['id'])
        self.assertEqual(paused['status'], 'needs_input')
        self.assertEqual(paused['pending_question']['id'], 'Q1')
        answered = progress.answer_clarification(self.case['id'], 'Q1', 'It is 5 V.')
        self.fake.script = [make_response(
            [('call_2', 'submit_report', {'report': report_v1()})])]
        done = agent_loop.resume_run(self.case['id'])
        self.assertEqual(done['status'], 'draft_ready')
        self.assertIsNone(done['last_answer'])
        self.assertEqual(done['budget']['segment'], 2)
        self.assertEqual(done['budget']['limit'], 15)
        self.assertEqual([t['turn'] for t in done['turns']], [1, 2])
        conversation = json.loads((self.ctx.case_dir / 'conversation.json')
                                  .read_text(encoding='utf-8'))
        answer_msgs = [item for item in conversation
                       if item.get('role') == 'user'
                       and answered['evidence_id'] in json.dumps(item)]
        self.assertEqual(len(answer_msgs), 1)
        self.assertIn('It is 5 V.', json.dumps(answer_msgs[0]))

    def test_transistor_reports_unsupported_without_questions(self):
        graph = graph_v1()
        graph['components'] = [
            {'id': 'RB', 'type': 'resistor', 'value': 100000,
             'unit': 'ohm', 'nodes': ['n1', 'n0'], 'evidence_ids': [],
             'origin': 'drawn', 'model': None, 'notes': ''},
            {'id': 'RC', 'type': 'resistor', 'value': 2200,
             'unit': 'ohm', 'nodes': ['n1', 'n0'], 'evidence_ids': [],
             'origin': 'drawn', 'model': None, 'notes': ''},
        ]
        report = report_v1()
        report['summary'] = (
            'Q1 is an NPN transistor, which Draw2Verify cannot '
            'analyse. Draw2Verify handles resistor networks, RC '
            'circuits, diodes and LEDs with generic models; no OUT '
            'value is given.')
        report['analysis_status'] = 'unsupported'
        report['findings'] = [{'id': 'F1', 'claim': 'Q1 is an '
                                'NPN transistor and is not analysed.',
                                'kind': 'observed', 'evidence_ids': ['E1'],
                                'sim_ids': [], 'checklist_ids': ['C1']}]
        self.fake.script = [
            make_response([('call_1', 'record_evidence',
                            {'evidence': evidence_obs(
                                'Q1 is an NPN transistor; RB reads '
                                '100k, RC reads 2k2')})]),
            make_response([('call_2', 'set_checklist',
                            {'items': [{'id': 'C1', 'question':
                                          'What is OUT?', 'status':
                                          'unresolved', 'evidence_ids': ['E1'],
                                          'note': ''}]})]),
            make_response([('call_3', 'update_graph',
                            {'graph': graph})]),
            make_response([('call_4', 'submit_report',
                            {'report': report})]),
        ]
        case = agent_loop.run_agent(self.case['id'])
        self.assertEqual(case['status'], 'draft_ready')
        self.assertEqual(case['report']['analysis_status'],
                         'unsupported')
        stored = json.loads((self.ctx.case_dir / 'reports' / 'r1.json')
                            .read_text(encoding='utf-8'))
        self.assertEqual(stored['analysis_status'], 'unsupported')
        self.assertNotIn('request_clarification',
                         [t['tool'] for t in case['turns']])
        self.assertTrue(all(f['kind'] == 'observed'
                            for f in stored['findings']))

    def test_resume_blocked_until_answered(self):
        self.fake.script = [make_response(
            [('call_1', 'request_clarification', {'question': 'Which supply?', 'options': ['Yes', 'No']})])]
        agent_loop.run_agent(self.case['id'])
        with self.assertRaises(ValueError):
            agent_loop.resume_run(self.case['id'])
        case = progress.load(self.case['id'])
        case['status'] = 'draft_ready'
        progress.save(case)
        with self.assertRaises(ValueError):
            agent_loop.resume_run(self.case['id'])

    def test_entry_guards(self):
        with self.assertRaises(ValueError):
            agent_loop.resume_run(self.case['id'])
        self.fake.script = [make_response(
            [('call_1', 'request_clarification', {'question': 'Q?', 'options': ['Yes', 'No']})])]
        agent_loop.run_agent(self.case['id'])
        with self.assertRaises(ValueError):
            agent_loop.run_agent(self.case['id'])
        case, _ = self.fresh_case(task='')
        case['status'] = 'paused'
        progress.save(case)
        with self.assertRaises(ValueError):
            agent_loop.resume_run(case['id'])

    def test_second_tool_call_not_executed(self):
        self.fake.script = [
            make_response([('call_1', 'record_evidence',
                            {'evidence': evidence_obs()}),
                           ('call_2', 'set_checklist',
                            {'items': checklist_supported()})]),
            make_response([('call_3', 'request_clarification',
                            {'question': 'Done?', 'options': ['Yes', 'No']})]),
        ]
        case = agent_loop.run_agent(self.case['id'])
        self.assertEqual(case['status'], 'needs_input')
        self.assertTrue((self.ctx.case_dir / 'evidence' / 'E1.json').is_file())
        self.assertFalse((self.ctx.case_dir / 'evidence' / 'E2.json').exists())
        self.assertEqual(progress.load(self.case['id'])['checklist'], [])
        conversation = json.loads((self.ctx.case_dir / 'conversation.json')
                                  .read_text(encoding='utf-8'))
        skipped = [item for item in conversation
                   if item.get('type') == 'function_call_output'
                   and item.get('call_id') == 'call_2']
        self.assertEqual(len(skipped), 1)
        self.assertIn('not executed: one tool per turn',
                      json.dumps(skipped[0]))
        self.assertEqual([t['tool'] for t in case['turns']],
                         ['record_evidence', 'request_clarification'])

    def test_tool_error_returns_to_model_and_continues(self):
        bad = graph_v1()
        del bad['nodes']
        self.fake.script = [
            make_response([('call_1', 'update_graph', {'graph': bad})]),
            make_response([('call_2', 'request_clarification',
                            {'question': 'Help?', 'options': ['Yes', 'No']})]),
        ]
        case = agent_loop.run_agent(self.case['id'])
        self.assertEqual(case['status'], 'needs_input')
        self.assertFalse(case['turns'][0]['ok'])
        self.assertTrue(case['turns'][1]['ok'])
        conversation = json.loads((self.ctx.case_dir / 'conversation.json')
                                  .read_text(encoding='utf-8'))
        first_out = json.loads([item for item in conversation
                                if item.get('type') == 'function_call_output'
                                and item.get('call_id') == 'call_1'][0]['output'])
        self.assertFalse(first_out['ok'])
        self.assertIn('error', first_out)

    def test_api_error_pauses_keeping_progress(self):
        for exc in (ModelServiceError('busy', status_code=503, retryable=True),
                    ModelResponseError('bad shape')):
            with self.subTest(exc=type(exc).__name__):
                case, ctx = self.fresh_case()
                self.fake.script = [
                    make_response([('call_1', 'record_evidence',
                                    {'evidence': evidence_obs()})]),
                    exc,
                ]
                paused = agent_loop.run_agent(case['id'])
                self.assertEqual(paused['status'], 'paused')
                self.assertEqual(paused['pause_reason'], 'api_error')
                self.assertTrue((ctx.case_dir / 'evidence' / 'E1.json').is_file())
                self.assertFalse((ctx.case_dir / 'reports').exists())
                self.assertIsNone(paused.get('report'))
                self.assertEqual(len(paused['turns']), 1)

    def test_output_limit_retry_then_success(self):
        self.fake.script = [
            ModelResponseError(
                'Model response incomplete: max_output_tokens'),
            make_response([('call_1', 'request_clarification',
                            {'question': 'Help?', 'options': ['Yes', 'No']})]),
        ]
        case = agent_loop.run_agent(self.case['id'])
        self.assertEqual(case['status'], 'needs_input')
        self.assertEqual(len(case['turns']), 1)
        self.assertTrue(case['turns'][0]['output_retry'])
        self.assertEqual(self.fake.calls[0]['max_output_tokens'], 16000)
        self.assertEqual(self.fake.calls[1]['max_output_tokens'], 32000)

    def test_output_limit_retry_twice_pauses(self):
        self.fake.script = [
            ModelResponseError(
                'Model response incomplete: max_output_tokens'),
            ModelResponseError(
                'Model response incomplete: max_output_tokens'),
        ]
        case = agent_loop.run_agent(self.case['id'])
        self.assertEqual(case['status'], 'paused')
        self.assertEqual(case['pause_reason'], 'api_error')
        self.assertEqual(len(case['turns']), 0)
        self.assertEqual([call['max_output_tokens']
                          for call in self.fake.calls], [16000, 32000])

    def test_crash_recovery_does_not_reexecute(self):
        registry.dispatch('record_evidence', self.ctx,
                          {'evidence': evidence_obs()})
        arguments = {'evidence': evidence_obs('second reading')}
        conversation = [
            {'role': 'user', 'content': [{'type': 'input_text', 'text': 'x'}]},
            {'type': 'function_call', 'call_id': 'call_zzz',
             'name': 'record_evidence', 'arguments': json.dumps(arguments)},
        ]
        (self.ctx.case_dir / 'conversation.json').write_text(
            json.dumps(conversation), encoding='utf-8')
        calls_dir = self.ctx.case_dir / 'calls'
        calls_dir.mkdir(exist_ok=True)
        saved_output = {'ok': True, 'result': {'evidence_id': 'E1',
                                               'sha256': 'abc'}}
        (calls_dir / 'call_zzz.json').write_text(json.dumps(saved_output),
                                                 encoding='utf-8')
        case = progress.load(self.case['id'])
        case['status'] = 'paused'
        progress.save(case)
        executed = []
        real_dispatch = registry.dispatch

        def counting(name, ctx, arguments, call_id=None):
            executed.append(name)
            return real_dispatch(name, ctx, arguments, call_id)

        self.fake.script = [make_response(
            [('call_9', 'request_clarification', {'question': 'Go on?', 'options': ['Yes', 'No']})])]
        with patch.object(registry, 'dispatch', side_effect=counting):
            resumed = agent_loop.resume_run(self.case['id'])
        self.assertEqual(resumed['status'], 'needs_input')
        self.assertNotIn('record_evidence', executed)
        self.assertFalse((self.ctx.case_dir / 'evidence' / 'E2.json').exists())
        conversation = json.loads((self.ctx.case_dir / 'conversation.json')
                                  .read_text(encoding='utf-8'))
        filled = [item for item in conversation
                  if item.get('call_id') == 'call_zzz'
                  and item.get('type') == 'function_call_output']
        self.assertEqual(len(filled), 1)
        self.assertEqual(json.loads(filled[0]['output']), saved_output)

    def test_crash_recovery_executes_missing_call_once(self):
        conversation = [
            {'role': 'user', 'content': [{'type': 'input_text', 'text': 'x'}]},
            {'type': 'function_call', 'call_id': 'call_new',
             'name': 'record_evidence',
             'arguments': json.dumps({'evidence': evidence_obs()})},
        ]
        (self.ctx.case_dir / 'conversation.json').write_text(
            json.dumps(conversation), encoding='utf-8')
        case = progress.load(self.case['id'])
        case['status'] = 'paused'
        progress.save(case)
        executed = []
        real_dispatch = registry.dispatch

        def counting(name, ctx, arguments, call_id=None):
            executed.append(name)
            return real_dispatch(name, ctx, arguments, call_id)

        self.fake.script = [make_response(
            [('call_9', 'request_clarification', {'question': 'Go on?', 'options': ['Yes', 'No']})])]
        with patch.object(registry, 'dispatch', side_effect=counting):
            agent_loop.resume_run(self.case['id'])
        self.assertEqual(executed.count('record_evidence'), 1)
        self.assertTrue((self.ctx.case_dir / 'evidence' / 'E1.json').is_file())

    def test_turn_budget_pauses_with_no_report(self):
        with patch.dict(os.environ, {'MAX_AGENT_TURNS': '2'}):
            self.fake.script = [
                make_response([('call_1', 'record_evidence',
                                {'evidence': evidence_obs('one')})]),
                make_response([('call_2', 'record_evidence',
                                {'evidence': evidence_obs('two')})]),
                make_response([('call_3', 'submit_report',
                                {'report': report_v1()})]),
            ]
            paused = agent_loop.run_agent(self.case['id'])
        self.assertEqual(paused['status'], 'paused')
        self.assertEqual(paused['pause_reason'], 'turn_budget')
        self.assertEqual(paused['budget'], {'segment': 1, 'limit': 2, 'used': 2})
        self.assertEqual(len(self.fake.calls), 2)
        self.assertIsNone(paused.get('report'))
        self.assertFalse((self.ctx.case_dir / 'reports').exists())

    def test_three_no_tool_replies_pause(self):
        self.fake.script = [make_response(text='thinking %d' % n)
                            for n in range(3)]
        paused = agent_loop.run_agent(self.case['id'])
        self.assertEqual(paused['status'], 'paused')
        self.assertEqual(paused['pause_reason'], 'no_tool_call')
        self.assertIsNone(paused.get('report'))
        self.assertEqual(len(paused['turns']), 3)
        self.assertTrue(all(t['tool'] is None for t in paused['turns']))
        conversation = json.loads((self.ctx.case_dir / 'conversation.json')
                                  .read_text(encoding='utf-8'))
        nudges = [item for item in conversation
                  if json.dumps(item).count('Reply with exactly one tool call.')]
        self.assertEqual(len(nudges), 3)

    def test_unexpected_error_marks_execution_failed(self):
        self.fake.script = [make_response(
            [('call_1', 'record_evidence', {'evidence': evidence_obs()})])]
        with patch('agent_kit.tools.record_evidence.run',
                   side_effect=RuntimeError('boom')):
            with self.assertRaises(RuntimeError):
                agent_loop.run_agent(self.case['id'])
        self.assertEqual(progress.load(self.case['id'])['status'],
                         'execution_failed')

    def test_unknown_tool_answered_not_executed(self):
        self.fake.script = [
            make_response([('call_1', 'teleport', {'x': 1})]),
            make_response([('call_2', 'request_clarification',
                            {'question': 'Help?', 'options': ['Yes', 'No']})]),
        ]
        case = agent_loop.run_agent(self.case['id'])
        self.assertEqual(case['status'], 'needs_input')
        self.assertFalse(case['turns'][0]['ok'])
        conversation = json.loads((self.ctx.case_dir / 'conversation.json')
                                  .read_text(encoding='utf-8'))
        first_out = json.loads([item for item in conversation
                                if item.get('type') == 'function_call_output'
                                and item.get('call_id') == 'call_1'][0]['output'])
        self.assertEqual(first_out['error'], 'unknown_tool')

    def test_definitions_lists_eight_tools(self):
        self.assertEqual([item['name'] for item in registry.definitions()],
                         ['inspect_image', 'record_evidence', 'update_graph',
                          'set_checklist', 'request_clarification',
                          'run_simulation', 'test_alternative',
                          'submit_report'])

    def test_loop_never_imports_evaluation(self):
        self.fake.script = [make_response(
            [('call_1', 'request_clarification', {'question': 'Q?', 'options': ['Yes', 'No']})])]
        before = set(sys.modules)
        agent_loop.run_agent(self.case['id'])
        leaked = {name for name in set(sys.modules) - before
                  if name == 'evaluation' or name.startswith('evaluation.')}
        self.assertEqual(leaked, set())
        pattern = re.compile(r'^\s*(import|from)\s+evaluation\b', re.MULTILINE)
        checked = [ROOT / 'agent' / 'loop.py']
        checked.extend(sorted((ROOT / 'agent_kit' / 'tools').glob('*.py')))
        for path in checked:
            self.assertIsNone(pattern.search(path.read_text(encoding='utf-8')),
                              path.name)
        self.assertNotIn('ground_truth', (ROOT / 'agent' / 'loop.py')
                         .read_text(encoding='utf-8'))

    def test_function_call_output_item_holds_json_string(self):
        self.fake.script = [
            make_response([('call_1', 'record_evidence',
                            {'evidence': evidence_obs()}),
                           ('call_2', 'set_checklist',
                            {'items': checklist_supported()})]),
            make_response([('call_3', 'request_clarification',
                            {'question': 'Help?', 'options': ['Yes', 'No']})]),
        ]
        case = agent_loop.run_agent(self.case['id'])
        self.assertEqual(case['status'], 'needs_input')
        conversation = json.loads((self.ctx.case_dir / 'conversation.json')
                                  .read_text(encoding='utf-8'))
        outputs = {item['call_id']: item['output']
                   for item in conversation
                   if item.get('type') == 'function_call_output'}
        for call_id in ('call_1', 'call_2', 'call_3'):
            self.assertIsInstance(outputs[call_id], str)
            saved = json.loads((self.ctx.case_dir / 'calls' / f'{call_id}.json')
                                   .read_text(encoding='utf-8'))
            self.assertIsInstance(saved, dict)
            self.assertEqual(json.loads(outputs[call_id]), saved)
        self.assertIn('not executed: one tool per turn', outputs['call_2'])

    def test_reconciled_output_item_holds_json_string(self):
        conversation = [
            {'role': 'user', 'content': [{'type': 'input_text', 'text': 'x'}]},
            {'type': 'function_call', 'call_id': 'call_r',
             'name': 'record_evidence',
             'arguments': json.dumps({'evidence': evidence_obs()})},
        ]
        (self.ctx.case_dir / 'conversation.json').write_text(
            json.dumps(conversation), encoding='utf-8')
        case = progress.load(self.case['id'])
        case['status'] = 'paused'
        progress.save(case)
        self.fake.script = [make_response(
            [('call_9', 'request_clarification', {'question': 'Go on?', 'options': ['Yes', 'No']})])]
        resumed = agent_loop.resume_run(self.case['id'])
        self.assertEqual(resumed['status'], 'needs_input')
        conversation = json.loads((self.ctx.case_dir / 'conversation.json')
                                  .read_text(encoding='utf-8'))
        filled = [item for item in conversation
                  if item.get('call_id') == 'call_r'
                  and item.get('type') == 'function_call_output']
        self.assertEqual(len(filled), 1)
        self.assertIsInstance(filled[0]['output'], str)
        saved = json.loads((self.ctx.case_dir / 'calls' / 'call_r.json')
                           .read_text(encoding='utf-8'))
        self.assertEqual(json.loads(filled[0]['output']), saved)


class ToolModelErrorTests(LoopCase):
    def test_tool_cutoff_returns_error_and_continues(self):
        cutoff = ModelResponseError(
            'Model response incomplete: max_output_tokens')
        self.fake.script = [
            make_response([('call_1', 'inspect_image',
                            {'question': 'What is R1?'})]),
            cutoff, cutoff,
            make_response(), make_response(), make_response(),
        ]
        case = agent_loop.run_agent(self.case['id'])
        self.assertEqual(case['status'], 'paused')
        self.assertEqual(case['pause_reason'], 'no_tool_call')
        output = json.loads((self.ctx.case_dir / 'calls' / 'call_1.json')
                            .read_text(encoding='utf-8'))
        self.assertEqual(output, {
            'ok': False, 'error': 'model_reply_incomplete',
            'message': 'The image reader could not finish its answer. Try '
                       'a smaller region, a simpler question, or ask the '
                       'user.'})

    def test_tool_service_error_pauses_and_resumes(self):
        self.fake.script = [
            make_response([('call_1', 'inspect_image',
                            {'question': 'What is R1?'})]),
            ModelServiceError('down', status_code=503, retryable=True),
        ]
        paused = agent_loop.run_agent(self.case['id'])
        self.assertEqual(paused['status'], 'paused')
        self.assertEqual(paused['pause_reason'], 'api_error')
        self.assertFalse((self.ctx.case_dir / 'calls' / 'call_1.json')
                         .is_file())
        reading = {'observation': 'R1 reads 1k.', 'confidence': 'high',
                   'uncertainty': None}
        self.fake.script = [make_response(text=json.dumps(reading)),
                            make_response(), make_response(),
                            make_response()]
        resumed = agent_loop.resume_run(self.case['id'])
        self.assertEqual(resumed['status'], 'paused')
        self.assertEqual(resumed['pause_reason'], 'no_tool_call')
        self.assertTrue((self.ctx.case_dir / 'evidence' / 'E1.json')
                        .is_file())


class ReportCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = patch.object(progress, 'RUNS', Path(self.tmp.name))
        runs.start()
        self.addCleanup(runs.stop)
        self.case = progress.create('Explain the divider circuit')
        self.ctx = ToolContext(self.case['id'])

    def setup_valid(self):
        registry.dispatch('record_evidence', self.ctx,
                          {'evidence': evidence_obs()})
        registry.dispatch('set_checklist', self.ctx,
                          {'items': checklist_supported()})
        registry.dispatch('update_graph', self.ctx, {'graph': graph_v1()})

    def craft_sim(self, sid, status='completed', graph_version=1, stale=False):
        sim_dir = self.ctx.resolve('simulations', sid)
        sim_dir.mkdir(parents=True, exist_ok=True)
        (sim_dir / 'result.json').write_text(json.dumps(
            {'sim_id': sid, 'status': status, 'graph_version': graph_version}),
            encoding='utf-8')
        case = progress.load(self.case['id'])
        case.setdefault('simulations', []).append(
            {'sim_id': sid, 'graph_version': graph_version, 'type': 'op',
             'status': status, 'stale': stale})
        progress.save(case)

    def submit(self, report):
        return registry.dispatch('submit_report', self.ctx, {'report': report})


class SubmitReportTests(ReportCase):
    def test_rejects_open_checklist(self):
        self.setup_valid()
        registry.dispatch('set_checklist', self.ctx, {'items': [
            {'id': 'C1', 'question': 'Is R1 1k?', 'status': 'open',
             'evidence_ids': [], 'note': ''}]})
        with self.assertRaises(ToolError) as raised:
            self.submit(report_v1())
        self.assertIn('still open', str(raised.exception))

    def test_rejects_unknown_evidence(self):
        self.setup_valid()
        report = report_v1()
        report['findings'][0]['evidence_ids'] = ['E9']
        with self.assertRaises(ToolError) as raised:
            self.submit(report)
        self.assertIn("unknown evidence 'E9'", str(raised.exception))

    def test_rejects_bad_sims(self):
        self.setup_valid()
        report = report_v1()
        report['findings'][0]['kind'] = 'measured'
        report['findings'][0]['sim_ids'] = ['nosuchsim']
        with self.assertRaises(ToolError) as raised:
            self.submit(report)
        self.assertIn("unknown sim 'nosuchsim'", str(raised.exception))
        self.craft_sim('failedsim01', status='failed')
        report['findings'][0]['sim_ids'] = ['failedsim01']
        with self.assertRaises(ToolError) as raised:
            self.submit(report)
        self.assertIn('not completed', str(raised.exception))
        self.craft_sim('stalesim02', stale=True)
        report['findings'][0]['sim_ids'] = ['stalesim02']
        with self.assertRaises(ToolError) as raised:
            self.submit(report)
        self.assertIn('stale', str(raised.exception))
        self.craft_sim('othersim03', graph_version=99)
        report['findings'][0]['sim_ids'] = ['othersim03']
        with self.assertRaises(ToolError) as raised:
            self.submit(report)
        self.assertIn('outside this report', str(raised.exception))

    def test_rejects_measured_without_sim(self):
        self.setup_valid()
        report = report_v1()
        report['findings'][0]['kind'] = 'measured'
        with self.assertRaises(ToolError) as raised:
            self.submit(report)
        self.assertIn('requires a sim_id', str(raised.exception))

    def test_rejects_uncovered_checklist_item(self):
        self.setup_valid()
        registry.dispatch('set_checklist', self.ctx, {'items':
            checklist_supported() + [
                {'id': 'C2', 'question': 'Anything else?', 'status': 'supported',
                 'evidence_ids': ['E1'], 'note': ''}]})
        with self.assertRaises(ToolError) as raised:
            self.submit(report_v1())
        self.assertIn('neither cited', str(raised.exception))

    def test_rejects_empty_findings(self):
        self.setup_valid()
        report = report_v1()
        report['findings'] = []
        with self.assertRaises(ToolError):
            self.submit(report)
        with self.assertRaises(ToolError) as raised:
            submit_report.run(self.ctx, report)
        self.assertIn('non-empty', str(raised.exception))

    def test_rejects_stale_or_missing_graph(self):
        self.setup_valid()
        second = graph_v1(note='v2')
        registry.dispatch('update_graph', self.ctx, {'graph': second})
        with self.assertRaises(ToolError) as raised:
            self.submit(report_v1())
        self.assertIn('stale', str(raised.exception))
        report = report_v1()
        report['original']['graph_version'] = 99
        with self.assertRaises(ToolError) as raised:
            self.submit(report)
        self.assertIn('not saved', str(raised.exception))

    def test_lists_all_problems(self):
        self.setup_valid()
        registry.dispatch('set_checklist', self.ctx, {'items': [
            {'id': 'C1', 'question': 'Is R1 1k?', 'status': 'open',
             'evidence_ids': [], 'note': ''}]})
        report = report_v1()
        report['findings'][0]['kind'] = 'measured'
        report['findings'][0]['evidence_ids'] = ['E9']
        with self.assertRaises(ToolError) as raised:
            self.submit(report)
        message = str(raised.exception)
        for token in ('still open', "unknown evidence 'E9'", 'requires a sim_id'):
            self.assertIn(token, message)
        self.assertFalse((self.ctx.case_dir / 'reports').exists())

    def test_success_labells_draft_never_verified(self):
        self.setup_valid()
        self.craft_sim('goodsim04')
        report = report_v1()
        report['findings'][0]['kind'] = 'measured'
        report['findings'][0]['sim_ids'] = ['goodsim04']
        result = self.submit(report)
        self.assertEqual(result['status'], 'draft_ready')
        first = (self.ctx.case_dir / 'reports' / 'r1.json').read_bytes()
        self.assertEqual(json.loads(first)['label'],
                         'draft: not independently verified')
        case = progress.load(self.case['id'])
        self.assertEqual(case['report'],
                         {'id': 'r1', 'path': 'reports/r1.json',
                          'graph_version': 1, 'analysis_status': 'complete'})
        self.assertEqual(case['findings'], ['R1 is 1k to ground.'])
        self.assertEqual(case['status'], 'draft_ready')
        self.assertIsNone(case.get('verification'))
        self.submit(report)
        self.assertTrue((self.ctx.case_dir / 'reports' / 'r2.json').is_file())
        self.assertEqual((self.ctx.case_dir / 'reports' / 'r1.json').read_bytes(),
                         first)


class LoopStopTests(LoopCase):
    def test_stop_before_first_call_pauses_without_model_calls(self):
        case = progress.load(self.case['id'])
        case['stop_requested'] = True
        progress.save(case)
        self.fake.script = [make_response(
            [('c1', 'request_clarification', {'question': 'Q?', 'options': ['Yes', 'No']})])]
        paused = agent_loop.run_agent(self.case['id'])
        self.assertEqual(paused['status'], 'paused')
        self.assertEqual(paused['pause_reason'], 'stopped_by_user')
        self.assertEqual(self.fake.calls, [])
        self.assertFalse(paused.get('turns'))
        self.assertFalse(
            progress.load(self.case['id']).get('stop_requested'))

    def test_stop_between_turns_pauses(self):
        inner = self.fake

        def respond(**kwargs):
            out = inner(**kwargs)
            if len(inner.calls) == 1:
                hit = progress.load(self.case['id'])
                hit['stop_requested'] = True
                progress.save(hit)
            return out

        self.fake.script = [
            make_response([('c1', 'record_evidence',
                            {'evidence': evidence_obs()})]),
            make_response([('c2', 'request_clarification',
                            {'question': 'Q?', 'options': ['Yes', 'No']})]),
        ]
        with patch.object(client, 'respond', respond):
            paused = agent_loop.run_agent(self.case['id'])
        self.assertEqual(paused['status'], 'paused')
        self.assertEqual(paused['pause_reason'], 'stopped_by_user')
        self.assertEqual(len(paused['turns']), 1)
        self.assertEqual(len(self.fake.calls), 1)
        self.assertFalse(
            progress.load(self.case['id']).get('stop_requested'))

    def test_resume_after_stop_continues(self):
        case = progress.load(self.case['id'])
        case['stop_requested'] = True
        progress.save(case)
        paused = agent_loop.run_agent(self.case['id'])
        self.assertEqual(paused['pause_reason'], 'stopped_by_user')
        self.fake.script = [make_response(
            [('c1', 'request_clarification', {'question': 'Q?', 'options': ['Yes', 'No']})])]
        done = agent_loop.resume_run(self.case['id'])
        self.assertEqual(done['status'], 'needs_input')
        self.assertEqual(len(self.fake.calls), 1)


if __name__ == '__main__':
    unittest.main()
