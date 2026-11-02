# Draw2Verify demo script (3 minutes)

Setup before the demo: the server is running (`python app.py`), the browser
is open at http://127.0.0.1:5000, and the demo images are at hand in
`seeds/images/dev/`. Keep this pace: about 30 seconds per beat.

## (a) 0:00 — Upload, speak, analyze

Clicks:

1. Drag `seeds/images/dev/dev_01_loaded_divider.png` into the upload zone
   (check the preview appears).
2. Click the mic icon inside the task box and say the task (watch your words
   appear live in grey inside the box; they commit to normal text when you
   stop): "With an ideal 12 V supply, explain why OUT is not 6 V at DC.
   Propose an R1-only change to obtain 6 V, retaining both loads and the
   capacitor."
3. Click **Analyze circuit**. Watch the live status line above the buttons:
   "Muse Spark analyzing · turn N of 30 · last turn … tokens".

Say: "I photograph a hand-drawn circuit, ask a question by voice, and one
click starts the investigation. Muse Spark reads the drawing, asks when it
is unsure, and builds an evidence-linked circuit graph with simulations."

## (b) 0:50 — Overview, checklist, schematic, plot

Clicks:

1. Point at the five-step overview card (Analysis, Verification, Design,
   Usage, Downloads).
2. Open the checklist: each item is supported by evidence.
3. Show the auto-drawn schematic of the graph (a new layout, never a copy
   of the photo).
4. Show the Simulation results plot from the real ngspice run.

Say: "Everything the agent claims is linked to evidence and simulation.
The schematic is drawn from the reconstructed graph, and the plot comes
from a real ngspice simulation, cross-checked by an independent solver."

## (c) 1:30 — Verify result

Clicks:

1. Click **Verify result**. Watch the status line change to
   "Muse Wonder verifying".
2. Open the Verification tab: all five checks pass — structure,
   simulation, checklist, image, claims.

Say: "A second model, Muse Wonder, now verifies independently: a blind
second reading of the drawing, evidence and number checks, and a claims
review. Verified here means supported by evidence and simulation."

## (d) 2:00 — Compare, choose, download

Clicks:

1. Open the **Compare & simulate** tab: the original gives OUT = 4 V
   (the load parallels R2), while proposal A1 with R1 = 5 kOhm gives 6 V.
2. Choose the proposal as the selected design.
3. Download the three files: schematic PDF, parts CSV, simulation ZIP.

Say: "The original misses the goal, so the agent tested a proposal as a
separate design. I keep the original honest, pick the tested proposal,
and download its schematic, parts list, and full simulation archive."

## (e) 2:30 — Asking user + evaluation page

Clicks:

1. Open a saved D10 case from the sidebar (`dev_10_unclear_value.png`):
   the C1 value is smudged, so the agent asked the user instead of
   guessing. Show the question and the answer box.
2. Open the evaluation page: show the frozen held-out runs, per-case rows,
   and scores (components 18/18 and connectivity 18/18 across the main
   run plus the operational re-run; full numbers in
   docs/EVALUATION_RESULTS.md).

Say: "When the drawing is genuinely unreadable, the agent asks instead of
guessing. And the evaluation page shows the frozen held-out runs with
their scores — the agent never sees the answer keys."

## Backup plan (if the network fails)

Live analysis and verification need the model API. If the network drops:

1. Say: "The live models need a connection, so I will show saved work."
2. Open finished cases from the left sidebar: the D01 verified case
   (overview, schematic, plot, five passing checks, Compare & simulate
   with original 4 V vs proposal 6 V) and the D10 asked-user case.
3. Show the evaluation page with the stored held-out results, and offer
   the downloaded schematic PDF, parts CSV, and simulation ZIP from disk.
