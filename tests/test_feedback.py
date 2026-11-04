"""Offline tests for feedback continuation, test_alternative and selection.

Fake model (patched client.respond) and synchronous fake worker only; no
network. run_simulation is stubbed for test_alternative wiring tests.
"""
import copy
import json
import os
import unittest
from unittest.mock import patch

from agent import loop as agent_loop
from agent_kit import progress
from agent_kit.tools import registry
from agent_kit.tools import run_simulation as simtool
from agent_kit.tools.context import ToolError
from tests.test_loop import make_response
from tests.test_verification import (
    SIM1,
    SIM2,
    ModelCase,
    VerifyCase,
    divider_graph,
    divider_reading,
    divider_report,
    judge_all_supported,
)
from ui import jobs
from ui.app import app
from verification import service as verification_service


class AlternativeToolTests(VerifyCase):
    def setUp(self):
        super().setUp()
        registry.dispatch('record_evidence', self.ctx,
                          {'evidence': {
                              'kind': 'image_reading',
                              'source_image': 'original', 'region': None,
                              'observation': 'R1 reads 10k.',
                              'confidence': 'high', 'uncertainty': None}})
        registry.dispatch('set_checklist', self.ctx, {'items': [
            {'id': 'C1', 'question': 'What is OUT?', 'status': 'supported',
             'evidence_ids': ['E1'], 'note': ''}]})
        registry.dispatch('update_graph', self.ctx,
                          {'graph': divider_graph()})

    def stub_sims(self, values):
        calls = []

        def fake_run(ctx, graph_version, analysis):
            calls.append((graph_version, analysis))
            value = values[graph_version]
            return {'sim_id': f'sim-v{graph_version}',
                    'graph_version': graph_version,
                    'analysis': {'type': 'op'},
                    'status': 'completed',
                    'measurements': {'V(out)': {'value': value,
                                               'unit': 'V'}},
                    'assumptions': [f'assume-v{graph_version}']}

        patcher = patch.object(simtool, 'run', side_effect=fake_run)
        patcher.start()
        self.addCleanup(patcher.stop)
        return calls

    def test_creates_parent_linked_alternative_and_compares(self):
        before = (self.ctx.case_dir / 'graphs' / 'v1.json').read_bytes()
        calls = self.stub_sims({1: 4.0, 2: 6.0})
        result = registry.dispatch('test_alternative', self.ctx, {
            'base_version': 1,
            'changes': [{'component_id': 'R1', 'value': 5000}],
            'description': 'R1 at 5k instead of 10k.',
            'analysis': {'type': 'op'}})
        self.assertEqual(result['alternative_version'], 2)
        self.assertEqual(result['base_sim_id'], 'sim-v1')
        self.assertEqual(result['alternative_sim_id'], 'sim-v2')
        self.assertEqual(result['comparison'],
                         {'V(out)': {'base': 4.0, 'alternative': 6.0,
                                     'unit': 'V'}})
        self.assertEqual(result['blockers'], {'base': [], 'alternative': []})
        self.assertEqual(result['assumptions'],
                         {'base': ['assume-v1'],
                          'alternative': ['assume-v2']})
        self.assertEqual([call[0] for call in calls], [1, 2])
        self.assertEqual(calls[0][1], calls[1][1])
        alt = json.loads((self.ctx.case_dir / 'graphs' / 'v2.json')
                         .read_text(encoding='utf-8'))
        self.assertEqual(alt['created_by'], 'alternative')
        self.assertEqual(alt['parent_version'], 1)
        self.assertEqual(alt['note'], 'R1 at 5k instead of 10k.')
        r1 = [entry for entry in alt['components']
              if entry['id'] == 'R1'][0]
        self.assertEqual(r1['value'], 5000)
        self.assertEqual((self.ctx.case_dir / 'graphs' / 'v1.json')
                         .read_bytes(), before)
        case = progress.load(self.case['id'])
        self.assertEqual(case['versions'], [1, 2])
        self.assertEqual(case['stale_versions'], [])

    def test_rejects_unknown_component(self):
        self.stub_sims({1: 4.0})
        with self.assertRaises(ToolError) as raised:
            registry.dispatch('test_alternative', self.ctx, {
                'base_version': 1,
                'changes': [{'component_id': 'RX', 'value': 1}],
                'description': 'Bad edit.', 'analysis': {'type': 'op'}})
        self.assertIn('unknown', str(raised.exception).lower())
        self.assertFalse((self.ctx.case_dir / 'graphs' / 'v2.json').exists())

    def test_rejects_noop(self):
        self.stub_sims({1: 4.0})
        with self.assertRaises(ToolError) as raised:
            registry.dispatch('test_alternative', self.ctx, {
                'base_version': 1,
                'changes': [{'component_id': 'R1', 'value': 10000,
                             'unit': 'ohm'}],
                'description': 'No change.', 'analysis': {'type': 'op'}})
        self.assertIn('identical', str(raised.exception))
        with self.assertRaises(ToolError):
            registry.dispatch('test_alternative', self.ctx, {
                'base_version': 1, 'changes': [],
                'description': 'Empty.', 'analysis': {'type': 'op'}})
        self.assertFalse((self.ctx.case_dir / 'graphs' / 'v2.json').exists())

    def test_rejects_stale_base(self):
        self.stub_sims({1: 4.0})
        registry.dispatch('update_graph', self.ctx,
                          {'graph': divider_graph(note='rev')})
        with self.assertRaises(ToolError) as raised:
            registry.dispatch('test_alternative', self.ctx, {
                'base_version': 1,
                'changes': [{'component_id': 'R1', 'value': 5000}],
                'description': 'Stale base.', 'analysis': {'type': 'op'}})
        self.assertIn('stale', str(raised.exception))
        self.assertFalse((self.ctx.case_dir / 'graphs' / 'v3.json').exists())

    def test_blocked_returns_blockers_without_sims(self):
        graph = divider_graph(note='unresolved')
        graph['components'][1]['nodes'] = ['vin', None]
        registry.dispatch('update_graph', self.ctx, {'graph': graph})
        calls = self.stub_sims({2: 4.0, 3: 6.0})
        result = registry.dispatch('test_alternative', self.ctx, {
            'base_version': 2,
            'changes': [{'component_id': 'R1', 'value': 5000}],
            'description': 'Blocked.', 'analysis': {'type': 'op'}})
        self.assertEqual(result['alternative_version'], 3)
        self.assertIsNone(result['base_sim_id'])
        self.assertIsNone(result['alternative_sim_id'])
        self.assertEqual(result['comparison'], {})
        self.assertTrue(result['blockers']['base'])
        self.assertTrue(result['blockers']['alternative'])
        self.assertEqual(calls, [])

    def test_original_sims_and_report_untouched(self):
        self.setup_clean_draft_extra()
        before_graph = (self.ctx.case_dir / 'graphs' / 'v1.json').read_bytes()
        before_sim = (self.ctx.case_dir / 'simulations' / SIM1 / 'result.json'
                      ).read_bytes()
        before_report = (self.ctx.case_dir / 'reports' / 'r1.json'
                         ).read_bytes()
        calls = self.stub_sims({1: 4.0, 3: 6.0})
        result = registry.dispatch('test_alternative', self.ctx, {
            'base_version': 1,
            'changes': [{'component_id': 'R1', 'value': 5000}],
            'description': 'Second proposal.', 'analysis': {'type': 'op'}})
        self.assertEqual(result['alternative_version'], 3)
        alt = json.loads((self.ctx.case_dir / 'graphs' / 'v3.json')
                         .read_text(encoding='utf-8'))
        self.assertEqual(alt['parent_version'], 1)
        self.assertEqual(alt['created_by'], 'alternative')
        self.assertEqual((self.ctx.case_dir / 'graphs' / 'v1.json')
                         .read_bytes(), before_graph)
        self.assertEqual((self.ctx.case_dir / 'simulations' / SIM1
                          / 'result.json').read_bytes(), before_sim)
        self.assertEqual((self.ctx.case_dir / 'reports' / 'r1.json')
                         .read_bytes(), before_report)
        self.assertEqual([call[0] for call in calls], [1, 3])
        case = progress.load(self.case['id'])
        self.assertEqual(case['stale_versions'], [])
        self.assertEqual(case['status'], 'draft_ready')

    def setup_clean_draft_extra(self):
        from tests.test_loop import checklist_supported, evidence_obs
        from tests.test_verification import VerifyCase
        registry.dispatch('record_evidence', self.ctx,
                          {'evidence': evidence_obs('R2, RL read 10k')})
        registry.dispatch('set_checklist', self.ctx, {'items':
            checklist_supported() + [
                {'id': 'C2', 'question': 'Does R1 5k reach 6 V?',
                 'status': 'supported', 'evidence_ids': ['E2'], 'note': ''}]})
        registry.dispatch('update_graph', self.ctx, {'graph': divider_graph(
            r1_value=5000, created_by='alternative', note='R1 5k')})
        VerifyCase.craft_sim(self, SIM1, 1, 4.0)
        VerifyCase.craft_sim(self, SIM2, 2, 6.0)
        registry.dispatch('submit_report', self.ctx,
                          {'report': divider_report()})


