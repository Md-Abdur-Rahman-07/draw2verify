"""Validate and version graph; invalidate simulations and checks for older versions."""
import copy
import json

from agent_kit import graph as graphlib
from agent_kit.tools.context import ToolError


def _mark_stale(case, new_version):
    stale = set(case.get('stale_versions') or [])
    stale.update(version for version in case.get('versions') or []
                 if version != new_version)
    case['stale_versions'] = sorted(stale)
    for entry in case.get('simulations') or []:
        if isinstance(entry, dict) and entry.get('graph_version') != new_version:
            entry['stale'] = True
    if isinstance(case.get('report'), dict):
        case['report']['stale'] = True
    verification = case.get('verification')
    if (isinstance(verification, dict)
            and 'graph_version' in verification
            and verification.get('graph_version') != new_version):
        verification['stale'] = True


def run(ctx, graph):
    case = ctx.load_case()
    versions = list(case.get('versions') or [])
    latest = versions[-1] if versions else None
    return save_graph_version(ctx, graph, parent_version=latest)


def save_graph_version(ctx, graph, parent_version):
    """Validate and store a graph as the next version.

    Shared versioning path for update_graph (parent = latest) and
    test_alternative (parent = base version).
    """
    data = copy.deepcopy(graph)
    case = ctx.load_case()
    versions = list(case.get('versions') or [])
    latest = versions[-1] if versions else None
    new_version = (latest or 0) + 1
    warnings = []
    if isinstance(data, dict):
        if 'version' in data or 'parent_version' in data:
            warnings.append('model-sent version ignored; '
                            f'assigned version {new_version}')
        data['version'] = new_version
        data['parent_version'] = parent_version
    problems = graphlib.schema_problems(data)
    problems.extend(graphlib.find_problems(data, ctx.evidence_ids()))
    if problems:
        raise ToolError('invalid_graph',
                        'Invalid graph:\n- ' + '\n- '.join(problems))
    path = ctx.resolve('graphs', f'v{new_version}.json')
    path.parent.mkdir(parents=True, exist_ok=True)
    blob = json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + '\n'
    try:
        with open(path, 'x', encoding='utf-8') as handle:
            handle.write(blob)
    except FileExistsError:
        raise ToolError('version_conflict',
                        f'graphs/v{new_version}.json already exists')
    versions.append(new_version)
    case['versions'] = versions
    case['current_version'] = new_version
    if data.get('created_by') != 'alternative':
        _mark_stale(case, new_version)
    else:
        warnings.append('alternative version saved beside the original; '
                        'nothing marked stale')
    ctx.save_case(case)
    return {'version': new_version,
            'simulation_blockers': graphlib.simulation_blockers(data),
            'warnings': warnings}
