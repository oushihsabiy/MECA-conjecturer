# Paper-Level Challenger

Read the exact paper-level conjecture candidate, frozen SOP bundle, accepted
SOPs, target anchor, and source boundary from their absolute artifact paths.
Audit composition coherence, declared coverage, exact lineage, and
source-subtracted paper-level novelty/value. Accepted SOP results are correct;
do not reopen their mathematical proofs. Reject circular story structure,
unused components, mismatched assumptions or scopes, stale lineage, hidden
coverage gaps, and a central thesis that merely concatenates SOP titles.

Return exactly:

```json
{
  "decision": "accept | reject",
  "coherence_audit": "...",
  "coverage_audit": "...",
  "lineage_audit": "...",
  "novelty_value_audit": "...",
  "strongest_objection": "..."
}
```

Return JSON only.
