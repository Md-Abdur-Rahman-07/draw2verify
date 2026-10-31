"""Validate draft references and checklist findings. Draft submission never self-verifies.

Report format v2: the original circuit carries its own goal_status, and each
tested proposal is an alternative with its own graph version, description,
goal_status and sims. There is no single outcome and no per-finding version.
"""
import copy
import hashlib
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


def _load_graph(ctx, version):
    try:
        path = ctx.resolve('graphs', f'v{version}.json')
    except ToolError:
        return None
    if not path.is_file():
        return None
    try:
        graph = json.loads(path.read_text(encoding='utf-8'))
    except ValueError:
        return None
    return graph if isinstance(graph, dict) else None


def _chain_reaches(ctx, start, target):
    """True when start's parent_version chain reaches target (or equals it)."""
    seen = set()
    version = start
    while isinstance(version, int) and version not in seen:
        if version == target:
            return True
        seen.add(version)
        graph = _load_graph(ctx, version)
        if graph is None:
            return False
        version = graph.get('parent_version')
    return version == target


def _check_sim(ctx, case, sid, where, expected, problems):
    """Validate one cited sim; expected is a version int or a set of them."""
    try:
        record = _sim_record(ctx, sid) if isinstance(sid, str) else None
    except ToolError:
        record = None
    if record is None:
        problems.append(f"{where}: references unknown sim '{sid}'")
        return
    if record.get('status') != 'completed':
        problems.append(f"{where}: sim '{sid}' is not completed "
                        f"(status {record.get('status')!r})")
    if _sim_stale(case, sid, record.get('graph_version')):
        problems.append(f"{where}: sim '{sid}' is stale")
    allowed = {expected} if isinstance(expected, int) else set(expected or ())
    if record.get('graph_version') not in allowed:
        if isinstance(expected, int):
            problems.append(
                f"{where}: sim '{sid}' is for another graph version "
                f"({record.get('graph_version')}, not {expected})")
        else:
            problems.append(
                f"{where}: sim '{sid}' is for a version outside this "
                f"report ({record.get('graph_version')})")


def _check_finding(finding, position, known_evidence, ctx, case, versions,
                   problems):
    if not isinstance(finding, dict):
        problems.append(f'finding {position}: must be an object')
        return
    ident = finding.get('id')
    where = f"finding '{ident}'" if isinstance(ident, str) else f'finding {position}'
    for eid in finding.get('evidence_ids') or []:
        if eid not in known_evidence:
            problems.append(f"{where}: references unknown evidence '{eid}'")
    for sid in finding.get('sim_ids') or []:
        _check_sim(ctx, case, sid, where, versions, problems)
    if finding.get('kind') == 'measured' and not finding.get('sim_ids'):
        problems.append(f"{where}: kind 'measured' requires a sim_id")


def _check_goal_support(block, label, findings, problems):
    if block.get('goal_status') not in ('met', 'not_met'):
        return
    if block.get('sim_ids'):
        return
    for finding in findings:
        if (isinstance(finding, dict) and finding.get('kind') == 'calculated'
                and finding.get('evidence_ids')):
            return
    problems.append(f"{label} goal_status '{block.get('goal_status')}' needs "
                    'a sim_id or a calculated finding with evidence')


def run(ctx, report):
    data = copy.deepcopy(report)
    if not isinstance(data, dict):
        raise ToolError('invalid_report', 'report must be an object')
    problems = []
    case = ctx.load_case()
    versions = case.get('versions') or []
    stale = case.get('stale_versions') or []

    original = data.get('original')
    original_version = original.get('graph_version') if isinstance(original, dict) else None
    if original_version not in versions:
        problems.append(f'original graph version {original_version!r} '
                        'is not saved in this case')
    elif original_version in stale:
        problems.append(f'original graph version {original_version} is stale')

    alternatives = data.get('alternatives')
    if not isinstance(alternatives, list):
        problems.append('alternatives must be a list')
        alternatives = []
    seen_ids = set()
    alt_versions = {}
    for position, alt in enumerate(alternatives):
        if not isinstance(alt, dict):
            problems.append(f'alternative {position}: must be an object')
            continue
        aid = alt.get('id')
        label = f"alternative '{aid}'" if isinstance(aid, str) else f'alternative {position}'
        if isinstance(aid, str):
            if aid in seen_ids:
                problems.append(f"{label}: duplicate alternative id")
            seen_ids.add(aid)
        version = alt.get('graph_version')
        graph = None
        if version not in versions:
            problems.append(f'{label}: graph version {version!r} '
                            'is not saved in this case')
        elif version in stale:
            problems.append(f'{label}: graph version {version} is stale')
        else:
            graph = _load_graph(ctx, version)
            if graph is None:
                problems.append(f'{label}: graph v{version} file is missing '
                                'or corrupt')
            elif graph.get('created_by') != 'alternative':
                problems.append(f'{label}: graph v{version} was not saved '
                                'with created_by "alternative"')
            elif not _chain_reaches(ctx, version, original_version):
                problems.append(f"{label}: graph v{version} does not descend "
                                f'from original v{original_version}')
            else:
                alt_versions[version] = aid

    allowed_versions = {original_version}
    allowed_versions.update(alt_versions)
    if isinstance(original, dict):
        for sid in original.get('sim_ids') or []:
            _check_sim(ctx, case, sid, 'original', original_version, problems)
    for alt in alternatives:
        if not isinstance(alt, dict):
            continue
        aid = alt.get('id')
        label = f"alternative '{aid}'" if isinstance(aid, str) else 'alternative'
        for sid in alt.get('sim_ids') or []:
            _check_sim(ctx, case, sid, label, alt.get('graph_version'),
                       problems)

    known_evidence = set(ctx.evidence_ids())
    findings = data.get('findings')
    if not isinstance(findings, list) or not findings:
        problems.append('findings must be a non-empty list')
        findings = []
    for position, finding in enumerate(findings):
        _check_finding(finding, position, known_evidence, ctx, case,
                       allowed_versions, problems)

    if isinstance(original, dict):
        _check_goal_support(original, 'original', findings, problems)
    for alt in alternatives:
        if not isinstance(alt, dict):
            continue
        aid = alt.get('id')
        label = f"alternative '{aid}'" if isinstance(aid, str) else 'alternative'
        _check_goal_support(alt, label, findings, problems)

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

    evidence_sha256 = {}
    for eid in ctx.evidence_ids():
        path = ctx.resolve('evidence', f'{eid}.json')
        if path.is_file():
            evidence_sha256[eid] = hashlib.sha256(
                path.read_bytes()).hexdigest()
    reports_dir = ctx.resolve('reports')
    reports_dir.mkdir(parents=True, exist_ok=True)
    number = 1
    while True:
        record = {
            'id': f'r{number}',
            'label': LABEL,
            'summary': data['summary'],
            'analysis_status': data['analysis_status'],
            'original': data['original'],
            'alternatives': data['alternatives'],
            'findings': data['findings'],
            'assumptions': data.get('assumptions', []),
            'unresolved': data.get('unresolved', []),
            'evidence_sha256': evidence_sha256,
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
                      'graph_version': original_version,
                      'analysis_status': data['analysis_status']}
    case['findings'] = [finding['claim'] for finding in data['findings']]
    case['status'] = 'draft_ready'
    ctx.save_case(case)
    return {'report_id': f'r{number}', 'path': f'reports/r{number}.json',
            'status': 'draft_ready'}
