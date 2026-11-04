"""Step 84: evaluation feedback loop, plain verification wording,
correction-loop README highlight. Offline only; node probes use
stubbed DOM/api."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from tests.test_review_step75 import Step75Page

HAS_NODE = shutil.which('node') is not None
ROOT = Path(__file__).resolve().parent.parent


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
    'textContent:"",className:"",disabled:false,value:"",'
    'onclick:null,oninput:null,rows:0,'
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

EXPLAINS = {
    'structure': 'checks that every cited ID, version and file '
                 'exists and is unchanged',
    'simulation': 'checks the report numbers against the saved '
                  'simulation results, cross-checked by the solver',
    'checklist': 'checks that every checklist question is answered '
                 'with proof',
    'image': "Muse Wonder checks that the blind reading matches "
             "the agent's circuit",
    'claims': 'Muse Wonder checks that every finding is supported '
              'by its evidence',
}

PLAIN_ISSUES = (
    ('Judge disagrees with the original goal status.',
     "The report's goal status does not fit the task (for example "
     "'goal not met' when the task has no target)."),
    ('Finding F2 is unsupported: no sim cited.',
     'A finding is not backed by the cited evidence or simulation.'),
    ('Task not addressed: LED current estimate.',
     'Part of your question was not answered.'),
    ('Overclaim: safe for all loads.',
     'The report claims more than the evidence shows.'),
)

PLAIN_NOTES = (
    ('Task coverage is judged by verify_claims.',
     'Whether the whole question was answered is checked in '
     'Claims (5).'),
    ('Blind reading reused from verification/blind_reading.json.',
     'Blind reading reused from the first verification (the photo '
     'did not change).'),
)


class Step84MarkersTests(Step75Page):
    def test_markers(self):
        script = self.asset('app.js')
        for marker in ('submitFinishContinue', 'evalContinueBusy',
                       "'/api/cases/'+liveId+'/continue'",
                       'Continue with feedback',
                       'The evaluation score stays as recorded during '
                       'the run.',
                       'issuePlainText', 'plainNoteText'):
            self.assertIn(marker, script)
        for text in list(EXPLAINS.values()):
            self.assertIn(text, script)
        for _, plain in PLAIN_ISSUES:
            self.assertIn(plain, script)
        for _, plain in PLAIN_NOTES:
            self.assertIn(plain, script)
        for old in ('Muse Wonder judged every finding supported',
                    "Muse Wonder's blind reading matches",
                    'solver agrees'):
            self.assertNotIn(old, script)
        for banned in ('innerHTML', 'alert(', 'confirm(', 'prompt('):
            self.assertNotIn(banned, script)

    def test_readme_section(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        title = '## The verifier catches, the agent corrects'
        self.assertIn(title, readme)
        self.assertGreater(readme.index(title),
                           readme.index('![Evaluation]'))
        self.assertLess(readme.index(title),
                        readme.index('## How it works'))
        for marker in ('never shown as verified until all 5 checks '
                       'pass',
                       'specific feedback',
                       '3 correction rounds',
                       'never turns a failure into a pass',
                       'dev case D09',
                       'OUT = 2.5 V',
                       "'goal not met'",
                       'Claims check failed',
                       'Report r2: all 5 checks passed',
                       "'Fixed after feedback' 8/8",
                       'shown on the Evaluation page',
                       '![Correction history](docs/images/correction.png)'):
            self.assertIn(marker, readme)
        self.assertTrue((ROOT / 'docs/images/correction.png').is_file())

    def test_demo_script_beat(self):
        demo = (ROOT / 'docs/DEMO_SCRIPT.md').read_text(encoding='utf-8')
        for marker in ('Optional 15-second beat',
                       'Correction history',
                       'Continue with feedback',
                       'failed',
                       'passed'):
            self.assertIn(marker, demo)


class PlainWordingTests(Step75Page):
    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_explain_lines_with_node(self):
        script = self.asset('app.js')
        probe = (_function(script, 'checkExplain') +
                 '\nconsole.log(JSON.stringify(['
                 "checkExplain('structure'),"
                 "checkExplain('simulation'),"
                 "checkExplain('checklist'),"
                 "checkExplain('image'),"
                 "checkExplain('claims'),"
                 "checkExplain('other')]));")
        self.assertEqual(
            json.loads(_node_probe(probe).splitlines()[0]),
            [EXPLAINS['structure'], EXPLAINS['simulation'],
             EXPLAINS['checklist'], EXPLAINS['image'],
             EXPLAINS['claims'], ''])

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_plain_notes_with_node(self):
        script = self.asset('app.js')
        probe = (_function(script, 'plainNoteText') +
                 '\nconsole.log(JSON.stringify(['
                 'plainNoteText(%s),' % json.dumps(PLAIN_NOTES[0][0]) +
                 'plainNoteText(%s),' % json.dumps(PLAIN_NOTES[1][0]) +
                 'plainNoteText("A custom note")]));')
        self.assertEqual(json.loads(_node_probe(probe).splitlines()[0]),
                         [PLAIN_NOTES[0][1], PLAIN_NOTES[1][1],
                          'A custom note'])

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_plain_issues_with_node(self):
        script = self.asset('app.js')
        calls = ['issuePlainText({message:%s})' % json.dumps(raw)
                 for raw, _ in PLAIN_ISSUES]
        calls.append('issuePlainText({message:"Something else broke"})')
        calls.append('issuePlainText({})')
        calls.append('issuePlainText(null)')
        probe = (_function(script, 'issuePlainText') +
                 '\nconsole.log(JSON.stringify([%s]));'
                 % ','.join(calls))
        self.assertEqual(
            json.loads(_node_probe(probe).splitlines()[0]),
            [plain for _, plain in PLAIN_ISSUES] + ['', '', ''])


class RenderChecksPlainTests(Step75Page):
    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_plain_above_muted_technical(self):
        script = self.asset('app.js')
        parts = [_function(script, name) for name in
                 ('checkTitle', 'checkStatusTone', 'checkCategory',
                  'checkExplain', 'checkRunner', 'checkReasonLine',
                  'issueText', 'issuePlainText', 'plainNoteText',
                  'renderChecks')]
        issues = [
            {'message': 'Judge disagrees with the original goal '
                        'status.',
             'location': 'original',
             'requested_action': 'Re-examine the goal.'},
            {'message': 'Finding F2 is unsupported: no sim cited.',
             'location': 'F2', 'requested_action': 'Add proof.',
             'repeated': True},
            {'message': 'Task not addressed: LED current estimate.',
             'location': 'task', 'requested_action': 'Cover it.'},
            {'message': 'Overclaim: safe for all loads.',
             'location': 'report', 'requested_action': 'Narrow it.'},
            {'message': 'Some other technical problem.',
             'location': 'x'},
        ]
        probe = (STUB + '\n'.join(parts) +
                 '\nconst v={checks:['
                 '{check_id:"structure",status:"pass",notes:[],issues:[]},'
                 '{check_id:"simulation",status:"pass",notes:[],issues:[]},'
                 '{check_id:"checklist",status:"pass",'
                 'notes:["Task coverage is judged by verify_claims."],'
                 'issues:[]},'
                 '{check_id:"image",status:"pass",'
                 'notes:["Blind reading reused from '
                 'verification/blind_reading.json."],issues:[]},'
                 '{check_id:"claims",status:"fail",notes:[],'
                 'issues:%s}]};' % json.dumps(issues) +
                 '\nrenderChecks(v,"verification_failed");'
                 '\nconst cards=findAll($("checks"),"div")'
                 '.filter((d)=>d.className==="check-box");'
                 '\nconst flat=(el)=>findAll(el,"p")'
                 '.map((p)=>p.className+"|"+p.textContent);'
                 '\nconsole.log(JSON.stringify({'
                 'explains:cards.map((c)=>flat(c)[0]),'
                 'checklist:flat(cards[2]),'
                 'image:flat(cards[3]),'
                 'claims:flat(cards[4])}));')
        out = json.loads(_node_probe(probe).splitlines()[0])
        self.assertEqual(
            out['explains'],
            ['muted|%s' % EXPLAINS[cid] for cid in
             ('structure', 'simulation', 'checklist', 'image', 'claims')])
        self.assertIn('|' + PLAIN_NOTES[0][1], out['checklist'])
        self.assertFalse(any('verify_claims' in line
                             for line in out['checklist']))
        self.assertIn('|' + PLAIN_NOTES[1][1], out['image'])
        self.assertFalse(any('blind_reading.json' in line
                             for line in out['image']))
        claims = out['claims']
        self.assertEqual(claims[0], 'muted|%s' % EXPLAINS['claims'])
        pos = 1
        for (raw, plain), tech in zip(
                PLAIN_ISSUES,
                ('Judge disagrees with the original goal status. '
                 '[original] → Re-examine the goal.',
                 'Finding F2 is unsupported: no sim cited. [F2] → '
                 'Add proof. [REPEATED from previous round]',
                 'Task not addressed: LED current estimate. [task] → '
                 'Cover it.',
                 'Overclaim: safe for all loads. [report] → '
                 'Narrow it.')):
            self.assertEqual(claims[pos], '|' + plain)
            self.assertEqual(claims[pos + 1], 'muted|' + tech)
            pos += 2
        self.assertEqual(claims[pos],
                         '|Some other technical problem. [x]')


class FinishContinueFlowTests(Step75Page):
    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_failed_shows_continue_round_and_note(self):
        script = self.asset('app.js')
        parts = [_function(script, name) for name in
                 ('friendlyModel', 'fmtNum', 'setLabelWithDot',
                  'workingText', 'statusTone', 'statusChip',
                  'stoppedVerification', 'evalLiveBusy',
                  'finishBusyButton', 'renderFinishLive',
                  'renderFinishQuestion', 'finishOpenLink',
                  'updateFinishTitle', 'evalTopTitle')]
        probe = (STUB +
                 'global.evalAnswerBusy={};global.evalVerifyBusy={};'
                 'global.evalContinueBusy={};'
                 'global.evalFinishedRun=null;global.evalContinued=null;'
                 'global.guard=async(fn)=>{await fn()};' +
                 '\n'.join(parts) +
                 '\nfunction snap(qbox){return {'
                 'btns:findAll(qbox,"button")'
                 '.map((b)=>texts(b).join("")+"|"+b.disabled),'
                 'words:texts(qbox),'
                 'links:findAll(qbox,"a").map((a)=>a.textContent)}};'
                 '\nconst out={};'
                 '\nconst failed=fakeEl("div");'
                 'renderFinishLive("%s",' % ('j' * 32) +
                 '{job_active:false,status:"verification_failed",'
                 'correction_count:1},failed);'
                 'out.failed=snap(failed);'
                 '\nconst unsure=fakeEl("div");'
                 'renderFinishLive("%s",' % ('k' * 32) +
                 '{job_active:false,status:"verification_inconclusive",'
                 'correction_count:2,verification:{checks:[]}},unsure);'
                 'out.unsure=snap(unsure);'
                 '\nconst ready=fakeEl("div");'
                 'renderFinishLive("%s",' % ('m' * 32) +
                 '{job_active:false,status:"draft_ready",'
                 'correction_count:1},ready);'
                 'out.ready=snap(ready);'
                 '\nconsole.log(JSON.stringify(out));')
        out = json.loads(_node_probe(probe).splitlines()[0])
        self.assertIn('Continue with feedback|false',
                      out['failed']['btns'])
        self.assertNotIn('Verify result|false', out['failed']['btns'])
        self.assertIn('✕ Verification failed', out['failed']['words'])
        self.assertIn('Correction round 1 of 3', out['failed']['words'])
        self.assertIn('The evaluation score stays as recorded during '
                      'the run.', out['failed']['words'])
        self.assertIn('Open full case →', out['failed']['links'])
        self.assertIn('Continue with feedback|false',
                      out['unsure']['btns'])
        self.assertIn('Correction round 2 of 3', out['unsure']['words'])
        self.assertIn('Verify result|false', out['ready']['btns'])
        self.assertNotIn('Continue with feedback|false',
                         out['ready']['btns'])

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_continue_button_posts_once(self):
        script = self.asset('app.js')
        parts = [_function(script, name) for name in
                 ('friendlyModel', 'fmtNum', 'setLabelWithDot',
                  'workingText', 'statusTone', 'statusChip',
                  'stoppedVerification', 'evalLiveBusy',
                  'finishBusyButton', 'renderFinishLive',
                  'renderFinishQuestion', 'finishOpenLink',
                  'submitFinishContinue', 'updateFinishTitle',
                  'evalTopTitle')]
        live_id = 'n' * 32
        probe = (STUB +
                 'global.evalAnswerBusy={};global.evalVerifyBusy={};'
                 'global.evalContinueBusy={};'
                 'global.evalFinishedRun=null;global.evalContinued=null;'
                 'global.guard=async(fn)=>{await fn()};'
                 'global.__posts=[];'
                 'global.api=async(path,body)=>{'
                 '__posts.push([path,body||null]);return{}};'
                 'global.pollFinishLive=()=>{};' +
                 '\n'.join(parts) +
                 '\nconst liveId="%s";' % live_id +
                 '\n(async()=>{const qbox=fakeEl("div");'
                 '\nrenderFinishLive(liveId,{job_active:false,'
                 'status:"verification_failed",correction_count:1},'
                 'qbox);'
                 '\nconst btn=findAll(qbox,"button")'
                 '.filter((b)=>texts(b).join("")==='
                 '"Continue with feedback")[0];'
                 '\nbtn.click();'
                 '\nawait new Promise((r)=>setTimeout(r,20));'
                 '\nconst again=await submitFinishContinue('
                 'liveId,qbox,btn);'
                 '\nconsole.log(JSON.stringify({posts:__posts,'
                 'again:again,disabled:btn.disabled}));})();')
        out = json.loads(_node_probe(probe).splitlines()[0])
        self.assertEqual(out['posts'],
                         [['/api/cases/%s/continue' % live_id, {}]])
        self.assertFalse(out['again'])
        self.assertTrue(out['disabled'])

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_busy_continue_button_disabled(self):
        script = self.asset('app.js')
        parts = [_function(script, name) for name in
                 ('friendlyModel', 'fmtNum', 'setLabelWithDot',
                  'workingText', 'statusTone', 'statusChip',
                  'stoppedVerification', 'evalLiveBusy',
                  'finishBusyButton', 'renderFinishLive',
                  'renderFinishQuestion', 'finishOpenLink',
                  'updateFinishTitle', 'evalTopTitle')]
        probe = (STUB +
                 'global.evalAnswerBusy={};global.evalVerifyBusy={};'
                 'global.evalContinueBusy={};'
                 'global.evalFinishedRun=null;global.evalContinued=null;'
                 'global.guard=async(fn)=>{await fn()};' +
                 '\n'.join(parts) +
                 '\nconst liveId="%s";' % ('p' * 32) +
                 '\nconst qbox=fakeEl("div");'
                 'renderFinishLive(liveId,{job_active:true,'
                 'status:"running",correction_count:1,'
                 'activity:{phase:"investigating",turn:2,'
                 'model:"muse-spark-1.3"},budget:{limit:30},turns:[]},'
                 'qbox);'
                 '\nconst btn=findAll(qbox,"button")[0];'
                 '\nconsole.log(JSON.stringify({disabled:btn.disabled,'
                 'words:texts(btn),all:texts(qbox),'
                 'spinner:findAll(btn,"span")'
                 '.map((s)=>s.className)}));')
        out = json.loads(_node_probe(probe).splitlines()[0])
        self.assertTrue(out['disabled'])
        self.assertIn('Continuing…', out['words'])
        self.assertNotIn('Verifying…', out['words'])
        self.assertIn('spinner', out['spinner'])
        self.assertIn('Correction round 1 of 3', out['all'])

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_review_limit_shows_chip_and_link_only(self):
        script = self.asset('app.js')
        parts = [_function(script, name) for name in
                 ('friendlyModel', 'fmtNum', 'setLabelWithDot',
                  'workingText', 'statusTone', 'statusChip',
                  'stoppedVerification', 'evalLiveBusy',
                  'finishBusyButton', 'renderFinishLive',
                  'renderFinishQuestion', 'finishOpenLink',
                  'updateFinishTitle', 'evalTopTitle')]
        probe = (STUB +
                 'global.evalAnswerBusy={};global.evalVerifyBusy={};'
                 'global.evalContinueBusy={};'
                 'global.evalFinishedRun=null;global.evalContinued=null;'
                 'global.guard=async(fn)=>{await fn()};' +
                 '\n'.join(parts) +
                 '\nconst qbox=fakeEl("div");'
                 'renderFinishLive("%s",' % ('q' * 32) +
                 '{job_active:false,status:"needs_human_review",'
                 'correction_count:3},qbox);'
                 '\nconsole.log(JSON.stringify({'
                 'btns:findAll(qbox,"button").length,'
                 'words:texts(qbox),'
                 'links:findAll(qbox,"a").map((a)=>a.textContent)}));')
        out = json.loads(_node_probe(probe).splitlines()[0])
        self.assertEqual(out['btns'], 0)
        self.assertIn('⚠︎ Needs human review', out['words'])
        self.assertIn('Correction round 3 of 3', out['words'])
        self.assertIn('The evaluation score stays as recorded during '
                      'the run.', out['words'])
        self.assertEqual(out['links'], ['Open full case →'])


if __name__ == '__main__':
    unittest.main()
