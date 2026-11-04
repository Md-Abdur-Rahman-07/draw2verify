"""Step 83: simple questions with options, answer gating, busy buttons.
Offline only; node probes use stubbed DOM/api."""
import json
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


class AskMarkersTests(Step75Page):
    def test_markers(self):
        script = self.asset('app.js')
        for marker in ('ask-question', 'answer-opt', ' selected',
                       '…or type your own answer', 'paintAnswerSend',
                       'answerBusy', 'verifyBusy', 'answerChoice',
                       'submitFinishVerify', 'finishBusyButton',
                       'evalAnswerBusy', 'evalVerifyBusy',
                       'data-picked', "'Continuing…'"):
            self.assertIn(marker, script)
        css = self.asset('style.css')
        for marker in ('.ask-question', '.answer-opt.selected'):
            self.assertIn(marker, css)


class PaintAnswerSendTests(Step75Page):
    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_gating_with_node(self):
        script = self.asset('app.js')
        probe = (STUB + _function(script, 'paintAnswerSend') +
                 '\nglobal.answerBusy=false;'
                 '\nglobal.answerChoice={qid:null,value:null};'
                 '\nfunction snap(){const b=$("answer-send");'
                 'return [b.disabled,texts(b).join("|")]};'
                 '\nconst out={};'
                 '\nglobal.current=null;paintAnswerSend();'
                 'out.none=snap();'
                 '\nglobal.current={job_active:false,status:"needs_input",'
                 'pending_question:{id:"q1",question:"Q?",'
                 'options:["A","B"]}};'
                 '\npaintAnswerSend();out.idle=snap();'
                 '\nanswerChoice={qid:"q1",value:"A"};'
                 'paintAnswerSend();out.picked=snap();'
                 '\nanswerChoice={qid:null,value:null};'
                 '$("answer-text").value="  typed ";'
                 'paintAnswerSend();out.typed=snap();'
                 '\n$("answer-text").value="";'
                 'global.current={job_active:true,status:"running",'
                 'pending_question:{id:"q1",question:"Q?",options:["A"]}};'
                 'paintAnswerSend();out.busy=snap();'
                 '\nconsole.log(JSON.stringify(out));')
        self.assertEqual(
            json.loads(_node_probe(probe).splitlines()[0]),
            {'none': [True, 'Answer and continue'],
             'idle': [True, 'Answer and continue'],
             'picked': [False, 'Answer and continue'],
             'typed': [False, 'Answer and continue'],
             'busy': [True, 'Continuing…']})


class FinishCardGatingTests(Step75Page):
    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_option_and_typing_enable_send(self):
        script = self.asset('app.js')
        parts = [_function(script, name) for name in
                 ('renderFinishQuestion', 'finishOpenLink')]
        probe = (STUB + '\n'.join(parts) +
                 '\nconst row={live_case_id:"g".repeat(32)};'
                 '\nconst live={pending_question:{id:"q1",question:"Q?",'
                 'options:["A","B"]}};'
                 '\nconst qbox=fakeEl("div");'
                 'renderFinishQuestion(row,live,qbox);'
                 '\nconst btns=findAll(qbox,"button");'
                 '\nconst send=btns.filter((b)=>b.textContent==='
                 '"Answer and continue")[0];'
                 '\nconst opts=btns.filter((b)=>b!==send);'
                 '\nconst area=findAll(qbox,"textarea")[0];'
                 '\nconst before=[send.disabled,area.attrs["placeholder"]];'
                 '\nopts[0].click();'
                 '\nconst clicked=[area.value,send.disabled,'
                 'opts[0].className,opts[1].className];'
                 '\nconst qbox2=fakeEl("div");'
                 'renderFinishQuestion(row,live,qbox2);'
                 '\nconst send2=findAll(qbox2,"button").filter((b)=>'
                 'b.textContent==="Answer and continue")[0];'
                 '\nconst area2=findAll(qbox2,"textarea")[0];'
                 '\narea2.value="custom";area2.oninput();'
                 '\nconsole.log(JSON.stringify({before:before,'
                 'clicked:clicked,typed:send2.disabled,'
                 'cls:texts(qbox)}));')
        out = json.loads(_node_probe(probe).splitlines()[0])
        self.assertEqual(out['before'],
                         [True, '…or type your own answer'])
        self.assertEqual(out['clicked'][:2], ['A', False])
        self.assertIn('selected', out['clicked'][2])
        self.assertNotIn('selected', out['clicked'][3])
        self.assertFalse(out['typed'])
        self.assertIn('Q?', out['cls'])


