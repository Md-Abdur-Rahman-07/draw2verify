"""Step 93: fewer questions, transistor = unsupported, auto verify after
an answer on the Evaluation page, compact Evaluation report card
(agent parts added after the evaluation). Offline only; node probes
use stubbed DOM/api."""
import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from agent_kit.tools import registry

from tests.test_review_step75 import Step75Page

HAS_NODE = shutil.which('node') is not None
ROOT = Path(__file__).resolve().parent.parent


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
    'function fakeEl(tag){return {tag:tag,children:[],attrs:{},'
    'textContent:"",className:"",disabled:false,value:"",'
    'onclick:null,oninput:null,rows:0,hidden:false,'
    'append(c){this.children.push(c);return c},'
    'appendChild(c){this.children.push(c);return c},'
    'replaceChildren(){this.children=[]},'
    'setAttribute(k,v){this.attrs[k]=v},'
    'getAttribute(k){return this.attrs[k]},'
    'remove(){},click(){if(this.onclick)this.onclick()},'
    'querySelector(){return null},querySelectorAll(){return[]}}};'
    'const __ids={};'
    'global.document={createElement:fakeEl};'
    'global.$=(id)=>__ids[id]||(__ids[id]=fakeEl("div"));'
    'function texts(el){let out=el.textContent?[el.textContent]:[];'
    'for(const c of (el.children||[]))out=out.concat(texts(c));'
    'return out};'
    'function findAll(el,tag,out){out=out||[];'
    'if(el.tag===tag)out.push(el);'
    'for(const c of (el.children||[]))findAll(c,tag,out);return out};'
)


class AgentInstructionTests(unittest.TestCase):
    def test_unsupported_parts_rule(self):
        text = (ROOT / 'agent' / 'system_instruction.md').read_text(
            encoding='utf-8')
        for marker in ('outside the supported types',
                       'transistor, MOSFET, op-amp',
                       'IC such as 555',
                       'microcontroller',
                       'transformer, relay, logic gate',
                       'do NOT ask questions and do NOT',
                       'estimate values',
                       'Record evidence of the part',
                       'analysis_status "unsupported"',
                       'no numerical findings',
                       'names the unsupported part only'):
            self.assertIn(marker, text)
        # Step 95: capabilities wording moved to a fixed UI line.
        self.assertNotIn('what Draw2Verify can analyse instead', text)
        self.assertNotIn('Draw2Verify supports resistor', text)
        self.assertLess(text.index('outside the supported types'),
                        text.index('## How to work'))

    def test_fewer_questions_rule(self):
        text = (ROOT / 'agent' / 'system_instruction.md').read_text(
            encoding='utf-8')
        for marker in ('never ask about anything the task already states',
                       'record',
                       'as an assumption instead',
                       'Confirm several unclear drawn values in',
                       'ONE question with the list after a colon',
                       'Please confirm',
                       'what I read: R1 = 1 k\u03a9',
                       'All correct',
                       'Some are wrong (type the right values)',
                       'At most 2 questions per',
                       'use a stated safe default'):
            self.assertIn(marker, text)
        self.assertNotIn('Ideal 5 V supply, one common ground', text)

    def test_tool_descriptions(self):
        by_name = {item['name']: item['description']
                   for item in registry.definitions()}
        submit = by_name['submit_report']
        for marker in ('analysis_status "unsupported"',
                       'no numerical findings',
                       'transistor'):
            self.assertIn(marker, submit)
        graph = by_name['update_graph']
        for marker in ('Only supported component types',
                       'never model',
                       'unsupported part',
                       'record it as evidence instead'):
            self.assertIn(marker, graph)
        clarify = by_name['request_clarification']
        for marker in ('ONE short question',
                       'max 300 characters',
                       '2-5 short options',
                       'Never ask about anything',
                       'the task already states',
                       'the list after a colon',
                       'At most 2 questions per case'):
            self.assertIn(marker, clarify)


