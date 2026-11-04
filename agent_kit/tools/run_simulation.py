"""Run approved netlist for this version; return measurements/artifact IDs and assumptions.

Completed runs are content-addressed (graph bytes + canonical analysis +
ngspice version) and reused without rerunning. The model gets a compact
summary only; full vectors live in samples.json. Failures report a short log
excerpt, never a verdict.
"""
import copy
import hashlib
import json
import math
import re

from agent_kit import graph as graphlib
from agent_kit import progress
from agent_kit.tools.context import ToolError
from simulation import models as devmodels
from simulation import netlist as netlistlib
from simulation import ngspice as ngspicelib
from simulation import physics as physicslib

_CURRENT_PROBE = re.compile(r'\AI\((.+)\)\Z')
_REL_TOL = 1e-3
_ABS_TOL = 1e-9
# Diode/led DC compares with a looser absolute tolerance: near-zero
# diode currents and node voltages cannot meet 1e-9, while ngspice's
# own default reltol (1e-3) bounds relative agreement anyway.
_DIODE_REL_TOL = 1e-3
_DIODE_ABS_TOL = 1e-6


def _has_diodes(graph):
    return any(isinstance(entry, dict)
               and entry.get('type') in ('diode', 'led')
               for entry in graph.get('components') or [])
_DEVICE_CURRENT_TYPES = ('resistor', 'capacitor', 'inductor',
                         'diode', 'led')


def _display_name(probe):
    if _CURRENT_PROBE.match(probe) is not None:
        return probe
    return f'V({probe})'


def _lookup_vector(outcome, *candidates):
    """Vector lookup that also matches the scale by name.

    ngspice has no independent scale for an operating point: the first
    saved vector doubles as the scale, so probe collection must look
    there too.
    """
    name, values = ngspicelib.find_vector(outcome['vectors'], *candidates)
    if values is not None:
        return name, values
    scale = outcome.get('scale')
    scale = scale if isinstance(scale, dict) else {}
    for candidate in candidates:
        if isinstance(scale.get('name'), str) \
                and scale['name'].lower() == candidate.lower() \
                and isinstance(scale.get('values'), list):
            return scale['name'], scale['values']
    return None, None


def _collect_probes(outcome, norm, node_map, elem_map):
    """Map raw vectors to {display: {'unit', 'values'}}. Raises KeyError."""
    found = {}
    for probe in norm['probes']:
        match = _CURRENT_PROBE.match(probe)
        if match is not None:
            elem = elem_map[match.group(1)]
            _, values = _lookup_vector(
                outcome, f'i({elem})', f'{elem}#branch')
            unit = 'A'
        elif node_map[probe] == '0':
            values = [0.0] * outcome['points']
            unit = 'V'
        else:
            _, values = _lookup_vector(
                outcome, f'v({node_map[probe]})')
            unit = 'V'
        if values is None:
            raise KeyError(probe)
        found[_display_name(probe)] = {'unit': unit, 'values': list(values)}
    return found


def _device_currents(outcome, graph, node_map, elem_map):
    """I(<id>) for every two-terminal device, nodes[0] -> nodes[1].

    Resistors come from node voltages and value; diode/led/capacitor/
    inductor come from the ngspice device vectors saved through the
    .control save list. Raises KeyError when a needed vector is
    missing, like a missing requested probe.
    """
    found = {}
    points = outcome['points']
    voltages = {}

    def node_values(nid):
        if nid not in voltages:
            if node_map[nid] == '0':
                voltages[nid] = [0.0] * points
            else:
                _, values = _lookup_vector(
                    outcome, f'v({node_map[nid]})')
                if values is None:
                    raise KeyError(f'V({nid})')
                voltages[nid] = list(values)
        return voltages[nid]

    for entry in graph.get('components') or []:
        if not isinstance(entry, dict) \
                or not isinstance(entry.get('id'), str):
            continue
        cid = entry['id']
        ctype = entry.get('type')
        if ctype not in _DEVICE_CURRENT_TYPES:
            continue
        display = f'I({cid})'
        if ctype == 'resistor':
            try:
                resistance = graphlib.normalize_value(entry)
            except ValueError:
                raise KeyError(display)
            if resistance == 0:
                raise KeyError(display)
            ends = entry.get('nodes') or []
            if len(ends) != 2:
                raise KeyError(display)
            first = node_values(ends[0])
            second = node_values(ends[1])
            values = [(one - two) / resistance
                      for one, two in zip(first, second)]
        else:
            param = 'id' if ctype in ('diode', 'led') else 'i'
            _, values = _lookup_vector(
                outcome, f'i(@{elem_map[cid]}[{param}])')
            if values is None:
                raise KeyError(display)
            values = list(values)
        found[display] = {'unit': 'A', 'values': values}
    return found