class BusyButtonTests(Step75Page):
    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_verifying_button_while_busy(self):
        script = self.asset('app.js')
        parts = [_function(script, name) for name in
                 ('friendlyModel', 'fmtNum', 'setLabelWithDot',
                  'workingText', 'statusTone', 'statusChip',
                  'evalLiveBusy', 'finishBusyButton', 'renderFinishLive',
                  'renderFinishQuestion', 'finishOpenLink',
                  'updateFinishTitle')]
        probe = (STUB +
                 'global.evalAnswerBusy={};global.evalVerifyBusy={};'
                 'global.evalContinueBusy={};'
                 'global.evalFinishedRun=null;global.evalContinued=null;' +
                 '\n'.join(parts) +
                 '\nconst liveId="h".repeat(32);'
                 '\nevalVerifyBusy[liveId]=true;'
                 '\nconst live={job_active:true,status:"running",'
                 'activity:{phase:"verifying",model:"muse-wonder-1.0",'
                 'step:"reviewing claims"},budget:{limit:30},turns:[]};'
                 '\nconst qbox=fakeEl("div");'
                 'renderFinishLive(liveId,live,qbox);'
                 '\nconst btn=findAll(qbox,"button")[0];'
                 '\nconsole.log(JSON.stringify({disabled:btn.disabled,'
                 'words:texts(btn),'
                 'spinner:findAll(btn,"span")'
                 '.map((s)=>s.className)}));')
        out = json.loads(_node_probe(probe).splitlines()[0])
        self.assertTrue(out['disabled'])
        self.assertIn('Verifying…', out['words'])
        self.assertIn('spinner', out['spinner'])

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_second_submit_sends_no_request(self):
        script = self.asset('app.js')
        parts = [_function(script, name) for name in
                 ('submitFinishAnswer', 'submitFinishVerify',
                  'updateFinishTitle', 'evalLiveBusy')]
        probe = (STUB +
                 'global.evalAnswerBusy={};global.evalVerifyBusy={};'
                 'global.evalContinueBusy={};'
                 'global.evalFinishedRun=null;'
                 'global.evalContinued=null;'
                 'global.__posts=[];'
                 'global.api=async(path)=>{__posts.push(path);return{}};'
                 'global.pollFinishLive=()=>{};' +
                 '\n'.join(parts) +
                 '\nconst liveId="i".repeat(32);'
                 '\nconst row={live_case_id:liveId,case_id:"D09"};'
                 '\nconst live={pending_question:{id:"q9",'
                 'question:"Q?",options:[]}};'
                 '\nconst qbox=fakeEl("div");'
                 '\nconst btn=fakeEl("button");'
                 '\n(async()=>{'
                 'const first=await submitFinishAnswer(row,live,qbox,"ok");'
                 'const second=await submitFinishAnswer(row,live,qbox,"ok");'
                 'const third=await submitFinishVerify(liveId,qbox,btn);'
                 'const fourth=await submitFinishVerify(liveId,qbox,btn);'
                 'console.log(JSON.stringify({results:[first,second,third,'
                 'fourth],posts:__posts,btnDisabled:btn.disabled}));})();')
        out = json.loads(_node_probe(probe).splitlines()[0])
        self.assertEqual(out['results'], [True, False, True, False])
        self.assertEqual(out['posts'],
                         ['/api/cases/%s/answer' % ('i' * 32),
                          '/api/cases/%s/verify' % ('i' * 32)])
        self.assertTrue(out['btnDisabled'])


if __name__ == '__main__':
    unittest.main()
