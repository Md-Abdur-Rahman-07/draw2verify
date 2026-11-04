# Implementation status

## Authoritative plan (8 milestones)
The table below is the authoritative plan. The handbook chapter files 01–06
are detailed implementation guides for their topics, not the schedule.

| # | Milestone | State |
|---|-----------|-------|
| 1 | Repository and handbook | foundation prepared |
| 2 | Seed dataset | prepared and locally validated (10 dev / 20 heldout) |
| 3 | Model adapters and tools | done (2026-10-31) |
| 4 | Agentic investigation loop | done (2026-10-31) |
| 5 | Independent verification | done (2026-10-31) |
| 6 | Feedback and tested alternatives | done (2026-10-31) |
| 7 | Complete user experience | done (2026-11-01) |
| 8 | Evaluation and submission | done (2026-11-02) |

## Working now
- Meta model API adapter: text/image requests, bounded retries, safe records.
- Four case tools (record_evidence, update_graph, set_checklist,
  request_clarification) with exact argument schemas, case-scoped context,
  append-only event log, graph schema v2, and clarification answers.
- inspect_image tool: bounded Pillow crops of original.png, reader-model
  readings stored as image_reading evidence, repeat cache (no second API call).
- run_simulation tool: deterministic netlists, ngspice runs (op/dc/tran/ac),
  independent MNA physics check, compact summaries, content-addressed reuse.
- Agentic loop (run_agent/resume_run): one tool per turn, persisted
  conversation, idempotent calls/, turn records, turn-limit pauses; submit_report
  tool saving draft-only reports.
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
CONFIRMED by a live continuation probe on 2026-10-31 with muse-spark-1.3
(sanitized response in tests/fixtures/live_continuation_response.json): sending
the turn-1 user message + output_items (including reasoning items) + a
function_call_output whose "output" is a JSON STRING, with the same tools and
parallel_tool_calls false, returns a normal text reply.
Still UNCONFIRMED: response status/incomplete_details handling beyond the
"completed" value seen so far. Transcription endpoint and model ID are
unknown; TRANSCRIBE_MODEL is now muse-voice-transcribe-1.0 and the
transcription request is CONFIRMED (POST {base}/asr/transcribe), but the
upload reply shape is CONFIRMED (live test 2026-11-01; fixture
tests/fixtures/live_transcribe_response.json). Realtime voice contract
CONFIRMED from the dashboard example; live-tested by the owner on 2026-11-01.
previous_response_id contract CONFIRMED (no input-token saving observed):
live probe 2026-11-01: previous_response_id WORKS functionally but saved
almost no input tokens (turn 2: 642 vs 648 with full history), so it stays
disabled (AGENT_USE_PREVIOUS_RESPONSE=false); context trimming stays
available but off by default.

## Not implemented
- Remaining tool test_alternative (Milestone 6) and interactive
  simulation plots.
- Independent verifier and retry policy; ground-truth scorer and suite runner.
- Production schematic/BOM/simulation exports; deployment/authentication/multi-user isolation.

The preserved legacy scripts are optional references, NOT wired into this starter's live backend.
Do not publish demo values as evaluation scores or verified results.

## Milestone 7 UI requirements (from the owner)
* Neutral theme only: black, white, greys; light and dark variants; no
  "AI" accent colours.
* Simpler layout for a first-time user: one clear path upload -> investigate
  -> verify -> choose -> download; technical details collapsed.
* Live status line above the action buttons while work runs: which Meta model
  is working (e.g. "Muse Spark investigating", "Muse Wonder verifying"),
  turn number, tokens used this turn.
* When the case is finished: total time and total tokens.
* Better image input (drag-and-drop with preview).
* Mic icon inside the task text box: record voice, transcribe with Muse
  Transcribe, show editable text, never auto-start. Needs the transcription
  model ID and API format. [done in step 3: request CONFIRMED, reply
  upload reply CONFIRMED live 2026-11-01; realtime streaming added in
  step 4, live test pending]
