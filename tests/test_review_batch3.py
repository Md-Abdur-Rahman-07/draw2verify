"""Owner review batch 3: eval stop, held-out confirm, task_kind,
finding labels, proof chips, and layout A-F. Offline only."""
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

from PIL import Image

from agent import circuit_check
from agent import loop as agent_loop
from agent_kit import client, progress
from agent_kit.tools.context import ToolContext
from evaluation import runner
from tests.test_loop import FakeModel, make_response
from ui.app import app

ROOT = Path(__file__).resolve().parents[1]
HAS_NODE = shutil.which('node') is not None


class Batch3Page(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def page(self):
        with self.client.get('/') as response:
            return response.text

    def asset(self, name):
        with self.client.get('/static/%s' % name) as response:
            return response.text


class EvalStopRouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.results = Path(self.tmp.name) / 'results'
        self.results.mkdir(parents=True)
        patcher = patch.object(runner, 'RESULTS', self.results)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = app.test_client()
        self.headers = {'X-Draw2Verify': 'local-ui'}

    def make_run(self, run_id='dev-20261103-000000-abcdef12'):
        run_dir = self.results / run_id
        run_dir.mkdir(parents=True)
        run = {'run_id': run_id, 'split': 'dev', 'cases': ['D01'],
               'status': 'running', 'finished_at': None,
               'stop_requested': False}
        (run_dir / 'run.json').write_text(json.dumps(run), encoding='utf-8')
        return run_id

    def test_stop_sets_flag_in_active_run(self):
        run_id = self.make_run()
        with patch.object(runner, 'active_run', return_value=run_id):
            with self.client.post('/api/evaluation/stop',
                                  headers=self.headers, json={}) as response:
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.json['stop_requested'])
        stored = json.loads((self.results / run_id / 'run.json')
                            .read_text(encoding='utf-8'))
        self.assertTrue(stored['stop_requested'])

    def test_stop_refused_when_no_run_active(self):
        with patch.object(runner, 'active_run', return_value=None):
            with self.client.post('/api/evaluation/stop',
                                  headers=self.headers, json={}) as response:
                self.assertEqual(response.status_code, 400)
                self.assertIn('No evaluation run is active',
                              response.json['error'])

    def test_stop_requires_header(self):
        run_id = self.make_run()
        with patch.object(runner, 'active_run', return_value=run_id):
            with self.client.post('/api/evaluation/stop',
                                  json={}) as response:
                self.assertEqual(response.status_code, 403)


class EvalStopUiTests(Batch3Page):
    def test_stop_button_markup(self):
        page = self.page()
        self.assertIn('id="stop-evaluation"', page)
        self.assertIn('>Stop evaluation</button>', page)

    def test_stop_logic_and_stopping_text(self):
        script = self.asset('app.js')
        for marker in ('stopEval', '/api/evaluation/stop',
                       'Stopping after the current case…',
                       "$('stop-evaluation').hidden=false",
                       "$('stop-evaluation').hidden=true",
                       "$('stop-evaluation').disabled",
                       'stop_requested'):
            self.assertIn(marker, script)


class HeldoutConfirmTests(Batch3Page):
    TEXT = ('This runs all 20 held-out cases and uses many tokens. '
            'Held-out results are the frozen evaluation; run only when '
            'the code is frozen. Continue?')

    def test_dev_is_default(self):
        page = self.page()
        self.assertIn('<input type="radio" name="split" value="dev" checked>',
                      page)
        self.assertIn('<input type="radio" name="split" value="heldout">',
                      page)

    def test_inline_confirmation_markup(self):
        page = self.page()
        self.assertIn('id="heldout-confirm"', page)
        self.assertIn(self.TEXT, page)
        self.assertIn('id="heldout-yes"', page)
        self.assertIn('>Start held-out run</button>', page)
        self.assertIn('id="heldout-no"', page)
        self.assertIn('>Cancel</button>', page)

    def test_heldout_requires_confirm_dev_starts_directly(self):
        script = self.asset('app.js')
        for marker in ("splitEval()==='heldout'",
                       "$('heldout-confirm').hidden=false",
                       "$('heldout-confirm').hidden=true",
                       "$('heldout-yes').onclick",
                       "$('heldout-no').onclick"):
            self.assertIn(marker, script)
        self.assertNotIn('window.confirm', script)
        self.assertNotIn('window.alert', script)
        self.assertNotIn('window.prompt', script)
        self.assertNotIn('innerHTML', script)


class TaskKindTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = patch.object(progress, 'RUNS', Path(self.tmp.name))
        runs.start()
        self.addCleanup(runs.stop)
        env = patch.dict(os.environ, {'MAX_AGENT_TURNS': '30',
                                      'MAX_RESUME_TURNS': '15'})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('AGENT_CIRCUIT_CHECK', None)
        self.fake = FakeModel([])
        responder = patch.object(client, 'respond', self.fake)
        responder.start()
        self.addCleanup(responder.stop)
        self.case = progress.create('What is the capital of France?')
        self.ctx = ToolContext(self.case['id'])
        Image.new('RGB', (64, 48), 'white').save(
            self.ctx.case_dir / 'original.png')
        self.client = app.test_client()
        self.headers = {'X-Draw2Verify': 'local-ui'}

    def verdict(self, is_circuit=True, confidence='high', kind='unrelated',
              reason='ok', task_reason='about geography'):
        payload = {'is_circuit': is_circuit, 'confidence': confidence,
                   'reason': reason}
        if kind is not None:
            payload['task_kind'] = kind
            payload['task_reason'] = task_reason
        return make_response(text=json.dumps(payload))

    def clarify_script(self):
        return [make_response(
            [('c1', 'request_clarification', {'question': 'Q?', 'options': ['Yes', 'No']})])]

    def test_unrelated_high_sets_needs_question_without_agent_turn(self):
        self.fake.script = [self.verdict(True, 'high', 'unrelated')]
        out = agent_loop.run_agent(self.case['id'])
        self.assertEqual(out['status'], 'needs_question')
        self.assertFalse(out.get('turns'))
        self.assertEqual(len(self.fake.calls), 1)
        self.assertEqual(self.fake.calls[0]['role'], 'reader')
        self.assertEqual(out['circuit_check']['task_kind'], 'unrelated')

    def test_general_request_proceeds(self):
        self.fake.script = [self.verdict(True, 'high', 'general_request')] \
            + self.clarify_script()
        out = agent_loop.run_agent(self.case['id'])
        self.assertEqual(out['status'], 'needs_input')
        self.assertEqual(len(self.fake.calls), 2)
        self.assertEqual(self.fake.calls[1]['role'], 'agent')

    def test_circuit_question_proceeds(self):
        self.fake.script = [self.verdict(True, 'high', 'circuit_question')] \
            + self.clarify_script()
        out = agent_loop.run_agent(self.case['id'])
        self.assertEqual(out['status'], 'needs_input')
        self.assertEqual(len(self.fake.calls), 2)

    def test_unsure_confidence_proceeds(self):
        self.fake.script = [self.verdict(True, 'medium', 'unrelated')] \
            + self.clarify_script()
        out = agent_loop.run_agent(self.case['id'])
        self.assertEqual(out['status'], 'needs_input')
        self.assertEqual(len(self.fake.calls), 2)

    def test_missing_task_kind_proceeds(self):
        self.fake.script = [self.verdict(True, 'high', None)] \
            + self.clarify_script()
        out = agent_loop.run_agent(self.case['id'])
        self.assertEqual(out['status'], 'needs_input')
        self.assertEqual(len(self.fake.calls), 2)

    def test_malformed_reply_proceeds(self):
        self.fake.script = [make_response(text='not json')] \
            + self.clarify_script()
        out = agent_loop.run_agent(self.case['id'])
        self.assertEqual(out['status'], 'needs_input')

    def test_task_route_allows_edit_in_needs_question(self):
        stored = progress.load(self.case['id'])
        stored['status'] = 'needs_question'
        progress.save(stored)
        with self.client.post('/api/cases/%s/task' % self.case['id'],
                              headers=self.headers,
                              json={'task': 'Explain this circuit'}) as resp:
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json['task'], 'Explain this circuit')
            self.assertEqual(resp.json['status'], 'new')

    def test_single_reader_call_carries_task(self):
        self.fake.script = [self.verdict(True, 'high', 'unrelated')]
        agent_loop.run_agent(self.case['id'])
        self.assertEqual(len(self.fake.calls), 1)
        call = self.fake.calls[0]
        self.assertIn('task_kind', call['instructions'])
        blob = json.dumps(call['messages'])
        self.assertIn('What is the capital of France?', blob)