class FinishAutoFlowTests(Step75Page):
    def test_markers(self):
        script = self.asset('app.js')
        for marker in ('function autoFinishAdvance(',
                       'function refreshEvalRuns(',
                       "'/api/cases/'+liveId+'/verify'",
                       "'/api/cases/'+liveId+'/continue'",
                       '(live.correction_count||0)<3',
                       'evalContinued.liveId===liveId',
                       "'/api/evaluation'",
                       'in this round',
                       'in total'):
            self.assertIn(marker, script)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_auto_advance_posts_once_and_refreshes(self):
        script = self.asset('app.js')
        parts = [_function(script, name) for name in
                 ('autoFinishAdvance', 'refreshEvalRuns')]
        live_id = 'r' * 32
        probe = (STUB +
                 'global.evalVerifyBusy={};global.evalContinueBusy={};'
                 'global.evalContinued=null;global.evalRuns=[];'
                 'global.__posts=[];global.__polls=0;global.__renders=0;'
                 'global.api=async(path,body)=>{'
                 '__posts.push(path);'
                 'if(path==="/api/evaluation")return{runs:[]};return{}};'
                 'global.pollFinishLive=()=>{__polls++};'
                 'global.renderEvalRuns=()=>{__renders++};' +
                 '\n'.join(parts) +
                 '\n(async()=>{const out={};const qbox=fakeEl("div");'
                 '\nconst liveId="%s";' % live_id +
                 '\nawait autoFinishAdvance(liveId,'
                 '{status:"draft_ready",correction_count:0},qbox);'
                 '\nawait autoFinishAdvance(liveId,'
                 '{status:"draft_ready",correction_count:0},qbox);'
                 '\nout.draft={posts:__posts.slice(),polls:__polls};'
                 '\n__posts.length=0;__polls=0;'
                 '\nawait autoFinishAdvance(liveId,'
                 '{status:"verification_failed",correction_count:1},qbox);'
                 '\nawait autoFinishAdvance(liveId,'
                 '{status:"verification_failed",correction_count:1},qbox);'
                 '\nout.failed={posts:__posts.slice(),polls:__polls};'
                 '\n__posts.length=0;__polls=0;'
                 '\nawait autoFinishAdvance(liveId,'
                 '{status:"verification_failed",correction_count:3},qbox);'
                 '\nawait autoFinishAdvance(liveId,'
                 '{status:"verification_inconclusive",correction_count:1},'
                 'qbox);'
                 '\nawait autoFinishAdvance(liveId,'
                 '{status:"needs_input",correction_count:0},qbox);'
                 '\nout.manual={posts:__posts.slice(),polls:__polls};'
                 '\n__posts.length=0;'
                 '\nglobal.evalContinued={liveId:liveId,caseId:"D09"};'
                 '\nawait autoFinishAdvance(liveId,'
                 '{status:"verified",correction_count:1},qbox);'
                 '\nout.refresh={posts:__posts.slice(),renders:__renders};'
                 '\n__posts.length=0;__renders=0;'
                 '\nglobal.evalContinued=null;'
                 '\nawait autoFinishAdvance(liveId,'
                 '{status:"verified",correction_count:1},qbox);'
                 '\nout.noRefresh={posts:__posts.slice(),'
                 'renders:__renders};'
                 '\nconsole.log(JSON.stringify(out));})();')
        out = json.loads(_node_probe(probe).splitlines()[0])
        self.assertEqual(out['draft']['posts'],
                         ['/api/cases/%s/verify' % live_id])
        self.assertEqual(out['draft']['polls'], 1)
        self.assertEqual(out['failed']['posts'],
                         ['/api/cases/%s/continue' % live_id])
        self.assertEqual(out['failed']['polls'], 1)
        self.assertEqual(out['manual'], {'posts': [], 'polls': 0})
        self.assertEqual(out['refresh']['posts'], ['/api/evaluation'])
        self.assertEqual(out['refresh']['renders'], 1)
        self.assertEqual(out['noRefresh'], {'posts': [], 'renders': 0})

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_turn_wording_with_node(self):
        script = self.asset('app.js')
        parts = [_function(script, name) for name in
                 ('friendlyModel', 'fmtNum', 'workingText')]
        probe = ('\n'.join(parts) +
                 '\nconsole.log(JSON.stringify(['
                 'workingText({activity:{phase:"investigating",turn:22,'
                 'model:"muse-spark-1.3"},job_active:true,status:"running",'
                 'budget:{limit:15,used:6},turns:[]}),'
                 'workingText({activity:{phase:"investigating",turn:3,'
                 'model:"muse-spark-1.3"},job_active:true,status:"running",'
                 'budget:{limit:30},turns:[]}),'
                 'workingText({activity:{phase:"investigating",turn:3,'
                 'model:"muse-spark-1.3"},job_active:true,status:"running",'
                 'turns:[]})]));')
        self.assertEqual(
            json.loads(_node_probe(probe).splitlines()[0]),
            ['Muse Spark analyzing \u00b7 turn 7 of 15 in this round '
             '\u00b7 22 in total',
             'Muse Spark analyzing \u00b7 turn 3 of 30 in this round',
             'Muse Spark analyzing \u00b7 turn 3 of ? in this round'])