class FeedbackCase(ModelCase):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, {'MODEL_API_KEY': 'test-key-123',
                                      'AGENT_CIRCUIT_CHECK': 'false'})
        env.start()
        self.addCleanup(env.stop)
        previous = jobs.set_executor(jobs.SynchronousExecutor())
        self.addCleanup(jobs.set_executor, previous)
        self.client = app.test_client()
        self.h = {'X-Draw2Verify': 'local-ui'}

    def post(self, url, **kwargs):
        return self.client.post(url, headers=self.h, **kwargs)

    def draft_with_wrong_value(self):
        self.setup_evidence_checklist()
        self.setup_graphs()
        self.craft_sim(SIM1, 1, 4.0)
        self.craft_sim(SIM2, 2, 6.0)
        report = divider_report()
        report['findings'][0]['claim'] = 'OUT measures 9 V, clearly wrong.'
        registry.dispatch('submit_report', self.ctx, {'report': report})

    def verify_fakes(self, reading=None, judgment=None):
        self.fake.script = [
            make_response(text=json.dumps(
                reading if reading is not None else divider_reading())),
            make_response(text=json.dumps(
                judgment if judgment is not None
                else judge_all_supported())),
        ]


class FeedbackTextTests(FeedbackCase):
    def test_feedback_built_only_from_record(self):
        self.draft_with_wrong_value()
        self.verify_fakes()
        case = verification_service.verify_case(self.case['id'])
        self.assertEqual(case['status'], 'verification_failed')
        text = agent_loop.verification_feedback(self.case['id'])
        for expected in ('simulation', 'simulation-001', 'F1',
                         'unmatched_number', 'Requested action', 'v1', 'r1'):
            self.assertIn(expected, text)
        self.assertNotIn('ground_truth', text)

    def test_feedback_without_record_refuses(self):
        with self.assertRaises(ValueError):
            agent_loop.verification_feedback(self.case['id'])


