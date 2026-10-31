"""Working local case persistence. No model messages or secrets are exposed by this module."""
import json, os, re, uuid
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
        extra={'question_id': question_id, 'question': pending.get('question')})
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
            rows.append({k:c[k] for k in ('id','mode','status','task','updated_at')})
        except (ValueError,KeyError,OSError): continue
    return sorted(rows,key=lambda c:c['updated_at'],reverse=True)
