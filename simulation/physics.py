"""Independent circuit solver: modified nodal analysis in pure Python.

Never reads ngspice output: it solves the graph directly with its own
equations, so agreement with ngspice is a genuine cross-check. DC covers
linear circuits (R, V, I; capacitors open, inductors short) plus a
Newton-Raphson solver for resistors, sources and diode/led elements
using the same model parameters as simulation/models.py. AC covers
linear R/L/C circuits; diode/led AC, transient with diodes, and any
non-converged or breakdown-region DC run report not_applicable with a
reason instead of guessing (never a pass).
"""
import math

from agent_kit import graph as graphlib
from simulation import models as devmodels

_GMIN = 1e-12  # shunt to ground per node, the SPICE GMIN analogue
# Thermal voltage matching ngspice at 27 C (300.15 K): measured
# N*Vt = 0.051730 from ngspice's own diode slope (Vt = 0.025865).
# The textbook 0.025852 is the 300 K value and misses ngspice by
# 5e-4 relative, which the exponential I-V amplifies past the
# 1e-6 absolute compare tolerance at low currents.
_VT = 0.025865
_NR_MAX_ITER = 200
_NR_VTOL = 1e-9
_NR_MAX_DIODE_STEP = 0.7  # per-iteration diode-voltage damping
_NR_EXP_MAX = 80.0  # exponent clamp so exp() cannot overflow


class _NoSolution(Exception):
    """The system cannot be solved (singular, zero, or missing value)."""


class _NotConverged(Exception):
    """Newton-Raphson did not converge within the iteration budget."""


def _value(entry):
    try:
        value = graphlib.normalize_value(entry)
    except ValueError as exc:
        raise _NoSolution(str(exc))
    if value is None:
        raise _NoSolution(f"component '{entry.get('id')}' has no value")
    return value


def _solve_dense(matrix, rhs):
    size = len(rhs)
    work = [list(row) + [target] for row, target in zip(matrix, rhs)]
    for col in range(size):
        pivot = max(range(col, size), key=lambda row: abs(work[row][col]))
        if abs(work[pivot][col]) < 1e-18:
            raise _NoSolution('singular system (floating node or loop?)')
        work[col], work[pivot] = work[pivot], work[col]
        for row in range(col + 1, size):
            factor = work[row][col] / work[col][col]
            if factor:
                for k in range(col, size + 1):
                    work[row][k] -= factor * work[col][k]
    out = [0j] * size
    for row in reversed(range(size)):
        residual = work[row][size] - sum(work[row][k] * out[k]
                                         for k in range(row + 1, size))
        if abs(work[row][row]) < 1e-18:
            raise _NoSolution('singular system (floating node or loop?)')
        out[row] = residual / work[row][row]
    return out


def _stamp_admittance(matrix, idx_a, idx_b, admittance):
    if idx_a is not None:
        matrix[idx_a][idx_a] += admittance
        if idx_b is not None:
            matrix[idx_a][idx_b] -= admittance
    if idx_b is not None:
        matrix[idx_b][idx_b] += admittance
        if idx_a is not None:
            matrix[idx_b][idx_a] -= admittance


