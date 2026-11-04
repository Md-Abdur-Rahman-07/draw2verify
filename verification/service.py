"""Independent verification entry point. Never edits agent artifacts.

Snapshots the report, cited graphs, sim results and evidence files first,
runs every check, then re-takes the snapshot: anything that moved makes the
run inconclusive. Reads only stored case artifacts plus the case record.
"""
import json
import re

from agent_kit import progress, settings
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
PHASES = (('deterministic checks', False,
           (verify_structure, verify_simulation, verify_checklist)),
          ('blind image reading', True, (verify_image,)),
          ('claims review', True, (verify_claims,)))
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


def _report_id_sets(report):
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
    return versions, sims, evidence


def _describe_changes(old_record, report):
    changes = {'report_fields': [], 'added_versions': [],
               'removed_versions': [], 'added_sims': [], 'removed_sims': [],
               'added_evidence': [], 'removed_evidence': []}
    for key in ('summary', 'analysis_status', 'original', 'alternatives',
                'findings', 'assumptions', 'unresolved'):
        if old_record.get(key) != report.get(key):
            changes['report_fields'].append(key)
    old_versions, old_sims, old_evidence = _report_id_sets(old_record)
    versions, sims, evidence = _report_id_sets(report)
    changes['added_versions'] = sorted(versions - old_versions)
    changes['removed_versions'] = sorted(old_versions - versions)
    changes['added_sims'] = sorted(sims - old_sims)
    changes['removed_sims'] = sorted(old_sims - sims)
    changes['added_evidence'] = sorted(evidence - old_evidence)
    changes['removed_evidence'] = sorted(old_evidence - evidence)
    return changes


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


def _verifier_model():
    try:
        return settings.model('verifier')
    except Exception:
        return None


def _set_activity(ctx, step, model):
    try:
        case = ctx.load_case()
    except (ValueError, OSError):
        return
    case['activity'] = {'phase': 'verifying', 'step': step, 'model': model}
    ctx.save_case(case)


def _clear_activity(ctx):
    try:
        case = ctx.load_case()
    except (ValueError, OSError):
        return
    if case.get('activity') is not None:
        case['activity'] = None
        ctx.save_case(case)


def _run_one(module, ctx, report, case):
    try:
        result = module.run(ctx, report, case)
    except Exception as exc:
        return {
            'check_id': module.CHECK_ID, 'status': 'inconclusive',
            'issues': [{
                'issue_id': f'{module.CHECK_ID}-001',
                'check_id': module.CHECK_ID, 'severity': 'warning',
                'location': module.CHECK_ID,
                'message': f'check {module.CHECK_ID} raised '
                           f'{type(exc).__name__}; treated as inconclusive',
                'evidence': [],
                'requested_action': 'Retry verification; if it persists, '
                                    'report the check id.'}],
            'notes': []}
    return _normalize(module.CHECK_ID, result)


def _consume_stop_request(ctx):
    """True when the user asked to stop; clears the flag (never mid-check)."""
    try:
        case = ctx.load_case()
    except (ValueError, OSError):
        return False
    if case.get('stop_requested') is True:
        case['stop_requested'] = False
        ctx.save_case(case)
        return True
    return False


def _not_run_result(module, stopped):
    issues = []
    if stopped:
        issues.append({
            'issue_id': f'{module.CHECK_ID}-001',
            'check_id': module.CHECK_ID, 'severity': 'warning',
            'location': module.CHECK_ID,
            'message': 'Stopped by the user before all checks ran',
            'evidence': [],
            'requested_action': 'Re-run verification to run every check.'})
    return {'check_id': module.CHECK_ID, 'status': 'not_run',
            'issues': issues, 'notes': []}


def _run_phases(ctx, report, case):
    results = []
    model = _verifier_model()
    stopped = False
    announced = False
    for step, uses_model, modules in PHASES:
        _set_activity(ctx, step, model if uses_model else None)
        for module in modules:
            if not stopped:
                stopped = _consume_stop_request(ctx)
            if stopped:
                results.append(_not_run_result(module, not announced))
                announced = True
                continue
            results.append(_run_one(module, ctx, report, case))
    _consume_stop_request(ctx)
    return results


_MODEL_PURPOSES = {'image': 'blind image reading',
                   'claims': 'claims review'}


def _add_usage(case, check_id, model_call):
    usage = model_call.get('usage')
    usage = usage if isinstance(usage, dict) else {}
    progress.record_model_call(
        case, model=model_call.get('model'),
        purpose=_MODEL_PURPOSES.get(check_id, check_id), usage=usage,
        duration_s=model_call.get('duration_s'),
        request_id=model_call.get('request_id'))


