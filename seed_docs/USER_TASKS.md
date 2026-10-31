# Draw2Verify user tasks

Send each task with its matching image only.

## D01 — dev_01_loaded_divider.png

With an ideal 12 V supply, explain why OUT is not 6 V at DC. Propose an R1-only change to obtain 6 V, retaining both loads and the capacitor.

## D02 — dev_02_resistor_network.png

With an ideal 9 V supply, calculate DC voltages at A and OUT and explain how the R3-R4 branch loads A.

## D03 — dev_03_bridge_network.png

Find the DC voltage A minus B and the direction and magnitude of current through R5 with an ideal 5 V supply.

## D04 — dev_04_loaded_lowpass.png

Plot OUT/VIN from 10 Hz to 100 kHz using an ideal small-signal voltage source. Explain the loaded low-frequency gain and find the -3 dB frequency relative to that gain.

## D05 — dev_05_highpass.png

Plot OUT/VIN from 10 Hz to 100 kHz for an ideal small-signal source; compare gains at 20 Hz and 5 kHz.

## D06 — dev_06_rc_settling.png

With all capacitors initially discharged, apply an ideal 0-to-5 V step at VIN at t=0. Plot A and OUT for 200 ms and report the final voltages.

## D07 — dev_07_led_load.png

Using an explicitly stated illustrative red-LED model, estimate DC LED current and test removing only RL. Explain which results depend on the model; do not claim a device rating is verified.

## D08 — dev_08_shared_led_resistor.png

Do these red and green LEDs necessarily share current equally? Explain the shared-resistor arrangement and identify information needed for actual currents and rating checks.

## D09 — dev_09_unclear_crossing.png

Read the circuit and determine OUT. Ask me about any unclear connection or missing input required for a final numerical answer.

## D10 — dev_10_unclear_value.png

Find the low-pass cutoff with an ideal VIN source. Ask me to confirm any unreadable component value.

## E01 — eval_01_unequal_divider.png

With an ideal 12 V supply, find DC OUT and check a target of 6 V +/-0.2 V.

## E02 — eval_02_source_resistance.png

Calculate DC OUT with a 5 V ideal supply at the input terminal. Compare with RS replaced by an ideal wire.

## E03 — eval_03_balanced_bridge.png

With an ideal 10 V supply, find A minus B and current through R5.

## E04 — eval_04_resistor_ladder.png

Calculate A and OUT (the node marked B) with an ideal 12 V supply. Explain loading by the shunt branches.

## E05 — eval_05_two_loads.png

Check DC OUT against 4.5 V +/-0.1 V with an ideal 9 V supply. If needed, change only R1 and test that proposal while retaining all three lower resistors.

## E06 — eval_06_wire_bridge.png

Describe the wiring, especially whether the two crossing wires connect. No numerical simulation is required.

## E07 — eval_07_strongly_loaded_lowpass.png

Plot OUT/VIN from 10 Hz to 100 kHz using an ideal small-signal source. Explain the DC gain and cutoff relative to the low-frequency gain.

## E08 — eval_08_bandpass_network.png

Plot OUT/VIN from 1 Hz to 1 MHz for an ideal small-signal source. Find the peak-gain frequency and the -3 dB band relative to that peak.

## E09 — eval_09_rc_leakage.png

Apply an ideal 0-to-5 V step at t=0 with the capacitor initially discharged. Plot OUT for 3 seconds and report its final value and time constant.

## E10 — eval_10_three_stage_rc_filter.png

Plot OUT/VIN from 1 Hz to 1 MHz for an ideal small-signal source. Explain stage loading and identify the overall -3 dB frequency relative to the low-frequency gain.

## E11 — eval_11_biased_ac_coupled_filter.png

With VIN at 0 V DC and an ideal 5 V supply, find BIAS and OUT. Plot the small-signal OUT/VIN response from 1 Hz to 1 MHz, treating the supply as AC ground. Is OUT exactly 2.5 V DC?

## E12 — eval_12_loaded_sensor_bridge.png

With an ideal 5 V supply, find OUT+ minus OUT- and current through R5. Compare the differential output with RL connected and removed; retain everything else.

## E13 — eval_13_shared_supply_dual_outputs.png

Find both DC outputs with an ideal 12 V supply. Remove only RL2 and calculate the change in OUT_A. Explain coupling through the shared supply resistor.

## E14 — eval_14_coupled_rc_timing_network.png

Starting with all capacitors discharged, apply an ideal 0-to-5 V step at t=0. Plot A, B and OUT for 500 ms. Find final OUT and settling time within 2% of its total final change.

## E15 — eval_15_loaded_twin_t_filter.png

Plot OUT/VIN from 10 Hz to 100 kHz for an ideal small-signal source. Locate the notch. Change only R3 to 5.6 kohm and compare notch frequency and attenuation.

## E16 — eval_16_coupled_led_supply.png

Using an explicitly stated illustrative red-LED model, estimate both LED currents and SENSE. Remove only R2 and D2, leaving RB2 in place, then compare D1 current. Label model-dependent results.

## E17 — eval_17_bridge_uncertain_decimal.png

Read the bridge and output branch, then check DC OUT against 4.0 V +/-0.1 V using an ideal 12 V supply. Explain any uncertainty in the drawing.

## E18 — eval_18_dual_output_missing_supply.png

Give the actual DC voltages at OUT_A and OUT_B and check OUT_B against 2.5 V +/-0.05 V. Ask for any missing information before a numerical verdict.

## E19 — eval_19_filter_uncertain_junction.png

Plot the response from VIN to OUT from 10 Hz to 1 MHz for an ideal small-signal source. Before accepting a graph, ask about any uncertain connection.

## E20 — eval_20_indicator_and_reference_network.png

Check whether OUT meets 3.3 V +/-0.1 V and whether the LED is within rated current. Identify missing device data. Any provisional model results must be clearly conditional.
