"""Local scaffold UI. Live agent runs execute in a background worker."""
import io, json, math, re, wave
from threading import RLock
from urllib.parse import urlsplit
from flask_sock import Sock
from flask import Flask, request, jsonify, render_template, send_file, abort
from PIL import Image, UnidentifiedImageError
from agent_kit.progress import create, save, load, list_cases, directory, answer_clarification
from agent_kit import client, settings
from agent_kit.errors import ConfigError, FeatureNotImplemented, ModelResponseError, ModelServiceError
from agent_kit.tools.context import ToolContext, ToolError
from agent_kit.voice_stream import relay_voice_stream
from agent.loop import verification_feedback
from ui.demo import transition
from ui.jobs import start_investigate, start_resume, start_verify, recover_interrupted, is_active, JobConflict
app = Flask(__name__, template_folder='templates', static_folder='static')
sock = Sock(app)
app.config['MAX_CONTENT_LENGTH'] = 12 * 1024 * 1024
LOCK = RLock()
recover_interrupted()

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
@app.errorhandler(JobConflict)
def conflict(error): return jsonify(error=str(error)),409
@app.errorhandler(FileNotFoundError)
def absent(error): return jsonify(error='Case not found'),404
@app.errorhandler(413)
def large(error): return jsonify(error='Upload too large; maximum request is 12 MB.'),413

@app.get('/')
@app.get('/evaluation')
def index(): return render_template('index.html')
@app.get('/api/cases')
def cases(): return jsonify(list_cases())
def _image_name(filename):
    return (filename or '').replace('\\', '/').rsplit('/', 1)[-1].strip()[:120] or None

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
    name = _image_name(upload.filename)
    if name:
        c['image_name'] = name
        save(c)
    normalized.save(directory(c['id'])/'original.png')
    if request.form.get('start') == '1' and task:
        with LOCK:
            start_investigate(c['id'])
        return jsonify(public_case(load(c['id']))), 202
    return jsonify(c),201
@app.post('/api/demo')
def demo():
    c=create('Explain why the loaded divider misses 2.5 V and test an alternative.',mode='demo')
    return jsonify(c),201
@app.get('/api/cases/<case_id>')
def get_case(case_id): return jsonify(public_case(load(case_id)))

def _report_record(case_id, report):
    number = str(report.get('id') or '')
    if not re.fullmatch(r'r\d+', number):
        raise ValueError('Report reference is invalid')
    path = ToolContext(case_id).resolve('reports', number + '.json')
    if not path.is_file():
        raise ValueError('Report file is missing')
    try:
        record = json.loads(path.read_text(encoding='utf-8'))
    except ValueError:
        raise ValueError('Report file is corrupt')
    if not isinstance(record, dict):
        raise ValueError('Report file is corrupt')
    return record

def _report_summary(case_id, report):
    try:
        number = str(report.get('id') or '')
        if not re.fullmatch(r'r\d+', number): return None
        record = json.loads(ToolContext(case_id).resolve('reports', number + '.json').read_text(encoding='utf-8'))
        if not isinstance(record, dict): return None
    except (ValueError, OSError, ToolError): return None
    findings = record.get('findings') if isinstance(record.get('findings'), list) else []
    assumptions = record.get('assumptions') if isinstance(record.get('assumptions'), list) else []
    unresolved = record.get('unresolved') if isinstance(record.get('unresolved'), list) else []
    original = record.get('original') if isinstance(record.get('original'), dict) else None
    alternatives = record.get('alternatives') if isinstance(record.get('alternatives'), list) else []
    return {'id': record.get('id'), 'label': record.get('label'), 'summary': record.get('summary'),
        'analysis_status': record.get('analysis_status'), 'original': original,
        'alternatives': alternatives, 'findings': findings,
        'assumptions': assumptions, 'unresolved': unresolved}

def public_case(case):
    """Case JSON safe for the browser: no file paths, no conversation, no image data."""
    public = dict(case)
    public['job_active'] = is_active(case['id'])
    report = public.get('report')
    if isinstance(report, dict):
        public['report'] = {k: v for k, v in report.items() if k != 'path'}
        public['report_summary'] = _report_summary(case['id'], report)
    else:
        public['report_summary'] = None
    return public
