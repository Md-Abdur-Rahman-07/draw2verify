"""Export bundle for the selected design. Read-only; never relabels status.

build_package(case_id, selection) resolves the selection (original or an
alternative from the latest report) to the exact immutable graph version
and its cited completed, non-stale sims, plus the honest status lines
every file must carry. Raises ValueError when no report exists.
"""
import hashlib
import json
import re
from datetime import datetime, timezone

from agent_kit import progress
from agent_kit.tools.context import ToolContext, ToolError

AID_LINE = 'Prototype aid only: not a PCB layout and not a hardware test.'
_STEM_BAD = re.compile(r'[^A-Za-z0-9_-]+')


def design_label(selected):
    """'original' or the alternative id (A1, ...)."""
    if isinstance(selected, dict):
        if selected.get('kind') == 'alternative':
            return str(selected.get('alternative_id') or 'alternative')
        return 'original'
    if isinstance(selected, str) and selected:
        return selected
    return 'original'


def _report_record(ctx):
    case = ctx.load_case()
    report = case.get('report')
    if not isinstance(report, dict):
        raise ValueError('Export needs a submitted draft report')
    number = str(report.get('id') or '')
    if not re.fullmatch(r'r\d+', number):
        raise ValueError('Report reference is invalid')
    try:
        path = ctx.resolve('reports', number + '.json')
        record = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError, ToolError):
        raise ValueError('Report file is missing or corrupt')
    if not isinstance(record, dict):
        raise ValueError('Report file is missing or corrupt')
    return case, record


def _design_entry(record, selected):
    if isinstance(selected, dict) and selected.get('kind') == 'alternative':
        wanted = selected.get('alternative_id')
        alts = record.get('alternatives')
        found = [a for a in alts] if isinstance(alts, list) else []
        for alt in found:
            if isinstance(alt, dict) and alt.get('id') == wanted:
                return alt, False
        raise ValueError('Selected design is not in the latest report')
    original = record.get('original')
    if not isinstance(original, dict):
        raise ValueError('Report has no original design entry')
    return original, True


def _read_graph(ctx, version):
    try:
        number = int(version)
    except (TypeError, ValueError):
        raise ValueError('Design has no valid graph version')
    try:
        raw = ctx.resolve('graphs', 'v%d.json' % number).read_bytes()
        graph = json.loads(raw.decode('utf-8'))
    except (OSError, ValueError, ToolError):
        raise ValueError('Graph file is missing or corrupt')
    if not isinstance(graph, dict):
        raise ValueError('Graph file is missing or corrupt')
    return number, graph, hashlib.sha256(raw).hexdigest()


def _cited_sims(ctx, case, entry, version):
    """Cited sims that completed on this version and are not stale."""
    wanted = entry.get('sim_ids') if isinstance(entry, dict) else None
    if not isinstance(wanted, list):
        return []
    rows = {}
    for row in case.get('simulations') or []:
        if isinstance(row, dict) and row.get('sim_id'):
            rows[row['sim_id']] = row
    sims = []
    for sim_id in wanted:
        if not isinstance(sim_id, str):
            continue
        row = rows.get(sim_id)
        if not isinstance(row, dict) or row.get('status') != 'completed':
            continue
        if row.get('stale'):
            continue
        try:
            record = json.loads(ctx.resolve(
                'simulations', sim_id,
                'result.json').read_text(encoding='utf-8'))
        except (OSError, ValueError, ToolError):
            continue
        if not isinstance(record, dict):
            continue
        if record.get('status') != 'completed':
            continue
        if record.get('graph_version') != version:
            continue
        samples = None
        try:
            samples = json.loads(ctx.resolve(
                'simulations', sim_id,
                'samples.json').read_text(encoding='utf-8'))
        except (OSError, ValueError, ToolError):
            samples = None
        if not isinstance(samples, dict):
            samples = None
        sims.append({'sim_id': sim_id, 'record': record,
                     'samples': samples})
    return sims


def _assumption_texts(record, graph):
    texts = []
    for entry in (record.get('assumptions') or []):
        if isinstance(entry, str) and entry and entry not in texts:
            texts.append(entry)
    for entry in (graph.get('assumptions') or []):
        text = entry.get('text') if isinstance(entry, dict) else None
        if isinstance(text, str) and text and text not in texts:
            texts.append('Graph assumption: ' + text)
    return texts


