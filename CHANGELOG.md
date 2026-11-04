# Changelog

## 2026-11-04 — Step 103, history-rewrite note, remove duplicated example folder
On 4 Nov 2026 the Git history was rewritten once to rename one test function; commits from 4 Nov got new ids. The wider run's recorded commit 9361bcc4befedbf10c5dd220ef4601980d8fc267 is now ea73bf7be69b13779792047e22ff7d8c77da383c (same content). The held-out run commits e002c941 and 1eccd91f are unchanged.
The duplicated nested example folder examples/cases/4d5113b70ecc440d978d1e702086882f/4d5113b70ecc440d978d1e702086882f/ was removed. No test logic changed. Final count: 891/891 offline tests pass.

## 2026-11-04 — Step 101, user answers linked to components (added after the evaluation)
request_clarification accepts an optional component_ids list (validated against the latest graph); the ids travel through the pending question into the user_answer evidence record. The image check now also accepts an unreadable blind value when a user_answer record lists the component, and its fix hint names component_ids. No frozen result changed. Final count: 885/885 offline tests pass (8 new).

## 2026-11-04 — Step 96, scorer fix for unsupported cases, Limitations wording (added after the evaluation)
Scorer fix after the wider run: component values next to OUT are no longer counted as a voltage claim; the wider run was re-scored (not re-run); held-out and development scores are unchanged.
Wider W05 no longer fails on the "2" inside "2.2k"; its honest unsupported report now passes the numerical check. The Limitations dialog and README Known limitations open with the hackathon-prototype note, and the README Roadmap lists the four wider-scope items. No frozen result changed. Final count: 875/875 offline tests pass (5 new).

## 2026-11-04 — Step 95, verifier accepts honest unsupported reports, W04 key hash (added after the evaluation)
An honest unsupported report now passes verification: structure and simulation run as before, the image check passes when the blind reading also sees an unsupported part, and the claims judge only checks that the report names an evidenced unsupported part and makes no numerical claim. An overall pass maps to a new "unsupported_confirmed" status (never "verified"); the UI shows a grey "Unsupported circuit (confirmed)" chip and a fixed scope line instead of agent capabilities text. The scorer is unchanged: "unsupported_confirmed" counts as not accepted, and W05 still passes when no OUT number is claimed. W04's answer-key image hash was updated to the retaken photo. Wider run wider-20261104-094810-71a339b6 predates this change: W05 reported unsupported correctly but the verifier failed it 4 times. No frozen result changed. Final count: 870/870 offline tests pass (15 new).

## 2026-11-04 — Step 94, evaluation polish, W04 photo retaken (added after the evaluation)
W04's photo was retaken on 4 Nov because the first photo was too unclear (R1 was misread); the circuit and values are unchanged.
Suite option shortened to "Wider scope — 5 extra cases"; the Evaluation
report boxes are now separate white cards. 855/855 offline tests pass (5 new).

## 2026-11-04 — Step 93, fewer questions, unsupported parts, eval auto-continue, compact report (added after the evaluation)
Agent: drawings with unsupported parts (transistor, MOSFET, op-amp, IC,
microcontroller, transformer, relay, logic gate) are reported as unsupported
without questions or estimates; the agent never asks about anything the
task already states, confirms several unclear values in one colon-led
question, and asks at most 2 questions per case (request_clarification:
300 characters, 3rd question refused). Evaluation page: answering a
question auto-verifies and auto-continues up to 3 rounds like the runner,
then refreshes Runs/Cases; the turn line reads "turn 7 of 15 in this
round · 22 in total"; the golden box and wider card are one compact
"Evaluation report". Wider run wider-20261104-082338-843d057a predates
these changes: W05 asked about transistor beta instead of reporting
unsupported, and W04 asked several one-by-one questions. No frozen
result changed. Final count: 850/850 offline tests pass (16 new).

## 2026-11-04 — Step 91, wider-scope suite W01–W05, TRY_IT.md, test rename (added after the evaluation)
New seeds/tasks/wider tasks plus manifest entries and reviewed
ground_truth/wider answer keys (Abdur Rahman Eshan, 2026-11-04) for 5
extra hand-drawn circuits: blue/white LED currents, a diode load, a
two-stage RC filter, and a transistor stage expected to be reported as
unsupported. Key numbers were checked with the offline solver before
writing. The runner accepts --split wider under the same clean-tree
freeze rule as held-out; the scorer supports the new "unsupported"
expectation (a verified report with a numerical OUT claim counts as
wrongly accepted). The Evaluation page offers the Wider scope suite
with its own result card; docs/TRY_IT.md lists ready-made cases for
judges. No frozen result changed. FINAL count: 834/834 offline tests pass (19 new).

## 2026-11-04 — Step 90, blue/white LEDs, diode DC check, Limitations (added after the evaluation)
No scoring, results, seeds, or examples changed; no network
calls in tests. New LED_BLUE_GENERIC (about 3.0 V at
20 mA) and LED_WHITE_GENERIC (about 3.1 V) models,
confirmed in ngspice within ±0.1 V. New Newton-Raphson
DC solver for resistor/source/diode circuits with the
same Shockley parameters (Vt matched to ngspice's true
0.025865); diode DC now goes through the independent
compare (rel 1e-3, abs 1e-6, full dc sweep; AC, transient,
non-convergence, and breakdown-region runs stay
not_applicable, never a pass). New Limitations button
and dialog in the app, mirrored in README Known
limitations; README Models and tools notes the 5 models
and the new cross-check. 815/815 offline tests pass (17 new).

## 2026-11-04 — Step 89, UI asset tests independent of Windows line endings (tests only)
No app code changed. Step75Page.asset() and page() now
normalise CRLF to LF, fixing the EVAL_DIMS end-anchored
regex on Windows checkouts (core.autocrlf); a repo-wide
search found no other UI file read combined with ^/$
regexes (the one direct schematic.js read feeds node,
not a regex). New tests prove the live helpers emit no
carriage returns and that a CRLF snippet fails the
EVAL_DIMS regex raw but matches after normalisation,
with _function() extraction intact. 798/798 offline
tests pass (2 new).

