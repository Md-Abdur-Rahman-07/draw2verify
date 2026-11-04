"""Milestone 7 final step: dashboard layout, status chips, delete cases.

No network, no real threads; case folders live in a temporary RUNS dir.
"""
import io
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from agent_kit import progress, transcriptions
from ui import jobs
from ui.app import app

JS_FILES = ('app.js', 'schematic.js', 'plots.js', 'pcm-worklet.js')


def png_buffer():
    buffer = io.BytesIO()
    Image.new('RGB', (20, 20), 'white').save(buffer, format='PNG')
    buffer.seek(0)
    return buffer


class DeleteCaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = patch.object(progress, 'RUNS', Path(self.tmp.name))
        runs.start()
        self.addCleanup(runs.stop)
        self.client = app.test_client()
        self.h = {'X-Draw2Verify': 'local-ui'}

    def delete(self, case_id, headers=True):
        url = '/api/cases/%s' % case_id
        if headers:
            return self.client.delete(url, headers=self.h)
        return self.client.delete(url)

    def test_delete_removes_only_that_folder(self):
        first = progress.create('first task')
        second = progress.create('second task')
        (progress.directory(first['id']) / 'original.png').write_bytes(b'img')
        (progress.directory(second['id']) / 'original.png').write_bytes(b'img')
        response = self.delete(first['id'])
        self.assertEqual(response.status_code, 204)
        self.assertFalse(progress.directory(first['id']).exists())
        self.assertTrue((progress.directory(second['id']) / 'case.json').is_file())
        self.assertTrue((progress.directory(second['id']) / 'original.png').is_file())
        rows = self.client.get('/api/cases').json
        self.assertEqual([row['id'] for row in rows], [second['id']])
        self.assertEqual(self.client.get('/api/cases/%s' % first['id']).status_code, 404)

    def test_delete_invalid_id_rejected(self):
        for bad in ('not-an-id', '..2mescape', 'x' * 31, 'g' * 32,
                    'ABCDEF1234567890ABCDEF1234567890', '0' * 33):
            with self.subTest(bad=bad):
                response = self.delete(bad)
                self.assertEqual(response.status_code, 400)

    def test_delete_missing_case_is_404(self):
        response = self.delete('0' * 32)
        self.assertEqual(response.status_code, 404)

    def test_delete_running_status_refused(self):
        case = progress.create('running task')
        case['status'] = 'running'
        progress.save(case)
        response = self.delete(case['id'])
        self.assertEqual(response.status_code, 409)
        self.assertTrue(progress.directory(case['id']).is_dir())

    def test_delete_active_job_refused(self):
        case = progress.create('active task')
        jobs._IN_FLIGHT.add(case['id'])
        self.addCleanup(jobs._IN_FLIGHT.discard, case['id'])
        response = self.delete(case['id'])
        self.assertEqual(response.status_code, 409)
        self.assertTrue(progress.directory(case['id']).is_dir())

    def test_delete_requires_header(self):
        case = progress.create('header task')
        response = self.delete(case['id'], headers=False)
        self.assertEqual(response.status_code, 403)
        self.assertTrue(progress.directory(case['id']).is_dir())

    def test_delete_helper_stays_inside_runs(self):
        with self.assertRaises(ValueError):
            progress.delete_case('../escape')
        with self.assertRaises(ValueError):
            progress.delete_case('not-an-id')
        with self.assertRaises(FileNotFoundError):
            progress.delete_case('1' * 32)

    def test_delete_non_live_case_allowed(self):
        other = progress.create('other task', mode='demo')
        response = self.delete(other['id'])
        self.assertEqual(response.status_code, 204)
        self.assertFalse(progress.directory(other['id']).exists())


class DashboardPageTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def page(self):
        with self.client.get('/') as response:
            return response.text

    def asset(self, name):
        with self.client.get('/static/%s' % name) as response:
            return response.text

    def test_page_loads(self):
        for path in ('/', '/evaluation', '/static/app.js',
                     '/static/schematic.js', '/static/plots.js',
                     '/static/style.css', '/static/pcm-worklet.js'):
            with self.client.get(path) as response:
                self.assertEqual(response.status_code, 200)

    def test_sidebar_tabs_and_dialogs_present(self):
        page = self.page()
        for marker in ('id="sidebar"', 'id="new-analysis"',
                       'id="history-filter"', 'id="sidebar-toggle"',
                       'role="tablist"', 'id="case-tabs"',
                       '>Report<', '>Verification<',
                       'Compare &amp; simulate', '>Model usage<',
                       '>Technical<', 'id="tab-report"',
                       'id="tab-verification"',
                       'id="tab-compare"', 'id="tab-usage"',
                       'id="tab-technical"', 'id="how-btn"',
                       'id="how-analysis"',
                       'What happens here',
                       'id="image-dialog"', 'id="image-full"',
                       '1 · Analysis', '2 · Verification',
                       '3 · Design', '4 · Downloads', '5 · Usage',
                       'id="step-analysis-status"',
                       'id="step-checks"', 'id="step-design-thumbs"',
                       'id="step-usage-models"',
                       'Download selected design', 'id="dl-all"',
                       'id="verify-history"', 'id="delete-case"',
                       'id="delete-confirm"', 'id="delete-yes"',
                       'id="delete-no"', 'id="image-name"',
                       'id="new-view"', 'id="case-view"',
                       'id="usage-card"'):
            self.assertIn(marker, page)

    def test_how_it_works_text(self):
        page = self.page()
        for marker in ('How analysis works',
                       'Upload a photo and type or speak your question',
                       'reads the drawing, asks if unsure',
                       'simulations checked by an independent solver',
                       'checks independently (blind second reading',
                       'Continue with feedback fixes the specific issues '
                       '(up to 3 rounds)',
                       'Pick the original or a tested proposal in Downloads',
                       'Verified means supported by evidence and simulation, '
                       'not a hardware test.',
                       'What happens here',
                       'How to read the score',
                       'Try it yourself',
                       '30 test circuits hand-drawn by the author'):
            self.assertIn(marker, page)
        self.assertNotIn('id="how-evaluation"', page)

    def test_example_reachable_only_from_dialog(self):
        page = self.page()
        self.assertIn('Open an example case', page)
        self.assertIn('id="open-example"', page)
        self.assertNotIn('See a sample walkthrough', page)
        self.assertNotIn('id="demo"', page)
        self.assertLess(page.index('id="how-analysis"'),
                        page.index('id="open-example"'))

    def test_filters_and_chips_in_page(self):
        page = self.page()
        for marker in ('data-f="all"', 'data-f="verified"',
                       'data-f="attention"', 'data-f="notstarted"',
                       'Needs attention', 'Not started',
                       'Delete this case and all its files? '
                       'This cannot be undone.'):
            self.assertIn(marker, page)

    def test_status_chip_words_for_every_status(self):
        script = self.asset('app.js')
        for marker in ("'✓ Verified'", "'✕ Verification failed'",
                       "'! Inconclusive'", "'○ Draft ready'",
                       "'? Needs your answer'", "'‖ Paused'",
                       "'▶ Running'", 'Needs human review',
                       "'– Not started'", "'✕ Failed'"):
            self.assertIn(marker, script)

    def test_no_dark_theme_or_selector_left(self):
        page = self.page()
        css = self.asset('style.css')
        for blob in (page, css, self.asset('app.js')):
            self.assertNotIn('theme-toggle', blob)
            self.assertNotIn('data-theme', blob)
            self.assertNotIn('draw2verify-theme', blob)
        self.assertNotIn('prefers-color-scheme', css)
        self.assertNotIn('prefers-color-scheme', page)
        self.assertIn(':root', css)
        self.assertIn('system-ui', css)

    def test_no_dialog_popups_or_inner_html_in_js(self):
        calls = re.compile(r'(?<![A-Za-z0-9_.])(confirm|alert|prompt)\s*\(')
        for name in JS_FILES:
            script = self.asset(name)
            self.assertNotIn('innerHTML', script)
            self.assertNotIn('window.confirm', script)
            self.assertNotIn('window.alert', script)
            self.assertNotIn('window.prompt', script)
            self.assertIsNone(calls.search(script), name)


class ShellLayoutTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def asset(self, name):
        with self.client.get('/static/%s' % name) as response:
            return response.text

    def block(self, css, selector):
        start = css.index(selector + ' {')
        return css[start:css.index('}', start)]

    def test_shell_grid_sidebar_and_scrolling(self):
        css = self.asset('style.css')
        layout = self.block(css, '.layout')
        self.assertIn('grid-template-columns: minmax(300px, 25%) minmax(0, 1fr)',
                      layout)
        sidebar = self.block(css, '#sidebar')
        self.assertIn('min-width: 300px', sidebar)
        self.assertIn('overflow-y: auto', sidebar)
        content = self.block(css, '.content')
        for bad in ('height', 'overflow', 'position', 'max-width'):
            self.assertNotIn(bad, content)
        main = self.block(css, 'main')
        self.assertNotIn('max-width', main)
        self.assertNotIn('auto', main)

    def test_evaluation_page_has_sidebar_shell(self):
        with self.client.get('/evaluation') as response:
            page = response.text
        for marker in ('class="layout"', 'id="sidebar"',
                       'id="history"', 'id="evaluation"',
                       'id="new-analysis"'):
            self.assertIn(marker, page)

    def test_open_case_param_marker(self):
        script = self.asset('app.js')
        self.assertIn('/?open=', script)
        self.assertIn('URLSearchParams', script)


class RebuildUsageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = patch.object(progress, 'RUNS', Path(self.tmp.name))
        runs.start()
        self.addCleanup(runs.stop)
        self.client = app.test_client()

    def old_case(self, extra_tokens=0):
        case = progress.create('old task')
        case['status'] = 'verified'
        case['turns'] = [
            {'turn': 1, 'tool': 'update_graph', 'call_id': 'c1',
             'ok': True,
             'usage': {'input_tokens': 100, 'output_tokens': 20,
                       'total_tokens': 120},
             'request_id': 'r1', 'model': 'muse-spark-1.3',
             'duration_s': 1.5},
            {'turn': 2, 'tool': 'submit_report', 'call_id': 'c2',
             'ok': False,
             'usage': {'input_tokens': 50, 'output_tokens': 10,
                       'total_tokens': 60},
             'request_id': 'r2', 'model': 'muse-spark-1.3',
             'duration_s': 0.5},
        ]
        case['usage_total'] = {
            'input_tokens': 100 + 50 + 30 + 40 + extra_tokens,
            'output_tokens': 20 + 10 + 6 + 8,
            'total_tokens': 120 + 60 + 36 + 48 + extra_tokens,
            'turns': 4, 'duration_s': 1.5 + 0.5 + 2.0 + 3.0}
        progress.save(case)
        record = {
            'id': 'v1', 'report_id': 'r1', 'overall': 'passed',
            'created_at': '2026-10-31T00:00:00+00:00',
            'checks': [
                {'check_id': 'structure', 'status': 'pass',
                 'issues': []},
                {'check_id': 'image', 'status': 'pass',
                 'issues': []},
                {'check_id': 'claims', 'status': 'fail',
                 'issues': [{'message': 'overclaim'}]}],
            'model_calls': [
                {'check_id': 'image', 'model': 'muse-wonder-1.0',
                 'usage': {'input_tokens': 30, 'output_tokens': 6,
                           'total_tokens': 36},
                 'request_id': 'w1', 'duration_s': 2.0,
                 'reused': False},
                {'check_id': 'claims', 'model': 'muse-wonder-1.0',
                 'usage': {'input_tokens': 40, 'output_tokens': 8,
                           'total_tokens': 48},
                 'request_id': 'w2', 'duration_s': 3.0,
                 'reused': False}],
        }
        folder = progress.directory(case['id']) / 'verification'
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'v1.json').write_text(json.dumps(record),
                                        encoding='utf-8')
        return case

    def test_wonder_rows_rebuilt_from_records(self):
        case = self.old_case()
        body = self.client.get('/api/cases/%s' % case['id']).json
        by_model = body['usage_by_model']
        self.assertEqual(by_model['muse-wonder-1.0']['calls'], 2)
        self.assertEqual(by_model['muse-wonder-1.0']['input_tokens'], 70)
        self.assertEqual(by_model['muse-wonder-1.0']['output_tokens'], 14)
        self.assertEqual(by_model['muse-wonder-1.0']['total_tokens'], 84)
        self.assertEqual(by_model['muse-wonder-1.0']['duration_s'], 5.0)
        self.assertEqual(by_model['muse-wonder-1.0']['note'],
                         'from saved verification records')
        self.assertNotIn('note', by_model['muse-spark-1.3'])
        calls = body['model_calls']
        self.assertEqual([c['purpose'] for c in calls],
                         ['update_graph', 'submit_report',
                          'blind image reading', 'claims review'])
        self.assertEqual([c['result'] for c in calls],
                         ['ok', 'failed', 'ok', 'failed'])
        self.assertEqual(calls[2]['note'],
                         'from saved verification records')
        stored = progress.load(case['id'])
        self.assertNotIn('usage_by_model', stored)
        self.assertNotIn('model_calls', stored)

    def test_rows_sum_to_total_with_other_row(self):
        case = self.old_case(extra_tokens=100)
        body = self.client.get('/api/cases/%s' % case['id']).json
        by_model = body['usage_by_model']
        other = by_model['Other / not itemized']
        self.assertEqual(other['input_tokens'], 100)
        self.assertEqual(other['total_tokens'], 100)
        self.assertEqual(other['output_tokens'], 0)
        total = body['usage_total']
        for field in ('input_tokens', 'output_tokens', 'total_tokens'):
            self.assertEqual(sum(e[field] for e in by_model.values()),
                             total[field])
        self.assertAlmostEqual(sum(e['duration_s']
                                   for e in by_model.values()),
                               total['duration_s'])
        self.assertEqual(sum(e['calls'] for e in by_model.values()),
                         total['turns'])

    def test_no_other_row_without_gap(self):
        case = self.old_case()
        body = self.client.get('/api/cases/%s' % case['id']).json
        self.assertNotIn('Other / not itemized',
                         body['usage_by_model'])

    def test_stored_books_are_not_rebuilt_twice(self):
        case = self.old_case()
        stored = progress.load(case['id'])
        stored['usage_by_model'] = {
            'muse-spark-1.3': {'calls': 2, 'input_tokens': 150,
                               'output_tokens': 30, 'total_tokens': 180,
                               'duration_s': 2.0},
            'muse-wonder-1.0': {'calls': 2, 'input_tokens': 70,
                                'output_tokens': 14,
                                'total_tokens': 84, 'duration_s': 5.0},
        }
        stored['model_calls'] = [
            {'n': 1, 'model': 'muse-spark-1.3',
             'purpose': 'update_graph',
             'usage': {'input_tokens': 100, 'output_tokens': 20,
                       'total_tokens': 120},
             'duration_s': 1.5, 'request_id': 'r1'},
            {'n': 2, 'model': 'muse-spark-1.3',
             'purpose': 'submit_report',
             'usage': {'input_tokens': 50, 'output_tokens': 10,
                       'total_tokens': 60},
             'duration_s': 0.5, 'request_id': 'r2'},
            {'n': 3, 'model': 'muse-wonder-1.0',
             'purpose': 'blind image reading',
             'usage': {'input_tokens': 30, 'output_tokens': 6,
                       'total_tokens': 36},
             'duration_s': 2.0, 'request_id': 'w1'},
            {'n': 4, 'model': 'muse-wonder-1.0',
             'purpose': 'claims review',
             'usage': {'input_tokens': 40, 'output_tokens': 8,
                       'total_tokens': 48},
             'duration_s': 3.0, 'request_id': 'w2'},
        ]
        progress.save(stored)
        body = self.client.get('/api/cases/%s' % case['id']).json
        self.assertEqual(len(body['model_calls']), 4)
        self.assertNotIn('note', body['usage_by_model']['muse-wonder-1.0'])
        self.assertNotIn('Other / not itemized',
                         body['usage_by_model'])


class CombinedOverviewTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def page(self):
        with self.client.get('/') as response:
            return response.text

    def script(self):
        with self.client.get('/static/app.js') as response:
            return response.text

    def test_five_step_summaries_present(self):
        page = self.page()
        for marker in ('Case overview', '1 · Analysis',
                       '2 · Verification', '3 · Design', '4 · Downloads',
                       '5 · Usage', 'id="step-analysis-status"',
                       'id="step-analysis-turns"',
                       'id="step-analysis-checklist"',
                       'id="step-analysis-report"',
                       'id="step-verification-overall"',
                       'id="step-checks"',
                       'id="step-verification-issues"',
                       'id="step-verification-round"',
                       'id="step-design-thumbs"',
                       'id="step-design-selected"',
                       'id="step-usage-total"',
                       'id="step-usage-models"', '<th>Result</th>'):
            self.assertIn(marker, page)
        self.assertIn('renderSteps', self.script())

    def test_no_overview_tab_or_activity_list(self):
        page = self.page()
        script = self.script()
        for gone in ('>Overview<', 'id="tab-overview"',
                     'tabbtn-overview', 'overview-verify',
                     'overview-checks', 'overview-goal',
                     'overview-usage', 'renderOverview',
                     'Agent activity', 'id="turns"',
                     'No agent turns yet'):
            self.assertNotIn(gone, page)
            self.assertNotIn(gone, script)


class RebuiltOrderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = patch.object(progress, 'RUNS', Path(self.tmp.name))
        runs.start()
        self.addCleanup(runs.stop)
        self.client = app.test_client()

    def turn(self, number, tool, call_id, usage, duration_s):
        return {'turn': number, 'tool': tool, 'call_id': call_id,
                'ok': True, 'usage': usage, 'request_id': 'r%d' % number,
                'model': 'muse-spark-1.3', 'duration_s': duration_s}

    def usage(self, total):
        return {'input_tokens': total - 12, 'output_tokens': 12,
                'total_tokens': total}

    def two_round_case(self, second_report='r2'):
        case = progress.create('old task')
        case['status'] = 'verified'
        case['turns'] = [
            self.turn(1, 'update_graph', 'c1', self.usage(120), 1.0),
            self.turn(2, 'submit_report', 'c2', self.usage(60), 0.5),
            self.turn(3, 'update_graph', 'c3', self.usage(72), 0.7),
            self.turn(4, 'submit_report', 'c4', self.usage(48), 0.4),
        ]
        case['usage_total'] = {
            'input_tokens': 108 + 48 + 60 + 36 + 30 + 40 + 20 + 25,
            'output_tokens': 12 * 4 + 6 + 8 + 4 + 5,
            'total_tokens': 120 + 60 + 72 + 48 + 36 + 48 + 24 + 30,
            'turns': 8, 'duration_s': 1.0 + 0.5 + 0.7 + 0.4 + 2.0 +
            3.0 + 1.5 + 1.2}
        progress.save(case)
        folder = progress.directory(case['id'])
        (folder / 'calls').mkdir(parents=True, exist_ok=True)
        (folder / 'calls' / 'c2.json').write_text(json.dumps(
            {'ok': True, 'result': {'report_id': 'r1'}}),
            encoding='utf-8')
        (folder / 'calls' / 'c4.json').write_text(json.dumps(
            {'ok': True, 'result': {'report_id': 'r2'}}),
            encoding='utf-8')
        (folder / 'verification').mkdir(parents=True, exist_ok=True)
        for number, report_id, calls in (
                (1, 'r1', [('image', 'w1a', 6, 36, 2.0),
                           ('claims', 'w1b', 8, 48, 3.0)]),
                (2, second_report, [('image', 'w2a', 4, 24, 1.5),
                                   ('claims', 'w2b', 5, 30, 1.2)])):
            record = {
                'id': 'v%d' % number, 'report_id': report_id,
                'overall': 'passed',
                'created_at': '2026-10-31T00:00:0%d+00:00' % number,
                'checks': [{'check_id': check, 'status': 'pass',
                            'issues': []}
                           for check, _req, _out, _tot, _dur in calls],
                'model_calls': [
                    {'check_id': check, 'model': 'muse-wonder-1.0',
                     'usage': {'input_tokens': total - out,
                               'output_tokens': out,
                               'total_tokens': total},
                     'request_id': req, 'duration_s': dur,
                     'reused': False}
                    for check, req, out, total, dur in calls],
            }
            (folder / 'verification' / ('v%d.json' % number)).write_text(
                json.dumps(record), encoding='utf-8')
        return case

    def test_wonder_calls_follow_matching_submit_turn(self):
        case = self.two_round_case()
        body = self.client.get('/api/cases/%s' % case['id']).json
        calls = body['model_calls']
        self.assertEqual([c['purpose'] for c in calls],
                         ['update_graph', 'submit_report',
                          'blind image reading', 'claims review',
                          'update_graph', 'submit_report',
                          'blind image reading', 'claims review'])
        self.assertEqual([c['n'] for c in calls], [1, 2, 3, 4, 5, 6, 7, 8])
        self.assertTrue(all(c['result'] == 'ok' for c in calls))
        self.assertEqual(calls[2]['request_id'], 'w1a')
        self.assertEqual(calls[6]['request_id'], 'w2a')

    def test_unanchored_calls_go_last_in_record_order(self):
        case = self.two_round_case(second_report='r9')
        body = self.client.get('/api/cases/%s' % case['id']).json
        calls = body['model_calls']
        self.assertEqual([c['purpose'] for c in calls],
                         ['update_graph', 'submit_report',
                          'blind image reading', 'claims review',
                          'update_graph', 'submit_report',
                          'blind image reading', 'claims review'])
        self.assertEqual(calls[2]['request_id'], 'w1a')
        self.assertEqual(calls[6]['request_id'], 'w2a')
        self.assertEqual([c['n'] for c in calls], [1, 2, 3, 4, 5, 6, 7, 8])


