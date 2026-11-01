# Milestone 4 — independent verification
Implement verification/service.py and all verify_*.py files. User explicitly clicks Verify result
on a draft. Snapshot its graph/report/artifact hashes; checks must target the same version.
1. Checklist coverage vs actual user objective/constraints (no answer key).
2. Deterministic structure, units, references, versions, simulation artifacts, measured claims.
3. Blind second image extraction, graph comparison, then a separate evidence/claims judgment.
The independent reader must not see Spark's first answer. Mere agreement is not proof.
Select electrical checks appropriate to circuit type; do not reject valid structures with a
blanket rule. Aggregate supported checks only; missing required checks are inconclusive.
Verification status is distinct from goal status: a sound diagnosis may find GOAL_NOT_MET.
Malformed judge JSON, failed APIs and absent artifacts never become passes.

Failure produces actionable check IDs, locations, evidence and requested next action. It does
not silently patch the graph. User Continue resumes the investigator; revised work is rechecked.
Allow 3 corrective resubmissions, then unresolved/human review. API retries use a separate retry limit.
Accepted diagnosis does not force the user to select the proposal.
Acceptance: wrong value, wrong connection, invented citation, stale simulation, ungrounded claim,
blind-reader input isolation, malformed judge, repeated failure, and successful recovery tests.
