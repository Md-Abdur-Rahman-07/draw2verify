"""Pre-analysis circuit and question check. Added after the evaluation.

One small reader call decides whether the upload is a circuit drawing at
all and whether the user's request is about this circuit. Only a
high-confidence "not a circuit" verdict or a high-confidence "unrelated
question" verdict stops the analysis; anything unsure fails open to the
normal flow, never blocking a real circuit on an unsure check. The
evaluation runner disables this check so evaluated behaviour is unchanged.
"""
import hashlib
import json

from agent_kit import client, progress, settings

INSTRUCTIONS = (
    'Does this image contain an electronic circuit drawing or schematic '
    '(hand-drawn or printed)? Also classify the user request below as '
    'circuit_question (about this circuit), general_request (vague like '
    '"analyze it" or "explain this"), or unrelated (not about this '
    'circuit). Reply ONLY JSON: '
    '{"is_circuit": true|false, "confidence": "high"|"medium"|"low", '
    '"reason": str, "task_kind": "circuit_question"|"general_request"|'
    '"unrelated", "task_reason": str}')
MAX_OUTPUT_TOKENS = 300
_TASK_KINDS = ('circuit_question', 'general_request', 'unrelated')


def _parse_verdict(text):
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    if not isinstance(data.get('is_circuit'), bool):
        return None
    if data.get('confidence') not in ('high', 'medium', 'low'):
        return None
    reason = data.get('reason')
    kind = data.get('task_kind')
    if kind not in _TASK_KINDS:
        kind = None
    task_reason = data.get('task_reason')
    return {'is_circuit': data['is_circuit'],
            'confidence': data['confidence'],
            'reason': reason if isinstance(reason, str) else '',
            'task_kind': kind,
            'task_reason': task_reason if isinstance(task_reason, str)
            else ''}


def maybe_reject(case_id):
    """Run the check for a new analysis; True when the analysis is stopped.

    Stops only for a high-confidence not-a-circuit verdict (status
    "not_a_circuit") or a high-confidence unrelated-question verdict
    (status "needs_question"). Fail-open: a disabled setting, a missing
    image, a cached verdict, an unsure or malformed reply, or any API
    error all proceed normally.
    """
    if not settings.circuit_check_enabled():
        return False
    case = progress.load(case_id)
    image_path = progress.directory(case_id) / 'original.png'
    if not image_path.is_file():
        return False
    digest = hashlib.sha256(image_path.read_bytes()).hexdigest()
    task = case.get('task') or ''
    cached = case.get('circuit_check')
    verdict = None
    if isinstance(cached, dict) and cached.get('image_sha256') == digest \
            and cached.get('task') == task \
            and isinstance(cached.get('is_circuit'), bool) \
            and cached.get('confidence') in ('high', 'medium', 'low'):
        kind = cached.get('task_kind')
        verdict = {'is_circuit': cached['is_circuit'],
                   'confidence': cached['confidence'],
                   'reason': cached.get('reason')
                   if isinstance(cached.get('reason'), str) else '',
                   'task_kind': kind if kind in _TASK_KINDS else None,
                   'task_reason': cached.get('task_reason')
                   if isinstance(cached.get('task_reason'), str) else ''}
    else:
        try:
            response = client.respond(
                role='reader', instructions=INSTRUCTIONS,
                messages=[{'role': 'user', 'content': [
                    {'type': 'input_text',
                     'text': 'User request: %s' % task[:2000]},
                    client.image_part(image_path),
                    {'type': 'input_text',
                     'text': 'Reply ONLY with the JSON verdict.'}]}],
                reasoning_effort='low',
                max_output_tokens=MAX_OUTPUT_TOKENS)
        except Exception:
            return False
        progress.record_model_call(
            case, model=response.model, purpose='circuit check',
            usage=response.usage, duration_s=response.duration_s,
            request_id=response.request_id)
        progress.save(case)
        verdict = _parse_verdict(response.text)
        if verdict is None:
            return False
        case['circuit_check'] = {'image_sha256': digest, 'task': task,
                                 **verdict}
        progress.save(case)
    if verdict['is_circuit'] is False \
            and verdict['confidence'] == 'high':
        case['status'] = 'not_a_circuit'
        case['pause_reason'] = None
        progress.save(case)
        return True
    if verdict['task_kind'] == 'unrelated' \
            and verdict['confidence'] == 'high':
        case['status'] = 'needs_question'
        case['pause_reason'] = None
        progress.save(case)
        return True
    return False
