"""Validate task-linked checklist; stable IDs, status, evidence refs."""
import copy

from agent_kit.tools.context import ToolError


def run(ctx, items):
    data = copy.deepcopy(items)
    if not isinstance(data, list):
        raise ToolError('invalid_checklist', 'items must be a list')
    known_evidence = set(ctx.evidence_ids())
    seen = set()
    problems = []
    for position, item in enumerate(data):
        if not isinstance(item, dict):
            problems.append(f'item {position}: must be an object')
            continue
        ident = item.get('id')
        where = f"item '{ident}'" if isinstance(ident, str) else f'item {position}'
        if isinstance(ident, str):
            if ident in seen:
                problems.append(f"duplicate checklist id '{ident}'")
            seen.add(ident)
        question = item.get('question')
        if isinstance(question, str) and not question.strip():
            problems.append(f'{where}: question must be non-empty text')
        eids = item.get('evidence_ids')
        if isinstance(eids, list):
            for eid in eids:
                if eid not in known_evidence:
                    problems.append(f"{where}: references unknown evidence '{eid}'")
            if item.get('status') == 'supported' and not eids:
                problems.append(f"{where}: status 'supported' requires "
                                'at least one evidence_id')
    if problems:
        raise ToolError('invalid_checklist',
                        'Invalid checklist:\n- ' + '\n- '.join(problems))
    case = ctx.load_case()
    case['checklist'] = data
    ctx.save_case(case)
    return {'checklist': data}
