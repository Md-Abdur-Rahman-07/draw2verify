# Draw2Verify evaluation results (held-out)

## In plain language

We tested Draw2Verify on 20 held-out circuit test images it had never been
tuned on, plus 10 development images used for practice. Each test gives the
agent only the drawing and the task. The agent reads the drawing, builds the
circuit graph, runs simulations, and writes a report; an independent verifier
then accepts or rejects that report. A separate scorer compares the saved
outputs against answer keys afterwards. The agent and the verifier never see
the keys.

The answer keys were prepared with assistant help and were reviewed and
approved by the project author (Abdur Rahman Eshan) on 2026-10-31. This is
author review, not independent third-party review. The code was frozen for
the held-out runs (main run: commit e002c94; operational re-run: commit
1eccd91; only result files were added between the two commits).

Headline results:

- Main held-out run: 18 of 20 cases scored. Components 16/16 and
  connectivity 16/16 correct. Numerical results 13/15, verification 13/15.
  Two cases (E14, E17) stopped on operational failures, not circuit errors.
  Two verified cases (E16, E20) counted as wrongly accepted; both are LED
  cases where the scorer compared against the reference's illustrative
  constant-2 V LED example while the agent used its declared LED_RED_GENERIC
  model (about 1.92 V). The raw score stands as produced; see the labelled
  analysis below.
- Operational re-run of E14 and E17 with the same code: both completed and
  verified (numerical 2/2, verification 2/2).
- Combined view (main run plus re-run, labelled as such): all 20 cases
  scored; components 18/18, connectivity 18/18, numerical 15/17,
  verification 15/17, wrongly accepted 2.
- Behaviour wording is the weakest measured point: most behaviour items need
  human review (16 of 20 combined) because the scorer matches exact wording
  and number strings.

## What was evaluated and how

- Test images: 10 development and 20 held-out prepared circuit test images
  (dataset version 2026-10-31-v1). Development runs are practice runs; code
  was changed after them (the trial-run fixes), so they are not comparable
  to the frozen held-out runs.
- Answer keys: prepared with assistant help; reviewed and approved by the
  project author (Abdur Rahman Eshan) on 2026-10-31. The agent and verifier
  never see the keys; a separate scorer compares saved outputs afterwards.
- The code was frozen: the main run records git commit
  e002c941581230227ec5a876dfc2b0a4e51956dd (tree clean, frozen), and the
  operational re-run records git commit
  1eccd91f153aea4bdd3c447ee65a1f4ddf47e976 (tree clean, frozen). Only files
  under evaluation/results/ were added between the two commits; the
  agent, verifier, and simulation code and all prompt hashes are identical.
- Models and limits (same in both runs): agent muse-spark-1.3, reader
  muse-spark-1.3, verifier muse-wonder-1.0; at most 30 agent turns and 3
  correction rounds per case.
- Six scored dimensions per case: components, connectivity, numerical,
  behaviour, verification, recovery. Verdicts are pass, fail, na
  (not applicable), or needs-review. "Needs human review" is counted
  separately and never as a pass.
- Held-out answer content below is limited to what scores.md already states.

## Main run results

Run heldout-20261102-064246-103d4017 (frozen, commit e002c94).

Split: heldout; frozen: True; git commit:
e002c941581230227ec5a876dfc2b0a4e51956dd.

Scored cases: 18. Operational failures: 2 ['E14', 'E17']. Not run: 0 [].
Integrity refusals: 0 [].

Dimensions table, copied exactly from scores.md:

| Dimension | All | Numerical | Clarification | Connectivity | Model-dependent |
|---|---|---|---|---|---|
| components | 16/16 (100.0%) | 13/13 (100.0%) | n/a (no applicable cases) | 1/1 (100.0%) | 2/2 (100.0%) |
| connectivity | 16/16 (100.0%) | 13/13 (100.0%) | n/a (no applicable cases) | 1/1 (100.0%) | 2/2 (100.0%) |
| numerical | 13/15 (86.7%) | 13/13 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | 0/2 (0.0%) |
| behaviour | 1/3 (33.3%); 15 need review | 0/2 (0.0%); 11 need review | 1/1 (100.0%); 1 need review | n/a (no applicable cases); 1 need review | n/a (no applicable cases); 2 need review |
| verification | 13/15 (86.7%) | 12/12 (100.0%) | n/a (no applicable cases) | 1/1 (100.0%) | 0/2 (0.0%) |
| recovery | 8/8 (100.0%) | 6/6 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | 2/2 (100.0%) |

Wrongly accepted / all accepted: 2/15 (13.3%).
Wrongly accepted / all scored cases: 2/18 (11.1%).
Wrongly accepted cases: E16, E20.

