"""Synchronous agentic investigation loop. One model-selected tool per turn.

Persists the conversation, per-call outputs, turn records, and budget after
every turn so resume never re-executes a completed call. Neither this module
nor its tools may import the scoring package.
"""
import copy
import json
import os
import uuid
from pathlib import Path

from agent import circuit_check
from agent_kit import client, progress, settings
from agent_kit.errors import (
    FeatureNotImplemented,
    ModelResponseError,
    ModelServiceError,
)
from agent_kit.tools import registry
from agent_kit.tools.context import ToolContext, ToolError
from simulation import models as devmodels

AGENT_DIR = Path(__file__).resolve().parent
MAX_NO_TOOL_STRIKES = 3
NUDGE_TEXT = 'Reply with exactly one tool call.'
CONTINUE_TEXT = 'Continue the investigation within the turn budget.'


def _instructions():
    base = (AGENT_DIR / 'system_instruction.md').read_text(encoding='utf-8')
    return base + '\n' + devmodels.device_model_guidance() + '\n'


def _atomic_write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / (uuid.uuid4().hex + '.tmp')
    tmp.write_text(json.dumps(payload, indent=2), encoding='utf-8')
    os.replace(tmp, path)


def _load_conversation(ctx):
    path = ctx.resolve('conversation.json')
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data, list):
        raise ValueError('conversation.json is corrupt')
    return data


def _save_conversation(ctx, conversation):
    _atomic_write_json(ctx.resolve('conversation.json'), conversation)


def _initial_conversation(case, ctx, limit):
    task = case.get('task') or ''
    if not task.strip():
        raise ValueError('case has no task')
    image_path = ctx.resolve('original.png')
    if not image_path.is_file():
        raise ValueError('case has no original.png')
    content = [
        {'type': 'input_text', 'text': f'Task: {task}'},
        client.image_part(image_path),
        {'type': 'input_text',
         'text': f'Limits: at most {limit} tool turns in this run; call '
                 'exactly one tool per turn; finish with submit_report.'},
    ]
    return [{'role': 'user', 'content': content}]


def _execute_call(ctx, name, arguments, call_id):
    """Run one tool call idempotently; return the output payload."""
    try:
        record_path = ctx.resolve('calls', f'{call_id}.json')
    except ToolError:
        return {'ok': False, 'error': 'bad_call_id',
                'message': f'invalid call id {call_id!r}'}
    if record_path.is_file():
        try:
            return json.loads(record_path.read_text(encoding='utf-8'))
        except ValueError:
            pass
    if name not in registry.NAMES:
        output = {'ok': False, 'error': 'unknown_tool',
                  'message': f'Unknown tool: {name}'}
    else:
        try:
            result = registry.dispatch(name, ctx, arguments, call_id)
        except ToolError as exc:
            output = {'ok': False, 'error': exc.code, 'message': exc.message}
        except ModelResponseError:
            output = {'ok': False, 'error': 'model_reply_incomplete',
                      'message': 'The image reader could not finish its '
                                 'answer. Try a smaller region, a simpler '
                                 'question, or ask the user.'}
        except FeatureNotImplemented as exc:
            output = {'ok': False, 'error': 'unavailable_tool',
                      'message': str(exc)}
        else:
            output = {'ok': True, 'result': result}
    _atomic_write_json(record_path, output)
    return output


def _output_item(call_id, output):
    # The live continuation probe confirmed "output" must be a JSON string.
    return {'type': 'function_call_output', 'call_id': call_id,
            'output': json.dumps(output)}


