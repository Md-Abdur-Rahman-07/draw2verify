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

from PIL import Image

from agent_kit import client, progress
from agent_kit.errors import ModelResponseError, ModelServiceError
from agent_kit.tools import registry
from agent_kit.tools.context import ToolContext, ToolError
from tests.test_loop import (
    FakeModel,
    checklist_supported,
    evidence_obs,
    make_response,
)
from verification import service as verification_service
from verification import verify_claims, verify_image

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
        guard = patch.object(client, 'respond',
                             side_effect=AssertionError('model not stubbed'))
        guard.start()
        self.addCleanup(guard.stop)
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
            'checklist': 'pass', 'image': 'inconclusive',
            'claims': 'inconclusive'})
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

    def test_case_summary_checks_carry_notes(self):
        self.setup_clean_draft()
        case = verification_service.verify_case(self.case['id'])
        checks = case['verification']['checks']
        self.assertEqual(len(checks), 5)
        for check in checks:
            self.assertIsInstance(check.get('notes'), list)
            self.assertTrue(all(isinstance(note, str)
                                for note in check['notes']))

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

    def test_device_current_matches_measured_claim(self):
        self.setup_evidence_checklist()
        self.setup_graphs()
        self.craft_sim(SIM1, 1, 4.0)
        self.craft_sim(SIM2, 2, 6.0)
        sim_dir = self.ctx.resolve('simulations', SIM1)
        record = json.loads((sim_dir / 'result.json').read_text(
            encoding='utf-8'))
        record['measurements']['I(R1)'] = {'value': 0.0008, 'unit': 'A'}
        (sim_dir / 'result.json').write_text(
            json.dumps(record, indent=2, sort_keys=True), encoding='utf-8')
        samples = json.loads((sim_dir / 'samples.json').read_text(
            encoding='utf-8'))
        samples['data']['I(R1)'] = {'unit': 'A', 'values': [0.0008]}
        (sim_dir / 'samples.json').write_text(
            json.dumps(samples, indent=2, sort_keys=True), encoding='utf-8')
        report = divider_report()
        report['findings'][0]['claim'] = ('OUT measures 4 V; R1 carries '
                                          '0.8 mA.')
        registry.dispatch('submit_report', self.ctx, {'report': report})
        case = verification_service.verify_case(self.case['id'])
        self.assertEqual(self.check_statuses(case)['simulation'], 'pass')
        self.assertNotIn('unmatched_number',
                         json.dumps(case['verification']))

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

    def test_not_applicable_reported_once_as_note(self):
        self.setup_evidence_checklist()
        self.setup_graphs()
        self.craft_sim(SIM1, 1, 4.0)
        self.craft_sim(SIM2, 2, 6.0)
        for sid in (SIM1, SIM2):
            sim_dir = self.ctx.resolve('simulations', sid)
            record = json.loads((sim_dir / 'result.json').read_text(
                encoding='utf-8'))
            record['independent_check'] = {'status': 'not_applicable',
                                           'reason': 'nonlinear devices'}
            (sim_dir / 'result.json').write_text(
                json.dumps(record, indent=2, sort_keys=True),
                encoding='utf-8')
        registry.dispatch('submit_report', self.ctx,
                          {'report': divider_report()})
        case = verification_service.verify_case(self.case['id'])
        sim = [check for check in case['verification']['checks']
               if check['check_id'] == 'simulation'][0]
        self.assertEqual(sim['status'], 'pass')
        self.assertEqual(sim['issues'], [])
        self.assertEqual(len(sim['notes']), 2)
        self.assertTrue(all('not applicable' in note
                            for note in sim['notes']))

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
        env = patch.dict(os.environ, {'MODEL_API_KEY': 'test-key-123'})
        env.start()
        self.addCleanup(env.stop)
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
             'checklist': 'pass', 'image': 'inconclusive',
             'claims': 'inconclusive'})
        fetched = client.get('/api/cases/%s' % self.case['id']).json
        self.assertEqual(fetched['verification']['overall'], 'inconclusive')
        self.assertEqual(
            fetched['report_summary']['alternatives'][0]['goal_status'],
            'met')


def divider_reading(node_ids=('vin', 'out', 'gnd'), ground='gnd', values=None,
                    drop=(), nulls=()):
    vin, out, gnd = node_ids
    values = values or {}
    nulls = set(nulls)
    drop = set(drop)

    def comp(cid, ctype, value, unit, terminals):
        if cid in nulls:
            value = None
        if cid in values:
            value, unit = values[cid]
        return {'id': cid, 'type': ctype, 'value': value, 'unit': unit,
                'nodes': list(terminals)}

    comps = [
        comp('V1', 'voltage_source', 12, 'V', [vin, gnd]),
        comp('R1', 'resistor', 10000, 'ohm', [vin, out]),
        comp('R2', 'resistor', 10000, 'ohm', [out, gnd]),
        comp('RL', 'resistor', 10000, 'ohm', [out, gnd]),
        comp('C1', 'capacitor', 100, 'nF', [out, gnd]),
    ]
    return {
        'components': [entry for entry in comps if entry['id'] not in drop],
        'nodes': [{'id': vin, 'labels': []}, {'id': out, 'labels': []},
                  {'id': gnd,
                   'labels': ['ground'] if gnd == ground else []}],
        'ground_node': ground,
        'uncertainties': [],
    }


