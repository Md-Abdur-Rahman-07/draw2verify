import io, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from ui.app import app
from agent_kit import progress
from agent_kit.tools.registry import dispatch
class ScaffoldTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.p=patch.object(progress,'RUNS',Path(self.tmp.name));self.p.start()
        self.client=app.test_client();self.h={'X-Draw2Verify':'local-ui'}
    def tearDown(self): self.p.stop();self.tmp.cleanup()
    def post(self,url,**kw): return self.client.post(url,headers=self.h,**kw)
    def test_demo_feedback_and_selection(self):
        c=self.post('/api/demo',json={}).json;root='/api/cases/'+c['id']
        self.assertEqual(self.post(root+'/investigate',json={}).json['status'],'draft_ready')
        self.assertEqual(self.post(root+'/verify',json={}).json['status'],'verification_failed')
        self.post(root+'/continue',json={})
        c=self.post(root+'/verify',json={}).json
        self.assertEqual(c['verification']['status'],'DEMO_PASS')
        self.assertEqual(self.post(root+'/select',json={'selected':'proposal'}).json['selected'],'proposal')
        self.assertEqual(progress.load(c['id'])['mode'],'demo')
    def test_live_never_uses_demo(self):
        from ui import jobs
        previous=jobs.set_executor(jobs.SynchronousExecutor())
        self.addCleanup(jobs.set_executor, previous)
        c=progress.create('Explain the circuit')
        r=self.post('/api/cases/'+c['id']+'/investigate',json={})
        self.assertEqual(r.status_code,202)
        failed=progress.load(c['id'])
        self.assertEqual(failed['status'],'execution_failed')
        self.assertEqual(failed['revision'],0)
        self.assertEqual(failed['mode'],'live')
    def test_upload_and_clarification(self):
        b=io.BytesIO();Image.new('RGB',(20,20),'white').save(b,format='PNG');b.seek(0)
        r=self.post('/api/cases',data={'image':(b,'test.png'),'task':''})
        self.assertEqual(r.status_code,201);self.assertEqual(r.json['status'],'needs_input')
        root='/api/cases/'+r.json['id']
        self.assertEqual(self.post(root+'/investigate',json={}).status_code,400)
        self.assertEqual(self.post(root+'/task',json={'task':'Explain'}).json['status'],'new')
    def test_invalid_upload(self):
        self.assertEqual(self.post('/api/cases',data={'image':(io.BytesIO(b'not image'),'a.png')}).status_code,400)
    def test_mutation_header_required(self):
        self.assertEqual(self.client.post('/api/demo',json={}).status_code,403)
    def test_path_and_tool_allowlists(self):
        with self.assertRaises(ValueError):progress.directory('../escape')
        with self.assertRaises(ValueError):dispatch('shell',{}, {})
    def test_evaluation_has_no_fabricated_scores(self):
        from evaluation import runner
        with patch.object(runner, 'RESULTS', Path(self.tmp.name) / 'results'):
            body = self.client.get('/api/evaluation').json
        self.assertIsNone(body['scores'])
        self.assertEqual(body['note'], 'Not scored yet')
        self.assertEqual(body['runs'], [])
        self.assertIsNone(body['active'])
        self.assertEqual(self.post('/api/evaluation/run',json={}).status_code,400)
    def test_verification_model_checks_fail_closed_on_api_error(self):
        from unittest.mock import patch as mock_patch
        from agent_kit import client
        from agent_kit.errors import ModelServiceError
        from agent_kit.tools.context import ToolContext
        from verification import verify_claims, verify_image
        case = progress.create('Explain the circuit')
        ctx = ToolContext(case['id'])
        with mock_patch.object(
                client, 'respond',
                side_effect=ModelServiceError('down', status_code=503,
                                              retryable=True)):
            for module in (verify_claims, verify_image):
                result = module.run(ctx, {}, {'task': '', 'checklist': []})
                self.assertEqual(result['status'], 'inconclusive')
                self.assertNotEqual(result['status'], 'pass')
    def test_pages(self):
        for path in ('/','/evaluation','/static/app.js','/static/style.css'):
            with self.client.get(path) as response:
                self.assertEqual(response.status_code,200)
if __name__=='__main__':unittest.main()