def _reconcile_pending(ctx, conversation):
    """Answer function_calls that have no output yet; return True if changed."""
    answered = {item.get('call_id') for item in conversation
                if isinstance(item, dict)
                and item.get('type') == 'function_call_output'}
    changed = False
    for item in conversation:
        if not isinstance(item, dict) or item.get('type') != 'function_call':
            continue
        call_id = item.get('call_id')
        if not call_id or call_id in answered:
            continue
        try:
            arguments = json.loads(item.get('arguments') or '{}')
        except ValueError:
            arguments = None
        if not isinstance(arguments, dict):
            output = {'ok': False, 'error': 'bad_arguments',
                      'message': 'tool arguments are not a JSON object'}
            record_path = None
            try:
                record_path = ctx.resolve('calls', f'{call_id}.json')
            except ToolError:
                pass
            if record_path is not None:
                _atomic_write_json(record_path, output)
        else:
            output = _execute_call(ctx, item.get('name'), arguments, call_id)
        conversation.append(_output_item(call_id, output))
        answered.add(call_id)
        changed = True
    if changed:
        _save_conversation(ctx, conversation)
    return changed


PROTECTED_TRIM_TOOLS = ('submit_report', 'request_clarification',
                          'set_checklist')
TRIM_NOTE = ('Full result saved; cite IDs from it (evidence/sim/graph ids '
             'are listed below).')


def _collect_output_ids(output):
    """Every citable id in a tool output (evidence/sim/graph/question/checklist/report)."""
    found = {'evidence_ids': set(), 'sim_ids': set(),
             'graph_versions': set(), 'question_ids': set(),
             'checklist_ids': set(), 'report_ids': set()}

    def visit(value, key=None):
        if isinstance(value, dict):
            for name, entry in value.items():
                visit(entry, name)
        elif isinstance(value, list):
            for entry in value:
                visit(entry, key)
        elif isinstance(value, str) and isinstance(key, str):
            low = key.lower()
            if low in ('evidence_id', 'evidence_ids'):
                found['evidence_ids'].add(value)
            elif low in ('sim_id', 'sim_ids', 'base_sim_id',
                         'alternative_sim_id'):
                found['sim_ids'].add(value)
            elif low in ('question_id', 'question_ids'):
                found['question_ids'].add(value)
            elif low in ('checklist_id', 'checklist_ids'):
                found['checklist_ids'].add(value)
            elif low in ('report_id', 'report_ids'):
                found['report_ids'].add(value)
            elif low == 'id' and len(value) > 1 and value[1:].isdigit():
                if value[:1] == 'C':
                    found['checklist_ids'].add(value)
                elif value[:1] == 'r':
                    found['report_ids'].add(value)
        elif (isinstance(value, int) and not isinstance(value, bool)
                and isinstance(key, str)):
            low = key.lower()
            if low in ('version', 'versions') or low.endswith(
                    ('_version', '_versions')):
                found['graph_versions'].add(value)

    visit(output)
    return {name: sorted(values) for name, values in found.items()}


def _trimmed_output_text(output, max_chars):
    """Short replacement payload for an old tool output (JSON string)."""
    ok = bool(output.get('ok'))
    if ok:
        payload = output.get('result')
    else:
        payload = {key: output[key] for key in ('error', 'message')
                   if key in output}
    summary = json.dumps(payload, sort_keys=True, default=str)[:max_chars]
    return json.dumps({'ok': ok, 'summary': summary, 'trimmed': True,
                       'note': TRIM_NOTE, 'ids': _collect_output_ids(output)},
                      sort_keys=True)


def trim_conversation(conversation, *, keep_call_ids, protected_call_ids=(),
                      max_chars=300):
    """Trimmed copy for the request; the stored conversation is untouched.

    Only function_call_output items can be trimmed. Kept in full: every
    output whose call_id is in keep_call_ids (last N turns), the
    protected latest submit/checklist/clarification outputs, and those
    without a call_id. Returns (messages, trimmed_any).
    """
    trimmed_any = False
    pruned = []
    for item in conversation:
        if (not isinstance(item, dict)
                or item.get('type') != 'function_call_output'
                or not item.get('call_id')
                or item.get('call_id') in keep_call_ids
                or item.get('call_id') in protected_call_ids
                or not isinstance(item.get('output'), str)):
            pruned.append(item)
            continue
        try:
            output = json.loads(item['output'])
        except ValueError:
            pruned.append(item)
            continue
        if not isinstance(output, dict):
            pruned.append(item)
            continue
        replacement = dict(item)
        replacement['output'] = _trimmed_output_text(output, max_chars)
        pruned.append(replacement)
        trimmed_any = True
    return pruned, trimmed_any


