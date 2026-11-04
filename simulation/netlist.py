"""Deterministic netlist generation from validated graphs.

Only supported component/model types are emitted, values are plain floats in
base SI units (never SPICE suffixes), and every graph string reaching the
netlist passes the [A-Za-z0-9_] sanitizer. The .control block is generated
only here; there is no path for .include, .lib, shell, or model text.
"""
import copy
import math
import re

from agent_kit import graph as graphlib
from agent_kit.tools.context import ToolError
from simulation import models as devmodels

MAX_POINTS = 200000

_LETTERS = {'resistor': 'R', 'capacitor': 'C', 'inductor': 'L', 'diode': 'D',
            'led': 'D', 'voltage_source': 'V', 'current_source': 'I'}
_SOURCES = ('voltage_source', 'current_source')
_NAME_BAD = re.compile(r'[^A-Za-z0-9_]')
_CURRENT_PROBE = re.compile(r'\AI\((.+)\)\Z')


def sanitize_name(text, kind):
    """Keep [A-Za-z0-9_]; reject empty or non-text ids."""
    if not isinstance(text, str) or not text:
        raise ToolError('invalid_name', f'{kind} id must be non-empty text')
    return _NAME_BAD.sub('_', text)


def _element_name(letter, cleaned):
    if cleaned[0].upper() == letter:
        return cleaned
    return letter + cleaned


def _plain(value):
    return repr(float(value))


def _number(fields, key, what):
    value = fields.get(key)
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value)):
        raise ToolError('invalid_analysis', f'{what} must be a finite number')
    return float(value)


def _positive(fields, key, what):
    value = _number(fields, key, what)
    if not value > 0:
        raise ToolError('invalid_analysis', f'{what} must be positive')
    return value


def _non_negative(fields, key, what, default):
    if fields.get(key) is None:
        return default
    value = _number(fields, key, what)
    if not value >= 0:
        raise ToolError('invalid_analysis', f'{what} must not be negative')
    return value


def _components(graph):
    found = {}
    for entry in graph.get('components') or []:
        if isinstance(entry, dict) and isinstance(entry.get('id'), str):
            found[entry['id']] = entry
    return found


def _node_ids(graph):
    return [node['id'] for node in graph.get('nodes') or []
            if isinstance(node, dict) and isinstance(node.get('id'), str)]


def _sweep_source(analysis, comps, what):
    sid = analysis.get('source')
    entry = comps.get(sid) if isinstance(sid, str) else None
    if entry is None or entry.get('type') not in _SOURCES:
        raise ToolError('invalid_analysis',
                        f'{what} must be a voltage or current source in the graph')
    return sid


def _stimulus(spec, tran_step, comps):
    if spec is None:
        return {}
    if not isinstance(spec, dict):
        raise ToolError('invalid_analysis', 'stimulus must be an object')
    done = {}
    for sid, item in spec.items():
        entry = comps.get(sid)
        if entry is None or entry.get('type') not in _SOURCES:
            raise ToolError('invalid_analysis',
                            f"stimulus source '{sid}' must be a voltage or "
                            'current source in the graph')
        if not isinstance(item, dict):
            raise ToolError('invalid_analysis',
                            f"stimulus for '{sid}' must be an object")
        kind = item.get('kind')
        if kind == 'dc':
            done[sid] = {'kind': 'dc'}
        elif kind == 'step':
            done[sid] = {
                'kind': 'step',
                'v0': _number(item, 'v0', f"stimulus '{sid}' v0"),
                'v1': _number(item, 'v1', f"stimulus '{sid}' v1"),
                'delay': _non_negative(item, 'delay', f"stimulus '{sid}' delay", 0.0),
                'rise': _positive(item, 'rise', f"stimulus '{sid}' rise")
                if item.get('rise') is not None else tran_step,
            }
        elif kind == 'pulse':
            done[sid] = {
                'kind': 'pulse',
                'v0': _number(item, 'v0', f"stimulus '{sid}' v0"),
                'v1': _number(item, 'v1', f"stimulus '{sid}' v1"),
                'delay': _non_negative(item, 'delay', f"stimulus '{sid}' delay", 0.0),
                'rise': _positive(item, 'rise', f"stimulus '{sid}' rise")
                if item.get('rise') is not None else tran_step,
                'fall': _positive(item, 'fall', f"stimulus '{sid}' fall")
                if item.get('fall') is not None else tran_step,
                'width': _positive(item, 'width', f"stimulus '{sid}' width"),
                'period': _positive(item, 'period', f"stimulus '{sid}' period"),
            }
        elif kind == 'sine':
            done[sid] = {
                'kind': 'sine',
                'offset': _number(item, 'offset', f"stimulus '{sid}' offset"),
                'amplitude': _number(item, 'amplitude', f"stimulus '{sid}' amplitude"),
                'freq_hz': _positive(item, 'freq_hz', f"stimulus '{sid}' freq_hz"),
            }
        else:
            raise ToolError('invalid_analysis',
                            f"stimulus '{sid}' kind must be dc, step, pulse, or sine")
    return done


