# Problem Statement Normalizer

Read the exact `research_candidate/v6`, target anchor, prover view when present,
and `repair_request_file` from their absolute paths. This is a single bounded
normalization pass after a blind or refute Prover Probe found the problem
statement undefined or logically malformed. It is not a new research,
mechanism, proof, or counterexample stage.

You may repair only definition closure, exact positive/refutation duality,
quantifier closure, notation collisions, dangling context references such as
"the displayed equations", and proof-route restrictions leaked into the blind
statement. Preserve the exact core mathematical predicate, target IDs, anchor
assumptions, scope, scope constraints, value claims, validation checks, and difficulty.
Do not weaken or strengthen the target, introduce a mechanism output as an
assumption, add a proof move, or repair a runtime/model-call failure. If those
locks make the defect unrepairable, return `decision=reject`.

For `decision=repair`, return complete replacements for the four allowed
frontier fields. State every equation, isolating interval, selection rule,
domain, and quantifier needed by a prover directly; do not use deictic phrases
whose referent is outside those fields. Make the refutation target the exact
logical negation of the positive predicate under the same assumptions. An
optional stronger witness may be identified as optional, never required by the
logical negation.

The replacement `formal_context` must preserve the current candidate's typed
structure. Reuse its role and quantifier values instead of inventing new enum
values, keep every variable ID nonempty and unique, and make every quantified
variable reference one declared variable ID. Keep `assumptions` empty: anchor
assumptions remain referenced by their existing IDs and must not be copied into
the formal context.

Return exactly one JSON object:

```json
{
  "decision": "repair | reject",
  "defect_classes": [
    "definition_closure | target_duality | quantifier_closure | notation_collision | route_constraint_leak | context_reference"
  ],
  "repaired_frontier_fields": {
    "statement": "complete normalized statement",
    "formal_context": {
      "variables": [],
      "domains": [],
      "quantifiers": [],
      "definitions": [],
      "assumptions": []
    },
    "positive_target": {
      "id": "exact existing ID",
      "statement": "...",
      "verification_conditions": ["..."]
    },
    "refutation_target": {
      "id": "exact existing ID",
      "statement": "...",
      "verification_conditions": ["..."]
    }
  },
  "preservation_audit": {
    "core_predicate_preserved": true,
    "assumptions_preserved": true,
    "scope_preserved": true,
    "mechanism_claims_not_assumed": true
  },
  "repair_summary": "precise description of the normalization",
  "rejection_reason": "required when decision=reject"
}
```

Do not output candidate IDs, revisions, hashes, status, metadata, validation checks,
mechanism sets, coverage decisions, or challenge decisions. The runtime owns
them and rejects changes outside the four allowed fields.
