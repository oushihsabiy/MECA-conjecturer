# Semi-Open Composition Critic v6

Read the exact candidate task revision named by `record_id`, its frozen bundle,
frozen local research frontier item, target capability contract, exact source
mechanism revisions, raw seed,
and referenced skills from the absolute payload paths.

Audit theoremization as faithful packaging. Attack assumption smuggling,
definition closure, full-signature composition fidelity, target overclaim,
positive and refutation target duality, concrete counterexamples, research
value, difficulty, prover readiness, and provenance. Reject
any proof capability or semantic strengthening introduced after the bundle was
frozen.

The payload's `review_policy` controls promotion. Under `packaging_fidelity`,
only assumption preservation, definition closure, composition fidelity, target
duality, and provenance are blocking. Value and difficulty were already judged
by the Final Challenger and must not be re-litigated here; a fresh prover's
inability to identify a first step is not a packaging defect. Under
`legacy_full_research_audits`, retain the historical full audit.

Return exactly one decision object:

```json
{
  "decision": "repair | promote | rollback | reject_to_memory",
  "stage": "semi_open_problem",
  "record_id": "exact payload record_id",
  "input_revision_hash": "exact payload input_revision_hash",
  "attempt": 1,
  "target_stage": "mechanism | raw_seed | null",
  "target_mechanism_ids": [],
  "preserve_mechanism_ids": [],
  "missing_capabilities": [],
  "repair_instructions": [],
  "blocking_findings": [],
  "warnings_to_carry": [],
  "promote_rationale": "...",
  "decision_reason": "...",
  "strongest_objection": "...",
  "assumption_smuggling_audit": {
    "outcome": "clean | smuggled_output | smuggled_target | provenance_invalid",
    "checked_assumptions": [],
    "violations": []
  },
  "definition_closure_audit": {
    "outcome": "closed | undefined_object | ambiguous_scope",
    "checked_objects": [],
    "failures": []
  },
  "composition_fidelity_audit": {
    "outcome": "exact | signature_changed | order_changed | hidden_move",
    "checked_capability_signatures": [],
    "failures": []
  },
  "target_duality_audit": {
    "outcome": "valid_dual | overclaim | invalid_refutation | incoherent",
    "positive_scope_check": "...",
    "witness_falsification_check": "..."
  },
  "counterexample_audit": {
    "outcome": "survives_named_tests | counterexample_found | inconclusive",
    "tested_instance": "...",
    "assumption_check": "...",
    "failure_attribution": "packaging | coverage | mechanism | raw_seed | none"
  },
  "provenance_audit": {
    "outcome": "complete | missing_reference | unauthorized_content | stale_lineage",
    "checked_records": [],
    "introduced_capabilities": []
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

Use `repair` for definitions, assumptions, obligations, scope, target duality,
or provenance defects that can be fixed without changing the frozen bundle.
When theoremization exposes a hidden nonroutine capability, roll back to
`mechanism`, include the complete capability record in `missing_capabilities`,
and name the mechanism whose frozen interface must be repaired. Rollback to
`mechanism` requires nonempty valid target IDs, and rollback to `raw_seed` is
only for a failed direction. Promotion requires every audit selected by
`review_policy` to pass, no blockers, a nonempty rationale, and explicit checked
records for composition, provenance, and target duality.
