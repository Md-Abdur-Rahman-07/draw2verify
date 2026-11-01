# Milestone 2 — the workshop-style loop
Implement agent/loop.py and tool definitions. Per turn: load context → model selects one allowed
call → validate arguments → execute → append tool result with original call ID → save progress.
Keep stable call IDs and idempotency records so resume does not rerun completed side effects.
The loop reads agent/system_instruction.md; each case has its own objective/task.
30 initial turns, 15 per explicit continuation (configurable). Count malformed/no-tool responses
against the turn limit. A turn limit pauses, never fabricates a report. Save on API failure.
Statuses: new, needs_input, running, draft_ready, verification_failed, verified, paused,
unsupported, execution_failed. UI demo statuses never imply live completion.
Continue uses saved feedback, conversation and graph version, not a new extraction from scratch.
Use a background worker and polling for live work; never hold a Flask request for 30 turns.
Acceptance: fake-model sequence chooses different tools, pauses for input, saves/reloads and
resumes; completed call IDs never replay; limit and API errors preserve valid partial work.
