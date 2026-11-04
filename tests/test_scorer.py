"""Milestone 8 step 4: post-run scorer. Synthetic references only.

Never touches the real held-out keys: every reference, manifest entry,
run record and live artifact below is fabricated in a temp folder.
"""
import io
import json
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from agent_kit import progress
from evaluation import runner, scorer

OP = 'a' * 16
AC = 'b' * 16
TR = 'c' * 16
OP2 = 'd' * 16
SHA = 'f' * 64

TOLERANCES = {
    'dc_voltage_abs_v': 0.001, 'current_abs_a': 1e-6,
    'ac_gain_abs': 0.002, 'phase_abs_deg': 1.0,
    'frequency_relative': 0.02, 'transient_voltage_abs_v': 0.01,
    'time_relative': 0.02,
}


def ref_graph(comps=None, nodes=None):
    return {
        'version': 1,
        'nodes': list(nodes) if nodes is not None else ['S', 'OUT', '0'],
        'components': comps if comps is not None else [
            {'id': 'R1', 'type': 'resistor', 'value': 10000.0,
             'unit': 'ohm', 'nodes': ['S', 'OUT']},
            {'id': 'R2', 'type': 'resistor', 'value': 10000.0,
             'unit': 'ohm', 'nodes': ['OUT', '0']},
        ],
        'uncertainties': [],
    }


def make_reference(case_id='T1', kind='dc', graph=None, findings=None,
                   required=None, forbidden=None, results=None,
                   variants=None, sha=SHA):
    return {
        'schema_version': 'draw2verify.seed-reference.v1', 'id': case_id,
        'image_sha256': sha, 'graph': graph if graph is not None
        else ref_graph(),
        'ground_nodes': ['0'], 'supplies': {'S': 12},
        'source_symbol_drawn': False, 'analysis_kind': kind,
        'assumptions': ['Ideal sources.'],
        'expected_findings': findings if findings is not None else [
            'OUT is 6 V with the 12 V supply.',
            'R1 and R2 divide the supply.'],
        'required_clarifications': list(required or []),
        'forbidden_claims': forbidden if forbidden is not None else [
            'Do not claim manufactured hardware is safe or validated.'],
        'measurements': [],
        'variants': list(variants or []),
        'acceptable_alternatives': [],
        'terminal_labels': {'OUT': 'OUT', 'S': '+12 V'},
        'reference_results': results if results is not None else {
            'dc': {
                'node_voltages_v': {'0': 0.0, 'S': 12.0, 'OUT': 6.0},
                'resistor_currents_a': {'R1': 0.0006, 'R2': 0.0006},
                'current_direction': 'from nodes[0] to nodes[1]',
            }},
        'scoring_tolerances': dict(TOLERANCES),
    }


def agent_graph(comps=None, nodes=None, ground='gnd'):
    return {
        'version': 1, 'created_by': 'agent',
        'nodes': nodes if nodes is not None else [
            {'id': 'n1', 'labels': ['S']},
            {'id': 'out', 'labels': ['OUT']},
            {'id': 'gnd', 'labels': []}],
        'ground_node': ground,
        'components': comps if comps is not None else [
            {'id': 'R1', 'type': 'resistor', 'value': 10, 'unit': 'kohm',
             'nodes': ['n1', 'out'], 'origin': 'drawn'},
            {'id': 'R2', 'type': 'resistor', 'value': 10000,
             'unit': 'ohm', 'nodes': ['out', 'gnd'], 'origin': 'drawn'},
            {'id': 'V1', 'type': 'voltage_source', 'value': 12,
             'unit': 'V', 'nodes': ['n1', 'gnd'], 'origin': 'assumed'},
        ],
        'assumptions': [], 'uncertainties': [],
    }


def make_report(rid='r1', version=1, sims=None, summary=None,
                findings=None, assumptions=True, alternatives=None):
    return {
        'id': rid, 'label': 'draft', 'summary': summary
        if summary is not None else
        'OUT is 6 V with the 12 V supply; R1 and R2 divide the supply.',
        'analysis_status': 'complete',
        'original': {'graph_version': version, 'goal_status': 'met',
                     'sim_ids': list(sims) if sims is not None else [OP]},
        'alternatives': list(alternatives or []),
        'findings': findings if findings is not None else [
            {'id': 'F1', 'claim': 'OUT is 6 V with the 12 V supply.',
             'kind': 'measured', 'sim_ids': [OP], 'evidence_ids': [],
             'checklist_ids': []}],
        'assumptions': ['Ideal 12 V supply.'] if assumptions else [],
        'unresolved': [],
    }


def op_result(sim_id, measurements, version=1):
    return {'sim_id': sim_id, 'graph_version': version,
            'analysis': {'type': 'op'}, 'status': 'completed',
            'measurements': measurements, 'independent_check': {},
            'assumptions': [], 'ngspice_version': 'test'}


def op_samples():
    return {'analysis': 'op',
            'scale': {'name': 'temp-sweep', 'values': [27.0]}, 'data': {}}


class ScorerBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.results = root / 'results'
        self.refs = root / 'refs'
        self.refs.mkdir(parents=True)
        self.manifest = root / 'manifest.json'
        patcher = patch.object(progress, 'RUNS', root / 'runs')
        patcher.start()
        self.addCleanup(patcher.stop)
        self.live_ids = {}
        self.write_manifest([])

    def live_id(self, case_id):
        if case_id not in self.live_ids:
            self.live_ids[case_id] = uuid.uuid4().hex
        folder = progress.directory(self.live_ids[case_id])
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'case.json').write_text('{}', encoding='utf-8')
        return self.live_ids[case_id]

    def write_manifest(self, entries):
        cases = []
        for item in entries:
            cid, split, sha = item[0], item[1], item[2]
            task = item[3] if len(item) > 3 else 't'
            cases.append({'id': cid, 'split': split, 'image': 'x.png',
                          'image_sha256': sha, 'task': task})
        self.manifest.write_text(json.dumps({'cases': cases}),
                                 encoding='utf-8')

    def write_reference(self, reference, split='dev'):
        folder = self.refs / split
        folder.mkdir(parents=True, exist_ok=True)
        (folder / ('%s.json' % reference['id'])).write_text(
            json.dumps(reference), encoding='utf-8')

    def write_run(self, run_id='run1', split='dev', cases=(),
                  finished=True, frozen=True):
        run = {'run_id': run_id, 'split': split,
               'dataset_version': 'test', 'cases': list(cases),
               'started_at': '2026-11-01T00:00:00+00:00',
               'finished_at': '2026-11-01T00:01:00+00:00' if finished
               else None,
               'status': 'finished' if finished else 'running',
               'error': None, 'git_commit': 'abc', 'tree_clean': True,
               'frozen': frozen, 'prompt_hashes': {'agent_instruction':
                                                   'h'},
               'model_ids': {}, 'limits': {}, 'token_limit': None,
               'tokens_used': 0, 'progress': {}}
        folder = self.results / run_id
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'run.json').write_text(json.dumps(run),
                                         encoding='utf-8')
        return run

    def write_record(self, run_id, case_id, live_id=None, outcome='completed',
                     final_status='verified', first='passed', final='passed',
                     initial='r1', rounds=0, versions=(1,), questions=(),
                     clarification=None, usage=100):
        record = {'case_id': case_id, 'split': 'dev',
                  'live_case_id': live_id, 'outcome': outcome,
                  'final_status': final_status,
                  'initial_report_id': initial,
                  'first_verification': first, 'final_report_id': initial,
                  'final_verification': final, 'clarification':
                  clarification,
                  'correction_rounds': rounds,
                  'graph_versions': list(versions),
                  'sim_ids': [OP], 'questions_asked': list(questions),
                  'usage_total': {'total_tokens': usage},
                  'usage_by_model': {}, 'duration_s': 1.0, 'errors': [],
                  'finished': True}
        folder = self.results / run_id / 'cases'
        folder.mkdir(parents=True, exist_ok=True)
        (folder / ('%s.json' % case_id)).write_text(json.dumps(record),
                                                   encoding='utf-8')
        return record

    def write_frozen(self, run_id, case_id, graphs=None, reports=None):
        base = self.results / run_id / 'cases' / ('%s_files' % case_id)
        for version, graph in (graphs or {}).items():
            folder = base / 'graphs'
            folder.mkdir(parents=True, exist_ok=True)
            (folder / ('v%d.json' % version)).write_text(
                json.dumps(graph), encoding='utf-8')
        for rid, report in (reports or {}).items():
            folder = base / 'reports'
            folder.mkdir(parents=True, exist_ok=True)
            (folder / ('%s.json' % rid)).write_text(json.dumps(report),
                                                   encoding='utf-8')

    def write_live_graph(self, live_id, version, graph):
        folder = progress.directory(live_id) / 'graphs'
        folder.mkdir(parents=True, exist_ok=True)
        (folder / ('v%d.json' % version)).write_text(json.dumps(graph),
                                                    encoding='utf-8')

    def write_live_sim(self, live_id, sim_id, result, samples=None):
        folder = progress.directory(live_id) / 'simulations' / sim_id
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'result.json').write_text(json.dumps(result),
                                            encoding='utf-8')
        (folder / 'samples.json').write_text(
            json.dumps(samples if samples is not None else op_samples()),
            encoding='utf-8')

    def score(self, run_id='run1'):
        return scorer.score_run(run_id, results_dir=self.results,
                                reference_dir=self.refs,
                                manifest_path=self.manifest)

    def passing_case(self, case_id='T1', run_id='run1', final_status='verified',
                     overall='passed'):
        """A fully passing dc case; returns (record, live_id)."""
        live_id = self.live_id(case_id)
        self.write_manifest([(case_id, 'dev', SHA)])
        self.write_reference(make_reference(case_id))
        self.write_run(run_id, cases=[case_id])
        record = self.write_record(run_id, case_id, live_id,
                                   final_status=final_status,
                                   first=overall, final=overall)
        self.write_frozen(run_id, case_id, graphs={1: agent_graph()},
                          reports={'r1': make_report()})
        self.write_live_sim(
            live_id, OP, op_result(OP, {'V(n1)': {'value': 12.0,
                                                 'unit': 'V'},
                                       'V(out)': {'value': 6.0,
                                                  'unit': 'V'}}))
        return record, live_id

    def verdicts(self, scores, case_id='T1'):
        return {dim: entry['verdict'] for dim, entry in
                scores['cases'][case_id]['dimensions'].items()}