* One action from upload to investigation (no separate "Create
  investigation" then "Investigate"); a first-time user should need one
  click.
* Original and proposal shown side by side (graph, schematic, key results).
* Saved investigations list: hide or clearly separate demo cases; show date
  and status.
* Show token and time totals (data in case["usage_total"]).
* Show verification notes.
* Show correction history (each round: report id, verification result,
  issues, REPEATED markers).
* More requirements to come from the owner.
* Improvements branch (added 2026-11-01, done in the final step): saved investigations
  in a left sidebar; delete unwanted cases; make each case's status
  obvious in the list.

## Milestone 7, step 1 status (2026-11-01, IN PROGRESS)
Done (owner requirements ticked): neutral black/white/grey theme with
light + dark variants and Light/Dark/System toggle; one clear path
upload -> investigate -> verify -> choose -> download with technical
details collapsed; live status line above the action buttons (model,
turn, tokens); total time and total tokens when finished; drag-and-drop
image input with preview; one click from upload to investigation
(POST /api/cases accepts start=1); saved list with date and status and
demo cases behind a toggle; token/time totals from usage_total;
verification notes; correction round line with REPEATED markers.
Kept: clarification question + answer box, Continue with feedback,
verification checks with notes/issues, design selection, all honesty
labels (draft vs verified, goal status separate).
Pending after step 1: step 2 (schematic drawing, simulation plots,
side-by-side original/proposal view); step 3 (voice input: mic icon,
transcription model ID and API format still unknown).

## Milestone 7, step 2 status (2026-11-01, IN PROGRESS)
Done (owner requirements ticked): schematic drawn automatically from
each graph version (all 7 symbols, polarity, engineering values, node
labels, assumed/user tags, exact caption, unplaceable parts listed);
real simulation plots from samples (AC magnitude-dB on log frequency
with phase toggle and -3 dB marker, DC sweep, transient with sensible
time units, operating-point table, probe toggles, legend); original vs
proposal side by side in "Compare designs" (schematics, goal status,
key measurements from cited sims, "changed" marks, difference list,
solid-vs-dashed overlay when both sides share a completed analysis).
New read-only routes GET /api/cases/<id>/graphs/<version> and
GET /api/cases/<id>/simulations/<sim_id> (downsampled to 2000 points,
AC as magnitude/phase, no file paths). Old "Plots come in Milestone 7"
placeholder removed; one stale test assertion updated accordingly.
Pending: step 3 (voice input: mic icon, transcription model ID and API
format still unknown).

## Milestone 7, step 3 status (2026-11-01, done except noted items)
Done: voice input with Muse Transcribe (mic button in the task box,
browser recording to WAV PCM 16-bit mono 24 kHz, POST /api/transcribe,
text inserted for review, never auto-start); transcription request
CONFIRMED, reply UNCONFIRMED. Simulation plot moved to the main view.
Saved list shows the uploaded file name. Primary action renamed to
"Analyze circuit". Usage books extended (usage_by_model, model_calls):
Model calls table in section 1, per-model totals card, live status line
with tokens and seconds.
Pending: improvements branch (left sidebar, delete cases, obvious list
status); owner confirmation of the transcription reply shape against
runtime/last_transcribe_response.json.

## Milestone 7, step 4 status (2026-11-01, done except live test)
Done: upload reply shape CONFIRMED (owner's live reply saved as
tests/fixtures/live_transcribe_response.json, parsed by
parse_transcript). Real-time voice via Muse Voice streaming
(contract CONFIRMED from the dashboard example): server relay at
WebSocket /api/transcribe/stream (flask-sock; loopback host + Origin
check; key never reaches the browser; 120 s / 16 KB limits; upstream
always closed), browser capture with an AudioWorklet posting 3840-byte
PCM chunks, live partial line + finals into the task box, automatic
fallback to record-then-upload, consistent Muse Spark/Wonder/Voice
working labels with a neutral pulse dot. Upload endpoint kept.
Follow-up (same day): streamed words appear INSIDE the task box in
muted grey via a mirror overlay while recording (box read-only, caret
hidden); on stop the words commit to normal colour with focus at the
end; the separate partial line is removed; errors keep finals. No
server changes.
Live-tested by the owner on 2026-11-01 (grey live text inside the task
box). Unit tests use stub sockets (the sandbox forbids listen()).

## Known token-use issue (to address before Milestone 8)
Each agent turn re-sends the whole conversation including the base64 image
(D10 used about 303k tokens over 27 turns, mostly input). Options to
evaluate: send the full image only in the first user message and rely on
crops after; trim old tool outputs; check whether the API supports
server-side conversation state (e.g. previous_response_id) - confirm
before use, never guess.
Step 1 (2026-11-01): old tool outputs are trimmed in the request (short
summary plus ids; disk stays complete); inspect_image reader calls are now
counted. Server-side state CONFIRMED with no input-token saving (probe
2026-11-01: 642 vs 648 input tokens), so it stays disabled.
Step 5 (2026-11-01) finding: the Meta API already caches repeated input
(live D10 run: 80-95% of each turn's input reported as cached_tokens
from turn 4 on, e.g. turn 21: 16,241 of 16,539). Trimming rewrites older
outputs as they age out, changing the conversation prefix and defeating
this caching, so it can raise input token use. Decision:
AGENT_TRIM_CONTEXT now defaults to false (keeps the conversation prefix
stable so the API's input caching works; option kept for uncached
setups); cached tokens are recorded in the usage books next to input
tokens. Owner decision: no money wording anywhere in the
project; the runner limit is --max-tokens and the UI says "turn limit".

## Milestone 8 status (2026-11-01)
Step 1 done: inspect_image reader usage recorded in the case books
(skipped on cache reuse); requests re-send a trimmed conversation copy
(last 6 turns full, latest submit/checklist/clarification output full,
older outputs a short summary plus ids; disk stays complete;
AGENT_TRIM_CONTEXT=false disables); per-turn input_items/trimmed
recorded; previous_response probe CONFIRMED with no input-token saving,
so it stays disabled.
Step 2 done: exports for the selected design (schematic PDF, parts CSV,
simulation ZIP, all.zip) via GET /api/cases/<id>/export/<name>; UI
download buttons enabled when a report exists. Every file states the
selected design, graph version + sha, report id, verification result,
goal status, assumptions, date and the aid-only line; failed/unverified
designs keep their real status.
Step 3 done: evaluation runner (no scoring yet) plus export polish.
evaluation/runner.py runs seed cases through the live workflow one at a
time (analyze -> verify -> feedback -> re-verify, clarification and
operational failures recorded honestly), with image sha checks, a frozen
run.json (git state, prompt hashes, models, limits, token limit), a
max-tokens cap, resume, and a CLI. The runner never imports the scorer and never
reads the reference answers. UI evaluation page runs one evaluation at
a time with progress and per-case rows; scores still "Not scored yet".
Polish: CSV fills node voltages fixed by an ideal source to ground;
PDF drawing fills the page and source labels sit beside the symbol;
ZIP README version line cleaned.
Step 4 done: post-run scorer plus results view. evaluation/scorer.py
scores finished runs against ground_truth/<split>/<case>.json (image
sha checked vs the manifest hash): six dimensions per case (components,
connectivity, numerical, behaviour, verification, recovery) with
pass/fail/na/needs-review verdicts, category breakdowns with numerators
and denominators, both wrongly-accepted ratios, and separate counts for
operational failures, not-run and integrity cases; empty runs get no
score. Judgement is deterministic (renaming-tolerant pairing with
pinned anchors, reference tolerances, number/keyword text checks); the
unclear becomes needs-review, never a guess; no model calls. UI scores
via a separate process and shows summary + per-case reasons; non-frozen
runs are labelled development-only.
Step 5 done: cached input tokens recorded; trimming off by default
(AGENT_TRIM_CONTEXT=false keeps the conversation prefix stable so the
API's input caching works; option and tests kept). Usage books record
cached_input_tokens everywhere (model_calls, usage_by_model,
usage_total, transcription rows); UI shows cached tokens next to input
tokens. Owner decision: no money wording anywhere. Runner
option renamed to --max-tokens (record field token_limit; "not run
(token limit reached)"); UI says "turn limit".
Development trial run dev-20261101-151649-18004fb2 (D02, D07, D09): D02 ok,
D09 clarification ok, D07 wrongly accepted (r3 passed without the requested
numeric LED estimate). Fixes done: device-model allowlist told to the agent
(generated from simulation/models.py); run_simulation reports I(<id>) device
currents for op/dc/tran with physics cross-check; agent instruction keeps
requested numbers; claims judge requires numeric answers and flags dimensional
errors; sim check notes not-applicable once; runner copies every cited graph
version and records original/alternative roles; scorer unifies led/diode with
polarity and matches remove-style variants. Trial run re-scored with the
runner-v1 note; D07 components/connectivity now pass, numerical stays
needs-review (model consistency needs a human).
Development re-run dev-20261101-161446-c33a5266 (D07): correct answer
(LED_RED_GENERIC declared, LED about 8.48 mA with RL and 9.33 mA without)
but the scorer said "wrongly accepted". Scorer fixes done: a report-declared
illustrative model is checked for consistency between its measured numbers
and its cited sims instead of needs-review; clarification items that allow
conditional answers are satisfied by an explicitly declared illustrative
basis with no failed forbidden claim (same rule in wrongly-accepted);
runner records original_graph_version / alternative_graph_versions from the
final report and the scorer prefers them with report fallback. Both dev runs
re-scored: re-run D07 numerical/verification pass, behaviour needs-review on
prose gaps only; earlier run keeps its runner-v1 note and D07 moves to
needs-review (no measured numbers to check, clarification now handled).
Scorer strictness fixes (2026-11-01): the earlier D07 (no numbers although
the task asks to estimate LED current; red LED simulated with 1N4148) now
fails instead of needs-review. New rules: a requested dimension with no
reported number fails numerical as "requested quantity not given" (material:
wrongly accepted if verified); an LED on a non-LED device model fails
behaviour (wrongly accepted if verified). Re-run D07 unchanged (pass).
Dev run dev-20261101-173150-423cde74 (D03/D05/D06/D08): all 4 agent
answers correct; scorer false-failed D05 (unrequested dc block) and D08
(negated forbidden keywords). Fixes done: numerical scores only the
reference_results blocks for the requested analyses (analysis_kind, else
task inference); forbidden "fail" only for affirmative patterns with no
negation in the sentence, co-occurrence alone is needs-review. All three
dev runs re-scored: D05 numerical pass, D08 behaviour review, neither
wrongly accepted; earlier D07 stays wrongly accepted.
Pending: held-out run, README and demo.

## Improvements branch (after Milestone 8)
Owner reviews the UI here. No agent/tool/verifier/simulation/evaluation
logic changes on this branch; UI text via textContent only.

2026-11-04: step 85, README app-run option + eval side-panel
scrolling (README + CSS only). No API calls in tests; agent,
verifier, simulation, runner, scorer, routes and
evaluation/results untouched; no money wording. (1)
.eval-side keeps position: sticky + top on desktop and
gains its own scroll (max-height calc(100vh - 32px),
overflow-y auto, overscroll contain, thin scrollbar); the
phone query resets to static/none/visible, stacked layout
kept. (2) "Running the evaluation" is now Option A (from
the app: start command, /evaluation, suite choice, case
ids + token limit, Run, auto-scoring, D09/E18/E19 question
note, evaluation-run.png, API-key note; counts 10/20 and
askers verified in seeds + saved runs) and Option B
(unchanged CLI text); last paragraph ends "Both options
use the same runner and scorer." README has no Quick
start section, so Option A points at Setup's command.
Files: README.md, ui/static/style.css,
tests/test_review_step85.py (5 new), handbook/STATUS.md,
CHANGELOG.md. Tests: 764 offline tests pass (759 + 5),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.

2026-11-04: step 84, evaluation feedback loop + plain wording +
README correction highlight (UI + docs only). No API calls in
tests; agent, verifier, simulation, runner, scorer,
evaluation/results untouched; textContent only; no money
wording. (1) Finished-run top box: failed/inconclusive
continued cases show "Continue with feedback" (POST
/api/cases/<id>/continue, same route as Analysis) with the
Verify-style busy guard ("Continuing…", disabled, spinner,
one POST); draft_ready again shows Verify result;
"Correction round N of 3" under the row when
correction_count > 0; needs_human_review shows the chip
and "Open full case →" only; the muted score-stays note is
kept. (2) Verification tab: all five grey lines describe
what the check does ("checks that…", Claims names Muse
Wonder); four known claim-issue kinds gain a plain line
above the muted technical text; the two backend note
wordings ("Task coverage…", "Blind reading reused…") are
translated at render time (verifier files untouched).
(3) README gains "The verifier catches, the agent corrects"
after the screenshots (3-round rule, D09 example, frozen
recovery 8/8, correction.png); DEMO_SCRIPT gains an
optional 15-second Correction-history beat. Files:
ui/static/app.js, README.md, docs/DEMO_SCRIPT.md,
tests/test_review_step84.py (11 new), wording updates in
test_review_batch3.py, evalContinueBusy probe updates in
test_review_step80.py, test_review_step81.py and
test_review_step83.py, note-marker update in test_jobs.py,
handbook/STATUS.md, CHANGELOG.md.
Tests: 759 offline tests pass (748 + 11),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.

2026-11-03: step 83, simple questions + busy buttons
(added after the evaluation; also noted in
docs/EVALUATION_RESULTS.md). No API calls in tests;
scoring rules, runner and saved results untouched.
request_clarification requires one short question (max
220 chars, at most two "?") with 2-5 options (max 60
chars each), else invalid_question with the fix
message; schema description and system instruction
updated the same way. UI: ask-question font,
answer-opt buttons that fill + highlight, "…or type
your own answer" placeholder, Answer gated until a
choice or text (Analysis paintAnswerSend + eval card);
busy Verify/Answer buttons show spinner + Verifying…
/ Continuing…, in-flight guards block double POST,
Verify hides once decided with the chip instead.
Files: agent_kit/tools/request_clarification.py,
agent_kit/tools/schemas.py, agent/system_instruction.md,
ui/static/app.js, ui/static/style.css,
tests/test_review_step83.py (5 new), validation tests
in test_tools.py (7 new), option updates in
test_loop.py, test_circuit_check.py and
test_review_batch3.py, marker update in test_jobs.py,
probe updates in test_review_step80.py and
test_review_step81.py, handbook/
STATUS.md, CHANGELOG.md, docs/EVALUATION_RESULTS.md.
Tests: 748 offline tests pass (736 + 12),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.

2026-11-03: step 82, final small fixes (UI only). No API
calls in tests; agent, verifier, simulation, runner,
scorer, exports, routes and saved results untouched;
textContent only. (1) The 999px .eval-layout media
block gains align-items: stretch so .eval-main no
longer sizes to its content on phones. (2) fmtDate is
now the single local date helper ("3 Nov 2026, 16:49",
no seconds) used by sidebar history, verification
history and, via runDateWords, evaluation. (3)
renderBlind skips /blind-reading unless the case has
a verification record with an image check
(hasBlindReading), keeping the existing "not run yet"
text. Files: ui/static/style.css, ui/static/app.js,
tests/test_review_step82.py (5 new), fmtDate probe
updates in test_review_step75.py, test_review_step78.py
and test_review_step80.py, narrow-layout update in
test_review_step76.py, handbook/STATUS.md,
CHANGELOG.md. Tests: 736 offline tests pass (725 + 5),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.

2026-11-03: step 81, finished titles, live status, unsure
tone (UI only + one read-only route field). No API calls
in tests; agent, verifier, simulation, runner, scorer
and saved results untouched; textContent only. (1) Top
box title: "Run finished" only when nothing from the
run is busy; "Continuing <id> after your answer" while
the answered case runs (run label + live line stay);
"Run finished · <id> continued after your answer" when
it stops. (2) Recorded final-status chips labelled "In
the run"; new read-only live_status per live row feeds
an "After your answer" chip (statusChip + tone) in top
rows and as a second Cases-table line, only when it
differs. (3) Inconclusive checks show "ID (RUNNER):
reason" (first issue message, else joined notes) under
the step-2 chips and inside Verification boxes, plus
one Continue-with-feedback hint when the case is
verification_inconclusive. (4) tone-unsure (#FFF1E6 /
#9A4B00 / darker border, token pattern like the other
tones; no dark theme exists to extend) for inconclusive
case/overall/check states via statusTone, overallTone,
checkStatusTone and reportStatus; warn kept for input,
paused and draft. Files: ui/static/app.js,
ui/static/style.css, ui/app.py,
tests/test_review_step81.py (6 new), tone expectation
updates in test_ui_improvements.py, probe updates in
test_review_step79.py and test_review_step80.py,
handbook/STATUS.md, CHANGELOG.md. Tests: 731 offline
tests pass (725 + 6),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.

2026-11-03: step 80, finished-run top box + in-place
answers (UI only). No API calls in tests; agent,
verifier, simulation, runner, scorer and saved results
untouched; textContent only; existing routes reused
(answer, verify, case fetch). The top box now has
Form/Running/Finished states: Finished shows
automatically when this page's run ends and on page
open for a run finished within the hour unless
dismissed (one id in localStorage, try/catch); it
shows the run head line, one compact row per case
(seed thumbnail, status chip, short 4-dimension score
or Scoring…/not scored, tokens/time), and, for rows
whose live case still waits with a pending question, a
question card (text, option fill buttons, textarea,
"Answer and continue", score-stays note, Open link);
submit posts the answer then polls every 2 s with the
Analysis live line, offers Verify at draft_ready, then
shows the new chip (and any new question card).
"Start a new evaluation" returns to the empty form and
dismisses; "See full results ↓" selects the run and
scrolls to Cases; the finished run self-selects;
score-only refreshes never wipe an answer in progress.
Files: ui/templates/index.html, ui/static/app.js,
ui/static/style.css, tests/test_review_step80.py (6
new, incl. stubbed-DOM render/answer/dismiss probes),
handbook/STATUS.md, CHANGELOG.md. Tests: 725 offline
tests pass (719 + 6),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.

2026-11-03: step 79, eval clarification question + answer
link (UI only + read-only route fields). No API calls in
tests; agent, verifier, simulation, runner, scorer and
saved results untouched; textContent only. /api/evaluation
adds each asked row's clarification {question_id,
question} (validated run/case ids, contained read, fail
open) and the live-case status when a live case exists.
Cases table: asked rows show details/summary "Question
asked ▸" with the quoted muted question or "Question
text not recorded."; live needs_input rows add
"Answer on the Analysis page →" (/?open=<live id>) plus
the muted score-stays-recorded note; no button without
a live case. Final-status chips: "? Asked a question"
(custom), "‖ Paused" and "✕ Failed" via statusChip;
tones unchanged; other values raw as before. Verified
the Analysis question box, answer route and /?open=
have no evaluation gate, so answering works for eval
cases with no fix needed (locked by a marker test).
Files: ui/app.py, ui/static/app.js, ui/static/style.css,
tests/test_review_step79.py (5 new, incl. a stubbed-DOM
node render test), handbook/STATUS.md, CHANGELOG.md.
Tests: 719 offline tests pass (714 + 5),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.

2026-11-03: step 78, tool cut-off fix + eval live status.
No API calls in tests (mocked); prompts, tools and
scoring rules unchanged; runner, scorer, exports and
saved results untouched. Part A (added after the
evaluation, also noted in docs/EVALUATION_RESULTS.md):
D09 in dev-20261103-165105-455f0c86 died
execution_failed when a reader reply was cut off
inside inspect_image. The reader limit is now
READER_MAX_OUTPUT_TOKENS (default 8000, settings +
.env.example) with one double-cap retry on cut-off
(output_retry in the evidence extra); a still-cut-off
tool returns model_reply_incomplete and the loop
continues; tool ModelServiceError pauses as resumable
api_error (execute + reconcile paths); other errors
still fail as before; verify_image/verify_claims retry
a cut-off reply once (4096 to 8192), else inconclusive,
never pass. Part B: /api/evaluation progress carries
the current live_case_id (live-case scan, runner
untouched); eval page shows the Analysis working line
("Case i of n · id · " + workingText) with a spinner in
the Run button, polling every 2 s; reduced-motion safe
via the global rule. Part C: run dates render in
viewer-local time from started_at, run-id UTC fallback
(no dates in the golden note; ids kept). Part D:
finished unscored runs auto-score once with a
Scoring… badge, then refresh; manual button renamed
"Score now (compare with answer keys)" as fallback.
Files: agent_kit/settings.py, .env.example,
agent_kit/tools/inspect_image.py, agent/loop.py,
verification/verify_image.py, verification/verify_claims.py,
ui/app.py, ui/templates/index.html, ui/static/app.js,
ui/static/style.css, tests/test_review_step78.py (8 new),
cut-off tests in test_inspect_image.py (4),
test_loop.py (2), test_verification.py (4),
expectation updates in test_review_step75.py and
test_scorer.py, handbook/STATUS.md, CHANGELOG.md,
docs/EVALUATION_RESULTS.md. Tests: 714 offline tests
pass (696 + 18),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.

2026-11-03: step 77, evaluation phone overflow + header
wrap (UI only). No API calls in tests; agent, verifier,
simulation, runner, scorer, exports and the seed-image
route untouched; textContent only; desktop and phone
kept; Analysis page unchanged (new rules eval-scoped,
shared rules untouched). (1) Phone overflow: min-width
0 on the main column, its articles and the headline
cards; #evaluation .table-scroll is block, max-width
100%, the only sideways scroller; headline cards use
grid auto-fit minmax(140px,1fr) so 5 cards wrap 2-3
per row at 390px. (2) Table headers wrap between
words only (white-space normal, keep-all, normal
overflow-wrap); td nowrap kept for case ids, numbers,
times and chips. Files: ui/static/style.css,
tests/test_review_step77.py (5 new), th expectation
update in test_review_step76.py, handbook/STATUS.md,
CHANGELOG.md. Tests: 696 offline tests pass (691 + 5),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.

2026-11-03: step 76, evaluation layout polish (UI only).
No API calls in tests; agent, verifier, simulation,
runner, scorer, exports and the seed-image route
untouched; textContent only; no money wording; desktop
and phone kept; Analysis page unchanged (all selectors
eval-scoped). (1) Full-width eval layout: flex row with
a 290px sticky side panel and a flex-1 main column;
stacks at <=999px. (2) Main order: run form, final
held-out box, Measured results, runs grid, Cases,
detailed scores. (3) Compact run form: Downloads-style
suite rows (18px left radios, selected highlight);
case/token fields two columns on desktop; Run totals
line removed. (4) Golden "Final held-out result (both
runs together)" box computed from saved scores only
(main frozen scored held-out run + later-run verdicts
for its network/API cases, counted once;
wrongly-accepted union; hidden without a re-run);
today 18/18, 18/18, 15/17, 2 (E16, E20), none.
(5) Runs grid 3/2/1 with compact cards (label, date +
counts, chips + run id), held-out first, newest first,
dark selected border. (6) Tables keep plain breaks with
ids, headers, numbers and chips on one line; wide
tables scroll inside .table-scroll only. Files:
ui/templates/index.html, ui/static/app.js,
ui/static/style.css, tests/test_review_step76.py (15
new), order/layout expectation updates in
test_review_step75.py, test_review_batch6.py and
test_ui_improvements.py, handbook/STATUS.md,
CHANGELOG.md. Tests: 691 offline tests pass (676 + 15),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.

2026-11-03: step 75, evaluation redesign (UI + one read-only
image route). No API calls in tests; agent, verifier,
simulation, runner, scorer and exports untouched;
textContent only; no money wording; desktop and phone kept.
(1) GET /api/evaluation/seed-image/<case_id> serves seed
pictures from the manifest (id ^[DE]\d{2}$, resolved path
must stay under seeds/images, magic-sniffed mimetype —
four held-out files are JPEGs mislabelled .png; never
touches ground_truth or seeds/tasks); rows carry
live_case_exists; Cases table always shows the seed thumb
(dialog enlarge) with Open-case links only for live cases.
(2) Eval side panel "What happens here" (+ score guide +
try-it) replaces the How-it-works dialog there; sticky
desktop, stacked phone; How button hidden on /evaluation
only. (3) Results first: default is the frozen scored
held-out run with most cases (else newest); headline cards
(Parts 16/16, Connections 16/16, Numbers 13/15, wrong-let-
through with warn/green, muted not-scored); re-run line
computed from later same-suite runs; tokens in words.
(4) Plain texts for wrong/counts, dimension words with
muted hints, plain column headers. (5) Clickable run cards
with date words, case counts, frozen/scored chips, dark
selected border. (6) Coloured final-status and per-case
verdict chips. (7) "Run a new evaluation" form with suite
radio cards and clearer labels; run/stop unchanged.
(8) Phone: design thumbs stack full-width, svg unclamped.
Files: ui/app.py (route + flag), ui/templates/index.html,
ui/static/app.js, ui/static/style.css,
tests/test_review_step75.py (23 new), eval-layout
expectation updates in five older test files,
handbook/STATUS.md, CHANGELOG.md.
Tests: 676 offline tests pass (653 + 23),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.

2026-11-03: owner review batch 6 (UI only). No API calls;
agent, verification logic, simulation, runner and scorer
untouched; text via textContent; desktop and phone kept.
(1) How-it-works dialogs use compact numbered step cards
with model labels, the five up-to-date analysis steps, a
muted Verified note, the demo link and a primary Close;
same card styling for the evaluation dialog.
(2) Compare columns order: goal label, schematic, title
underneath, both columns alike.
(3) Overview Design step shows clickable schematic
thumbnails with goal label and name (Compare tab on click),
"Selected:" kept below, stacking on phones.
(4) Step 1 report line prominent (1.08rem, normal colour)
with a bottom-right "Report →" link to the Report tab.
(5) Shared small rounded outline style (.step-link) with
hover/focus for "Details →" and "Report →".
(6) Overview order is now 4 · Downloads, 5 · Usage.
(7) Case header right column holds the status chip, live
status line, action buttons and the verifier note next to
the image (single column on phones); verified line now
points at Downloads.
(8) Downloads options are explicit left-aligned rows.
(9) Evaluation content centred at max width; (10) runs list
without bullets; (11) Overall line reads "(the goal status
is shown separately in the report)".
Files: ui/templates/index.html, ui/static/app.js,
ui/static/style.css, tests/test_review_batch6.py (12 new),
tests/test_ui_dashboard.py + tests/test_review_batch3.py +
tests/test_ui_improvements.py (retired dialog/step/thumbnail
assertions), handbook/STATUS.md, CHANGELOG.md.
Tests: 651 offline tests pass (639 + 12),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.

