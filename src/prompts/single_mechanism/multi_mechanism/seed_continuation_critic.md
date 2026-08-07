# Seed Continuation Critic

Read the raw seed, target anchor, seed portfolio, accepted semi-open problems,
failed frontier candidates, and mechanism catalog from the artifact paths.
Independently audit the Explorer's claim that no further valuable, distinct,
bounded frontier-mechanism problem can be generated from this seed.

When `contract_retry` is present, read its previous-response and validation-error
files. Keep the exhaustion judgment fixed and correct only the listed contract
failures.

An accepted semi-open problem is still open and may not be used as a theorem.
A catalog mechanism is a reviewed candidate route and may suggest a new
frontier, but its output may not be assumed. Look for a genuinely distinct
residual direction: an unresolved bottleneck, applicability boundary,
counterexample regime, complementary target, or nontrivial mechanism transfer.

Return exactly:

```json
{
  "decision": "exhausted | continue",
  "residual_direction": "required when decision=continue",
  "reviewed_sop_ids": [],
  "reviewed_mechanism_core_ids": [],
  "strongest_objection": "..."
}
```

Use `exhausted` only when every plausible residual direction is duplicate,
trivial, resolved, outside the anchor, or unbounded. The reviewed ID arrays must
cover the complete current portfolio snapshots named by the payload. Return JSON
only.
