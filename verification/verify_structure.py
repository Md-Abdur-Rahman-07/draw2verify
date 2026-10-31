"""Re-validate the report, cited graphs and cited evidence files.

Reads only stored artifacts plus the case record. Never imports the agent
loop and never touches scoring references.
"""
import re

import jsonschema

from agent_kit import graph as graphlib
from agent_kit.tools import schemas as toolschemas
from agent_kit.tools.context import ToolError
from verification.common import Issues, load_json, sha256_of

CHECK_ID = 'structure'

_EVIDENCE_RE = re.compile(r'\bE(\d+)\b')
_CHECKLIST_RE = re.compile(r'\bC(\d+)\b')
_ALTERNATIVE_RE = re.compile(r'\bA(\d+)\b')
_SIM_RE = re.compile(r'(?<![0-9a-fA-F])[0-9a-fA-F]{16}(?![0-9a-fA-F])')

_REPORT_KEYS = ('summary', 'analysis_status', 'original', 'alternatives',
                'findings', 'assumptions', 'unresolved')


def _mentions(text):
    found = {'evidence': set(), 'checklist': set(), 'alternatives': set(),
             'sims': set()}
    if not isinstance(text, str):
        return found
    for match in _EVIDENCE_RE.finditer(text):
        found['evidence'].add(f"E{int(match.group(1))}")
    for match in _CHECKLIST_RE.finditer(text):
        found['checklist'].add(f"C{int(match.group(1))}")
    for match in _ALTERNATIVE_RE.finditer(text):
        found['alternatives'].add(f"A{int(match.group(1))}")
    for match in _SIM_RE.finditer(text):
        found['sims'].add(match.group(0))
    return found


def _schema_problems(report):
    subset = {key: report.get(key) for key in _REPORT_KEYS}
    validator = jsonschema.Draft202012Validator(toolschemas.REPORT_SCHEMA)
    found = []
    errors = sorted(validator.iter_errors(subset),
                    key=lambda e: (list(e.absolute_path), e.message))
    for error in errors:
        location = '/'.join(str(bit) for bit in error.absolute_path)
        found.append(f'{location or "<root>"}: {error.message}')
    return found


def _chain_reaches(ctx, start, target):
    seen = set()
    version = start
    while isinstance(version, int) and version not in seen:
        if version == target:
            return True
        seen.add(version)
        try:
            path = ctx.resolve('graphs', f'v{version}.json')
        except ToolError:
            return False
        graph, _ = load_json(path) if path.is_file() else (None, None)
        if not isinstance(graph, dict):
            return False
        version = graph.get('parent_version')
    return version == target


def _cited_versions(original, alternatives):
    versions = []
    version = original.get('graph_version')
    if isinstance(version, int):
        versions.append(version)
    for alt in alternatives:
        version = alt.get('graph_version')
        if isinstance(version, int):
            versions.append(version)
    return versions


