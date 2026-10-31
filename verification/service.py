"""Independent verification entry point. Never edits agent artifacts.

Snapshots the report, cited graphs, sim results and evidence files first,
runs every check, then re-takes the snapshot: anything that moved makes the
run inconclusive. Reads only stored case artifacts plus the case record.
"""
import json
import re

from agent_kit import progress
from agent_kit.tools.context import ToolContext
from verification import (
    verify_checklist,
    verify_claims,
    verify_image,
    verify_simulation,
    verify_structure,
)
from verification.common import sha256_of

CHECK_MODULES = (verify_structure, verify_simulation, verify_checklist,
                 verify_image, verify_claims)
STATUSES = ('pass', 'fail', 'inconclusive', 'not_run')
OVERALL_STATUS = {'passed': 'verified', 'failed': 'verification_failed',
                  'inconclusive': 'verification_inconclusive'}


def _cited(report, case):
    original = report.get('original')
    original = original if isinstance(original, dict) else {}
    alternatives = [alt for alt in report.get('alternatives') or []
                    if isinstance(alt, dict)]
    findings = [item for item in report.get('findings') or []
                if isinstance(item, dict)]
    versions = set()
    if isinstance(original.get('graph_version'), int):
        versions.add(original.get('graph_version'))
    for alt in alternatives:
        if isinstance(alt.get('graph_version'), int):
            versions.add(alt.get('graph_version'))
    sims = set()
    for sid in original.get('sim_ids') or []:
        if isinstance(sid, str):
            sims.add(sid)
    for alt in alternatives:
        for sid in alt.get('sim_ids') or []:
            if isinstance(sid, str):
                sims.add(sid)
    for finding in findings:
        for sid in finding.get('sim_ids') or []:
            if isinstance(sid, str):
                sims.add(sid)
    evidence = set()
    for finding in findings:
        for eid in finding.get('evidence_ids') or []:
            if isinstance(eid, str):
                evidence.add(eid)
    for item in case.get('checklist') or []:
        if not isinstance(item, dict):
            continue
        for eid in item.get('evidence_ids') or []:
            if isinstance(eid, str):
                evidence.add(eid)
    return versions, sims, evidence


def _snapshot(ctx, report_id, report, case):
    versions, sims, evidence = _cited(report, case)
    snap = {'report': {'id': report_id,
                       'sha256': sha256_of(ctx.resolve('reports', report_id + '.json'))},
            'graphs': {}, 'sims': {}, 'evidence': {}}
    for version in sorted(versions):
        path = ctx.resolve('graphs', f'v{version}.json')
        snap['graphs'][str(version)] = sha256_of(path) if path.is_file() else None
    for sid in sorted(sims):
        path = ctx.resolve('simulations', sid, 'result.json')
        snap['sims'][sid] = sha256_of(path) if path.is_file() else None
    for eid in sorted(evidence):
        path = ctx.resolve('evidence', f'{eid}.json')
        snap['evidence'][eid] = sha256_of(path) if path.is_file() else None
    return snap


def _normalize(check_id, result):
    if (not isinstance(result, dict) or result.get('check_id') != check_id
            or result.get('status') not in STATUSES
            or not isinstance(result.get('issues'), list)):
        return {'check_id': check_id, 'status': 'inconclusive',
                'issues': [{
                    'issue_id': f'{check_id}-001', 'check_id': check_id,
                    'severity': 'warning', 'location': check_id,
                    'message': f'check {check_id} returned an unusable '
                               'result; treated as inconclusive',
                    'evidence': [],
                    'requested_action': 'Retry verification; if it persists, '
                                        'report the check id.'}],
                'notes': []}
    result.setdefault('notes', [])
    return result


def _goal_summary(report):
    original = report.get('original')
    original = original if isinstance(original, dict) else {}
    return {
        'analysis_status': report.get('analysis_status'),
        'original': {'graph_version': original.get('graph_version'),
                     'goal_status': original.get('goal_status')},
        'alternatives': [
            {'id': alt.get('id'),
             'graph_version': alt.get('graph_version'),
             'goal_status': alt.get('goal_status')}
            for alt in report.get('alternatives') or []
            if isinstance(alt, dict)],
    }


def verify_case(case_id: str) -> dict:
    """Verify the draft report of a live case. Returns the updated case."""
    ctx = ToolContext(case_id)
    case = ctx.load_case()
    if case.get('mode') != 'live':
        raise ValueError('verification runs on live cases only')
    ref = case.get('report')
    if case.get('status') != 'draft_ready' or not isinstance(ref, dict):
        raise ValueError('verification needs a draft_ready case with a report')
    report_id = ref.get('id')
    if not isinstance(report_id, str) or not re.fullmatch(r'r\d+', report_id):
        raise ValueError('case report reference is invalid')
    report_path = ctx.resolve('reports', report_id + '.json')
    if not report_path.is_file():
        raise ValueError('report file is missing')
    try:
        report = json.loads(report_path.read_text(encoding='utf-8'))
    except ValueError:
        raise ValueError('report file is corrupt')
    if not isinstance(report, dict):
        raise ValueError('report file is corrupt')

    before = _snapshot(ctx, report_id, report, case)
    results = []
    for module in CHECK_MODULES:
        try:
            result = module.run(ctx, report, case)
        except Exception as exc:
            results.append({
                'check_id': module.CHECK_ID, 'status': 'inconclusive',
                'issues': [{
                    'issue_id': f'{module.CHECK_ID}-001',
                    'check_id': module.CHECK_ID, 'severity': 'warning',
                    'location': module.CHECK_ID,
                    'message': f'check {module.CHECK_ID} raised '
                               f'{type(exc).__name__}; treated as '
                               'inconclusive',
                    'evidence': [],
                    'requested_action': 'Retry verification; if it persists, '
                                        'report the check id.'}],
                'notes': []})
            continue
        results.append(_normalize(module.CHECK_ID, result))
    after = _snapshot(ctx, report_id, report, case)
    changed = [key for key in before if before[key] != after.get(key)]

    if changed:
        overall = 'inconclusive'
    elif any(result['status'] == 'fail' for result in results):
        overall = 'failed'
    elif all(result['status'] == 'pass' for result in results):
        overall = 'passed'
    else:
        overall = 'inconclusive'

    summary = _goal_summary(report)
    original_version = summary['original']['graph_version']
    verification_dir = ctx.resolve('verification')
    verification_dir.mkdir(parents=True, exist_ok=True)
    number = 1
    while True:
        record = {
            'id': f'v{number}',
            'report_id': report_id,
            'snapshot': before,
            'snapshot_changed': bool(changed),
            'snapshot_changes': changed,
            'checks': results,
            'overall': overall,
            'goal_summary': summary,
            'created_at': progress.now(),
        }
        blob = json.dumps(record, indent=2, sort_keys=True) + '\n'
        try:
            with open(verification_dir / f'v{number}.json', 'x',
                      encoding='utf-8') as handle:
                handle.write(blob)
        except FileExistsError:
            number += 1
            continue
        break

    case = ctx.load_case()
    case['verification'] = {
        'id': f'v{number}',
        'report_id': report_id,
        'overall': overall,
        'graph_version': original_version,
        'stale': False,
        'created_at': record['created_at'],
        'goal_summary': summary,
        'checks': [{'check_id': result['check_id'],
                    'status': result['status'],
                    'issues': result['issues']} for result in results],
    }
    case['status'] = OVERALL_STATUS[overall]
    ctx.save_case(case)
    return case
