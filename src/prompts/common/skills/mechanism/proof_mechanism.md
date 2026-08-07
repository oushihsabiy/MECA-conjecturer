# Mechanism Skill: Core Mechanism

Use this skill to convert source-side mathematical insight into a compact
mechanism-stage object.

The output is not a theorem package. It is the core mechanism action that the
semi-open stage will later formalize.

A mechanism is not necessarily a lemma. It can be a core inequality, descent
principle, domination principle, decomposition rule, localization certificate,
comparison certificate, or proof mechanism.

## Required Core

Fill `mechanism` with five fields:

- `statement`: one compact sentence for the mechanism-stage idea, not a theorem
  family.
- `bottleneck`: the exact term, estimate, endpoint, drift, bias,
  recurrence step, or proof move that blocks the raw seed.
- `proof_object`: the mechanism object: inequality, certificate, invariant,
  potential, domination relation, decomposition, recurrence, comparison
  object, or local rule introduced by the mechanism.
- `key_move`: the local action that changes, localizes, absorbs, or pays for
  the bottleneck.
- `nonroutine_delta`: what is left after removing standard induction,
  discrete Gronwall, exact unrolling, notation changes, and routine algebra.

## Mechanism Shapes

A bridge lemma is an acceptable mechanism only when it comes with a source
principle. It is not enough to say that an auxiliary object exists and then
standard comparison proves the claim.

For example, an envelope, certificate, or local rule must be tied to a
source-specific mechanism such as curvature absorption, bias control, boundary
accounting, endpoint behavior, restart accounting, or another falsifiable local
principle. A generic sufficient certificate, recursive majorant, or slack
allocation is not enough unless it explains the raw seed's research-level
barrier.

For core inequalities, descent principles, or domination principles, the
mechanism object is the inequality or relation itself, together with the source
principle that makes it true, such as a smoothness upper model, curvature
penalty absorption, monotonicity, softmax logit gap, or action-value ordering.

## Handoff

Use `handoff.semi_open_seed` only to give Semi-Open Problem Distiller a compact
seed and `handoff.must_test` for essential tests. Do not use handoff to
postpone discovering the mechanism itself.

## Validation Surface

Use `checks` to expose the attack surface:

- `positive_cell`: one small setting the mechanism should survive;
- `obstruction_cell`: one small setting where the mechanism fails, warns, or
  needs narrowing;
- `falsification_test`: the smallest calculation that would refute it;
- `scope_limits`: what the mechanism does not cover.

## Repair Triggers

Repair the record if:

- `mechanism.key_move` is missing;
- `proof_object` is just "assume the certificate exists" or a restatement of
  the desired theorem;
- `nonroutine_delta` only names comparison, induction, exact unrolling, or
  another bookkeeping step;
- the key move is only a generic sufficient certificate, recursive majorant, or
  slack allocation with no source-specific mathematical barrier;
- `handoff` asks semi-open to invent the mechanism for the first time;
- `checks.positive_cell`, `checks.obstruction_cell`, or
  `checks.falsification_test` is missing or generic.
