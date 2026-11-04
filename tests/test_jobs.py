"""Offline tests for the UI background worker and live routes.

Fake model (patched client.respond) and synchronous fake worker only; no
network, no real threads.
"""
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from agent_kit import client, progress
from agent_kit.tools import registry
from agent_kit.tools.context import ToolContext
from tests.test_loop import (
    FakeModel,
    checklist_supported,
    evidence_obs,
    graph_v1,
    make_response,
    report_v1,
)
from ui import jobs
from ui.app import app


def full_script():
    return [
        make_response([('call_1', 'record_evidence',
                        {'evidence': evidence_obs()})]),
        make_response([('call_2', 'set_checklist',
                        {'items': checklist_supported()})]),
        make_response([('call_3', 'update_graph', {'graph': graph_v1()})]),
        make_response([('call_4', 'submit_report', {'report': report_v1()})]),
    ]


class JobsCase(unittest.TestCase):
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
        previous = jobs.set_executor(jobs.SynchronousExecutor())
        self.addCleanup(jobs.set_executor, previous)
        self.client = app.test_client()
        self.h = {'X-Draw2Verify': 'local-ui'}

    def post(self, url, **kw):
        return self.client.post(url, headers=self.h, **kw)

    def make_live_case(self, task='Explain the divider circuit'):
        case = progress.create(task)
        ctx = ToolContext(case['id'])
        Image.new('RGB', (64, 48), 'white').save(ctx.case_dir / 'original.png')
        return case, ctx

    def dispatch_setup(self, ctx):
        registry.dispatch('record_evidence', ctx,
                          {'evidence': evidence_obs()})
        registry.dispatch('set_checklist', ctx,
                          {'items': checklist_supported()})
        registry.dispatch('update_graph', ctx, {'graph': graph_v1()})


