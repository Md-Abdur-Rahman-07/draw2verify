# Milestone 6 — exports and deployment
User selects Original or Tested proposal; no selection silently overwrites the source.
Export chosen immutable version: schematic PDF, parts CSV, simulation ZIP. Keep relevant test
status, assumptions, models, version hashes, simulation settings and reproducibility instructions.
A failed original can be exported with its actual status; never relabel it passed because selected.
Do not suggest arbitrary component ratings as confirmed. This is not PCB routing or manufacturing.
Use precise graph-based drawing, not image generation for electrical topology.

Local Flask starter binds 127.0.0.1, debug off. Do not expose it on a public server as-is.
Deployment needs authentication, per-user case authorization, job isolation/queue, upload and API
budgets, secure artifact serving, retention policy, and ngspice installed on the host/container.
Keys stay in server environment; browser never receives them. Exclude runtime and .env from Git.
