"""Post-run scorer: frozen run outputs vs reviewed reference answers.

Runs only AFTER a run finished (run.json carries finished_at). Loads the
run's saved records plus ground_truth/<split>/<case>.json, checks each
reference's image sha256 against the manifest hash the run verified, and
scores the six contract dimensions per case: components, connectivity,
numerical, behaviour, verification quality, recovery.

Judgement is deterministic and local: SI-normalised value comparison,
net equivalence under node renaming (same search cap and polarity rule
as verification.graph_compare), tolerance windows from each reference's
own scoring_tolerances, and number/keyword matching for text claims.
Anything that cannot be judged deterministically becomes "needs human
review" instead of a guess. No model calls, no network.

Category of a case comes from the reference's analysis_kind: dc/ac/
transient are full numerical cases, clarification and model_dependent
keep their names, anything else counts as connectivity-only.

CLI: python -m evaluation.scorer RUN_ID [--results-dir DIR]
    [--reference-dir DIR] [--manifest PATH]
"""
import argparse
import copy
import json
import math
import re
import sys
from itertools import permutations
from pathlib import Path

from agent_kit import graph as graphlib
from agent_kit import progress
from agent_kit.settings import ROOT
from verification import graph_compare

RESULTS = ROOT / 'evaluation' / 'results'
MANIFEST = ROOT / 'seeds' / 'manifest.json'
REFERENCES = ROOT / 'ground_truth'

PASS, FAIL, NA, REVIEW = 'pass', 'fail', 'na', 'review'
DIMS = ('components', 'connectivity', 'numerical', 'behaviour',
        'verification', 'recovery')
CATS = ('numerical', 'clarification', 'connectivity', 'model_dependent')
SEARCH_CAP = graph_compare.SEARCH_CAP
ORDERED_TYPES = ('diode', 'led', 'voltage_source', 'current_source')
VALUE_REL_TOL = 0.02
TEXT_REL_TOL = 0.02

STOPWORDS = frozenset('''
a an and are as at be been before between both but by can cannot could did
do does doing down during each few for from further had has have having here
how if into is it its itself more most no nor not of off on once only
other over same so some such than that the their then there these this
those through to under until very was were what when which while who will
with would you your already also any because before claim current value
'''.split())


class ScoreRefused(ValueError):
    """Scoring cannot start (unfinished run, bad paths)."""