def judge_all_supported():
    return {
        'findings': [
            {'finding_id': 'F1', 'verdict': 'supported',
             'reason': 'Matches the cited sim value.'},
            {'finding_id': 'F2', 'verdict': 'supported',
             'reason': 'Matches the cited sim value.'},
        ],
        'goal_status': {
            'original': 'agree',
            'alternatives': [{'id': 'A1', 'assessment': 'agree'}],
        },
        'task_coverage': {'addressed': True, 'missing': []},
        'overclaims': [],
    }


class ModelCase(VerifyCase):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, {'VERIFIER_MODEL': 'fake-model',
                                      'MODEL_API_KEY': 'test-key-123'})
        env.start()
        self.addCleanup(env.stop)
        Image.new('RGB', (64, 48), 'white').save(
            self.ctx.case_dir / 'original.png')
        self.fake = FakeModel([])
        responder = patch.object(client, 'respond', self.fake)
        responder.start()
        self.addCleanup(responder.stop)

    def draft_record(self):
        self.setup_clean_draft()
        record = json.loads((self.ctx.case_dir / 'reports' / 'r1.json')
                            .read_text(encoding='utf-8'))
        return record, progress.load(self.case['id'])

    def reading_response(self, reading, **kwargs):
        return make_response(text=json.dumps(reading), **kwargs)

    def judge_response(self, judgment, **kwargs):
        return make_response(text=json.dumps(judgment), **kwargs)


