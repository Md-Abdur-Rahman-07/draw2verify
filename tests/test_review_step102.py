"""Step 102: unsupported cases auto-confirm, muted red style. UI only;
node probes use stubbed api. Offline only."""
import json
import re
import shutil
import subprocess
import unittest

from tests.test_review_step75 import Step75Page
from tests.test_review_step95 import WORKING_LINE

HAS_NODE = shutil.which('node') is not None

CONFIRMING = ('\u2298 Unsupported part found \u2014 confirming\u2026')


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


class UnsupportedAutoTests(Step75Page):
    def test_markers(self):
        script = self.asset('app.js')
        for marker in ('function unsupportedReport(c)',
                       'function unsupportedDraft(c)',
                       'function unsupportedChip(c,s)',
                       'function autoVerifyUnsupported(c)',
                       'autoUnsupportedVerify[key]',
                       "guard(()=>autoVerifyUnsupported(c))",
                       'hideActions',
                       "$(bid).hidden=hideActions",
                       'Not available for unsupported circuits.',
                       "classList.toggle('tone-unsupported'",
                       CONFIRMING):
            self.assertIn(marker, script)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_tone_mapping(self):
        script = self.asset('app.js')
        probe = (_function(script, 'statusTone')
                 + '\nconsole.log(JSON.stringify('
                 "[statusTone('unsupported_confirmed'),"
                 "statusTone('verified'),statusTone('new')]));")
        self.assertEqual(json.loads(_node_probe(probe).splitlines()[0]),
                         ['tone-unsupported', 'tone-ok', 'tone-idle'])

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_unsupported_chip(self):
        script = self.asset('app.js')
        probe = (_function(script, 'unsupportedReport') + '\n'
                 + _function(script, 'unsupportedDraft') + '\n'
                 + _function(script, 'unsupportedChip') + '\n'
                 + 'const un={analysis_status:"unsupported"};\n'
                 + 'console.log(JSON.stringify(['
                 'unsupportedChip({status:"draft_ready",'
                 'report_summary:un},"draft_ready"),'
                 'unsupportedChip({status:"verifying",'
                 'report_summary:un},"verifying"),'
                 'unsupportedChip({status:"unsupported_confirmed",'
                 'report_summary:un},"unsupported_confirmed"),'
                 'unsupportedChip({status:"draft_ready",'
                 'report_summary:{analysis_status:"normal"}},'
                 '"draft_ready"),'
                 'unsupportedChip({status:"draft_ready"},'
                 '"draft_ready"),'
                 'unsupportedDraft({status:"draft_ready",'
                 'report_summary:un}),'
                 'unsupportedDraft({status:"verified",'
                 'report_summary:un})]));')
        self.assertEqual(json.loads(_node_probe(probe).splitlines()[0]),
                         [{'text': CONFIRMING, 'tone': 'tone-unsupported'},
                          {'text': CONFIRMING, 'tone': 'tone-unsupported'},
                          None, None, None, True, False])

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_working_line_draft(self):
        script = self.asset('app.js')
        probe = (_function(script, 'workingText') + '\n'
                 + 'console.log(JSON.stringify(['
                 'workingText({status:"draft_ready",'
                 'report_summary:{analysis_status:"unsupported"}}),'
                 'workingText({status:"verified"})]));')
        self.assertEqual(json.loads(_node_probe(probe).splitlines()[0]),
                         [WORKING_LINE,
                          'Verified. Choose your design in Downloads.'])

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_auto_verify_once(self):
        script = self.asset('app.js')
        guard = re.search(r'^let autoUnsupportedVerify=\{\};$', script,
                          re.M)
        assert guard is not None
        probe = ('let calls=[];\n'
                 'let failNext=false;\n'
                 'async function jobAction(p){calls.push(p);'
                 'if(failNext){failNext=false;throw Error("boom")}}\n'
                 + guard.group(0) + '\n'
                 + _function(script, 'unsupportedReport') + '\n'
                 + _function(script, 'autoVerifyUnsupported') + '\n'
                 + 'const draft={id:"C1",status:"draft_ready",'
                 'report_summary:{id:"r1",analysis_status:"unsupported"}};\n'
                 + 'const out={};\n'
                 + 'await autoVerifyUnsupported(draft);\n'
                 + 'await autoVerifyUnsupported(draft);\n'
                 + 'out.twice=calls.length;\n'
                 + 'out.path=calls[0];\n'
                 + 'await autoVerifyUnsupported(Object.assign({},draft,'
                 '{job_active:true}));\n'
                 + 'out.busy=calls.length;\n'
                 + 'await autoVerifyUnsupported(Object.assign({},draft,'
                 '{status:"verifying"}));\n'
                 + 'out.verifying=calls.length;\n'
                 + 'await autoVerifyUnsupported(Object.assign({},draft,'
                 '{example:true}));\n'
                 + 'out.example=calls.length;\n'
                 + 'await autoVerifyUnsupported({id:"C1",'
                 'status:"draft_ready",'
                 'report_summary:{id:"r1",analysis_status:"normal"}});\n'
                 + 'out.normal=calls.length;\n'
                 + 'await autoVerifyUnsupported({id:"C1",'
                 'status:"draft_ready",'
                 'report_summary:{id:"r2",analysis_status:"unsupported"}});\n'
                 + 'out.newReport=calls.length;\n'
                 + 'failNext=true;\n'
                 + 'try{await autoVerifyUnsupported({id:"C2",'
                 'status:"draft_ready",'
                 'report_summary:{id:"r1",analysis_status:"unsupported"}})}'
                 'catch(e){out.err=e.message}\n'
                 + 'await autoVerifyUnsupported({id:"C2",'
                 'status:"draft_ready",'
                 'report_summary:{id:"r1",analysis_status:"unsupported"}});\n'
                 + 'out.retry=calls.length;\n'
                 + 'console.log(JSON.stringify(out));')
        self.assertEqual(json.loads(_node_probe(probe).splitlines()[0]),
                         {'twice': 1, 'path': '/api/cases/C1/verify',
                          'busy': 1, 'verifying': 1, 'example': 1,
                          'normal': 1, 'newReport': 2, 'err': 'boom',
                          'retry': 4})

    def test_tone_css(self):
        css = self.asset('style.css')
        for marker in ('--tone-unsupported-bg: #FBEAEA',
                       '--tone-unsupported-text: #8A2C2C',
                       '--tone-unsupported-border',
                       '.chip.tone-unsupported',
                       '#step-analysis-report.tone-unsupported'):
            self.assertIn(marker, css)


if __name__ == '__main__':
    unittest.main()
