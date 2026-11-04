"""Step 88: overview crash fix, address bar, example visibility and
dates. UI only. Offline; node probes use stubbed DOM/api."""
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
from tests.test_review_step75 import Step75Page
from ui import app as app_module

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
    'textContent:"",className:"",disabled:false,value:"",hidden:false,'
    'checked:false,title:"",'
    'onclick:null,oninput:null,onchange:null,rows:0,'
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


class GluedCallTests(Step75Page):
    def test_no_identifier_glued_to_dollar_call(self):
        script = self.asset('app.js')
        # Braceless if(...)$('...') / for(...)$('...') bodies put ")"
        # before "$(", which this class deliberately excludes.
        self.assertEqual(
            re.findall(r'[A-Za-z0-9_\]]\$\(', script), [])

    def test_issues_line_fixed(self):
        self.assertIn(".length;$('step-verification-issues')",
                      self.asset('app.js'))


class AddressBarTests(Step75Page):
    def test_window_history_used(self):
        script = self.asset('app.js')
        self.assertEqual(script.count('window.history.replaceState'), 2)
        self.assertIsNone(
            re.search(r'(?<!window\.)history\.replaceState\(', script))

    def test_sidebar_renamed(self):
        script = self.asset('app.js')
        self.assertIn('async function loadHistory(', script)
        self.assertNotIn('function history(', script)
        self.assertIsNone(
            re.search(r'(?<![A-Za-z0-9_])history\(\)', script))


class SidebarExamplesTests(Step75Page):
    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_examples_first_under_heading(self):
        script = self.asset('app.js')
        parts = [_function(script, name) for name in
                 ('chipPass', 'statusTone', 'statusChip', 'fmtDate',
                  'loadHistory')]
        rows = [
            {'id': 'u1', 'status': 'verified', 'task': 'User case',
             'image_name': 'u.png',
             'updated_at': '2026-11-04T10:00:00+00:00'},
            {'id': 'e1', 'status': 'verified', 'task': 'Eval case',
             'image_name': 'e.png',
             'evaluation': {'case_id': 'E01', 'run_id': 'r12345678'},
             'updated_at': '2026-11-04T10:00:00+00:00'},
            {'id': 'x1', 'status': 'verified', 'task': 'Example D09',
             'image_name': 'x.png', 'example': True,
             'example_seed': 'D09',
             'evaluation': {'case_id': 'D09', 'run_id': 'r12345678'},
             'updated_at': '2026-11-04T10:00:00+00:00'},
            {'id': 'x2', 'status': 'verified', 'task': 'Example D01',
             'image_name': 'x.png', 'example': True,
             'example_seed': 'D01',
             'updated_at': '2026-11-04T10:00:00+00:00'},
        ]
        probe = (STUB + '\n'.join(parts) +
                 '\nglobal.historyFilter="all";global.current=null;'
                 'global.location={pathname:"/"};'
                 '\n__ids["show-eval-cases"]=fakeEl("input");'
                 '__ids["show-eval-cases"].checked=false;'
                 '__ids["show-eval-cases"].closest=(s)=>fakeEl("label");'
                 '\nglobal.api=async()=>%s;' % json.dumps(rows) +
                 '\n(async()=>{await loadHistory();'
                 '\nconst kids=__ids["history"].children;'
                 '\nconst tags=kids.map((k)=>k.tag);'
                 '\nconst heads=findAll(__ids["history"],"h3")'
                 '.map((h)=>h.textContent);'
                 '\nconst items=[];'
                 '\nfor(const k of kids){if(k.tag!=="div")continue;'
                 'const spans=findAll(k,"span").map((s)=>s.textContent);'
                 'items.push(spans.join("~"));'
                 'const chips=findAll(k,"span")'
                 '.filter((s)=>s.className==="chip")'
                 '.map((s)=>s.textContent);'
                 'items.push("chips:"+chips.join(","));}'
                 '\nconsole.log(JSON.stringify({tags:tags,heads:heads,'
                 'items:items}));})();')
        out = json.loads(_node_probe(probe).splitlines()[0])
        self.assertEqual(out['tags'], ['h3', 'div', 'div', 'div'])
        self.assertEqual(out['heads'], ['Examples'])
        texts = ' '.join(out['items'])
        for wanted in ('Example D09', 'Example D01', 'User case',
                       'EXAMPLE · real run'):
            self.assertIn(wanted, texts)
        self.assertNotIn('Eval case', texts)
        self.assertLess(texts.index('Example D09'),
                        texts.index('Example D01'))
        self.assertLess(texts.index('Example D01'),
                        texts.index('User case'))

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_no_heading_without_examples(self):
        script = self.asset('app.js')
        parts = [_function(script, name) for name in
                 ('chipPass', 'statusTone', 'statusChip', 'fmtDate',
                  'loadHistory')]
        rows = [{'id': 'u1', 'status': 'verified', 'task': 'User case',
                 'image_name': 'u.png',
                 'updated_at': '2026-11-04T10:00:00+00:00'}]
        probe = (STUB + '\n'.join(parts) +
                 '\nglobal.historyFilter="all";global.current=null;'
                 'global.location={pathname:"/"};'
                 '\n__ids["show-eval-cases"]=fakeEl("input");'
                 '__ids["show-eval-cases"].checked=false;'
                 '__ids["show-eval-cases"].closest=(s)=>fakeEl("label");'
                 '\nglobal.api=async()=>%s;' % json.dumps(rows) +
                 '\n(async()=>{await loadHistory();'
                 '\nconsole.log(JSON.stringify({'
                 'tags:__ids["history"].children'
                 '.map((k)=>k.tag)}));})();')
        out = json.loads(_node_probe(probe).splitlines()[0])
        self.assertEqual(out['tags'], ['div'])


class ExampleDatesTests(unittest.TestCase):
    def test_install_keeps_original_dates(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        examples = Path(tmp.name) / 'examples'
        runs = Path(tmp.name) / 'runs'
        examples.mkdir()
        runs.mkdir()
        case_id = 'd' * 32
        source = {'id': case_id, 'mode': 'live', 'status': 'verified',
                  'task': 'Example task',
                  'created_at': '2026-11-01T10:00:00+00:00',
                  'updated_at': '2026-11-02T10:00:00+00:00'}
        folder = examples / case_id
        folder.mkdir()
        before = json.dumps(source)
        (folder / 'case.json').write_text(before, encoding='utf-8')
        with patch.object(app_module, 'EXAMPLES_DIR', examples):
            with patch.object(progress, 'RUNS', runs):
                self.assertEqual(app_module.install_examples(),
                                 [case_id])
                stored = json.loads((runs / case_id / 'case.json')
                                    .read_text(encoding='utf-8'))
        self.assertEqual(stored['created_at'], source['created_at'])
        self.assertEqual(stored['updated_at'], source['updated_at'])
        self.assertTrue(stored['example'])
        self.assertEqual((folder / 'case.json').read_text(
            encoding='utf-8'), before)


if __name__ == '__main__':
    unittest.main()
