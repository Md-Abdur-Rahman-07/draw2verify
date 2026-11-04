"""Local scaffold UI. Live agent runs execute in a background worker."""
import io, json, math, re, shutil, subprocess, sys, time, wave, zipfile
from threading import RLock
from urllib.parse import urlsplit
from flask_sock import Sock
from flask import Flask, request, jsonify, render_template, send_file, abort
from agent_kit.progress import create, save, load, list_cases, directory, answer_clarification, delete_case
from agent_kit import client, settings, transcriptions
from agent_kit.usage import cached_tokens_or_none
from agent_kit.images import image_name as _image_name, normalize_image
from agent_kit.errors import ConfigError, FeatureNotImplemented, ModelResponseError, ModelServiceError
from agent_kit.tools.context import ToolContext, ToolError
from agent_kit.voice_stream import relay_voice_stream
from verification import graph_compare
from agent.loop import verification_feedback
from evaluation import runner as eval_runner
from exports import package as export_package, parts_csv, schematic_pdf, sim_zip
from ui.jobs import start_investigate, start_resume, start_verify, recover_interrupted, is_active, any_active, get_executor, JobConflict
app = Flask(__name__, template_folder='templates', static_folder='static')
sock = Sock(app)
app.config['MAX_CONTENT_LENGTH'] = 12 * 1024 * 1024
LOCK = RLock()

EXAMPLES_DIR = settings.ROOT / 'examples' / 'cases'
EXAMPLE_SEED = {
    '5e2e16bf7eb24d03a747b0ed3c55a52f': 'D01',
    '4d5113b70ecc440d978d1e702086882f': 'D09',
}
_NO_API_KEY_MESSAGE = ('Live analysis needs a Meta Model API key. '
                       'Add MODEL_API_KEY to .env and restart the app. '
                       'You can still open the example cases and the '
                       'Evaluation page.')


def _api_key_configured():
    try:
        settings.api_key()
    except ConfigError:
        return False
    return True


def _require_api_key():
    if _api_key_configured():
        return None
    return jsonify(error='no_api_key',
                   message=_NO_API_KEY_MESSAGE), 400


def install_examples():
    """Copy shipped example cases into runtime once; mark them examples.

    Only the runtime copy is ever written; examples/ itself is never
    modified. Returns the installed case ids.
    """
    if not EXAMPLES_DIR.is_dir():
        return []
    installed = []
    for folder in sorted(EXAMPLES_DIR.iterdir()):
        if not folder.is_dir() or not (folder / 'case.json').is_file():
            continue
        if not re.fullmatch(r'[a-f0-9]{32}', folder.name):
            continue
        target = directory(folder.name)
        try:
            if not target.is_dir():
                shutil.copytree(folder, target)
            case = load(folder.name)
            if case.get('example') is not True:
                case['example'] = True
                (target / 'case.json').write_text(
                    json.dumps(case, indent=2), encoding='utf-8')
            installed.append(folder.name)
        except (OSError, ValueError):
            continue
    return installed


recover_interrupted()
transcriptions.prune_stale()
install_examples()

@app.before_request
def local_only():
    # Local development only; not a substitute for production authentication.
    if request.host.split(':')[0] not in ('127.0.0.1','localhost'):
        abort(403)
    if request.method in ('POST', 'DELETE') and request.headers.get('X-Draw2Verify') != 'local-ui':
        abort(403)

@app.errorhandler(FeatureNotImplemented)
def missing(error): return jsonify(error=str(error),status='not_implemented'),501
@app.errorhandler(ValueError)
def invalid(error): return jsonify(error=str(error)),400
@app.errorhandler(JobConflict)
def conflict(error): return jsonify(error=str(error)),409
@app.errorhandler(eval_runner.EvalConflict)
def eval_conflict(error): return jsonify(error=str(error)),409
@app.errorhandler(FileNotFoundError)
def absent(error): return jsonify(error='Case not found'),404
@app.errorhandler(413)
def large(error): return jsonify(error='Upload too large; maximum request is 12 MB.'),413

@app.get('/')
@app.get('/evaluation')
def index(): return render_template('index.html')
@app.get('/api/cases')
def cases():
    rows = list_cases()
    for row in rows:
        seed = EXAMPLE_SEED.get(row.get('id'))
        if seed is not None:
            row['example'] = True
            row['example_seed'] = seed
    return jsonify(rows)

def _transcription_ids(raw):
    if raw is None or raw == '':
        return []
    try:
        parsed = json.loads(raw)
    except ValueError:
        raise ValueError('transcription_ids must be a JSON list of ids')
    if not isinstance(parsed, list) or any(
            not isinstance(v, str) for v in parsed):
        raise ValueError('transcription_ids must be a JSON list of ids')
    return parsed

