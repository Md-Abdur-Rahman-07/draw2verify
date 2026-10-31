# Reference overview — evaluator only

Do not send this file to the runtime agent or independent verifier. Values are local mathematical references, not ngspice measurements.

| Case | Main reference result |
|---|---|
| D01 | OUT=4 V |
| D02 | A=4.54611 V; OUT=3.48888 V |
| D03 | A=3.22531 V; B=1.77469 V |
| D04 | OUT=0 V; cutoff_3db_relative_to_low_gain_hz=1750.7; AC samples in JSON |
| D05 | A=0 V; OUT=0 V; AC samples in JSON |
| D06 | A=4.58333 V; OUT=4.16667 V; 2% settling=0.0904238 s; trace in JSON |
| D07 | Model/rating-dependent; see qualitative rubric and conditional examples |
| D08 | Model/rating-dependent; see qualitative rubric and conditional examples |
| D09 | Does the crossing join the AUX/B wire to OUT? If joined, what is AUX voltage or source condition? |
| D10 | What is C1 capacitance, including its unit? |
| E01 | OUT=6.29983 V; GOAL_NOT_MET |
| E02 | A=4.59537 V; OUT=2.75616 V |
| E03 | A=6.66667 V; B=6.66667 V |
| E04 | A=8.94442 V; B=4.18991 V |
| E05 | OUT=4.57947 V; GOAL_MET |
| E06 | Crossing is NOT connected; ground shared |
| E07 | OUT=0 V; cutoff_3db_relative_to_low_gain_hz=3078.43; AC samples in JSON |
| E08 | A=0 V; OUT=0 V; peak_frequency_hz=1768.02; AC samples in JSON |
| E09 | OUT=3.29598 V; 2% settling=1.21203 s; trace in JSON |
| E10 | A=0 V; B=0 V; OUT=0 V; cutoff_3db_relative_to_low_gain_hz=277.125; AC samples in JSON |
| E11 | BIAS=2.03262 V; OUT=1.98886 V; peak_frequency_hz=202.824; AC samples in JSON |
| E12 | A=2.8639 V; B=2.1361 V; OM=2.16642 V; OP=2.83358 V |
| E13 | BUS=10.7387 V; OUT_A=4.96889 V; OUT_B=5.0304 V |
| E14 | A=4.02261 V; B=2.932 V; OUT=2.69207 V; 2% settling=0.145539 s; trace in JSON |
| E15 | A=0 V; B=0 V; OUT=0 V; ideal_notch_hz=1591.55; AC samples in JSON |
| E16 | Model/rating-dependent; see qualitative rubric and conditional examples |
| E17 | A=4.41016 V; B=4.79235 V; OUT=4.21842 V; GOAL_NOT_MET |
| E18 | What is VCC voltage relative to ground? |
| E19 | Is the upper lead of R4 electrically connected to A? |
| E20 | Model/rating-dependent; see qualitative rubric and conditional examples; Passive-LED upper bound OUT=3.195868 V; goal unmet under nominal assumptions |