@app.get('/api/cases/<case_id>/graph')
def graph(case_id):
    c = load(case_id)
    if 'version' in request.args:
        version = request.args.get('version', type=int)
        if version not in (c.get('versions') or []):
            return jsonify(error='Unknown graph version'), 404
    else:
        version = c.get('current_version')
        if version is None: return jsonify(error='No graph version yet'), 404
    path = ToolContext(case_id).resolve('graphs', 'v%d.json' % version)
    if not path.is_file(): return jsonify(error='No graph version yet'), 404
    return jsonify(json.loads(path.read_text(encoding='utf-8')))
_SIM_ID = re.compile(r'\A[0-9a-f]{16}\Z')
_PLOT_POINTS = 2000


@app.get('/api/cases/<case_id>/graphs/<version>')
def graph_version(case_id, version):
    c = load(case_id)
    try:
        number = int(version)
    except (TypeError, ValueError):
        return jsonify(error='Unknown graph version'), 404
    if number < 1 or number not in (c.get('versions') or []):
        return jsonify(error='Unknown graph version'), 404
    path = ToolContext(case_id).resolve('graphs', 'v%d.json' % number)
    if not path.is_file():
        return jsonify(error='Unknown graph version'), 404
    try:
        record = json.loads(path.read_text(encoding='utf-8'))
    except ValueError:
        return jsonify(error='Unknown graph version'), 404
    if not isinstance(record, dict):
        return jsonify(error='Unknown graph version'), 404
    return jsonify(record)


def _real_list(values):
    out = []
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError('bad sample')
        if not math.isfinite(value):
            raise ValueError('bad sample')
        out.append(float(value))
    return out


def _complex_list(values):
    mags, phases = [], []
    for value in values:
        pair = (isinstance(value, (list, tuple)) and len(value) == 2
                and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in value))
        if pair:
            re_, im_ = value
        elif isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            re_, im_ = value, 0.0
        else:
            raise ValueError('bad sample')
        mags.append(math.hypot(re_, im_))
        phases.append(math.degrees(math.atan2(im_, re_)))
    return mags, phases