@app.post('/api/cases')
def new_case():
    task = request.form.get('task','').strip()[:10000]
    if request.form.get('start') == '1' and task:
        refused = _require_api_key()
        if refused:
            return refused
    upload = request.files.get('image')
    if not upload: raise ValueError('Choose a circuit image')
    raw = upload.read(10*1024*1024+1)
    normalized = normalize_image(raw)
    voice_ids = _transcription_ids(request.form.get('transcription_ids'))
    if voice_ids:
        transcriptions.validate_ids(voice_ids)
    c=create(task)
    name = _image_name(upload.filename)
    if name:
        c['image_name'] = name
        save(c)
    if voice_ids:
        transcriptions.attach_records(c, voice_ids)
    normalized.save(directory(c['id'])/'original.png')
    if request.form.get('start') == '1' and task:
        with LOCK:
            start_investigate(c['id'])
        return jsonify(public_case(load(c['id']))), 202
    return jsonify(c),201
@app.get('/api/cases/<case_id>')
def get_case(case_id): return jsonify(public_case(load(case_id)))
@app.delete('/api/cases/<case_id>')
def remove_case(case_id):
    with LOCK:
        c = load(case_id)
        if c.get('example') is True:
            return jsonify(error='example_read_only'), 400
        if is_active(case_id) or c.get('status') == 'running':
            raise JobConflict('cannot delete a case while a job is running')
        delete_case(case_id)
        return '', 204
@app.post('/api/cases/<case_id>/stop')
def stop_case(case_id):
    with LOCK:
        c = load(case_id)
        c['stop_requested'] = True
        save(c)
        return jsonify(public_case(load(case_id)))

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

def _verification_history(case_id):
    """One row per saved verification (oldest first); read-only."""
    try:
        folder = ToolContext(case_id).resolve('verification')
    except (ValueError, ToolError):
        return []
    if not folder.is_dir():
        return []
    records = []
    for path in folder.glob('v*.json'):
        try:
            number = int(path.stem[1:])
            record = json.loads(path.read_text(encoding='utf-8'))
        except (ValueError, OSError):
            continue
        if isinstance(record, dict):
            records.append((number, record))
    out = []
    for _, record in sorted(records):
        out.append({'id': record.get('id'),
                    'report_id': record.get('report_id'),
                    'overall': record.get('overall'),
                    'created_at': record.get('created_at')})
    return out


_VERIFY_CHECK_PURPOSES = {'image': 'blind image reading',
                           'claims': 'claims review'}
_VERIFY_PURPOSE_CHECKS = {'blind image reading': 'image',
                           'claims review': 'claims'}
_OTHER_ROW = 'Other / not itemized'
_REBUILT_NOTE = 'from saved verification records'


def _num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return value


def _saved_verification_records(case_id):
    """Saved verification/vN.json records, oldest first; read-only."""
    try:
        folder = ToolContext(case_id).resolve('verification')
    except (ValueError, ToolError):
        return []
    if not folder.is_dir():
        return []
    found = []
    for path in folder.glob('v*.json'):
        try:
            number = int(path.stem[1:])
            record = json.loads(path.read_text(encoding='utf-8'))
        except (ValueError, OSError):
            continue
        if isinstance(record, dict):
            found.append((number, record))
    return [record for _, record in sorted(found)]


def _submit_report_turns(case_id, turns):
    """Map report id -> submitting turn via saved call outputs (read-only)."""
    mapping = {}
    try:
        ctx = ToolContext(case_id)
    except (ValueError, ToolError):
        return mapping
    for t in turns:
        if t.get('tool') != 'submit_report' or not t.get('ok'):
            continue
        call_id = t.get('call_id')
        if not isinstance(call_id, str) or not call_id:
            continue
        try:
            output = json.loads(ctx.resolve(
                'calls', call_id + '.json').read_text(encoding='utf-8'))
        except (OSError, ValueError, ToolError):
            continue
        result = output.get('result') if isinstance(output, dict) else None
        report_id = result.get('report_id') if isinstance(result, dict) else None
        if (isinstance(report_id, str) and report_id
                and t.get('turn') is not None):
            mapping.setdefault(report_id, t['turn'])
    return mapping


def _merge_rebuilt_calls(calls, rebuilt):
    """Insert rebuilt calls after their report's submit turn (time order).

    Base calls keep their relative order (voice first, then agent turns,
    then any stored verification calls); each rebuilt entry sorts right
    after the submit_report turn for its record's report_id. Entries with
    no determinable anchor go last, oldest record first.
    """
    keyed = []
    agent_pos = 0
    for seq, m in enumerate(calls):
        if m.get('purpose') == transcriptions.VOICE_PURPOSE:
            keyed.append(((-1, 0, 0, seq), m))
        elif m.get('purpose') in _VERIFY_PURPOSE_CHECKS:
            keyed.append(((float('inf'), 0, 0, seq), m))
        else:
            agent_pos += 1
            keyed.append(((agent_pos, 0, 0, seq), m))
    for pos, entry in enumerate(rebuilt):
        anchor = entry.pop('anchor')
        record_no = entry.pop('record_no')
        if anchor is None:
            key = (float('inf'), 2, record_no, pos)
        else:
            key = (anchor, 1, record_no, pos)
        keyed.append((key, entry))
    keyed.sort(key=lambda item: item[0])
    return [m for _, m in keyed]


