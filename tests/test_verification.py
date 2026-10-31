"""Offline tests for report format v2 and the verification service.

Crafted artifacts only (no ngspice, no network): sim result/samples files
are written directly with coherent hashes and measurements.
"""
import copy
import hashlib
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_kit import progress
from agent_kit.tools import registry
from agent_kit.tools.context import ToolContext, ToolError
from tests.test_loop import checklist_supported, evidence_obs
from verification import service as verification_service

ROOT = Path(__file__).resolve().parents[1]
SIM1 = '1111111111111111'
SIM2 = '2222222222222222'


def divider_graph(r1_value=10000, created_by='agent', note='original'):
    return {
        'created_by': created_by, 'note': note,
        'nodes': [{'id': 'vin', 'labels': []}, {'id': 'out', 'labels': []},
                  {'id': 'gnd', 'labels': ['ground']}],
        'ground_node': 'gnd',
        'components': [
            {'id': 'V1', 'type': 'voltage_source', 'value': 12, 'unit': 'V',
             'nodes': ['vin', 'gnd'], 'evidence_ids': ['E1'],
             'origin': 'drawn', 'model': None, 'notes': ''},
            {'id': 'R1', 'type': 'resistor', 'value': r1_value, 'unit': 'ohm',
             'nodes': ['vin', 'out'], 'evidence_ids': ['E1'],
             'origin': 'drawn', 'model': None, 'notes': ''},
            {'id': 'R2', 'type': 'resistor', 'value': 10000, 'unit': 'ohm',
             'nodes': ['out', 'gnd'], 'evidence_ids': ['E1'],
             'origin': 'drawn', 'model': None, 'notes': ''},
            {'id': 'RL', 'type': 'resistor', 'value': 10000, 'unit': 'ohm',
             'nodes': ['out', 'gnd'], 'evidence_ids': ['E1'],
             'origin': 'drawn', 'model': None, 'notes': ''},
            {'id': 'C1', 'type': 'capacitor', 'value': 100e-9, 'unit': 'F',
             'nodes': ['out', 'gnd'], 'evidence_ids': ['E1'],
             'origin': 'drawn', 'model': None, 'notes': ''},
        ],
        'assumptions': [],
        'uncertainties': [],
    }


def divider_report(sim1=SIM1, sim2=SIM2):
    return {
        'summary': ('OUT is 4 V because RL parallels R2; the R1 5k proposal '
                    'reaches 6 V.'),
        'analysis_status': 'complete',
        'original': {'graph_version': 1, 'goal_status': 'not_met',
                     'sim_ids': [sim1]},
        'alternatives': [{'id': 'A1', 'graph_version': 2,
                          'description': 'R1 at 5k instead of 10k.',
                          'goal_status': 'met', 'sim_ids': [sim2]}],
        'findings': [
            {'id': 'F1', 'claim': 'OUT measures 4 V with the drawn values.',
             'kind': 'measured', 'evidence_ids': ['E1'], 'sim_ids': [sim1],
             'checklist_ids': ['C1']},
            {'id': 'F2', 'claim': 'With the 5k R1 the output measures 6 V.',
             'kind': 'measured', 'evidence_ids': ['E2'], 'sim_ids': [sim2],
             'checklist_ids': ['C2']},
        ],
        'assumptions': [],
        'unresolved': [],
    }


class VerifyCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = patch.object(progress, 'RUNS', Path(self.tmp.name))
        runs.start()
        self.addCleanup(runs.stop)
        self.case = progress.create('Reach 6 V at OUT')
        self.ctx = ToolContext(self.case['id'])

    def setup_evidence_checklist(self):
        registry.dispatch('record_evidence', self.ctx,
                          {'evidence': evidence_obs('R1 reads 10k')})
        registry.dispatch('record_evidence', self.ctx,
                          {'evidence': evidence_obs('R2, RL read 10k')})
        registry.dispatch('set_checklist', self.ctx, {'items':
            checklist_supported() + [
                {'id': 'C2', 'question': 'Does R1 5k reach 6 V?',
                 'status': 'supported', 'evidence_ids': ['E2'], 'note': ''}]})

    def setup_graphs(self, r1_alt=5000):
        registry.dispatch('update_graph', self.ctx,
                          {'graph': divider_graph()})
        registry.dispatch('update_graph', self.ctx, {'graph': divider_graph(
            r1_value=r1_alt, created_by='alternative', note='R1 5k')})

    def craft_sim(self, sid, version, value, agree=True):
        graph_bytes = (self.ctx.case_dir / 'graphs' / f'v{version}.json'
                       ).read_bytes()
        sim_dir = self.ctx.resolve('simulations', sid)
        sim_dir.mkdir(parents=True, exist_ok=True)
        record = {
            'sim_id': sid, 'graph_version': version,
            'graph_sha256': hashlib.sha256(graph_bytes).hexdigest(),
            'analysis': {'type': 'op', 'probes': ['out']},
            'ngspice_version': 'ngspice-test',
            'status': 'completed', 'reason': None,
            'measurements': {'V(out)': {'value': value, 'unit': 'V'}},
            'independent_check': {'status': 'compared', 'detail': 'op',
                                  'agree': agree, 'rel_tol': 1e-3,
                                  'abs_tol': 1e-9, 'probes': {}},
            'assumptions': [],
            'artifacts': {'netlist': 'netlist.cir', 'log': 'ngspice.log',
                          'raw': 'output.raw', 'samples': 'samples.json'},
            'log_excerpt': None,
            'created_at': '2026-10-31T00:00:00+00:00',
        }
        (sim_dir / 'result.json').write_text(
            json.dumps(record, indent=2, sort_keys=True), encoding='utf-8')
        samples = {'analysis': 'op',
                   'scale': {'name': None, 'values': []},
                   'data': {'V(out)': {'unit': 'V', 'values': [value]}}}
        (sim_dir / 'samples.json').write_text(
            json.dumps(samples, indent=2, sort_keys=True), encoding='utf-8')
        (sim_dir / 'output.raw').write_bytes(b'fake raw bytes')
        case = progress.load(self.case['id'])
        case.setdefault('simulations', []).append(
            {'sim_id': sid, 'graph_version': version, 'type': 'op',
             'status': 'completed', 'stale': False})
        progress.save(case)
        return record

    def setup_clean_draft(self):
        self.setup_evidence_checklist()
        self.setup_graphs()
        self.craft_sim(SIM1, 1, 4.0)
        self.craft_sim(SIM2, 2, 6.0)
        return registry.dispatch('submit_report', self.ctx,
                                 {'report': divider_report()})

    def check_statuses(self, case):
        return {check['check_id']: check['status']
                for check in case['verification']['checks']}


