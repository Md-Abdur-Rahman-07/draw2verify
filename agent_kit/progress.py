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
        selected='original', revision=0, correction_count=0))

def load(case_id):
    return json.loads((directory(case_id) / 'case.json').read_text(encoding='utf-8'))

def list_cases():
    if not RUNS.exists(): return []
    rows=[]
    for path in RUNS.glob('*/case.json'):
        try:
            c=json.loads(path.read_text(encoding='utf-8'))
            rows.append({k:c[k] for k in ('id','mode','status','task','updated_at')})
        except (ValueError,KeyError,OSError): continue
    return sorted(rows,key=lambda c:c['updated_at'],reverse=True)
