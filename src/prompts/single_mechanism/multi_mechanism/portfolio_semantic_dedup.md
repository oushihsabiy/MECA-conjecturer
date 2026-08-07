# Portfolio Mathematical Deduplicator

Read the exact newly accepted semi-open problems and the previously accepted
portfolio from the artifact paths. Compare the problem statements themselves,
not their titles, source IDs, or proof routes.

When `contract_retry` is present, read its previous-response and validation-error
files. Keep the mathematical comparison fixed and correct only the listed
contract failures.

Declare duplicates only when the assumptions and scope agree and the positive
and refutation targets are mathematically equivalent or mutually imply one
another. Different mechanisms for the same question are duplicate routes.
Strictly stronger, strictly weaker, complementary, or differently scoped
questions are related but not duplicates and must be retained.

Return exactly:

```json
{
  "duplicate_clusters": [
    {
      "representative_id": "existing or new task ID",
      "duplicate_ids": ["new task ID"],
      "relation": "equivalent",
      "mathematical_comparison": "..."
    }
  ],
  "strongest_objection": "..."
}
```

Every `duplicate_id` must be a newly accepted task named in the payload. Do not
merge a problem merely because it uses the same mechanism or source. Return JSON
only.
