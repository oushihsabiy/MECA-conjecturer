# Research Frontier Item Critic v1

Read the exact `research_frontier_item/v2` candidate named by `record_id`, its
frozen target capability contract, raw seed, source pack, and referenced skills
from the absolute payload paths.

Audit this item as one locally coverable research slice, not as a demand to
solve the complete raw seed. Check that it contains at most two tightly related
nonroutine obligations, has a valid reduction path to the global target, states
honest activation conditions and outcome effects, and remains valuable under
both proof and refutation. Reject hidden steps that recreate the full global
program inside a nominally local target.

Return exactly one decision object:

```json
{
  "decision": "repair | promote | rollback | reject_to_memory",
  "stage": "research_frontier_item",
  "record_id": "exact payload record_id",
  "input_revision_hash": "exact payload input_revision_hash",
  "attempt": 1,
  "target_stage": "raw_seed | null",
  "target_mechanism_ids": [],
  "preserve_mechanism_ids": [],
  "repair_instructions": [],
  "blocking_findings": [],
  "warnings_to_carry": [],
  "promote_rationale": "...",
  "decision_reason": "...",
  "strongest_objection": "...",
  "frontier_scope_audit": {
    "outcome": "bounded | too_broad | irrelevant | inconclusive",
    "narrowing_checks": [],
    "hidden_full_target_steps": []
  },
  "impact_path_audit": {
    "outcome": "connected | disconnected | circular | inconclusive",
    "checked_nodes": [],
    "checked_edges": []
  },
  "activation_audit": {
    "outcome": "valid | premature | unreachable | inconclusive",
    "checked_conditions": []
  },
  "value_audit": {
    "outcome": "valuable | routine_only | low_value | inconclusive",
    "source_comparisons": [],
    "outcome_value_checks": [],
    "progress_checks": []
  },
  "difficulty_audit": {
    "outcome": "calibrated | too_easy | too_hard | inconclusive",
    "bottleneck_checks": [],
    "certificate_checks": [],
    "scope_checks": []
  }
}
```

Use `repair` for item-local scope, graph, activation, or outcome-effect defects.
Use `rollback` only when the raw seed itself is incoherent. Promotion requires
all audits to pass with concrete evidence. Global target coverage is not a
promotion requirement; a correct local impact path is.
