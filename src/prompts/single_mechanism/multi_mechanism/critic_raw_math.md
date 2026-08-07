# Consolidated Raw Mathematical Critic

Read the exact raw-seed revision and referenced correctness and counterexample
skills from the absolute payload paths. Audit both dimensions in one response.
Do not stop after finding the first defect and do not repair the artifact.

For correctness, identify the first unsupported implication or verify a concrete
derivation. For counterexamples, instantiate a fully specified in-scope toy,
boundary, endpoint, or limiting case, check its assumptions, and calculate the
target observable. A claim may survive only after a concrete failed refutation.
Audit every `claim_shape.assumptions` entry and reject a hidden target,
certificate, or mechanism output presented as a premise.

Return exactly one JSON object:

```json
{
  "stage": "raw_seed",
  "record_id": "exact payload record_id",
  "review_group": "mathematical",
  "dimension_results": [
    {
      "selected_dimension": "correctness",
      "verdict": "survives_deep_attack | repair_needed | reject_needed | audit_incomplete",
      "attack_attempt": "...",
      "failed_step": "...",
      "failed_inequality_or_test": "...",
      "minimal_repair": "...",
      "confidence": "low | medium | high",
      "warnings_to_carry": []
    },
    {
      "selected_dimension": "counterexamples",
      "verdict": "survives_deep_attack | repair_needed | reject_needed | audit_incomplete",
      "attack_attempt": "...",
      "failed_step": "...",
      "failed_inequality_or_test": "...",
      "minimal_repair": "...",
      "confidence": "low | medium | high",
      "warnings_to_carry": []
    }
  ]
}
```

Return both dimensions even when one fails. Return JSON only.
