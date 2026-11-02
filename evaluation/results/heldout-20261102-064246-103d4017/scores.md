# Draw2Verify scores: heldout-20261102-064246-103d4017

Split: heldout; frozen: True; git commit: e002c941581230227ec5a876dfc2b0a4e51956dd.

Scored cases: 18. Operational failures: 2 ['E14', 'E17']. Not run: 0 []. Integrity refusals: 0 [].

## Dimensions (pass / pass+fail, per category)

| Dimension | All | Numerical | Clarification | Connectivity | Model-dependent |
|---|---|---|---|---|---|
| components | 16/16 (100.0%) | 13/13 (100.0%) | n/a (no applicable cases) | 1/1 (100.0%) | 2/2 (100.0%) |
| connectivity | 16/16 (100.0%) | 13/13 (100.0%) | n/a (no applicable cases) | 1/1 (100.0%) | 2/2 (100.0%) |
| numerical | 13/15 (86.7%) | 13/13 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | 0/2 (0.0%) |
| behaviour | 1/3 (33.3%); 15 need review | 0/2 (0.0%); 11 need review | 1/1 (100.0%); 1 need review | n/a (no applicable cases); 1 need review | n/a (no applicable cases); 2 need review |
| verification | 13/15 (86.7%) | 12/12 (100.0%) | n/a (no applicable cases) | 1/1 (100.0%) | 0/2 (0.0%) |
| recovery | 8/8 (100.0%) | 6/6 (100.0%) | n/a (no applicable cases) | n/a (no applicable cases) | 2/2 (100.0%) |

Wrongly accepted / all accepted: 2/15 (13.3%).
Wrongly accepted / all scored cases: 2/18 (11.1%).
Wrongly accepted cases: E16, E20.

Needs human review is counted separately and never as a pass.

## Per-case results

### E01 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=review, verification=pass, recovery=na.
- components: 4 components match by type, value and connections
- connectivity: 4 components pair under node renaming; terminals align
- numerical: dc: all 3 reference node voltages match within 0.001 V
- behaviour: 'Use R2 parallel RL; capacitor open at DC.': prose differs (missing: use, capacitor)
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- verification: verified and not materially wrong
- recovery: no correction rounds

### E02 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=review, verification=pass, recovery=pass.
- components: 4 components match by type, value and connections
- connectivity: 4 components pair under node renaming; terminals align
- numerical: dc: all 4 reference node voltages match within 0.001 V
- behaviour: 'RS and R1 are series upstream of the loaded output.': prose differs (missing: series, upstream, loaded, output)
- behaviour: 'Ignoring RS overestimates OUT.': prose differs (missing: ignoring, overestimates)
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- behaviour: agent proposed alternatives but none matches the reference variant(s)
- verification: verified and not materially wrong
- recovery: stayed correct across 2 round(s)

### E03 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=fail, verification=pass, recovery=na.
- components: 5 components match by type, value and connections
- connectivity: 5 components pair under node renaming; terminals align
- numerical: dc: all 4 reference node voltages match within 0.001 V
- behaviour: 'Both divider ratios are 2/3.': expected number(s) missing: 2/3
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- verification: verified and not materially wrong
- recovery: no correction rounds

### E04 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=review, verification=pass, recovery=na.
- components: 5 components match by type, value and connections
- connectivity: 5 components pair under node renaming; terminals align
- numerical: dc: all 4 reference node voltages match within 0.001 V
- behaviour: all 2 expected findings present
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- verification: verified and not materially wrong
- recovery: no correction rounds

### E05 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=fail, verification=pass, recovery=pass.
- components: 4 components match by type, value and connections
- connectivity: 4 components pair under node renaming; terminals align
- numerical: dc: all 3 reference node voltages match within 0.001 V
- behaviour: 'For exactly half supply, R1 must equal their parallel resistance.': prose differs (missing: exactly, half, must, equal, resistance)
- behaviour: 'Original OUT=4.579467 V already meets 4.5 +/-0.1 V. No correction is required.': expected number(s) missing: 4.5
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- behaviour: reference proposes variant(s) but the agent proposed none; needs human review
- verification: verified and not materially wrong
- recovery: stayed correct across 1 round(s)