class InvestigateTests(JobsCase):
    def test_investigate_returns_202_and_job_reaches_draft_ready(self):
        case, ctx = self.make_live_case()
        self.fake.script = full_script()
        response = self.post('/api/cases/%s/investigate' % case['id'], json={})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json['status'], 'draft_ready')
        self.assertEqual(response.json['report']['id'], 'r1')
        self.assertEqual(response.json['report_summary']['summary'],
                         report_v1()['summary'])
        self.assertEqual([t['tool'] for t in response.json['turns']],
                         ['record_evidence', 'set_checklist', 'update_graph',
                          'submit_report'])
        stored = progress.load(case['id'])
        self.assertEqual(stored['status'], 'draft_ready')
        conversation = json.loads((ctx.case_dir / 'conversation.json')
                                  .read_text(encoding='utf-8'))
        outputs = [item for item in conversation
                   if item.get('type') == 'function_call_output']
        self.assertTrue(outputs)
        for item in outputs:
            self.assertIsInstance(item['output'], str)

    def test_second_start_for_running_case_conflicts(self):
        case, _ctx = self.make_live_case()
        stored = progress.load(case['id'])
        stored['status'] = 'running'
        progress.save(stored)
        root = '/api/cases/%s' % case['id']
        for action in ('investigate', 'continue'):
            with self.subTest(action=action):
                response = self.post(root + '/' + action, json={})
                self.assertEqual(response.status_code, 409)

    def test_in_flight_second_submit_conflicts(self):
        case, _ctx = self.make_live_case()

        class ParkedExecutor:
            def __init__(self):
                self.jobs = []

            def submit(self, func, *args, **kwargs):
                self.jobs.append((func, args, kwargs))
                return None

        parked = ParkedExecutor()
        jobs.set_executor(parked)
        self.addCleanup(jobs._IN_FLIGHT.discard, case['id'])
        jobs.start_investigate(case['id'])
        with self.assertRaises(jobs.JobConflict):
            jobs.start_investigate(case['id'])
        with self.assertRaises(jobs.JobConflict):
            jobs.start_resume(case['id'])

    def test_job_active_true_until_parked_job_finishes(self):
        case, ctx = self.make_live_case()
        self.dispatch_setup(ctx)
        stored = progress.load(case['id'])
        stored['status'] = 'paused'
        progress.save(stored)

        class ParkedExecutor:
            def __init__(self):
                self.jobs = []

            def submit(self, func, *args, **kwargs):
                self.jobs.append((func, args, kwargs))
                return None

        parked = ParkedExecutor()
        jobs.set_executor(parked)
        self.addCleanup(jobs._IN_FLIGHT.discard, case['id'])
        response = self.post('/api/cases/%s/continue' % case['id'], json={})
        self.assertEqual(response.status_code, 202)
        self.assertTrue(response.json['job_active'])
        self.assertEqual(len(parked.jobs), 1)
        mid = self.client.get('/api/cases/%s' % case['id']).json
        self.assertTrue(mid['job_active'])
        self.fake.script = [make_response(
            [('call_1', 'submit_report', {'report': report_v1()})])]
        func, args, kwargs = parked.jobs[0]
        func(*args, **kwargs)
        done = self.client.get('/api/cases/%s' % case['id']).json
        self.assertEqual(done['status'], 'draft_ready')
        self.assertFalse(done['job_active'])

    def test_recover_interrupted_pauses_stuck_live_cases(self):
        live, _ctx = self.make_live_case()
        stored = progress.load(live['id'])
        stored['status'] = 'running'
        progress.save(stored)
        demo = progress.create('demo task', mode='demo')
        demo_stored = progress.load(demo['id'])
        demo_stored['status'] = 'running'
        progress.save(demo_stored)
        fresh, _ctx = self.make_live_case('Another task')
        recovered = jobs.recover_interrupted()
        self.assertEqual(recovered, [live['id']])
        paused = progress.load(live['id'])
        self.assertEqual(paused['status'], 'paused')
        self.assertEqual(paused['pause_reason'], 'interrupted')
        self.assertEqual(progress.load(demo['id'])['status'], 'running')
        self.assertEqual(progress.load(fresh['id'])['status'], 'new')

    def test_worker_never_touches_demo(self):
        demo = progress.create('demo task', mode='demo')
        with self.assertRaises(ValueError):
            jobs.start_investigate(demo['id'])
        with self.assertRaises(ValueError):
            jobs.start_resume(demo['id'])
        self.assertIsNone(jobs._run_job(demo['id'], lambda: 'nope'))
        self.assertEqual(progress.load(demo['id'])['status'], 'new')

    def test_job_failure_without_running_status_is_contained(self):
        case, _ctx = self.make_live_case()

        def boom(*args):
            raise RuntimeError('kaput')

        jobs._run_job(case['id'], boom)
        self.assertEqual(progress.load(case['id'])['status'], 'new')

    def test_continue_guards(self):
        case, _ctx = self.make_live_case()
        root = '/api/cases/%s' % case['id']
        self.assertEqual(self.post(root + '/continue', json={}).status_code,
                         400)
        stored = progress.load(case['id'])
        stored['status'] = 'needs_input'
        stored['pending_question'] = {'id': 'Q1', 'question': 'Q?'}
        progress.save(stored)
        self.assertEqual(self.post(root + '/continue', json={}).status_code,
                         400)
        stored = progress.load(case['id'])
        stored['status'] = 'verification_failed'
        stored['pending_question'] = None
        progress.save(stored)
        self.assertEqual(self.post(root + '/continue', json={}).status_code,
                         400)

    def test_verify_live_needs_draft_first(self):
        case, _ctx = self.make_live_case()
        response = self.post('/api/cases/%s/verify' % case['id'], json={})
        self.assertEqual(response.status_code, 400)

    def test_verify_accepted_from_needs_human_review(self):
        case, _ctx = self.make_live_case()
        stored = progress.load(case['id'])
        stored['status'] = 'needs_human_review'
        stored['report'] = {'id': 'r1', 'graph_version': 1}
        progress.save(stored)
        response = self.post('/api/cases/%s/verify' % case['id'], json={})
        self.assertEqual(response.status_code, 202)

    def test_d10_repeated_marker_and_verify_button_served(self):
        with self.client.get('/static/app.js') as response:
            script = response.text
        for text in ('REPEATED from previous round',
                     "['draft_ready','needs_human_review']"):
            self.assertIn(text, script)

    def test_check_notes_rendered_under_each_check(self):
        with self.client.get('/static/app.js') as response:
            script = response.text
        for text in ('renderChecks', 'k.notes', 'check-box',
                     'p.textContent=plainNoteText(n)', 'issueText(it)'):
            self.assertIn(text, script)


