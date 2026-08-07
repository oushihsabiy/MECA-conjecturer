# OpenProblems Raw-Seed Ingestion

This package inventories every explicit `Question`, `Conjecture`, or `Problem`
in an OpenProblems source tree and runs one small Codex extraction job per
entry. Each job reads the referenced Markdown file and exact line range, emits
one joint-search raw seed, and must pass the authoritative raw-seed contract.

The aggregate `raw_seeds.jsonl` is accepted by the existing
`--raw-seed-input` channel. With `--run-mechanism`, the CLI starts a fresh
multi-mechanism run after all extraction jobs validate. This skips ordinary
Seed Scout generation. The pipeline still performs its mandatory raw-seed
critic before mechanism search; distillation does not bypass mathematical
quality gates.

Outputs include `catalog.json`, `selection.json`, `raw_seeds.jsonl`,
`audit.jsonl`, `failures.jsonl`, `manifest.json`, and per-question attempt files
under `work/items/`. `--resume` reuses contract-valid per-question seed files
and retries only missing or invalid entries.

The complete initial workflow is in
`commands/run_openproblems_raw_seed_distillation.txt`.
