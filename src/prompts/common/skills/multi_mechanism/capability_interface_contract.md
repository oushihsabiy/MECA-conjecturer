# Capability Interface Contract

Treat each mechanism interface as a typed, provenance-bearing mathematical
contract. Every capability record contains `id`, `statement`, `kind`,
`mathematical_type`, `domain`, `quantifiers`, `signature_hash`,
`epistemic_status`, `provenance_refs`, and `satisfied_by`.

## Identity Rules

- The semantic identity is the normalized typed tuple `id`, `statement`,
  `kind`, `mathematical_type`, `domain`, and `quantifiers`; the runtime
  recomputes its signature hash.
- Preserve all identity fields when consuming an existing capability. Equal
  IDs with unequal statements, kinds, or signatures are different and must
  fail composition.
- A `primitive` must trace to the exact frozen target-contract primitive.
- A `mechanism_output` must trace to the exact producing mechanism revision and
  interface field.
- An `unresolved_core` belongs to the frozen target contract and remains an
  open mathematical obligation. It is never an available mechanism input or an
  established mechanism output.
- `primitive`, `established`, `candidate`, and `open_obligation` are distinct
  epistemic states. A candidate output can order composition, but cannot be
  copied into theoremization assumptions as an established fact.
- Provenance is authorization, not decoration. A reference must identify the
  artifact and field that provides or requires the capability.

## Honesty Rules

Reject a mechanism that consumes its key output, assumes a synonym for it, or
claims the candidate target or an unresolved core as its output. Also reject an
output stronger than its mathematical move and worked cells. A
consumer must obtain every nonprimitive input from an earlier producer with an
identical full signature. Empty `requires` is valid only for a genuinely
unconditional mechanism.