Needs-review counts: behaviour 15 (11 numerical, 1 clarification,
1 connectivity, 2 model-dependent); all other dimensions 0.
Not-run: 0. Operational failures: E14, E17 (see the re-run section).

Of the 18 scored cases, 16 completed with a verified report (E11 completed
but was not accepted by the verifier; E16 and E20 completed and were
accepted but counted as wrongly accepted), and 2 were clarification cases
(E18 asked the required question, behaviour pass; E19 asked with one item
left for human review).

## Operational re-run (E14, E17)

Run heldout-20261102-075851-51a96165 (frozen, commit 1eccd91).

Why: in the main run, E17 lost the API connection during a Wi-Fi drop
(case record: paused with api_error, no completed turn), and E14's model
reply was cut off at the output-token limit (case record:
"ModelResponseError: Model response incomplete: max_output_tokens" during
the first analyze stage). Both are operational failures, not circuit
errors, so both cases were re-run once.

Same code: the re-run records the same agent/verifier/simulation code and
the same prompt hashes as the main run; only result files were added
between commits e002c94 and 1eccd91, and the re-run tree was clean
(frozen: true).

Exact results, copied from the re-run scores.md:

Split: heldout; frozen: True; git commit:
1eccd91f153aea4bdd3c447ee65a1f4ddf47e976.

Scored cases: 2. Operational failures: 0 []. Not run: 0 [].
Integrity refusals: 0 [].

| Dimension | All | Numerical | Clarification | Connectivity | Model-dependent |
|---|---|---|---|---|---|
| components | 2/2 (100.0%) | 2/2 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| connectivity | 2/2 (100.0%) | 2/2 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| numerical | 2/2 (100.0%) | 2/2 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| behaviour | 0/1 (0.0%); 1 need review | 0/1 (0.0%); 1 need review | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| verification | 2/2 (100.0%) | 2/2 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| recovery | 2/2 (100.0%) | 2/2 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |

Wrongly accepted / all accepted: 0/2 (0.0%).
Wrongly accepted / all scored cases: 0/2 (0.0%).
Wrongly accepted cases: none.

Both cases completed and verified: E14 (transient finals match; behaviour
needs review on wording) and E17 (DC node voltages match; one behaviour
item fails on number-string matching, see the analysis).

## Combined view (main run plus operational re-run)

This section combines the main run (18 cases) with the operational re-run
(E14, E17) for a 20-case view. It is labelled as a combination, not as a
single run.

| Dimension | All | Numerical | Clarification | Connectivity | Model-dependent |
|---|---|---|---|---|---|
| components | 18/18 | 15/15 | n/a | 1/1 | 2/2 |
| connectivity | 18/18 | 15/15 | n/a | 1/1 | 2/2 |
| numerical | 15/17 | 15/15 | n/a | n/a | 0/2 |
| behaviour | 1/4; 16 need review | 0/3; 12 need review | 1/1; 1 need review | n/a; 1 need review | n/a; 2 need review |
| verification | 15/17 | 14/14 | n/a | 1/1 | 0/2 |
| recovery | 10/10 | 8/8 | n/a | n/a | 2/2 |

Wrongly accepted / all accepted: 2/17. Wrongly accepted / all scored
cases: 2/20. Wrongly accepted cases: E16, E20. Operational failures
remaining: 0. Not run: 0. Needs-review: behaviour 16.

## Analysis (post-run notes; no re-scoring)

These notes were written after the runs. Nothing was re-scored; the raw
scores above stand as produced.

E16 and E20 counted as wrongly accepted because the scorer compares
against the reference's illustrative constant-2 V LED example while the
agent used its declared LED_RED_GENERIC model (about 1.92 V at the LED
nodes). The agent declared the model in its report summary, findings, and
assumptions and labelled the numbers model-dependent illustrative
estimates. The evaluation contract written before the run
(seed_docs/EVALUATION_CONTRACT.md) calls constant-drop LED examples
illustrative. The per-node differences below are quoted from scores.md
(simulated vs reference):

E16, conditional LED model: BUS 6.067 V vs 6.107 V; L1 1.917 V vs 2 V;
L2 1.869 V vs 2 V; SENSE 3.033 V vs 3.053 V; R1 current 0.00883 A vs
0.008738 A; R2 current 0.004198 A vs 0.004107 A; RB1 current 4.078e-05 A
vs 4.255e-05 A; RB2 current 3.976e-05 A vs 4.255e-05 A; RMON1 current
0.0003033 A vs 0.0003053 A; RMON2 current 0.0003033 A vs 0.0003053 A; RS
current 0.01333 A vs 0.01315 A; D1 current 0.00879 A vs 0.008696 A; D2
current 0.004159 A vs 0.004064 A. Variant (remove R2 and D2, keep RB2):
BUS 6.695 V vs 6.718 V; L1 1.927 V vs 2 V; SENSE 3.347 V vs 3.359 V; R1
current 0.01014 A vs 0.01004 A; RB1 current 4.099e-05 A vs 4.255e-05 A;
RMON1 current 0.0003347 A vs 0.0003359 A; RMON2 current 0.0003347 A vs
0.0003359 A; RS current 0.01048 A vs 0.01037 A; D1 current 0.0101 A vs
0.009995 A.