def _system(graph, *, mode, frequency=0.0, ac_source=None, overrides=None):
    nodes = [node['id'] for node in graph.get('nodes') or []
             if isinstance(node, dict) and isinstance(node.get('id'), str)]
    ground = graph.get('ground_node')
    others = [name for name in nodes if name != ground]
    index = {name: pos for pos, name in enumerate(others)}
    entries = [entry for entry in graph.get('components') or []
               if isinstance(entry, dict)]
    branches = [entry['id'] for entry in entries
                if entry.get('type') == 'voltage_source']
    if mode == 'dc':
        branches.extend(entry['id'] for entry in entries
                        if entry.get('type') == 'inductor')
    branch_at = {cid: len(others) + pos for pos, cid in enumerate(branches)}
    size = len(others) + len(branches)
    matrix = [[0j] * size for _ in range(size)]
    rhs = [0j] * size
    for pos in range(len(others)):
        matrix[pos][pos] += _GMIN
    by_id = {entry.get('id'): entry for entry in entries}
    for entry in entries:
        cid = entry.get('id')
        ctype = entry.get('type')
        terminals = entry.get('nodes') or []
        if len(terminals) != 2 or terminals[0] is None or terminals[1] is None:
            raise _NoSolution(f"component '{cid}' has an unresolved terminal")
        idx_a = index.get(terminals[0])
        idx_b = index.get(terminals[1])
        if ctype == 'resistor':
            resistance = _value(entry)
            if resistance == 0:
                raise _NoSolution(f"component '{cid}' has zero resistance")
            _stamp_admittance(matrix, idx_a, idx_b, 1.0 / resistance)
        elif ctype == 'capacitor':
            if mode == 'ac':
                _stamp_admittance(matrix, idx_a, idx_b,
                                  1j * 2 * math.pi * frequency * _value(entry))
        elif ctype == 'inductor':
            if mode == 'ac':
                inductance = _value(entry)
                if inductance == 0:
                    raise _NoSolution(f"component '{cid}' has zero inductance")
                _stamp_admittance(matrix, idx_a, idx_b,
                                  1 / (1j * 2 * math.pi * frequency * inductance))
            # DC: open row below; the branch below shorts the terminals.
        elif ctype == 'voltage_source':
            if mode == 'ac':
                excitation = 1.0 + 0j if cid == ac_source else 0j
            else:
                excitation = (overrides or {}).get(cid, _value(entry))
            row = branch_at[cid]
            if idx_a is not None:
                matrix[idx_a][row] += 1
                matrix[row][idx_a] += 1
            if idx_b is not None:
                matrix[idx_b][row] -= 1
                matrix[row][idx_b] -= 1
            rhs[row] += excitation
        elif ctype == 'current_source':
            if mode == 'ac':
                excitation = 1.0 + 0j if cid == ac_source else 0j
            else:
                excitation = (overrides or {}).get(cid, _value(entry))
            if idx_a is not None:
                rhs[idx_a] -= excitation
            if idx_b is not None:
                rhs[idx_b] += excitation
        else:
            raise _NoSolution(f"component '{cid}' type {ctype!r} is not linear")
    if mode == 'dc':
        for entry in entries:
            if entry.get('type') != 'inductor':
                continue
            row = branch_at[entry['id']]
            idx_a = index.get(entry['nodes'][0])
            idx_b = index.get(entry['nodes'][1])
            if idx_a is not None:
                matrix[idx_a][row] += 1
                matrix[row][idx_a] += 1
            if idx_b is not None:
                matrix[idx_b][row] -= 1
                matrix[row][idx_b] -= 1
    return matrix, rhs, others, branches, by_id


def _has_nonlinear(graph):
    return any(isinstance(entry, dict) and entry.get('type') in ('diode', 'led')
               for entry in graph.get('components') or [])


def _real(number):
    return float(number.real if isinstance(number, complex) else number)


def _model_params(name):
    entry = devmodels.MODELS.get(name)
    if entry is None:
        raise _NoSolution(f"diode model '{name}' is not allowlisted")
    params = {}
    for chunk in entry['parameters'].split():
        key, _, text = chunk.partition('=')
        try:
            params[key] = float(text)
        except ValueError:
            raise _NoSolution(
                f"diode model '{name}' has bad parameter {chunk!r}")
    for key in ('IS', 'N', 'RS', 'BV'):
        if key not in params:
            raise _NoSolution(f"diode model '{name}' lacks {key}")
    return params