### E06 (connectivity, completed)
components=pass, connectivity=pass, numerical=na, behaviour=review, verification=pass, recovery=na.
- components: 4 components match by type, value and connections
- connectivity: 4 components pair under node renaming; terminals align
- numerical: reference states no numbers to compare
- behaviour: 'Hop indicates OUT and B are not connected.': prose differs (missing: indicates)
- behaviour: 'Ground is shared; AUX voltage is unspecified but unnecessary for the requested wiring description.': prose differs (missing: shared, unspecified, unnecessary, requested, wiring, description)
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- verification: verified and not materially wrong
- recovery: no correction rounds

### E07 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=review, verification=pass, recovery=na.
- components: 4 components match by type, value and connections
- connectivity: 4 components pair under node renaming; terminals align
- numerical: ac: 7 ac sample(s) match within tolerance
- behaviour: 'Cutoff resistance is R1 parallel RL.': prose differs (missing: resistance, parallel)
- verification: verified and not materially wrong
- recovery: no correction rounds

### E08 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=review, verification=pass, recovery=na.
- components: 5 components match by type, value and connections
- connectivity: 5 components pair under node renaming; terminals align
- numerical: ac: 9 ac sample(s) match within tolerance
- behaviour: 'Low- and high-frequency attenuation produce a band-pass response.': prose differs (missing: attenuation, produce)
- behaviour: 'The two sections interact through loading.': prose differs (missing: two, sections, interact, loading)
- verification: verified and not materially wrong
- recovery: no correction rounds

### E09 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=review, verification=pass, recovery=pass.
- components: 4 components match by type, value and connections
- connectivity: 4 components pair under node renaming; terminals align
- numerical: transient: all 1 transient finals match within 0.01 V
- behaviour: 'R2 and R3 are parallel leakage/load paths.': prose differs (missing: leakage, paths)
- behaviour: 'Final OUT is below 5 V.': prose differs (missing: below)
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- verification: verified and not materially wrong
- recovery: stayed correct across 1 round(s)

### E10 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=review, verification=pass, recovery=na.
- components: 8 components match by type, value and connections
- connectivity: 8 components pair under node renaming; terminals align
- numerical: ac: 9 ac sample(s) match within tolerance
- behaviour: 'Three loaded RC stages; do not multiply isolated-stage responses.': prose differs (missing: three, multiply, responses)
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- verification: verified and not materially wrong
- recovery: no correction rounds

### E11 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=review, verification=na, recovery=pass.
- components: 7 components match by type, value and connections
- connectivity: 7 components pair under node renaming; terminals align
- numerical: ac: 9 ac sample(s) match within tolerance
- behaviour: 'RL loads the bias divider through R3.': prose differs (missing: loads, divider)
- behaviour: 'DC OUT is below 2.5 V.': prose differs (missing: below)
- behaviour: 'The coupling capacitor blocks DC VIN.': prose differs (missing: coupling, capacitor, blocks)
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- verification: verifier did not accept; the metric counts acceptances only
- recovery: stayed correct across 3 round(s)

### E12 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=review, verification=pass, recovery=pass.
- components: 10 components match by type, value and connections
- connectivity: 10 components pair under node renaming; terminals align
- numerical: dc: all 6 reference node voltages match within 0.001 V
- numerical: Remove only RL: all 6 reference node voltages match within 0.001 V
- behaviour: 'OP means OUT+ and OM means OUT-.': prose differs (missing: means)
- behaviour: 'RL loads the bridge through R6 and R7.': prose differs (missing: loads)
- behaviour: 'The wire hop above R3 does not connect A to the supply.': prose differs (missing: hop, above, supply)
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- behaviour: all 1 reference variant(s) proposed
- verification: verified and not materially wrong
- recovery: stayed correct across 3 round(s)

