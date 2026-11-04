# Implementation contracts
## Runtime layout (ignored by Git)
runtime/runs/<uuid>/case.json, original.png, events.jsonl, evidence/E<n>.json,
evidence/crops/<sha256>.png, graphs/vN.json,
simulations/<sim_id>/netlist.cir + ngspice.log + output.raw + samples.json + result.json,
reports/rN.json, verification/vN.json, exports/ plus agent-run state:
conversation.json (model input items), calls/<call_id>.json (tool outputs),
reports/r<N>.json (immutable draft reports).
All paths are server-owned and resolved under this case via ToolContext.resolve;
escapes are rejected, so tools can never reach ground_truth/ or evaluation/.

## UI API
GET /api/cases; POST /api/cases (multipart image, task); GET /api/cases/<id>; DELETE /api/cases/<id> (X-Draw2Verify header required; 409 while a job is active or status is running; removes only that case folder under runtime/runs/; 204).
POST /api/cases/<id>/task {task}; POST /api/cases/<id>/investigate;
POST /api/cases/<id>/verify; POST /api/cases/<id>/continue;
POST /api/cases/<id>/answer {question_id, answer} (stores the answer, then
resumes); GET /api/cases/<id>/graph (current graph JSON, 404 if none).
GET /api/cases/<id>/graphs/<version> (that graph version JSON, 404 if
missing). GET /api/cases/<id>/simulations/<sim_id> (16 hex chars, else
400; 404 if missing) returns {sim_id, graph_version, analysis, status,
measurements, independent_check, assumptions, scale {name, unit,
values}, vectors {probe: {unit, values} or, for AC, {unit, magnitude,
phase in degrees}}}; every vector is downsampled to at most 2000
points with shared first/last + per-bucket min/max indices, and no
file paths are returned.
POST /api/cases/<id>/select {selected} (live: "original" or an alternative
id from the latest report, requires a report; demo keeps original|proposal).
Live selection stores selected {kind, alternative_id, graph_version} and
never changes statuses, goals or files.
POST /api/transcribe (multipart audio: WAV RIFF/WAVE PCM 16-bit mono, max 10 MB and 120 s) returns {"text", "transcription_id"}; 400 bad audio, 502 service problem or unconfigured; the audio is never stored. Every completed transcription writes runtime/transcriptions/<uuid>.json {id, model, mode, audio_seconds, duration_s, usage or null, created_at}; POST /api/cases moves listed transcription_ids into the new case (voice calls first, 24 h expiry, attach once); stale records are pruned at app start. GET /api/evaluation returns {scores (always None until the scorer lands), note "Not scored yet", active run id or None, runs (each with per-case rows)}; POST /api/evaluation/run {split, case_ids?, max_tokens?, max_cases?} starts one evaluation in the background worker (202; 409 while an evaluation or any analysis job runs; 400 for bad options or a dirty heldout tree). Thumbnails reuse GET /api/cases/<live_id>/image. Runs carry a scores flag once scored. POST /api/evaluation/runs/<run_id>/score runs the scorer as a separate process (sys.executable -m evaluation.scorer; only when no analysis/evaluation job is active, else 409; 400 for unfinished/unknown runs, 502 when the scorer fails) and GET /api/evaluation/runs/<run_id>/scores serves scores.json (404 before scoring, so held-out reference content never shows early).
Post-run scorer (milestone 8 step 4): evaluation/scorer.py scores finished runs only (run.json must carry finished_at) against ground_truth/<split>/<case_id>.json, after checking each reference's image sha256 against the manifest hash the run verified; mismatches exclude that case. Six dimensions per case (pass/fail/na/needs-review with reasons): components (id-independent pairing by type, with led and diode as one class; SI value within 2%, connections; LED/diode/source terminal order matters, R/C order does not; null means genuinely unreadable on both sides), connectivity (net equivalence under node renaming with ground/supply/labelled-terminal anchors pinned; same search cap as the verifier), numerical (cited completed sims of the final report's original only: dc/ac/transient blocks, conditional LED example numbers only when the report declares that model (a report-declared illustrative model is instead checked for consistency between its measured numbers and its cited sims; a requested dimension — from reference measurements, numeric expected findings, or task estimate/calculate/find/determine verbs with a quantity word — with no reported number fails "requested quantity not given"), variant dc/conditional_dc numbers against matching alternative sims — conditional variant blocks fall back to the same declared-model consistency check; only reference_results blocks for the requested analyses are scored (analysis_kind, else task inference) and other blocks are not applicable; every window from the reference's own scoring_tolerances; phase skipped at transmission zeros), behaviour (expected findings by numbers-with-units plus reference keywords, required clarifications satisfied by a focused asked question sharing keywords, by explicitly conditional alternatives, or — when the item says conditional answers are allowed — by an explicitly declared illustrative basis with no failed forbidden claim, forbidden claims fail only on affirmative patterns (is/are/was/were safe except "safe to assume", validated, verified/rating wording, rated for, proves the image, confirms the drawing) sharing item keywords with no negation word in the sentence; keyword co-occurrence alone is needs-review, variant proposals matched by component value or component removal, LEDs simulated with non-LED device models fail), verification (wrongly accepted = verified but materially wrong: wrong graph, wrong requested number, forbidden claim, a required clarification that is neither asked nor covered by an allowed conditional answer, or an LED modelled with a non-LED device model), recovery (initial vs final graph correctness across correction rounds; n/a without rounds). Special cases are data-driven from reference fields (partial graph_status, null endpoints/values, conditional models, asking allowed via required_clarifications or acceptable_alternatives); no hard-coded answers. Anything not deterministically judgeable is needs-review, never a guess; no model calls. Output evaluation/results/<run_id>/scores.json + scores.md: per-dimension n/N overall and per category (numerical, clarification, connectivity, model_dependent from analysis_kind), both "wrongly accepted / all accepted" and "wrongly accepted / all scored cases" labelled, operational failures / not-run / integrity refusals counted separately and never as passes, frozen flag plus git commit, prompt hashes and run-level notes included (runs scored from alternative-only runner-v1 graph copies carry that note); a run with no scorable cases gets scored:false and no ratios.
Evaluation runner (milestone 8 step 3, no scoring): evaluation/runner.py reads only seeds/manifest.json plus seed images/tasks; it never imports the scorer and never reads the reference answers (a test scans the runner closure and a fresh import for both). Each seed image is sha256-checked against the manifest, then normalized exactly like the upload route (shared agent_kit/images.py) into a live case carrying case["evaluation"] = {run_id, case_id, split}. One case at a time, synchronously: run_agent, then verify_case on draft_ready; verification_failed/inconclusive runs verification_feedback + resume_run up to MAX_CORRECTION_RESUBMISSIONS (same functions the UI uses). needs_input stops the case as clarification_requested with the question; paused/execution_failed/API errors are operational_failure, never passes. Records land in evaluation/results/<run_id>/cases/<id>.json (live id, final status, initial/final report + verification, questions, versions, sims, rounds, usage, duration, errors, report_graphs naming the original/alternative versions per report plus copied versions, original_graph_version / alternative_graph_versions from the final report for the scorer, which falls back to the report when absent) with every graph version cited by the initial/final reports (original + alternatives) plus the latest, and the reports and verification records, copied to cases/<id>_files/. run.json holds split, case list, started/finished, git commit, tree-clean flag, frozen flag, sha256 of agent + verifier instructions, the device-model allowlist and the blind-reader/claims-judge constants, model ids, limits, token limit and tokens used; never secrets. Heldout refuses a dirty (or unknown) tree unless --allow-dirty, which marks frozen false. The token limit stops before the next case ("not run (token limit reached)"); --resume skips finished records. CLI: python -m evaluation.runner --split dev|heldout [--cases ...] [--max-cases N] [--max-tokens N] [--resume RUN_ID] [--allow-dirty]; progress events read "case N of M: <id> <phase>".
Live investigate/continue/answer start a background job and return 202 at
once (never run the loop inside a request); a second job for a running case
returns 409. Live verify (draft_ready only, else 400) starts a background
verification job and returns 202. Demo actions stay
synchronous with 200. GET /api/cases/<id> returns the case plus
verification_history (one row per saved verification, oldest first: id, report_id, overall, created_at) and
report_summary (id, label, summary, analysis_status, original,
alternatives, findings, assumptions, unresolved) when a report exists; usage_by_model/model_calls are completed read-only from turns and saved verification records (rebuilt verification rows carry note "from saved verification records"; any gap versus usage_total appears as "Other / not itemized"; every call carries result ok/failed; rebuilt calls are inserted after their report's submit turn, renumbered in merged order);
responses never contain conversation.json
content, base64 image data, or filesystem paths (report.path is stripped).
One worker thread per app process (ui/jobs.py, injectable executor for
tests); job exceptions are logged without secrets and a case left "running"
by a failed job becomes execution_failed. At app start, live cases stuck in
"running" become paused/interrupted and resume from there. Demo cases are
never touched by the worker or recovery.
Never route an uploaded live case through demo functions.
Transcribe: POST {META_API_BASE_URL}/asr/transcribe (CONFIRMED request: multipart "request" JSON {model, audioEncoding WAV, mode PUSH_TO_TALK} + "audio" WAV as recording.wav; model TRANSCRIBE_MODEL=muse-voice-transcribe-1.0); upload reply CONFIRMED live 2026-11-01 (top-level transcript; fixture tests/fixtures/live_transcribe_response.json; empty text never succeeds).
Realtime voice (CONFIRMED dashboard contract, live-tested by the owner on 2026-11-01): wss://<host>/v1/asr/realtime?sessionId=stream-<uuid4>, host derived from META_API_BASE_URL (https -> wss). First frame is JSON text {"authorization": {"accessToken": "Bearer <key>"}, "audioEncoding": "PCM_24KHZ", "model", "mode": "PUSH_TO_TALK"}; first reply must contain sessionId. Then binary 16-bit LE mono PCM 24 kHz frames (~80 ms, 3840 bytes). Server text events {"type": "transcript", "transcript", "final"} and {"type": "error", "message"}; server binary ignored. Finish with text {"type": "endStream"}, read until close 1000. Relayed by the server (key never reaches the browser) at WebSocket /api/transcribe/stream: loopback host + http loopback Origin required (no X-Draw2Verify on sockets); browser sends binary PCM + final {"type": "stop"}; server sends {"type": "partial"/"final", "text"}, {"type": "error", "message"}, {"type": "done", "transcription_id"}; limits 120 s audio, 16 KB frames, one upstream session per socket, upstream always closed on disconnect. Upload stays as fallback.
Exports (milestone 8 step 2): GET /api/cases/<id>/export/<name> with name schematic.pdf | parts.csv | simulation.zip | all.zip; case-scoped, Content-Disposition attachment draw2verify_<stem>_<design>_v<N>_<kind>.<ext> (safe chars only); 400 when no report exists, 404 for unknown names. The bundle uses case["selected"] (original or a latest-report alternative): that exact immutable graph version plus its cited completed non-stale sims. Every file states the selected design, graph version + sha256, report id, verification overall (or "not verified"), the design's goal status, assumptions, date, and "Prototype aid only: not a PCB layout and not a hardware test." Failed/unverified designs keep their real status; no invented ratings or part numbers. Schematic PDF (reportlab, A4 landscape) mirrors the browser layout rule. Parts CSV suggests nearest E24 (R) / E12 (C) values marked confirm; ratings only from the version's op sim. Simulation ZIP holds README (ngspice -b), per-sim netlist/result/samples/log, graph/report/verification JSON, and a sha256 manifest; only our generated model cards.

## Stored data
Case: id, mode, task, image_name (uploaded file basename, max 120 chars, may be absent on older cases), status, revision, selected {kind (original|
alternative), alternative_id, graph_version}, versions (int list),
current_version, stale_versions, checklist, pending_question
{id, question, options, checklist_ids, created_at}, question_counter, findings,
events, verification {id, report_id, overall, graph_version, stale,
created_at, goal_summary, checks [{check_id, status, issues, notes}]},
correction_count (limit MAX_CORRECTION_RESUBMISSIONS=3, then status
needs_human_review), report {id, path, graph_version, analysis_status,
stale},
last_answer {question_id, evidence_id, answer, created_at} (consumed on
resume), turns [{turn, tool, call_id, ok, usage, request_id, input_items, trimmed}],
budget {segment, limit, used}, pause_reason, activity ({phase
"investigating", turn, model} during loop turns, {phase "verifying", step
("deterministic checks"|"blind image reading"|"claims review"), model}
during verification, else null), created_at, updated_at. usage_total sums
loop turns plus verification model calls (input/output/total/cached-input
tokens,
duration_s; turns counts both). usage_by_model maps model id to {calls, input_tokens, output_tokens, total_tokens, cached_input_tokens, duration_s} and model_calls lists {n, model, purpose, usage, cached_input_tokens, duration_s, request_id, created_at} (agent purpose = tool name or "no tool call"; verification purposes "blind image reading"/"claims review"; reader purpose "inspect_image reading", skipped on cache reuse); both update everywhere usage_total does. Cached counts come from usage.input_tokens_details.cached_tokens (0 when the reply omits it; unknown-None only for voice rows without any usage). Transcription calls are not tied to a case and stay out of these books; the latest sanitized transcription reply is saved to runtime/last_transcribe_response.json (no key/audio). Requests re-send the full conversation by default (AGENT_TRIM_CONTEXT
defaults to false since step 5: keeps the conversation prefix stable
so the API's input caching works). With trimming
opted in, only tool outputs older than AGENT_KEEP_FULL_TURNS turns
(default 6) are replaced by a short summary plus their
evidence/sim/graph/question ids (the latest submit_report,
request_clarification and set_checklist outputs always stay full);
conversation.json on disk stays complete;
AGENT_USE_PREVIOUS_RESPONSE stays false (CONFIRMED server-side state
with no input-token saving, never enabled).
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
I(<voltage source id>), defaulting to all nodes plus all source currents; op/dc/tran
runs additionally report I(<id>) for every two-terminal device (resistors from node
voltages, diode/led/capacitor/inductor from ngspice device vectors, direction
nodes[0] to nodes[1]); at
most 200000 points per run. Netlists are deterministic, values are plain
base-SI floats (never SPICE suffixes), ground maps to 0, ids are sanitized to
[A-Za-z0-9_] with collisions rejected, and the .control block (save list, analysis, ascii
raw write, quit) is generated only in code. Diode/led models must come from
the simulation/models.py allowlist (1N4148, LED_RED_GENERIC,
LED_GREEN_GENERIC, LED_BLUE_GENERIC, LED_WHITE_GENERIC — generic
stand-ins, not datasheets) or the run is refused.
result.json holds sim_id (sha256 of graph bytes + canonical analysis +
ngspice version), graph_version/sha, analysis, status
(completed/failed/timeout/not_configured), compact measurements (op values,
dc/tran min/max/final, ac magnitudes plus first -3 dB crossing, never full
arrays), independent_check (MNA cross-check or not_applicable/skipped with
reason), assumptions, artifact names, and a short log excerpt on failure.
simulations/<sim_id>/result.json with status completed is reused without
rerunning (returned with reused: true). The independent physics solver reads
the graph only, never ngspice output; it also solves resistor and inductor branch
currents so reported I(R)/I(L) values are cross-checked; diode/led circuits and unsettled
transients report not_applicable. Diode/led with null model and unconnected
non-ground nodes are simulation blockers. The ngspice path comes only from
settings.ngspice_path() and is never logged.
Tool registry: definitions() lists the 8 implemented tools only, in
client.build_function_tools shape. dispatch validates arguments against
agent_kit/tools/schemas.py; failures raise model-facing ToolError(code,
message). The update_graph and run_simulation descriptions, and the agent
instructions, carry the device-model allowlist generated from simulation/models.py
(use LED_* models for LED symbols, diode models for plain diodes, and state the
choice as an assumption). Unknown tools raise ValueError; unimplemented tools raise
FeatureNotImplemented. Every dispatch appends to events.jsonl (tool, call_id,
argument/result summaries, timestamp, ok); past lines are never rewritten.
test_alternative(base_version, changes [{component_id, value?, unit?,
model?}], description, analysis): edits existing components only (unknown
component or no-op rejected; base must exist and not be stale), saves via
the shared update_graph path with created_by "alternative" and parent =
base (never marks anything stale), simulates both versions with the same
analysis (cached runs reused), and returns {alternative_version,
base_sim_id, alternative_sim_id, comparison per probe {base, alternative,
unit}, blockers, assumptions}; blocked graphs return sim_ids null with
blockers instead of raising.
Report v2 (no single outcome, no per-finding version): summary,
analysis_status (complete|unsupported), original {graph_version, goal_status
(met|not_met|not_applicable|undetermined), sim_ids}, alternatives [{id (A1..),
graph_version, description, goal_status, sim_ids}], findings [{id, claim,
kind, evidence_ids, sim_ids, checklist_ids}], assumptions, unresolved.
Original version exists and is not stale; alternatives are created_by
"alternative" versions whose parent chain reaches the original; every sim is
completed, not stale, and of a reported version (block sims match their
block); met/not_met needs a sim or a calculated finding with evidence; no
open checklist items; every item cited or excused; measured needs a sim.
Stored reports/rN.json adds id, label, evidence_sha256 and created_at.
Simulation result requires graph version,
analysis/settings/model hashes, units, actual artifact references, assumptions and completion status.
Verification: immutable verification/vN.json {id, report_id,
previous_verification_id, changes {report_fields, added/removed versions,
sims, evidence vs the previously verified report}, snapshot
(report/graph/sim/evidence sha256), snapshot_changed, checks, model_calls
[{check_id, model, usage, request_id, duration_s, reused}], overall
(passed|failed|inconclusive), goal_summary (copied original/alternatives
goal states, separate from overall), created_at}; case status becomes
verified | verification_failed | verification_inconclusive. Continue from
verification_failed/inconclusive resumes with feedback built only from the
latest verification record (check/issue ids, locations, messages,
requested actions), bumps correction_count, and requires a new report;
past reports/verifications stay immutable. Issues identical
(check_id/location/message) to the previous verification are marked
"REPEATED from previous round" in feedback and carry repeated: true in the
case summary. Verify is also accepted from needs_human_review when the
latest report is unchanged since the last verification (no correction
round, no count change; same-report re-verification links
previous_verification_id with an empty changes diff). A new agent/user
graph version marks the old report and verification stale. Required checks
structure, simulation, checklist, image, claims return {check_id, status
(pass|fail|inconclusive|not_run), issues [{issue_id, check_id, severity
(error|warning), location, message, evidence, requested_action}]}; overall
passed needs every check pass, any fail means failed, else inconclusive
(including a changed re-taken snapshot or a check exception, which never
pass). Model-based checks use role verifier and cache nothing but the
blind reading: verification/blind_reading.json {image_sha256, model,
instructions_sha256, reading, usage, request_id, duration_s}, reused only
on a full key match. The blind call receives only original.png plus fixed
neutral instructions (never task/report/graphs/evidence); the reading is
compared with the original graph ignoring only undrawn parts (origin
assumed, and user_supplied voltage/current sources), with node renaming
(ground fixed), SI values within 2% and diode/led polarity; a null reading
value on a component citing user_answer evidence becomes a note
("<id> value supplied by the user; unreadable in the image"), other
differences fail, an over-cap search is inconclusive.
The claims judge receives task, report, cited evidence/sim summaries,
cited graphs and the image, and replies {findings [{finding_id, verdict
supported|unsupported|uncertain, reason}], goal_status {original,
alternatives [{id, assessment}]}, task_coverage {addressed, missing},
overclaims}; unsupported/disagree/unaddressed/overclaim fail, uncertain is
inconclusive, else pass. The judge instructions require numeric answers with units
for estimate/calculate/find tasks (vague wording leaves task_coverage unaddressed)
and flag dimensional errors as unsupported. Checklist passes its deterministic part and notes
that coverage is judged by claims. Verification never edits agent artifacts, never
reads the agent transcript or per-call records, and never imports the agent
loop or scoring references; absent checks fail closed.
Goal status and verification status are separate. Simulation can precede independent verification.

## UI integration
Render uploaded data as text, not innerHTML (also in pcm-worklet.js, which has no DOM). Working labels: Muse Spark analyzing, Muse Wonder verifying, Muse Voice listening/transcribing, with a neutral CSS pulse dot (off under prefers-reduced-motion). Keep demo watermark and provenance. Disable final
exports until package service exists. UI snapshot is a developer preview, not a construction file.