class CorrectionRoundTests(FeedbackCase):
    def fixed_r2(self):
        report = divider_report()
        report['summary'] = 'OUT is 4 V. Fixed the wrong claim.'
        report['findings'][0]['claim'] = ('OUT measures 4 V with the drawn '
                                          'values.')
        return report

    def test_continue_from_failed_submits_r2(self):
        self.draft_with_wrong_value()
        self.verify_fakes()
        verification_service.verify_case(self.case['id'])
        before_report = (self.ctx.case_dir / 'reports' / 'r1.json'
                         ).read_bytes()
        before_check = (self.ctx.case_dir / 'verification' / 'v1.json'
                        ).read_bytes()
        self.fake.script = [make_response(
            [('call_1', 'submit_report', {'report': self.fixed_r2()})])]
        response = self.post('/api/cases/%s/continue' % self.case['id'],
                             json={})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json['status'], 'draft_ready')
        self.assertEqual(response.json['correction_count'], 1)
        self.assertEqual(response.json['report']['id'], 'r2')
        self.assertEqual((self.ctx.case_dir / 'reports' / 'r1.json')
                         .read_bytes(), before_report)
        self.assertEqual((self.ctx.case_dir / 'verification' / 'v1.json')
                         .read_bytes(), before_check)
        stored = progress.load(self.case['id'])
        self.assertEqual(stored['report']['id'], 'r2')

    def test_reverification_records_previous_and_changes(self):
        self.draft_with_wrong_value()
        self.verify_fakes()
        verification_service.verify_case(self.case['id'])
        self.fake.script = [make_response(
            [('call_1', 'submit_report', {'report': self.fixed_r2()})])]
        self.post('/api/cases/%s/continue' % self.case['id'], json={})
        self.fake.script = [make_response(
            text=json.dumps(judge_all_supported()))]
        case = verification_service.verify_case(self.case['id'])
        self.assertEqual(case['status'], 'verified')
        stored = json.loads((self.ctx.case_dir / 'verification' / 'v2.json')
                            .read_text(encoding='utf-8'))
        self.assertEqual(stored['previous_verification_id'], 'v1')
        self.assertIn('summary', stored['changes']['report_fields'])
        self.assertIn('findings', stored['changes']['report_fields'])
        self.assertEqual(stored['changes']['added_versions'], [])
        self.assertEqual(stored['changes']['added_sims'], [])
        image_calls = [entry for entry in stored['model_calls']
                       if entry['check_id'] == 'image']
        self.assertEqual(len(image_calls), 1)
        self.assertTrue(image_calls[0]['reused'])
        claims_calls = [entry for entry in stored['model_calls']
                        if entry['check_id'] == 'claims']
        self.assertFalse(claims_calls[0]['reused'])

    def test_fourth_correction_refused(self):
        self.draft_with_wrong_value()
        self.verify_fakes()
        verification_service.verify_case(self.case['id'])
        case = progress.load(self.case['id'])
        case['correction_count'] = 3
        progress.save(case)
        response = self.post('/api/cases/%s/continue' % self.case['id'],
                             json={})
        self.assertEqual(response.status_code, 400)
        self.assertIn('human review', response.json['error'].lower())
        stored = progress.load(self.case['id'])
        self.assertEqual(stored['status'], 'needs_human_review')
        self.assertEqual(stored['correction_count'], 3)
        self.assertNotEqual(stored['status'], 'verified')

    def test_new_agent_version_stales_report_and_verification(self):
        self.setup_clean_draft()
        self.verify_fakes()
        case = verification_service.verify_case(self.case['id'])
        self.assertEqual(case['status'], 'verified')
        registry.dispatch('update_graph', self.ctx,
                          {'graph': divider_graph(note='rev')})
        stored = progress.load(self.case['id'])
        self.assertTrue(stored['report']['stale'])
        self.assertTrue(stored['verification']['stale'])
        self.assertEqual(stored['status'], 'verified')

    def test_full_round_trip_fail_continue_pass(self):
        self.draft_with_wrong_value()
        self.verify_fakes()
        failed = verification_service.verify_case(self.case['id'])
        self.assertEqual(failed['status'], 'verification_failed')
        self.fake.script = [make_response(
            [('call_1', 'submit_report', {'report': self.fixed_r2()})])]
        continued = self.post('/api/cases/%s/continue' % self.case['id'],
                              json={})
        self.assertEqual(continued.json['status'], 'draft_ready')
        self.fake.script = [make_response(
            text=json.dumps(judge_all_supported()))]
        verified = verification_service.verify_case(self.case['id'])
        self.assertEqual(verified['status'], 'verified')
        self.assertEqual(verified['verification']['overall'], 'passed')


