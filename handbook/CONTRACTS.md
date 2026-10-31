# Implementation contracts
## Runtime layout (ignored by Git)
runtime/runs/<uuid>/case.json, original.png, events.jsonl, evidence/E<n>.json,
evidence/crops/<sha256>.png, graphs/vN.json,
simulations/<sim_id>/netlist.cir + ngspice.log + output.raw + samples.json + result.json,
reports/vN.json, verification/vN.json, exports/ plus agent-run state:
conversation.json (model input items), calls/<call_id>.json (tool outputs),
reports/r<N>.json (immutable draft reports).
All paths are server-owned and resolved under this case via ToolContext.resolve;
escapes are rejected, so tools can never reach ground_truth/ or evaluation/.

## UI API
GET /api/cases; POST /api/cases (multipart image, task); GET /api/cases/<id>.
POST /api/cases/<id>/task {task}; POST /api/cases/<id>/investigate;
POST /api/cases/<id>/verify; POST /api/cases/<id>/continue;
POST /api/cases/<id>/answer {question_id, answer} (stores the answer, then
resumes); GET /api/cases/<id>/graph (current graph JSON, 404 if none).
POST /api/cases/<id>/select {selected: original|proposal}.
POST /api/transcribe (audio); GET /api/evaluation; POST /api/evaluation/run.
Live investigate/continue/answer start a background job and return 202 at
once (never run the loop inside a request); a second job for a running case
returns 409. Live verify returns 501 until Milestone 5. Demo actions stay
synchronous with 200. GET /api/cases/<id> returns the case plus
report_summary (id, label, summary, outcome, findings, assumptions,
unresolved) when a report exists; responses never contain conversation.json
content, base64 image data, or filesystem paths (report.path is stripped).
One worker thread per app process (ui/jobs.py, injectable executor for
tests); job exceptions are logged without secrets and a case left "running"
by a failed job becomes execution_failed. At app start, live cases stuck in
"running" become paused/interrupted and resume from there. Demo cases are
never touched by the worker or recovery.
Never route an uploaded live case through demo functions.