def _backfill_usage_books(case_id, public):
    """Complete usage_by_model/model_calls for the UI; never writes files.

    Old cases lack usage_by_model/model_calls: agent rows come from turns
    and verification rows (inserted after their report's submit turn)
    from saved verification records (skipping reused
    readings, which never entered the books). Rebuilt verification rows
    carry a note. Every call gets result ok/failed. Any remaining gap
    versus usage_total is shown as "Other / not itemized", never hidden.
    Cached input tokens are recovered from stored usage details where
    present (old tallies predate them and show as unknown).
    """
    total = public.get('usage_total')
    if not isinstance(total, dict):
        return
    total = dict(total)
    public['usage_total'] = total
    records = _saved_verification_records(case_id)
    turns = [t for t in (public.get('turns') or []) if isinstance(t, dict)]
    stored_by = public.get('usage_by_model')
    if isinstance(stored_by, dict) and stored_by:
        by_model = {k: dict(v) for k, v in stored_by.items()
                    if isinstance(v, dict)}
    else:
        by_model = {}
        for t in turns:
            entry = by_model.setdefault(
                t.get('model') or 'unknown',
                {'calls': 0, 'input_tokens': 0, 'output_tokens': 0,
                 'total_tokens': 0, 'duration_s': 0.0})
            usage = t.get('usage') if isinstance(t.get('usage'), dict) else {}
            for field in ('input_tokens', 'output_tokens', 'total_tokens'):
                entry[field] += _num(usage.get(field))
            found = cached_tokens_or_none(usage)
            if found is not None:
                entry['cached_input_tokens'] = _num(
                    entry.get('cached_input_tokens')) + found
            entry['calls'] += 1
            entry['duration_s'] += _num(t.get('duration_s'))
    stored_calls = public.get('model_calls')
    if isinstance(stored_calls, list) and stored_calls:
        calls = [dict(m) for m in stored_calls if isinstance(m, dict)]
        for m in calls:
            if m.get('cached_input_tokens') is None:
                found = cached_tokens_or_none(m.get('usage'))
                if found is not None:
                    m['cached_input_tokens'] = found
    else:
        calls = []
        for t in turns:
            usage = t.get('usage') if isinstance(t.get('usage'), dict) else {}
            calls.append({'n': t.get('turn'),
                          'model': t.get('model') or 'unknown',
                          'purpose': t.get('tool') or 'no tool call',
                          'usage': dict(usage),
                          'cached_input_tokens':
                          cached_tokens_or_none(usage),
                          'duration_s': _num(t.get('duration_s')),
                          'request_id': t.get('request_id')})
    known_requests = {m.get('request_id') for m in calls if m.get('request_id')}
    report_turn = _submit_report_turns(case_id, turns)
    rebuilt = []
    for record_no, record in enumerate(records):
        entries = record.get('model_calls')
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict) or entry.get('reused'):
                continue
            usage = entry.get('usage')
            if not isinstance(usage, dict):
                continue
            model = entry.get('model') or 'unknown'
            request_id = entry.get('request_id')
            if model in by_model and (not request_id
                                      or request_id in known_requests):
                continue
            check_id = entry.get('check_id')
            rebuilt.append({'model': model,
                            'purpose': _VERIFY_CHECK_PURPOSES.get(
                                check_id, check_id or 'verification'),
                            'usage': dict(usage),
                            'cached_input_tokens':
                            cached_tokens_or_none(usage),
                            'duration_s': _num(entry.get('duration_s')),
                            'request_id': request_id,
                            'created_at': record.get('created_at'),
                            'record_no': record_no,
                            'anchor': report_turn.get(
                                record.get('report_id')),
                            'note': _REBUILT_NOTE})
            if request_id:
                known_requests.add(request_id)
            row = by_model.setdefault(
                model, {'calls': 0, 'input_tokens': 0, 'output_tokens': 0,
                        'total_tokens': 0, 'duration_s': 0.0})
            row['note'] = _REBUILT_NOTE
            for field in ('input_tokens', 'output_tokens', 'total_tokens'):
                row[field] += _num(usage.get(field))
            found = cached_tokens_or_none(usage)
            if found is not None:
                row['cached_input_tokens'] = _num(
                    row.get('cached_input_tokens')) + found
            row['calls'] += 1
            row['duration_s'] += _num(entry.get('duration_s'))
    verdicts = {}
    latest_checks = {}
    for record in records:
        checks = {}
        for check in (record.get('checks') or []):
            if isinstance(check, dict) and check.get('check_id'):
                checks[check['check_id']] = check.get('status')
        for entry in (record.get('model_calls') or []):
            if (isinstance(entry, dict) and entry.get('request_id')
                    and entry.get('check_id') in checks):
                verdicts[entry['request_id']] = checks[entry['check_id']]
        latest_checks = checks
    if rebuilt:
        calls = _merge_rebuilt_calls(calls, rebuilt)
    ordered_turns = sorted(turns, key=lambda t: t.get('turn') or 0)
    agent_index = 0
    for m in calls:
        if m.get('purpose') == transcriptions.VOICE_PURPOSE:
            m.setdefault('result', 'ok')
        elif m.get('purpose') in _VERIFY_PURPOSE_CHECKS:
            status = verdicts.get(m.get('request_id'))
            if status is None:
                status = latest_checks.get(
                    _VERIFY_PURPOSE_CHECKS[m['purpose']])
            m['result'] = 'failed' if status == 'fail' else 'ok'
        else:
            if agent_index < len(ordered_turns):
                m['result'] = ('ok' if ordered_turns[agent_index].get('ok')
                               else 'failed')
            else:
                m.setdefault('result', 'ok')
            agent_index += 1
    if rebuilt:
        for pos, m in enumerate(calls, 1):
            m['n'] = pos
    if total.get('cached_input_tokens') is None:
        present = [e['cached_input_tokens'] for e in by_model.values()
                   if isinstance(e.get('cached_input_tokens'), (int, float))
                   and not isinstance(e.get('cached_input_tokens'), bool)]
        if present:
            total['cached_input_tokens'] = sum(present)
    gaps = {}
    for field in ('input_tokens', 'output_tokens', 'total_tokens',
                  'cached_input_tokens'):
        gaps[field] = _num(total.get(field)) - sum(
            _num(e.get(field)) for e in by_model.values())
    gaps['duration_s'] = _num(total.get('duration_s')) - sum(
        _num(e.get('duration_s')) for e in by_model.values())
    if abs(gaps['duration_s']) < 1e-9:
        gaps['duration_s'] = 0
    gap_calls = int(_num(total.get('turns'))) - sum(
        int(_num(e.get('calls'))) for e in by_model.values())
    if any(gaps.values()) or gap_calls:
        by_model[_OTHER_ROW] = {
            'calls': gap_calls, 'input_tokens': gaps['input_tokens'],
            'output_tokens': gaps['output_tokens'],
            'total_tokens': gaps['total_tokens'],
            'cached_input_tokens': gaps['cached_input_tokens'],
            'duration_s': gaps['duration_s']}
    public['usage_by_model'] = by_model
    public['model_calls'] = calls


