# Raw Seed Skill: Claim Shape Contract

Use this skill when Seed Scout states the mathematical shape of a raw seed. In
compact raw seed records, the shape lives at `readiness.claim_shape`.

## Goal

Give the downstream critic and Mechanism Architect enough structure to inspect
the seed without forcing Seed Scout to write a final theorem.

## Required Shape

`readiness.claim_shape` should contain:

- `central_object`: the main map, operator, residual, family, geometry,
  algorithm, function class, or obstruction being studied.
- `controlled_quantity`: the quantity the seed hopes to control, compare,
  classify, bound, or falsify.
- `assumption_to_conclusion`: the rough assumption-to-conclusion direction.
- `assumptions`: explicit `{id, statement}` premises available to every later
  stage. Use an empty array only when the direction is genuinely unconditional.

## Constraints

- Keep this at raw-seed granularity. Do not over-formalize into a final theorem.
- The shape must match `source_boundary.minimal_delta`; do not broaden it.
- If a definition is not fixed yet, state the provisional object and the
  definition risk instead of pretending it is settled.
- Do not hide the desired conclusion, a certificate, or an anticipated
  mechanism output among the assumptions.

## Reject Patterns

- `central_object` is only a broad field name.
- `controlled_quantity` is "the theorem" or "the framework".
- `assumption_to_conclusion` already assumes the desired conclusion.
