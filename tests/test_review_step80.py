"""Step 80: finished-run top box with per-case rows and in-place
question answering. Offline only; node probes use stubbed DOM/api."""
import json
import os
import re
import shutil
import subprocess
import unittest

from tests.test_review_step75 import Step75Page

HAS_NODE = shutil.which('node') is not None


def _function(script, name):
    match = re.search(r'^(async function|function) %s\(.*$' % name,
                      script, re.M)
    assert match is not None, name
    return match.group(0)


def _node_probe(probe, env=None):
    proc = subprocess.run(['node', '--input-type=module', '-e', probe],
                          capture_output=True, text=True, timeout=30,
                          env=env)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


STUB = (
    'function fakeEl(tag){const el={tag:tag,children:[],attrs:{},'
    'textContent:"",className:"",href:"",value:"",onclick:null,'
    'hidden:false,rows:0,width:0,alt:"",'
    'append(c){this.children.push(c);return c},'
    'appendChild(c){this.children.push(c);return c},'
    'replaceChildren(){this.children=[]},'
    'setAttribute(k,v){this.attrs[k]=v},'
    'getAttribute(k){return this.attrs[k]},'
    'remove(){},click(){if(this.onclick)this.onclick()},'
    'closest(){return {scrollIntoView(){global.__scrolled=true}}},'
    'scrollIntoView(){global.__scrolled=true},'
    'querySelector(sel){return findEl(this,sel,true)},'
    'querySelectorAll(sel){return findEl(this,sel,false)}};return el};'
    'function findEl(root,sel,one){const out=[];'
    'const walk=(el)=>{for(const c of (el.children||[])){'
    'if(sel[0]==="."?(c.className||"").split(" ").includes(sel.slice(1))'
    ':c.tag===sel){if(one)return c;out.push(c)}'
    'const deep=walk(c);if(one&&deep)return deep}};'
    'const hit=walk(root);return one?hit||null:out};'
    'const __ids={};'
    'global.document={createElement:fakeEl,'
    'querySelector:(sel)=>__ids["q:"+sel]||null,'
    'querySelectorAll:(sel)=>__ids["qa:"+sel]||[]};'
    'global.$=(id)=>__ids[id]||(__ids[id]=fakeEl("div"));'
    'global.__store={};'
    'global.localStorage={getItem:(k)=>(__store[k]===undefined'
    '?null:__store[k]),setItem:(k,v)=>{__store[k]=String(v)}};'
    'const __realSetTimeout=setTimeout;'
    'global.__timers=[];'
    'global.setTimeout=(fn)=>{__timers.push(fn);return __timers.length};'
    'global.clearTimeout=()=>{};'
    'global.__apiCalls=[];'
    'function ser(el){return {tag:el.tag,text:el.textContent,'
    'href:el.href||"",cls:el.className||"",kids:(el.children||[])'
    '.map(ser)}};'
)


class FinishedMarkersTests(Step75Page):
    def test_markers(self):
        script = self.asset('app.js')
        for marker in ('Run finished', 'eval-finished', 'eval-form-fields',
                       'eval-topbox', 'Start a new evaluation',
                       'See full results ↓', 'Answer and continue',
                       'Open full case →', 'evalFinishedCandidate',
                       'showEvalFinished', 'showEvalForm',
                       'renderFinishRow', 'renderFinishQuestion',
                       'submitFinishAnswer', 'pollFinishLive',
                       'evalShortScore', 'evalFinishedHead',
                       'draw2verify-eval-dismissed', 'localStorage',
                       'evalFinishTimers', '3600000',
                       "'/answer'", "'/verify'",
                       "closest('article')", 'scrollIntoView',
                       'Type an answer first'):
            self.assertIn(marker, script)
        page = self.page('/evaluation')
        for marker in ('id="eval-topbox"', 'id="eval-form-fields"',
                       'id="eval-finished"'):
            self.assertIn(marker, page)
        css = self.asset('style.css')
        for marker in ('.finish-rows', '.finish-row', '.finish-live',
                       '.finish-question', '.finish-options'):
            self.assertIn(marker, css)