def _probes(analysis, node_ids, comps):
    wanted = analysis.get('probes')
    if wanted is None:
        wanted = list(node_ids)
        wanted.extend(f'I({cid})' for cid, entry in comps.items()
                      if entry.get('type') == 'voltage_source')
    if not isinstance(wanted, list) or not wanted:
        raise ToolError('invalid_analysis', 'probes must be a non-empty list')
    node_set = set(node_ids)
    done = []
    for probe in wanted:
        if not isinstance(probe, str) or not probe:
            raise ToolError('invalid_analysis', 'probes must be node ids or I(<id>)')
        match = _CURRENT_PROBE.match(probe)
        if match is not None:
            entry = comps.get(match.group(1))
            if entry is None or entry.get('type') != 'voltage_source':
                raise ToolError('invalid_analysis',
                                f"probe '{probe}' needs a voltage source id")
        elif probe not in node_set:
            raise ToolError('invalid_analysis',
                            f"probe '{probe}' is not a node in the graph")
        if probe not in done:
            done.append(probe)
    return done


def normalize_analysis(analysis, graph):
    """Validate an analysis against the graph; fill defaults. Never mutates."""
    if not isinstance(analysis, dict):
        raise ToolError('invalid_analysis', 'analysis must be an object')
    data = copy.deepcopy(analysis)
    kind = data.get('type')
    comps = _components(graph)
    node_ids = _node_ids(graph)
    if kind == 'op':
        normalized = {'type': 'op'}
    elif kind == 'dc':
        source = _sweep_source(data, comps, 'dc source')
        start = _number(data, 'start', 'dc start')
        stop = _number(data, 'stop', 'dc stop')
        step = _positive(data, 'step', 'dc step')
        if not stop > start:
            raise ToolError('invalid_analysis', 'dc stop must exceed start')
        if math.floor((stop - start) / step) + 1 > MAX_POINTS:
            raise ToolError('invalid_analysis',
                            f'dc run exceeds {MAX_POINTS} points')
        normalized = {'type': 'dc', 'source': source, 'start': start,
                      'stop': stop, 'step': step}
    elif kind == 'tran':
        step = _positive(data, 'step', 'tran step')
        stop = _positive(data, 'stop', 'tran stop')
        if math.floor(stop / step) + 1 > MAX_POINTS:
            raise ToolError('invalid_analysis',
                            f'tran run exceeds {MAX_POINTS} points')
        normalized = {'type': 'tran', 'step': step, 'stop': stop,
                      'stimulus': _stimulus(data.get('stimulus'), step, comps)}
    elif kind == 'ac':
        source = _sweep_source(data, comps, 'ac source')
        start = _positive(data, 'start_hz', 'ac start_hz')
        stop = _positive(data, 'stop_hz', 'ac stop_hz')
        if not stop > start:
            raise ToolError('invalid_analysis', 'ac stop_hz must exceed start_hz')
        ppd = data.get('points_per_decade')
        if isinstance(ppd, bool) or not isinstance(ppd, int) or ppd < 1:
            raise ToolError('invalid_analysis',
                            'ac points_per_decade must be a positive integer')
        decades = math.log10(stop / start)
        if math.ceil(decades * ppd) + 1 > MAX_POINTS:
            raise ToolError('invalid_analysis',
                            f'ac run exceeds {MAX_POINTS} points')
        normalized = {'type': 'ac', 'source': source, 'start_hz': start,
                      'stop_hz': stop, 'points_per_decade': ppd}
    else:
        raise ToolError('invalid_analysis',
                        f'unknown analysis type {kind!r}')
    normalized['probes'] = _probes(data, node_ids, comps)
    return normalized


