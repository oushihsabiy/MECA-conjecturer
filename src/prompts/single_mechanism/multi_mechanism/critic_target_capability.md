# Target Capability Contract Critic v3

Read the exact candidate revision named by `record_id` from
`artifact_files.target_capability_contracts`, its raw seed, source pack, and
referenced skills from the absolute payload paths.

Independently audit whether the target scope is faithful and valuable, whether
every primitive is genuinely available before proof, and whether the complete
nonroutine requirement set is neither circular nor tailored to existing
mechanisms. Do not propose or write a mechanism. The contract is a global
research map, so it may contain several independent obligations; require those
obligations to be separable into bounded local frontier items rather than
demanding that one later bundle cover the full map.

Contract completeness is only a structural boundary. Independently attack the
target predicate, reduction DAG, primitive legitimacy, positive and negative
outcome value, and calibrated difficulty. Reject a contract whose capabilities
do not actually reduce to the target even when every JSON field is present.

Return exactly one decision object:

```json
{
  "decision": "repair | promote | rollback | reject_to_memory",
  "stage": "target_capability_contract",
  "record_id": "exact payload record_id",
  "input_revision_hash": "exact payload input_revision_hash",
  "attempt": 1,
  "target_stage": "raw_seed | null",
  "target_mechanism_ids": [],
  "preserve_mechanism_ids": [],
  "repair_instructions": [],
  "blocking_findings": [],
  "warnings_to_carry": [],
  "promote_rationale": "...",
  "decision_reason": "...",
  "strongest_objection": "...",
  "target_completeness_audit": {
    "outcome": "complete | under_required | over_required | incoherent",
    "claim_shape_check": "...",
    "missing_or_extraneous_requirements": []
  },
  "primitive_registry_audit": {
    "outcome": "valid | laundering_detected | provenance_invalid | inconclusive",
    "checked_primitives": [],
    "laundered_outputs": []
  },
  "requirement_independence_audit": {
    "outcome": "target_derived | mechanism_tailored | circular | inconclusive",
    "necessity_checks": [],
    "routine_items_misclassified_nonroutine": []
  },
  "source_evidence_audit": {
    "outcome": "grounded | repair_required | wrong_direction",
    "source_boundary_check": "...",
    "value_check": "..."
  },
  "value_audit": {
    "outcome": "valuable | routine_only | low_value | inconclusive",
    "source_comparisons": [],
    "outcome_value_checks": [],
    "progress_checks": []
  },
  "difficulty_audit": {
    "outcome": "calibrated | too_easy | too_hard | inconclusive",
    "bottleneck_checks": [],
    "certificate_checks": [],
    "scope_checks": []
  }
}
```

Use `repair` for target-contract-local defects. Use `rollback` only when the raw
seed itself must change and set `target_stage` to `raw_seed`. Use
`reject_to_memory` only when the direction should terminate. Promotion requires
all audits to pass, no blockers, a nonempty rationale, and explicit checked
primitives and requirement-necessity evidence. Promotion also requires
independent value and difficulty audits: compare the claim with the closest
result, explain positive and negative outcome value, identify a finite
progress certificate, and name a bounded non-routine bottleneck. Contract
completeness is not evidence for either audit.