class FinishedPureTests(Step75Page):
    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_head_and_short_score(self):
        script = self.asset('app.js')
        parts = [_function(script, name) for name in
                 ('fmtDate', 'runDate', 'runDateWords', 'evalFinishedHead',
                  'evalShortScore')]
        probe = ('\n'.join(parts) +
                 '\nconsole.log(JSON.stringify(['
                 'evalFinishedHead({split:"heldout",'
                 'started_at:"2026-11-02T06:42:46+00:00",'
                 'case_rows:[{},{}],cases:["E01","E02"]}),'
                 'evalShortScore({dimensions:{components:{verdict:"pass"},'
                 'connectivity:{verdict:"pass"},numerical:{verdict:"pass"},'
                 'behaviour:{verdict:"pass"}}}),'
                 'evalShortScore({dimensions:{components:{verdict:"fail"}}}),'
                 'evalShortScore(null)]));')
        out = _node_probe(probe, env={**os.environ, 'TZ': 'UTC'})
        self.assertEqual(
            json.loads(out.splitlines()[0]),
            ['Held-out · final test · 2 Nov 2026, 06:42 · 2 of 2 cases',
             'parts pass · connections pass · numbers pass · '
             'behaviour pass',
             'parts fail · connections n/a · numbers n/a · '
             'behaviour n/a',
             'parts n/a · connections n/a · numbers n/a · '
             'behaviour n/a'])

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_candidate_picks_fresh_undismissed(self):
        script = self.asset('app.js')
        probe = (STUB + _function(script, 'evalFinishedCandidate') +
                 _function(script, 'getEvalDismissed') +
                 _function(script, 'setEvalDismissed') +
                 '\nconst hour=3600e3;const now=Date.now();'
                 '\nglobal.evalRuns=['
                 '{run_id:"old",status:"finished",'
                 'started_at:"2026-11-01T00:00:00+00:00",'
                 'finished_at:new Date(now-2*hour).toISOString()},'
                 '{run_id:"stop",status:"stopped",'
                 'started_at:"2026-11-03T00:00:00+00:00",'
                 'finished_at:new Date(now-10*60e3).toISOString()},'
                 '{run_id:"new",status:"finished",'
                 'started_at:"2026-11-03T01:00:00+00:00",'
                 'finished_at:new Date(now-10*60e3).toISOString()}];'
                 '\nconsole.log(JSON.stringify('
                 '(evalFinishedCandidate()||{}).run_id||null));'
                 '\nsetEvalDismissed("new");'
                 '\nconsole.log(JSON.stringify('
                 '(evalFinishedCandidate()||{}).run_id||null));')
        lines = _node_probe(probe).splitlines()
        self.assertEqual(json.loads(lines[0]), 'new')
        self.assertIsNone(json.loads(lines[1]))