class BlindImageTests(ModelCase):
    def test_blind_call_sees_only_image_and_instructions(self):
        record, case = self.draft_record()
        self.fake.script = [self.reading_response(divider_reading())]
        result = verify_image.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'pass')
        self.assertEqual(len(self.fake.calls), 1)
        call = self.fake.calls[0]
        self.assertEqual(call['role'], 'verifier')
        self.assertEqual(call['instructions'],
                         verify_image.BLIND_READER_INSTRUCTIONS)
        self.assertEqual(len(call['messages']), 1)
        content = call['messages'][0]['content']
        self.assertEqual(len(content), 1)
        self.assertEqual(content[0]['type'], 'input_image')
        blob = json.dumps(call['messages'])
        for secret in ('Reach 6 V at OUT', 'parallels R2',
                       'R1 at 5k instead', 'OUT measures 4 V'):
            self.assertNotIn(secret, blob)

    def test_matching_reading_with_renamed_nodes_passes(self):
        record, case = self.draft_record()
        reading = divider_reading(node_ids=('X', 'Y', 'Z'), ground='Z',
                                  values={'R1': (10, 'kOhm')})
        self.fake.script = [self.reading_response(reading)]
        result = verify_image.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'pass')
        self.assertIn('agreement', json.dumps(result['notes']))

    def test_wrong_value_fails_with_location(self):
        record, case = self.draft_record()
        reading = divider_reading(values={'R2': (1000, 'ohm')})
        self.fake.script = [self.reading_response(reading)]
        result = verify_image.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'fail')
        locations = [issue['location'] for issue in result['issues']]
        self.assertIn('R2', locations)
        self.assertIn('differs', json.dumps(result['issues']))

    def test_missing_component_fails(self):
        record, case = self.draft_record()
        reading = divider_reading(drop=('RL',))
        self.fake.script = [self.reading_response(reading)]
        result = verify_image.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'fail')
        self.assertIn('RL', [issue['location']
                             for issue in result['issues']])

    def test_swapped_led_polarity_fails(self):
        registry.dispatch('record_evidence', self.ctx,
                          {'evidence': evidence_obs('D1 drawn')})
        registry.dispatch('set_checklist', self.ctx,
                          {'items': checklist_supported()})
        registry.dispatch('update_graph', self.ctx, {'graph': {
            'created_by': 'agent', 'note': 'led',
            'nodes': [{'id': 'n1', 'labels': []},
                      {'id': 'gnd', 'labels': ['ground']}],
            'ground_node': 'gnd',
            'components': [
                {'id': 'D1', 'type': 'led', 'value': None, 'unit': '',
                 'nodes': ['n1', 'gnd'], 'evidence_ids': ['E1'],
                 'origin': 'drawn', 'model': 'LED_RED_GENERIC', 'notes': ''},
                {'id': 'R1', 'type': 'resistor', 'value': 1000, 'unit': 'ohm',
                 'nodes': ['n1', 'gnd'], 'evidence_ids': ['E1'],
                 'origin': 'drawn', 'model': None, 'notes': ''},
            ],
            'assumptions': [], 'uncertainties': []}})
        report = divider_report()
        report['original'] = {'graph_version': 1,
                              'goal_status': 'not_applicable', 'sim_ids': []}
        report['alternatives'] = []
        report['findings'] = [{
            'id': 'F1', 'claim': 'D1 is drawn with R1 to ground.',
            'kind': 'observed', 'evidence_ids': ['E1'], 'sim_ids': [],
            'checklist_ids': ['C1']}]
        registry.dispatch('submit_report', self.ctx, {'report': report})
        record = json.loads((self.ctx.case_dir / 'reports' / 'r1.json')
                            .read_text(encoding='utf-8'))
        reading = {
            'components': [
                {'id': 'D1', 'type': 'led', 'value': None, 'unit': '',
                 'nodes': ['gnd', 'n1']},
                {'id': 'R1', 'type': 'resistor', 'value': 1000,
                 'unit': 'ohm', 'nodes': ['n1', 'gnd']},
            ],
            'nodes': [{'id': 'n1', 'labels': []},
                      {'id': 'gnd', 'labels': ['ground']}],
            'ground_node': 'gnd',
            'uncertainties': [],
        }
        self.fake.script = [self.reading_response(reading)]
        result = verify_image.run(self.ctx, record,
                                  progress.load(self.case['id']))
        self.assertEqual(result['status'], 'fail')
        self.assertIn('D1', [issue['location']
                             for issue in result['issues']])
        self.assertIn('Polarity', json.dumps(result['issues']))

    def test_reader_null_value_fails(self):
        record, case = self.draft_record()
        reading = divider_reading(nulls=('R2',))
        self.fake.script = [self.reading_response(reading)]
        result = verify_image.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'fail')
        self.assertIn('R2', [issue['location']
                             for issue in result['issues']])

    def test_reader_null_ok_with_user_answer(self):
        registry.dispatch('record_evidence', self.ctx,
                          {'evidence': evidence_obs('R1 reads 10k')})
        registry.dispatch('record_evidence', self.ctx, {'evidence': {
            'kind': 'user_answer', 'source_image': 'original', 'region': None,
            'observation': 'R2 is 10k.', 'confidence': 'high',
            'uncertainty': None}})
        registry.dispatch('set_checklist', self.ctx,
                          {'items': checklist_supported()})
        graph = divider_graph()
        for entry in graph['components']:
            if entry['id'] == 'R2':
                entry['evidence_ids'] = ['E1', 'E2']
        registry.dispatch('update_graph', self.ctx, {'graph': graph})
        report = divider_report()
        report['original'] = {'graph_version': 1,
                              'goal_status': 'not_applicable', 'sim_ids': []}
        report['alternatives'] = []
        report['findings'] = [{
            'id': 'F1', 'claim': 'R2 is 10k per the user.',
            'kind': 'observed', 'evidence_ids': ['E1'], 'sim_ids': [],
            'checklist_ids': ['C1']}]
        registry.dispatch('submit_report', self.ctx, {'report': report})
        record = json.loads((self.ctx.case_dir / 'reports' / 'r1.json')
                            .read_text(encoding='utf-8'))
        reading = divider_reading(nulls=('R2',))
        self.fake.script = [self.reading_response(reading)]
        result = verify_image.run(self.ctx, record,
                                  progress.load(self.case['id']))
        self.assertEqual(result['status'], 'pass')

    def test_reader_null_ok_via_evidence_component_ids(self):
        registry.dispatch('record_evidence', self.ctx,
                          {'evidence': evidence_obs('R1 reads 10k')})
        registry.dispatch('set_checklist', self.ctx,
                          {'items': checklist_supported()})
        registry.dispatch('update_graph', self.ctx,
                          {'graph': divider_graph()})
        registry.dispatch('request_clarification', self.ctx,
                          {'question': 'What is the R2 value?',
                           'options': ['10k', '1k'],
                           'component_ids': ['R2']})
        progress.answer_clarification(self.case['id'], 'Q1',
                                      'R2 is 10k.')
        report = divider_report()
        report['original'] = {'graph_version': 1,
                              'goal_status': 'not_applicable', 'sim_ids': []}
        report['alternatives'] = []
        report['findings'] = [{
            'id': 'F1', 'claim': 'R2 is 10k per the user.',
            'kind': 'observed', 'evidence_ids': ['E1'], 'sim_ids': [],
            'checklist_ids': ['C1']}]
        registry.dispatch('submit_report', self.ctx, {'report': report})
        record = json.loads((self.ctx.case_dir / 'reports' / 'r1.json')
                            .read_text(encoding='utf-8'))
        reading = divider_reading(nulls=('R2',))
        self.fake.script = [self.reading_response(reading)]
        result = verify_image.run(self.ctx, record,
                                  progress.load(self.case['id']))
        self.assertEqual(result['status'], 'pass')
        self.assertIn('R2 value supplied by the user',
                      ' '.join(result['notes']))

    def test_reader_null_hint_names_component_ids(self):
        record, case = self.draft_record()
        reading = divider_reading(nulls=('R2',))
        self.fake.script = [self.reading_response(reading)]
        result = verify_image.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'fail')
        hints = [issue['requested_action']
                 for issue in result['issues']
                 if issue['location'] == 'R2']
        self.assertIn('Ask the user to confirm R2 '
                      '(include component_ids)', hints)


    def test_assumed_source_ignored(self):
        registry.dispatch('record_evidence', self.ctx,
                          {'evidence': evidence_obs('R1 reads 1k')})
        registry.dispatch('set_checklist', self.ctx,
                          {'items': checklist_supported()})
        registry.dispatch('update_graph', self.ctx, {'graph': {
            'created_by': 'agent', 'note': 'assumed supply',
            'nodes': [{'id': 'n1', 'labels': []},
                      {'id': 'gnd', 'labels': ['ground']}],
            'ground_node': 'gnd',
            'components': [
                {'id': 'V9', 'type': 'voltage_source', 'value': 5,
                 'unit': 'V', 'nodes': ['n1', 'gnd'],
                 'evidence_ids': ['E1'], 'origin': 'assumed', 'model': None,
                 'notes': ''},
                {'id': 'R1', 'type': 'resistor', 'value': 1000, 'unit': 'ohm',
                 'nodes': ['n1', 'gnd'], 'evidence_ids': ['E1'],
                 'origin': 'drawn', 'model': None, 'notes': ''},
            ],
            'assumptions': [{'id': 'ASM1', 'text': 'Assume a 5 V supply.',
                             'component_ids': ['V9']}],
            'uncertainties': []}})
        report = divider_report()
        report['original'] = {'graph_version': 1,
                              'goal_status': 'not_applicable', 'sim_ids': []}
        report['alternatives'] = []
        report['findings'] = [{
            'id': 'F1', 'claim': 'R1 is 1k to ground.',
            'kind': 'observed', 'evidence_ids': ['E1'], 'sim_ids': [],
            'checklist_ids': ['C1']}]
        registry.dispatch('submit_report', self.ctx, {'report': report})
        record = json.loads((self.ctx.case_dir / 'reports' / 'r1.json')
                            .read_text(encoding='utf-8'))
        reading = {
            'components': [{'id': 'R1', 'type': 'resistor', 'value': 1000,
                            'unit': 'ohm', 'nodes': ['n1', 'gnd']}],
            'nodes': [{'id': 'n1', 'labels': []},
                      {'id': 'gnd', 'labels': ['ground']}],
            'ground_node': 'gnd',
            'uncertainties': [],
        }
        self.fake.script = [self.reading_response(reading)]
        result = verify_image.run(self.ctx, record,
                                  progress.load(self.case['id']))
        self.assertEqual(result['status'], 'pass')

    def test_malformed_reader_json_is_inconclusive(self):
        record, case = self.draft_record()
        self.fake.script = [make_response(text='not json{{')]
        result = verify_image.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'inconclusive')
        self.assertIsNotNone(result['model_call'])

    def test_image_api_error_is_inconclusive(self):
        record, case = self.draft_record()
        self.fake.script = [ModelServiceError('busy', status_code=503,
                                              retryable=True)]
        result = verify_image.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'inconclusive')
        self.assertIsNone(result['model_call'])

    def test_cutoff_retry_then_passes(self):
        record, case = self.draft_record()
        self.fake.script = [
            ModelResponseError(
                'Model response incomplete: max_output_tokens'),
            self.reading_response(divider_reading()),
        ]
        result = verify_image.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'pass')
        self.assertEqual([call['max_output_tokens']
                          for call in self.fake.calls], [4096, 8192])

    def test_cutoff_twice_is_inconclusive(self):
        record, case = self.draft_record()
        self.fake.script = [
            ModelResponseError(
                'Model response incomplete: max_output_tokens'),
            ModelResponseError(
                'Model response incomplete: max_output_tokens'),
        ]
        result = verify_image.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'inconclusive')
        self.assertNotEqual(result['status'], 'pass')
        self.assertEqual(len(self.fake.calls), 2)

    def test_blind_cache_reused_only_on_full_match(self):
        record, case = self.draft_record()
        self.fake.script = [self.reading_response(divider_reading())]
        first = verify_image.run(self.ctx, record, case)
        self.assertEqual(first['status'], 'pass')
        self.assertEqual(len(self.fake.calls), 1)
        self.assertFalse(first['model_call']['reused'])
        second = verify_image.run(self.ctx, record, case)
        self.assertEqual(second['status'], 'pass')
        self.assertEqual(len(self.fake.calls), 1)
        self.assertTrue(second['model_call']['reused'])
        self.assertIn('reused', json.dumps(second['notes']))
        cache_path = self.ctx.case_dir / 'verification' / 'blind_reading.json'
        good = json.loads(cache_path.read_text(encoding='utf-8'))
        for key, bad in (('image_sha256', 'bad'), ('model', 'other-model'),
                         ('instructions_sha256', 'bad')):
            with self.subTest(key=key):
                tampered = dict(good)
                tampered[key] = bad
                cache_path.write_text(json.dumps(tampered), encoding='utf-8')
                calls_before = len(self.fake.calls)
                self.fake.script = [self.reading_response(divider_reading())]
                rerun = verify_image.run(self.ctx, record, case)
                self.assertEqual(rerun['status'], 'pass')
                self.assertEqual(len(self.fake.calls), calls_before + 1)
                self.assertFalse(rerun['model_call']['reused'])
        cache_path.write_text('not json', encoding='utf-8')
        calls_before = len(self.fake.calls)
        self.fake.script = [self.reading_response(divider_reading())]
        rerun = verify_image.run(self.ctx, record, case)
        self.assertEqual(rerun['status'], 'pass')
        self.assertEqual(len(self.fake.calls), calls_before + 1)


