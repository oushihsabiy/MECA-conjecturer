# Raw Seed Skill: Contribution Boundary

Use this skill when Seed Scout explains why a raw seed has research-grade value
even before the proof mechanism and full literature audit are complete.

## Goal

Keep novelty pressure from distorting a good source-grounded idea. A raw seed
should identify the likely contribution type and preserve unresolved novelty
questions as risks instead of pretending that proof novelty is already settled.
Formulation, unification, application, and diagnostic value count only when
they change a real mathematical boundary, rate, complexity, obstruction, or
theorem class.

## Contribution Types

Use these categories when shaping `source_boundary.minimal_delta`,
`source_boundary.risks`, and `readiness.attack_surface`:

- `formulation_value`: a better object, comparison quantity, residual, local
  model, or certificate makes the problem attackable.
- `unification_value`: one statement or diagnostic covers cases that are
  currently handled separately.
- `application_bridge_value`: the seed connects an abstract tool to a target
  algorithm, geometry, rate, or theorem family.
- `rate_or_adaptivity_value`: the seed may improve a rate, parameter regime,
  adaptivity claim, or finite-time statement.
- `proof_novelty`: a genuinely new proof step, invariant, inequality,
  obstruction, or mechanism appears necessary.
- `sharpness_value`: the seed clarifies a boundary, failure mode, counterexample
  family, or optimality threshold.

## Method

1. State the smallest contribution boundary that is faithful to the source gap.
2. Separate routine background from the possible contribution.
3. If the proof may use known tools, say so as `proof_routine_risk`; do not
   abandon the seed only when formulation, unification, application, rate,
   sharpness, or richness value still creates a research-level open tension.
4. If exact novelty is uncertain, preserve the seed and add a concrete
   `source_boundary.risks` item naming what the mechanism stage or literature
   check must resolve.

## Reject Patterns

- Claiming proof novelty when only notation or packaging changed.
- Replacing a motivation-aligned seed with a broader claim just to sound novel.
- Treating routine proof risk as harmless when the formulation or application
  bridge does not change a research-level mathematical boundary.
- Calling a low-value restatement a contribution.
- Calling lemma-level bookkeeping, diagnostic-only packaging, or a routine
  extension a contribution.
- Smuggling a proof mechanism, bridge-lemma recipe, or `mechanism_handle` into
  the raw seed to make novelty sound more developed.
- Adding long audit fields when `source_boundary` and `evidence_ledger` already
  carry the needed boundary.
