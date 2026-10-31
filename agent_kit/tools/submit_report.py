"""Validate draft references and checklist findings. Draft submission never self-verifies."""
import copy
import json

from agent_kit import progress
from agent_kit.tools.context import ToolError

LABEL = 'draft: not independently verified'


def _sim_record(ctx, sim_id):
    path = ctx.resolve('simulations', sim_id, 'result.json')
    if not path.is_file():
        return None
    try:
        record = json.loads(path.read_text(encoding='utf-8'))
    except ValueError:
        return None
    return record if isinstance(record, dict) else None


def _sim_stale(case, sim_id, sim_version):
    for entry in case.get('simulations') or []:
        if isinstance(entry, dict) and entry.get('sim_id') == sim_id:
            if entry.get('stale'):
                return True
    return sim_version in (case.get('stale_versions') or [])


def _check_finding(finding, position, known_evidence, ctx, case, version, problems):
    if not isinstance(finding, dict):
        problems.append(f'finding {position}: must be an object')
        return
    ident = finding.get('id')
    where = f"finding '{ident}'" if isinstance(ident, str) else f'finding {position}'
    for eid in finding.get('evidence_ids') or []:
        if eid not in known_evidence:
            problems.append(f"{where}: references unknown evidence '{eid}'")
    for sid in finding.get('sim_ids') or []:
        try:
            record = _sim_record(ctx, sid) if isinstance(sid, str) else None
        except ToolError:
            record = None
        if record is None:
            problems.append(f"{where}: references unknown sim '{sid}'")
            continue
        if record.get('status') != 'completed':
            problems.append(f"{where}: sim '{sid}' is not completed "
                            f"(status {record.get('status')!r})")
        if _sim_stale(case, sid, record.get('graph_version')):
            problems.append(f"{where}: sim '{sid}' is stale")
        if record.get('graph_version') != version:
            problems.append(f"{where}: sim '{sid}' is for another graph version "
                            f'({record.get("graph_version")}, not {version})')
    if finding.get('kind') == 'measured' and not finding.get('sim_ids'):
        problems.append(f"{where}: kind 'measured' requires a sim_id")


def run(ctx, report):
    data = copy.deepcopy(report)
    if not isinstance(data, dict):
        raise ToolError('invalid_report', 'report must be an object')
    problems = []
    case = ctx.load_case()
    version = data.get('graph_version')
    versions = case.get('versions') or []
    if version not in versions:
        problems.append(f'graph version {version!r} is not saved in this case')
    elif version in (case.get('stale_versions') or []):
        problems.append(f'graph version {version} is stale')
    known_evidence = set(ctx.evidence_ids())
    findings = data.get('findings')
    if not isinstance(findings, list) or not findings:
        problems.append('findings must be a non-empty list')
        findings = []
    for position, finding in enumerate(findings):
        _check_finding(finding, position, known_evidence, ctx, case,
                       version, problems)
    checklist = [item for item in case.get('checklist') or []
                 if isinstance(item, dict)]
    for item in checklist:
        if item.get('status') == 'open':
            problems.append(f"checklist item '{item.get('id')}' is still open")
    cited = set()
    for finding in findings:
        if isinstance(finding, dict):
            for cid in finding.get('checklist_ids') or []:
                cited.add(cid)
    excused = {entry.get('checklist_id') for entry in data.get('unresolved') or []
               if isinstance(entry, dict)}
    for item in checklist:
        cid = item.get('id')
        if cid not in cited and cid not in excused:
            problems.append(f"checklist item '{cid}' is neither cited by a "
                            'finding nor listed in unresolved')
    if problems:
        raise ToolError('invalid_report',
                        'Invalid report:\n- ' + '\n- '.join(problems))
    reports_dir = ctx.resolve('reports')
    reports_dir.mkdir(parents=True, exist_ok=True)
    number = 1
    while True:
        record = {
            'id': f'r{number}',
            'label': LABEL,
            'summary': data['summary'],
            'graph_version': version,
            'outcome': data['outcome'],
            'findings': data['findings'],
            'assumptions': data.get('assumptions', []),
            'unresolved': data.get('unresolved', []),
            'created_at': progress.now(),
        }
        blob = json.dumps(record, indent=2, sort_keys=True) + '\n'
        try:
            with open(reports_dir / f'r{number}.json', 'x', encoding='utf-8') as handle:
                handle.write(blob)
        except FileExistsError:
            number += 1
            continue
        break
    case = ctx.load_case()
    case['report'] = {'id': f'r{number}', 'path': f'reports/r{number}.json',
                      'graph_version': version}
    case['findings'] = [finding['claim'] for finding in data['findings']]
    case['status'] = 'draft_ready'
    ctx.save_case(case)
    return {'report_id': f'r{number}', 'path': f'reports/r{number}.json',
            'status': 'draft_ready'}
