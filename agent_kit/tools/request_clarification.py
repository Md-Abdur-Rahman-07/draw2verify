"""Persist question and pause for user. Resume only after answer."""
import copy

from agent_kit import progress
from agent_kit.tools.context import ToolError


FIX_MESSAGE = ('Ask ONE short question (max 220 characters) with '
               '2-5 short options. Ask the next question after the '
               'user answers.')


def run(ctx, question, options=None, checklist_ids=None):
    valid = True
    if not isinstance(question, str) or not question.strip():
        valid = False
    elif len(question) > 220 or question.count('?') > 2:
        valid = False
    if not isinstance(options, list) or not 2 <= len(options) <= 5:
        valid = False
    else:
        for option in options:
            if not isinstance(option, str) or not option.strip():
                valid = False
                break
            if len(option) > 60:
                valid = False
                break
    case = ctx.load_case()
    known = {item.get('id') for item in case.get('checklist') or []
             if isinstance(item, dict)}
    if checklist_ids is not None:
        if not isinstance(checklist_ids, list):
            valid = False
        else:
            for cid in checklist_ids:
                if cid not in known:
                    valid = False
                    break
    if not valid:
        raise ToolError('invalid_question', FIX_MESSAGE)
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