class D10OriginTests(ModelCase):
    def draft_with_c1(self, origin, user_answer):
        registry.dispatch('record_evidence', self.ctx,
                          {'evidence': evidence_obs('C1 smudged')})
        if user_answer:
            registry.dispatch('record_evidence', self.ctx, {'evidence': {
                'kind': 'user_answer', 'source_image': 'original',
                'region': None, 'observation': 'C1 is 100 nF.',
                'confidence': 'high', 'uncertainty': None}})
        registry.dispatch('set_checklist', self.ctx,
                          {'items': checklist_supported()})
        graph = divider_graph()
        for entry in graph['components']:
            if entry['id'] == 'C1':
                entry['origin'] = origin
                entry['evidence_ids'] = ['E1', 'E2'] if user_answer else ['E1']
        registry.dispatch('update_graph', self.ctx, {'graph': graph})
        report = divider_report()
        report['original'] = {'graph_version': 1,
                              'goal_status': 'not_applicable', 'sim_ids': []}
        report['alternatives'] = []
        report['findings'] = [{
            'id': 'F1', 'claim': 'C1 is 100 nF per the user.',
            'kind': 'observed', 'evidence_ids': ['E1'], 'sim_ids': [],
            'checklist_ids': ['C1']}]
        registry.dispatch('submit_report', self.ctx, {'report': report})
        record = json.loads((self.ctx.case_dir / 'reports' / 'r1.json')
                            .read_text(encoding='utf-8'))
        reading = divider_reading(nulls=('C1',))
        self.fake.script = [self.reading_response(reading)]
        return verify_image.run(self.ctx, record,
                                 progress.load(self.case['id']))

    def test_user_supplied_value_with_user_answer_passes_with_note(self):
        result = self.draft_with_c1('user_supplied', True)
        self.assertEqual(result['status'], 'pass')
        self.assertIn('C1 value supplied by the user; unreadable in the '
                      'image.', result['notes'])

    def test_drawn_user_confirmed_value_passes_with_note(self):
        result = self.draft_with_c1('drawn', True)
        self.assertEqual(result['status'], 'pass')
        self.assertIn('C1 value supplied by the user; unreadable in the '
                      'image.', result['notes'])

    def test_user_supplied_value_without_user_answer_fails(self):
        result = self.draft_with_c1('user_supplied', False)
        self.assertEqual(result['status'], 'fail')
        messages = [issue['message'] for issue in result['issues']]
        self.assertTrue(any('unreadable' in message
                            for message in messages))
        self.assertFalse(any('extra component' in message
                             for message in messages))

    def test_user_supplied_source_still_ignored(self):
        registry.dispatch('record_evidence', self.ctx,
                          {'evidence': evidence_obs('R1 reads 1k')})
        registry.dispatch('set_checklist', self.ctx,
                          {'items': checklist_supported()})
        registry.dispatch('update_graph', self.ctx, {'graph': {
            'created_by': 'agent', 'note': 'added supply',
            'nodes': [{'id': 'n1', 'labels': []},
                      {'id': 'gnd', 'labels': ['ground']}],
            'ground_node': 'gnd',
            'components': [
                {'id': 'V9', 'type': 'voltage_source', 'value': 5,
                 'unit': 'V', 'nodes': ['n1', 'gnd'],
                 'evidence_ids': ['E1'], 'origin': 'user_supplied',
                 'model': None, 'notes': ''},
                {'id': 'R1', 'type': 'resistor', 'value': 1000, 'unit': 'ohm',
                 'nodes': ['n1', 'gnd'], 'evidence_ids': ['E1'],
                 'origin': 'drawn', 'model': None, 'notes': ''},
            ],
            'assumptions': [],
            'uncertainties': []}})
        report = divider_report()
        report['original'] = {'graph_version': 1,
                              'goal_status': 'not_applicable', 'sim_ids': []}
        report['alternatives'] = []
        report['findings'] = [{
            'id': 'F1', 'claim': 'R1 is 1k to ground.',
            'kind': 'observed', 'evidence_ids': ['E1'], 'sim_ids': [],
            'checklist_ids': ['C1']}]
        registry.dispatch('submit_report', self.ctx, {'report': report})
        record = json.loads((self.ctx.case_dir / 'reports' / 'r1.json')
                            .read_text(encoding='utf-8'))
        reading = {
            'components': [{'id': 'R1', 'type': 'resistor', 'value': 1000,
                            'unit': 'ohm', 'nodes': ['n1', 'gnd']}],
            'nodes': [{'id': 'n1', 'labels': []},
                      {'id': 'gnd', 'labels': ['ground']}],
            'ground_node': 'gnd',
            'uncertainties': [],
        }
        self.fake.script = [self.reading_response(reading)]
        result = verify_image.run(self.ctx, record,
                                   progress.load(self.case['id']))
        self.assertEqual(result['status'], 'pass')

    def submit_failing_draft(self):
        self.setup_evidence_checklist()
        self.setup_graphs()
        self.craft_sim(SIM1, 1, 4.0)
        self.craft_sim(SIM2, 2, 6.0)
        report = divider_report()
        report['findings'][0]['claim'] = 'OUT measures 5.2 V with the drawn values.'
        registry.dispatch('submit_report', self.ctx, {'report': report})
        return report

    def test_repeated_issue_marked_in_case_and_feedback(self):
        from agent.loop import verification_feedback
        report = self.submit_failing_draft()
        self.fake.script = [self.reading_response(divider_reading()),
                            self.judge_response(judge_all_supported())]
        first = verification_service.verify_case(self.case['id'])
        self.assertEqual(first['status'], 'verification_failed')
        registry.dispatch('submit_report', self.ctx, {'report': report})
        self.fake.script = [self.judge_response(judge_all_supported())]
        second = verification_service.verify_case(self.case['id'])
        self.assertEqual(second['status'], 'verification_failed')
        record = json.loads((self.ctx.case_dir / 'verification' / 'v2.json')
                            .read_text(encoding='utf-8'))
        self.assertEqual(record['previous_verification_id'], 'v1')
        sim_checks = [check for check in second['verification']['checks']
                      if check['check_id'] == 'simulation']
        self.assertEqual(len(sim_checks), 1)
        self.assertTrue(sim_checks[0]['issues'])
        self.assertTrue(all(issue.get('repeated') is True
                            for issue in sim_checks[0]['issues']))
        feedback = verification_feedback(self.case['id'])
        self.assertIn('REPEATED from previous round', feedback)

    def test_verify_from_needs_human_review_when_unchanged(self):
        self.setup_clean_draft()
        self.fake.script = [self.reading_response(divider_reading()),
                            self.judge_response(judge_all_supported())]
        first = verification_service.verify_case(self.case['id'])
        self.assertEqual(first['status'], 'verified')
        stored = progress.load(self.case['id'])
        stored['status'] = 'needs_human_review'
        stored['correction_count'] = 3
        progress.save(stored)
        self.fake.script = [self.judge_response(judge_all_supported())]
        second = verification_service.verify_case(self.case['id'])
        self.assertEqual(second['status'], 'verified')
        self.assertEqual(second.get('correction_count'), 3)
        record = json.loads((self.ctx.case_dir / 'verification' / 'v2.json')
                            .read_text(encoding='utf-8'))
        self.assertEqual(record['previous_verification_id'], 'v1')
        self.assertEqual(record['changes']['report_fields'], [])
        calls = {entry['check_id']: entry
                 for entry in record['model_calls']}
        self.assertTrue(calls['image']['reused'])
        self.assertFalse(calls['claims']['reused'])
        v1_path = self.ctx.case_dir / 'verification' / 'v1.json'
        v1_record = json.loads(v1_path.read_text(encoding='utf-8'))
        self.assertIsNone(v1_record['previous_verification_id'])

    def test_verify_from_needs_human_review_refused_when_changed(self):
        self.setup_clean_draft()
        self.fake.script = [self.reading_response(divider_reading()),
                            self.judge_response(judge_all_supported())]
        verification_service.verify_case(self.case['id'])
        stored = progress.load(self.case['id'])
        stored['status'] = 'needs_human_review'
        stored['correction_count'] = 3
        progress.save(stored)
        report_path = self.ctx.case_dir / 'reports' / 'r1.json'
        report = json.loads(report_path.read_text(encoding='utf-8'))
        report['summary'] = 'Edited after verification.'
        report_path.write_text(json.dumps(report, indent=2, sort_keys=True)
                               + '\n', encoding='utf-8')
        with self.assertRaises(ValueError):
            verification_service.verify_case(self.case['id'])


