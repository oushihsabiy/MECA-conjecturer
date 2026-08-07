# Multi-Mechanism End-to-End Entrypoints

`end_to_end/` exposes only the current multi-mechanism process and its retained
benchmark. Run the root command wrapper instead of invoking scripts directly.

## Pipeline Run

The model-free validation path is:

```bash
cd /root/workspace/benchmark/conjecturer-explorer-refutation
./conjecturer multi-mechanism --dry-run
```

Common operations are:

```bash
./conjecturer multi-mechanism --source /absolute/path/to/source/cards --output-dir /absolute/path/to/output --focus "research focus" --retrieval-mode open_web
./conjecturer multi-mechanism --resume
```

Generate and evolve independent raw-seed portfolios concurrently:

```bash
./conjecturer multi-mechanism --parallel 10 --max-sops-per-seed 3 --max-sops-total 30 --max-mechanisms-per-candidate 3 --max-mechanism-repairs 3 --resume
```

A bare `--parallel` uses two workers. `--parallel N` defaults to N requested raw
seed slots and caps model work at N concurrent calls. Raw generation,
replacement generation, and raw review share that limit. Slots that exhaust
their replacement budget are abandoned, and the promoted slots continue.
Research then runs in batches of at most N seeds; each worker processes one seed
to its terminal state before the coordinator merges the batch and performs
global deduplication. Reviewed mechanism cores remain in the global catalog for
later reuse with candidate-local revalidation.
Checkpoint protocol v4 uses immutable generations plus one atomic `CURRENT`
pointer, and completed agent calls remain under `work/joint_attempts/` until
they are merged. Codex network failures are retried according to the top-level
`retry` object in `config/config.json`.

For a frozen-corpus OpenProblems experiment, use a stable run ID. The launcher
always resumes, rejects concurrent writers to that output, and retries ordinary
process failures three times by default without changing the run ID:

```bash
OPENPROBLEMS_RUN_ID=openproblems_exp_001 OPENPROBLEMS_NUM_SEEDS=4 bash scripts/run_openproblems_frozen.sh --parallel 4 --enable-memory
```

Keep every environment assignment on that invocation line, or export it before
running the launcher. A preceding unexported assignment is not inherited by the
script. For a terminal-independent live run, launch the same command inside
`tmux`.

Re-running that exact command continues from the latest committed checkpoint or
completed isolated attempt. `OPENPROBLEMS_AUTO_RESTARTS=0` disables automatic
restarts; `SIGINT` and `SIGTERM` stop immediately after child cleanup. When
`OPENPROBLEMS_NUM_SEEDS` is unset, the launcher lets `--parallel N` select N
valid seed slots. `OPENPROBLEMS_MAX_SEED_REPLACEMENTS` controls the per-slot
replacement budget and defaults to 3. Exit 78 denotes a deterministic
projection/contract failure and is never automatically restarted.

Dry-run uses deterministic fixtures and makes no Codex or API call. A live run
requires the local-file-capable Codex CLI configuration in
`config/config.json`, or the file selected by `CONJECTURER_CONFIG_PATH`.

The pipeline state machine is:

```text
raw seed review
  -> immutable target anchor
  -> one initial provisional frontier candidate per portfolio generation by default
  -> Explorer alone proposes a mechanism
  -> Mechanism Critic review, repair, and promotion receipt
  -> Coverage Judge runs after every promotion
  -> insufficient-support loop or substantive partial-support composition
  -> revise, harden, split, emit, reject, or claim resolved
  -> candidate-only Final Challenger and at most one repair
  -> direct semi-open problem from the accepted candidate and selected mechanisms
  -> one blind and one refute probe, semantic dedupe, and zero to three tasks
  -> merge the completed generation before scheduling the next generation
```

Explorer is the only proposal-producing role. An `insufficient_support` result is an
advisory search brief, not an exact input/output contract. Typed `requires` and
`provides` can form independent roots and later multi-parent merges. The
current coverage assessment authoritatively chooses the selected composition,
with one representative packaging lead; supports need not feed a terminal
primary.

Search schemas are `target_anchor/v1`, `research_candidate/v6`,
`joint_mechanism/v4`, `joint_coverage_assessment/v3`,
`mechanism_acceptance_receipt/v3`, `candidate_challenge/v7`, and
`joint_research_pipeline/v8`. Portfolio state uses `seed_generation_plan/v1`,
`seed_portfolio/v2`, `mechanism_catalog_entry/v1`,
`portfolio_dedup_decision/v1`, and `seed_continuation_decision/v1`. Final
compatibility schemas remain
`target_capability_contract/v4`, `research_frontier_item/v2`, `mechanism/v6`,
`mechanism_bundle/v6`, and `semi_open_problem/v9`; probes use
`prover_probe/v2`. Established SOP and paper composition use
`sop_capability/v1`, `sop_coverage_assessment/v1`, `sop_bundle/v1`, and
`paper_level_conjecture/v1`. Checkpoints use `multi_mechanism_checkpoint/v4`
and `multi_mechanism_checkpoint_current/v4`. Old checkpoint, component, and
handoff schemas are rejected. New runs use policy v8; existing policy v7 runs
resume in place, while v6 and older policy outputs are not migrated.

