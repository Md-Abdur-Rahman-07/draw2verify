"""Step 75: evaluation redesign. Seed-image route, side panel,
headline cards, plain words, run cards, coloured chips, run form,
phone thumbnails. Offline only."""
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_kit import progress
from ui.app import app
import ui.app as app_module

HAS_NODE = shutil.which('node') is not None


class Step75Page(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def page(self, path='/'):
        with self.client.get(path) as response:
            return response.text.replace('\r\n', '\n')

    def asset(self, name):
        with self.client.get('/static/%s' % name) as response:
            return response.text.replace('\r\n', '\n')


class SeedImageRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_valid_ids_return_image(self):
        magic = {'image/png': b'\x89PNG', 'image/jpeg': b'\xff\xd8\xff',
                 'image/webp': b'RIFF'}
        for case_id in ('D01', 'D10', 'E01', 'E20'):
            with self.client.get('/api/evaluation/seed-image/%s'
                                 % case_id) as response:
                self.assertEqual(response.status_code, 200, case_id)
                self.assertIn(response.content_type, magic, case_id)
                self.assertTrue(
                    response.data.startswith(
                        magic[response.content_type]), case_id)

    def test_unknown_and_bad_ids_404(self):
        for case_id in ('D99', 'E30', 'D1', 'DD01', 'T01', 'e01', 'E1x',
                        '..', '%2e%2e'):
            with self.client.get('/api/evaluation/seed-image/%s'
                                 % case_id) as response:
                self.assertEqual(response.status_code, 404, case_id)

    def test_manifest_escape_and_tasks_rejected(self):
        for image in ('../ground_truth/x.png',
                      '../../ground_truth/heldout/E01/key.json',
                      '/etc/passwd', 'tasks/dev/D01.json',
                      'images/dev/notes.txt', '', None, 123):
            manifest = {'cases': [{'id': 'D01', 'image': image}]}
            with patch.object(app_module, '_seed_manifest',
                              return_value=manifest):
                with self.client.get(
                        '/api/evaluation/seed-image/D01') as response:
                    self.assertEqual(response.status_code, 404, image)

    def test_served_paths_stay_inside_seed_images(self):
        manifest = json.loads(
            Path('seeds/manifest.json').read_text(encoding='utf-8'))
        seen = []
        real_send = app_module.send_file

        def spy(target, **kwargs):
            seen.append(str(Path(target).resolve()))
            return real_send(target, **kwargs)

        with patch.object(app_module, 'send_file', side_effect=spy):
            for entry in manifest['cases']:
                with self.client.get('/api/evaluation/seed-image/%s'
                                     % entry['id']) as response:
                    self.assertEqual(response.status_code, 200,
                                     entry['id'])
        root = Path('seeds/images').resolve()
        self.assertTrue(seen)
        for path in seen:
            Path(path).relative_to(root)
            self.assertNotIn('ground_truth', path)
            self.assertNotIn('tasks', Path(path).parts)


class LiveCaseExistsTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_rows_carry_live_case_exists(self):
        body = self.client.get('/api/evaluation').json
        rows = [row for run in body['runs']
                for row in run.get('case_rows') or []]
        self.assertTrue(rows)
        for row in rows:
            self.assertIn('live_case_exists', row)
            self.assertIsInstance(row['live_case_exists'], bool)

    def test_empty_runtime_means_no_live_case_but_thumbs_work(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with patch.object(progress, 'RUNS', Path(tmp.name)):
            body = self.client.get('/api/evaluation').json
            rows = [row for run in body['runs']
                    for row in run.get('case_rows') or []]
            self.assertTrue(rows)
            for row in rows:
                self.assertFalse(row['live_case_exists'])
            with self.client.get(
                    '/api/evaluation/seed-image/D01') as response:
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.data.startswith(b'\x89PNG'))


class SidePanelTests(Step75Page):
    BULLETS = (
        'This page tests the same agent on circuits where the correct '
        'answer is known.',
        '30 test circuits hand-drawn by the author: 10 practice '
        '(Development) and 20 final test (Held-out).',
        'The agent and the verifier never see the correct answers.',
        'Before the final test the code is locked (frozen), so it cannot '
        'be adjusted to fit the answers.',
        'After a run, a separate scorer (plain rules, no AI) compares the '
        'results with the correct answers.',
        'Network or API problems are listed separately; they are not '
        'counted as wrong answers.',
        'Results are saved in the project (evaluation/results), so '
        'everyone sees the same numbers.',
        'How to read the score',
        'Parts found: did it find every component?',
        'Connections: did it connect them correctly?',
        'Numbers: do its voltages/currents match the answer?',
        'Wrong answers let through: wrong answers the verifier still '
        'approved (lower is better).',
        'Try it yourself',
        'Choose Development, type D01, click Run evaluation. It takes a '
        'few minutes and uses your Meta Model API key.',
    )

    def test_panel_copy_and_layout(self):
        page = self.page('/evaluation')
        self.assertIn('class="eval-side"', page)
        self.assertIn('What happens here', page)
        for bullet in self.BULLETS:
            self.assertIn(bullet, page)
        css = self.asset('style.css')
        for marker in ('.eval-layout', '.eval-side', '.eval-main',
                       'flex: 1', 'min-width: 0', 'flex: 0 0 290px',
                       'position: sticky'):
            self.assertIn(marker, css)

    def test_how_button_hidden_on_eval_only(self):
        script = self.asset('app.js')
        self.assertIn("$('how-btn').hidden=true", script)
        self.assertNotIn('how-evaluation', script)
        for path in ('/', '/evaluation'):
            page = self.page(path)
            self.assertIn('id="how-btn"', page)
            self.assertIn('id="how-analysis"', page)
            self.assertNotIn('id="how-evaluation"', page)


class MainOrderTests(Step75Page):
    def test_main_column_order(self):
        page = self.page('/evaluation')
        form = page.index('<h2>Run a new evaluation</h2>')
        final = page.index('<h2>Final held-out result (both runs together)</h2>')
        measured = page.index('<h2>Measured results</h2>')
        runs = page.index('<h2>Runs</h2>')
        cases = page.index('<h2>Cases</h2>')
        score = page.index('<h2>Score summary</h2>')
        self.assertLess(form, final)
        self.assertLess(final, measured)
        self.assertLess(measured, runs)
        self.assertLess(runs, cases)
        self.assertLess(cases, score)
        for marker in ('id="eval-final"', 'id="eval-final-cards"',
                       'id="eval-final-note"', 'id="eval-selected-name"',
                       'id="eval-cards"', 'id="eval-rerun"',
                       'id="eval-tokens-words"', 'Number tasks',
                       'Asked a question', 'Connection tasks',
                       'Depends on model choice'):
            self.assertIn(marker, page)

    def test_suite_radios_and_labels(self):
        page = self.page('/evaluation')
        self.assertIn('name="split"', page)
        self.assertIn('>Development</strong> — 10 practice cases<', page)
        self.assertIn('>Held-out</strong> — 20 final-test cases<', page)
        self.assertIn('Only these cases (optional)', page)
        self.assertIn('Token limit (optional)', page)
        self.assertIn('the run stops if it uses more', page)
        self.assertIn('id="heldout-confirm"', page)
        self.assertNotIn('id="split"', page)


class RunCardTests(Step75Page):
    def test_card_markers(self):
        script = self.asset('app.js')
        for marker in ('run-card', 'run-label', 'run-date', 'run-meta',
                       'run-chips', 'run-id',
                       "'Held-out · final test'",
                       "'Development · practice'",
                       'runDateWords', 'defaultEvalRun',
                       'selectedEvalRun', "' selected'",
                       'Score now (compare with answer keys)'):
            self.assertIn(marker, script)
        css = self.asset('style.css')
        for marker in ('.run-card', '.run-card.selected',
                       '.run-label', '.run-id'):
            self.assertIn(marker, css)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_date_words_with_node(self):
        script = self.asset('app.js')
        words = re.search(r'^function runDateWords\(.*$', script, re.M)
        self.assertIsNotNone(words)
        helper = re.search(r'^function runDate\(.*$', script, re.M)
        self.assertIsNotNone(helper)
        fmt = re.search(r'^function fmtDate\(.*$', script, re.M)
        self.assertIsNotNone(fmt)
        probe = (fmt.group(0) + '\n' + helper.group(0) + '\n' +
                 words.group(0) +
                 '\nconsole.log(JSON.stringify(['
                 "runDateWords({started_at:'2026-11-02T06:42:46+00:00',"
                 "run_id:'heldout-20261102-064246-103d4017'}),"
                 "runDateWords({started_at:'2026-11-03T22:51:05+00:00',"
                 "run_id:'dev-20261101-173150-423cde74'}),"
                 "runDateWords({run_id:'dev-20261101-173150-423cde74'}),"
                 "runDateWords({})]));")
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60,
                              env={**os.environ, 'TZ': 'UTC'})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            json.loads(proc.stdout),
            ['2 Nov 2026, 06:42', '3 Nov 2026, 22:51',
             '1 Nov 2026, 17:31', '?'])

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_default_run_prefers_frozen_scored_heldout(self):
        script = self.asset('app.js')
        match = re.search(r'^function defaultEvalRun\(.*$', script, re.M)
        self.assertIsNotNone(match)
        helper = re.search(r'^function mainHeldoutRun\(.*$', script, re.M)
        self.assertIsNotNone(helper)
        probe = (helper.group(0) + '\n' + match.group(0) +
                 '\nglobal.evalRuns=[{run_id:"new-dev",split:"dev",'
                 'frozen:true,scores:{},cases:["D01"],'
                 'started_at:"2026-11-03T00:00:00"},'
                 '{run_id:"old-heldout",split:"heldout",frozen:true,'
                 'scores:{},cases:["E01"],started_at:"2026-11-01T00:00:00"},'
                 '{run_id:"big-heldout",split:"heldout",frozen:true,'
                 'scores:{},cases:["E01","E02"],'
                 'started_at:"2026-11-02T00:00:00"}];'
                 '\nconsole.log(JSON.stringify('
                 'defaultEvalRun().run_id));'
                 '\nglobal.evalRuns=[{run_id:"only-dev",split:"dev"}];'
                 '\nconsole.log(JSON.stringify('
                 'defaultEvalRun().run_id));')
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout.splitlines()[0]),
                         'big-heldout')
        self.assertEqual(json.loads(proc.stdout.splitlines()[1]),
                         'only-dev')


