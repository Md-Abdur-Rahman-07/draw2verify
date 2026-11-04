"""Step 81: finished-box titles, recorded vs current status,
inconclusive reasons and tone. Offline only."""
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
    match = re.search(r'^(async function|function) %s\(.*$' % name,
                      script, re.M)
    assert match is not None, name
    return match.group(0)


def _node_probe(probe):
    proc = subprocess.run(['node', '--input-type=module', '-e', probe],
                          capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


STUB = (
    'function fakeEl(tag){return {tag:tag,children:[],attrs:{},'
    'textContent:"",className:"",href:"",value:"",onclick:null,'
    'hidden:false,rows:0,width:0,alt:"",'
    'append(c){this.children.push(c);return c},'
    'appendChild(c){this.children.push(c);return c},'
    'replaceChildren(){this.children=[]},'
    'setAttribute(k,v){this.attrs[k]=v},'
    'getAttribute(k){return this.attrs[k]},'
    'remove(){},click(){if(this.onclick)this.onclick()},'
    'querySelector(){return null},querySelectorAll(){return[]}}};'
    'const __ids={};'
    'global.document={createElement:fakeEl,'
    'querySelector:(sel)=>__ids["q:"+sel]||null,'
    'querySelectorAll:(sel)=>__ids["qa:"+sel]||[]};'
    'global.$=(id)=>__ids[id]||(__ids[id]=fakeEl("div"));'
    'const __realSetTimeout=setTimeout;'
    'global.__timers=[];'
    'global.setTimeout=(fn)=>{__timers.push(fn);return __timers.length};'
    'global.clearTimeout=()=>{};'
    'function ser(el){return {tag:el.tag,text:el.textContent,'
    'kids:(el.children||[]).map(ser)}};'
    'function texts(el){let out=el.textContent?[el.textContent]:[];'
    'for(const c of (el.children||[]))out=out.concat(texts(c));'
    'return out};'
)


class LiveStatusRouteTests(Step75Page):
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

    def payload(self, runs, active='run-1'):
        with patch('evaluation.runner.list_runs',
                   return_value=runs), \
             patch('evaluation.runner.active_run', return_value=active):
            with self.client.get('/api/evaluation') as response:
                return response.json

    def test_live_status_for_rows_with_live_case(self):
        case = progress.create('Explain it')
        case['status'] = 'verified'
        progress.save(case)
        rows = [{'case_id': 'D09', 'live_case_id': case['id'],
                 'clarification_asked': False},
                {'case_id': 'D10', 'live_case_id': 'nope',
                 'clarification_asked': False}]
        body = self.payload(
            [{'run_id': 'run-1', 'cases': ['D09', 'D10'],
              'case_rows': rows}])
        out = body['runs'][0]['case_rows']
        self.assertTrue(out[0]['live_case_exists'])
        self.assertEqual(out[0]['live_status'], 'verified')
        self.assertFalse(out[1]['live_case_exists'])
        self.assertNotIn('live_status', out[1])


class Step81MarkersTests(Step75Page):
    def test_markers(self):
        script = self.asset('app.js')
        for marker in ('tone-unsure', 'evalLiveBusy', 'updateFinishTitle',
                       'evalContinued', 'Continuing ',
                       ' continued after your answer',
                       'In the run: ', 'After your answer: ',
                       'afterAnswerLine', 'checkReasonLine',
                       'Press Continue with feedback to let the agent '
                       'resolve the uncertain items.',
                       'renderChecks(v,c.status)'):
            self.assertIn(marker, script)
        self.assertGreaterEqual(len(re.findall(r'checkReasonLine\(k\)',
                                               script)), 2)
        css = self.asset('style.css')
        for marker in ('--tone-unsure-bg: #FFF1E6',
                       '--tone-unsure-text: #9A4B00',
                       '--tone-unsure-border', '.chip.tone-unsure'):
            self.assertIn(marker, css)


class UnsureToneTests(Step75Page):
    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_tones_with_node(self):
        script = self.asset('app.js')
        parts = [_function(script, name) for name in
                 ('statusTone', 'overallTone', 'checkStatusTone',
                  'reportStatus')]
        probe = ('\n'.join(parts) +
                 '\nconsole.log(JSON.stringify(['
                 'statusTone("verification_inconclusive"),'
                 'statusTone("needs_input"),'
                 'statusTone("paused"),'
                 'statusTone("draft_ready"),'
                 'overallTone("inconclusive"),'
                 'overallTone("other"),'
                 'checkStatusTone("inconclusive"),'
                 'checkStatusTone("not run"),'
                 'reportStatus({status:"verification_inconclusive"})'
                 '.tone]));')
        self.assertEqual(
            json.loads(_node_probe(probe).splitlines()[0]),
            ['tone-unsure', 'tone-warn', 'tone-warn', 'tone-warn',
             'tone-unsure', 'tone-warn', 'tone-unsure', 'tone-warn',
             'tone-unsure'])


class ReasonLineTests(Step75Page):
    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_reason_lines_with_node(self):
        script = self.asset('app.js')
        parts = [_function(script, name) for name in
                 ('checkRunner', 'checkReasonLine')]
        probe = ('\n'.join(parts) +
                 '\nconsole.log(JSON.stringify(['
                 'checkReasonLine({check_id:"claims",status:"inconclusive",'
                 'issues:[{message:"Judge left one or more items uncertain."'
                 '}]}),'
                 'checkReasonLine({check_id:"image",status:"inconclusive",'
                 'issues:[],notes:["note one","note two"]}),'
                 'checkReasonLine({check_id:"structure",'
                 'status:"inconclusive",'
                 'issues:[{message:"File is missing."}]}),'
                 'checkReasonLine({check_id:"claims",status:"inconclusive",'
                 'issues:[],notes:[]})]));')
        self.assertEqual(
            json.loads(_node_probe(probe).splitlines()[0]),
            ['CLAIMS (MUSE WONDER): Judge left one or more items '
             'uncertain.',
             'IMAGE (MUSE WONDER): note one note two',
             'STRUCTURE (DETERMINISTIC): File is missing.',
             ''])


class AfterAnswerRenderTests(Step75Page):
    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_after_line_only_when_differs(self):
        script = self.asset('app.js')
        parts = [_function(script, name) for name in
                 ('statusTone', 'overallTone', 'statusChip', 'fmtNum',
                  'fmtDur', 'evalStatusWord', 'afterAnswerLine',
                  'evalClarification', 'renderEvalCases',
                  'renderFinishRow')]
        rows = [
            {'case_id': 'D09', 'live_case_exists': True,
             'live_case_id': 'd' * 32, 'live_status': 'verified',
             'final_status': 'needs_input',
             'clarification_asked': False,
             'correction_rounds': 0, 'tokens': 100, 'duration_s': 1},
            {'case_id': 'D10', 'live_case_exists': True,
             'live_case_id': 'e' * 32, 'live_status': 'verified',
             'final_status': 'verified', 'final_verification': 'passed',
             'clarification_asked': False,
             'correction_rounds': 0, 'tokens': 0, 'duration_s': 0},
            {'case_id': 'D11', 'live_case_exists': False,
             'final_status': 'paused', 'clarification_asked': False,
             'correction_rounds': 0, 'tokens': 0, 'duration_s': 0},
        ]
        probe = (STUB + '\n'.join(parts) +
                 '\nrenderEvalCases({case_rows:%s});' % json.dumps(rows) +
                 '\nconst wrap=renderFinishRow(%s);' % json.dumps(rows[0]) +
                 '\nconsole.log(JSON.stringify('
                 '[texts($("eval-case-rows")),texts(wrap)]));')
        table_words, row_words = json.loads(_node_probe(probe)
                                            .splitlines()[0])
        self.assertEqual(table_words.count('In the run: '), 3)
        self.assertEqual(table_words.count('After your answer: '), 1)
        self.assertIn('✓ Verified', table_words)
        self.assertEqual(row_words.count('In the run: '), 1)
        self.assertEqual(row_words.count('After your answer: '), 1)


class FinishTitleTests(Step75Page):
    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_continuing_then_continued_titles(self):
        script = self.asset('app.js')
        parts = [_function(script, name) for name in
                 ('friendlyModel', 'fmtNum', 'setLabelWithDot',
                  'workingText', 'statusTone', 'statusChip',
                  'renderFinishQuestion', 'submitFinishAnswer',
                  'pollFinishLive', 'renderFinishLive', 'finishOpenLink',
                  'finishBusyButton', 'scheduleFinishPoll',
                  'clearFinishTimer', 'updateFinishTitle',
                  'evalLiveBusy', 'evalTopTitle')]
        live_id = 'f' * 32
        probe = (STUB +
                 'global.evalFinishTimers={};'
                 'global.evalFinishedRun={run_id:"run-1"};'
                 'global.evalContinued=null;'
                 'global.evalAnswerBusy={};global.evalVerifyBusy={};'
                 'global.evalContinueBusy={};global.autoFinishAdvance=async()=>{};'
                 'global.guard=async(fn)=>{await fn()};' +
                 '\n'.join(parts) +
                 '\nconst liveId="%s";' % live_id +
                 '\n__ids["q:#eval-topbox h2"]=fakeEl("h2");'
                 '\nlet pollCount=0;'
                 '\nglobal.api=async(path,body)=>{'
                 'if(path==="/api/cases/"+liveId+"/answer")return {};'
                 'pollCount++;'
                 'if(pollCount===1)return {job_active:true,'
                 'status:"running",activity:{phase:"investigating",'
                 'turn:3,model:"muse-spark-1.3"},budget:{limit:30},'
                 'turns:[]};'
                 'return {job_active:false,status:"verified"};};'
                 '\n(async()=>{const qbox=fakeEl("div");'
                 '\nconst row={live_case_id:liveId,case_id:"D09"};'
                 '\nconst asked={pending_question:{id:"q9",'
                 'question:"Which rail?",options:[]}};'
                 '\nawait submitFinishAnswer(row,asked,qbox,"an answer");'
                 '\nawait new Promise((r)=>__realSetTimeout(r,20));'
                 '\nconst busy=__ids["q:#eval-topbox h2"].textContent;'
                 '\nawait pollFinishLive(liveId,qbox);'
                 '\nconsole.log(JSON.stringify([busy,'
                 '__ids["q:#eval-topbox h2"].textContent]));})();')
        self.assertEqual(json.loads(_node_probe(probe).splitlines()[0]),
                         ['Continuing D09 after your answer',
                          'Run finished · D09 continued after your answer'])


if __name__ == '__main__':
    unittest.main()
