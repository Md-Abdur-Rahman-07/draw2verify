# Ready-made use cases

New here? Each case below is a drawing plus a task you can paste in. Upload
the picture with **New analysis**, paste the task, and click **Analyze
circuit**. Live analysis needs a Meta Model API key (see
[Setup](../README.md#setup)); without one, open the two example cases in the
sidebar instead.

Who does what: **Muse Spark** investigates (reads the drawing, builds the
circuit, runs ngspice simulations), and **Muse Wonder** double-checks without
seeing the first answer (independent blind reading, then judges every claim).
If a check fails, the report goes back to Spark with specific feedback.

## D01 — loaded divider with a tested fix

Picture: `seeds/images/dev/dev_01_loaded_divider.png`

```
With an ideal 12 V supply, explain why OUT is not 6 V at DC. Propose an R1-only change to obtain 6 V, retaining both loads and the capacitor.
```

What you should see: the draft explains the loading (OUT is about 4 V, not
6 V) and proposes a tested R1 change. After **Verify result** the case is
verified; **Downloads** offers the tested design.

## D04 — loaded low-pass, frequency plot

Picture: `seeds/images/dev/dev_04_loaded_lowpass.png`

```
Plot OUT/VIN from 10 Hz to 100 kHz using an ideal small-signal voltage source. Explain the loaded low-frequency gain and find the -3 dB frequency relative to that gain.
```

What you should see: a frequency plot of OUT/VIN with the loaded
low-frequency gain and the -3 dB point read off the curve.

## D06 — RC step, time plot

Picture: `seeds/images/dev/dev_06_rc_settling.png`

```
With all capacitors initially discharged, apply an ideal 0-to-5 V step at VIN at t=0. Plot A and OUT for 200 ms and report the final voltages.
```

What you should see: a time plot of A and OUT settling after the step, with
the final voltages reported.

## D09 — unclear drawing: it asks you first

Picture: `seeds/images/dev/dev_09_unclear_crossing.png`

```
Read the circuit and determine OUT. Ask me about any unclear connection or missing input required for a final numerical answer.
```

What you should see: Spark asks one short question about the unclear
crossing instead of guessing. Answer **Not connected**; the analysis then
continues to a verified OUT value.

## W01 — blue LED current

Picture: `seeds/images/wider/wider_01_blue_led.png`

```
With an ideal 5 V supply and a generic blue LED, find the DC current through D1 and the voltage across R1.
```

What you should see: about 13.6 mA through D1 and about 2.0 V across R1,
simulated with the generic blue LED model.

## W02 — white LED too dim: pick a new R1

Picture: `seeds/images/wider/wider_02_white_led.png`

```
With an ideal 9 V supply and a generic white LED, the LED current is too low. Change only R1 so the LED current is about 15 mA, and test the change.
```

What you should see: the original current is about 6 mA (goal not met); the
tested proposal changes only R1 to about 390 ohm for about 15.3 mA.

## W04 — two-stage filter

Picture: `seeds/images/wider/wider_04_two_stage_rc.png`

```
Plot OUT/VIN from 10 Hz to 100 kHz for an ideal small-signal source. Find the -3 dB frequency and the gain at 10 kHz.
```

What you should see: a frequency plot with the -3 dB point near 956 Hz and
a 10 kHz gain of about 0.0246.

## W05 — transistor: outside the supported scope

Picture: `seeds/images/wider/wider_05_transistor.png`

```
With a 9 V supply, what is the DC voltage at OUT?
```

What you should see: Spark reports the circuit as **unsupported**
(transistors are outside its scope) and gives no numerical OUT value.
Reporting that honestly is the correct behaviour.

## No API key? Open the two example cases

Without a key you can still look around: the sidebar lists two real saved
runs (D01 verified with a tested proposal; D09 asked a question, was
corrected once, then verified). All tabs, plots, and downloads work; the
Evaluation page shows every saved run and score.