def _read_json(path):
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _is_num(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def _close(first, second, rel, floor=1e-9):
    if not (_is_num(first) and _is_num(second)):
        return False
    return abs(first - second) <= max(rel * abs(second), floor)


def _verdict(status, reasons=(), details=None):
    return {'verdict': status, 'reasons': list(reasons),
            'details': details if isinstance(details, dict) else {}}


def category(reference):
    """Score category from the reference's own analysis_kind."""
    kind = reference.get('analysis_kind')
    if kind in ('dc', 'ac', 'transient'):
        return 'numerical'
    if kind == 'clarification':
        return 'clarification'
    if kind == 'model_dependent':
        return 'model_dependent'
    return 'connectivity'


def _manifest_tasks(manifest_path):
    manifest = _read_json(manifest_path)
    if manifest is None or not isinstance(manifest.get('cases'), list):
        raise ScoreRefused('cannot read seed manifest %s' % manifest_path)
    tasks = {}
    for entry in manifest['cases']:
        if isinstance(entry, dict) and entry.get('id'):
            tasks[(entry.get('split'), entry['id'])] = \
                entry.get('task')
    return tasks


def _manifest_hashes(manifest_path):
    manifest = _read_json(manifest_path)
    if manifest is None or not isinstance(manifest.get('cases'), list):
        raise ScoreRefused('cannot read seed manifest %s' % manifest_path)
    hashes = {}
    for entry in manifest['cases']:
        if isinstance(entry, dict) and entry.get('id'):
            hashes[(entry.get('split'), entry['id'])] = \
                entry.get('image_sha256')
    return hashes


def load_reference(reference_dir, split, case_id):
    """Reference dict, or an error string when unusable."""
    path = Path(reference_dir) / split / ('%s.json' % case_id)
    reference = _read_json(path)
    if reference is None:
        return None, 'no reference %s/%s.json' % (split, case_id)
    if not isinstance(reference.get('graph'), dict):
        return None, 'reference %s has no graph' % case_id
    return reference, None


def check_image_hash(reference, manifest_hash, case_id):
    """None when the reference matches the hash the run verified."""
    expected = reference.get('image_sha256')
    if not isinstance(expected, str) or not expected:
        return 'reference %s has no image_sha256' % case_id
    if not isinstance(manifest_hash, str) or not manifest_hash:
        return 'manifest has no image hash for %s' % case_id
    if expected != manifest_hash:
        return ('reference image sha256 for %s does not match the run '
                'image hash' % case_id)
    return None


# ---------------------------------------------------------------------------
# Text atoms: numbers with units plus keywords from reference items.
# ---------------------------------------------------------------------------

_UNIT_TABLE = {
    'v': ('voltage', 1.0), 'mv': ('voltage', 1e-3),
    'kv': ('voltage', 1e3), 'uv': ('voltage', 1e-6),
    'a': ('current', 1.0), 'ma': ('current', 1e-3),
    'ua': ('current', 1e-6),
    'ohm': ('resistance', 1.0), 'ohms': ('resistance', 1.0),
    'kohm': ('resistance', 1e3), 'mohm': ('resistance', 1e6),
    'f': ('capacitance', 1.0), 'nf': ('capacitance', 1e-9),
    'uf': ('capacitance', 1e-6), 'pf': ('capacitance', 1e-12),
    'hz': ('frequency', 1.0), 'khz': ('frequency', 1e3),
    'mhz': ('frequency', 1e6),
    'h': ('inductance', 1.0), 'mh': ('inductance', 1e-3),
    's': ('time', 1.0), 'ms': ('time', 1e-3), 'us': ('time', 1e-6),
    'ns': ('time', 1e-9),
    'db': ('gain_db', 1.0), '%': ('ratio', 0.01),
}
_ATOM_RE = re.compile(r'''(?x)
    (?<![A-Za-z])
    (?: (?P<frac>\d+(?:\.\d+)?\s*/\s*\d+(?:\.\d+)?)
      | (?P<num>\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)
        \s*(?P<unit>m?[vVaA]|[kK]?[oOΩ]hm?s?|[kK]?Ω|[munµμp]?[fF]|[kKmM]?[hH]z|[mM]?[hH](?![zZ])|m?[sS]|[dD][bB]|%)?
    )''')
_TOKEN_RE = re.compile(r'[a-z0-9]+')
_ID_LIKE_RE = re.compile(r'\A[a-z]+\d+\Z')


def _number_atoms(text):
    """[(value_SI, dimension, raw)] for every number in the text."""
    atoms = []
    for match in _ATOM_RE.finditer(text or ''):
        if match.group('frac'):
            num, den = match.group('frac').split('/')
            den = float(den)
            if den == 0:
                continue
            atoms.append((float(num) / den, 'ratio',
                          match.group(0).strip()))
            continue
        raw_num = match.group('num')
        if raw_num is None:
            continue
        unit = (match.group('unit') or '').lower()
        if unit.startswith('µ') or unit.startswith('μ'):
            unit = 'u' + unit[1:]
        if unit in ('ω', 'kω'):
            unit = 'ohm' if unit == 'ω' else 'kohm'
        elif 'ω' in unit:
            unit = unit.replace('ω', 'ohm')
        if unit.endswith('ohms') and len(unit) > 4:
            unit = unit[:-1]
        if unit == '':
            atoms.append((float(raw_num), 'unitless',
                          match.group(0).strip()))
        elif unit in _UNIT_TABLE:
            dim, factor = _UNIT_TABLE[unit]
            atoms.append((float(raw_num) * factor, dim,
                          match.group(0).strip()))
    return atoms


def _keyword_atoms(text, keep_ids=False):
    """Significant lowercase tokens, minus stopwords (and id-likes)."""
    atoms = []
    for token in _TOKEN_RE.findall((text or '').lower()):
        if len(token) <= 2 or token in STOPWORDS:
            continue
        if not keep_ids and _ID_LIKE_RE.match(token):
            continue
        if token not in atoms:
            atoms.append(token)
    return atoms


def _numbers_match(expected, actual):
    """Every expected number atom has a tolerant match in actual atoms.

    dB and unitless ratio atoms match across the 20*log10 boundary.
    Returns (ok, missing_raw_list).
    """
    missing = []
    for value, dim, raw in expected:
        found = False
        for cand_value, cand_dim, _raw in actual:
            if dim == cand_dim and _close(cand_value, value,
                                          TEXT_REL_TOL):
                found = True
                break
            if {dim, cand_dim} == {'gain_db', 'ratio'} \
                    and value != 0 and cand_value != 0:
                linear = 10.0 ** (value / 20.0) if dim == 'gain_db' \
                    else value
                other = 10.0 ** (cand_value / 20.0) \
                    if cand_dim == 'gain_db' else cand_value
                if _close(other, linear, TEXT_REL_TOL):
                    found = True
                    break
            if {dim, cand_dim} == {'gain_db', 'unitless'} \
                    and value != 0 and cand_value != 0:
                linear = 10.0 ** (value / 20.0) if dim == 'gain_db' \
                    else value
                other = 10.0 ** (cand_value / 20.0) \
                    if cand_dim == 'gain_db' else cand_value
                if _close(other, linear, TEXT_REL_TOL):
                    found = True
                    break
        if not found:
            missing.append(raw)
    return not missing, missing


# ---------------------------------------------------------------------------
# Graphs: loading, anchors, renaming-tolerant pairing.
# ---------------------------------------------------------------------------

def _live_dir(live_case_id):
    try:
        folder = progress.directory(live_case_id)
    except (ValueError, KeyError, TypeError):
        return None
    return folder if folder.is_dir() else None


def _frozen_files(run_dir, case_id):
    return Path(run_dir) / 'cases' / ('%s_files' % case_id)


def load_frozen_graph(run_dir, case_id, version):
    if not isinstance(version, int):
        return None
    return _read_json(_frozen_files(run_dir, case_id) / 'graphs'
                      / ('v%d.json' % version))


def load_live_graph(live_case_id, version):
    folder = _live_dir(live_case_id)
    if folder is None or not isinstance(version, int):
        return None
    return _read_json(folder / 'graphs' / ('v%d.json' % version))


def load_graph_for_scoring(run_dir, case_id, live_case_id, version):
    """Frozen copy first, live case as fallback, else None."""
    graph = load_frozen_graph(run_dir, case_id, version)
    if isinstance(graph, dict):
        return graph, 'frozen'
    graph = load_live_graph(live_case_id, version)
    if isinstance(graph, dict):
        return graph, 'live case (not frozen)'
    return None, None


def load_frozen_reports(run_dir, case_id):
    folder = _frozen_files(run_dir, case_id) / 'reports'
    reports = {}
    if folder.is_dir():
        for path in sorted(folder.glob('r*.json')):
            record = _read_json(path)
            if isinstance(record, dict) and record.get('id'):
                reports[record['id']] = record
    return reports


def load_live_sim(live_case_id, sim_id):
    """(result, samples) from the live case, Nones when unavailable."""
    folder = _live_dir(live_case_id)
    if folder is None or not isinstance(sim_id, str):
        return None, None
    sim_dir = folder / 'simulations' / sim_id
    if not sim_dir.is_dir():
        return None, None
    return _read_json(sim_dir / 'result.json'), _read_json(
        sim_dir / 'samples.json')


def _agent_components(graph):
    """Drawn components: assumed supplies are terminals, not parts."""
    comps = {}
    raw = graph.get('components')
    raw = raw if isinstance(raw, list) else []
    for entry in raw:
        if not isinstance(entry, dict) \
                or not isinstance(entry.get('id'), str):
            continue
        origin = entry.get('origin')
        if origin == 'assumed':
            continue
        if origin == 'user_supplied' \
                and entry.get('type') in ('voltage_source',
                                          'current_source'):
            continue
        comps[entry['id']] = entry
    return comps


def _ref_components(reference):
    comps = {}
    raw = (reference.get('graph') or {}).get('components')
    raw = raw if isinstance(raw, list) else []
    for entry in raw:
        if isinstance(entry, dict) and isinstance(entry.get('id'), str):
            comps[entry['id']] = entry
    return comps


def _ref_anchors(reference):
    """Anchor node id -> terminal label text (ground, supplies, labels)."""
    graph = reference.get('graph') or {}
    anchors = {}
    for node in reference.get('ground_nodes') or []:
        if isinstance(node, str):
            anchors[node] = node
    for node in (reference.get('supplies') or {}):
        if isinstance(node, str):
            anchors.setdefault(node, node)
    labels = reference.get('terminal_labels') or {}
    if isinstance(labels, dict):
        for node, text in labels.items():
            if isinstance(node, str):
                anchors[node] = text if isinstance(text, str) else node
    nodes = graph.get('nodes') or []
    nodes = [node for node in nodes if isinstance(node, str)]
    return anchors, nodes


def _agent_node_labels(graph):
    """Agent node id -> set of lowercased names (id plus labels)."""
    names = {}
    raw = graph.get('nodes')
    raw = raw if isinstance(raw, list) else []
    for node in raw:
        if not isinstance(node, dict) or not isinstance(node.get('id'), str):
            continue
        claimed = {node['id'].lower()}
        labels = node.get('labels')
        labels = labels if isinstance(labels, list) else []
        for label in labels:
            if isinstance(label, str) and label:
                claimed.add(label.lower())
        names[node['id']] = claimed
    return names


def _claim_anchors(agent_graph, reference):
    """Seeded {agent_node: ref_node} plus ambiguity reasons.

    Each reference anchor (ground, supply, labelled terminal) should be
    claimed by exactly one agent node via its id or labels.
    """
    anchors, _nodes = _ref_anchors(reference)
    names = _agent_node_labels(agent_graph)
    seeds, problems = {}, []
    agent_ground = agent_graph.get('ground_node')
    grounds = [node for node in (reference.get('ground_nodes') or [])
               if isinstance(node, str)]
    if isinstance(agent_ground, str) and grounds:
        seeds[agent_ground] = grounds[0]
    for anchor, text in sorted(anchors.items()):
        if grounds and anchor == grounds[0]:
            continue
        wanted = {anchor.lower(), (text or '').lower()}
        claimants = sorted(nid for nid, claimed in names.items()
                           if wanted & claimed)
        if len(claimants) == 1:
            if claimants[0] in seeds and seeds[claimants[0]] != anchor:
                problems.append(
                    'terminal %s and %s share one agent node'
                    % (seeds[claimants[0]], anchor))
            else:
                seeds[claimants[0]] = anchor
        elif len(claimants) > 1:
            problems.append('terminal %s is claimed by %d agent nodes'
                            % (anchor, len(claimants)))
    return seeds, problems


def _type_class(ctype):
    """Component class for pairing: led and diode are one class.

    Polarity is still enforced: _ends_match keeps both types ordered.
    """
    if ctype in ('diode', 'led'):
        return 'diode'
    return ctype


def _endpoints(entry):
    nodes = entry.get('nodes')
    if isinstance(nodes, list) and len(nodes) == 2:
        return nodes[0], nodes[1]
    return None, None


def _ends_match(agent_entry, ref_entry, mapping):
    """Endpoint equality under mapping (order rules per type).

    A null terminal only matches a null terminal: asserting a
    connection the reference leaves unresolved (or vice versa) fails
    the pair. Null position matters for ordered types only.
    """
    ends_a = _endpoints(agent_entry)
    ends_r = _endpoints(ref_entry)
    nulls_a = sorted(node is None for node in ends_a)
    nulls_r = sorted(node is None for node in ends_r)
    if nulls_a != nulls_r:
        return False
    mapped = [mapping.get(node, node) for node in ends_a
              if isinstance(node, str)]
    wanted = [node for node in ends_r if isinstance(node, str)]
    if agent_entry.get('type') in ORDERED_TYPES:
        if (ends_a[0] is None) != (ends_r[0] is None):
            return False
        return mapped == wanted
    return sorted(mapped) == sorted(wanted)


def _base_value(entry, reference_side=False):
    if reference_side:
        value = entry.get('value')
        if value is None:
            return None
        if not _is_num(value):
            return None
        factor = graphlib.unit_factor(entry.get('type'),
                                      entry.get('unit'))
        if factor is None:
            return None
        return float(value) * factor
    try:
        return graphlib.normalize_value(entry)
    except (ValueError, TypeError, AttributeError):
        return None


def _values_match(agent_entry, ref_entry):
    """(ok, reason_or_None) for one paired component's value/model."""
    ctype = agent_entry.get('type')
    if _type_class(ctype) != _type_class(ref_entry.get('type')):
        return False, 'type %s vs reference %s' % (
            ctype, ref_entry.get('type'))
    if ctype in graphlib.MODEL_TYPES:
        agent_model = agent_entry.get('model')
        ref_model = ref_entry.get('model')
        if ref_model and agent_model != ref_model:
            return False, 'model %r vs reference %r' % (agent_model,
                                                        ref_model)
        return True, None
    if ctype not in graphlib.VALUE_TYPES:
        return True, None
    agent_value = _base_value(agent_entry)
    ref_value = _base_value(ref_entry, reference_side=True)
    if ref_value is None and agent_value is None:
        return True, None
    if ref_value is None:
        return False, 'value assigned where the reference is unreadable'
    if agent_value is None:
        return False, 'value missing where the reference reads a value'
    if _close(agent_value, ref_value, VALUE_REL_TOL):
        return True, None
    return False, 'value differs from the reference'


def _pair_all(agent_comps, ref_comps, mapping, check_values):
    """Greedy id-independent pairing; (pairs, unpaired_agent, unpaired_ref,
    value_problems)."""
    remaining = dict(agent_comps)
    pairs, value_problems = {}, []
    for rid in sorted(ref_comps):
        ref_entry = ref_comps[rid]
        candidates = []
        for aid in sorted(remaining):
            agent_entry = remaining[aid]
            if _type_class(agent_entry.get('type')) != _type_class(
                    ref_entry.get('type')):
                continue
            if not _ends_match(agent_entry, ref_entry, mapping):
                continue
            ok, _reason = _values_match(agent_entry, ref_entry)
            if check_values and not ok:
                continue
            candidates.append((not ok, aid))
        if not candidates:
            continue
        candidates.sort()
        found = candidates[0][1]
        pairs[rid] = found
        del remaining[found]
    if check_values:
        return pairs, sorted(remaining), \
            sorted(set(ref_comps) - set(pairs)), value_problems
    for rid, aid in pairs.items():
        ok, reason = _values_match(agent_comps[aid], ref_comps[rid])
        if not ok:
            value_problems.append('%s (%s): %s' % (aid, rid, reason))
    return pairs, sorted(remaining), \
        sorted(set(ref_comps) - set(pairs)), value_problems


def _used_nodes(comps):
    used = set()
    for entry in comps.values():
        for node in _endpoints(entry):
            if isinstance(node, str):
                used.add(node)
    return used


def _find_mapping(agent_graph, reference, seeds, check_values):
    """Anchor-pinned renaming search.

    Returns (mapping|None, capped, unpaired_agent, unpaired_ref,
    value_problems). capped means the search hit SEARCH_CAP.
    """
    agent_comps = _agent_components(agent_graph)
    ref_comps = _ref_components(reference)
    if len(agent_comps) != len(ref_comps):
        return None, False, sorted(agent_comps), sorted(ref_comps), []
    agent_nodes = sorted(_used_nodes(agent_comps))
    ref_nodes = sorted(_used_nodes(ref_comps))
    ground_a = agent_graph.get('ground_node')
    grounds_r = [node for node in (reference.get('ground_nodes') or [])
                 if isinstance(node, str)]
    if isinstance(ground_a, str) and ground_a not in agent_nodes:
        agent_nodes.append(ground_a)
    for node in grounds_r:
        if node not in ref_nodes:
            ref_nodes.append(node)
    fixed = {node: seeds[node] for node in seeds
             if node in agent_nodes and seeds[node] in ref_nodes}
    if len(set(fixed.values())) != len(fixed):
        return None, False, sorted(agent_comps), sorted(ref_comps), []
    rest_a = [node for node in agent_nodes if node not in fixed]
    rest_r = [node for node in ref_nodes if node not in set(fixed.values())]
    if len(rest_a) != len(rest_r):
        return None, False, sorted(agent_comps), sorted(ref_comps), []
    attempts = 0
    best = None
    for order in permutations(rest_r):
        attempts += 1
        if attempts > SEARCH_CAP:
            return None, True, [], [], []
        mapping = dict(fixed)
        mapping.update(zip(rest_a, order))
        pairs, extra_a, missing_r, _problems = _pair_all(
            agent_comps, ref_comps, mapping, check_values)
        if not extra_a and not missing_r and \
                len(pairs) == len(ref_comps):
            return mapping, False, [], [], []
        if best is None:
            best = (extra_a, missing_r)
    if best is None:
        best = ([], [])
    return None, False, best[0], best[1], []


def _invert(mapping):
    inverted = {}
    for agent_node, ref_node in mapping.items():
        inverted.setdefault(ref_node, agent_node)
    return inverted


# ---------------------------------------------------------------------------
# Dimensions: components and connectivity (shared graph core).
# ---------------------------------------------------------------------------

def score_graph_pair(agent_graph, reference):
    """Score one agent graph against the reference graph.

    Returns {'components': verdict, 'connectivity': verdict,
    'mapping': agent->ref node map or None, 'pairs': ref->agent comp
    map or None}. Ids may differ; anchors (ground, supplies, labelled
    terminals) must align.
    """
    if not isinstance(agent_graph, dict):
        neither = _verdict(REVIEW, ['no agent graph available'])
        return {'components': neither,
                'connectivity': _verdict(REVIEW, ['no agent graph available']),
                'mapping': None, 'pairs': None}
    seeds, seed_problems = _claim_anchors(agent_graph, reference)
    if seed_problems:
        failed = _verdict(
            FAIL, ['terminal anchors ambiguous: ' + '; '.join(
                seed_problems)])
        return {'components': failed,
                'connectivity': _verdict(
                    FAIL, ['terminal anchors ambiguous: ' + '; '.join(
                        seed_problems)]),
                'mapping': None, 'pairs': None}
    agent_comps = _agent_components(agent_graph)
    ref_comps = _ref_components(reference)
    if len(agent_comps) != len(ref_comps):
        failed = _verdict(FAIL, [
            '%d drawn agent components vs %d reference components'
            % (len(agent_comps), len(ref_comps))])
        return {'components': failed,
                'connectivity': _verdict(FAIL, [
                    '%d drawn agent components vs %d reference components'
                    % (len(agent_comps), len(ref_comps))]),
                'mapping': None, 'pairs': None}
    mapping, capped, extra_a, missing_r, _vp = _find_mapping(
        agent_graph, reference, seeds, False)
    if capped:
        neither = _verdict(REVIEW, ['node mapping search exceeded %d '
                                    'tries; needs human review' % SEARCH_CAP])
        return {'components': neither,
                'connectivity': _verdict(
                    REVIEW, ['node mapping search exceeded %d tries; needs '
                             'human review' % SEARCH_CAP]),
                'mapping': None, 'pairs': None}
    if mapping is None:
        free, free_capped, _e, _m, _v = _find_mapping(
            agent_graph, reference, {}, False)
        if free is not None and not free_capped:
            reason = ('topology matches only under a different terminal '
                      'assignment; OUT/supply/ground labels do not align')
        elif extra_a or missing_r:
            reason = 'no topology match under renaming (unpaired agent: %s; \
unpaired reference: %s)' % (', '.join(extra_a) or 'none',
                             ', '.join(missing_r) or 'none')
        else:
            reason = 'no topology match under node renaming'
        failed = _verdict(FAIL, [reason])
        return {'components': failed,
                'connectivity': _verdict(FAIL, [reason]),
                'mapping': None, 'pairs': None}
    pairs, _extra, _missing, value_problems = _pair_all(
        agent_comps, ref_comps, mapping, False)
    connectivity = _verdict(
        PASS, ['%d components pair under node renaming; terminals align'
               % len(pairs)],
        details={'mapping': mapping, 'pairs': pairs})
    if value_problems:
        components = _verdict(FAIL, value_problems,
                              details={'mapping': mapping, 'pairs': pairs})
    else:
        components = _verdict(
            PASS, ['%d components match by type, value and connections'
                   % len(pairs)],
            details={'mapping': mapping, 'pairs': pairs})
    return {'components': components, 'connectivity': connectivity,
            'mapping': mapping, 'pairs': pairs}


# ---------------------------------------------------------------------------
# Dimension: numerical results.
# ---------------------------------------------------------------------------

def _cited_sims(report, section):
    block = report.get(section)
    if not isinstance(block, dict):
        return []
    sims = block.get('sim_ids')
    return [sid for sid in sims] if isinstance(sims, list) else []


def _completed_sim(live_case_id, sim_id, want_type):
    result, samples = load_live_sim(live_case_id, sim_id)
    if not isinstance(result, dict) or result.get('status') != 'completed':
        return None, None
    analysis = result.get('analysis')
    if not isinstance(analysis, dict) or analysis.get('type') != want_type:
        return None, None
    return result, samples


def _find_cited_sim(report, live_case_id, want_type):
    for sid in _cited_sims(report, 'original'):
        result, samples = _completed_sim(live_case_id, sid, want_type)
        if result is not None:
            return sid, result, samples
    return None, None, None


def _op_value(measurements, agent_node):
    if not isinstance(measurements, dict):
        return None
    entry = measurements.get('V(%s)' % agent_node)
    if isinstance(entry, dict) and _is_num(entry.get('value')):
        return float(entry['value'])
    return None


def _score_dc_block(ref_dc, report, live_case_id, mapping, pairs,
                    agent_graph, reference, tolerances):
    """Compare reference dc voltages (and probed currents).

    Supply and ground nodes are boundary conditions: compared when the
    agent probed them, otherwise skipped with a note.
    """
    reasons, notes = [], []
    _sid, result, _samples = _find_cited_sim(report, live_case_id, 'op')
    if result is None:
        return FAIL, ['no completed cited op simulation for dc results'], \
            notes
    measurements = result.get('measurements')
    tol = tolerances.get('dc_voltage_abs_v', 0.001)
    tol = tol if _is_num(tol) else 0.001
    current_tol = tolerances.get('current_abs_a', 1e-6)
    current_tol = current_tol if _is_num(current_tol) else 1e-6
    voltages = ref_dc.get('node_voltages_v')
    voltages = voltages if isinstance(voltages, dict) else {}
    if not voltages:
        return REVIEW, [], ['reference dc block has no node voltages']
    ref_comps = _ref_components(reference)
    trivial = set(reference.get('ground_nodes') or {}) | set(
        (reference.get('supplies') or {}).keys())
    inverted = _invert(mapping or {})
    ground_a = agent_graph.get('ground_node')
    status = PASS
    for ref_node in sorted(voltages):
        expected = voltages[ref_node]
        if not _is_num(expected):
            status = REVIEW
            notes.append('reference voltage for %s is not numeric'
                         % ref_node)
            continue
        agent_node = inverted.get(ref_node)
        if agent_node is None:
            status = FAIL
            reasons.append('no agent node maps to reference node %s'
                           % ref_node)
            continue
        if isinstance(ground_a, str) and agent_node == ground_a:
            actual = 0.0
        else:
            actual = _op_value(measurements, agent_node)
        if actual is None:
            if ref_node in trivial:
                notes.append('%s not probed (supply/ground; skipped)'
                             % ref_node)
                continue
            status = FAIL
            reasons.append('cited op simulation does not probe %s'
                           % agent_node)
            continue
        if abs(actual - expected) > tol:
            status = FAIL
            reasons.append('%s: simulated %.4g V vs reference %.4g V '
                           '(tol %.4g V)' % (ref_node, actual, expected,
                                             tol))
    agent_comps = _agent_components(agent_graph)
    for key in ('resistor_currents_a', 'led_currents_a'):
        currents = ref_dc.get(key)
        currents = currents if isinstance(currents, dict) else {}
        for ref_comp, expected in sorted(currents.items()):
            if not _is_num(expected):
                continue
            aid = (pairs or {}).get(ref_comp)
            if aid is None:
                continue
            entry = measurements.get('I(%s)' % aid) \
                if isinstance(measurements, dict) else None
            if not isinstance(entry, dict) or not _is_num(entry.get('value')):
                notes.append('agent did not probe current through %s' % aid)
                continue
            actual = float(entry['value'])
            if abs(actual - expected) > current_tol and not (
                    _order_flipped(agent_comps.get(aid),
                                   ref_comps.get(ref_comp), mapping or {})
                    and abs(-actual - expected) <= current_tol):
                status = FAIL
                reasons.append('%s current: simulated %.4g A vs reference '
                               '%.4g A' % (ref_comp, actual, expected))
    if status == PASS and not reasons:
        reasons.append('all %d reference node voltages match within %.4g V'
                       % (len(voltages), tol))
    return status, reasons, notes


def _order_flipped(agent_entry, ref_entry, mapping):
    """True when the agent's terminal order is reversed vs the reference."""
    if not isinstance(agent_entry, dict) or not isinstance(ref_entry, dict):
        return False
    ends_a = [node for node in _endpoints(agent_entry)
              if isinstance(node, str)]
    ends_r = [node for node in _endpoints(ref_entry)
              if isinstance(node, str)]
    if len(ends_a) != 2 or len(ends_r) != 2:
        return False
    mapped = [mapping.get(node, node) for node in ends_a]
    return mapped == list(reversed(ends_r))


def _complex_series(values):
    """[(magnitude, phase_deg)] from frozen sample values."""
    series = []
    for value in values or []:
        if isinstance(value, (list, tuple)) and len(value) == 2 \
                and _is_num(value[0]) and _is_num(value[1]):
            real, imag = float(value[0]), float(value[1])
        elif _is_num(value):
            real, imag = float(value), 0.0
        else:
            return None
        series.append((math.hypot(real, imag),
                       math.degrees(math.atan2(imag, real))))
    return series


def _nearest_index(scale, target, rel_tol):
    best, best_pos = None, None
    for pos, value in enumerate(scale):
        if not _is_num(value) or target == 0:
            continue
        error = abs(value - target) / abs(target)
        if best is None or error < best:
            best, best_pos = error, pos
    if best is not None and best <= rel_tol:
        return best_pos
    return None


def _phase_close(agent_deg, ref_deg, tol_deg):
    if not (_is_num(agent_deg) and _is_num(ref_deg) and _is_num(tol_deg)):
        return False
    delta = abs((agent_deg - ref_deg + 180.0) % 360.0 - 180.0)
    return delta <= tol_deg


def _score_ac_block(ref_ac, report, live_case_id, mapping, reference,
                    tolerances):
    """Compare ac samples, low-frequency gain and cutoff."""
    reasons, notes = [], []
    _sid, result, samples = _find_cited_sim(report, live_case_id, 'ac')
    if result is None:
        return FAIL, ['no completed cited ac simulation for ac results'], \
            notes
    scale = (samples.get('scale') or {}).get('values') \
        if isinstance(samples, dict) else None
    data = (samples.get('data') or {}) if isinstance(samples, dict) else {}
    scale = [float(v) for v in scale] \
        if isinstance(scale, list) and all(_is_num(v) for v in scale) \
        else []
    inverted = _invert(mapping or {})
    out_node = inverted.get('OUT')
    if out_node is None:
        anchors, _nodes = _ref_anchors(reference)
        outs = [node for node, text in anchors.items()
                if text and text.lower() == 'out']
        out_node = inverted.get(outs[0]) if outs else None
    if out_node is None:
        return REVIEW, [], ['no agent node maps to reference OUT']
    out_entry = data.get('V(%s)' % out_node)
    out_series = _complex_series((out_entry or {}).get('values'))
    if not scale or out_series is None or len(out_series) != len(scale):
        return REVIEW, [], ['cited ac simulation has no usable OUT samples']
    out_ref = None
    for ref_node, agent_node in (inverted or {}).items():
        if agent_node == out_node:
            out_ref = ref_node
            break
    vin_node = None
    for ref_node, agent_node in (inverted or {}).items():
        if ref_node != out_ref and ref_node in (reference.get('supplies')
                                                or {}):
            vin_node = agent_node
            break
    vin_series = None
    if vin_node is not None:
        vin_entry = data.get('V(%s)' % vin_node)
        vin_series = _complex_series((vin_entry or {}).get('values'))
        if vin_series is None or len(vin_series) != len(scale):
            vin_series = None
    if vin_series is None:
        notes.append('input probe absent; gain uses |V(OUT)| for the 1 V '
                     'ac source our netlists apply')
    gain_tol = tolerances.get('ac_gain_abs', 0.002)
    gain_tol = gain_tol if _is_num(gain_tol) else 0.002
    freq_tol = tolerances.get('frequency_relative', 0.02)
    freq_tol = freq_tol if _is_num(freq_tol) else 0.02
    phase_tol = tolerances.get('phase_abs_deg', 1.0)
    phase_tol = phase_tol if _is_num(phase_tol) else 1.0
    ref_samples = ref_ac.get('samples')
    ref_samples = ref_samples if isinstance(ref_samples, list) else []
    if not ref_samples:
        return REVIEW, [], ['reference ac block has no samples']
    status, compared = PASS, 0
    for sample in ref_samples:
        if not isinstance(sample, dict):
            continue
        freq = sample.get('frequency_hz')
        expected_gain = sample.get('gain_v_per_v')
        if not _is_num(freq) or not _is_num(expected_gain):
            continue
        pos = _nearest_index(scale, freq, freq_tol)
        if pos is None:
            notes.append('no agent sample near %g Hz' % freq)
            continue
        out_mag, out_phase = out_series[pos]
        if vin_series is not None:
            vin_mag = vin_series[pos][0]
            gain = out_mag / vin_mag if vin_mag else None
        else:
            gain = out_mag
        if gain is None:
            notes.append('input magnitude is zero near %g Hz' % freq)
            continue
        compared += 1
        if abs(gain - expected_gain) > gain_tol:
            status = FAIL
            reasons.append('gain at %g Hz: simulated %.4g vs reference '
                           '%.4g (tol %.4g)' % (freq, gain, expected_gain,
                                                gain_tol))
        expected_phase = sample.get('phase_deg')
        if _is_num(expected_phase) and abs(expected_gain) >= 1e-3:
            if not _phase_close(out_phase, expected_phase, phase_tol):
                status = FAIL
                reasons.append('phase at %g Hz: simulated %.2f deg vs '
                               'reference %.2f deg (tol %.2f deg)'
                               % (freq, out_phase, expected_phase,
                                  phase_tol))
        elif _is_num(expected_phase):
            notes.append('phase at %g Hz skipped (transmission zero)'
                         % freq)
    low_gain = ref_ac.get('low_frequency_gain')
    measurements = result.get('measurements')
    out_summary = measurements.get('V(%s)' % out_node) \
        if isinstance(measurements, dict) else None
    if _is_num(low_gain) and isinstance(out_summary, dict) \
            and _is_num(out_summary.get('mag_first')):
        if abs(out_summary['mag_first'] - low_gain) > gain_tol:
            status = FAIL
            reasons.append('low-frequency gain: simulated %.4g vs '
                           'reference %.4g' % (out_summary['mag_first'],
                                               low_gain))
    cutoff = ref_ac.get('cutoff_3db_relative_to_low_gain_hz')
    if _is_num(cutoff) and isinstance(out_summary, dict):
        agent_cutoff = out_summary.get('f3db_hz')
        if _is_num(agent_cutoff):
            if not _close(agent_cutoff, cutoff, freq_tol):
                status = FAIL
                reasons.append('cutoff: simulated %g Hz vs reference %g '
                               'Hz' % (agent_cutoff, cutoff))
        else:
            notes.append('agent simulation reports no -3 dB cutoff')
    if not compared:
        return REVIEW, reasons, notes + ['no reference sample frequency '
                                         'matched']
    if status == PASS and not reasons:
        reasons.append('%d ac sample(s) match within tolerance' % compared)
    return status, reasons, notes


def _score_transient_block(ref_tran, report, live_case_id, mapping,
                           tolerances):
    """Compare final transient node voltages."""
    reasons, notes = [], []
    _sid, result, _samples = _find_cited_sim(report, live_case_id, 'tran')
    if result is None:
        return FAIL, ['no completed cited transient simulation'], notes
    measurements = result.get('measurements')
    tol = tolerances.get('transient_voltage_abs_v', 0.01)
    tol = tol if _is_num(tol) else 0.01
    finals = ref_tran.get('final_node_voltages_v')
    finals = finals if isinstance(finals, dict) else {}
    if not finals:
        return REVIEW, [], ['reference transient block has no finals']
    inverted = _invert(mapping or {})
    status = PASS
    for ref_node in sorted(finals):
        expected = finals[ref_node]
        if not _is_num(expected):
            status = REVIEW
            notes.append('reference final for %s is not numeric'
                         % ref_node)
            continue
        agent_node = inverted.get(ref_node)
        if agent_node is None:
            status = FAIL
            reasons.append('no agent node maps to reference node %s'
                           % ref_node)
            continue
        entry = measurements.get('V(%s)' % agent_node) \
            if isinstance(measurements, dict) else None
        if not isinstance(entry, dict) or not _is_num(entry.get('final')):
            status = FAIL
            reasons.append('cited transient simulation has no final for '
                           '%s' % agent_node)
            continue
        if abs(entry['final'] - expected) > tol:
            status = FAIL
            reasons.append('%s final: simulated %.4g V vs reference %.4g '
                           'V (tol %.4g V)' % (ref_node, entry['final'],
                                               expected, tol))
    if ref_tran.get('settling_time_2pct_s') is not None:
        notes.append('settling time not compared (agent reports no '
                     'settling metric)')
    if status == PASS and not reasons:
        reasons.append('all %d transient finals match within %.4g V'
                       % (len(finals), tol))
    return status, reasons, notes


_MODEL_WORD_RE = re.compile(r'\bmodel')
_ILLUSTRATIVE_RE = re.compile(r'\billustrative')
_CONDITIONAL_RE = re.compile(r'\bconditional')
_STANDIN_RE = re.compile(r'\bstand[\s-]+in\b')
_DEPEND_RE = re.compile(r'\bdepend')
_ALLOW_RE = re.compile(r'\ballow')
_MEASURE_VALUE_KEYS = ('value', 'min', 'max', 'final')
_REQUESTABLE_DIMS = ('voltage', 'current', 'resistance', 'capacitance',
                     'inductance', 'frequency', 'time', 'gain_db')
_TASK_VERB_RE = re.compile(r'\b(estimat\w*|calculat\w*|find\w*|'
                           r'determin\w*|comput\w*|measur\w*)\b')
_TASK_AC_RE = re.compile(r'\bac\b|\b[km]?hz\b|bode|frequenc(?:y|ies)')
_TASK_TRAN_RE = re.compile(r'\btransient\b|\bstep\b|\b[mn]s\b')
_TASK_DC_RE = re.compile(r'\bdc\b')
_QUANTITY_DIM_RE = (
    (re.compile(r'\bcurrents?\b'), 'current'),
    (re.compile(r'\bvoltages?\b'), 'voltage'),
    (re.compile(r'\bresistance\b'), 'resistance'),
    (re.compile(r'\bcapacitance\b'), 'capacitance'),
    (re.compile(r'\binductance\b'), 'inductance'),
    (re.compile(r'\bfrequenc(?:y|ies)\b'), 'frequency'),
    (re.compile(r'\bcutoff\b'), 'frequency'),
    (re.compile(r'\bbandwidth\b'), 'frequency'),
)
# 'current' as an adjective ("current design") requests no numbers.
_CURRENT_ADJECTIVE_RE = re.compile(
    r'\bcurrents?\s+(?:design|circuit|state|status|setup|'
    r'version|configuration|picture|image|drawing)\b')


def _unit_dim(unit):
    """Dimension for a reference measurement unit, or None."""
    if not isinstance(unit, str):
        return None
    key = unit.lower()
    if key in _UNIT_TABLE:
        return _UNIT_TABLE[key][0]
    for alias, dim in (('volt', 'voltage'), ('volts', 'voltage'),
                       ('amp', 'current'), ('amps', 'current'),
                       ('second', 'time'), ('seconds', 'time')):
        if key == alias:
            return dim
    return None


def _task_quantities(task):
    """Dimensions the task text asks to estimate/calculate/find/...."""
    lowered = ' ' + (task or '').lower() + ' '
    if _TASK_VERB_RE.search(lowered) is None:
        return set()
    dims = set()
    for pattern, dim in _QUANTITY_DIM_RE:
        for match in pattern.finditer(lowered):
            if dim == 'current' and _CURRENT_ADJECTIVE_RE.match(
                    lowered, match.start()):
                continue
            dims.add(dim)
    return dims


def _requested_analyses(reference, task):
    """reference_results block keys to score, or None for every block.

    The reference analysis_kind selects the block (dc, ac or
    transient); without a kind the task text is scanned for analysis
    markers. The conditional LED example is orthogonal to the analysis
    kind and is always scored when present. Returns None when nothing
    selects, preserving the score-everything behaviour.
    """
    kind = reference.get('analysis_kind') if isinstance(reference,
                                                        dict) else None
    if kind == 'dc':
        return {'dc'}
    if kind == 'ac':
        return {'ac'}
    if kind == 'transient':
        return {'transient'}
    if kind is not None:
        return None
    lowered = ' %s ' % (task or '').lower()
    inferred = set()
    if _TASK_AC_RE.search(lowered) is not None:
        inferred.add('ac')
    if _TASK_TRAN_RE.search(lowered) is not None:
        inferred.add('transient')
    if _TASK_DC_RE.search(lowered) is not None:
        inferred.add('dc')
    return inferred or None


def _requested_dims(reference, task):
    """Dimensions with requested numerical results.

    Union of reference measurement units, dimensions of numbers in
    reference expected findings (unitless and ratio atoms excluded:
    formula fragments and tolerances request nothing), and quantities
    named by task verbs.
    """
    dims = set()
    for entry in (reference.get('measurements') or []):
        if isinstance(entry, dict):
            dim = _unit_dim(entry.get('unit'))
            if dim is not None:
                dims.add(dim)
    for item in (reference.get('expected_findings') or []):
        if isinstance(item, str):
            for _value, dim, _raw in _number_atoms(item):
                if dim in _REQUESTABLE_DIMS:
                    dims.add(dim)
    dims |= _task_quantities(task)
    return dims


def _report_basis_text(report):
    """Summary + finding claims + assumptions in one string."""
    parts = []
    if not isinstance(report, dict):
        return ''
    if isinstance(report.get('summary'), str):
        parts.append(report['summary'])
    for finding in report.get('findings') or []:
        if isinstance(finding, dict) \
                and isinstance(finding.get('claim'), str):
            parts.append(finding['claim'])
    for entry in report.get('assumptions') or []:
        if isinstance(entry, str):
            parts.append(entry)
        elif isinstance(entry, dict):
            for key in ('text', 'note', 'assumption'):
                if isinstance(entry.get(key), str):
                    parts.append(entry[key])
    return '\n'.join(parts)


def _graph_models(agent_graph):
    """Model names on the scored graph's diode/led components."""
    models = set()
    for entry in (agent_graph or {}).get('components') or []:
        if isinstance(entry, dict) \
                and entry.get('type') in ('diode', 'led'):
            model = entry.get('model')
            if isinstance(model, str) and model:
                models.add(model)
    return models


def _model_basis(report, agent_graph):
    """Signals for a report-declared illustrative model."""
    text = _report_basis_text(report).lower()
    models = _graph_models(agent_graph)
    model_word = _MODEL_WORD_RE.search(text) is not None
    return {
        'models': sorted(models),
        'named': any(model.lower() in text for model in models),
        'illustrative': _ILLUSTRATIVE_RE.search(text) is not None,
        'conditional': _CONDITIONAL_RE.search(text) is not None,
        'standin': _STANDIN_RE.search(text) is not None,
        'model_word': model_word,
        'dependence': model_word
        and _DEPEND_RE.search(text) is not None,
    }


def _own_model_declared(report, agent_graph):
    """(declared, reason) for the report's own illustrative model.

    Counts as declared when the summary, findings or assumptions name
    the graph's model or use illustrative/stand-in model wording, or
    when the scored graph carries a model and the report states model
    dependence.
    """
    basis = _model_basis(report, agent_graph)
    if basis['named']:
        return True, 'report names model %s' % ', '.join(basis['models'])
    if (basis['illustrative'] and basis['model_word']) \
            or basis['standin']:
        return True, 'report declares an illustrative/stand-in model'
    if basis['models'] and basis['dependence']:
        return True, ('scored graph carries model %s and the report '
                      'states model dependence'
                      % ', '.join(basis['models']))
    return False, ''


def _sim_measurement_numbers(live_case_id, sim_ids):
    """[(value_SI, dimension)] from completed op/dc/tran measurements."""
    found = []
    for sid in sim_ids or []:
        if not isinstance(sid, str):
            continue
        result, _samples = load_live_sim(live_case_id, sid)
        if not isinstance(result, dict) or result.get('status') != \
                'completed':
            continue
        analysis = result.get('analysis')
        if not isinstance(analysis, dict) \
                or analysis.get('type') not in ('op', 'dc', 'tran'):
            continue
        measurements = result.get('measurements')
        if not isinstance(measurements, dict):
            continue
        for entry in measurements.values():
            if not isinstance(entry, dict):
                continue
            unit = entry.get('unit')
            dim = None
            if isinstance(unit, str):
                low = unit.lower()
                if low.startswith('v'):
                    dim = 'voltage'
                elif low.startswith('a'):
                    dim = 'current'
            if dim is None:
                continue
            for key in _MEASURE_VALUE_KEYS:
                value = entry.get(key)
                if _is_num(value):
                    found.append((float(value), dim))
    return found


def _score_model_consistency(report, live_case_id, section_sids,
                             restrict_sids=None, requested=()):
    """Reported measured numbers vs cited sim measurements.

    PASS when every dimensioned number in a measured finding matches a
    same-dimension sim measurement within TEXT_REL_TOL; FAIL on
    mismatch, and FAIL "requested quantity not given" when a requested
    dimension has no reported number at all; REVIEW when nothing is
    checkable. Calculated findings are skipped: derived numbers
    (deltas, KCL sums) cannot be re-derived deterministically.
    """
    if not isinstance(report, dict):
        return REVIEW, ['no report to check']
    status = PASS
    reasons = []
    checked = 0
    present = set()
    for finding in report.get('findings') or []:
        if not isinstance(finding, dict) \
                or finding.get('kind') != 'measured':
            continue
        fid = finding.get('id') or '?'
        own = [sid for sid in finding.get('sim_ids') or []
               if isinstance(sid, str)]
        if restrict_sids is not None and own \
                and not (set(own) & set(restrict_sids)):
            continue
        atoms = [(value, dim, raw)
                 for value, dim, raw in
                 _number_atoms(finding.get('claim'))
                 if dim in ('voltage', 'current')]
        for _value, dim, _raw in _number_atoms(finding.get('claim')):
            if dim in _REQUESTABLE_DIMS:
                present.add(dim)
        if not atoms:
            continue
        candidates = _sim_measurement_numbers(live_case_id,
                                              own or section_sids)
        if not candidates:
            status = _worst(status, REVIEW)
            reasons.append('%s cites no completed sim; cannot check'
                           % fid)
            continue
        for value, dim, raw in atoms:
            checked += 1
            if not any(cdim == dim and _close(cval, value, TEXT_REL_TOL)
                       for cval, cdim in candidates):
                status = FAIL
                reasons.append('%s states %s with no matching sim %s'
                               % (fid, raw, dim))
    for dim in sorted(set(requested)):
        if dim not in present:
            status = FAIL
            reasons.append('requested quantity not given (no %s reported)'
                           % dim)
    if status == PASS and not checked:
        return REVIEW, ['measured findings state no numbers with units']
    if status == PASS:
        reasons.append('all %d reported numbers match the cited sims'
                       % checked)
    return status, reasons


def _conditional_declared(agent_text, voltages):
    """True when the report declares the example behind these voltages.

    The reference only gives numbers for its example model, so a blank
    report cannot be judged: consistency with a declared model needs a
    human. Matches the example's node voltages quoted as numbers.
    """
    voltages = voltages if isinstance(voltages, dict) else {}
    expected = [value for value in voltages.values() if _is_num(value)]
    if not expected:
        return None
    atoms = _number_atoms(agent_text or '')
    volts = [value for value, dim, _raw in atoms if dim == 'voltage']
    mentioned = sum(1 for value in expected if value != 0 and any(
        _close(cand, value, TEXT_REL_TOL) for cand in volts))
    if mentioned >= min(2, len([v for v in expected if v != 0])):
        return True
    lowered = (agent_text or '').lower()
    if 'constant' in lowered and 'drop' in lowered:
        return True
    return False


def _report_text(report):
    """All agent prose in one string (summary, findings, assumptions...)."""
    parts = []
    if not isinstance(report, dict):
        return ''
    for key in ('summary',):
        value = report.get(key)
        if isinstance(value, str):
            parts.append(value)
    for finding in report.get('findings') or []:
        if isinstance(finding, dict) and isinstance(finding.get('claim'),
                                                    str):
            parts.append(finding['claim'])
    for entry in report.get('assumptions') or []:
        if isinstance(entry, str):
            parts.append(entry)
        elif isinstance(entry, dict):
            for key in ('text', 'note', 'assumption'):
                if isinstance(entry.get(key), str):
                    parts.append(entry[key])
    for entry in report.get('unresolved') or []:
        if isinstance(entry, dict) and isinstance(entry.get('text'), str):
            parts.append(entry['text'])
    for alt in report.get('alternatives') or []:
        if isinstance(alt, dict) and isinstance(alt.get('description'),
                                                str):
            parts.append(alt['description'])
    return '\n'.join(parts)


_UNSUPPORTED_RE = re.compile(r'\bunsupported\b', re.IGNORECASE)
_OUT_NODE_RE = re.compile(r'\bOUT\b')
_OUT_OF_RE = re.compile(r'\bout of\b', re.IGNORECASE)
_UNABLE_RE = re.compile(r'\b(unable|impossible)\b', re.IGNORECASE)
_OUT_CLAIM_DIMS = frozenset(('voltage', 'current', 'gain_db', 'ratio',
                             'unitless'))


def _out_claim_numbers(agent_text):
    """Raw number strings claimed for OUT (unsupported-case check).

    A sentence counts when it names the uppercase node label OUT and
    gives OUT an explicit value: a number with a voltage, current or
    gain unit (V, mV, kV, A, mA, uA, dB) or an "OUT = N" / "OUT is N"
    / "V(OUT) N" construction. Component values (k, M, ohm, F, H) and
    part names (R1, Q1, 1N4148) never count. Negated sentences ('OUT
    is unknown', 'cannot be determined') and the 'out of' phrase make
    no claim.
    """
    found = []
    for part in re.split(r'(?<!\d)[.!?;\n]+|[.!?;\n]+(?!\d)',
                          agent_text or ''):
        if _OUT_NODE_RE.search(part) is None:
            continue
        if _OUT_OF_RE.search(part) is not None:
            continue
        if _NEGATION_RE.search(part.lower()) is not None:
            continue
        if _UNABLE_RE.search(part) is not None:
            continue
        for _value, dim, raw in _number_atoms(part):
            if dim in ('voltage', 'current', 'gain_db'):
                found.append(raw)
        for match in re.finditer(
                r'(?:\bOUT\s*(?:=|[iI][sS]\b)|V\(\s*OUT\s*\))'
                r'\s*=?\s*(?:about\s+|approximately\s+|around\s+)?'
                r'[+-]?(\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)', part):
            rest = part[match.end(1):]
            if re.match(r'\s*[A-Za-z\xb5\u03bc\u03a9]', rest):
                continue
            found.append(match.group(1))
    return found


def _score_unsupported_numerical(ctx):
    """Numerical verdict when the reference expects 'unsupported'.

    Passes when the final report marks the circuit unsupported (via
    analysis_status or prose) and makes no numerical claim for the
    asked quantity. A verified report with a numerical OUT claim fails
    here, which score_verification then counts as wrongly accepted.
    """
    report = ctx.get('report') or {}
    agent_text = ctx.get('agent_text') or ''
    status = report.get('analysis_status')
    marked = status == 'unsupported' or \
        _UNSUPPORTED_RE.search(agent_text) is not None
    if not marked:
        return _verdict(FAIL, ['reference expects the circuit to be '
                               'reported as unsupported, but the report '
                               'neither sets analysis_status to '
                               "'unsupported' nor says so"],
                        {'analysis_status': status})
    claims = _out_claim_numbers(agent_text)
    if claims:
        return _verdict(FAIL, ['report marks the circuit unsupported but '
                               'still claims numerical value(s) for OUT: '
                               + ', '.join(sorted(set(claims)))],
                        {'analysis_status': status})
    return _verdict(PASS, ['circuit reported as unsupported with no '
                           'numerical claim for the asked quantity'],
                    {'analysis_status': status})


def _has_assumptions(report):
    assumptions = report.get('assumptions') if isinstance(report, dict) \
        else None
    return isinstance(assumptions, list) and len(assumptions) > 0


def score_numerical(ctx):
    """Numerical dimension verdict for a scored case context.

    ctx holds reference, report, live_case_id, mapping, pairs,
    agent_graph, agent_text. Blocks dispatch on reference_results keys.
    """
    reference = ctx['reference']
    results = reference.get('reference_results')
    results = results if isinstance(results, dict) else {}
    tolerances = reference.get('scoring_tolerances')
    tolerances = tolerances if isinstance(tolerances, dict) else {}
    variants = [variant for variant in (reference.get('variants') or [])
                if isinstance(variant, dict)]
    blocks = [key for key in ('dc', 'ac', 'transient',
                              'conditional_led_example')
              if isinstance(results.get(key), dict)]
    wanted = _requested_analyses(reference, ctx.get('task'))
    skipped = []
    if wanted is not None:
        skipped = [key for key in blocks
                   if key in ('dc', 'ac', 'transient')
                   and key not in wanted]
        blocks = [key for key in blocks if key not in skipped]
    if not blocks and not variants:
        if skipped:
            return _verdict(
                NA, ['reference blocks not requested for this analysis'])
        return _verdict(NA, ['reference states no numbers to compare'])
    if ctx.get('mapping') is None:
        return _verdict(REVIEW, ['no node mapping; numbers cannot be '
                                 'aligned'])
    if (reference.get('assumptions') and not _has_assumptions(
            ctx.get('report') or {})):
        return _verdict(REVIEW, ['reference states assumptions but the '
                                 'report lists none; cannot confirm '
                                 'matching assumptions'])
    reasons, notes, details = [], [], {}
    overall = PASS
    for key in skipped:
        details[key] = NA
        notes.append('%s: block not requested for this analysis' % key)
    if 'dc' in blocks:
        status, block_reasons, block_notes = _score_dc_block(
            results['dc'], ctx['report'], ctx['live_case_id'],
            ctx['mapping'], ctx.get('pairs'), ctx['agent_graph'],
            reference, tolerances)
        reasons.extend('dc: ' + reason for reason in block_reasons)
        notes.extend('dc: ' + note for note in block_notes)
        overall = _worst(overall, status)
        details['dc'] = status
    if 'ac' in blocks:
        status, block_reasons, block_notes = _score_ac_block(
            results['ac'], ctx['report'], ctx['live_case_id'],
            ctx['mapping'], reference, tolerances)
        reasons.extend('ac: ' + reason for reason in block_reasons)
        notes.extend('ac: ' + note for note in block_notes)
        overall = _worst(overall, status)
        details['ac'] = status
    if 'transient' in blocks:
        status, block_reasons, block_notes = _score_transient_block(
            results['transient'], ctx['report'], ctx['live_case_id'],
            ctx['mapping'], tolerances)
        reasons.extend('transient: ' + reason for reason in block_reasons)
        notes.extend('transient: ' + note for note in block_notes)
        overall = _worst(overall, status)
        details['transient'] = status
    if 'conditional_led_example' in blocks:
        block = results['conditional_led_example'].get('dc') or {}
        declared = _conditional_declared(
            ctx.get('agent_text'), block.get('node_voltages_v'))
        if declared is None:
            overall = _worst(overall, REVIEW)
            reasons.append('conditional example has no usable numbers')
        elif declared:
            status, block_reasons, block_notes = _score_dc_block(
                block, ctx['report'], ctx['live_case_id'], ctx['mapping'],
                ctx.get('pairs'), ctx['agent_graph'], reference,
                tolerances)
            reasons.extend('conditional LED model: ' + reason
                           for reason in block_reasons)
            notes.extend('conditional LED model: ' + note
                         for note in block_notes)
            overall = _worst(overall, status)
            details['conditional'] = status
        else:
            own, _why = _own_model_declared(ctx.get('report'),
                                            ctx.get('agent_graph'))
            if not own:
                overall = _worst(overall, REVIEW)
                reasons.append('report does not declare the illustrative '
                               'LED model; consistency with its own model '
                               'needs human review')
                details['conditional'] = REVIEW
            else:
                report = ctx.get('report') or {}
                orig_sids = _cited_sims(report, 'original')
                requested = _requested_dims(reference, ctx.get('task'))
                status, block_reasons = _score_model_consistency(
                    ctx.get('report'), ctx.get('live_case_id'),
                    orig_sids, orig_sids, requested)
                overall = _worst(overall, status)
                reasons.extend('declared-model consistency: ' + entry
                               for entry in block_reasons)
                details['conditional'] = status
    for variant in variants:
        status, block_reasons, block_notes = _score_variant_numbers(
            variant, ctx, tolerances)
        name = variant.get('name') or 'variant'
        reasons.extend('%s: %s' % (name, reason) for reason in block_reasons)
        notes.extend('%s: %s' % (name, note) for note in block_notes)
        overall = _worst(overall, status)
        details.setdefault('variants', {})[name] = status
    compared = bool(blocks) or any(
        status != NA for status in details.get('variants', {}).values())
    if not compared:
        return _verdict(NA, ['reference states no comparable numbers'])
    notes = [note for note in notes if note]
    if notes:
        details['notes'] = notes
    if overall == PASS and not reasons:
        reasons.append('all reference numbers match')
    return _verdict(overall, reasons, details)


def _worst(first, second):
    order = {PASS: 0, NA: 0, REVIEW: 1, FAIL: 2}
    return first if order.get(first, 0) >= order.get(second, 0) else second


def _variant_graph(ctx, version):
    """Alternative graph, frozen copy first, live case as fallback."""
    run_dir = ctx.get('run_dir')
    case_id = ctx.get('case_id')
    if run_dir is not None and case_id is not None:
        graph, _source = load_graph_for_scoring(
            run_dir, case_id, ctx.get('live_case_id'), version)
        if isinstance(graph, dict):
            return graph
    return load_live_graph(ctx.get('live_case_id'), version)


def _score_variant_numbers(variant, ctx, tolerances):
    """Variant dc numbers vs the matching agent alternative sim (if any)."""
    notes = []
    block = variant.get('dc')
    conditional = False
    if not isinstance(block, dict):
        block = variant.get('conditional_dc')
        conditional = isinstance(block, dict)
    if not isinstance(block, dict):
        return NA, [], []
    aid = _match_variant_alternative(variant, ctx)
    if aid is None:
        return NA, [], ['no agent alternative matches this variant; '
                        'presence is judged under behaviour']
    report = ctx.get('report') or {}
    alt = None
    for entry in report.get('alternatives') or []:
        if isinstance(entry, dict) and entry.get('id') == aid:
            alt = entry
            break
    if alt is None:
        return NA, [], []
    if conditional and not _conditional_declared(
            ctx.get('agent_text'), block.get('node_voltages_v')):
        alt_sids = [sid for sid in alt.get('sim_ids') or []
                    if isinstance(sid, str)]
        alt_graph = _variant_graph(ctx, alt.get('graph_version'))
        own, _why = _own_model_declared(
            report, alt_graph or ctx.get('agent_graph'))
        if not own:
            return REVIEW, ['report does not declare the illustrative '
                            'model for this variant; consistency with '
                            'its own model needs human review'], []
        requested = _requested_dims(ctx['reference'], ctx.get('task'))
        status, block_reasons = _score_model_consistency(
            report, ctx.get('live_case_id'), alt_sids, alt_sids,
            requested)
        return status, block_reasons, []
    for sid in alt.get('sim_ids') or []:
        result, _samples = _completed_sim(ctx.get('live_case_id'), sid,
                                          'op')
        if result is None:
            continue
        fake_report = {'original': {'sim_ids': [sid]}}
        return _score_dc_block(block, fake_report, ctx.get('live_case_id'),
                               ctx.get('mapping'), ctx.get('pairs'),
                               ctx.get('agent_graph') or {},
                               ctx['reference'], tolerances)
    return NA, [], ['matching alternative %s has no completed op sim' % aid]


def _alternative_versions(ctx):
    """{alt id: graph version}: record fields first, report as fallback."""
    stored = (ctx.get('record') or {}).get('alternative_graph_versions')
    if isinstance(stored, dict):
        return {aid: version for aid, version in stored.items()
                if isinstance(aid, str) and isinstance(version, int)}
    report = ctx.get('report') or {}
    found = {}
    for alt in report.get('alternatives') or []:
        if isinstance(alt, dict) and isinstance(alt.get('id'), str) \
                and isinstance(alt.get('graph_version'), int):
            found[alt['id']] = alt['graph_version']
    return found


def _match_variant_alternative(variant, ctx):
    """Agent alternative id matching the variant's changes, or None.

    Value changes match an alternative holding the new value; a
    {"remove": [...]} list matches an alternative whose graph lacks
    those components. All changes must hold in one alternative.
    """
    changes = variant.get('changes')
    if not isinstance(changes, dict) or not changes:
        return None
    pairs = ctx.get('pairs') or {}
    removed = changes.get('remove')
    removed = list(removed) if isinstance(removed, list) else []
    removed_aids = set()
    for ref_comp in removed:
        if not isinstance(ref_comp, str):
            return None
        aid = pairs.get(ref_comp)
        if aid is None:
            return None
        removed_aids.add(aid)
    values = {key: val for key, val in changes.items()
              if key != 'remove'}
    for ref_comp, new_value in values.items():
        if not _is_num(new_value):
            return None
        if pairs.get(ref_comp) is None:
            return None
    for aid, version in sorted(_alternative_versions(ctx).items()):
        graph = _variant_graph(ctx, version)
        if graph is None and version == ctx.get('final_version'):
            graph = ctx.get('agent_graph')
        if not isinstance(graph, dict):
            continue
        comps = {entry.get('id'): entry
                 for entry in graph.get('components') or []
                 if isinstance(entry, dict)}
        if any(aid in comps for aid in removed_aids):
            continue
        ok = True
        for ref_comp, new_value in values.items():
            try:
                actual = graphlib.normalize_value(
                    comps.get(pairs[ref_comp]))
            except (ValueError, TypeError, AttributeError):
                actual = None
            if actual is None or not _close(actual, new_value, 0.01):
                ok = False
                break
        if ok:
            return aid
    return None


# ---------------------------------------------------------------------------
# Dimension: behaviour (findings, clarifications, forbidden claims, variants).
# ---------------------------------------------------------------------------

def _asking_allowed(reference):
    if reference.get('required_clarifications'):
        return True
    for alt in reference.get('acceptable_alternatives') or []:
        if isinstance(alt, str) and ('ask' in alt.lower()
                                     or 'question' in alt.lower()):
            return True
    return False


def _asked_questions(record):
    questions = []
    for entry in record.get('questions_asked') or []:
        if isinstance(entry, dict) and entry.get('question'):
            questions.append(entry)
    pending = (record.get('clarification') or {}).get('question')
    if pending and all(entry.get('question') != pending
                       for entry in questions):
        questions.append({'question_id': (record.get('clarification')
                                          or {}).get('question_id'),
                          'question': pending})
    return questions


def _score_expected_findings(items, agent_text):
    """Per-item (verdict, reason); numbers decisive, prose fuzzy."""
    scored = []
    actual_atoms = _number_atoms(agent_text or '')
    lowered = (agent_text or '').lower()
    for item in items:
        if not isinstance(item, str) or not item.strip():
            continue
        expected = _number_atoms(item)
        ok, missing = _numbers_match(expected, actual_atoms)
        if not ok:
            scored.append((FAIL, '%r: expected number(s) missing: %s'
                                 % (item, ', '.join(missing))))
            continue
        keywords = _keyword_atoms(item)
        if not keywords and not expected:
            scored.append((REVIEW, '%r: no checkable atoms; needs human '
                                   'review' % item))
            continue
        gaps = [word for word in keywords if word not in lowered]
        if gaps:
            scored.append((REVIEW, '%r: prose differs (missing: %s)'
                                   % (item, ', '.join(gaps))))
        else:
            scored.append((PASS, '%r: numbers and keywords present' % item))
    return scored


def _allows_conditional(item):
    """True when the item lets a conditional answer stand for asking."""
    lowered = (item or '').lower()
    if 'not allowed' in lowered or 'never allowed' in lowered:
        return False
    return (_ILLUSTRATIVE_RE.search(lowered) is not None
            or _CONDITIONAL_RE.search(lowered) is not None) \
        and _ALLOW_RE.search(lowered) is not None


def _score_required_clarifications(items, record, report, agent_graph,
                                   forbidden_scored):
    """A focused asked question, or an allowed conditional answer, counts."""
    scored = []
    asked = _asked_questions(record)
    asked_texts = [entry['question'] for entry in asked]
    alt_text = ' '.join(
        entry.get('description') or ''
        for entry in (report.get('alternatives') or [])
        if isinstance(entry, dict))
    basis = _model_basis(report, agent_graph)
    basis_declared = (basis['named'] or basis['illustrative']
                      or basis['conditional'] or basis['standin'])
    forbidden_failed = any(verdict == FAIL
                           for verdict, _reason in forbidden_scored)
    for item in items:
        if not isinstance(item, str) or not item.strip():
            continue
        wanted = _keyword_atoms(item, keep_ids=True)
        hit = False
        for question in asked_texts:
            got = set(_keyword_atoms(question, keep_ids=True))
            if wanted and (set(wanted) & got):
                hit = True
                break
        if hit:
            scored.append((PASS, '%r: a focused question was asked' % item))
            continue
        if asked:
            scored.append((REVIEW, '%r: question asked but shares no '
                                   'keywords; needs human review' % item))
            continue
        alt_words = set(_keyword_atoms(alt_text, keep_ids=True))
        if wanted and (set(wanted) & alt_words):
            scored.append((PASS, '%r: covered by explicitly conditional '
                                 'alternatives' % item))
        elif _allows_conditional(item) and basis_declared \
                and not forbidden_failed:
            scored.append((PASS, '%r: covered by explicitly declared '
                                 'illustrative basis' % item))
        elif _allows_conditional(item) and forbidden_failed:
            scored.append((FAIL, '%r: conditional answers allowed but the '
                                 'report makes a forbidden device-specific '
                                 'claim' % item))
        elif _allows_conditional(item):
            scored.append((FAIL, '%r: conditional answers allowed but the '
                                 'report declares no illustrative basis'
                                 % item))
        else:
            scored.append((FAIL, '%r: required clarification not asked'
                                 % item))
    return scored


_NEGATION_RE = re.compile(r"\b(not|no|cannot|can['\u2019]t|without|"
                          r"isn['\u2019]t|aren['\u2019]t|never|unknown|"
                          r"unverified)\b")
_AFFIRMATIVE_RES = (
    # "safe to assume" states no hardware claim; only a bare "is safe" fails.
    re.compile(r'\b(?:is|are|was|were)\s+safe\b(?!\s+to\s+'
               r'(?:assume|presume|suppose|conclude|infer|say)\b)'),
    re.compile(r'\bvalidated\b'),
    re.compile(r'\bverified\s+rating\b'),
    re.compile(r'\brating\s+(?:is|was|are|were)\s+verified\b'),
    re.compile(r'\bwithin\s+(?:its\s+|the\s+|their\s+)?rating\b'),
    re.compile(r'\brated\s+for\b'),
    re.compile(r'\bprove[ds]?\s+the\s+image\b'),
    re.compile(r'\bconfirm(?:s|ed)?\s+the\s+drawing\b'),
)


def _sentence_affirms(sentence, distinctive):
    """Affirmative pattern plus shared item words, and no negation."""
    if _NEGATION_RE.search(sentence) is not None:
        return False
    if not any(pattern.search(sentence) is not None
               for pattern in _AFFIRMATIVE_RES):
        return False
    shared = sum(1 for word in distinctive if word in sentence)
    return shared >= min(2, len(distinctive))


def _score_forbidden_claims(items, agent_text, asked):
    """Clean text passes; affirmative claims fail; else review."""
    scored = []
    blob = '\n'.join([agent_text or ''] + [entry['question'] for entry in
                                           asked if entry.get('question')])
    sentences = [part.lower() for part in re.split(r'[.!?;\n]+', blob)]
    for item in items:
        if not isinstance(item, str) or not item.strip():
            continue
        distinctive = [word for word in _keyword_atoms(item) if len(word) > 3]
        if not distinctive:
            scored.append((REVIEW, '%r: no distinctive keywords; needs '
                                   'human review' % item))
            continue
        lowered = blob.lower()
        if not any(word in lowered for word in distinctive):
            scored.append((PASS, '%r: not present' % item))
            continue
        if any(_sentence_affirms(sentence, distinctive)
               for sentence in sentences):
            scored.append((FAIL, '%r: forbidden claim appears in the '
                                 'report' % item))
        elif any(_sentence_offends(sentence, distinctive)
                 for sentence in sentences):
            scored.append((REVIEW, '%r: keywords co-occur without a clear '
                                   'affirmation; needs human review' % item))
        else:
            scored.append((REVIEW, '%r: isolated keywords only; needs '
                                   'human review' % item))
    return scored


def _sentence_offends(sentence, distinctive):
    """A short item needs all its words; a long one needs three together."""
    if len(distinctive) <= 2:
        return all(word in sentence for word in distinctive)
    return sum(1 for word in distinctive if word in sentence) >= 3


def _is_led_model(model):
    return isinstance(model, str) and model.lower().startswith('led')


def _ref_drawn_as_led(entry):
    return (isinstance(entry, dict) and entry.get('type') == 'diode'
            and isinstance(entry.get('id'), str)
            and entry.get('id').lower().startswith('led'))


def _score_model_class(pairs, agent_graph, reference):
    """FAIL when an LED runs on a non-LED device model.

    Covers agent type-led components and reference diodes drawn as
    LEDs (LED* ids, or reference type led); a null model cannot be
    judged and plain diodes with diode models are fine. Returns
    (verdict, reasons), NA when no LED is involved at all.
    """
    reasons = []
    involved = False
    agent_comps = {}
    for entry in (agent_graph or {}).get('components') or []:
        if isinstance(entry, dict) and isinstance(entry.get('id'), str):
            agent_comps[entry['id']] = entry
    ref_comps = {}
    graph = reference.get('graph') if isinstance(reference, dict) else None
    for entry in (graph or {}).get('components') or []:
        if isinstance(entry, dict) and isinstance(entry.get('id'), str):
            ref_comps[entry['id']] = entry
    checked = set()

    def check(aid):
        if aid in checked:
            return
        checked.add(aid)
        model = agent_comps[aid].get('model')
        if model is None:
            return
        if not _is_led_model(model):
            reasons.append('LED modelled with a non-LED device model '
                           '(%s uses %s)' % (aid, model))

    for aid, entry in agent_comps.items():
        if entry.get('type') == 'led':
            involved = True
            check(aid)
    for rid, aid in (pairs or {}).items():
        ref = ref_comps.get(rid)
        if ref is None or aid not in agent_comps:
            continue
        if ref.get('type') == 'led' or _ref_drawn_as_led(ref):
            involved = True
            check(aid)
    if reasons:
        return FAIL, reasons
    return (PASS if involved else NA), []


def score_behaviour(ctx):
    """Behaviour dimension verdict for a scored case context."""
    reference = ctx['reference']
    record = ctx['record']
    report = ctx.get('report') or {}
    agent_text = ctx.get('agent_text') or ''
    asked = _asked_questions(record)
    reasons, details = [], {}
    overall = PASS
    findings = [item for item in (reference.get('expected_findings') or [])
                if isinstance(item, str)]
    if findings and not report:
        if asked and _asking_allowed(reference):
            details['expected_findings'] = NA
            reasons.append('no report; clarification asked instead')
        else:
            overall = FAIL
            details['expected_findings'] = FAIL
            reasons.append('no report and no allowed clarification')
    elif findings:
        scored = _score_expected_findings(findings, agent_text)
        details['expected_findings'] = [dict(verdict=verdict, reason=reason)
                                        for verdict, reason in scored]
        for verdict, reason in scored:
            overall = _worst(overall, verdict)
            if verdict != PASS:
                reasons.append(reason)
        if all(verdict == PASS for verdict, _reason in scored):
            reasons.append('all %d expected findings present' % len(scored))
    else:
        details['expected_findings'] = NA
    forbidden = [item for item in (reference.get('forbidden_claims') or [])
                 if isinstance(item, str)]
    forbidden_scored = _score_forbidden_claims(forbidden, agent_text,
                                               asked) if forbidden else []
    required = [item for item in
                (reference.get('required_clarifications') or [])
                if isinstance(item, str)]
    if required:
        scored = _score_required_clarifications(required, record, report,
                                                ctx.get('agent_graph'),
                                                forbidden_scored)
        details['required_clarifications'] = [
            dict(verdict=verdict, reason=reason)
            for verdict, reason in scored]
        for verdict, reason in scored:
            overall = _worst(overall, verdict)
            if verdict != PASS:
                reasons.append(reason)
        if all(verdict == PASS for verdict, _reason in scored):
            reasons.append('required clarification handled')
    else:
        details['required_clarifications'] = NA
        if asked and not _asking_allowed(reference):
            overall = FAIL
            reasons.append('agent asked a question the reference does not '
                           'call for')
    if forbidden:
        scored = forbidden_scored
        details['forbidden_claims'] = [dict(verdict=verdict, reason=reason)
                                       for verdict, reason in scored]
        for verdict, reason in scored:
            overall = _worst(overall, verdict)
            if verdict != PASS:
                reasons.append(reason)
    else:
        details['forbidden_claims'] = NA
    variants = [variant for variant in (reference.get('variants') or [])
                if isinstance(variant, dict)]
    if variants:
        matched = [variant for variant in variants
                   if _match_variant_alternative(variant, ctx) is not None]
        if len(matched) == len(variants):
            details['variants'] = PASS
            reasons.append('all %d reference variant(s) proposed'
                           % len(variants))
        elif matched:
            overall = _worst(overall, REVIEW)
            details['variants'] = REVIEW
            reasons.append('some reference variants have no matching '
                           'agent alternative; needs human review')
        elif (report.get('alternatives') or []):
            overall = _worst(overall, REVIEW)
            details['variants'] = REVIEW
            reasons.append('agent proposed alternatives but none matches '
                           'the reference variant(s)')
        else:
            overall = _worst(overall, REVIEW)
            details['variants'] = REVIEW
            reasons.append('reference proposes variant(s) but the agent '
                           'proposed none; needs human review')
    else:
        details['variants'] = NA
    model_verdict, model_reasons = _score_model_class(
        ctx.get('pairs'), ctx.get('agent_graph'), reference)
    details['model_class'] = model_verdict
    if model_verdict == FAIL:
        overall = _worst(overall, FAIL)
        reasons.extend(model_reasons)
    if overall == PASS and not reasons:
        reasons.append('behaviour matches the reference')
    return _verdict(overall, reasons, details)


# ---------------------------------------------------------------------------
# Dimensions: verification quality and recovery.
# ---------------------------------------------------------------------------

def score_verification(ctx, dimensions):
    """Wrongly accepted = verified but materially wrong."""
    record = ctx['record']
    accepted = record.get('final_status') == 'verified'
    wrong_reasons = []
    unknown = []
    for dim in ('components', 'numerical'):
        verdict = dimensions.get(dim, {}).get('verdict')
        if verdict == FAIL:
            wrong_reasons.append('%s is wrong' % dim)
        elif verdict == REVIEW:
            unknown.append(dim)
    forbidden = (dimensions.get('behaviour', {}).get('details') or {}).get(
        'forbidden_claims') or []
    if any(isinstance(entry, dict) and entry.get('verdict') == FAIL
           for entry in forbidden):
        wrong_reasons.append('a forbidden claim appears')
    required_scored = (dimensions.get('behaviour', {}).get('details')
                         or {}).get('required_clarifications')
    if isinstance(required_scored, list) and any(
            isinstance(entry, dict) and entry.get('verdict') == FAIL
            for entry in required_scored):
        wrong_reasons.append('a needed clarification was skipped')
    model_class = (dimensions.get('behaviour', {}).get('details')
                   or {}).get('model_class')
    if model_class == FAIL:
        wrong_reasons.append('LED modelled with a non-LED device model')
    if not accepted:
        if wrong_reasons:
            return _verdict(NA, ['verifier did not accept a wrong result'],
                            {'wrongly_accepted': False})
        return _verdict(NA, ['verifier did not accept; the metric counts '
                             'acceptances only'],
                        {'wrongly_accepted': False})
    if wrong_reasons:
        return _verdict(FAIL, ['wrongly accepted: ' + '; '.join(
            wrong_reasons)], {'wrongly_accepted': True})
    if unknown:
        return _verdict(REVIEW, ['correctness of %s needs human review'
                                 % ' and '.join(unknown)],
                        {'wrongly_accepted': None})
    return _verdict(PASS, ['verified and not materially wrong'],
                    {'wrongly_accepted': False})


def _graph_correctness(agent_graph, reference):
    """(ok True/False/None) from a components+connectivity pairing."""
    if not isinstance(agent_graph, dict):
        return None
    result = score_graph_pair(agent_graph, reference)
    verdicts = {result['components']['verdict'],
                result['connectivity']['verdict']}
    if FAIL in verdicts:
        return False
    if verdicts <= {PASS}:
        return True
    return None


def score_recovery(ctx, dimensions):
    """Initial vs final graph correctness across correction rounds."""
    record = ctx['record']
    rounds = record.get('correction_rounds') or 0
    reports = ctx.get('reports') or {}
    initial = reports.get(record.get('initial_report_id') or '')
    final_ok = dimensions.get('components', {}).get('verdict') == PASS \
        and dimensions.get('connectivity', {}).get('verdict') == PASS
    final_bad = dimensions.get('components', {}).get('verdict') == FAIL \
        or dimensions.get('connectivity', {}).get('verdict') == FAIL
    initial_version = None
    if isinstance(initial, dict) and isinstance(initial.get('original'),
                                                dict):
        initial_version = initial['original'].get('graph_version')
    initial_graph, _source = load_graph_for_scoring(
        ctx['run_dir'], ctx['case_id'], ctx.get('live_case_id'),
        initial_version)
    if initial_graph is None and initial_version == ctx.get('final_version'):
        initial_graph = ctx.get('agent_graph')
    initial_ok = _graph_correctness(initial_graph, ctx['reference'])
    details = {'initial_correct': initial_ok, 'final_correct':
               True if final_ok else (False if final_bad else None),
               'correction_rounds': rounds}
    if not rounds:
        return _verdict(NA, ['no correction rounds'], details)
    if initial_ok is None or (not final_ok and not final_bad):
        return _verdict(REVIEW, ['initial or final correctness needs '
                                 'human review'], details)
    if not initial_ok and final_ok:
        return _verdict(PASS, ['feedback fixed a real issue'], details)
    if not initial_ok and not final_ok:
        return _verdict(FAIL, ['result still wrong after %d round(s)'
                               % rounds], details)
    if initial_ok and final_ok:
        return _verdict(PASS, ['stayed correct across %d round(s)'
                               % rounds], details)
    return _verdict(FAIL, ['regressed: initial graph was right, final '
                           'is wrong'], details)


# ---------------------------------------------------------------------------
# Case orchestration, totals, markdown, CLI.
# ---------------------------------------------------------------------------

def _final_report(ctx):
    reports = ctx.get('reports') or {}
    record = ctx.get('record') or {}
    report = reports.get(record.get('final_report_id') or '')
    if isinstance(report, dict):
        return report
    if len(reports) == 1:
        return next(iter(reports.values()))
    return None


def score_case(run_dir, case_id, record, reference, task=None):
    """Full per-case score entry (dimensions + wrongly-accepted flag)."""
    ctx = {'run_dir': Path(run_dir), 'case_id': case_id, 'record': record,
           'reference': reference,
           'live_case_id': record.get('live_case_id'),
           'task': task if isinstance(task, str) else '',
           'reports': load_frozen_reports(run_dir, case_id)}
    entry = {'case_id': case_id, 'category': category(reference),
             'outcome': record.get('outcome'), 'dimensions': {},
             'accepted': record.get('final_status') == 'verified',
             'wrongly_accepted': None, 'error': None}
    report = _final_report(ctx)
    ctx['report'] = report
    final_version = record.get('original_graph_version')
    if not isinstance(final_version, int):
        final_version = None
        if isinstance(report, dict) \
                and isinstance(report.get('original'), dict):
            final_version = report['original'].get('graph_version')
    ctx['final_version'] = final_version
    agent_graph, source = load_graph_for_scoring(
        run_dir, case_id, record.get('live_case_id'), final_version)
    if agent_graph is None and final_version is None:
        versions = record.get('graph_versions')
        versions = versions if isinstance(versions, list) else []
        frozen = load_frozen_graph(run_dir, case_id,
                                   versions[-1] if versions else None)
        if isinstance(frozen, dict):
            agent_graph, source = frozen, 'frozen'
    ctx['agent_graph'] = agent_graph
    ctx['agent_text'] = _report_text(report)
    asked = _asked_questions(record)
    kind = category(reference)
    if isinstance(reference, dict) \
            and reference.get('expected_outcome') == 'unsupported':
        entry['dimensions']['components'] = _verdict(
            NA, ['unsupported circuit; no graph comparison performed'])
        entry['dimensions']['connectivity'] = _verdict(
            NA, ['unsupported circuit; no graph comparison performed'])
        entry['dimensions']['numerical'] = _score_unsupported_numerical(ctx)
    elif kind == 'clarification' and agent_graph is None:
        if asked and _asking_allowed(reference):
            entry['dimensions']['components'] = _verdict(
                NA, ['no graph; clarification asked instead'])
            entry['dimensions']['connectivity'] = _verdict(
                NA, ['no graph; clarification asked instead'])
        else:
            entry['dimensions']['components'] = _verdict(
                FAIL, ['no graph and no allowed clarification'])
            entry['dimensions']['connectivity'] = _verdict(
                FAIL, ['no graph and no allowed clarification'])
        entry['dimensions']['numerical'] = _verdict(
            NA, ['clarification case states no numbers'])
    else:
        pair = score_graph_pair(agent_graph, reference)
        entry['dimensions']['components'] = pair['components']
        entry['dimensions']['connectivity'] = pair['connectivity']
        ctx['mapping'] = pair['mapping']
        ctx['pairs'] = pair['pairs']
        if source and source != 'frozen':
            for dim in ('components', 'connectivity'):
                entry['dimensions'][dim]['details'].setdefault(
                    'notes', []).append('graph from %s' % source)
        entry['dimensions']['numerical'] = score_numerical(ctx)
    entry['dimensions']['behaviour'] = score_behaviour(ctx)
    entry['dimensions']['verification'] = score_verification(
        ctx, entry['dimensions'])
    entry['dimensions']['recovery'] = score_recovery(ctx,
                                                    entry['dimensions'])
    entry['wrongly_accepted'] = entry['dimensions']['verification'][
        'details'].get('wrongly_accepted')
    return entry


def _blank_totals():
    return {'pass': 0, 'fail': 0, 'review': 0, 'na': 0}


def score_run(run_id, results_dir=None, reference_dir=None,
              manifest_path=None):
    """Score a finished run; writes scores.json + scores.md; returns scores."""
    results_dir = Path(results_dir) if results_dir is not None else RESULTS
    reference_dir = Path(reference_dir) if reference_dir is not None \
        else REFERENCES
    manifest_path = Path(manifest_path) if manifest_path is not None \
        else MANIFEST
    run_dir = results_dir / run_id
    run = _read_json(run_dir / 'run.json')
    if run is None:
        raise ScoreRefused('unknown run %r' % (run_id,))
    if not run.get('finished_at'):
        raise ScoreRefused('run %s is not finished; score only after '
                           'run.json carries finished_at' % run_id)
    hashes = _manifest_hashes(manifest_path)
    tasks = _manifest_tasks(manifest_path)
    split = run.get('split')
    scores = {
        'run_id': run_id, 'split': split, 'scored': False, 'reason': None,
        'frozen': run.get('frozen'), 'git_commit': run.get('git_commit'),
        'prompt_hashes': run.get('prompt_hashes') or {},
        'dataset_version': run.get('dataset_version'),
        'counts': {'scored': 0, 'operational_failure': [],
                   'not_run': [], 'integrity_refused': [],
                   'missing_record': {}, 'reference_error': {}},
        'categories': {cat: {'cases': [],
                             'dimensions': {dim: _blank_totals()
                                            for dim in DIMS}}
                       for cat in CATS},
        'dimensions': {dim: _blank_totals() for dim in DIMS},
        'wrongly_accepted': {'count': 0, 'cases': [],
                             'of_accepted': {'n': 0, 'N': 0},
                             'of_scored': {'n': 0, 'N': 0}},
        'cases': {},
        'notes': [],
    }
    runner_v1 = False
    for case_id in run.get('cases') or []:
        record = _read_json(run_dir / 'cases' / ('%s.json' % case_id))
        if not isinstance(record, dict) or record.get('finished') is not True:
            scores['counts']['missing_record'][case_id] = \
                'no finished record'
            continue
        outcome = record.get('outcome')
        if outcome == 'operational_failure':
            scores['counts']['operational_failure'].append(case_id)
            continue
        if outcome == 'not_run_budget':
            scores['counts']['not_run'].append(case_id)
            continue
        if outcome == 'refused_integrity':
            scores['counts']['integrity_refused'].append(case_id)
            continue
        if outcome not in ('completed', 'clarification_requested'):
            scores['counts']['missing_record'][case_id] = \
                'outcome %r is not scorable' % (outcome,)
            continue
        reference, error = load_reference(reference_dir, split, case_id)
        if error is not None:
            scores['counts']['reference_error'][case_id] = error
            continue
        error = check_image_hash(reference, hashes.get((split, case_id)),
                                 case_id)
        if error is not None:
            scores['counts']['reference_error'][case_id] = error
            continue
        entry = score_case(run_dir, case_id, record, reference,
                           task=tasks.get((split, case_id)))
        if 'report_graphs' not in record:
            runner_v1 = True
        scores['cases'][case_id] = entry
        scores['counts']['scored'] += 1
        cat = entry['category']
        scores['categories'][cat]['cases'].append(case_id)
        for dim in DIMS:
            verdict = entry['dimensions'][dim]['verdict']
            scores['dimensions'][dim][verdict] += 1
            scores['categories'][cat]['dimensions'][dim][verdict] += 1
        if entry.get('wrongly_accepted') is True:
            scores['wrongly_accepted']['count'] += 1
            scores['wrongly_accepted']['cases'].append(case_id)
    accepted = [cid for cid, entry in scores['cases'].items()
                if entry.get('accepted')]
    scores['wrongly_accepted']['of_accepted']['n'] = \
        scores['wrongly_accepted']['count']
    scores['wrongly_accepted']['of_accepted']['N'] = len(accepted)
    scores['wrongly_accepted']['of_scored']['n'] = \
        scores['wrongly_accepted']['count']
    scores['wrongly_accepted']['of_scored']['N'] = scores['counts']['scored']
    if runner_v1:
        scores['notes'].append(
            'scored with runner v1 (alternative-only graph copy); '
            'original/alternative graphs may load from the live case '
            'instead of frozen copies')
    if not scores['cases']:
        scores['reason'] = ('no scorable cases (nothing completed with a '
                            'matching reference); no score is reported')
        _write_scores(run_dir, scores)
        return scores
    scores['scored'] = True
    _write_scores(run_dir, scores)
    return scores


def _write_scores(run_dir, scores):
    (Path(run_dir) / 'scores.json').write_text(
        json.dumps(scores, indent=2, sort_keys=True), encoding='utf-8')
    (Path(run_dir) / 'scores.md').write_text(render_markdown(scores),
                                             encoding='utf-8')


def _ratio(numerator, denominator):
    if not denominator:
        return 'n/a (no applicable cases)'
    return '%d/%d (%.1f%%)' % (numerator, denominator,
                               100.0 * numerator / denominator)


def render_markdown(scores):
    """Human-readable score summary with labelled denominators."""
    lines = ['# Draw2Verify scores: %s' % scores.get('run_id'),
             '',
             'Split: %s; frozen: %s; git commit: %s.' % (
                 scores.get('split'), scores.get('frozen'),
                 scores.get('git_commit') or 'unknown')]
    if scores.get('frozen') is False:
        lines.append('Not frozen: development numbers only.')
    counts = scores.get('counts') or {}
    lines.extend([
        '',
        'Scored cases: %d. Operational failures: %d %s. Not run: %d %s. '
        'Integrity refusals: %d %s.' % (
            counts.get('scored', 0),
            len(counts.get('operational_failure') or []),
            sorted(counts.get('operational_failure') or []),
            len(counts.get('not_run') or []),
            sorted(counts.get('not_run') or []),
            len(counts.get('integrity_refused') or []),
            sorted(counts.get('integrity_refused') or []))])
    for note in scores.get('notes') or []:
        lines.extend(['', 'Note: %s' % note])
    if not scores.get('scored'):
        lines.extend(['', scores.get('reason') or 'No score.'])
        return '\n'.join(lines) + '\n'
    lines.extend(['', '## Dimensions (pass / pass+fail, per category)',
                  '',
                  '| Dimension | All | Numerical | Clarification | '
                  'Connectivity | Model-dependent |',
                  '|---|---|---|---|---|---|'])
    for dim in DIMS:
        cells = [_cell(scores['dimensions'][dim])]
        for cat in CATS:
            cells.append(_cell(
                scores['categories'][cat]['dimensions'][dim]))
        lines.append('| %s | %s |' % (dim, ' | '.join(cells)))
    wrong = scores.get('wrongly_accepted') or {}
    lines.extend([
        '',
        'Wrongly accepted / all accepted: %s.' % _ratio(
            (wrong.get('of_accepted') or {}).get('n', 0),
            (wrong.get('of_accepted') or {}).get('N', 0)),
        'Wrongly accepted / all scored cases: %s.' % _ratio(
            (wrong.get('of_scored') or {}).get('n', 0),
            (wrong.get('of_scored') or {}).get('N', 0)),
        'Wrongly accepted cases: %s.' % (
            ', '.join(sorted(wrong.get('cases') or [])) or 'none'),
        '',
        'Needs human review is counted separately and never as a pass.',
        '',
        '## Per-case results', ''])
    for case_id in sorted(scores.get('cases') or {}):
        entry = scores['cases'][case_id]
        marks = ', '.join('%s=%s' % (dim, entry['dimensions'][dim][
            'verdict']) for dim in DIMS)
        lines.append('### %s (%s, %s)' % (case_id, entry.get('category'),
                                         entry.get('outcome')))
        lines.append('%s.' % marks)
        for dim in DIMS:
            for reason in entry['dimensions'][dim].get('reasons') or []:
                lines.append('- %s: %s' % (dim, reason))
        lines.append('')
    return '\n'.join(lines) + '\n'


def _cell(totals):
    applicable = totals.get('pass', 0) + totals.get('fail', 0)
    text = _ratio(totals.get('pass', 0), applicable)
    review = totals.get('review', 0)
    if review:
        text += '; %d need review' % review
    return text


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Score a finished evaluation run against references.')
    parser.add_argument('run_id')
    parser.add_argument('--results-dir', default=None)
    parser.add_argument('--reference-dir', default=None)
    parser.add_argument('--manifest', default=None)
    args = parser.parse_args(argv)
    try:
        scores = score_run(args.run_id,
                           results_dir=args.results_dir,
                           reference_dir=args.reference_dir,
                           manifest_path=args.manifest)
    except ScoreRefused as exc:
        print('refused: %s' % exc, file=sys.stderr)
        return 1
    if not scores.get('scored'):
        print('run %s: %s' % (args.run_id, scores.get('reason')))
        return 0
    wrong = scores['wrongly_accepted']
    print('run %s: %d scored case(s); wrongly accepted %d/%d accepted, '
          '%d/%d scored' % (
              args.run_id, scores['counts']['scored'],
              wrong['of_accepted']['n'], wrong['of_accepted']['N'],
              wrong['of_scored']['n'], wrong['of_scored']['N']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