def _solve_dc_nonlinear(graph, overrides):
    """DC operating point with diodes/leds via Newton-Raphson MNA.

    Same Shockley parameters as simulation/models.py; each diode gets
    one internal node for its series RS. Capacitors stay open;
    inductors are out of scope here. Raises _NotConverged past the
    iteration budget and _NoSolution for structural problems.
    """
    nodes = [node['id'] for node in graph.get('nodes') or []
             if isinstance(node, dict) and isinstance(node.get('id'), str)]
    ground = graph.get('ground_node')
    others = [name for name in nodes if name != ground]
    index = {name: pos for pos, name in enumerate(others)}
    entries = [entry for entry in graph.get('components') or []
               if isinstance(entry, dict)]
    diodes = [entry for entry in entries
              if entry.get('type') in ('diode', 'led')]
    params = {}
    for entry in diodes:
        terminals = entry.get('nodes') or []
        if len(terminals) != 2 or terminals[0] is None \
                or terminals[1] is None:
            raise _NoSolution(
                f"component '{entry.get('id')}' has an unresolved terminal")
        model = _model_params(entry.get('model'))
        if model['RS'] == 0:
            raise _NoSolution(
                f"diode model '{entry.get('model')}' has zero RS")
        params[entry['id']] = model
    for entry in entries:
        if entry.get('type') == 'inductor':
            return {'status': 'not_applicable',
                    'reason': f"component '{entry.get('id')}' is an "
                              'inductor in a nonlinear DC run'}
    branches = [entry['id'] for entry in entries
                if entry.get('type') == 'voltage_source']
    inner = {entry['id']: len(others) + pos
             for pos, entry in enumerate(diodes)}
    branch_at = {cid: len(others) + len(diodes) + pos
                 for pos, cid in enumerate(branches)}
    size = len(others) + len(diodes) + len(branches)
    by_id = {entry.get('id'): entry for entry in entries}

    def stamp_linear(matrix, rhs):
        for pos in range(len(others)):
            matrix[pos][pos] += _GMIN
        for entry in entries:
            cid = entry.get('id')
            ctype = entry.get('type')
            terminals = entry.get('nodes') or []
            if len(terminals) != 2 or terminals[0] is None \
                    or terminals[1] is None:
                raise _NoSolution(
                    f"component '{cid}' has an unresolved terminal")
            idx_a = index.get(terminals[0])
            idx_b = index.get(terminals[1])
            if ctype == 'resistor':
                resistance = _value(entry)
                if resistance == 0:
                    raise _NoSolution(
                        f"component '{cid}' has zero resistance")
                _stamp_admittance(matrix, idx_a, idx_b, 1.0 / resistance)
            elif ctype == 'capacitor':
                continue
            elif ctype == 'voltage_source':
                row = branch_at[cid]
                if idx_a is not None:
                    matrix[idx_a][row] += 1
                    matrix[row][idx_a] += 1
                if idx_b is not None:
                    matrix[idx_b][row] -= 1
                    matrix[row][idx_b] -= 1
                rhs[row] += overrides.get(cid, _value(entry))
            elif ctype == 'current_source':
                excitation = overrides.get(cid, _value(entry))
                if idx_a is not None:
                    rhs[idx_a] -= excitation
                if idx_b is not None:
                    rhs[idx_b] += excitation
            elif ctype not in ('diode', 'led'):
                raise _NoSolution(
                    f"component '{cid}' type {ctype!r} is not supported")

    def diode_voltage(state, entry):
        ends = entry.get('nodes') or []
        value_a = state[index[ends[0]]] if ends[0] in index else 0.0
        return value_a - state[inner[entry['id']]]

    def stamp_diodes(matrix, rhs, state):
        for entry in diodes:
            cid = entry['id']
            model = params[cid]
            ends = entry.get('nodes') or []
            idx_a = index.get(ends[0])
            idx_k = index.get(ends[1])
            slot = inner[cid]
            voltage = diode_voltage(state, entry)
            arg = voltage / (model['N'] * _VT)
            arg = max(-_NR_EXP_MAX, min(_NR_EXP_MAX, arg))
            exp_arg = math.exp(arg)
            cond = model['IS'] / (model['N'] * _VT) * exp_arg
            current = model['IS'] * (exp_arg - 1.0)
            ieq = current - cond * voltage
            _stamp_admittance(matrix, idx_a, slot, cond)
            if idx_a is not None:
                rhs[idx_a] -= ieq
            rhs[slot] += ieq
            _stamp_admittance(matrix, slot, idx_k, 1.0 / model['RS'])

    state = [0.0] * size
    for _ in range(_NR_MAX_ITER):
        matrix = [[0j] * size for _ in range(size)]
        rhs = [0j] * size
        stamp_linear(matrix, rhs)
        stamp_diodes(matrix, rhs, state)
        fresh = [float(part.real) for part in _solve_dense(matrix, rhs)]
        step = 1.0
        for entry in diodes:
            move = abs(diode_voltage(fresh, entry)
                       - diode_voltage(state, entry))
            if move > _NR_MAX_DIODE_STEP:
                step = min(step, _NR_MAX_DIODE_STEP / move)
        full = [new - old for old, new in zip(state, fresh)]
        state = [old + step * delta for old, delta in zip(state, full)]
        if max(abs(delta) for delta in full) < _NR_VTOL:
            break
    else:
        raise _NotConverged(
            'Newton-Raphson DC did not converge in '
            f'{_NR_MAX_ITER} iterations')
    voltages = {name: state[pos] for pos, name in enumerate(others)}
    voltages[ground] = 0.0
    currents = {}
    for pos, cid in enumerate(branches):
        currents[cid] = state[len(others) + len(diodes) + pos]
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        if entry.get('type') == 'resistor':
            ends = entry.get('nodes') or []
            currents[entry['id']] = (
                voltages.get(ends[0], 0.0) - voltages.get(ends[1], 0.0)
            ) / _value(entry)
        elif entry.get('type') == 'current_source':
            currents[entry['id']] = float(overrides.get(
                entry['id'], _value(entry)))
    for entry in diodes:
        cid = entry['id']
        ends = entry.get('nodes') or []
        vk = voltages.get(ends[1], 0.0)
        currents[cid] = (state[inner[cid]] - vk) / params[cid]['RS']
    if not all(math.isfinite(v) for v in list(voltages.values())
               + list(currents.values())):
        return {'status': 'failed', 'reason': 'solution is not finite'}
    for entry in diodes:
        cid = entry['id']
        if diode_voltage(state, entry) < -0.8 * params[cid]['BV']:
            return {'status': 'not_applicable',
                    'reason': f"diode '{cid}' is reverse-biased beyond "
                              '0.8*BV (breakdown not modelled)'}
    return {'status': 'ok', 'voltages': voltages, 'currents': currents}