def public_case(case):
    """Case JSON safe for the browser: no file paths, no conversation, no image data."""
    public = dict(case)
    seed = EXAMPLE_SEED.get(case.get('id'))
    if seed is not None:
        public['example'] = True
        public['example_seed'] = seed
    public['job_active'] = is_active(case['id'])
    public['verification_history'] = _verification_history(case['id'])
    _backfill_usage_books(case['id'], public)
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
_EVIDENCE_ID = re.compile(r'\AE[0-9]+\Z')
_SHA256 = re.compile(r'\A[0-9a-f]{64}\Z')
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


def _user_answered_ids(case_id, graph):
    """Component ids with user answers (cited or listed)."""
    found = set()
    try:
        ctx = ToolContext(case_id)
    except (ValueError, ToolError):
        return found
    graph_ids = {entry.get('id')
                 for entry in graph.get('components') or []
                 if isinstance(entry, dict)}
    for entry in graph.get('components') or []:
        if not isinstance(entry, dict):
            continue
        for eid in entry.get('evidence_ids') or []:
            if not isinstance(eid, str):
                continue
            try:
                data = json.loads(ctx.resolve(
                    'evidence', eid + '.json').read_text(encoding='utf-8'))
            except (ValueError, OSError, ToolError):
                continue
            if isinstance(data, dict) and data.get('kind') == 'user_answer':
                found.add(entry.get('id'))
    evidence_dir = ctx.case_dir / 'evidence'
    if evidence_dir.is_dir():
        for path in sorted(evidence_dir.glob('*.json')):
            try:
                data = json.loads(path.read_text(encoding='utf-8'))
            except (ValueError, OSError):
                continue
            if not isinstance(data, dict):
                continue
            if data.get('kind') != 'user_answer':
                continue
            for cid in data.get('component_ids') or []:
                if isinstance(cid, str) and cid in graph_ids:
                    found.add(cid)
    return found