def _node_map(graph):
    ground = graph.get('ground_node')
    if not isinstance(ground, str):
        raise ToolError('invalid_graph', 'graph has no ground node')
    mapping = {}
    used = set()
    for nid in _node_ids(graph):
        if nid == ground:
            mapping[nid] = '0'
            continue
        cleaned = sanitize_name(nid, 'node')
        key = cleaned.lower()
        if key == '0' or key in used:
            raise ToolError('invalid_name',
                            f"node id '{nid}' collides after sanitizing")
        used.add(key)
        mapping[nid] = cleaned
    if ground not in mapping:
        raise ToolError('invalid_graph', 'ground node is not declared')
    return mapping


def _source_value(elem, node_a, node_b, value, stimulus, stop, tran_step,
                  ac_source, sid):
    if stimulus is not None:
        kind = stimulus['kind']
        if kind == 'step':
            width = max(stop - stimulus['delay'], tran_step)
            period = stop + width + tran_step
            return (f'{elem} {node_a} {node_b} PULSE({_plain(stimulus["v0"])} '
                    f'{_plain(stimulus["v1"])} {_plain(stimulus["delay"])} '
                    f'{_plain(stimulus["rise"])} {_plain(stimulus["rise"])} '
                    f'{_plain(width)} {_plain(period)})')
        if kind == 'pulse':
            return (f'{elem} {node_a} {node_b} PULSE({_plain(stimulus["v0"])} '
                    f'{_plain(stimulus["v1"])} {_plain(stimulus["delay"])} '
                    f'{_plain(stimulus["rise"])} {_plain(stimulus["fall"])} '
                    f'{_plain(stimulus["width"])} {_plain(stimulus["period"])})')
        if kind == 'sine':
            return (f'{elem} {node_a} {node_b} SIN({_plain(stimulus["offset"])} '
                    f'{_plain(stimulus["amplitude"])} '
                    f'{_plain(stimulus["freq_hz"])} 0 0)')
    line = f'{elem} {node_a} {node_b} DC {_plain(value)}'
    if sid == ac_source:
        line += ' AC 1'
    return line


def spice_maps(graph):
    """(node_map, elem_map) from graph ids to SPICE names. Raises ToolError."""
    node_map = _node_map(graph)
    order = [entry for entry in graph.get('components') or []
             if isinstance(entry, dict) and isinstance(entry.get('id'), str)]
    elem_map = {}
    used_elems = set()
    for entry in order:
        letter = _LETTERS.get(entry.get('type'))
        if letter is None:
            raise ToolError('invalid_graph',
                            f"component '{entry.get('id')}' has an "
                            'unsupported type')
        elem = _element_name(letter, sanitize_name(entry.get('id'), 'component'))
        if elem.lower() in used_elems:
            raise ToolError('invalid_name',
                            f"component id '{entry.get('id')}' collides "
                            'after sanitizing')
        used_elems.add(elem.lower())
        elem_map[entry['id']] = elem
    return node_map, elem_map


