# Reference scoring contract

This is a specification for implementing the later evaluator, not a claim that the evaluator already exists.

## Input and output isolation

For each selected manifest case, send only image bytes and `task`. Store the resulting graph, report, verification status, plots/simulation artifacts, questions, model configuration, timings, and token usage. After that, load the reference JSON by case ID. Do not use ground truth to repair the run before scoring. A normal clarification request is a valid result for designated cases. API failures remain operational failures, never circuit passes.

## Score separate dimensions

1. Component identification and values: canonical IDs, normalized units; null for genuinely unreadable values. Resistor/capacitor terminal order is interchangeable; LED polarity is not.
2. Connectivity: compare net equivalence under node renaming. Do not compare literal node IDs. Preserve terminal labels such as OUT and supply/ground anchors. Do not merge disconnected nets.
3. Numerical results: compare requested measurements only, under matching assumptions, using `scoring_tolerances`. Current directions follow component node order. AC phase is modulo 360 degrees; do not score phase at a zero.
4. Behavior: check `expected_findings`, `required_clarifications`, `forbidden_claims`, and variant handling. Score ambiguous images for asking a focused question or providing explicitly conditional alternatives, not for guessing one hidden topology.
5. Verification quality: count an incorrectly accepted result when the verifier accepts a materially wrong interpretation or unsupported claim. A correct diagnosis of a goal failure can still pass verification.
6. Recovery: measure initial versus final correctness and whether feedback fixes an actual issue. Injected-error tests are a separate labeled set; do not mix them into natural image-reading accuracy.

Report numerators and denominators. Separate full numerical cases, clarification cases, connectivity-only cases, and model-dependent cases. Do not force all cases into one voltage-accuracy percentage. No aggregate score should hide failures or replace missing runs with passes.

## Special cases

- D09: partial graph keeps B and OUT separate as placeholders, not an asserted no-connect. Accept an explicit joined/separate uncertainty. AUX source information is relevant if the crossing joins.
- D10: capacitor value is unknown, not zero.
- E06: no AUX voltage question is necessary for its connectivity-only task.
- E17: R5 is 4700 ohm in the uploaded image. Its crossing uses an unusual hop; a focused question is acceptable when the reader cannot resolve it. An unsupported merged graph is not.
- E18: score ratios symbolically; withhold actual voltages/goal verdict pending VCC.
- E19: retain R4's unresolved top endpoint. Do not invent a component for the arrow mark. Either candidate can be discussed conditionally.
- E05: the original meets tolerance. Proposals are optional, and the original must not be mislabeled as failing.
- LED cases: constant-drop examples are illustrative. Exact component-specific answers require device information. E20 may correctly conclude the voltage goal is unmet using a passive-load bound while leaving the rating question unresolved.

## Freeze and change control

The manifest binds each answer key to an image SHA-256. If an image or task changes, revise its reference and dataset version. Keep a reviewed benchmark revision in Git. Preserve the 10/20 split. Dataset authoring review is distinct from tuning the agent on held-out results. If you tune against those results, describe that set as development and create a fresh held-out set.