class TranscriptionAttachTests(unittest.TestCase):
    VOICE_MODEL = 'muse-voice-transcribe-1.0'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = patch.object(progress, 'RUNS', Path(self.tmp.name) / 'runs')
        runs.start()
        self.addCleanup(runs.stop)
        voices = patch.object(transcriptions, 'DIR',
                              Path(self.tmp.name) / 'voices')
        voices.start()
        self.addCleanup(voices.stop)
        self.client = app.test_client()
        self.h = {'X-Draw2Verify': 'local-ui'}

    def upload(self, ids=None, task='hello circuit'):
        data = {'image': (png_buffer(), 't.png'), 'task': task}
        if ids is not None:
            data['transcription_ids'] = ids
        return self.client.post('/api/cases', headers=self.h, data=data)

    def record(self, usage=None, **kw):
        params = {'model': self.VOICE_MODEL, 'mode': 'upload',
                  'audio_seconds': 8.0, 'duration_s': 1.5, 'usage': usage}
        params.update(kw)
        return transcriptions.save_record(**params)

    def test_attach_once_and_only_once(self):
        rec = self.record(usage={'input_tokens': 10, 'output_tokens': 5,
                                 'total_tokens': 15})
        response = self.upload(ids=json.dumps([rec['id']]))
        self.assertEqual(response.status_code, 201)
        stored = progress.load(response.json['id'])
        first = stored['model_calls'][0]
        self.assertEqual(first['purpose'], 'voice transcription')
        self.assertEqual(first['model'], self.VOICE_MODEL)
        self.assertEqual(first['audio_seconds'], 8.0)
        self.assertEqual(first['result'], 'ok')
        self.assertEqual(first['transcription_id'], rec['id'])
        row = stored['usage_by_model'][self.VOICE_MODEL]
        self.assertEqual((row['calls'], row['total_tokens'],
                          row['duration_s']), (1, 15, 1.5))
        self.assertEqual(stored['usage_total']['turns'], 1)
        self.assertFalse((transcriptions.DIR / (rec['id'] + '.json')
                          ).exists())
        again = self.upload(ids=json.dumps([rec['id']]))
        self.assertEqual(again.status_code, 400)

    def test_invalid_expired_foreign_ids_rejected(self):
        rec = self.record()
        expired = self.record()
        path = transcriptions.DIR / (expired['id'] + '.json')
        blob = json.loads(path.read_text(encoding='utf-8'))
        blob['created_at'] = '2026-10-30T00:00:00+00:00'
        path.write_text(json.dumps(blob), encoding='utf-8')
        cases = [
            'not json at all',
            json.dumps({'not': 'a list'}),
            json.dumps(['nope']),
            json.dumps(['0' * 32]),
            json.dumps([expired['id']]),
            json.dumps([rec['id'], rec['id']]),
        ]
        for raw in cases:
            with self.subTest(raw=raw):
                response = self.upload(ids=raw)
                self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.get('/api/cases').json, [])

    def test_null_usage_and_sums(self):
        first = self.record(usage=None, duration_s=1.0)
        second = self.record(
            usage={'input_tokens': 20, 'output_tokens': 4,
                   'total_tokens': 24},
            duration_s=2.0)
        response = self.upload(ids=json.dumps([first['id'],
                                               second['id']]))
        self.assertEqual(response.status_code, 201)
        body = self.client.get('/api/cases/%s' % response.json['id']).json
        row = body['usage_by_model'][self.VOICE_MODEL]
        self.assertEqual(row['calls'], 2)
        self.assertEqual(row['total_tokens'], 24)
        self.assertEqual(row['duration_s'], 3.0)
        total = body['usage_total']
        self.assertEqual(total['turns'], 2)
        for field in ('input_tokens', 'output_tokens', 'total_tokens'):
            self.assertEqual(sum(e[field] or 0 for e in
                                 body['usage_by_model'].values()),
                             total[field] or 0)
        voices = [c for c in body['model_calls']
                  if c['purpose'] == 'voice transcription']
        self.assertEqual(len(voices), 2)
        self.assertIsNone(voices[0]['usage'])
        self.assertEqual(voices[1]['usage']['total_tokens'], 24)
        self.assertTrue(all(v['result'] == 'ok' for v in voices))

    def test_prune_stale(self):
        fresh = self.record()
        stale = self.record()
        path = transcriptions.DIR / (stale['id'] + '.json')
        blob = json.loads(path.read_text(encoding='utf-8'))
        blob['created_at'] = '2020-01-01T00:00:00+00:00'
        path.write_text(json.dumps(blob), encoding='utf-8')
        self.assertEqual(transcriptions.prune_stale(), 1)
        self.assertFalse(path.exists())
        self.assertTrue((transcriptions.DIR / (fresh['id'] + '.json')
                         ).exists())


class VoiceDisplayTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_voice_usage_markers_in_script(self):
        with self.client.get('/static/app.js') as response:
            script = response.text
        for marker in ('not reported', 'audio_seconds',
                       'transcription_ids', 'voiceTaskIds',
                       'voice transcription', 's audio'):
            self.assertIn(marker, script)


if __name__ == '__main__':
    unittest.main()
