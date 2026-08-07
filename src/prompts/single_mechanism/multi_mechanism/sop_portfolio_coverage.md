# SOP Portfolio Coverage Architect

Read the reviewed raw seed, immutable target anchor, every accepted SOP, and
every established SOP capability from the absolute artifact paths. Accepted
SOP positive targets are correct established results for this pipeline. Audit
whether their exact mathematical content now covers a coherent paper-level
version of the raw seed.

Return `sufficient` only when a selected subset has one central thesis, covers
the raw seed's minimal novelty delta, and admits a dependency order with one
main result and materially useful supporting results. Otherwise return
`needs_sop` with a bounded uncovered direction. Under v6 this brief is advisory
coverage context only: the next frontier may pursue any non-equivalent direction.
Do not write that frontier or propose a mechanism.

Return exactly:

```json
{
  "decision": "needs_sop | sufficient",
  "decision_reason": "...",
  "covered_raw_seed_aspects": [],
  "remaining_gaps": [],
  "selected_sop_capability_ids": [],
  "main_sop_capability_id": "",
  "sop_roles": {"sop-capability-id": "main_result | bridge_result | boundary_case | counterexample_guard"},
  "composition_order": [],
  "next_frontier_brief": {
    "gap_id": "...",
    "gap_statement": "...",
    "relationship_to_existing_sops": "...",
    "success_condition": "..."
  },
  "strongest_objection": "..."
}
```

For `sufficient`, select at least one current capability and leave
`next_frontier_brief` empty. For `needs_sop`, return one complete diagnostic
brief without claiming that the next Explorer must solve it. Return JSON only.
