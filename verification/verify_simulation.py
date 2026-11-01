"""Re-check cited simulations against stored artifacts and graphs.

Compares result.json with samples.json/output.raw, confirms the simulated
graph bytes are unchanged, reads the independent MNA verdict, and matches
numbers in measured claims against simulated or drawn source values.
"""
import math
import re

from agent_kit import graph as graphlib
from agent_kit.tools.context import ToolError
from verification.common import Issues, load_json, sha256_of

CHECK_ID = 'simulation'

_NUMBER_RE = re.compile(
    r'([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*(mV|mA|uA|V|A)\b')
_UNIT_FACTOR = {'V': 1.0, 'mV': 1e-3, 'A': 1.0, 'mA': 1e-3, 'uA': 1e-6}
_MEASURE_KEYS = ('value', 'min', 'max', 'final', 'mag_first', 'mag_last')


def _close(first, second, rel, abs_tol):
    return abs(first - second) <= max(rel * abs(second), abs_tol)


def _unfreeze(value):
    if (isinstance(value, list) and len(value) == 2
            and all(isinstance(part, (int, float))
                    and not isinstance(part, bool) for part in value)):
        return complex(value[0], value[1])
    return value


def _magnitude(value):
    value = _unfreeze(value)
    if isinstance(value, bool):
        return None
    if isinstance(value, complex):
        return abs(value)
    if isinstance(value, (int, float)) and math.isfinite(value):
        return float(value)
    return None


def _check_measurements(issues, sid, analysis_type, measurements, samples):
    data = samples.get('data')
    if not isinstance(measurements, dict) or not isinstance(data, dict):
        issues.add('error', sid, f'sim {sid}: measurements or samples data '
                   'is not an object', (),
                   'Re-run the simulation and submit a new report.')
        return
    for display, entry in measurements.items():
        if not isinstance(entry, dict):
            issues.add('error', sid, f'sim {sid}: measurement {display} is '
                       'not an object', (),
                       'Re-run the simulation and submit a new report.')
            continue
        stored = data.get(display)
        if not isinstance(stored, dict) or not isinstance(
                stored.get('values'), list):
            issues.add('error', sid, f'sim {sid}: samples lack probe '
                       f'{display}', (),
                       'Re-run the simulation and submit a new report.')
            continue
        if entry.get('unit') != stored.get('unit'):
            issues.add('error', sid, f'sim {sid}: unit of {display} '
                       f'({entry.get("unit")!r}) differs from samples '
                       f'({stored.get("unit")!r})', (),
                       'Re-run the simulation and submit a new report.')
        values = [_magnitude(value) for value in stored['values']]
        if not values or any(value is None for value in values):
            issues.add('error', sid, f'sim {sid}: probe {display} has no '
                       'numeric samples', (),
                       'Re-run the simulation and submit a new report.')
            continue
        if analysis_type == 'op':
            expected = {'value': values[0]}
        elif analysis_type in ('dc', 'tran'):
            expected = {'min': min(values), 'max': max(values),
                        'final': values[-1]}
        elif analysis_type == 'ac':
            expected = {'mag_first': values[0], 'mag_last': values[-1]}
        else:
            issues.add('error', sid, f'sim {sid}: unknown analysis type '
                       f'{analysis_type!r}', (),
                       'Re-run the simulation and submit a new report.')
            continue
        for key, want in expected.items():
            got = entry.get(key)
            if (isinstance(got, bool) or not isinstance(got, (int, float))
                    or not math.isfinite(got)
                    or not _close(got, want, 1e-9, 1e-12)):
                issues.add('error', sid, f'sim {sid}: measurement {display} '
                           f'{key} ({got!r}) disagrees with samples.json',
                           (), 'Re-run the simulation; do not edit result '
                               'files by hand.')


def _check_independent(issues, notes, noted, sid, record):
    check = record.get('independent_check')
    status = check.get('status') if isinstance(check, dict) else None
    if status == 'compared':
        if check.get('agree') is True:
            return
        issues.add('error', sid, f'sim {sid}: the independent physics check '
                   f'disagrees with ngspice ({check.get("detail")})', (),
                   'Inspect the circuit and the simulation setup; the model '
                   'may be wrong.')
    elif status == 'not_applicable':
        if sid in noted:
            return
        noted.add(sid)
        reason = check.get('reason') if isinstance(check, dict) else None
        notes.append(f'sim {sid}: independent physics check not '
                     f'applicable ({reason})')
    else:
        issues.add('warning', sid, f'sim {sid}: independent check '
                   f'unavailable (status {status!r})', (),
                   'Re-run the simulation and submit a new report.')


