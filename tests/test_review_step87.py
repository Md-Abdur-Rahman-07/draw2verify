"""Step 87: judge-proof setup. Env-independent routes, friendly
no-key message, real example cases, address-bar case URL.
Offline only; patched env, no network calls."""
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

from agent_kit import progress
from agent_kit.errors import ConfigError
from tests.test_review_step75 import Step75Page
from tests.test_voice_stream import FakeBrowser
from ui import app as app_module
from ui import jobs
from ui.app import app, handle_voice_stream

HAS_NODE = shutil.which('node') is not None
ROOT = Path(__file__).resolve().parent.parent

NO_KEY_MESSAGE = (
    'Live analysis needs a Meta Model API key. Add MODEL_API_KEY to '
    '.env and restart the app. You can still open the example cases '
    'and the Evaluation page.')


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


def _png_buffer():
    buffer = io.BytesIO()
    Image.new('RGB', (20, 20), 'white').save(buffer, format='PNG')
    buffer.seek(0)
    return buffer


class NoKeyRouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = patch.object(progress, 'RUNS', Path(self.tmp.name))
        runs.start()
        self.addCleanup(runs.stop)
        env = patch.dict(os.environ, {'MODEL_API_KEY': ''})
        env.start()
        self.addCleanup(env.stop)
        self.client = app.test_client()
        self.h = {'X-Draw2Verify': 'local-ui'}

    def post(self, url, **kw):
        return self.client.post(url, headers=self.h, **kw)

    def make_case(self, task='Explain the divider circuit'):
        case = progress.create(task)
        (progress.directory(case['id']) / 'original.png').write_bytes(
            _png_buffer().getvalue())
        return case

    def assert_no_key(self, response):
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json['error'], 'no_api_key')
        self.assertEqual(response.json['message'], NO_KEY_MESSAGE)

    def test_start_creates_nothing(self):
        response = self.post(
            '/api/cases',
            data={'image': (_png_buffer(), 't.png'),
                  'task': 'Explain', 'start': '1'})
        self.assert_no_key(response)
        self.assertEqual(progress.list_cases(), [])

    def test_actions_need_key(self):
        case = self.make_case()
        root = '/api/cases/%s' % case['id']
        for url in (root + '/investigate', root + '/verify',
                    root + '/continue'):
            self.assert_no_key(self.post(url, json={}))
        self.assert_no_key(self.post(
            root + '/answer',
            json={'question_id': 'Q1', 'answer': 'x'}))

    def test_transcribe_needs_key(self):
        self.assert_no_key(self.post('/api/transcribe', data={}))

    def test_evaluation_run_needs_key(self):
        self.assert_no_key(
            self.post('/api/evaluation/run', json={'split': 'dev'}))

    def test_key_present_allows_start(self):
        with patch.dict(os.environ, {'MODEL_API_KEY': 'test-key-123',
                                     'AGENT_CIRCUIT_CHECK': 'false'}):
            previous = jobs.set_executor(jobs.SynchronousExecutor())
            try:
                response = self.post(
                    '/api/cases',
                    data={'image': (_png_buffer(), 't.png'),
                          'task': 'Explain', 'start': '1'})
            finally:
                jobs.set_executor(previous)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(len(progress.list_cases()), 1)


class VoiceNoKeyTests(unittest.TestCase):
    def test_socket_sends_no_key_error(self):
        browser = FakeBrowser()
        with app.test_request_context(
                '/api/transcribe/stream',
                base_url='http://127.0.0.1:5000',
                headers={'Origin': 'http://127.0.0.1:5000'}):
            with patch.dict(os.environ, {'MODEL_API_KEY': ''}):
                handle_voice_stream(browser)
        self.assertTrue(browser.closed)
        self.assertEqual(
            [json.loads(text) for text in browser.sent],
            [{'type': 'error', 'code': 'no_api_key',
              'message': NO_KEY_MESSAGE}])