class FinishedRenderTests(Step75Page):
    RUN = {
        'run_id': 'dev-20261103-165105-455f0c86', 'split': 'dev',
        'status': 'finished',
        'started_at': '2026-11-03T16:51:05+00:00',
        'finished_at': '2026-11-03T17:05:00+00:00',
        'cases': ['D09', 'D10'],
        'case_rows': [
            {'case_id': 'D09', 'live_case_exists': True,
             'live_case_id': 'b' * 32, 'live_case_status': 'needs_input',
             'final_status': 'needs_input',
             'clarification': {'question_id': 'q1',
                               'question': 'What is the target?'},
             'clarification_asked': True, 'correction_rounds': 0,
             'tokens': 7100, 'duration_s': 6.2},
            {'case_id': 'D10', 'live_case_exists': False,
             'clarification_asked': False, 'final_status': 'verified',
             'final_verification': 'passed', 'correction_rounds': 1,
             'tokens': 152945, 'duration_s': 125},
        ],
    }
    SCORES = {'cases': {
        'D09': {'dimensions': {
            'components': {'verdict': 'pass'},
            'connectivity': {'verdict': 'pass'},
            'numerical': {'verdict': 'fail'},
            'behaviour': {'verdict': 'review'}}}}}

    def render_probe(self, script, extra_api='', driver=''):
        parts = [_function(script, name) for name in
                 ('statusTone', 'statusChip', 'evalStatusWord',
                  'afterAnswerLine', 'fmtNum',
                  'fmtDate', 'fmtDur', 'runDate', 'runDateWords',
                  'evalFinishedHead',
                  'evalShortScore', 'selectEvalCard', 'showEvalFinished',
                  'showEvalForm', 'evalTopTitle', 'renderFinishRow',
                  'refreshFinishScores', 'updateFinishScores',
                  'evalScoresFor', 'loadFinishQuestion',
                  'renderFinishQuestion', 'finishOpenLink',
                  'clearFinishTimer', 'clearFinishTimers',
                  'getEvalDismissed', 'setEvalDismissed')]
        return (STUB +
                'global.evalFinishedId=null;global.evalFinishTimers={};'
                'global.evalFinishedRun=null;global.evalContinued=null;'
                'global.evalScoresCache={};global.selectedEvalRun=null;'
                'global.guard=async(fn)=>{await fn()};' +
                '\n'.join(parts) + '\n' + extra_api + '\n' + driver)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_rows_scores_and_dismiss(self):
        script = self.asset('app.js')
        live = {'status': 'needs_input',
                'pending_question': {'id': 'q1',
                                     'question': 'What is the target?',
                                     'options': ['3V3', '5V']}}
        probe = self.render_probe(
            script,
            extra_api=('global.api=async(path)=>{__apiCalls.push(path);'
                       'if(path.indexOf("/scores")!==-1)'
                       'return %s;return %s};'
                       % (json.dumps(self.SCORES), json.dumps(live))),
            driver=('__ids["q:#eval-topbox h2"]=fakeEl("h2");'
                    'const card=fakeEl("button");'
                    'card.attrs["data-run"]="%s";'
                    'let clicked=false;card.click=()=>{clicked=true};'
                    '__ids["qa:#eval-runs .run-card"]=[card];'
                    'const run=%s;'
                    '(async()=>{showEvalFinished(run);'
                    'await new Promise((r)=>__realSetTimeout(r,20));'
                    'const box=$("eval-finished");'
                    'console.log(JSON.stringify({tree:ser(box),'
                    'clicked:clicked,'
                    'formHidden:$("eval-form-fields").hidden,'
                    'title:__ids["q:#eval-topbox h2"].textContent}));'
                    'const fresh=box.querySelectorAll("button")'
                    '.filter((b)=>b.textContent==="Start a new evaluation")'
                    '[0];fresh.click();'
                    'console.log(JSON.stringify({formHidden:'
                    '$("eval-form-fields").hidden,'
                    'boxHidden:box.hidden,'
                    'title:__ids["q:#eval-topbox h2"].textContent,'
                    'dismissed:localStorage.getItem('
                    '"draw2verify-eval-dismissed")}));})();'
                    % (self.RUN['run_id'], json.dumps(self.RUN))))
        lines = _node_probe(probe, env={**os.environ, 'TZ': 'UTC'}).splitlines()
        first, second = json.loads(lines[0]), json.loads(lines[1])

        def texts(node):
            found = [node['text']] if node['text'] else []
            for kid in node['kids']:
                found.extend(texts(kid))
            return found

        words = texts(first['tree'])
        self.assertTrue(first['clicked'])
        self.assertTrue(first['formHidden'])
        self.assertEqual(first['title'], 'Run finished')
        self.assertIn('Development · practice · 3 Nov 2026, 16:51 · '
                      '2 of 2 cases', words)
        self.assertIn('? Asked a question', words)
        self.assertIn('parts pass · connections pass · numbers fail · '
                      'behaviour review', words)
        self.assertIn('not scored', words)
        self.assertIn('7,100 tokens · 0:06', words)
        self.assertIn('What is the target?', words)
        self.assertEqual(words.count('3V3'), 1)
        self.assertIn('Answer and continue', words)
        self.assertIn('Answering continues this case. The evaluation '
                      'score stays as recorded during the run.', words)
        self.assertIn('Open full case →', words)
        self.assertIn('Start a new evaluation', words)
        self.assertIn('See full results ↓', words)
        self.assertFalse(second['formHidden'])
        self.assertTrue(second['boxHidden'])
        self.assertEqual(second['title'], 'Run a new evaluation')
        self.assertEqual(second['dismissed'], self.RUN['run_id'])

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_no_card_without_pending_question(self):
        script = self.asset('app.js')
        probe = self.render_probe(
            script,
            extra_api=('global.api=async(path)=>{__apiCalls.push(path);'
                       'return {status:"needs_input",'
                       'pending_question:null};};'),
            driver=('__ids["q:#eval-topbox h2"]=fakeEl("h2");'
                    'const card=fakeEl("button");'
                    'card.attrs["data-run"]="%s";'
                    'card.click=()=>{};'
                    '__ids["qa:#eval-runs .run-card"]=[card];'
                    'const run=%s;'
                    '(async()=>{showEvalFinished(run);'
                    'await new Promise((r)=>__realSetTimeout(r,20));'
                    'console.log(JSON.stringify('
                    'ser($("eval-finished"))));})();'
                    % (self.RUN['run_id'], json.dumps(self.RUN))))
        tree = json.loads(_node_probe(probe).splitlines()[0])

        def texts(node):
            found = [node['text']] if node['text'] else []
            for kid in node['kids']:
                found.extend(texts(kid))
            return found

        words = texts(tree)
        self.assertNotIn('Answer and continue', words)
        self.assertNotIn('Open full case →', words)


