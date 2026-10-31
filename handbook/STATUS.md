# Implementation status

## Authoritative plan (8 milestones)
The table below is the authoritative plan. The handbook chapter files 01–06
are detailed implementation guides for their topics, not the schedule.

| # | Milestone | State |
|---|-----------|-------|
| 1 | Repository and handbook | foundation prepared |
| 2 | Seed dataset | prepared and locally validated (10 dev / 20 heldout) |
| 3 | Model adapters and tools | IN PROGRESS (step 1 adapter done; live probe confirmed 2026-10-31) |
| 4 | Agentic investigation loop | pending |
| 5 | Independent verification | pending |
| 6 | Feedback and tested alternatives | pending |
| 7 | Complete user experience | pending |
| 8 | Evaluation and submission | pending |

## Working now
- Meta model API adapter: text/image requests, bounded retries, safe records.
- Two UI pages: investigation and evaluation; responsive plain HTML/CSS/JS.
- Local image upload validation, case creation/history, task clarification, event display.
- Explicit demo draft → failed review → feedback → revised draft → demo pass.
- Original/proposal selection; demo-only snapshot download.
- Config loading, atomic case saves, tool allowlist, starter graph JSON schema, offline CI tests.

## Model API contract (milestone 3, step 1)
CONFIRMED (owner playground export + working prototype): POST
{META_API_BASE_URL}/responses (default https://api.meta.ai/v1) with Bearer
auth; body {"model", "input", "stream": false, "max_output_tokens",
"reasoning": {"effort": "low|medium|high"}}; input_text/input_image parts
(base64 data URL); text in output items type "message" -> content type
"output_text" -> "text". Backend always uses stream=false.
CONFIRMED by a live probe on 2026-10-31 with muse-spark-1.3 (sanitized
response in tests/fixtures/live_tool_call_response.json): function tool
request shape, function_call output items, usage fields (input_tokens,
output_tokens, total_tokens), the top-level "instructions" field, and a
request ID being returned.
Still UNCONFIRMED: the continuation input item (function_call_output; to be
tested in Milestone 4) and response status/incomplete_details handling beyond
the "completed" value seen so far. Transcription endpoint and model ID are
unknown; TRANSCRIBE_MODEL stays blank.

## Not implemented
- Continuation round-trip (function_call_output): parsed but not yet verified
  against the real API; scheduled for Milestone 4.
- Voice transcription; agent-selected tool loop and resume.
- Live graph editing, evidence tools, ngspice integration and interactive simulation plots.
- Independent verifier and retry policy; ground-truth scorer and suite runner.
- Production schematic/BOM/simulation exports; deployment/authentication/multi-user isolation.

The preserved legacy scripts are optional references, NOT wired into this starter's live backend.
Do not publish demo values as evaluation scores or verified results.

## Progress log
2026-10-31: scaffold created. Append milestone, files, tests, limitations, and next task here.

2026-10-31: milestone 3, step 1 (model adapter) implemented, no live call made.
Files: agent_kit/client.py (respond/image_part, retries, safe records),
agent_kit/settings.py (key/base URL/timeouts/retry helpers, ConfigError),
agent_kit/errors.py (ConfigError, ModelServiceError, ModelResponseError),
.env.example (API_CONNECT_TIMEOUT, API_READ_TIMEOUT, retry semantics),
scripts/preflight.py (offline per-setting report),
scripts/live_probe.py (opt-in --confirm single-call probe, CI/test-guarded),
tests/test_client.py + tests/fixtures/tool_call_response.json.
Tests: 32 offline tests passed (9 pre-existing scaffold + 23 new adapter),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0; preflight
ran offline (key shown only as configured; TRANSCRIBE_MODEL blank as intended);
probe refusal guards verified without --confirm and under CI=1.
Limitations: UNCONFIRMED shapes above await the probe; transcribe() still
raises FeatureNotImplemented; tests/fixtures/live_tool_call_response.json not
yet captured; empty-output responses raise, but output items with no text
return empty text (fail-closed on missing field only).
Next: owner runs `.\.venv\Scripts\python.exe scripts/live_probe.py --confirm`
once, then milestone 3 continues with tool schemas.

2026-10-31: live probe succeeded (one call to muse-spark-1.3, effort low).
Sanitized response saved to tests/fixtures/live_tool_call_response.json; new
offline test parses it (get_answer tool call, usage tokens).
Limitations: function_call_output continuation still UNCONFIRMED (Milestone 4).
Next: milestone 3 continues with tool schemas.
