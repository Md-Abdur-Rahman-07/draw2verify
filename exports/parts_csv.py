"""Parts list CSV for the selected design (UTF-8 with header row).

Standard-value suggestions are marked as suggestions to confirm; ratings
come only from a completed op simulation of this version, otherwise the
basis says "unresolved: confirm". Ideal sources that are assumptions are
not parts: they are listed in a final "not a part" row. Never invents
ratings or part numbers.
"""
import csv
import io
import math

from agent_kit import graph as graphlib
from exports import schematic_layout as layout_lib

HEADER = ['ref', 'type', 'value', 'unit', 'display_value',
          'quantity_group', 'suggested_standard_value', 'rating_basis',
          'rating_note', 'nodes', 'origin', 'notes']

E24 = (1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7, 3.0,
       3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1)
E12 = (1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2)
_SOURCES = ('voltage_source', 'current_source')
UNRESOLVED = 'unresolved: confirm'
SUGGEST_NOTE = 'suggested standard value; confirm tolerance'


def _g(value):
    if value == 0:
        return '0'
    return '%.4g' % (value,)


def _nearest_standard(value, series):
    if not value > 0 or not math.isfinite(value):
        return None
    decade = math.floor(math.log10(value))
    mantissa = value / (10.0 ** decade)
    best = min(series,
               key=lambda step: (abs(math.log(mantissa / step)), step))
    return best * (10.0 ** decade)


def _base_unit(comp):
    base = layout_lib.BASE_UNIT.get(comp.get('type'))
    if comp.get('type') == 'resistor':
        return 'ohm'
    return base or ''


def _standard_suggestion(comp):
    """Nearest E24 (R) / E12 (C) display value, or '' when not applicable."""
    ctype = comp.get('type')
    series = None
    if ctype == 'resistor':
        series = E24
    elif ctype == 'capacitor':
        series = E12
    elif ctype in ('diode', 'led'):
        model = comp.get('model')
        if isinstance(model, str) and model:
            return '%s (confirm part)' % model
        return ''
    if series is None:
        return ''
    try:
        base_value = graphlib.normalize_value(comp)
    except ValueError:
        return ''
    if base_value is None:
        return ''
    standard = _nearest_standard(base_value, series)
    if standard is None:
        return ''
    shown = layout_lib.format_value({'type': ctype, 'value': standard,
                                     'unit': _base_unit(comp)})
    if shown is None:
        return ''
    return '%s (%s)' % (shown, SUGGEST_NOTE)


def _op_measurements(bundle):
    for sim in bundle['sims']:
        analysis = sim['record'].get('analysis')
        if isinstance(analysis, dict) and analysis.get('type') == 'op':
            measurements = sim['record'].get('measurements')
            if isinstance(measurements, dict):
                return measurements, sim['sim_id']
    return {}, None


def _node_voltage(measurements, node, ground):
    if node == ground:
        return 0.0
    entry = measurements.get('V(%s)' % node)
    if not isinstance(entry, dict):
        return None
    value = entry.get('value')
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value)):
        return None
    return float(value)


def _source_voltages(graph, ground):
    """Nodes fixed by an ideal voltage source to ground: node -> (V, ref).

    Polarity follows the graph convention: nodes[0] is the positive
    terminal, so [node, ground] fixes +value and [ground, node] -value.
    """
    fixed = {}
    comps = graph.get('components')
    comps = comps if isinstance(comps, list) else []
    for comp in comps:
        if not isinstance(comp, dict) \
                or comp.get('type') != 'voltage_source':
            continue
        nodes = comp.get('nodes')
        if not isinstance(nodes, list) or len(nodes) != 2:
            continue
        try:
            volts = graphlib.normalize_value(comp)
        except ValueError:
            continue
        if volts is None:
            continue
        ref = comp.get('id') or '?'
        first, second = nodes
        if second == ground and isinstance(first, str) \
                and first != ground:
            fixed.setdefault(first, (float(volts), ref))
        elif first == ground and isinstance(second, str) \
                and second != ground:
            fixed.setdefault(second, (-float(volts), ref))
    return fixed


