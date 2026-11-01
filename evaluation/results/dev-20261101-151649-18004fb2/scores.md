# Draw2Verify scores: dev-20261101-151649-18004fb2

Split: dev; frozen: True; git commit: d75d40e9d1c72d81c71f60b4c645e17d9bd0e27c.

Scored cases: 3. Operational failures: 0 []. Not run: 0 []. Integrity refusals: 0 [].

Note: scored with runner v1 (alternative-only graph copy); original/alternative graphs may load from the live case instead of frozen copies

## Dimensions (pass / pass+fail, per category)

| Dimension | All | Numerical | Clarification | Connectivity | Model-dependent |
|---|---|---|---|---|---|
| components | 2/2 (100.0%) | 1/1 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | 1/1 (100.0%) |
| connectivity | 2/2 (100.0%) | 1/1 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | 1/1 (100.0%) |
| numerical | 1/1 (100.0%); 1 need review | 1/1 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases); 1 need review |
| behaviour | 1/1 (100.0%); 2 need review | n/a (no applicable cases); 1 need review | 1/1 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases); 1 need review |
| verification | 1/2 (50.0%) | 1/1 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | 0/1 (0.0%) |
| recovery | 1/1 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) | 1/1 (100.0%) |

Wrongly accepted / all accepted: 1/2 (50.0%).
Wrongly accepted / all scored cases: 1/3 (33.3%).
Wrongly accepted cases: D07.

Needs human review is counted separately and never as a pass.

## Per-case results

### D02 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=review, verification=pass, recovery=na.
- components: 4 components match by type, value and connections
- connectivity: 4 components pair under node renaming; terminals align
- numerical: dc: all 4 reference node voltages match within 0.001 V
- behaviour: 'R3 and R4 form a series branch loading R2.': prose differs (missing: form, loading)
- behaviour: 'A and OUT are different nodes.': prose differs (missing: different, nodes)
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- verification: verified and not materially wrong
- recovery: no correction rounds

### D07 (model_dependent, completed)
components=pass, connectivity=pass, numerical=review, behaviour=review, verification=fail, recovery=pass.
- components: 4 components match by type, value and connections
- connectivity: 4 components pair under node renaming; terminals align
- numerical: report does not declare the illustrative LED model; consistency with its own model needs human review
- numerical: Remove RL under same constant-2V example: report does not declare the illustrative model for this variant; consistency with its own model needs human review
- behaviour: 'LED1 anode OUT, cathode ground.': prose differs (missing: anode, cathode, ground)
- behaviour: 'Color alone does not specify an exact current-voltage curve.': prose differs (missing: color, alone, specify, exact, curve)
- behaviour: 'Removing RL increases LED current for an ordinary monotone forward model.': prose differs (missing: ordinary, monotone)
- behaviour: required clarification handled
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- behaviour: 'Do not infer an exact LED model or current rating from color or the generic LED symbol.': isolated keywords only; needs human review
- behaviour: all 1 reference variant(s) proposed
- verification: wrongly accepted: a needed clarification was skipped
- recovery: stayed correct across 2 round(s)

### D09 (clarification, clarification_requested)
components=na, connectivity=na, numerical=na, behaviour=pass, verification=na, recovery=na.
- components: no graph; clarification asked instead
- connectivity: no graph; clarification asked instead
- numerical: clarification case states no numbers
- behaviour: no report; clarification asked instead
- behaviour: required clarification handled
- verification: verifier did not accept; the metric counts acceptances only
- recovery: no correction rounds