## 2026-11-04 — Step 88, overview crash, address bar, example visibility and dates (UI only)
Only ui/static/app.js, example loading in ui/app.py and
tests. Fixed the missing semicolon in renderSteps that
crashed the Overview tab on verified cases (new regex
regression test bans identifier-glued "$(" calls).
Renamed the sidebar history() to loadHistory() so it no
longer shadows window.history, and the address bar now
really tracks the open case. Example cases always show
in the sidebar, first under an "Examples" heading, even
with evaluation cases hidden. Installing examples keeps
the original created_at/updated_at from the shipped
case.json. 796/796 offline tests pass (7 new).

## 2026-11-04 — Step 87, judge-proof setup: env-independent tests, no-key message, real examples
No app-logic change to agent, verifier, simulation or
evaluation runner/scorer; no network calls in tests. (1)
Tests no longer depend on the user's .env: the circuit-
check runner test runs under patched env (plus a variant
with the flag set), and every suite that drives live
routes sets a fake MODEL_API_KEY. (2) Without a key,
live routes return 400 no_api_key with a friendly message
shown in the existing error lines (no case is created,
no failed case); a ConfigError inside a job pauses with
reason "config" instead of "unexpected error". (3) The
synthetic demo is gone (ui/demo.py, /api/demo, checkbox,
walkthrough link, DEMO labels); shipped example cases
(D01, D09) install into runtime on start, show an
EXAMPLE chip, are read-only (400 example_read_only) with
working tabs/plots/downloads, and open from the How
dialog; examples carry no secrets (scanned by test).
(4) The address bar tracks the open case (/?open=<id>)
and resets on New analysis. 789/789 offline tests pass
(22 new, 2 removed).

## 2026-11-04 — Step 86, judging cleanup: notes removed, Muse Code highlight, setup guide
Docs cleanup + README + preflight message text only; app
behaviour, agent, verifier, simulation, evaluation,
exports, evaluation/results and seeds untouched. Removed
internal working notes (docs/DEMO_SCRIPT.md, handbook/
drafts 00-06, MUSE_CODE_PROMPTS.md, STATUS.md, AGENTS.md,
objective.md); moved handbook/CONTRACTS.md to
docs/CONTRACTS.md and fixed every reference. README keeps
the full "Built during the hackathon" record (dates
extended to 4 Nov, dated build log now CHANGELOG.md only)
and gains "How Muse Code was used" plus a rewritten step-
by-step Setup (needs table, clone, venv, ngspice, .env,
preflight, 2-minute trial, no-key options,
troubleshooting). preflight.py ends with "Ready for live
analysis" or "Not ready yet: missing <names>" (names
only, never values). 769/769 offline tests pass (6 new, 1 removed).

## 2026-11-04 — Improvements branch: step 85, README app-run option + side-panel scrolling
README + CSS only; agent, verifier, simulation, runner,
scorer, routes and evaluation/results untouched; no API
calls in tests; no money wording. The evaluation side
panel keeps its sticky place on desktop and scrolls on
its own when taller than the window (thin scrollbar);
phones keep the stacked static layout. "Running the
evaluation" now leads with Option A (run from the app:
open /evaluation, pick a suite, optional case ids and
token limit, Run, automatic scoring, D09/E18/E19
question note) with a screenshot, followed by the
unchanged Option B command-line flow; both options share
the same runner and scorer. 764/764 offline tests pass
(5 new).

## 2026-11-04 — Improvements branch: step 84, evaluation feedback loop + plain wording
UI + docs only; agent, verifier, simulation, runner,
scorer, evaluation/results untouched; no API calls in
tests; textContent only. The finished-run top box now runs
the full loop after an answer: failed/inconclusive cases
show "Continue with feedback" (same /continue route as
Analysis, "Continuing…" busy guard, one POST),
draft_ready shows Verify result again, "Correction round
N of 3" appears under the row, needs_human_review shows
the chip and "Open full case →" only, and the muted
score-stays note is kept. Verification tab wording is
plain: check lines describe what each check does, four
known claim-issue kinds gain a plain line above the muted
technical text, and the two backend note wordings are
translated at render time. README highlights the
correction loop (3-round rule, D09 example, frozen
'Fixed after feedback' 8/8, correction.png); the demo
script gains an optional 15-second Correction-history
beat. 759/759 offline tests pass (11 new).

## 2026-11-03 — Improvements branch: step 83, simple questions + busy buttons
Added after the evaluation: request_clarification now
requires one short question (max 220 chars, at most two
"?") with 2-5 short options (max 60 chars each),
rejecting the rest with invalid_question; tool
description and system instruction updated the same
way; prompts otherwise unchanged, scoring rules
unchanged, runner and saved results untouched. UI
(textContent): bigger question font, option buttons
that fill + highlight, free-text placeholder, Answer
gated until a choice or text; busy Verify/Answer
buttons with spinner ("Verifying…"/"Continuing…"),
in-flight guards against double POST, Verify hidden
once decided with the status chip instead. 748/748
offline tests pass (12 new).

## 2026-11-03 — Improvements branch: step 82, final small fixes
UI only; agent, verifier, simulation, runner, scorer,
exports, routes and saved results untouched; no API
calls in tests; textContent only. Narrow eval layout
stretches instead of overflowing sideways; one local
date helper ("3 Nov 2026, 16:49") shared by history,
case pages and evaluation; the blind-reading fetch is
skipped without a verification image check, keeping
the "not run yet" text and a clean console. 736/736
offline tests pass (5 new).

