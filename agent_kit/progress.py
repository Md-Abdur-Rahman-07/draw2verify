"""Working local case persistence. No model messages or secrets are exposed by this module."""
import json, os, re, shutil, uuid
from datetime import datetime, timezone
from pathlib import Path
from agent_kit.settings import ROOT
RUNS = ROOT / 'runtime' / 'runs'
def now(): return datetime.now(timezone.utc).isoformat()
def directory(case_id):
    if not re.fullmatch(r'[a-f0-9]{32}', case_id):
        raise ValueError('Invalid case ID')
    return RUNS / case_id

def save(case):
    folder = directory(case['id']); folder.mkdir(parents=True, exist_ok=True)
    case['updated_at'] = now()
    tmp = folder / (uuid.uuid4().hex + '.tmp')
    tmp.write_text(json.dumps(case, indent=2), encoding='utf-8')
    os.replace(tmp, folder / 'case.json')
    return case

def create(task='', mode='live', scenario='proposal'):
    return save(dict(id=uuid.uuid4().hex, mode=mode, scenario=scenario,
        task=task, status='new' if task.strip() else 'needs_input', created_at=now(),
        events=[], checklist=[], findings=[], verification=None, versions=[],
        selected={'kind': 'original', 'alternative_id': None,
                  'graph_version': None}, revision=0, correction_count=0,
        pending_question=None,
        current_version=None, stale_versions=[], question_counter=0))

def load(case_id):
    return json.loads((directory(case_id) / 'case.json').read_text(encoding='utf-8'))


def delete_case(case_id):
    """Delete one case folder and nothing else.

    The id is validated by directory(); the resolved target must sit
    directly inside runtime/runs/, so nothing outside one case folder
    can ever be removed.
    """
    folder = directory(case_id)
    base = RUNS.resolve()
    target = folder.resolve()
    if target.parent != base:
        raise ValueError('Invalid case ID')
    if not target.is_dir():
        raise FileNotFoundError('Case not found')
    shutil.rmtree(target)
    return True


def _num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return value

def record_model_call(case, *, model, purpose, usage, duration_s, request_id):
    """Append one model call to usage_total, usage_by_model and model_calls.

    Single hook used by the agent loop (purpose = tool name or
    "no tool call") and verification (purpose = check purpose) so the
    three tallies always agree. Cached input tokens come from
    usage.input_tokens_details.cached_tokens (0 when not reported).
    """
    from agent_kit.usage import cached_tokens
    usage = usage if isinstance(usage, dict) else {}
    cached = cached_tokens(usage)
    total = case.setdefault('usage_total', {'input_tokens': 0,
                                            'output_tokens': 0,
                                            'total_tokens': 0,
                                            'cached_input_tokens': 0,
                                            'turns': 0,
                                            'duration_s': 0.0})
    for key in ('input_tokens', 'output_tokens', 'total_tokens'):
        total[key] = _num(total.get(key)) + _num(usage.get(key))
    total['cached_input_tokens'] = _num(total.get('cached_input_tokens')) \
        + cached
    total['turns'] = _num(total.get('turns')) + 1
    total['duration_s'] = _num(total.get('duration_s')) + _num(duration_s)
    name = model if isinstance(model, str) and model else 'unknown'
    by_model = case.setdefault('usage_by_model', {})
    entry = by_model.setdefault(name, {'calls': 0, 'input_tokens': 0,
                                       'output_tokens': 0, 'total_tokens': 0,
                                       'cached_input_tokens': 0,
                                       'duration_s': 0.0})
    for key in ('input_tokens', 'output_tokens', 'total_tokens'):
        entry[key] = _num(entry.get(key)) + _num(usage.get(key))
    entry['cached_input_tokens'] = _num(entry.get('cached_input_tokens')) \
        + cached
    entry['calls'] = _num(entry.get('calls')) + 1
    entry['duration_s'] = _num(entry.get('duration_s')) + _num(duration_s)
    calls = case.setdefault('model_calls', [])
    calls.append({'n': len(calls) + 1, 'model': name, 'purpose': purpose,
                  'usage': dict(usage), 'cached_input_tokens': cached,
                  'duration_s': _num(duration_s), 'request_id': request_id,
                  'created_at': now()})
    return case

def answer_clarification(case_id, question_id, answer):
    """Store a user answer as user_answer evidence and clear the question.

    Does not resume anything: status and loop control stay untouched.
    """
    from agent_kit.tools.context import ToolContext, write_evidence
    case = load(case_id)
    pending = case.get('pending_question')
    if not pending or pending.get('id') != question_id:
        raise ValueError('No matching pending question')
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError('Answer must be non-empty text')
    ctx = ToolContext(case_id)
    evidence_id, sha256 = write_evidence(
        ctx.case_dir, kind='user_answer', source_image='original', region=None,
        observation=answer, confidence='high', uncertainty=None,
        extra={'question_id': question_id, 'question': pending.get('question'),
              'component_ids': pending.get('component_ids')})
    case['pending_question'] = None
    case['last_answer'] = {'question_id': question_id, 'evidence_id': evidence_id,
                           'answer': answer, 'created_at': now()}
    save(case)
    ctx.log_event(tool='answer_clarification', call_id=None,
                  arguments={'question_id': question_id},
                  result={'evidence_id': evidence_id}, ok=True)
    return {'question_id': question_id, 'evidence_id': evidence_id, 'sha256': sha256}

def list_cases():
    if not RUNS.exists(): return []
    rows=[]
    for path in RUNS.glob('*/case.json'):
        try:
            c=json.loads(path.read_text(encoding='utf-8'))
            info = c.get('evaluation')
            summary = ({k: info.get(k) for k in ('run_id', 'case_id', 'split')}
                       if isinstance(info, dict) else None)
            rows.append({**{k:c[k] for k in ('id','mode','status','task','updated_at')},
                           'image_name': c.get('image_name'),
                           'evaluation': summary})
        except (ValueError,KeyError,OSError): continue
    return sorted(rows,key=lambda c:c['updated_at'],reverse=True)