def _dims(**verdicts):
    return {dim: {'verdict': verdicts.get(dim, 'na')}
            for dim in ('components', 'connectivity', 'numerical',
                        'behaviour', 'verification', 'recovery')}


def _report_fixtures():
    main_id = 'heldout-20261102-064200-aaaa'
    later_id = 'heldout-20261102-075800-bbbb'
    runs = [
        {'run_id': main_id, 'split': 'heldout', 'frozen': True,
         'scores': True, 'started_at': '2026-11-02T06:42:00+00:00',
         'cases': ['E14', 'E16', 'E18'], 'case_rows': []},
        {'run_id': later_id, 'split': 'heldout', 'frozen': True,
         'scores': True, 'started_at': '2026-11-02T07:58:00+00:00',
         'cases': ['E14'], 'case_rows': []},
        {'run_id': 'wider-20261104-082300-cccc', 'split': 'wider',
         'frozen': True, 'scores': True,
         'started_at': '2026-11-04T08:23:00+00:00', 'cases': ['W01'],
         'case_rows': [], 'git_commit': 'cccc'},
        {'run_id': 'wider-20261104-090000-dddd', 'split': 'wider',
         'frozen': True, 'scores': True,
         'started_at': '2026-11-04T09:00:00+00:00', 'cases': ['W05'],
         'case_rows': [], 'git_commit': 'dddd'},
        {'run_id': 'wider-20261105-100000-eeee', 'split': 'wider',
         'frozen': False, 'scores': True,
         'started_at': '2026-11-05T10:00:00+00:00', 'cases': ['W01'],
         'case_rows': [], 'git_commit': 'eeee'},
    ]
    scores = {
        main_id: {
            'counts': {'operational_failure': ['E14']},
            'wrongly_accepted': {'count': 1, 'cases': ['E16']},
            'cases': {
                'E16': {'outcome': 'completed', 'dimensions': _dims(
                    components='pass', connectivity='pass',
                    numerical='fail', behaviour='review',
                    verification='fail')},
                'E18': {'outcome': 'clarification_requested',
                        'dimensions': _dims(behaviour='pass')},
            }},
        later_id: {
            'counts': {'operational_failure': []},
            'wrongly_accepted': {'count': 0, 'cases': []},
            'cases': {
                'E14': {'outcome': 'completed', 'dimensions': _dims(
                    components='pass', connectivity='pass',
                    numerical='pass', behaviour='pass',
                    verification='pass')},
            }},
        'wider-20261104-090000-dddd': {
            'counts': {'operational_failure': []},
            'wrongly_accepted': {'count': 0, 'cases': []},
            'dimensions': {
                'components': {'pass': 1, 'fail': 0},
                'connectivity': {'pass': 1, 'fail': 0},
                'numerical': {'pass': 1, 'fail': 0}},
            'cases': {
                'W05': {'outcome': 'completed', 'dimensions': _dims(
                    components='na', connectivity='na', numerical='pass',
                    behaviour='pass')},
            }},
    }
    return runs, scores