def _source_values(graph):
    found = []
    for entry in graph.get('components') or []:
        if not isinstance(entry, dict):
            continue
        if entry.get('type') not in ('voltage_source', 'current_source'):
            continue
        try:
            value = graphlib.normalize_value(entry)
        except ValueError:
            continue
        if value is not None:
            found.append(value)
    return found


def _sim_candidates(record, samples, graph):
    candidates = []
    data = samples.get('data')
    if isinstance(data, dict):
        for stored in data.values():
            if not isinstance(stored, dict):
                continue
            for value in stored.get('values') or []:
                magnitude = _magnitude(value)
                if magnitude is not None:
                    candidates.append(magnitude)
    measurements = record.get('measurements')
    if isinstance(measurements, dict):
        for entry in measurements.values():
            if not isinstance(entry, dict):
                continue
            for key in _MEASURE_KEYS:
                value = entry.get(key)
                if (isinstance(value, (int, float))
                        and not isinstance(value, bool)
                        and math.isfinite(value)):
                    candidates.append(float(value))
    if isinstance(graph, dict):
        candidates.extend(_source_values(graph))
    return candidates


def _claim_numbers(claim):
    found = []
    if not isinstance(claim, str):
        return found
    for match in _NUMBER_RE.finditer(claim):
        try:
            value = float(match.group(1))
        except ValueError:
            continue
        if math.isfinite(value):
            found.append((value, match.group(2), match.group(0)))
    return found