def _request_messages(conversation, case):
    """Request copy with old outputs trimmed (unless disabled).

    conversation.json on disk always stays complete. Returns the messages
    to send and whether any output was trimmed.
    """
    if not settings.trim_context_enabled():
        return conversation, False
    keep = settings.keep_full_turns()
    recent = case.get('turns') or []
    window = recent[-keep:] if keep > 0 else []
    keep_ids = {t.get('call_id') for t in window if t.get('call_id')}
    names = {}
    for item in conversation:
        if (isinstance(item, dict) and item.get('type') == 'function_call'
                and item.get('call_id') and item.get('name')):
            names[item['call_id']] = item['name']
    protected = {}
    for item in conversation:
        if (isinstance(item, dict)
                and item.get('type') == 'function_call_output'
                and item.get('call_id')):
            tool = names.get(item.get('call_id'))
            if tool in PROTECTED_TRIM_TOOLS:
                protected[tool] = item.get('call_id')
    messages, trimmed = trim_conversation(
        conversation, keep_call_ids=keep_ids,
        protected_call_ids=set(protected.values()),
        max_chars=settings.trim_output_chars())
    if not trimmed:
        return conversation, False
    return messages, True


def _agent_respond(request_messages, instructions, definitions):
    """One agent-turn request; retry once with a doubled output cap.

    Returns (response, output_retried). Only a reply cut off at the
    output-token limit is retried; anything else raises as before.
    """
    output_budget = settings.agent_max_output_tokens()
    try:
        response = client.respond(
            role='agent', instructions=instructions,
            messages=request_messages, tool_definitions=definitions,
            reasoning_effort='medium', max_output_tokens=output_budget,
            extra_body={'parallel_tool_calls': False})
    except ModelResponseError as exc:
        if 'max_output_tokens' not in str(exc):
            raise
        response = client.respond(
            role='agent', instructions=instructions,
            messages=request_messages, tool_definitions=definitions,
            reasoning_effort='medium',
            max_output_tokens=output_budget * 2,
            extra_body={'parallel_tool_calls': False})
        return response, True
    return response, False


def _record_turn(case, *, tool, call_id, ok, response, input_items,
                 trimmed, output_retry=False):
    case.setdefault('turns', []).append({
        'turn': len(case['turns']) + 1,
        'tool': tool,
        'call_id': call_id,
        'ok': ok,
        'usage': copy.deepcopy(response.usage),
        'request_id': response.request_id,
        'duration_s': response.duration_s,
        'model': response.model,
        'input_items': input_items, 'trimmed': trimmed,
        'output_retry': output_retry,
    })
    progress.record_model_call(case, model=response.model,
                               purpose=tool or 'no tool call',
                               usage=response.usage,
                               duration_s=response.duration_s,
                               request_id=response.request_id)


def _pause(case, ctx, reason):
    case['status'] = 'paused'
    case['pause_reason'] = reason
    ctx.save_case(case)


def _consume_stop_request(ctx, case):
    """True when the user asked to stop; clears the flag (never mid-call)."""
    if case.get('stop_requested') is True:
        case['stop_requested'] = False
        ctx.save_case(case)
        return True
    return False


def _agent_model():
    try:
        return settings.model('agent')
    except Exception:
        return None


