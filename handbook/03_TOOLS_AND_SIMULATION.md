# Milestone 3 — tools and simulation
Implement each tool in agent_kit/tools/. Context contains case-scoped paths, not unrestricted root.
Create evidence IDs, normalized crop bounds, hashes, graph versions and an append-only event log.
Graph edits invalidate all affected simulations/verdicts. Do not interpret unconnected visual
crossings as joined without evidence. An unresolved required connection blocks simulation.

Generate netlists deterministically from validated graphs; only supported component/model types.
No arbitrary directives, .include paths, shell escapes or model-supplied executable code.
Execute configured ngspice with subprocess argv, shell=False, timeout and output-size bounds in
an isolated case directory. Check process result AND parsed simulator status. Parse units and
finite measurements. Never reuse result files across versions. Independent equations/solvers
must not simply read the same ngspice answer back as the expected value.

Start with resistor networks/DC, then RC transient and AC, then explicit LED models. Use actual
ngspice sampled data for plots; operating-point values alone are not a waveform. Use synthetic
fixtures only in marked demos. Current legacy code is a tested divider reference, not broad support.
Acceptance: analytic reference cases, wrong topology, failed solver, timeout, unsupported device,
invalid values, ambiguous connection, and stale graph version tests. Record assumptions.
