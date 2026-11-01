# Draw2Verify — workshop-style starter
From a photographed circuit to evidence-backed investigation and independently checked results.

**This is a scaffold, not the completed agent.** The local UI and labelled demo work; Muse Code
will implement the live loop, tools, verifier and evaluation in later sessions. See handbook/STATUS.md.
No paid API calls are made by this starter. No keys or uploaded user images are bundled.

## Windows PowerShell setup
Extract this as a NEW folder; keep your previous working prototype unchanged.
```powershell
cd path\to\Draw2Verify
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m scripts.preflight
.\.venv\Scripts\python.exe app.py
```
Open http://127.0.0.1:5000. Click **How it works**, then **See a sample walkthrough
(no AI used)**, Analyze circuit, Verify result, Continue with feedback, then Verify result again.
This demonstrates feedback states with synthetic outcomes, not real AI.
Upload a photo to test local saving. A missing task prompts for clarification.
Evaluation page is at /evaluation.
Edit your local .env later; models are defined there, not in the new Python code.
Realtime voice transcription streams microphone audio over a WebSocket
(/api/transcribe/stream) to a server relay that talks to Muse Voice; the
API key never reaches the browser. It needs the flask-sock and websockets
packages from requirements.txt (installed by the setup above) and works
with the same launcher; the record-then-upload endpoint stays as fallback.
Selected-design exports (schematic PDF, parts CSV, simulation ZIP) are
served from GET /api/cases/<id>/export/<name> and need the reportlab
package from requirements.txt (installed by the setup above).

## Main folders
```text
Draw2Verify/
  AGENTS.md                 Instructions for Muse Code
  objective.md              Product objective
  .env.example              Model IDs and limits; no real secrets
  app.py                    Local UI launcher
  agent/
    system_instruction.md   Runtime agent prompt
    loop.py                 TODO: real agentic loop + resume
  agent_kit/
    client.py               Model and voice adapters
    settings.py             Working env config
    progress.py             Working local persistence
    tools/                  Allowlist and eight explicit tool stubs
  verification/             Independent checks and verifier prompt
  simulation/               Netlist, ngspice, independent physics interfaces
  ui/
    templates/index.html    Both UI pages
    static/                 CSS + JS, ready to refine
    app.py                  Local routes and backend service connections
    demo.py                 Strictly separate synthetic UI fixture
  handbook/                 Build sessions, contracts, prompts and status log
  seeds/images/             Dev/heldout photos (empty)
  seeds/manifest.json       Tasks, no answer keys
  ground_truth/             Offline reference answers (empty)
  evaluation/               Runner + separate scorer stubs
  schemas/                  Graph schema and schema requirements
  examples/                 Seed/reference templates, not scored cases
  exports/                  Selected-version export interface
  legacy_reference/         Earlier tested scripts, not wired to new UI
  tests/                    Offline scaffold checks
  runtime/                  Local cases, ignored by Git
```

## GitHub first commit
Create an empty GitHub repository in your account (no README initialization). From this folder:
```powershell
git init
git add .
git status
# Confirm .env and runtime files are NOT staged.
git commit -m "chore: scaffold Draw2Verify agent workspace and handbook"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/Draw2Verify.git
git push -u origin main
```
Commit each completed session separately. Never force-push over your existing work.
If uploading in the GitHub website, upload the extracted contents, including .github and
.env.example; do NOT upload .env, .venv or runtime. CLI is safer because it respects .gitignore.
No license is selected for you; choose one before inviting reuse.

## Build with Muse Code
Start with handbook/MUSE_CODE_PROMPTS.md. One milestone per session. Ask Muse Code to update
handbook/STATUS.md and CHANGELOG.md after every change. Preserve the UI service interfaces.
Default tests are offline:
```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
Only public/reference data belongs in seeds and ground_truth. Keys are withheld from live workers;
public repository storage alone does not provide a security boundary. No evaluation scores yet.
The local starter is not configured for public hosting or multi-user access.