## 2026-11-03 — Improvements branch: step 81, finished titles, live status, unsure tone
UI only plus one read-only route field; agent, verifier,
simulation, runner, scorer and saved results untouched;
no API calls in tests; textContent only. Top box title
tracks post-answer work ("Continuing D09 after your
answer" while busy, "Run finished · D09 continued…"
after). Recorded chips labelled "In the run"; a live
"After your answer" chip appears in top rows and Cases
when live_status differs (new read-only field).
Inconclusive checks show their reason line plus a
Continue hint on the step-2 card and Verification tab.
New tone-unsure (light orange) for inconclusive case,
overall and check states; warn kept for input/paused/
draft. 731/731 offline tests pass (6 new).

## 2026-11-03 — Improvements branch: step 80, finished-run top box + in-place answers
UI only, reusing existing routes; agent, verifier,
simulation, runner, scorer and saved results untouched;
no API calls in tests; textContent only. The top box
gains a Finished state (auto-shown for a run finished
within the hour unless dismissed via localStorage):
run head line, one compact row per case (thumbnail,
chip, short per-case score or Scoring…, tokens/time),
in-place question cards with options, answer box and
"Answer and continue" for still-waiting live cases,
live workingText polling, Verify flow, status chips,
"Open full case →", plus "Start a new evaluation"
(dismisses) and "See full results ↓" (selects + scrolls
to Cases); the finished run self-selects in the grid.
725/725 offline tests pass (6 new).

## 2026-11-03 — Improvements branch: step 79, eval clarification question + answer link
UI only plus read-only route fields; agent, verifier,
simulation, runner, scorer and saved results untouched;
no API calls in tests; textContent only. /api/evaluation
passes each asked row's clarification text and live-case
status through (validated, fail open). The Cases table
shows an expandable "Question asked ▸" with the quoted
question (or "Question text not recorded."); when the
live case still needs input, an "Answer on the Analysis
page →" link plus a score-stays-recorded note (no
button without a live case). Final-status chips read
"? Asked a question", "‖ Paused", "✕ Failed". The
Analysis question box and answer flow already work for
evaluation cases (no gate on either side). 719/719
offline tests pass (5 new).

## 2026-11-03 — Improvements branch: step 78, tool cut-off fix + eval live status
Part A (added after the evaluation; prompts, tools and
scoring rules unchanged; runner, scorer, exports and
saved results untouched): inspect_image uses
READER_MAX_OUTPUT_TOKENS (default 8000, in settings and
.env.example) and retries a cut-off reply once with
double the cap (output_retry in the evidence); a
still-cut-off tool returns model_reply_incomplete and
the loop continues; tool network/API errors pause as
resumable api_error; the image and claims verifiers
retry a cut-off reply once (4096 to 8192) before
failing closed to inconclusive. Parts B-D (UI only,
textContent): live eval status line reusing the
Analysis working line (progress carries the current
live_case_id; 2 s poll; spinner in the Run button;
reduced-motion safe); run dates in viewer-local time
from started_at with a UTC run-id fallback; finished
runs auto-score once with a Scoring… badge, the manual
button kept as fallback ("Score now (compare with
answer keys)"). 714/714 offline tests pass (18 new).

## 2026-11-03 — Improvements branch: step 77, phone overflow + header wrap
UI only; agent, verifier, simulation, runner, scorer,
exports and the seed-image route untouched; no API calls
in tests; textContent only; Analysis page unchanged.
Shrinkable eval main column, articles and cards;
contained .table-scroll as the only sideways scroller;
headline cards wrap in an auto-fit grid; table headers
wrap between words only while ids, numbers and chips
stay on one line. 696/696 offline tests pass (5 new).

## 2026-11-03 — Improvements branch: step 76, evaluation layout polish
UI only; agent, verifier, simulation, runner, scorer,
exports and the seed-image route untouched; no API calls
in tests; textContent only; no money wording; desktop
and phone kept; Analysis page unchanged. Full-width
flex eval layout (290px sticky panel + flex-1 main,
stacking narrow); main order form, final box, measured
results, runs grid, cases, detailed scores; compact
Downloads-style suite rows and two-column fields, Run
totals removed; golden computed final held-out box
(18/18, 18/18, 15/17, 2 wrong, none unscored today);
3/2/1 runs grid with compact ordered cards; unbroken
table words with contained sideways scroll. 691/691
offline tests pass (15 new).

## 2026-11-03 — Improvements branch: step 75, evaluation redesign
UI plus one read-only image route; agent, verifier,
simulation, runner, scorer and exports untouched; no API
calls in tests; textContent only; no money wording; desktop
and phone kept. Seed-image route (manifest-only, contained
under seeds/images) fixes broken case pictures on fresh
clones; live_case_exists gates Open-case links. Side panel
"What happens here" replaces the eval How-it-works dialog.
Results first: frozen held-out default, headline cards,
computed re-run line, tokens in words. Plain-language
score texts and dimension words; run cards; coloured
status/verdict chips; suite radio cards with clearer
labels; phone thumbnail stacking fix. 676/676 offline tests
pass (23 new).

## 2026-11-03 — Improvements branch: owner review batch 6 (UI only)
No API calls; agent, verification, simulation, runner and
scorer untouched; textContent only; desktop and phone kept.
Dialog step cards with model labels; compare goal-first
order; clickable design thumbnails; prominent step-1 report
with Report → link; shared step-link style; Downloads
before Usage; header actions in the right column; Downloads
wording; left-aligned choice rows; centred bullet-free
evaluation runs; new Overall parenthetical. 651/651 offline
tests pass (12 new).

## 2026-11-03 — Improvements branch: owner review batch 5 (UI only)
No API calls; agent, verification, simulation, runner and
scorer untouched; textContent only; desktop and phone kept.
Checklist words ("✓ answered with proof" etc.) with gap;
"Draft findings" removed; plain "Report" heading with inline
status chip (banner gone); compact Downloads radio list;
one-row usage boxes with key/value lines; sidebar-free
evaluation page; unbulleted usage lines; sidebar file labels.
639/639 offline tests pass (10 new).

