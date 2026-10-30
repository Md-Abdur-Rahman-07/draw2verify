# Implementation status
## Working now
- Two UI pages: investigation and evaluation; responsive plain HTML/CSS/JS.
- Local image upload validation, case creation/history, task clarification, event display.
- Explicit demo draft → failed review → feedback → revised draft → demo pass.
- Original/proposal selection; demo-only snapshot download.
- Config loading, atomic case saves, tool allowlist, starter graph JSON schema, offline CI tests.

## Not implemented
- Meta model requests and voice transcription; agent-selected tool loop and resume.
- Live graph editing, evidence tools, ngspice integration and interactive simulation plots.
- Independent verifier and retry policy; ground-truth scorer and suite runner.
- Production schematic/BOM/simulation exports; deployment/authentication/multi-user isolation.

The preserved legacy scripts are optional references, NOT wired into this starter's live backend.
Do not publish demo values as evaluation scores or verified results.

## Progress log
2026-10-31: scaffold created. Append milestone, files, tests, limitations, and next task here.

Validation: 9 offline tests passed (routes, upload/clarification, persistence, demo feedback, live/demo separation, missing verifier, empty evaluation, path/tool restrictions). Python compile and JavaScript syntax checks passed. Browser visual review and live model/ngspice tests were not performed for this scaffold.