def _f3db_hz(freqs, mags):
    if not mags or mags[0] <= 0:
        return None
    target = mags[0] / math.sqrt(2)
    for pos in range(1, len(mags)):
        if mags[pos - 1] > target >= mags[pos]:
            first, second = mags[pos - 1], mags[pos]
            if second == first:
                return float(freqs[pos])
            ratio = (target - first) / (second - first)
            low = math.log(freqs[pos - 1])
            return float(math.exp(low + ratio * (math.log(freqs[pos]) - low)))
    return None


def _summarize(kind, probe_data):
    summary = {}
    for display, entry in probe_data.items():
        values = entry['values']
        unit = entry['unit']
        if kind == 'op':
            summary[display] = {'value': values[0], 'unit': unit}
        elif kind in ('dc', 'tran'):
            summary[display] = {'min': min(values), 'max': max(values),
                                'final': values[-1], 'unit': unit}
        else:
            mags = [abs(value) for value in values]
            summary[display] = {'mag_first': mags[0], 'mag_last': mags[-1],
                                'unit': unit, 'f3db_hz': None}
    return summary


def _physics_map(probe, solved):
    match = _CURRENT_PROBE.match(probe)
    if match is not None:
        return solved['currents'].get(match.group(1))
    return solved['voltages'].get(probe)


def _independent_check(graph, norm, probe_data, scale_values, extra=()):
    kind = norm['type']
    probes = list(norm['probes'])
    for cid in extra:
        probe = f'I({cid})'
        if probe not in probes and probe in probe_data:
            probes.append(probe)
    if kind == 'op':
        solved = physicslib.solve_dc(graph)
        if solved['status'] != 'ok':
            return {'status': solved['status'], 'reason': solved['reason']}
        ng_values = {}
        ph_values = {}
        for probe in probes:
            display = _display_name(probe)
            ng_values[display] = probe_data[display]['values'][0]
            ph_values[display] = _physics_map(probe, solved)
        if _has_diodes(graph):
            return _compared('op', ng_values, ph_values,
                             rel_tol=_DIODE_REL_TOL, abs_tol=_DIODE_ABS_TOL)
        return _compared('op', ng_values, ph_values)
    if kind == 'dc':
        if _has_diodes(graph):
            solved_points = []
            for value in scale_values:
                solved = physicslib.solve_dc(graph, {norm['source']: value})
                if solved['status'] != 'ok':
                    return {'status': solved['status'],
                            'reason': solved['reason']}
                solved_points.append(solved)
            ng_values = {}
            ph_values = {}
            for probe in probes:
                display = _display_name(probe)
                values = probe_data[display]['values']
                ng_values[display] = list(values)
                ph_values[display] = [_physics_map(probe, solved)
                                      for solved in solved_points]
            return _compared('dc_full_sweep', ng_values, ph_values,
                             rel_tol=_DIODE_REL_TOL, abs_tol=_DIODE_ABS_TOL)
        solved_first = physicslib.solve_dc(graph, {norm['source']: scale_values[0]})
        solved_last = physicslib.solve_dc(graph, {norm['source']: scale_values[-1]})
        for solved in (solved_first, solved_last):
            if solved['status'] != 'ok':
                return {'status': solved['status'], 'reason': solved['reason']}
        ng_values = {}
        ph_values = {}
        for probe in probes:
            display = _display_name(probe)
            values = probe_data[display]['values']
            ng_values[display] = [values[0], values[-1]]
            ph_values[display] = [_physics_map(probe, solved_first),
                                  _physics_map(probe, solved_last)]
        return _compared('dc_first_last', ng_values, ph_values)
    if kind == 'tran':
        finals = _settled_finals(graph, norm)
        if finals is None:
            return {'status': 'not_applicable',
                    'reason': 'transient stimulus not settled or nonlinear devices'}
        solved = physicslib.solve_dc(graph, finals)
        if solved['status'] != 'ok':
            return {'status': solved['status'], 'reason': solved['reason']}
        ng_values = {}
        ph_values = {}
        for probe in probes:
            display = _display_name(probe)
            ng_values[display] = probe_data[display]['values'][-1]
            ph_values[display] = _physics_map(probe, solved)
        return _compared('final_vs_dc', ng_values, ph_values)
    solved = physicslib.solve_ac(graph, norm['source'], list(scale_values))
    if solved['status'] != 'ok':
        return {'status': solved['status'], 'reason': solved['reason']}
    ng_values = {}
    ph_values = {}
    for probe in norm['probes']:
        display = _display_name(probe)
        ng_values[display] = probe_data[display]['values']
        match = _CURRENT_PROBE.match(probe)
        if match is not None:
            ph_values[display] = solved['currents'].get(match.group(1), [])
        else:
            ph_values[display] = solved['voltages'].get(probe, [])
    return _compared('ac_full_sweep', ng_values, ph_values)