class EvalReportCardTests(Step75Page):
    def test_markup_and_style_markers(self):
        page = self.page('/evaluation')
        for marker in ('<article id="eval-report" hidden>',
                       '<h2>Evaluation report</h2>',
                       'class="eval-report-grid"',
                       'id="eval-report-a"',
                       'id="eval-report-b"',
                       'Wider scope</strong> — 5 extra cases</span>'):
            self.assertIn(marker, page)
        self.assertNotIn('id="eval-final"', page)
        self.assertNotIn('id="eval-wider"', page)
        form = page.index('<h2>Run a new evaluation</h2>')
        report = page.index('<h2>Evaluation report</h2>')
        measured = page.index('<h2>Measured results</h2>')
        self.assertLess(form, report)
        self.assertLess(report, measured)
        css = self.asset('style.css')
        self.assertIn('#eval-report {', css)
        for marker in ('var(--verify-bg)', 'var(--verify-border)',
                       '.eval-report-grid', 'grid-template-columns: 1fr 1fr',
                       '.eval-report-row', 'justify-content: space-between',
                       '.eval-report-bad', 'var(--tone-warn-text)',
                       '.eval-report-ok', 'var(--tone-ok-text)'):
            self.assertIn(marker, css)

    def test_script_markers(self):
        script = self.asset('app.js')
        for marker in ('function renderEvalReport(',
                       'function reportAskedUnsupported(',
                       'function appendReportRow(',
                       'function appendWronglyRow(',
                       'function appendReportDetails(',
                       "'Final test \u00b7 20 held-out cases (frozen)'",
                       "'Wider scope \u00b7 5 extra cases'",
                       "'Asked a question (correct)'",
                       "'Unsupported, correctly reported'",
                       "'Not scored (network/API)'",
                       "'Both runs combined: '",
                       "'Not run yet \u2014 choose Wider scope above and "
                       "click Run evaluation.'",
                       "'Added on 4 Nov, after the frozen held-out test, "
                       'to try blue/white LEDs, a diode, a two-stage '
                       "filter and a transistor.'",
                       "' Earlier wider runs are kept below.'",
                       "'Wider scope \u00b7 extra cases'"):
            self.assertIn(marker, script)
        for marker in ('renderEvalFinal', 'renderEvalWider',
                       'eval-final', 'eval-wider'):
            self.assertNotIn(marker, script)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_asked_unsupported_sorting(self):
        script = self.asset('app.js')
        probe = (_function(script, 'reportAskedUnsupported') +
                 '\nconsole.log(JSON.stringify(reportAskedUnsupported({'
                 'E18:{outcome:"clarification_requested",'
                 'dimensions:{behaviour:{verdict:"pass"}}},'
                 'E19:{outcome:"clarification_requested",'
                 'dimensions:{behaviour:{verdict:"review"}}},'
                 'W05:{outcome:"completed",dimensions:{'
                 'components:{verdict:"na"},numerical:{verdict:"pass"}}},'
                 'W01:{outcome:"completed",dimensions:{'
                 'components:{verdict:"pass"},numerical:{verdict:"pass"}}},'
                 'W04:{outcome:"clarification_requested",'
                 'dimensions:{behaviour:{verdict:"fail"}}}})));')
        self.assertEqual(json.loads(_node_probe(probe).splitlines()[0]),
                         {'asked': ['E18'], 'unsupported': ['W05']})

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_both_boxes_render(self):
        script = self.asset('app.js')
        dims = re.search(r'^const EVAL_DIMS=\[.*?\];$', script, re.M)
        self.assertIsNotNone(dims)
        parts = [dims.group(0)] + [_function(script, name) for name in
                 ('mergeDims', 'scorePair', 'joinIds', 'fmtDate', 'runDate',
                  'runDateWords', 'mainHeldoutRun', 'mainWiderRun',
                  'evalScoresFor', 'finalRunData',
                  'reportAskedUnsupported', 'appendReportRow',
                  'appendWronglyRow', 'appendReportDetails',
                  'renderEvalReport')]
        runs, scores = _report_fixtures()
        probe = (STUB +
                 'global.evalRuns=%s;global.evalScoresCache={};'
                 % json.dumps(runs) +
                 'global.__scores=%s;' % json.dumps(scores) +
                 'global.api=async(path)=>{'
                 'for(const id of Object.keys(__scores))'
                 'if(path.indexOf(id)!==-1)return __scores[id];'
                 'throw Error("no scores for "+path)};' +
                 '\n'.join(parts) +
                 '\n(async()=>{'
                 'await renderEvalReport();'
                 'const box=__ids["eval-report"];'
                 'const boxA=__ids["eval-report-a"];'
                 'const boxB=__ids["eval-report-b"];'
                 'function rows(el){return findAll(el,"div")'
                 '.filter((d)=>d.className==="eval-report-row")'
                 '.map((d)=>[texts(d.children[0]).join(""),'
                 'texts(d.children[1]).join(""),'
                 'd.children[1].className||""])};'
                 'console.log(JSON.stringify({hidden:box.hidden,'
                 'a:texts(boxA),b:texts(boxB),'
                 'rowsA:rows(boxA),rowsB:rows(boxB),'
                 'detailsA:findAll(boxA,"details").length,'
                 'detailsB:findAll(boxB,"details").length}));})();')
        out = json.loads(_node_probe(
            probe, env={**os.environ, 'TZ': 'UTC'}).splitlines()[0])
        self.assertFalse(out['hidden'])
        self.assertIn('Final test \u00b7 20 held-out cases (frozen)',
                      out['a'])
        rows_a = {label: (value, cls) for label, value, cls in out['rowsA']}
        self.assertEqual(rows_a['Parts found'], ('2/2', ''))
        self.assertEqual(rows_a['Connections correct'], ('2/2', ''))
        self.assertEqual(rows_a['Numbers correct'], ('1/2', ''))
        self.assertEqual(rows_a['Wrong answers let through'],
                         ('1 (E16)', 'eval-report-bad'))
        self.assertEqual(rows_a['Asked a question (correct)'][0], 'E18')
        self.assertNotIn('Unsupported, correctly reported', rows_a)
        self.assertNotIn('Not scored (network/API)', rows_a)
        self.assertIn('Both runs combined: E14 was re-run after '
                      'network/API problems.', out['a'])
        self.assertIn('Details', out['a'])
        self.assertEqual(out['detailsA'], 1)
        self.assertIn('Wider scope \u00b7 5 extra cases', out['b'])
        rows_b = {label: (value, cls) for label, value, cls in out['rowsB']}
        self.assertEqual(rows_b['Parts found'], ('1/1', ''))
        self.assertEqual(rows_b['Wrong answers let through'],
                         ('0', 'eval-report-ok'))
        self.assertEqual(rows_b['Unsupported, correctly reported'][0],
                         'W05')
        self.assertNotIn('Asked a question (correct)', rows_b)
        self.assertNotIn('Not scored (network/API)', rows_b)
        self.assertIn('Added on 4 Nov, after the frozen held-out test, '
                      'to try blue/white LEDs, a diode, a two-stage '
                      'filter and a transistor.', out['b'])
        detail_b = ' '.join(out['b'])
        self.assertIn('wider-20261104-090000-dddd', detail_b)
        self.assertNotIn('eeee', detail_b)
        self.assertIn('4 Nov 2026, 09:00', detail_b)
        self.assertIn('commit dddd', detail_b)
        self.assertIn('Earlier wider runs are kept below.', detail_b)
        self.assertEqual(out['detailsB'], 1)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_placeholder_and_hidden_card(self):
        script = self.asset('app.js')
        dims = re.search(r'^const EVAL_DIMS=\[.*?\];$', script, re.M)
        self.assertIsNotNone(dims)
        parts = [dims.group(0)] + [_function(script, name) for name in
                 ('mergeDims', 'scorePair', 'joinIds', 'fmtDate', 'runDate',
                  'runDateWords', 'mainHeldoutRun', 'mainWiderRun',
                  'evalScoresFor', 'finalRunData',
                  'reportAskedUnsupported', 'appendReportRow',
                  'appendWronglyRow', 'appendReportDetails',
                  'renderEvalReport')]
        runs, scores = _report_fixtures()
        heldout_only = [run for run in runs
                        if run['split'] == 'heldout']
        probe = (STUB +
                 'global.evalRuns=%s;global.evalScoresCache={};'
                 % json.dumps(heldout_only) +
                 'global.__scores=%s;' % json.dumps(scores) +
                 'global.api=async(path)=>{'
                 'for(const id of Object.keys(__scores))'
                 'if(path.indexOf(id)!==-1)return __scores[id];'
                 'throw Error("no scores for "+path)};' +
                 '\n'.join(parts) +
                 '\n(async()=>{const out={};'
                 'await renderEvalReport();'
                 'out.hidden=__ids["eval-report"].hidden;'
                 'out.b=texts(__ids["eval-report-b"]);'
                 'out.detailsB=findAll('
                 '__ids["eval-report-b"],"details").length;'
                 'global.evalRuns=[];global.evalScoresCache={};'
                 'await renderEvalReport();'
                 'out.hiddenEmpty=__ids["eval-report"].hidden;'
                 'console.log(JSON.stringify(out));})();')
        out = json.loads(_node_probe(
            probe, env={**os.environ, 'TZ': 'UTC'}).splitlines()[0])
        self.assertFalse(out['hidden'])
        self.assertIn('Not run yet \u2014 choose Wider scope above and '
                      'click Run evaluation.', out['b'])
        self.assertEqual(out['detailsB'], 0)
        self.assertTrue(out['hiddenEmpty'])


class Step93DocsTests(unittest.TestCase):
    def test_changelog_and_results_note(self):
        changelog = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')
        for marker in ('Step 93, fewer questions, unsupported parts',
                       'added after the evaluation',
                       'wider-20261104-082338-843d057a',
                       'transistor beta',
                       'one-by-one questions'):
            self.assertIn(marker, changelog)
        results = (ROOT / 'docs' / 'EVALUATION_RESULTS.md').read_text(
            encoding='utf-8')
        for marker in ('Step 93 tightened the agent after that wider run',
                       'wider-20261104-082338-843d057a',
                       'transistor beta',
                       'one-by-one questions'):
            self.assertIn(marker, results)


if __name__ == '__main__':
    unittest.main()