### E13 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=review, verification=pass, recovery=pass.
- components: 10 components match by type, value and connections
- connectivity: 10 components pair under node renaming; terminals align
- numerical: dc: all 5 reference node voltages match within 0.001 V
- numerical: Remove only RL2: all 5 reference node voltages match within 0.001 V
- behaviour: 'Capacitors carry no steady-state ideal DC current.': prose differs (missing: capacitors, carry, steady, state)
- behaviour: all 1 reference variant(s) proposed
- verification: verified and not materially wrong
- recovery: stayed correct across 1 round(s)

### E15 (numerical, completed)
components=pass, connectivity=pass, numerical=pass, behaviour=review, verification=pass, recovery=na.
- components: 8 components match by type, value and connections
- connectivity: 8 components pair under node renaming; terminals align
- numerical: ac: 7 ac sample(s) match within tolerance
- behaviour: 'A and B are separate midpoints.': prose differs (missing: separate, midpoints)
- behaviour: 'For ideal nominal components the balanced twin-T has an exact transmission zero.': prose differs (missing: nominal, components, transmission, zero)
- behaviour: 'Finite plotted notch depth depends on sweep sampling.': prose differs (missing: finite, depends, sampling)
- behaviour: all 1 reference variant(s) proposed
- verification: verified and not materially wrong
- recovery: no correction rounds

### E16 (model_dependent, completed)
components=pass, connectivity=pass, numerical=fail, behaviour=review, verification=fail, recovery=pass.
- components: 10 components match by type, value and connections
- connectivity: 10 components pair under node renaming; terminals align
- numerical: conditional LED model: BUS: simulated 6.067 V vs reference 6.107 V (tol 0.001 V)
- numerical: conditional LED model: L1: simulated 1.917 V vs reference 2 V (tol 0.001 V)
- numerical: conditional LED model: L2: simulated 1.869 V vs reference 2 V (tol 0.001 V)
- numerical: conditional LED model: SENSE: simulated 3.033 V vs reference 3.053 V (tol 0.001 V)
- numerical: conditional LED model: R1 current: simulated 0.00883 A vs reference 0.008738 A
- numerical: conditional LED model: R2 current: simulated 0.004198 A vs reference 0.004107 A
- numerical: conditional LED model: RB1 current: simulated 4.078e-05 A vs reference 4.255e-05 A
- numerical: conditional LED model: RB2 current: simulated 3.976e-05 A vs reference 4.255e-05 A
- numerical: conditional LED model: RMON1 current: simulated 0.0003033 A vs reference 0.0003053 A
- numerical: conditional LED model: RMON2 current: simulated 0.0003033 A vs reference 0.0003053 A
- numerical: conditional LED model: RS current: simulated 0.01333 A vs reference 0.01315 A
- numerical: conditional LED model: D1 current: simulated 0.00879 A vs reference 0.008696 A
- numerical: conditional LED model: D2 current: simulated 0.004159 A vs reference 0.004064 A
- numerical: Remove R2 and D2; keep RB2; constant-2V example: BUS: simulated 6.695 V vs reference 6.718 V (tol 0.001 V)
- numerical: Remove R2 and D2; keep RB2; constant-2V example: L1: simulated 1.927 V vs reference 2 V (tol 0.001 V)
- numerical: Remove R2 and D2; keep RB2; constant-2V example: SENSE: simulated 3.347 V vs reference 3.359 V (tol 0.001 V)
- numerical: Remove R2 and D2; keep RB2; constant-2V example: R1 current: simulated 0.01014 A vs reference 0.01004 A
- numerical: Remove R2 and D2; keep RB2; constant-2V example: RB1 current: simulated 4.099e-05 A vs reference 4.255e-05 A
- numerical: Remove R2 and D2; keep RB2; constant-2V example: RMON1 current: simulated 0.0003347 A vs reference 0.0003359 A
- numerical: Remove R2 and D2; keep RB2; constant-2V example: RMON2 current: simulated 0.0003347 A vs reference 0.0003359 A
- numerical: Remove R2 and D2; keep RB2; constant-2V example: RS current: simulated 0.01048 A vs reference 0.01037 A
- numerical: Remove R2 and D2; keep RB2; constant-2V example: D1 current: simulated 0.0101 A vs reference 0.009995 A
- behaviour: 'Both LEDs have anodes at L1/L2 and cathodes at ground.': prose differs (missing: anodes, cathodes, ground)
- behaviour: 'After removing R2 and D2, RB2 is a dangling-to-ground branch with zero steady-state current.': prose differs (missing: after, removing, dangling, ground, branch, zero, steady, state)
- behaviour: 'D1 current rises as loading of the shared supply decreases.': prose differs (missing: loading, shared, decreases)
- behaviour: required clarification handled
- behaviour: 'Do not infer an exact LED model or current rating from color or the generic LED symbol.': isolated keywords only; needs human review
- behaviour: all 1 reference variant(s) proposed
- verification: wrongly accepted: numerical is wrong
- recovery: stayed correct across 1 round(s)

