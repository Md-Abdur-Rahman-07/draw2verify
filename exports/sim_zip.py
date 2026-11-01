"""Simulation ZIP for the selected design.

Per cited sim: netlist.cir (the exact stored netlist, regenerated from the
immutable graph only if missing), result.json, samples.csv, ngspice.log.
Plus graph_v<N>.json, report/verification summaries and a manifest.json
with sha256 of every other file. Only our generated model cards travel
inside the netlists (no third-party model files).
"""
import csv
import hashlib
import io
import json
import math
import zipfile

from agent_kit.tools.context import ToolContext, ToolError
from exports import package as package_lib
from simulation import netlist as netlistlib


def _read(ctx, *parts):
    try:
        return ctx.resolve(*parts).read_bytes()
    except (OSError, ValueError, ToolError):
        return None


def _complex_pair(entry):
    if isinstance(entry, list) and len(entry) == 2 \
            and all(isinstance(v, (int, float))
                    and not isinstance(v, bool) for v in entry):
        return float(entry[0]), float(entry[1])
    if isinstance(entry, (int, float)) and not isinstance(entry, bool):
        return float(entry), 0.0
    return None


def _num_text(value):
    return repr(float(value))


def samples_csv(analysis_type, samples):
    """CSV text: scale column plus probes (AC as magnitude/phase)."""
    samples = samples if isinstance(samples, dict) else {}
    scale = samples.get('scale')
    scale = scale if isinstance(scale, dict) else {}
    name = scale.get('name') or {'ac': 'frequency', 'tran': 'time',
                                 'dc': 'sweep', 'op': 'row'}.get(
                                     analysis_type, 'scale')
    svals = scale.get('values')
    svals = [v for v in svals] if isinstance(svals, list) else []
    data = samples.get('data')
    data = data if isinstance(data, dict) else {}
    probes = sorted(key for key, val in data.items()
                    if isinstance(val, dict)
                    and isinstance(val.get('values'), list))
    buf = io.StringIO(newline='')
    writer = csv.writer(buf, lineterminator='\n')
    if analysis_type == 'ac':
        header = [name]
        for probe in probes:
            header.extend([probe + '_mag', probe + '_phase_deg'])
        writer.writerow(header)
        rows = len(svals)
        for index in range(rows):
            row = [_num_text(svals[index])]
            for probe in probes:
                values = data[probe]['values']
                pair = _complex_pair(
                    values[index] if index < len(values) else None)
                if pair is None:
                    row.extend(['', ''])
                else:
                    real, imag = pair
                    row.append(_num_text(math.hypot(real, imag)))
                    row.append(_num_text(math.degrees(
                        math.atan2(imag, real))))
            writer.writerow(row)
        return buf.getvalue()
    writer.writerow([name] + probes)
    if not svals and probes:
        svals = [0]
    for index, sval in enumerate(svals):
        row = [_num_text(sval)]
        for probe in probes:
            values = data[probe]['values']
            entry = values[index] if index < len(values) else None
            pair = _complex_pair(entry)
            row.append(_num_text(pair[0]) if pair is not None else '')
        writer.writerow(row)
    return buf.getvalue()


def _netlist_bytes(ctx, bundle, sim):
    stored = _read(ctx, 'simulations', sim['sim_id'], 'netlist.cir')
    if stored is not None:
        return stored
    analysis = sim['record'].get('analysis')
    return netlistlib.build_netlist(
        bundle['graph'], analysis).encode('utf-8')


def _latest_verification(ctx):
    best, number = None, 0
    try:
        folder = ctx.resolve('verification')
    except (ValueError, ToolError):
        return None
    if not folder.is_dir():
        return None
    for path in folder.glob('v*.json'):
        try:
            candidate = int(path.stem[1:])
            record = json.loads(path.read_text(encoding='utf-8'))
        except (ValueError, OSError):
            continue
        if isinstance(record, dict) and candidate >= number:
            best, number = record, candidate
    return best