class ClarificationRouteTests(JobsCase):
    def test_answer_then_resume_continues(self):
        case, ctx = self.make_live_case()
        self.dispatch_setup(ctx)
        self.fake.script = [make_response(
            [('call_1', 'request_clarification',
              {'question': 'What is the supply?', 'options': ['5 V', '9 V'],
               'checklist_ids': ['C1']})])]
        response = self.post('/api/cases/%s/investigate' % case['id'], json={})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json['status'], 'needs_input')
        pending = response.json['pending_question']
        self.assertEqual(pending['id'], 'Q1')
        self.assertEqual(pending['options'], ['5 V', '9 V'])
        root = '/api/cases/%s' % case['id']
        bad = self.post(root + '/answer',
                        json={'question_id': 'Q2', 'answer': '5 V'})
        self.assertEqual(bad.status_code, 400)
        empty = self.post(root + '/answer',
                          json={'question_id': 'Q1', 'answer': '  '})
        self.assertEqual(empty.status_code, 400)
        self.fake.script = [make_response(
            [('call_2', 'submit_report', {'report': report_v1()})])]
        done = self.post(root + '/answer',
                         json={'question_id': 'Q1', 'answer': 'It is 5 V.'})
        self.assertEqual(done.status_code, 202)
        self.assertEqual(done.json['status'], 'draft_ready')
        self.assertIsNone(done.json['pending_question'])
        self.assertEqual(done.json['answer']['question_id'], 'Q1')
        stored = progress.load(case['id'])
        self.assertTrue((ctx.case_dir / 'evidence').is_dir())
        self.assertEqual(stored['status'], 'draft_ready')

    def test_answer_requires_live_case(self):
        demo = progress.create('demo task', mode='demo')
        response = self.post('/api/cases/%s/answer' % demo['id'],
                             json={'question_id': 'Q1', 'answer': 'x'})
        self.assertEqual(response.status_code, 400)


