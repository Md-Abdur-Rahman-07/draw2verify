# Draw2Verify seed pack — 2026-10-31 v1

This pack contains the 30 supplied circuit images, 30 user tasks, and 30 reference JSON files: 10 development cases and 20 held-out evaluation cases. Original image bytes and filenames are preserved. No Meta API calls were used to prepare this pack. The test images were hand-drawn by the author (Abdur Rahman Eshan).

## Install into the starter

Copy `seeds/`, `ground_truth/`, `seed_tools/`, and `seed_docs/` into the root of your Draw2Verify repository. Merge folders. This updates the empty `seeds/manifest.json` from the starter; preserve any custom manifest before replacing it. It does not replace application Python files or UI files.

From the project directory in PowerShell run:

```powershell
.\.venv\Scripts\python.exe seed_tools\validate_seeds.py
```

This uses Python's standard library only, checks all image hashes and JSON references, and sends no API requests. The pack is prepared data; connecting it to the evaluation UI is a later implementation milestone. It does not turn the current evaluation stub into a working evaluator.

## What is where

| Path | Contents | Runtime access |
|---|---|---|
| `seeds/images/dev/` | 10 development images | Selected image only |
| `seeds/images/heldout/` | 20 evaluation images | Selected image only |
| `seeds/manifest.json` | IDs, split, paths, tasks, image hashes | Runner reads; sends only image and task |
| `seeds/tasks/` | Individual user-task JSON files | Selected task only |
| `ground_truth/dev/` | Development answer keys | Developer/scorer |
| `ground_truth/heldout/` | Held-out answer keys | Scorer only, after agent finishes |
| `seed_docs/IMAGE_REVIEW.csv` | Per-image disposition | Dataset maintainer |
| `seed_docs/USER_TASKS.md` | Copy/paste task list | Developer |
| `seed_docs/REFERENCE_SUMMARY.md` | Compact answer overview | Developer/scorer; never runtime context |
| `seed_tools/rebuild_reference_numbers.py` | Offline reference calculation | Evaluator only |

Paths inside the manifest are relative to `seeds/`. Reference files are found by ID and split: `ground_truth/<split>/<ID>.json`.

## Review findings

All 30 images are retained. Most are clear enough for ordinary graph extraction. Cases with genuinely missing information are valid tests of clarification, not failed images.

- **E17:** the uploaded R5 value is visibly **4.7 kohm**. It is now a normal bridge/value-reading case, not an ambiguous-decimal test. The original filename is retained. A question about its unusual crossing mark is acceptable; silently merging the bridge nodes is not.
- **E19:** the end of R4's lead is arrow-like and does not establish a clean junction at A. Keep it as a clarification case. A more conventional ambiguous junction would require a replacement image, but replacement is not required for the current task/rubric.
- **D09:** the crossing needs confirmation. If joined, the AUX source condition is also needed for a numerical result. Separate and joined interpretations must not be silently confused.
- **D10:** C1's value is obscured. Never score a guessed capacitance as correct.
- **E18:** VCC is not specified. Ask for it; symbolic ratios are allowed.
- **D07, D08, E16, E20:** generic LEDs do not specify exact I-V curves or current ratings. Conditional models are allowed; unsupported exact-device or safety claims are not.
- **E05:** the original output is already within the requested +/-0.1 V range. A correction is not required. An optional exact-target example is provided but must not be treated as a mandatory fix.
- **E20:** under nominal ideal-resistor and passive-LED assumptions, even the no-LED-current upper bound on OUT is below the allowed range. Therefore the output goal can be diagnosed as unmet without pretending the LED rating is known.

The images include different capacitor drawing styles. Reference calculations use ideal capacitors. Curved plates do not establish physical capacitor ratings or a construction-ready polarity assessment.

## Meaning of ground truth here

These reference annotations were prepared with assistant help, based on visual inspection of the actual uploaded drawings, with local mathematical checks; reviewed and approved by the project author (Abdur Rahman Eshan) on 2026-10-31. They are not outputs from your live agent. This is author review, not an independent third-party review. `human_approved` is true in all 30 reference files.

The graph contains visible components. An externally applied ideal source is recorded separately in `supplies`; a supply label is not added as a fictitious drawn voltage-source component. Values use ohms and farads. A diode's node order is anode, cathode. Component evidence currently points to the full source image, not fabricated bounding boxes.

Numerical references were calculated with nodal equations, complex admittance, and matrix exponentials. They are **not recorded ngspice runs**, and they are not hardware measurements. The future runtime should run ngspice itself and compare its results to independent checks.

For unresolved graph connections, explicit partial nodes and uncertainties are used. A partial graph is not permission to simulate a guessed final topology. Ask the specified question first, or show clearly labeled conditional branches.

LED numbers, where included, are illustrative constant-2-V examples. They are not a real LED part model. If the agent uses a different explicitly declared model, do not compare its current directly with these illustrative numbers. Check consistency with that model and whether it avoids unsupported claims.

## Evaluation boundaries

Develop on D01–D10. Freeze prompts/code before running E01–E20. Do not feed reference JSON, the reference summary, or the reference calculator into the reader, agent, image reviewer, or report judge. An evaluator reads answer keys only after the run is complete. Merely adding folders to a repository does not enforce this boundary: the runner must expose allowlisted inputs/tools and deny access to answer-key files.

The benchmark is a prepared set, not a measurement of broad real-world reliability. No agent score has been measured by this pack. Ordinary user uploads have history but no automatic ground-truth key. Keep their history separate from evaluation runs.

## Optional reference regeneration

No regeneration is needed to use the included answer keys. To reproduce numerical references locally:

```powershell
.\.venv\Scripts\python.exe -m pip install numpy scipy
.\.venv\Scripts\python.exe seed_tools\rebuild_reference_numbers.py
.\.venv\Scripts\python.exe seed_tools\validate_seeds.py
```

This updates answer-key numbers and does not call any model. It supports only the reference networks in this pack, not arbitrary circuits. The runtime agent must not use this file as a circuit-solving shortcut to benchmark answers.

## Credit-conscious development

1. Run local validation first; it is free of API calls.
2. Integrate one development image at a time; save and reuse existing model outputs when debugging later stages.
3. Keep API retries separate from reasoning turns and use bounded retries.
4. Do not automatically run all 30 cases on every commit.
5. Run the held-out set after the agent and independent verifier are ready; record failures, questions, retries, and actual token usage.