def _run_segments(case_id, limit):
    ctx = ToolContext(case_id)
    case = ctx.load_case()
    case['status'] = 'running'
    case['pause_reason'] = None
    case['budget'] = {'segment': int(case.get('budget', {}).get('segment') or 0) + 1,
                      'limit': limit, 'used': 0}
    case.setdefault('turns', [])
    ctx.save_case(case)
    conversation = _load_conversation(ctx)
    if conversation is None:
        conversation = _initial_conversation(case, ctx, limit)
        _save_conversation(ctx, conversation)
    instructions = _instructions()
    definitions = registry.definitions()
    strikes = 0
    try:
        while True:
            try:
                _reconcile_pending(ctx, conversation)
            except ModelServiceError:
                case = ctx.load_case()
                _pause(case, ctx, 'api_error')
                break
            case = ctx.load_case()
            if _consume_stop_request(ctx, case):
                _pause(case, ctx, 'stopped_by_user')
                break
            budget = case.get('budget') or {}
            if int(budget.get('used') or 0) >= int(budget.get('limit') or 0):
                _pause(case, ctx, 'turn_budget')
                break
            case['activity'] = {
                'phase': 'investigating',
                'turn': len(case.get('turns') or []) + 1,
                'model': _agent_model(),
            }
            ctx.save_case(case)
            try:
                request_messages, trimmed = _request_messages(conversation,
                                                             case)
                response, output_retried = _agent_respond(
                    request_messages, instructions, definitions)
            except (ModelServiceError, ModelResponseError):
                case = ctx.load_case()
                _pause(case, ctx, 'api_error')
                break
            conversation.extend(copy.deepcopy(response.output_items))
            _save_conversation(ctx, conversation)
            calls = list(response.tool_calls or [])
            if not calls:
                strikes += 1
                case = ctx.load_case()
                case['budget']['used'] = int(case['budget'].get('used') or 0) + 1
                _record_turn(case, tool=None, call_id=None, ok=True,
                             input_items=len(request_messages),
                             trimmed=trimmed, output_retry=output_retried,
                             response=response)
                conversation.append({'role': 'user', 'content': [
                    {'type': 'input_text', 'text': NUDGE_TEXT}]})
                _save_conversation(ctx, conversation)
                if strikes >= MAX_NO_TOOL_STRIKES:
                    _pause(case, ctx, 'no_tool_call')
                    break
                ctx.save_case(case)
                continue
            strikes = 0
            first = calls[0]
            try:
                output = _execute_call(ctx, first.name, first.arguments,
                                       first.call_id)
            except ModelServiceError:
                case = ctx.load_case()
                _pause(case, ctx, 'api_error')
                break
            for skipped in calls[1:]:
                skipped_output = {
                    'ok': False, 'error': 'skipped',
                    'message': 'not executed: one tool per turn'}
                try:
                    record_path = ctx.resolve('calls', f'{skipped.call_id}.json')
                except ToolError:
                    record_path = None
                if record_path is not None and not record_path.is_file():
                    _atomic_write_json(record_path, skipped_output)
                conversation.append(_output_item(skipped.call_id, skipped_output))
            conversation.append(_output_item(first.call_id, output))
            _save_conversation(ctx, conversation)
            case = ctx.load_case()
            case['budget']['used'] = int(case['budget'].get('used') or 0) + 1
            _record_turn(case, tool=first.name, call_id=first.call_id,
                         input_items=len(request_messages), trimmed=trimmed,
                         output_retry=output_retried,
                         ok=bool(output.get('ok')), response=response)
            ctx.save_case(case)
            if output.get('ok') and first.name == 'submit_report':
                break
            if output.get('ok') and first.name == 'request_clarification':
                break
        case = ctx.load_case()
        case['activity'] = None
        ctx.save_case(case)
    except Exception:
        case = ctx.load_case()
        case['status'] = 'execution_failed'
        case['activity'] = None
        ctx.save_case(case)
        _save_conversation(ctx, conversation)
        raise
    return ctx.load_case()


def run_agent(case_id: str) -> dict:
    """Start a fresh investigation run. Only 'new' cases; returns the case."""
    case = progress.load(case_id)
    if case.get('status') != 'new':
        raise ValueError('run_agent starts fresh (new) cases only; '
                         'use resume_run to continue')
    ctx = ToolContext(case_id)
    if _consume_stop_request(ctx, case):
        _pause(case, ctx, 'stopped_by_user')
        return ctx.load_case()
    if circuit_check.maybe_reject(case_id):
        return progress.load(case_id)
    return _run_segments(case_id, settings.limit('MAX_AGENT_TURNS', 30))


