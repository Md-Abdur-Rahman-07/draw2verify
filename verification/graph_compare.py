"""Compare an agent graph with a blind second reading.

Only undrawn components are ignored: origin "assumed", and voltage/current
sources with origin "user_supplied" (added supplies). Every other component
is compared by type and connections; value comparison is skipped with a
note when the reading is null and the component cites user_answer
evidence. Node renaming is allowed (ground maps to ground); components
pair by id when ids agree, otherwise a capped search tries every node
mapping. Diode/led polarity matters.
"""
import math
from itertools import permutations

from agent_kit import graph as graphlib

SOURCE_TYPES = ('voltage_source', 'current_source')
POLAR_TYPES = ('diode', 'led')
SEARCH_CAP = 5000


def _ignored(entry):
    origin = entry.get('origin')
    if origin == 'assumed':
        return True
    return origin == 'user_supplied' and entry.get('type') in SOURCE_TYPES


def _agent_value(entry):
    try:
        return graphlib.normalize_value(entry)
    except ValueError:
        return None


def _reader_value(entry):
    value = entry.get('value')
    if value is None:
        return None
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value)):
        return None
    factor = graphlib.unit_factor(entry.get('type'), entry.get('unit'))
    if factor is None:
        return None
    return float(value) * factor


def _values_close(first, second):
    return abs(first - second) <= max(0.02 * abs(second), 1e-12)


def _display(entry):
    value = entry.get('value')
    unit = entry.get('unit')
    if value is None:
        return 'unreadable'
    if unit:
        return f'{value} {unit}'
    return str(value)


def compare(agent_graph, reading, user_answered=()):
    """Return {match, search_exceeded, differences, notes}.

    differences holds {location, kind, message, requested_action}.
    user_answered lists agent component ids citing user_answer evidence;
    a null reading value on those components becomes a note, not an issue.
    """
    user_answered = set(user_answered or ())
    notes = []
    agent_comps = {}
    for entry in agent_graph.get('components') or []:
        if not isinstance(entry, dict) or not isinstance(entry.get('id'), str):
            continue
        if _ignored(entry):
            continue
        agent_comps[entry.get('id')] = entry
    reader_comps = {}
    malformed = []
    for entry in reading.get('components') or []:
        if (not isinstance(entry, dict) or not isinstance(entry.get('id'), str)
                or not isinstance(entry.get('type'), str)
                or not isinstance(entry.get('nodes'), list)
                or len(entry.get('nodes')) != 2):
            malformed.append(entry)
            continue
        reader_comps[entry.get('id')] = entry
    differences = []
    for entry in malformed:
        differences.append({
            'location': entry.get('id') if isinstance(entry, dict)
                        and isinstance(entry.get('id'), str) else 'reading',
            'kind': 'unreadable',
            'message': 'Blind reading holds an unusable component entry.',
            'requested_action': 'Re-run verification; the reader reply was '
                                'malformed.',
        })
    agent_ids = set(agent_comps)
    reader_ids = set(reader_comps)
    if (agent_ids != reader_ids and not malformed
            and len(agent_ids) == len(reader_ids)):
        found = _search_full_match(agent_comps, reader_comps, agent_graph,
                                   reading)
        if found is None:
            return {'match': False, 'search_exceeded': True,
                    'differences': [], 'notes': notes}
        if found:
            return {'match': True, 'search_exceeded': False, 'differences': [],
                    'notes': notes}
    for cid in sorted(agent_ids - reader_ids):
        differences.append({
            'location': cid, 'kind': 'missing_component',
            'message': f'Agent component {cid} is missing from the blind '
                       'reading.',
            'requested_action': f'Inspect the {cid} symbol with inspect_image '
                                'or ask the user.',
        })
    for cid in sorted(reader_ids - agent_ids):
        differences.append({
            'location': cid, 'kind': 'extra_component',
            'message': f'Blind reading holds extra component {cid}.',
            'requested_action': f'Inspect the {cid} symbol with inspect_image '
                                'or ask the user.',
        })
    shared = sorted(agent_ids & reader_ids)
    mapping = _best_mapping(agent_comps, reader_comps, shared, agent_graph,
                            reading)
    for cid in shared:
        _compare_pair(agent_comps[cid], reader_comps[cid], mapping,
                      differences, notes, cid in user_answered)
    if _mapping_broken(mapping, agent_graph, reading):
        differences.append({
            'location': 'nodes', 'kind': 'connection_differs',
            'message': 'Node names cannot be mapped consistently between the '
                       'agent graph and the blind reading.',
            'requested_action': 'Inspect the wiring with inspect_image or '
                                'ask the user.',
        })
    return {'match': not differences, 'search_exceeded': False,
            'differences': differences, 'notes': notes}