def solve_dc(graph, overrides=None):
    """DC operating point. Capacitors open; inductors short (linear only).

    Circuits with diode/led go through the Newton-Raphson solver;
    non-convergence and breakdown-region runs report not_applicable.
    """
    if _has_nonlinear(graph):
        try:
            return _solve_dc_nonlinear(graph, overrides or {})
        except _NotConverged as exc:
            return {'status': 'not_applicable', 'reason': str(exc)}
        except _NoSolution as exc:
            return {'status': 'failed', 'reason': str(exc)}
    try:
        matrix, rhs, others, branches, by_id = _system(
            graph, mode='dc', overrides=overrides or {})
        solution = _solve_dense(matrix, rhs)
    except _NoSolution as exc:
        return {'status': 'failed', 'reason': str(exc)}
    voltages = {name: _real(solution[pos]) for pos, name in enumerate(others)}
    voltages[graph.get('ground_node')] = 0.0
    currents = {}
    for pos, cid in enumerate(branches):
        # Branch unknowns flow from terminals[0] to terminals[1], the
        # same direction the simulator reports for I(<id>).
        if by_id[cid]['type'] in ('voltage_source', 'inductor'):
            currents[cid] = _real(solution[len(others) + pos])
    for entry in graph.get('components') or []:
        if not isinstance(entry, dict):
            continue
        if entry.get('type') == 'resistor':
            ends = entry.get('nodes') or []
            currents[entry['id']] = (
                voltages.get(ends[0], 0.0) - voltages.get(ends[1], 0.0)
            ) / _value(entry)
        elif entry.get('type') == 'current_source':
            if overrides and entry['id'] in overrides:
                currents[entry['id']] = _real(overrides[entry['id']])
            else:
                currents[entry['id']] = _real(_value(entry))
    if not all(math.isfinite(v) for v in list(voltages.values())
               + list(currents.values())):
        return {'status': 'failed', 'reason': 'solution is not finite'}
    return {'status': 'ok', 'voltages': voltages, 'currents': currents}