## 2026-11-03 — Improvements branch: owner review batch 4
No API calls in tests; agent, verification, simulation, runner
and scorer untouched; textContent only; desktop and phone kept.
(1) Checklist as div lines with status chips, draft findings
numbered. (2) PDF redesign: header, plain-word badges, larger
drawing, styled table + Assumptions box, framed aid note, grey
Traceability footer; same plain wording in CSV/ZIP. (3) Select
route returns the public case (fixes blank-after-select);
primary buttons show disabled state. (4) Design choice is a
radio group in Downloads step 5; Compare tab keeps only a
"Compare with" selector; demo sentence removed. (5) Checks are
muted boxes with Deterministic/AI-judge tags. (6) Correction
history only with 2+ verifications. 629/629 offline tests pass
(23 new).

## 2026-11-03 — Improvements branch: owner review batch 3
No API calls in tests; verification, simulation, runner scoring
and agent tools untouched; textContent only, no confirm/alert/
prompt; desktop and phone kept. (1) Evaluation Stop button with
POST /api/evaluation/stop setting run stop_requested and a
"Stopping after the current case…" state. (2) Held-out inline
confirmation, Development default. (3) Same single reader call
adds task_kind/task_reason; unrelated-high pauses as
needs_question with suggestions, general/unsure proceed.
(4) Finding kind labels as rounded chips with solver-checked/
not-applicable. (5) Clickable evidence/sim proof chips with new
read-only evidence + crop routes (ids validated, no paths).
(A) Two-column new-analysis card. (B) Numbered verification
checks with explanations. (C) Overview chips name the runner.
(D) Design lines with goal chip first, no list. (E) Findings as
blocks, no list. (F) Pale-gold verification card with Details
→ to the Verification tab. 606/606 offline tests pass (40 new).

## 2026-11-02 — Improvements branch: owner UI review, batch 2 (visual layout only)
No API calls; no agent, verification, simulation, runner or scorer
changes; text via textContent; phone and desktop layouts kept.
(1) Goal status as small rounded tone labels everywhere (overview
step 3, Report goal line, Compare headers; the design selector
keeps goal words because options cannot hold chips). (2) Overview
step 4 usage is a wrapping row of cards: one emphasised Total card
plus one per model used. (3) Status chips sit on the "1 · Analysis"
and "2 · Verification" heading lines. (4) Step 2 Overall is a tone
status label. (5) Report banner is a compact width:fit-content box
toned by status. (6) Without an alternative, "Simulation
comparison" hides entirely and the Simulation results block moves
into the right column; with an alternative the layout is unchanged.
(7) Turn counter reads "N in total (limit M per round)" for
multi-round/over-limit runs, else "N of M". Also set the live
status label to the pill radius its test expects. 566/566 offline
tests pass (17 new).

## 2026-11-02 — Improvements branch: owner UI review batch
No API calls in tests. (1) Stop button: POST /api/cases/<id>/stop
sets case stop_requested; the loop pauses with "stopped_by_user"
before the next model call (Continue resumes); verification stops
between checks as inconclusive with a "Stopped by the user" issue,
never passed; the runner honors run stop_requested between cases
(remaining "not run (stopped)"). (2) New pre-analysis circuit check
(added after the evaluation): one small reader call refuses only
high-confidence non-circuits as "not_a_circuit", fails open
otherwise, cached by image hash, AGENT_CIRCUIT_CHECK setting
(default true, forced false in the runner). (3) Compact status
label; busy buttons with spinners (Analyzing…/Verifying…/
Continuing…), mic and download spinners; reduced-motion respected.
(4) Sidebar delete is now a × icon with inline confirm. (5) Status
colour tones via CSS variables (AA contrasts checked), words kept.
(6) Evaluation sidebar shows user analyses only. 549/549 offline
tests pass (23 new).

## 2026-11-02 — Improvements branch: docs, pitch, provenance, two UI texts
No API calls; no behaviour changes except two UI text fixes. Removed
legacy_reference/ (unreferenced) and its handbook mention. Blind
schematic caption and unknown values now read "Drawn from Muse
Wonder's blind reading..." and "?" without a unit. README: new pitch
title and intro, screenshots section, "Built during the hackathon"
provenance, Design choices, Roadmap, hand-drawn test-image sentence
(also in seeds/README.md and seed_docs/SEED_SETUP.md). Demo script
rewritten for a ~3 minute video. 525/525 offline tests pass.

## 2026-11-02 — Improvements branch: blind reading visible in the UI
No API calls; no agent/verifier/comparison/simulation/runner/scorer
changes. New read-only GET /api/cases/<id>/blind-reading (reading,
compared graph version, recomputed-or-stored comparison, image check
status; 404 with available:false and no paths when absent). The
Verification tab opens with an "Independent blind reading (Muse
Wonder)" panel: both drawings side by side, a per-component
agree/differs/note table with emphasis + tags in the drawings, reader
uncertainties, and an "evidence, not proof" footer. Overview step 2
gains a one-line blind-reading count. The Evaluation page drops the
outdated "scoring comes next" text: runs say "scored" or
"Not scored yet" and scored summaries show on selection. 525/525
offline tests pass (11 new).

## 2026-11-02 — Improvements branch: external UI review fixes
No API calls; no agent/tool/verifier/simulation/evaluation changes.
(1) Evaluation page fixed: eval functions were nested inside
showNewView, so /evaluation threw "loadEval is not defined"; they are
now top-level. (2) One honest report status in the banner, derived
only from the case (draft/verified/failed/inconclusive/needs-review/
stale wordings); the stored submission-time label is never shown as a
status. (3) Compare marks "changed" only on the alternative drawing;
the original shows "differs in A1". (4) Op-vs-op comparison shows a
Probe/Original/Alternative/Change table plus paired neutral-grey bars
instead of a single-point line overlay; ac/tran/dc-sweep overlays
kept. 505/505 offline tests pass (14 new, incl. node stub-DOM
checks).