def _blind_comparison(case_id, graph, reading, image_check):
    """Structured comparison, recomputed read-only when inputs allow it."""
    status = image_check.get('status')
    if isinstance(graph, dict):
        try:
            result = graph_compare.compare(
                graph, reading, _user_answered_ids(case_id, graph))
        except Exception:
            result = None
        if isinstance(result, dict) and not result.get('search_exceeded'):
            return {
                'match': bool(result.get('match')),
                'differences': [
                    {'location': item.get('location'),
                     'kind': item.get('kind'),
                     'message': item.get('message'),
                     'requested_action': item.get('requested_action')}
                    for item in (result.get('differences') or [])
                    if isinstance(item, dict)],
                'notes': [note for note in (result.get('notes') or [])
                          if isinstance(note, str)],
            }
    issues = [item for item in (image_check.get('issues') or [])
              if isinstance(item, dict)]
    return {
        'match': status == 'pass',
        'differences': [
            {'location': item.get('location'), 'kind': None,
             'message': item.get('message'),
             'requested_action': item.get('requested_action')}
            for item in issues],
        'notes': [note for note in (image_check.get('notes') or [])
                  if isinstance(note, str)],
    }


@app.get('/api/cases/<case_id>/blind-reading')
def blind_reading(case_id):
    """Blind second reading plus its comparison (read-only, no model call)."""
    load(case_id)
    try:
        ctx = ToolContext(case_id)
        blob = json.loads(ctx.resolve(
            'verification', 'blind_reading.json').read_text(
                encoding='utf-8'))
    except (ValueError, OSError, ToolError):
        blob = None
    reading = blob.get('reading') if isinstance(blob, dict) else None
    if not isinstance(reading, dict) or not isinstance(
            reading.get('components'), list):
        return jsonify(available=False,
                       error='No blind reading for this case'), 404
    records = _saved_verification_records(case_id)
    record = records[-1] if records else {}
    image_check = {}
    for check in record.get('checks') or []:
        if isinstance(check, dict) and check.get('check_id') == 'image':
            image_check = check
            break
    model_call = image_check.get('model_call')
    if not isinstance(model_call, dict):
        model_call = {}
    graph = None
    version = None
    report_id = record.get('report_id')
    if isinstance(report_id, str):
        try:
            report = json.loads(ctx.resolve(
                'reports', report_id + '.json').read_text(encoding='utf-8'))
        except (ValueError, OSError, ToolError):
            report = None
        if isinstance(report, dict):
            original = report.get('original')
            if not isinstance(original, dict):
                original = {}
            if isinstance(original.get('graph_version'), int):
                version = original.get('graph_version')
                try:
                    graph = json.loads(ctx.resolve(
                        'graphs', 'v%d.json' % version).read_text(
                            encoding='utf-8'))
                except (ValueError, OSError, ToolError):
                    graph = None
                if not isinstance(graph, dict):
                    graph = None
    nodes = reading.get('nodes')
    return jsonify(
        available=True,
        model=model_call.get('model') or blob.get('model'),
        request_id=model_call.get('request_id') or blob.get('request_id'),
        reused=bool(model_call.get('reused')),
        reading={
            'components': reading.get('components'),
            'nodes': nodes if isinstance(nodes, list) else [],
            'ground_node': reading.get('ground_node'),
            'uncertainties': [text for text in
                              (reading.get('uncertainties') or [])
                              if isinstance(text, str)],
        },
        compared_graph_version=version,
        comparison=_blind_comparison(case_id, graph, reading, image_check),
        image_check_status=image_check.get('status'))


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


@app.get('/api/cases/<case_id>/evidence/<eid>')
def evidence_detail(case_id, eid):
    if not _EVIDENCE_ID.match(eid or ''):
        raise ValueError('Invalid evidence ID')
    load(case_id)
    ctx = ToolContext(case_id)
    path = ctx.resolve('evidence', eid + '.json')
    if not path.is_file():
        return jsonify(error='Unknown evidence'), 404
    try:
        record = json.loads(path.read_text(encoding='utf-8'))
    except ValueError:
        return jsonify(error='Unknown evidence'), 404
    if not isinstance(record, dict):
        return jsonify(error='Unknown evidence'), 404
    question = record.get('question')
    if not isinstance(question, str):
        question = None
    uncertainty = record.get('uncertainty')
    if uncertainty is not None and not isinstance(uncertainty, str):
        uncertainty = None
    has_crop = False
    sha = record.get('crop_sha256')
    if isinstance(sha, str) and _SHA256.match(sha):
        try:
            crop_path = ctx.resolve('evidence', 'crops', sha + '.png')
        except ToolError:
            crop_path = None
        if crop_path is not None and crop_path.is_file():
            has_crop = True
    return jsonify(id=record.get('id', eid), kind=record.get('kind'),
                   observation=record.get('observation'),
                   confidence=record.get('confidence'),
                   uncertainty=uncertainty, question=question,
                   has_crop=has_crop)


