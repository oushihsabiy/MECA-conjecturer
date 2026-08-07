# Bundle Support Audit

Recompute support for `mechanism_bundle/v6`; do not demand complete target
closure.

- Replay dependencies in order and reject unavailable, cyclic, mismatched, or
  dishonest inputs.
- Permit independent selected mechanisms; do not require all supports to be
  ancestors of one terminal lead.
- Check simultaneous scope, parameters, quantifiers, domains, and regimes.
- Remove each selected mechanism in turn and state what substantive support is
  lost.
- Verify exact target fidelity and exact one-to-one preservation of the
  candidate's unresolved cores.
- Treat definition expansion, aliases, type erasure, domain bookkeeping, and
  signature adaptation as routine projection rather than a missing mechanism.

Return `substantive_partial` when correct nonredundant intermediates materially
support the candidate and exactly one to three named mathematical cores remain.
Return `insufficient_support` when no such support exists. Return
`full_coverage` when the route plus routine projection completes the target.
Never invent an adapter mechanism to turn partial support into nominal closure.
