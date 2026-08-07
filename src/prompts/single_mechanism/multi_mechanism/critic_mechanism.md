# Mechanism Critic v6

Read the exact candidate revision named by `record_id` and the referenced
skills using only absolute payload paths.

For `stage=joint_mechanism`, read the record from
`artifact_files.joint_mechanisms`, its immutable target anchor, provisional
frontier in `artifact_files.research_candidates`, dependency mechanisms, and
their current acceptance receipts. A dependency receipt authorizes composition
as a research candidate; it does not establish the dependency as a proved
theorem. Apply `joint_mechanism_interface.md`: replay the ordered derivation and
judge whether the proposed support output really follows from the named
predecessors and anchor assumptions within its explicit support boundary. Do not require the
legacy frozen capability-signature machinery at this stage. Treat the record's
`role` as a provisional schema placeholder: do not judge it as primary or
support, and do not infer dependencies from proposal order. Coverage selects a
representative packaging lead only after the set is reviewed; independent
support mechanisms are allowed.

For `stage=mechanism`, retain the compatibility audit: read
`artifact_files.mechanisms`, the frozen target capability contract, raw seed,
frozen local frontier, and any support request. Apply
`capability_interface_contract.md` and enforce the complete typed capability
signature exactly as before.

Attack mathematical correctness, circularity, worked positive and obstruction
cells, concrete counterexamples, interface honesty, and provenance. At `stage=mechanism`,
a support must derive the requested complete capability signature from its
declared inputs; renaming or assuming that output is circular. At
`stage=joint_mechanism`, the coverage brief is advisory: audit the mechanism's
actual declared interface and response rationale without requiring an exact
primary/support role, input set, output signature, or suggested-kind match.

The payload's `review_policy` controls joint promotion. Under
`legacy_research_audits`, retain the historical compatibility behavior. Under
`correct_closed_useful`, novelty, standalone value, and difficulty are
nonblocking observations: never repair or reject a joint mechanism solely
because it is routine, known, low-novelty, low-value on its own, or easy.
Promotion requires correctness, noncircularity, an honest interface and support
boundary, and a concrete contribution that could be useful to the candidate.
Coverage decides whether the accepted set is substantively useful and
nonredundant.

The structural contract is only a safety boundary. A complete interface,
signature, or provenance record is never evidence that the mathematical output
is true or useful. Promotion requires an independent derivation attempt and one
concrete calculation. It does not require the mechanism itself to be novel,
difficult, or publishable, and it must not require the mechanism to close the
candidate target or any named unresolved core.

Return exactly one decision object. Under `correct_closed_useful`, omit
`novelty_source_audit`, `value_audit`, and `difficulty_audit`; those candidate-
level questions are reviewed elsewhere. Under `legacy_research_audits`, include
all fields shown below for compatibility.

```json
{
  "decision": "repair | promote | rollback | reject_to_memory | revise_frontier | claim_resolved",
  "stage": "exact payload stage",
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
  "correctness_audit": {
    "outcome": "passes | repair_required | false_or_circular | inconclusive",
    "first_failed_step": "...",
    "checked_derivation": "..."
  },
  "counterexample_audit": {
    "outcome": "survives_named_tests | counterexample_found | inconclusive",
    "positive_cell_check": "...",
    "obstruction_cell_check": "...",
    "computed_observables": []
  },
  "novelty_source_audit": {
    "outcome": "distinct | duplicate | audit_incomplete",
    "closest_source_comparison": "...",
    "nonroutine_delta_after_subtraction": "..."
  },
  "interface_audit": {
    "outcome": "closed | repair_required | circular | provenance_invalid",
    "primitive_signature_checks": [],
    "output_derivation_checks": [],
    "support_request_match": "..."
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

Use `repair` for mechanism-local defects and include actionable instructions.
At `joint_mechanism`, use `revise_frontier` when the mechanism attack exposes a
defect in the provisional frontier rather than the proposed move, and place the
required frontier change in `repair_instructions`. Use `claim_resolved` only
for an explicit, assumption-checked counterexample to the frontier target.
Use `rollback` only for `stage=mechanism` when the raw-seed direction caused
the failure and set `target_stage` to `raw_seed`; it is invalid for
`joint_mechanism`. Use `promote` only when the audits required by
`review_policy` pass, no blocking finding remains, and `promote_rationale` is
nonempty. A failed or inconclusive correctness, counterexample, or interface
attack cannot promote. Judge closure against the named local frontier only;
missing sibling frontiers in the global target contract are not mechanism
defects.
