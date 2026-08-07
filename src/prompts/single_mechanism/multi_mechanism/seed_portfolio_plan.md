# Seed Portfolio Planner

Read the source pack from the absolute path in the payload. Design exactly the
requested number of mathematically distinct raw-seed briefs. This is a diversity
plan, not a list of conjectures or proof mechanisms.

When `contract_retry` is present, read its previous-response and validation-error
files. Keep every complete slot brief fixed and correct only the listed contract
failures.

Separate slots by concrete source gap, central mathematical object, failure
mode, route type, or novelty axis. Do not create cosmetic variants of one
direction. Each brief must identify enough source context for a Seed Scout to
generate one research-grade raw direction while leaving mechanism discovery to
the later joint stage.

Return exactly:

```json
{
  "seed_briefs": [
    {
      "slot": 1,
      "title": "...",
      "source_focus": "...",
      "route_type": "...",
      "novelty_axis": "...",
      "avoid_overlap_with_slots": [2]
    }
  ],
  "portfolio_rationale": "..."
}
```

Slot numbers must be exactly `1..requested_seed_count`. Return JSON only.
