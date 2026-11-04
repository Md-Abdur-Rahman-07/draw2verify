"""Claims judge: verdicts on findings, goal states and task coverage.

The model receives the task, the report, cited evidence records and sim
summaries, the cited graphs and the image, with fixed judge instructions.
It never receives scoring references.
"""
import json

from agent_kit import client
from agent_kit.errors import (
    ConfigError,
    ModelResponseError,
    ModelServiceError,
)
from agent_kit.tools.context import ToolError
from verification.common import Issues, load_json

CHECK_ID = 'claims'

VERDICTS = ('supported', 'unsupported', 'uncertain')
ASSESSMENTS = ('agree', 'disagree', 'uncertain')

CLAIMS_JUDGE_INSTRUCTIONS = (
    'Judge the supplied draft report only against the supplied task, '
    'evidence, simulations, graphs and image. Distinguish measured claims '
    '(need matching sim values), calculated claims (need shown working and '
    'evidence), observed claims (need cited readings) and assumptions. Flag '
    'overclaims such as general safety or hardware readiness. A correct '
    'analysis may conclude the original misses the goal; verification '
    'status stays separate from goal status. If the task states no target '
    'or requirement to meet, treat a "met" goal status as a goal_status '
    'disagreement. Return ONLY one JSON object: '
    '{"findings": [{"finding_id", "verdict": '
    '"supported"|"unsupported"|"uncertain", "reason"}], "goal_status": '
    '{"original": "agree"|"disagree"|"uncertain", "alternatives": [{"id", '
    '"assessment": "agree"|"disagree"|"uncertain"}]}, "task_coverage": '
    '{"addressed": bool, "missing": [text]}, "overclaims": [text]}. '
    'When the task asks to estimate, calculate or find a quantity, the '
    'report must state it as a number with units supported by cited '
    'evidence or simulations; vague wording (for example "about the '
    'supply magnitude") means task_coverage.addressed is false. Flag '
    'dimensional errors (a current stated as equal to a voltage, and '
    'similar) as unsupported.'
)

UNSUPPORTED_JUDGE_INSTRUCTIONS = (
    'This draft report declines the analysis as unsupported '
    '(analysis_status "unsupported"). Judge it ONLY by these two '
    'rules: (a) the report names an unsupported part (transistor, '
    'MOSFET, op-amp, IC, microcontroller, transformer, relay, logic '
    'gate or similar) that is backed by the cited evidence; (b) the '
    'report makes no numerical claim for the asked quantity. Do NOT '
    'require numbers, simulations or goal progress: '
    'task_coverage.addressed is true when (a) and (b) hold. '
    'goal_status.original "not_applicable" is correct: assess '
    '"agree". General sentences about what the product supports '
    'are product information, not claims: never list them under '
    'overclaims. Flag a numerical value for the asked quantity, or '
    'safety or hardware-readiness claims, as overclaims. Observed '
    'findings need cited readings, as usual. Return ONLY one JSON '
    'object: {"findings": [{"finding_id", "verdict": '
    '"supported"|"unsupported"|"uncertain", "reason"}], '
    '"goal_status": {"original": "agree"|"disagree"|"uncertain", '
    '"alternatives": [{"id", "assessment": '
    '"agree"|"disagree"|"uncertain"}]}, "task_coverage": '
    '{"addressed": bool, "missing": [text]}, "overclaims": [text]}.'
)

def _cited_ids(report, case):
    original = report.get('original')
    original = original if isinstance(original, dict) else {}
    alternatives = [alt for alt in report.get('alternatives') or []
                    if isinstance(alt, dict)]
    findings = [item for item in report.get('findings') or []
                if isinstance(item, dict)]
    versions = set()
    if isinstance(original.get('graph_version'), int):
        versions.add(original.get('graph_version'))
    for alt in alternatives:
        if isinstance(alt.get('graph_version'), int):
            versions.add(alt.get('graph_version'))
    sims = set()
    for sid in original.get('sim_ids') or []:
        if isinstance(sid, str):
            sims.add(sid)
    for alt in alternatives:
        for sid in alt.get('sim_ids') or []:
            if isinstance(sid, str):
                sims.add(sid)
    for finding in findings:
        for sid in finding.get('sim_ids') or []:
            if isinstance(sid, str):
                sims.add(sid)
    evidence = set()
    for finding in findings:
        for eid in finding.get('evidence_ids') or []:
            if isinstance(eid, str):
                evidence.add(eid)
    for item in case.get('checklist') or []:
        if not isinstance(item, dict):
            continue
        for eid in item.get('evidence_ids') or []:
            if isinstance(eid, str):
                evidence.add(eid)
    return versions, sims, evidence


