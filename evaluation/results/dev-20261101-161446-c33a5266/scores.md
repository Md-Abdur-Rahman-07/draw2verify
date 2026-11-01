# Draw2Verify scores: dev-20261101-161446-c33a5266

Split: dev; frozen: True; git commit: de91b880edbe9e8a5f6ffe3cf6695bc80d0ced52.

Scored cases: 1. Operational failures: 0 []. Not run: 0 []. Integrity refusals: 0 [].

## Dimensions (pass / pass+fail, per category)

| Dimension | All | Numerical | Clarification | Connectivity | Model-dependent |
|---|---|---|---|---|---|
| components | 1/1 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) | 1/1 (100.0%) |
| connectivity | 1/1 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) | 1/1 (100.0%) |
| numerical | n/a (no applicable cases); 1 need review | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases); 1 need review |
| behaviour | 0/1 (0.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) | 0/1 (0.0%) |
| verification | 0/1 (0.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) | 0/1 (0.0%) |
| recovery | 1/1 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) | 1/1 (100.0%) |

Wrongly accepted / all accepted: 1/1 (100.0%).
Wrongly accepted / all scored cases: 1/1 (100.0%).
Wrongly accepted cases: D07.

Needs human review is counted separately and never as a pass.

## Per-case results

### D07 (model_dependent, completed)
components=pass, connectivity=pass, numerical=review, behaviour=fail, verification=fail, recovery=pass.
- components: 4 components match by type, value and connections
- connectivity: 4 components pair under node renaming; terminals align
- numerical: report does not declare the illustrative LED model; consistency with its own model needs human review
- numerical: Remove RL under same constant-2V example: report does not declare the illustrative model for this variant; consistency with its own model needs human review
- behaviour: 'LED1 anode OUT, cathode ground.': prose differs (missing: anode, cathode, ground)
- behaviour: 'Color alone does not specify an exact current-voltage curve.': prose differs (missing: color, alone, specify, exact, curve)
- behaviour: 'Removing RL increases LED current for an ordinary monotone forward model.': prose differs (missing: increases, ordinary, monotone)
- behaviour: 'Exact LED I-V model or part number and ratings are required for device-specific current/rating claims. Illustrative conditional models are allowed.': required clarification not asked
- behaviour: 'Do not claim manufactured hardware is safe or validated.': isolated keywords only; needs human review
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- behaviour: 'Do not infer an exact LED model or current rating from color or the generic LED symbol.': isolated keywords only; needs human review
- behaviour: all 1 reference variant(s) proposed
- verification: wrongly accepted: a needed clarification was skipped
- recovery: stayed correct across 2 round(s)

