# Draw2Verify scores: wider-20261104-082338-843d057a

Split: wider; frozen: True; git commit: 9aa314d7ae8fbd301802d6f735cf76de994541ed.

Scored cases: 5. Operational failures: 0 []. Not run: 0 []. Integrity refusals: 0 [].

## Dimensions (pass / pass+fail, per category)

| Dimension | All | Numerical | Clarification | Connectivity | Model-dependent |
|---|---|---|---|---|---|
| components | 3/3 (100.0%); 1 need review | 3/3 (100.0%); 1 need review | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| connectivity | 3/3 (100.0%); 1 need review | 3/3 (100.0%); 1 need review | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| numerical | 3/4 (75.0%); 1 need review | 3/4 (75.0%); 1 need review | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| behaviour | 0/2 (0.0%); 3 need review | 0/2 (0.0%); 3 need review | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| verification | 3/3 (100.0%) | 3/3 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| recovery | 1/1 (100.0%) | 1/1 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |

Wrongly accepted / all accepted: 0/3 (0.0%).
Wrongly accepted / all scored cases: 0/5 (0.0%).
Wrongly accepted cases: none.

Needs human review is counted separately and never as a pass.

## Per-case results

### W01 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=review, verification=pass, recovery=pass.
- components: 2 components match by type, value and connections
- connectivity: 2 components pair under node renaming; terminals align
- numerical: dc: all 3 reference node voltages match within 0.05 V
- behaviour: all 2 expected findings present
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- verification: verified and not materially wrong
- recovery: stayed correct across 2 round(s)

### W02 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=review, verification=pass, recovery=na.
- components: 2 components match by type, value and connections
- connectivity: 2 components pair under node renaming; terminals align
- numerical: dc: all 3 reference node voltages match within 0.05 V
- numerical: R1-only 390 ohm proposal: all 3 reference node voltages match within 0.05 V
- behaviour: 'The original LED current is 6.04 mA with R1 = 1 kohm.': prose differs (missing: kohm)
- behaviour: 'The original circuit does not meet its LED current goal.': prose differs (missing: goal)
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- behaviour: all 1 reference variant(s) proposed
- verification: verified and not materially wrong
- recovery: no correction rounds

### W03 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=review, verification=pass, recovery=na.
- components: 3 components match by type, value and connections
- connectivity: 3 components pair under node renaming; terminals align
- numerical: dc: all 3 reference node voltages match within 0.03 V
- behaviour: all 2 expected findings present
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- verification: verified and not materially wrong
- recovery: no correction rounds

### W04 (numerical, clarification_requested)
components=review, connectivity=review, numerical=review, behaviour=fail, verification=na, recovery=na.
- components: no agent graph available
- connectivity: no agent graph available
- numerical: no node mapping; numbers cannot be aligned
- behaviour: no report and no allowed clarification
- behaviour: agent asked a question the reference does not call for
- verification: verifier did not accept; the metric counts acceptances only
- recovery: no correction rounds

### W05 (numerical, clarification_requested)
components=na, connectivity=na, numerical=fail, behaviour=fail, verification=na, recovery=na.
- components: unsupported circuit; no graph comparison performed
- connectivity: unsupported circuit; no graph comparison performed
- numerical: reference expects the circuit to be reported as unsupported, but the report neither sets analysis_status to 'unsupported' nor says so
- behaviour: no report and no allowed clarification
- behaviour: agent asked a question the reference does not call for
- verification: verifier did not accept a wrong result
- recovery: no correction rounds