@app.get('/api/cases/<case_id>/evidence/<eid>/crop')
def evidence_crop(case_id, eid):
    if not _EVIDENCE_ID.match(eid or ''):
        raise ValueError('Invalid evidence ID')
    load(case_id)
    ctx = ToolContext(case_id)
    path = ctx.resolve('evidence', eid + '.json')
    if not path.is_file():
        return jsonify(error='Unknown evidence'), 404
    try:
        record = json.loads(path.read_text(encoding='utf-8'))
    except ValueError:
        return jsonify(error='Unknown evidence'), 404
    if not isinstance(record, dict):
        return jsonify(error='Unknown evidence'), 404
    sha = record.get('crop_sha256')
    if not isinstance(sha, str) or not _SHA256.match(sha):
        return jsonify(error='No crop image for this evidence'), 404
    try:
        crop_path = ctx.resolve('evidence', 'crops', sha + '.png')
    except ToolError:
        return jsonify(error='No crop image for this evidence'), 404
    if not crop_path.is_file():
        return jsonify(error='No crop image for this evidence'), 404
    return send_file(crop_path, mimetype='image/png')


@app.post('/api/cases/<case_id>/answer')
def answer(case_id):
    with LOCK:
        data = request.get_json(silent=True) or {}
        c = load(case_id)
        if c.get('example') is True:
            return jsonify(error='example_read_only'), 400
        refused = _require_api_key()
        if refused:
            return refused
        if c['mode'] != 'live': raise ValueError('Answers apply to live cases only')
        result = answer_clarification(case_id, data.get('question_id'), data.get('answer'))
        start_resume(case_id)
        public = public_case(load(case_id))
        public['answer'] = result
        return jsonify(public), 202
@app.get('/api/cases/<case_id>/image')
def get_image(case_id): return send_file(directory(case_id)/'original.png')
_EXPORT_FILES = {'schematic.pdf': ('schematic', 'pdf', 'application/pdf'),
                 'parts.csv': ('parts', 'csv', 'text/csv'),
                 'simulation.zip': ('simulation', 'zip', 'application/zip')}
@app.get('/api/cases/<case_id>/export/<name>')
def export_file(case_id, name):
    if name not in _EXPORT_FILES and name != 'all.zip':
        abort(404)
    load(case_id)
    bundle = export_package.resolve_export(case_id)
    if name == 'all.zip':
        files = export_package.build_package(
            case_id, bundle['case'].get('selected'))['files']
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as archive:
            for fname, data in files.items():
                archive.writestr(fname, data)
        return send_file(
            io.BytesIO(buf.getvalue()), mimetype='application/zip',
            as_attachment=True, download_name=export_package.export_filename(
                bundle, 'all', 'zip'))
    kind, extension, mimetype = _EXPORT_FILES[name]
    builders = {'schematic': schematic_pdf.build, 'parts': parts_csv.build,
                'simulation': sim_zip.build}
    return send_file(
        io.BytesIO(builders[kind](bundle)), mimetype=mimetype,
        as_attachment=True, download_name=export_package.export_filename(
            bundle, kind, extension))
@app.post('/api/cases/<case_id>/task')
def task(case_id):
    with LOCK:
        c=load(case_id)
        if c['status'] not in ('new','needs_input','needs_question'): raise ValueError('Create a new case to change a started task')
        c['task']=(request.get_json() or {}).get('task','').strip()[:10000]
        c['status']='new' if c['task'] else 'needs_input'
        return jsonify(save(c))