def _report_unchanged(ctx, case, report_id, report_path):
    """True when the latest report matches the last verified snapshot."""
    old_ref = case.get('verification')
    old_id = old_ref.get('id') if isinstance(old_ref, dict) else None
    if not isinstance(old_id, str):
        return False
    old_path = ctx.resolve('verification', old_id + '.json')
    if not old_path.is_file():
        return False
    try:
        old_record = json.loads(old_path.read_text(encoding='utf-8'))
    except (ValueError, OSError):
        return False
    if not isinstance(old_record, dict):
        return False
    snapshot = old_record.get('snapshot')
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    reported = snapshot.get('report')
    reported = reported if isinstance(reported, dict) else {}
    return old_record.get('report_id') == report_id \
        and reported.get('sha256') == sha256_of(report_path)


def _previous_issue_keys(ctx, previous_id):
    """Issue keys of an earlier verification record (for REPEATED marking)."""
    if not isinstance(previous_id, str) or not previous_id.startswith('v') \
            or not previous_id[1:].isdigit():
        return set()
    path = ctx.resolve('verification', f'{previous_id}.json')
    if not path.is_file():
        return set()
    try:
        record = json.loads(path.read_text(encoding='utf-8'))
    except (ValueError, OSError):
        return set()
    if not isinstance(record, dict):
        return set()
    keys = set()
    for check in record.get('checks') or []:
        if not isinstance(check, dict):
            continue
        for issue in check.get('issues') or []:
            if not isinstance(issue, dict):
                continue
            keys.add((issue.get('check_id'), issue.get('location'),
                      issue.get('message')))
    return keys


def _mark_repeated(issue, repeated):
    if not isinstance(issue, dict):
        return issue
    key = (issue.get('check_id'), issue.get('location'),
           issue.get('message'))
    if key not in repeated:
        return issue
    marked = dict(issue)
    marked['repeated'] = True
    return marked


def verify_case(case_id: str) -> dict:
    """Verify the draft report of a live case. Returns the updated case."""
    ctx = ToolContext(case_id)
    case = ctx.load_case()
    if case.get('mode') != 'live':
        raise ValueError('verification runs on live cases only')
    ref = case.get('report')
    status = case.get('status')
    if status not in ('draft_ready', 'needs_human_review') \
            or not isinstance(ref, dict):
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
    if status == 'needs_human_review' \
            and not _report_unchanged(ctx, case, report_id, report_path):
        raise ValueError('verification from needs_human_review needs the '
                         'latest report unchanged since the last verification')

    before = _snapshot(ctx, report_id, report, case)
    try:
        results = _run_phases(ctx, report, case)
    finally:
        _clear_activity(ctx)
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
    previous_id = None
    changes = None
    old_ref = case.get('verification')
    old_report_id = old_ref.get('report_id') if isinstance(old_ref, dict) \
        else None
    if (isinstance(old_ref, dict) and isinstance(old_report_id, str)
            and (old_report_id != report_id
                 or status == 'needs_human_review')):
        previous_id = old_ref.get('id')
        try:
            old_path = ctx.resolve('reports', old_report_id + '.json')
            old_record = json.loads(old_path.read_text(encoding='utf-8')) \
                if old_path.is_file() else None
        except (ValueError, OSError):
            old_record = None
        if isinstance(old_record, dict):
            changes = _describe_changes(old_record, report)
    verification_dir = ctx.resolve('verification')
    verification_dir.mkdir(parents=True, exist_ok=True)
    number = 1
    while True:
        record = {
            'id': f'v{number}',
            'report_id': report_id,
            'previous_verification_id': previous_id,
            'changes': changes,
            'snapshot': before,
            'snapshot_changed': bool(changed),
            'snapshot_changes': changed,
            'checks': results,
            'model_calls': [
                {'check_id': result['check_id'],
                 'model': result['model_call'].get('model'),
                 'usage': result['model_call'].get('usage'),
                 'request_id': result['model_call'].get('request_id'),
                 'duration_s': result['model_call'].get('duration_s'),
                 'reused': bool(result['model_call'].get('reused'))}
                for result in results
                if isinstance(result.get('model_call'), dict)],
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
    repeated = _previous_issue_keys(ctx, previous_id)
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
                    'issues': [_mark_repeated(issue, repeated)
                               for issue in result['issues']],
                    'notes': list(result.get('notes') or [])}
                   for result in results],
    }
    if overall == 'passed' \
            and report.get('analysis_status') == 'unsupported':
        case['status'] = 'unsupported_confirmed'
    else:
        case['status'] = OVERALL_STATUS[overall]
    case['activity'] = None
    for result in results:
        model_call = result.get('model_call')
        if isinstance(model_call, dict) and not model_call.get('reused'):
            _add_usage(case, result.get('check_id'), model_call)
    ctx.save_case(case)
    return case