## 2026-11-02 — Milestone 8 complete
Public README rewritten (pitch, Mermaid workflow, model roles,
evaluation summary with headline numbers and limitations, setup for
Windows and macOS/Linux, evaluation commands, structure, safety notes,
exclusions, license note, credits); new docs/DEMO_SCRIPT.md (3-minute
plan with exact clicks, say lines, and a network-failure backup); one
sentence removed from docs/EVALUATION_RESULTS.md. No API calls, no
code behaviour changes. 491/491 offline tests pass.

## 2026-11-02 — Post-evaluation fix: explicit agent output cap with one retry
Post-evaluation fix; not part of the frozen evaluation. E14 failed in
the main held-out run because a model reply ended with status
incomplete (max_output_tokens). Agent turns now send an explicit
max_output_tokens (AGENT_MAX_OUTPUT_TOKENS, default 16000, in settings
and .env.example); a reply still incomplete for max_output_tokens is
retried once with double the limit before pausing, and the retry is
recorded in the turn record (output_retry). Prompts, tools, and
verification unchanged. 491/491 offline tests pass (2 new: incomplete
then complete succeeds with one retry; incomplete twice pauses with
api_error as before).

## 2026-11-02 — Milestone 8: frozen held-out runs and results document
Main held-out run heldout-20261102-064246-103d4017 (frozen, commit
e002c94): 20 cases, 18 scored; operational failures E14 (reply cut off
at the output-token limit) and E17 (API connection lost during a Wi-Fi
drop). Components 16/16, connectivity 16/16, numerical 13/15,
behaviour 1/3 with 15 needs-review, verification 13/15, recovery 8/8;
wrongly accepted 2/15 accepted and 2/18 scored (E16, E20). Operational
re-run heldout-20261102-075851-51a96165 (E14, E17; same code, only
result files added between commits): both completed and verified.
Results, combined 20-case view, labelled post-run analysis, and token
usage (3,636,166 + 716,297 tokens, no money figures) in
docs/EVALUATION_RESULTS.md. No scorer, run-file, or reference changes.
489/489 offline tests pass at scoring time.

## 2026-11-02 — Records: author review, stopped held-out run, history rewrite
Records only; no code changes, no API calls. All 30 answer keys
(ground_truth/dev/D01-D10, ground_truth/heldout/E01-E20) marked
human_approved after author review on 2026-10-31
(reviewed_by "Abdur Rahman Eshan (project author)"); answer content
untouched (metadata-only rewrite, 2 changed lines per file).
seed_docs provenance now reads "prepared with assistant help; reviewed
and approved by the project author (Abdur Rahman Eshan) on 2026-10-31";
author review, not independent third-party review. A held-out run
(heldout-20261102-052822-fb55d20d) was stopped by the owner after
starting to correct the Git author name; partial results deleted unread,
never scored. Git history rewritten (git filter-repo) replacing author
'KaiLoonLow01' with 'Abdur Rahman Eshan' (same email, dates, messages,
content; commit IDs changed); dev run records refer to pre-rewrite IDs.
489/489 offline tests pass; seed validation PASS. Next: frozen held-out
run.

## 2026-11-01 — Milestone 8: scorer false-failure fixes (D05 blocks, D08 negation)
Dev run D03/D05/D06/D08: all 4 agent answers correct, but the scorer
failed D05 on an unrequested dc block and D08 on negated forbidden
keywords. Fixes: numerical scores only the reference_results blocks for
the requested analyses (analysis_kind, else task inference); forbidden
items fail only on affirmative patterns with no negation in the sentence,
co-occurrence alone is needs-review. All three dev runs re-scored
offline: D05 numerical pass, D08 behaviour review, neither wrongly
accepted; earlier D07 stays wrongly accepted. 489/489 offline tests pass
(4 new).

## 2026-11-01 — Milestone 8: scorer strictness (requested quantity, LED model class)
The earlier D07 (no numbers although the task asks to estimate LED
current; red LED simulated with 1N4148) failed too softly as
needs-review. New deterministic rules, both material when verified: a
requested dimension with no reported number fails numerical as
"requested quantity not given" (requested = reference measurements,
numeric expected findings, or task estimate/calculate/find/determine
verbs with a quantity word); an LED on a non-LED device model fails
behaviour. Both dev runs re-scored offline: earlier D07 is now
numerical/behaviour/verification fail and wrongly accepted (D02/D09
unchanged); re-run D07 unchanged (pass). 485/485 offline tests pass
(4 new).

## 2026-11-01 — Milestone 8: scorer fixes from the D07 re-run
The D07 re-run answer is correct (LED_RED_GENERIC declared, LED about
8.48 mA with RL and 9.33 mA without, matching the cited sims), but the
scorer reported "wrongly accepted". Fixes: a report-declared illustrative
model is now checked for consistency between its measured numbers and its
cited sims instead of needs-review; clarification items that allow
conditional answers are satisfied by an explicitly declared illustrative
basis with no failed forbidden claim, and the wrongly-accepted decision
follows that rule; case records carry original_graph_version and
alternative_graph_versions from the final report, which the scorer prefers
with report fallback. Both dev runs re-scored offline: re-run D07 passes
numerical/verification (behaviour needs-review on prose gaps only); the
earlier run keeps its runner-v1 note. 481/481 offline tests pass (5 new).

## 2026-11-01 — Milestone 8: development trial run fixes (D02 ok, D09 clarification ok, D07 wrongly accepted)
D07 findings: the agent used 1N4148 for the red LED (never told the allowlist);
r1's derived LED currents failed unmatched_number (sims reported no device
currents), so r3 dropped every number and equated a current with the supply
magnitude, yet passed the claims judge; the runner copied only the latest
graph; the reference types LED1 as "diode", the agent as "led". Fixes: tool
descriptions and agent instructions carry the allowlist generated from
simulation/models.py (LED rule included); op/dc/tran sims report I(<id>) for
every two-terminal device in measurements, samples, plots and the physics
cross-check (ngspice device vectors via the .control save list); the agent
instruction keeps requested numbers; the claims judge requires numeric answers
and flags dimensional errors; not-applicable physics checks are a single note
per sim; the runner copies every cited graph version and records
original/alternative roles; the scorer unifies led/diode with polarity and
matches remove-style variants. Trial run re-scored with the runner-v1 note:
D07 components/connectivity/recovery pass, numerical needs review. 476/476
offline tests pass (14 new).