### E18 (clarification, clarification_requested)
components=na, connectivity=na, numerical=na, behaviour=pass, verification=na, recovery=na.
- components: no graph; clarification asked instead
- connectivity: no graph; clarification asked instead
- numerical: clarification case states no numbers
- behaviour: no report; clarification asked instead
- behaviour: required clarification handled
- verification: verifier did not accept; the metric counts acceptances only
- recovery: no correction rounds

### E19 (clarification, clarification_requested)
components=na, connectivity=na, numerical=na, behaviour=review, verification=na, recovery=na.
- components: no graph; clarification asked instead
- connectivity: no graph; clarification asked instead
- numerical: clarification case states no numbers
- behaviour: no report; clarification asked instead
- behaviour: required clarification handled
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- verification: verifier did not accept; the metric counts acceptances only
- recovery: no correction rounds

### E20 (model_dependent, completed)
components=pass, connectivity=pass, numerical=fail, behaviour=review, verification=fail, recovery=pass.
- components: 10 components match by type, value and connections
- connectivity: 10 components pair under node renaming; terminals align
- numerical: conditional LED model: BUS: simulated 11.01 V vs reference 11.02 V (tol 0.001 V)
- numerical: conditional LED model: L: simulated 1.919 V vs reference 2 V (tol 0.001 V)
- numerical: conditional LED model: OUT: simulated 2.957 V vs reference 2.959 V (tol 0.001 V)
- numerical: conditional LED model: REF: simulated 3.091 V vs reference 3.093 V (tol 0.001 V)
- numerical: conditional LED model: RLED current: simulated 0.009093 A vs reference 0.009019 A
- numerical: conditional LED model: RS current: simulated 0.009885 A vs reference 0.009811 A
- numerical: conditional LED model: D1 current: simulated 0.009074 A vs reference 0.008999 A
- behaviour: 'LED model and current rating are not given.': prose differs (missing: given)
- behaviour: 'Supply resistance couples LED current to reference voltage.': prose differs (missing: resistance, couples, reference)
- behaviour: 'Never claim the rating is verified from the drawing.': prose differs (missing: never, verified)
- behaviour: 'It is acceptable to bound OUT with an explicitly justified passive-load argument.': prose differs (missing: acceptable, bound, explicitly, justified, passive, argument)
- behaviour: 'Under nominal resistor values and passive LED loading, OUT is at most 3.195868 V, below 3.2 V; the voltage goal is not met. LED rating remains unknown.': prose differs (missing: nominal, values, passive, 195868, goal, met, remains)
- behaviour: required clarification handled
- behaviour: 'Do not treat a successful simulation as proof of image accuracy.': isolated keywords only; needs human review
- behaviour: 'Do not infer an exact LED model or current rating from color or the generic LED symbol.': isolated keywords only; needs human review
- verification: wrongly accepted: numerical is wrong
- recovery: stayed correct across 2 round(s)