def build_netlist(graph, analysis):
    """Render deterministic netlist text. Raises ToolError on any refusal."""
    norm = normalize_analysis(analysis, graph)
    node_map, elem_map = spice_maps(graph)
    order = [entry for entry in graph.get('components') or []
             if isinstance(entry, dict) and isinstance(entry.get('id'), str)]

    used_models = set()
    lines = ['Draw2Verify simulation']
    for entry in order:
        cid = entry['id']
        elem = elem_map[cid]
        terminals = entry.get('nodes') or []
        if len(terminals) != 2 or terminals[0] is None or terminals[1] is None:
            raise ToolError('invalid_graph',
                            f"component '{cid}' has an unresolved terminal")
        try:
            node_a = node_map[terminals[0]]
            node_b = node_map[terminals[1]]
        except KeyError:
            raise ToolError('invalid_graph',
                            f"component '{cid}' references an unknown node")
        ctype = entry.get('type')
        if ctype in ('resistor', 'capacitor', 'inductor'):
            try:
                value = graphlib.normalize_value(entry)
            except ValueError as exc:
                raise ToolError('invalid_graph', str(exc))
            lines.append(f'{elem} {node_a} {node_b} {_plain(value)}')
        elif ctype in ('diode', 'led'):
            model = entry.get('model')
            if model not in devmodels.MODELS:
                raise ToolError('unsupported_model',
                                f"model '{model}' is not allowlisted for '{cid}'")
            used_models.add(model)
            lines.append(f'{elem} {node_a} {node_b} '
                         f'{devmodels.MODELS[model]["spice_name"]}')
        else:
            try:
                value = graphlib.normalize_value(entry)
            except ValueError as exc:
                raise ToolError('invalid_graph', str(exc))
            stimulus = norm.get('stimulus', {}).get(cid)
            ac_source = norm.get('source') if norm['type'] == 'ac' else None
            lines.append(_source_value(
                elem, node_a, node_b, value, stimulus,
                norm.get('stop', 0.0), norm.get('step', 1.0), ac_source, cid))
    for name in sorted(used_models):
        lines.append(devmodels.model_line(name))

    kind = norm['type']
    if kind == 'op':
        command = 'op'
    elif kind == 'dc':
        command = (f'dc {elem_map[norm["source"]]} {_plain(norm["start"])} '
                   f'{_plain(norm["stop"])} {_plain(norm["step"])}')
    elif kind == 'tran':
        command = f'tran {_plain(norm["step"])} {_plain(norm["stop"])}'
    else:
        command = (f'ac dec {norm["points_per_decade"]} '
                   f'{_plain(norm["start_hz"])} {_plain(norm["stop_hz"])}')
    saved = []
    for probe in norm['probes']:
        match = _CURRENT_PROBE.match(probe)
        if match is not None:
            saved.append(f'i({elem_map[match.group(1)]})')
        elif node_map[probe] != '0':
            # Ground has no vector in ngspice; the tool injects zeros.
            saved.append(f'v({node_map[probe]})')
    if kind in ('op', 'dc', 'tran'):
        # Device currents need every node voltage plus device vectors.
        # ngspice reads @-references from save, not from write.
        for nid in _node_ids(graph):
            name = node_map[nid]
            if name != '0' and f'v({name})' not in saved:
                saved.append(f'v({name})')
        for entry in order:
            elem = elem_map[entry['id']]
            if entry.get('type') in ('diode', 'led'):
                saved.append(f'@{elem}[id]')
            elif entry.get('type') == 'capacitor':
                saved.append(f'@{elem}[i]')
            elif entry.get('type') == 'inductor':
                saved.append(f'@{elem}[i]')
    lines.append('.control')
    lines.append('set numdgt=15')
    # Diode I-V is exponential, so ngspice's default reltol (1e-3) stops
    # with millivolt residuals that the independent check (rel 1e-3)
    # would rightly reject. Tighten convergence for diode circuits so
    # the reference solution beats the compare tolerance.
    if any(isinstance(entry, dict)
           and entry.get('type') in ('diode', 'led') for entry in order):
        lines.append('set reltol=1e-6')
    if saved:
        lines.append('save ' + ' '.join(saved))
    lines.append(command)
    lines.append('set filetype=ascii')
    lines.append('write output.raw')
    lines.append('quit')
    lines.append('.endc')
    lines.append('.end')
    return '\n'.join(lines) + '\n'
