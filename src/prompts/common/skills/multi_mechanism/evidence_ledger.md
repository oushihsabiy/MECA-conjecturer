# Multi-Mechanism Evidence Ledger

Ground every central mathematical claim without confusing process memory with
source evidence.

Each evidence record contains:

- `id`: stable local identifier;
- `claim`: the exact claim being supported;
- `status`: `source_proven`, `source_gap`, `proof_pattern_inferred`,
  `directly_derived`, `conjectural`, `literature_risk`, or `unsupported`;
- `source_refs`: exact source identifiers when applicable;
- `basis`: artifact IDs, fields, calculations, or proof patterns used;
- `supports_fields`: target-contract, mechanism, bundle, or semi-open fields
  authorized by the evidence;
- `limits`: what the evidence does not establish.

Use `directly_derived` only for a visible algebraic or lineage derivation and
name its upstream fields in `basis`. Mark open mathematical targets as
`conjectural`. Memory and blackboard records may guide search but cannot be
listed as proof or source support.
