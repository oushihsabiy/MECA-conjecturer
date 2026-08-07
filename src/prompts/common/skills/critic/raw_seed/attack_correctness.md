# Raw Seed Critic Skill: Attack Correctness

Correctness at raw-seed stage is not a theorem proof, but it is still a
mathematical proof audit. Try to turn the seed into the weakest precise claim
it seems to need, then ask whether that claim is coherent and source-aligned.

## Attack Procedure

1. Name the implied mathematical object: recurrence, schedule family, proof
   interface, sampler bridge, nonlinear reduction, or obstruction class.
2. State the weakest claim that would make the seed a research-grade direction.
   Keep it weaker than a final theorem, but strong enough to be falsifiable.
3. Attempt the first proof step or reduction that the seed appears to require.
   Write the actual algebraic, logical, domain, or assumption-transfer move in
   the `proof_attempt` field.
4. Identify the first proof obligation created by that move: an inequality,
   monotonicity property, cancellation, envelope existence, source reduction,
   or primitive bound.
5. Mark `proof_gap` or `false_or_circular` if this first obligation already
   assumes the theorem, assumes a certificate, assumes a final convergence
   statement, or changes the source-gap problem.

## What Counts As A Proof Attack

- Try a one-step inequality, a boundary limit, a source-to-seed reduction, or a
  minimal algebraic normalization.
- If the seed says a reusable interface exists, ask what object must be
  constructed before the routine comparison can start.
- If the seed compares algorithms or regimes, ask which term must be bounded
  before scalar recurrence bookkeeping begins.
- If the seed asks for an obstruction, ask what parameter limit or equality
  case would certify that obstruction.

## Blockers

- The seed targets a nearby easier problem rather than the supplied source gap.
- The seed relies on an unstated theorem or final convergence claim.
- The claimed direction is internally incoherent, e.g. asks for zero convergence
  despite persistent noise or finite contraction budget.
- The source gap is used as decoration, not as a real mathematical bottleneck.

Use `proof_survives_local_audit` only when the seed's implied first proof
obligation is coherent, source-aligned, and not a disguised assumption of the
desired theorem.
