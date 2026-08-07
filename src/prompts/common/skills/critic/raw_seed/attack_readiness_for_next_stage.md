# Raw Seed Critic Skill: Attack Readiness For Mechanism Stage

This is the only raw-seed skill that checks stage handoff. Do not use it as a
substitute for correctness or counterexample attack.

## Mechanism Architect Needs

The seed should provide:

- central object;
- controlled quantity;
- source bottleneck;
- primitive data likely available;
- one or more concrete failure tests;
- closest-source mismatch or novelty risk.

The handoff should give pressure, not a finished mechanism. It may name a
failed proof step, a controlled quantity, or a toy obstruction, but it should
not prescribe the certificate, envelope, algorithmic bridge, or theorem that the
Mechanism Architect is supposed to discover.

## Readiness Blockers

- no central object;
- no controlled quantity;
- no toy case or boundary knob;
- no source-gap alignment;
- mechanism/proof/certificate already over-specified.

Use `ready_for_next_stage` only if a mechanism architect can work without
inventing the seed's problem statement from scratch and without being forced to
accept a premature mechanism recipe.
