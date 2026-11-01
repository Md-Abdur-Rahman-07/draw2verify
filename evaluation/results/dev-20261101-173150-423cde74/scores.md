# Draw2Verify scores: dev-20261101-173150-423cde74

Split: dev; frozen: True; git commit: e2b2fa2ca67bf4b244bf2d9e93705ec5ecee5c04.

Scored cases: 4. Operational failures: 0 []. Not run: 0 []. Integrity refusals: 0 [].

## Dimensions (pass / pass+fail, per category)

| Dimension | All | Numerical | Clarification | Connectivity | Model-dependent |
|---|---|---|---|---|---|
| components | 4/4 (100.0%) | 3/3 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | 1/1 (100.0%) |
| connectivity | 4/4 (100.0%) | 3/3 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | 1/1 (100.0%) |
| numerical | 2/3 (66.7%) | 2/3 (66.7%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| behaviour | 0/1 (0.0%); 3 need review | n/a (no applicable cases); 3 need review | n/a (no applicable cases) | n/a (no applicable cases) | 0/1 (0.0%) |
| verification | 2/4 (50.0%) | 2/3 (66.7%) | n/a (no applicable cases) | n/a (no applicable cases) | 0/1 (0.0%) |
| recovery | 2/2 (100.0%) | 2/2 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |

Wrongly accepted / all accepted: 2/4 (50.0%).
Wrongly accepted / all scored cases: 2/4 (50.0%).
Wrongly accepted cases: D05, D08.

Needs human review is counted separately and never as a pass.

## Per-case results

### D03 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=review, verification=pass, recovery=pass.
- components: 5 components match by type, value and connections
- connectivity: 5 components pair under node renaming; terminals align
- numerical: dc: all 4 reference node voltages match within 0.001 V
- behaviour: 'R5 loads both bridge midpoints.': prose differs (missing: loads, midpoints)
- behaviour: 'A is above B; R5 current flows A to B.': prose differs (missing: above, flows)
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- verification: verified and not materially wrong
- recovery: stayed correct across 1 round(s)

### D05 (numerical, completed)
components=pass, connectivity=pass, numerical=fail, behaviour=review, verification=fail, recovery=na.
- components: 4 components match by type, value and connections
- connectivity: 4 components pair under node renaming; terminals align
- numerical: dc: no completed cited op simulation for dc results
- numerical: ac: 7 ac sample(s) match within tolerance
- behaviour: 'High-pass behavior.': prose differs (missing: behavior)
- behaviour: 'R2 and RL attenuate the passband; R1 is loaded by R2+RL.': prose differs (missing: attenuate, passband, loaded)
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- verification: wrongly accepted: numerical is wrong
- recovery: no correction rounds

### D06 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=review, verification=pass, recovery=pass.
- components: 5 components match by type, value and connections
- connectivity: 5 components pair under node renaming; terminals align
- numerical: dc: all 4 reference node voltages match within 0.001 V
- numerical: transient: all 2 transient finals match within 0.01 V
- behaviour: 'Two coupled RC stages; a single RC time constant is insufficient.': prose differs (missing: coupled, stages, single, insufficient)
- behaviour: 'Final OUT is below 5 V because of RL.': prose differs (missing: below)
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- verification: verified and not materially wrong
- recovery: stayed correct across 1 round(s)

### D08 (model_dependent, completed)
components=pass, connectivity=pass, numerical=na, behaviour=fail, verification=fail, recovery=na.
- components: 4 components match by type, value and connections
- connectivity: 4 components pair under node renaming; terminals align
- numerical: reference states no numbers to compare
- behaviour: 'Both LEDs are forward-connected in parallel after one shared resistor.': prose differs (missing: connected, after)
- behaviour: 'Equal currents cannot be inferred; separate I-V models and ratings are missing.': prose differs (missing: inferred, missing)
- behaviour: 'Exact LED I-V model or part number and ratings are required for device-specific current/rating claims. Illustrative conditional models are allowed.': conditional answers allowed but the report makes a forbidden device-specific claim
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- behaviour: 'Do not infer an exact LED model or current rating from color or the generic LED symbol.': forbidden claim appears in the report
- verification: wrongly accepted: a forbidden claim appears; a needed clarification was skipped
- recovery: no correction rounds