def _rating(comp, measurements, sim_id, ground, fixed):
    """(rating_basis, rating_note); unresolved without op-sim data.

    A node missing from the op measurements but fixed by an ideal
    voltage source to ground in the same graph uses that source value
    (noted); anything else stays unresolved.
    """
    ctype = comp.get('type')
    nodes = comp.get('nodes')
    if measurements is None or not isinstance(nodes, list) \
            or len(nodes) != 2:
        return UNRESOLVED, ''
    volts, sources = [], []
    for node in nodes:
        value = _node_voltage(measurements, node, ground)
        if value is None and isinstance(node, str) \
                and node != ground and node in fixed:
            value, ref = fixed[node]
            sources.append(ref)
        volts.append(value)
    if volts[0] is None or volts[1] is None:
        return UNRESOLVED, ''
    notes = ['node voltage from ideal source %s' % ref
             for ref in sources]
    if len(sources) < 2:
        notes.append('op sim %s' % sim_id)
    note = '; '.join(notes)
    drop = abs(volts[0] - volts[1])
    if ctype == 'resistor':
        try:
            ohms = graphlib.normalize_value(comp)
        except ValueError:
            return UNRESOLVED, ''
        if ohms is None or not ohms > 0:
            return UNRESOLVED, ''
        milliwatts = (drop ** 2) / ohms * 1000.0
        return ('computed %s mW at the simulated operating point; '
                'choose a rating with margin' % _g(milliwatts),
                note)
    if ctype == 'capacitor':
        return ('at least %s V; confirm' % _g(drop), note)
    return UNRESOLVED, ''


def _notes(comp):
    notes = []
    if comp.get('type') in _SOURCES:
        notes.append('ideal source in simulation')
    if comp.get('type') in graphlib.VALUE_TYPES \
            and comp.get('value') is None:
        notes.append('value unresolved')
    if comp.get('type') in graphlib.MODEL_TYPES \
            and not comp.get('model'):
        notes.append('model unresolved')
    return '; '.join(notes)


def build(bundle):
    """Parts CSV bytes for an exports.package bundle."""
    graph = bundle['graph']
    ground = graph.get('ground_node')
    comps = graph.get('components')
    comps = [c for c in comps] if isinstance(comps, list) else []
    measurements, sim_id = _op_measurements(bundle)
    if sim_id is None:
        measurements = None
    fixed = _source_voltages(graph, ground)
    rows = []
    skipped_sources = []
    groups = {}
    for comp in comps:
        if not isinstance(comp, dict):
            continue
        if comp.get('type') in _SOURCES and comp.get('origin') == 'assumed':
            skipped_sources.append(comp.get('id') or '?')
            continue
        label = layout_lib.label_for(comp)
        key = (comp.get('type'), label['sub'])
        if key not in groups:
            groups[key] = 'G%d' % (len(groups) + 1)
        nodes = comp.get('nodes')
        nodes = [n for n in nodes] if isinstance(nodes, list) else []
        basis, note = _rating(comp, measurements, sim_id, ground,
                               fixed)
        value = comp.get('value')
        rows.append([
            comp.get('id') or '?',
            comp.get('type') or '?',
            '' if value is None else str(value),
            comp.get('unit') or '',
            label['sub'],
            groups[key],
            _standard_suggestion(comp),
            basis,
            note,
            ', '.join(str(n) for n in nodes),
            comp.get('origin') or '',
            _notes(comp),
        ])
    if skipped_sources:
        note = 'Ideal sources excluded from parts: %s.' % (
            ', '.join(skipped_sources))
    else:
        note = 'none'
    rows.append(['not a part', '', '', '', '', '', '', '', '', '', '',
                 note])
    from exports import package as package_lib
    buf = io.StringIO(newline='')
    buf.write('# Draw2Verify parts list\n')
    for line in package_lib.status_lines(bundle):
        buf.write('# %s\n' % line)
    if bundle.get('assumptions'):
        for entry in bundle['assumptions']:
            buf.write('# Assumption: %s\n' % entry)
    else:
        buf.write('# Assumptions: none recorded.\n')
    writer = csv.writer(buf)
    writer.writerow(HEADER)
    writer.writerows(rows)
    return buf.getvalue().encode('utf-8')
