# Draw2Verify scores: wider-20261104-094810-71a339b6

Split: wider; frozen: True; git commit: f3bb33d7f11acd62df90bc6a6b5d35d1705ffb0b.

Scored cases: 4. Operational failures: 0 []. Not run: 0 []. Integrity refusals: 0 [].

## Dimensions (pass / pass+fail, per category)

| Dimension | All | Numerical | Clarification | Connectivity | Model-dependent |
|---|---|---|---|---|---|
| components | 3/3 (100.0%) | 3/3 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| connectivity | 3/3 (100.0%) | 3/3 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| numerical | 4/4 (100.0%) | 4/4 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| behaviour | 0/1 (0.0%); 3 need review | 0/1 (0.0%); 3 need review | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| verification | 3/3 (100.0%) | 3/3 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| recovery | 2/2 (100.0%); 1 need review | 2/2 (100.0%); 1 need review | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |

Wrongly accepted / all accepted: 0/3 (0.0%).
Wrongly accepted / all scored cases: 0/4 (0.0%).
Wrongly accepted cases: none.

Needs human review is counted separately and never as a pass.

## Per-case results

### W01 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=review, verification=pass, recovery=pass.
- components: 2 components match by type, value and connections
- connectivity: 2 components pair under node renaming; terminals align
- numerical: dc: all 3 reference node voltages match within 0.05 V
- behaviour: 'The DC current through D1 is 13.57 mA with the 5 V supply.': prose differs (missing: supply)
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- verification: verified and not materially wrong
- recovery: stayed correct across 2 round(s)

### W02 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=fail, verification=pass, recovery=na.
- components: 2 components match by type, value and connections
- connectivity: 2 components pair under node renaming; terminals align
- numerical: dc: all 3 reference node voltages match within 0.05 V
- numerical: R1-only 390 ohm proposal: all 3 reference node voltages match within 0.05 V
- behaviour: 'The original LED current is 6.04 mA with R1 = 1 kohm.': expected number(s) missing: 1 kohm
- behaviour: 'The original circuit does not meet its LED current goal.': prose differs (missing: goal)
- behaviour: all 1 reference variant(s) proposed
- verification: verified and not materially wrong
- recovery: no correction rounds

### W03 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=review, verification=pass, recovery=pass.
- components: 3 components match by type, value and connections
- connectivity: 3 components pair under node renaming; terminals align
- numerical: dc: all 3 reference node voltages match within 0.03 V
- behaviour: 'V(A) is 0.652 V with the 5 V supply.': prose differs (missing: 652)
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- verification: verified and not materially wrong
- recovery: stayed correct across 1 round(s)

### W05 (numerical, completed)
components=na, connectivity=na, numerical=pass, behaviour=review, verification=na, recovery=review.
- components: unsupported circuit; no graph comparison performed
- connectivity: unsupported circuit; no graph comparison performed
- numerical: circuit reported as unsupported with no numerical claim for the asked quantity
- behaviour: 'The circuit is unsupported.': prose differs (missing: circuit)
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- verification: verifier did not accept; the metric counts acceptances only
- recovery: initial or final correctness needs human review