def _downsample_indices(length, series_list, cap=_PLOT_POINTS):
    """Shared index set: first/last plus per-bucket min/max of each series."""
    if length <= cap:
        return list(range(length))
    lanes = max(1, len(series_list))
    buckets = max(1, cap // (4 * lanes))
    picked = set()
    for series in series_list:
        for bucket in range(buckets):
            start = (bucket * length) // buckets
            stop = ((bucket + 1) * length) // buckets
            if stop <= start:
                continue
            window = series[start:stop]
            picked.add(start)
            picked.add(stop - 1)
            picked.add(start + min(range(len(window)), key=window.__getitem__))
            picked.add(start + max(range(len(window)), key=window.__getitem__))
    picked.add(0)
    picked.add(length - 1)
    return sorted(picked)


def _plot_scale_meta(kind, analysis, graph_version, ctx):
    if kind == 'ac':
        return 'frequency', 'Hz'
    if kind == 'tran':
        return 'time', 's'
    if kind == 'dc':
        source = analysis.get('source') if isinstance(analysis, dict) else None
        unit = ''
        if isinstance(graph_version, int) and isinstance(source, str):
            try:
                graph = json.loads(ctx.resolve('graphs', 'v%d.json' % graph_version).read_text(encoding='utf-8'))
            except (OSError, ValueError):
                graph = None
            if isinstance(graph, dict):
                for comp in graph.get('components') or []:
                    if isinstance(comp, dict) and comp.get('id') == source:
                        unit = 'V' if comp.get('type') == 'voltage_source' else ('A' if comp.get('type') == 'current_source' else '')
                        break
        return (source if isinstance(source, str) else 'source'), unit
    return 'point', ''


@app.get('/api/cases/<case_id>/simulations/<sim_id>')
def simulation(case_id, sim_id):
    if not _SIM_ID.match(sim_id):
        raise ValueError('Invalid simulation ID')
    load(case_id)
    ctx = ToolContext(case_id)
    result_path = ctx.resolve('simulations', sim_id, 'result.json')
    if not result_path.is_file():
        return jsonify(error='Unknown simulation'), 404
    try:
        record = json.loads(result_path.read_text(encoding='utf-8'))
    except ValueError:
        return jsonify(error='Unknown simulation'), 404
    if not isinstance(record, dict):
        return jsonify(error='Unknown simulation'), 404
    samples_path = ctx.resolve('simulations', sim_id, 'samples.json')
    try:
        samples = json.loads(samples_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        samples = None
    if not isinstance(samples, dict):
        samples = {'scale': {'name': None, 'values': []}, 'data': {}}
    analysis = record.get('analysis') if isinstance(record.get('analysis'), dict) else {}
    kind = analysis.get('type')
    scale_name, scale_unit = _plot_scale_meta(kind, analysis, record.get('graph_version'), ctx)
    scale_values, vectors = [], {}
    try:
        raw_scale = (samples.get('scale') or {}).get('values') or []
        scale_values = _real_list(raw_scale)
        data = samples.get('data') or {}
        if not isinstance(data, dict):
            raise ValueError('bad samples')
        series = []
        for display in sorted(data):
            entry = data[display]
            if not isinstance(entry, dict):
                continue
            unit = entry.get('unit') or ''
            raw = entry.get('values') or []
            if kind == 'ac':
                mags, phases = _complex_list(raw)
                vectors[display] = {'unit': unit, 'magnitude': mags, 'phase': phases}
                series.append(mags)
            else:
                vectors[display] = {'unit': unit, 'values': _real_list(raw)}
                series.append(vectors[display]['values'])
        length = len(scale_values)
        for entry in vectors.values():
            curve = entry.get('magnitude', entry.get('values'))
            length = min(length, len(curve))
        keep = _downsample_indices(length, [curve[:length] for curve in series])
        scale_values = [scale_values[pos] for pos in keep]
        for entry in vectors.values():
            for key in ('values', 'magnitude', 'phase'):
                if key in entry:
                    entry[key] = [entry[key][pos] for pos in keep]
    except ValueError:
        scale_values, vectors = [], {}
    measurements = record.get('measurements') if isinstance(record.get('measurements'), dict) else {}
    check = record.get('independent_check') if isinstance(record.get('independent_check'), dict) else {}
    assumptions = record.get('assumptions') if isinstance(record.get('assumptions'), list) else []
    return jsonify(sim_id=record.get('sim_id', sim_id), graph_version=record.get('graph_version'),
        analysis=analysis, status=record.get('status'), measurements=measurements,
        independent_check=check, assumptions=assumptions,
        scale={'name': scale_name, 'unit': scale_unit, 'values': scale_values},
        vectors=vectors)


@app.post('/api/cases/<case_id>/answer')
def answer(case_id):
    with LOCK:
        data = request.get_json(silent=True) or {}
        c = load(case_id)
        if c['mode'] != 'live': raise ValueError('Answers apply to live cases only')
        result = answer_clarification(case_id, data.get('question_id'), data.get('answer'))
        start_resume(case_id)
        public = public_case(load(case_id))
        public['answer'] = result
        return jsonify(public), 202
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
            if c['mode']=='demo':
                if choice not in c['versions']: raise ValueError('Version not available')
                c['selected']=choice; return jsonify(save(c))
            report=c.get('report')
            if not isinstance(report, dict):
                raise ValueError('Select after a report exists')
            if choice=='original':
                c['selected']={'kind':'original','alternative_id':None,
                               'graph_version':report.get('graph_version')}
                return jsonify(save(c))
            record=_report_record(case_id, report)
            found=[alt for alt in record.get('alternatives') or []
                   if isinstance(alt, dict) and alt.get('id')==choice]
            if not found:
                raise ValueError('Version not available')
            c['selected']={'kind':'alternative','alternative_id':choice,
                           'graph_version':found[0].get('graph_version')}
            return jsonify(save(c))
        if action not in ('investigate','verify','continue'): abort(404)
        if not c['task']: raise ValueError('Describe what you want to learn or change first')
        if c['mode']=='demo': return jsonify(transition(c,action))
        if action=='verify':
            if c['status'] not in ('draft_ready','needs_human_review') \
                    or not isinstance(c.get('report'), dict):
                raise ValueError('Verify needs a submitted draft report first')
            start_verify(case_id)
            return jsonify(public_case(load(case_id))),202
        if c['status']=='running':
            raise JobConflict('an agent job is already running for this case')
        if action=='investigate':
            if c['status']!='new': raise ValueError('Analyze circuit starts new cases only')
            start_investigate(case_id)
            return jsonify(public_case(load(case_id))),202
        if c['status'] in ('verification_failed','verification_inconclusive'):
            count=c.get('correction_count') or 0
            limit=settings.limit('MAX_CORRECTION_RESUBMISSIONS', 3)
            if count+1>limit:
                c['status']='needs_human_review'
                c['pause_reason']=None
                save(c)
                return jsonify(error='Correction limit reached (%d rounds). '
                                     'This case needs human review; the draft '
                                     'was not verified.' % limit,
                               case=public_case(c)),400
            feedback=verification_feedback(case_id)
            c['correction_count']=count+1
            save(c)
            start_resume(case_id, feedback)
            return jsonify(public_case(load(case_id))),202
        if c['status']=='needs_input' and c.get('pending_question') is not None:
            raise ValueError('Answer the pending question first')
        if c['status'] not in ('paused','needs_input'):
            raise ValueError('Cannot continue from status %r' % (c['status'],))
        start_resume(case_id)
        return jsonify(public_case(load(case_id))),202
@app.post('/api/transcribe')
def transcribe():
    upload = request.files.get('audio')
    if not upload:
        raise ValueError('Choose an audio file')
    raw = upload.read(10 * 1024 * 1024 + 1)
    if len(raw) > 10 * 1024 * 1024:
        raise ValueError('Audio exceeds 10 MB')
    try:
        with wave.open(io.BytesIO(raw), 'rb') as wav:
            channels = wav.getnchannels()
            width = wav.getsampwidth()
            comptype = wav.getcomptype()
            frames = wav.getnframes()
            rate = wav.getframerate()
    except (wave.Error, EOFError, OSError) as exc:
        raise ValueError('Invalid WAV audio') from exc
    if comptype != 'NONE' or width != 2 or channels != 1:
        raise ValueError('Use WAV PCM 16-bit mono audio')
    if rate <= 0 or frames < 0:
        raise ValueError('Invalid WAV audio')
    if frames / rate > 120:
        raise ValueError('Audio exceeds 120 seconds')
    try:
        text = client.transcribe(wav_bytes=raw)
    except ConfigError:
        return jsonify(error='Voice transcription is not configured'), 502
    except (ModelServiceError, ModelResponseError) as exc:
        return jsonify(error='Transcription service problem: %s' % exc), 502
    return jsonify(text=text)

def _stream_origin_ok():
    """Local-only gate for the voice socket (WebSockets send no X-Draw2Verify).

    Accept only when the request host is loopback and the Origin header is
    http://127.0.0.1:<port> or http://localhost:<port> with this page's port.
    """
    host = request.host or ''
    if host.split(':')[0] not in ('127.0.0.1', 'localhost'):
        return False
    origin = request.headers.get('Origin') or ''
    try:
        parts = urlsplit(origin)
        port = parts.port
    except ValueError:
        return False
    if parts.scheme != 'http' or parts.hostname not in ('127.0.0.1', 'localhost'):
        return False
    host_port = host.rsplit(':', 1)[1] if ':' in host else ''
    return (host_port or '80') == (str(port) if port else '80')

def handle_voice_stream(ws):
    """Run one realtime session; factored out so tests can pass a fake socket."""
    if not _stream_origin_ok():
        try:
            ws.close()
        except Exception:
            pass
        return
    relay_voice_stream(ws)

@sock.route('/api/transcribe/stream')
def transcribe_stream(ws):
    handle_voice_stream(ws)

@app.get('/api/cases/<case_id>/snapshot')
def snapshot(case_id):
    c=load(case_id)
    payload=json.dumps({'note':'Developer snapshot only; not a final circuit export.','case':c},indent=2).encode()
    return send_file(io.BytesIO(payload),mimetype='application/json',as_attachment=True,download_name='developer-case-snapshot.json')
@app.get('/api/evaluation')
def evaluation(): return jsonify(status='not_implemented',cases=[],scores=None,note='No measured evaluation results yet.')
@app.post('/api/evaluation/run')
def run_evaluation(): raise FeatureNotImplemented('Implement runner and scorer in milestone 5; no scores have been measured.')
