# Draw2Verify

Photograph a hand-drawn circuit and ask a question by text or voice. Muse Spark investigates: it reads the drawing, asks when unsure, builds an evidence-linked circuit graph, runs ngspice simulations, and tests proposals. Muse Wonder then verifies independently with a blind second reading of the image, evidence and number checks, and a claims review. Feedback rounds fix specific issues, and the user chooses the original or a tested proposal and downloads a schematic PDF, parts CSV, and simulation ZIP.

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

A first-time user needs one click: upload the drawing, describe the task, and press **Analyze circuit**. clarification answers, correction rounds, and design selection stay on the same page.

## Models and tools

- **Muse Spark 1.3** — the investigating agent and the image reader (reads the drawing, builds the graph, runs simulations, writes the draft).
- **Muse Wonder 1.0** — the independent verifier (blind second image reading, evidence and number checks, claims review).
- **Muse Voice transcribe 1.0** — real-time voice input with a record-then-upload fallback.
- **ngspice** — the only non-model tool: op, dc, transient, and ac simulation, cross-checked by an independent physics solver.

Model IDs live only in `.env` (see `.env.example`).

## Evaluation summary

Full results: [docs/EVALUATION_RESULTS.md](docs/EVALUATION_RESULTS.md).

We tested Draw2Verify on 20 held-out circuit test images it had never been tuned on, plus 10 development images used for practice. The agent and the verifier never see the answer keys; a separate scorer compares the saved outputs afterwards. The answer keys were prepared with assistant help and were reviewed and approved by the project author (Abdur Rahman Eshan) on 2026-10-31.

Headline numbers, copied from the results document:

- Main held-out run: 18 of 20 cases scored. Components 16/16 and connectivity 16/16 correct. Numerical results 13/15, verification 13/15. Two cases (E14, E17) stopped on operational failures, not circuit errors. Two verified cases (E16, E20) counted as wrongly accepted; both are LED cases where the scorer compared against the reference's illustrative constant-2 V LED example while the agent used its declared LED_RED_GENERIC model (about 1.92 V). The raw score stands as produced.
- Operational re-run of E14 and E17 with the same code: both completed and verified (numerical 2/2, verification 2/2).
- Combined view (main run plus re-run, labelled as such): all 20 cases scored; components 18/18, connectivity 18/18, numerical 15/17, verification 15/17, wrongly accepted 2.
- Behaviour wording is the weakest measured point: most behaviour items need human review (16 of 20 combined) because the scorer matches exact wording and number strings.

Limitations of the evaluation:

- Small sample: 20 held-out cases (18 in the main run plus 2 in the operational re-run).
- Prepared clean drawings, not messy photos.
- Author-reviewed keys (Abdur Rahman Eshan, 2026-10-31), not independent third-party review.
- Supported circuit scope only: loaded resistor networks, RC timing/filter circuits, and LED current limiting with explicit models. Unsupported circuits are identified, not forced into dividers.
- Single run per case (E14 and E17 ran twice only because the first attempts failed operationally).
- Token usage is reported in tokens only.

## Setup

You need Python 3.12 and ngspice. The test suite is offline.

### Windows (PowerShell)

```powershell
cd path\to\Draw2Verify
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Install ngspice: download the Spice64 zip, extract it to `C:\Spice64`, and set `NGSPICE_PATH=C:\Spice64\bin\ngspice_con.exe` in your `.env` file (next step).

```powershell
Copy-Item .env.example .env
# Edit .env: fill in MODEL_API_KEY, the model ids, and NGSPICE_PATH.
.\.venv\Scripts\python.exe scripts/preflight.py
.\.venv\Scripts\python.exe app.py
```

### macOS / Linux

```bash
cd path/to/Draw2Verify
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Install ngspice: on macOS `brew install ngspice`; on Linux `sudo apt install ngspice`. Put the binary path in `NGSPICE_PATH` in your `.env` file.

```bash
cp .env.example .env
# Edit .env: fill in MODEL_API_KEY, the model ids, and NGSPICE_PATH.
.venv/bin/python scripts/preflight.py
.venv/bin/python app.py
```

Then open http://127.0.0.1:5000. `preflight.py` checks your settings without sending any requests. Never commit `.env`, `.venv`, or `runtime/`.

Tests (offline, no network calls):

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Running the evaluation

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

The runner never reads the answer keys; the scorer loads them only after the run's outputs are saved. The evaluation page in the UI offers the same run/score flow.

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
  docs/                     Evaluation results + demo script
  handbook/                 Build guides, contracts, status log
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

## Known limitations

- Supported scope only: loaded resistor networks, RC timing/filter circuits, and LED current limiting with explicit models. Other circuits are identified as unsupported.
- Single local user, one analysis job at a time.
- Schematic auto-layout suits small circuits; wide drawings shrink to fit.
- Measurement limits of the held-out runs (sample size, clean drawings, author-reviewed keys) are listed under Evaluation summary above.

## License

No license is selected yet; the owner will choose one before inviting reuse.

## Credits

Built by Abdur Rahman Eshan for the Meta hackathon, with Muse Code.