class HeadlineCardTests(Step75Page):
    def test_card_and_rerun_markers(self):
        script = self.asset('app.js')
        for marker in ('scorePair', 'score-card', 'score-big',
                       'score-label', 'score-sub', "'Parts found'",
                       "'Connections correct'", "'Numbers correct'",
                       "'Wrong answers let through'",
                       "'Not scored (network/API problems)'",
                       "'This run used '", "' tokens in total.'",
                       'rerunLine', "' run again in '", 'joinIds'):
            self.assertIn(marker, script)
        css = self.asset('style.css')
        for marker in ('.score-cards', '.score-card',
                       '.score-card.warn', '.score-card.ok',
                       '.score-card.muted'):
            self.assertIn(marker, css)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_helpers_with_node(self):
        script = self.asset('app.js')
        parts = []
        for name in ('scorePair', 'joinIds', 'rerunLine',
                     'runDateWords', 'runDate', 'fmtDate'):
            match = re.search(r'^function %s\(.*$' % name, script, re.M)
            self.assertIsNotNone(match, name)
            parts.append(match.group(0))
        probe = ('\n'.join(parts) +
                 '\nglobal.evalRuns=[{run_id:"r2",split:"heldout",'
                 'started_at:"2026-11-03T00:00:00",case_rows:'
                 '[{case_id:"E14",final_status:"verified"},'
                 '{case_id:"E17",final_status:"verified"}]}];'
                 '\nconsole.log(JSON.stringify(['
                 "scorePair({pass:16,fail:0}),"
                 "scorePair({pass:13,fail:2}),"
                 "joinIds(['E14','E17']),"
                 "rerunLine({run_id:'r1',split:'heldout',"
                 "started_at:'2026-11-02T00:00:00'},['E14','E17'])]));")
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60,
                              env={**os.environ, 'TZ': 'UTC'})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            json.loads(proc.stdout),
            ['16/16', '13/15', 'E14 and E17',
             'E14 and E17 were run again in 3 Nov 2026, 00:00: '
             'both verified.'])