class PausedConfigTests(unittest.TestCase):
    def test_config_error_pauses(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with patch.object(progress, 'RUNS', Path(tmp.name)):
            case = progress.create('Explain the divider circuit')
            case['status'] = 'running'
            progress.save(case)

            def blow_up(*args):
                raise ConfigError('Set MODEL_API_KEY in .env')

            self.assertIsNone(jobs._run_job(case['id'], blow_up))
            stored = progress.load(case['id'])
        self.assertEqual(stored['status'], 'paused')
        self.assertEqual(stored['pause_reason'], 'config')
        self.assertFalse(jobs.is_active(case['id']))


class JsMessageTests(Step75Page):
    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_config_pause_line_with_node(self):
        script = self.asset('app.js')
        probe = (_function(script, 'workingText') +
                 '\nconsole.log(JSON.stringify('
                 'workingText({status:"paused",'
                 'pause_reason:"config"})));')
        self.assertEqual(
            json.loads(_node_probe(probe).splitlines()[0]),
            'Paused: settings problem (see .env). Fix it, restart, '
            'then press Continue with feedback.')

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_api_prefers_message_with_node(self):
        script = self.asset('app.js')
        probe = (_function(script, 'api') +
                 '\nglobal.fetch=async()=>({status:400,ok:false,'
                 'json:async()=>({error:"no_api_key",'
                 'message:"Friendly message"})});'
                 '\n(async()=>{try{await api("/x",{});'
                 'console.log("NO-THROW")}catch(e){'
                 'console.log("THREW:"+e.message)}})();')
        self.assertEqual(_node_probe(probe).splitlines()[0],
                         'THREW:Friendly message')

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_stream_no_key_is_terminal_with_node(self):
        script = self.asset('app.js')
        probe = (_function(script, 'streamMessage') +
                 '\nglobal.voice={mode:"stream",gotText:false,'
                 'finishing:false};'
                 '\nglobal.__seen={};'
                 '\nglobal.message=(t)=>{__seen.message=t};'
                 '\nglobal.fallbackToUpload=()=>{__seen.fallback=true};'
                 '\nglobal.endStreamSession=()=>{__seen.ended=true};'
                 '\nstreamMessage(JSON.stringify({type:"error",'
                 'code:"no_api_key",message:"Key missing"}));'
                 '\nconsole.log(JSON.stringify(__seen));')
        self.assertEqual(json.loads(_node_probe(probe).splitlines()[0]),
                         {'message': 'Key missing', 'ended': True})

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_open_example_prefers_d01_with_node(self):
        script = self.asset('app.js')
        probe = (STUB + _function(script, 'openExampleCase') +
                 '\n__ids["how-analysis"]=fakeEl("div");'
                 '__ids["how-analysis"].close=()=>{global.__closed=true};'
                 '\nglobal.render=async(c)=>{global.__rendered=c.id};'
                 '\nlet rows=[];'
                 '\nglobal.api=async(path)=>path==="/api/cases"?rows:'
                 '{id:path.split("/").pop()};'
                 '\n(async()=>{const out={};'
                 '\nrows=[{id:"d09",example:true,example_seed:"D09"},'
                 '{id:"d01",example:true,example_seed:"D01"}];'
                 'global.__rendered=null;global.__closed=false;'
                 '\nawait openExampleCase();'
                 'out.first=[global.__rendered,global.__closed];'
                 '\nrows=[{id:"solo",example:true}];'
                 'global.__rendered=null;'
                 '\nawait openExampleCase();'
                 'out.solo=global.__rendered;'
                 '\nrows=[{id:"plain"}];'
                 'global.__rendered=null;'
                 '\nawait openExampleCase();'
                 'out.none=global.__rendered;'
                 '\nconsole.log(JSON.stringify(out));})();')
        self.assertEqual(json.loads(_node_probe(probe).splitlines()[0]),
                         {'first': ['d01', True], 'solo': 'solo',
                          'none': None})


class ExampleServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.examples = Path(self.tmp.name) / 'examples'
        self.runs = Path(self.tmp.name) / 'runs'
        self.examples.mkdir()
        self.runs.mkdir()
        for target, name, value in (
                (app_module, 'EXAMPLES_DIR', self.examples),
                (progress, 'RUNS', self.runs)):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = app.test_client()
        self.h = {'X-Draw2Verify': 'local-ui'}

    def write_example(self, case_id, **extra):
        folder = self.examples / case_id
        folder.mkdir(parents=True)
        record = {'id': case_id, 'mode': 'live', 'status': 'verified',
                  'task': 'Example task',
                  'updated_at': '2026-11-04T00:00:00+00:00'}
        record.update(extra)
        (folder / 'case.json').write_text(json.dumps(record),
                                          encoding='utf-8')
        return folder

    def test_install_copies_and_marks(self):
        case_id = 'a' * 32
        source = self.write_example(case_id)
        self.assertEqual(app_module.install_examples(), [case_id])
        target = self.runs / case_id / 'case.json'
        self.assertTrue(target.is_file())
        self.assertTrue(json.loads(target.read_text(
            encoding='utf-8'))['example'])
        self.assertNotIn('example', json.loads(
            (source / 'case.json').read_text(encoding='utf-8')))
        stored = json.loads(target.read_text(encoding='utf-8'))
        stored['sentinel'] = True
        target.write_text(json.dumps(stored), encoding='utf-8')
        self.assertEqual(app_module.install_examples(), [case_id])
        rerun = json.loads(target.read_text(encoding='utf-8'))
        self.assertTrue(rerun['sentinel'])
        self.assertTrue(rerun['example'])

    def test_install_skips_invalid(self):
        self.write_example('not-a-case-id')
        bare = self.examples / ('b' * 32)
        bare.mkdir()
        self.assertEqual(app_module.install_examples(), [])
        self.assertEqual(list(self.runs.iterdir()), [])

    def test_install_without_source_dir(self):
        shutil.rmtree(self.examples)
        self.assertEqual(app_module.install_examples(), [])

    def test_rows_and_case_carry_seed(self):
        case_id = 'c' * 32
        self.write_example(case_id)
        with patch.object(app_module, 'EXAMPLE_SEED',
                          {case_id: 'D99'}):
            app_module.install_examples()
            with self.client.get('/api/cases') as response:
                rows = response.json
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]['example'])
        self.assertEqual(rows[0]['example_seed'], 'D99')
        with patch.object(app_module, 'EXAMPLE_SEED',
                          {case_id: 'D99'}):
            with self.client.get('/api/cases/%s' % case_id) as response:
                body = response.json
        self.assertTrue(body['example'])
        self.assertEqual(body['example_seed'], 'D99')

    def test_example_writes_are_read_only(self):
        case = progress.create('Example task')
        case['example'] = True
        progress.save(case)
        root = '/api/cases/%s' % case['id']
        with patch.dict(os.environ, {'MODEL_API_KEY': 'test-key-123'}):
            for url, data in (
                    (root + '/investigate', {}),
                    (root + '/verify', {}),
                    (root + '/continue', {}),
                    (root + '/answer',
                     {'question_id': 'Q1', 'answer': 'x'})):
                with self.client.post(url, headers=self.h,
                                      json=data) as response:
                    self.assertEqual(response.status_code, 400)
                    self.assertEqual(response.json['error'],
                                     'example_read_only')
            with self.client.delete(root, headers=self.h) as response:
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json['error'],
                                 'example_read_only')
        self.assertTrue(progress.directory(case['id']).exists())

    def test_examples_have_no_secrets(self):
        folder = ROOT / 'examples' / 'cases'
        if not folder.is_dir():
            self.skipTest('no example cases installed')
        checked = 0
        for path in sorted(folder.rglob('*')):
            if not path.is_file() or path.suffix.lower() == '.png':
                continue
            checked += 1
            text = path.read_bytes().decode('utf-8', errors='replace')
            for banned in ('MODEL_API_KEY', 'Bearer ', 'api_key'):
                self.assertNotIn(banned, text, str(path))
        self.assertGreater(checked, 0)