def solve_ac(graph, ac_source, frequencies):
    """Node voltages and source currents at each frequency (complex)."""
    if _has_nonlinear(graph):
        return {'status': 'not_applicable',
                'reason': 'circuit has nonlinear devices (diode/led)'}
    if not frequencies:
        return {'status': 'failed', 'reason': 'no frequencies given'}
    voltages = {}
    currents = {}
    try:
        for frequency in frequencies:
            matrix, rhs, others, branches, by_id = _system(
                graph, mode='ac', frequency=frequency, ac_source=ac_source)
            solution = _solve_dense(matrix, rhs)
            for pos, name in enumerate(others):
                voltages.setdefault(name, []).append(complex(solution[pos]))
            voltages.setdefault(graph.get('ground_node'), []).append(0j)
            for pos, cid in enumerate(branches):
                currents.setdefault(cid, []).append(
                    complex(solution[len(others) + pos]))
    except _NoSolution as exc:
        return {'status': 'failed', 'reason': str(exc)}
    return {'status': 'ok', 'frequencies': list(frequencies),
            'voltages': voltages, 'currents': currents}


def _is_scalar(value):
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return math.isfinite(value)
    if isinstance(value, complex):
        return math.isfinite(value.real) and math.isfinite(value.imag)
    return False


def _close_enough(first, second, rel_tol, abs_tol):
    if not _is_scalar(first) or not _is_scalar(second):
        return False
    first = complex(first)
    second = complex(second)
    return abs(first - second) <= abs_tol + rel_tol * max(abs(first), abs(second))


def _jsonable(value):
    if isinstance(value, complex):
        return [value.real, value.imag]
    return float(value)


def compare(ngspice_values, physics_values, rel_tol=1e-3, abs_tol=1e-9):
    """Per-probe agree/disagree with both values. Lists compare element-wise."""
    verdicts = {}
    for probe, ng_value in ngspice_values.items():
        ph_value = physics_values.get(probe)
        if isinstance(ng_value, list) or isinstance(ph_value, list):
            if (not isinstance(ng_value, list) or not isinstance(ph_value, list)
                    or len(ng_value) != len(ph_value)):
                verdicts[probe] = {'agree': False, 'reason': 'length mismatch',
                                   'ngspice': None, 'physics': None}
                continue
            bad = next((i for i, (a, b) in enumerate(zip(ng_value, ph_value))
                        if not _close_enough(a, b, rel_tol, abs_tol)), None)
            if bad is None:
                verdicts[probe] = {'agree': True, 'points': len(ng_value),
                                   'ngspice_first': _jsonable(ng_value[0])
                                   if ng_value else None,
                                   'physics_first': _jsonable(ph_value[0])
                                   if ph_value else None}
            else:
                verdicts[probe] = {'agree': False, 'points': len(ng_value),
                                   'first_mismatch': bad,
                                   'ngspice': _jsonable(ng_value[bad]),
                                   'physics': _jsonable(ph_value[bad])}
        elif _close_enough(ng_value, ph_value, rel_tol, abs_tol):
            verdicts[probe] = {'agree': True, 'ngspice': _jsonable(ng_value),
                               'physics': _jsonable(ph_value)}
        else:
            verdicts[probe] = {'agree': False, 'ngspice': _jsonable(ng_value)
                               if _is_scalar(ng_value) else None,
                               'physics': _jsonable(ph_value)
                               if _is_scalar(ph_value) else None}
    return verdicts