class PlainTextTests(Step75Page):
    def test_plain_words_and_dim_names(self):
        script = self.asset('app.js')
        for marker in ('The verifier approved ',
                       'None of them were wrong.',
                       ' of them were wrong', 'Across all ',
                       'scored cases, that is',
                       'Stopped by network or API problems (not scored): ',
                       "'Not run: '", "'Refused for safety checks: '",
                       "'Parts found'", "'Connections correct'",
                       "'Numbers correct'",
                       "'Behaviour explained (needs human review)'",
                       "'Verifier decided correctly'",
                       "'Fixed after feedback'", 'dimWord',
                       'dim-hint'):
            self.assertIn(marker, script)
        for stale in ('Wrongly accepted / all accepted',
                      'Operational failures: ', 'integrity refusals'):
            self.assertNotIn(stale, script)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_dim_words_with_node(self):
        script = self.asset('app.js')
        match = re.search(r'^function dimWord\(.*$', script, re.M)
        self.assertIsNotNone(match)
        probe = (match.group(0) +
                 '\nconsole.log(JSON.stringify(['
                 "dimWord('components'),dimWord('connectivity'),"
                 "dimWord('numerical'),dimWord('behaviour'),"
                 "dimWord('verification'),dimWord('recovery')]));")
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            json.loads(proc.stdout),
            ['Parts found', 'Connections correct', 'Numbers correct',
             'Behaviour explained (needs human review)',
             'Verifier decided correctly', 'Fixed after feedback'])


