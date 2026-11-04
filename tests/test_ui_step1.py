"""Milestone 7 step 1: one-click start, page structure, no innerHTML.

Fake model (patched client.respond) and synchronous fake worker only; no
network, no real threads. Step-1 layout assertions were updated for the
final dashboard (sidebar, tabs, single light theme).
"""
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from agent_kit import client, progress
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


def png_buffer():
    buffer = io.BytesIO()
    Image.new('RGB', (20, 20), 'white').save(buffer, format='PNG')
    buffer.seek(0)
    return buffer


class OneClickStartTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = patch.object(progress, 'RUNS', Path(self.tmp.name))
        runs.start()
        self.addCleanup(runs.stop)
        env = patch.dict(os.environ, {'MAX_AGENT_TURNS': '30',
                                      'MAX_RESUME_TURNS': '15',
                                      'AGENT_CIRCUIT_CHECK': 'false',
                                      'MODEL_API_KEY': 'test-key-123'})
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

    def test_create_with_start_and_task_starts_job(self):
        self.fake.script = full_script()
        response = self.post('/api/cases', data={
            'image': (png_buffer(), 't.png'),
            'task': 'Explain the divider circuit',
            'start': '1',
        })
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json['status'], 'draft_ready')
        self.assertEqual([t['tool'] for t in response.json['turns']],
                         ['record_evidence', 'set_checklist', 'update_graph',
                          'submit_report'])
        stored = progress.load(response.json['id'])
        self.assertEqual(stored['status'], 'draft_ready')

    def test_create_with_start_but_no_task_needs_input_and_no_job(self):
        response = self.post('/api/cases', data={
            'image': (png_buffer(), 't.png'),
            'task': '',
            'start': '1',
        })
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json['status'], 'needs_input')
        stored = progress.load(response.json['id'])
        self.assertNotIn('turns', stored)
        self.assertFalse(jobs._IN_FLIGHT)
        body = self.client.get('/api/cases/%s' % stored['id']).json
        self.assertFalse(body['job_active'])

    def test_create_without_start_keeps_two_step_behaviour(self):
        response = self.post('/api/cases', data={
            'image': (png_buffer(), 't.png'),
            'task': 'Explain the divider circuit',
        })
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json['status'], 'new')
        self.assertNotIn('turns', progress.load(response.json['id']))


class Step1PageTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_page_loads(self):
        for path in ('/', '/evaluation', '/static/app.js',
                     '/static/style.css'):
            with self.client.get(path) as response:
                self.assertEqual(response.status_code, 200)

    def test_no_theme_toggle_present(self):
        with self.client.get('/') as response:
            page = response.text
        self.assertNotIn('id="theme-toggle"', page)
        self.assertNotIn('data-theme', page)
        with self.client.get('/static/app.js') as response:
            self.assertNotIn('draw2verify-theme', response.text)

    def test_step1_structure_present(self):
        with self.client.get('/') as response:
            page = response.text
        for marker in ('id="dropzone"', 'id="preview"', 'id="file-name"',
                       'id="working-line"', 'id="usage-summary"',
                       'Model usage for this case', 'id="show-eval-cases"',
                       'id="sidebar"', 'role="tablist"',
                       'Download selected design', 'id="dl-all"',
                       'id="tab-technical"', 'Show evaluation cases'):
            self.assertIn(marker, page)

    def test_neutral_theme_tokens_served(self):
        with self.client.get('/static/style.css') as response:
            css = response.text
        for marker in (':root', 'system-ui'):
            self.assertIn(marker, css)
        for gone in ('[data-theme="dark"]', 'data-theme',
                     'prefers-color-scheme'):
            self.assertNotIn(gone, css)

    def test_no_inner_html_in_app_js(self):
        with self.client.get('/static/app.js') as response:
            script = response.text
        self.assertNotIn('innerHTML', script)

    def test_status_line_and_usage_strings_served(self):
        with self.client.get('/static/app.js') as response:
            script = response.text
        for marker in (' · turn ', 'tokens in ', 'last turn',
                       'turn ', ' of ', 'a.step', 'model-calls',
                       'usage_by_model', 'show-eval-cases'):
            self.assertIn(marker, script)


if __name__ == '__main__':
    unittest.main()