class NeedsQuestionUiTests(Batch3Page):
    def test_message_chip_and_suggestions(self):
        script = self.asset('app.js')
        for marker in (
                "Your question doesn't seem to be about this circuit. "
                'What would you like to know?',
                "'? Needs a clearer question'",
                "||s==='needs_question'",
                'renderQuestionSuggestions',
                "'Explain this circuit'",
                "'Find the voltage at each node'",
                "'Check whether it meets a target'",
                "$('clarify-text').value=text",
                "c.status==='needs_question'"):
            self.assertIn(marker, script)
        page = self.page()
        self.assertIn('id="question-suggestions"', page)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_needs_question_tone_is_warn(self):
        script = self.asset('app.js')
        match = re.search(r'^function statusTone\(s\)\{.*$', script, re.M)
        self.assertIsNotNone(match)
        probe = (match.group(0) +
                 "\nconsole.log(JSON.stringify("
                 "statusTone('needs_question')));")
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout), 'tone-warn')


class FindingLabelTests(Batch3Page):
    def test_label_markers(self):
        script = self.asset('app.js')
        for marker in ('findingKindLabel',
                       'Seen in drawing · Muse Spark',
                       'Simulated · ngspice',
                       'Worked out · Muse Spark',
                       'Assumed · Muse Spark',
                       'solverExtraLabel',
                       '✓ checked by solver',
                       'solver not applicable',
                       'finding-kind',
                       'solver-chip'):
            self.assertIn(marker, script)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_kind_mapping_with_node(self):
        script = self.asset('app.js')
        match = re.search(r'^function findingKindLabel\(.*$', script, re.M)
        self.assertIsNotNone(match)
        probe = (match.group(0) +
                 '\nconsole.log(JSON.stringify(['
                 "findingKindLabel('observed'),"
                 "findingKindLabel('measured'),"
                 "findingKindLabel('calculated'),"
                 "findingKindLabel('assumption')]));")
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            json.loads(proc.stdout),
            ['Seen in drawing · Muse Spark', 'Simulated · ngspice',
             'Worked out · Muse Spark', 'Assumed · Muse Spark'])

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_solver_extra_with_node(self):
        script = self.asset('app.js')
        match = re.search(r'^function solverExtraLabel\(.*$', script, re.M)
        self.assertIsNotNone(match)
        probe = (match.group(0) +
                 '\nconsole.log(JSON.stringify(['
                 "solverExtraLabel([{status:'compared',agree:true}]),"
                 "solverExtraLabel([{status:'compared',agree:true},"
                 "{status:'compared',agree:true}]),"
                 "solverExtraLabel([{status:'not_applicable'}]),"
                 "solverExtraLabel([{status:'compared',agree:false}]),"
                 'solverExtraLabel([])]));')
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout),
                         ['✓ checked by solver', '✓ checked by solver',
                          'solver not applicable', '', ''])


class EvidenceRouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = patch.object(progress, 'RUNS', Path(self.tmp.name))
        runs.start()
        self.addCleanup(runs.stop)
        self.client = app.test_client()
        self.case = progress.create('Explain the divider circuit')
        self.ctx = ToolContext(self.case['id'])

    def write_evidence(self, eid='E1', question='What is R1?',
                       with_crop=True):
        folder = self.ctx.case_dir / 'evidence'
        folder.mkdir(parents=True, exist_ok=True)
        record = {'id': eid, 'kind': 'image_reading',
                  'source_image': 'original', 'region': None,
                  'observation': 'R1 reads 1k.', 'confidence': 'high',
                  'uncertainty': None, 'question': question}
        sha = None
        if with_crop:
            buf = io.BytesIO()
            Image.new('RGB', (16, 12), 'white').save(buf, format='PNG')
            raw = buf.getvalue()
            import hashlib
            sha = hashlib.sha256(raw).hexdigest()
            crops = folder / 'crops'
            crops.mkdir(parents=True, exist_ok=True)
            (crops / (sha + '.png')).write_bytes(raw)
            record['crop_sha256'] = sha
        (folder / (eid + '.json')).write_text(json.dumps(record),
                                              encoding='utf-8')
        return sha

    def test_detail_returns_fields_without_paths(self):
        self.write_evidence()
        with self.client.get('/api/cases/%s/evidence/E1'
                             % self.case['id']) as response:
            self.assertEqual(response.status_code, 200)
            body = response.json
        self.assertEqual(body['id'], 'E1')
        self.assertEqual(body['observation'], 'R1 reads 1k.')
        self.assertEqual(body['kind'], 'image_reading')
        self.assertEqual(body['confidence'], 'high')
        self.assertEqual(body['question'], 'What is R1?')
        self.assertTrue(body['has_crop'])
        blob = json.dumps(body)
        for banned in ('.json', '.png', 'runtime', 'evidence/',
                       'crops', str(self.ctx.case_dir)):
            self.assertNotIn(banned, blob)

    def test_detail_without_crop(self):
        self.write_evidence(with_crop=False)
        with self.client.get('/api/cases/%s/evidence/E1'
                             % self.case['id']) as response:
            self.assertEqual(response.status_code, 200)
            self.assertFalse(response.json['has_crop'])

    def test_detail_validates_ids(self):
        self.write_evidence()
        for bad in ('bad', 'E', '../E1', 'E1.json', 'e1'):
            with self.client.get('/api/cases/%s/evidence/%s'
                                 % (self.case['id'], bad)) as response:
                self.assertIn(response.status_code, (400, 404), bad)
        with self.client.get('/api/cases/%s/evidence/E9'
                             % self.case['id']) as response:
            self.assertEqual(response.status_code, 404)

    def test_crop_serves_png(self):
        self.write_evidence()
        with self.client.get('/api/cases/%s/evidence/E1/crop'
                             % self.case['id']) as response:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.content_type, 'image/png')
            self.assertTrue(response.data.startswith(b'\x89PNG'))

    def test_crop_missing_is_404(self):
        self.write_evidence(with_crop=False)
        with self.client.get('/api/cases/%s/evidence/E1/crop'
                             % self.case['id']) as response:
            self.assertEqual(response.status_code, 404)
        with self.client.get('/api/cases/%s/evidence/E9/crop'
                             % self.case['id']) as response:
            self.assertEqual(response.status_code, 404)
        with self.client.get('/api/cases/%s/evidence/bad/crop'
                             % self.case['id']) as response:
            self.assertIn(response.status_code, (400, 404))