## 2026-11-01 — Milestone 8 step 5: cached tokens, trimming off by default
Finding: the Meta API already caches repeated input (live D10 run:
80-95% of each turn's input cached from turn 4 on), and context
trimming rewrites aging outputs, changing the conversation prefix and
defeating that cache. AGENT_TRIM_CONTEXT now defaults to false (keeps
the prefix stable so the API's input caching works; option and tests
kept for uncached setups). Usage books record cached_input_tokens
everywhere, recovered from stored usage details for older cases where
present; the UI shows cached tokens next to input tokens in the Model
usage tab, the overview summary and the evaluation page (with run
totals). Owner decision: no money wording anywhere — token counts
only, no per-model rate settings. Runner option renamed --token-budget
to --max-tokens (record field token_limit; "not run (token limit
reached)"); UI says "turn limit". 462/462 offline tests pass.

## 2026-11-01 — Milestone 8 step 4: post-run scorer and results view
New evaluation/scorer.py (+ CLI `python -m evaluation.scorer RUN_ID`)
scores finished runs against the reviewed references: six dimensions
per case (components, connectivity, numerical, behaviour, verification,
recovery) with pass/fail/na/needs-review verdicts and reasons. Pairing
tolerates node renaming with OUT/supply/ground anchors pinned; numbers
come from cited sims under each reference's own tolerances; text claims
use numbers-with-units plus keywords, and anything unclear becomes
needs-review instead of a guess. Special cases are data-driven from
reference fields; no hard-coded answers, no model calls. scores.json +
scores.md carry per-dimension n/N per category, both wrongly-accepted
ratios, separate failure counts, and the frozen flag with hashes; empty
runs get no score. Evaluation page: Score-this-run button (separate
process, idle only), summary table, breakdowns, per-case reasons, and
"Not frozen: development numbers only" labels. 454/454 offline tests
pass (39 new, synthetic references only).

## 2026-11-01 — Milestone 8 step 3: evaluation runner (no scoring) + export polish
New evaluation/runner.py runs seed cases through the live workflow one at
a time (analyze -> verify -> feedback -> re-verify within the correction
limit); clarification stops a case cleanly and paused/failed/API errors
are operational failures, never passes. Image sha256 checked per case;
upload-identical normalization via shared agent_kit/images.py. Per-case
records plus frozen graph/report/verification copies under
evaluation/results/<run_id>/; run.json freezes git state, prompt hashes,
model ids, limits and token limit (no secrets); heldout refuses dirty trees
unless --allow-dirty (labelled not frozen); max-tokens cap and resume
supported; CLI with --split/--cases/--max-cases/--max-tokens/--resume/
--allow-dirty. The runner never imports the scorer and never reads the
reference answers. Evaluation page: run form, background worker, progress
line, runs list with frozen labels, per-case table with thumbnails; still
"Not scored yet". Polish: parts CSV uses ideal-source node voltages
(noted); schematic PDF fills the page and puts source labels beside the
symbol; simulation ZIP README version line cleaned. 415/415 offline tests
pass (37 new).

## 2026-11-01 — Milestone 8 step 2: exports for the selected design
Exports use case["selected"] (original or a latest-report alternative):
that exact immutable graph version plus its cited completed non-stale
sims. New schematic PDF (reportlab, A4 landscape, mirrors the browser
layout), parts CSV (E24/E12 suggestions marked confirm; ratings only
from the version's op sim) and simulation ZIP (README with ngspice -b,
per-sim netlist/result/samples/log, graph/report/verification JSON,
sha256 manifest), plus an all.zip bundle. Every file states design,
version + sha, report, verification result, goal status, assumptions,
date and the aid-only line; failed/unverified designs keep their real
status. Routes GET /api/cases/<id>/export/<name> (400 when no report);
UI download buttons enabled when a report exists. Probe recorded:
previous_response_id CONFIRMED with no input-token saving (642 vs 648
tokens), stays disabled. 378/378 offline tests pass (15 new).

## 2026-11-01 — Milestone 8 step 1: context trimming
inspect_image reader calls are now counted in the usage books (skipped on
cache reuse). Agent requests re-send a trimmed conversation copy: tool
outputs older than AGENT_KEEP_FULL_TURNS (default 6) become a short
summary plus evidence/sim/graph/question ids (latest submit, checklist
and clarification outputs stay full); conversation.json on disk stays
complete; AGENT_TRIM_CONTEXT=false disables trimming. Turns record
input_items and trimmed. New live_probe --previous-response mode
compares output-only + previous_response_id against full history
(UNCONFIRMED; loop does not use it; AGENT_USE_PREVIOUS_RESPONSE=false).
362/362 offline tests pass (19 new).

## 2026-11-01 — Milestone 7: combined overview, usage rebuild
Main case card now holds a five-step overview (Analysis, Verification,
Design, Usage, Downloads); the separate Overview tab is gone and detail
tabs open on Report. Model usage tab merges agent turns and verification
calls into one table with a result column; the Agent activity list is
removed. Older cases get Wonder rows rebuilt read-only from saved
verification records, and any gap versus the total shows as
"Other / not itemized". 336/336 offline tests pass (6 new).

## 2026-11-01 — Milestone 7 complete
Light dashboard (25/75 sidebar, combined overview card with five step
summaries, detail tabs Report/Verification/Compare & simulate/Model usage/
Technical), How it works dialogs, one-click "Analyze circuit", live model
labels (Muse Spark analyzing / Muse Wonder verifying / Muse Voice
transcribing), merged per-call usage incl. rebuilt older Wonder calls and
Muse Voice calls, per-model totals, schematic from the graph, real ngspice
plots, original vs proposal comparison, image names, status chips, delete
cases, voice input (upload reply CONFIRMED; real-time streaming live-tested
2026-11-01, grey live text in the task box). 343/343 offline tests pass.
Next: Milestone 8, evaluation and submission (token-use reduction first).

## 2026-11-01 — Milestone 7 dashboard step
Single light theme dashboard: sidebar with filters and status chips, case
header card with thumbnail viewer, six tabs (Overview, Report,
Verification, Compare & simulate, Model usage, Technical), How it works
dialogs for Analysis and Evaluation with the demo inside, one-click
"Analyze circuit", live model labels, per-call and per-model usage,
schematics from the graph, real ngspice plots, original vs proposal
comparison, and case deletion with inline confirmation. 327/327 offline
tests pass (16 new). Realtime voice live-tested by the owner.

## 2026-11-01 — milestone 7, step 4 follow-up: live words inside the task box
Owner request: while recording, streamed words now appear INSIDE the
task box in muted grey via a mirror overlay (same font, padding,
wrapping and scroll as the textarea; box read-only with hidden caret
while shown) instead of a separate line below; on stop the recorded
words commit to normal text colour and the box regains focus at the
end. Errors keep received finals and show plain words. No server
changes. 311/311 offline tests pass (markers updated, no new tests).

## 2026-11-01 — milestone 7, step 4: realtime voice, working labels
Upload reply shape CONFIRMED from the owner's live reply (saved as a
test fixture). Real-time voice via Muse Voice streaming: a server relay
(WebSocket /api/transcribe/stream, loopback Origin check, key never in
the browser, 120 s / 16 KB limits) forwards AudioWorklet PCM chunks
upstream and streams partials/finals back; the browser shows live
partials, moves finals into the task box, and falls back to
record-then-upload if streaming fails. Consistent working labels
everywhere (Muse Spark analyzing, Muse Wonder verifying, Muse Voice
listening/transcribing) with a neutral pulse dot. 311/311 offline tests
pass (27 new). Live upstream test still pending.