2026-11-03: owner review batch 5 (UI only). No API calls;
agent, verification logic, simulation, runner and scorer
untouched; text via textContent; desktop and phone kept.
(1) Checklist keeps bold IDs with a flex gap before the
status chip; friendlier words ("✓ answered with proof",
"✗ not answered", "needs your answer", "open").
(2) "Draft findings" removed; the full Findings list stays.
(3) Report heading is plain "Report" with the status chip
inline (verified green / draft amber / failed red /
inconclusive amber / review red / stale grey); bracket
headings and the separate banner are gone.
(4) Downloads choice is a compact one-line-per-option radio
list (name + goal chip + muted "tested"), no goal repeated in
words, selected row subtly highlighted, wrapping on phones.
(5) Usage step shows Total + present models as equal-width
boxes in one row (wrapping narrow) with Calls/Tokens/Cached/
Time lines ("not reported" for unknown voice tokens).
(6) Evaluation page drops the history sidebar entirely and
uses the full width; Analysis nav link stays.
Tweaks: usage lines unbulleted with muted aligned keys;
sidebar file names as truncated rounded labels with tooltip.
Files: ui/static/app.js, ui/static/style.css,
ui/templates/index.html, tests/test_review_batch5.py (10
new), tests/test_ui_improvements.py + tests/test_jobs.py +
tests/test_review_batch4.py (retired banner/heading/pill/
findings assertions), handbook/STATUS.md, CHANGELOG.md.
Tests: 639 offline tests pass (629 + 10),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.

2026-11-03: owner review batch 4. No API calls in tests (network
guard stays); agent, verification logic, simulation, runner and
scorer untouched; text via textContent, no confirm/alert/
prompt; desktop and phone layouts kept.
(1) Report tab: investigation checklist as div lines (bold ID,
question, status chip), no bullets; "Draft findings" is a
numbered list.
(2) Schematic PDF redesigned (presentation only, no data
changes): title + wrapped task + design name header, green/
red/amber/grey Verification and Goal badges in plain words,
larger drawing, shaded/aligned parts table beside an
Assumptions box, framed aid-only note, grey Traceability
section (version, sha, report, date, generator) at the bottom.
Same plain wording via shared package helpers in the CSV
header comments and ZIP README; stale raw-value assertions
updated.
(3) Design selection bug fixed: POST /select returned the raw
case, so render() lost report_summary after every choice
(blank report, empty selector, disabled downloads); it now
returns public_case like every other action. Disabled primary
buttons get the grey disabled look (button.primary:disabled).
(4) Design choice moved to overview step 5 as a radio group
with goal labels (hidden without a report); the "Choose your
design" card is gone from Compare & simulate (comparison shows
the selected alternative or the first; a "Compare with"
selector appears only with several alternatives); the "Demo
outcomes are never construction-ready files." sentence is
removed.
(5) Verification checks are muted rounded boxes (number, name,
status chip, explanation, Deterministic / AI judge tag), notes
and issues as plain lines inside, "No issues recorded" muted.
(6) Correction history shows only with 2+ verification
records.
Files: ui/app.py (select shape), ui/static/app.js,
ui/static/style.css, ui/templates/index.html,
exports/package.py (wording helpers), exports/schematic_pdf.py,
tests/test_review_batch4.py (23 new), tests/test_exports.py
(wording), tests/test_jobs.py (box + compare markers),
handbook/STATUS.md, CHANGELOG.md.
Tests: 629 offline tests pass (606 + 23),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.