@app.post('/api/cases/<case_id>/<action>')
def act(case_id,action):
    with LOCK:
        c=load(case_id)
        if action=='select':
            choice=(request.get_json() or {}).get('selected')
            report=c.get('report')
            if not isinstance(report, dict):
                raise ValueError('Select after a report exists')
            if choice=='original':
                c['selected']={'kind':'original','alternative_id':None,
                               'graph_version':report.get('graph_version')}
                return jsonify(public_case(save(c)))
            record=_report_record(case_id, report)
            found=[alt for alt in record.get('alternatives') or []
                   if isinstance(alt, dict) and alt.get('id')==choice]
            if not found:
                raise ValueError('Version not available')
            c['selected']={'kind':'alternative','alternative_id':choice,
                           'graph_version':found[0].get('graph_version')}
            return jsonify(public_case(save(c)))
        if action not in ('investigate','verify','continue'): abort(404)
        if c.get('example') is True:
            return jsonify(error='example_read_only'), 400
        refused = _require_api_key()
        if refused:
            return refused
        if not c['task']: raise ValueError('Describe what you want to learn or change first')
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
    refused = _require_api_key()
    if refused:
        return refused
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
        started = time.monotonic()
        result = client.transcribe(wav_bytes=raw)
    except ConfigError:
        return jsonify(error='Voice transcription is not configured'), 502
    except (ModelServiceError, ModelResponseError) as exc:
        return jsonify(error='Transcription service problem: %s' % exc), 502
    usage = getattr(result, 'usage', None)
    if not isinstance(usage, dict) or not usage:
        usage = None
    else:
        usage = {key: usage.get(key) for key in
                 ('input_tokens', 'output_tokens', 'total_tokens')}
    try:
        record = transcriptions.save_record(
            model=settings.model('transcribe'), mode='upload',
            audio_seconds=frames / rate,
            duration_s=time.monotonic() - started, usage=usage)
        transcription_id = record['id']
    except (OSError, ConfigError):
        transcription_id = None
    return jsonify(text=str(result), transcription_id=transcription_id)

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
    if not _api_key_configured():
        try:
            ws.send(json.dumps({'type': 'error', 'code': 'no_api_key',
                                'message': _NO_API_KEY_MESSAGE}))
        except Exception:
            pass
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
def evaluation():
    runs = eval_runner.list_runs()
    active = eval_runner.active_run()
    for run in runs:
        run['scores'] = _scores_flag(run.get('run_id'))
        for row in run.get('case_rows') or []:
            if isinstance(row, dict):
                row['live_case_exists'] = _live_case_exists(
                    row.get('live_case_id'))
                if row.get('live_case_exists'):
                    row['live_status'] = _live_case_status(
                        row.get('live_case_id'))
                if row.get('clarification_asked'):
                    row['clarification'] = _row_clarification(
                        run.get('run_id'), row.get('case_id'))
                    if row.get('live_case_exists'):
                        row['live_case_status'] = _live_case_status(
                            row.get('live_case_id'))
        if run.get('run_id') == active and isinstance(
                run.get('progress'), dict):
            live_id = _current_live_case_id(run)
            if live_id:
                run['progress']['live_case_id'] = live_id
    return jsonify(scores=None, note='Not scored yet',
                   active=active, runs=runs)


def _current_live_case_id(run):
    """Live case id of the run's current case, or None (fail open)."""
    progress_data = run.get('progress')
    if not isinstance(progress_data, dict):
        return None
    cid = progress_data.get('case_id')
    if not cid:
        return None
    try:
        cases = list_cases()
    except (ValueError, OSError):
        return None
    if not isinstance(cases, list):
        return None
    for case in cases:
        if not isinstance(case, dict):
            continue
        tag = case.get('evaluation')
        if (isinstance(tag, dict)
                and tag.get('run_id') == run.get('run_id')
                and tag.get('case_id') == cid):
            live_id = case.get('id')
            return live_id if isinstance(live_id, str) else None
    return None


def _live_case_exists(live_id):
    if not isinstance(live_id, str):
        return False
    try:
        return (directory(live_id) / 'case.json').is_file()
    except (ValueError, OSError):
        return False


_CASE_FILE = re.compile(r'\A[A-Za-z0-9][A-Za-z0-9_.-]*\Z')


def _row_clarification(run_id, case_id):
    """Clarification {question_id, question} from the stored record.

    Read-only; None when anything is missing or invalid (fail open).
    """
    if not isinstance(case_id, str) or not _CASE_FILE.match(case_id):
        return None
    try:
        run_dir = _score_path(run_id)
        target = (run_dir / 'cases' / ('%s.json' % case_id)).resolve()
        target.relative_to((run_dir / 'cases').resolve())
        record = json.loads(target.read_text(encoding='utf-8'))
    except (ValueError, OSError):
        return None
    if not isinstance(record, dict):
        return None
    found = record.get('clarification')
    if not isinstance(found, dict):
        return None
    question = found.get('question')
    return {'question_id': found.get('question_id'),
            'question': question if isinstance(question, str) else None}


def _live_case_status(live_id):
    """Status string of a live case, or None (fail open)."""
    if not isinstance(live_id, str):
        return None
    try:
        case = load(live_id)
    except (ValueError, OSError):
        return None
    if not isinstance(case, dict):
        return None
    status = case.get('status')
    return status if isinstance(status, str) else None


_SEED_CASE_ID = re.compile(r'\A[DEW]\d{2}\Z')
_SEED_IMAGE_TYPES = {'.png': 'image/png', '.jpg': 'image/jpeg',
                     '.jpeg': 'image/jpeg', '.webp': 'image/webp'}


def _sniff_image_type(path):
    try:
        with open(path, 'rb') as handle:
            magic = handle.read(12)
    except OSError:
        return None
    if magic.startswith(b'\x89PNG'):
        return 'image/png'
    if magic.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if magic.startswith(b'RIFF') and magic[8:12] == b'WEBP':
        return 'image/webp'
    return None


