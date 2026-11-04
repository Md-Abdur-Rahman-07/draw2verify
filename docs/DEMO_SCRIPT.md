# Draw2Verify demo video script (~3 minutes)

Pitch line (open with this, on camera or as a title card): "Draw2Verify: an AI agent that won't give you an unverified circuit answer."

Setup before recording: the server is running (`python app.py`), the browser is open at http://127.0.0.1:5000, and you have a real phone photo of a hand-drawn sketch (a loaded divider works best; avoid LED cases for this video). The phone photo is the honest input: a fresh sketch the app has never seen.

## 0:00 — Upload a real photo, ask by voice

1. Drag the phone photo into the upload zone (show the preview).
2. Click the mic icon in the task box and speak the task; show the words appearing live in grey and committing to normal text when you stop. Example: "With an ideal 12 V supply, explain why OUT is not 6 V at DC. Propose an R1-only change to obtain 6 V."
3. Click **Analyze circuit**.

Say: "I photograph a hand-drawn sketch, ask by voice, and press one button. Muse Spark reads the drawing, asks when unsure, and grounds every claim in evidence and simulation."

## 0:30 — The investigation (speed up)

Speed up the agent's turns in the edit (show the live "Muse Spark analyzing" status line briefly at normal speed first, then 4x until the draft lands). Show the overview, the checklist, the schematic, and the simulation plot settling into place.

Say (voiceover): "Spark builds an evidence-linked circuit graph and runs real ngspice simulations, cross-checked by an independent solver."

## 1:00 — Blind reading: Spark versus Wonder

Open the Verification tab and show the blind-reading panel: Muse Spark's circuit next to Muse Wonder's blind reading, the per-component table, and the reader uncertainties.

Say: "Before anything is called verified, a second model re-reads the photo on its own. It never saw the task, the agent's graph, or its report. Agreement here is evidence, not proof."

## 1:25 — Verification catches an issue, correction fixes it

Click **Verify result**. Show "Muse Wonder verifying", then a failed check with its issue. Click **Continue with feedback**, let the agent fix the specific issue, and verify again to a pass.

If no live catch happens during recording, cut to the saved D10 case instead: the claims judge flagged a finding there, the agent fixed it in a correction round, and the re-verification passed. Show the failed check, the fix, and the pass.

Say: "Verification is allowed to fail. Each issue goes back with feedback until the report earns a pass — at most three rounds, then it honestly says it needs human review."

## Optional 15-second beat — Correction history

(Optional.) On the Evaluation page, open a case that was continued after your answer and scroll to its Correction history: the failed report first, then **Continue with feedback**, then the passed re-verification.

Say: "Every round is on record: failed, continued with feedback, passed."

## 2:00 — Compare, choose, download

Open the **Compare & simulate** tab: the comparison table shows the original at 4 V against the proposal at 6 V. Choose the proposal and download the three files: schematic PDF, parts CSV, simulation ZIP.

Say: "The original misses the goal, so the agent tested a separate proposal. I keep the original honest, pick the tested design, and download its schematic, parts list, and full simulation archive."

## 2:30 — Held-out results (10 seconds)

Show the evaluation page for 10 seconds: frozen held-out runs, per-case rows, and scores. Full numbers are in docs/EVALUATION_RESULTS.md.

Say: "On twenty held-out circuits it never tuned on: components and connectivity 18 of 18, numbers 15 of 17. Answer keys reviewed and approved by the author; the agent never sees them."

## 2:40 — Close

Say: "Draw2Verify: sketch it, ask it, and don't ship the answer until a second mind has checked it." End card: repository link.

## Backup plan (if the network fails)

Live analysis and verification need the model API. If the network drops:

1. Say: "The live models need a connection, so I will show saved work."
2. Open finished cases from the left sidebar: a verified divider case (overview, blind-reading panel, five passing checks, Compare & simulate with the 4 V to 6 V table) and the saved D10 correction-round case.
3. Show the evaluation page with the stored held-out results, and offer the downloaded schematic PDF, parts CSV, and simulation ZIP from disk.
