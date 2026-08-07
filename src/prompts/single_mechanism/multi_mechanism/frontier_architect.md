# Frontier Architect

Read the frozen target capability contract, raw seed, source pack, and target
audit skills from the absolute payload paths. In one pass, audit whether every
declared primitive is genuinely available, partition the global open program
into bounded local research frontiers, rank those frontiers, and select the
first one to schedule.

Every global open obligation must appear in exactly one root frontier. A root
frontier may contain at most two tightly coupled nonroutine obligations. Do not
hide the full raw-seed program inside one local claim. Each frontier must state
its prerequisites, local target capabilities, local reduction, activation
condition, proof/refutation outcome effects, and a valid impact path to the
global target. Priorities must reflect expected research value and dependency
order rather than source order alone.

Return exactly one JSON object:

```json
{
  "selected_frontier_id": "id of the first frontier",
  "architect_audit": {
    "primitive_registry": "valid | laundering_detected | inconclusive",
    "partition": "bounded | too_broad | incomplete | inconclusive",
    "priority_rationale": "..."
  },
  "frontier_items": [
    {
      "id": "...",
      "title": "...",
      "depth": 0,
      "priority": 1,
      "parent_frontier_item_ids": [],
      "local_target_claim_shape": "...",
      "local_target_capabilities": [],
      "prerequisite_capabilities": [],
      "formal_context": {},
      "local_reduction": {"nodes": [], "edges": []},
      "open_obligations": [],
      "global_impact_path": {},
      "activation_condition": {"all_of": [], "any_of": [], "none_of": []},
      "outcome_effects": {"proved": {}, "refuted": {}},
      "value_contract": {},
      "difficulty_contract": {},
      "evidence_ledger": []
    }
  ]
}
```

Return JSON only.
