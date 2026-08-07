# Conjecturer Multi-Mechanism

[![CI](https://github.com/oushihsabiy/conjecturer-explorer-refutation/actions/workflows/ci.yml/badge.svg)](https://github.com/oushihsabiy/conjecturer-explorer-refutation/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Data: CC BY 4.0](https://img.shields.io/badge/Data-CC_BY_4.0-lightgrey.svg)](DATA_LICENSE.md)

This repository has one supported research pipeline. It turns source-grounded
raw seeds into explicit, lineage-checked semi-open proof tasks whose design
balances mathematical correctness, genuine difficulty, research value, and a
clear prove-or-refute contract.

The authoritative pipeline specification is
[`src/conjecturer/pipeline/pipeline.md`](src/conjecturer/pipeline/pipeline.md).
Historical paper-level, theorem-candidate, single-mechanism, extractor, staged,
and experimental flows are not supported entry points.

## Supported Commands

Run commands from the repository root:

```text
./conjecturer multi-mechanism [args...]
./conjecturer multi-mechanism-benchmark [args...]
./conjecturer handoff [args...]
./conjecturer final-handoff [args...]

./conjecturer codex-smoke [config.json]
./conjecturer codex-login
./conjecturer codex-status
./conjecturer codex-logout
./conjecturer help
```

There are no underscore aliases or compatibility aliases for removed flows.

## Pipeline

```text
source files
  -> raw seed + two consolidated raw reviews
  -> immutable target_anchor/v1
  -> one research_candidate/v6 frontier, with one bounded split if needed
  -> Explorer proposes joint_mechanism/v4 partial-support routes
  -> Mechanism Critic checks correctness and mechanism_acceptance_receipt/v3
  -> Coverage Judge assesses the accepted mechanism set after every promotion
  -> insufficient_support requests another useful mechanism
  -> substantive_partial joint_coverage_assessment/v3 stops mechanism expansion
  -> full_coverage hardens the frontier once, then quarantines repeated closure
  -> candidate-only candidate_challenge/v7
  -> direct semi_open_problem/v9 from the accepted candidate and selected mechanisms
  -> exactly one blind and one refute probe, with no assisted probe
  -> first blind solution hardens once; a second solution is quarantined
  -> bounded statement normalization when a probe finds a malformed problem
  -> semantic deduplication
  -> accepted SOP positive target promoted to established sop_capability/v1
  -> SOP portfolio coverage audit and one residual frontier when needed
  -> frozen SOP bundle at semantic sufficiency or configured budget
  -> one challenged paper_level_conjecture/v1 per nonempty stopped seed
```

The frontier is provisional while mechanism work is underway. Exactly one root
is created per generation, with at most one split into two independent child
frontiers. Explorer is the only role that proposes mechanisms; the Coverage
Judge diagnoses support but does not write the next proposal. Mechanism novelty,
value, and difficulty are nonblocking: a mechanism must be mathematically
correct and genuinely useful to the candidate. Once the selected set gives
substantive partial support and still leaves one to three explicit nonformal
cores, mechanism expansion stops.

Typed `requires` and `provides` interfaces define the actual composition. They
allow several independent roots and a later mechanism with multiple parents;
they do not impose a linear chain. Mechanism roles and candidate-level
primary/support fields are provisional packaging metadata. The current
coverage assessment is authoritative for the selected mechanisms, composition
order, representative primary, and supports. A semantic frontier change invalidates
the affected assessments and mechanism receipts in that lineage. Before
`emit`, coverage must be current and substantively partial. The Final Challenger then
audits only candidate-level statement closure, target duality, direct
counterexamples, source-subtracted value, and bounded difficulty. It does not
recheck mechanisms, signatures, adapters, or composition. A credible proof or counterexample becomes a
`resolution_candidate` and is never published as an open task.

The v8 search uses one root candidate per portfolio generation, four
search rounds, at most two active candidates, one two-child split per lineage,
one final repair per candidate, up to three
mechanisms with three repairs each, and at most three tasks per seed. Live call
count depends on the number of Critic and Coverage Judge iterations. Actual
calls are aggregated by role, profile, model, and reasoning effort in
`work/run_manifest.json`.

Current component schemas are deliberately incompatible with earlier artifacts:

| Artifact | Schema |
| --- | --- |
| Immutable target anchor | `target_anchor/v1` |
| Joint research candidate | `research_candidate/v6` |
| Joint mechanism | `joint_mechanism/v4` |
| Joint coverage assessment | `joint_coverage_assessment/v3` |
| Mechanism acceptance receipt | `mechanism_acceptance_receipt/v3` |
| Final challenge | `candidate_challenge/v7` |
| Joint scheduler state / manifest | `joint_research_pipeline/v8` |
| Seed generation plan | `seed_generation_plan/v1` |
| Seed portfolio | `seed_portfolio/v2` |
| Mechanism catalog entry | `mechanism_catalog_entry/v1` |
| Portfolio dedup decision | `portfolio_dedup_decision/v1` |
| Seed continuation decision | `seed_continuation_decision/v1` |
| Target capability contract | `target_capability_contract/v4` |
| Research frontier item | `research_frontier_item/v2` |
| Mechanism | `mechanism/v6` |
| Mechanism bundle | `mechanism_bundle/v6` |
| Semi-open task | `semi_open_problem/v9` |
| Frontier result | `frontier_result/v1` |
| Program coverage | `program_coverage/v1` |
| Prover probe | `prover_probe/v2` |
| Problem statement repair audit | `problem_statement_repair/v1` |
| Established SOP capability | `sop_capability/v1` |
| SOP portfolio coverage | `sop_coverage_assessment/v1` |
| SOP bundle | `sop_bundle/v1` |
| Paper-level challenge | `paper_level_challenge/v1` |
| Paper-level conjecture | `paper_level_conjecture/v1` |
| Canonical handoff | `prover_handoff_bundle/v6` |
| Handoff view | `prover_handoff_view/v6` |
| Paired final handoff | `final_prover_handoff/v5` |
| Immutable checkpoint generation | `multi_mechanism_checkpoint/v4` |
| Checkpoint current pointer | `multi_mechanism_checkpoint_current/v4` |

Resume and handoff validation fail closed on stale component schemas, hashes,
revisions, status, or lineage. New runs use pipeline policy v8. Existing v7
runs can resume in place under their original policy; v6 and older policy
manifests require a fresh output directory. Checkpoint and handoff schemas are
never implicitly migrated.

## Quick Start

Install for development or use the repository wrapper directly:

```bash
python3 -m pip install -e '.[dev]'
conjecturer help
```

The deterministic dry run makes no model or API calls:

```bash
./conjecturer multi-mechanism --dry-run
```

The default output directory is
`end_to_end/output/multi_mechanism_process/`. The accepted task collection is
`semi_open_problem_tasks.jsonl`. Joint search records are in
`target_anchors.jsonl`, `research_candidates.jsonl`,
`joint_mechanisms.jsonl`, `joint_coverage_assessments.jsonl`,
`mechanism_catalog.jsonl`, `mechanism_acceptance_receipts.jsonl`,
`candidate_challenges.jsonl`, `resolution_candidates.jsonl`,
`sop_capabilities.jsonl`, `sop_coverage_assessments.jsonl`,
`sop_bundles.jsonl`, `paper_level_challenges.jsonl`,
`paper_level_conjectures.jsonl`,
`frontier_results.jsonl`, and `program_coverage.jsonl`. Compatibility artifacts
retain their existing filenames. Seed generation plans, seed portfolios,
portfolio dedup decisions, seed continuation decisions, scheduler state, audit
state, memory, promotion receipts, and the run manifest are under `work/`.

Useful continuation commands are:

```bash
./conjecturer multi-mechanism --resume
```

Checkpoint protocol v4 writes an immutable generation under
`work/checkpoints/generations/`, materializes its public JSONL view, and then
atomically advances `work/checkpoints/CURRENT`. `CURRENT` is the only commit
point. On `--resume`, the referenced generation is validated and any missing or
divergent public JSONL files are rematerialized from it. The sole pre-commit
exception is an interrupted first checkpoint: exactly one filename-bound,
hash-valid v4 generation can reconstruct `CURRENT`. Multiple generations,
legacy mirrors, corrupt snapshots, and schema mismatches fail closed.
`work/checkpoint_snapshot.json` and `work/checkpoint_commit.json` are
inspection-only mirrors. Raw seeds are checkpointed one at a time, including
successful siblings from a partially failed parallel generation.

One process owns an output directory at a time through `work/run.lock`. A new
run refuses a nonempty output unless `--resume` is explicit; `--resume` on an
empty output safely starts it. An in-flight model call without a completed
attempt result may be repeated after a crash, but committed state and completed
joint attempt results are reused.

Run a portfolio of valid raw seeds in parallel and keep generating distinct
semi-open problems from each seed:

```bash
./conjecturer multi-mechanism --parallel 10 --max-sops-per-seed 3 --max-sops-total 30 --max-mechanisms-per-candidate 3 --max-mechanism-repairs 3 --resume
```

`--parallel` without a value uses two workers. `--parallel N` is both the
global model-call limit and, unless `--num-seeds` is explicit, the requested
raw-seed slot count. Slots that exhaust their replacement budget are abandoned
rather than blocking the promoted portfolio. Research runs in batches of at
most N seeds; each worker iterates one seed through frontier-mechanism
generations until it is independently judged exhausted or reaches its SOP cap.
Successful mechanisms are recorded in `mechanism_catalog.jsonl` for later
same-seed reuse or cross-seed adaptation. Calls write isolated results below
`work/joint_attempts/`. If interruption occurs after an agent result but before
the public checkpoint, `--resume` reuses that result instead of repeating the
model call.

The frozen OpenProblems experiment launcher always supplies `--resume`, keeps
one output directory for its run ID, and automatically restarts ordinary
failures up to three times with the same command. `SIGINT` and `SIGTERM` are
forwarded to the pipeline and are never restarted. Use a stable run ID so the
same command can also be rerun after a shell or host restart:

```bash
OPENPROBLEMS_RUN_ID=openproblems_exp_001 OPENPROBLEMS_NUM_SEEDS=4 OPENPROBLEMS_AUTO_RESTARTS=3 bash scripts/run_openproblems_frozen.sh --parallel 4 --enable-memory
```

Set `OPENPROBLEMS_AUTO_RESTARTS=0` to disable supervision and
`OPENPROBLEMS_RESTART_DELAY_SECONDS` to change the default five-second delay.

Codex transport failures use bounded exponential-backoff retry. The `retry`
object in `end_to_end/config/config.json` controls `max_retries` (the retained
total-attempt setting), `timeout_seconds`, `backoff_base_seconds`,
`backoff_max_seconds`, and `jitter`. Authentication, invalid-model, CLI-usage,
and permission failures fail immediately; DNS, connection, TLS, timeout, rate
limit, and transient 5xx failures are retried.

Retrieval is local-first and uses a deterministic SQLite FTS5 index. Production
runs default to `--retrieval-mode open_web`; use `frozen_corpus` for a fixed,
reproducible corpus or `pack_only` for the historical source-pack baseline.
`--retrieval-top-k` defaults to 8. Retrieval identity is resume-bound in the run
manifest.

A live run requires the local-file-capable Codex CLI provider configured by
`end_to_end/config/config.json`. Use `CONJECTURER_CONFIG_PATH` to select another
local config and `CONJECTURER_CODEX_HOME` to select another Codex state
directory. Do not commit API keys or generated Codex state.

## Runtime Payload Boundary

Runtime mathematical roles use prompt text only from
`src/prompts/single_mechanism/multi_mechanism/`. Source packs, skills, run
memory, branch blackboards, private memory, and artifact or contract bodies
stay on disk. Role calls receive absolute paths such as `source_pack_file`,
`skill_reference_files`, `memory_files`, `memory_prompt_files`, and review
artifact paths, then read only what they need.
The same boundary applies to `retrieval_index_file`,
`retrieval_policy_file`, and the host-managed `retrieval_trace_file`.

## ReaScholar Quota Run

The experimental [`reascholar_optimization_50/`](reascholar_optimization_50/)
project runs ReaScholar-only optimization portfolios until an exact configured
cross-domain quota is complete. It is retained for research reproducibility but
is not a supported public workflow. Current, run-specific recipes live under
[`commands/`](commands/) and are intentionally separate from the four supported
CLI workflows above.

This path-only boundary is mandatory for live runs. Remote-only API providers
cannot resolve local references and are rejected before execution.

## Benchmark

Run the isolated Chung seed-expansion case through the same pipeline and use
the model-free evaluator:

```bash
./conjecturer multi-mechanism-benchmark --dry-run --eval-mode deterministic
```

The default evaluator mode is `codex`; use it only when a live Codex judge is
intended. Benchmark artifacts are written below
`end_to_end/output/benchmarks/multi_mechanism/`.

The Chung paper benchmark now reports three separate outcomes. Its headline
`critic_aligned_score` independently replays the production mathematical,
source-value, bounded-difficulty, statement, and partial-mechanism standards on
at most three complete discovery candidates. `recovery_score` retains the
48-item diagnostic for recovering the hidden resolved foundation, while
`delivery_score` counts a critic-surviving candidate only when it also appears
in the accepted final surface. Their difference is `retention_gap`. A complete
reconstruction of the resolved source theorem is therefore a recovery hit but
not by itself a critic-aligned frontier hit.

## Handoff

Project accepted `semi_open_problem/v9` tasks into canonical v6 handoffs and three visibility
views:

```bash
./conjecturer handoff --input end_to_end/output/multi_mechanism_process/semi_open_problem_tasks.jsonl --output-dir handoff_version
```

When the source pipeline used `--dry-run`, pass `--dry-run` to `handoff` too.
Dry-run tasks produce schema-validated fixture handoffs and are rejected by the
live acceptance gate.

Handoff projection is deterministic and model-free. It reopens the referenced
artifacts, verifies current hashes and lineage, and writes `blind`, `assisted`,
and `refute` JSON/LaTeX views. Invalid inputs go to `handoff_version/_rejected/`
instead of producing a partial accepted handoff.

For concise prover-facing documents, generate a paired final handoff:

```bash
./conjecturer final-handoff --input end_to_end/output/multi_mechanism_process/semi_open_problem_tasks.jsonl --output-dir final_handoff_version
```

This command validates the same accepted lineage, then uses one `strong_high`
writing call and one independent `strong_high` fidelity audit per task. It writes
`blind` and `assisted` JSON, Markdown, and LaTeX documents only when the
presentation preserves the canonical problem. Both views share one problem
core; only `assisted` adds a compact candidate mechanism hint.

## Development

Install the package and run the deterministic suite:

```bash
python3 -m pip install -e '.[dev]'
pytest -q
python3 -m build
```

Keep generated outputs, `.codex-home/`, caches, logs, source datasets, and
handoff batches out of source-maintenance changes unless a task explicitly
updates them.

The code is MIT licensed. Full generated artifacts are published separately as
CC BY 4.0 data releases; see [`ARTIFACTS.md`](ARTIFACTS.md) and the fail-closed
[`artifact-pointer.json`](artifact-pointer.json). Architecture and contribution
rules are documented in [`ARCHITECTURE.md`](ARCHITECTURE.md) and
[`CONTRIBUTING.md`](CONTRIBUTING.md).
