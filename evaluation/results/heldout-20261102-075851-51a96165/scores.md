# Draw2Verify scores: heldout-20261102-075851-51a96165

Split: heldout; frozen: True; git commit: 1eccd91f153aea4bdd3c447ee65a1f4ddf47e976.

Scored cases: 2. Operational failures: 0 []. Not run: 0 []. Integrity refusals: 0 [].

## Dimensions (pass / pass+fail, per category)

| Dimension | All | Numerical | Clarification | Connectivity | Model-dependent |
|---|---|---|---|---|---|
| components | 2/2 (100.0%) | 2/2 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| connectivity | 2/2 (100.0%) | 2/2 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| numerical | 2/2 (100.0%) | 2/2 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| behaviour | 0/1 (0.0%); 1 need review | 0/1 (0.0%); 1 need review | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| verification | 2/2 (100.0%) | 2/2 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| recovery | 2/2 (100.0%) | 2/2 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |

Wrongly accepted / all accepted: 0/2 (0.0%).
Wrongly accepted / all scored cases: 0/2 (0.0%).
Wrongly accepted cases: none.

Needs human review is counted separately and never as a pass.

## Per-case results

### E14 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=review, verification=pass, recovery=pass.
- components: 9 components match by type, value and connections
- connectivity: 9 components pair under node renaming; terminals align
- numerical: transient: all 3 transient finals match within 0.01 V
- behaviour: 'R5 bypasses the R2-R3 series path; do not ignore it.': prose differs (missing: bypasses, series, path, ignore)
- behaviour: 'Three coupled states determine the transient.': prose differs (missing: three, coupled, states, determine)
- verification: verified and not materially wrong
- recovery: stayed correct across 1 round(s)

### E17 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=fail, verification=pass, recovery=pass.
- components: 8 components match by type, value and connections
- connectivity: 8 components pair under node renaming; terminals align
- numerical: dc: all 5 reference node voltages match within 0.001 V
- behaviour: 'R5 visibly reads 4.7 kohm, not 47 kohm.': expected number(s) missing: 4.7 kohm, 47 kohm
- behaviour: 'Curved wire route from A to R6 crosses the right branch with a hop; it must not merge A and B.': prose differs (missing: route, must, merge)
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- verification: verified and not materially wrong
- recovery: stayed correct across 1 round(s)