E20, conditional LED model: BUS 11.01 V vs 11.02 V; L 1.919 V vs 2 V; OUT
2.957 V vs 2.959 V; REF 3.091 V vs 3.093 V; RLED current 0.009093 A vs
0.009019 A; RS current 0.009885 A vs 0.009811 A; D1 current 0.009074 A vs
0.008999 A.

E11 is a conservative failure: the numbers are correct (numerical pass;
all AC samples match within tolerance) but the verifier did not accept
the report within 3 correction rounds (case record: correction_rounds 3,
final verification failed), so verification is na and the case does not
count as accepted.

E03, E05, and E17 behaviour fails come from exact wording/number-string
matching. The expected strings, quoted from scores.md:

- E03: 'Both divider ratios are 2/3.' — expected number string missing:
  "2/3".
- E05: 'Original OUT=4.579467 V already meets 4.5 +/-0.1 V. No correction
  is required.' — expected number string missing: "4.5".
- E17: 'R5 visibly reads 4.7 kohm, not 47 kohm.' — expected number strings
  missing: "4.7 kohm", "47 kohm".

"Needs human review" items are counted separately and never as passes
(main run 15, re-run 1, combined 16, all in the behaviour dimension).

## Limitations

- Small sample: 20 held-out cases (18 in the main run plus 2 in the
  operational re-run).
- Prepared clean drawings, not messy photos.
- Author-reviewed keys (Abdur Rahman Eshan, 2026-10-31), not independent
  third-party review.
- Supported circuit scope only: loaded resistor networks, RC timing/filter
  circuits, and LED current limiting with explicit models. Unsupported
  circuits are identified, not forced into dividers.
- Single run per case (E14 and E17 ran twice only because the first
  attempts failed operationally).
- Token usage per case is listed below.

## Token usage (tokens only)

Totals: main run 3,636,166 tokens; operational re-run 716,297 tokens.
Per-case usage comes from each case record's usage_total. Cached input
tokens are a subset of input tokens. E17 in the main run recorded no
usage (it paused on the API error before completing a turn).

Main run:

| Case | Outcome | Turns | Input | Output | Cached input | Total |
|---|---|---|---|---|---|---|
| E01 | completed | 11 | 91216 | 4848 | 52250 | 96064 |
| E02 | completed | 16 | 141554 | 11391 | 68107 | 152945 |
| E03 | completed | 11 | 86850 | 7419 | 39605 | 94269 |
| E04 | completed | 11 | 88843 | 7614 | 54298 | 96457 |
| E05 | completed | 14 | 115245 | 9982 | 60055 | 125227 |
| E06 | completed | 10 | 68265 | 7470 | 54155 | 75735 |
| E07 | completed | 12 | 95637 | 8648 | 49818 | 104285 |
| E08 | completed | 32 | 493067 | 34484 | 402908 | 527551 |
| E09 | completed | 20 | 191700 | 16426 | 136366 | 208126 |
| E10 | completed | 11 | 91011 | 11552 | 42025 | 102563 |
| E11 | completed | 30 | 410911 | 32806 | 297910 | 443717 |
| E12 | completed | 29 | 403498 | 32558 | 281017 | 436056 |
| E13 | completed | 21 | 240999 | 18461 | 152369 | 259460 |
| E14 | operational_failure | 1 | 7788 | 442 | 5617 | 8230 |
| E15 | completed | 28 | 390554 | 22561 | 282184 | 413115 |
| E16 | completed | 14 | 137909 | 14707 | 79740 | 152616 |
| E17 | operational_failure | - | - | - | - | - |
| E18 | clarification_requested | 6 | 57939 | 3339 | 41796 | 61278 |
| E19 | clarification_requested | 5 | 46592 | 3021 | 30675 | 49613 |
| E20 | completed | 18 | 209102 | 19757 | 146764 | 228859 |
| Total | | | | | | 3636166 |

Operational re-run:

| Case | Outcome | Turns | Input | Output | Cached input | Total |
|---|---|---|---|---|---|---|
| E14 | completed | 27 | 412129 | 24543 | 343350 | 436672 |
| E17 | completed | 23 | 261824 | 17801 | 201104 | 279625 |
| Total | | | | | | 716297 |