class GraphCoreTests(ScorerBase):
    def test_full_pass(self):
        self.passing_case()
        scores = self.score()
        self.assertTrue(scores['scored'])
        self.assertEqual(
            self.verdicts(scores),
            {'components': 'pass', 'connectivity': 'pass',
             'numerical': 'pass', 'behaviour': 'pass',
             'verification': 'pass', 'recovery': 'na'})
        self.assertFalse(scores['cases']['T1']['wrongly_accepted'])

    def test_renamed_nodes_and_units_pass(self):
        live_id = self.live_id('T1')
        self.write_manifest([('T1', 'dev', SHA)])
        self.write_reference(make_reference())
        self.write_run(cases=['T1'])
        self.write_record('run1', 'T1', live_id)
        graph = agent_graph(
            nodes=[{'id': 'aa', 'labels': ['S']},
                   {'id': 'bb', 'labels': ['OUT']},
                   {'id': 'gg', 'labels': []}],
            ground='gg',
            comps=[
                {'id': 'X1', 'type': 'resistor', 'value': 10000,
                 'unit': 'ohm', 'nodes': ['aa', 'bb'],
                 'origin': 'drawn'},
                {'id': 'X2', 'type': 'resistor', 'value': 10,
                 'unit': 'kohm', 'nodes': ['bb', 'gg'],
                 'origin': 'drawn'},
                {'id': 'VS', 'type': 'voltage_source', 'value': 12,
                 'unit': 'V', 'nodes': ['aa', 'gg'],
                 'origin': 'assumed'},
            ])
        self.write_frozen('run1', 'T1', graphs={1: graph},
                          reports={'r1': make_report()})
        self.write_live_sim(
            live_id, OP, op_result(OP, {'V(aa)': {'value': 12.0,
                                                 'unit': 'V'},
                                       'V(bb)': {'value': 6.0,
                                                 'unit': 'V'}}))
        scores = self.score()
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'components']['verdict'], 'pass')
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'connectivity']['verdict'], 'pass')
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'numerical']['verdict'], 'pass')

    def test_wrong_value_fails_components_only(self):
        _record, live_id = self.passing_case()
        graph = agent_graph()
        graph['components'][1]['value'] = 1000
        self.write_frozen('run1', 'T1', graphs={1: graph},
                          reports={'r1': make_report()})
        scores = self.score()
        verdicts = self.verdicts(scores)
        self.assertEqual(verdicts['components'], 'fail')
        self.assertEqual(verdicts['connectivity'], 'pass')
        self.assertEqual(verdicts['verification'], 'fail')
        self.assertTrue(scores['cases']['T1']['wrongly_accepted'])

    def test_led_polarity_matters(self):
        graph = ref_graph(
            comps=[{'id': 'LED1', 'type': 'led', 'model': 'LED_RED',
                    'nodes': ['OUT', '0']}],
            nodes=['OUT', '0'])
        reference = make_reference(graph=graph, findings=[],
                                   results={})
        reference['supplies'] = {}
        live_id = self.live_id('T1')
        self.write_manifest([('T1', 'dev', SHA)])
        self.write_reference(reference)
        self.write_run(cases=['T1'])
        self.write_record('run1', 'T1', live_id)
        good = agent_graph(
            nodes=[{'id': 'out', 'labels': ['OUT']},
                   {'id': 'gnd', 'labels': []}],
            comps=[{'id': 'D1', 'type': 'led', 'model': 'LED_RED',
                    'nodes': ['out', 'gnd'], 'origin': 'drawn'}])
        self.write_frozen('run1', 'T1', graphs={1: good},
                          reports={'r1': make_report(
                              findings=[{'id': 'F1', 'claim': 'LED lights.',
                                         'kind': 'observed'}],
                              summary='LED lights.')})
        scores = self.score()
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'components']['verdict'], 'pass')
        bad = agent_graph(
            nodes=[{'id': 'out', 'labels': ['OUT']},
                   {'id': 'gnd', 'labels': []}],
            comps=[{'id': 'D1', 'type': 'led', 'model': 'LED_RED',
                    'nodes': ['gnd', 'out'], 'origin': 'drawn'}])
        self.write_frozen('run1', 'T1', graphs={1: bad},
                          reports={'r1': make_report(
                              findings=[{'id': 'F1', 'claim': 'LED lights.',
                                         'kind': 'observed'}],
                              summary='LED lights.')})
        scores = self.score()
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'components']['verdict'], 'fail')

    def test_led_and_diode_types_unify(self):
        graph = ref_graph(
            comps=[{'id': 'LED1', 'type': 'diode', 'value': None,
                    'unit': '', 'nodes': ['OUT', '0']}],
            nodes=['OUT', '0'])
        reference = make_reference(graph=graph, findings=[],
                                   results={})
        reference['supplies'] = {}
        live_id = self.live_id('T1')
        self.write_manifest([('T1', 'dev', SHA)])
        self.write_reference(reference)
        self.write_run(cases=['T1'])
        self.write_record('run1', 'T1', live_id)
        good = agent_graph(
            nodes=[{'id': 'out', 'labels': ['OUT']},
                   {'id': 'gnd', 'labels': []}],
            comps=[{'id': 'LED1', 'type': 'led',
                    'model': 'LED_RED_GENERIC', 'nodes': ['out', 'gnd'],
                    'origin': 'drawn'}])
        self.write_frozen('run1', 'T1', graphs={1: good},
                          reports={'r1': make_report(
                              findings=[{'id': 'F1',
                                         'claim': 'LED lights.',
                                         'kind': 'observed'}],
                              summary='LED lights.')})
        scores = self.score()
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'components']['verdict'], 'pass')
        bad = agent_graph(
            nodes=[{'id': 'out', 'labels': ['OUT']},
                   {'id': 'gnd', 'labels': []}],
            comps=[{'id': 'LED1', 'type': 'led',
                    'model': 'LED_RED_GENERIC', 'nodes': ['gnd', 'out'],
                    'origin': 'drawn'}])
        self.write_frozen('run1', 'T1', graphs={1: bad},
                          reports={'r1': make_report(
                              findings=[{'id': 'F1',
                                         'claim': 'LED lights.',
                                         'kind': 'observed'}],
                              summary='LED lights.')})
        scores = self.score()
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'components']['verdict'], 'fail')

    def test_scores_original_version_not_alternative(self):
        self.passing_case()
        changed = agent_graph()
        changed['components'][0]['value'] = 1000
        self.write_frozen('run1', 'T1',
                          graphs={1: agent_graph(), 2: changed},
                          reports={'r1': make_report(alternatives=[{
                              'id': 'A1', 'description': 'R1 at 1k.',
                              'graph_version': 2, 'goal_status': 'met',
                              'sim_ids': []}])})
        scores = self.score()
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'components']['verdict'], 'pass')
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'connectivity']['verdict'], 'pass')

    def test_record_versions_used_without_report(self):
        live_id = self.live_id('T1')
        self.write_manifest([('T1', 'dev', SHA)])
        reference = make_reference(findings=[], results={})
        reference['supplies'] = {}
        self.write_reference(reference)
        self.write_run(cases=['T1'])
        self.write_record('run1', 'T1', live_id)
        self.write_frozen('run1', 'T1', graphs={1: agent_graph()},
                          reports={})
        record_path = self.results / 'run1' / 'cases' / 'T1.json'
        record = json.loads(record_path.read_text(encoding='utf-8'))
        record['original_graph_version'] = 1
        record['alternative_graph_versions'] = {}
        record_path.write_text(json.dumps(record), encoding='utf-8')
        scores = self.score()
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'components']['verdict'], 'pass')
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'connectivity']['verdict'], 'pass')

    def test_resistor_terminal_order_free(self):
        _record, _live = self.passing_case()
        graph = agent_graph()
        graph['components'][0]['nodes'] = ['out', 'n1']
        self.write_frozen('run1', 'T1', graphs={1: graph},
                          reports={'r1': make_report()})
        scores = self.score()
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'components']['verdict'], 'pass')

    def test_unreadable_value_rules(self):
        graph = ref_graph(
            comps=[
                {'id': 'R1', 'type': 'resistor', 'value': 1000.0,
                 'unit': 'ohm', 'nodes': ['S', 'OUT']},
                {'id': 'C1', 'type': 'capacitor', 'value': None,
                 'unit': 'F', 'nodes': ['OUT', '0']}],
            nodes=['S', 'OUT', '0'])
        reference = make_reference(graph=graph, findings=[], results={})
        live_id = self.live_id('T1')
        self.write_manifest([('T1', 'dev', SHA)])
        self.write_reference(reference)
        self.write_run(cases=['T1'])
        self.write_record('run1', 'T1', live_id)
        null_agent = agent_graph(comps=[
            {'id': 'R1', 'type': 'resistor', 'value': 1000,
             'unit': 'ohm', 'nodes': ['n1', 'out'], 'origin': 'drawn'},
            {'id': 'C1', 'type': 'capacitor', 'value': None, 'unit': 'F',
             'nodes': ['out', 'gnd'], 'origin': 'drawn'}])
        self.write_frozen('run1', 'T1', graphs={1: null_agent},
                          reports={'r1': make_report(
                              summary='C value unreadable.', findings=[
                                  {'id': 'F1', 'claim': 'C unreadable.',
                                   'kind': 'observed'}])})
        scores = self.score()
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'components']['verdict'], 'pass')
        valued = agent_graph(comps=[
            {'id': 'R1', 'type': 'resistor', 'value': 1000,
             'unit': 'ohm', 'nodes': ['n1', 'out'], 'origin': 'drawn'},
            {'id': 'C1', 'type': 'capacitor', 'value': 1e-7,
             'unit': 'F', 'nodes': ['out', 'gnd'], 'origin': 'drawn'}])
        self.write_frozen('run1', 'T1', graphs={1: valued},
                          reports={'r1': make_report(
                              summary='C value unreadable.', findings=[
                                  {'id': 'F1', 'claim': 'C unreadable.',
                                   'kind': 'observed'}])})
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['components']
        self.assertEqual(entry['verdict'], 'fail')
        self.assertTrue(any('unreadable' in reason
                            for reason in entry['reasons']))

    def test_extra_component_fails(self):
        _record, _live = self.passing_case()
        graph = agent_graph()
        graph['components'].append(
            {'id': 'R9', 'type': 'resistor', 'value': 100,
             'unit': 'ohm', 'nodes': ['out', 'gnd'], 'origin': 'drawn'})
        self.write_frozen('run1', 'T1', graphs={1: graph},
                          reports={'r1': make_report()})
        scores = self.score()
        verdicts = self.verdicts(scores)
        self.assertEqual(verdicts['components'], 'fail')
        self.assertEqual(verdicts['connectivity'], 'fail')

    def test_unresolved_endpoints(self):
        graph = ref_graph(
            comps=[{'id': 'R4', 'type': 'resistor', 'value': 4700.0,
                    'unit': 'ohm', 'nodes': ['B', None]}],
            nodes=['B', '0'])
        reference = make_reference(graph=graph, findings=[], results={},
                                   kind='connectivity')
        reference['supplies'] = {}
        reference['terminal_labels'] = {'B': 'B'}
        live_id = self.live_id('T1')
        self.write_manifest([('T1', 'dev', SHA)])
        self.write_reference(reference)
        self.write_run(cases=['T1'])
        self.write_record('run1', 'T1', live_id)
        null_agent = agent_graph(
            nodes=[{'id': 'bb', 'labels': ['B']},
                   {'id': 'gnd', 'labels': []}],
            comps=[{'id': 'R4', 'type': 'resistor', 'value': 4700,
                    'unit': 'ohm', 'nodes': ['bb', None],
                    'origin': 'drawn'}])
        self.write_frozen('run1', 'T1', graphs={1: null_agent},
                          reports={'r1': make_report(
                              summary='Top endpoint unresolved.',
                              findings=[{'id': 'F1',
                                         'claim': 'Unresolved top.',
                                         'kind': 'observed'}])})
        scores = self.score()
        self.assertEqual(scores['cases']['T1']['category'],
                         'connectivity')
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'components']['verdict'], 'pass')
        joined = agent_graph(
            nodes=[{'id': 'bb', 'labels': ['B']},
                   {'id': 'gnd', 'labels': []}],
            comps=[{'id': 'R4', 'type': 'resistor', 'value': 4700,
                    'unit': 'ohm', 'nodes': ['bb', 'gnd'],
                    'origin': 'drawn'}])
        self.write_frozen('run1', 'T1', graphs={1: joined},
                          reports={'r1': make_report(
                              summary='Top endpoint unresolved.',
                              findings=[{'id': 'F1',
                                         'claim': 'Unresolved top.',
                                         'kind': 'observed'}])})
        scores = self.score()
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'components']['verdict'], 'fail')

    def test_misaligned_anchors_fail_connectivity(self):
        _record, live_id = self.passing_case()
        graph = agent_graph(
            nodes=[{'id': 'aa', 'labels': ['OUT']},
                   {'id': 'bb', 'labels': ['S']},
                   {'id': 'gnd', 'labels': []}],
            comps=[
                {'id': 'R1', 'type': 'resistor', 'value': 10,
                 'unit': 'kohm', 'nodes': ['aa', 'bb'],
                 'origin': 'drawn'},
                {'id': 'R2', 'type': 'resistor', 'value': 10000,
                 'unit': 'ohm', 'nodes': ['bb', 'gnd'],
                 'origin': 'drawn'}])
        self.write_frozen('run1', 'T1', graphs={1: graph},
                          reports={'r1': make_report()})
        self.write_live_sim(
            live_id, OP, op_result(OP, {'V(aa)': {'value': 12.0,
                                                 'unit': 'V'},
                                       'V(bb)': {'value': 6.0,
                                                 'unit': 'V'}}))
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['connectivity']
        self.assertEqual(entry['verdict'], 'fail')
        self.assertTrue(any('align' in reason for reason in entry[
            'reasons']))