class CaseViewTests(JobsCase):
    def test_graph_returns_latest_version(self):
        case, ctx = self.make_live_case()
        root = '/api/cases/%s' % case['id']
        self.assertEqual(self.client.get(root + '/graph').status_code, 404)
        registry.dispatch('update_graph', ctx, {'graph': graph_v1()})
        second = graph_v1(note='second')
        registry.dispatch('update_graph', ctx, {'graph': second})
        response = self.client.get(root + '/graph')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['version'], 2)
        self.assertEqual(response.json['note'], 'second')
        self.assertEqual(response.json['components'][0]['id'], 'R1')

    def test_graph_version_param_selects_saved_versions(self):
        case, ctx = self.make_live_case()
        root = '/api/cases/%s' % case['id']
        registry.dispatch('update_graph', ctx, {'graph': graph_v1()})
        second = graph_v1(note='second')
        registry.dispatch('update_graph', ctx, {'graph': second})
        first = self.client.get(root + '/graph?version=1')
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json['version'], 1)
        self.assertEqual(first.json['note'], 'first')
        self.assertEqual(
            self.client.get(root + '/graph?version=2').json['note'], 'second')
        self.assertEqual(
            self.client.get(root + '/graph?version=99').status_code, 404)
        self.assertEqual(
            self.client.get(root + '/graph?version=nope').status_code, 404)

    def test_honesty_strings_served(self):
        with self.client.get('/') as response:
            page = response.text
        self.assertNotIn('Starter status', page)
        self.assertIn('id="graph-version"', page)
        self.assertIn('id="graph-title"', page)
        self.assertIn('id="compare-with"', page)
        self.assertNotIn('Plots come in Milestone 7', page)
        self.assertIn('id="plot"', page)
        self.assertIn('Compare designs', page)
        with self.client.get('/static/app.js') as response:
            script = response.text
        for text in ('Out of date',
                     'Independently verified',
                     'Verification failed',
                     'Verification inconclusive',
                     'Needs human review',
                     'Draft: not yet verified',
                     '(original)', '(alternative '):
            self.assertIn(text, script)

    def test_busy_ui_strings_served(self):
        with self.client.get('/') as response:
            page = response.text
        self.assertIn('id="working-line"', page)
        self.assertIn('id="action-error"', page)
        with self.client.get('/static/app.js') as response:
            script = response.text
        for text in ('workingText', 'Working: ', 'Muse Spark', 'Muse Wonder',
                     'Verifying…', 'Continuing…', 'action-error',
                     "$('investigate').disabled=busy||",
                     "$('verify').disabled=busy||",
                     "$('continue').disabled=busy||",
                     'paintAnswerSend', 'answerBusy', 'answerChoice',
                     'verifyBusy'):
            self.assertIn(text, script)

    def test_case_json_carries_job_activity(self):
        case, _ctx = self.make_live_case()
        stored = progress.load(case['id'])
        stored['status'] = 'running'
        stored['activity'] = {'phase': 'investigating', 'turn': 4,
                              'model': 'muse-spark-1.3'}
        progress.save(stored)
        body = self.client.get('/api/cases/%s' % case['id']).json
        self.assertEqual(body['activity'],
                         {'phase': 'investigating', 'turn': 4,
                          'model': 'muse-spark-1.3'})
        self.assertIn('job_active', body)

    def test_case_json_has_no_conversation_paths_or_image_data(self):
        case, ctx = self.make_live_case()
        self.fake.script = full_script()
        self.post('/api/cases/%s/investigate' % case['id'], json={})
        body = self.client.get('/api/cases/%s' % case['id']).json
        self.assertNotIn('conversation', body)
        blob = json.dumps(body)
        for banned in ('data:image', 'base64', 'runtime', '.png',
                       'reports/r1.json', str(ctx.case_dir)):
            self.assertNotIn(banned, blob)
        self.assertNotIn('path', body['report'])
        self.assertEqual(body['report'],
                         {'id': 'r1', 'graph_version': 1,
                          'analysis_status': 'complete'})
        summary = body['report_summary']
        self.assertEqual(summary['label'], 'draft: not independently verified')
        self.assertEqual(summary['findings'][0]['evidence_ids'], ['E1'])

    def test_demo_flow_unchanged_and_live_uses_202(self):
        demo = self.post('/api/demo', json={})
        self.assertEqual(demo.status_code, 201)
        root = '/api/cases/%s' % demo.json['id']
        investigated = self.post(root + '/investigate', json={})
        self.assertEqual(investigated.status_code, 200)
        self.assertEqual(investigated.json['status'], 'draft_ready')
        self.assertIn('DEMO', investigated.json['findings'][0])
        case, _ctx = self.make_live_case()
        self.fake.script = full_script()
        live = self.post('/api/cases/%s/investigate' % case['id'], json={})
        self.assertEqual(live.status_code, 202)

    def test_upload_pages_still_work(self):
        buffer = io.BytesIO()
        Image.new('RGB', (20, 20), 'white').save(buffer, format='PNG')
        buffer.seek(0)
        response = self.post('/api/cases', data={'image': (buffer, 't.png'),
                                                 'task': 'Explain'})
        self.assertEqual(response.status_code, 201)
        for path in ('/', '/evaluation', '/static/app.js', '/static/style.css'):
            with self.client.get(path) as page:
                self.assertEqual(page.status_code, 200)


class StopRouteTests(JobsCase):
    def test_stop_sets_flag(self):
        case = progress.create('Explain the divider circuit')
        with self.client.post('/api/cases/%s/stop' % case['id'],
                              headers=self.h, json={}) as response:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json['id'], case['id'])
        self.assertTrue(progress.load(case['id']).get('stop_requested'))

    def test_stop_requires_header_and_case(self):
        case = progress.create('Explain the divider circuit')
        with self.client.post('/api/cases/%s/stop' % case['id'],
                              json={}) as response:
            self.assertEqual(response.status_code, 403)
        with self.client.post('/api/cases/%s/stop' % ('0' * 32),
                              headers=self.h, json={}) as response:
            self.assertEqual(response.status_code, 404)


if __name__ == '__main__':
    unittest.main()