2026-11-03: owner review batch 3. No API calls in tests (network
guard stays); verification checks, simulation, runner scoring and
agent tools untouched; text via textContent, no confirm/alert/
prompt; desktop and phone layouts kept.
(1) Evaluation Stop button: "Stop evaluation" while a run is
active; POST /api/evaluation/stop (X-Draw2Verify) sets
stop_requested in the active run.json (runner already stops
between cases, remainder "not run (stopped)"); UI shows
"Stopping after the current case…" until it ends.
(2) Held-out confirmation: Suite defaults to Development;
starting Held-out shows the inline frozen-evaluation warning
with [Start held-out run] [Cancel]; Development starts at once.
(3) Meaningless-question check: the same single pre-analysis
reader call also returns task_kind/task_reason; only unrelated
with high confidence pauses as "needs_question" (light yellow)
with suggestion buttons filling the task box; general_request
and unsure/malformed/API-error proceed; AGENT_CIRCUIT_CHECK
respected, runner keeps it off; task route allows editing in
needs_question.
(4) Finding labels as small rounded chips: Seen in drawing ·
Muse Spark; Simulated · ngspice plus solver-checked/not
applicable; Worked out · Muse Spark; Assumed · Muse Spark.
(5) Clickable proof chips (evidence IDs, sims shortened to 8):
evidence opens observation/kind/confidence/question plus the
crop image via new read-only GET /api/cases/<id>/evidence/<E>
and .../crop (ids validated, never file paths); sims show
analysis/graph/status/measurements/solver verdict; empty proof
omitted.
(A) New analysis card is two columns on wide screens (drop
zone left, question/task/button/help/voice right), one column
on narrow. (B) Verification checks numbered 1-5 with plain
bracket explanations; notes/issues under each. (C) Overview
step-2 chips name the runner (deterministic / Muse Wonder).
(D) Overview step-3 designs are div lines with the goal chip
first, no list. (E) Report findings are separate blocks (bold
ID, claim, label, chips), no list. (F) Step-2 card has a pale
gold tint (CSS variables, AA contrast) and a bottom-right
"Details →" button opening the Verification tab.
Files: ui/app.py (stop + evidence routes, task status),
agent/circuit_check.py, ui/static/app.js, ui/static/style.css,
ui/templates/index.html, tests/test_review_batch3.py (40 new),
README.md, handbook/STATUS.md, CHANGELOG.md.
Tests: 606 offline tests pass (566 + 40),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.

2026-11-02: owner UI review, batch 2 (visual layout only). No API
calls; no agent, verification, simulation, runner or scorer
changes; text via textContent; phone and desktop layouts kept.
(1) Goal status everywhere as small rounded labels reusing the
tone variables: goal met (green), goal not met (red), no
target/undetermined (grey); overview step 3, Report goal line,
Compare headers; the design selector keeps goal words because
<option> elements cannot hold chips. Words kept, never colour
alone.
(2) Overview step 4 (Usage) is a wrapping flex row of small
cards: one emphasised Total card plus one per model used (Muse
Spark, Muse Wonder, Muse Voice if present), each with calls,
tokens, cached tokens and m:ss time.
(3) The status chip sits on the same line as the "1 · Analysis"
heading (flex .step-head row); step 2 follows the same pattern.
(4) Step 2 shows Overall as a tone status label (passed green,
failed red, inconclusive yellow).
(5) The Report tab banner is a compact width:fit-content box
toned by status (verified green, draft/inconclusive yellow,
failed/needs-review red).
(6) Compare & simulate: without an alternative the "Simulation
comparison" heading and content hide entirely and the Simulation
results block (plot selector + plot/op table) moves into the
right column, with the section below hidden; with an alternative
the layout is unchanged.
(7) Turn counter reads "Model turns: N in total (limit M per
round)" when turns exceed the round limit or more than one round
ran, else "Model turns: N of M".
Also fixed the live status label to the pill radius (999px) the
busy-UI test expects.
Files: ui/static/app.js, ui/static/style.css,
ui/templates/index.html, tests/test_ui_improvements.py (17 new),
handbook/STATUS.md, CHANGELOG.md.
Tests: 566 offline tests pass (549 + 17),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.