def _verification_text(case):
    verification = case.get('verification')
    if isinstance(verification, dict) and verification.get('overall'):
        return str(verification['overall'])
    return 'not verified'


def image_stem(case):
    """Filesystem-safe stem from the uploaded file name."""
    name = case.get('image_name') or ''
    stem = name.rsplit('.', 1)[0] if '.' in name else name
    stem = _STEM_BAD.sub('_', stem).strip('_')
    return stem[:40] or 'case'


def verification_word(value):
    """Plain verification word; never a raw status value."""
    low = str(value or '').strip().lower()
    if low == 'passed':
        return 'Passed'
    if low == 'failed':
        return 'Failed'
    if low == 'inconclusive':
        return 'Inconclusive'
    return 'Not verified'


def goal_word(value):
    """Plain goal word; never a raw status value."""
    low = str(value or '').strip().lower()
    if low == 'met':
        return 'MET'
    if low == 'not_met':
        return 'NOT MET'
    if low == 'not_applicable':
        return 'No target to meet'
    return 'Undetermined'


def verification_badge(value):
    """'Verification: Passed' and friends for badges and file headers."""
    return 'Verification: %s' % verification_word(value)


def goal_badge(value):
    """'Goal: MET' / 'Goal: NOT MET' / 'No target to meet' / 'Undetermined'."""
    word = goal_word(value)
    if word in ('MET', 'NOT MET'):
        return 'Goal: %s' % word
    return word


def design_name(bundle):
    """'Original (graph v1)' or 'Proposal A1 (graph v2)'."""
    if bundle.get('is_original'):
        return 'Original (graph v%d)' % bundle['graph_version']
    return 'Proposal %s (graph v%d)' % (bundle['design'],
                                        bundle['graph_version'])


def status_lines(bundle):
    """Honest status lines; a failed design keeps its real status."""
    return [
        'Selected design: %s' % bundle['design'],
        'Graph version: v%d' % bundle['graph_version'],
        'Graph sha256: %s' % bundle['graph_sha256'],
        'Report: %s' % bundle['report_id'],
        verification_badge(bundle['verification']),
        goal_badge(bundle['goal_status']),
        'Date: %s' % bundle['date'],
        AID_LINE,
    ]


def resolve_export(case_id, selection=None):
    """Read-only bundle for one export; raises ValueError without a report."""
    try:
        ctx = ToolContext(case_id)
    except (ValueError, ToolError) as exc:
        raise ValueError(str(exc) or 'Invalid case')
    case, record = _report_record(ctx)
    if selection is None:
        selection = case.get('selected')
    entry, is_original = _design_entry(record, selection)
    version, graph, sha = _read_graph(ctx, entry.get('graph_version'))
    return {
        'case_id': case_id,
        'case': case,
        'design': 'original' if is_original else design_label(selection),
        'is_original': is_original,
        'graph_version': version,
        'graph': graph,
        'graph_sha256': sha,
        'report_id': record.get('id') or '?',
        'report': record,
        'entry': entry,
        'goal_status': entry.get('goal_status') or '?',
        'verification': _verification_text(case),
        'assumptions': _assumption_texts(record, graph),
        'sims': _cited_sims(ctx, case, entry, version),
        'task': case.get('task') or '',
        'image_stem': image_stem(case),
        'date': datetime.now(timezone.utc).date().isoformat(),
    }


def export_filename(bundle, kind, extension):
    """draw2verify_<stem>_<design>_v<N>_<kind>.<ext>, ASCII-safe."""
    design = _STEM_BAD.sub('_', bundle['design']).strip('_') or 'design'
    return 'draw2verify_%s_%s_v%d_%s.%s' % (
        bundle['image_stem'], design, bundle['graph_version'], kind,
        extension)


def build_package(case_id, selection=None):
    """{files: {name: bytes}} with schematic PDF, parts CSV, sim ZIP."""
    from exports import parts_csv, schematic_pdf, sim_zip
    bundle = resolve_export(case_id, selection)
    pdf_name = export_filename(bundle, 'schematic', 'pdf')
    csv_name = export_filename(bundle, 'parts', 'csv')
    zip_name = export_filename(bundle, 'simulation', 'zip')
    return {'bundle': bundle,
            'files': {pdf_name: schematic_pdf.build(bundle),
                      csv_name: parts_csv.build(bundle),
                      zip_name: sim_zip.build(bundle)}}
