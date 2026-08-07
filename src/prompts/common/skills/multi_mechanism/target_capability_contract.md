# Target Capability Contract Rules (runtime reference)

Freeze target requirements before mechanism discovery. Derive the target claim
shape from the raw seed's mathematical scope and source boundary, not from
whatever mechanisms are easy to generate.

The runtime contract is `target_capability_contract/v4`. Every target predicate,
primitive, requirement, and open obligation carries its mathematical type,
domain, quantifiers, and provenance. The target reduction is a typed DAG with
one target node; it is not a prose checklist. Keep candidate outputs and
unresolved `open_obligation` frontiers distinct from established facts.

## Primitive Registry

A primitive is data, a definition, or a source-side assumption available
before any proof mechanism runs. Each primitive must have a direct provenance
reference to the raw seed or cited source field. The following are never
primitive:

- the desired theorem or either prove-or-refute outcome;
- a certificate, invariant, comparison object, decomposition, or transfer that
  must be constructed;
- an unknown trajectory, optimizer, witness, final bound, or exact solution;
- a mechanism output relabeled as an assumption.

## Unresolved Mathematical Cores

List one to three `unresolved_core` capabilities. Each must be a checkable
mathematical assertion, not a research topic. Split independent cores into
separate candidates; keep multiple cores together only when they are coupled.
Exclude definition
expansion, parameter substitution, and direct projection unless those steps
need a new inequality, construction, or transfer.

These cores are deliberately not mechanism outputs. Later coverage asks whether
accepted mechanisms substantively support the route while these cores remain
open, not which mechanism closes each signature.

Also declare one to twelve explicit open obligations, a value contract, and a
difficulty contract. The difficulty count must equal the number of open
obligations. These fields describe the mathematical frontier; they cannot be
filled with generic labels such as `checked` or `valid`.