2026-11-02: owner UI review batch. No API calls in tests (network
guard stays); agent instructions/tools, verification checks,
simulation, runner and scorer untouched except the sanctioned
additions below.
(1) Stop button beside the live status while a job runs: POST
/api/cases/<id>/stop sets case stop_requested; agent/loop.py honors
it before each model call (pause "stopped_by_user", flag cleared,
Continue resumes on the existing path); verification/service.py
honors it between checks ("inconclusive" + "Stopped by the user
before all checks ran" issue, never "passed", flag cleared); the
runner honors run stop_requested between cases (remaining cases
"not run (stopped)", run status "stopped"). Wording: "Paused:
stopped by you. Press Continue to resume." / "Verification
stopped: inconclusive."
(2) Pre-analysis circuit check (added after the evaluation): new
agent/circuit_check.py makes one small reader call (low effort,
300 output tokens, recorded as "circuit check") before the first
agent turn of new analyses; only is_circuit=false with high
confidence sets status "not_a_circuit" (proceeds on true, unsure,
malformed, or API error; cached by image sha256).
AGENT_CIRCUIT_CHECK setting (default true) in settings and
.env.example; the runner forces it false so evaluated behaviour is
unchanged. UI shows "This image doesn't look like a circuit
drawing: <reason>. Please upload a circuit sketch or photo."
(3) Live status is a compact rounded label; active buttons show a
CSS spinner with Analyzing…/Verifying…/Continuing…, plus mic and
download spinners; spinner animation disabled under
prefers-reduced-motion by the global rule.
(4) Sidebar delete is a × icon button (aria-label "Delete case")
with the same inline confirm; Technical-tab Delete kept.
(5) Status tones via CSS variables (verified green; running,
verifying, draft, needs-answer, paused, inconclusive,
interrupted yellow; failed, needs-review, not-a-circuit,
execution-failed red; new grey; all pairs checked ≥ 4.5:1);
icons/words kept so colour never stands alone.
(6) Evaluation sidebar lists user analyses only; the eval toggle
is hidden there.
Files: ui/app.py (stop route), agent/loop.py, agent/circuit_check.py
(new), agent_kit/settings.py, .env.example, verification/service.py,
evaluation/runner.py, ui/static/app.js, ui/static/style.css,
ui/templates/index.html, tests (23 new), README.md (circuit check
note), handbook/STATUS.md, CHANGELOG.md.
Tests: 549 offline tests pass (526 + 23),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.

2026-11-02: docs, pitch, provenance, two UI texts. No API calls; no
behaviour changes except the two UI text fixes. Removed
legacy_reference/ via git rm (nothing imports it) and reworded its
mention in handbook/MUSE_CODE_PROMPTS.md. UI: blind-reading
schematic caption ("Drawn from Muse Wonder's blind reading. Layout
is schematic, not a copy of the drawing.") via a schematic caption
option, and unknown values shown as "?" without a unit.
README: pitch title/intro, screenshots section
(docs/images/*.png still to be captured), "Built during the
hackathon" provenance (first commit 29 Oct 2026, scaffold note,
31 Oct - 2 Nov 2026 milestone list, API-format and author-name
notes), Design choices (deterministic numbers, blind reading,
SAM 3.1 playground note), Roadmap, hand-drawn test-image sentence
(also seeds/README.md, seed_docs/SEED_SETUP.md).
docs/DEMO_SCRIPT.md rewritten for a ~3 minute video (pitch open,
phone photo, voice, sped-up turns, blind panel, catch-and-fix with
D10 fallback, compare table, downloads, 10 s of held-out results,
no LED cases, network backup kept).
Files: legacy_reference/ deleted, ui/static/schematic.js,
ui/static/app.js, tests/test_ui_improvements.py (markers + "?"
expectation), README.md, docs/DEMO_SCRIPT.md,
docs/images/.gitkeep, seeds/README.md, seed_docs/SEED_SETUP.md,
handbook/MUSE_CODE_PROMPTS.md, handbook/STATUS.md, CHANGELOG.md.
Tests: 525 offline tests pass,
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.

2026-11-02: blind second reading visible in the UI. No API calls.
New read-only GET /api/cases/<id>/blind-reading returns the stored
reading (components, nodes, ground_node, uncertainties), model,
request_id, reused flag, compared graph version, image check status,
and comparison {match, differences[], notes[]}, recomputed read-only
with graph_compare when inputs allow, else derived from the stored
image check; 404 + available:false without a reading, never any file
paths. Verification tab opens with the blind panel (one-sentence
independence note + model, Spark vs Wonder drawings via schematic.js
with a reading-to-graph converter, per-component table with agree /
differs + reason / user-supplied notes, emphasis + tags in both
drawings, uncertainties list, "Agreement is evidence, not proof.").
Overview step 2 shows one blind-reading line (counts or not run yet).
Evaluation page: per-run "scored" / "Not scored yet" labels and
scored summaries on selection; outdated paragraph replaced.
Files: ui/app.py (route + helpers), ui/static/app.js (blindGraph,
renderBlind, run labels), ui/static/schematic.js (tags/emphasize
options), ui/static/style.css (.sch-emph), ui/templates/index.html
(panel, overview line, eval text), tests/test_ui_improvements.py
(10 new: route incl. recompute/read-only/no-paths/404, panel +
overview + conversion incl. node checks, emphasis node check, eval
text), tests/test_evaluation_runner.py (page marker updated).
Tests: 525 offline tests pass (514 + 11),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.

2026-11-02: external UI review fixes implemented. No API calls.
(1) Evaluation page: the eval state and functions (loadEval,
renderEvalRuns, renderEvalTotals, renderEvalCases, renderEvalScore,
startEval) were nested inside showNewView, so /evaluation threw
"loadEval is not defined" and the sidebar stayed empty; they are now
top-level and showNewView only switches views.
(2) One honest report status: the banner derives only from the case
(no verification -> "Draft: not yet independently verified";
verified -> "Independently verified"; verification_failed ->
"Verification failed: see issues"; verification_inconclusive ->
"Verification inconclusive"; needs_human_review -> "Needs human
review: correction limit reached"; stale report -> "Out of date: the
circuit changed after this report"). The stored submission-time label
is never shown as a status; Report tab, Overview, Compare, and exports
text checked for contradictions (none left).
(3) Compare: "changed" tags appear only on the alternative drawing;
the original shows a neutral "differs in A1" note instead
(schematic differs option).
(4) DC comparison: op-vs-op pairs show a Probe/Original/Alternative/
Change table plus paired horizontal bars (inline SVG, neutral greys,
darker alternative bar, legend) instead of a meaningless single-point
line overlay; ac/tran/dc-sweep overlays unchanged.
Files: ui/static/app.js, ui/static/schematic.js, ui/static/plots.js,
ui/static/style.css (.opbar-a/.opbar-b, plot-bars sizing),
ui/templates/index.html (banner placeholder, "Simulation comparison"
heading), tests/test_ui_improvements.py (14 new: brace-level
top-level-definition check + node syntax checks, /evaluation markup,
six status words incl. node-evaluated bannerText, no stored label,
differs/changed markers, op markers; node stub-DOM checks for the
alternative-only tag, op table+bars without lines, plain single-op
table, kept ac overlay), tests/test_jobs.py (banner strings updated).
Tests: 505 offline tests pass (491 + 14),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.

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

2026-10-31: milestone 3, step 2 (case tools) implemented, no network calls.
Files: agent_kit/tools/context.py (ToolContext, ToolError, events.jsonl,
immutable evidence store), agent_kit/graph.py (code checks, blockers, SI
normalization), schemas/graph.schema.json v2, agent_kit/tools/schemas.py
(exact argument schemas), registry definitions()/validated dispatch, the 4
tool modules, progress.answer_clarification + new case fields,
tests/test_tools.py.
Tests: 49 offline tests passed (33 pre-existing + 16 new),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.
Limitations: 4 of 8 tools still raise FeatureNotImplemented; no agent loop
calls these tools yet; stale-marking covers simulations/verification records
that carry graph_version; old cases without the new fields are read
defensively (no stored data to migrate).
Next: milestone 3 step 3 (inspect_image) or Milestone 4 loop design.

2026-10-31: milestone 3, step 3 (inspect_image) implemented, no network calls.
Files: agent_kit/tools/inspect_image.py (crop/upscale/cap, READER_INSTRUCTIONS,
strict JSON reply parsing, repeat cache), agent_kit/tools/schemas.py (5th
schema + IMPLEMENTED), tests/test_inspect_image.py; one stale assertion in
tests/test_tools.py updated from 4 to 5 tools.
Tests: 64 offline tests passed (49 pre-existing + 15 new, client.respond
mocked), `.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.
Limitations: reader reply shape is prescribed by prompt but unverified against
a live READER_MODEL call; crop cache matches exact question text only; 3 of 8
tools still raise FeatureNotImplemented; no agent loop calls the tools yet.
Next: remaining milestone 3 tools or Milestone 4 loop design.

2026-10-31: milestone 3, step 4 (simulation + run_simulation) implemented.
No API calls; real ngspice-47 runs in integration tests.
Files: simulation/models.py (diode/LED allowlist), simulation/netlist.py
(deterministic builder, sanitizer, analysis validation), simulation/ngspice.py
(batch runner, ASCII raw parser), simulation/physics.py (MNA DC/AC solver,
compare), agent_kit/tools/run_simulation.py + analysis schema (6th tool),
settings.ngspice_path, review fixes (diode/led null-model blocker,
alternative versions skip stale-marking), tests/test_simulation.py,
tests/test_simulation_ngspice.py; two stale assertions updated (5 to 6 tools,
blocker count 4 to 5 for the new unconnected-node rule).
Tests: 101 offline+integration tests passed (64 pre-existing + 29 new offline
+ 8 new ngspice integration, 0 skipped),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.
Real-ngspice findings folded in: child TMP/TEMP/TMPDIR redirected to the run
dir, v(0) unwritable (ground injected as zeros), complex raw pairs are
comma-separated, unconnected non-ground nodes block simulation.
Limitations: test_alternative and submit_report still raise
FeatureNotImplemented; physics covers linear DC/AC only (diodes/tran report
not_applicable, tran final_vs_dc only when settled); no agent loop yet.
Next: remaining milestone 3 tools or Milestone 4 loop design.

2026-10-31: Milestone 3 complete. Step 1: Meta Responses adapter with retries
and safe records, confirmed by live probe. Step 2: case tools (evidence,
graph v2, checklist, clarification) with validated dispatch. Step 3:
inspect_image with crop cache. Step 4: ngspice simulation (op/dc/tran/ac)
with independent MNA check and run_simulation tool. The two still-stubbed
tools move with their consumers: test_alternative to Milestone 6,
submit_report to Milestone 4.
Next: Milestone 4, agentic investigation loop.

2026-10-31: milestone 4, step 1 (loop + submit_report) implemented.
No network calls; fake-model tests only.
Files: agent/loop.py (run_agent/resume_run, persisted conversation.json,
idempotent calls/, turns, turn limits, pauses), agent_kit/tools/submit_report.py +
schema (7th definition), client.respond extra_body (parallel_tool_calls false),
progress.last_answer bridge, system_instruction "How to work", live_probe
--continuation mode (owner-run, two calls), tests/test_loop.py; stale
assertions updated (6 to 7 tools, live investigate 501 to 400 without image).
Tests: 126 passed (101 pre-existing + 25 new),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.
Limitations: loop is synchronous (UI worker is step 2); stuck 'running'
after a hard crash needs operator reset to paused; function_call_output
round-trip still awaits the owner probe; test_alternative stays for
Milestone 6.
Next: Milestone 4, step 2 (UI background worker).

2026-10-31: milestone 4, step 2 (UI background worker) implemented.
No network calls; fake-model and synchronous-worker tests only. The live
continuation probe (muse-spark-1.3) confirmed the function_call_output
round-trip with a JSON-string "output".
Files: agent/loop.py (string outputs), ui/jobs.py (single worker thread,
409 on double start, startup recovery to paused/interrupted, injectable
executor), ui/app.py (202 investigate/continue/answer, graph route,
browser-safe case JSON with report summary), ui/templates/index.html +
ui/static/app.js + ui/static/style.css (2 s polling, plain-word statuses,
checklist/turns/question/graph/simulations/report views, draft banner),
tests/test_jobs.py; stale assertions updated (live investigate 400 to 202).
Tests: 143 passed (126 pre-existing + 17 new),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.
Limitations: single worker (one live run at a time); pre-conversation
failures (missing image/task) surface as execution_failed; drawn
schematics wait for Milestone 7; test_alternative stays for Milestone 6.
Next: Milestone 5, independent verification.

2026-10-31: Milestone 4 complete. Turn records now carry model and
duration_s plus a running usage_total (data for the Milestone 7 live
status and totals). Loop, submit_report, background worker and live UI
routes all done and tested.

2026-10-31: First live run: D01 (dev). muse-spark-1.3 read the drawing
correctly (R1 10k from +12 V to OUT; R2 10k, RL 10k, C1 100 nF from OUT
to GND), found OUT = 4 V because RL parallels R2, proposed R1 = 5 kOhm
as a separate graph version and simulated it (6 V). Status draft_ready
within the 15-turn limit. This is one development case, not an
evaluation score.
Known weaknesses found in that run (to fix):
a. Report has one "outcome" field, so it said goal_met although the
   ORIGINAL misses the goal and only the proposal meets it. Needs
   separate original vs proposal goal status (Milestone 6).
b. The proposal's sim ID could not be cited (submit_report only accepts
   sims of the report's graph version), so the agent put it in prose.
   Reports need a proper "alternatives" section with their own
   graph_version and sim_ids (Milestone 6); the verifier must flag IDs
   cited only in prose (Milestone 5).
Next: Milestone 5, independent verification.

2026-10-31: milestone 5, step 1 (report v2 + deterministic checks)
implemented. No network calls; crafted artifacts only.
Weaknesses a and b from the D01 live run are addressed: reports now carry
separate original/alternatives goal states with an alternatives section
holding graph versions and sims, and the verifier flags IDs cited only in
prose. Model-based image/claims checks are step 2 (not_run).
Files: agent_kit/tools/schemas.py (REPORT_SCHEMA v2), submit_report.py (v2
rules, evidence hashes in the record), agent/system_instruction.md
(original vs proposals), verification/service.py (snapshot, aggregate,
immutable vN files, verified/failed/inconclusive statuses),
verification/verify_{structure,simulation,checklist,image,claims}.py,
ui/jobs.py (start_verify), ui/app.py (202 verify route, v2 summary),
ui/templates/index.html + ui/static/app.js (verify for live drafts, checks
and issues display, goal summary separate), tests/test_verification.py;
stale assertions updated (v1 report shape, live verify 501 to 202/400).
Tests: 164 passed (145 pre-existing + 19 new),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.
Limitations: overall "passed" is impossible until step 2 (image/claims
not_run, checklist inconclusive); measured-number matching covers V/A
units only; Continue after failed/inconclusive verification waits for
Milestone 6.
Next: Milestone 5, step 2 (model-based checks).

2026-10-31: milestone 5, step 2 (model-based checks) implemented.
No network calls; fake-model tests only (client.respond always patched;
settings auto-loads .env so unpatched calls would reach the live API).
Files: verification/graph_compare.py (blind-vs-agent comparison with node
renaming, SI values, polarity, capped search), verify_image.py (blind
reading with role verifier, image-only input, blind_reading.json cache),
verify_claims.py (judge over task/report/evidence/sims/graphs/image),
verify_checklist.py (pass-through; coverage judged by claims),
verification/service.py (activity phases, per-call usage into the record
and usage_total), agent/loop.py (investigating activity per turn),
tests/test_verification.py (+22 tests); stale assertions updated
(checklist pass, image/claims inconclusive-unconfigured).
Tests: 190 passed (168 pre-existing + 22 new),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.
Limitations: blind comparison is structural only (no tolerance for
equivalent topologies beyond renaming); judge quality unverified against
the live VERIFIER_MODEL; Continue after failed/inconclusive verification
waits for Milestone 6.
Next: Milestone 6, feedback and tested alternatives.

2026-10-31: Milestone 5 complete. Report v2, deterministic checks, blind
image reading and claims judge all done and tested; test network guard
hardened (import-time ban + dedicated test); UI honesty fixes (banner by
status, versioned graph title with selector defaulting to the original,
outdated starter/sim notes removed).

2026-10-31: First live verification: D01 (dev). New investigation with
report v2 in 10 of 15 turns (checklist, inspect_image, evidence, original
graph v1, op sim 4.0 V, alternative A1 graph v2 with R1 = 5 kOhm, op sim
6.0 V, submit_report). Report: original not_met, A1 met. Verify result:
overall passed, all five checks pass (structure, simulation, checklist,
blind image reading with muse-wonder-1.0, claims judge). One development
case; not an evaluation score. "Verified" means supported by evidence and
simulation, not hardware-tested.
Next: Milestone 6, feedback and tested alternatives.

2026-10-31: milestone 6, step 1 (feedback loop + test_alternative +
selection) implemented. No network calls; fake-model and stubbed-sim
tests only.
Files: agent_kit/tools/test_alternative.py (8th definition; value/model
edits saved via the shared update_graph path, both versions simulated and
compared), agent/loop.py (resume from verification_failed/inconclusive,
verification_feedback from the record only), verification/service.py
(previous_verification_id + changes on re-verification),
agent_kit/tools/update_graph.py (shared save_graph_version; new agent/user
versions mark report and verification stale), ui/app.py (correction-count
gate with needs_human_review, design selection), ui/static/app.js +
ui/templates/index.html (continue for failed/inconclusive, correction
round line, selection options with goal status), agent/system_instruction.md
(feedback rules), tests/test_feedback.py; stale assertions updated (8
tools, selected default).
Tests: 211 passed (194 pre-existing + 17 new),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.
Limitations: test_alternative covers value/model edits only (topology via
update_graph); comparison reduces each probe to one representative number
(op value, dc/tran final, ac first magnitude); exports stay disabled.
Next: Milestone 6, step 2 (TBD by owner) or Milestone 7 UI.

2026-10-31: Second live run: D04 (dev) AC low-pass, LF gain 0.909, f-3dB
about 1751 Hz analytic vs 1750 Hz ngspice, verification passed, 9 turns;
one development case, not an evaluation score. Two fixes from this run:
busy UI feedback (buttons disable while a job runs, working line from
activity, errors near the buttons, "Verifying…" badge) and goal_status
guidance for explanation-only tasks (agent instruction + claims judge
rule: "met" with no stated target is a disagreement).

2026-10-31: Third live run: D10 (dev): agent asked for the smudged C1 value
twice, used 100 nF, cutoff about 1751 Hz (ngspice 1750.6 Hz). Round 1 claims
judge correctly caught a finding citing only image evidence for the
user-supplied value; the agent fixed it in r2 (feedback recovery worked).
Image check falsely failed all rounds because of the graph_compare origin
bug, now fixed. About 303k tokens over 27 turns; one development case, not
an evaluation score. Fixes: graph_compare ignores only undrawn parts
(assumed; user_supplied sources), compares user-valued drawn parts by type
and connections with the value skipped as a note when the reading is null
and user_answer evidence is cited; origin clarified in the agent
instruction and graph schema; repeated issues marked "REPEATED from
previous round" in feedback and the UI; Verify allowed again from
needs_human_review when the report is unchanged (no correction round).

2026-10-31: Milestone 6 complete. Feedback continuation with correction
rounds, test_alternative tool, re-verification linkage, design selection,
repeated-issue markers and re-verify from human review are all done and
tested; the UI now shows each verification check's notes.

2026-10-31: D10 re-verified after the graph_compare fix: overall passed,
all five checks pass, blind reading reused (only the claims judge was
called). Feedback recovery confirmed live in D10 round 1 (claims judge
flagged a C1 value finding citing only image evidence; the agent cited
the user answer in r2). test_alternative is tested offline only; no live
run used it yet (planned during Milestone 8 runs, e.g. D07).

Development runs so far: D01 verified, D04 verified, D10 verified after
verifier fix. Three development cases; not an evaluation score.
Next: Milestone 7, complete user experience.

2026-11-01: milestone 7, step 1 (investigation page redesign) implemented.
No network calls; fake-model and static-content tests only.
Files: ui/app.py (POST /api/cases accepts start=1: with a task it starts
the investigate job and returns 202; without a task it returns
needs_input with no job; old two-step behaviour unchanged),
ui/static/style.css (rewritten: neutral :root tokens, dark theme via
[data-theme="dark"], prefers-color-scheme default, Light/Dark/System
toggle persisted in localStorage, system font stack, 1100 px max width,
single column below 800 px, 40 px buttons, visible focus),
ui/templates/index.html (header with nav + theme toggle, New
investigation card with drag-and-drop zone, one Investigate button,
numbered sections 1-5 with Downloads disabled for Milestone 8, usage
card, collapsed Technical details, saved list with demo toggle),
ui/static/app.js (live status line from activity/turns/job_active with
Muse Spark/Muse Wonder names, Model usage for this case card, demo
filter, dropzone validation; textContent only, no innerHTML),
tests/test_ui_step1.py.
Tests: 235 offline tests pass (226 pre-existing + 9 new),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0;
node --check on app.js clean; status-line output verified in node
("Muse Spark is investigating · turn 6 of 15 · last turn 2,140 tokens",
"Muse Wonder is verifying · blind image reading").
Limitations: no drawn schematics, plots, or side-by-side view (step 2);
no voice input (step 3, transcription model still unknown); totals need
usage_total (older cases without it show no card); dropzone validates
type/size client-side, server still re-validates.
Next: Milestone 7, step 2 (schematic drawing, plots, side-by-side view).

2026-11-01: milestone 7, step 2 (schematic, plots, side-by-side)
implemented. No network calls; crafted artifacts and stub-DOM checks.
Files: ui/app.py (GET graphs/<version>, GET simulations/<sim_id> with
shared first/last + per-bucket min/max downsampling to 2000 points, AC
magnitude/phase in degrees, normalized scale name/unit, strict response
keys), handbook/CONTRACTS.md (new routes), ui/static/schematic.js (new:
SVG from graph JSON only, BFS node order, ground rail, top line + arc
stacking, vertical drops, dashed stubs with "?", assumed/user/changed
tags, caption, unplaced list), ui/static/plots.js (new: inline SVG
charts, probe checkboxes, AC phase toggle, -3 dB marker, op table,
solid/dashed overlay with legend), ui/templates/index.html ("Compare
designs" section, plot selector; placeholder removed),
ui/static/app.js (loadPlot, renderCompare, diffGraphs, key
measurements), ui/static/style.css (compare grid, SVG/legend classes),
tests/test_ui_step2.py; one stale assertion in tests/test_jobs.py
updated (placeholder text -> new plot/compare markers).
Tests: 249 offline tests pass (235 pre-existing + 14 new),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0;
node --check clean on all three scripts; 52 stub-DOM checks pass on
the real schematic.js/plots.js (captions, tags, toggles, overlay).
Limitations: layout suits small circuits (wide drawings shrink to fit);
overlay needs the same analysis type completed on both sides and shared
probe names; mixed-unit charts share one axis with units in the legend;
phase toggle switches the view (no dual axis); schematic is a new
layout, never a copy of the photo.
Next: Milestone 7, step 3 (voice input).

2026-11-01: milestone 7, step 3 (voice, usage, fixes) implemented.
No network calls; mocked session, crafted WAV, stub-DOM checks.
Files: agent_kit/client.py (transcribe + parse_transcript with
UNCONFIRMED candidate shapes, sanitized reply to
runtime/last_transcribe_response.json), ui/app.py (POST /api/transcribe
WAV validation 10 MB/120 s PCM 16-bit mono, image_name sanitizer,
"Analyze circuit" wording), agent_kit/progress.py
(record_model_call hook, image_name in list rows), agent/loop.py and
verification/service.py (usage_by_model/model_calls recording),
ui/templates/index.html (mic button, main-view Simulation results,
Model calls table, usage table), ui/static/app.js (recording to WAV
24 kHz, status line with tokens/seconds, history file names),
ui/static/style.css (mic/history styles), .env.example
(TRANSCRIBE_MODEL=muse-voice-transcribe-1.0), tests/test_ui_step3.py
(34 tests); stale assertions updated in tests/test_client.py
(transcribe implemented) and tests/test_ui_step1.py (status/usage text).
Tests: 284 offline tests pass (251 pre-existing incl. updates + 33 net
new... see note), `.\.venv\Scripts\python.exe -m unittest discover -s
tests` exit 0; node --check clean; 18 stub-DOM checks pass on the real
app.js (status formats, tables, history, full voice flow incl. a WAV
file validated by Python wave: mono 16-bit 24 kHz, samples correct).
Note: 34 added, 1 removed = 284 total.
Limitations: transcription reply shape UNCONFIRMED (no live call made);
usage_by_model/model_calls missing on older cases (UI falls back to
turns, without old verification calls); per-model time in m:ss; no
sidebar/delete yet (improvements branch).
Next: Milestone 8 (downloads) or the improvements branch.

2026-11-01: milestone 7, step 4 (realtime voice, labels) implemented.
No network in tests; stub sockets only. Upload reply CONFIRMED from the
owner's live reply (tests/fixtures/live_transcribe_response.json).
Files: agent_kit/voice_stream.py (new: realtime URL/handshake,
VoiceStream open/send/read/end/close, relay_voice_stream with reader
thread, 120 s / 16 KB limits, upstream always closed), ui/app.py
(flask-sock /api/transcribe/stream, loopback host + Origin check),
requirements.txt (flask-sock, websockets), ui/static/pcm-worklet.js
(new: mono mix, 24 kHz resample, Int16 3840-byte chunks),
ui/static/app.js (streaming voice with partial line, finals into the
task box, upload fallback, Muse Voice labels), ui/templates/index.html
(partial/note lines), ui/static/style.css (pulse dot, off under
prefers-reduced-motion), tests/test_voice_stream.py (27 tests);
stale 'Transcribing…' marker updated to 'Muse Voice transcribing…'.
Tests: 311 offline tests pass (284 + 27),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0;
node --check clean; 23 stub-DOM checks on the real app.js (labels,
dot, streaming flow incl. fallback) and 6 worklet DSP checks pass
(48 kHz stereo -> mono 24 kHz Int16, sample values exact).
Limitations: no real upstream socket opened yet (contract CONFIRMED
from the dashboard example only; sandbox forbids listen(), so even the
localhost relay smoke test could not run); WS route needs a
WebSocket-capable server (standard launcher works via simple-websocket
werkzeug mode); unconfirmed partials never enter the task box.
Next: live voice test with the owner, then Milestone 8 (downloads) or
the improvements branch.

2026-11-01: milestone 7, step 4 follow-up (in-box live words)
implemented. No network calls; no server changes. Streamed words now
render inside the task box in muted grey through a mirror overlay
instead of a separate partial line.
Files: ui/templates/index.html (task-mirror div, partial line removed),
ui/static/style.css (overlay styles, muted live colour, read-only
overlay mode), ui/static/app.js (base/finals/partial state, show /
render / commit helpers, scroll sync, focus at end, error keeps
finals, textContent only), tests/test_voice_stream.py (overlay markers,
negative voice-partial checks).
Tests: 311 offline tests pass (markers updated, no new tests),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0;
node --check clean on app.js.
Limitations: exact overlay/textarea pixel parity not verified in a
browser yet; live upstream test still pending.
Next: live voice test with the owner, then Milestone 8 (downloads) or
the improvements branch.
2026-11-01: Milestone 7 complete (final dashboard step). No network calls.
Single light theme dashboard with sidebar and tabs, How it works dialogs,
one-click "Analyze circuit", live model labels (Muse Spark analyzing /
Muse Wonder verifying / Muse Voice transcribing), per-call and per-model
usage, schematic drawn from the graph, real ngspice plots, original vs
proposal comparison, image names, status chips, delete cases, voice input
(upload reply CONFIRMED by live test; real-time streaming live-tested by
the owner on 2026-11-01 with grey live text inside the task box).
Files: ui/templates/index.html (topbar, sidebar, header card, six tabs,
image + How-it-works dialogs), ui/static/style.css (light theme only,
no selector), ui/static/app.js (tabs, chips, filters, dialogs, delete),
ui/app.py (DELETE /api/cases/<id>, verification_history in public_case),
agent_kit/progress.py (delete_case), tests/test_ui_dashboard.py (16 new);
stale theme/layout assertions updated in tests/test_ui_step1.py and
tests/test_ui_step3.py; README demo path updated.
Tests: 327 offline tests pass (311 + 16 new),
.\.venv\Scripts\python.exe -m unittest discover -s tests exit 0;
node --check clean on all four scripts.
Limitations: dashboard seen only in static checks, not yet in a browser;
resizing from narrow to wide keeps a closed sidebar closed until toggled.
Next: Milestone 8, evaluation and submission (token-use reduction first, then
exports, evaluation runner/scorer, held-out run, README and demo).
2026-11-01: Milestone 7 owner follow-up (combined overview, usage rebuild).
No network calls; no agent/tool/verification/simulation changes. The main
case card now shows a five-step overview and the detail tabs (Report by
default) hold the rest; Agent activity merged into one model-calls table
with results. GET /api/cases/<id> backfills usage books read-only from
turns and saved verification records ("from saved verification records";
"Other / not itemized" covers any gap; every call has a result).
Files: ui/app.py (_backfill_usage_books), ui/templates/index.html,
ui/static/app.js (renderSteps, merged table), ui/static/style.css
(.step), tests/test_ui_dashboard.py (6 new); stale Overview/downloads
markers updated. Tests: 336 offline tests pass (330 + 6),
.\.venv\Scripts\python.exe -m unittest discover -s tests exit 0;
node --check clean on app.js.
Next: Milestone 8, evaluation and submission (token-use reduction first).
2026-11-01: Milestone 7 complete. Light dashboard (25/75 sidebar, combined
overview card with five step summaries, detail tabs Report/Verification/
Compare & simulate/Model usage/Technical), How it works dialogs, one-click
"Analyze circuit", live model labels (Muse Spark analyzing / Muse Wonder
verifying / Muse Voice transcribing), merged per-call usage incl. rebuilt
older Wonder calls and Muse Voice calls, per-model totals, schematic from
the graph, real ngspice plots, original vs proposal comparison, image
names, status chips, delete cases, voice input (upload reply CONFIRMED;
real-time streaming live-tested 2026-11-01, grey live text in the task
box). Final fixes: rebuilt calls inserted after their report's submit
turn; transcription records attached to new cases (once each, 24 h
expiry, stale pruned at start). Tests: 343 offline tests pass,
.\.venv\Scripts\python.exe -m unittest discover -s tests exit 0;
node --check clean on all four scripts.
Next: Milestone 8, evaluation and submission (token-use reduction first, then
exports, evaluation runner/scorer, held-out run, README and demo).
2026-11-01: Milestone 8 step 1 (context trimming) implemented. No network calls;
no verification/simulation/evaluation changes. inspect_image reader usage
is now recorded in the case books (purpose "inspect_image reading";
skipped on cache reuse). Agent requests re-send a trimmed conversation
copy: first message, all user messages, all calls and the last 6 turns
stay full, plus the latest submit/checklist/clarification output; older
outputs become a short summary plus evidence/sim/graph/question ids
(conversation.json on disk stays complete; AGENT_TRIM_CONTEXT=false
disables; AGENT_KEEP_FULL_TURNS=0 trims everything older than the current
turn). Turns record input_items and trimmed. live_probe gained
--previous-response (output-only + previous_response_id vs full history,
UNCONFIRMED; AGENT_USE_PREVIOUS_RESPONSE=false; loop does not use it).
Files: agent/loop.py, agent_kit/settings.py, agent_kit/tools/inspect_image.py,
scripts/live_probe.py, .env.example, tests/test_context_trim.py (19 new);
fake usage added to tests/test_inspect_image.py.
Tests: 362 offline tests pass (343 + 19),
.\.venv\Scripts\python.exe -m unittest discover -s tests exit 0.
Limitations: token savings unmeasured until a live run; trimmed ids cover
evidence/sim/graph/question keys only; previous_response unprobed.
Next: owner runs the previous-response probe; milestone 8 step 2 exports.
2026-11-01: Milestone 8 step 2 (exports for the selected design)
implemented. No network calls; no agent/tool/verification/simulation
changes. exports/package.py resolves case["selected"] to its immutable
graph version plus cited completed non-stale sims and builds honest
status lines (design, version + sha, report, verification, goal,
assumptions, date, aid-only line). Schematic PDF (reportlab, A4
landscape) mirrors the browser layout rule via exports/schematic_layout.py
pure-data port. Parts CSV (E24 resistors / E12 capacitors, suggestions
marked confirm; ratings only from the version's op sim). Simulation ZIP
(README with ngspice -b, per-sim netlist/result/samples/log folders,
graph/report/verification JSON, sha256 manifest; our model cards only).
Routes GET /api/cases/<id>/export/schematic.pdf|parts.csv|simulation.zip|
all.zip, safe filenames draw2verify_<stem>_<design>_v<N>_<kind>.<ext>;
400 when no report. UI download buttons enabled when a report exists,
plus "Download selected design" with a "Downloads for:" label. Probe
recorded: previous_response_id CONFIRMED, no input-token saving, stays
disabled.
Files: exports/package.py, exports/schematic_layout.py,
exports/schematic_pdf.py, exports/parts_csv.py, exports/sim_zip.py,
ui/app.py, ui/templates/index.html, ui/static/app.js, requirements.txt
(reportlab>=4,<5), tests/test_exports.py (15 new).
Tests: 378 offline tests pass,
.\.venv\Scripts\python.exe -m unittest discover -s tests exit 0;
node --check clean on app.js.
Limitations: PDF layout mirrors the browser rule (no manual placement);
CSV ratings need an op sim of the selected version; ZIP embeds stored or
regenerated netlists only.
Next: milestone 8 evaluation runner/scorer, held-out run, README, demo.
2026-11-01: Milestone 8 step 3 (evaluation runner, no scoring) plus
export polish implemented. No network calls; no agent/tool/verification/
simulation changes (one ToolContext docstring reworded so the isolation
test scans cleanly). evaluation/runner.py: seed manifest + images only,
sha256 integrity per image, live case per seed (upload-identical image
via shared agent_kit/images.py), run_agent then verify_case with
verification_feedback + resume_run up to MAX_CORRECTION_RESUBMISSIONS;
clarification stops cleanly, paused/failed/API errors are operational
failures, the token limit stops before the next case, resume skips finished
records, heldout refuses dirty trees unless --allow-dirty (frozen false).
Per-case records plus frozen graph/reports/verification copies under
evaluation/results/<run_id>/; run.json holds split, git state, prompt
hashes, model ids, limits, token limit and tokens (no secrets). CLI:
python -m evaluation.runner --split dev|heldout [--cases ...]
[--max-cases N] [--max-tokens N] [--resume RUN_ID] [--allow-dirty].
UI: split/case-ids/max-tokens form, background worker (one at a time, 409
while busy), progress line, runs list with frozen labels, per-case table
with thumbnails; "Not scored yet". Polish: parts_csv uses ideal-source
node voltages (noted); schematic_pdf fills the page and moves source
labels beside the symbol; sim_zip strips the README version line.
Files: evaluation/runner.py, agent_kit/images.py, ui/app.py, ui/jobs.py,
ui/templates/index.html, ui/static/app.js, exports/parts_csv.py,
exports/schematic_pdf.py, exports/sim_zip.py, tests/
test_evaluation_runner.py (30 new), tests/test_exports.py (7 new),
tests/test_scaffold.py (eval routes).
Tests: 415 offline tests pass,
.\.venv\Scripts\python.exe -m unittest discover -s tests exit 0;
node --check clean on app.js.
Limitations: no scorer yet (no scores anywhere); runner is synchronous
one-case-at-a-time; heldout needs a clean tree; source-label move is
PDF-only (browser unchanged).
Next: milestone 8 scorer, held-out run, README, demo.
2026-11-01: Milestone 8 step 4 (post-run scorer, results view)
implemented. No network calls; runner/agent/tools/verification/prompts
untouched. evaluation/scorer.py + CLI (python -m evaluation.scorer
RUN_ID) refuse unfinished runs, check each reference's image sha256
against the manifest hash, and score six dimensions per case:
components (type/value/connection pairing, ids may differ, LED polarity
ordered, null stays null), connectivity (net equivalence under renaming
with OUT/supply/ground anchors pinned), numerical (cited sims only:
dc/ac/transient/conditional-LED/variant numbers under the reference's
own tolerances), behaviour (expected findings, required clarifications,
forbidden claims, variant proposals via numbers + keywords), verification
(wrongly accepted = verified but materially wrong), recovery (initial vs
final across correction rounds). Special cases are data-driven from
reference fields (partial graphs, null endpoints/values, conditional LED
models, asking allowed); no hard-coded answers. Non-deterministic items
become needs-review. Output scores.json + scores.md with per-dimension
n/N per category, both wrongly-accepted ratios, separate failure counts,
frozen flag and hashes; empty runs get no score. UI: Score-this-run
button runs the scorer as a separate process (only when idle), then
shows the summary table, breakdowns and per-case reasons; non-frozen
runs labelled "Not frozen: development numbers only"; reference content
never shown before scoring.
Files: evaluation/scorer.py, ui/app.py, ui/templates/index.html,
ui/static/app.js, tests/test_scorer.py (39 new, synthetic references
only).
Tests: 454 offline tests pass,
.\.venv\Scripts\python.exe -m unittest discover -s tests exit 0;
node --check clean on app.js.
Limitations: initial graphs and sims come from the live case dir when
the frozen copies lack them (deleted cases score needs-review there);
prose-heavy findings often need review; variant numbers need cited
alternative sims; scorer untested against real held-out runs (no live
run yet).
Next: milestone 8 held-out run, README, demo.
2026-11-01: Milestone 8 step 5 (cached input tokens; trimming off by
default) implemented, revised per owner decision: no money wording
anywhere. No API requests; no agent/tool/verification/
prompt/runner/scorer logic changes. Finding: the Meta API caches
repeated input (live D10 run: 80-95% of each turn's input reported as
cached_tokens from turn 4 on, e.g. turn 21: 16,241 of 16,539), and
trimming rewrites aging outputs, changing the conversation prefix and
defeating that cache. AGENT_TRIM_CONTEXT now defaults to false
(documented in settings + .env.example as keeping the conversation
prefix stable so the API's input caching works; option and tests kept).
Usage books record cached_input_tokens everywhere (record_model_call,
transcription attach incl. unknown-None rows); new agent_kit/usage.py
reads it from input_tokens_details (the old money-estimate module is deleted). UI
(Model usage tab, overview summary, evaluation page with run totals)
shows cached tokens next to input tokens. Runner option renamed
--token-budget to --max-tokens (record field token_limit; "not run
(token limit reached)"); UI says "turn limit" ("Paused: turn limit
reached"). Internal names (MAX_AGENT_TURNS, case budget key,
turn_budget reason, not_run_budget outcome) unchanged.
Files: agent_kit/usage.py, agent_kit/settings.py, agent_kit/progress.py,
agent_kit/transcriptions.py, ui/app.py, ui/templates/index.html,
ui/static/app.js, evaluation/runner.py, .env.example,
tests/test_cached_tokens.py (5 new), tests/test_evaluation_runner.py
(TokenLimitTests, 3 new), tests/test_context_trim.py (trim default).
Tests: 462 offline tests pass,
.\.venv\Scripts\python.exe -m unittest discover -s tests exit 0;
node --check clean on app.js.
Limitations: old tallies predate cached tracking (shown as unknown
where unrecoverable); token-use effect of trim-off unmeasured until
the next run.
Next: milestone 8 held-out run, README, demo.

2026-11-01: Milestone 8 development trial run fixes implemented. No API
requests in tests (ngspice integration tests run locally). Trial run
dev-20261101-151649-18004fb2 (D02, D07, D09): D02 fully ok, D09 asked its
clarification, D07 wrongly accepted. Findings in D07 (illustrative red-LED
model, estimate LED current, test removing only RL): the agent simulated the
LED with 1N4148 because it is never told the allowlist; r1's derived LED
currents failed unmatched_number because sims reported no device currents, so
r3 dropped every number and said "LED current equal to the supply magnitude"
(dimensional error) yet passed the claims judge; the runner copied only the
latest graph (v8, the RL-removed alternative), leaving v7 to the live-case
fallback; the reference uses type "diode" for LED1 while the agent uses "led".
Fixes: (1) run_simulation/update_graph descriptions and the agent instructions
carry the allowlist generated from simulation/models.py, with the LED-vs-diode
rule; (3) the agent instruction keeps requested numbers instead of dropping
them. (2) op/dc/tran sims report I(<id>) for every two-terminal device
(resistors from node voltages, diode/led/capacitor/inductor from ngspice
device vectors saved via the .control save list, direction nodes[0] to
nodes[1]) in measurements, samples, plots and the physics cross-check
(resistor/inductor branch currents solved independently); ngspice rejects
@-references in write, so the .control block now uses save plus a bare write,
and probe collection also matches the operating-point scale by name.
(4) the claims judge requires numbers with units for estimate tasks and flags
dimensional errors. (5) "independent check not applicable" is one note per
sim, not repeated issues. (6) the runner copies every graph version cited by
the initial/final reports plus the latest and records original/alternative
roles in case record report_graphs; run.json prompt_hashes also freezes
simulation/models.py. (7) the scorer pairs led with diode (polarity still
enforced), scores the report's original version, and matches remove-style
variants with conditional_dc blocks guarded by the declared-model rule.
(8) the trial run was re-scored (no new API calls): D07 components/
connectivity/recovery now pass, numerical stays needs-review (conditional
model and variant consistency need a human), behaviour notes all variants
proposed; scores.md carries "scored with runner v1 (alternative-only graph
copy)". Observation (unchanged): the verification dimension still counts a
skipped required clarification as wrongly accepted even when behaviour accepts
explicitly conditional alternatives; left for the owner to decide.
Files: simulation/models.py, agent_kit/tools/schemas.py, agent/loop.py,
agent/system_instruction.md, simulation/netlist.py, simulation/physics.py,
agent_kit/tools/run_simulation.py, verification/verify_claims.py,
verification/verify_simulation.py, evaluation/runner.py,
evaluation/scorer.py, handbook/CONTRACTS.md,
tests/test_simulation_ngspice.py (2 new, 2 extended),
tests/test_simulation.py (3 new, 2 extended), tests/test_tools.py (1 new),
tests/test_verification.py (3 new), tests/test_evaluation_runner.py (1 new),
tests/test_scorer.py (4 new), tests/test_loop.py (instructions assertion
updated for the appended allowlist).
Tests: 476 offline tests pass (462 + 14),
.\.venv\Scripts\python.exe -m unittest discover -s tests exit 0.
Limitations: no new live run yet, so the agent/judge instruction changes are
untested against the model; old sims lack device currents (reuse returns them
as stored); D07's frozen v7 still comes from the live case until the next run.
Next: milestone 8 held-out run, README, demo.

2026-11-01: Milestone 8 scorer fixes from the D07 re-run implemented. No
API requests; no agent, verifier or runner behaviour changes. Re-run
dev-20261101-161446-c33a5266 (D07 only): the answer is correct
(LED_RED_GENERIC declared in summary, findings and assumptions; LED about
8.48 mA with RL and 9.33 mA without, matching the cited sims; model
dependence stated; no rating claimed), but the scorer reported "wrongly
accepted" (numerical needs-review, required clarification not asked).
Fixes, all in evaluation/scorer.py plus two runner record fields: (1) the
report's own illustrative model now counts as declared when the summary,
findings or assumptions name the graph's model or use
illustrative/stand-in model wording, or when the scored graph carries a
model and the report states model dependence; reported measured numbers
are then checked against the cited sims' measurements within 2% instead
of needs-review (calculated derivations such as deltas stay out of scope:
not deterministically re-derivable). (2) a required clarification whose
item says conditional answers are allowed is satisfied by an explicitly
declared illustrative/conditional basis with no failed forbidden claim;
the wrongly-accepted decision follows the behaviour details, so a handled
clarification is no longer flagged as skipped (per
seed_docs/EVALUATION_CONTRACT.md: focused question or explicitly
conditional alternatives). (3) case records carry original_graph_version
and alternative_graph_versions from the final report; the scorer prefers
them and falls back to the final report when absent. Both dev runs
re-scored offline: re-run D07 is components/connectivity/numerical/
verification pass with behaviour needs-review on prose gaps only (0/1
wrongly accepted); the earlier run keeps its runner-v1 note and its D07
moves to needs-review (r3 declares 1N4148 but states no measured numbers,
clarification now handled).
Files: evaluation/scorer.py, evaluation/runner.py, tests/test_scorer.py
(5 new), tests/test_evaluation_runner.py (version-field asserts),
handbook/CONTRACTS.md.
Tests: 481 offline tests pass (476 + 5),
.\.venv\Scripts\python.exe -m unittest discover -s tests exit 0.
Limitations: behaviour prose matching stays keyword-based (needs-review on
wording gaps); calculated findings are not re-derived; old records without
the version fields rely on report fallback.
Next: milestone 8 held-out run, README, demo.

2026-11-01: Milestone 8 scorer strictness fixes implemented. No API
requests; scorer only (no agent, verifier or runner changes). The earlier
D07 run was too lenient: r3 gave no numbers although the task asks to
"estimate DC LED current" (numerical needs-review), and it simulated the
red LED with 1N4148 (unjudged). New deterministic rules, both material
(wrongly accepted if verified): (1) requested quantity missing — when the
task or reference asks for a numerical result (reference measurement
units, dimensions of numbers in expected findings with unitless/ratio
atoms excluded, or task estimate/calculate/find/determine/compute/measure
verbs with a quantity word) and the report's measured findings state no
number with units for a requested dimension, numerical fails with
"requested quantity not given"; applies in the declared-model path, so
undeclared numberless reports stay needs-review. (2) model class mismatch
— an agent type-led component, or a component paired to a reference LED
(reference type led or diode with an LED* id), carrying a non-LED model
(not LED*-named) fails behaviour with "LED modelled with a non-LED
device model"; null models cannot be judged and plain diodes with diode
models are fine. Task text is threaded from the seed manifest through
score_run into score_case for verb detection. Both dev runs re-scored
offline: earlier D07 is now numerical/behaviour/verification fail and
wrongly accepted (D02/D09 unchanged; runner-v1 note kept); re-run D07
unchanged (numerical/verification pass, behaviour needs-review on prose
only). Needs-review remains for prose wording, undeclared models, and
uncheckable cases (no sims, unusable reference numbers).
Files: evaluation/scorer.py, tests/test_scorer.py (4 new:
requested-missing fail across all three triggers, task quantity words,
LED-with-diode-model fail for led+diode agent types, LED-model and
plain-diode pass), handbook/CONTRACTS.md.
Tests: 485 offline tests pass (481 + 4),
.\.venv\Scripts\python.exe -m unittest discover -s tests exit 0.
Limitations: calculated derivations still not re-derived; power units (W)
not parseable so never requested; behaviour prose matching stays
keyword-based.
Next: milestone 8 held-out run, README, demo.

2026-11-01: Milestone 8 scorer false-failure fixes implemented. No API
requests; scorer only. Dev run dev-20261101-173150-423cde74 (D03, D05,
D06, D08): agent answers correct in all 4 cases, but the scorer failed
D05 (reference kind ac carries a dc block of operating-point trivia;
"no completed cited op simulation" failed a case whose task asks only
for AC gains) and D08 (forbidden LED-model item failed on keyword
co-occurrence in careful negated prose: "generic stand-ins, not
datasheet models"). Fixes, all in evaluation/scorer.py: (1) numerical
scores only the reference_results blocks for the requested analyses —
analysis_kind selects dc/ac/transient, else the task text is scanned
for analysis markers (AC/Hz/Bode/frequency, transient/step/ms/ns, DC);
other blocks are recorded not applicable with a note, and the
conditional LED example stays orthogonal (always scored when present),
per "compare requested measurements only". (2) forbidden items fail
only on affirmative patterns (is/are/was/were safe except "safe to
assume", validated, verified/rating and rating-is-verified, within
[its] rating, rated for, prove(s/d) the image, confirm(s/ed) the
drawing) sharing item keywords with no negation word (not, no,
cannot, can't, without, isn't, aren't, never, unknown, unverified)
in the same sentence; keyword co-occurrence alone is now needs-review
with its own message, and only fail counts toward wrongly accepted
(no verification change needed). All three dev runs re-scored
offline: D05 numerical pass (ac, dc not applicable), D08 behaviour
review with clarification handled and verification pass, neither
wrongly accepted; D03/D06 unchanged; earlier D07 stays wrongly
accepted (missing requested numbers, non-LED model) with its
runner-v1 note; re-run D07 unchanged.
Files: evaluation/scorer.py, tests/test_scorer.py (4 new:
unrequested dc ignored incl. kind-absent task inference, negated
forbidden sentence review, affirmative safety fail, negated
safe-to-assume not fail), handbook/CONTRACTS.md.
Tests: 489 offline tests pass (485 + 4),
.\.venv\Scripts\python.exe -m unittest discover -s tests exit 0.
Limitations: analysis inference is keyword-based (all real references
carry analysis_kind); behaviour prose matching stays keyword-based.
Next: milestone 8 held-out run, README, demo.

2026-11-02: Records only (no code changes, no API calls). Answer-key
author review, stopped held-out run, and Git history rewrite noted.
A held-out run (heldout-20261102-052822-fb55d20d) was stopped by the
owner after starting, for an administrative reason (correcting the Git
author name). Its partial results were deleted unread and never scored.
Git history rewritten with git filter-repo to replace the local author
name 'KaiLoonLow01' with 'Abdur Rahman Eshan' (same email, dates,
messages and content; commit IDs changed). Development run records
refer to pre-rewrite commit IDs.
Answer keys marked human_approved (author review, 2026-10-31): all 30
reference files (ground_truth/dev/D01-D10, ground_truth/heldout/E01-E20)
now carry "reviewed_by": "Abdur Rahman Eshan (project author)",
"reviewed_at": "2026-10-31", "human_approved": true; answer content
untouched (metadata-only rewrite via a small load-and-dump script
preserving key order and 2-space JSON style; git diff: 30 files, 2
changed lines each, only reviewed_by/human_approved; reviewed_at already
2026-10-31). seed_docs provenance updated to "prepared with assistant
help; reviewed and approved by the project author (Abdur Rahman Eshan)
on 2026-10-31"; this is author review, not an independent third-party
review.
Tests: 489/489 offline tests pass,
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0;
`.\.venv\Scripts\python.exe seed_tools\validate_seeds.py` PASS (30
images, hashes, references).
Next: frozen held-out run done (see below).

2026-11-02: Milestone 8 frozen held-out run
heldout-20261102-064246-103d4017 finished. No code changes, no scorer or
reference changes. 20 cases, 18 scored; operational failures E14 (model
reply cut off: "Model response incomplete: max_output_tokens" on the
first analyze stage) and E17 (paused api_error after losing the API
connection during a Wi-Fi drop, no completed turn). Run frozen:true,
tree clean, commit e002c941581230227ec5a876dfc2b0a4e51956dd.
Scores: components 16/16, connectivity 16/16, numerical 13/15,
behaviour 1/3 with 15 needs-review, verification 13/15, recovery 8/8;
wrongly accepted 2/15 accepted and 2/18 scored (E16, E20, LED
constant-2-V illustration vs declared LED_RED_GENERIC); not run 0.
E11 correct numbers but not accepted within 3 correction rounds
(conservative failure). Tokens used 3,636,166 (per-case usage_total
sums match). Full results: docs/EVALUATION_RESULTS.md.

2026-11-02: Milestone 8 operational re-run
heldout-20261102-075851-51a96165 (E14, E17 only) finished with the same
agent/verifier/simulation code and prompt hashes (only result files
added between commits e002c94 and 1eccd91; tree clean, frozen:true).
Both cases completed and verified: components/connectivity/numerical/
verification/recovery 2/2, behaviour 0/1 with 1 needs-review, wrongly
accepted 0/2. Combined with the main run: 20/20 cases scored.
Tokens used 716,297. Full results: docs/EVALUATION_RESULTS.md.
Pending: README and demo.

2026-11-02: Post-evaluation fix; not part of the frozen evaluation. E14
failed in the main held-out run because a model reply ended with status
incomplete (max_output_tokens). Agent turns now send an explicit
max_output_tokens (AGENT_MAX_OUTPUT_TOKENS, default 16000, in settings
and .env.example); a reply still incomplete for max_output_tokens is
retried once with double the limit before pausing, and the retry is
recorded in the turn record (output_retry). Prompts, tools, and
verification unchanged.
Files: agent/loop.py (_agent_respond helper, output_retry in turn
records), agent_kit/settings.py (agent_max_output_tokens),
.env.example (AGENT_MAX_OUTPUT_TOKENS), tests/test_loop.py (2 new).
Tests: 491 offline tests pass (489 + 2 new),
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.
Also documented in docs/EVALUATION_RESULTS.md and CHANGELOG.md.
Next: README and demo done (see below).

2026-11-02: Milestone 8 complete. Public README rewritten for judges
and new users (pitch, workflow diagram, models and roles, evaluation
summary with headline numbers and limitations, setup for Windows and
macOS/Linux, evaluation commands, structure, safety notes, exclusions,
license note, credits); docs/DEMO_SCRIPT.md added (3-minute plan with
exact clicks, say lines, and a network-failure backup); one sentence
removed from docs/EVALUATION_RESULTS.md, nothing else changed there.
No API calls, no code behaviour changes.
Files: README.md, docs/DEMO_SCRIPT.md, docs/EVALUATION_RESULTS.md
(one sentence), handbook/STATUS.md, CHANGELOG.md.
Tests: 491 offline tests pass,
`.\.venv\Scripts\python.exe -m unittest discover -s tests` exit 0.
Next: improvements branch for the owner's UI review.