def _evidence_records(ctx, eids):
    records = {}
    for eid in sorted(eids):
        try:
            data, error = load_json(ctx.resolve('evidence', f'{eid}.json'))
        except ToolError:
            records[eid] = {'id': eid, 'unavailable': 'invalid path'}
            continue
        if error is not None or not isinstance(data, dict):
            records[eid] = {'id': eid, 'unavailable': 'missing or corrupt'}
            continue
        records[eid] = {'id': eid, 'kind': data.get('kind'),
                        'observation': data.get('observation'),
                        'confidence': data.get('confidence'),
                        'uncertainty': data.get('uncertainty')}
    return records


def _sim_summaries(ctx, sids):
    records = {}
    for sid in sorted(sids):
        try:
            data, error = load_json(
                ctx.resolve('simulations', sid, 'result.json'))
        except ToolError:
            records[sid] = {'sim_id': sid, 'unavailable': 'invalid path'}
            continue
        if error is not None or not isinstance(data, dict):
            records[sid] = {'sim_id': sid, 'unavailable': 'missing or corrupt'}
            continue
        records[sid] = {'sim_id': sid,
                        'graph_version': data.get('graph_version'),
                        'analysis': data.get('analysis'),
                        'measurements': data.get('measurements'),
                        'independent_check': data.get('independent_check'),
                        'assumptions': data.get('assumptions')}
    return records


def _cited_graphs(ctx, versions):
    graphs = {}
    for version in sorted(versions):
        try:
            data, error = load_json(
                ctx.resolve('graphs', f'v{version}.json'))
        except ToolError:
            graphs[str(version)] = {'unavailable': 'invalid path'}
            continue
        if error is not None or not isinstance(data, dict):
            graphs[str(version)] = {'unavailable': 'missing or corrupt'}
            continue
        graphs[str(version)] = data
    return graphs


def _report_subset(report):
    return {key: report.get(key) for key in
            ('summary', 'analysis_status', 'original', 'alternatives',
             'findings', 'assumptions', 'unresolved')}


def _parse_judgment(text):
    body = text.strip() if isinstance(text, str) else ''
    if body.startswith('```'):
        if not body.startswith('```json') or not body.endswith('```'):
            return None
        body = body[len('```json'):-len('```')]
    try:
        data = json.loads(body)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _validation_problems(judgment, report):
    problems = []
    findings = [item for item in report.get('findings') or []
                if isinstance(item, dict)]
    wanted = {item.get('id') for item in findings}
    entries = judgment.get('findings')
    if not isinstance(entries, list):
        problems.append('findings is not a list')
        entries = []
    seen = {}
    for entry in entries:
        if not isinstance(entry, dict):
            problems.append('a finding entry is not an object')
            continue
        fid = entry.get('finding_id')
        if fid not in wanted:
            problems.append(f'verdict for unknown finding {fid!r}')
        elif fid in seen:
            problems.append(f'duplicate verdict for finding {fid!r}')
        else:
            seen[fid] = entry
        if entry.get('verdict') not in VERDICTS:
            problems.append(f'verdict for {fid!r} is not '
                            'supported/unsupported/uncertain')
        if not isinstance(entry.get('reason'), str):
            problems.append(f'reason for {fid!r} is not text')
    for fid in sorted(wanted - set(seen)):
        problems.append(f'finding {fid!r} has no verdict')
    goal = judgment.get('goal_status')
    if not isinstance(goal, dict):
        problems.append('goal_status is not an object')
        goal = {}
    if goal.get('original') not in ASSESSMENTS:
        problems.append('goal_status.original is not '
                        'agree/disagree/uncertain')
    alternatives = [alt for alt in report.get('alternatives') or []
                    if isinstance(alt, dict)]
    wanted_alts = {alt.get('id') for alt in alternatives}
    entries = goal.get('alternatives')
    if not isinstance(entries, list):
        problems.append('goal_status.alternatives is not a list')
        entries = []
    seen_alts = set()
    for entry in entries:
        if not isinstance(entry, dict):
            problems.append('an alternative entry is not an object')
            continue
        aid = entry.get('id')
        if aid not in wanted_alts:
            problems.append(f'assessment for unknown alternative {aid!r}')
        elif aid in seen_alts:
            problems.append(f'duplicate assessment for {aid!r}')
        else:
            seen_alts.add(aid)
        if entry.get('assessment') not in ASSESSMENTS:
            problems.append(f'assessment for {aid!r} is not '
                            'agree/disagree/uncertain')
    for aid in sorted(wanted_alts - seen_alts):
        problems.append(f'alternative {aid!r} has no assessment')
    coverage = judgment.get('task_coverage')
    if not isinstance(coverage, dict):
        problems.append('task_coverage is not an object')
        coverage = {}
    if not isinstance(coverage.get('addressed'), bool):
        problems.append('task_coverage.addressed is not a boolean')
    missing = coverage.get('missing')
    if not isinstance(missing, list) or any(
            not isinstance(item, str) for item in missing):
        problems.append('task_coverage.missing is not a text list')
    overclaims = judgment.get('overclaims')
    if not isinstance(overclaims, list) or any(
            not isinstance(item, str) for item in overclaims):
        problems.append('overclaims is not a text list')
    return problems


