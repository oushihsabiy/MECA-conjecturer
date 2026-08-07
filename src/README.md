# Current Source Layout

`src/` supports one production path: multi-mechanism generation of
lineage-checked semi-open proof tasks.

- `conjecturer/pipeline/` contains the joint scheduler, Explorer, Mechanism
  Critic and Coverage Judge integration, Final Challenger, compatibility
  projection, contracts, memory, deterministic fixtures, and detailed pipeline
  specification.
- `conjecturer/infrastructure/` contains the Codex CLI client, prompt and source-pack
  loading, IO, novelty gates, and terminal progress support used by that path.
- `prompts/single_mechanism/multi_mechanism/` contains all current runtime role
  prompts. The `single_mechanism` parent is retained only as the prompt
  namespace required by the runtime payload policy.
- `prompts/common/skills/multi_mechanism/` contains the current mathematical
  skill references. Runtime roles receive these as absolute file paths, not
  embedded prompt text.

The current artifact chain is:

```text
seed_generation_plan/v1
  -> raw seed
  -> immutable target_anchor/v1
  -> seed_portfolio/v2 generation
  -> research_candidate/v6 frontier with 1..3 unresolved mathematical cores
  -> Explorer-only joint_mechanism/v4 support proposals
  -> Mechanism Critic promotion + mechanism_acceptance_receipt/v3
  -> joint_coverage_assessment/v3 after every promotion
  -> insufficient-support loop or substantive partial-support composition
  -> candidate_challenge/v7
  -> deterministic target_capability_contract/v4
  -> deterministic research_frontier_item/v2
  -> deterministic 1..3 mechanism/v6 records + mechanism_bundle/v6
  -> semi_open_problem/v9 + blind/refute probes + portfolio_dedup_decision/v1
  -> mechanism_catalog_entry/v1 refresh + seed_continuation_decision/v1
  -> prover_probe/v2
  -> prover_handoff_bundle/v6
  -> prover_handoff_view/v6
  -> final_prover_handoff/v5
```

Coverage decisions are persisted in `joint_coverage_assessments.jsonl` beside
`research_candidates.jsonl` and `joint_mechanisms.jsonl`. The public artifact
set also includes `mechanism_catalog.jsonl`, `frontier_results.jsonl`, and
`program_coverage.jsonl`; portfolio plans, portfolio state, dedup decisions, and
continuation decisions are persisted under `work/`.

The run manifest and durable scheduler state use
`joint_research_pipeline/v8`. Explorer is the only proposal-producing role;
the Coverage Judge returns decisions and an advisory next-support brief.
Typed `requires` and `provides` may describe independent roots and multi-parent
merge mechanisms. Coverage stops at substantive partial support and selects a
representative packaging lead; supports need not feed a terminal primary.

Current validators fail closed on stale hashes and unsupported component versions.
Older candidate and mechanism schemas are rejected in this worktree. Existing
policy v7 runs resume under their original semantics; new runs use policy v8.
Checkpoint generations use `multi_mechanism_checkpoint/v4`, with the sole
commit pointer using `multi_mechanism_checkpoint_current/v4`. A uniquely valid
first generation may reconstruct a `CURRENT` that was never committed; ambiguous,
legacy, and corrupt state fails closed. v5/v6 outputs are not migrated.

Run the model-free path from the repository root:

```bash
./conjecturer multi-mechanism --dry-run
./conjecturer multi-mechanism-benchmark --dry-run --eval-mode deterministic
./conjecturer handoff --input end_to_end/output/multi_mechanism_process/semi_open_problem_tasks.jsonl
./conjecturer final-handoff --input end_to_end/output/multi_mechanism_process/semi_open_problem_tasks.jsonl
```

See [`conjecturer/pipeline/pipeline.md`](conjecturer/pipeline/pipeline.md)
for search actions, Final Challenger routing, persisted artifacts, path-only
runtime payloads, direct SOP finalization, and handoff validation.