## 2026-11-01 — milestone 7, step 3: voice input, usage books, fixes
Voice input with Muse Transcribe: a mic button in the task box records
up to 60 s, converts to WAV PCM 16-bit mono 24 kHz in the browser, and
POST /api/transcribe returns text that is inserted for review (never
auto-start). Transcription request CONFIRMED, reply UNCONFIRMED
(candidate shapes parsed, sanitized reply saved for confirmation).
Usage books extended: usage_by_model and model_calls recorded on every
agent turn and verification call; Model calls table in section 1,
per-model totals card, live status line with tokens and seconds.
Simulation plot moved to the main view; saved list shows the uploaded
file name; primary action renamed to "Analyze circuit". 284/284 offline
tests pass (34 new, 1 stale removed).

## 2026-11-01 — milestone 7, step 2: schematic, plots, side-by-side
Schematics are drawn automatically from each graph version (all 7
symbols with polarity, engineering values, node labels, assumed/user
tags, honesty caption, unplaceable parts listed, never a copy of the
photo). Simulation plots render real samples only: AC magnitude in dB
on log frequency with a phase toggle and -3 dB marker, DC sweep,
transient with sensible time units, operating-point table, probe
toggles, gridlines and legend. "Compare designs" shows the original
and the selected proposal side by side with goal status, key
measurements from cited sims, "changed" marks, a difference list, and
a solid-vs-dashed overlay when both sides share a completed analysis.
Two new read-only routes serve versioned graphs and downsampled sim
data (2000-point cap, AC as magnitude/phase, no file paths). 249/249
offline tests pass (14 new); one stale placeholder assertion updated.

## 2026-11-01 — milestone 7, step 1: investigation page redesign
Neutral black/white/grey theme (light + dark variants, system default,
Light/Dark/System toggle), one-path layout with numbered sections
(Investigation, Draft report, Independent verification, Choose your
design, Downloads disabled for Milestone 8) and collapsed Technical
details. New investigation is one click: drag-and-drop zone with preview
plus a single Investigate button (POST /api/cases accepts start=1, 202
with a task, needs_input without; two-step route unchanged). Live status
line above the buttons (Muse Spark investigating with turn and tokens,
Muse Wonder verifying with step, plain-word idle states) and a "Model
usage for this case" card (time, tokens, turns, models). Saved list shows
status and date with demos behind a toggle. All text via textContent, no
innerHTML, no CDNs or web fonts. 235/235 offline tests pass (9 new).

## 2026-10-31 — Milestone 6 complete
Feedback continuation with correction rounds, the test_alternative tool,
re-verification linkage, design selection, repeated-issue markers and
re-verify from human review are done and tested; the UI now shows each
verification check's notes. D10 re-verified after the graph_compare fix
(overall passed, blind reading reused). Three development cases verified;
not an evaluation score. 226/226 offline tests pass.

## 2026-10-31 — D10 fixes: graph_compare origin bug, repeated markers, re-verify
Image check no longer drops user-valued parts: graph_compare ignores only
undrawn components (assumed; user_supplied sources) and skips the value
with a note when the blind reading is null and user_answer evidence is
cited. Origin clarified (drawn vs added) in the agent instruction and
graph schema. Issues identical to the previous round are marked
"REPEATED from previous round" in feedback and the UI. Verify is allowed
again from needs_human_review when the report is unchanged (not a
correction round; blind cache reused). Third live run D10 (dev): feedback
recovery worked, origin bug fixed; not an evaluation score.
224/224 offline tests pass.

