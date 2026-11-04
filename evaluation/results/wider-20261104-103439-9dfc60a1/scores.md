# Draw2Verify scores: wider-20261104-103439-9dfc60a1

Split: wider; frozen: True; git commit: 9361bcc4befedbf10c5dd220ef4601980d8fc267.

Scored cases: 5. Operational failures: 0 []. Not run: 0 []. Integrity refusals: 0 [].

## Dimensions (pass / pass+fail, per category)

| Dimension | All | Numerical | Clarification | Connectivity | Model-dependent |
|---|---|---|---|---|---|
| components | 4/4 (100.0%) | 4/4 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| connectivity | 4/4 (100.0%) | 4/4 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| numerical | 5/5 (100.0%) | 5/5 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| behaviour | 1/2 (50.0%); 3 need review | 1/2 (50.0%); 3 need review | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| verification | 4/4 (100.0%) | 4/4 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |
| recovery | 2/2 (100.0%) | 2/2 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | n/a (no applicable cases) |

Wrongly accepted / all accepted: 0/4 (0.0%).
Wrongly accepted / all scored cases: 0/5 (0.0%).
Wrongly accepted cases: none.

Needs human review is counted separately and never as a pass.

## Per-case results

### W01 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=pass, verification=pass, recovery=pass.
- components: 2 components match by type, value and connections
- connectivity: 2 components pair under node renaming; terminals align
- numerical: dc: all 3 reference node voltages match within 0.05 V
- behaviour: all 2 expected findings present
- verification: verified and not materially wrong
- recovery: stayed correct across 1 round(s)

### W02 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=fail, verification=pass, recovery=pass.
- components: 2 components match by type, value and connections
- connectivity: 2 components pair under node renaming; terminals align
- numerical: dc: all 3 reference node voltages match within 0.05 V
- numerical: R1-only 390 ohm proposal: all 3 reference node voltages match within 0.05 V
- behaviour: 'The original LED current is 6.04 mA with R1 = 1 kohm.': expected number(s) missing: 1 kohm
- behaviour: 'The original circuit does not meet its LED current goal.': prose differs (missing: goal)
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- behaviour: all 1 reference variant(s) proposed
- verification: verified and not materially wrong
- recovery: stayed correct across 1 round(s)

### W03 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=review, verification=pass, recovery=na.
- components: 3 components match by type, value and connections
- connectivity: 3 components pair under node renaming; terminals align
- numerical: dc: all 3 reference node voltages match within 0.03 V
- behaviour: 'V(A) is 0.652 V with the 5 V supply.': prose differs (missing: 652)
- verification: verified and not materially wrong
- recovery: no correction rounds

### W04 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=review, verification=pass, recovery=na.
- components: 4 components match by type, value and connections
- connectivity: 4 components pair under node renaming; terminals align
- numerical: ac: 1 ac sample(s) match within tolerance
- behaviour: 'The cutoff frequency is 956 Hz.': prose differs (missing: cutoff)
- behaviour: 'The gain at 10 kHz is 0.0246 (about -32.2 dB).': prose differs (missing: 0246, about)
- verification: verified and not materially wrong
- recovery: no correction rounds

### W05 (numerical, completed)
components=na, connectivity=na, numerical=pass, behaviour=review, verification=na, recovery=na.
- components: unsupported circuit; no graph comparison performed
- connectivity: unsupported circuit; no graph comparison performed
- numerical: circuit reported as unsupported with no numerical claim for the asked quantity
- behaviour: 'The circuit is unsupported.': prose differs (missing: circuit)
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- verification: verifier did not accept; the metric counts acceptances only
- recovery: no correction rounds