def verification_feedback(case_id: str) -> str:
    """Build agent feedback from the latest verification record only."""
    ctx = ToolContext(case_id)
    case = ctx.load_case()
    ref = case.get('verification')
    vid = ref.get('id') if isinstance(ref, dict) else None
    if not isinstance(vid, str) or not vid.startswith('v') \
            or not vid[1:].isdigit():
        raise ValueError('no verification record to continue from')
    path = ctx.resolve('verification', f'{vid}.json')
    if not path.is_file():
        raise ValueError('verification record file is missing')
    try:
        record = json.loads(path.read_text(encoding='utf-8'))
    except ValueError:
        raise ValueError('verification record file is corrupt')
    if not isinstance(record, dict):
        raise ValueError('verification record file is corrupt')
    repeated = _previous_issue_keys(ctx, record.get('previous_verification_id'))
    lines = [f"Verification {vid} of report {record.get('report_id')} was "
             f"{record.get('overall')}. Address each issue below, then "
             'submit a new report:']
    for check in record.get('checks') or []:
        if not isinstance(check, dict) or check.get('status') == 'pass':
            continue
        for issue in check.get('issues') or []:
            if not isinstance(issue, dict):
                continue
            line = (f"[{issue.get('issue_id')}] {issue.get('check_id')} at "
                    f"{issue.get('location')}: {issue.get('message')} "
                    f"Requested action: {issue.get('requested_action')}")
            key = (issue.get('check_id'), issue.get('location'),
                   issue.get('message'))
            if key in repeated:
                line += ' [REPEATED from previous round]'
            lines.append(line)
    return '\n'.join(lines)


def _previous_issue_keys(ctx, previous_id):
    if not isinstance(previous_id, str) or not previous_id.startswith('v') \
            or not previous_id[1:].isdigit():
        return set()
    path = ctx.resolve('verification', f'{previous_id}.json')
    if not path.is_file():
        return set()
    try:
        record = json.loads(path.read_text(encoding='utf-8'))
    except ValueError:
        return set()
    if not isinstance(record, dict):
        return set()
    keys = set()
    for check in record.get('checks') or []:
        if not isinstance(check, dict):
            continue
        for issue in check.get('issues') or []:
            if not isinstance(issue, dict):
                continue
            keys.add((issue.get('check_id'), issue.get('location'),
                      issue.get('message')))
    return keys


def resume_run(case_id: str, feedback: str = '') -> dict:
    """Continue a paused, answered, or verification-feedback run."""
    ctx = ToolContext(case_id)
    case = ctx.load_case()
    status = case.get('status')
    if status == 'needs_input' and case.get('pending_question') is not None:
        raise ValueError('cannot resume: the pending question is unanswered')
    if status not in ('paused', 'needs_input', 'verification_failed',
                      'verification_inconclusive'):
        raise ValueError(f'cannot resume from status {status!r}')
    conversation = _load_conversation(ctx)
    if conversation is None:
        conversation = _initial_conversation(
            case, ctx, settings.limit('MAX_RESUME_TURNS', 15))
    parts = []
    answer = case.get('last_answer')
    if status == 'needs_input' and isinstance(answer, dict):
        parts.append(f"User answer {answer.get('evidence_id')}: "
                     f"{answer.get('answer')}")
        case['last_answer'] = None
        ctx.save_case(case)
    if feedback:
        parts.append(feedback)
    if not parts:
        parts.append(CONTINUE_TEXT)
    conversation.append({'role': 'user', 'content': [
        {'type': 'input_text', 'text': '\n'.join(parts)}]})
    _save_conversation(ctx, conversation)
    return _run_segments(case_id, settings.limit('MAX_RESUME_TURNS', 15))
