"""Local scaffold UI. Live backend deliberately fails closed until implemented."""
import io, json
from threading import RLock
from flask import Flask, request, jsonify, render_template, send_file, abort
from PIL import Image, UnidentifiedImageError
from agent_kit.progress import create, save, load, list_cases, directory
from agent_kit.errors import FeatureNotImplemented
from agent.loop import run_agent, resume_run
from verification.service import verify_case
from ui.demo import transition
app = Flask(__name__, template_folder='templates', static_folder='static')
app.config['MAX_CONTENT_LENGTH'] = 12 * 1024 * 1024
LOCK = RLock()

@app.before_request
def local_only():
    # Local development only; not a substitute for production authentication.
    if request.host.split(':')[0] not in ('127.0.0.1','localhost'):
        abort(403)
    if request.method == 'POST' and request.headers.get('X-Draw2Verify') != 'local-ui':
        abort(403)

@app.errorhandler(FeatureNotImplemented)
def missing(error): return jsonify(error=str(error),status='not_implemented'),501
@app.errorhandler(ValueError)
def invalid(error): return jsonify(error=str(error)),400
@app.errorhandler(FileNotFoundError)
def absent(error): return jsonify(error='Case not found'),404
@app.errorhandler(413)
def large(error): return jsonify(error='Upload too large; maximum request is 12 MB.'),413

@app.get('/')
@app.get('/evaluation')
def index(): return render_template('index.html')
@app.get('/api/cases')
def cases(): return jsonify(list_cases())
@app.post('/api/cases')
def new_case():
    task = request.form.get('task','').strip()[:10000]
    upload = request.files.get('image')
    if not upload: raise ValueError('Choose a circuit image')
    raw = upload.read(10*1024*1024+1)
    if len(raw)>10*1024*1024: raise ValueError('Image exceeds 10 MB')
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ('PNG','JPEG','WEBP'): raise ValueError('Use PNG, JPG or WebP')
            if im.width*im.height>25_000_000: raise ValueError('Image exceeds 25 megapixels')
            im.load(); normalized=im.convert('RGB')
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise ValueError('Invalid image') from e
    c=create(task)
    normalized.save(directory(c['id'])/'original.png')
    return jsonify(c),201
@app.post('/api/demo')
def demo():
    c=create('Explain why the loaded divider misses 2.5 V and test an alternative.',mode='demo')
    return jsonify(c),201
@app.get('/api/cases/<case_id>')
def get_case(case_id): return jsonify(load(case_id))
@app.get('/api/cases/<case_id>/image')
def get_image(case_id): return send_file(directory(case_id)/'original.png')
@app.post('/api/cases/<case_id>/task')
def task(case_id):
    with LOCK:
        c=load(case_id)
        if c['status'] not in ('new','needs_input'): raise ValueError('Create a new case to change a started task')
        c['task']=(request.get_json() or {}).get('task','').strip()[:10000]
        c['status']='new' if c['task'] else 'needs_input'
        return jsonify(save(c))
@app.post('/api/cases/<case_id>/<action>')
def act(case_id,action):
    with LOCK:
        c=load(case_id)
        if action=='select':
            choice=(request.get_json() or {}).get('selected')
            if choice not in c['versions']: raise ValueError('Version not available')
            c['selected']=choice; return jsonify(save(c))
        if action not in ('investigate','verify','continue'): abort(404)
        if not c['task']: raise ValueError('Describe what you want to learn or change first')
        if c['mode']=='demo': return jsonify(transition(c,action))
        if action=='investigate': return jsonify(run_agent(case_id))
        if action=='verify': return jsonify(verify_case(case_id))
        return jsonify(resume_run(case_id))
@app.post('/api/transcribe')
def transcribe(): raise FeatureNotImplemented('Voice input UI is ready. Implement the transcription adapter in milestone 1.')
@app.get('/api/cases/<case_id>/snapshot')
def snapshot(case_id):
    c=load(case_id)
    payload=json.dumps({'note':'Developer snapshot only; not a final circuit export.','case':c},indent=2).encode()
    return send_file(io.BytesIO(payload),mimetype='application/json',as_attachment=True,download_name='developer-case-snapshot.json')
@app.get('/api/evaluation')
def evaluation(): return jsonify(status='not_implemented',cases=[],scores=None,note='No measured evaluation results yet.')
@app.post('/api/evaluation/run')
def run_evaluation(): raise FeatureNotImplemented('Implement runner and scorer in milestone 5; no scores have been measured.')