class ClaimsJudgeTests(ModelCase):
    def test_judge_input_and_all_supported_pass(self):
        record, case = self.draft_record()
        self.fake.script = [self.judge_response(judge_all_supported())]
        result = verify_claims.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'pass')
        call = self.fake.calls[0]
        self.assertEqual(call['role'], 'verifier')
        self.assertEqual(call['instructions'],
                         verify_claims.CLAIMS_JUDGE_INSTRUCTIONS)
        kinds = [part['type'] for part in call['messages'][0]['content']]
        self.assertIn('input_text', kinds)
        self.assertIn('input_image', kinds)
        text = call['messages'][0]['content'][0]['text']
        for expected in ('Reach 6 V at OUT', 'OUT measures 4 V',
                         'V(out)', 'independent_check'):
            self.assertIn(expected, text)

    def test_unsupported_finding_fails(self):
        record, case = self.draft_record()
        judgment = judge_all_supported()
        judgment['findings'][0] = {'finding_id': 'F1',
                                   'verdict': 'unsupported',
                                   'reason': 'No sim shows 4 V.'}
        self.fake.script = [self.judge_response(judgment)]
        result = verify_claims.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'fail')
        self.assertIn('F1', [issue['location']
                             for issue in result['issues']])

    def test_uncertain_only_is_inconclusive(self):
        record, case = self.draft_record()
        judgment = judge_all_supported()
        judgment['findings'][0]['verdict'] = 'uncertain'
        self.fake.script = [self.judge_response(judgment)]
        result = verify_claims.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'inconclusive')

    def test_missing_verdict_is_inconclusive(self):
        record, case = self.draft_record()
        judgment = judge_all_supported()
        judgment['findings'] = judgment['findings'][:1]
        self.fake.script = [self.judge_response(judgment)]
        result = verify_claims.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'inconclusive')

    def test_cutoff_retry_then_passes(self):
        record, case = self.draft_record()
        self.fake.script = [
            ModelResponseError(
                'Model response incomplete: max_output_tokens'),
            self.judge_response(judge_all_supported()),
        ]
        result = verify_claims.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'pass')
        self.assertEqual([call['max_output_tokens']
                          for call in self.fake.calls], [4096, 8192])

    def test_cutoff_twice_is_inconclusive(self):
        record, case = self.draft_record()
        self.fake.script = [
            ModelResponseError(
                'Model response incomplete: max_output_tokens'),
            ModelResponseError(
                'Model response incomplete: max_output_tokens'),
        ]
        result = verify_claims.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'inconclusive')
        self.assertNotEqual(result['status'], 'pass')
        self.assertEqual(len(self.fake.calls), 2)

    def test_goal_disagree_fails(self):
        record, case = self.draft_record()
        judgment = judge_all_supported()
        judgment['goal_status']['original'] = 'disagree'
        self.fake.script = [self.judge_response(judgment)]
        result = verify_claims.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'fail')
        self.assertIn('original', [issue['location']
                                   for issue in result['issues']])

    def test_judge_instructions_cover_untargeted_met(self):
        self.assertIn('If the task states no target',
                      verify_claims.CLAIMS_JUDGE_INSTRUCTIONS)
        self.assertIn('treat a "met" goal status as a goal_status '
                      'disagreement',
                      verify_claims.CLAIMS_JUDGE_INSTRUCTIONS)

    def test_judge_instructions_cover_numeric_answers(self):
        text = verify_claims.CLAIMS_JUDGE_INSTRUCTIONS
        self.assertIn('must state it as a number with units', text)
        self.assertIn('task_coverage.addressed is false', text)
        self.assertIn('dimensional errors', text)

    def test_met_on_explanation_task_disagree_fails(self):
        record, _case = self.draft_record()
        stored = progress.load(self.case['id'])
        stored['task'] = 'Explain the divider circuit'
        progress.save(stored)
        case = progress.load(self.case['id'])
        judgment = judge_all_supported()
        judgment['goal_status']['original'] = 'disagree'
        self.fake.script = [self.judge_response(judgment)]
        result = verify_claims.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'fail')
        self.assertIn('original', [issue['location']
                                   for issue in result['issues']])
        sent = self.fake.calls[0]['messages'][0]['content'][0]['text']
        self.assertIn('Explain the divider circuit', sent)

    def test_overclaim_fails(self):
        record, case = self.draft_record()
        judgment = judge_all_supported()
        judgment['overclaims'] = ['Safe to build at home.']
        self.fake.script = [self.judge_response(judgment)]
        result = verify_claims.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'fail')
        self.assertIn('Overclaim', json.dumps(result['issues']))

    def test_task_not_addressed_fails(self):
        record, case = self.draft_record()
        judgment = judge_all_supported()
        judgment['task_coverage'] = {'addressed': False,
                                     'missing': ['6 V target']}
        self.fake.script = [self.judge_response(judgment)]
        result = verify_claims.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'fail')
        self.assertIn('task', [issue['location']
                               for issue in result['issues']])


