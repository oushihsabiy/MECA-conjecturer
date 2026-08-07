# Target Capability Audit

Audit the `target_capability_contract/v4` independently of downstream mechanism
availability.

1. Reconstruct the target claim shape from the raw seed and sources.
2. For every primitive, locate the exact pre-proof datum and provenance field.
3. Try to expose output laundering: ask whether the target would already be
   substantially solved if the alleged primitive were granted.
4. Derive the indispensable nonroutine edges from the target and compare them
   by full capability signature to the proposed requirements.
5. Remove routine bookkeeping and flag requirements added only to match a
   favored mechanism.
6. Check that target scope is valuable, internally coherent, and no stronger
   than the raw-seed direction supports.
7. Check the typed formal context, target-reduction DAG acyclicity and
   target-reachability, epistemic states, open-obligation count, value
   contract, and difficulty contract. Do not accept a structurally complete
   contract if the mathematical target is trivial, undefined, or low-value.

Report separate structured results for target completeness, primitive
registry validity, requirement independence, and source/evidence grounding.
An incomplete audit or unresolved provenance cannot promote.