class ReportV2Tests(VerifyCase):
    def test_accepts_original_not_met_with_met_alternative(self):
        result = self.setup_clean_draft()
        self.assertEqual(result['status'], 'draft_ready')
        record = json.loads((self.ctx.case_dir / 'reports' / 'r1.json')
                            .read_text(encoding='utf-8'))
        self.assertEqual(record['original']['goal_status'], 'not_met')
        self.assertEqual(record['alternatives'][0]['id'], 'A1')
        self.assertEqual(record['alternatives'][0]['goal_status'], 'met')
        self.assertEqual(record['label'], 'draft: not independently verified')
        self.assertIn('E1', record['evidence_sha256'])
        case = progress.load(self.case['id'])
        self.assertEqual(case['report']['graph_version'], 1)
        self.assertEqual(case['status'], 'draft_ready')

    def test_rejects_alternative_not_created_by_alternative(self):
        self.setup_evidence_checklist()
        registry.dispatch('update_graph', self.ctx,
                          {'graph': divider_graph()})
        report = divider_report()
        report['alternatives'][0]['graph_version'] = 1
        report['alternatives'][0]['sim_ids'] = []
        with self.assertRaises(ToolError) as raised:
            registry.dispatch('submit_report', self.ctx, {'report': report})
        self.assertIn('created_by "alternative"', str(raised.exception))

    def test_rejects_alternative_chain_miss(self):
        self.setup_evidence_checklist()
        self.setup_graphs()
        path = self.ctx.case_dir / 'graphs' / 'v2.json'
        graph = json.loads(path.read_text(encoding='utf-8'))
        graph['parent_version'] = 99
        path.write_text(json.dumps(graph, indent=2, sort_keys=True),
                        encoding='utf-8')
        self.craft_sim(SIM1, 1, 4.0)
        self.craft_sim(SIM2, 2, 6.0)
        with self.assertRaises(ToolError) as raised:
            registry.dispatch('submit_report', self.ctx,
                              {'report': divider_report()})
        self.assertIn('does not descend', str(raised.exception))

    def test_rejects_alternative_sim_cited_under_original(self):
        self.setup_clean_draft()
        report = divider_report()
        report['original']['sim_ids'] = [SIM2]
        with self.assertRaises(ToolError) as raised:
            registry.dispatch('submit_report', self.ctx, {'report': report})
        self.assertIn('another graph version', str(raised.exception))

    def test_rejects_stale_sim(self):
        self.setup_evidence_checklist()
        self.setup_graphs()
        self.craft_sim(SIM1, 1, 4.0)
        case = progress.load(self.case['id'])
        case['simulations'][0]['stale'] = True
        progress.save(case)
        report = divider_report()
        report['original']['sim_ids'] = [SIM1]
        report['alternatives'] = []
        report['findings'] = [report['findings'][0]]
        report['unresolved'] = [{'checklist_id': 'C2',
                                 'text': 'Proposal not tested.'}]
        with self.assertRaises(ToolError) as raised:
            registry.dispatch('submit_report', self.ctx, {'report': report})
        self.assertIn('stale', str(raised.exception))

    def test_rejects_goal_status_without_support(self):
        self.setup_evidence_checklist()
        registry.dispatch('update_graph', self.ctx,
                          {'graph': divider_graph()})
        report = divider_report()
        report['original'] = {'graph_version': 1, 'goal_status': 'met',
                              'sim_ids': []}
        report['alternatives'] = []
        report['findings'] = [{
            'id': 'F1', 'claim': 'R1 looks like 10k.', 'kind': 'observed',
            'evidence_ids': ['E1'], 'sim_ids': [],
            'checklist_ids': ['C1']}]
        report['unresolved'] = [{'checklist_id': 'C2',
                                 'text': 'Left open.'}]
        with self.assertRaises(ToolError) as raised:
            registry.dispatch('submit_report', self.ctx, {'report': report})
        self.assertIn('needs a sim_id or a calculated finding',
                      str(raised.exception))

    def test_accepts_calculated_finding_as_goal_support(self):
        self.setup_evidence_checklist()
        registry.dispatch('update_graph', self.ctx,
                          {'graph': divider_graph()})
        report = divider_report()
        report['original'] = {'graph_version': 1, 'goal_status': 'not_met',
                              'sim_ids': []}
        report['alternatives'] = []
        report['findings'] = [{
            'id': 'F1', 'claim': 'Divider math gives 4 V at OUT.',
            'kind': 'calculated', 'evidence_ids': ['E1'], 'sim_ids': [],
            'checklist_ids': ['C1']}]
        report['unresolved'] = [{'checklist_id': 'C2',
                                 'text': 'Left open.'}]
        result = registry.dispatch('submit_report', self.ctx,
                                   {'report': report})
        self.assertEqual(result['status'], 'draft_ready')