def _implied(agent_nodes, reader_nodes):
    """Node constraints implied by one pair, or None when self-clashing."""
    out = {}
    for position in range(2):
        agent_node = agent_nodes[position] if position < len(agent_nodes) \
            else None
        reader_node = reader_nodes[position] if position < len(reader_nodes) \
            else None
        if not isinstance(agent_node, str) or not isinstance(reader_node, str):
            continue
        if agent_node in out and out[agent_node] != reader_node:
            return None
        out[agent_node] = reader_node
    return out


def _agree(candidate, other):
    return all(agent_node not in candidate
               or candidate[agent_node] == reader_node
               for agent_node, reader_node in other.items())


def _best_mapping(agent_comps, reader_comps, shared, agent_graph, reading):
    """Elect the mapping most pairs agree with (ground breaks ties)."""
    implied = {}
    for cid in shared:
        mapping = _implied(agent_comps[cid].get('nodes') or [],
                           reader_comps[cid].get('nodes') or [])
        if mapping is not None:
            implied[cid] = mapping
    agent_ground = agent_graph.get('ground_node')
    reader_ground = reading.get('ground_node')
    best = {}
    best_score = None
    for candidate in implied.values():
        consistent = sum(1 for other in implied.values()
                         if _agree(candidate, other))
        ground_ok = not (
            isinstance(agent_ground, str)
            and isinstance(reader_ground, str)
            and agent_ground in candidate
            and candidate[agent_ground] != reader_ground)
        score = (consistent, ground_ok, len(candidate))
        if best_score is None or score > best_score:
            best_score = score
            best = dict(candidate)
    mapping = dict(best)
    for cid in sorted(implied):
        other = implied[cid]
        if not _agree(mapping, other):
            continue
        collision = any(value in mapping.values() and key not in mapping
                        for key, value in other.items())
        if not collision:
            mapping.update(other)
    return mapping


def _mapping_broken(mapping, agent_graph, reading):
    if len(set(mapping.values())) != len(mapping):
        return True
    agent_ground = agent_graph.get('ground_node')
    reader_ground = reading.get('ground_node')
    if (isinstance(agent_ground, str) and isinstance(reader_ground, str)
            and agent_ground in mapping
            and mapping[agent_ground] != reader_ground):
        return True
    return False


def _compare_pair(agent, reader, mapping, differences, notes, exempt):
    cid = agent.get('id')
    if agent.get('type') != reader.get('type'):
        differences.append({
            'location': cid, 'kind': 'type_mismatch',
            'message': f'Type differs: agent {cid}={agent.get("type")}, '
                       f'blind reading {cid}={reader.get("type")}.',
            'requested_action': f'Inspect the {cid} symbol with '
                                'inspect_image or ask the user.',
        })
        return
    agent_value = _agent_value(agent)
    reader_value = _reader_value(reader)
    if reader_value is None and agent_value is not None:
        if exempt:
            notes.append(f'{cid} value supplied by the user; unreadable '
                         'in the image.')
        else:
            differences.append({
                'location': cid, 'kind': 'reader_null',
                'message': f'Value differs: agent {cid}={_display(agent)}, '
                           'blind reading is unreadable.',
                'requested_action': f'Inspect the {cid} label with '
                                    'inspect_image or ask the user.',
            })
    elif agent_value is not None and reader_value is not None \
            and not _values_close(reader_value, agent_value):
        differences.append({
            'location': cid, 'kind': 'value_differs',
            'message': f'Value differs: agent {cid}={_display(agent)}, '
                       f'blind reading {cid}={_display(reader)}.',
            'requested_action': f'Inspect the {cid} label with inspect_image '
                                'or ask the user.',
        })
    agent_nodes = agent.get('nodes') or []
    reader_nodes = reader.get('nodes') or []
    pair = [(agent_nodes[i] if i < len(agent_nodes) else None,
             reader_nodes[i] if i < len(reader_nodes) else None)
            for i in range(2)]
    if any(reader_node is None and isinstance(agent_node, str)
           for agent_node, reader_node in pair) and not exempt:
        differences.append({
            'location': cid, 'kind': 'connection_differs',
            'message': f'Connection of {cid} is unclear in the blind '
                       'reading.',
            'requested_action': 'Inspect the wiring with inspect_image or '
                                'ask the user.',
        })
        return
    if agent.get('type') in POLAR_TYPES:
        ordered = all(
            not isinstance(agent_node, str) or not isinstance(reader_node, str)
            or mapping.get(agent_node, agent_node) == reader_node
            for agent_node, reader_node in pair)
        if not ordered:
            differences.append({
                'location': cid, 'kind': 'connection_differs',
                'message': f'Polarity differs: blind reading swaps the '
                           f'terminals of {cid}.',
                'requested_action': f'Inspect the {cid} symbol with '
                                    'inspect_image or ask the user.',
            })
        return
    ends = [(mapping.get(agent_node, agent_node), reader_node)
            for agent_node, reader_node in pair
            if isinstance(agent_node, str) and isinstance(reader_node, str)]
    if len(ends) == 2:
        (first_mapped, first_reader), (second_mapped, second_reader) = ends
        if not ((first_mapped == first_reader
                 and second_mapped == second_reader)
                or (first_mapped == second_reader
                    and second_mapped == first_reader)):
            differences.append({
                'location': cid, 'kind': 'connection_differs',
                'message': f'Connection differs: blind reading joins other '
                           f'nodes at {cid}.',
                'requested_action': 'Inspect the wiring with inspect_image '
                                    'or ask the user.',
            })