class VerifyStep2FlowTests(ModelCase):
    def test_all_checks_passing_marks_verified(self):
        self.setup_clean_draft()
        self.fake.script = [
            self.reading_response(divider_reading()),
            self.judge_response(judge_all_supported()),
        ]
        case = verification_service.verify_case(self.case['id'])
        self.assertEqual(case['verification']['overall'], 'passed')
        self.assertEqual(case['status'], 'verified')
        self.assertEqual(self.check_statuses(case), {
            'structure': 'pass', 'simulation': 'pass', 'checklist': 'pass',
            'image': 'pass', 'claims': 'pass'})
        stored = json.loads((self.ctx.case_dir / 'verification' / 'v1.json')
                            .read_text(encoding='utf-8'))
        self.assertEqual(len(stored['model_calls']), 2)

    def test_activity_set_during_run_and_cleared_after(self):
        self.setup_clean_draft()
        self.fake.script = [
            self.reading_response(divider_reading()),
            self.judge_response(judge_all_supported()),
        ]
        seen = {}
        real_run = verify_claims.run

        def spy(ctx, report, case):
            seen.update(progress.load(self.case['id']).get('activity') or {})
            return real_run(ctx, report, case)

        with patch.object(verify_claims, 'run', side_effect=spy):
            case = verification_service.verify_case(self.case['id'])
        self.assertEqual(seen, {'phase': 'verifying', 'step': 'claims review',
                                'model': 'fake-model'})
        self.assertIsNone(case.get('activity'))

    def test_verification_usage_added_to_totals(self):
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
        case = verification_service.verify_case(self.case['id'])
        self.assertEqual(case['status'], 'verified')
        total = case['usage_total']
        self.assertEqual(total['input_tokens'], 30)
        self.assertEqual(total['output_tokens'], 12)
        self.assertEqual(total['total_tokens'], 42)
        self.assertEqual(total['turns'], 2)
        self.assertAlmostEqual(total['duration_s'], 3.0)


