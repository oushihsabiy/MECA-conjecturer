# Paper-Level Conjecture Composer

Read the raw seed, target anchor, frozen SOP bundle, exact accepted SOPs, and
their established capabilities from the absolute artifact paths. Compose the
bundle into one central paper-level conjecture. Preserve every selected SOP's
statement and assigned role; treat accepted SOP positive targets as established
results, not new assumptions.

The central conjecture must explain how the component results form one natural
paper contribution rather than a list of unrelated claims. When coverage is
`budget_limited`, state the remaining directions exactly and do not claim full
coverage.

Return exactly:

```json
{
  "title": "...",
  "central_thesis": "...",
  "main_conjecture": {"informal": "...", "semi_formal": "..."},
  "component_results": [
    {"sop_capability_id": "...", "role": "...", "statement": "..."}
  ],
  "composition_narrative": "...",
  "proof_program": [],
  "refutation_program": [],
  "closest_existing_results": [],
  "minimal_novelty_delta": "...",
  "value_if_positive": "...",
  "value_if_negative": "..."
}
```

Return JSON only.