def _seed_manifest():
    try:
        data = json.loads(eval_runner.MANIFEST.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


@app.get('/api/evaluation/seed-image/<case_id>')
def seed_image(case_id):
    if not isinstance(case_id, str) or not _SEED_CASE_ID.match(case_id):
        return jsonify(error='Unknown seed case'), 404
    image = None
    for entry in (_seed_manifest().get('cases') or []):
        if isinstance(entry, dict) and entry.get('id') == case_id:
            image = entry.get('image')
            break
    if not isinstance(image, str) or not image:
        return jsonify(error='Unknown seed case'), 404
    base = eval_runner.MANIFEST.parent.resolve()
    try:
        target = (base / image).resolve()
        target.relative_to((base / 'images').resolve())
    except (ValueError, OSError):
        return jsonify(error='Unknown seed case'), 404
    if target.suffix.lower() not in _SEED_IMAGE_TYPES \
            or not target.is_file():
        return jsonify(error='Unknown seed case'), 404
    mimetype = _sniff_image_type(target) \
        or _SEED_IMAGE_TYPES[target.suffix.lower()]
    return send_file(target, mimetype=mimetype)


_RUN_ID = re.compile(r'\A[A-Za-z0-9][A-Za-z0-9_.-]*\Z')


def _scores_flag(run_id):
    if not isinstance(run_id, str) or not _RUN_ID.match(run_id):
        return None
    try:
        scores = json.loads((eval_runner.RESULTS / run_id / 'scores.json'
                             ).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(scores, dict) or scores.get('run_id') != run_id:
        return None
    return {'scored': bool(scores.get('scored')),
            'reason': scores.get('reason')}


def _score_path(run_id):
    if not isinstance(run_id, str) or not _RUN_ID.match(run_id):
        raise ValueError('Invalid run ID')
    base = eval_runner.RESULTS.resolve()
    target = (eval_runner.RESULTS / run_id).resolve()
    if target.parent != base:
        raise ValueError('Invalid run ID')
    return target
@app.post('/api/evaluation/run')
def run_evaluation():
    with LOCK:
        refused = _require_api_key()
        if refused:
            return refused
        data = request.get_json(silent=True) or {}
        if not isinstance(data, dict):
            raise ValueError('Run options must be a JSON object')
        if eval_runner.active_run() is not None or any_active():
            raise eval_runner.EvalConflict('another evaluation or analysis job is already running')
        case_ids = data.get('case_ids')
        if case_ids is not None and not isinstance(case_ids, list):
            raise ValueError('case_ids must be a list of seed case ids')
        run, _, _ = eval_runner.prepare_run(
            split=data.get('split'), case_ids=case_ids,
            max_cases=data.get('max_cases'),
            max_tokens=data.get('max_tokens'))
        get_executor().submit(eval_runner.execute_run, run['run_id'])
        return jsonify(run), 202


@app.post('/api/evaluation/stop')
def stop_evaluation():
    with LOCK:
        active = eval_runner.active_run()
        if active is None:
            raise ValueError('No evaluation run is active')
        target = _score_path(active)
        run_path = target / 'run.json'
        try:
            run = json.loads(run_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            raise ValueError('Unknown run')
        if not isinstance(run, dict):
            raise ValueError('Unknown run')
        run['stop_requested'] = True
        eval_runner._atomic_write_json(run_path, run)
        return jsonify(run)


@app.get('/api/evaluation/runs/<run_id>/scores')
def evaluation_scores(run_id):
    path = _score_path(run_id) / 'scores.json'
    if not path.is_file():
        return jsonify(error='Run has not been scored yet'), 404
    try:
        scores = json.loads(path.read_text(encoding='utf-8'))
    except ValueError:
        return jsonify(error='Score file is corrupt'), 502
    if not isinstance(scores, dict):
        return jsonify(error='Score file is corrupt'), 502
    return jsonify(scores)


@app.post('/api/evaluation/runs/<run_id>/score')
def score_run(run_id):
    with LOCK:
        target = _score_path(run_id)
        if eval_runner.active_run() is not None or any_active():
            raise eval_runner.EvalConflict(
                'finish the active job before scoring')
        try:
            run = json.loads((target / 'run.json').read_text(
                encoding='utf-8'))
        except (OSError, ValueError):
            raise ValueError('Unknown run')
        if not isinstance(run, dict) or not run.get('finished_at'):
            raise ValueError('Score only after the run is finished')
        try:
            proc = subprocess.run(
                [sys.executable, '-m', 'evaluation.scorer', run_id],
                cwd=str(settings.ROOT), capture_output=True, text=True,
                timeout=300)
        except subprocess.TimeoutExpired:
            return jsonify(error='Scorer timed out'), 502
        if proc.returncode != 0:
            tail = (proc.stderr or proc.stdout or '').strip()[-300:]
            return jsonify(error='Scorer failed: %s'
                                 % (tail or 'unknown error')), 502
        return jsonify(_scores_flag(run_id) or {'scored': False}), 200