class VerifyStopTests(VerifyCase):
    def test_stop_before_checks_marks_inconclusive(self):
        self.setup_clean_draft()
        case = progress.load(self.case['id'])
        case['stop_requested'] = True
        progress.save(case)
        out = verification_service.verify_case(self.case['id'])
        self.assertEqual(out['status'], 'verification_inconclusive')
        self.assertEqual(out['verification']['overall'], 'inconclusive')
        self.assertNotEqual(out['verification']['overall'], 'passed')
        self.assertEqual(self.check_statuses(out), {
            'structure': 'not_run', 'simulation': 'not_run',
            'checklist': 'not_run', 'image': 'not_run',
            'claims': 'not_run'})
        blob = json.dumps(out['verification'])
        self.assertIn('Stopped by the user before all checks ran', blob)
        self.assertFalse(
            progress.load(self.case['id']).get('stop_requested'))


def transistor_reading():
    """Blind reading with an NPN transistor (3 nodes)."""
    reading = divider_reading()
    reading['components'].append(
        {'id': 'Q1', 'type': 'transistor', 'value': None, 'unit': None,
         'nodes': ['vin', 'out', 'gnd']})
    return reading


def unsupported_report():
    return {
        'summary': 'Q1 is an NPN transistor and is not analysed.',
        'analysis_status': 'unsupported',
        'original': {'graph_version': 1, 'goal_status': 'not_applicable',
                     'sim_ids': []},
        'alternatives': [],
        'findings': [
            {'id': 'F1',
             'claim': 'Q1 is an NPN transistor and is not analysed.',
             'kind': 'observed', 'evidence_ids': ['E1'], 'sim_ids': [],
             'checklist_ids': ['C1']}],
        'assumptions': [],
        'unresolved': [],
    }


