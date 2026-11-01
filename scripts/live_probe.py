"""OPT-IN live probe for the Meta model adapter. Never runs in tests or CI.

Sends ONE minimal text-only request to AGENT_MODEL with a single trivial
function tool, then saves a SANITIZED copy of the raw response body (no
headers, no key) to tests/fixtures/live_tool_call_response.json and reports
whether the candidate tool-call parser understood it.

Run manually from the project root only:
    .\\.venv\\Scripts\\python.exe scripts/live_probe.py --confirm
Add --continuation for a second call proving the function_call_output
round-trip (still requires --confirm; two small API calls total).
Add --previous-response to send turn 2 twice: once with ONLY the tool
output plus previous_response_id (UNCONFIRMED server-side state), once
with the full history; it compares turn-2 input_tokens (three API calls).
The loop never uses previous_response_id; keep
AGENT_USE_PREVIOUS_RESPONSE=false until a probe succeeds.
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from agent_kit import client, settings  # noqa: E402
from agent_kit.errors import (  # noqa: E402
    ConfigError,
    ModelResponseError,
    ModelServiceError,
)

FIXTURE_PATH = os.path.join(ROOT, 'tests', 'fixtures', 'live_tool_call_response.json')
CONTINUATION_FIXTURE_PATH = os.path.join(
    ROOT, 'tests', 'fixtures', 'live_continuation_response.json')


PREVIOUS_RESPONSE_FIXTURE_PATH = os.path.join(
    ROOT, 'tests', 'fixtures', 'live_previous_response.json')


def previous_response_probe(tool, messages, response):
    """Turn 2 via previous_response_id vs full history; compare tokens.

    UNCONFIRMED server-side state. Turn 1 runs as in --continuation; then
    turn 2 goes out twice (output-only with previous_response_id, and full
    history) so the owner can compare input_tokens. Never called by tests.
    """
    if not response.tool_calls:
        print('Previous-response: SKIPPED (turn 1 produced no tool call).')
        return 1
    previous_id = response.raw.get('id') \
        if isinstance(response.raw, dict) else None
    if not previous_id:
        print('Previous-response: SKIPPED (turn-1 reply has no id).')
        return 1
    call = response.tool_calls[0]
    output_item = client.function_call_output_item(
        call.call_id, '{"answer": 4}')
    try:
        stored = client.respond(
            role='agent',
            instructions='Summarize the tool result in one short sentence.',
            messages=[output_item],
            tool_definitions=[tool],
            reasoning_effort='low',
            max_output_tokens=1024,
            extra_body={'parallel_tool_calls': False,
                        'previous_response_id': previous_id})
    except (ConfigError, ModelServiceError, ModelResponseError) as exc:
        print(f'Previous-response turn 2 failed: '
              f'{type(exc).__name__}: {exc}')
        return 1
    with open(PREVIOUS_RESPONSE_FIXTURE_PATH, 'w', encoding='utf-8') as file:
        json.dump(client.sanitize_json(stored.raw), file, indent=2)
        file.write('\n')
    print(f'Sanitized raw response saved to {PREVIOUS_RESPONSE_FIXTURE_PATH}')
    turn2_full = (list(messages) + list(response.output_items) +
                  [output_item])
    try:
        full = client.respond(
            role='agent',
            instructions='Summarize the tool result in one short sentence.',
            messages=turn2_full,
            tool_definitions=[tool],
            reasoning_effort='low',
            max_output_tokens=1024,
            extra_body={'parallel_tool_calls': False})
    except (ConfigError, ModelServiceError, ModelResponseError) as exc:
        print(f'Full-history turn 2 failed: {type(exc).__name__}: {exc}')
        return 1
    prev_tokens = (stored.usage or {}).get('input_tokens')
    full_tokens = (full.usage or {}).get('input_tokens')
    print(f'Previous-response turn-2 input_tokens: {prev_tokens}')
    print(f'Full-history turn-2 input_tokens: {full_tokens}')
    ok = bool(stored.text) and not stored.tool_calls
    if ok:
        print('Previous-response: SUCCEEDED (plain text reply received).')
        return 0
    print('Previous-response: UNEXPECTED (no plain text reply).')
    return 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--confirm', action='store_true',
                        help='Required: acknowledge sending one live API request')
    parser.add_argument('--continuation', action='store_true',
                        help='Send a second call with the turn-1 output plus '
                             'a function_call_output, expecting a text reply')
    parser.add_argument('--previous-response', action='store_true',
                        help='Turn 2 via previous_response_id plus a '
                             'full-history turn 2; compare input_tokens')
    args = parser.parse_args(argv)
    if os.getenv('CI'):
        print('Refusing to probe: CI is set. Run manually with --confirm instead.')
        return 2
    if not args.confirm:
        print('Refusing to probe: pass --confirm to send one live API request.')
        return 2

    try:
        settings.model('agent')
        settings.api_key()
    except ConfigError as exc:
        print(f'Not configured: {exc}')
        return 1

    tool = {
        'name': 'get_answer',
        'description': 'Return the trivial answer for x.',
        'parameters': {
            'type': 'object',
            'properties': {'x': {'type': 'integer'}},
            'required': ['x'],
            'additionalProperties': False,
        },
    }
    messages = [{'role': 'user', 'content': [{
        'type': 'input_text',
        'text': 'Call get_answer with x=2. Reply only via the tool call.',
    }]}]
    try:
        response = client.respond(
            role='agent',
            instructions='You answer only by calling the provided tool.',
            messages=messages,
            tool_definitions=[tool],
            reasoning_effort='low',
            max_output_tokens=1024,
            extra_body={'parallel_tool_calls': False})
    except (ConfigError, ModelServiceError, ModelResponseError) as exc:
        print(f'Probe failed: {type(exc).__name__}: {exc}')
        record = getattr(exc, 'record', None)
        if record is not None:
            print('Record: ' + json.dumps(record, indent=2))
        return 1

    os.makedirs(os.path.dirname(FIXTURE_PATH), exist_ok=True)
    with open(FIXTURE_PATH, 'w', encoding='utf-8') as handle:
        json.dump(client.sanitize_json(response.raw), handle, indent=2)
        handle.write('\n')

    print('Probe request sent: 1 text-only call to AGENT_MODEL (effort=low).')
    print('Record: ' + json.dumps(response.log_record(), indent=2))
    if response.tool_calls:
        print('Candidate tool-call parser: UNDERSTOOD the response.')
        for call in response.tool_calls:
            print(f'  {call.name}({json.dumps(call.arguments)}) call_id={call.call_id}')
    else:
        seen = sorted({item.get('type') for item in response.output_items
                       if isinstance(item, dict)})
        print('Candidate tool-call parser: DID NOT UNDERSTAND '
              f'(no function_call items; item types seen: {seen}).')
        print('Text: ' + (response.text[:500] if response.text else '(empty)'))
    print(f'Sanitized raw response saved to {FIXTURE_PATH}')
    if args.previous_response:
        return previous_response_probe(tool, messages, response)
    if not args.continuation:
        return 0
    if not response.tool_calls:
        print('Continuation: SKIPPED (turn 1 produced no tool call).')
        return 1
    call = response.tool_calls[0]
    turn2 = (list(messages) + list(response.output_items) + [
        client.function_call_output_item(call.call_id, '{"answer": 4}')])
    try:
        response2 = client.respond(
            role='agent',
            instructions='Summarize the tool result in one short sentence.',
            messages=turn2,
            tool_definitions=[tool],
            reasoning_effort='low',
            max_output_tokens=1024,
            extra_body={'parallel_tool_calls': False})
    except (ConfigError, ModelServiceError, ModelResponseError) as exc:
        print(f'Continuation failed: {type(exc).__name__}: {exc}')
        return 1
    with open(CONTINUATION_FIXTURE_PATH, 'w', encoding='utf-8') as handle:
        json.dump(client.sanitize_json(response2.raw), handle, indent=2)
        handle.write('\n')
    print('Record: ' + json.dumps(response2.log_record(), indent=2))
    print(f'Sanitized raw response saved to {CONTINUATION_FIXTURE_PATH}')
    if response2.text and not response2.tool_calls:
        print('Continuation: SUCCEEDED (text reply received).')
        return 0
    print('Continuation: UNEXPECTED (no plain text reply).')
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