def _compared(detail, ng_values, ph_values, rel_tol=_REL_TOL,
              abs_tol=_ABS_TOL):
    verdicts = physicslib.compare(ng_values, ph_values,
                                  rel_tol=rel_tol, abs_tol=abs_tol)
    agree = all(item.get('agree') for item in verdicts.values())
    return {'status': 'compared', 'detail': detail, 'agree': agree,
            'rel_tol': rel_tol, 'abs_tol': abs_tol, 'probes': verdicts}


def _settled_finals(graph, norm):
    """Final source values when the stimulus is constant after its last edge."""
    if _has_diodes(graph):
        return None
    finals = {}
    for sid, stim in norm.get('stimulus', {}).items():
        if stim['kind'] == 'dc':
            continue
        if stim['kind'] == 'step' and stim['delay'] + stim['rise'] < norm['stop']:
            finals[sid] = stim['v1']
        else:
            return None
    return finals


def _assumptions(graph):
    found = []
    for entry in graph.get('assumptions') or []:
        if isinstance(entry, dict):
            found.append({'source': f"assumption:{entry.get('id')}",
                          'text': entry.get('text')})
    used = sorted({entry.get('model') for entry in graph.get('components') or []
                   if isinstance(entry, dict)
                   and entry.get('type') in ('diode', 'led')})
    for name in used:
        found.append({'source': f'model:{name}',
                      'text': devmodels.assumption_text(name)})
    return found


def _freeze(obj):
    if isinstance(obj, dict):
        return {key: _freeze(value) for key, value in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_freeze(value) for value in obj]
    if isinstance(obj, complex):
        return [obj.real, obj.imag]
    return obj


