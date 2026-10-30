# Milestone 5 — hidden-reference evaluation
Add 30 actual photographed sketches: 10 dev, 20 heldout. Folders are empty intentionally; no
unreviewed generated images or invented accuracy scores are shipped. Include loaded resistor
networks, RC filters/timing, explicit LED models, ambiguous crossings and unsupported cases.
Tasks in seeds/manifest.json contain image path, user objective, split, and provenance ONLY.
Manually review graph, assumptions, expected behavior, tolerances and acceptable alternatives
in ground_truth/<split>/<id>.json. Use examples/reference.example.json as the template.
Runner passes image + task to the same live workflow, one case at a time; it does not load keys.
Only scorer loads ground truth AFTER frozen initial/final artifacts are saved. Node names may
vary; compare electrical graph equivalence. Protect keys with process/path isolation, not only
prompts. Public GitHub keys are not a secret dataset; avoid model retrieval access to the repo.

Report initial/final graph accuracy, erroneous cases caught, erroneous cases recovered,
wrongly accepted results, unresolved outcomes and API failures with explicit denominators.
Wrongly accepted / all accepted is different from wrong accepted / all cases; label both.
No numerical accuracy without units/tolerances and supported scope. Separate synthetic images,
injected errors and natural extraction errors. Freeze prompts before heldout runs; label any tuning.
Acceptance: runner never imports scorer or keys; graph renaming equivalence; mock score fixtures;
empty suite shows no results, not 100%; ground truth is inaccessible to the live tool context.
