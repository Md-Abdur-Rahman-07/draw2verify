"""Code-level circuit-graph checks beyond JSON Schema.

Covers uniqueness, referential integrity, finite non-negative values, unit
validity with SI-prefix normalization, assumed-origin coverage, and evidence
references. simulation_blockers() only reports what would block a future
simulation; it never runs anything.
"""
import json
import math

import jsonschema

from agent_kit.settings import ROOT

SCHEMA_PATH = ROOT / 'schemas' / 'graph.schema.json'

VALUE_TYPES = ('resistor', 'capacitor', 'inductor',
               'voltage_source', 'current_source')
MODEL_TYPES = ('diode', 'led')
GRAPH_TYPES = VALUE_TYPES + MODEL_TYPES

_PREFIXES = {
    'p': 1e-12, 'n': 1e-9, 'u': 1e-6, 'µ': 1e-6, 'μ': 1e-6, 'm': 1e-3,
    'k': 1e3, 'K': 1e3, 'M': 1e6, 'G': 1e9,
}
_LETTER_BASES = {
    'capacitor': 'F', 'inductor': 'H',
    'voltage_source': 'V', 'current_source': 'A',
}


def load_schema():
    return json.loads(SCHEMA_PATH.read_text(encoding='utf-8'))


def schema_problems(graph):
    """Validate against graph.schema.json; return every violation message."""
    validator = jsonschema.Draft202012Validator(load_schema())
    found = []
    errors = sorted(validator.iter_errors(graph),
                    key=lambda e: (list(e.absolute_path), e.message))
    for error in errors:
        location = '/'.join(str(bit) for bit in error.absolute_path) or '<root>'
        found.append(f'{location}: {error.message}')
    return found


def unit_factor(component_type, unit):
    """SI multiplier for a unit, or None when it does not match the type."""
    if component_type == 'resistor':
        return _resistor_factor(unit)
    base = _LETTER_BASES.get(component_type)
    if base is None or not isinstance(unit, str) or not unit:
        return None
    if len(unit) < 1 or not unit[-1].isalpha() or unit[-1].upper() != base:
        return None
    prefix = unit[:-1]
    if prefix == '':
        return 1.0
    return _PREFIXES.get(prefix)


def _resistor_factor(unit):
    if not isinstance(unit, str) or not unit:
        return None
    if unit == 'Ω':
        return 1.0
    if unit.endswith('Ω'):
        return _PREFIXES.get(unit[:-1])
    lowered = unit.lower()
    for word in ('ohms', 'ohm'):
        if lowered == word:
            return 1.0
        if lowered.endswith(word):
            return _PREFIXES.get(unit[:-len(word)])
    return None


def normalize_value(component):
    """Base-unit numeric value (ohm/F/H/V/A), or None for a null value.

    Raises ValueError on invalid input; validate the graph first.
    """
    value = component.get('value')
    if value is None:
        return None
    component_type = component.get('type')
    unit = component.get('unit', '')
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value)):
        raise ValueError(f"component '{component.get('id')}' value is not finite")
    factor = unit_factor(component_type, unit)
    if factor is None:
        raise ValueError(
            f"component '{component.get('id')}' unit '{unit}' "
            f'invalid for type {component_type!r}')
    return float(value) * factor