def run(ctx, graph_version, analysis):
    if isinstance(graph_version, bool) or not isinstance(graph_version, int):
        raise ToolError('invalid_version', 'graph_version must be an integer')
    graph_path = ctx.resolve('graphs', f'v{graph_version}.json')
    if not graph_path.is_file():
        raise ToolError('unknown_version', f'no saved graph v{graph_version}')
    graph_bytes = graph_path.read_bytes()
    try:
        graph = json.loads(graph_bytes.decode('utf-8'))
    except ValueError:
        raise ToolError('invalid_graph', f'saved graph v{graph_version} is corrupt')
    case = ctx.load_case()
    if graph_version in (case.get('stale_versions') or []):
        raise ToolError('stale_version', f'graph v{graph_version} is stale')
    blockers = graphlib.simulation_blockers(graph)
    if blockers:
        raise ToolError('blocked', 'Simulation blocked:\n- ' + '\n- '.join(blockers))
    norm = netlistlib.normalize_analysis(copy.deepcopy(analysis), graph)
    netlist_text = netlistlib.build_netlist(graph, norm)
    version = ngspicelib.probe_version()
    canonical = json.dumps(norm, sort_keys=True, separators=(',', ':'))
    fingerprint = hashlib.sha256(graph_bytes + b'\n' + canonical.encode('utf-8')
                                 + b'\n' + version.encode('utf-8')).hexdigest()
    sim_id = fingerprint[:16]
    sim_dir = ctx.resolve('simulations', sim_id)
    sim_dir.mkdir(parents=True, exist_ok=True)
    result_path = sim_dir / 'result.json'
    if result_path.is_file():
        try:
            stored = json.loads(result_path.read_text(encoding='utf-8'))
        except ValueError:
            stored = None
        if isinstance(stored, dict) and stored.get('status') == 'completed':
            return dict(stored, reused=True)

    outcome = ngspicelib.run(netlist_text, sim_dir)
    status = outcome['status']
    measurements = {}
    samples = {'analysis': norm['type'],
               'scale': {'name': None, 'values': []}, 'data': {}}
    scale_values = []
    if status == 'completed':
        node_map, elem_map = netlistlib.spice_maps(graph)
        try:
            probe_data = _collect_probes(outcome, norm, node_map, elem_map)
            if norm['type'] in ('op', 'dc', 'tran'):
                auto = _device_currents(outcome, graph, node_map,
                                        elem_map)
                for display, entry in auto.items():
                    probe_data.setdefault(display, entry)
        except KeyError as exc:
            status = 'failed'
            outcome = dict(outcome, status='failed',
                           reason=f'missing probe vector for {exc}',
                           log_excerpt=outcome['log_excerpt'])
        else:
            # Time/frequency/sweep scales are real by definition; AC raw
            # files carry them as complex pairs with zero imaginary part.
            scale_values = [value.real if isinstance(value, complex) else value
                            for value in outcome['scale']['values']]
            measurements = _summarize(norm['type'], probe_data)
            if norm['type'] == 'ac':
                for display, entry in probe_data.items():
                    mags = [abs(value) for value in entry['values']]
                    measurements[display]['f3db_hz'] = _f3db_hz(scale_values, mags)
            samples = {'analysis': norm['type'],
                       'scale': {'name': outcome['scale']['name'],
                                 'values': _freeze(scale_values)},
                       'data': {display: {'unit': entry['unit'],
                                          'values': _freeze(entry['values'])}
                                for display, entry in probe_data.items()}}
    if status == 'completed':
        extra = ()
        if norm['type'] in ('op', 'dc', 'tran'):
            extra = tuple(
                entry['id'] for entry in graph.get('components') or []
                if isinstance(entry, dict)
                and entry.get('type') in ('resistor', 'inductor', 'diode',
                                          'led')
                and isinstance(entry.get('id'), str))
        independent = _independent_check(graph, norm, probe_data,
                                         scale_values, extra)
    elif status == 'not_configured':
        independent = {'status': 'skipped', 'reason': 'ngspice not configured'}
    else:
        independent = {'status': 'skipped',
                       'reason': f'ngspice run {outcome["status"]}'}
    record = {
        'sim_id': sim_id,
        'graph_version': graph_version,
        'graph_sha256': hashlib.sha256(graph_bytes).hexdigest(),
        'analysis': norm,
        'ngspice_version': version,
        'status': status,
        'reason': outcome.get('reason'),
        'measurements': _freeze(measurements),
        'independent_check': _freeze(independent),
        'assumptions': _assumptions(graph),
        'artifacts': {
            'netlist': 'netlist.cir' if (sim_dir / 'netlist.cir').is_file() else None,
            'log': 'ngspice.log' if (sim_dir / 'ngspice.log').is_file() else None,
            'raw': 'output.raw' if (sim_dir / 'output.raw').is_file() else None,
            'samples': 'samples.json',
        },
        'log_excerpt': outcome.get('log_excerpt') or None,
        'created_at': progress.now(),
    }
    (sim_dir / 'samples.json').write_text(
        json.dumps(samples, indent=2, sort_keys=True), encoding='utf-8')
    result_path.write_text(
        json.dumps(record, indent=2, sort_keys=True), encoding='utf-8')
    case.setdefault('simulations', []).append(
        {'sim_id': sim_id, 'graph_version': graph_version,
         'type': norm['type'], 'status': status, 'stale': False})
    ctx.save_case(case)
    return dict(record, reused=False)