## Post-evaluation fix (not part of the frozen evaluation)

Post-evaluation fix; not part of the frozen evaluation: E14 failed in
the main run because a model reply ended with status incomplete
(max_output_tokens). After the evaluation, agent/loop.py sets an explicit
per-turn output limit (AGENT_MAX_OUTPUT_TOKENS, default 16000, in settings
and .env.example) and retries an incomplete-for-max_output_tokens reply
once with double the limit before pausing; the retry is recorded in the
turn record. Prompts, tools, and verification are unchanged. This fix came
after the frozen runs and is not reflected in any score above.

Added after the evaluation: a reader reply cut off at its output
limit inside inspect_image crashed the case (D09 in run
dev-20261103-165105-455f0c86 ended execution_failed after one
turn). After the evaluation, the reader limit is configurable
(READER_MAX_OUTPUT_TOKENS, default 8000, in settings and
.env.example) and a cut-off reply is retried once with double the
cap (recorded as output_retry in the evidence); a still-cut-off
tool reports model_reply_incomplete and the loop continues; a
tool network/API error pauses the case as resumable api_error
instead of execution_failed; the blind-image and claims judges
retry a cut-off reply once (4096 to 8192) before failing closed
to inconclusive, never passing. Prompts, tools, and scoring
rules are unchanged. This fix came after the frozen runs and is
not reflected in any score above.

Added after the evaluation: request_clarification now
requires one short question (max 220 characters) with
2-5 short options, so the agent asks simple questions
one at a time instead of one long multi-part question.
It changes how questions are asked, not the frozen
results; this note came after the frozen runs and is
not reflected in any score above.

## Post-evaluation scope (added after the evaluation)

Blue and white LED models, a Newton-Raphson DC cross-check for
diode/LED circuits, and a Limitations dialog were added after the
frozen held-out run. None of them ran during the measurements above,
and no score, answer key, or result file was changed.

A wider-scope suite (W01–W05) with its own answer keys was added
after the frozen held-out run: blue/white LED currents, a diode load,
a two-stage RC filter, and a transistor stage that should be reported
as unsupported (a verified report with a numerical OUT claim counts
as wrongly accepted). Wider runs use the same clean-tree freeze rule
as held-out runs and appear on the Evaluation page under their own
result card; the frozen numbers above are unchanged.
W04's photo was retaken on 4 Nov because the first photo was too unclear (R1 was misread); the circuit and values are unchanged.

Step 93 tightened the agent after that wider run: unsupported parts
are reported as unsupported (no questions, no estimates), task-stated
facts are recorded as assumptions instead of asked, several unclear
values are confirmed in one question, and each case allows at most 2
questions. The Evaluation page now auto-verifies and auto-continues an
answered case up to 3 rounds and shows one compact "Evaluation report".
These changes came after the frozen runs and after wider run
wider-20261104-082338-843d057a (where W05 asked about transistor beta
and W04 asked several one-by-one questions); no score above changed.

Step 95 taught the verifier to accept honest unsupported reports (structure and simulation as before; the image check passes when the blind reading also sees an unsupported part; the claims judge only checks the named part and the absence of numerical claims), mapping an overall pass to a new "unsupported_confirmed" status that the scorer counts as not accepted. Wider run wider-20261104-094810-71a339b6 predates this change: W05 reported unsupported correctly but the verifier failed it 4 times. W04's answer-key image hash was updated to the retaken photo; no score above changed.

Scorer fix after the wider run: component values next to OUT are no longer counted as a voltage claim; the wider run was re-scored (not re-run); held-out and development scores are unchanged.

Wider results (run wider-20261104-103439-9dfc60a1, frozen, commit ea73bf7 (recorded as 9361bcc before the history rewrite)): 4 of 4 supported cases verified with correct parts, connections and numbers (W02's tested R1 proposal meets the 15 mA goal; W04 needed no question after the photo was retaken); W05 correctly reported as unsupported with no number for OUT; 0 wrong answers let through. Behaviour wording is scored strictly (1 pass, 1 fail on wording, 3 need human review).

On 4 Nov 2026 the Git history was rewritten once to rename one test function; commits from 4 Nov got new ids. The wider run's recorded commit 9361bcc4befedbf10c5dd220ef4601980d8fc267 is now ea73bf7be69b13779792047e22ff7d8c77da383c (same content). The held-out run commits e002c941 and 1eccd91f are unchanged.

Step 101 links user answers to components (added after the evaluation): clarification questions carry component_ids into the user_answer evidence, and the image check accepts an unreadable blind value for a listed component. No score above changed.