class FinishAnswerFlowTests(Step75Page):
    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_answer_posts_then_verify_flow(self):
        script = self.asset('app.js')
        parts = [_function(script, name) for name in
                 ('friendlyModel', 'fmtNum', 'setLabelWithDot',
                  'workingText', 'statusTone', 'statusChip',
                  'renderFinishQuestion', 'submitFinishAnswer',
                  'submitFinishVerify', 'finishBusyButton',
                  'pollFinishLive', 'scheduleFinishPoll',
                  'renderFinishLive', 'finishOpenLink',
                  'clearFinishTimer', 'updateFinishTitle',
                  'evalLiveBusy', 'evalTopTitle')]
        live_id = 'c' * 32
        probe = (STUB +
                 'global.evalFinishTimers={};'
                 'global.evalContinued=null;global.evalFinishedRun=null;'
                 'global.evalAnswerBusy={};global.evalVerifyBusy={};'
                 'global.evalContinueBusy={};global.autoFinishAdvance=async()=>{};'
                 'global.guard=async(fn)=>{await fn()};' +
                 '\n'.join(parts) +
                 '\nconst liveId="%s";' % live_id +
                 '\nlet pollCount=0;'
                 '\nglobal.api=async(path,body)=>{'
                 '__apiCalls.push([path,body||null]);'
                 'if(path==="/api/cases/"+liveId+"/answer")return {};'
                 'if(path==="/api/cases/"+liveId+"/verify")return {};'
                 'pollCount++;'
                 'if(pollCount===1)return {job_active:true,status:"running",'
                 'activity:{phase:"investigating",turn:3,'
                 'model:"muse-spark-1.3"},budget:{limit:30},turns:[]};'
                 'if(pollCount===2)return {job_active:false,'
                 'status:"draft_ready"};'
                 'return {job_active:false,status:"verified"};};' +
                 '\n(async()=>{const qbox=fakeEl("div");'
                 '\nconst row={live_case_id:liveId};'
                 '\nconst asked={pending_question:{id:"q9",'
                 'question:"Which rail?",options:["A","B"]}};'
                 '\nrenderFinishQuestion(row,asked,qbox);'
                 '\nconst area=qbox.querySelector("textarea");'
                 '\nconst opt=qbox.querySelectorAll("button")'
                 '[0];opt.click();'
                 '\nconst picked=area.value;'
                 '\narea.value="picked A";'
                 '\nawait submitFinishAnswer(row,asked,qbox,area.value);'
                 '\nawait new Promise((r)=>__realSetTimeout(r,20));'
                 '\nconst mid=ser(qbox);'
                 '\nawait pollFinishLive(liveId,qbox);'
                 '\nconst ready=ser(qbox);'
                 '\nconst verify=ready.kids.filter((k)=>k.text'
                 '==="Verify result");'
                 '\nconsole.log(JSON.stringify({picked:picked,'
                 'calls:__apiCalls,mid:mid,ready:ready,'
                 'verifyButtons:verify.length}));})();')
        out = json.loads(_node_probe(probe).splitlines()[0])
        self.assertEqual(out['picked'], 'A')
        answer_posts = [call for call in out['calls']
                        if call[0] == '/api/cases/%s/answer' % live_id]
        self.assertEqual(len(answer_posts), 1)
        self.assertEqual(answer_posts[0][1],
                         {'question_id': 'q9', 'answer': 'picked A'})

        def texts(node):
            found = [node['text']] if node['text'] else []
            for kid in node['kids']:
                found.extend(texts(kid))
            return found

        mid_words = texts(out['mid'])
        self.assertTrue(any('Muse Spark analyzing' in text
                            for text in mid_words))
        self.assertEqual(out['verifyButtons'], 1)


if __name__ == '__main__':
    unittest.main()