def _is_number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def find_problems(graph, evidence_ids):
    """Return every code-level problem (empty means valid). Never raises."""
    if not isinstance(graph, dict):
        return ['graph must be an object']
    known_evidence = set(evidence_ids or ())
    problems = []

    nodes = graph.get('nodes')
    node_ids = [node['id'] for node in nodes
                if isinstance(node, dict) and isinstance(node.get('id'), str)]
    for duplicate in sorted({name for name in node_ids if node_ids.count(name) > 1}):
        problems.append(f"duplicate node id '{duplicate}'")
    node_set = set(node_ids)

    ground = graph.get('ground_node')
    if ground is not None and (not isinstance(ground, str) or ground not in node_set):
        problems.append(f"ground_node '{ground}' is not a declared node")

    components = graph.get('components')
    entries = [entry for entry in components] if isinstance(components, list) else []
    comp_ids = [entry['id'] for entry in entries
                if isinstance(entry, dict) and isinstance(entry.get('id'), str)]
    for duplicate in sorted({name for name in comp_ids if comp_ids.count(name) > 1}):
        problems.append(f"duplicate component id '{duplicate}'")
    comp_set = set(comp_ids)

    assumptions = graph.get('assumptions')
    assumption_entries = ([entry for entry in assumptions]
                          if isinstance(assumptions, list) else [])
    covered = set()
    for assumption in assumption_entries:
        if not isinstance(assumption, dict):
            continue
        aids = assumption.get('component_ids')
        if isinstance(aids, list):
            covered.update(item for item in aids if isinstance(item, str))
        for item in aids if isinstance(aids, list) else []:
            if isinstance(item, str) and item not in comp_set:
                problems.append(f"assumption '{assumption.get('id')}' "
                                f"references unknown component '{item}'")

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        cid = entry.get('id')
        ctype = entry.get('type')
        terminals = entry.get('nodes')
        if isinstance(terminals, list):
            for position, terminal in enumerate(terminals):
                if terminal is None:
                    continue
                if not isinstance(terminal, str) or terminal not in node_set:
                    problems.append(
                        f"component '{cid}' terminal {position} "
                        f"references unknown node '{terminal}'")
        if 'value' in entry:
            value = entry['value']
            if value is not None and not _is_number(value):
                problems.append(
                    f"component '{cid}' value must be a finite number or null")
            elif _is_number(value) and value < 0:
                problems.append(f"component '{cid}' value must be non-negative")
        if 'unit' in entry and isinstance(entry.get('unit'), str):
            unit = entry['unit']
            if ctype in MODEL_TYPES:
                if entry.get('value') is not None:
                    problems.append(
                        f"component '{cid}' ({ctype}) must have null value; "
                        'use model instead')
                if unit != '':
                    problems.append(
                        f"component '{cid}' ({ctype}) must have empty unit")
            elif ctype in VALUE_TYPES and unit_factor(ctype, unit) is None:
                problems.append(f"component '{cid}' unit '{unit}' "
                                f"invalid for type '{ctype}'")
        eids = entry.get('evidence_ids')
        if isinstance(eids, list):
            for eid in eids:
                if eid not in known_evidence:
                    problems.append(f"component '{cid}' references "
                                    f"unknown evidence '{eid}'")
        if entry.get('origin') == 'assumed' and cid not in covered:
            problems.append(f"component '{cid}' has origin 'assumed' but no "
                            'assumption references it')

    uncertainties = graph.get('uncertainties')
    for entry in uncertainties if isinstance(uncertainties, list) else []:
        if not isinstance(entry, dict):
            continue
        eids = entry.get('evidence_ids')
        if isinstance(eids, list):
            for eid in eids:
                if eid not in known_evidence:
                    problems.append(f"uncertainty '{entry.get('id')}' references "
                                    f"unknown evidence '{eid}'")
    return problems


def simulation_blockers(graph):
    """Report reasons a future simulation must refuse this graph."""
    blockers = []
    if not isinstance(graph, dict):
        return ['graph must be an object']
    if graph.get('ground_node') is None:
        blockers.append('no ground node selected')
    components = graph.get('components')
    if isinstance(components, list):
        connected = set()
        for entry in components:
            if not isinstance(entry, dict):
                continue
            for terminal in entry.get('nodes') or []:
                if isinstance(terminal, str):
                    connected.add(terminal)
        ground = graph.get('ground_node')
        for node in graph.get('nodes') or []:
            if not isinstance(node, dict) or not isinstance(node.get('id'), str):
                continue
            if node['id'] != ground and node['id'] not in connected:
                blockers.append(f"node '{node['id']}' is unconnected")
    for entry in components if isinstance(components, list) else []:
        if not isinstance(entry, dict):
            continue
        cid = entry.get('id')
        terminals = entry.get('nodes')
        if isinstance(terminals, list):
            for position, terminal in enumerate(terminals):
                if terminal is None:
                    blockers.append(f"component '{cid}' terminal {position} "
                                    'is unresolved (null)')
        if entry.get('type') in VALUE_TYPES and entry.get('value') is None:
            blockers.append(f"component '{cid}' ({entry.get('type')}) has no value")
        if entry.get('type') in MODEL_TYPES and entry.get('model') is None:
            blockers.append(f"component '{cid}' ({entry.get('type')}) has no model")
    uncertainties = graph.get('uncertainties')
    for entry in uncertainties if isinstance(uncertainties, list) else []:
        if isinstance(entry, dict) and entry.get('blocks_simulation') is True:
            blockers.append(f"uncertainty '{entry.get('id')}' blocks simulation")
    return blockers
