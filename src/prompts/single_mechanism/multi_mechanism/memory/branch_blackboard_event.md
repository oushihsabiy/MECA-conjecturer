# Branch Blackboard Event Summary

Use this category for `work/branch_blackboard/<branch_id>.jsonl`.

Purpose:

- preserve the trajectory of one raw-seed branch;
- make critic decisions, repair contracts, repair results, promotions, stops,
  and final branch outcomes inspectable;
- keep each event compact enough to scan manually.

Event contract:

```json
{
  "stage": "raw_seed | mechanism | semi_open_problem | ...",
  "actor": "stage agent | Pipeline Critic | Pipeline",
  "event_type": "candidate | critic_decision | repair_contract | repair_result | stage_promoted | stage_stopped | branch_outcome",
  "record_id": "...",
  "summary": "one short human-readable sentence",
  "payload_compact": "only fields needed to reconstruct why this event matters"
}
```

Do not store private chain-of-thought. Store outcomes, blockers, constraints,
record identifiers, source-grounded summaries, and repair obligations.