class SelectionTests(FeedbackCase):
    def test_default_selected_is_original(self):
        self.assertEqual(self.case['selected'],
                         {'kind': 'original', 'alternative_id': None,
                          'graph_version': None})

    def test_select_original_and_alternative(self):
        self.setup_clean_draft()
        root = '/api/cases/%s' % self.case['id']
        before = (self.ctx.case_dir / 'reports' / 'r1.json').read_bytes()
        chosen = self.post(root + '/select', json={'selected': 'A1'})
        self.assertEqual(chosen.status_code, 200)
        self.assertEqual(chosen.json['selected'],
                         {'kind': 'alternative', 'alternative_id': 'A1',
                          'graph_version': 2})
        back = self.post(root + '/select', json={'selected': 'original'})
        self.assertEqual(back.json['selected'],
                         {'kind': 'original', 'alternative_id': None,
                          'graph_version': 1})
        stored = progress.load(self.case['id'])
        self.assertEqual(stored['status'], 'draft_ready')
        self.assertIsNone(stored['verification'])
        self.assertEqual((self.ctx.case_dir / 'reports' / 'r1.json')
                         .read_bytes(), before)

    def test_select_invalid_choice(self):
        self.setup_clean_draft()
        root = '/api/cases/%s' % self.case['id']
        self.assertEqual(
            self.post(root + '/select', json={'selected': 'A9'}).status_code,
            400)
        fresh = progress.create('Another task')
        self.assertEqual(
            self.post('/api/cases/%s/select' % fresh['id'],
                      json={'selected': 'original'}).status_code, 400)

    def test_feedback_ui_strings_served(self):
        with self.client.get('/') as response:
            page = response.text
        self.assertIn('id="correction-round"', page)
        with self.client.get('/static/app.js') as response:
            script = response.text
        for text in ('Correction round ', 'needs_human_review',
                     'verification_inconclusive', "'goal met'",
                     "'goal not met'"):
            self.assertIn(text, script)


if __name__ == '__main__':
    unittest.main()
