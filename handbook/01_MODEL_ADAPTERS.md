# Milestone 1 — model adapters
Implement agent_kit/client.py from your current playground exports. Confirm text/image/tool-call
and transcription API contracts before coding; do not guess the audio model ID or endpoint.
All roles use settings.model(role). Keep API keys server-side. Add explicit timeouts, bounded
502/503/504 retries and retryable 429 handling with server guidance. Do not blindly retry
non-idempotent side effects. Record request ID/status/usage, never Authorization headers or keys.
Capture sanitized fixtures for request/response parsing. Add small opt-in live smoke commands.
Acceptance: Spark image read and Wonder read work with distinct roles; missing config gives clear
errors; overload pauses and preserves case; editable transcript never auto-starts investigation.
