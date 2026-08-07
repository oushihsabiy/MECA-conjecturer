# Evidence Ledger Skill

Every central claim must carry an explicit evidence status. Do not write claims
as facts unless the record says why they are justified.

## Evidence Statuses

- `source_proven`: directly stated or proved by a cited source.
- `source_gap`: motivated by an explicit gap, limitation, open direction, or
  boundary in cited sources.
- `proof_pattern_inferred`: inferred by comparing proof structures across
  sources; the inference must name the proof pattern.
- `directly_derived`: algebraically or logically derived from parent record
  fields; cite those fields in `basis`.
- `conjectural`: plausible research target, not yet proved.
- `literature_risk`: a known overlap or novelty risk.
- `unsupported`: currently not grounded; avoid this unless the claim is being
  listed as a problem to repair.

## Required Record Fields

Add `evidence_ledger`: a list of evidence items.

Each evidence item must include:

- `id`
- `claim`
- `status`
- `source_refs`
- `basis`
- `supports_fields`
- `limits`

Use `supports_fields` to name the JSON fields justified by this item, for
example `raw_conjecture`, `source_boundary`, or `readiness`. For compact raw
seed records, prefer `raw_conjecture` and `source_boundary`; do not add evidence
entries merely to justify every readiness subfield.

## Grounding Rule

If a statement is only a research target, mark it `conjectural` and include a
limit such as "proof target" or "requires literature audit". If a statement is
derived from a parent seed or mechanism, mark it `directly_derived` and cite the
parent fields in `basis`.