def run(ctx, report, case):
    issues = Issues(CHECK_ID)
    original = report.get('original')
    original = original if isinstance(original, dict) else {}
    alternatives = [alt for alt in report.get('alternatives') or []
                    if isinstance(alt, dict)]
    findings = [item for item in report.get('findings') or []
                if isinstance(item, dict)]
    original_version = original.get('graph_version')
    allowed = {original_version}
    for alt in alternatives:
        allowed.add(alt.get('graph_version'))
    jobs = []
    for sid in original.get('sim_ids') or []:
        jobs.append((sid, original_version, 'original'))
    for alt in alternatives:
        label = alt.get('id') if isinstance(alt.get('id'), str) else 'alt'
        for sid in alt.get('sim_ids') or []:
            jobs.append((sid, alt.get('graph_version'), label))
    for finding in findings:
        label = finding.get('id') if isinstance(finding.get('id'), str) else '?'
        for sid in finding.get('sim_ids') or []:
            jobs.append((sid, None, f'finding {label}'))

    stale_versions = set(case.get('stale_versions') or [])
    stale_entries = {entry.get('sim_id') for entry in case.get('simulations')
                     or [] if isinstance(entry, dict) and entry.get('stale')}
    loaded = {}
    notes = []
    noted = set()
    for sid, expected, where in jobs:
        if not isinstance(sid, str) or not sid:
            issues.add('error', where, f'{where}: sim id {sid!r} is not '
                       'usable', (), 'Cite simulation ids from this case.')
            continue
        try:
            sim_dir = ctx.resolve('simulations', sid)
        except ToolError:
            issues.add('error', sid, f'{where}: sim {sid}: invalid path',
                       (), 'Cite simulation ids from this case.')
            continue
        result_path = sim_dir / 'result.json'
        if not result_path.is_file():
            issues.add('error', sid, f'{where}: sim {sid} has no result.json',
                       (), 'Re-run the simulation and submit a new report.')
            continue
        record, error = load_json(result_path)
        if error is not None or not isinstance(record, dict):
            issues.add('error', sid, f'{where}: sim {sid}: '
                       f'{error or "not an object"}', (),
                       'Re-run the simulation and submit a new report.')
            continue
        if record.get('status') != 'completed':
            issues.add('error', sid, f'{where}: sim {sid} is not completed '
                       f'(status {record.get("status")!r})', (),
                       'Cite only completed simulations.')
            continue
        version = record.get('graph_version')
        if expected is None:
            if version not in allowed:
                issues.add('error', sid, f'{where}: sim {sid} is for a '
                           f'version outside this report ({version})', (),
                           'Cite sims of the reported versions only.')
                continue
        elif version != expected:
            issues.add('error', sid, f'{where}: sim {sid} is for another '
                       f'graph version ({version}, not {expected})', (),
                       'Cite sims of the matching version.')
            continue
        if version in stale_versions or sid in stale_entries:
            issues.add('error', sid, f'{where}: sim {sid} is stale', (),
                       'Re-run the simulation on the current version.')
            continue
        try:
            graph_path = ctx.resolve('graphs', f'v{version}.json')
        except ToolError:
            issues.add('error', sid, f'{where}: sim {sid}: invalid graph '
                       'path', (), 'Submit a new report citing saved '
                                   'versions.')
            continue
        if not graph_path.is_file():
            issues.add('error', sid, f'{where}: sim {sid}: graph v{version} '
                       'file is missing', (),
                       'Restore the graph file or submit a new report.')
            continue
        if sha256_of(graph_path) != record.get('graph_sha256'):
            issues.add('error', sid, f'{where}: sim {sid}: graph v{version} '
                       'file no longer matches the simulated bytes '
                       '(graph_sha256 mismatch)', (),
                       'Re-run the simulation; graph files are immutable.')
            continue
        samples_path = sim_dir / 'samples.json'
        if not samples_path.is_file():
            issues.add('error', sid, f'{where}: sim {sid}: samples.json is '
                       'missing', (),
                       'Re-run the simulation and submit a new report.')
            continue
        samples, error = load_json(samples_path)
        if error is not None or not isinstance(samples, dict):
            issues.add('error', sid, f'{where}: sim {sid}: samples.json '
                       f'{error or "not an object"}', (),
                       'Re-run the simulation and submit a new report.')
            continue
        if not (sim_dir / 'output.raw').is_file():
            issues.add('error', sid, f'{where}: sim {sid}: output.raw is '
                       'missing', (),
                       'Re-run the simulation and submit a new report.')
            continue
        analysis = record.get('analysis')
        analysis_type = analysis.get('type') if isinstance(analysis, dict) \
            else None
        _check_measurements(issues, sid, analysis_type,
                            record.get('measurements'), samples)
        _check_independent(issues, notes, noted, sid, record)
        graph, _ = load_json(graph_path)
        loaded[sid] = (record, samples, graph)

    report_sids = set()
    for sid in original.get('sim_ids') or []:
        if isinstance(sid, str):
            report_sids.add(sid)
    for alt in alternatives:
        for sid in alt.get('sim_ids') or []:
            if isinstance(sid, str):
                report_sids.add(sid)
    for finding in findings:
        for sid in finding.get('sim_ids') or []:
            if isinstance(sid, str):
                report_sids.add(sid)
    report_candidates = []
    for sid in report_sids:
        if sid in loaded:
            report_candidates.extend(_sim_candidates(*loaded[sid]))
    task_numbers = _claim_numbers(case.get('task'))

    for finding in findings:
        if finding.get('kind') != 'measured':
            continue
        label = finding.get('id') if isinstance(finding.get('id'), str) else '?'
        numbers = _claim_numbers(finding.get('claim'))
        if not numbers:
            continue
        if not report_candidates and not task_numbers:
            continue
        for value, unit, raw in numbers:
            base = value * _UNIT_FACTOR[unit]
            sim_match = any(_close(candidate, base, 0.02, 1e-6)
                            for candidate in report_candidates)
            task_match = any(
                other == unit and _close(
                    other_value * _UNIT_FACTOR[other], base, 0.02, 1e-6)
                for other_value, other, _ in task_numbers)
            if not (sim_match or task_match):
                issues.add('error', label, f'unmatched_number: finding '
                           f'{label} states {raw} but no cited sim probe, '
                           'drawn source value or task target matches', (),
                           'Correct the claim or cite the matching sim.')
    return {'check_id': CHECK_ID,
            'status': 'fail' if issues.has_errors() else 'pass',
            'issues': issues.items, 'notes': notes}
