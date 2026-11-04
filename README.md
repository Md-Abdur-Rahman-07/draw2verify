# Draw2Verify: an AI agent that won't give you an unverified circuit answer.

You sketch or photograph a circuit and ask a question by text or voice. Muse Spark investigates and grounds every claim in evidence and ngspice simulations checked by an independent solver. Muse Wonder independently re-reads the drawing without seeing the agent's answer and reviews every claim. If anything is unsupported it goes back for correction, and it asks you instead of guessing.

New here? Try the ready-made cases in [docs/TRY_IT.md](docs/TRY_IT.md).
**Quick links:** [Setup](#setup) · [Try it](docs/TRY_IT.md) · [How it works](#how-it-works) · [Evaluation](#evaluation-summary) · [Scope and limitations](#scope-and-limitations) · [Built during the hackathon](#built-during-the-hackathon) · [How Muse Code was used](#how-muse-code-was-used)

## Screenshots

![Overview](docs/images/overview.png)
*The overview card: analysis, verification, design, usage, and downloads at a glance.*

![Blind reading](docs/images/blind-reading.png)
*Muse Spark's circuit next to Muse Wonder's independent blind reading.*

![Compare](docs/images/compare.png)
*Original versus tested proposal, simulated side by side.*

![Evaluation](docs/images/evaluation.png)
*Frozen held-out runs with per-case scores.*

## The verifier catches, the agent corrects

A draft is never shown as verified until all 5 checks pass. Failed checks go back to the agent as specific feedback; the agent corrects the draft and verification runs again, for up to 3 correction rounds. Feedback never turns a failure into a pass: every corrected draft must earn its own pass, and after 3 rounds the case honestly says it needs human review.

Real example (dev case D09, after the user's answer, not part of the frozen evaluation): Report r1: OUT = 2.5 V (correct), but the report said 'goal not met' for a find-the-value task → Claims check failed. Correction round 1: the agent changed the goal status. Report r2: all 5 checks passed.

Measured: In the frozen held-out run, every case that needed correction was fixed after feedback ('Fixed after feedback' 8/8), shown on the Evaluation page.

![Correction history](docs/images/correction.png)

## How it works

```mermaid
flowchart TD
    A[Upload photo, speak or type the task] --> B[Analyze: Muse Spark investigates]
    B --> C[Draft report and plots]
    C --> D[Verify result: Muse Wonder checks]
    D -->|Pass| E[Choose design: original or tested proposal]
    D -->|Issues found, max 3 rounds| F[Continue with feedback]
    F --> B
    D -->|Needs input| G[Answer the question]
    G --> B
    E --> H[Download schematic PDF, parts CSV, simulation ZIP]
```

A first-time user needs one click: upload the drawing, describe the task, and press **Analyze circuit**. Clarification answers, correction rounds, and design selection stay on the same page.

## Models and tools

- **Muse Spark 1.3** — the investigating agent and the image reader (reads the drawing, builds the graph, runs simulations, writes the draft).
- **Muse Wonder 1.0** — the independent verifier (blind second image reading, evidence and number checks, claims review).
- **Muse Voice transcribe 1.0** — real-time voice input with a record-then-upload fallback.
- **ngspice** — the only non-model tool: op, dc, transient, and ac simulation, cross-checked by an independent physics solver.

Diodes and LEDs use 5 generic models (1N4148, red, green, blue, white LED). DC results with diodes/LEDs are also cross-checked by the independent solver (added after the evaluation).

Model IDs live only in `.env` (see `.env.example`).

Before the first agent turn, one small reader call checks that the upload is a circuit drawing at all; only a high-confidence "not a circuit" verdict stops the analysis, and anything unsure proceeds normally. The same single call also classifies the request: only a high-confidence unrelated question pauses with suggestions ("Explain this circuit", "Find the voltage at each node", "Check whether it meets a target"), vague requests proceed as explanation, and anything unsure proceeds normally. This check was added after the evaluation, so it never ran during the held-out measurements.

## Built during the hackathon

First commit 29 Oct 2026. At the start of the event the workflow design and a starter scaffold (folder layout, handbook and empty interfaces) were prepared with another AI assistant. All features were then built during the hackathon with Muse Code, 31 Oct - 4 Nov 2026:

- 31 Oct: Meta API adapter and tools
- 31 Oct: agentic loop
- 31 Oct: independent verification
- 31 Oct: feedback and tested alternatives
- 1 Nov: UI and real-time voice
- 1-2 Nov: exports and evaluation
- 3-4 Nov: UI polish, evaluation page, reader cut-off fix and simpler questions (added after the evaluation)

See CHANGELOG.md for the dated build log.

The Meta API request formats (text, image, tool calls and voice) were taken from Meta's API dashboard examples and documentation, and confirmed with small live probe calls.

The Git author display name was corrected to the author's real name on 2 Nov 2026 (same email, dates and content).

## How Muse Code was used

Meta's Muse Code coding agent wrote the code in this repository. I designed the workflow and the verification rules, split the work into small numbered prompts (milestones, then more than 80 focused steps), and reviewed every step with the test suite and screenshots before committing.

- One prompt per change, each with explicit rules (no network calls in tests, never read the answer keys, never let runtime tools touch ground_truth/, text-only DOM updates).
- Muse Code ran the full offline test suite after every step; a network guard makes any test that tries to call the API fail.
- Fixes found after the frozen evaluation are labelled "added after the evaluation", so measured results stay honest.
- Git history: 68 commits from 29 Oct to 4 Nov 2026; the offline suite has more than 700 tests.

Meta models in the product itself: Muse Spark (agent and reader), Muse Wonder (blind second reading and claims judge), Muse Voice (speech to text).

## Evaluation summary

Full results: [docs/EVALUATION_RESULTS.md](docs/EVALUATION_RESULTS.md).

We tested Draw2Verify on 20 held-out circuit test images it had never been tuned on, plus 10 development images used for practice. The test images were hand-drawn by the author (Abdur Rahman Eshan). The agent and the verifier never see the answer keys; a separate scorer compares the saved outputs afterwards. The answer keys were prepared with assistant help and were reviewed and approved by the project author (Abdur Rahman Eshan) on 2026-10-31.

Headline numbers, copied from the results document:

- Main held-out run: 18 of 20 cases scored. Components 16/16 and connectivity 16/16 correct. Numerical results 13/15, verification 13/15. Two cases (E14, E17) stopped on operational failures, not circuit errors. Two verified cases (E16, E20) counted as wrongly accepted; both are LED cases where the scorer compared against the reference's illustrative constant-2 V LED example while the agent used its declared LED_RED_GENERIC model (about 1.92 V). The raw score stands as produced.
- Operational re-run of E14 and E17 with the same code: both completed and verified (numerical 2/2, verification 2/2).
- Combined view (main run plus re-run, labelled as such): all 20 cases scored; components 18/18, connectivity 18/18, numerical 15/17, verification 15/17, wrongly accepted 2.
- Behaviour wording is the weakest measured point: most behaviour items need human review (16 of 20 combined) because the scorer matches exact wording and number strings.
- Wider scope (5 extra cases added on 4 Nov, after the frozen test): 4 of 4 supported cases correct and verified; the transistor case was correctly reported as unsupported; 0 wrong answers let through.

Limitations of the evaluation:

- Small sample: 20 held-out cases (18 in the main run plus 2 in the operational re-run).
- Prepared clean drawings, not messy photos.
- Author-reviewed keys (Abdur Rahman Eshan, 2026-10-31), not independent third-party review.
- Supported circuit scope only: loaded resistor networks, RC timing/filter circuits, and LED current limiting with explicit models. Unsupported circuits are identified, not forced into dividers.
- Single run per case (E14 and E17 ran twice only because the first attempts failed operationally).

## Extra tests after the evaluation (W01–W05)

| Case | What it tries | Expected result | Result |
| --- | --- | --- | --- |
| W01 | Blue LED current with a generic model | I(D1) about 13.57 mA, V(R1) about 2.04 V | verified · parts, connections and numbers correct |
| W02 | White LED too dim; choose R1 for about 15 mA | R1 about 390 ohm tested, I(D1) about 15.31 mA | verified · parts, connections and numbers correct, tested R1 proposal meets the 15 mA goal |
| W03 | Diode with a load resistor | V(A) about 0.652 V, I(D1) about 4.28 mA | verified · parts, connections and numbers correct |
| W04 | Two-stage RC filter | -3 dB about 956 Hz, gain at 10 kHz about 0.0246 | verified · parts, connections and numbers correct (no question needed after the photo was retaken) |
| W05 | Transistor stage (outside the supported scope) | Reported as unsupported, no OUT value | unsupported, confirmed by the verifier · no number given for OUT (correct behaviour) |

Run them from the Evaluation page: choose Wider scope.

Run wider-20261104-103439-9dfc60a1 (frozen, commit ea73bf7 (recorded as 9361bcc before the history rewrite)): 4 of 4 supported cases verified with correct parts, connections and numbers; W05 correctly reported as unsupported; 0 wrong answers let through. As in the held-out test, behaviour wording is scored strictly and mostly needs human review.

W04's photo was retaken on 4 Nov because the first photo was too unclear (R1 was misread); the circuit and values are unchanged.

## Setup

### What you need

| What | Why |
|---|---|
| Python 3.12 or newer | Runs the app and the tests |
| Git | Gets the code |
| ngspice (circuit simulator) | Runs the simulations |
| a Meta Model API key | Only for live analysis; not needed to look around or run the tests |

### 1. Get the code

```powershell
git clone https://github.com/Md-Abdur-Rahman-07/draw2verify.git
cd draw2verify
```

### 2. Install Python packages

Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

macOS / Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

### 3. Install ngspice

- Windows: download the latest Windows 64-bit zip from the official ngspice download page (ngspice.sourceforge.io/download.html) and extract it to `C:\Spice64`. The program path is `C:\Spice64\bin\ngspice_con.exe`.
- macOS: `brew install ngspice`. Linux: `sudo apt install ngspice`. Find the program path with `which ngspice`.

### 4. Add your settings

```powershell
Copy-Item .env.example .env
```

```bash
cp .env.example .env
```

Open `.env` and fill in only two lines:

```text
MODEL_API_KEY=<your Meta Model API key>
NGSPICE_PATH=<path from step 3>
```

The model ids (Muse Spark 1.3, Muse Wonder 1.0, Muse Voice Transcribe 1.0) are already filled in; all other settings have safe defaults. Never commit `.env`, `.venv`, or `runtime/`.

### 5. Check and start

```powershell
.\.venv\Scripts\python.exe scripts/preflight.py
```

```bash
.venv/bin/python scripts/preflight.py
```

`preflight.py` checks your settings without sending any requests. It should end with "Ready for live analysis". Then start the app:

```powershell
.\.venv\Scripts\python.exe app.py
```

```bash
.venv/bin/python app.py
```

Then open http://127.0.0.1:5000.

### Try it in 2 minutes (needs an API key)

1. Click New analysis and upload `seeds/images/dev/dev_01_loaded_divider.png`.
2. Paste the task: "With an ideal 12 V supply, explain why OUT is not 6 V at DC. Propose an R1-only change to obtain 6 V, retaining both loads and the capacitor."
3. Analyze circuit → wait for the draft → Verify result → choose a design in Downloads.

### No API key? You can still look around

- Evaluation page: all saved runs and scores load from `evaluation/results`.
- Open the two example cases in the sidebar (real saved runs: D01 verified with a tested proposal; D09 asked a question, was corrected once, then verified). All tabs and downloads work.
- Offline tests (no network; a guard blocks any API call):

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### Troubleshooting

| Problem | Fix |
|---|---|
| "ngspice: not found" | Check NGSPICE_PATH (Windows: ngspice_con.exe, not ngspice.exe). |
| Port 5000 already in use | Stop the earlier Draw2Verify window (Ctrl+C) or close the other app. |
| "MODEL_API_KEY not configured" | The key line in .env is empty or .env is not in the project folder. |
| Analysis pauses with "model service problem" | Internet/API issue; press Continue with feedback to resume. |
| python not found (Windows) | Install Python from python.org and tick "Add python.exe to PATH". |

## Running the evaluation

### Option A: from the app (easiest)

1. Start the app as in Setup (`.\.venv\Scripts\python.exe app.py`) and open http://127.0.0.1:5000/evaluation
2. Choose Development (10 practice cases) or Held-out (20 final-test cases).
3. Optional: type case ids (e.g. D01) to run only those, and a token limit.
4. Click Run evaluation. A live line shows which model is working; when it finishes the run is scored automatically (no AI in scoring) and appears in the Runs grid.
5. If a case asks a question (D09, E18, E19), the question appears in the top box; asking is the correct behaviour. You can answer it there to continue the case (the recorded score does not change).

![Run an evaluation from the app](docs/images/evaluation-run.png)

Note: a run calls the Meta Model API with your key; one development case takes a few minutes.

### Option B: command line

Run seed cases through the live workflow (agent only sees the image and the task):

```powershell
.\.venv\Scripts\python.exe -m evaluation.runner --split dev
.\.venv\Scripts\python.exe -m evaluation.runner --split heldout --max-cases 2
```

Freeze rule: a held-out run refuses a dirty tree unless `--allow-dirty` is passed, which marks the run not frozen. The run records the git commit, prompt hashes, model ids, and limits in `run.json`. Resume an interrupted run with `--resume RUN_ID` (finished case records are skipped). Options: `--cases`, `--max-cases`, `--max-tokens`, `--allow-dirty`.

Score a finished run afterwards (separate step, no model calls):

```powershell
.\.venv\Scripts\python.exe -m evaluation.scorer RUN_ID
```

The runner never reads the answer keys; the scorer loads them only after the run's outputs are saved. Both options use the same runner and scorer.

## Project structure

```text
Draw2Verify/
  app.py                    Local UI launcher (http://127.0.0.1:5000)
  agent/                    Agentic investigation loop + agent prompt
  agent_kit/                Model/voice adapters, settings, tools (8), persistence
  verification/             Independent verifier (5 checks) + prompts
  simulation/               Deterministic netlists, ngspice runner, physics check
  evaluation/               Seed runner + isolated post-run scorer
  exports/                  Schematic PDF, parts CSV, simulation ZIP builders
  ui/                       Local web UI (investigation + evaluation pages)
  seeds/                    Test images, tasks, manifest (no answer keys)
  ground_truth/             Offline answer keys (scorer only, after runs)
  seed_docs/                Dataset notes and the scoring contract
  docs/                     Evaluation results, data contracts, images
  schemas/                  Circuit graph schema
  tests/                    Offline test suite
  scripts/                  Preflight check + opt-in live probe
  runtime/                  Local cases (ignored by Git)
```

## Safety notes

- The API key stays server-side in `.env`; it never reaches the browser (voice runs through a server relay).
- The server binds to 127.0.0.1 only; the real-time voice stream additionally requires a loopback host and origin.
- No uploaded netlists are executed: simulation netlists are generated only in code from the validated graph. Uploads are images.
- Ground truth is isolated from the agent: tools can only reach files inside their own case folder, and the evaluation runner never imports the scorer or the answer keys.

## What is NOT included

- PCB layout: exports are prototype aids (schematic, parts list, simulation archive), not construction files.
- Hardware testing: "verified" means supported by evidence and simulation, not measured on hardware.
- Multi-user hosting: the local server is single-user with no accounts or access control.

## Design choices

1. AI for reading and reasoning, deterministic code for numbers. Simulations run in ngspice and are cross-checked by an independent pure-Python solver; the second calculator is deterministic code, not another AI call, so a wrong number cannot simply be agreed with by a second guess.
2. The blind second reading is done by a different Meta model (Muse Wonder), which never sees the task, the agent's graph, or its report.
3. SAM 3.1 was evaluated in the Meta playground; it did not reliably segment thin hand-drawn lines and resistor symbols, so the design uses Muse Spark crop inspection plus a blind Muse Wonder reading instead.

## Scope and limitations

Same list as the Scope button in the app:

### Supported

- Circuits: resistors, capacitors, inductors, voltage and current sources, diodes (1N4148) and LEDs (red, green, blue, white; generic models).
- Analyses: DC voltages and currents, DC sweeps, time response (step), frequency response, and testing a proposed change.

### Not supported yet

- Transistors, op-amps, ICs (for example 555), microcontrollers, transformers and digital logic. These are reported as unsupported, without numbers.

### Good to know

- Diode and LED results use generic models: close, not exact, for a specific part.
- Clear drawings work best. When a value or connection is unclear, the agent asks.
- "Verified" means the evidence and two independent calculations agree. It is not a hardware measurement.
- Needs internet and a Meta Model API key; runs on your computer.
- Tested on 35 hand-drawn circuits; answer keys reviewed by the author.

## Roadmap

- Transistors and op-amps.
- More diode/LED models.
- Messy-photo robustness (a real-photo test set).
- Larger circuits.

## License

No license is selected yet; the owner will choose one before inviting reuse.

## Credits

Built by Abdur Rahman Eshan for the Meta hackathon, with Muse Code.
