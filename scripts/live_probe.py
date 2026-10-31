"""OPT-IN live probe for the Meta model adapter. Never runs in tests or CI.

Sends ONE minimal text-only request to AGENT_MODEL with a single trivial
function tool, then saves a SANITIZED copy of the raw response body (no
headers, no key) to tests/fixtures/live_tool_call_response.json and reports
whether the candidate tool-call parser understood it.

Run manually from the project root only:
    .\\.venv\\Scripts\\python.exe scripts/live_probe.py --confirm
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--confirm', action='store_true',
                        help='Required: acknowledge sending one live API request')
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
            max_output_tokens=256)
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
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