class VerificationTests(VerifyCase):
    def test_clean_report_is_inconclusive_never_passed(self):
        self.setup_clean_draft()
        case = verification_service.verify_case(self.case['id'])
        self.assertEqual(case['status'], 'verification_inconclusive')
        summary = case['verification']
        self.assertEqual(summary['overall'], 'inconclusive')
        self.assertNotEqual(summary['overall'], 'passed')
        self.assertEqual(self.check_statuses(case), {
            'structure': 'pass', 'simulation': 'pass',
            'checklist': 'inconclusive', 'image': 'not_run',
            'claims': 'not_run'})
        self.assertEqual(summary['goal_summary']['original'],
                         {'graph_version': 1, 'goal_status': 'not_met'})
        self.assertEqual(summary['goal_summary']['alternatives'],
                         [{'id': 'A1', 'graph_version': 2,
                           'goal_status': 'met'}])
        stored = json.loads((self.ctx.case_dir / 'verification' / 'v1.json')
                            .read_text(encoding='utf-8'))
        self.assertEqual(stored['overall'], 'inconclusive')
        self.assertFalse(stored['snapshot_changed'])
        self.assertIn('graphs', stored['snapshot'])
        self.assertFalse(summary['stale'])

    def test_wrong_measured_value_fails(self):
        self.setup_evidence_checklist()
        self.setup_graphs()
        self.craft_sim(SIM1, 1, 4.0)
        self.craft_sim(SIM2, 2, 6.0)
        report = divider_report()
        report['findings'][0]['claim'] = 'OUT measures 9 V, clearly wrong.'
        registry.dispatch('submit_report', self.ctx, {'report': report})
        case = verification_service.verify_case(self.case['id'])
        self.assertEqual(case['status'], 'verification_failed')
        self.assertEqual(case['verification']['overall'], 'failed')
        self.assertEqual(self.check_statuses(case)['simulation'], 'fail')
        blob = json.dumps(case['verification'])
        self.assertIn('unmatched_number', blob)

    def test_id_only_in_prose_fails(self):
        self.setup_evidence_checklist()
        self.setup_graphs()
        self.craft_sim(SIM1, 1, 4.0)
        self.craft_sim(SIM2, 2, 6.0)
        report = divider_report()
        report['findings'][0]['claim'] = ('OUT measures 4 V and E2 confirms '
                                          'the wiring.')
        registry.dispatch('submit_report', self.ctx, {'report': report})
        case = verification_service.verify_case(self.case['id'])
        self.assertEqual(case['verification']['overall'], 'failed')
        self.assertEqual(self.check_statuses(case)['structure'], 'fail')
        blob = json.dumps(case['verification'])
        self.assertIn('cited_in_prose', blob)

    def test_circuit_names_and_target_value_pass(self):
        self.setup_evidence_checklist()
        self.setup_graphs()
        self.craft_sim(SIM1, 1, 4.0)
        self.craft_sim(SIM2, 2, 6.0)
        report = divider_report()
        report['summary'] += ' C1 100nF rides on OUT.'
        report['findings'][0]['claim'] = 'OUT = 4 V, not 6 V.'
        registry.dispatch('submit_report', self.ctx, {'report': report})
        case = verification_service.verify_case(self.case['id'])
        statuses = self.check_statuses(case)
        self.assertEqual(statuses['structure'], 'pass')
        self.assertEqual(statuses['simulation'], 'pass')
        self.assertEqual(case['verification']['overall'], 'inconclusive')

    def test_task_target_covers_number_without_report_sim(self):
        self.setup_evidence_checklist()
        registry.dispatch('update_graph', self.ctx,
                          {'graph': divider_graph()})
        self.craft_sim(SIM1, 1, 4.0)
        report = divider_report()
        report['original'] = {'graph_version': 1, 'goal_status': 'not_met',
                              'sim_ids': [SIM1]}
        report['alternatives'] = []
        report['findings'] = [{
            'id': 'F1', 'claim': 'OUT = 4 V, short of the 6 V target.',
            'kind': 'measured', 'evidence_ids': ['E1'], 'sim_ids': [SIM1],
            'checklist_ids': ['C1']}]
        report['unresolved'] = [{'checklist_id': 'C2', 'text': 'Left open.'}]
        registry.dispatch('submit_report', self.ctx, {'report': report})
        case = verification_service.verify_case(self.case['id'])
        self.assertEqual(self.check_statuses(case)['simulation'], 'pass')

    def test_checklist_id_hidden_in_prose_still_fails(self):
        self.setup_evidence_checklist()
        self.setup_graphs()
        self.craft_sim(SIM1, 1, 4.0)
        self.craft_sim(SIM2, 2, 6.0)
        report = divider_report()
        report['findings'][0]['claim'] = 'OUT measures 4 V (see C3).'
        registry.dispatch('submit_report', self.ctx, {'report': report})
        case = verification_service.verify_case(self.case['id'])
        self.assertEqual(case['verification']['overall'], 'failed')
        self.assertEqual(self.check_statuses(case)['structure'], 'fail')
        self.assertIn('cited_in_prose', json.dumps(case['verification']))

    def test_invented_number_still_fails(self):
        self.setup_evidence_checklist()
        self.setup_graphs()
        self.craft_sim(SIM1, 1, 4.0)
        self.craft_sim(SIM2, 2, 6.0)
        report = divider_report()
        report['findings'][0]['claim'] = 'OUT measures 5.2 V.'
        registry.dispatch('submit_report', self.ctx, {'report': report})
        case = verification_service.verify_case(self.case['id'])
        self.assertEqual(case['verification']['overall'], 'failed')
        self.assertEqual(self.check_statuses(case)['simulation'], 'fail')
        self.assertIn('unmatched_number', json.dumps(case['verification']))

    def test_edited_graph_file_fails_simulation(self):
        self.setup_clean_draft()
        path = self.ctx.case_dir / 'graphs' / 'v1.json'
        graph = json.loads(path.read_text(encoding='utf-8'))
        graph['note'] = 'edited after simulation'
        path.write_text(json.dumps(graph, indent=2, sort_keys=True),
                        encoding='utf-8')
        case = verification_service.verify_case(self.case['id'])
        self.assertEqual(case['verification']['overall'], 'failed')
        self.assertEqual(self.check_statuses(case)['simulation'], 'fail')
        self.assertIn('graph_sha256 mismatch',
                      json.dumps(case['verification']))

    def test_disagreeing_independent_check_fails(self):
        self.setup_evidence_checklist()
        self.setup_graphs()
        self.craft_sim(SIM1, 1, 4.0, agree=False)
        self.craft_sim(SIM2, 2, 6.0)
        registry.dispatch('submit_report', self.ctx,
                          {'report': divider_report()})
        case = verification_service.verify_case(self.case['id'])
        self.assertEqual(case['verification']['overall'], 'failed')
        self.assertIn('disagree', json.dumps(case['verification']))

    def test_tampered_evidence_fails(self):
        self.setup_clean_draft()
        path = self.ctx.case_dir / 'evidence' / 'E1.json'
        record = json.loads(path.read_text(encoding='utf-8'))
        record['observation'] = 'tampered after submit'
        path.write_text(json.dumps(record, indent=2, sort_keys=True),
                        encoding='utf-8')
        case = verification_service.verify_case(self.case['id'])
        self.assertEqual(case['verification']['overall'], 'failed')
        self.assertEqual(self.check_statuses(case)['structure'], 'fail')
        self.assertIn('no longer matches its hash',
                      json.dumps(case['verification']))

    def test_snapshot_change_mid_run_is_inconclusive(self):
        self.setup_clean_draft()
        from verification import verify_claims

        def tamper_then_skip(ctx, report, case):
            path = ctx.resolve('evidence', 'E1.json')
            record = json.loads(path.read_text(encoding='utf-8'))
            record['observation'] = 'moved mid-run'
            path.write_text(json.dumps(record, indent=2, sort_keys=True),
                            encoding='utf-8')
            return {'check_id': 'claims', 'status': 'not_run', 'issues': [],
                    'notes': ['claims judgment runs in step 2.']}

        with patch.object(verify_claims, 'run', side_effect=tamper_then_skip):
            case = verification_service.verify_case(self.case['id'])
        self.assertEqual(case['verification']['overall'], 'inconclusive')
        self.assertEqual(case['status'], 'verification_inconclusive')
        stored = json.loads((self.ctx.case_dir / 'verification' / 'v1.json')
                            .read_text(encoding='utf-8'))
        self.assertTrue(stored['snapshot_changed'])

    def test_check_exception_is_inconclusive(self):
        self.setup_clean_draft()
        from verification import verify_simulation
        with patch.object(verify_simulation, 'run',
                          side_effect=RuntimeError('boom')):
            case = verification_service.verify_case(self.case['id'])
        self.assertEqual(self.check_statuses(case)['simulation'],
                         'inconclusive')
        self.assertEqual(case['verification']['overall'], 'inconclusive')
        self.assertEqual(case['status'], 'verification_inconclusive')

    def test_verification_files_are_immutable(self):
        self.setup_clean_draft()
        verification_service.verify_case(self.case['id'])
        first = (self.ctx.case_dir / 'verification' / 'v1.json').read_bytes()
        case = progress.load(self.case['id'])
        case['status'] = 'draft_ready'
        progress.save(case)
        verification_service.verify_case(self.case['id'])
        self.assertTrue(
            (self.ctx.case_dir / 'verification' / 'v2.json').is_file())
        self.assertEqual(
            (self.ctx.case_dir / 'verification' / 'v1.json').read_bytes(),
            first)

    def test_verification_needs_draft_ready(self):
        self.setup_clean_draft()
        case = progress.load(self.case['id'])
        case['status'] = 'paused'
        progress.save(case)
        with self.assertRaises(ValueError):
            verification_service.verify_case(self.case['id'])

    def test_verification_package_is_independent(self):
        self.setup_clean_draft()
        before = set(sys.modules)
        verification_service.verify_case(self.case['id'])
        leaked = {name for name in set(sys.modules) - before
                  if name == 'agent.loop' or name.startswith('agent.loop.')
                  or name == 'evaluation' or name.startswith('evaluation.')
                  or 'ground_truth' in name}
        self.assertEqual(leaked, set())
        tokens = ['conversation.json', 'calls/', 'agent.loop',
                  'agent import loop', 'ground_truth', 'evaluation']
        for path in sorted((ROOT / 'verification').glob('*.py')):
            text = path.read_text(encoding='utf-8')
            for token in tokens:
                self.assertNotIn(token, text, f'{path.name}: {token!r}')

    def test_verify_route_returns_202_and_job_completes(self):
        from ui import jobs
        from ui.app import app
        previous = jobs.set_executor(jobs.SynchronousExecutor())
        self.addCleanup(jobs.set_executor, previous)
        self.setup_clean_draft()
        client = app.test_client()
        headers = {'X-Draw2Verify': 'local-ui'}
        response = client.post('/api/cases/%s/verify' % self.case['id'],
                               headers=headers, json={})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json['status'], 'verification_inconclusive')
        summary = response.json['verification']
        self.assertEqual(summary['overall'], 'inconclusive')
        self.assertEqual(
            {check['check_id']: check['status']
             for check in summary['checks']},
            {'structure': 'pass', 'simulation': 'pass',
             'checklist': 'inconclusive', 'image': 'not_run',
             'claims': 'not_run'})
        fetched = client.get('/api/cases/%s' % self.case['id']).json
        self.assertEqual(fetched['verification']['overall'], 'inconclusive')
        self.assertEqual(
            fetched['report_summary']['alternatives'][0]['goal_status'],
            'met')


if __name__ == '__main__':
    unittest.main()