def _used_nodes(comps):
    used = set()
    for entry in comps.values():
        for node in entry.get('nodes') or []:
            if isinstance(node, str):
                used.add(node)
    return used


def _search_full_match(agent_comps, reader_comps, agent_graph, reading):
    """True on full signature match, False when none, None when capped."""
    if len(agent_comps) != len(reader_comps):
        return False
    agent_nodes = sorted(_used_nodes(agent_comps))
    reader_nodes = sorted(_used_nodes(reader_comps))
    agent_ground = agent_graph.get('ground_node')
    reader_ground = reading.get('ground_node')
    if isinstance(agent_ground, str) and agent_ground not in agent_nodes:
        agent_nodes.append(agent_ground)
    if isinstance(reader_ground, str) and reader_ground not in reader_nodes:
        reader_nodes.append(reader_ground)
    if len(agent_nodes) != len(reader_nodes):
        return False
    fixed = {}
    rest_agent = list(agent_nodes)
    rest_reader = list(reader_nodes)
    if isinstance(agent_ground, str) and isinstance(reader_ground, str):
        fixed[agent_ground] = reader_ground
        rest_agent.remove(agent_ground)
        rest_reader.remove(reader_ground)
    attempts = 0
    for order in permutations(rest_reader):
        attempts += 1
        if attempts > SEARCH_CAP:
            return None
        mapping = dict(fixed)
        mapping.update(zip(rest_agent, order))
        if _pairs_fully(agent_comps, reader_comps, mapping):
            return True
    return False


def _pairs_fully(agent_comps, reader_comps, mapping):
    remaining = dict(reader_comps)
    for cid in sorted(agent_comps):
        agent = agent_comps[cid]
        found = None
        for rid, reader in remaining.items():
            if _signature_match(agent, reader, mapping):
                found = rid
                break
        if found is None:
            return False
        del remaining[found]
    return not remaining


def _signature_match(agent, reader, mapping):
    if agent.get('type') != reader.get('type'):
        return False
    agent_value = _agent_value(agent)
    reader_value = _reader_value(reader)
    if agent_value is None or reader_value is None:
        if (agent_value is None) != (reader_value is None):
            return False
    elif not _values_close(reader_value, agent_value):
        return False
    agent_nodes = agent.get('nodes') or []
    reader_nodes = reader.get('nodes') or []
    if len(agent_nodes) != 2 or len(reader_nodes) != 2:
        return False
    if not all(isinstance(node, str) for node in agent_nodes + reader_nodes):
        return False
    mapped = [mapping.get(node, node) for node in agent_nodes]
    if agent.get('type') in POLAR_TYPES:
        return mapped == list(reader_nodes)
    return sorted(mapped) == sorted(reader_nodes)
