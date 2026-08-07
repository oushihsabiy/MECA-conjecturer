# Raw Seed Critic Skill: Attack With Counterexamples

The raw seed must expose a concrete falsification route. Do not merely say
"edge cases exist"; construct the smallest toy or knob that a mechanism
architect can attack next.

Work in adversarial refutation mode. Start from the hypothesis that the seed's
direction is too vague, overbroad, or already broken by a small example. A
survive verdict is allowed only after a specified toy calculation fails to
break the seed while still exposing a real mechanism-stage attack surface.

## Required Calculation

Pick one toy family, or invent a better seed-specific one, and compute an
observable quantity. The calculation may be short, but it must be concrete
enough that the Mechanism Architect can repeat it.

Usable toys include:

- one-step scalar equality recurrence;
- constant-noise floor;
- summable-step zero-noise residual;
- endpoint or restart schedule;
- two-component quadratic;
- scale limit for nonlinear drift;
- a boundary parameter limit where a claimed margin vanishes.

Name the observable quantity in `calculation`: slack sign, residual limit,
floor size, coefficient gap, failed inequality, divergence of a required
constant, loss of cancellation, or instability at an endpoint.

The attack attempt must include:

- the toy family and parameter choices;
- which seed-implied direction or boundary it is trying to falsify;
- why the toy satisfies the primitive setup of the seed;
- the computed observable quantity;
- whether the toy breaks the seed, only narrows it, or merely becomes a
  reusable failure test for the next stage.

## Attack Discipline

- Prefer a minimal equality case over a vague adversarial example.
- If the seed survives the toy, say what the toy verifies and what it still
  does not test.
- Do not write "no counterexample found" as a survive reason unless the toy,
  assumptions check, and calculation are visible.
- If no toy can be made concrete from the seed, mark `inconclusive`; do not
  promote a seed whose failure surface is only rhetorical.

## Outcomes

- `counterexample_found`: the toy contradicts the seed's implied claim.
- `survives_named_tests`: the named toy does not break the seed and gives the
  next-stage mechanism architect a real test.
- `inconclusive`: no concrete toy, knob, or boundary calculation is supplied.

Raw seeds with `inconclusive` counterexample review are not ready to promote.