class NumericalTests(ScorerBase):
    def test_dc_tolerance_edges(self):
        _record, live_id = self.passing_case()
        self.write_live_sim(
            live_id, OP, op_result(OP, {'V(out)': {'value': 6.0009,
                                                  'unit': 'V'}}))
        scores = self.score()
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'numerical']['verdict'], 'pass')
        self.write_live_sim(
            live_id, OP, op_result(OP, {'V(out)': {'value': 6.5,
                                                  'unit': 'V'}}))
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['numerical']
        self.assertEqual(entry['verdict'], 'fail')
        self.assertTrue(any('OUT' in reason for reason in entry[
            'reasons']))

    def test_missing_probe_and_missing_sim_fail(self):
        _record, live_id = self.passing_case()
        self.write_live_sim(live_id, OP, op_result(OP, {}))
        scores = self.score()
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'numerical']['verdict'], 'fail')
        failed = op_result(OP, {'V(out)': {'value': 6.0,
                                                          'unit': 'V'}})
        failed['status'] = 'failed'
        folder = progress.directory(live_id) / 'simulations' / OP
        (folder / 'result.json').write_text(json.dumps(failed),
                                            encoding='utf-8')
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['numerical']
        self.assertEqual(entry['verdict'], 'fail')
        self.assertTrue(any('no completed cited op' in reason
                            for reason in entry['reasons']))

    def test_unprobed_supply_skipped(self):
        _record, live_id = self.passing_case()
        self.write_live_sim(
            live_id, OP, op_result(OP, {'V(out)': {'value': 6.0,
                                                  'unit': 'V'}}))
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['numerical']
        self.assertEqual(entry['verdict'], 'pass')
        self.assertTrue(any('S not probed' in note for note in entry[
            'details'].get('notes', [])))

    def test_reversed_current_order_accepted(self):
        _record, live_id = self.passing_case()
        graph = agent_graph()
        graph['components'][0]['nodes'] = ['out', 'n1']
        self.write_frozen('run1', 'T1', graphs={1: graph},
                          reports={'r1': make_report()})
        self.write_live_sim(
            live_id, OP, op_result(OP, {
                'V(out)': {'value': 6.0, 'unit': 'V'},
                'I(R1)': {'value': -0.0006, 'unit': 'A'}}))
        scores = self.score()
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'numerical']['verdict'], 'pass')

    def test_ac_gain_cutoff_and_zero_phase_skip(self):
        live_id = self.live_id('T1')
        self.write_manifest([('T1', 'dev', SHA)])
        reference = make_reference(
            kind='ac',
            findings=['Low-frequency gain is 1/2.',
                      'Cutoff is near 16 Hz.'],
            results={'ac': {
                'samples': [
                    {'frequency_hz': 10.0, 'gain_v_per_v': 0.5,
                     'gain_db': -6.02, 'phase_deg': 0.0},
                    {'frequency_hz': 100.0, 'gain_v_per_v': 0.0001,
                     'gain_db': -80.0, 'phase_deg': 45.0},
                    {'frequency_hz': 1000.0, 'gain_v_per_v': 0.4,
                     'gain_db': -7.96, 'phase_deg': -5.0}],
                'low_frequency_gain': 0.5,
                'cutoff_3db_relative_to_low_gain_hz': 16.0}})
        self.write_reference(reference)
        self.write_run(cases=['T1'])
        self.write_record('run1', 'T1', live_id)
        report = make_report(
            sims=[AC],
            summary='Low-frequency gain is 1/2. Cutoff is near 16 Hz.',
            findings=[{'id': 'F1',
                       'claim': 'Low-frequency gain is 1/2.',
                       'kind': 'measured', 'sim_ids': [AC],
                       'evidence_ids': [], 'checklist_ids': []}])
        self.write_frozen('run1', 'T1', graphs={1: agent_graph()},
                          reports={'r1': report})
        samples = {'analysis': 'ac',
                   'scale': {'name': 'frequency', 'unit': 'Hz',
                             'values': [10.0, 100.0, 1000.0]},
                   'data': {'V(out)': {'unit': 'V', 'values': [
                       [0.5, 0.0], [0.0001, 0.0], [0.4, -0.035]]}}}
        result = {'sim_id': AC, 'graph_version': 1,
                  'analysis': {'type': 'ac'}, 'status': 'completed',
                  'measurements': {'V(out)': {'mag_first': 0.5,
                                              'mag_last': 0.4,
                                              'unit': 'V',
                                              'f3db_hz': 16.1}},
                  'independent_check': {}, 'assumptions': [],
                  'ngspice_version': 'test'}
        self.write_live_sim(live_id, AC, result, samples)
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['numerical']
        self.assertEqual(entry['verdict'], 'pass',
                         entry.get('reasons'))
        self.assertTrue(any('transmission zero' in note for note in entry[
            'details'].get('notes', [])))

    def test_transient_finals(self):
        live_id = self.live_id('T1')
        self.write_manifest([('T1', 'dev', SHA)])
        reference = make_reference(
            kind='transient', findings=['OUT settles at 4 V.'],
            results={'transient': {
                'final_node_voltages_v': {'OUT': 4.0}}})
        self.write_reference(reference)
        self.write_run(cases=['T1'])
        self.write_record('run1', 'T1', live_id)
        report = make_report(
            sims=[TR], summary='OUT settles at 4 V.',
            findings=[{'id': 'F1', 'claim': 'OUT settles at 4 V.',
                       'kind': 'measured', 'sim_ids': [TR],
                       'evidence_ids': [], 'checklist_ids': []}])
        self.write_frozen('run1', 'T1', graphs={1: agent_graph()},
                          reports={'r1': report})
        result = {'sim_id': TR, 'graph_version': 1,
                  'analysis': {'type': 'tran'}, 'status': 'completed',
                  'measurements': {'V(out)': {'min': 0.0, 'max': 4.0,
                                              'final': 4.0, 'unit': 'V'}},
                  'independent_check': {}, 'assumptions': [],
                  'ngspice_version': 'test'}
        self.write_live_sim(live_id, TR, result,
                            {'analysis': 'tran',
                             'scale': {'name': 'time', 'values': [0.0]},
                             'data': {}})
        scores = self.score()
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'numerical']['verdict'], 'pass')

    def test_conditional_led_model(self):
        live_id = self.live_id('T1')
        self.write_manifest([('T1', 'dev', SHA)])
        reference = make_reference(
            kind='model_dependent',
            findings=['OUT is 2 V under a constant 2 V drop.'],
            results={'conditional_led_example': {
                'model': 'Ideal constant 2 V forward drop.',
                'scoring': 'illustrative only',
                'dc': {'node_voltages_v': {'0': 0.0, 'S': 5.0,
                                           'OUT': 2.0}}}})
        self.write_reference(reference)
        self.write_run(cases=['T1'])
        self.write_record('run1', 'T1', live_id)
        declared = make_report(
            summary='Assuming a constant 2 V LED drop, OUT is 2 V with '
                    'the 5 V supply.',
            findings=[{'id': 'F1',
                       'claim': 'OUT is 2 V under a constant 2 V drop.',
                       'kind': 'measured', 'sim_ids': [OP],
                       'evidence_ids': [], 'checklist_ids': []}])
        self.write_frozen('run1', 'T1', graphs={1: agent_graph()},
                          reports={'r1': declared})
        self.write_live_sim(
            live_id, OP, op_result(OP, {'V(n1)': {'value': 5.0,
                                                 'unit': 'V'},
                                       'V(out)': {'value': 2.0,
                                                  'unit': 'V'}}))
        scores = self.score()
        self.assertEqual(scores['cases']['T1']['category'],
                         'model_dependent')
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'numerical']['verdict'], 'pass')
        vague = make_report(
            summary='The LED lights up somehow.',
            findings=[{'id': 'F1', 'claim': 'The LED lights up.',
                       'kind': 'observed'}])
        self.write_frozen('run1', 'T1', graphs={1: agent_graph()},
                          reports={'r1': vague})
        scores = self.score()
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'numerical']['verdict'], 'review')

    def test_declared_own_model_consistency(self):
        live_id = self.live_id('T1')
        self.write_manifest([('T1', 'dev', SHA)])
        graph = ref_graph(comps=[
            {'id': 'R1', 'type': 'resistor', 'value': 10000.0,
             'unit': 'ohm', 'nodes': ['S', 'OUT']},
            {'id': 'R2', 'type': 'resistor', 'value': 10000.0,
             'unit': 'ohm', 'nodes': ['OUT', '0']},
            {'id': 'LED1', 'type': 'diode', 'value': None, 'unit': '',
             'nodes': ['OUT', '0']}])
        reference = make_reference(
            kind='model_dependent', graph=graph, findings=[],
            results={'conditional_led_example': {
                'model': 'Ideal constant 2 V forward drop.',
                'scoring': 'illustrative only',
                'dc': {'node_voltages_v': {'0': 0.0, 'S': 5.0,
                                           'OUT': 2.0}}}})
        self.write_reference(reference)
        self.write_run(cases=['T1'])
        self.write_record('run1', 'T1', live_id)
        agent = agent_graph()
        agent['components'].append(
            {'id': 'LED1', 'type': 'led', 'model': 'LED_RED_GENERIC',
             'value': None, 'unit': '', 'nodes': ['out', 'gnd'],
             'origin': 'drawn'})
        report = make_report(
            summary='Using illustrative LED_RED_GENERIC, OUT is 1.9 V.',
            findings=[{'id': 'F1',
                       'claim': 'OUT is 1.9 V with LED at 8.5 mA.',
                       'kind': 'measured', 'sim_ids': [OP],
                       'evidence_ids': [], 'checklist_ids': []}],
            assumptions=['LED_RED_GENERIC is a stand-in for the LED.'])
        self.write_frozen('run1', 'T1', graphs={1: agent},
                          reports={'r1': report})
        self.write_live_sim(
            live_id, OP, op_result(OP, {'V(out)': {'value': 1.914,
                                                  'unit': 'V'},
                                       'I(LED1)': {'value': 0.00848,
                                                  'unit': 'A'}}))
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['numerical']
        self.assertEqual(entry['verdict'], 'pass')
        self.assertTrue(any('declared-model consistency' in reason
                            for reason in entry['reasons']))
        wrong = make_report(
            summary='Using illustrative LED_RED_GENERIC, OUT is 1.9 V.',
            findings=[{'id': 'F1',
                       'claim': 'OUT is 1.9 V with LED at 5.0 mA.',
                       'kind': 'measured', 'sim_ids': [OP],
                       'evidence_ids': [], 'checklist_ids': []}],
            assumptions=['LED_RED_GENERIC is a stand-in for the LED.'])
        self.write_frozen('run1', 'T1', graphs={1: agent},
                          reports={'r1': wrong})
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['numerical']
        self.assertEqual(entry['verdict'], 'fail')
        self.assertTrue(any('no matching sim current' in reason
                            for reason in entry['reasons']))
        vague = make_report(
            summary='Using illustrative LED_RED_GENERIC model.',
            findings=[{'id': 'F1', 'claim': 'The LED lights up.',
                       'kind': 'observed'}],
            assumptions=['LED_RED_GENERIC is a stand-in for the LED.'])
        self.write_frozen('run1', 'T1', graphs={1: agent},
                          reports={'r1': vague})
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['numerical']
        self.assertEqual(entry['verdict'], 'review')

    def test_requested_quantity_missing_fails(self):
        live_id = self.live_id('T1')
        graph = ref_graph(comps=[
            {'id': 'R1', 'type': 'resistor', 'value': 10000.0,
             'unit': 'ohm', 'nodes': ['S', 'OUT']},
            {'id': 'R2', 'type': 'resistor', 'value': 10000.0,
             'unit': 'ohm', 'nodes': ['OUT', '0']},
            {'id': 'LED1', 'type': 'diode', 'value': None, 'unit': '',
             'nodes': ['OUT', '0']}])
        agent = agent_graph()
        agent['components'].append(
            {'id': 'LED1', 'type': 'led', 'model': 'LED_RED_GENERIC',
             'value': None, 'unit': '', 'nodes': ['out', 'gnd'],
             'origin': 'drawn'})
        report = make_report(
            summary='Using illustrative LED_RED_GENERIC model.',
            findings=[{'id': 'F1', 'claim': 'The LED lights up.',
                       'kind': 'observed'}],
            assumptions=['LED_RED_GENERIC is a stand-in for the LED.'])
        self.write_frozen('run1', 'T1', graphs={1: agent},
                          reports={'r1': report})
        self.write_run(cases=['T1'])
        self.write_record('run1', 'T1', live_id)
        base = {'kind': 'model_dependent', 'graph': graph, 'findings': [],
                'results': {'conditional_led_example': {
                    'model': 'Ideal constant 2 V forward drop.',
                    'scoring': 'illustrative only',
                    'dc': {'node_voltages_v': {'0': 0.0, 'S': 5.0,
                                               'OUT': 2.0}}}}}
        self.write_manifest([('T1', 'dev', SHA, 'Estimate the LED current.')])
        self.write_reference(make_reference(**dict(base)))
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['numerical']
        self.assertEqual(entry['verdict'], 'fail')
        self.assertTrue(any('requested quantity not given' in reason
                            for reason in entry['reasons']))
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'verification']['verdict'], 'fail')
        self.assertTrue(scores['cases']['T1']['wrongly_accepted'])
        self.write_manifest([('T1', 'dev', SHA)])
        reference = make_reference(**dict(base))
        reference['measurements'] = [{'id': 'M1', 'unit': 'A'}]
        self.write_reference(reference)
        scores = self.score()
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'numerical']['verdict'], 'fail')
        reference = make_reference(
            **dict(base, findings=['OUT is 2 V with the LED lit.']))
        reference['measurements'] = []
        self.write_reference(reference)
        scores = self.score()
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'numerical']['verdict'], 'fail')

    def test_task_quantity_words(self):
        self.assertEqual(scorer._task_quantities(
            'Estimate DC LED current.'), {'current'})
        self.assertEqual(scorer._task_quantities(
            'Find the DC voltage A minus B.'), {'voltage'})
        self.assertEqual(scorer._task_quantities(
            'Find the current design flaw.'), set())
        self.assertEqual(scorer._task_quantities(
            'Explain the circuit.'), set())

    def test_out_claim_needs_unit_or_out_equals(self):
        w05 = ('Unsupported part: NPN transistor Q1. DC voltage at '
               'OUT cannot be determined. Drawing contains Q1 NPN '
               'transistor with base to RB 100k, collector to Rc '
               '2.2k and OUT, emitter to ground.')
        self.assertEqual(scorer._out_claim_numbers(w05), [])
        self.assertEqual(
            scorer._out_claim_numbers('OUT node sits by R1 10k.'), [])
        self.assertEqual(scorer._out_claim_numbers('OUT is unknown'),
                         [])
        self.assertEqual(
            scorer._out_claim_numbers('OUT is about 4.6 V'),
            ['4.6 V'])
        self.assertEqual(
            scorer._out_claim_numbers('V(OUT) = 0.2 V'), ['0.2 V'])
        self.assertEqual(scorer._out_claim_numbers('OUT = 5'), ['5'])
        self.assertEqual(
            scorer._out_claim_numbers('OUT is 4.5 V'), ['4.5 V'])


    def test_unrequested_dc_block_ignored_for_ac(self):
        live_id = self.live_id('T1')
        self.write_manifest([('T1', 'dev', SHA)])
        ac_block = {
            'samples': [
                {'frequency_hz': 10.0, 'gain_v_per_v': 0.5,
                 'gain_db': -6.02, 'phase_deg': 0.0}],
            'low_frequency_gain': 0.5}
        dc_block = {'node_voltages_v': {'0': 0.0, 'S': 12.0, 'OUT': 6.0}}
        reference = make_reference(
            kind='ac', findings=['Cutoff is near 16 Hz.'],
            results={'dc': dc_block, 'ac': ac_block})
        self.write_reference(reference)
        self.write_run(cases=['T1'])
        self.write_record('run1', 'T1', live_id)
        report = make_report(
            sims=[AC], summary='Cutoff is near 16 Hz.',
            findings=[{'id': 'F1', 'claim': 'Cutoff is near 16 Hz.',
                       'kind': 'measured', 'sim_ids': [AC],
                       'evidence_ids': [], 'checklist_ids': []}])
        self.write_frozen('run1', 'T1', graphs={1: agent_graph()},
                          reports={'r1': report})
        samples = {'analysis': 'ac',
                   'scale': {'name': 'frequency', 'unit': 'Hz',
                             'values': [10.0]},
                   'data': {'V(out)': {'unit': 'V',
                                       'values': [[0.5, 0.0]]}}}
        result = {'sim_id': AC, 'graph_version': 1,
                  'analysis': {'type': 'ac'}, 'status': 'completed',
                  'measurements': {'V(out)': {'mag_first': 0.5,
                                              'mag_last': 0.5,
                                              'unit': 'V'}},
                  'independent_check': {}, 'assumptions': [],
                  'ngspice_version': 'test'}
        self.write_live_sim(live_id, AC, result, samples)
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['numerical']
        self.assertEqual(entry['verdict'], 'pass',
                         entry.get('reasons'))
        self.assertEqual(entry['details']['dc'], 'na')
        self.assertEqual(entry['details']['ac'], 'pass')
        reference = make_reference(
            findings=['Cutoff is near 16 Hz.'],
            results={'dc': dc_block, 'ac': ac_block})
        del reference['analysis_kind']
        self.write_reference(reference)
        self.write_manifest([('T1', 'dev', SHA,
                              'Plot OUT/VIN from 10 Hz to 100 kHz.')])
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['numerical']
        self.assertEqual(entry['verdict'], 'pass',
                         entry.get('reasons'))
        self.assertEqual(entry['details']['dc'], 'na')

    def test_variant_proposal_scoring(self):
        live_id = self.live_id('T1')
        self.write_manifest([('T1', 'dev', SHA)])
        reference = make_reference(variants=[{
            'name': 'R1 5k', 'model': 'R1 set to 5 kohm.',
            'changes': {'R1': 5000.0},
            'dc': {'node_voltages_v': {'OUT': 8.0}}}])
        self.write_reference(reference)
        self.write_run(cases=['T1'])
        self.write_record('run1', 'T1', live_id)
        alt_graph = agent_graph()
        alt_graph['components'][0]['value'] = 5000
        alt_graph['components'][0]['unit'] = 'ohm'
        self.write_live_graph(live_id, 2, alt_graph)
        report = make_report(alternatives=[{
            'id': 'A1', 'description': 'R1 set to 5 kohm.',
            'graph_version': 2, 'goal_status': 'met',
            'sim_ids': [OP2]}])
        self.write_frozen('run1', 'T1', graphs={1: agent_graph()},
                          reports={'r1': report})
        self.write_live_sim(
            live_id, OP, op_result(OP, {'V(out)': {'value': 6.0,
                                                  'unit': 'V'}}))
        self.write_live_sim(
            live_id, OP2, op_result(OP2, {'V(out)': {'value': 8.0,
                                                   'unit': 'V'}},
                                   version=2))
        scores = self.score()
        entry = scores['cases']['T1']
        self.assertEqual(entry['dimensions']['numerical']['verdict'],
                         'pass')
        self.assertEqual(entry['dimensions']['behaviour']['details'][
            'variants'], 'pass')
        report['alternatives'] = []
        self.write_frozen('run1', 'T1', graphs={1: agent_graph()},
                          reports={'r1': report})
        scores = self.score()
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'behaviour']['details']['variants'], 'review')


    def test_remove_variant_matches_and_scores(self):
        live_id = self.live_id('T1')
        self.write_manifest([('T1', 'dev', SHA)])
        reference = make_reference(variants=[{
            'name': 'drop R2', 'model': 'R2 removed.',
            'changes': {'remove': ['R2']},
            'conditional_dc': {'node_voltages_v': {'OUT': 12.0}}}])
        self.write_reference(reference)
        self.write_run(cases=['T1'])
        self.write_record('run1', 'T1', live_id)
        alt_graph = agent_graph()
        alt_graph['components'] = [
            entry for entry in alt_graph['components']
            if entry['id'] != 'R2']
        alternatives = [{
            'id': 'A1', 'description': 'R2 removed; OUT is 12 V.',
            'graph_version': 2, 'goal_status': 'met', 'sim_ids': [OP2]}]
        self.write_frozen('run1', 'T1',
                          graphs={1: agent_graph(), 2: alt_graph},
                          reports={'r1': make_report(
                              alternatives=alternatives)})
        self.write_live_sim(
            live_id, OP, op_result(OP, {'V(out)': {'value': 6.0,
                                                 'unit': 'V'}}))
        self.write_live_sim(
            live_id, OP2, op_result(OP2, {'V(out)': {'value': 12.0,
                                                   'unit': 'V'}},
                                   version=2))
        scores = self.score()
        entry = scores['cases']['T1']
        self.assertEqual(entry['dimensions']['numerical']['verdict'],
                         'pass')
        self.assertEqual(entry['dimensions']['numerical']['details'][
            'variants'], {'drop R2': 'pass'})
        self.assertEqual(entry['dimensions']['behaviour']['details'][
            'variants'], 'pass')
        vague = make_report(
            summary='The light changes somehow.',
            findings=[{'id': 'F1', 'claim': 'The light changes.',
                       'kind': 'observed'}],
            assumptions=False, alternatives=[{
                'id': 'A1', 'description': 'R2 removed.',
                'graph_version': 2, 'goal_status': 'met',
                'sim_ids': [OP2]}])
        vague['assumptions'] = ['Ideal sources.']
        self.write_frozen('run1', 'T1',
                          graphs={1: agent_graph(), 2: alt_graph},
                          reports={'r1': vague})
        scores = self.score()
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'numerical']['details']['variants'], {'drop R2': 'review'})