class UiMarkersTests(Step75Page):
    def test_markers(self):
        script = self.asset('app.js')
        for marker in ('no_api_key', 'd.message||d.error',
                       'Paused: settings problem (see .env)',
                       "setLabelWithDot($('eval-progress'),e.message,"
                       'false)',
                       "msg.code==='no_api_key'",
                       'EXAMPLE · real run',
                       'Saved example of a real run (Muse Spark + Muse '
                       'Wonder). Read-only.',
                       'openExampleCase', 'example_seed',
                       "history.replaceState(null,'','/?open='+c.id)",
                       "history.replaceState(null,'','/')"):
            self.assertIn(marker, script)
        for gone in ('/api/demo', 'show-demos', 'DEMO ·',
                     "c.mode==='demo'", 'demo-toggle', 'DEMO ONLY',
                     'id="demo"', 'Synthetic UI demonstration'):
            self.assertNotIn(gone, script)
        page = self.page('/')
        for marker in ('id="open-example"', 'id="example-note"',
                       'Open an example case'):
            self.assertIn(marker, page)
        for gone in ('show-demos', 'Show demo cases', 'walkthrough',
                     'id="demo"', 'demo-toggle'):
            self.assertNotIn(gone, page)

    def test_render_sets_address_bar(self):
        script = self.asset('app.js')
        render = _function(script, 'render')
        self.assertIn('history.replaceState', render)
        self.assertIn("'/?open='+c.id", render)
        show_new = _function(script, 'showNewView')
        self.assertIn("history.replaceState(null,'','/')", show_new)


class ReadmeExampleTests(unittest.TestCase):
    def test_example_bullets(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        for marker in ('Open the two example cases in the sidebar',
                       'D01 verified with a tested proposal',
                       'D09 asked a question, was corrected once, then '
                       'verified',
                       'All tabs and downloads work.',
                       '### Try it in 2 minutes (needs an API key)'):
            self.assertIn(marker, readme)
        self.assertNotIn('walkthrough', readme)


if __name__ == '__main__':
    unittest.main()
