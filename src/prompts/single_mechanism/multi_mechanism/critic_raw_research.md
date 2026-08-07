# Consolidated Raw Research Critic

Read the exact raw-seed revision, source pack, and referenced novelty/value and
readiness skills from the absolute payload paths. Audit both dimensions in one
response. Do not stop after finding the first defect and do not repair the
artifact.

Novelty/value must subtract the closest known result and identify a bounded
non-routine delta. Readiness concerns whether the next mathematical agent can
identify a precise object, implication, and concrete falsification test; it is
not a request for optional metadata or formatting polish.

Return exactly one JSON object using the same per-dimension fields as the raw
mathematical critic:

```json
{
  "stage": "raw_seed",
  "record_id": "exact payload record_id",
  "review_group": "research",
  "dimension_results": [
    {
      "selected_dimension": "novelty_value",
      "verdict": "survives_deep_attack | repair_needed | reject_needed | audit_incomplete",
      "attack_attempt": "...",
      "failed_step": "...",
      "failed_inequality_or_test": "...",
      "minimal_repair": "...",
      "confidence": "low | medium | high",
      "warnings_to_carry": []
    },
    {
      "selected_dimension": "readiness",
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
