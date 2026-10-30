# Draw2Verify handbook
This is an original project scaffold inspired by the workshop separation of agent_kit,
agent loop, tools, independent checks, and saved progress. It does not bundle workshop code.

## Read in order
1. ../README.md — setup and GitHub first commit
2. ../objective.md — product behavior
3. STATUS.md — what actually exists
4. 01_MODEL_ADAPTERS.md → 02_AGENT_LOOP.md → 03_TOOLS_AND_SIMULATION.md
5. 04_VERIFICATION.md → 05_EVALUATION.md → 06_EXPORTS_AND_DEPLOYMENT.md
6. CONTRACTS.md and MUSE_CODE_PROMPTS.md during implementation

## Architecture
UI → local service → agent loop → allowlisted tools → evidence/graph/simulation artifacts.
Verify button → independent verification service → saved feedback.
Continue button → saved loop + feedback → revised draft → verification again.
Evaluation runner → same live workflow → isolated post-run scorer with answer keys.

The starter UI works for upload, local history, clarification input, and labelled demo screens.
It is not the completed circuit analysis product. Live buttons return an honest unimplemented
message until adapters and backend services are built. The UI should be refined, not discarded.
