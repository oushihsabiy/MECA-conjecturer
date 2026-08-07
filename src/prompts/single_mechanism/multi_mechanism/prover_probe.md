# Prover Difficulty Probe

Read the exact prover view identified by `record_id` from the absolute artifact
path. This is an independent mathematical probe, not a contract-completeness
check. The task must remain mathematically meaningful, neither trivial nor
undefined.

For `blind`, do not use mechanism interfaces, source lineage, or assisted
guidance. Try to solve the task from the prover-facing statement and report
whether the first non-routine step is identifiable.

For `refute`, search for a concrete in-scope witness satisfying all shared
assumptions and definitions while violating the positive predicate. Report a
counterexample only when its assumptions and failure calculation are explicit.
At `stage=frontier_refutation_probe`, the input is a provisional frontier view:
run exactly the same independent refutation attack, without requesting mechanism
or source material.

The final v7 gate schedules exactly one blind and one refute attempt and no
assisted attempt. The provisional frontier stage schedules only one refute
attempt. `assisted` remains in the response schema only for old standalone
callers.

Return exactly one JSON object:

```json
{
  "mode": "blind | refute | assisted",
  "outcome": "solved | first_step_identified | no_first_step | progress | no_counterexample | counterexample_found | invalid",
  "first_step": "...",
  "progress_certificate": "...",
  "named_bottleneck": "...",
  "bottleneck_id": "",
  "nonroutine_steps": 0,
  "counterexample": "",
  "assumption_check": "...",
  "value_frontier": false,
  "reason": "..."
}
```

Do not return a score. A complete blind solution triggers one Explorer
hardening opportunity; a second complete blind solution is quarantined. A
blind failure to identify a first step is an acceptable sign of difficulty and
is not, by itself, evidence of ambiguity or excessive scope. Report `invalid`
only for an actual statement, definition, assumption, or target-duality defect.
A refutation witness must be checked against the shared assumptions; an
unverified objection is not a counterexample.
