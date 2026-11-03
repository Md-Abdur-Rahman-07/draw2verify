"""Step 79: show the clarification question on the evaluation page and
link to answer it. Offline only; node render probe uses stubbed DOM."""
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import evaluation.runner as eval_runner
from agent_kit import progress
from tests.test_review_step75 import Step75Page

HAS_NODE = shutil.which('node') is not None


def _function(script, name):
    match = re.search(r'^function %s\(.*$' % name, script, re.M)
    assert match is not None, name
    return match.group(0)


def _node_probe(probe):
    proc = subprocess.run(['node', '--input-type=module', '-e', probe],
                          capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


class ClarificationRouteTests(Step75Page):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.results = Path(self.tmp.name) / 'results'
        self.runs = Path(self.tmp.name) / 'runs'
        self.results.mkdir()
        self.runs.mkdir()
        res = patch.object(eval_runner, 'RESULTS', self.results)
        res.start()
        self.addCleanup(res.stop)
        runs = patch.object(progress, 'RUNS', self.runs)
        runs.start()
        self.addCleanup(runs.stop)

    def write_record(self, run_id, case_id, record):
        path = self.results / run_id / 'cases'
        path.mkdir(parents=True, exist_ok=True)
        (path / ('%s.json' % case_id)).write_text(json.dumps(record))

    def payload(self, runs, active='run-1'):
        with patch('evaluation.runner.list_runs',
                   return_value=runs), \
             patch('evaluation.runner.active_run', return_value=active):
            with self.client.get('/api/evaluation') as response:
                return response.json

    def test_clarification_passed_through(self):
        self.write_record('run-1', 'D09', {
            'case_id': 'D09',
            'clarification': {'question_id': 'q1',
                              'question': 'What is the target?'}})
        row = {'case_id': 'D09', 'live_case_id': 'nope',
               'clarification_asked': True}
        body = self.payload(
            [{'run_id': 'run-1', 'cases': ['D09'], 'case_rows': [row]}])
        out = body['runs'][0]['case_rows'][0]
        self.assertEqual(out['clarification'],
                         {'question_id': 'q1',
                          'question': 'What is the target?'})
        self.assertFalse(out['live_case_exists'])
        self.assertNotIn('live_case_status', out)

    def test_clarification_missing_fails_open(self):
        rows = [{'case_id': 'D09', 'clarification_asked': True},
                {'case_id': '../x', 'clarification_asked': True},
                {'case_id': 'D10', 'clarification_asked': False}]
        body = self.payload(
            [{'run_id': 'run-1', 'cases': ['D09'],
              'case_rows': rows}])
        out = body['runs'][0]['case_rows']
        self.assertIsNone(out[0]['clarification'])
        self.assertIsNone(out[1]['clarification'])
        self.assertNotIn('clarification', out[2])

    def test_live_status_passed_through(self):
        case = progress.create('Explain it')
        case['status'] = 'needs_input'
        progress.save(case)
        self.write_record('run-1', 'D09', {
            'case_id': 'D09',
            'clarification': {'question_id': 'q1',
                              'question': 'What is the target?'}})
        row = {'case_id': 'D09', 'live_case_id': case['id'],
               'clarification_asked': True}
        body = self.payload(
            [{'run_id': 'run-1', 'cases': ['D09'], 'case_rows': [row]}])
        out = body['runs'][0]['case_rows'][0]
        self.assertTrue(out['live_case_exists'])
        self.assertEqual(out['live_case_status'], 'needs_input')


class ClarificationRenderTests(Step75Page):
    STUB = (
        'function fakeEl(tag){return {tag:tag,children:[],attrs:{},'
        'textContent:"",className:"",href:"",onclick:null,'
        'append(c){this.children.push(c);return c},'
        'appendChild(c){this.children.push(c);return c},'
        'replaceChildren(){this.children=[]},'
        'setAttribute(k,v){this.attrs[k]=v},remove(){},'
        'querySelector(){return null},querySelectorAll(){return[]}}};'
        'global.document={createElement:fakeEl,'
        'querySelectorAll:()=>[]};'
        'const tbody=fakeEl("tbody");'
        'global.$=(id)=>{if(id==="eval-case-rows")return tbody;'
        'throw Error("unexpected id "+id)};'
    )

    def render_tree(self, script, rows):
        parts = [_function(script, name) for name in
                 ('statusTone', 'overallTone', 'statusChip', 'fmtNum',
                  'fmtDur', 'evalStatusWord', 'afterAnswerLine',
                  'evalClarification', 'renderEvalCases')]
        probe = (self.STUB + '\n'.join(parts) +
                 '\nrenderEvalCases({case_rows:%s});' % json.dumps(rows) +
                 '\nfunction ser(el){return {tag:el.tag,text:el.textContent,'
                 'href:el.href,kids:(el.children||[]).map(ser)}};'
                 '\nconsole.log(JSON.stringify(ser(tbody)));'
                 '\nconsole.log(JSON.stringify(['
                 'evalStatusWord("needs_input"),'
                 'evalStatusWord("paused"),'
                 'evalStatusWord("execution_failed"),'
                 'evalStatusWord("verified"),'
                 'evalStatusWord("completed")]));')
        lines = _node_probe(probe).splitlines()
        return json.loads(lines[0]), json.loads(lines[1])

    @staticmethod
    def collect(tree):
        texts, hrefs = [], []

        def visit(node):
            if node['text']:
                texts.append(node['text'])
            if node['href']:
                hrefs.append(node['href'])
            for kid in node['kids']:
                visit(kid)

        visit(tree)
        return texts, hrefs

    def test_markers(self):
        script = self.asset('app.js')
        for marker in ('evalClarification', 'evalStatusWord',
                       'Question asked ▸', 'Question text not recorded.',
                       'Answer on the Analysis page →',
                       'The evaluation score stays as recorded during '
                       'the run.',
                       '? Asked a question', "createElement('details')",
                       "createElement('summary')", 'live_case_status',
                       "$('question-box').hidden=!q"):
            self.assertIn(marker, script)
        css = self.asset('style.css')
        self.assertIn('.eval-question summary', css)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_question_and_answer_link(self):
        live_id = 'a' * 32
        rows = [
            {'case_id': 'D09', 'live_case_exists': True,
             'live_case_id': live_id, 'live_case_status': 'needs_input',
             'final_status': 'needs_input', 'clarification_asked': True,
             'clarification': {'question_id': 'q1',
                               'question': 'What is the target voltage?'},
             'correction_rounds': 0, 'tokens': 7100, 'duration_s': 6.2},
            {'case_id': 'D10', 'live_case_exists': False,
             'clarification_asked': True,
             'clarification': {'question_id': 'q2', 'question': None},
             'final_status': 'verified', 'final_verification': 'passed',
             'correction_rounds': 1, 'tokens': 152945, 'duration_s': 125},
            {'case_id': 'D11', 'live_case_exists': False,
             'clarification_asked': False, 'final_status': 'paused',
             'correction_rounds': 0, 'tokens': 0, 'duration_s': 0},
            {'case_id': 'D12', 'live_case_exists': False,
             'clarification_asked': False,
             'final_status': 'execution_failed',
             'correction_rounds': 0, 'tokens': 0, 'duration_s': 0},
        ]
        tree, words = self.render_tree(self.asset('app.js'), rows)
        texts, hrefs = self.collect(tree)
        self.assertEqual(words, ['? Asked a question', '‖ Paused',
                                 '✕ Failed', 'verified', 'completed'])
        self.assertIn('"What is the target voltage?"', texts)
        self.assertEqual(texts.count('Question asked ▸'), 2)
        self.assertEqual(texts.count('Question text not recorded.'), 1)
        self.assertEqual(hrefs, ['/?open=%s' % live_id] * 2)
        self.assertEqual(texts.count('Answer on the Analysis page →'), 1)
        self.assertIn('Answering continues this case on the Analysis page. '
                      'The evaluation score stays as recorded during the run.',
                      texts)
        self.assertIn('? Asked a question', texts)
        self.assertIn('‖ Paused', texts)
        self.assertIn('✕ Failed', texts)


if __name__ == '__main__':
    unittest.main()