## 2026-10-31 — D04 fixes: busy UI feedback, explanation-task goal rule
While a job runs, all action buttons disable and a working line shows the
model, phase and turn from case activity; API errors show near the
buttons; the status badge shows "Verifying…" during verification. Agent
instruction and claims judge now require "not_applicable" for tasks with
no stated target ("met" without one is a goal disagreement). Second live
run D04 (dev): AC low-pass verified in 9 turns; not an evaluation score.
215/215 offline tests pass.

## 2026-10-31 — milestone 6, step 1: feedback loop, test_alternative, selection
New test_alternative tool (8th definition) saves value/model edits as a
parent-linked alternative and simulates both versions with a per-probe
comparison. Continue from failed/inconclusive verification resumes with
record-only feedback, counts correction rounds (limit 3, then
needs_human_review), and re-verification links previous_verification_id
with a changes summary; new agent/user versions mark report and
verification stale. Design selection stores original/alternative choice
without touching statuses. 211/211 offline tests pass.

## 2026-10-31 — Milestone 5 complete
Independent verification done: report v2, deterministic structure/
simulation/checklist checks, blind second image reading and claims judge
(verifier role), background Verify with checks/issues display and separate
goal summary. First live verification D01 (dev) passed all five checks;
"verified" means supported by evidence and simulation, not
hardware-tested. Test network guard hardened; UI banner and graph title
now reflect verification status and version. 194/194 offline tests pass.

## 2026-10-31 — milestone 5, step 2: model-based verification checks
Blind second image reading (verifier role, image-only input, cached in
verification/blind_reading.json) compared against the original graph with
node renaming, SI normalization, polarity and a capped search; and a claims
judge over task/report/evidence/sims/graphs/image with supported/
unsupported/uncertain verdicts, goal agreement, task coverage and overclaim
flags. Checklist passes its deterministic part; verification and loop turns
report activity; model-call usage lands in the record and usage_total. A
clean draft can now verify as passed. 190/190 offline tests pass (fake
model, crafted artifacts).

## 2026-10-31 — milestone 5, step 1: report v2 and deterministic verification
Reports are now v2 (separate original/alternatives goal states, alternatives
with graph versions and sims, no single outcome) and submit_report records
evidence hashes. New verification service snapshots artifacts, runs the
structure/simulation/checklist deterministic checks (image/claims report
not_run until step 2), and saves immutable verification/vN.json with
verified/failed/inconclusive statuses. The Verify button runs it as a
background job with checks/issues display and a separate goal summary.
164/164 offline tests pass with crafted artifacts.

## 2026-10-31 — Milestone 4 complete
Agentic investigation loop done: one-tool-per-turn run_agent/resume_run with
idempotent calls, draft-only submit_report, background worker with live UI
routes and polling, and turn records carrying model, duration_s and running
usage_total. First live run D01 (dev) reached draft_ready within the turn limit; its
two report-shape weaknesses are recorded for Milestones 5 and 6. 145/145
offline tests pass.

## 2026-10-31 — milestone 4, step 2: UI background worker and live routes
Live continuation probe succeeded (muse-spark-1.3): turn-1 messages plus
output_items and a function_call_output with a JSON-string "output" return a
normal reply. The loop now sends string outputs (calls/*.json keeps dicts).
Added ui/jobs.py (single worker thread, 409 on double start, startup recovery
of stuck "running" to paused/interrupted, injectable executor for tests),
live routes (202 investigate/continue/answer, 404-safe graph, case JSON with
report summary and no paths), and UI polling plus checklist/turns/question/
graph/simulations/report views with a draft banner. 143/143 offline tests pass
(fake model, synchronous fake worker).

## 2026-10-31 — milestone 4, step 1: agent loop and submit_report
Added synchronous run_agent/resume_run (one tool per turn, persisted
conversation, idempotent calls/, turn records, turn-limit and pause handling) and
the submit_report tool with draft-only immutable reports (7th definition).
client.respond gained extra_body (parallel_tool_calls false); live_probe
gained an opt-in --continuation mode (owner-run). 126/126 offline tests pass
with a scripted fake model. UI background worker is step 2.

## 2026-10-31 — Milestone 3 complete
Model adapters and tools done: probed Responses adapter plus 6 live tools
(evidence, graph, checklist, clarification, image inspection, simulation with
independent check). test_alternative moves to Milestone 6, submit_report to
Milestone 4. 101/101 tests pass.

## 2026-10-31 — milestone 3, step 4: simulation and run_simulation tool
Added diode/LED model allowlist, deterministic netlist builder (plain-float SI
values, sanitizer, generated .control only), ngspice batch runner with ASCII
raw parser, independent pure-Python MNA physics check (DC/AC, compare with
tolerances), and the run_simulation tool (op/dc/tran/ac, compact summaries,
content-addressed reuse) as the 6th registry definition. Review fixes: null
diode/led model blocks simulation; alternative graph versions skip
stale-marking. 101/101 tests pass (8 ngspice-47 integration tests ran, 0
skipped). test_alternative and submit_report still raise FeatureNotImplemented.

## 2026-10-31 — milestone 3, step 3: inspect_image tool
Added inspect_image (bounded Pillow crops of original.png with 768 px upscale
and 2048 px cap, READER_INSTRUCTIONS reader call, strict JSON reply parsing,
repeat cache returning reused: true) plus its exact argument schema as the 5th
registry definition. 64/64 offline tests pass with client.respond mocked.
run_simulation, test_alternative, and submit_report still raise
FeatureNotImplemented; no agent loop calls the tools yet.

## 2026-10-31 — milestone 3, step 2: case tools
Added ToolContext/ToolError with append-only events.jsonl and immutable hashed
evidence; graph schema v2 with code checks, simulation blockers, and SI unit
normalization; working record_evidence, update_graph, set_checklist, and
request_clarification tools with exact argument schemas and validated dispatch;
progress.answer_clarification. 49/49 offline tests pass. Inspect_image,
run_simulation, test_alternative, and submit_report still raise
FeatureNotImplemented; no agent loop calls the tools yet.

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
