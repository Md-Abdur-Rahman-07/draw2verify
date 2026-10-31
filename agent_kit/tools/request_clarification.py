"""Persist question and pause for user. Resume only after answer."""
import copy

from agent_kit import progress
from agent_kit.tools.context import ToolError


def run(ctx, question, options=None, checklist_ids=None):
    problems = []
    if not isinstance(question, str) or not question.strip():
        problems.append('question must be non-empty text')
    if options is not None:
        if not isinstance(options, list):
            problems.append('options must be a list or null')
        else:
            for option in options:
                if not isinstance(option, str) or not option.strip():
                    problems.append('options must be non-empty text')
                    break
    case = ctx.load_case()
    known = {item.get('id') for item in case.get('checklist') or []
             if isinstance(item, dict)}
    if checklist_ids is not None:
        if not isinstance(checklist_ids, list):
            problems.append('checklist_ids must be a list or null')
        else:
            for cid in checklist_ids:
                if cid not in known:
                    problems.append(f"unknown checklist id '{cid}'")
    if problems:
        raise ToolError('invalid_question',
                        'Invalid clarification request:\n- ' + '\n- '.join(problems))
    counter = int(case.get('question_counter') or 0) + 1
    case['question_counter'] = counter
    question_id = f'Q{counter}'
    case['pending_question'] = {
        'id': question_id,
        'question': question,
        'options': copy.deepcopy(options),
        'checklist_ids': copy.deepcopy(checklist_ids),
        'created_at': progress.now(),
    }
    case['status'] = 'needs_input'
    ctx.save_case(case)
    return {'question_id': question_id, 'status': 'needs_input'}
