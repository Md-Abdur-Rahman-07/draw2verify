"""Copy a saved graph with value/model edits and simulate both versions.

Builds an alternative version from a base version, saves it through the
shared update_graph versioning path (never marking anything stale), then
runs the same analysis on both and compares representative probe values:
op value, dc/tran final, ac first magnitude. The base graph, its sims and
any report are never modified.
"""
import copy
import json

from agent_kit import graph as graphlib
from agent_kit.tools import run_simulation as simtool
from agent_kit.tools import update_graph
from agent_kit.tools.context import ToolError

_REPRESENTATIVE = {'op': 'value', 'dc': 'final', 'tran': 'final',
                   'ac': 'mag_first'}


def _load_base(ctx, base_version):
    path = ctx.resolve('graphs', f'v{base_version}.json')
    if not path.is_file():
        raise ToolError('unknown_version',
                        f'graph version {base_version} is not saved')
    try:
        graph = json.loads(path.read_text(encoding='utf-8'))
    except ValueError:
        raise ToolError('corrupt_graph',
                        f'graph v{base_version} file is corrupt')
    if not isinstance(graph, dict):
        raise ToolError('corrupt_graph',
                        f'graph v{base_version} file is corrupt')
    return graph


def _compare(base_result, alt_result):
    analysis = base_result.get('analysis')
    analysis_type = analysis.get('type') if isinstance(analysis, dict) else None
    key = _REPRESENTATIVE.get(analysis_type, 'value')
    base_m = base_result.get('measurements')
    base_m = base_m if isinstance(base_m, dict) else {}
    alt_m = alt_result.get('measurements')
    alt_m = alt_m if isinstance(alt_m, dict) else {}
    comparison = {}
    for probe in sorted(set(base_m) | set(alt_m)):
        base_entry = base_m.get(probe)
        base_entry = base_entry if isinstance(base_entry, dict) else {}
        alt_entry = alt_m.get(probe)
        alt_entry = alt_entry if isinstance(alt_entry, dict) else {}
        comparison[probe] = {
            'base': base_entry.get(key),
            'alternative': alt_entry.get(key),
            'unit': base_entry.get('unit', alt_entry.get('unit')),
        }
    return comparison


def run(ctx, base_version, changes, description, analysis):
    case = ctx.load_case()
    if base_version not in (case.get('versions') or []):
        raise ToolError('unknown_version',
                        f'graph version {base_version} is not saved')
    if base_version in (case.get('stale_versions') or []):
        raise ToolError('stale_version',
                        f'graph version {base_version} is stale')
    base = _load_base(ctx, base_version)
    if not isinstance(changes, list) or not changes:
        raise ToolError('no_change', 'changes must be a non-empty list')
    known = set()
    for entry in base.get('components') or []:
        if isinstance(entry, dict) and isinstance(entry.get('id'), str):
            known.add(entry.get('id'))
    unknowns = sorted({change.get('component_id') for change in changes
                       if isinstance(change, dict)
                       and change.get('component_id') not in known})
    if unknowns:
        raise ToolError('unknown_component',
                        'unknown components: ' + ', '.join(
                            str(cid) for cid in unknowns))
    new_graph = copy.deepcopy(base)
    new_graph.pop('version', None)
    new_graph.pop('parent_version', None)
    new_graph['created_by'] = 'alternative'
    new_graph['note'] = description
    entries = {entry['id']: entry for entry in new_graph.get('components')
               if isinstance(entry, dict)}
    changed_anything = False
    for change in changes:
        entry = entries[change['component_id']]
        for field in ('value', 'unit', 'model'):
            if field in change and change[field] != entry.get(field):
                entry[field] = change[field]
                changed_anything = True
    if not changed_anything:
        raise ToolError('no_change',
                        'changes leave every component identical')
    saved = update_graph.save_graph_version(ctx, new_graph,
                                            parent_version=base_version)
    alt_version = saved['version']
    alt_graph = _load_base(ctx, alt_version)
    blockers = {'base': graphlib.simulation_blockers(base),
                'alternative': graphlib.simulation_blockers(alt_graph)}
    if blockers['base'] or blockers['alternative']:
        return {'alternative_version': alt_version, 'base_sim_id': None,
                'alternative_sim_id': None, 'comparison': {},
                'blockers': blockers,
                'assumptions': {'base': [], 'alternative': []}}
    base_result = simtool.run(ctx, base_version, analysis)
    alt_result = simtool.run(ctx, alt_version, analysis)
    return {'alternative_version': alt_version,
            'base_sim_id': base_result['sim_id'],
            'alternative_sim_id': alt_result['sim_id'],
            'comparison': _compare(base_result, alt_result),
            'blockers': blockers,
            'assumptions': {'base': base_result.get('assumptions', []),
                            'alternative': alt_result.get('assumptions', [])}}