class ProofChipUiTests(Batch3Page):
    def test_chip_markers(self):
        script = self.asset('app.js')
        for marker in ('proof-chip', 'proof-chips', 'proof-panel',
                       'showEvidence', 'showSim',
                       '/evidence/', '/crop', 'has_crop',
                       'String(sid).slice(0,8)',
                       'Solver check: ',
                       'Question asked: ',
                       'findingBlock', 'renderFindings',
                       'fillSolverLabel'):
            self.assertIn(marker, script)
        self.assertNotIn('evidence: none', script.replace(
            '||', '||'))
        # Finding blocks omit empty proof; the old "none" labels are gone
        # from the findings renderer (kept only in legacy findingText).
        renderer = script[script.index('function findingBlock'):]
        renderer = renderer[:renderer.index('async function fillSolverLabel')]
        self.assertNotIn('none', renderer)

    def test_sim_route_validates_and_hides_paths(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with patch.object(progress, 'RUNS', Path(tmp.name)):
            case = progress.create('Explain it')
            client = app.test_client()
            with client.get('/api/cases/%s/simulations/bad'
                            % case['id']) as response:
                self.assertEqual(response.status_code, 400)
            with client.get('/api/cases/%s/simulations/%s'
                            % (case['id'], '0' * 16)) as response:
                self.assertEqual(response.status_code, 404)


class NumberedChecksTests(Batch3Page):
    EXPLAINS = (
        'checks that every cited ID, version and file exists and is '
        'unchanged',
        'checks the report numbers against the saved simulation '
        'results, cross-checked by the solver',
        'checks that every checklist question is answered with proof',
        "Muse Wonder checks that the blind reading matches the "
        "agent's circuit",
        'Muse Wonder checks that every finding is supported by its '
        'evidence')

    def test_numbered_markers(self):
        script = self.asset('app.js')
        for marker in ('numberedCheckText', 'checkExplain', 'checkTitle',
                       '1. Structure', '2. Simulation', '3. Checklist',
                       '4. Image', '5. Claims',
                       "['structure','simulation','checklist','image','claims']",
                       'k.notes', 'k.issues', 'issueText(it)'):
            # '1. Structure' etc. appear via checkTitle + numbering
            if marker[0].isdigit():
                continue
            self.assertIn(marker, script)
        for text in self.EXPLAINS:
            self.assertIn(text, script)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_numbered_text_with_node(self):
        script = self.asset('app.js')
        parts = []
        for name in ('checkExplain', 'checkTitle', 'numberedCheckText'):
            match = re.search(r'^function %s\(.*$' % name, script, re.M)
            self.assertIsNotNone(match, name)
            parts.append(match.group(0))
        probe = ('\n'.join(parts) +
                 '\nconsole.log(JSON.stringify(['
                 "numberedCheckText(1,{check_id:'structure',status:'pass'}),"
                 "numberedCheckText(2,{check_id:'simulation',status:'fail'}),"
                 "numberedCheckText(3,{check_id:'checklist',status:'pass'}),"
                 "numberedCheckText(4,{check_id:'image',status:'pass'}),"
                 "numberedCheckText(5,{check_id:'claims',status:'pass'})]));")
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual(
            out[0],
            '1. Structure: pass (checks that every cited ID, version '
            'and file exists and is unchanged)')
        self.assertTrue(out[1].startswith('2. Simulation: fail ('))
        self.assertIn('report numbers', out[1])
        self.assertTrue(out[2].startswith('3. Checklist: pass ('))
        self.assertTrue(out[3].startswith('4. Image: pass ('))
        self.assertIn('Muse Wonder checks', out[3])
        self.assertIn('blind reading', out[3])
        self.assertTrue(out[4].startswith('5. Claims: pass ('))
        self.assertIn('Muse Wonder checks that every finding is '
                      'supported', out[4])


class OverviewRunnerTests(Batch3Page):
    def test_runner_markers(self):
        script = self.asset('app.js')
        for marker in ('checkRunner', "'deterministic'", "'Muse Wonder'",
                       "+' ('+checkRunner(id)+')'"):
            self.assertIn(marker, script)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_runner_mapping_with_node(self):
        script = self.asset('app.js')
        match = re.search(r'^function checkRunner\(.*$', script, re.M)
        self.assertIsNotNone(match)
        probe = (match.group(0) +
                 '\nconsole.log(JSON.stringify(['
                 "checkRunner('structure'),checkRunner('simulation'),"
                 "checkRunner('checklist'),checkRunner('image'),"
                 "checkRunner('claims')]));")
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout),
                         ['deterministic', 'deterministic', 'deterministic',
                          'Muse Wonder', 'Muse Wonder'])


