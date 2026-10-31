# Changelog

## 2026-10-31 — milestone 3, step 1: live probe confirmed
One live probe call to muse-spark-1.3 succeeded; sanitized response saved to
tests/fixtures/live_tool_call_response.json with an offline parsing test. Confirmed:
function tool request shape, function_call items, usage fields, "instructions", and
request ID return. The function_call_output continuation stays UNCONFIRMED for Milestone 4.

## 2026-10-31 — milestone 3, step 1: Meta model API adapter
Added Responses adapter (agent_kit/client.py) with text/image requests, model IDs from
settings, bounded retries with Retry-After, and sanitized log records. Added ConfigError,
ModelServiceError, and ModelResponseError (agent_kit/errors.py); timeout/retry settings
and .env.example docs; offline scripts/preflight.py; opt-in scripts/live_probe.py
(single --confirm call, never in tests/CI); offline tests/test_client.py with a candidate
tool-call fixture. 32/32 offline tests pass. No live request sent; function tools, usage
fields, response status, and request-ID header remain UNCONFIRMED (see handbook/STATUS.md).
Transcription still raises FeatureNotImplemented.

## 2026-10-31 — scaffold
Added workshop-style layout, handbook, working local UI demo, persistence, contracts and TODO interfaces.