## Stored data
Case: id, mode, task, status, revision, selected, versions (int list),
current_version, stale_versions, checklist, pending_question
{id, question, options, checklist_ids, created_at}, question_counter, findings,
events, verification, correction_count, report {id, path, graph_version},
last_answer {question_id, evidence_id, answer, created_at} (consumed on
resume), turns [{turn, tool, call_id, ok, usage, request_id}],
budget {segment, limit, used}, pause_reason, created_at, updated_at.
Loop statuses: running while a run executes; draft_ready after an accepted
submit_report; needs_input while a clarification question is pending; paused
with pause_reason api_error/turn_budget/no_tool_call/interrupted
(resumable); execution_failed on unexpected errors (not resumable).
function_call_output items carry "output" as a JSON STRING (confirmed by
the live continuation probe); calls/<call_id>.json keeps the dict.
A draft report is labelled "draft: not independently verified" and never sets
a verified status. One tool executes per turn; extra calls in a reply are
answered "not executed: one tool per turn". A saved calls/<call_id>.json is
never executed twice.
Old cases without the new fields are read defensively (.get defaults).
Evidence E<n>.json: id, kind (image_reading|user_answer|calculation_note),
source_image ("original"), region ([x0,y0,x1,y1] 0..1 or null), observation,
confidence (high|medium|low), uncertainty, created_at. Files are immutable and
never overwritten; SHA-256 covers the exact bytes written. image_reading
records from inspect_image also carry question, crop_sha256, crop_size
([w, h] after scaling), reader_model, and request_id.
inspect_image crops original.png only (region null = whole image; regions need
x0<x1, y0<y1 and at least 2% of width and height); crops are upscaled so the
longer side reaches 768 px and capped at 2048 px, saved as PNG under
evidence/crops/<sha256-of-png>.png without overwriting. Repeating the same
crop hash and question text reuses the stored reading (reused: true, no API
call). Missing/unreadable image raises ToolError no_image; an unparsable
reader reply raises ToolError reader_malformed with no evidence recorded;
ModelServiceError/ModelResponseError propagate untouched.
Checklist item: id (stable, e.g. C1), question, status
(open|supported|unresolved|needs_user), evidence_ids, note. "supported"
requires at least one evidence_id.
Graph schema v2 in schemas/graph.schema.json: version (server-assigned,
model-sent values ignored), parent_version, created_by (agent|user|alternative),
note, nodes [{id, labels}], ground_node (id or null), components [{id, type,
value (number|null), unit, nodes [2 terminals, null = unresolved], evidence_ids,
origin (drawn|assumed|user_supplied), model, notes}], assumptions
[{id, text, component_ids}], uncertainties
[{id, text, blocks_simulation, evidence_ids}]. Types: resistor, capacitor,
inductor, diode, led, voltage_source, current_source. Polarity: diode/led
nodes[0]=anode, nodes[1]=cathode; sources nodes[0]=positive. Diode/led take no
scalar value (null value, empty unit). Units: ohm/Ω, F, H, V, A with SI
prefixes, normalized to base-unit numerics in code. Assumed components must be
covered by an assumption. Examples are not evaluation answer keys.
New graph versions mark older-version simulation/verification records stale
(stale flag on entries carrying graph_version, plus stale_versions list);
files are never deleted. Exception: a version with created_by "alternative"
lives beside the original and marks nothing stale (later agent/user versions
still stale everything older).
Simulation: analysis is one of op, dc (source/start/stop/step),
tran (step/stop, stimulus dc/step/pulse/sine per source), ac
(source/start_hz/stop_hz/points_per_decade); optional probes are node ids and
I(<voltage source id>), defaulting to all nodes plus all source currents; at
most 200000 points per run. Netlists are deterministic, values are plain
base-SI floats (never SPICE suffixes), ground maps to 0, ids are sanitized to
[A-Za-z0-9_] with collisions rejected, and the .control block (analysis, ascii
raw write, quit) is generated only in code. Diode/led models must come from
the simulation/models.py allowlist (1N4148, LED_RED_GENERIC,
LED_GREEN_GENERIC — generic stand-ins, not datasheets) or the run is refused.
result.json holds sim_id (sha256 of graph bytes + canonical analysis +
ngspice version), graph_version/sha, analysis, status
(completed/failed/timeout/not_configured), compact measurements (op values,
dc/tran min/max/final, ac magnitudes plus first -3 dB crossing, never full
arrays), independent_check (MNA cross-check or not_applicable/skipped with
reason), assumptions, artifact names, and a short log excerpt on failure.
simulations/<sim_id>/result.json with status completed is reused without
rerunning (returned with reused: true). The independent physics solver reads
the graph only, never ngspice output; diode/led circuits and unsettled
transients report not_applicable. Diode/led with null model and unconnected
non-ground nodes are simulation blockers. The ngspice path comes only from
settings.ngspice_path() and is never logged.
Tool registry: definitions() lists the 7 implemented tools only, in
client.build_function_tools shape. dispatch validates arguments against
agent_kit/tools/schemas.py; failures raise model-facing ToolError(code,
message). Unknown tools raise ValueError; unimplemented tools raise
FeatureNotImplemented. Every dispatch appends to events.jsonl (tool, call_id,
argument/result summaries, timestamp, ok); past lines are never rewritten.
Report findings require evidence IDs and graph version; simulation result requires graph version,
analysis/settings/model hashes, units, actual artifact references, assumptions and completion status.
Verification: status + per-check outcomes + issues + graph/report versions; absent checks fail closed.
Goal status and verification status are separate. Simulation can precede independent verification.

## UI integration
Render uploaded data as text, not innerHTML. Keep demo watermark and provenance. Disable final
exports until package service exists. UI snapshot is a developer preview, not a construction file.
