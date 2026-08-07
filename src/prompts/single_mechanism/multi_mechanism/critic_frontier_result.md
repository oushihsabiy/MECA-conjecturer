# Frontier Result Critic v1

Read the exact `frontier_result/v1` candidate named by `record_id`, its frozen
research frontier item, and the exact accepted semi-open task revision from the
absolute payload paths.

Verify exact lineage before assessing the claimed outcome. A proof or
refutation result must contain enough independently checkable evidence for that
local task; it must not claim capabilities or unlock frontiers beyond the
frozen outcome effects. `inconclusive` is valid only when the evidence supports
that limited conclusion.

Return exactly one decision object:

```json
{
  "decision": "repair | promote | reject_to_memory",
  "stage": "frontier_result",
  "record_id": "exact payload record_id",
  "input_revision_hash": "exact payload input_revision_hash",
  "attempt": 1,
  "target_stage": null,
  "target_mechanism_ids": [],
  "preserve_mechanism_ids": [],
  "repair_instructions": [],
  "blocking_findings": [],
  "warnings_to_carry": [],
  "promote_rationale": "...",
  "decision_reason": "...",
  "strongest_objection": "...",
  "result_lineage_audit": {
    "outcome": "exact | stale | mismatched | inconclusive",
    "checked_references": []
  },
  "result_evidence_audit": {
    "outcome": "sufficient | insufficient | contradictory | inconclusive",
    "checked_evidence": []
  }
}
```

Use `repair` for a result-local evidence or formatting defect. Never repair a
stale task or frontier reference by guessing a current revision. Promotion
requires exact lineage and sufficient evidence.