def judge_unsupported_supported():
    return {
        'findings': [{'finding_id': 'F1', 'verdict': 'supported',
                      'reason': 'E1 shows the transistor.'}],
        'goal_status': {'original': 'agree', 'alternatives': []},
        'task_coverage': {'addressed': True, 'missing': []},
        'overclaims': []}


class UnsupportedDraftCase(ModelCase):
    """An honest unsupported draft: one transistor observation, no numbers."""

    def setup_unsupported_draft(self):
        registry.dispatch('record_evidence', self.ctx,
                          {'evidence': evidence_obs(
                              'Q1 is an NPN transistor')})
        registry.dispatch('set_checklist', self.ctx, {'items': [
            {'id': 'C1', 'question': 'What is OUT?',
             'status': 'unresolved', 'evidence_ids': ['E1'],
             'note': ''}]})
        registry.dispatch('update_graph', self.ctx,
                          {'graph': divider_graph()})
        return registry.dispatch('submit_report', self.ctx,
                                 {'report': unsupported_report()})

    def unsupported_record(self):
        self.setup_unsupported_draft()
        record = json.loads((self.ctx.case_dir / 'reports' / 'r1.json')
                            .read_text(encoding='utf-8'))
        return record, progress.load(self.case['id'])


class UnsupportedImageTests(UnsupportedDraftCase):
    def test_blind_transistor_passes(self):
        record, case = self.unsupported_record()
        self.fake.script = [self.reading_response(
            transistor_reading())]
        result = verify_image.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'pass')
        self.assertFalse(result['issues'])
        self.assertIn('unsupported part seen: Q1 (transistor)',
                      ' '.join(result['notes']))

    def test_blind_without_part_fails(self):
        record, case = self.unsupported_record()
        self.fake.script = [self.reading_response(divider_reading())]
        result = verify_image.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'fail')
        self.assertIn('may be wrong',
                      result['issues'][0]['message'])

    def test_supported_types_never_match(self):
        for ctype in ('resistor', 'capacitor', 'inductor',
                      'voltage_source', 'current_source', 'diode',
                      'led'):
            reading = {'components': [{'id': 'X1', 'type': ctype,
                                        'value': None, 'unit': None,
                                        'nodes': ['a', 'b']}]}
            self.assertEqual(verify_image._unsupported_parts(reading),
                             [], ctype)


class UnsupportedClaimsTests(UnsupportedDraftCase):
    def test_unsupported_uses_short_instructions(self):
        record, case = self.unsupported_record()
        self.fake.script = [self.judge_response(
            judge_unsupported_supported())]
        result = verify_claims.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'pass')
        self.assertEqual(self.fake.calls[0]['instructions'],
                         verify_claims.UNSUPPORTED_JUDGE_INSTRUCTIONS)

    def test_normal_report_keeps_judge_instructions(self):
        record, case = self.draft_record()
        self.fake.script = [self.judge_response(
            judge_all_supported())]
        result = verify_claims.run(self.ctx, record, case)
        self.assertEqual(result['status'], 'pass')
        self.assertEqual(self.fake.calls[0]['instructions'],
                         verify_claims.CLAIMS_JUDGE_INSTRUCTIONS)


class UnsupportedFlowTests(UnsupportedDraftCase):
    def test_honest_unsupported_confirms(self):
        record, case = self.unsupported_record()
        self.assertEqual(record['analysis_status'], 'unsupported')
        self.assertEqual(case['status'], 'draft_ready')
        self.fake.script = [self.reading_response(
            transistor_reading()),
            self.judge_response(judge_unsupported_supported())]
        out = verification_service.verify_case(self.case['id'])
        self.assertEqual(out['verification']['overall'], 'passed')
        self.assertEqual(out['status'], 'unsupported_confirmed')
        self.assertEqual(self.check_statuses(out), {
            'structure': 'pass', 'simulation': 'pass',
            'checklist': 'pass', 'image': 'pass',
            'claims': 'pass'})

    def test_blind_disagreement_fails_overall(self):
        self.unsupported_record()
        self.fake.script = [self.reading_response(divider_reading()),
                            self.judge_response(
                                judge_unsupported_supported())]
        out = verification_service.verify_case(self.case['id'])
        self.assertEqual(out['verification']['overall'], 'failed')
        self.assertEqual(out['status'], 'verification_failed')


if __name__ == '__main__':
    unittest.main()