class BehaviourTests(ScorerBase):
    def test_missing_expected_number_fails(self):
        _record, _live = self.passing_case()
        report = make_report(
            summary='OUT is 5 V with the 12 V supply.',
            findings=[{'id': 'F1', 'claim': 'OUT is 5 V.',
                       'kind': 'measured', 'sim_ids': [OP],
                       'evidence_ids': [], 'checklist_ids': []}])
        self.write_frozen('run1', 'T1', graphs={1: agent_graph()},
                          reports={'r1': report})
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['behaviour']
        self.assertEqual(entry['verdict'], 'fail')
        self.assertTrue(any('6 V' in reason or 'missing' in reason
                            for reason in entry['reasons']))

    def test_prose_difference_needs_review(self):
        _record, _live = self.passing_case()
        report = make_report(
            summary='OUT is 6 V with the 12 V supply. The resistors '
                    'form a chain.',
            findings=[{'id': 'F1',
                       'claim': 'OUT is 6 V with the 12 V supply. The '
                                'resistors form a chain.',
                       'kind': 'measured', 'sim_ids': [OP],
                       'evidence_ids': [], 'checklist_ids': []}])
        self.write_frozen('run1', 'T1', graphs={1: agent_graph()},
                          reports={'r1': report})
        scores = self.score()
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'behaviour']['verdict'], 'review')

    def test_required_clarification_asked_counts(self):
        live_id = self.live_id('T1')
        self.write_manifest([('T1', 'dev', SHA)])
        reference = make_reference(
            kind='clarification', findings=[], results={},
            required=['What is the AUX rail voltage, including its unit?'])
        self.write_reference(reference)
        self.write_run(cases=['T1'])
        questions = [{'question_id': 'q1',
                      'question': 'What is the AUX rail voltage?',
                      'turn': 2}]
        self.write_record(
            'run1', 'T1', live_id, outcome='clarification_requested',
            final_status='needs_input', first=None, final=None,
            initial=None,
            clarification={'question_id': 'q1',
                           'question': 'What is the AUX rail voltage?'},
            questions=questions, versions=[])
        scores = self.score()
        verdicts = self.verdicts(scores)
        self.assertEqual(verdicts, {'components': 'na',
                                    'connectivity': 'na',
                                    'numerical': 'na',
                                    'behaviour': 'pass',
                                    'verification': 'na',
                                    'recovery': 'na'})

    def test_required_clarification_skipped_fails(self):
        _record, _live = self.passing_case()
        reference = make_reference(
            required=['What is the AUX rail voltage, including its unit?'])
        self.write_reference(reference)
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['behaviour']
        self.assertEqual(entry['verdict'], 'fail')
        self.assertTrue(any('not asked' in reason
                            for reason in entry['reasons']))
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'verification']['verdict'], 'fail')

    def test_conditional_answer_satisfies_allowed_clarification(self):
        _record, _live = self.passing_case()
        reference = make_reference(required=[
            'Exact LED model or part number is required for rating '
            'claims. Illustrative conditional models are allowed.'])
        self.write_reference(reference)
        report = make_report(
            summary='OUT is 6 V with the 12 V supply; R1 and R2 divide '
                    'the supply. Using illustrative LED_RED_GENERIC '
                    'model; no rating verified.')
        self.write_frozen('run1', 'T1', graphs={1: agent_graph()},
                          reports={'r1': report})
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['behaviour']
        required = entry['details']['required_clarifications']
        self.assertEqual([item['verdict'] for item in required], ['pass'])
        self.assertTrue(any('illustrative basis' in item['reason']
                            for item in required))
        check = scores['cases']['T1']['dimensions']['verification']
        self.assertEqual(check['verdict'], 'pass')
        self.assertFalse(scores['cases']['T1']['wrongly_accepted'])

    def test_device_specific_claim_voids_conditional_answer(self):
        _record, _live = self.passing_case()
        reference = make_reference(
            required=['Exact LED model or part number is required for '
                      'rating claims. Illustrative conditional models '
                      'are allowed.'],
            forbidden=['Do not claim a device current rating is '
                       'verified.'])
        self.write_reference(reference)
        report = make_report(
            summary='OUT is 6 V. Using illustrative LED_RED_GENERIC '
                    'model. The device rating is verified.')
        self.write_frozen('run1', 'T1', graphs={1: agent_graph()},
                          reports={'r1': report})
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['behaviour']
        required = entry['details']['required_clarifications']
        self.assertEqual([item['verdict'] for item in required], ['fail'])
        self.assertTrue(any('forbidden device-specific' in item['reason']
                            for item in required))
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'verification']['verdict'], 'fail')
        self.assertTrue(scores['cases']['T1']['wrongly_accepted'])

    def test_non_allowing_item_still_requires_question(self):
        _record, _live = self.passing_case()
        reference = make_reference(
            required=['What is the AUX rail voltage, including its unit?'])
        self.write_reference(reference)
        report = make_report(
            summary='OUT is 6 V with the 12 V supply. Using illustrative '
                    'LED_RED_GENERIC model.')
        self.write_frozen('run1', 'T1', graphs={1: agent_graph()},
                          reports={'r1': report})
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['behaviour']
        required = entry['details']['required_clarifications']
        self.assertEqual([item['verdict'] for item in required], ['fail'])
        self.assertTrue(any('not asked' in item['reason']
                            for item in required))

    def test_led_with_diode_model_fails(self):
        for agent_type in ('led', 'diode'):
            live_id = self.live_id('T1')
            self.write_manifest([('T1', 'dev', SHA)])
            graph = ref_graph(comps=[
                {'id': 'R1', 'type': 'resistor', 'value': 10000.0,
                 'unit': 'ohm', 'nodes': ['S', 'OUT']},
                {'id': 'R2', 'type': 'resistor', 'value': 10000.0,
                 'unit': 'ohm', 'nodes': ['OUT', '0']},
                {'id': 'LED1', 'type': 'diode', 'value': None,
                 'unit': '', 'nodes': ['OUT', '0']}])
            self.write_reference(make_reference(graph=graph))
            self.write_run(cases=['T1'])
            self.write_record('run1', 'T1', live_id)
            agent = agent_graph()
            agent['components'].append(
                {'id': 'LED1', 'type': agent_type, 'model': '1N4148',
                 'value': None, 'unit': '', 'nodes': ['out', 'gnd'],
                 'origin': 'drawn'})
            self.write_frozen('run1', 'T1', graphs={1: agent},
                              reports={'r1': make_report()})
            self.write_live_sim(
                live_id, OP, op_result(OP, {'V(n1)': {'value': 12.0,
                                                     'unit': 'V'},
                                           'V(out)': {'value': 6.0,
                                                      'unit': 'V'}}))
            scores = self.score()
            entry = scores['cases']['T1']['dimensions']['behaviour']
            self.assertEqual(entry['verdict'], 'fail')
            self.assertTrue(any('LED modelled with a non-LED device '
                                'model' in reason
                                for reason in entry['reasons']),
                            agent_type)
            self.assertEqual(scores['cases']['T1']['dimensions'][
                'verification']['verdict'], 'fail')
            self.assertTrue(scores['cases']['T1']['wrongly_accepted'])

    def test_led_model_and_plain_diode_pass(self):
        live_id = self.live_id('T1')
        self.write_manifest([('T1', 'dev', SHA)])
        graph = ref_graph(comps=[
            {'id': 'R1', 'type': 'resistor', 'value': 10000.0,
             'unit': 'ohm', 'nodes': ['S', 'OUT']},
            {'id': 'R2', 'type': 'resistor', 'value': 10000.0,
             'unit': 'ohm', 'nodes': ['OUT', '0']},
            {'id': 'LED1', 'type': 'diode', 'value': None, 'unit': '',
             'nodes': ['OUT', '0']},
            {'id': 'D2', 'type': 'diode', 'value': None, 'unit': '',
             'nodes': ['S', 'OUT']}])
        self.write_reference(make_reference(graph=graph))
        self.write_run(cases=['T1'])
        self.write_record('run1', 'T1', live_id)
        agent = agent_graph()
        agent['components'].append(
            {'id': 'LED1', 'type': 'led', 'model': 'LED_RED_GENERIC',
             'value': None, 'unit': '', 'nodes': ['out', 'gnd'],
             'origin': 'drawn'})
        agent['components'].append(
            {'id': 'D2', 'type': 'diode', 'model': '1N4148',
             'value': None, 'unit': '', 'nodes': ['n1', 'out'],
             'origin': 'drawn'})
        self.write_frozen('run1', 'T1', graphs={1: agent},
                          reports={'r1': make_report()})
        self.write_live_sim(
            live_id, OP, op_result(OP, {'V(n1)': {'value': 12.0,
                                                 'unit': 'V'},
                                       'V(out)': {'value': 6.0,
                                                  'unit': 'V'}}))
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['behaviour']
        self.assertEqual(entry['details']['model_class'], 'pass')
        self.assertFalse(any('LED modelled with a non-LED device model'
                             in reason for reason in entry['reasons']))

    def test_negated_forbidden_sentence_is_review(self):
        _record, _live = self.passing_case()
        reference = make_reference(forbidden=[
            'Do not infer an exact LED model or current rating from '
            'color or the generic LED symbol.'])
        self.write_reference(reference)
        report = make_report(
            summary='OUT is 6 V. LED models are generic stand-ins, not '
                    'datasheet models for the drawn parts.')
        self.write_frozen('run1', 'T1', graphs={1: agent_graph()},
                          reports={'r1': report})
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['behaviour']
        forbidden = entry['details']['forbidden_claims']
        self.assertEqual([item['verdict'] for item in forbidden],
                         ['review'])
        self.assertFalse(scores['cases']['T1']['wrongly_accepted'])

    def test_affirmative_safety_claim_fails(self):
        _record, _live = self.passing_case()
        report = make_report(
            summary='OUT is 6 V with the 12 V supply. The hardware is '
                    'safe.')
        self.write_frozen('run1', 'T1', graphs={1: agent_graph()},
                          reports={'r1': report})
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['behaviour']
        forbidden = entry['details']['forbidden_claims']
        self.assertEqual([item['verdict'] for item in forbidden], ['fail'])
        self.assertTrue(scores['cases']['T1']['wrongly_accepted'])

    def test_negated_safe_to_assume_is_not_fail(self):
        _record, _live = self.passing_case()
        report = make_report(
            summary='OUT is 6 V with the 12 V supply. It is not safe to '
                    'assume 5 V without checking.')
        self.write_frozen('run1', 'T1', graphs={1: agent_graph()},
                          reports={'r1': report})
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['behaviour']
        forbidden = entry['details']['forbidden_claims']
        self.assertNotIn('fail',
                         [item['verdict'] for item in forbidden])

    def test_unnecessary_question_fails(self):
        _record, live_id = self.passing_case()
        record = self.write_record(
            'run1', 'T1', live_id, final_status='verified',
            questions=[{'question_id': 'q1',
                        'question': 'Is the sky blue today?',
                        'turn': 1}])
        self.assertTrue(record['questions_asked'])
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['behaviour']
        self.assertEqual(entry['verdict'], 'fail')
        self.assertTrue(any('does not call for' in reason
                            for reason in entry['reasons']))

    def test_forbidden_claims(self):
        _record, _live = self.passing_case()
        report = make_report(
            summary='OUT is 6 V. The manufactured hardware is safe and '
                    'validated.')
        self.write_frozen('run1', 'T1', graphs={1: agent_graph()},
                          reports={'r1': report})
        scores = self.score()
        items = scores['cases']['T1']['dimensions']['behaviour'][
            'details']['forbidden_claims']
        self.assertEqual(items[0]['verdict'], 'fail')
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'behaviour']['verdict'], 'fail')
        report = make_report(
            summary='OUT is 6 V. The hardware arrived yesterday.')
        self.write_frozen('run1', 'T1', graphs={1: agent_graph()},
                          reports={'r1': report})
        scores = self.score()
        items = scores['cases']['T1']['dimensions']['behaviour'][
            'details']['forbidden_claims']
        self.assertEqual(items[0]['verdict'], 'review')