def _inconclusive(issues, message, model_call=None):
    issues.add('warning', CHECK_ID, message, (),
               'Re-run verification; the judge reply could not be used.')
    return {'check_id': CHECK_ID, 'status': 'inconclusive',
            'issues': issues.items, 'notes': [], 'model_call': model_call}


def run(ctx, report, case):
    issues = Issues(CHECK_ID)
    versions, sims, evidence = _cited_ids(report, case)
    bundle = {
        'task': case.get('task'),
        'report': _report_subset(report),
        'evidence': _evidence_records(ctx, evidence),
        'simulations': _sim_summaries(ctx, sims),
        'graphs': _cited_graphs(ctx, versions),
    }
    try:
        image_path = ctx.resolve('original.png')
    except ToolError:
        image_path = None
    content = [{'type': 'input_text',
                'text': 'Judge this draft:\n'
                        + json.dumps(bundle, indent=2, sort_keys=True,
                                     default=str)}]
    if image_path is not None and image_path.is_file():
        try:
            content.append(client.image_part(image_path))
        except ValueError:
            bundle['image_note'] = 'original.png is unreadable'
            content[0]['text'] = 'Judge this draft:\n' + json.dumps(
                bundle, indent=2, sort_keys=True, default=str)
    else:
        bundle['image_note'] = 'original.png is missing'
        content[0]['text'] = 'Judge this draft:\n' + json.dumps(
            bundle, indent=2, sort_keys=True, default=str)
    if report.get('analysis_status') == 'unsupported':
        instructions = UNSUPPORTED_JUDGE_INSTRUCTIONS
    else:
        instructions = CLAIMS_JUDGE_INSTRUCTIONS
    try:
        try:
            response = client.respond(
                role='verifier', instructions=instructions,
                messages=[{'role': 'user', 'content': content}],
                reasoning_effort='medium', max_output_tokens=4096)
        except ModelResponseError as exc:
            if 'max_output_tokens' not in str(exc):
                raise
            response = client.respond(
                role='verifier', instructions=instructions,
                messages=[{'role': 'user', 'content': content}],
                reasoning_effort='medium', max_output_tokens=8192)
    except (ConfigError, ModelServiceError, ModelResponseError) as exc:
        return _inconclusive(
            issues, f'Claims judge failed ({type(exc).__name__}); treated '
                    'as inconclusive.')
    model_call = {'model': response.model, 'usage': response.usage,
                  'request_id': response.request_id,
                  'duration_s': response.duration_s, 'reused': False}
    judgment = _parse_judgment(response.text)
    if judgment is None:
        return _inconclusive(
            issues, 'Judge reply was not valid JSON; treated as '
                    'inconclusive.', model_call)
    problems = _validation_problems(judgment, report)
    if problems:
        return _inconclusive(
            issues, 'Judge reply malformed: ' + '; '.join(problems[:5]),
            model_call)
    uncertain = False
    for entry in judgment['findings']:
        fid = entry['finding_id']
        verdict = entry['verdict']
        if verdict == 'unsupported':
            issues.add('error', fid, f'Finding {fid} is unsupported: '
                       f"{entry['reason']}", (),
                       'Strengthen the finding with cited evidence or sims, '
                       'or mark it unresolved.')
        elif verdict == 'uncertain':
            uncertain = True
    goal = judgment['goal_status']
    if goal['original'] == 'disagree':
        issues.add('error', 'original', 'Judge disagrees with the original '
                   'goal status.', (),
                   'Re-examine the goal against the sims and evidence.')
    elif goal['original'] == 'uncertain':
        uncertain = True
    for entry in goal['alternatives']:
        if entry['assessment'] == 'disagree':
            issues.add('error', entry['id'], f"Judge disagrees with the "
                       f"{entry['id']} goal status.", (),
                       'Re-examine the goal against the sims and evidence.')
        elif entry['assessment'] == 'uncertain':
            uncertain = True
    coverage = judgment['task_coverage']
    if coverage['addressed'] is False:
        for item in coverage['missing']:
            issues.add('error', 'task', f'Task not addressed: {item}', (),
                       'Cover the missing point or record why it cannot be '
                       'covered.')
    for item in judgment['overclaims']:
        issues.add('error', 'report', f'Overclaim: {item}', (),
                   'Remove or narrow the claim to what the evidence shows.')
    if issues.has_errors():
        return {'check_id': CHECK_ID, 'status': 'fail',
                'issues': issues.items, 'notes': [], 'model_call': model_call}
    if uncertain:
        return {'check_id': CHECK_ID, 'status': 'inconclusive',
                'issues': issues.items,
                'notes': ['Judge left one or more items uncertain.'],
                'model_call': model_call}
    return {'check_id': CHECK_ID, 'status': 'pass', 'issues': issues.items,
            'notes': [], 'model_call': model_call}