def run(ctx, report, case):
    issues = Issues(CHECK_ID)
    for problem in _schema_problems(report):
        issues.add('error', 'report', f'report schema: {problem}', (),
                   'Fix the report fields and submit a new report.')
    original = report.get('original')
    original = original if isinstance(original, dict) else {}
    alternatives = report.get('alternatives')
    alternatives = [alt for alt in alternatives] if isinstance(
        alternatives, list) else []
    alternatives = [alt for alt in alternatives if isinstance(alt, dict)]
    findings = report.get('findings')
    findings = [item for item in findings] if isinstance(findings, list) else []
    findings = [item for item in findings if isinstance(item, dict)]
    original_version = original.get('graph_version')

    known_evidence = set(ctx.evidence_ids())
    graphs = {}
    for version in _cited_versions(original, alternatives):
        try:
            path = ctx.resolve('graphs', f'v{version}.json')
        except ToolError:
            issues.add('error', f'v{version}',
                       f'cited graph v{version}: invalid path', (),
                       'Submit a new report citing saved versions.')
            continue
        if not path.is_file():
            issues.add('error', f'v{version}',
                       f'cited graph v{version} file is missing', (),
                       'Restore the graph file or submit a new report.')
            continue
        graph, error = load_json(path)
        if error is not None or not isinstance(graph, dict):
            issues.add('error', f'v{version}',
                       f'cited graph v{version}: {error or "not an object"}',
                       (), 'Restore the graph file or submit a new report.')
            continue
        graphs[version] = graph
        for problem in graphlib.schema_problems(graph):
            issues.add('error', f'v{version}',
                       f'graph v{version} schema: {problem}', (),
                       'Fix the graph and submit a new report.')
        for problem in graphlib.find_problems(graph, known_evidence):
            issues.add('error', f'v{version}',
                       f'graph v{version}: {problem}', (),
                       'Fix the graph and submit a new report.')

    for alt in alternatives:
        aid = alt.get('id')
        label = aid if isinstance(aid, str) else 'alternative'
        version = alt.get('graph_version')
        graph = graphs.get(version)
        if graph is None:
            continue
        if graph.get('created_by') != 'alternative':
            issues.add('error', label,
                       f'{label}: graph v{version} was not saved with '
                       'created_by "alternative"', (),
                       'Save the proposal as an alternative graph version.')
        elif not _chain_reaches(ctx, version, original_version):
            issues.add('error', label,
                       f'{label}: graph v{version} does not descend from '
                       f'original v{original_version}', (),
                       'Base the proposal on the reported original version.')

    stale = set(case.get('stale_versions') or [])
    for version in _cited_versions(original, alternatives):
        if version in stale:
            issues.add('error', f'v{version}',
                       f'cited graph v{version} is stale', (),
                       'Re-run the affected work on the current version.')

    recorded = report.get('evidence_sha256')
    if isinstance(recorded, dict):
        for eid, expected in recorded.items():
            try:
                path = ctx.resolve('evidence', f'{eid}.json')
            except ToolError:
                issues.add('error', str(eid),
                           f'evidence {eid}: invalid path', (),
                           'Submit a new report citing stored evidence.')
                continue
            if not path.is_file():
                issues.add('error', eid, f'evidence {eid} file is missing',
                           (eid,), 'Restore the evidence file.')
            elif sha256_of(path) != expected:
                issues.add('error', eid,
                           f'evidence {eid} no longer matches its hash from '
                           'submit time',
                           (eid,), 'Restore the evidence file; evidence is '
                                   'immutable.')

    cited_evidence = set()
    for finding in findings:
        for eid in finding.get('evidence_ids') or []:
            if isinstance(eid, str):
                cited_evidence.add(eid)
    for item in case.get('checklist') or []:
        if not isinstance(item, dict):
            continue
        for eid in item.get('evidence_ids') or []:
            if isinstance(eid, str):
                cited_evidence.add(eid)
    for eid in sorted(cited_evidence):
        if eid not in known_evidence:
            issues.add('error', eid, f'cited evidence {eid} does not exist',
                       (), 'Submit a new report citing stored evidence.')
            continue
        try:
            data, error = load_json(ctx.resolve('evidence', f'{eid}.json'))
        except ToolError:
            issues.add('error', eid, f'evidence {eid}: invalid path', (),
                       'Submit a new report citing stored evidence.')
            continue
        if error is not None:
            issues.add('error', eid, f'evidence {eid}: {error}', (eid,),
                       'Restore the evidence file.')
        elif data.get('id') != eid:
            issues.add('error', eid,
                       f'evidence file id {data.get("id")!r} does not match '
                       f'{eid}', (eid,), 'Restore the evidence file.')

    checklist_ids = {item.get('id') for item in case.get('checklist') or []
                     if isinstance(item, dict)}
    for finding in findings:
        for cid in finding.get('checklist_ids') or []:
            if cid not in checklist_ids:
                issues.add('error', finding.get('id') or 'finding',
                           f'cites unknown checklist item {cid!r}', (),
                           'Cite checklist items from this case.')
    for entry in report.get('unresolved') or []:
        if not isinstance(entry, dict):
            continue
        cid = entry.get('checklist_id')
        if cid is not None and cid not in checklist_ids:
            issues.add('error', 'unresolved',
                       f'unresolved entry cites unknown checklist item {cid!r}',
                       (), 'Cite checklist items from this case.')

    for sid in sorted(_cited_sims(original, alternatives, findings)):
        try:
            path = ctx.resolve('simulations', sid, 'result.json')
        except ToolError:
            issues.add('error', sid, f'cited sim {sid}: invalid path', (),
                       'Cite simulation ids from this case.')
            continue
        if not path.is_file():
            issues.add('error', sid, f'cited sim {sid} has no result.json',
                       (), 'Re-run the simulation and submit a new report.')

    circuit_names = set()
    for graph in graphs.values():
        for node in graph.get('nodes') or []:
            if not isinstance(node, dict):
                continue
            if isinstance(node.get('id'), str):
                circuit_names.add(node.get('id'))
            for label in node.get('labels') or []:
                if isinstance(label, str):
                    circuit_names.add(label)
        for entry in graph.get('components') or []:
            if isinstance(entry, dict) and isinstance(entry.get('id'), str):
                circuit_names.add(entry.get('id'))

    alt_ids = {alt.get('id') for alt in alternatives
               if isinstance(alt.get('id'), str)}
    report_evidence = set()
    report_sims = set(_cited_sims(original, alternatives, findings))
    report_checklist = set()
    for finding in findings:
        report_evidence.update(e for e in finding.get('evidence_ids') or []
                               if isinstance(e, str))
        report_checklist.update(c for c in finding.get('checklist_ids') or []
                                if isinstance(c, str))
    for entry in report.get('unresolved') or []:
        if isinstance(entry, dict) and entry.get('checklist_id') is not None:
            report_checklist.add(entry.get('checklist_id'))
    cited = {'evidence': report_evidence, 'sims': report_sims,
             'checklist': report_checklist, 'alternatives': alt_ids}
    for kind, mentioned in sorted(_mentions(report.get('summary')).items()):
        for mid in sorted(mentioned - cited[kind] - circuit_names):
            issues.add('error', 'summary',
                       f'cited_in_prose: {mid!r} appears in the summary but '
                       'is not cited in any report ID field', (),
                       'Move the ID into the matching ID field or remove it '
                       'from the prose.')
    for finding in findings:
        fid = finding.get('id') or 'finding'
        own = {'evidence': {e for e in finding.get('evidence_ids') or []
                            if isinstance(e, str)},
               'sims': {s for s in finding.get('sim_ids') or []
                        if isinstance(s, str)},
               'checklist': {c for c in finding.get('checklist_ids') or []
                             if isinstance(c, str)},
               'alternatives': alt_ids}
        for kind, mentioned in sorted(
                _mentions(finding.get('claim')).items()):
            for mid in sorted(mentioned - own[kind] - circuit_names):
                issues.add('error', fid,
                           f'cited_in_prose: {mid!r} appears in the claim '
                           'but not in that finding\u2019s ID fields', (),
                           'Move the ID into the matching ID field or remove '
                           'it from the prose.')
    return {'check_id': CHECK_ID,
            'status': 'fail' if issues.has_errors() else 'pass',
            'issues': issues.items, 'notes': []}


def _cited_sims(original, alternatives, findings):
    found = set()
    for sid in original.get('sim_ids') or []:
        if isinstance(sid, str):
            found.add(sid)
    for alt in alternatives:
        for sid in alt.get('sim_ids') or []:
            if isinstance(sid, str):
                found.add(sid)
    for finding in findings:
        for sid in finding.get('sim_ids') or []:
            if isinstance(sid, str):
                found.add(sid)
    return found