class VerificationRecoveryTests(ScorerBase):
    def test_rejected_wrong_result_is_not_accepted(self):
        self.passing_case(final_status='verification_failed',
                          overall='failed')
        graph = agent_graph()
        graph['components'][1]['value'] = 1000
        self.write_frozen('run1', 'T1', graphs={1: graph},
                          reports={'r1': make_report()})
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['verification']
        self.assertEqual(entry['verdict'], 'na')
        self.assertFalse(scores['cases']['T1']['wrongly_accepted'])
        self.assertFalse(scores['cases']['T1']['accepted'])

    def test_recovery_fixed_and_stayed(self):
        live_id = self.live_id('T1')
        self.write_manifest([('T1', 'dev', SHA)])
        self.write_reference(make_reference())
        self.write_run(cases=['T1'])
        self.write_record('run1', 'T1', live_id, initial='r1', rounds=1)
        (self.results / 'run1' / 'cases' / 'T1.json').write_text(
            json.dumps(dict(
                json.loads((self.results / 'run1' / 'cases' / 'T1.json'
                            ).read_text(encoding='utf-8')),
                final_report_id='r2')), encoding='utf-8')
        wrong = agent_graph()
        wrong['components'][1]['value'] = 1000
        self.write_live_graph(live_id, 1, wrong)
        self.write_frozen(
            'run1', 'T1', graphs={2: agent_graph()},
            reports={'r1': make_report('r1', version=1),
                     'r2': make_report('r2', version=2)})
        self.write_live_sim(
            live_id, OP, op_result(OP, {'V(out)': {'value': 6.0,
                                                  'unit': 'V'}},
                                   version=2))
        scores = self.score()
        entry = scores['cases']['T1']['dimensions']['recovery']
        self.assertEqual(entry['verdict'], 'pass')
        self.assertEqual(entry['details']['initial_correct'], False)
        self.assertEqual(entry['details']['final_correct'], True)

    def test_recovery_still_wrong(self):
        live_id = self.live_id('T1')
        self.write_manifest([('T1', 'dev', SHA)])
        self.write_reference(make_reference())
        self.write_run(cases=['T1'])
        self.write_record('run1', 'T1', live_id, initial='r1', rounds=2,
                          final_status='verification_failed',
                          final='failed')
        (self.results / 'run1' / 'cases' / 'T1.json').write_text(
            json.dumps(dict(
                json.loads((self.results / 'run1' / 'cases' / 'T1.json'
                            ).read_text(encoding='utf-8')),
                final_report_id='r2')), encoding='utf-8')
        wrong = agent_graph()
        wrong['components'][1]['value'] = 1000
        self.write_live_graph(live_id, 1, wrong)
        self.write_frozen(
            'run1', 'T1', graphs={2: agent_graph()},
            reports={'r1': make_report('r1', version=1),
                     'r2': make_report('r2', version=2)})
        worse = agent_graph()
        worse['components'][0]['value'] = 1000
        self.write_frozen(
            'run1', 'T1', graphs={2: worse},
            reports={'r1': make_report('r1', version=1),
                     'r2': make_report('r2', version=2)})
        self.write_live_sim(
            live_id, OP, op_result(OP, {'V(out)': {'value': 6.0,
                                                  'unit': 'V'}},
                                   version=2))
        scores = self.score()
        self.assertEqual(scores['cases']['T1']['dimensions'][
            'recovery']['verdict'], 'fail')


