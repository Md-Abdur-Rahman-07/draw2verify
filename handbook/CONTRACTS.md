# Implementation contracts
## Runtime layout (ignored by Git)
runtime/runs/<uuid>/case.json, original.png, evidence/, graphs/vN.json,
simulations/<id>/netlist.cir + result.json + samples.json + logs,
reports/vN.json, verification/vN.json, exports/.
All paths are server-owned and resolved under this case; do not accept arbitrary client paths.

## UI API
GET /api/cases; POST /api/cases (multipart image, task); GET /api/cases/<id>.
POST /api/cases/<id>/task {task}; POST /api/cases/<id>/investigate;
POST /api/cases/<id>/verify; POST /api/cases/<id>/continue;
POST /api/cases/<id>/select {selected: original|proposal}.
POST /api/transcribe (audio); GET /api/evaluation; POST /api/evaluation/run.
Current live service calls return 501 with not_implemented. Replace with background jobs in M2.
Never route an uploaded live case through demo functions.

## Stored data
Case: id, mode, task, status, revision, selected, versions, checklist, findings, events,
verification, correction_count, created_at, updated_at. Add migrations when changing shape.
Graph schema in schemas/graph.schema.json; examples are not evaluation answer keys.
Report findings require evidence IDs and graph version; simulation result requires graph version,
analysis/settings/model hashes, units, actual artifact references, assumptions and completion status.
Verification: status + per-check outcomes + issues + graph/report versions; absent checks fail closed.
Goal status and verification status are separate. Simulation can precede independent verification.

## UI integration
Render uploaded data as text, not innerHTML. Keep demo watermark and provenance. Disable final
exports until package service exists. UI snapshot is a developer preview, not a construction file.
