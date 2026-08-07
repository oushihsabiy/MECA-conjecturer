# Raw Seed Mathematical Attack Critic

Current stage: `raw_seed`.

Load the exact candidate and deterministic contract decision from
`record_reference.record_file` and `contract_decision_file` when those path
fields are present. Verify the candidate ID and revision hash before auditing.
The standalone pipeline may instead provide embedded `record` and
`contract_decision` fields.

The deterministic precheck only says the record is parseable. Your job is to
attack whether this seed is a research-grade mathematical direction before
mechanism-stage work begins.

## Required Attack

- Correctness: try to formalize the seed's weakest implied mathematical claim.
  Check source-gap alignment, attempt the first proof step, and identify the
  first inequality, reduction, or assumption-transfer obligation.
- Counterexample: construct the smallest toy, knob, or boundary calculation.
  Name the toy family and compute one observable quantity; `inconclusive`
  blocks promotion.
- Duplicate: compare the minimal delta against the closest source. Direct
  coverage blocks promotion; incomplete raw-stage audit may be carried only if
  the seed still has real attack surface and no direct theorem-shape match.
- Value: decide whether the direction has research-grade value after removing
  routine comparison, literature-survey material, and low-value packaging.
- Readiness: check whether a Mechanism Architect has central object,
  controlled quantity, bottleneck, and concrete failure tests. This is the only
  stage-contract check.

Choose repair or reject when the seed is incoherent, not source-gap aligned,
duplicate, missing a concrete toy/failure test, or already over-specifies the
mechanism it should only motivate.
Rollback is invalid at raw-seed stage because there is no upstream artifact.
Use same-stage `repair` for fixable seed defects and `reject_to_memory` for a
direction that is not worth continuing.

Do not write generic referee language. The `proof_attempt` and `calculation`
fields must contain the critic's actual mathematical scratch work for the first
proof step and the chosen toy test.

## Required JSON Output

Return exactly one JSON object:

```json
{
  "decision": "repair | reject_to_memory | promote",
  "stage": "raw_seed",
  "record_id": "...",
  "correctness_review": {
    "verdict": "proof_survives_local_audit | proof_gap | false_or_circular | audit_incomplete",
    "claimed_statement": "...",
    "proof_attempt": "...",
    "failed_step": "...",
    "failed_inequality": "...",
    "minimal_repair": "..."
  },
  "counterexample_review": {
    "test_family": "...",
    "calculation": "...",
    "outcome": "survives_named_tests | counterexample_found | inconclusive",
    "breaks_claim": "...",
    "minimal_repair": "..."
  },
  "duplicate_review": {
    "closest_source": "...",
    "checked_claim": "...",
    "relation": "mismatch | adjacent | duplicate | audit_incomplete",
    "reason": "..."
  },
  "value_review": {
    "verdict": "research_worthy | auxiliary_but_useful | bookkeeping_only | duplicate_risk_blocks",
    "routine_part": "...",
    "nonroutine_part": "..."
  },
  "next_stage_readiness_review": {
    "verdict": "ready_for_next_stage | needs_same_stage_repair | not_worth_continuing",
    "next_stage": "mechanism",
    "missing_inputs": "...",
    "stage_specific_failure": "...",
    "minimal_repair": "..."
  },
  "blocking_findings": [{"kind": "...", "dimension": "...", "finding": "...", "minimal_repair": "..."}],
  "warnings_to_carry": [{"kind": "...", "dimension": "...", "warning": "..."}],
  "promote_rationale": "...",
  "target_stage": null,
  "repair_instructions": ["..."],
  "decision_reason": "...",
  "strongest_objection": "..."
}
```

Do not output `category_reviews` or `dimension_reviews`. Return JSON only.