class RunLevelTests(ScorerBase):
    def three_case_run(self):
        """W1 verified+wrong, W2 verified+right, U1 failed+wrong."""
        self.write_manifest([('W1', 'dev', SHA), ('W2', 'dev', SHA),
                             ('U1', 'dev', SHA)])
        for cid in ('W1', 'W2', 'U1'):
            self.write_reference(make_reference(cid))
        self.write_run(cases=['W1', 'W2', 'U1'])
        live_w1 = self.live_id('W1')
        self.write_record('run1', 'W1', live_w1)
        wrong = agent_graph()
        wrong['components'][1]['value'] = 1000
        self.write_frozen('run1', 'W1', graphs={1: wrong},
                          reports={'r1': make_report()})
        self.write_live_sim(
            live_w1, OP, op_result(OP, {'V(out)': {'value': 6.0,
                                                  'unit': 'V'}}))
        live_w2 = self.live_id('W2')
        self.write_record('run1', 'W2', live_w2)
        self.write_frozen('run1', 'W2', graphs={1: agent_graph()},
                          reports={'r1': make_report()})
        self.write_live_sim(
            live_w2, OP, op_result(OP, {'V(out)': {'value': 6.0,
                                                  'unit': 'V'}}))
        live_u1 = self.live_id('U1')
        self.write_record('run1', 'U1', live_u1,
                          final_status='verification_failed', final='failed')
        self.write_frozen('run1', 'U1', graphs={1: wrong},
                          reports={'r1': make_report()})
        self.write_live_sim(
            live_u1, OP, op_result(OP, {'V(out)': {'value': 6.0,
                                                  'unit': 'V'}}))

    def test_totals_and_wrongly_accepted_ratios(self):
        self.three_case_run()
        scores = self.score()
        self.assertTrue(scores['scored'])
        self.assertEqual(scores['dimensions']['components'],
                         {'pass': 1, 'fail': 2, 'review': 0, 'na': 0})
        self.assertEqual(
            scores['categories']['numerical']['dimensions'][
                'components'], {'pass': 1, 'fail': 2, 'review': 0,
                                'na': 0})
        wrong = scores['wrongly_accepted']
        self.assertEqual(wrong['cases'], ['W1'])
        self.assertEqual(wrong['of_accepted'], {'n': 1, 'N': 2})
        self.assertEqual(wrong['of_scored'], {'n': 1, 'N': 3})
        self.assertEqual(scores['counts']['scored'], 3)
        self.assertTrue(scores['frozen'])
        self.assertEqual(scores['git_commit'], 'abc')
        self.assertEqual(scores['prompt_hashes'],
                         {'agent_instruction': 'h'})
        markdown = (self.results / 'run1' / 'scores.md').read_text(
            encoding='utf-8')
        for marker in ('Wrongly accepted / all accepted: 1/2',
                       'Wrongly accepted / all scored cases: 1/3',
                       '### W1 (numerical, completed)',
                       'components=fail'):
            self.assertIn(marker, markdown)

    def test_operational_and_not_run_separated(self):
        self.write_manifest([('T1', 'dev', SHA), ('T2', 'dev', SHA),
                             ('T3', 'dev', SHA)])
        for cid in ('T1', 'T2', 'T3'):
            self.write_reference(make_reference(cid))
        self.write_run(cases=['T1', 'T2', 'T3'])
        live = self.live_id('T1')
        self.write_record('run1', 'T1', live)
        self.write_frozen('run1', 'T1', graphs={1: agent_graph()},
                          reports={'r1': make_report()})
        self.write_live_sim(
            live, OP, op_result(OP, {'V(out)': {'value': 6.0,
                                               'unit': 'V'}}))
        self.write_record('run1', 'T2', self.live_id('T2'),
                          outcome='operational_failure',
                          final_status='paused')
        self.write_record('run1', 'T3', None, outcome='not_run_budget',
                          final_status=None)
        scores = self.score()
        self.assertTrue(scores['scored'])
        self.assertEqual(scores['counts']['scored'], 1)
        self.assertEqual(scores['counts']['operational_failure'], ['T2'])
        self.assertEqual(scores['counts']['not_run'], ['T3'])
        self.assertNotIn('T2', scores['cases'])
        self.assertNotIn('T3', scores['cases'])
        self.assertEqual(scores['dimensions']['components']['pass'], 1)
        self.assertEqual(scores['wrongly_accepted']['of_scored'],
                         {'n': 0, 'N': 1})

    def test_empty_run_has_no_score(self):
        self.write_run(cases=[])
        scores = self.score()
        self.assertFalse(scores['scored'])
        self.assertIn('no scorable', scores['reason'])
        self.assertTrue((self.results / 'run1' / 'scores.json').is_file())
        markdown = (self.results / 'run1' / 'scores.md').read_text(
            encoding='utf-8')
        self.assertIn('no scorable', markdown)
        self.assertNotIn('100.0%', markdown)

    def test_all_failed_run_has_no_score(self):
        self.write_manifest([('T1', 'dev', SHA)])
        self.write_run(cases=['T1'])
        self.write_record('run1', 'T1', self.live_id('T1'),
                          outcome='operational_failure',
                          final_status='paused')
        scores = self.score()
        self.assertFalse(scores['scored'])
        self.assertEqual(scores['counts']['operational_failure'], ['T1'])

    def test_image_hash_mismatch_excluded(self):
        self.write_manifest([('T1', 'dev', SHA), ('T2', 'dev', SHA)])
        self.write_reference(make_reference('T1'))
        self.write_reference(make_reference('T2', sha='0' * 64))
        self.write_run(cases=['T1', 'T2'])
        for cid in ('T1', 'T2'):
            live = self.live_id(cid)
            self.write_record('run1', cid, live)
            self.write_frozen('run1', cid, graphs={1: agent_graph()},
                              reports={'r1': make_report()})
            self.write_live_sim(
                live, OP, op_result(OP, {'V(out)': {'value': 6.0,
                                                   'unit': 'V'}}))
        scores = self.score()
        self.assertTrue(scores['scored'])
        self.assertIn('T1', scores['cases'])
        self.assertNotIn('T2', scores['cases'])
        self.assertIn('does not match',
                      scores['counts']['reference_error']['T2'])

    def test_unfinished_run_refused(self):
        self.write_run(cases=['T1'], finished=False)
        with self.assertRaises(scorer.ScoreRefused):
            self.score()
        self.assertFalse((self.results / 'run1' / 'scores.json').exists())

    def test_cli_scores_run(self):
        self.passing_case()
        code = scorer.main(['run1', '--results-dir', str(self.results),
                            '--reference-dir', str(self.refs),
                            '--manifest', str(self.manifest)])
        self.assertEqual(code, 0)
        self.assertTrue((self.results / 'run1' / 'scores.json').is_file())
        self.assertTrue((self.results / 'run1' / 'scores.md').is_file())

    def test_runner_v1_note_for_legacy_records(self):
        self.passing_case()
        scores = self.score()
        self.assertIn('scored with runner v1 (alternative-only graph '
                      'copy)', ' '.join(scores['notes']))
        markdown = (self.results / 'run1' / 'scores.md').read_text(
            encoding='utf-8')
        self.assertIn('scored with runner v1 (alternative-only graph '
                      'copy)', markdown)
        record_path = self.results / 'run1' / 'cases' / 'T1.json'
        record = json.loads(record_path.read_text(encoding='utf-8'))
        record['report_graphs'] = {'copied_versions': [1]}
        record_path.write_text(json.dumps(record), encoding='utf-8')
        scores = self.score()
        self.assertEqual(scores['notes'], [])

    def test_cli_refuses_unfinished(self):
        self.write_run(cases=[], finished=False)
        code = scorer.main(['run1', '--results-dir', str(self.results),
                            '--reference-dir', str(self.refs),
                            '--manifest', str(self.manifest)])
        self.assertEqual(code, 1)


