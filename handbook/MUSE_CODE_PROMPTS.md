# Copy one prompt per session
## Session 1: adapters
Read AGENTS.md, objective.md, handbook/STATUS.md and handbook/01_MODEL_ADAPTERS.md. Implement only
Meta adapters and sanitized tests using my playground exports. Ask for missing API specifications,
not my secret key. Keep model IDs in env. Run tests; update handbook status and changelog.
## Session 2: agent loop
Read AGENTS.md and handbook/02_AGENT_LOOP.md. Implement true tool selection, persistence and resume
against the existing interfaces, with fake-model tests. Do not implement a fixed Spark→Wonder chain.
Use tool stubs to test boundaries, never dummy successful tool results in live mode. Update handbook.
## Session 3: tools
Read handbook/03_TOOLS_AND_SIMULATION.md. Implement tools in small tested milestones, beginning with
evidence and versioned graphs. Port useful logic from legacy_reference after reviewing limitations.
Then add supported ngspice analyses and real sampled plots. Keep unclear circuits explicit.
## Session 4: independent verifier
Read handbook/04_VERIFICATION.md and verification/system_instruction.md. Implement checklist,
deterministic checks, blind second reading, claim review, and bounded feedback. Test false passes,
stale results and malformed responses. Wire Verify and Continue without changing the workflow.
## Session 5: evaluation and exports
Read handbook/05_EVALUATION.md and 06_EXPORTS_AND_DEPLOYMENT.md. Build hidden-reference scoring,
then selected-version exports. Do not invent seed answers or publish unmeasured scores.

At the end of EACH session: show changed files, completed tests, remaining limitations, update
STATUS.md and CHANGELOG.md, and suggest one commit message. Do not claim unfinished work is done.
