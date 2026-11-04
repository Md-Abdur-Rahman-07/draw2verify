"""Offline tests for the case tools. No network; runtime folder is temporary."""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_kit import graph as graphlib
from agent_kit import progress
from agent_kit.client import build_function_tools
from agent_kit.tools import registry
from agent_kit.tools.context import ToolContext, ToolError
from agent import loop as agent_loop
from simulation import models as devmodels


def make_evidence(**overrides):
    data = {'kind': 'image_reading', 'source_image': 'original', 'region': None,
            'observation': 'R1 reads 3.3k', 'confidence': 'high',
            'uncertainty': None}
    data.update(overrides)
    return data


def make_graph(**overrides):
    graph = {
        'created_by': 'agent',
        'note': 'first draft',
        'nodes': [{'id': 'n1', 'labels': ['+5 V']},
                  {'id': 'n0', 'labels': ['GND']}],
        'ground_node': 'n0',
        'components': [
            {'id': 'R1', 'type': 'resistor', 'value': 3.3, 'unit': 'kohm',
             'nodes': ['n1', 'n0'], 'evidence_ids': [], 'origin': 'drawn',
             'model': None, 'notes': ''},
        ],
        'assumptions': [],
        'uncertainties': [],
    }
    graph.update(overrides)
    return graph


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = patch.object(progress, 'RUNS', Path(self.tmp.name))
        runs.start()
        self.addCleanup(runs.stop)
        self.case = progress.create('Explain the divider')
        self.ctx = ToolContext(self.case['id'])

    def dispatch(self, name, arguments, call_id=None):
        return registry.dispatch(name, self.ctx, arguments, call_id=call_id)

    def graphs_dir(self):
        return self.ctx.case_dir / 'graphs'

    def test_graph_v1_then_v2(self):
        first = self.dispatch('record_evidence', {'evidence': make_evidence()})
        graph = make_graph()
        graph['components'][0]['evidence_ids'] = [first['evidence_id']]
        result = self.dispatch('update_graph', {'graph': graph}, call_id='c1')
        self.assertEqual(result, {'version': 1, 'simulation_blockers': [],
                                  'warnings': []})
        saved = json.loads((self.graphs_dir() / 'v1.json').read_text())
        self.assertEqual(saved['version'], 1)
        self.assertIsNone(saved['parent_version'])
        second = make_graph(note='second draft')
        result = self.dispatch('update_graph', {'graph': second}, call_id='c2')
        self.assertEqual(result['version'], 2)
        saved = json.loads((self.graphs_dir() / 'v2.json').read_text())
        self.assertEqual(saved['parent_version'], 1)
        case = progress.load(self.case['id'])
        self.assertEqual(case['versions'], [1, 2])
        self.assertEqual(case['current_version'], 2)

    def test_model_sent_version_ignored(self):
        graph = make_graph(version=99, parent_version=98)
        result = self.dispatch('update_graph', {'graph': graph})
        self.assertEqual(result['version'], 1)
        self.assertTrue(any('ignored' in warning for warning in result['warnings']))
        saved = json.loads((self.graphs_dir() / 'v1.json').read_text())
        self.assertEqual((saved['version'], saved['parent_version']), (1, None))

    def test_invalid_graph_lists_all_problems_and_saves_nothing(self):
        graph = make_graph(components=[
            {'id': 'R1', 'type': 'resistor', 'value': 100, 'unit': 'F',
             'nodes': ['n1', 'n0'], 'evidence_ids': ['E99'], 'origin': 'drawn',
             'model': None, 'notes': ''},
            {'id': 'R1', 'type': 'resistor', 'value': 10, 'unit': 'ohm',
             'nodes': ['n1', 'nope'], 'evidence_ids': [], 'origin': 'drawn',
             'model': None, 'notes': ''},
            {'id': 'V1', 'type': 'voltage_source', 'value': 5, 'unit': 'V',
             'nodes': ['n1', 'n0'], 'evidence_ids': [], 'origin': 'assumed',
             'model': None, 'notes': ''},
        ])
        with self.assertRaises(ToolError) as raised:
            self.dispatch('update_graph', {'graph': graph})
        message = str(raised.exception)
        for token in ("duplicate component id 'R1'",
                      "references unknown node 'nope'",
                      "unit 'F' invalid for type 'resistor'",
                      "origin 'assumed' but no assumption references it",
                      "unknown evidence 'E99'"):
            self.assertIn(token, message)
        self.assertFalse(self.graphs_dir().exists())
        self.assertEqual(progress.load(self.case['id'])['versions'], [])

    def test_schema_violation_rejected(self):
        graph = make_graph()
        graph['components'][0]['type'] = 'transistor'
        with self.assertRaises(ToolError) as raised:
            self.dispatch('update_graph', {'graph': graph})
        self.assertIn('transistor', str(raised.exception))
        self.assertFalse(self.graphs_dir().exists())

    def test_simulation_blockers_reported(self):
        graph = make_graph(
            ground_node=None,
            components=[{'id': 'R1', 'type': 'resistor', 'value': None,
                         'unit': 'ohm', 'nodes': ['n1', None],
                         'evidence_ids': [], 'origin': 'drawn',
                         'model': None, 'notes': ''}],
            uncertainties=[{'id': 'U1', 'text': 'trace unclear',
                            'blocks_simulation': True, 'evidence_ids': []}])
        result = self.dispatch('update_graph', {'graph': graph})
        self.assertEqual(result['version'], 1)
        self.assertEqual(len(result['simulation_blockers']), 5)
        joined = '\n'.join(result['simulation_blockers'])
        for token in ('no ground node', 'unresolved (null)', 'has no value',
                      "uncertainty 'U1' blocks simulation",
                      "node 'n0' is unconnected"):
            self.assertIn(token, joined)

    def test_older_results_marked_stale(self):
        self.dispatch('update_graph', {'graph': make_graph()})
        case = progress.load(self.case['id'])
        case['simulations'] = [{'id': 's1', 'graph_version': 1, 'stale': False}]
        case['verification'] = {'graph_version': 1, 'status': 'checked',
                                'stale': False}
        progress.save(case)
        self.dispatch('update_graph', {'graph': make_graph(note='v2')})
        case = progress.load(self.case['id'])
        self.assertEqual(case['stale_versions'], [1])
        self.assertTrue(case['simulations'][0]['stale'])
        self.assertTrue(case['verification']['stale'])
        self.assertTrue((self.graphs_dir() / 'v1.json').exists())

    def test_evidence_immutable_and_hashed(self):
        first = self.dispatch('record_evidence', {'evidence': make_evidence()})
        self.assertEqual(first['evidence_id'], 'E1')
        path = self.ctx.case_dir / 'evidence' / 'E1.json'
        content = path.read_bytes()
        self.assertEqual(hashlib.sha256(content).hexdigest(), first['sha256'])
        second = self.dispatch('record_evidence',
                               {'evidence': make_evidence(region=[0, 0, 0.5, 0.5])})
        self.assertEqual(second['evidence_id'], 'E2')
        self.assertEqual(path.read_bytes(), content)
        with self.assertRaises(ToolError):
            self.dispatch('record_evidence',
                           {'evidence': make_evidence(region=[0.9, 0.9, 0.1, 0.1])})
        self.assertFalse((self.ctx.case_dir / 'evidence' / 'E3.json').exists())

    def test_checklist_supported_requires_evidence(self):
        items = [{'id': 'C1', 'question': 'Is R1 3.3k?', 'status': 'supported',
                  'evidence_ids': [], 'note': ''}]
        with self.assertRaises(ToolError) as raised:
            self.dispatch('set_checklist', {'items': items})
        self.assertIn('at least one evidence_id', str(raised.exception))
        items[0]['evidence_ids'] = ['E9']
        with self.assertRaises(ToolError) as raised:
            self.dispatch('set_checklist', {'items': items})
        self.assertIn("unknown evidence 'E9'", str(raised.exception))
        first = self.dispatch('record_evidence', {'evidence': make_evidence()})
        items[0]['evidence_ids'] = [first['evidence_id']]
        result = self.dispatch('set_checklist', {'items': copy.deepcopy(items)})
        self.assertEqual(result, {'checklist': items})
        self.assertEqual(progress.load(self.case['id'])['checklist'], items)

    def test_clarification_roundtrip(self):
        self.dispatch('set_checklist', {'items': [
            {'id': 'C1', 'question': 'Supply value?', 'status': 'needs_user',
             'evidence_ids': [], 'note': ''}]})
        result = self.dispatch('request_clarification',
                               {'question': 'What is the supply voltage?',
                                'options': ['5 V', '3.3 V'],
                                'checklist_ids': ['C1']})
        self.assertEqual(result, {'question_id': 'Q1', 'status': 'needs_input'})
        case = progress.load(self.case['id'])
        self.assertEqual(case['status'], 'needs_input')
        self.assertEqual(case['pending_question']['id'], 'Q1')
        answered = progress.answer_clarification(self.case['id'], 'Q1', 'It is 5 V.')
        self.assertEqual(answered['question_id'], 'Q1')
        stored = json.loads((self.ctx.case_dir / 'evidence'
                             / f"{answered['evidence_id']}.json").read_text())
        self.assertEqual(stored['kind'], 'user_answer')
        self.assertEqual(stored['observation'], 'It is 5 V.')
        case = progress.load(self.case['id'])
        self.assertIsNone(case['pending_question'])
        self.assertEqual(case['status'], 'needs_input')
        with self.assertRaises(ValueError):
            progress.answer_clarification(self.case['id'], 'Q1', 'again')

    def test_clarification_rejects_long_question(self):
        with self.assertRaises(ToolError) as raised:
            self.dispatch('request_clarification',
                          {'question': 'What? ' + 'x' * 300,
                           'options': ['Yes', 'No']})
        self.assertEqual(raised.exception.code, 'invalid_question')
        self.assertEqual(raised.exception.message,
                         'Ask ONE short question (max 300 characters) with '
                         '2-5 short options. A confirmation list may follow a '
                         'colon. Ask the next question after the user answers.')

    def test_clarification_allows_300_characters(self):
        result = self.dispatch(
            'request_clarification',
            {'question': 'Q?' + 'x' * 298,
             'options': ['Yes', 'No']})
        self.assertEqual(result,
                         {'question_id': 'Q1', 'status': 'needs_input'})

    def test_clarification_allows_confirmation_list(self):
        result = self.dispatch(
            'request_clarification',
            {'question': 'Please confirm what I read: R1 = 1 k\u03a9, '
                         'C1 = 100 nF?, R2 = 10 k\u03a9?, C2 = 10 nF?',
             'options': ['All correct',
                         'Some are wrong (type the right values)']})
        self.assertEqual(result,
                         {'question_id': 'Q1', 'status': 'needs_input'})

    def test_third_question_refused(self):
        for number in (1, 2):
            result = self.dispatch(
                'request_clarification',
                {'question': 'Confirm reading %d?' % number,
                 'options': ['Yes', 'No']})
            self.assertEqual(result['question_id'], 'Q%d' % number)
            progress.answer_clarification(self.case['id'],
                                          'Q%d' % number, 'Yes')
        with self.assertRaises(ToolError) as raised:
            self.dispatch('request_clarification',
                          {'question': 'One more?',
                           'options': ['Yes', 'No']})
        self.assertEqual(raised.exception.code, 'too_many_questions')
        self.assertIn('Use a stated default and continue',
                      raised.exception.message)

    def test_clarification_rejects_multi_part_question(self):
        with self.assertRaises(ToolError) as raised:
            self.dispatch('request_clarification',
                          {'question': 'Supply? Ground? Connected?',
                           'options': ['Yes', 'No']})
        self.assertEqual(raised.exception.code, 'invalid_question')

    def test_clarification_requires_two_to_five_options(self):
        for options in (None, [], ['Only'], ['a'] * 6):
            with self.subTest(options=options):
                with self.assertRaises(ToolError) as raised:
                    self.dispatch('request_clarification',
                                  {'question': 'Is it connected?',
                                   'options': options})
                self.assertEqual(raised.exception.code, 'invalid_question')

    def test_clarification_rejects_long_option(self):
        with self.assertRaises(ToolError) as raised:
            self.dispatch('request_clarification',
                          {'question': 'Is it connected?',
                           'options': ['Connected (a junction)', 'x' * 61]})
        self.assertEqual(raised.exception.code, 'invalid_question')

    def test_clarification_saves_options(self):
        result = self.dispatch(
            'request_clarification',
            {'question': 'Is OUT connected to B?',
             'options': ['Connected (a junction)',
                         'Not connected (just crossing)']})
        self.assertEqual(result,
                         {'question_id': 'Q1', 'status': 'needs_input'})
        pending = progress.load(self.case['id'])['pending_question']
        self.assertEqual(pending['options'],
                         ['Connected (a junction)',
                          'Not connected (just crossing)'])

    def test_two_questions_in_a_row(self):
        first = self.dispatch(
            'request_clarification',
            {'question': 'Is OUT connected to B?',
             'options': ['Connected', 'Not connected']})
        self.assertEqual(first['question_id'], 'Q1')
        progress.answer_clarification(self.case['id'], 'Q1', 'Connected')
        second = self.dispatch(
            'request_clarification',
            {'question': 'Is AUX on or off?',
             'options': ['On', 'Off']})
        self.assertEqual(second['question_id'], 'Q2')
        case = progress.load(self.case['id'])
        self.assertEqual(case['question_counter'], 2)
        self.assertEqual(case['pending_question']['id'], 'Q2')

    def test_clarification_component_ids_roundtrip(self):
        self.dispatch('update_graph', {'graph': make_graph()})
        result = self.dispatch(
            'request_clarification',
            {'question': 'What is the R1 value?',
             'options': ['1 k\u03a9', '10 k\u03a9'],
             'component_ids': ['R1']})
        self.assertEqual(result,
                         {'question_id': 'Q1', 'status': 'needs_input'})
        pending = progress.load(self.case['id'])['pending_question']
        self.assertEqual(pending['component_ids'], ['R1'])
        answered = progress.answer_clarification(self.case['id'], 'Q1',
                                                 '1 k\u03a9.')
        stored = json.loads((self.ctx.case_dir / 'evidence'
                         / f"{answered['evidence_id']}.json").read_text())
        self.assertEqual(stored['kind'], 'user_answer')
        self.assertEqual(stored['component_ids'], ['R1'])

    def test_clarification_unknown_component_refused(self):
        self.dispatch('update_graph', {'graph': make_graph()})
        with self.assertRaises(ToolError) as raised:
            self.dispatch(
                'request_clarification',
                {'question': 'What is the R9 value?',
                 'options': ['1 k\u03a9', '10 k\u03a9'],
                 'component_ids': ['R9']})
        self.assertEqual(raised.exception.code, 'invalid_question')

    def test_clarification_component_ids_without_graph(self):
        result = self.dispatch(
            'request_clarification',
            {'question': 'What is the R1 value?',
             'options': ['1 k\u03a9', '10 k\u03a9'],
             'component_ids': ['R1']})
        self.assertEqual(result['question_id'], 'Q1')


    def test_clarification_description_mentions_options(self):
        by_name = {item['name']: item['description']
                   for item in registry.definitions()}
        description = by_name['request_clarification']
        self.assertIn('ONE short question', description)
        self.assertIn('2-5 short options', description)
        self.assertIn('list the component ids', description)

    def test_path_escape_rejected(self):
        with self.assertRaises(ToolError):
            self.ctx.resolve('..', 'elsewhere.json')
        with self.assertRaises(ToolError):
            self.ctx.resolve('..', '..', '..', 'ground_truth', 'x.json')
        with self.assertRaises(ToolError):
            self.ctx.resolve(str(Path(tempfile.gettempdir()).anchor or '/'))
        with self.assertRaises(ToolError):
            self.ctx.resolve(123)
        inside = self.ctx.resolve('evidence', 'E1.json')
        self.assertTrue(str(inside).startswith(str(self.ctx.case_dir)))

    def test_context_cannot_reach_ground_truth(self):
        from agent_kit.settings import ROOT
        truth = ROOT / 'ground_truth'
        depth = len(self.ctx.case_dir.parts)
        with self.assertRaises(ToolError):
            self.ctx.resolve(*(['..'] * depth), 'ground_truth')
        self.assertFalse(str(self.ctx.case_dir).startswith(str(truth)))

    def test_definitions_lists_exactly_implemented_tools(self):
        definitions = registry.definitions()
        self.assertEqual([item['name'] for item in definitions],
                         ['inspect_image', 'record_evidence', 'update_graph',
                          'set_checklist', 'request_clarification',
                          'run_simulation', 'test_alternative',
                          'submit_report'])
        for item in definitions:
            self.assertTrue(item['description'])
            self.assertIsInstance(item['parameters'], dict)
        built = build_function_tools(definitions)
        self.assertEqual(len(built), 8)
        self.assertTrue(all(tool['type'] == 'function' for tool in built))

    def test_tool_descriptions_list_device_models(self):
        by_name = {item['name']: item['description']
                   for item in registry.definitions()}
        for name in ('update_graph', 'run_simulation'):
            for model, entry in devmodels.MODELS.items():
                self.assertIn(model, by_name[name])
                self.assertIn(entry['assumption'], by_name[name])
            self.assertIn('Use LED_* models', by_name[name])
        instructions = agent_loop._instructions()
        for model in devmodels.MODELS:
            self.assertIn(model, instructions)

    def test_dispatch_rejects_bad_arguments(self):
        with self.assertRaises(ToolError):
            self.dispatch('record_evidence', {})
        with self.assertRaises(ToolError):
            self.dispatch('set_checklist', {'items': 'nope'})
        with self.assertRaises(ToolError):
            self.dispatch('update_graph', {'graph': []})
        with self.assertRaises(ToolError):
            self.dispatch('request_clarification', {'question': ''})
        with self.assertRaises(ValueError):
            self.dispatch('shell', {})

    def test_events_are_append_only(self):
        self.dispatch('record_evidence', {'evidence': make_evidence()},
                      call_id='call_1')
        with self.assertRaises(ToolError):
            self.dispatch('set_checklist', {'items': 'nope'}, call_id='call_2')
        path = self.ctx.case_dir / 'events.jsonl'
        before = path.read_bytes()
        lines = before.decode('utf-8').strip().split('\n')
        self.assertEqual(len(lines), 2)
        first = json.loads(lines[0])
        self.assertEqual((first['tool'], first['call_id'], first['ok']),
                         ('record_evidence', 'call_1', True))
        self.assertIn('timestamp', first)
        second = json.loads(lines[1])
        self.assertEqual((second['tool'], second['call_id'], second['ok']),
                         ('set_checklist', 'call_2', False))
        self.dispatch('record_evidence', {'evidence': make_evidence()},
                      call_id='call_3')
        self.assertTrue(path.read_bytes().startswith(before))

    def test_normalize_value(self):
        self.assertEqual(graphlib.normalize_value(
            {'id': 'R1', 'type': 'resistor', 'value': 3.3, 'unit': 'kohm'}), 3300.0)
        self.assertAlmostEqual(graphlib.normalize_value(
            {'id': 'C1', 'type': 'capacitor', 'value': 100, 'unit': 'nF'}), 1e-7)
        self.assertIsNone(graphlib.normalize_value(
            {'id': 'R1', 'type': 'resistor', 'value': None, 'unit': 'ohm'}))
        with self.assertRaises(ValueError):
            graphlib.normalize_value(
                {'id': 'R1', 'type': 'resistor', 'value': 1, 'unit': 'F'})

    def test_diode_led_take_no_scalar_value(self):
        graph = make_graph(components=[
            {'id': 'D1', 'type': 'diode', 'value': 0.7, 'unit': '',
             'nodes': ['n1', 'n0'], 'evidence_ids': [], 'origin': 'drawn',
             'model': '1N4148', 'notes': ''}])
        with self.assertRaises(ToolError) as raised:
            self.dispatch('update_graph', {'graph': graph})
        self.assertIn('null value', str(raised.exception))
        graph['components'][0]['value'] = None
        graph['components'][0]['unit'] = 'V'
        with self.assertRaises(ToolError) as raised:
            self.dispatch('update_graph', {'graph': graph})
        self.assertIn('empty unit', str(raised.exception))
        graph['components'][0]['unit'] = ''
        result = self.dispatch('update_graph', {'graph': graph})
        self.assertEqual(result['version'], 1)


if __name__ == '__main__':
    unittest.main()