class NoListMarkupTests(Batch3Page):
    def test_design_and_findings_use_divs(self):
        page = self.page()
        self.assertIn('<div id="step-design-thumbs">', page)
        self.assertNotIn('step-design-alts', page)
        self.assertIn('<div id="report-findings">', page)
        self.assertNotIn('<ul id="report-findings"', page)
        script = self.asset('app.js')
        self.assertIn("createElement('div')", script)
        self.assertIn('renderDesignThumbs', script)
        self.assertIn('cap.append(goalChip(d.goal))', script)
        self.assertNotIn("list('step-design-alts'", script)
        self.assertNotIn("list('report-findings'", script)

    def test_finding_block_shape(self):
        script = self.asset('app.js')
        for marker in ("wrap.className='finding'",
                       "createElement('strong')",
                       'findingKindLabel(f.kind)',
                       "chips.className='proof-chips'"):
            self.assertIn(marker, script)


class VerifyHighlightTests(Batch3Page):
    def test_card_markup_and_button(self):
        page = self.page()
        self.assertIn('class="step verify-highlight"', page)
        self.assertIn('id="verify-details"', page)
        self.assertIn('aria-label="Open verification details"', page)
        self.assertIn('Details →', page)

    def test_highlight_css(self):
        css = self.asset('style.css')
        for marker in ('--verify-bg', '--verify-border',
                       '.step.verify-highlight',
                       '.verify-details-wrap'):
            self.assertIn(marker, css)

    def test_details_targets_verification_tab(self):
        script = self.asset('app.js')
        for marker in ("$('verify-details').onclick",
                       "showTab('verification')",
                       "$('tab-verification').scrollIntoView()",
                       "$('tabbtn-verification').focus()"):
            self.assertIn(marker, script)

    def test_contrast_aa(self):
        css = self.asset('style.css')
        bg = re.search(r'--verify-bg:\s*(#[0-9a-fA-F]{6})', css)
        self.assertIsNotNone(bg)
        self.assertTrue(self._contrast('#1a1a1a', bg.group(1)) >= 4.5)

    @staticmethod
    def _contrast(first, second):
        def lum(code):
            rgb = [int(code[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
            adj = [v / 12.92 if v <= 0.03928
                   else ((v + 0.055) / 1.055) ** 2.4 for v in rgb]
            return 0.2126 * adj[0] + 0.7152 * adj[1] + 0.0722 * adj[2]
        lighter, darker = sorted([lum(first), lum(second)], reverse=True)
        return (lighter + 0.05) / (darker + 0.05)


class NewAnalysisLayoutTests(Batch3Page):
    def test_two_column_markup(self):
        page = self.page()
        for marker in ('class="new-grid"', 'class="new-left"',
                       'class="new-right"', 'id="dropzone"',
                       'PNG, JPG or WebP · up to 10 MB',
                       'for="task-input"', 'id="task-input"',
                       'id="mic-btn"', 'id="investigate-new"',
                       'One click creates the case and starts the analysis.',
                       'id="voice-status"'):
            self.assertIn(marker, page)
        left = page.index('class="new-left"')
        right = page.index('class="new-right"')
        self.assertLess(left, right)
        self.assertLess(page.index('id="dropzone"'), right)
        self.assertGreater(page.index('id="task-input"'), right)
        self.assertGreater(page.index('id="investigate-new"'),
                           page.index('id="task-input"'))

    def test_layout_css(self):
        css = self.asset('style.css')
        for marker in ('.new-grid', 'grid-template-columns',
                       '.new-left #dropzone', 'aspect-ratio',
                       '@media (max-width: 800px)'):
            self.assertIn(marker, css)


if __name__ == '__main__':
    unittest.main()