def build(bundle):
    """Simulation ZIP bytes for an exports.package bundle."""
    ctx = ToolContext(bundle['case_id'])
    version = bundle['graph_version']
    graph_raw = _read(ctx, 'graphs', 'v%d.json' % version)
    if graph_raw is None:
        graph_raw = (json.dumps(bundle['graph'], indent=2,
                                sort_keys=True) + '\n').encode('utf-8')
    verification = _latest_verification(ctx)
    if verification is None:
        verification_raw = b'{"status": "not verified"}\n'
    else:
        verification_raw = (json.dumps(verification, indent=2,
                                       sort_keys=True) + '\n').encode('utf-8')
    report_raw = (json.dumps(bundle['report'], indent=2,
                             sort_keys=True) + '\n').encode('utf-8')
    versions = sorted({
        str(sim['record'].get('ngspice_version')).strip().lstrip('*').strip()
        for sim in bundle['sims']
        if sim['record'].get('ngspice_version')} - {''})
    if versions:
        ngspice_line = ', '.join(versions)
    elif bundle['sims']:
        ngspice_line = 'unknown'
    else:
        ngspice_line = 'unknown (no cited simulations)'
    manifest = {}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as archive:
        def put(name, data):
            if isinstance(data, str):
                data = data.encode('utf-8')
            archive.writestr(name, data)
            manifest[name] = hashlib.sha256(data).hexdigest()

        lines = ['Draw2Verify simulation export', '']
        lines.extend(package_lib.status_lines(bundle))
        lines.extend(['', 'Task: %s' % (bundle.get('task') or '(none)'), '',
                      'Files:', '  graph_v%d.json: the exported circuit '
                       'graph (immutable version)' % version,
                      '  report_summary.json: the draft report record',
                      '  verification_summary.json: the latest independent '
                      'verification record, or not verified',
                      '  <sim_id>/netlist.cir: netlist exactly as simulated',
                      '  <sim_id>/result.json: stored simulation result',
                      '  <sim_id>/samples.csv: scale plus probe samples',
                      '  <sim_id>/ngspice.log: simulator log',
                      '  manifest.json: sha256 of every file above', '',
                      'How to run:', '  cd <sim_id>',
                      '  ngspice -b netlist.cir', '',
                      'ngspice version used: %s' % ngspice_line, '',
                      'Assumptions:'])
        if bundle.get('assumptions'):
            lines.extend('  - %s' % entry
                         for entry in bundle['assumptions'])
        else:
            lines.append('  None recorded.')
        lines.extend(['', package_lib.AID_LINE, ''])
        put('README.txt', '\n'.join(lines))
        put('graph_v%d.json' % version, graph_raw)
        put('report_summary.json', report_raw)
        put('verification_summary.json', verification_raw)
        for sim in bundle['sims']:
            sim_id = sim['sim_id']
            record = sim['record']
            put('%s/netlist.cir' % sim_id,
                _netlist_bytes(ctx, bundle, sim))
            stored_result = _read(ctx, 'simulations', sim_id, 'result.json')
            if stored_result is None:
                stored_result = (json.dumps(record, indent=2,
                                            sort_keys=True) + '\n'
                                 ).encode('utf-8')
            put('%s/result.json' % sim_id, stored_result)
            if isinstance(sim.get('samples'), dict):
                analysis = record.get('analysis')
                kind = analysis.get('type') if isinstance(
                    analysis, dict) else '?'
                put('%s/samples.csv' % sim_id,
                    samples_csv(kind, sim['samples']))
            else:
                put('%s/samples.csv' % sim_id,
                    'note\nsamples were not stored for this run\n')
            log = _read(ctx, 'simulations', sim_id, 'ngspice.log')
            if log is None:
                log = b'ngspice log was not stored for this run.\n'
            put('%s/ngspice.log' % sim_id, log)
        put('manifest.json', json.dumps(
            {'files': {key: manifest[key] for key in sorted(manifest)}},
            indent=2, sort_keys=True) + '\n')
    return buf.getvalue()