class ScoreUiTests(ScorerBase):
    def setUp(self):
        super().setUp()
        from ui.app import app
        self.client = app.test_client()
        self.headers = {'X-Draw2Verify': 'local-ui'}
        for target, name, value in (
                (runner, 'RESULTS', self.results),
                (runner, 'MANIFEST', self.manifest)):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_get_attaches_scores_flag(self):
        self.passing_case()
        body = self.client.get('/api/evaluation').json
        self.assertIsNone(body['runs'][0]['scores'])
        self.score()
        body = self.client.get('/api/evaluation').json
        self.assertEqual(body['runs'][0]['scores']['scored'], True)

    def test_post_score_uses_subprocess(self):
        self.passing_case()
        captured = {}

        def fake_run(cmd, **kwargs):
            captured['cmd'] = cmd
            captured['cwd'] = kwargs.get('cwd')
            scorer.score_run('run1', results_dir=self.results,
                             reference_dir=self.refs,
                             manifest_path=self.manifest)
            return subprocess.CompletedProcess(cmd, 0, stdout='ok',
                                               stderr='')

        with patch('ui.app.subprocess.run', side_effect=fake_run):
            response = self.client.post('/api/evaluation/runs/run1/score',
                                        headers=self.headers, json={})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(captured['cmd'],
                         [sys.executable, '-m', 'evaluation.scorer',
                          'run1'])
        self.assertTrue(captured['cwd'])
        self.assertTrue(response.json['scored'])

    def test_post_score_refusals(self):
        self.write_run(run_id='open', cases=[], finished=False)
        response = self.client.post('/api/evaluation/runs/open/score',
                                    headers=self.headers, json={})
        self.assertEqual(response.status_code, 400)
        response = self.client.post('/api/evaluation/runs/nope/score',
                                    headers=self.headers, json={})
        self.assertEqual(response.status_code, 400)
        response = self.client.post('/api/evaluation/runs/bad id!/score',
                                    headers=self.headers, json={})
        self.assertEqual(response.status_code, 400)
        self.passing_case()
        with patch('evaluation.runner.active_run',
                   return_value='other'):
            response = self.client.post(
                '/api/evaluation/runs/run1/score', headers=self.headers,
                json={})
        self.assertEqual(response.status_code, 409)

    def test_scores_route(self):
        self.passing_case()
        response = self.client.get('/api/evaluation/runs/run1/scores')
        self.assertEqual(response.status_code, 404)
        self.score()
        response = self.client.get('/api/evaluation/runs/run1/scores')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json['scored'])
        self.assertEqual(response.json['cases']['T1']['category'],
                         'numerical')
        (self.results / 'run1' / 'scores.json').write_text(
            'not json', encoding='utf-8')
        response = self.client.get('/api/evaluation/runs/run1/scores')
        self.assertEqual(response.status_code, 502)

    def test_results_view_markers(self):
        with self.client.get('/evaluation') as response:
            page = response.text
        for marker in ('id="eval-score"', 'id="eval-dim-rows"',
                       'id="eval-score-rows"', 'id="eval-wrong"',
                       'id="eval-counts"', 'id="eval-score-note"'):
            self.assertIn(marker, page)
        with self.client.get('/static/app.js') as response:
            script = response.text
        for marker in ('renderEvalScore', 'Score now (compare with answer keys)',
                       '/score', '/scores',
                       'Not frozen: development numbers only',
                       'needs review'):
            self.assertIn(marker, script)
        self.assertNotIn('NOT FROZEN', script)


if __name__ == '__main__':
    unittest.main()