class CasesTableTests(Step75Page):
    def test_seed_thumbs_links_and_chips(self):
        script = self.asset('app.js')
        for marker in ('/api/evaluation/seed-image/', 'eval-thumb',
                       'Enlarge seed image', "'Open case'",
                       'live_case_exists', 'image-dialog',
                       "'chip '+statusTone(fs)",
                       "'chip '+overallTone(fv)"):
            self.assertIn(marker, script)
        self.assertNotIn("'/api/cases/'+row.live_case_id+'/image'",
                         script)


class VerdictChipTests(Step75Page):
    def test_tone_markers(self):
        script = self.asset('app.js')
        self.assertIn('const tone=verdictTone(v)', script)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_tone_mapping_with_node(self):
        script = self.asset('app.js')
        match = re.search(r'^function verdictTone\(.*$', script, re.M)
        self.assertIsNotNone(match)
        probe = (match.group(0) +
                 '\nconsole.log(JSON.stringify(['
                 "verdictTone('pass'),verdictTone('fail'),"
                 "verdictTone('review'),verdictTone('na')]));")
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout),
                         ['tone-ok', 'tone-bad', 'tone-warn', ''])


class PhoneThumbsTests(Step75Page):
    def test_stack_without_overlap(self):
        css = self.asset('style.css')
        self.assertIn('.design-thumb', css)
        starts = [m.start() for m in
                re.finditer(r'@media \(max-width: 800px\)', css)]
        self.assertTrue(starts)
        markers = ('#step-design-thumbs', 'flex-direction: column',
                   '.design-thumb', 'flex: none', 'width: 100%',
                   '.thumb-sch svg', 'max-height: none')
        windows = [css[s:s + 800] for s in starts]
        self.assertTrue(
            any(all(m in window for m in markers)
                for window in windows))


class NoMoneyWordingTests(Step75Page):
    def test_no_money_words_on_eval(self):
        page = self.page('/evaluation')
        script = self.asset('app.js')
        css = self.asset('style.css')
        for blob in (page, script, css):
            for word in ('cost', 'price', 'payment', 'billing', '€', '£',
                         'dollar'):
                found = [m for m in re.finditer(word, blob, re.I)]
                self.assertEqual(found, [], word)


class SplitHelperTests(Step75Page):
    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_split_eval_reads_checked_radio(self):
        script = self.asset('app.js')
        match = re.search(r'^function splitEval\(.*$', script, re.M)
        self.assertIsNotNone(match)
        probe = (match.group(0) +
                 '\nglobal.document={querySelector:()=>({value:'
                 "'heldout'})};"
                 '\nconsole.log(JSON.stringify(splitEval()));'
                 '\nglobal.document={querySelector:()=>null};'
                 '\nconsole.log(JSON.stringify(splitEval()));')
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout.splitlines()[0]),
                         'heldout')
        self.assertEqual(json.loads(proc.stdout.splitlines()[1]), 'dev')


if __name__ == '__main__':
    unittest.main()
