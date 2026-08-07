# Raw Seed Skill: Seed Route Taxonomy

Use this skill when Seed Scout classifies why a raw research seed is worth
considering. In compact raw seed records, this classification lives at
`readiness.route_type`.

## Goal

Make the seed's origin auditable. The route type should explain which kind of
source gap or mathematical pressure produced the seed, not merely label a topic.

## Allowed Route Types

- `limitation_driven`: pushes against an explicit limitation, hypothesis, or
  scope boundary of a nearby result.
- `bottleneck_gap_driven`: targets a localized mathematical bottleneck,
  obstruction, or missing comparison object that existing arguments would need
  to address, without prescribing the proof mechanism.
- `assumption_transfer_driven`: transfers a result across changed assumptions,
  geometry, noise model, operator class, activation, metric, or regularity.
- `complexity_gap_driven`: closes a rate, dimension, sample, memory, oracle,
  iteration, or computational complexity gap.
- `geometry_mismatch_driven`: exploits a mismatch between local tangent
  conditions and global geometry, chords, fibers, invariant sets, or domains.
- `failure_case_driven`: turns a likely counterexample, obstruction, or boundary
  failure into the main research question.

## Method

Pick exactly one route type per seed. If several apply, choose the one that
best explains `source_boundary.minimal_delta`. The selected route must be
visible in `raw_conjecture`, `source_boundary`, and `readiness.claim_shape`.

## Reject Patterns

- Route type chosen only because it sounds plausible.
- A generic "generalization" with no named source boundary.
- A route type that contradicts the closest existing result relation.