The defaults are one initial candidate per portfolio generation, four search
rounds, at most two active candidates, one two-child split, one Final Challenger
repair per candidate, up to three mechanisms with three repairs each, and
three output tasks per seed.
Live call count varies with Critic and Coverage Judge iterations; actual role,
profile, model, and effort counts are written to
`work/run_manifest.json`.

The default output is:

```text
output/multi_mechanism_process/
  raw_seeds.jsonl
  repaired_raw_seeds.jsonl
  target_anchors.jsonl
  research_candidates.jsonl
  joint_mechanisms.jsonl
  joint_coverage_assessments.jsonl
  mechanism_catalog.jsonl
  mechanism_acceptance_receipts.jsonl
  candidate_challenges.jsonl
  resolution_candidates.jsonl
  target_capability_contracts.jsonl
  frontier_items.jsonl
  frontier_results.jsonl
  program_coverage.jsonl
  mechanisms.jsonl
  mechanism_support_requests.jsonl
  mechanism_relations.jsonl
  mechanism_bundles.jsonl
  semi_open_problem_tasks.jsonl
  work/
    run.lock
    run_status.json
    source_pack.json
    retrieval.sqlite
    retrieval_policy.json
    retrieval_events.jsonl
    memory.jsonl
    memory_index.jsonl
    branch_blackboard/
    critic_decisions.jsonl
    critic_evidence.jsonl
    shadow_critic_decisions.jsonl
    promotion_receipts.jsonl
    branch_states.jsonl
    joint_search_states.jsonl
    seed_generation_plans.jsonl
    seed_portfolios.jsonl
    portfolio_dedup_decisions.jsonl
    seed_continuation_decisions.jsonl
    frontier_states.jsonl
    checkpoints/
      CURRENT
      generations/
        <checkpoint_id>.json
    checkpoint_snapshot.json  # inspection-only mirror
    checkpoint_commit.json    # inspection-only mirror
    parallel/
    joint_attempts/
    control/
    run_manifest.json
```

`run_status.json` distinguishes running, completed, failed, and interrupted
runs and records the last checkpoint/stage plus merged and unmerged parallel
candidate counts. A stale `run.lock` file is metadata only; the kernel lock and
the PID in `run_status.json` determine whether a writer is active.

## Benchmark

Run the isolated public seed-expansion case with deterministic agents and
evaluation:

```bash
./conjecturer multi-mechanism-benchmark --dry-run --eval-mode deterministic
```

`--eval-mode codex` is the default and launches a live Codex judge. Use
`--no-eval` to exercise only the pipeline or `--skip-run` to score an existing
output. Default benchmark outputs are below
`output/benchmarks/multi_mechanism/`.
The benchmark pipeline always uses `frozen_corpus`; generation and judging run
from the prepared public case with web search and sandbox bypass disabled.
The public benchmark defaults to one SOP so its single-case score remains
comparable; pass `--max-sops-per-seed` explicitly to exercise a larger portfolio.

For the Chung benchmark, `recovery_score` is the headline metric. It is the
48-item hidden resolved-foundation recovery score after core gates and leakage
caps. `critic_aligned_score`, `delivery_score`, and `retention_gap` remain
diagnostics for whether a selected frontier candidate would survive critic and
delivery gates.

## Handoff

The root `handoff` command dispatches to `conjecturer.handoff.cli`:

```bash
./conjecturer handoff --input end_to_end/output/multi_mechanism_process/semi_open_problem_tasks.jsonl --output-dir handoff_version
```

When the source pipeline used `--dry-run`, pass `--dry-run` to `handoff` too.
Dry-run tasks produce schema-validated fixture handoffs and are rejected by the
live acceptance gate.

Projection is deterministic and accepts every current, accepted
`semi_open_problem/v9` lineage record. It writes one
`prover_handoff_bundle/v6` and `blind`, `assisted`, and `refute`
`prover_handoff_view/v6` files per task. Gate failures are recorded under the
output directory's `_rejected/` tree.

Generate the paired final handoff with:

```bash
./conjecturer final-handoff --input end_to_end/output/multi_mechanism_process/semi_open_problem_tasks.jsonl --output-dir final_handoff_version
```

The command dispatches to `conjecturer.handoff.final_cli`.
It reuses the strict lineage gate and makes one `strong_high` writing call plus
one independent `strong_high` mathematical fidelity audit per task. It emits
paired `final_prover_handoff/v5` JSON, Markdown, and LaTeX documents only when
the presentation preserves the canonical problem and both LaTeX variants
compile with shell escape disabled; only the assisted document contains the
candidate mechanism hint. `--skip-tex-compile` is reserved for local development
checks and must not be used for exported artifacts.

## Runtime Boundary and Tests

Runtime role prompts come only from
`src/prompts/single_mechanism/multi_mechanism/`. Source packs, skills, memory,
blackboards, and stage artifacts remain on disk and are passed as absolute path
references. Do not inline them into role prompt or input payloads.

Run current regressions from the repository root:

```bash
python3 -m pytest -q end_to_end/tests
```

The detailed state machine and invariants are documented in
[`../src/conjecturer/pipeline/pipeline.md`](../src/conjecturer/pipeline/pipeline.md).
