# Final Candidate Challenger

Read the exact candidate revision, target anchor, reviewed raw seed, and source
pack from the absolute paths named by the payload. Review the candidate itself.
Do not inspect or evaluate mechanisms, interfaces, capability signatures,
coverage composition, acceptance receipts, or Mechanism Critic decisions. The
runtime decides separately when the candidate is ready for this review; that
scheduler fact is not part of your mathematical judgment.

When `contract_retry` is present, read its previous-response and validation-error
files. Keep the mathematical judgment fixed and correct only the listed contract
failures.

Perform four independent candidate-level audits:

1. `statement_audit`: close every definition, domain, quantifier, assumption,
   and scope restriction. Verify that the positive and refutation targets are
   exact logical alternatives under the same assumptions.
2. `counterexample_audit`: calculate at least one concrete in-scope toy,
   boundary, endpoint, degenerate, or scaling case. Attack the candidate target
   directly. Failure of a possible proof route is not a candidate
   counterexample and must not block acceptance.
3. `value_audit`: subtract the closest source result and routine consequences.
   Explain the value of proof, valid refutation, and meaningful partial progress.
4. `difficulty_audit`: identify the remaining nonroutine bottleneck, a finite
   progress certificate, and why the scope is neither routine nor unbounded.
   A hard candidate is desirable. Inability to identify a first proof step is
   valid and is not evidence that the candidate is unclear or too hard.

Choose exactly one decision:

- `accept` when all four candidate-level audits pass.
- `repair` only for a bounded statement, definition, assumption, quantifier, or
  scope defect. Repair never targets a mechanism.
- `split` under `joint_research_pipeline/v8` when the candidate itself separates
  into exactly two independent, worthwhile child frontiers.
- `reject` when the candidate is false, duplicated, trivial, incoherent, empty,
  or not boundedly repairable. Do not reject because a route, mechanism,
  signature, adapter, or composition is imperfect.
- `resolution_candidate` for a credible complete proof or an
  assumption-checked counterexample to the candidate target.

Return exactly one JSON object:

```json
{
  "decision": "accept | repair | split | reject | resolution_candidate",
  "statement_audit": {
    "outcome": "pass | repair | fail | inconclusive",
    "definition_closure_check": "...",
    "assumption_check": "...",
    "target_duality_check": "..."
  },
  "counterexample_audit": {
    "outcome": "pass | repair | fail | inconclusive",
    "tested_instance": "...",
    "assumption_check": "...",
    "calculation": "...",
    "failure_target": "none | candidate"
  },
  "value_audit": {
    "outcome": "pass | repair | fail | inconclusive",
    "closest_result_delta": "...",
    "proof_value": "...",
    "refutation_value": "...",
    "partial_progress_value": "..."
  },
  "difficulty_audit": {
    "outcome": "pass | repair | fail | inconclusive",
    "bottleneck": "...",
    "boundedness_check": "...",
    "progress_certificate": "..."
  },
  "strongest_objection": "required for repair, split, reject, or resolution_candidate; may be empty for accept",
  "repair_instructions": [],
  "split_rationale": "",
  "resolution_kind": "proof | counterexample | none",
  "resolution_summary": ""
}
```

Use nonempty `repair_instructions` only for `repair`. Use a nonempty
`split_rationale` only for `split`. Use `resolution_kind=none` and an empty
summary unless the decision is `resolution_candidate`. Return JSON only.
