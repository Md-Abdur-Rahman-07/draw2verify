"""Persist question and pause for user. Resume only after answer."""
import copy

from agent_kit import progress
from agent_kit.tools.context import ToolError


FIX_MESSAGE = ('Ask ONE short question (max 300 characters) with '
               '2-5 short options. A confirmation list may follow a '
               'colon. Ask the next question after the user answers.')

TOO_MANY_MESSAGE = ('Question limit reached (2 per case). '
                    'Use a stated default and continue.')


def _marks_outside_list(question):
    """Question marks outside the confirmation list."""
    before, sep, _after = question.partition(':')
    return before.count('?') if sep else question.count('?')


def run(ctx, question, options=None, checklist_ids=None):
    case = ctx.load_case()
    if int(case.get('question_counter') or 0) >= 2:
        raise ToolError('too_many_questions', TOO_MANY_MESSAGE)
    valid = True
    if not isinstance(question, str) or not question.strip():
        valid = False
    elif len(question) > 300 or _marks_outside_list(question) > 2:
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
