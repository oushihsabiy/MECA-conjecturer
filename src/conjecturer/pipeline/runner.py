"""Orchestrate raw-seed to multi-mechanism semi-open theoremization."""

from __future__ import annotations

import argparse
import copy
import fcntl
import hashlib
import json
import os
import pathlib
import re
import signal
import socket
import sys
import time
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from typing import Any

from conjecturer.application import ArtifactStore, PipelineContext, RunConfig
from conjecturer.application.arguments import parse_args
from conjecturer.infrastructure import retrieval
from conjecturer.infrastructure.codex_client import (
    cancel_pending_codex_calls,
    reset_codex_cancellation,
)
from conjecturer.infrastructure.io_utils import (
    read_json_file,
    read_jsonl,
    write_json_file,
    write_jsonl,
)
from conjecturer.infrastructure.llm import (
    RetrievalPolicyError,
    require_local_file_capable_provider,
)
from conjecturer.infrastructure.source_pack import load_source_pack, source_chunks
from conjecturer.paths import default_config_path, project_root
from conjecturer.pipeline.agents import (
    CoverageArchitect,
    MechanismCoveragePlanner,
    MechanismExplorer,
    SemiOpenComposer,
    TargetCapabilityPlanner,
)
from conjecturer.pipeline.checkpoint_store import (
    CHECKPOINT_CURRENT_SCHEMA_VERSION,
    commit_checkpoint,
    load_checkpoint,
)
from conjecturer.pipeline.contracts import (
    FRONTIER_ITEM_SCHEMA_VERSION,
    FRONTIER_RESULT_SCHEMA_VERSION,
    MECHANISM_BUNDLE_SCHEMA_VERSION,
    MECHANISM_SCHEMA_VERSION,
    PROMOTION_RECEIPT_SCHEMA_VERSION,
    SEMI_OPEN_SCHEMA_VERSION,
    TARGET_CAPABILITY_CONTRACT_SCHEMA_VERSION,
    _prover_probe_receipt_errors,
    artifact_trust_hash,
    bundle_contract_errors,
    canonical_hash,
    canonical_runtime_hash,
    mark_support_request_fulfilled,
    normalize_support_request,
    prover_probe_input_revision_hash,
    semi_open_contract_errors,
    target_capability_contract_errors,
)
from conjecturer.pipeline.critic import (
    decision_schema_errors,
    review_coverage_plan,
    review_joint_mechanism,
    review_mechanism,
    review_semi_open_problem,
    review_target_capability_contract,
    run_frontier_refutation_probe,
    run_prover_probe,
)
from conjecturer.pipeline.critic_evidence import (
    critic_evidence_errors,
    critic_evidence_reference_errors,
    externalize_raw_critic_evidence,
)
from conjecturer.pipeline.direct_sop import (
    DIRECT_SOP_SCHEMA_VERSION,
    DirectSOPError,
    build_direct_sop,
    direct_sop_errors,
    direct_sop_is_current,
    refresh_direct_sop_hash,
)
from conjecturer.pipeline.joint_agents import (
    FinalChallenger,
    JointMechanismCoverageJudge,
    MechanismFrontierExplorer,
    PaperLevelChallenger,
    PaperLevelComposer,
    PortfolioSemanticDeduplicator,
    ProblemStatementNormalizer,
    SeedContinuationCritic,
    SeedPortfolioPlanner,
    SopPortfolioCoverageArchitect,
)
from conjecturer.pipeline.joint_contracts import (
    JOINT_COVERAGE_ASSESSMENT_SCHEMA_VERSION,
    JOINT_MECHANISM_SCHEMA_VERSION,
    JOINT_PIPELINE_SCHEMA_VERSION,
    LEGACY_CANDIDATE_CHALLENGE_SCHEMA_VERSION,
    LEGACY_JOINT_PIPELINE_SCHEMA_VERSION,
    MECHANISM_ACCEPTANCE_RECEIPT_SCHEMA_VERSION,
    RESEARCH_CANDIDATE_SCHEMA_VERSION,
    SUPPORTED_CANDIDATE_CHALLENGE_SCHEMA_VERSIONS,
    SUPPORTED_JOINT_PIPELINE_SCHEMA_VERSIONS,
    TARGET_ANCHOR_SCHEMA_VERSION,
    bind_joint_mechanism_dependencies,
    build_mechanism_acceptance_receipt,
    build_target_anchor,
    candidate_challenge_errors,
    candidate_deduplication_key,
    candidate_evidence_rank,
    emit_eligibility_errors,
    frontier_refutation_probe_errors,
    joint_coverage_assessment_errors,
    joint_mechanism_dependency_errors,
    joint_mechanism_errors,
    joint_mechanism_repair_invariant_errors,
    joint_pipeline_state_errors,
    mechanism_acceptance_receipt_envelope_errors,
    mechanism_acceptance_receipt_errors,
    normalize_joint_mechanism,
    normalize_joint_pipeline_state,
    normalize_research_candidate,
    refresh_research_candidate_hash,
    research_candidate_errors,
    target_anchor_errors,
    transition_research_candidate,
)
from conjecturer.pipeline.joint_projection import (
    JointProjectionError,
    joint_projection_record_is_current,
)
from conjecturer.pipeline.joint_projection import (
    project_accepted_candidate as project_accepted_candidate,
)
from conjecturer.pipeline.memory import (
    BranchBlackboard,
    RunMemory,
    branch_id_for_seed,
)
from conjecturer.pipeline.memory_index import write_memory_index
from conjecturer.pipeline.portfolio import (
    MECHANISM_CATALOG_SCHEMA_VERSION,
    PORTFOLIO_DEDUP_SCHEMA_VERSION,
    SEED_CONTINUATION_SCHEMA_VERSION,
    SEED_GENERATION_PLAN_SCHEMA_VERSION,
    SEED_PORTFOLIO_SCHEMA_VERSION,
    candidate_problem_fingerprint,
    catalog_snapshot_hash,
    mechanism_core_hash,
    normalize_seed_portfolio,
    portfolio_dedup_decision_errors,
    raw_seed_fingerprint,
    refresh_mechanism_catalog,
    seed_portfolio_errors,
)
from conjecturer.pipeline.problem_statement_repair import (
    build_repaired_candidate,
    build_statement_repair_receipt,
    legacy_repairable_probe_failures,
    repairable_probe_failures,
    statement_repair_receipt_errors,
    statement_repair_response_errors,
    statement_repair_trigger_hash,
)
from conjecturer.pipeline.raw_seed import RawSeedScout
from conjecturer.pipeline.raw_seed_critic import review_raw_seed
from conjecturer.pipeline.registry import (
    active_mechanisms_for_frontier,
    active_mechanisms_for_seed,
    build_mechanism_relations,
    primary_for_frontier,
    primary_for_seed,
    refresh_dependency_statuses,
    support_for_request,
    upsert_record,
)
from conjecturer.pipeline.sop_portfolio import (
    PAPER_LEVEL_CHALLENGE_SCHEMA_VERSION,
    PAPER_LEVEL_CONJECTURE_SCHEMA_VERSION,
    SOP_BUNDLE_SCHEMA_VERSION,
    SOP_CAPABILITY_SCHEMA_VERSION,
    SOP_COVERAGE_SCHEMA_VERSION,
    build_budget_limited_coverage,
    build_sop_bundle,
    build_sop_capability,
    paper_level_challenge_errors,
    paper_level_conjecture_errors,
    sop_bundle_errors,
    sop_capability_errors,
    sop_coverage_errors,
)

_REPO_ROOT = project_root()
_DEFAULT_RAW_SEED_GENERATE = RawSeedScout.generate
_MAX_JOINT_CONTRACT_RETRIES = 1
NON_RETRYABLE_EXIT_CODE = 78
RUN_STATUS_SCHEMA_VERSION = "joint_run_status/v1"


def _resolved_master_config() -> pathlib.Path:
    return default_config_path()


class NonRetryablePipelineError(RuntimeError):
    """A deterministic pipeline failure that an automatic restart cannot fix."""
_TERMINAL_BRANCH_STATUSES = {
    "raw_rejected",
    "target_capability_rejected",
    "mechanism_rejected",
    "coverage_failed",
    "semi_open_rejected",
    "no_valid_mechanism_found",
}


class AgentContractError(RuntimeError):
    """A joint runtime role exhausted its bounded contract-repair attempt."""

    def __init__(
        self,
        *,
        stage: str,
        record_id: str,
        errors: list[str],
        response_file: pathlib.Path,
        validation_file: pathlib.Path,
    ) -> None:
        self.stage = stage
        self.record_id = record_id
        self.errors = list(errors)
        self.response_file = response_file
        self.validation_file = validation_file
        super().__init__(
            f"{stage} contract failed for {record_id!r}: "
            + "; ".join(self.errors)
            + f" (response={response_file}, validation={validation_file})"
        )

# One generated raw seed, one initial candidate, one accepted two-mechanism
# composition, a coverage review after each promotion, and one accepted task.
LEAN_CLEAN_PATH_ROLE_KEYS = (
    "raw_seed_generate",
    "critic_raw_math",
    "critic_raw_research",
    "mechanism_frontier_explorer",
    "critic_mechanism",
    "joint_mechanism_coverage_judge",
    "mechanism_frontier_explorer",
    "critic_mechanism",
    "joint_mechanism_coverage_judge",
    "final_challenger",
    "prover_probe_blind",
    "prover_probe_refute",
)






@contextmanager
def _exclusive_run_lock(lock_path: pathlib.Path) -> Iterator[None]:
    """Reject concurrent writers while allowing crash-released stale lock files."""

    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("a+", encoding="utf-8")
    acquired = False
    try:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            handle.seek(0)
            holder = handle.read().strip() or "holder metadata unavailable"
            raise RuntimeError(
                "output directory is already in use by another pipeline process: "
                f"{lock_path} ({holder})"
            ) from None
        acquired = True
        metadata = {
            "pid": os.getpid(),
            "hostname": socket.gethostname(),
            "scheduler_launch_id": os.environ.get(
                "CONJECTURER_SCHEDULER_LAUNCH_ID", ""
            ),
            "scheduler_job_id": os.environ.get(
                "CONJECTURER_SCHEDULER_JOB_ID", ""
            ),
            "scheduler_run_id": os.environ.get(
                "CONJECTURER_SCHEDULER_RUN_ID", ""
            ),
            "started_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "output_dir": str(lock_path.parent.parent.resolve()),
        }
        handle.seek(0)
        handle.truncate()
        json.dump(metadata, handle, ensure_ascii=True, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
        yield
    finally:
        if acquired:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


def _utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _write_run_status(
    paths: dict[str, pathlib.Path],
    status: dict[str, Any],
    *,
    artifacts: dict[str, list[dict[str, Any]]] | None = None,
) -> None:
    payload = dict(status)
    payload["schema_version"] = RUN_STATUS_SCHEMA_VERSION
    payload["updated_at_utc"] = _utc_now()
    payload["parallel_summary"] = _parallel_attempt_summary(paths)
    if artifacts is not None:
        _update_run_status_progress(payload, paths=paths, artifacts=artifacts)
    write_json_file(paths["run_status"], payload)


def _new_running_status(
    paths: dict[str, pathlib.Path], previous: dict[str, Any]
) -> dict[str, Any]:
    previous_status = str(previous.get("status", ""))
    resume_count = int(previous.get("resume_count", 0) or 0)
    abandoned_recoveries = int(previous.get("abandoned_recoveries", 0) or 0)
    if previous_status:
        resume_count += 1
    if previous_status == "running":
        abandoned_recoveries += 1
    return {
        "schema_version": RUN_STATUS_SCHEMA_VERSION,
        "status": "running",
        "pid": os.getpid(),
        "hostname": socket.gethostname(),
        "scheduler_launch_id": os.environ.get(
            "CONJECTURER_SCHEDULER_LAUNCH_ID", ""
        ),
        "scheduler_job_id": os.environ.get(
            "CONJECTURER_SCHEDULER_JOB_ID", ""
        ),
        "scheduler_run_id": os.environ.get(
            "CONJECTURER_SCHEDULER_RUN_ID", ""
        ),
        "output_dir": str(paths["run_status"].parent.parent.resolve()),
        "started_at_utc": _utc_now(),
        "updated_at_utc": _utc_now(),
        "finished_at_utc": "",
        "resume_count": resume_count,
        "abandoned_recoveries": abandoned_recoveries,
        "last_checkpoint_id": str(previous.get("last_checkpoint_id", "")),
        "last_stage": "startup",
        "last_seed_id": "",
        "last_candidate_id": "",
        "error_summary": {},
        "parallel_summary": _parallel_attempt_summary(paths),
    }


def run(args: argparse.Namespace) -> dict[str, Any]:
    """Run the joint frontier-mechanism search pipeline."""
    _resolve_pipeline_policy_args(args)
    _resolve_portfolio_args(args)
    _validate_joint_args(args)
    args._run_config = RunConfig.from_namespace(args)

    output_dir = pathlib.Path(args.output_dir)
    work_dir = output_dir / "work"
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    paths = _artifact_paths(output_dir, work_dir)
    with _exclusive_run_lock(paths["run_lock"]):
        _reject_accidental_output_reuse(args, output_dir=output_dir, paths=paths)
        try:
            previous = (
                read_json_file(paths["run_status"])
                if paths["run_status"].exists()
                else {}
            )
        except (OSError, ValueError, json.JSONDecodeError):
            # run_status is scheduler-facing telemetry, not resume authority.
            # CURRENT remains recoverable even if this derived view is corrupt.
            previous = {}
        previous = previous if isinstance(previous, dict) else {}
        status = _new_running_status(paths, previous)
        _write_run_status(paths, status)
        try:
            result = _run_locked(args, output_dir=output_dir, work_dir=work_dir)
            status.update(
                {
                    "status": "completed",
                    "finished_at_utc": _utc_now(),
                    "error_summary": {},
                    "result_summary": copy.deepcopy(result),
                }
            )
            _write_run_status(paths, status)
            return result
        except (KeyboardInterrupt, SystemExit) as exc:
            exit_code = (
                int(exc.code)
                if isinstance(exc, SystemExit) and isinstance(exc.code, int)
                else 130
            )
            status.update(
                {
                    "status": "interrupted",
                    "finished_at_utc": _utc_now(),
                    "error_summary": {
                        "type": type(exc).__name__,
                        "message": str(exc),
                        "exit_code": exit_code,
                        "retryable": False,
                    },
                }
            )
            _write_run_status(paths, status)
            raise
        except Exception as exc:
            retryable = not isinstance(
                exc, (JointProjectionError, NonRetryablePipelineError)
            )
            status.update(
                {
                    "status": "failed",
                    "finished_at_utc": _utc_now(),
                    "error_summary": {
                        "type": type(exc).__name__,
                        "message": str(exc),
                        "stage": str(getattr(exc, "stage", "")),
                        "candidate_id": str(getattr(exc, "candidate_id", "")),
                        "retryable": retryable,
                    },
                }
            )
            _write_run_status(paths, status)
            raise


def _run_locked(
    args: argparse.Namespace,
    *,
    output_dir: pathlib.Path,
    work_dir: pathlib.Path,
) -> dict[str, Any]:
    """Run while holding the output directory's process-wide lock."""
    os.environ["CONJECTURER_DRY_RUN"] = "1" if args.dry_run else "0"
    parallel_worker = bool(getattr(args, "_parallel_worker", False))
    parallel_workers = max(1, int(getattr(args, "parallel", 1) or 1))
    if not parallel_worker:
        reset_codex_cancellation()

    paths = _artifact_paths(output_dir, work_dir)
    for key, value in dict(
        getattr(args, "_parallel_shared_paths", {}) or {}
    ).items():
        if key in paths:
            paths[key] = pathlib.Path(str(value))
    _reject_accidental_output_reuse(args, output_dir=output_dir, paths=paths)
    _print_header(args, output_dir)

    if not args.dry_run:
        require_local_file_capable_provider(_resolved_master_config())
    source_pack = _load_source_pack(args, paths)
    retrieval_identity, retrieval_policy = _prepare_retrieval(
        args,
        paths,
        source_pack=source_pack,
    )
    _validate_resume_retrieval_identity(args, paths, retrieval_identity)
    write_json_file(paths["retrieval_policy"], retrieval_policy)
    _write_manifest_identity(args, paths, retrieval_identity)
    chunks = source_chunks(source_pack)

    artifacts = _load_artifacts(paths) if args.resume else _empty_artifacts()
    if args.raw_seed_input:
        artifacts["raw_seeds"] = _load_raw_seed_input(
            args.raw_seed_input,
            expected_count=int(args.num_seeds),
            output_raw_seed_path=paths["raw_seeds"],
        )
    if args.resume:
        expected_validation_mode = "dry_run" if args.dry_run else "live"
        _reconcile_checkpoint_sidecars(paths, artifacts)
        restored_resume_placeholders = _restore_resume_placeholders(artifacts)
        reopened_final_repairs = _reopen_final_repair_candidates(
            args=args,
            artifacts=artifacts,
        )
        restored_runtime_probe_failures = (
            _restore_runtime_failed_prover_probe_candidates(artifacts)
        )
        restored_projection_promotions = (
            _restore_interrupted_joint_projection_promotions(
                artifacts,
                expected_validation_mode=expected_validation_mode,
            )
        )
        if (
            restored_resume_placeholders
            or reopened_final_repairs
            or restored_runtime_probe_failures
            or restored_projection_promotions
        ):
            _synchronize_runtime_state(artifacts)
        _validate_resume_artifact_versions(
            artifacts,
            expected_validation_mode=expected_validation_mode,
            expected_pipeline_schema=str(args._pipeline_schema_version),
        )
        _validate_critic_evidence_references(
            artifacts, paths["critic_evidence"]
        )
        _validate_problem_statement_repairs(paths["problem_statement_repairs"])
        if (
            restored_resume_placeholders
            or reopened_final_repairs
            or restored_runtime_probe_failures
            or restored_projection_promotions
        ):
            _checkpoint(paths, artifacts)
        recovered: list[dict[str, Any]] = []
        if not parallel_worker:
            artifacts, recovered = _recover_parallel_attempts(
                paths,
                artifacts,
                args=args,
                retrieval_identity=retrieval_identity,
                retrieval_policy=retrieval_policy,
            )
            if recovered:
                _validate_resume_artifact_versions(
                    artifacts,
                    expected_validation_mode=(
                        "dry_run" if args.dry_run else "live"
                    ),
                    expected_pipeline_schema=str(args._pipeline_schema_version),
                )
                _validate_critic_evidence_references(
                    artifacts, artifacts.get("critic_evidence", [])
                )
                _validate_problem_statement_repairs(
                    paths["problem_statement_repairs"]
                )
        if recovered:
            _checkpoint(paths, artifacts)
            for attempt in recovered:
                _mark_parallel_attempt_merged(attempt, status="recovered")
        _rebuild_committed_runtime_context(
            paths,
            artifacts,
            enabled=bool(args.memory_enabled),
            max_records=int(args.memory_max_records),
        )

    memory = RunMemory(
        paths["memory"],
        enabled=bool(args.memory_enabled),
        max_records=int(args.memory_max_records),
    )
    blackboard = BranchBlackboard(
        paths["branch_blackboard"], enabled=bool(args.memory_enabled)
    )
    run_config = getattr(args, "_run_config", None)
    if not isinstance(run_config, RunConfig):
        run_config = RunConfig.from_namespace(args)
    context = PipelineContext(
        config=run_config,
        paths=paths,
        artifact_store=ArtifactStore(artifacts, paths, _checkpoint),
        source_pack=source_pack,
        memory=memory,
        blackboard=blackboard,
    )
    args._pipeline_context = context
    artifacts = context.artifacts
    reprobe_seed_ids: set[str] = {
        str((item.get("raw_seed_reference") or {}).get("id", ""))
        for item in artifacts["semi_open_problem_tasks"]
        if isinstance(item, dict)
        and item.get("schema_version") == DIRECT_SOP_SCHEMA_VERSION
        and item.get("status") == "candidate"
        and str((item.get("raw_seed_reference") or {}).get("id", ""))
        and str((item.get("metadata") or {}).get("last_resume_reprobe_token", ""))
        != _resume_reprobe_token(item)
    }
    if args.resume:
        reprobe_seed_ids.update(
            _rebuild_stale_joint_projections(
                paths=paths,
                memory=memory,
                blackboard=blackboard,
                artifacts=artifacts,
            )
        )
    scout = RawSeedScout()
    seed_planner = SeedPortfolioPlanner()
    explorer = MechanismFrontierExplorer()
    coverage_judge = JointMechanismCoverageJudge()
    challenger = FinalChallenger()
    statement_normalizer = ProblemStatementNormalizer()
    semantic_deduplicator = PortfolioSemanticDeduplicator()
    continuation_critic = SeedContinuationCritic()
    seed_plan = _ensure_seed_generation_plan(
        args=args,
        paths=paths,
        source_pack=source_pack,
        planner=seed_planner,
        artifacts=artifacts,
    )
    _ensure_raw_seeds(
        args=args,
        paths=paths,
        source_pack=source_pack,
        memory=memory,
        scout=scout,
        artifacts=artifacts,
        parallel_workers=parallel_workers,
        seed_plan=seed_plan,
    )
    if not parallel_worker:
        _ensure_valid_seed_slots(
            args=args,
            paths=paths,
            source_pack=source_pack,
            chunks=chunks,
            memory=memory,
            blackboard=blackboard,
            scout=scout,
            explorer=explorer,
            coverage_judge=coverage_judge,
            challenger=challenger,
            statement_normalizer=statement_normalizer,
            continuation_critic=continuation_critic,
            artifacts=artifacts,
            retrieval_identity=retrieval_identity,
            retrieval_policy=retrieval_policy,
        )
    selected_seed_id = str(getattr(args, "_parallel_seed_id", "") or "")
    portfolio_wave = max(
        (
            int(item.get("wave", 0) or 0)
            for item in artifacts["portfolio_dedup_decisions"]
            if isinstance(item, dict)
        ),
        default=0,
    )
    if not parallel_worker:
        reviewed_task_ids = {
            str(task_id)
            for decision in artifacts["portfolio_dedup_decisions"]
            if isinstance(decision, dict)
            for task_id in decision.get("new_task_ids", [])
            if str(task_id)
        }
        pending_dedup_ids = sorted(
            str(item.get("id", ""))
            for item in artifacts["semi_open_problem_tasks"]
            if item.get("status") == "accepted"
            and str(item.get("id", "")) not in reviewed_task_ids
        )
        if pending_dedup_ids:
            portfolio_wave += 1
            _apply_global_portfolio_dedup(
                pending_dedup_ids,
                wave=portfolio_wave,
                args=args,
                paths=paths,
                source_pack=source_pack,
                deduplicator=semantic_deduplicator,
                artifacts=artifacts,
            )
            _enforce_global_sop_cap(args=args, artifacts=artifacts)
            artifacts["mechanism_catalog"] = refresh_mechanism_catalog(artifacts)
            _refresh_all_seed_portfolios(artifacts)
            _checkpoint(paths, artifacts)
    _reopen_budget_limited_portfolios(args=args, artifacts=artifacts)
    while True:
        accepted_before = {
            str(item.get("id", ""))
            for item in artifacts["semi_open_problem_tasks"]
            if item.get("status") == "accepted"
        }
        if len(accepted_before) >= int(args.max_sops_total):
            _mark_global_sop_cap(
                artifacts,
                reason="global SOP cap reached",
                limit=int(args.max_sops_total),
                observed=len(accepted_before),
            )
            break
        seeds_to_process = _portfolio_seed_records(
            artifacts,
            requested=int(args.num_seeds),
            selected_seed_id=selected_seed_id,
        )
        active_seeds = [
            item
            for item in seeds_to_process
            if _seed_needs_portfolio_generation(
                item,
                args=args,
                artifacts=artifacts,
                reprobe_seed_ids=reprobe_seed_ids,
            )
        ]
        remaining = int(args.max_sops_total) - len(accepted_before)
        active_seeds = active_seeds[
            : min(max(0, remaining), parallel_workers)
        ]
        if not active_seeds:
            break
        portfolio_wave += 1
        args._portfolio_wave = portfolio_wave
        progressed = False
        if not parallel_worker and parallel_workers > 1:
            artifacts = _run_seed_branches_parallel(
                args=args,
                paths=paths,
                artifacts=artifacts,
                seeds=active_seeds,
                retrieval_identity=retrieval_identity,
                retrieval_policy=retrieval_policy,
            )
            progressed = True
        else:
            for seed in active_seeds:
                outcome = _process_joint_seed_generation(
                    seed,
                    args=args,
                    paths=paths,
                    source_pack=source_pack,
                    chunks=chunks,
                    memory=memory,
                    blackboard=blackboard,
                    scout=scout,
                    explorer=explorer,
                    coverage_judge=coverage_judge,
                    challenger=challenger,
                    statement_normalizer=statement_normalizer,
                    continuation_critic=continuation_critic,
                    artifacts=artifacts,
                )
                progressed = progressed or outcome is not None
        consumed_reprobe_seed_ids = {
            str(seed.get("id", ""))
            for seed in active_seeds
            if str(seed.get("id", "")) in reprobe_seed_ids
        }
        if consumed_reprobe_seed_ids:
            _mark_resume_reprobes_consumed(
                artifacts,
                seed_ids=consumed_reprobe_seed_ids,
            )
            reprobe_seed_ids.difference_update(consumed_reprobe_seed_ids)
        artifacts["mechanism_catalog"] = refresh_mechanism_catalog(artifacts)
        accepted_after = {
            str(item.get("id", ""))
            for item in artifacts["semi_open_problem_tasks"]
            if item.get("status") == "accepted"
        }
        new_task_ids = sorted(accepted_after - accepted_before)
        if not parallel_worker:
            _apply_global_portfolio_dedup(
                new_task_ids,
                wave=portfolio_wave,
                args=args,
                paths=paths,
                source_pack=source_pack,
                deduplicator=semantic_deduplicator,
                artifacts=artifacts,
            )
            _enforce_global_sop_cap(args=args, artifacts=artifacts)
            artifacts["mechanism_catalog"] = refresh_mechanism_catalog(artifacts)
        if not parallel_worker:
            _refresh_all_seed_portfolios(artifacts)
        _checkpoint(paths, artifacts)
        if bool(getattr(args, "_portfolio_single_wave", False)) or not progressed:
            break

    if not parallel_worker and not bool(getattr(args, "skip_paper_level", False)):
        _finalize_paper_level_portfolios(
            args=args,
            paths=paths,
            artifacts=artifacts,
        )
    _checkpoint(paths, artifacts)
    write_memory_index(paths)
    completed_seed_ids = {
        str(state.get("raw_seed_id", ""))
        for state in artifacts["branch_states"]
        if state.get("status") == "complete" and state.get("raw_seed_id")
    }
    completed_seed_ids.update(
        str((portfolio.get("raw_seed_reference") or {}).get("id", ""))
        for portfolio in artifacts["seed_portfolios"]
        if portfolio.get("status")
        in {"covered", "exhausted", "cap_reached", "budget_exhausted", "seed_quota_exhausted"}
        and (portfolio.get("raw_seed_reference") or {}).get("id")
    )
    completed = len(completed_seed_ids)
    accepted_tasks = [
        item
        for item in artifacts["semi_open_problem_tasks"]
        if item.get("status") == "accepted"
    ]
    accepted_papers = [
        item
        for item in artifacts["paper_level_conjectures"]
        if item.get("status") == "accepted"
    ]
    requested_seed_slots = int(args.num_seeds)
    valid_seed_slots = _valid_seed_by_slot(
        artifacts, requested=requested_seed_slots
    )
    promoted_seed_slots = len(valid_seed_slots)
    abandoned_seed_slots = [
        slot
        for slot in range(1, requested_seed_slots + 1)
        if slot not in valid_seed_slots
    ]
    rejected_seed_attempts = sum(
        1
        for decision in artifacts["critic_decisions"]
        if decision.get("stage") == "raw_seed"
        and decision.get("decision") == "reject_to_memory"
    )
    replacement_attempts = sum(
        1
        for seed in artifacts["raw_seeds"]
        if int((seed.get("metadata") or {}).get("seed_slot_attempt", 1) or 1)
        > 1
    )
    llm_calls = _summarize_llm_calls(read_jsonl(paths["retrieval_trace"]))
    parallel_summary = _parallel_attempt_summary(paths)
    manifest = {
        "pipeline": "joint_frontier_mechanism",
        "schema_version": str(
            getattr(args, "_pipeline_schema_version", JOINT_PIPELINE_SCHEMA_VERSION)
        ),
        "dry_run": bool(args.dry_run),
        "parallel_workers": parallel_workers,
        "memory_enabled": bool(args.memory_enabled),
        "paper_level_enabled": not bool(getattr(args, "skip_paper_level", False)),
        "shared_memory_file": str(
            _shared_memory_file(args) or ""
        ),
        "critic_rollout": str(args.critic_rollout),
        "raw_seed_gate_mode": str(args.raw_seed_gate_mode),
        "retrieval": retrieval_identity,
        "llm_calls": llm_calls,
        "lean_clean_path_call_budget": {
            "scope": "one generated raw seed, one candidate, one accepted task",
            "expected_calls": len(LEAN_CLEAN_PATH_ROLE_KEYS),
            "role_keys": list(LEAN_CLEAN_PATH_ROLE_KEYS),
        },
        "raw_seed_count": len(artifacts["raw_seeds"]),
        "requested_seed_slots": requested_seed_slots,
        "promoted_seed_slots": promoted_seed_slots,
        "abandoned_seed_slots": abandoned_seed_slots,
        "rejected_seed_attempts": rejected_seed_attempts,
        "replacement_seed_attempts": replacement_attempts,
        "target_anchor_count": len(artifacts["target_anchors"]),
        "research_candidate_count": len(artifacts["research_candidates"]),
        "joint_mechanism_count": len(artifacts["joint_mechanisms"]),
        "joint_coverage_assessment_count": len(
            artifacts["joint_coverage_assessments"]
        ),
        "mechanism_catalog_count": len(artifacts["mechanism_catalog"]),
        "seed_portfolio_count": len(artifacts["seed_portfolios"]),
        "portfolio_wave_count": portfolio_wave,
        "mechanism_acceptance_receipt_count": len(
            [
                item
                for item in artifacts["mechanism_acceptance_receipts"]
                if item.get("status") == "current"
            ]
        ),
        "candidate_challenge_count": len(artifacts["candidate_challenges"]),
        "resolution_candidate_count": len(artifacts["resolution_candidates"]),
        "semi_open_problem_task_count": len(accepted_tasks),
        "sop_capability_count": len(artifacts["sop_capabilities"]),
        "sop_coverage_assessment_count": len(
            artifacts["sop_coverage_assessments"]
        ),
        "sop_bundle_count": len(artifacts["sop_bundles"]),
        "paper_level_conjecture_count": len(accepted_papers),
        "completed_raw_seed_count": completed,
        "parallel_summary": parallel_summary,
        "budgets": {
            "initial_candidates": int(args.initial_candidates),
            "max_search_rounds": int(args.max_search_rounds),
            "max_coverage_reviews": int(args.max_coverage_reviews),
            "max_active_candidates": int(args.max_active_candidates),
            "max_splits_per_candidate": int(args.max_splits_per_candidate),
            "max_output_tasks_per_seed": int(args.max_output_tasks_per_seed),
            "max_sops_total": int(args.max_sops_total),
            "max_frontier_attempts_per_seed": int(
                args.max_frontier_attempts_per_seed
            ),
            "stable_rounds": int(args.stable_rounds),
            "max_final_repairs": int(args.max_final_repairs),
            "max_mechanisms_per_candidate": int(
                args.max_mechanisms_per_candidate
            ),
            "max_mechanism_repairs": int(args.max_mechanism_repairs),
            "max_seed_replacements": int(args.max_regeneration_rounds),
            "prover_probes": {
                "blind": int(args.blind_probes),
                "refute": int(args.refute_probes),
                "assisted": 0,
            },
        },
    }
    write_json_file(paths["manifest"], manifest)
    if not parallel_worker:
        (paths["parallel"].parent / "parallel_failures.json").unlink(
            missing_ok=True
        )
    if not args.quiet:
        print(
            f"[MultiMechanism] Seed slots:       "
            f"{promoted_seed_slots}/{requested_seed_slots} promoted"
        )
        if abandoned_seed_slots:
            print(
                "[MultiMechanism] Abandoned slots:  "
                + ", ".join(str(slot) for slot in abandoned_seed_slots)
            )
        print(
            f"[MultiMechanism] Seed attempts:    "
            f"{rejected_seed_attempts} rejected, {replacement_attempts} replacements"
        )
        print(f"[MultiMechanism] Target anchors:   {len(artifacts['target_anchors'])}")
        print(f"[MultiMechanism] Candidates:       {len(artifacts['research_candidates'])}")
        print(f"[MultiMechanism] Challenges:       {len(artifacts['candidate_challenges'])}")
        print(f"[MultiMechanism] Resolution leads: {len(artifacts['resolution_candidates'])}")
        print(f"[MultiMechanism] Semi-open tasks:   {len(accepted_tasks)}")
        print(f"[MultiMechanism] SOP capabilities:  {len(artifacts['sop_capabilities'])}")
        print(f"[MultiMechanism] Paper conjectures: {len(accepted_papers)}")
        print(
            "[MultiMechanism] Unmerged accepts:  "
            f"{parallel_summary['final_challenger_accepts_awaiting_projection']}"
        )
        print(
            "[MultiMechanism] Incomplete workers: "
            f"{parallel_summary['incomplete_attempts']}"
        )
    return {
        "output_dir": str(output_dir),
        "raw_seed_count": len(artifacts["raw_seeds"]),
        "requested_seed_slots": requested_seed_slots,
        "promoted_seed_slots": promoted_seed_slots,
        "abandoned_seed_slots": abandoned_seed_slots,
        "rejected_seed_attempts": rejected_seed_attempts,
        "replacement_seed_attempts": replacement_attempts,
        "target_anchor_count": len(artifacts["target_anchors"]),
        "target_anchors_path": str(paths["target_anchors"]),
        "research_candidate_count": len(artifacts["research_candidates"]),
        "research_candidates_path": str(paths["research_candidates"]),
        "joint_mechanism_count": len(artifacts["joint_mechanisms"]),
        "joint_mechanisms_path": str(paths["joint_mechanisms"]),
        "joint_coverage_assessment_count": len(
            artifacts["joint_coverage_assessments"]
        ),
        "mechanism_catalog_count": len(artifacts["mechanism_catalog"]),
        "mechanism_catalog_path": str(paths["mechanism_catalog"]),
        "seed_portfolio_count": len(artifacts["seed_portfolios"]),
        "seed_portfolios_path": str(paths["seed_portfolios"]),
        "joint_coverage_assessments_path": str(
            paths["joint_coverage_assessments"]
        ),
        "mechanism_acceptance_receipt_count": len(
            [
                item
                for item in artifacts["mechanism_acceptance_receipts"]
                if item.get("status") == "current"
            ]
        ),
        "candidate_challenge_count": len(artifacts["candidate_challenges"]),
        "resolution_candidate_count": len(artifacts["resolution_candidates"]),
        "target_capability_contract_count": len(
            artifacts["target_capability_contracts"]
        ),
        "frontier_item_count": len(
            [item for item in artifacts["frontier_items"] if item.get("status") == "frozen"]
        ),
        "mechanism_count": len(
            [item for item in artifacts["mechanisms"] if item.get("status") == "accepted"]
        ),
        "bundle_count": len(
            [item for item in artifacts["mechanism_bundles"] if item.get("status") == "frozen"]
        ),
        "semi_open_problem_task_count": len(accepted_tasks),
        "sop_capability_count": len(artifacts["sop_capabilities"]),
        "sop_coverage_assessment_count": len(
            artifacts["sop_coverage_assessments"]
        ),
        "sop_bundle_count": len(artifacts["sop_bundles"]),
        "paper_level_conjecture_count": len(accepted_papers),
        "completed_raw_seed_count": completed,
        "parallel_workers": parallel_workers,
        "parallel_summary": parallel_summary,
        "retrieval": retrieval_identity,
        "semi_open_problem_tasks_path": str(paths["semi_open_problem_tasks"]),
        "paper_level_conjectures_path": str(paths["paper_level_conjectures"]),
    }


def _portfolio_seed_records(
    artifacts: dict[str, list[dict[str, Any]]],
    *,
    requested: int,
    selected_seed_id: str,
) -> list[dict[str, Any]]:
    records = [
        *artifacts["raw_seeds"],
        *artifacts["repaired_raw_seeds"],
    ]
    by_slot: dict[int, dict[str, Any]] = {}
    for position, seed in enumerate(records):
        if not isinstance(seed, dict):
            continue
        if selected_seed_id and str(seed.get("id", "")) != selected_seed_id:
            continue
        metadata = seed.get("metadata") if isinstance(seed.get("metadata"), dict) else {}
        slot = int(
            metadata.get("seed_slot", metadata.get("generation_index", position) + 1)
            or position + 1
        )
        if not 1 <= slot <= max(1, requested):
            continue
        current = by_slot.get(slot)
        current_meta = (
            current.get("metadata")
            if isinstance((current or {}).get("metadata"), dict)
            else {}
        )
        rank = (
            1
            if any(
                str(item.get("id", "")) == str(seed.get("id", ""))
                for item in artifacts["repaired_raw_seeds"]
            )
            else 0,
            int(metadata.get("seed_slot_attempt", 1) or 1),
        )
        current_rank = (
            1
            if current
            and any(
                str(item.get("id", "")) == str(current.get("id", ""))
                for item in artifacts["repaired_raw_seeds"]
            )
            else 0,
            int(current_meta.get("seed_slot_attempt", 1) or 1),
        )
        if current is None or rank >= current_rank:
            by_slot[slot] = seed
    return [by_slot[slot] for slot in sorted(by_slot)]


def _ensure_valid_seed_slots(
    *,
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    source_pack: dict[str, Any],
    chunks: list[dict[str, Any]],
    memory: RunMemory,
    blackboard: BranchBlackboard,
    scout: RawSeedScout,
    explorer: MechanismFrontierExplorer,
    coverage_judge: JointMechanismCoverageJudge,
    challenger: FinalChallenger,
    statement_normalizer: ProblemStatementNormalizer,
    continuation_critic: SeedContinuationCritic,
    artifacts: dict[str, list[dict[str, Any]]],
    retrieval_identity: dict[str, Any],
    retrieval_policy: dict[str, Any],
) -> list[dict[str, Any]]:
    requested = max(1, int(args.num_seeds))
    max_attempts = 1 + max(0, int(args.max_regeneration_rounds))
    while True:
        valid_by_slot = _valid_seed_by_slot(artifacts, requested=requested)
        duplicate_slots = _duplicate_seed_slots(valid_by_slot)
        for slot, representative_slot in duplicate_slots.items():
            duplicate = valid_by_slot.pop(slot)
            artifacts["repaired_raw_seeds"] = [
                item
                for item in artifacts["repaired_raw_seeds"]
                if str(item.get("id", "")) != str(duplicate.get("id", ""))
            ]
            metadata = dict(duplicate.get("metadata", {}))
            metadata["portfolio_duplicate_of_slot"] = representative_slot
            duplicate["metadata"] = metadata
            artifacts["raw_seeds"] = upsert_record(
                artifacts["raw_seeds"], duplicate
            )
        if len(valid_by_slot) == requested:
            _checkpoint(paths, artifacts)
            return [valid_by_slot[slot] for slot in sorted(valid_by_slot)]

        current = {
            int((item.get("metadata") or {}).get("seed_slot", 0) or 0): item
            for item in _portfolio_seed_records(
                artifacts, requested=requested, selected_seed_id=""
            )
        }
        review_seeds = [
            item
            for slot, item in sorted(current.items())
            if slot not in valid_by_slot
            and int((item.get("metadata") or {}).get("seed_slot_attempt", 1) or 1)
            <= max_attempts
            and not (item.get("metadata") or {}).get("portfolio_duplicate_of_slot")
            and _branch_state(artifacts["branch_states"], item).get("status")
            not in {"raw_rejected", *_TERMINAL_BRANCH_STATUSES}
        ]
        if review_seeds:
            args._seed_review_only = True
            try:
                if int(args.parallel) > 1 and len(review_seeds) > 1:
                    merged = _run_seed_branches_parallel(
                        args=args,
                        paths=paths,
                        artifacts=artifacts,
                        seeds=review_seeds,
                        retrieval_identity=retrieval_identity,
                        retrieval_policy=retrieval_policy,
                    )
                    artifacts.clear()
                    artifacts.update(merged)
                else:
                    for seed in review_seeds:
                        _process_joint_seed_generation(
                            seed,
                            args=args,
                            paths=paths,
                            source_pack=source_pack,
                            chunks=chunks,
                            memory=memory,
                            blackboard=blackboard,
                            scout=scout,
                            explorer=explorer,
                            coverage_judge=coverage_judge,
                            challenger=challenger,
                            statement_normalizer=statement_normalizer,
                            continuation_critic=continuation_critic,
                            artifacts=artifacts,
                        )
            finally:
                args._seed_review_only = False
            continue

        missing_slots = [
            slot for slot in range(1, requested + 1) if slot not in valid_by_slot
        ]
        replacement_jobs: list[tuple[int, int]] = []
        for slot in missing_slots:
            attempts = [
                int((item.get("metadata") or {}).get("seed_slot_attempt", 1) or 1)
                for item in artifacts["raw_seeds"]
                if int((item.get("metadata") or {}).get("seed_slot", 0) or 0)
                == slot
            ]
            seed_by_id = {
                str(item.get("id", "")): item
                for item in artifacts["raw_seeds"]
                if isinstance(item, dict)
            }
            for branch_state in artifacts["branch_states"]:
                failed_seed = seed_by_id.get(
                    str(branch_state.get("raw_seed_id", ""))
                )
                failed_metadata = (
                    failed_seed.get("metadata")
                    if isinstance((failed_seed or {}).get("metadata"), dict)
                    else {}
                )
                branch_slot = int(
                    branch_state.get(
                        "seed_slot", failed_metadata.get("seed_slot", 0)
                    )
                    or 0
                )
                if branch_slot != slot:
                    continue
                regeneration_rounds = int(
                    branch_state.get("regeneration_rounds", 0) or 0
                )
                if regeneration_rounds:
                    attempts.append(regeneration_rounds + 1)
            next_attempt = max(attempts, default=0) + 1
            if next_attempt > max_attempts:
                continue
            replacement_jobs.append((slot, next_attempt))
            _log(
                args,
                "Seed Slot",
                f"slot {slot}: generating replacement attempt {next_attempt - 1}/"
                f"{int(args.max_regeneration_rounds)}",
            )

        memory_context = memory.compact(stage="raw_seed")

        def generate_replacement(
            job: tuple[int, int],
        ) -> tuple[int, int, dict[str, Any] | None, str]:
            slot, next_attempt = job
            try:
                replacement = scout.generate_replacement(
                    source_pack,
                    memory_context=memory_context,
                    dry_run=bool(args.dry_run),
                    attempt=next_attempt,
                    memory_files=_run_level_reference_files(paths, args),
                    source_pack_path=paths["source_pack"],
                    seed_slot=slot,
                    seed_slot_attempt=next_attempt,
                    seed_plan_file=paths["seed_generation_plans"],
                )
            except RetrievalPolicyError as exc:
                return slot, next_attempt, None, str(exc)
            return slot, next_attempt, replacement, ""

        generated_replacements: list[
            tuple[int, int, dict[str, Any] | None, str]
        ] = []
        workers = min(max(1, int(args.parallel)), len(replacement_jobs))
        if workers == 1:
            generated_replacements = [
                generate_replacement(job) for job in replacement_jobs
            ]
        elif replacement_jobs:
            executor = ThreadPoolExecutor(
                max_workers=workers,
                thread_name_prefix="seed-replacement",
            )
            futures = {
                executor.submit(generate_replacement, job): job
                for job in replacement_jobs
            }
            try:
                for future in as_completed(futures):
                    generated_replacements.append(future.result())
            except BaseException:
                cancel_pending_codex_calls()
                for future in futures:
                    future.cancel()
                executor.shutdown(wait=True, cancel_futures=True)
                raise
            else:
                executor.shutdown(wait=True)

        for slot, next_attempt, replacement, retrieval_error in generated_replacements:
            if replacement is None:
                slot_seeds = [
                    item
                    for item in artifacts["raw_seeds"]
                    if int((item.get("metadata") or {}).get("seed_slot", 0) or 0)
                    == slot
                ]
                if slot_seeds:
                    failure_state = _branch_state(
                        artifacts["branch_states"], slot_seeds[-1]
                    )
                else:
                    failure_state = {
                        "raw_seed_id": f"retrieval-failure::slot-{slot}",
                        "stage": "raw_seed",
                        "status": "raw_rejected",
                    }
                failure_state["seed_slot"] = slot
                failure_state["regeneration_rounds"] = max(
                    int(failure_state.get("regeneration_rounds", 0) or 0),
                    next_attempt - 1,
                )
                failure_state["last_retrieval_error"] = retrieval_error
                artifacts["branch_states"] = upsert_record(
                    artifacts["branch_states"], failure_state, key="raw_seed_id"
                )
                _checkpoint(paths, artifacts)
                _log(
                    args,
                    "Seed Slot",
                    f"slot {slot}: replacement attempt {next_attempt - 1} "
                    "exhausted its retrieval correction; continuing without "
                    "terminating the run",
                )
                continue
            if any(
                str(item.get("id", "")) == str(replacement.get("id", ""))
                for item in artifacts["raw_seeds"]
            ):
                replacement["id"] = f"{replacement.get('id', 'seed')}::slot-{slot}"
            metadata = dict(replacement.get("metadata", {}))
            metadata.pop("portfolio_duplicate_of_slot", None)
            metadata.update(
                {
                    "seed_slot": slot,
                    "seed_slot_attempt": next_attempt,
                    "generation_index": slot - 1,
                }
            )
            replacement["metadata"] = metadata
            artifacts["raw_seeds"] = upsert_record(
                artifacts["raw_seeds"], replacement
            )
            _checkpoint(paths, artifacts)
        if not generated_replacements:
            _log(
                args,
                "Seed Portfolio",
                f"continuing with {len(valid_by_slot)}/{requested} promoted seeds; "
                "abandoning exhausted slots "
                + ", ".join(str(slot) for slot in missing_slots),
            )
            _checkpoint(paths, artifacts)
            return [valid_by_slot[slot] for slot in sorted(valid_by_slot)]


def _valid_seed_by_slot(
    artifacts: dict[str, list[dict[str, Any]]], *, requested: int
) -> dict[int, dict[str, Any]]:
    out: dict[int, dict[str, Any]] = {}
    for seed in artifacts["repaired_raw_seeds"]:
        metadata = seed.get("metadata") if isinstance(seed.get("metadata"), dict) else {}
        slot = int(metadata.get("seed_slot", metadata.get("generation_index", -1) + 1) or 0)
        if not 1 <= slot <= requested:
            continue
        current = out.get(slot)
        if current is None or int(metadata.get("seed_slot_attempt", 1) or 1) >= int(
            ((current.get("metadata") or {}).get("seed_slot_attempt", 1)) or 1
        ):
            out[slot] = seed
    return out


def _duplicate_seed_slots(
    valid_by_slot: dict[int, dict[str, Any]]
) -> dict[int, int]:
    representative_by_fingerprint: dict[str, int] = {}
    duplicates: dict[int, int] = {}
    for slot in sorted(valid_by_slot):
        fingerprint = raw_seed_fingerprint(valid_by_slot[slot])
        representative = representative_by_fingerprint.get(fingerprint)
        if representative is None:
            representative_by_fingerprint[fingerprint] = slot
        else:
            duplicates[slot] = representative
    return duplicates


def _seed_needs_portfolio_generation(
    seed: dict[str, Any],
    *,
    args: argparse.Namespace,
    artifacts: dict[str, list[dict[str, Any]]],
    reprobe_seed_ids: set[str],
) -> bool:
    seed_id = str(seed.get("id", ""))
    if not seed_id:
        return False
    portfolio = next(
        (
            item
            for item in reversed(artifacts["seed_portfolios"])
            if str((item.get("raw_seed_reference") or {}).get("id", ""))
            == seed_id
        ),
        None,
    )
    if portfolio is not None and portfolio.get("status") in {"covered", "exhausted"}:
        return False
    if portfolio is not None and portfolio.get("status") in {
        "cap_reached",
        "budget_exhausted",
        "seed_quota_exhausted",
    } and not _portfolio_budget_now_permits_work(
        portfolio,
        args=args,
        artifacts=artifacts,
    ):
        return False
    state = _branch_state(artifacts["branch_states"], seed)
    if state.get("status") in _TERMINAL_BRANCH_STATUSES:
        return False
    if seed_id in reprobe_seed_ids:
        return True
    return True


def _resume_reprobe_token(task: dict[str, Any]) -> str:
    candidate_ref = task.get("candidate_reference")
    candidate_ref = candidate_ref if isinstance(candidate_ref, dict) else {}
    revision = str(
        candidate_ref.get("revision_hash", "")
        or candidate_ref.get("candidate_revision_hash", "")
    )
    if not revision:
        payload = copy.deepcopy(task)
        payload.pop("semi_open_revision_hash", None)
        metadata = payload.get("metadata")
        if isinstance(metadata, dict):
            metadata.pop("last_resume_reprobe_token", None)
            metadata.pop("resume_reprobe_terminal_reason", None)
        revision = canonical_hash(payload)
    return canonical_hash(
        {
            "seed_id": str((task.get("raw_seed_reference") or {}).get("id", "")),
            "task_id": str(task.get("id", "")),
            "input_revision": revision,
        }
    )


def _mark_resume_reprobes_consumed(
    artifacts: dict[str, list[dict[str, Any]]], *, seed_ids: set[str]
) -> None:
    for task in list(artifacts.get("semi_open_problem_tasks", [])):
        if (
            not isinstance(task, dict)
            or task.get("schema_version") != DIRECT_SOP_SCHEMA_VERSION
            or task.get("status") != "candidate"
            or str((task.get("raw_seed_reference") or {}).get("id", ""))
            not in seed_ids
        ):
            continue
        updated = copy.deepcopy(task)
        metadata = updated.setdefault("metadata", {})
        metadata["last_resume_reprobe_token"] = _resume_reprobe_token(task)
        metadata["resume_reprobe_terminal_reason"] = (
            "bounded resume reprobe produced no accepted replacement"
        )
        updated = refresh_direct_sop_hash(updated)
        artifacts["semi_open_problem_tasks"] = upsert_record(
            artifacts["semi_open_problem_tasks"], updated
        )


def _portfolio_budget_now_permits_work(
    portfolio: dict[str, Any],
    *,
    args: argparse.Namespace,
    artifacts: dict[str, list[dict[str, Any]]],
) -> bool:
    status = str(portfolio.get("status", ""))
    if status not in {"cap_reached", "budget_exhausted"}:
        return False
    seed_id = str((portfolio.get("raw_seed_reference") or {}).get("id", ""))
    if any(
        candidate.get("status") == "active"
        and str((candidate.get("raw_seed_reference") or {}).get("id", ""))
        == seed_id
        and isinstance(
            (candidate.get("metadata") or {}).get("pending_final_repair"),
            dict,
        )
        for candidate in artifacts.get("research_candidates", [])
        if isinstance(candidate, dict)
    ):
        return True
    accepted_for_seed = sum(
        1
        for task in artifacts.get("semi_open_problem_tasks", [])
        if task.get("status") == "accepted"
        and str((task.get("raw_seed_reference") or {}).get("id", "")) == seed_id
    )
    accepted_total = sum(
        1
        for task in artifacts.get("semi_open_problem_tasks", [])
        if task.get("status") == "accepted"
    )
    if status == "budget_exhausted":
        return int(portfolio.get("frontier_attempts", 0) or 0) < int(
            args.max_frontier_attempts_per_seed
        )
    return (
        accepted_for_seed < int(args.max_output_tasks_per_seed)
        and accepted_total < int(args.max_sops_total)
    )


def _reopen_final_repair_candidates(
    *,
    args: argparse.Namespace,
    artifacts: dict[str, list[dict[str, Any]]],
) -> bool:
    """Resume candidates rejected only because an older final-repair cap was zero."""
    if not args.resume or int(args.max_final_repairs) <= 0:
        return False
    states_by_seed = {
        str((item.get("raw_seed_reference") or {}).get("id", "")): item
        for item in artifacts.get("joint_search_states", [])
        if isinstance(item, dict)
    }
    portfolios_by_seed = {
        str((item.get("raw_seed_reference") or {}).get("id", "")): item
        for item in artifacts.get("seed_portfolios", [])
        if isinstance(item, dict)
    }
    reopened = False
    for candidate in list(artifacts.get("research_candidates", [])):
        if not isinstance(candidate, dict) or candidate.get("status") != "rejected":
            continue
        control = candidate.get("search_control")
        control = control if isinstance(control, dict) else {}
        final_repairs = int(control.get("final_repairs", 0) or 0)
        if final_repairs >= int(args.max_final_repairs):
            continue
        candidate_id = str(candidate.get("id", ""))
        revision = int(candidate.get("revision", 0) or 0)
        revision_hash = str(candidate.get("candidate_revision_hash", ""))
        challenge = next(
            (
                item
                for item in reversed(artifacts.get("candidate_challenges", []))
                if isinstance(item, dict)
                and item.get("decision") in {"repair", "split"}
                and str((item.get("candidate_reference") or {}).get("id", ""))
                == candidate_id
                and int(
                    (item.get("candidate_reference") or {}).get("revision", 0)
                    or 0
                )
                == revision
                and str(
                    (item.get("candidate_reference") or {}).get("revision_hash", "")
                )
                == revision_hash
            ),
            None,
        )
        if challenge is None:
            continue
        metadata = dict(candidate.get("metadata", {}))
        terminal_reason = str(metadata.get("terminal_reason", ""))
        strongest_objection = str(challenge.get("strongest_objection", ""))
        if not terminal_reason or terminal_reason != strongest_objection:
            continue
        expected_action = (
            "split" if challenge.get("decision") == "split" else "revise_frontier"
        )
        metadata.pop("terminal_reason", None)
        metadata["pending_final_repair"] = {
            "challenge_id": str(challenge.get("id", "")),
            "requested_action": expected_action,
        }
        metadata["required_frontier_revision"] = {
            "expected_action": expected_action,
            "decision_hash": canonical_hash(challenge),
        }
        candidate["metadata"] = metadata
        mechanism_state = _candidate_mechanism_state(candidate)
        updated = transition_research_candidate(
            candidate,
            mechanism_ids=[
                str(item) for item in mechanism_state.get("mechanism_ids", [])
            ],
            accepted_mechanism_ids=[
                str(item) for item in mechanism_state.get("accepted_mechanism_ids", [])
            ],
            rejected_mechanism_ids=[
                str(item) for item in mechanism_state.get("rejected_mechanism_ids", [])
            ],
            pending_mechanism_id="",
            action="awaiting_explorer",
            action_reason=(
                "A larger resume budget reactivated a Final Challenger repair."
            ),
            increment_stability=False,
            final_repairs=final_repairs + 1,
        )
        updated["status"] = "active"
        artifacts["research_candidates"] = upsert_record(
            artifacts["research_candidates"], updated
        )
        seed_id = str((updated.get("raw_seed_reference") or {}).get("id", ""))
        state = states_by_seed.get(seed_id)
        if state is not None:
            state["active_candidate_ids"] = list(
                dict.fromkeys([*state.get("active_candidate_ids", []), candidate_id])
            )
            state["rejected_candidate_ids"] = [
                item
                for item in state.get("rejected_candidate_ids", [])
                if str(item) != candidate_id
            ]
            state["status"] = "active"
            state["last_transition"] = (
                "final_repair_budget_increase_reactivated_candidate"
            )
            state["revision"] = int(state.get("revision", 0) or 0) + 1
        portfolio = portfolios_by_seed.get(seed_id)
        if portfolio is not None:
            portfolio["status"] = "active"
            portfolio["stop_reason"] = (
                "A larger final-repair budget reactivated a candidate."
            )
            portfolio["stop_budget"] = {}
            portfolio["revision"] = int(portfolio.get("revision", 0) or 0) + 1
        reopened = True
    if reopened:
        _synchronize_runtime_state(artifacts)
    return reopened


def _reopen_budget_limited_portfolios(
    *,
    args: argparse.Namespace,
    artifacts: dict[str, list[dict[str, Any]]],
) -> None:
    reopened_seed_ids: set[str] = set()
    for portfolio in artifacts.get("seed_portfolios", []):
        if not _portfolio_budget_now_permits_work(
            portfolio,
            args=args,
            artifacts=artifacts,
        ):
            continue
        portfolio["status"] = "active"
        portfolio["stop_reason"] = "A larger current budget reactivated this seed."
        portfolio["revision"] = int(portfolio.get("revision", 0) or 0) + 1
        portfolio["state_hash"] = canonical_runtime_hash(
            {key: item for key, item in portfolio.items() if key != "state_hash"}
        )
        reopened_seed_ids.add(
            str((portfolio.get("raw_seed_reference") or {}).get("id", ""))
        )
    if not reopened_seed_ids:
        return
    for state in artifacts.get("joint_search_states", []):
        seed_id = str((state.get("raw_seed_reference") or {}).get("id", ""))
        if seed_id in reopened_seed_ids and state.get("status") in {
            "cap_reached",
            "budget_exhausted",
            "complete",
        }:
            state["status"] = "generation_complete"
            state["last_transition"] = "budget_increase_reactivated_seed"
            state["revision"] = int(state.get("revision", 0) or 0) + 1
    _synchronize_runtime_state(artifacts)


def _process_joint_seed_generation(
    original_seed: dict[str, Any],
    *,
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    source_pack: dict[str, Any],
    chunks: list[dict[str, Any]],
    memory: RunMemory,
    blackboard: BranchBlackboard,
    scout: RawSeedScout,
    explorer: MechanismFrontierExplorer,
    coverage_judge: JointMechanismCoverageJudge,
    challenger: FinalChallenger,
    statement_normalizer: ProblemStatementNormalizer,
    continuation_critic: SeedContinuationCritic,
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, Any] | None:
    seed_id = str(original_seed.get("id", ""))
    seed = _latest_seed(artifacts["raw_seeds"], seed_id)
    if not seed:
        return None
    branch_id = branch_id_for_seed(seed)
    state = _branch_state(artifacts["branch_states"], seed)
    reviewed = _review_joint_raw_seed(
        seed,
        state=state,
        branch_id=branch_id,
        args=args,
        paths=paths,
        source_pack=source_pack,
        chunks=chunks,
        memory=memory,
        blackboard=blackboard,
        scout=scout,
        artifacts=artifacts,
    )
    if reviewed is None:
        return None
    seed, state, branch_id = reviewed
    if bool(getattr(args, "_seed_review_only", False)):
        state["status"] = "active"
        state["stage"] = "target_anchor"
        state["last_decision"] = {"decision": "seed_ready"}
        artifacts["branch_states"] = upsert_record(
            artifacts["branch_states"], state, key="raw_seed_id"
        )
        _checkpoint(paths, artifacts)
        return {"status": "seed_ready", "emitted_task_count": 0}
    anchor = _ensure_joint_anchor(
        seed,
        source_pack=source_pack,
        paths=paths,
        artifacts=artifacts,
    )
    state["stage"] = "joint_frontier_mechanism"
    state["status"] = "active"
    artifacts["branch_states"] = upsert_record(
        artifacts["branch_states"], state, key="raw_seed_id"
    )
    _checkpoint(paths, artifacts)
    outcome = _schedule_joint_seed(
        seed,
        anchor=anchor,
        args=args,
        paths=paths,
        memory=memory,
        blackboard=blackboard,
        branch_id=branch_id,
        explorer=explorer,
        coverage_judge=coverage_judge,
        challenger=challenger,
        statement_normalizer=statement_normalizer,
        continuation_critic=continuation_critic,
        artifacts=artifacts,
    )
    outcome_status = str(outcome.get("status", "generation_complete"))
    terminal = outcome_status in {
        "exhausted",
        "cap_reached",
        "budget_exhausted",
        "seed_quota_exhausted",
        "rejected",
    }
    state["status"] = "complete" if terminal else "active"
    state["stage"] = "complete" if terminal else "joint_frontier_mechanism"
    state["last_decision"] = {
        "decision": outcome_status,
        "emitted_task_count": int(outcome.get("emitted_task_count", 0)),
    }
    artifacts["branch_states"] = upsert_record(
        artifacts["branch_states"], state, key="raw_seed_id"
    )
    _record_event(
        blackboard,
        branch_id,
        stage="joint_frontier_mechanism",
        actor="Joint Research Runner",
        event_type="branch_outcome",
        record=seed,
        summary=outcome_status,
        payload=outcome,
    )
    _checkpoint(paths, artifacts)
    if args.request_delay and not args.dry_run:
        time.sleep(float(args.request_delay))
    return outcome


def _apply_global_portfolio_dedup(
    new_task_ids: list[str],
    *,
    wave: int,
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    source_pack: dict[str, Any],
    deduplicator: PortfolioSemanticDeduplicator,
    artifacts: dict[str, list[dict[str, Any]]],
) -> None:
    if not new_task_ids:
        return
    normalized_task_ids = list(dict.fromkeys(str(item) for item in new_task_ids if str(item)))
    attempt_token = canonical_runtime_hash(
        {
            "wave": int(wave),
            "new_task_ids": normalized_task_ids,
            "task_hashes": [
                canonical_runtime_hash(item)
                for item in artifacts["semi_open_problem_tasks"]
                if str(item.get("id", "")) in set(normalized_task_ids)
            ],
        }
    )
    attempt_file = _joint_attempt_file(
        paths,
        "portfolio-dedup",
        "global-portfolio",
        attempt_token,
    )
    write_json_file(
        attempt_file.parent / "ready.json",
        {
            "schema_version": "joint_agent_attempt/v1",
            "kind": "portfolio-dedup",
            "wave": int(wave),
            "new_task_ids": normalized_task_ids,
        },
    )
    decision = _run_local_contract_validated_call(
        attempt_file=attempt_file,
        stage="portfolio_semantic_dedup",
        record_id=f"wave-{int(wave)}",
        scope="candidate_batch",
        invoke=lambda response_file, contract_retry: deduplicator.deduplicate(
            artifacts["semi_open_problem_tasks"],
            new_task_ids=normalized_task_ids,
            wave=wave,
            artifact_files=_agent_files(paths),
            dry_run=bool(args.dry_run),
            source_pack_file=paths["source_pack"],
            response_file=response_file,
            contract_retry=contract_retry,
        ),
        validate=lambda value: (
            _portfolio_dedup_decision_errors(
                value,
                wave=wave,
                new_task_ids=normalized_task_ids,
                tasks=artifacts["semi_open_problem_tasks"],
            )
            if isinstance(value, dict)
            else ["portfolio dedup response must be an object"]
        ),
        locked_fields={
            "wave": int(wave),
            "new_task_ids": normalized_task_ids,
        },
        **_joint_attempt_context(
            args=args,
            paths=paths,
            role_key="portfolio_semantic_dedup",
            semantic_inputs={
                "wave": int(wave),
                "new_task_ids": normalized_task_ids,
                "tasks": artifacts["semi_open_problem_tasks"],
                "source_pack": source_pack,
            },
        ),
    )
    failure = decision.get("_agent_contract_failure")
    if isinstance(failure, dict):
        failed_ids = set(normalized_task_ids)
        for task in artifacts["semi_open_problem_tasks"]:
            if str(task.get("id", "")) not in failed_ids:
                continue
            task["status"] = "invalidated"
            if task.get("schema_version") == DIRECT_SOP_SCHEMA_VERSION:
                refreshed = refresh_direct_sop_hash(task)
                task.clear()
                task.update(refreshed)
            candidate_id = str((_joint_candidate_reference(task) or {}).get("id", ""))
            candidate = next(
                (
                    item
                    for item in artifacts["research_candidates"]
                    if str(item.get("id", "")) == candidate_id
                ),
                None,
            )
            if candidate is not None:
                _set_candidate_terminal(
                    candidate,
                    status="invalidated",
                    reason=(
                        "Portfolio dedup output contract failed after bounded repair: "
                        + "; ".join(failure.get("validation_errors", []))
                    ),
                    artifacts=artifacts,
                )
        _checkpoint(paths, artifacts)
        return
    artifacts["portfolio_dedup_decisions"] = upsert_record(
        artifacts["portfolio_dedup_decisions"], decision
    )
    reviewed_seed_ids = {
        str((item.get("raw_seed_reference") or {}).get("id", ""))
        for item in artifacts["semi_open_problem_tasks"]
        if str(item.get("id", "")) in set(normalized_task_ids)
    }
    for state in artifacts["joint_search_states"]:
        if str((state.get("raw_seed_reference") or {}).get("id", "")) in (
            reviewed_seed_ids
        ):
            state["last_dedup_decision_id"] = str(decision.get("id", ""))
            state["revision"] = int(state.get("revision", 0) or 0) + 1
    for cluster in decision.get("duplicate_clusters", []):
        if not isinstance(cluster, dict):
            continue
        representative_id = str(cluster.get("representative_id", ""))
        for duplicate_id in cluster.get("duplicate_ids", []):
            _invalidate_duplicate_sop(
                str(duplicate_id),
                representative_id=representative_id,
                decision_id=str(decision.get("id", "")),
                artifacts=artifacts,
            )


def _portfolio_dedup_decision_errors(
    decision: dict[str, Any],
    *,
    wave: int,
    new_task_ids: list[str],
    tasks: list[dict[str, Any]],
) -> list[str]:
    return portfolio_dedup_decision_errors(
        decision,
        wave=wave,
        new_task_ids=new_task_ids,
        tasks=tasks,
    )


def _seed_continuation_decision_errors(
    decision: dict[str, Any],
    *,
    seed: dict[str, Any],
    portfolio: dict[str, Any],
    candidate: dict[str, Any],
) -> list[str]:
    errors: list[str] = []
    if decision.get("schema_version") != SEED_CONTINUATION_SCHEMA_VERSION:
        errors.append("wrong schema_version")
    if str(decision.get("raw_seed_id", "")) != str(seed.get("id", "")):
        errors.append("raw seed reference is stale")
    if str(decision.get("portfolio_state_hash", "")) != str(
        portfolio.get("state_hash", "")
    ):
        errors.append("portfolio reference is stale")
    if str(decision.get("candidate_id", "")) != str(candidate.get("id", "")):
        errors.append("candidate reference is stale")
    if str(decision.get("candidate_revision_hash", "")) != str(
        candidate.get("candidate_revision_hash", "")
    ):
        errors.append("candidate revision reference is stale")
    if decision.get("decision") not in {"exhausted", "continue"}:
        errors.append("decision must be exhausted or continue")
    if decision.get("decision") == "continue" and not str(
        decision.get("residual_direction", "")
    ).strip():
        errors.append("continue requires a residual direction")
    if decision.get("decision") == "exhausted" and str(
        decision.get("residual_direction", "")
    ).strip():
        errors.append("exhausted must not retain a residual direction")
    if not str(decision.get("strongest_objection", "")).strip():
        errors.append("strongest_objection is required")
    reviewed_sops = decision.get("reviewed_sop_ids")
    expected_sops = [str(item) for item in portfolio.get("accepted_sop_ids", [])]
    if (
        not isinstance(reviewed_sops, list)
        or len(reviewed_sops) != len(set(str(item) for item in reviewed_sops))
        or set(str(item) for item in reviewed_sops) != set(expected_sops)
    ):
        errors.append("reviewed SOP IDs must exactly cover the current portfolio")
    reviewed_cores = decision.get("reviewed_mechanism_core_ids")
    expected_cores = [str(item) for item in portfolio.get("mechanism_core_ids", [])]
    if (
        not isinstance(reviewed_cores, list)
        or len(reviewed_cores) != len(set(str(item) for item in reviewed_cores))
        or set(str(item) for item in reviewed_cores) != set(expected_cores)
    ):
        errors.append(
            "reviewed mechanism core IDs must exactly cover the current portfolio"
        )
    payload = dict(decision)
    stored_hash = str(payload.pop("decision_hash", ""))
    if not stored_hash or stored_hash != canonical_hash(payload):
        errors.append("decision_hash is stale")
    return list(dict.fromkeys(errors))


def _invalidate_duplicate_sop(
    task_id: str,
    *,
    representative_id: str,
    decision_id: str,
    artifacts: dict[str, list[dict[str, Any]]],
) -> None:
    task = next(
        (
            item
            for item in artifacts["semi_open_problem_tasks"]
            if str(item.get("id", "")) == task_id
        ),
        None,
    )
    if task is None or task.get("status") != "accepted":
        return
    task["status"] = "invalidated"
    metadata = dict(task.get("metadata", {}))
    metadata["global_duplicate"] = {
        "representative_id": representative_id,
        "decision_id": decision_id,
    }
    task["metadata"] = metadata
    candidate_ref = _joint_candidate_reference(task)
    candidate_id = str(candidate_ref.get("id", ""))
    candidate_revision_hash = str(candidate_ref.get("revision_hash", ""))
    owner_seed_id = str((task.get("raw_seed_reference") or {}).get("id", ""))
    candidate = next(
        (
            item
            for item in artifacts["research_candidates"]
            if str(item.get("id", "")) == candidate_id
        ),
        None,
    )
    if candidate is not None:
        candidate["status"] = "rejected"
        candidate.setdefault("metadata", {})["global_duplicate_of"] = representative_id
    removed_bundle_ids: set[str] = set()
    removed_mechanism_ids: set[str] = set()
    for artifact_key in (
        "target_capability_contracts",
        "frontier_items",
        "mechanisms",
        "mechanism_bundles",
        "semi_open_problem_tasks",
    ):
        retained: list[dict[str, Any]] = []
        for record in artifacts.get(artifact_key, []):
            reference = _joint_candidate_reference(record)
            if str(reference.get("id", "")) != candidate_id or str(
                reference.get("revision_hash", "")
            ) != candidate_revision_hash:
                retained.append(record)
                continue
            if artifact_key == "mechanism_bundles":
                removed_bundle_ids.add(str(record.get("id", "")))
            elif artifact_key == "mechanisms":
                removed_mechanism_ids.add(str(record.get("id", "")))
        artifacts[artifact_key] = retained
    artifacts["mechanism_support_requests"] = [
        request
        for request in artifacts.get("mechanism_support_requests", [])
        if not any(
            str(request.get("id", "")).startswith(f"{bundle_id}::")
            for bundle_id in removed_bundle_ids
        )
    ]
    artifacts["mechanism_relations"] = [
        relation
        for relation in artifacts.get("mechanism_relations", [])
        if str(relation.get("source_mechanism_id", "")) not in removed_mechanism_ids
        and str(relation.get("target_mechanism_id", "")) not in removed_mechanism_ids
    ]
    for state in artifacts["joint_search_states"]:
        state_seed_id = str((state.get("raw_seed_reference") or {}).get("id", ""))
        state["emitted_task_ids"] = [
            item for item in state.get("emitted_task_ids", []) if str(item) != task_id
        ]
        if state_seed_id == owner_seed_id and candidate_id:
            state["accepted_candidate_ids"] = [
                item
                for item in state.get("accepted_candidate_ids", [])
                if str(item) != candidate_id
            ]
            state["rejected_candidate_ids"] = list(
                dict.fromkeys(
                    [*state.get("rejected_candidate_ids", []), candidate_id]
                )
            )
            state["last_dedup_decision_id"] = decision_id
            if state.get("status") == "cap_reached":
                state["status"] = "generation_complete"
            state["revision"] = int(state.get("revision", 0) or 0) + 1
    for portfolio in artifacts["seed_portfolios"]:
        portfolio_seed_id = str(
            (portfolio.get("raw_seed_reference") or {}).get("id", "")
        )
        portfolio["accepted_sop_ids"] = [
            item for item in portfolio.get("accepted_sop_ids", []) if str(item) != task_id
        ]
        if (
            portfolio_seed_id == owner_seed_id
            and portfolio.get("status") == "cap_reached"
            and portfolio.get("stop_reason") == "per-seed SOP cap reached"
        ):
            portfolio["status"] = "active"
            portfolio["stop_reason"] = (
                "A globally duplicate SOP was invalidated; generate a distinct replacement."
            )
            portfolio["revision"] = int(portfolio.get("revision", 0) or 0) + 1
    artifacts["mechanism_catalog"] = refresh_mechanism_catalog(artifacts)
    _synchronize_runtime_state(artifacts)


def _enforce_global_sop_cap(
    *,
    args: argparse.Namespace,
    artifacts: dict[str, list[dict[str, Any]]],
) -> None:
    accepted = sorted(
        [
            item
            for item in artifacts["semi_open_problem_tasks"]
            if item.get("status") == "accepted"
        ],
        key=lambda item: str(item.get("id", "")),
    )
    for task in accepted[int(args.max_sops_total) :]:
        _invalidate_duplicate_sop(
            str(task.get("id", "")),
            representative_id="global-sop-cap",
            decision_id="global-sop-cap",
            artifacts=artifacts,
        )
    if len(accepted) >= int(args.max_sops_total):
        _mark_global_sop_cap(
            artifacts,
            reason="global SOP cap reached",
            limit=int(args.max_sops_total),
            observed=len(accepted),
        )


def _mark_global_sop_cap(
    artifacts: dict[str, list[dict[str, Any]]],
    *,
    reason: str,
    limit: int,
    observed: int,
) -> None:
    for portfolio in artifacts["seed_portfolios"]:
        if portfolio.get("status") == "active":
            portfolio["status"] = "cap_reached"
            portfolio["stop_reason"] = reason
            portfolio["stop_budget"] = {
                "kind": "global_sop",
                "limit": max(0, int(limit)),
                "observed": max(0, int(observed)),
            }
            portfolio["state_hash"] = canonical_runtime_hash(
                {
                    key: item
                    for key, item in portfolio.items()
                    if key != "state_hash"
                }
            )
    for state in artifacts["joint_search_states"]:
        if state.get("status") in {"active", "generation_complete"}:
            state["status"] = "cap_reached"
            state["revision"] = int(state.get("revision", 0) or 0) + 1
    _synchronize_runtime_state(artifacts)


def _refresh_all_seed_portfolios(
    artifacts: dict[str, list[dict[str, Any]]]
) -> None:
    anchors_by_seed = {
        str((item.get("raw_seed_reference") or {}).get("id", "")): item
        for item in artifacts["target_anchors"]
    }
    for seed in artifacts["repaired_raw_seeds"]:
        anchor = anchors_by_seed.get(str(seed.get("id", "")))
        if anchor is not None:
            _ensure_seed_portfolio(seed, anchor=anchor, artifacts=artifacts)
    _synchronize_runtime_state(artifacts)


def _synchronize_runtime_state(
    artifacts: dict[str, list[dict[str, Any]]],
) -> None:
    _refresh_sop_capabilities(artifacts)
    accepted_sops_by_seed: dict[str, list[str]] = {}
    for task in artifacts.get("semi_open_problem_tasks", []):
        if not isinstance(task, dict) or task.get("status") != "accepted":
            continue
        seed_id = str((task.get("raw_seed_reference") or {}).get("id", ""))
        accepted_sops_by_seed.setdefault(seed_id, []).append(str(task.get("id", "")))
    reusable_core_ids = [
        str(item.get("id", ""))
        for item in artifacts.get("mechanism_catalog", [])
        if isinstance(item, dict)
        and item.get("status") not in {"challenged", "quarantined"}
    ]
    current_catalog_hash = catalog_snapshot_hash(
        artifacts.get("mechanism_catalog", [])
    )
    anchors_by_seed = {
        str((item.get("raw_seed_reference") or {}).get("id", "")): item
        for item in artifacts.get("target_anchors", [])
        if isinstance(item, dict)
    }
    attempted_by_seed: dict[str, list[str]] = {}
    for candidate in artifacts.get("research_candidates", []):
        if not isinstance(candidate, dict) or not isinstance(
            candidate.get("frontier"), dict
        ):
            continue
        seed_id = str((candidate.get("raw_seed_reference") or {}).get("id", ""))
        anchor = anchors_by_seed.get(seed_id)
        if anchor is not None:
            attempted_by_seed.setdefault(seed_id, []).append(
                candidate_problem_fingerprint(candidate, anchor=anchor)
            )
    portfolios_by_seed = {
        str((item.get("raw_seed_reference") or {}).get("id", "")): item
        for item in artifacts.get("seed_portfolios", [])
        if isinstance(item, dict)
    }
    for seed_id, portfolio in portfolios_by_seed.items():
        synchronized = {
            "accepted_sop_ids": accepted_sops_by_seed.get(seed_id, []),
            "attempted_problem_fingerprints": list(
                dict.fromkeys(
                    [
                        *portfolio.get("attempted_problem_fingerprints", []),
                        *attempted_by_seed.get(seed_id, []),
                    ]
                )
            ),
            "mechanism_core_ids": reusable_core_ids,
            "catalog_snapshot_hash": current_catalog_hash,
        }
        if any(portfolio.get(key) != value for key, value in synchronized.items()):
            portfolio.update(synchronized)
            portfolio["revision"] = int(portfolio.get("revision", 0) or 0) + 1
        portfolio["state_hash"] = canonical_runtime_hash(
            {key: item for key, item in portfolio.items() if key != "state_hash"}
        )
    for state in artifacts.get("joint_search_states", []):
        if not isinstance(state, dict):
            continue
        seed_id = str((state.get("raw_seed_reference") or {}).get("id", ""))
        portfolio = portfolios_by_seed.get(seed_id)
        if portfolio is not None:
            link_values = {
                "generation": int(portfolio.get("generation", 0) or 0),
                "frontier_attempts": int(
                    portfolio.get("frontier_attempts", 0) or 0
                ),
                "portfolio_state_hash": str(portfolio.get("state_hash", "")),
            }
            changed = any(state.get(key) != value for key, value in link_values.items())
            if changed:
                state.update(link_values)
                state["revision"] = int(state.get("revision", 0) or 0) + 1
        state["state_hash"] = canonical_runtime_hash(
            {key: item for key, item in state.items() if key != "state_hash"}
        )


def _resolve_portfolio_args(args: argparse.Namespace) -> None:
    if getattr(args, "num_seeds", None) is None:
        args.num_seeds = max(1, int(getattr(args, "parallel", 1) or 1))
    if int(getattr(args, "max_sops_total", 0) or 0) == 0:
        args.max_sops_total = 3 * max(1, int(args.num_seeds))
    if int(getattr(args, "max_frontier_attempts_per_seed", 0) or 0) == 0:
        args.max_frontier_attempts_per_seed = 3 * max(
            1, int(args.max_output_tasks_per_seed)
        )


def _resolve_pipeline_policy_args(args: argparse.Namespace) -> None:
    """Bind lifecycle defaults to the immutable run-manifest policy."""
    manifest_path = pathlib.Path(args.output_dir) / "work" / "run_manifest.json"
    schema_version = JOINT_PIPELINE_SCHEMA_VERSION
    if args.resume:
        if not manifest_path.is_file():
            checkpoint_current = manifest_path.parent / "checkpoints" / "CURRENT"
            if checkpoint_current.exists():
                raise ValueError("checkpointed resume requires work/run_manifest.json")
        else:
            manifest = read_json_file(manifest_path)
            if not isinstance(manifest, dict):
                raise ValueError("resume run manifest must be a JSON object")
            schema_version = str(manifest.get("schema_version", ""))
            if schema_version not in SUPPORTED_JOINT_PIPELINE_SCHEMA_VERSIONS:
                raise ValueError(
                    f"unsupported joint pipeline policy {schema_version!r}; "
                    "only v7 and v8 runs can be resumed"
                )
    args._pipeline_schema_version = schema_version
def _uses_partial_support_policy(args: argparse.Namespace) -> bool:
    return (
        str(getattr(args, "_pipeline_schema_version", JOINT_PIPELINE_SCHEMA_VERSION))
        == JOINT_PIPELINE_SCHEMA_VERSION
    )


def _validate_joint_args(args: argparse.Namespace) -> None:
    if args.resume and str(getattr(args, "raw_seed_input", "")).strip():
        raise ValueError("--raw-seed-input cannot be combined with --resume")
    positive = (
        "initial_candidates",
        "max_search_rounds",
        "max_coverage_reviews",
        "max_active_candidates",
        "stable_rounds",
        "parallel",
        "max_mechanisms_per_candidate",
    )
    for field in positive:
        if int(getattr(args, field, 0) or 0) < 1:
            raise ValueError(f"--{field.replace('_', '-')} must be at least 1")
    for field in (
        "max_splits_per_candidate",
        "max_final_repairs",
        "max_output_tasks_per_seed",
        "max_mechanism_repairs",
        "max_sops_total",
        "max_frontier_attempts_per_seed",
    ):
        if int(getattr(args, field, 0) or 0) < 0:
            raise ValueError(f"--{field.replace('_', '-')} must be nonnegative")
    if int(args.initial_candidates) > int(args.max_active_candidates):
        raise ValueError("--initial-candidates cannot exceed --max-active-candidates")
    if int(args.initial_candidates) != 1:
        raise ValueError("joint SOP search requires exactly one root candidate")
    if _uses_partial_support_policy(args):
        if int(args.max_active_candidates) > 2:
            raise ValueError("v7 allows at most two active candidates")
        if int(args.max_splits_per_candidate) > 1:
            raise ValueError("v7 allows at most one split per lineage")
        if (
            int(args.blind_probes) != 1
            or int(args.refute_probes) != 1
            or int(getattr(args, "assisted_probes", 0) or 0) != 0
        ):
            raise ValueError(
                "v7 requires exactly one blind probe, one refute probe, and no assisted probe"
            )


def _review_joint_raw_seed(
    seed: dict[str, Any],
    *,
    state: dict[str, Any],
    branch_id: str,
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    source_pack: dict[str, Any],
    chunks: list[dict[str, Any]],
    memory: RunMemory,
    blackboard: BranchBlackboard,
    scout: RawSeedScout,
    artifacts: dict[str, list[dict[str, Any]]],
) -> tuple[dict[str, Any], dict[str, Any], str] | None:
    """Return one reviewed seed, regenerating a rejected seed within budget."""
    regeneration_rounds = int(state.get("regeneration_rounds", 0) or 0)
    while True:
        promoted_hash = str(state.get("promoted_raw_seed_hash", ""))
        already_promoted = promoted_hash == canonical_hash(seed) and any(
            str(item.get("id", "")) == str(seed.get("id", ""))
            for item in artifacts["repaired_raw_seeds"]
        )
        if already_promoted:
            return seed, state, branch_id
        result = _review_raw_seed(
            seed,
            args=args,
            paths=paths,
            source_pack=source_pack,
            chunks=chunks,
            memory=memory,
            scout=scout,
            artifacts=artifacts,
            branch_id=branch_id,
            blackboard=blackboard,
        )
        if result["status"] == "promote":
            seed = result["record"]
            state["promoted_raw_seed_hash"] = canonical_hash(seed)
            state["status"] = "active"
            state["stage"] = "target_anchor"
            state["last_decision"] = result.get("decision", {})
            artifacts["raw_seeds"] = upsert_record(artifacts["raw_seeds"], seed)
            artifacts["repaired_raw_seeds"] = upsert_record(
                artifacts["repaired_raw_seeds"], seed
            )
            artifacts["branch_states"] = upsert_record(
                artifacts["branch_states"], state, key="raw_seed_id"
            )
            _checkpoint(paths, artifacts)
            return seed, state, branch_id
        state["status"] = "raw_rejected"
        state["stage"] = "raw_seed"
        state["last_decision"] = result.get("decision", {})
        artifacts["branch_states"] = upsert_record(
            artifacts["branch_states"], state, key="raw_seed_id"
        )
        _checkpoint(paths, artifacts)
        max_regeneration_rounds = max(0, int(args.max_regeneration_rounds))
        if (
            result["status"] != "reject_to_memory"
            or regeneration_rounds >= max_regeneration_rounds
        ):
            return None
        seed_metadata = (
            seed.get("metadata") if isinstance(seed.get("metadata"), dict) else {}
        )
        seed_slot = int(
            seed_metadata.get(
                "seed_slot", seed_metadata.get("generation_index", 0) + 1
            )
            or 1
        )
        replacement_generated = False
        while regeneration_rounds < max_regeneration_rounds:
            regeneration_rounds += 1
            _log(
                args,
                "Seed Slot",
                f"slot {seed_slot}: rejected; generating replacement "
                f"{regeneration_rounds}/{max_regeneration_rounds}",
            )
            try:
                seed = scout.generate_replacement(
                    source_pack,
                    memory_context=memory.compact(stage="raw_seed"),
                    dry_run=bool(args.dry_run),
                    attempt=regeneration_rounds,
                    memory_files=_run_level_reference_files(paths, args),
                    source_pack_path=paths["source_pack"],
                    seed_slot=seed_slot,
                    seed_slot_attempt=regeneration_rounds + 1,
                    seed_plan_file=paths["seed_generation_plans"],
                )
            except RetrievalPolicyError as exc:
                state["regeneration_rounds"] = regeneration_rounds
                state["status"] = "raw_rejected"
                state["stage"] = "raw_seed"
                state["last_retrieval_error"] = str(exc)
                artifacts["branch_states"] = upsert_record(
                    artifacts["branch_states"], state, key="raw_seed_id"
                )
                _checkpoint(paths, artifacts)
                _log(
                    args,
                    "Seed Slot",
                    f"slot {seed_slot}: replacement {regeneration_rounds} "
                    "exhausted its retrieval correction; continuing within "
                    "the replacement budget",
                )
                continue
            replacement_generated = True
            break
        if not replacement_generated:
            return None
        branch_id = branch_id_for_seed(seed)
        state = _branch_state(artifacts["branch_states"], seed)
        state["regeneration_rounds"] = regeneration_rounds
        state.pop("last_retrieval_error", None)
        artifacts["raw_seeds"] = upsert_record(artifacts["raw_seeds"], seed)
        artifacts["branch_states"] = upsert_record(
            artifacts["branch_states"], state, key="raw_seed_id"
        )
        _checkpoint(paths, artifacts)


def _ensure_joint_anchor(
    seed: dict[str, Any],
    *,
    source_pack: dict[str, Any],
    paths: dict[str, pathlib.Path],
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    seed_id = str(seed.get("id", ""))
    source_pack_hash = canonical_hash(source_pack)
    existing = next(
        (
            item
            for item in artifacts["target_anchors"]
            if str((item.get("raw_seed_reference") or {}).get("id", ""))
            == seed_id
        ),
        None,
    )
    if existing is not None:
        errors = target_anchor_errors(
            existing,
            seed=seed,
            source_pack_hash=source_pack_hash,
        )
        if errors:
            raise RuntimeError(
                "stored target anchor is stale or invalid: " + "; ".join(errors)
            )
        return existing
    anchor = build_target_anchor(
        seed,
        source_pack_hash=source_pack_hash,
    )
    errors = target_anchor_errors(
        anchor,
        seed=seed,
        source_pack_hash=source_pack_hash,
    )
    if errors:
        raise RuntimeError("target anchor construction failed: " + "; ".join(errors))
    artifacts["target_anchors"] = upsert_record(
        artifacts["target_anchors"], anchor
    )
    _checkpoint(paths, artifacts)
    return anchor


def _ensure_seed_portfolio(
    seed: dict[str, Any],
    *,
    anchor: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    seed_id = str(seed.get("id", ""))
    existing = next(
        (
            item
            for item in reversed(artifacts["seed_portfolios"])
            if str((item.get("raw_seed_reference") or {}).get("id", ""))
            == seed_id
        ),
        None,
    )
    accepted_tasks = [
        item
        for item in artifacts["semi_open_problem_tasks"]
        if item.get("status") == "accepted"
        and str((item.get("raw_seed_reference") or {}).get("id", "")) == seed_id
    ]
    attempted = [
        candidate_problem_fingerprint(item, anchor=anchor)
        for item in artifacts["research_candidates"]
        if str((item.get("raw_seed_reference") or {}).get("id", "")) == seed_id
        and isinstance(item.get("frontier"), dict)
    ]
    seed_metadata = (
        seed.get("metadata") if isinstance(seed.get("metadata"), dict) else {}
    )
    raw = copy.deepcopy(existing or {})
    raw.update(
        {
            "seed_slot": int(
                seed_metadata.get(
                    "seed_slot", seed_metadata.get("generation_index", 0) + 1
                )
                or 1
            ),
            "accepted_sop_ids": [str(item.get("id", "")) for item in accepted_tasks],
            "attempted_problem_fingerprints": list(
                dict.fromkeys(
                    [
                        *raw.get("attempted_problem_fingerprints", []),
                        *attempted,
                    ]
                )
            ),
            "mechanism_core_ids": [
                str(item.get("id", ""))
                for item in artifacts["mechanism_catalog"]
                if item.get("status") not in {"challenged", "quarantined"}
            ],
            "catalog_snapshot_hash": catalog_snapshot_hash(
                artifacts["mechanism_catalog"]
            ),
        }
    )
    if existing is not None and raw == existing:
        return existing
    portfolio = normalize_seed_portfolio(raw, seed=seed, anchor=anchor)
    errors = seed_portfolio_errors(portfolio, seed=seed, anchor=anchor)
    if errors:
        raise RuntimeError("seed portfolio is invalid: " + "; ".join(errors))
    artifacts["seed_portfolios"] = upsert_record(
        artifacts["seed_portfolios"], portfolio
    )
    return portfolio


def _refresh_sop_capabilities(
    artifacts: dict[str, list[dict[str, Any]]],
) -> None:
    """Materialize the pipeline convention that every accepted SOP is correct."""
    candidates = {
        str(item.get("id", "")): item
        for item in artifacts.get("research_candidates", [])
        if isinstance(item, dict)
    }
    policy_by_seed = {
        str((item.get("raw_seed_reference") or {}).get("id", "")): str(
            item.get("schema_version", "")
        )
        for item in artifacts.get("joint_search_states", [])
        if isinstance(item, dict)
    }
    records: list[dict[str, Any]] = []
    for task in artifacts.get("semi_open_problem_tasks", []):
        if not isinstance(task, dict) or task.get("status") != "accepted":
            continue
        metadata = task.get("metadata") if isinstance(task.get("metadata"), dict) else {}
        candidate_ref = task.get("candidate_reference")
        if not isinstance(candidate_ref, dict):
            candidate_ref = (
                metadata.get("joint_candidate_reference")
                if isinstance(metadata.get("joint_candidate_reference"), dict)
                else {}
            )
        candidate = candidates.get(str(candidate_ref.get("id", "")), {})
        candidate_metadata = (
            candidate.get("metadata")
            if isinstance(candidate.get("metadata"), dict)
            else {}
        )
        seed_id = str((task.get("raw_seed_reference") or {}).get("id", ""))
        inherited_requirements = (
            [
                str(item)
                for item in candidate_metadata.get(
                    "required_sop_capability_ids", []
                )
                if str(item)
            ]
            if policy_by_seed.get(seed_id) == LEGACY_JOINT_PIPELINE_SCHEMA_VERSION
            else []
        )
        record = build_sop_capability(
            task,
            required_capability_ids=inherited_requirements,
        )
        errors = sop_capability_errors(record, task=task)
        if errors:
            raise RuntimeError("invalid established SOP capability: " + "; ".join(errors))
        records.append(record)
    current_hashes = {
        str(item.get("id", "")): str(item.get("capability_hash", ""))
        for item in records
    }
    previous_hashes = {
        str(item.get("id", "")): str(item.get("capability_hash", ""))
        for item in artifacts.get("sop_capabilities", [])
        if item.get("status") == "established"
    }
    artifacts["sop_capabilities"] = records
    if current_hashes == previous_hashes:
        return
    artifacts["sop_coverage_assessments"] = []
    artifacts["sop_bundles"] = []
    artifacts["paper_level_challenges"] = []
    artifacts["paper_level_conjectures"] = []


def _sop_capabilities_for_seed(
    seed: dict[str, Any], artifacts: dict[str, list[dict[str, Any]]]
) -> list[dict[str, Any]]:
    seed_id = str(seed.get("id", ""))
    return [
        item
        for item in artifacts.get("sop_capabilities", [])
        if item.get("status") == "established"
        and str((item.get("raw_seed_reference") or {}).get("id", "")) == seed_id
    ]


def _current_sop_coverage(
    seed: dict[str, Any],
    *,
    anchor: dict[str, Any],
    capabilities: list[dict[str, Any]],
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, Any] | None:
    for item in reversed(artifacts.get("sop_coverage_assessments", [])):
        if item.get("status") != "current":
            continue
        if not sop_coverage_errors(
            item,
            seed=seed,
            anchor=anchor,
            capability_records=capabilities,
        ):
            return item
    return None


def _ensure_sop_coverage(
    seed: dict[str, Any],
    *,
    anchor: dict[str, Any],
    portfolio: dict[str, Any],
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, Any] | None:
    _refresh_sop_capabilities(artifacts)
    capabilities = _sop_capabilities_for_seed(seed, artifacts)
    if not capabilities:
        return None
    current = _current_sop_coverage(
        seed,
        anchor=anchor,
        capabilities=capabilities,
        artifacts=artifacts,
    )
    if current is not None:
        return current
    architect = SopPortfolioCoverageArchitect()
    token = canonical_runtime_hash(
        [str(item.get("capability_hash", "")) for item in capabilities]
    )[:16]
    attempt_file = _joint_attempt_file(
        paths,
        "sop-coverage",
        str(seed.get("id", "")),
        token,
    )

    def validate(value: Any) -> list[str]:
        if not isinstance(value, dict):
            return ["SOP coverage response must be an object"]
        return sop_coverage_errors(
            value,
            seed=seed,
            anchor=anchor,
            capability_records=capabilities,
        )

    assessment = _run_local_contract_validated_call(
        attempt_file=attempt_file,
        stage="sop_portfolio_coverage",
        record_id=str(seed.get("id", "")),
        scope="seed",
        invoke=lambda response_file, contract_retry: architect.assess(
            seed,
            anchor,
            portfolio,
            capabilities,
            artifact_files=_agent_files(paths),
            dry_run=bool(args.dry_run),
            source_pack_file=paths["source_pack"],
            response_file=response_file,
            contract_retry=contract_retry,
        ),
        validate=validate,
        locked_fields={
            "raw_seed_id": str(seed.get("id", "")),
            "sop_capability_ids": [
                str(item.get("id", "")) for item in capabilities
            ],
        },
        **_joint_attempt_context(
            args=args,
            paths=paths,
            role_key="sop_portfolio_coverage",
            semantic_inputs={
                "seed": seed,
                "anchor": anchor,
                "portfolio": portfolio,
                "capabilities": capabilities,
                "source_pack_hash": _attempt_file_hash(paths["source_pack"]),
            },
        ),
    )
    if "_agent_contract_failure" in assessment:
        return None
    artifacts["sop_coverage_assessments"] = upsert_record(
        artifacts["sop_coverage_assessments"], assessment
    )
    _checkpoint(paths, artifacts)
    return assessment


def _finalize_paper_level_portfolios(
    *,
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    artifacts: dict[str, list[dict[str, Any]]],
) -> None:
    """Freeze stopped SOP portfolios and compose one paper-level result per seed."""
    _refresh_sop_capabilities(artifacts)
    seeds = {
        str(item.get("id", "")): item
        for item in [
            *artifacts.get("raw_seeds", []),
            *artifacts.get("repaired_raw_seeds", []),
        ]
        if isinstance(item, dict) and item.get("id")
    }
    anchors = {
        str((item.get("raw_seed_reference") or {}).get("id", "")): item
        for item in artifacts.get("target_anchors", [])
        if isinstance(item, dict)
    }
    composer = PaperLevelComposer()
    challenger = PaperLevelChallenger()
    terminal = {"covered", "cap_reached", "budget_exhausted", "exhausted"}
    for portfolio in artifacts.get("seed_portfolios", []):
        if portfolio.get("status") not in terminal:
            continue
        seed_id = str((portfolio.get("raw_seed_reference") or {}).get("id", ""))
        seed = seeds.get(seed_id)
        anchor = anchors.get(seed_id)
        if seed is None or anchor is None:
            continue
        capabilities = _sop_capabilities_for_seed(seed, artifacts)
        if not capabilities:
            continue
        coverage = _current_sop_coverage(
            seed,
            anchor=anchor,
            capabilities=capabilities,
            artifacts=artifacts,
        )
        coverage_status = "sufficient"
        if coverage is None or coverage.get("decision") != "sufficient":
            coverage_status = "budget_limited"
            if coverage is None:
                coverage = build_budget_limited_coverage(
                    seed=seed,
                    anchor=anchor,
                    capability_records=capabilities,
                    reason=str(portfolio.get("stop_reason") or "SOP budget reached"),
                )
                errors = sop_coverage_errors(
                    coverage,
                    seed=seed,
                    anchor=anchor,
                    capability_records=capabilities,
                )
                if errors:
                    raise RuntimeError(
                        "invalid budget-limited SOP coverage: " + "; ".join(errors)
                    )
                artifacts["sop_coverage_assessments"] = upsert_record(
                    artifacts["sop_coverage_assessments"], coverage
                )
        bundle = build_sop_bundle(
            seed=seed,
            anchor=anchor,
            capability_records=capabilities,
            coverage=coverage,
            coverage_status=coverage_status,
        )
        errors = sop_bundle_errors(
            bundle,
            capability_records=capabilities,
            coverage=coverage,
        )
        if errors:
            raise RuntimeError("invalid SOP bundle: " + "; ".join(errors))
        artifacts["sop_bundles"] = upsert_record(artifacts["sop_bundles"], bundle)

        existing_paper = next(
            (
                item
                for item in reversed(artifacts.get("paper_level_conjectures", []))
                if (item.get("sop_bundle_reference") or {}).get("bundle_hash")
                == bundle.get("bundle_hash")
                and item.get("status") in {"accepted", "rejected"}
            ),
            None,
        )
        if existing_paper is not None:
            continue
        compose_file = _joint_attempt_file(
            paths,
            "paper-compose",
            seed_id,
            str(bundle.get("bundle_hash", ""))[:16],
        )

        def validate_paper(value: Any) -> list[str]:
            if not isinstance(value, dict):
                return ["paper-level composer response must be an object"]
            return paper_level_conjecture_errors(value, bundle=bundle)

        paper = _run_contract_validated_call(
            attempt_file=compose_file,
            stage="paper_level_compose",
            record_id=seed_id,
            invoke=lambda response_file, contract_retry: composer.compose(
                seed,
                anchor,
                bundle,
                capabilities,
                artifact_files=_agent_files(paths),
                dry_run=bool(args.dry_run),
                source_pack_file=paths["source_pack"],
                response_file=response_file,
                contract_retry=contract_retry,
            ),
            validate=validate_paper,
            locked_fields={"sop_bundle_hash": str(bundle.get("bundle_hash", ""))},
            **_joint_attempt_context(
                args=args,
                paths=paths,
                role_key="paper_level_compose",
                semantic_inputs={
                    "seed": seed,
                    "anchor": anchor,
                    "bundle": bundle,
                    "capabilities": capabilities,
                    "source_pack_hash": _attempt_file_hash(paths["source_pack"]),
                },
            ),
        )
        artifacts["paper_level_conjectures"] = upsert_record(
            artifacts["paper_level_conjectures"], paper
        )
        _checkpoint(paths, artifacts)
        challenge_file = _joint_attempt_file(
            paths,
            "paper-challenge",
            seed_id,
            str(paper.get("paper_conjecture_hash", ""))[:16],
        )

        def validate_challenge(value: Any) -> list[str]:
            if not isinstance(value, dict):
                return ["paper-level challenge response must be an object"]
            return paper_level_challenge_errors(
                value,
                paper=paper,
                bundle=bundle,
            )

        challenge = _run_contract_validated_call(
            attempt_file=challenge_file,
            stage="paper_level_challenge",
            record_id=seed_id,
            invoke=lambda response_file, contract_retry: challenger.review(
                paper,
                bundle,
                artifact_files=_agent_files(paths),
                dry_run=bool(args.dry_run),
                source_pack_file=paths["source_pack"],
                response_file=response_file,
                contract_retry=contract_retry,
            ),
            validate=validate_challenge,
            locked_fields={
                "paper_conjecture_hash": str(
                    paper.get("paper_conjecture_hash", "")
                )
            },
            **_joint_attempt_context(
                args=args,
                paths=paths,
                role_key="paper_level_challenger",
                semantic_inputs={
                    "paper": paper,
                    "bundle": bundle,
                    "source_pack_hash": _attempt_file_hash(paths["source_pack"]),
                },
            ),
        )
        paper["status"] = (
            "accepted" if challenge.get("decision") == "accept" else "rejected"
        )
        artifacts["paper_level_challenges"] = upsert_record(
            artifacts["paper_level_challenges"], challenge
        )
        artifacts["paper_level_conjectures"] = upsert_record(
            artifacts["paper_level_conjectures"], paper
        )
        _checkpoint(paths, artifacts)


def _schedule_joint_seed(
    seed: dict[str, Any],
    *,
    anchor: dict[str, Any],
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    memory: RunMemory,
    blackboard: BranchBlackboard,
    branch_id: str,
    explorer: MechanismFrontierExplorer,
    coverage_judge: JointMechanismCoverageJudge,
    challenger: FinalChallenger,
    statement_normalizer: ProblemStatementNormalizer,
    continuation_critic: SeedContinuationCritic,
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    portfolio = _ensure_seed_portfolio(seed, anchor=anchor, artifacts=artifacts)
    state = _joint_state_for_seed(artifacts["joint_search_states"], seed)
    if state is not None:
        errors = joint_pipeline_state_errors(state, seed=seed, anchor=anchor)
        if errors:
            raise RuntimeError("joint search state is invalid: " + "; ".join(errors))

        restored_placeholders = _restore_unmaterialized_candidate_placeholders(
            state, portfolio=portfolio, artifacts=artifacts
        )
        repaired_legacy = _resume_legacy_problem_statement_repairs(
            seed,
            anchor=anchor,
            args=args,
            paths=paths,
            normalizer=statement_normalizer,
            state=state,
            artifacts=artifacts,
        )
        if restored_placeholders or repaired_legacy:
            state = _persist_joint_state(
                state,
                seed=seed,
                anchor=anchor,
                artifacts=artifacts,
                paths=paths,
                last_transition=(
                    "problem_statement_repairs_resumed"
                    if repaired_legacy
                    else "unmaterialized_candidates_recovered"
                ),
            )

        pending_accepted = _pending_accepted_joint_candidates(
            seed, state=state, artifacts=artifacts
        )
        if pending_accepted:
            emitted = _finalize_joint_candidates(
                seed,
                anchor=anchor,
                args=args,
                paths=paths,
                memory=memory,
                blackboard=blackboard,
                branch_id=branch_id,
                state=state,
                statement_normalizer=statement_normalizer,
                artifacts=artifacts,
            )
            state["emitted_task_ids"] = list(
                dict.fromkeys([*state.get("emitted_task_ids", []), *emitted])
            )
            artifacts["mechanism_catalog"] = refresh_mechanism_catalog(artifacts)
            portfolio = _ensure_seed_portfolio(
                seed, anchor=anchor, artifacts=artifacts
            )
            state["portfolio_state_hash"] = str(portfolio.get("state_hash", ""))
            state = _persist_joint_state(
                state,
                seed=seed,
                anchor=anchor,
                artifacts=artifacts,
                paths=paths,
                last_transition="accepted_candidates_finalized",
            )
            if state.get("active_candidate_ids"):
                if _state_has_pending_prover_hardening(
                    state, artifacts=artifacts
                ):
                    return _schedule_joint_seed(
                        seed,
                        anchor=anchor,
                        args=args,
                        paths=paths,
                        memory=memory,
                        blackboard=blackboard,
                        branch_id=branch_id,
                        explorer=explorer,
                        coverage_judge=coverage_judge,
                        challenger=challenger,
                        statement_normalizer=statement_normalizer,
                        continuation_critic=continuation_critic,
                        artifacts=artifacts,
                    )
                return {
                    "status": "generation_checkpointed",
                    "emitted_task_count": len(state.get("emitted_task_ids", [])),
                    "emitted_task_ids": list(state.get("emitted_task_ids", [])),
                }

        if (
            state.get("candidate_ids")
            and not state.get("active_candidate_ids")
            and state.get("last_transition") != "portfolio_generation_finalized"
        ):
            return _finalize_joint_seed_generation(
                seed,
                anchor=anchor,
                args=args,
                paths=paths,
                memory=memory,
                blackboard=blackboard,
                branch_id=branch_id,
                state=state,
                statement_normalizer=statement_normalizer,
                artifacts=artifacts,
            )

    accepted_count = len(portfolio.get("accepted_sop_ids", []))
    if (
        portfolio.get("status") == "active"
        and accepted_count > 0
        and (state is None or not state.get("active_candidate_ids"))
    ):
        sop_coverage = _ensure_sop_coverage(
            seed,
            anchor=anchor,
            portfolio=portfolio,
            args=args,
            paths=paths,
            artifacts=artifacts,
        )
        if sop_coverage is not None and sop_coverage.get("decision") == "sufficient":
            portfolio = normalize_seed_portfolio(
                {
                    **portfolio,
                    "status": "covered",
                    "stop_reason": str(sop_coverage.get("decision_reason", "")),
                    "stop_budget": {},
                },
                seed=seed,
                anchor=anchor,
            )
            artifacts["seed_portfolios"] = upsert_record(
                artifacts["seed_portfolios"], portfolio
            )
            if state is not None:
                state["status"] = "complete"
                state = _persist_joint_state(
                    state,
                    seed=seed,
                    anchor=anchor,
                    artifacts=artifacts,
                    paths=paths,
                    last_transition="sop_portfolio_covered",
                )
            _checkpoint(paths, artifacts)
            return {
                "status": "covered",
                "emitted_task_count": accepted_count,
                "emitted_task_ids": list(portfolio.get("accepted_sop_ids", [])),
            }
    if portfolio.get("status") in {"covered", "exhausted"}:
        return {
            "status": str(portfolio.get("status")),
            "emitted_task_count": accepted_count,
            "emitted_task_ids": list(portfolio.get("accepted_sop_ids", [])),
        }
    if accepted_count >= int(args.max_output_tasks_per_seed):
        raw = {
            **portfolio,
            "status": "cap_reached",
            "stop_reason": "per-seed SOP cap reached",
            "stop_budget": {
                "kind": "per_seed_sop",
                "limit": int(args.max_output_tasks_per_seed),
                "observed": accepted_count,
            },
        }
        portfolio = normalize_seed_portfolio(raw, seed=seed, anchor=anchor)
        artifacts["seed_portfolios"] = upsert_record(
            artifacts["seed_portfolios"], portfolio
        )
        return {
            "status": "cap_reached",
            "emitted_task_count": accepted_count,
            "emitted_task_ids": list(portfolio.get("accepted_sop_ids", [])),
        }
    has_active_final_repair = bool(
        state
        and any(
            candidate.get("status") == "active"
            and isinstance(
                (candidate.get("metadata") or {}).get("pending_final_repair"),
                dict,
            )
            for candidate in _joint_candidates_by_id(artifacts, state).values()
        )
    )
    if int(portfolio.get("frontier_attempts", 0) or 0) >= int(
        args.max_frontier_attempts_per_seed
    ) and not has_active_final_repair:
        raw = {
            **portfolio,
            "status": "budget_exhausted",
            "stop_reason": "frontier attempt budget exhausted",
            "stop_budget": {
                "kind": "frontier_attempts",
                "limit": int(args.max_frontier_attempts_per_seed),
                "observed": int(portfolio.get("frontier_attempts", 0) or 0),
            },
        }
        portfolio = normalize_seed_portfolio(raw, seed=seed, anchor=anchor)
        artifacts["seed_portfolios"] = upsert_record(
            artifacts["seed_portfolios"], portfolio
        )
        return {
            "status": "budget_exhausted",
            "emitted_task_count": accepted_count,
            "emitted_task_ids": list(portfolio.get("accepted_sop_ids", [])),
        }
    should_spawn = state is None or (
        not state.get("active_candidate_ids")
        and state.get("status") in {"active", "generation_complete", "complete"}
    )
    if should_spawn:
        generation = max(
            int((state or {}).get("generation", 0) or 0),
            int(portfolio.get("generation", 0) or 0),
        ) + 1
        root_ids = [
            (
                f"candidate::{seed.get('id', 'seed')}::"
                f"generation-{generation:04d}::root-{index}"
            )
            for index in range(1, int(args.initial_candidates) + 1)
        ]
        state = normalize_joint_pipeline_state(
            {
                **(state or {}),
                "schema_version": str(
                    getattr(
                        args,
                        "_pipeline_schema_version",
                        JOINT_PIPELINE_SCHEMA_VERSION,
                    )
                ),
                "candidate_ids": list(
                    dict.fromkeys([*(state or {}).get("candidate_ids", []), *root_ids])
                ),
                "active_candidate_ids": root_ids,
                "generation": generation,
                "frontier_attempts": int(portfolio.get("frontier_attempts", 0) or 0)
                + 1,
                "portfolio_state_hash": str(portfolio.get("state_hash", "")),
                "status": "active",
                "last_transition": "portfolio_generation_started",
            },
            seed=seed,
            anchor=anchor,
        )
        artifacts["joint_search_states"] = upsert_record(
            artifacts["joint_search_states"], state
        )
        portfolio = normalize_seed_portfolio(
            {
                **portfolio,
                "generation": generation,
                "frontier_attempts": int(portfolio.get("frontier_attempts", 0) or 0)
                + 1,
                "latest_candidate_ids": root_ids,
                "status": "active",
                "last_wave": int(getattr(args, "_portfolio_wave", generation) or generation),
            },
            seed=seed,
            anchor=anchor,
        )
        artifacts["seed_portfolios"] = upsert_record(
            artifacts["seed_portfolios"], portfolio
        )
        _checkpoint(paths, artifacts)
    elif state is None:
        raise RuntimeError("joint portfolio could not initialize scheduler state")

    while True:
        candidates = _joint_candidates_by_id(artifacts, state)
        explore_jobs: list[dict[str, Any]] = []
        critic_jobs: list[tuple[dict[str, Any], dict[str, Any]]] = []
        repair_jobs: list[tuple[dict[str, Any], dict[str, Any]]] = []
        coverage_jobs: list[dict[str, Any]] = []
        progress = False
        for candidate_id in list(state.get("active_candidate_ids", [])):
            candidate = candidates.get(candidate_id)
            if candidate is None:
                explore_jobs.append(
                    {
                        "candidate_id": candidate_id,
                        "candidate_index": _root_candidate_index(candidate_id),
                        "round_number": 1,
                        "previous": None,
                        "parent_candidate_ids": [],
                        "split_count": 0,
                        "final_repairs": 0,
                        "mechanism_attempt": 1,
                        "portfolio_generation": int(portfolio.get("generation", 0) or 0),
                    }
                )
                continue
            if candidate.get("status") != "active":
                continue
            control = candidate.get("search_control") or {}
            metadata = candidate.get("metadata") or {}
            action = str(control.get("action", ""))
            round_number = int(control.get("round", 0) or 0)
            pending_risk_refresh = bool(
                str(metadata.get("pending_counterexample_risk_refresh", ""))
                == str(candidate.get("frontier_signature", ""))
            )
            if (
                action in {"awaiting_explorer", "emit"}
                and _candidate_requires_counterexample_risk_refresh(candidate)
                and not pending_risk_refresh
            ):
                reopened = _reopen_candidate_for_counterexample_risk_refresh(
                    candidate
                )
                artifacts["research_candidates"] = upsert_record(
                    artifacts["research_candidates"], reopened
                )
                explore_jobs.append(_next_explore_job(reopened))
                progress = True
                continue
            mechanism_state = _candidate_mechanism_state(candidate)
            pending_id = str(mechanism_state.get("pending_mechanism_id", ""))
            if pending_id:
                mechanism = _latest_joint_mechanism(
                    artifacts["joint_mechanisms"], pending_id
                )
                if mechanism is None:
                    raise RuntimeError(
                        f"candidate {candidate_id!r} references missing mechanism {pending_id!r}"
                    )
                if mechanism.get("status") == "repairing" and (
                    mechanism.get("metadata") or {}
                ).get("pending_critic_repair"):
                    repair_jobs.append((candidate, mechanism))
                else:
                    critic_jobs.append((candidate, mechanism))
                continue
            if action == "awaiting_coverage_review":
                coverage_jobs.append(candidate)
                continue
            if action in {"revise_frontier", "harden_frontier"}:
                _prepare_frontier_revalidation(
                    candidate,
                    seed=seed,
                    anchor=anchor,
                    artifacts=artifacts,
                )
                progress = True
                continue
            if action == "split":
                _apply_joint_split(
                    candidate,
                    seed=seed,
                    anchor=anchor,
                    args=args,
                    state=state,
                    artifacts=artifacts,
                )
                progress = True
                continue
            if action == "exhaust_seed":
                existing_decision = next(
                    (
                        item
                        for item in reversed(
                            artifacts["seed_continuation_decisions"]
                        )
                        if str(item.get("candidate_id", ""))
                        == str(candidate.get("id", ""))
                        and str(item.get("candidate_revision_hash", ""))
                        == str(candidate.get("candidate_revision_hash", ""))
                        and str(item.get("portfolio_state_hash", ""))
                        == str(portfolio.get("state_hash", ""))
                    ),
                    None,
                )
                continuation = existing_decision
                if continuation is not None and _seed_continuation_decision_errors(
                    continuation,
                    seed=seed,
                    portfolio=portfolio,
                    candidate=candidate,
                ):
                    continuation = None
                if continuation is None:
                    attempt_file = _joint_attempt_file(
                        paths,
                        "seed-continuation",
                        str(candidate.get("id", "")),
                        canonical_runtime_hash(
                            {
                                "candidate_revision_hash": candidate.get(
                                    "candidate_revision_hash", ""
                                ),
                                "portfolio_state_hash": portfolio.get(
                                    "state_hash", ""
                                ),
                            }
                        ),
                    )
                    write_json_file(
                        attempt_file.parent / "ready.json",
                        {
                            "schema_version": "joint_agent_attempt/v1",
                            "kind": "seed-continuation",
                            "candidate_id": str(candidate.get("id", "")),
                        },
                    )
                    continuation = _run_local_contract_validated_call(
                        attempt_file=attempt_file,
                        stage="seed_continuation_review",
                        record_id=str(candidate.get("id", "")),
                        scope="candidate",
                        candidate_id=str(candidate.get("id", "")),
                        invoke=lambda response_file, contract_retry: continuation_critic.review(
                            seed,
                            anchor,
                            portfolio,
                            candidate,
                            artifact_files=_agent_files(paths),
                            dry_run=bool(args.dry_run),
                            source_pack_file=paths["source_pack"],
                            response_file=response_file,
                            contract_retry=contract_retry,
                        ),
                        validate=lambda value: (
                            _seed_continuation_decision_errors(
                                value,
                                seed=seed,
                                portfolio=portfolio,
                                candidate=candidate,
                            )
                            if isinstance(value, dict)
                            else ["seed continuation response must be an object"]
                        ),
                        locked_fields={
                            "candidate_revision_hash": str(
                                candidate.get("candidate_revision_hash", "")
                            ),
                            "portfolio_state_hash": str(
                                portfolio.get("state_hash", "")
                            ),
                        },
                        **_joint_attempt_context(
                            args=args,
                            paths=paths,
                            role_key="seed_continuation_critic",
                            semantic_inputs={
                                "seed": seed,
                                "anchor": anchor,
                                "portfolio": portfolio,
                                "candidate": candidate,
                                "source_pack_hash": _attempt_file_hash(
                                    paths["source_pack"]
                                ),
                            },
                        ),
                    )
                    failure = continuation.get("_agent_contract_failure")
                    if isinstance(failure, dict):
                        _set_candidate_terminal(
                            candidate,
                            status="invalidated",
                            reason=(
                                "Seed continuation output contract failed after "
                                "bounded repair: "
                                + "; ".join(failure.get("validation_errors", []))
                            ),
                            artifacts=artifacts,
                        )
                        _checkpoint(paths, artifacts)
                        progress = True
                        continue
                artifacts["seed_continuation_decisions"] = upsert_record(
                    artifacts["seed_continuation_decisions"], continuation
                )
                metadata = dict(candidate.get("metadata", {}))
                metadata["seed_continuation_decision_id"] = str(
                    continuation.get("id", "")
                )
                candidate["metadata"] = metadata
                if continuation.get("decision") == "exhausted":
                    _set_candidate_terminal(
                        candidate,
                        status="rejected",
                        reason="independent continuation review confirmed seed exhaustion",
                        artifacts=artifacts,
                    )
                    state["status"] = "exhausted"
                    portfolio = normalize_seed_portfolio(
                        {
                            **portfolio,
                            "status": "exhausted",
                            "continuation_decision_id": str(
                                continuation.get("id", "")
                            ),
                            "stop_reason": str(
                                continuation.get("strongest_objection", "")
                            ),
                        },
                        seed=seed,
                        anchor=anchor,
                    )
                else:
                    _set_candidate_terminal(
                        candidate,
                        status="rejected",
                        reason=str(
                            continuation.get("residual_direction")
                            or "continuation review found a residual direction"
                        ),
                        artifacts=artifacts,
                    )
                    portfolio = normalize_seed_portfolio(
                        {
                            **portfolio,
                            "status": "active",
                            "continuation_decision_id": str(
                                continuation.get("id", "")
                            ),
                            "stop_reason": str(
                                continuation.get("residual_direction", "")
                            ),
                        },
                        seed=seed,
                        anchor=anchor,
                    )
                artifacts["seed_portfolios"] = upsert_record(
                    artifacts["seed_portfolios"], portfolio
                )
                _checkpoint(paths, artifacts)
                progress = True
                continue
            if action == "reject":
                _set_candidate_terminal(
                    candidate,
                    status="rejected",
                    reason=str(control.get("action_reason", "explorer rejected candidate")),
                    artifacts=artifacts,
                )
                progress = True
                continue
            if action == "request_refutation_probe":
                _run_requested_frontier_refutation_probe(
                    candidate,
                    anchor=anchor,
                    args=args,
                    paths=paths,
                    artifacts=artifacts,
                )
                progress = True
                continue
            if action == "claim_resolved":
                _record_resolution_candidate(
                    candidate,
                    reason=str(control.get("action_reason", "explorer resolution claim")),
                    artifacts=artifacts,
                )
                progress = True
                continue
            if action == "emit":
                emit_errors = emit_eligibility_errors(
                    candidate,
                    stable_rounds_required=int(args.stable_rounds),
                )
                emit_errors.extend(
                    _candidate_receipt_errors(candidate, anchor=anchor, artifacts=artifacts)
                )
                if not emit_errors:
                    candidate["status"] = "emit_ready"
                    artifacts["research_candidates"] = upsert_record(
                        artifacts["research_candidates"], candidate
                    )
                    progress = True
                    continue
                candidate.setdefault("metadata", {})["last_emit_errors"] = emit_errors
            if action in {"awaiting_explorer", "emit"}:
                final_repair_allowance = int(
                    control.get("final_repairs", 0) or 0
                )
                current_probe = _current_frontier_refutation_probe(candidate)
                pending_probe_followup = bool(
                    current_probe is not None
                    and str(metadata.get("pending_refutation_followup", ""))
                    == str(current_probe.get("probe_hash", ""))
                )
                pending_risk_refresh = bool(
                    str(metadata.get("pending_counterexample_risk_refresh", ""))
                    == str(candidate.get("frontier_signature", ""))
                )
                if (
                    round_number
                    >= int(args.max_search_rounds) + final_repair_allowance
                    and not pending_probe_followup
                    and not pending_risk_refresh
                ):
                    _set_candidate_terminal(
                        candidate,
                        status="budget_exhausted",
                        reason="joint search round budget exhausted",
                        artifacts=artifacts,
                    )
                    progress = True
                    continue
                explore_jobs.append(_next_explore_job(candidate))
                continue
            if action in {"propose_mechanism", "add_mechanism", "awaiting_mechanism_review"}:
                raise RuntimeError(
                    f"candidate {candidate_id!r} has mechanism action without pending mechanism"
                )
            _set_candidate_terminal(
                candidate,
                status="rejected",
                reason=f"unsupported joint action {action!r}",
                artifacts=artifacts,
            )
            progress = True

        for candidate in _joint_candidates_by_id(artifacts, state).values():
            if (
                candidate.get("status") != "emit_ready"
                or not _candidate_requires_counterexample_risk_refresh(candidate)
            ):
                continue
            reopened = _reopen_candidate_for_counterexample_risk_refresh(candidate)
            artifacts["research_candidates"] = upsert_record(
                artifacts["research_candidates"], reopened
            )
            state["active_candidate_ids"] = list(
                dict.fromkeys(
                    [
                        *state.get("active_candidate_ids", []),
                        str(reopened.get("id", "")),
                    ]
                )
            )
            explore_jobs.append(_next_explore_job(reopened))
            progress = True

        if repair_jobs:
            _run_joint_mechanism_repair_jobs(
                repair_jobs,
                seed=seed,
                anchor=anchor,
                args=args,
                paths=paths,
                memory=memory,
                blackboard=blackboard,
                branch_id=branch_id,
                explorer=explorer,
                artifacts=artifacts,
            )
            state = _persist_joint_state(
                state, seed=seed, anchor=anchor, artifacts=artifacts, paths=paths,
                last_transition="mechanism_repairs_completed",
            )
            continue
        if critic_jobs:
            _run_joint_mechanism_critic_jobs(
                critic_jobs,
                seed=seed,
                anchor=anchor,
                args=args,
                paths=paths,
                memory=memory,
                blackboard=blackboard,
                branch_id=branch_id,
                artifacts=artifacts,
            )
            state = _persist_joint_state(
                state, seed=seed, anchor=anchor, artifacts=artifacts, paths=paths,
                last_transition="mechanism_critics_completed",
            )
            continue
        if coverage_jobs:
            _run_joint_coverage_jobs(
                coverage_jobs,
                seed=seed,
                anchor=anchor,
                args=args,
                paths=paths,
                memory=memory,
                blackboard=blackboard,
                branch_id=branch_id,
                coverage_judge=coverage_judge,
                state=state,
                artifacts=artifacts,
            )
            state = _persist_joint_state(
                state, seed=seed, anchor=anchor, artifacts=artifacts, paths=paths,
                last_transition="coverage_reviews_completed",
            )
            continue
        if explore_jobs:
            _run_joint_explorer_jobs(
                explore_jobs,
                seed=seed,
                anchor=anchor,
                args=args,
                paths=paths,
                memory=memory,
                blackboard=blackboard,
                branch_id=branch_id,
                explorer=explorer,
                portfolio=portfolio,
                state=state,
                artifacts=artifacts,
            )
            state = _persist_joint_state(
                state, seed=seed, anchor=anchor, artifacts=artifacts, paths=paths,
                last_transition="explorer_batch_completed",
            )
            continue
        emit_ready = [
            item
            for item in _joint_candidates_by_id(artifacts, state).values()
            if item.get("status") == "emit_ready"
        ]
        if emit_ready:
            _run_joint_challenge_jobs(
                emit_ready,
                seed=seed,
                anchor=anchor,
                args=args,
                paths=paths,
                memory=memory,
                blackboard=blackboard,
                branch_id=branch_id,
                challenger=challenger,
                state=state,
                artifacts=artifacts,
            )
            state = _persist_joint_state(
                state, seed=seed, anchor=anchor, artifacts=artifacts, paths=paths,
                last_transition="challenge_batch_completed",
            )
            continue
        if progress:
            state = _persist_joint_state(
                state, seed=seed, anchor=anchor, artifacts=artifacts, paths=paths,
                last_transition="candidate_transition",
            )
            continue
        break

    outcome = _finalize_joint_seed_generation(
        seed,
        anchor=anchor,
        args=args,
        paths=paths,
        memory=memory,
        blackboard=blackboard,
        branch_id=branch_id,
        state=state,
        statement_normalizer=statement_normalizer,
        artifacts=artifacts,
    )
    current_state = _joint_state_for_seed(artifacts["joint_search_states"], seed)
    if current_state is not None and _state_has_pending_prover_hardening(
        current_state, artifacts=artifacts
    ):
        return _schedule_joint_seed(
            seed,
            anchor=anchor,
            args=args,
            paths=paths,
            memory=memory,
            blackboard=blackboard,
            branch_id=branch_id,
            explorer=explorer,
            coverage_judge=coverage_judge,
            challenger=challenger,
            statement_normalizer=statement_normalizer,
            continuation_critic=continuation_critic,
            artifacts=artifacts,
        )
    return outcome


def _pending_accepted_joint_candidates(
    seed: dict[str, Any],
    *,
    state: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    seed_id = str(seed.get("id", ""))
    finalized_candidate_ids = {
        str((_joint_candidate_reference(item) or {}).get("id", ""))
        for item in artifacts["semi_open_problem_tasks"]
        if item.get("status") == "accepted"
        and str((item.get("raw_seed_reference") or {}).get("id", "")) == seed_id
    }
    return [
        item
        for item in _joint_candidates_by_id(artifacts, state).values()
        if item.get("status") == "accepted"
        and str(item.get("id", "")) not in finalized_candidate_ids
    ]


def _state_has_pending_prover_hardening(
    state: dict[str, Any],
    *,
    artifacts: dict[str, list[dict[str, Any]]],
) -> bool:
    """Return whether finalize reopened a candidate for its one hardening pass."""
    active_ids = {str(item) for item in state.get("active_candidate_ids", [])}
    return any(
        item.get("status") == "active"
        and str(item.get("id", "")) in active_ids
        and str(
            ((item.get("metadata") or {}).get("required_frontier_revision") or {}).get(
                "expected_action", ""
            )
        )
        == "harden_frontier"
        for item in artifacts.get("research_candidates", [])
        if isinstance(item, dict)
    )


def _finalize_joint_seed_generation(
    seed: dict[str, Any],
    *,
    anchor: dict[str, Any],
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    memory: RunMemory,
    blackboard: BranchBlackboard,
    branch_id: str,
    state: dict[str, Any],
    statement_normalizer: ProblemStatementNormalizer,
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    emitted = _finalize_joint_candidates(
        seed,
        anchor=anchor,
        args=args,
        paths=paths,
        memory=memory,
        blackboard=blackboard,
        branch_id=branch_id,
        state=state,
        statement_normalizer=statement_normalizer,
        artifacts=artifacts,
    )
    state["emitted_task_ids"] = list(
        dict.fromkeys([*state.get("emitted_task_ids", []), *emitted])
    )
    artifacts["mechanism_catalog"] = refresh_mechanism_catalog(artifacts)
    portfolio = _ensure_seed_portfolio(seed, anchor=anchor, artifacts=artifacts)
    state["portfolio_state_hash"] = str(portfolio.get("state_hash", ""))
    state = _persist_joint_state(
        state,
        seed=seed,
        anchor=anchor,
        artifacts=artifacts,
        paths=paths,
        last_transition="accepted_candidates_finalized",
    )
    if state.get("active_candidate_ids"):
        return {
            "status": "generation_checkpointed",
            "emitted_task_count": len(state.get("emitted_task_ids", [])),
            "emitted_task_ids": list(state.get("emitted_task_ids", [])),
        }
    accepted_tasks = [
        item
        for item in artifacts["semi_open_problem_tasks"]
        if item.get("status") == "accepted"
        and str((item.get("raw_seed_reference") or {}).get("id", ""))
        == str(seed.get("id", ""))
    ]
    if state.get("status") == "exhausted" or portfolio.get("status") == "exhausted":
        next_status = "exhausted"
    elif len(accepted_tasks) >= int(args.max_output_tasks_per_seed):
        next_status = "cap_reached"
    elif int(portfolio.get("frontier_attempts", 0) or 0) >= int(
        args.max_frontier_attempts_per_seed
    ):
        next_status = "budget_exhausted"
    else:
        next_status = "generation_complete"
    portfolio = normalize_seed_portfolio(
        {
            **portfolio,
            "accepted_sop_ids": [str(item.get("id", "")) for item in accepted_tasks],
            "mechanism_core_ids": [
                str(item.get("id", ""))
                for item in artifacts["mechanism_catalog"]
                if item.get("status") not in {"challenged", "quarantined"}
            ],
            "catalog_snapshot_hash": catalog_snapshot_hash(
                artifacts["mechanism_catalog"]
            ),
            "status": (
                next_status if next_status != "generation_complete" else "active"
            ),
            "stop_reason": (
                "per-seed SOP cap reached"
                if next_status == "cap_reached"
                else "frontier attempt budget exhausted"
                if next_status == "budget_exhausted"
                else portfolio.get("stop_reason", "")
            ),
        },
        seed=seed,
        anchor=anchor,
    )
    artifacts["seed_portfolios"] = upsert_record(
        artifacts["seed_portfolios"], portfolio
    )
    state["status"] = next_status
    state["portfolio_state_hash"] = str(portfolio.get("state_hash", ""))
    state = _persist_joint_state(
        state,
        seed=seed,
        anchor=anchor,
        artifacts=artifacts,
        paths=paths,
        last_transition="portfolio_generation_finalized",
    )
    return {
        "status": state["status"],
        "emitted_task_count": len(state.get("emitted_task_ids", [])),
        "emitted_task_ids": list(state.get("emitted_task_ids", [])),
    }


def _joint_state_for_seed(
    states: list[dict[str, Any]], seed: dict[str, Any]
) -> dict[str, Any] | None:
    seed_id = str(seed.get("id", ""))
    return next(
        (
            item
            for item in reversed(states)
            if str((item.get("raw_seed_reference") or {}).get("id", ""))
            == seed_id
        ),
        None,
    )


def _restore_unmaterialized_candidate_placeholders(
    state: dict[str, Any],
    *,
    portfolio: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
) -> bool:
    """Re-arm scheduled roots lost while an older accepted candidate finalized."""
    if state.get("last_transition") == "portfolio_generation_finalized":
        return False
    materialized = {
        str(item.get("id", ""))
        for item in artifacts.get("research_candidates", [])
    }
    known = {str(item) for item in state.get("candidate_ids", []) if str(item)}
    latest = {
        str(item)
        for item in portfolio.get("latest_candidate_ids", [])
        if str(item)
    }
    missing = sorted((known & latest) - materialized)
    if not missing:
        return False
    active = [str(item) for item in state.get("active_candidate_ids", []) if str(item)]
    state["active_candidate_ids"] = list(dict.fromkeys([*active, *missing]))
    state["status"] = "active"
    return True


def _joint_candidates_by_id(
    artifacts: dict[str, list[dict[str, Any]]], state: dict[str, Any]
) -> dict[str, dict[str, Any]]:
    allowed = {str(item) for item in state.get("candidate_ids", [])}
    return {
        str(item.get("id", "")): item
        for item in artifacts["research_candidates"]
        if str(item.get("id", "")) in allowed
    }


def _candidate_mechanism_state(candidate: dict[str, Any]) -> dict[str, Any]:
    """Return the v3 mechanism set, with a narrow in-process fallback for fixtures."""
    value = candidate.get("mechanism_set")
    if isinstance(value, dict):
        return value
    legacy = candidate.get("mechanism_chain")
    return legacy if isinstance(legacy, dict) else {}


def _candidate_accepted_mechanism_ids(candidate: dict[str, Any]) -> list[str]:
    return [
        str(item)
        for item in _candidate_mechanism_state(candidate).get(
            "accepted_mechanism_ids", []
        )
        if str(item)
    ]


def _joint_coverage_assessment_by_id(
    artifacts: dict[str, list[dict[str, Any]]], assessment_id: str
) -> dict[str, Any] | None:
    if not assessment_id:
        return None
    return next(
        (
            item
            for item in reversed(artifacts.get("joint_coverage_assessments", []))
            if str(item.get("id", "")) == str(assessment_id)
        ),
        None,
    )


def _invalidate_current_joint_coverage_assessments(
    candidate: dict[str, Any],
    *,
    artifacts: dict[str, list[dict[str, Any]]],
    all_frontiers: bool = False,
) -> None:
    """Invalidate coverage whenever its accepted set or frontier stops being current."""
    candidate_id = str(candidate.get("id", ""))
    frontier = str(candidate.get("frontier_signature", ""))
    for assessment in artifacts.get("joint_coverage_assessments", []):
        if assessment.get("status") != "current":
            continue
        reference = assessment.get("candidate_reference")
        reference = reference if isinstance(reference, dict) else {}
        if str(reference.get("id", "")) != candidate_id:
            continue
        if not all_frontiers and str(assessment.get("frontier_signature", "")) != frontier:
            continue
        assessment["status"] = "invalidated"


def _latest_joint_coverage_assessment(
    candidate: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
    *,
    decision: str | None = None,
) -> dict[str, Any] | None:
    accepted_ids = set(_candidate_accepted_mechanism_ids(candidate))
    candidates = [
        item
        for item in artifacts.get("joint_coverage_assessments", [])
        if item.get("status") == "current"
        and str((item.get("candidate_reference") or {}).get("id", ""))
        == str(candidate.get("id", ""))
        and str(item.get("frontier_signature", ""))
        == str(candidate.get("frontier_signature", ""))
        and (
            decision is None or str(item.get("decision", "")) == str(decision)
        )
    ]
    for item in reversed(candidates):
        references = item.get("mechanism_references", [])
        referenced_ids = {
            str(ref.get("id", ""))
            for ref in references
            if isinstance(ref, dict)
        }
        accepted_hashes = item.get("accepted_mechanism_revision_hashes")
        if isinstance(accepted_hashes, dict):
            referenced_ids = {
                str(mechanism_id) for mechanism_id in accepted_hashes
            }
        elif not referenced_ids and isinstance(
            item.get("mechanism_revision_hashes"), dict
        ):
            referenced_ids = {
                str(mechanism_id)
                for mechanism_id in item["mechanism_revision_hashes"]
            }
        accepted_hashes = item.get("accepted_mechanism_revision_hashes")
        if not isinstance(accepted_hashes, dict):
            accepted_hashes = item.get("mechanism_revision_hashes", {})
        current_hashes = {
            str(mechanism.get("id", "")): str(
                mechanism.get("joint_mechanism_revision_hash", "")
            )
            for mechanism in _accepted_joint_mechanisms(
                candidate, artifacts=artifacts
            )
        }
        hashes_are_current = all(
            str(accepted_hashes.get(mechanism_id, ""))
            == current_hashes.get(mechanism_id, "")
            for mechanism_id in referenced_ids
        )
        if referenced_ids == accepted_ids and hashes_are_current:
            return item
    return None


def _root_candidate_index(candidate_id: str) -> int:
    match = re.search(r"::root-(\d+)", str(candidate_id))
    return max(1, int(match.group(1))) if match else 1


def _candidate_requires_counterexample_risk_refresh(
    candidate: dict[str, Any],
) -> bool:
    control = (
        candidate.get("search_control")
        if isinstance(candidate.get("search_control"), dict)
        else {}
    )
    risk = str(control.get("counterexample_risk", "")).strip().lower()
    if risk not in {"low", "high"}:
        return True
    if not str(control.get("counterexample_risk_reason", "")).strip():
        return True
    metadata = (
        candidate.get("metadata")
        if isinstance(candidate.get("metadata"), dict)
        else {}
    )
    stored_probe = metadata.get("frontier_refutation_probe")
    current_probe = _current_frontier_refutation_probe(candidate)
    if stored_probe is not None and current_probe is None:
        return True
    if current_probe is not None and current_probe.get("outcome") in {
        "counterexample_found",
        "invalid",
    }:
        return True
    return bool(
        risk == "high"
        and (
            current_probe is None
            or current_probe.get("outcome") != "no_counterexample"
        )
    )


def _reopen_candidate_for_counterexample_risk_refresh(
    candidate: dict[str, Any],
) -> dict[str, Any]:
    pending = copy.deepcopy(candidate)
    metadata = (
        dict(pending.get("metadata", {}))
        if isinstance(pending.get("metadata"), dict)
        else {}
    )
    metadata["pending_counterexample_risk_refresh"] = str(
        pending.get("frontier_signature", "")
    )
    pending["metadata"] = metadata
    mechanism_state = _candidate_mechanism_state(pending)
    reopened = transition_research_candidate(
        pending,
        mechanism_ids=list(mechanism_state.get("mechanism_ids", [])),
        accepted_mechanism_ids=list(
            mechanism_state.get("accepted_mechanism_ids", [])
        ),
        rejected_mechanism_ids=list(
            mechanism_state.get("rejected_mechanism_ids", [])
        ),
        pending_mechanism_id="",
        action="awaiting_explorer",
        action_reason=(
            "Refresh the counterexample-risk assessment before final challenge."
        ),
        increment_stability=False,
    )
    reopened["status"] = "active"
    return reopened


def _current_frontier_refutation_probe(
    candidate: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not isinstance(candidate, dict):
        return None
    metadata = (
        candidate.get("metadata")
        if isinstance(candidate.get("metadata"), dict)
        else {}
    )
    probe = metadata.get("frontier_refutation_probe")
    if not isinstance(probe, dict):
        return None
    if frontier_refutation_probe_errors(probe, candidate=candidate):
        return None
    return probe


def _run_requested_frontier_refutation_probe(
    candidate: dict[str, Any],
    *,
    anchor: dict[str, Any],
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    probe = _current_frontier_refutation_probe(candidate)
    if probe is None:
        _log(
            args,
            "Refutation",
            f"probing high-risk frontier {candidate.get('id', '')}",
        )
        attempt_file = _joint_attempt_file(
            paths,
            "frontier-refutation",
            str(candidate.get("id", "")),
            str(candidate.get("candidate_revision_hash", ""))
            or str(candidate.get("frontier_signature", "")),
        )
        write_json_file(
            attempt_file.parent / "ready.json",
            {
                "schema_version": "joint_agent_attempt/v1",
                "kind": "frontier_refutation_probe",
                "candidate_id": str(candidate.get("id", "")),
                "candidate_revision_hash": str(
                    candidate.get("candidate_revision_hash", "")
                ),
            },
        )
        probe_result = _run_local_contract_validated_call(
            attempt_file=attempt_file,
            stage="frontier_refutation_probe",
            record_id=str(candidate.get("id", "")),
            scope="candidate",
            candidate_id=str(candidate.get("id", "")),
            invoke=lambda response_file, contract_retry: run_frontier_refutation_probe(
                candidate,
                anchor=anchor,
                dry_run=bool(args.dry_run),
                artifact_files=_agent_files(paths),
                response_file=response_file,
                contract_retry=contract_retry,
            ),
            validate=lambda result: frontier_refutation_probe_errors(
                result,
                candidate=candidate,
            ),
            locked_fields={
                "candidate_id": str(candidate.get("id", "")),
                "candidate_revision_hash": str(
                    candidate.get("candidate_revision_hash", "")
                ),
                "frontier_signature": str(candidate.get("frontier_signature", "")),
            },
            **_joint_attempt_context(
                args=args,
                paths=paths,
                role_key="prover_probe_refute",
                semantic_inputs={
                    "candidate": candidate,
                    "anchor": anchor,
                },
            ),
        )
        failure = probe_result.get("_agent_contract_failure")
        if isinstance(failure, dict):
            _set_candidate_terminal(
                candidate,
                status="invalidated",
                reason=(
                    "Frontier refutation probe output contract failed after "
                    "bounded repair: "
                    + "; ".join(failure.get("validation_errors", []))
                ),
                artifacts=artifacts,
            )
            _checkpoint(paths, artifacts)
            return candidate
        probe = probe_result
    metadata = (
        dict(candidate.get("metadata", {}))
        if isinstance(candidate.get("metadata"), dict)
        else {}
    )
    metadata["frontier_refutation_probe"] = copy.deepcopy(probe)
    metadata["pending_refutation_followup"] = str(probe.get("probe_hash", ""))
    candidate["metadata"] = metadata
    mechanism_state = _candidate_mechanism_state(candidate)
    reopened = transition_research_candidate(
        candidate,
        mechanism_ids=list(mechanism_state.get("mechanism_ids", [])),
        accepted_mechanism_ids=list(
            mechanism_state.get("accepted_mechanism_ids", [])
        ),
        rejected_mechanism_ids=list(
            mechanism_state.get("rejected_mechanism_ids", [])
        ),
        pending_mechanism_id="",
        action="awaiting_explorer",
        action_reason=(
            "An independent frontier refutation probe found a blocking result; "
            "Explorer must revise, resolve, or reject the candidate."
            if probe.get("outcome") in {"counterexample_found", "invalid"}
            else "The requested frontier refutation probe completed; Explorer may "
            "continue without repeating it for this frontier."
        ),
        increment_stability=False,
    )
    reopened["status"] = "active"
    artifacts["research_candidates"] = upsert_record(
        artifacts["research_candidates"], reopened
    )
    _checkpoint(paths, artifacts)
    return reopened


def _next_explore_job(candidate: dict[str, Any]) -> dict[str, Any]:
    metadata = (
        candidate.get("metadata")
        if isinstance(candidate.get("metadata"), dict)
        else {}
    )
    control = (
        candidate.get("search_control")
        if isinstance(candidate.get("search_control"), dict)
        else {}
    )
    mechanism_state = _candidate_mechanism_state(candidate)
    next_position = len(mechanism_state.get("accepted_mechanism_ids", [])) + 1
    attempt_prefix = f"::slot-{next_position}::attempt-"
    mechanism_attempt = 1 + sum(
        1
        for item in mechanism_state.get("mechanism_ids", [])
        if attempt_prefix in str(item)
    )
    return {
        "candidate_id": str(candidate.get("id", "")),
        "candidate_index": int(
            metadata.get("candidate_index", _root_candidate_index(str(candidate.get("id", ""))))
            or 1
        ),
        "round_number": int(control.get("round", 0) or 0) + 1,
        "previous": candidate,
        "parent_candidate_ids": [
            str(item) for item in candidate.get("parent_candidate_ids", [])
        ],
        "split_count": int(control.get("split_count", 0) or 0),
        "final_repairs": int(control.get("final_repairs", 0) or 0),
        "mechanism_attempt": mechanism_attempt,
        "coverage_assessment_id": str(
            metadata.get("latest_coverage_assessment_id", "")
        ),
        "expected_action": str(
            (metadata.get("required_frontier_revision") or {}).get(
                "expected_action", ""
            )
        ),
    }


def _joint_explorer_transition_errors(
    candidate: dict[str, Any],
    mechanism: dict[str, Any] | None,
    *,
    previous: dict[str, Any] | None,
    required_action: str = "",
    split_candidates: Any = None,
) -> list[str]:
    errors: list[str] = []
    control = candidate.get("search_control") or {}
    action = str(control.get("action", ""))
    risk = str(control.get("counterexample_risk", "")).strip().lower()
    risk_reason = str(control.get("counterexample_risk_reason", "")).strip()
    previous_probe = _current_frontier_refutation_probe(previous)
    if risk not in {"low", "high"}:
        errors.append("explorer must classify counterexample risk as low or high")
    if not risk_reason:
        errors.append("explorer must explain its counterexample-risk assessment")
    if action == "request_refutation_probe" and risk != "high":
        errors.append("request_refutation_probe requires high counterexample risk")
    if action == "request_refutation_probe" and previous_probe is not None:
        errors.append("current frontier signature already has a refutation probe")
    if (
        risk == "high"
        and previous_probe is None
        and action != "request_refutation_probe"
        and not required_action
    ):
        errors.append(
            "high counterexample risk requires request_refutation_probe"
        )
    if previous_probe is not None and previous_probe.get("outcome") in {
        "counterexample_found",
        "invalid",
    } and action not in {"revise_frontier", "claim_resolved", "reject"}:
        errors.append(
            "a blocking frontier refutation result requires revise_frontier, "
            "claim_resolved, or reject"
        )
    if required_action and action != required_action:
        errors.append(f"explorer must perform required action {required_action!r}")
    proposal_action = action in {"propose_mechanism", "add_mechanism"}
    if proposal_action and not isinstance(mechanism, dict):
        errors.append(f"{action} requires one joint mechanism proposal")
    if not proposal_action and isinstance(mechanism, dict):
        errors.append(f"{action} must not return a joint mechanism proposal")
    if isinstance(mechanism, dict):
        pending_id = str(
            _candidate_mechanism_state(candidate).get(
                "pending_mechanism_id", ""
            )
        )
        if str(mechanism.get("id", "")) != pending_id:
            errors.append("joint mechanism proposal does not match the pending ID")
    split_values = (
        [item for item in split_candidates if isinstance(item, dict)]
        if isinstance(split_candidates, list)
        else []
    )
    if action == "split" and len(split_values) != 2:
        errors.append("split requires exactly two complete child candidates")
    if action != "split" and split_values:
        errors.append("split candidates are only valid for the split action")
    if previous is not None:
        frontier_changed = str(candidate.get("frontier_signature", "")) != str(
            previous.get("frontier_signature", "")
        )
        if action in {"revise_frontier", "harden_frontier"} and not frontier_changed:
            errors.append(f"{action} must materially change frontier semantics")
        elif action not in {"revise_frontier", "harden_frontier"} and frontier_changed:
            errors.append(
                "frontier semantics may change only through revise_frontier or harden_frontier"
            )
    return errors


def _run_joint_explorer_jobs(
    jobs: list[dict[str, Any]],
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    memory: RunMemory,
    blackboard: BranchBlackboard,
    branch_id: str,
    explorer: MechanismFrontierExplorer,
    portfolio: dict[str, Any],
    state: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
) -> None:
    artifact_files = _agent_files(paths)
    memory_files = _memory_files(paths, blackboard, branch_id, args)
    established_sop_capability_ids = [
        str(item.get("id", ""))
        for item in artifacts.get("sop_capabilities", [])
        if item.get("status") == "established"
        and str((item.get("raw_seed_reference") or {}).get("id", ""))
        == str(seed.get("id", ""))
    ]
    latest_sop_coverage = next(
        (
            item
            for item in reversed(artifacts.get("sop_coverage_assessments", []))
            if item.get("status") == "current"
            and str((item.get("raw_seed_reference") or {}).get("id", ""))
            == str(seed.get("id", ""))
        ),
        None,
    )

    def execute(job: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        coverage_assessment = _joint_coverage_assessment_by_id(
            artifacts,
            str(job.get("coverage_assessment_id", "")),
        )
        coverage_token = str(
            (coverage_assessment or {}).get("assessment_hash", "")
        )[:12]
        attempt_file = _joint_attempt_file(
            paths,
            "explore",
            str(job["candidate_id"]),
            (
                f"round-{int(job['round_number']):04d}-"
                f"repair-{int(job['final_repairs']):02d}"
                + (f"-coverage-{coverage_token}" if coverage_token else "")
            ),
        )

        def validation_errors(result: Any) -> list[str]:
            if not isinstance(result, dict):
                return ["explorer response must be an object"]
            result_candidate = result.get("candidate")
            errors = (
                research_candidate_errors(
                    result_candidate,
                    seed=seed,
                    anchor=anchor,
                )
                if isinstance(result_candidate, dict)
                else ["explorer returned no candidate"]
            )
            result_mechanism = result.get("joint_mechanism")
            if isinstance(result_mechanism, dict) and isinstance(
                result_candidate, dict
            ):
                rebound = bind_joint_mechanism_dependencies(
                    result_mechanism,
                    candidate=result_candidate,
                    mechanisms=artifacts["joint_mechanisms"],
                )
                result["joint_mechanism"] = rebound
                result_mechanism = rebound
                errors.extend(
                    joint_mechanism_errors(
                        result_mechanism,
                        seed=seed,
                        anchor=anchor,
                        candidate=result_candidate,
                        mechanisms=artifacts["joint_mechanisms"],
                        coverage_assessment=coverage_assessment,
                    )
                )
                errors.extend(
                    _mechanism_reuse_errors(
                        result_mechanism,
                        seed=seed,
                        candidate=result_candidate,
                        portfolio=portfolio,
                        artifacts=artifacts,
                    )
                )
            if isinstance(result_candidate, dict):
                errors.extend(
                    _joint_explorer_transition_errors(
                        result_candidate,
                        result_mechanism
                        if isinstance(result_mechanism, dict)
                        else None,
                        previous=job.get("previous"),
                        required_action=str(job.get("expected_action", "")),
                        split_candidates=result.get("split_candidates"),
                    )
                )
            return list(dict.fromkeys(errors))

        write_json_file(
            attempt_file.parent / "ready.json",
            {
                "schema_version": "joint_agent_attempt/v1",
                "kind": "explore",
                "candidate_id": str(job["candidate_id"]),
                "round": int(job["round_number"]),
            },
        )
        result = _run_local_contract_validated_call(
            attempt_file=attempt_file,
            stage="joint_frontier_mechanism",
            record_id=str(job["candidate_id"]),
            scope="candidate",
            candidate_id=str(job["candidate_id"]),
            invoke=lambda response_file, contract_retry: explorer.explore(
                seed,
                anchor,
                candidate_id=str(job["candidate_id"]),
                candidate_index=int(job["candidate_index"]),
                round_number=int(job["round_number"]),
                previous=job.get("previous"),
                parent_candidate_ids=list(job.get("parent_candidate_ids", [])),
                split_count=int(job.get("split_count", 0)),
                final_repairs=int(job.get("final_repairs", 0)),
                mechanism_attempt=int(job.get("mechanism_attempt", 1)),
                artifact_files=artifact_files,
                dry_run=bool(args.dry_run),
                source_pack_file=paths["source_pack"],
                max_mechanisms_per_candidate=int(
                    args.max_mechanisms_per_candidate
                ),
                required_action=str(job.get("expected_action", "")),
                coverage_assessment=coverage_assessment,
                portfolio=portfolio,
                required_sop_capability_ids=established_sop_capability_ids,
                sop_coverage_assessment=latest_sop_coverage,
                memory_files=memory_files,
                response_file=response_file,
                contract_retry=contract_retry,
                pipeline_schema_version=str(args._pipeline_schema_version),
            ),
            validate=validation_errors,
            locked_fields={
                "candidate_id": str(job["candidate_id"]),
                "required_action": str(job.get("expected_action", "")),
                "previous_frontier_signature": str(
                    (job.get("previous") or {}).get("frontier_signature", "")
                ),
            },
            **_joint_attempt_context(
                args=args,
                paths=paths,
                role_key="mechanism_frontier_explorer",
                semantic_inputs={
                    "seed": seed,
                    "anchor": anchor,
                    "job": job,
                    "coverage_assessment": coverage_assessment,
                    "portfolio": portfolio,
                    "required_sop_capability_ids": established_sop_capability_ids,
                    "sop_coverage_assessment": latest_sop_coverage,
                    "max_mechanisms_per_candidate": int(
                        args.max_mechanisms_per_candidate
                    ),
                    "source_pack_hash": _attempt_file_hash(paths["source_pack"]),
                    "memory_file_hashes": _attempt_reference_hashes(memory_files),
                },
            ),
        )
        return job, result

    completed = _run_joint_parallel_jobs(
        jobs,
        execute,
        workers=int(args.parallel),
        thread_name="joint-explorer",
    )
    for job, result in sorted(completed, key=lambda item: str(item[0]["candidate_id"])):
        failure = result.get("_agent_contract_failure")
        if isinstance(failure, dict):
            previous = job.get("previous")
            reason = (
                "Explorer output contract failed after bounded repair: "
                + "; ".join(failure.get("validation_errors", []))
            )
            if isinstance(previous, dict):
                _set_candidate_terminal(
                    previous,
                    status="invalidated",
                    reason=reason,
                    artifacts=artifacts,
                )
            else:
                failed_id = str(job.get("candidate_id", ""))
                state["active_candidate_ids"] = [
                    item
                    for item in state.get("active_candidate_ids", [])
                    if str(item) != failed_id
                ]
                state["candidate_ids"] = [
                    item
                    for item in state.get("candidate_ids", [])
                    if str(item) != failed_id
                ]
            _checkpoint(paths, artifacts)
            continue
        candidate = result.get("candidate")
        if not isinstance(candidate, dict):
            raise RuntimeError("joint explorer returned no normalized candidate")
        errors = research_candidate_errors(candidate, seed=seed, anchor=anchor)
        if errors:
            raise RuntimeError(
                f"joint explorer candidate {candidate.get('id', '')!r} is invalid: "
                + "; ".join(errors)
            )
        metadata = (
            dict(candidate.get("metadata", {}))
            if isinstance(candidate.get("metadata"), dict)
            else {}
        )
        metadata["candidate_index"] = int(job["candidate_index"])
        metadata["portfolio_generation"] = int(
            portfolio.get("generation", 0) or 0
        )
        metadata.pop("pending_final_repair", None)
        split_candidates = result.get("split_candidates")
        metadata["pending_split_candidates"] = (
            [dict(item) for item in split_candidates if isinstance(item, dict)]
            if isinstance(split_candidates, list)
            else []
        )
        metadata.pop("pending_refutation_followup", None)
        metadata.pop("pending_counterexample_risk_refresh", None)
        metadata.pop("frontier_refutation_probe", None)
        previous = job.get("previous")
        if isinstance(previous, dict) and str(
            previous.get("frontier_signature", "")
        ) == str(candidate.get("frontier_signature", "")):
            previous_probe = _current_frontier_refutation_probe(previous)
            if previous_probe is not None:
                metadata["frontier_refutation_probe"] = copy.deepcopy(
                    previous_probe
                )
        else:
            metadata.pop("frontier_refutation_probe", None)
        candidate["metadata"] = metadata
        candidate["status"] = "active"
        candidate = refresh_research_candidate_hash(candidate)
        expected_action = str(job.get("expected_action", ""))
        if expected_action and str(
            (candidate.get("search_control") or {}).get("action", "")
        ) != expected_action:
            raise RuntimeError(
                f"candidate {candidate.get('id', '')!r} must perform {expected_action!r}"
            )
        mechanism = result.get("joint_mechanism")
        if isinstance(mechanism, dict):
            reuse_errors = _mechanism_reuse_errors(
                mechanism,
                seed=seed,
                candidate=candidate,
                portfolio=portfolio,
                artifacts=artifacts,
            )
            if reuse_errors:
                raise RuntimeError(
                    "invalid mechanism catalog reuse: " + "; ".join(reuse_errors)
                )
            if int(
                mechanism.get("proposal_index", mechanism.get("chain_position", 0))
                or 0
            ) > int(
                args.max_mechanisms_per_candidate
            ):
                raise RuntimeError("joint mechanism set exceeds configured maximum")
            artifacts["joint_mechanisms"] = upsert_record(
                artifacts["joint_mechanisms"], mechanism
            )
        if isinstance(previous, dict) and str(
            previous.get("frontier_signature", "")
        ) != str(candidate.get("frontier_signature", "")):
            _invalidate_current_joint_coverage_assessments(
                previous,
                artifacts=artifacts,
                all_frontiers=True,
            )
        artifacts["research_candidates"] = upsert_record(
            artifacts["research_candidates"], candidate
        )
        _checkpoint(paths, artifacts)


def _mechanism_reuse_errors(
    mechanism: dict[str, Any],
    *,
    seed: dict[str, Any],
    candidate: dict[str, Any],
    portfolio: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
) -> list[str]:
    metadata = mechanism.get("metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    reference = metadata.get("reuse_core_reference")
    if not isinstance(reference, dict):
        return []
    core_id = str(reference.get("id", ""))
    entry = next(
        (
            item
            for item in artifacts["mechanism_catalog"]
            if str(item.get("id", "")) == core_id
        ),
        None,
    )
    if entry is None:
        return [f"unknown mechanism core {core_id!r}"]
    errors: list[str] = []
    if entry.get("status") in {"challenged", "quarantined"}:
        errors.append("challenged or quarantined mechanism core cannot be reused")
    if str(reference.get("catalog_snapshot_hash", "")) != str(
        portfolio.get("catalog_snapshot_hash", "")
    ):
        errors.append("mechanism reuse references a stale catalog snapshot")
    source_seed_ids = {
        str(item.get("raw_seed_id", ""))
        for item in entry.get("source_instances", [])
        if isinstance(item, dict)
    }
    mode = str(reference.get("mode", ""))
    same_seed = str(seed.get("id", "")) in source_seed_ids
    if mode == "exact" and not same_seed:
        errors.append("cross-seed mechanism reuse must use adaptation mode")
    if mode == "exact":
        frontier = candidate.get("frontier")
        frontier = frontier if isinstance(frontier, dict) else {}
        compatible = any(
            isinstance(item, dict)
            and str(item.get("raw_seed_id", "")) == str(seed.get("id", ""))
            and list(item.get("base_assumption_ids", []))
            == list(frontier.get("base_assumption_ids", []))
            and item.get("formal_context") == frontier.get("formal_context", {})
            for item in entry.get("validation_envelopes", [])
        )
        if not compatible:
            errors.append("exact mechanism reuse is outside its validation envelope")
    return errors


def _run_identity_bound_joint_mechanism_critic(
    *,
    attempt_file: pathlib.Path,
    dependency_receipt_hash: str,
    mechanism: dict[str, Any],
    seed: dict[str, Any],
    anchor: dict[str, Any],
    candidate: dict[str, Any],
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    artifact_files: dict[str, pathlib.Path],
    memory_files: dict[str, pathlib.Path],
) -> dict[str, Any]:
    critic_profile = _joint_mechanism_critic_profile(mechanism)
    strict_research_audits = not _uses_partial_support_policy(args)
    identity = _joint_attempt_identity(
        stage="joint_mechanism",
        record_id=str(mechanism.get("id", "")),
        locked_fields={
            "mechanism_revision_hash": str(
                mechanism.get("joint_mechanism_revision_hash", "")
            ),
            "dependency_receipt_hash": dependency_receipt_hash,
        },
        **_joint_attempt_context(
            args=args,
            paths=paths,
            role_key="joint_mechanism_critic",
            semantic_inputs={
                "seed": seed,
                "anchor": anchor,
                "candidate": candidate,
                "mechanism": mechanism,
                "dependency_receipt_hash": dependency_receipt_hash,
                "profile": critic_profile,
                "strict_research_audits": strict_research_audits,
                "source_pack_hash": _attempt_file_hash(paths["source_pack"]),
                "memory_file_hashes": _attempt_reference_hashes(memory_files),
            },
        ),
    )
    _prepare_joint_attempt_identity(attempt_file, identity)
    if attempt_file.exists():
        try:
            stored = read_json_file(attempt_file)
        except (OSError, ValueError, json.JSONDecodeError):
            attempt_file.unlink(missing_ok=True)
        else:
            stored_errors = _cached_joint_mechanism_decision_errors(
                stored,
                mechanism=mechanism,
                seed=seed,
                anchor=anchor,
                candidate=candidate,
                dry_run=bool(args.dry_run),
                strict_research_audits=strict_research_audits,
            )
            if not stored_errors:
                return stored
            attempt_file.unlink(missing_ok=True)
    decision = review_joint_mechanism(
        mechanism,
        seed=seed,
        anchor=anchor,
        candidate=candidate,
        dry_run=bool(args.dry_run),
        source_pack_file=paths["source_pack"],
        artifact_files=artifact_files,
        memory_files=memory_files,
        profile=critic_profile,
        strict_research_audits=strict_research_audits,
        response_file=attempt_file.parent / "response-attempt-01.json",
    )
    write_json_file(attempt_file, decision)
    return decision


def _run_joint_mechanism_critic_jobs(
    jobs: list[tuple[dict[str, Any], dict[str, Any]]],
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    memory: RunMemory,
    blackboard: BranchBlackboard,
    branch_id: str,
    artifacts: dict[str, list[dict[str, Any]]],
) -> None:
    rebound_jobs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for candidate, mechanism in jobs:
        rebound = bind_joint_mechanism_dependencies(
            mechanism,
            candidate=candidate,
            mechanisms=artifacts["joint_mechanisms"],
        )
        artifacts["joint_mechanisms"] = upsert_record(
            artifacts["joint_mechanisms"], rebound
        )
        rebound_jobs.append((candidate, rebound))
    jobs = rebound_jobs
    _checkpoint(paths, artifacts)
    artifact_files = _agent_files(paths)
    memory_files = _memory_files(paths, blackboard, branch_id, args)

    def execute(
        job: tuple[dict[str, Any], dict[str, Any]],
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        candidate, mechanism = job
        mechanism = bind_joint_mechanism_dependencies(
            mechanism,
            candidate=candidate,
            mechanisms=artifacts["joint_mechanisms"],
        )
        dependency_errors = _mechanism_dependency_errors(
            mechanism,
            candidate=candidate,
            anchor=anchor,
            artifacts=artifacts,
        )
        if dependency_errors:
            return candidate, mechanism, {
                "decision": "reject_to_memory",
                "stage": "joint_mechanism",
                "record_id": str(mechanism.get("id", "")),
                "input_revision_hash": _record_revision_hash(mechanism),
                "attempt": 1,
                "target_stage": "",
                "target_mechanism_ids": [],
                "preserve_mechanism_ids": [],
                "repair_instructions": [],
                "blocking_findings": [
                    {
                        "kind": "mechanism_dependency_contract",
                        "finding": error,
                    }
                    for error in dependency_errors
                ],
                "warnings_to_carry": [],
                "promote_rationale": "",
                "decision_reason": (
                    "Mechanism dependency contract is not closed: "
                    + "; ".join(dependency_errors)
                ),
                "strongest_objection": dependency_errors[0],
            }
        dependency_receipt_hash = canonical_hash(
            [
                str(
                    (
                        _current_mechanism_receipt(
                            str(dependency_id),
                            candidate=candidate,
                            artifacts=artifacts,
                        )
                        or {}
                    ).get("receipt_hash", "")
                )
                for dependency_id in mechanism.get(
                    "depends_on_mechanism_ids", []
                )
            ]
        )
        attempt_file = _joint_attempt_file(
            paths,
            "mechanism-critic",
            str(mechanism.get("id", "")),
            (
                f"revision-{int(mechanism.get('revision', 0) or 0):04d}-"
                f"{mechanism.get('joint_mechanism_revision_hash', '')}-"
                f"deps-{dependency_receipt_hash}"
            ),
        )
        decision = _run_identity_bound_joint_mechanism_critic(
            attempt_file=attempt_file,
            dependency_receipt_hash=dependency_receipt_hash,
            mechanism=mechanism,
            seed=seed,
            anchor=anchor,
            candidate=candidate,
            args=args,
            paths=paths,
            artifact_files=artifact_files,
            memory_files=memory_files,
        )
        return candidate, mechanism, decision

    completed = _run_joint_parallel_jobs(
        jobs,
        execute,
        workers=int(args.parallel),
        thread_name="joint-mechanism-critic",
    )
    for candidate, mechanism, raw_decision in sorted(
        completed, key=lambda item: str(item[1].get("id", ""))
    ):
        review_attempt = (
            int(
                (mechanism.get("metadata") or {}).get(
                    "critic_repair_count", 0
                )
                or 0
            )
            + 1
        )
        decision = _bind_joint_mechanism_critic_decision(
            raw_decision,
            mechanism,
            attempt=review_attempt,
        )
        _record_decision(
            decision,
            mechanism,
            artifacts,
            paths,
            memory,
            blackboard,
            branch_id,
        )
        action = str(decision.get("decision", "reject_to_memory"))
        if action == "promote":
            mechanism["status"] = "accepted"
            artifacts["joint_mechanisms"] = upsert_record(
                artifacts["joint_mechanisms"], mechanism
            )
            dependency_receipts = [
                _current_mechanism_receipt(
                    dependency_id,
                    candidate=candidate,
                    artifacts=artifacts,
                )
                for dependency_id in mechanism.get("depends_on_mechanism_ids", [])
            ]
            dependency_receipt_ids = [
                str(item.get("id", ""))
                for item in dependency_receipts
                if isinstance(item, dict)
            ]
            receipt = build_mechanism_acceptance_receipt(
                mechanism,
                candidate=candidate,
                anchor=anchor,
                critic_decision=decision,
                dependency_receipt_ids=dependency_receipt_ids,
                validation_mode="dry_run" if args.dry_run else "live",
            )
            receipt_errors = mechanism_acceptance_receipt_errors(
                receipt,
                mechanism=mechanism,
                candidate=candidate,
                anchor=anchor,
                critic_decision=decision,
                dependency_receipt_ids=dependency_receipt_ids,
            )
            if receipt_errors:
                raise RuntimeError("mechanism receipt construction failed: " + "; ".join(receipt_errors))
            artifacts["mechanism_acceptance_receipts"] = upsert_record(
                artifacts["mechanism_acceptance_receipts"], receipt
            )
            candidate = _advance_candidate_after_mechanism_acceptance(
                candidate,
                mechanism=mechanism,
                artifacts=artifacts,
            )
        elif action == "repair":
            metadata = dict(mechanism.get("metadata", {}))
            repair_count = int(metadata.get("critic_repair_count", 0) or 0)
            critic_contract_repair = bool(raw_decision.get("format_error"))
            if critic_contract_repair or repair_count < int(args.max_mechanism_repairs):
                metadata["pending_critic_repair"] = {
                    "decision_hash": canonical_hash(decision),
                    "decision_reason": str(decision.get("decision_reason", "")),
                    "critic_output_contract_only": critic_contract_repair,
                }
                mechanism["metadata"] = metadata
                mechanism["status"] = "repairing"
                artifacts["joint_mechanisms"] = upsert_record(
                    artifacts["joint_mechanisms"], mechanism
                )
            else:
                candidate = _reject_pending_joint_mechanism(
                    candidate,
                    mechanism=mechanism,
                    artifacts=artifacts,
                    reason="mechanism repair budget exhausted",
                )
        elif action == "revise_frontier":
            candidate = _reject_pending_joint_mechanism(
                candidate,
                mechanism=mechanism,
                artifacts=artifacts,
                reason="Mechanism Critic requires a frontier revision",
            )
            metadata = dict(candidate.get("metadata", {}))
            metadata["required_frontier_revision"] = {
                "expected_action": "revise_frontier",
                "decision_hash": canonical_hash(decision),
            }
            candidate["metadata"] = metadata
        elif action == "claim_resolved":
            _record_resolution_candidate(
                candidate,
                reason=str(decision.get("strongest_objection", "")),
                artifacts=artifacts,
            )
        else:
            candidate = _reject_pending_joint_mechanism(
                candidate,
                mechanism=mechanism,
                artifacts=artifacts,
                reason=str(
                    decision.get("strongest_objection")
                    or decision.get("decision_reason")
                    or "Mechanism Critic rejected proposal"
                ),
            )
        artifacts["research_candidates"] = upsert_record(
            artifacts["research_candidates"], candidate
        )
        _checkpoint(paths, artifacts)


def _bind_joint_mechanism_critic_decision(
    raw_decision: dict[str, Any],
    mechanism: dict[str, Any],
    *,
    attempt: int,
) -> dict[str, Any]:
    """Bind a critic decision and keep transport failures repair-only."""
    decision = _bind_decision(raw_decision, mechanism, attempt=attempt)
    if not raw_decision.get("format_error"):
        return decision
    schema_errors = [
        str(item).strip()
        for item in raw_decision.get("schema_errors", [])
        if str(item).strip()
    ]
    decision["decision"] = "repair"
    decision["repair_instructions"] = list(
        dict.fromkeys(
            [
                *[
                    f"Correct the Critic response contract: {error}"
                    for error in schema_errors
                ],
                "Preserve the reviewed mechanism and re-run its mathematical Critic.",
            ]
        )
    )
    decision["decision_reason"] = (
        "Mechanism Critic output contract failed after bounded format repair; "
        "the mechanism is preserved for repair and re-review."
    )
    decision["strongest_objection"] = str(
        raw_decision.get("strongest_objection")
        or "Mechanism Critic did not return a valid revision-bound decision."
    )
    return decision


def _joint_mechanism_critic_profile(mechanism: dict[str, Any]) -> str:
    repair_count = int(
        (mechanism.get("metadata") or {}).get("critic_repair_count", 0) or 0
    )
    return "strong_xhigh" if repair_count >= 1 else "strong_high"


def _cached_joint_mechanism_decision_errors(
    stored: Any,
    *,
    mechanism: dict[str, Any],
    seed: dict[str, Any],
    anchor: dict[str, Any],
    candidate: dict[str, Any],
    dry_run: bool,
    strict_research_audits: bool,
) -> list[str]:
    if not isinstance(stored, dict):
        return ["cached joint mechanism decision must be an object"]
    if not dry_run:
        return decision_schema_errors(
            stored,
            "joint_mechanism",
            mechanism,
            strict_joint_mechanism_audits=strict_research_audits,
        )

    contract_errors = joint_mechanism_errors(
        mechanism,
        seed=seed,
        anchor=anchor,
        candidate=candidate,
    )
    if contract_errors:
        decision = "repair"
        repair_instructions = contract_errors
        strongest_objection = contract_errors[0]
        promote_rationale = ""
    else:
        decision = "promote"
        repair_instructions = []
        strongest_objection = ""
        promote_rationale = "Dry-run joint mechanism contract passed."
    expected = {
        "decision": decision,
        "stage": "joint_mechanism",
        "record_id": str(mechanism.get("id", "")),
        "input_revision_hash": _record_revision_hash(mechanism),
        "attempt": 1,
        "target_stage": "",
        "target_mechanism_ids": [],
        "preserve_mechanism_ids": [],
        "repair_instructions": repair_instructions,
        "blocking_findings": [],
        "warnings_to_carry": [],
        "promote_rationale": promote_rationale,
        "decision_reason": promote_rationale or strongest_objection,
        "strongest_objection": strongest_objection,
        "support_requests": [],
        "missing_capabilities": [],
    }
    if stored != expected:
        return ["cached dry-run joint mechanism decision is stale or malformed"]
    return []


def _run_joint_coverage_jobs(
    candidates: list[dict[str, Any]],
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    memory: RunMemory,
    blackboard: BranchBlackboard,
    branch_id: str,
    coverage_judge: JointMechanismCoverageJudge,
    state: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
) -> None:
    del state  # Candidate-local assessments are persisted in the shared artifact set.
    artifact_files = _agent_files(paths)
    memory_files = _memory_files(paths, blackboard, branch_id, args)

    def execute(
        candidate: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        mechanisms = _accepted_joint_mechanisms(candidate, artifacts=artifacts)
        prior = [
            item
            for item in artifacts.get("joint_coverage_assessments", [])
            if str((item.get("candidate_reference") or {}).get("id", ""))
            == str(candidate.get("id", ""))
            and str(item.get("frontier_signature", ""))
            == str(candidate.get("frontier_signature", ""))
        ]
        attempt = len(prior) + 1
        if attempt > max(1, int(args.max_coverage_reviews)):
            return candidate, {
                "decision": "reject",
                "decision_reason": "joint coverage review budget exhausted",
                "strongest_objection": "joint coverage review budget exhausted",
                "_budget_exhausted": True,
            }
        attempt_file = _joint_attempt_file(
            paths,
            "coverage",
            str(candidate.get("id", "")),
            f"{candidate.get('candidate_revision_hash', '')}-attempt-{attempt:02d}",
        )
        write_json_file(
            attempt_file.parent / "ready.json",
            {
                "schema_version": "joint_agent_attempt/v1",
                "kind": "coverage",
                "candidate_id": str(candidate.get("id", "")),
                "candidate_revision_hash": str(
                    candidate.get("candidate_revision_hash", "")
                ),
                "attempt": attempt,
            },
        )
        def invoke(
            response_file: pathlib.Path,
            contract_retry: dict[str, Any] | None,
        ) -> dict[str, Any]:
            assessment = coverage_judge.judge(
                seed,
                anchor,
                candidate,
                mechanisms,
                attempt=attempt,
                artifact_files=artifact_files,
                dry_run=bool(args.dry_run),
                source_pack_file=paths["source_pack"],
                memory_files=memory_files,
                response_file=response_file,
                contract_retry=contract_retry,
                pipeline_schema_version=str(args._pipeline_schema_version),
            )
            assessment["status"] = "current"
            return assessment

        assessment = _run_local_contract_validated_call(
            attempt_file=attempt_file,
            stage="joint_mechanism_coverage",
            record_id=str(candidate.get("id", "")),
            scope="candidate",
            candidate_id=str(candidate.get("id", "")),
            invoke=invoke,
            validate=lambda value: (
                joint_coverage_assessment_errors(
                    value,
                    candidate=candidate,
                    mechanisms=mechanisms,
                )
                if isinstance(value, dict)
                else ["coverage response must be an object"]
            ),
            locked_fields={
                "candidate_revision_hash": str(
                    candidate.get("candidate_revision_hash", "")
                ),
                "accepted_mechanism_ids": list(
                    _candidate_mechanism_state(candidate).get(
                        "accepted_mechanism_ids", []
                    )
                ),
            },
            **_joint_attempt_context(
                args=args,
                paths=paths,
                role_key="joint_mechanism_coverage_judge",
                semantic_inputs={
                    "seed": seed,
                    "anchor": anchor,
                    "candidate": candidate,
                    "mechanisms": mechanisms,
                    "attempt": attempt,
                    "source_pack_hash": _attempt_file_hash(paths["source_pack"]),
                    "memory_file_hashes": _attempt_reference_hashes(memory_files),
                },
            ),
        )
        return candidate, assessment

    completed = _run_joint_parallel_jobs(
        candidates,
        execute,
        workers=int(args.parallel),
        thread_name="joint-coverage",
    )
    for candidate, assessment in sorted(
        completed, key=lambda item: str(item[0].get("id", ""))
    ):
        failure = assessment.get("_agent_contract_failure")
        if isinstance(failure, dict):
            _set_candidate_terminal(
                candidate,
                status="invalidated",
                reason=(
                    "Coverage output contract failed after bounded repair: "
                    + "; ".join(failure.get("validation_errors", []))
                ),
                artifacts=artifacts,
            )
            _checkpoint(paths, artifacts)
            continue
        if not assessment.get("_budget_exhausted"):
            for previous in artifacts["joint_coverage_assessments"]:
                if (
                    previous.get("status") == "current"
                    and str(
                        (previous.get("candidate_reference") or {}).get("id", "")
                    )
                    == str(candidate.get("id", ""))
                    and str(previous.get("frontier_signature", ""))
                    == str(candidate.get("frontier_signature", ""))
                    and str(previous.get("id", ""))
                    != str(assessment.get("id", ""))
                ):
                    previous["status"] = "invalidated"
            artifacts["joint_coverage_assessments"] = upsert_record(
                artifacts["joint_coverage_assessments"], assessment
            )
        decision = str(assessment.get("decision", "reject"))
        if decision == "substantive_partial":
            errors = _joint_support_composition_errors(
                assessment,
                candidate=candidate,
                artifacts=artifacts,
                anchor=anchor,
            )
            if errors:
                _set_candidate_terminal(
                    candidate,
                    status="rejected",
                    reason="mechanism support composition is invalid: " + "; ".join(errors),
                    artifacts=artifacts,
                )
            else:
                candidate["status"] = "emit_ready"
                artifacts["research_candidates"] = upsert_record(
                    artifacts["research_candidates"], candidate
                )
        elif decision == "insufficient_support":
            if len(_candidate_accepted_mechanism_ids(candidate)) >= int(
                args.max_mechanisms_per_candidate
            ):
                _set_candidate_terminal(
                    candidate,
                    status="budget_exhausted",
                    reason="substantive support requires another mechanism but the mechanism budget is exhausted",
                    artifacts=artifacts,
                )
            else:
                metadata = dict(candidate.get("metadata", {}))
                metadata["latest_coverage_assessment_id"] = str(
                    assessment.get("id", "")
                )
                candidate["metadata"] = metadata
                mechanism_state = _candidate_mechanism_state(candidate)
                candidate = transition_research_candidate(
                    candidate,
                    mechanism_ids=list(mechanism_state.get("mechanism_ids", [])),
                    accepted_mechanism_ids=list(
                        mechanism_state.get("accepted_mechanism_ids", [])
                    ),
                    rejected_mechanism_ids=list(
                        mechanism_state.get("rejected_mechanism_ids", [])
                    ),
                    pending_mechanism_id="",
                    action="awaiting_explorer",
                    action_reason=str(
                        assessment.get("decision_reason")
                        or "Coverage review identified one additional supporting ingredient."
                    ),
                    increment_stability=False,
                )
                artifacts["research_candidates"] = upsert_record(
                    artifacts["research_candidates"], candidate
                )
        elif decision == "full_coverage":
            control = dict(candidate.get("search_control", {}))
            hardening_count = int(control.get("coverage_hardening_count", 0) or 0)
            if hardening_count >= 1:
                _record_resolution_candidate(
                    candidate,
                    reason=(
                        "Accepted mechanisms fully cover the candidate after its "
                        "one coverage-hardening opportunity."
                    ),
                    artifacts=artifacts,
                )
            else:
                control["coverage_hardening_count"] = hardening_count + 1
                candidate["search_control"] = control
                metadata = dict(candidate.get("metadata", {}))
                metadata["latest_coverage_assessment_id"] = str(
                    assessment.get("id", "")
                )
                metadata["required_frontier_revision"] = {
                    "expected_action": "harden_frontier",
                    "assessment_hash": str(assessment.get("assessment_hash", "")),
                    "reason": "mechanism_full_coverage",
                }
                candidate["metadata"] = metadata
                mechanism_state = _candidate_mechanism_state(candidate)
                candidate = transition_research_candidate(
                    candidate,
                    mechanism_ids=list(mechanism_state.get("mechanism_ids", [])),
                    accepted_mechanism_ids=list(
                        mechanism_state.get("accepted_mechanism_ids", [])
                    ),
                    rejected_mechanism_ids=list(
                        mechanism_state.get("rejected_mechanism_ids", [])
                    ),
                    pending_mechanism_id="",
                    action="awaiting_explorer",
                    action_reason=(
                        "Mechanisms fully cover the target; strengthen the candidate "
                        "while preserving a bounded mathematical core."
                    ),
                    increment_stability=False,
                )
                artifacts["research_candidates"] = upsert_record(
                    artifacts["research_candidates"], candidate
                )
        elif decision in {"revise_frontier", "split"}:
            expected_action = "split" if decision == "split" else "revise_frontier"
            metadata = dict(candidate.get("metadata", {}))
            metadata["latest_coverage_assessment_id"] = str(
                assessment.get("id", "")
            )
            metadata["required_frontier_revision"] = {
                "expected_action": expected_action,
                "assessment_hash": str(assessment.get("assessment_hash", "")),
            }
            candidate["metadata"] = metadata
            mechanism_state = _candidate_mechanism_state(candidate)
            candidate = transition_research_candidate(
                candidate,
                mechanism_ids=list(mechanism_state.get("mechanism_ids", [])),
                accepted_mechanism_ids=list(
                    mechanism_state.get("accepted_mechanism_ids", [])
                ),
                rejected_mechanism_ids=list(
                    mechanism_state.get("rejected_mechanism_ids", [])
                ),
                pending_mechanism_id="",
                action="awaiting_explorer",
                action_reason=str(
                    assessment.get("decision_reason")
                    or f"Coverage review requires {expected_action}."
                ),
                increment_stability=False,
            )
            artifacts["research_candidates"] = upsert_record(
                artifacts["research_candidates"], candidate
            )
        elif decision == "resolution_candidate":
            _record_resolution_candidate(
                candidate,
                reason=str(
                    assessment.get("decision_reason")
                    or assessment.get("strongest_objection", "")
                ),
                artifacts=artifacts,
            )
        else:
            _set_candidate_terminal(
                candidate,
                status="budget_exhausted"
                if assessment.get("_budget_exhausted")
                else "rejected",
                reason=str(
                    assessment.get("decision_reason")
                    or assessment.get("strongest_objection")
                    or "joint coverage review rejected the candidate"
                ),
                artifacts=artifacts,
            )
        _checkpoint(paths, artifacts)


def _accepted_joint_mechanisms(
    candidate: dict[str, Any],
    *,
    artifacts: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    accepted_ids = _candidate_accepted_mechanism_ids(candidate)
    by_id = {
        str(item.get("id", "")): item
        for item in artifacts.get("joint_mechanisms", [])
        if isinstance(item, dict)
    }
    return [by_id[item_id] for item_id in accepted_ids if item_id in by_id]


def _coverage_selected_joint_mechanisms(
    candidate: dict[str, Any],
    *,
    artifacts: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    assessment = _latest_joint_coverage_assessment(
        candidate, artifacts, decision="substantive_partial"
    )
    if assessment is None:
        return _accepted_joint_mechanisms(candidate, artifacts=artifacts)
    selected = {
        str(item) for item in assessment.get("selected_mechanism_ids", [])
    }
    return [
        item
        for item in _accepted_joint_mechanisms(candidate, artifacts=artifacts)
        if str(item.get("id", "")) in selected
    ]


def _joint_support_composition_errors(
    assessment: dict[str, Any],
    *,
    candidate: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
    anchor: dict[str, Any],
) -> list[str]:
    errors: list[str] = []
    accepted = set(_candidate_accepted_mechanism_ids(candidate))
    selected = [str(item) for item in assessment.get("selected_mechanism_ids", [])]
    primary_id = str(assessment.get("primary_mechanism_id", ""))
    if not selected:
        errors.append("substantive support requires selected mechanisms")
    if len(selected) != len(set(selected)):
        errors.append("coverage selected mechanism IDs must be unique")
    unknown = set(selected) - accepted
    if unknown:
        errors.append(f"coverage selected unaccepted mechanisms {sorted(unknown)!r}")
    if primary_id not in set(selected):
        errors.append("coverage primary mechanism must be selected")
    if assessment.get("decision") != "substantive_partial":
        errors.append("support composition requires substantive_partial assessment")
    if assessment.get("unresolved_cores") != (candidate.get("frontier") or {}).get(
        "unresolved_cores"
    ):
        errors.append("support composition unresolved cores are stale")
    step_ids = [
        str(item.get("mechanism_id", ""))
        for item in assessment.get("composition_steps", [])
        if isinstance(item, dict)
    ]
    if len(step_ids) != len(selected) or set(step_ids) != set(selected):
        errors.append("coverage composition steps must cover selected mechanisms exactly once")
    by_id = {
        str(item.get("id", "")): item
        for item in _accepted_joint_mechanisms(candidate, artifacts=artifacts)
    }
    available: set[str] = set()
    for mechanism_id in step_ids:
        mechanism = by_id.get(mechanism_id)
        if mechanism is None:
            continue
        dependencies = {
            str(item)
            for item in mechanism.get("depends_on_mechanism_ids", [])
            if str(item)
        }
        unavailable = dependencies - available
        if unavailable:
            errors.append(
                f"coverage mechanism {mechanism_id!r} precedes dependencies {sorted(unavailable)!r}"
            )
        available.add(mechanism_id)
    errors.extend(
        _candidate_receipt_errors(candidate, anchor=anchor, artifacts=artifacts)
    )
    return list(dict.fromkeys(errors))


def _run_joint_mechanism_repair_jobs(
    jobs: list[tuple[dict[str, Any], dict[str, Any]]],
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    memory: RunMemory,
    blackboard: BranchBlackboard,
    branch_id: str,
    explorer: MechanismFrontierExplorer,
    artifacts: dict[str, list[dict[str, Any]]],
) -> None:
    rebound_jobs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for candidate, mechanism in jobs:
        rebound = bind_joint_mechanism_dependencies(
            mechanism,
            candidate=candidate,
            mechanisms=artifacts["joint_mechanisms"],
        )
        artifacts["joint_mechanisms"] = upsert_record(
            artifacts["joint_mechanisms"], rebound
        )
        rebound_jobs.append((candidate, rebound))
    jobs = rebound_jobs
    _checkpoint(paths, artifacts)
    artifact_files = _agent_files(paths)
    memory_files = _memory_files(paths, blackboard, branch_id, args)

    def execute(
        job: tuple[dict[str, Any], dict[str, Any]],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        candidate, mechanism = job
        dependency_receipt_hash = canonical_hash(
            [
                str(
                    (
                        _current_mechanism_receipt(
                            str(dependency_id),
                            candidate=candidate,
                            artifacts=artifacts,
                        )
                        or {}
                    ).get("receipt_hash", "")
                )
                for dependency_id in mechanism.get(
                    "depends_on_mechanism_ids", []
                )
            ]
        )
        attempt_file = _joint_attempt_file(
            paths,
            "mechanism-repair",
            str(mechanism.get("id", "")),
            (
                f"revision-{int(mechanism.get('revision', 0) or 0):04d}-"
                f"{mechanism.get('joint_mechanism_revision_hash', '')}-"
                f"deps-{dependency_receipt_hash}"
            ),
        )
        def validation_errors(repaired: Any) -> list[str]:
            if not isinstance(repaired, dict):
                return ["mechanism repair response must be an object"]
            rebound = bind_joint_mechanism_dependencies(
                repaired,
                candidate=candidate,
                mechanisms=artifacts["joint_mechanisms"],
            )
            repaired.clear()
            repaired.update(rebound)
            return _cached_joint_mechanism_repair_errors(
                repaired,
                mechanism=mechanism,
                seed=seed,
                anchor=anchor,
                candidate=candidate,
                mechanisms=artifacts["joint_mechanisms"],
            )

        repaired = _run_local_contract_validated_call(
            attempt_file=attempt_file,
            stage="joint_mechanism_repair",
            record_id=str(mechanism.get("id", "")),
            scope="mechanism",
            candidate_id=str(candidate.get("id", "")),
            mechanism_id=str(mechanism.get("id", "")),
            invoke=lambda response_file, contract_retry: explorer.repair_mechanism(
                mechanism,
                seed=seed,
                anchor=anchor,
                candidate=candidate,
                artifact_files=artifact_files,
                dry_run=bool(args.dry_run),
                source_pack_file=paths["source_pack"],
                memory_files=memory_files,
                response_file=response_file,
                contract_retry=contract_retry,
            ),
            validate=validation_errors,
            locked_fields={
                "mechanism_id": str(mechanism.get("id", "")),
                "mechanism_revision_hash": str(
                    mechanism.get("joint_mechanism_revision_hash", "")
                ),
                "output_capability_signature_hashes": [
                    str(item.get("signature_hash", ""))
                    for item in (mechanism.get("interface") or {}).get(
                        "provides", []
                    )
                    if isinstance(item, dict)
                ],
                "dependency_bindings_hash": canonical_runtime_hash(
                    mechanism.get("dependency_bindings", [])
                ),
            },
            **_joint_attempt_context(
                args=args,
                paths=paths,
                role_key="mechanism_frontier_explorer",
                semantic_inputs={
                    "operation": "repair_mechanism",
                    "mechanism": mechanism,
                    "seed": seed,
                    "anchor": anchor,
                    "candidate": candidate,
                    "dependency_receipt_hash": dependency_receipt_hash,
                    "source_pack_hash": _attempt_file_hash(paths["source_pack"]),
                    "memory_file_hashes": _attempt_reference_hashes(memory_files),
                },
            ),
        )
        if "_agent_contract_failure" in repaired:
            repaired["id"] = str(mechanism.get("id", ""))
        return candidate, repaired

    completed = _run_joint_parallel_jobs(
        jobs,
        execute,
        workers=int(args.parallel),
        thread_name="joint-mechanism-repair",
    )
    for candidate, repaired in sorted(
        completed, key=lambda item: str(item[1].get("id", ""))
    ):
        failure = repaired.get("_agent_contract_failure")
        if isinstance(failure, dict):
            mechanism = _latest_joint_mechanism(
                artifacts["joint_mechanisms"], str(repaired.get("id", ""))
            )
            if mechanism is None:
                raise RuntimeError(
                    "candidate-local mechanism repair failure lost its mechanism"
                )
            candidate = _reject_pending_joint_mechanism(
                candidate,
                mechanism=mechanism,
                artifacts=artifacts,
                reason=(
                    "Mechanism repair output contract failed after bounded repair: "
                    + "; ".join(failure.get("validation_errors", []))
                ),
            )
            artifacts["research_candidates"] = upsert_record(
                artifacts["research_candidates"], candidate
            )
            _checkpoint(paths, artifacts)
            continue
        previous = _latest_joint_mechanism(
            artifacts["joint_mechanisms"], str(repaired.get("id", ""))
        )
        metadata = dict(repaired.get("metadata", {}))
        previous_metadata = dict((previous or {}).get("metadata") or {})
        previous_count = int(previous_metadata.get("critic_repair_count", 0) or 0)
        pending_repair = previous_metadata.get("pending_critic_repair") or {}
        contract_only = bool(
            isinstance(pending_repair, dict)
            and pending_repair.get("critic_output_contract_only")
        )
        metadata["critic_repair_count"] = previous_count + (0 if contract_only else 1)
        if contract_only:
            metadata["critic_contract_repair_count"] = (
                int(previous_metadata.get("critic_contract_repair_count", 0) or 0) + 1
            )
        metadata.pop("pending_critic_repair", None)
        repaired["metadata"] = metadata
        repaired["status"] = "proposed"
        artifacts["joint_mechanisms"] = upsert_record(
            artifacts["joint_mechanisms"], repaired
        )
        _checkpoint(paths, artifacts)


def _cached_joint_mechanism_repair_errors(
    stored: Any,
    *,
    mechanism: dict[str, Any],
    seed: dict[str, Any],
    anchor: dict[str, Any],
    candidate: dict[str, Any],
    mechanisms: list[dict[str, Any]],
) -> list[str]:
    if not isinstance(stored, dict):
        return ["cached joint mechanism repair must be an object"]
    errors = joint_mechanism_errors(
        stored,
        seed=seed,
        anchor=anchor,
        candidate=candidate,
        mechanisms=mechanisms,
    )
    errors.extend(
        joint_mechanism_repair_invariant_errors(stored, previous=mechanism)
    )
    if str(stored.get("id", "")) != str(mechanism.get("id", "")):
        errors.append("cached joint mechanism repair references the wrong mechanism")
    try:
        expected_revision = int(mechanism.get("revision", 0) or 0) + 1
        if int(stored.get("revision", 0) or 0) != expected_revision:
            errors.append("cached joint mechanism repair revision is stale")
    except (TypeError, ValueError):
        errors.append("cached joint mechanism repair revision is invalid")
    for field in ("proposal_index", "role", "coverage_assessment_reference", "metadata"):
        if stored.get(field) != mechanism.get(field):
            errors.append(f"cached joint mechanism repair {field} is stale")
    if stored.get("status") != "repairing":
        errors.append("cached joint mechanism repair status must be repairing")
    return list(dict.fromkeys(errors))


def _latest_joint_mechanism(
    mechanisms: list[dict[str, Any]], mechanism_id: str
) -> dict[str, Any] | None:
    return next(
        (
            item
            for item in reversed(mechanisms)
            if str(item.get("id", "")) == str(mechanism_id)
        ),
        None,
    )


def _current_mechanism_receipt(
    mechanism_id: str,
    *,
    candidate: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, Any] | None:
    mechanism = _latest_joint_mechanism(
        artifacts["joint_mechanisms"], mechanism_id
    )
    if mechanism is None:
        return None
    return next(
        (
            item
            for item in reversed(artifacts["mechanism_acceptance_receipts"])
            if item.get("status") == "current"
            and str(item.get("candidate_id", ""))
            == str(candidate.get("id", ""))
            and str((item.get("mechanism_reference") or {}).get("id", ""))
            == mechanism_id
            and str((item.get("mechanism_reference") or {}).get("revision_hash", ""))
            == str(mechanism.get("joint_mechanism_revision_hash", ""))
            and str(item.get("frontier_signature", ""))
            == str(candidate.get("frontier_signature", ""))
        ),
        None,
    )


def _mechanism_dependency_errors(
    mechanism: dict[str, Any],
    *,
    candidate: dict[str, Any],
    anchor: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
) -> list[str]:
    errors = joint_mechanism_errors(
        mechanism,
        anchor=anchor,
        candidate=candidate,
        mechanisms=artifacts["joint_mechanisms"],
    )
    errors.extend(
        joint_mechanism_dependency_errors(
            mechanism,
            candidate=candidate,
            mechanisms=artifacts["joint_mechanisms"],
            require_all=True,
        )
    )
    accepted_ids = set(_candidate_accepted_mechanism_ids(candidate))
    dependencies = [
        str(item) for item in mechanism.get("depends_on_mechanism_ids", [])
    ]
    expected_position = len(accepted_ids) + 1
    try:
        actual_position = int(
            mechanism.get("proposal_index", mechanism.get("chain_position", 0))
            or 0
        )
    except (TypeError, ValueError):
        actual_position = 0
    if actual_position != expected_position:
        errors.append(
            f"mechanism proposal index must be {expected_position} for the current candidate"
        )
    unknown = set(dependencies) - accepted_ids
    if unknown:
        errors.append(
            f"mechanism depends on unaccepted mechanisms {sorted(unknown)!r}"
        )
    for dependency_id in dependencies:
        if _current_mechanism_receipt(
            dependency_id, candidate=candidate, artifacts=artifacts
        ) is None:
            errors.append(
                f"mechanism dependency {dependency_id!r} has no current acceptance receipt"
            )
    return list(dict.fromkeys(errors))


def _candidate_receipt_errors(
    candidate: dict[str, Any],
    *,
    anchor: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
) -> list[str]:
    errors: list[str] = []
    accepted_ids = _candidate_accepted_mechanism_ids(candidate)
    for mechanism_id in accepted_ids:
        mechanism = _latest_joint_mechanism(
            artifacts["joint_mechanisms"], mechanism_id
        )
        receipt = _current_mechanism_receipt(
            mechanism_id, candidate=candidate, artifacts=artifacts
        )
        if mechanism is None or mechanism.get("status") != "accepted":
            errors.append(f"accepted mechanism {mechanism_id!r} is not current")
            continue
        if receipt is None:
            errors.append(
                f"accepted mechanism {mechanism_id!r} has no current receipt"
            )
            continue
        dependency_receipt_ids = [
            str(
                (_current_mechanism_receipt(
                    dependency_id,
                    candidate=candidate,
                    artifacts=artifacts,
                ) or {}).get("id", "")
            )
            for dependency_id in mechanism.get("depends_on_mechanism_ids", [])
        ]
        errors.extend(
            mechanism_acceptance_receipt_errors(
                receipt,
                mechanism=mechanism,
                candidate=candidate,
                anchor=anchor,
                dependency_receipt_ids=dependency_receipt_ids,
            )
        )
    return list(dict.fromkeys(errors))


def _advance_candidate_after_mechanism_acceptance(
    candidate: dict[str, Any],
    *,
    mechanism: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    _invalidate_current_joint_coverage_assessments(
        candidate,
        artifacts=artifacts,
    )
    mechanism_state = _candidate_mechanism_state(candidate)
    mechanism_ids = [str(item) for item in mechanism_state.get("mechanism_ids", [])]
    accepted_ids = list(
        dict.fromkeys(
            [
                *[
                    str(item)
                    for item in mechanism_state.get("accepted_mechanism_ids", [])
                ],
                str(mechanism.get("id", "")),
            ]
        )
    )
    accepted_ids.sort(
        key=lambda mechanism_id: int(
            (
                _latest_joint_mechanism(
                    artifacts["joint_mechanisms"], mechanism_id
                )
                or {}
            ).get(
                "proposal_index",
                (
                    _latest_joint_mechanism(
                        artifacts["joint_mechanisms"], mechanism_id
                    )
                    or {}
                ).get("chain_position", 0),
            )
            or 0
        )
    )
    rejected_ids = [
        str(item) for item in mechanism_state.get("rejected_mechanism_ids", [])
    ]
    metadata = dict(candidate.get("metadata", {}))
    queue = [str(item) for item in metadata.get("revalidation_queue", [])]
    if queue and queue[0] == str(mechanism.get("id", "")):
        queue.pop(0)
    pending_id = queue[0] if queue else ""
    if pending_id:
        next_mechanism = _latest_joint_mechanism(
            artifacts["joint_mechanisms"], pending_id
        )
        if next_mechanism is None:
            raise RuntimeError(f"missing revalidation mechanism {pending_id!r}")
        next_mechanism["status"] = "proposed"
        artifacts["joint_mechanisms"] = upsert_record(
            artifacts["joint_mechanisms"], next_mechanism
        )
    metadata["revalidation_queue"] = queue
    candidate["metadata"] = metadata
    return transition_research_candidate(
        candidate,
        mechanism_ids=mechanism_ids,
        accepted_mechanism_ids=accepted_ids,
        rejected_mechanism_ids=rejected_ids,
        pending_mechanism_id=pending_id,
        action=(
            "awaiting_mechanism_review"
            if pending_id
            else "awaiting_coverage_review"
        ),
        action_reason=(
            "Continue topology-ordered mechanism revalidation."
            if pending_id
            else "Mechanism Critic promoted the current proposal; assess set coverage."
        ),
        increment_stability=False,
    )


def _reject_pending_joint_mechanism(
    candidate: dict[str, Any],
    *,
    mechanism: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
    reason: str,
) -> dict[str, Any]:
    mechanism["status"] = "rejected"
    mechanism.setdefault("metadata", {})["terminal_reason"] = str(reason)
    artifacts["joint_mechanisms"] = upsert_record(
        artifacts["joint_mechanisms"], mechanism
    )
    mechanism_state = _candidate_mechanism_state(candidate)
    return transition_research_candidate(
        candidate,
        mechanism_ids=[
            str(item) for item in mechanism_state.get("mechanism_ids", [])
        ],
        accepted_mechanism_ids=[
            str(item)
            for item in mechanism_state.get("accepted_mechanism_ids", [])
        ],
        rejected_mechanism_ids=list(
            dict.fromkeys(
                [
                    *[
                        str(item)
                        for item in mechanism_state.get("rejected_mechanism_ids", [])
                    ],
                    str(mechanism.get("id", "")),
                ]
            )
        ),
        pending_mechanism_id="",
        action="awaiting_explorer",
        action_reason=str(reason),
        increment_stability=False,
    )


def _prepare_frontier_revalidation(
    candidate: dict[str, Any],
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
) -> None:
    _invalidate_current_joint_coverage_assessments(
        candidate,
        artifacts=artifacts,
        all_frontiers=True,
    )
    mechanism_state = _candidate_mechanism_state(candidate)
    accepted_ids = _candidate_accepted_mechanism_ids(candidate)
    for receipt in artifacts["mechanism_acceptance_receipts"]:
        if (
            receipt.get("status") == "current"
            and str(receipt.get("candidate_id", "")) == str(candidate.get("id", ""))
        ):
            receipt["status"] = "invalidated"
            receipt.setdefault("metadata", {})["invalidation_reason"] = (
                "frontier signature changed"
            )
            receipt["receipt_hash"] = canonical_runtime_hash(
                {
                    key: copy.deepcopy(value)
                    for key, value in receipt.items()
                    if key not in {"receipt_hash", "status", "metadata"}
                }
            )
    for index, mechanism_id in enumerate(accepted_ids):
        previous = _latest_joint_mechanism(
            artifacts["joint_mechanisms"], mechanism_id
        )
        if previous is None:
            raise RuntimeError(f"missing accepted mechanism {mechanism_id!r}")
        raw = {
            field: copy.deepcopy(previous.get(field))
            for field in (
                "title",
                "proof_object",
                "key_move",
                "first_nonroutine_step",
                "derived_steps",
                "support_boundary",
                "equations",
                "interface",
                "validation_checks",
            )
        }
        revised = normalize_joint_mechanism(
            raw,
            seed=seed,
            anchor=anchor,
            candidate=candidate,
            mechanism_id=mechanism_id,
            chain_position=int(
                previous.get(
                    "proposal_index", previous.get("chain_position", index + 1)
                )
                or index + 1
            ),
            depends_on_mechanism_ids=[
                str(item) for item in previous.get("depends_on_mechanism_ids", [])
            ],
            previous=previous,
        )
        revised["status"] = "proposed" if index == 0 else "needs_revalidation"
        revised = bind_joint_mechanism_dependencies(
            revised,
            candidate=candidate,
            mechanisms=artifacts["joint_mechanisms"],
        )
        artifacts["joint_mechanisms"] = upsert_record(
            artifacts["joint_mechanisms"], revised
        )
    metadata = dict(candidate.get("metadata", {}))
    metadata.pop("required_frontier_revision", None)
    metadata["revalidation_queue"] = accepted_ids
    candidate["metadata"] = metadata
    pending_id = accepted_ids[0] if accepted_ids else ""
    transitioned = transition_research_candidate(
        candidate,
        mechanism_ids=[
            str(item) for item in mechanism_state.get("mechanism_ids", [])
        ],
        accepted_mechanism_ids=[],
        rejected_mechanism_ids=[
            str(item)
            for item in mechanism_state.get("rejected_mechanism_ids", [])
        ],
        pending_mechanism_id=pending_id,
        action="awaiting_mechanism_review" if pending_id else "awaiting_explorer",
        action_reason=(
            "Revalidate accepted mechanisms against revised frontier."
            if pending_id
            else "Frontier revised before any mechanism acceptance."
        ),
        increment_stability=False,
    )
    artifacts["research_candidates"] = upsert_record(
        artifacts["research_candidates"], transitioned
    )


def _prepare_final_mechanism_repair(
    candidate: dict[str, Any],
    *,
    challenge: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """Rollback the targeted mechanism and its transitive dependency descendants."""
    _invalidate_current_joint_coverage_assessments(
        candidate,
        artifacts=artifacts,
    )
    mechanism_state = _candidate_mechanism_state(candidate)
    accepted_ids = _candidate_accepted_mechanism_ids(candidate)
    target_id = str(challenge.get("target_mechanism_id", ""))
    if target_id not in accepted_ids:
        raise RuntimeError(
            f"Final Challenger targeted non-accepted mechanism {target_id!r}"
        )
    accepted_mechanisms = {
        mechanism_id: _latest_joint_mechanism(
            artifacts["joint_mechanisms"], mechanism_id
        )
        for mechanism_id in accepted_ids
    }
    target_mechanism = accepted_mechanisms.get(target_id)
    if isinstance(target_mechanism, dict):
        target_core_hash = mechanism_core_hash(target_mechanism)
        for entry in artifacts.get("mechanism_catalog", []):
            if str(entry.get("core_hash", "")) == target_core_hash:
                entry["status"] = "challenged"
                entry["challenge_reference"] = {
                    "id": str(challenge.get("id", "")),
                    "hash": str(challenge.get("challenge_hash", "")),
                }
                entry["catalog_hash"] = canonical_runtime_hash(
                    {key: item for key, item in entry.items() if key != "catalog_hash"}
                )
    affected_ids = {target_id}
    changed = True
    while changed:
        changed = False
        for mechanism_id, mechanism in accepted_mechanisms.items():
            dependencies = {
                str(item)
                for item in (mechanism or {}).get(
                    "depends_on_mechanism_ids", []
                )
            }
            if mechanism_id not in affected_ids and dependencies & affected_ids:
                affected_ids.add(mechanism_id)
                changed = True
    preserved_ids = [
        mechanism_id for mechanism_id in accepted_ids if mechanism_id not in affected_ids
    ]
    revalidation_queue = [
        mechanism_id for mechanism_id in accepted_ids if mechanism_id in affected_ids
    ]

    for receipt in artifacts["mechanism_acceptance_receipts"]:
        mechanism_id = str(
            (receipt.get("mechanism_reference") or {}).get("id", "")
        )
        if (
            receipt.get("status") == "current"
            and str(receipt.get("candidate_id", "")) == str(candidate.get("id", ""))
            and mechanism_id in affected_ids
        ):
            receipt["status"] = "invalidated"
            receipt.setdefault("metadata", {})["invalidation_reason"] = (
                "Final Challenger found a mechanism dependency defect"
            )
            receipt["receipt_hash"] = canonical_runtime_hash(
                {
                    key: copy.deepcopy(value)
                    for key, value in receipt.items()
                    if key not in {"receipt_hash", "status", "metadata"}
                }
            )

    for mechanism_id in revalidation_queue:
        mechanism = _latest_joint_mechanism(
            artifacts["joint_mechanisms"], mechanism_id
        )
        if mechanism is None:
            raise RuntimeError(
                f"missing mechanism {mechanism_id!r} during Final Challenger rollback"
            )
        metadata = dict(mechanism.get("metadata", {}))
        if mechanism_id == target_id:
            metadata["pending_critic_repair"] = {
                "source": "final_challenger",
                "challenge_id": str(challenge.get("id", "")),
                "decision_hash": canonical_hash(challenge),
                "repair_instructions": [
                    str(item) for item in challenge.get("repair_instructions", [])
                ],
            }
            mechanism["status"] = "repairing"
        else:
            metadata["revalidation_reason"] = (
                f"upstream mechanism {target_id} requires repair"
            )
            mechanism["status"] = "needs_revalidation"
        mechanism["metadata"] = metadata
        artifacts["joint_mechanisms"] = upsert_record(
            artifacts["joint_mechanisms"], mechanism
        )

    metadata = (
        dict(candidate.get("metadata", {}))
        if isinstance(candidate.get("metadata"), dict)
        else {}
    )
    metadata["revalidation_queue"] = revalidation_queue
    metadata["pending_final_repair"] = {
        "challenge_id": str(challenge.get("id", "")),
        "requested_action": "repair_mechanism",
        "target_mechanism_id": target_id,
    }
    candidate["metadata"] = metadata
    control = candidate.get("search_control") or {}
    transitioned = transition_research_candidate(
        candidate,
        mechanism_ids=[
            str(item) for item in mechanism_state.get("mechanism_ids", [])
        ],
        accepted_mechanism_ids=preserved_ids,
        rejected_mechanism_ids=[
            str(item)
            for item in mechanism_state.get("rejected_mechanism_ids", [])
        ],
        pending_mechanism_id=target_id,
        action="awaiting_mechanism_review",
        action_reason="Final Challenger requested a targeted mechanism repair.",
        increment_stability=False,
        final_repairs=int(control.get("final_repairs", 0) or 0) + 1,
    )
    transitioned["status"] = "active"
    return transitioned


def _run_joint_challenge_jobs(
    candidates: list[dict[str, Any]],
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    memory: RunMemory,
    blackboard: BranchBlackboard,
    branch_id: str,
    challenger: FinalChallenger,
    state: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
) -> None:
    artifact_files = _agent_files(paths)
    memory_files = _memory_files(paths, blackboard, branch_id, args)

    def execute(
        candidate: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        coverage_assessment = _latest_joint_coverage_assessment(
            candidate, artifacts, decision="substantive_partial"
        )
        if coverage_assessment is None:
            raise RuntimeError(
                f"candidate {candidate.get('id', '')!r} has no current substantive support assessment"
            )
        control = (
            candidate.get("search_control")
            if isinstance(candidate.get("search_control"), dict)
            else {}
        )
        attempt = int(control.get("final_repairs", 0) or 0) + 1
        attempt_file = _joint_attempt_file(
            paths,
            "challenge",
            str(candidate.get("id", "")),
            (
                f"{candidate.get('candidate_revision_hash', '')}-attempt-{attempt:02d}"
            ),
        )
        write_json_file(
            attempt_file.parent / "ready.json",
            {
                "schema_version": "joint_agent_attempt/v1",
                "kind": "challenge",
                "candidate_id": str(candidate.get("id", "")),
                "candidate_revision_hash": str(
                    candidate.get("candidate_revision_hash", "")
                ),
            },
        )
        result = _run_local_contract_validated_call(
            attempt_file=attempt_file,
            stage="candidate_challenge",
            record_id=str(candidate.get("id", "")),
            scope="candidate",
            candidate_id=str(candidate.get("id", "")),
            invoke=lambda response_file, contract_retry: challenger.challenge(
                candidate,
                attempt=attempt,
                artifact_files=artifact_files,
                dry_run=bool(args.dry_run),
                source_pack_file=paths["source_pack"],
                memory_files=memory_files,
                response_file=response_file,
                contract_retry=contract_retry,
                pipeline_schema_version=str(args._pipeline_schema_version),
            ),
            validate=lambda value: (
                candidate_challenge_errors(
                    value,
                    candidate=candidate,
                )
                if isinstance(value, dict)
                else ["final challenge response must be an object"]
            ),
            locked_fields={
                "candidate_revision_hash": str(
                    candidate.get("candidate_revision_hash", "")
                )
            },
            **_joint_attempt_context(
                args=args,
                paths=paths,
                role_key="final_challenger",
                semantic_inputs={
                    "candidate": candidate,
                    "coverage_assessment": coverage_assessment,
                    "attempt": attempt,
                    "source_pack_hash": _attempt_file_hash(paths["source_pack"]),
                    "memory_file_hashes": _attempt_reference_hashes(memory_files),
                },
            ),
        )
        return candidate, result

    completed = _run_joint_parallel_jobs(
        candidates,
        execute,
        workers=int(args.parallel),
        thread_name="joint-challenger",
    )
    for candidate, challenge in sorted(
        completed, key=lambda item: str(item[0].get("id", ""))
    ):
        failure = challenge.get("_agent_contract_failure")
        if isinstance(failure, dict):
            _set_candidate_terminal(
                candidate,
                status="invalidated",
                reason=(
                    "Final Challenger output contract failed after bounded repair: "
                    + "; ".join(failure.get("validation_errors", []))
                ),
                artifacts=artifacts,
            )
            _checkpoint(paths, artifacts)
            continue
        errors = candidate_challenge_errors(
            challenge,
            candidate=candidate,
        )
        if errors:
            raise RuntimeError(
                f"final challenge for {candidate.get('id', '')!r} is invalid: "
                + "; ".join(errors)
            )
        artifacts["candidate_challenges"] = upsert_record(
            artifacts["candidate_challenges"], challenge
        )
        decision = str(challenge.get("decision", "reject"))
        control = (
            candidate.get("search_control")
            if isinstance(candidate.get("search_control"), dict)
            else {}
        )
        final_repairs = int(control.get("final_repairs", 0) or 0)
        if decision == "accept":
            candidate["status"] = "accepted"
        elif decision in {"repair", "split"} and final_repairs < int(
            args.max_final_repairs
        ):
            if (
                decision == "repair"
                and challenge.get("schema_version")
                == LEGACY_CANDIDATE_CHALLENGE_SCHEMA_VERSION
                and str(challenge.get("repair_scope", "")) == "mechanism"
            ):
                candidate = _prepare_final_mechanism_repair(
                    candidate,
                    challenge=challenge,
                    artifacts=artifacts,
                )
            else:
                metadata = (
                    dict(candidate.get("metadata", {}))
                    if isinstance(candidate.get("metadata"), dict)
                    else {}
                )
                expected_action = (
                    "split"
                    if decision == "split"
                    else "revise_frontier"
                )
                metadata["pending_final_repair"] = {
                    "challenge_id": str(challenge.get("id", "")),
                    "requested_action": expected_action,
                }
                metadata["required_frontier_revision"] = {
                    "expected_action": expected_action,
                    "decision_hash": canonical_hash(challenge),
                }
                candidate["metadata"] = metadata
                mechanism_state = _candidate_mechanism_state(candidate)
                candidate = transition_research_candidate(
                    candidate,
                    mechanism_ids=[
                        str(item)
                        for item in mechanism_state.get("mechanism_ids", [])
                    ],
                    accepted_mechanism_ids=[
                        str(item)
                        for item in mechanism_state.get(
                            "accepted_mechanism_ids", []
                        )
                    ],
                    rejected_mechanism_ids=[
                        str(item)
                        for item in mechanism_state.get(
                            "rejected_mechanism_ids", []
                        )
                    ],
                    pending_mechanism_id="",
                    action="awaiting_explorer",
                    action_reason=(
                        "Final Challenger requested a bounded frontier repair."
                        if decision == "repair"
                        else "Final Challenger requested a bounded split."
                    ),
                    increment_stability=False,
                    final_repairs=final_repairs + 1,
                )
                candidate["status"] = "active"
        elif decision == "resolution_candidate":
            _record_resolution_candidate(
                candidate,
                reason=str(challenge.get("resolution_summary", "")),
                artifacts=artifacts,
                challenge=challenge,
            )
        else:
            _set_candidate_terminal(
                candidate,
                status="rejected",
                reason=str(
                    challenge.get("strongest_objection")
                    or "final challenger rejected candidate"
                ),
                artifacts=artifacts,
            )
        artifacts["research_candidates"] = upsert_record(
            artifacts["research_candidates"], candidate
        )
        _checkpoint(paths, artifacts)


def _run_joint_parallel_jobs(
    values: list[Any],
    function: Any,
    *,
    workers: int,
    thread_name: str,
) -> list[Any]:
    if len(values) <= 1 or workers <= 1:
        return [function(value) for value in values]
    executor = ThreadPoolExecutor(
        max_workers=min(max(1, workers), len(values)),
        thread_name_prefix=thread_name,
    )
    futures = {executor.submit(function, value): value for value in values}
    completed: list[Any] = []
    try:
        for future in as_completed(futures):
            completed.append(future.result())
    except (KeyboardInterrupt, SystemExit):
        cancel_pending_codex_calls()
        for future in futures:
            future.cancel()
        executor.shutdown(wait=True, cancel_futures=True)
        raise
    except Exception:
        # A stage-local failure must not cancel Codex calls owned by sibling
        # candidates or seed branches. Their result files remain reusable.
        executor.shutdown(wait=True)
        raise
    else:
        executor.shutdown(wait=True)
    return completed


def _joint_attempt_file(
    paths: dict[str, pathlib.Path],
    kind: str,
    candidate_id: str,
    token: str,
) -> pathlib.Path:
    return (
        paths["joint_attempts"]
        / _slug(candidate_id)
        / _slug(kind)
        / _slug(token)
        / "result.json"
    )


_JOINT_ATTEMPT_JOURNAL_PATTERNS = (
    "result.json",
    "normalized-attempt-*.json",
    "response-attempt-*.json",
    "validation-attempt-*.json",
    "failure.json",
)


def _current_attempt_checkpoint_id(paths: dict[str, pathlib.Path]) -> str:
    """Return the committed input snapshot bound to a joint-agent attempt."""
    if not paths["checkpoint_current"].exists():
        return "uncommitted"
    return _checkpoint_id_from_current(paths)


def _attempt_file_hash(path: str | pathlib.Path) -> str:
    artifact = pathlib.Path(path)
    if not artifact.is_file():
        return "missing"
    return hashlib.sha256(artifact.read_bytes()).hexdigest()


def _attempt_reference_hashes(files: dict[str, Any] | None) -> dict[str, str]:
    return {
        str(key): _attempt_file_hash(value)
        for key, value in sorted((files or {}).items(), key=lambda item: str(item[0]))
    }


def _joint_attempt_context(
    *,
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    role_key: str,
    semantic_inputs: Any,
) -> dict[str, Any]:
    return {
        "role_key": str(role_key),
        "validation_mode": "dry_run" if bool(args.dry_run) else "live",
        "committed_checkpoint_id": _current_attempt_checkpoint_id(paths),
        "pipeline_schema_version": str(
            getattr(args, "_pipeline_schema_version", JOINT_PIPELINE_SCHEMA_VERSION)
        ),
        "semantic_inputs": copy.deepcopy(semantic_inputs),
    }


def _clear_joint_attempt_journal(attempt_dir: pathlib.Path) -> None:
    for pattern in _JOINT_ATTEMPT_JOURNAL_PATTERNS:
        for stale in attempt_dir.glob(pattern):
            stale.unlink(missing_ok=True)


def _joint_attempt_journal_exists(attempt_dir: pathlib.Path) -> bool:
    return any(
        any(attempt_dir.glob(pattern))
        for pattern in _JOINT_ATTEMPT_JOURNAL_PATTERNS
    )


def _load_normalized_joint_attempt(
    normalized_file: pathlib.Path,
    *,
    attempt: int,
    attempt_identity_hash: str,
) -> Any | None:
    if not normalized_file.exists():
        return None
    try:
        envelope = read_json_file(normalized_file)
    except (OSError, ValueError, json.JSONDecodeError):
        normalized_file.unlink(missing_ok=True)
        return None
    if not isinstance(envelope, dict):
        normalized_file.unlink(missing_ok=True)
        return None
    try:
        stored_attempt = int(envelope.get("attempt", 0) or 0)
    except (TypeError, ValueError):
        normalized_file.unlink(missing_ok=True)
        return None
    result = envelope.get("result")
    valid = bool(
        envelope.get("schema_version") == "joint_agent_normalized_attempt/v1"
        and "result" in envelope
        and str(envelope.get("attempt_identity_hash", ""))
        == attempt_identity_hash
        and stored_attempt == int(attempt)
        and str(envelope.get("result_hash", ""))
        == canonical_runtime_hash(result)
    )
    if not valid:
        normalized_file.unlink(missing_ok=True)
        return None
    return copy.deepcopy(result)


def _write_normalized_joint_attempt(
    normalized_file: pathlib.Path,
    result: Any,
    *,
    attempt: int,
    attempt_identity_hash: str,
) -> None:
    stored_result = copy.deepcopy(result)
    write_json_file(
        normalized_file,
        {
            "schema_version": "joint_agent_normalized_attempt/v1",
            "attempt_identity_hash": attempt_identity_hash,
            "attempt": int(attempt),
            "result_hash": canonical_runtime_hash(stored_result),
            "result": stored_result,
        },
    )


def _joint_attempt_identity(
    *,
    stage: str,
    role_key: str,
    record_id: str,
    validation_mode: str,
    committed_checkpoint_id: str,
    pipeline_schema_version: str,
    semantic_inputs: Any,
    locked_fields: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not str(role_key).strip():
        raise ValueError("joint-agent attempt role_key must be non-empty")
    if validation_mode not in {"dry_run", "live"}:
        raise ValueError("joint-agent validation_mode must be dry_run or live")
    if not str(committed_checkpoint_id).strip():
        raise ValueError("joint-agent committed_checkpoint_id must be non-empty")
    if not str(pipeline_schema_version).strip():
        raise ValueError("joint-agent pipeline_schema_version must be non-empty")
    identity = {
        "schema_version": "joint_agent_attempt_identity/v2",
        "role_key": str(role_key),
        "stage": str(stage),
        "record_id": str(record_id),
        "validation_mode": validation_mode,
        "committed_checkpoint_id": str(committed_checkpoint_id),
        "pipeline_schema_version": str(pipeline_schema_version),
        "semantic_input_hash": canonical_runtime_hash(semantic_inputs),
        "locked_fields": copy.deepcopy(locked_fields or {}),
    }
    identity["identity_hash"] = canonical_runtime_hash(identity)
    return identity


def _prepare_joint_attempt_identity(
    attempt_file: pathlib.Path,
    identity: dict[str, Any],
) -> None:
    identity_file = attempt_file.parent / "attempt-identity.json"
    existing_identity: Any = None
    if identity_file.exists():
        try:
            existing_identity = read_json_file(identity_file)
        except (OSError, ValueError, json.JSONDecodeError):
            existing_identity = None
    if existing_identity is None:
        if _joint_attempt_journal_exists(attempt_file.parent):
            _clear_joint_attempt_journal(attempt_file.parent)
    elif existing_identity != identity:
        _clear_joint_attempt_journal(attempt_file.parent)
    write_json_file(identity_file, identity)


def _run_contract_validated_call(
    *,
    attempt_file: pathlib.Path,
    stage: str,
    role_key: str,
    record_id: str,
    validation_mode: str,
    committed_checkpoint_id: str,
    pipeline_schema_version: str,
    semantic_inputs: Any,
    invoke: Any,
    validate: Any,
    locked_fields: dict[str, Any] | None = None,
) -> Any:
    contract_retry: dict[str, Any] | None = None
    last_errors: list[str] = []
    response_file = attempt_file.parent / "response-attempt-01.json"
    validation_file = attempt_file.parent / "validation-attempt-01.json"
    identity = _joint_attempt_identity(
        stage=stage,
        role_key=role_key,
        record_id=record_id,
        validation_mode=validation_mode,
        committed_checkpoint_id=committed_checkpoint_id,
        pipeline_schema_version=pipeline_schema_version,
        semantic_inputs=semantic_inputs,
        locked_fields=locked_fields,
    )
    _prepare_joint_attempt_identity(attempt_file, identity)
    if attempt_file.exists():
        try:
            stored = read_json_file(attempt_file)
        except (OSError, ValueError, json.JSONDecodeError):
            attempt_file.unlink(missing_ok=True)
        else:
            stored_errors = list(
                dict.fromkeys(str(item) for item in validate(stored) if str(item))
            )
            if not stored_errors:
                (attempt_file.parent / "failure.json").unlink(missing_ok=True)
                return stored
            attempt_file.unlink(missing_ok=True)
    for attempt in range(1, _MAX_JOINT_CONTRACT_RETRIES + 2):
        response_file = attempt_file.parent / f"response-attempt-{attempt:02d}.json"
        validation_file = attempt_file.parent / f"validation-attempt-{attempt:02d}.json"
        normalized_file = (
            attempt_file.parent / f"normalized-attempt-{attempt:02d}.json"
        )
        result = _load_normalized_joint_attempt(
            normalized_file,
            attempt=attempt,
            attempt_identity_hash=str(identity["identity_hash"]),
        )
        if result is None:
            result = invoke(response_file, contract_retry)
            _write_normalized_joint_attempt(
                normalized_file,
                result,
                attempt=attempt,
                attempt_identity_hash=str(identity["identity_hash"]),
            )
        last_errors = list(dict.fromkeys(str(item) for item in validate(result) if str(item)))
        if not last_errors:
            write_json_file(attempt_file, result)
            (attempt_file.parent / "failure.json").unlink(missing_ok=True)
            return result
        write_json_file(
            validation_file,
            {
                "schema_version": "joint_agent_validation/v1",
                "stage": stage,
                "record_id": record_id,
                "attempt": attempt,
                "attempt_identity_hash": str(identity["identity_hash"]),
                "errors": last_errors,
            },
        )
        if attempt > _MAX_JOINT_CONTRACT_RETRIES:
            break
        contract_retry = {
            "attempt": attempt + 1,
            "previous_response_file": str(response_file.resolve()),
            "validation_errors_file": str(validation_file.resolve()),
            "locked_fields": copy.deepcopy(locked_fields or {}),
            "instruction": (
                "Keep valid mathematics and decisions fixed; correct only the "
                "listed contract failures."
            ),
        }
    raise AgentContractError(
        stage=stage,
        record_id=record_id,
        errors=last_errors,
        response_file=response_file,
        validation_file=validation_file,
    )


def _record_joint_agent_failure(
    error: AgentContractError,
    *,
    scope: str,
    candidate_id: str = "",
    mechanism_id: str = "",
) -> dict[str, Any]:
    """Persist a bounded role-schema failure without aborting sibling work."""
    identity_file = error.validation_file.parent / "attempt-identity.json"
    identity = (
        read_json_file(identity_file)
        if identity_file.exists()
        else {}
    )
    failure = {
        "schema_version": "joint_agent_failure/v1",
        "stage": error.stage,
        "record_id": error.record_id,
        "scope": str(scope),
        "candidate_id": str(candidate_id),
        "mechanism_id": str(mechanism_id),
        "validation_errors": list(error.errors),
        "response_file": str(error.response_file.resolve()),
        "validation_file": str(error.validation_file.resolve()),
        "attempt_identity_hash": str(
            identity.get("identity_hash", "")
            if isinstance(identity, dict)
            else ""
        ),
        "disposition": "candidate_local",
    }
    failure["failure_hash"] = canonical_runtime_hash(failure)
    write_json_file(error.validation_file.parent / "failure.json", failure)
    return failure


def _run_local_contract_validated_call(
    *,
    attempt_file: pathlib.Path,
    stage: str,
    role_key: str,
    record_id: str,
    validation_mode: str,
    committed_checkpoint_id: str,
    pipeline_schema_version: str,
    semantic_inputs: Any,
    invoke: Any,
    validate: Any,
    scope: str,
    candidate_id: str = "",
    mechanism_id: str = "",
    locked_fields: dict[str, Any] | None = None,
) -> Any:
    try:
        return _run_contract_validated_call(
            attempt_file=attempt_file,
            stage=stage,
            role_key=role_key,
            record_id=record_id,
            validation_mode=validation_mode,
            committed_checkpoint_id=committed_checkpoint_id,
            pipeline_schema_version=pipeline_schema_version,
            semantic_inputs=semantic_inputs,
            invoke=invoke,
            validate=validate,
            locked_fields=locked_fields,
        )
    except AgentContractError as exc:
        return {
            "_agent_contract_failure": _record_joint_agent_failure(
                exc,
                scope=scope,
                candidate_id=candidate_id,
                mechanism_id=mechanism_id,
            )
        }


def _apply_joint_split(
    candidate: dict[str, Any],
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
    args: argparse.Namespace,
    state: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
) -> None:
    _invalidate_current_joint_coverage_assessments(
        candidate,
        artifacts=artifacts,
        all_frontiers=True,
    )
    for receipt in artifacts.get("mechanism_acceptance_receipts", []):
        if (
            receipt.get("status") == "current"
            and str(receipt.get("candidate_id", "")) == str(candidate.get("id", ""))
        ):
            receipt["status"] = "invalidated"
            receipt.setdefault("metadata", {})["invalidation_reason"] = (
                "parent candidate split into independent children"
            )
    metadata = (
        dict(candidate.get("metadata", {}))
        if isinstance(candidate.get("metadata"), dict)
        else {}
    )
    control = (
        candidate.get("search_control")
        if isinstance(candidate.get("search_control"), dict)
        else {}
    )
    split_count = int(control.get("split_count", 0) or 0)
    raw_children = metadata.get("pending_split_candidates")
    raw_children = raw_children if isinstance(raw_children, list) else []
    active_count = sum(
        1
        for item in _joint_candidates_by_id(artifacts, state).values()
        if item.get("status") in {"active", "emit_ready"}
        and str(item.get("id", "")) != str(candidate.get("id", ""))
    )
    split_errors: list[str] = []
    if split_count >= int(args.max_splits_per_candidate):
        split_errors.append("candidate lineage split budget exhausted")
    if len(raw_children) != 2:
        split_errors.append("split action requires exactly two child candidates")
    if active_count + 2 > int(args.max_active_candidates):
        split_errors.append("split would exceed max active candidates")
    if split_errors:
        _set_candidate_terminal(
            candidate,
            status="rejected",
            reason="; ".join(split_errors),
            artifacts=artifacts,
        )
        return
    child_ids = [
        f"{candidate.get('id', 'candidate')}::split-a",
        f"{candidate.get('id', 'candidate')}::split-b",
    ]
    children: list[dict[str, Any]] = []
    for index, (child_id, raw_child) in enumerate(
        zip(child_ids, raw_children, strict=True), start=1
    ):
        raw_child = copy.deepcopy(raw_child)
        raw_child["search_control"] = {
            "action": "awaiting_explorer",
            "action_reason": "Initialize one bounded child frontier after split.",
            "semantic_delta": ["split from parent frontier"],
            "next_experiment": "Propose the first child mechanism.",
        }
        child = normalize_research_candidate(
            raw_child,
            seed=seed,
            anchor=anchor,
            candidate_id=child_id,
            round_number=0,
            parent_candidate_ids=[str(candidate.get("id", ""))],
            split_count=split_count + 1,
            final_repairs=int(control.get("final_repairs", 0) or 0),
        )
        child_metadata = (
            dict(child.get("metadata", {}))
            if isinstance(child.get("metadata"), dict)
            else {}
        )
        child_metadata["candidate_index"] = int(
            metadata.get(
                "candidate_index",
                _root_candidate_index(str(candidate.get("id", ""))),
            )
            or 1
        )
        child_metadata["split_branch_index"] = index
        child["metadata"] = child_metadata
        errors = research_candidate_errors(child, seed=seed, anchor=anchor)
        if errors:
            _set_candidate_terminal(
                candidate,
                status="rejected",
                reason="invalid split child: " + "; ".join(errors),
                artifacts=artifacts,
            )
            return
        children.append(child)
    metadata.pop("pending_split_candidates", None)
    candidate["metadata"] = metadata
    candidate["status"] = "split"
    artifacts["research_candidates"] = upsert_record(
        artifacts["research_candidates"], candidate
    )
    for child in children:
        artifacts["research_candidates"] = upsert_record(
            artifacts["research_candidates"], child
        )
    state["candidate_ids"] = list(
        dict.fromkeys([*state.get("candidate_ids", []), *child_ids])
    )
    state["active_candidate_ids"] = list(
        dict.fromkeys(
            [
                *[
                    str(item)
                    for item in state.get("active_candidate_ids", [])
                    if str(item) != str(candidate.get("id", ""))
                ],
                *child_ids,
            ]
        )
    )


def _set_candidate_terminal(
    candidate: dict[str, Any],
    *,
    status: str,
    reason: str,
    artifacts: dict[str, list[dict[str, Any]]],
) -> None:
    metadata = (
        dict(candidate.get("metadata", {}))
        if isinstance(candidate.get("metadata"), dict)
        else {}
    )
    metadata["terminal_reason"] = str(reason)
    candidate["metadata"] = metadata
    candidate["status"] = status
    artifacts["research_candidates"] = upsert_record(
        artifacts["research_candidates"], candidate
    )


def _record_resolution_candidate(
    candidate: dict[str, Any],
    *,
    reason: str,
    artifacts: dict[str, list[dict[str, Any]]],
    challenge: dict[str, Any] | None = None,
    probe: dict[str, Any] | None = None,
) -> None:
    metadata = (
        dict(candidate.get("metadata", {}))
        if isinstance(candidate.get("metadata"), dict)
        else {}
    )
    metadata["resolution_candidate"] = {
        "reason": str(reason),
        "challenge_id": str((challenge or {}).get("id", "")),
        "prover_probe": copy.deepcopy(probe) if isinstance(probe, dict) else {},
    }
    candidate["metadata"] = metadata
    candidate["status"] = "resolution_candidate"
    artifacts["research_candidates"] = upsert_record(
        artifacts["research_candidates"], candidate
    )
    artifacts["resolution_candidates"] = upsert_record(
        artifacts["resolution_candidates"], copy.deepcopy(candidate)
    )


def _reopen_candidate_after_blind_solution(
    candidate: dict[str, Any],
    *,
    coverage_assessment: dict[str, Any],
    probe: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """Spend the one prover-hardening opportunity and return to Explorer."""
    control = dict(candidate.get("search_control", {}))
    control["prover_hardening_count"] = int(
        control.get("prover_hardening_count", 0) or 0
    ) + 1
    candidate["search_control"] = control
    metadata = dict(candidate.get("metadata", {}))
    metadata["latest_coverage_assessment_id"] = str(
        coverage_assessment.get("id", "")
    )
    metadata["required_frontier_revision"] = {
        "expected_action": "harden_frontier",
        "assessment_hash": str(coverage_assessment.get("assessment_hash", "")),
        "probe_input_revision_hash": str(probe.get("input_revision_hash", "")),
        "reason": "blind_complete_solution",
    }
    metadata["prover_hardening"] = {
        "reason": "The first blind prover completed the candidate.",
        "probe": copy.deepcopy(probe),
    }
    candidate["metadata"] = metadata
    mechanism_state = _candidate_mechanism_state(candidate)
    reopened = transition_research_candidate(
        candidate,
        mechanism_ids=list(mechanism_state.get("mechanism_ids", [])),
        accepted_mechanism_ids=list(
            mechanism_state.get("accepted_mechanism_ids", [])
        ),
        rejected_mechanism_ids=list(
            mechanism_state.get("rejected_mechanism_ids", [])
        ),
        pending_mechanism_id="",
        action="awaiting_explorer",
        action_reason=(
            "A blind prover completed the candidate; strengthen its mathematical "
            "frontier once while retaining one to three explicit unresolved cores."
        ),
        increment_stability=False,
    )
    reopened["status"] = "active"
    artifacts["research_candidates"] = upsert_record(
        artifacts["research_candidates"], reopened
    )
    return reopened


def _persist_joint_state(
    state: dict[str, Any],
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
    paths: dict[str, pathlib.Path],
    last_transition: str,
) -> dict[str, Any]:
    candidates = _joint_candidates_by_id(artifacts, state)
    unmaterialized_active_ids = [
        str(candidate_id)
        for candidate_id in state.get("active_candidate_ids", [])
        if str(candidate_id) and str(candidate_id) not in candidates
    ]
    raw = dict(state)
    raw.update(
        {
            "candidate_ids": list(state.get("candidate_ids", [])),
            "active_candidate_ids": sorted(
                {
                    *unmaterialized_active_ids,
                    *(
                        candidate_id
                        for candidate_id, item in candidates.items()
                        if item.get("status") in {"active", "emit_ready"}
                    ),
                }
            ),
            "accepted_candidate_ids": sorted(
                candidate_id
                for candidate_id, item in candidates.items()
                if item.get("status") == "accepted"
            ),
            "resolution_candidate_ids": sorted(
                candidate_id
                for candidate_id, item in candidates.items()
                if item.get("status") == "resolution_candidate"
            ),
            "rejected_candidate_ids": sorted(
                candidate_id
                for candidate_id, item in candidates.items()
                if item.get("status")
                in {"rejected", "budget_exhausted", "invalidated"}
            ),
            "last_transition": str(last_transition),
        }
    )
    normalized = normalize_joint_pipeline_state(raw, seed=seed, anchor=anchor)
    errors = joint_pipeline_state_errors(normalized, seed=seed, anchor=anchor)
    if errors:
        raise RuntimeError("joint state transition failed: " + "; ".join(errors))
    artifacts["joint_search_states"] = upsert_record(
        artifacts["joint_search_states"], normalized
    )
    _checkpoint(paths, artifacts)
    return normalized


def _rebuild_stale_joint_projections(
    *,
    paths: dict[str, pathlib.Path],
    memory: RunMemory,
    blackboard: BranchBlackboard,
    artifacts: dict[str, list[dict[str, Any]]],
) -> set[str]:
    """Rebuild stale direct SOPs and requeue tasks whose probe cannot be reused."""
    seeds_by_id = {
        str(item.get("id", "")): item
        for item in artifacts["raw_seeds"]
        if isinstance(item, dict)
    }
    anchors_by_id = {
        str(item.get("id", "")): item
        for item in artifacts["target_anchors"]
        if isinstance(item, dict)
    }
    candidates_by_id = {
        str(item.get("id", "")): item
        for item in artifacts["research_candidates"]
        if isinstance(item, dict) and item.get("status") == "accepted"
    }
    reprobe_seed_ids: set[str] = set()
    accepted_tasks = [
        item
        for item in artifacts["semi_open_problem_tasks"]
        if isinstance(item, dict)
        and item.get("status") == "accepted"
        and item.get("schema_version") == DIRECT_SOP_SCHEMA_VERSION
    ]
    joint_by_id = {
        str(item.get("id", "")): item
        for item in artifacts["joint_mechanisms"]
        if isinstance(item, dict)
    }
    for old_task in accepted_tasks:
        candidate_ref = old_task.get("candidate_reference")
        candidate_ref = candidate_ref if isinstance(candidate_ref, dict) else {}
        candidate = candidates_by_id.get(str(candidate_ref.get("id", "")))
        if candidate is None:
            continue
        anchor_ref = candidate.get("target_anchor_reference")
        anchor_ref = anchor_ref if isinstance(anchor_ref, dict) else {}
        raw_ref = candidate.get("raw_seed_reference")
        raw_ref = raw_ref if isinstance(raw_ref, dict) else {}
        anchor = anchors_by_id.get(str(anchor_ref.get("id", "")))
        seed = seeds_by_id.get(str(raw_ref.get("id", "")))
        if seed is None or anchor is None:
            old_task["status"] = "invalidated"
            old_task["acceptance_state"] = "invalidated"
            old_task.setdefault("metadata", {})["resume_rejection"] = (
                "direct SOP has unresolved seed or anchor lineage"
            )
            artifacts["semi_open_problem_tasks"] = upsert_record(
                artifacts["semi_open_problem_tasks"], refresh_direct_sop_hash(old_task)
            )
            continue
        coverage = _latest_joint_coverage_assessment(
            candidate, artifacts, decision="substantive_partial"
        )
        challenges = (
            _matching_current_accept_challenges(
                candidate,
                coverage_assessment=coverage,
                artifacts=artifacts,
            )
            if coverage is not None
            else []
        )
        selected_ids = [
            str(item)
            for item in (coverage or {}).get("selected_mechanism_ids", [])
            if str(item)
        ]
        mechanisms = [
            joint_by_id[item_id] for item_id in selected_ids if item_id in joint_by_id
        ]
        if (
            coverage is None
            or len(challenges) != 1
            or len(mechanisms) != len(selected_ids)
        ):
            old_task["status"] = "invalidated"
            old_task["acceptance_state"] = "invalidated"
            old_task.setdefault("metadata", {})["resume_rejection"] = (
                "direct SOP accepted-input lineage is incomplete"
            )
            artifacts["semi_open_problem_tasks"] = upsert_record(
                artifacts["semi_open_problem_tasks"], refresh_direct_sop_hash(old_task)
            )
            reprobe_seed_ids.add(str(seed.get("id", "")))
            continue
        if direct_sop_is_current(
            old_task,
            candidate=candidate,
            seed=seed,
            anchor=anchor,
            coverage_assessment=coverage,
            joint_mechanisms=mechanisms,
            final_challenge=challenges[0],
        ):
            continue
        try:
            rebuilt = build_direct_sop(
                candidate,
                seed=seed,
                anchor=anchor,
                coverage_assessment=coverage,
                joint_mechanisms=mechanisms,
                final_challenge=challenges[0],
            )
        except DirectSOPError as exc:
            old_task["status"] = "invalidated"
            old_task["acceptance_state"] = "invalidated"
            old_task.setdefault("metadata", {})["resume_rejection"] = str(exc)
            artifacts["semi_open_problem_tasks"] = upsert_record(
                artifacts["semi_open_problem_tasks"], refresh_direct_sop_hash(old_task)
            )
            reprobe_seed_ids.add(str(seed.get("id", "")))
            continue
        rebuilt["validation_mode"] = str(old_task.get("validation_mode", "live"))
        rebuilt["acceptance_state"] = (
            "fixture"
            if rebuilt.get("validation_mode") == "dry_run"
            else "accepted"
        )
        old_probe = old_task.get("prover_probe")
        if isinstance(old_probe, dict):
            rebuilt["prover_probe"] = copy.deepcopy(old_probe)
        rebuilt = refresh_direct_sop_hash(rebuilt)
        probe_reusable = bool(
            isinstance(old_probe, dict)
            and not _prover_probe_receipt_errors(
                old_probe,
                record_id=str(rebuilt.get("id", "")),
                record=rebuilt,
            )
        )
        if probe_reusable:
            rebuilt["status"] = "accepted"
            rebuilt["acceptance_state"] = (
                "fixture"
                if rebuilt.get("validation_mode") == "dry_run"
                else "accepted"
            )
            rebuilt = refresh_direct_sop_hash(rebuilt)
            artifacts["semi_open_problem_tasks"] = upsert_record(
                artifacts["semi_open_problem_tasks"], rebuilt
            )
            _record_direct_sop_promotion(
                rebuilt,
                final_challenge_reference=rebuilt["final_challenge_reference"],
                artifacts=artifacts,
                paths=paths,
                memory=memory,
                blackboard=blackboard,
                branch_id=branch_id_for_seed(seed),
            )
        else:
            rebuilt.pop("prover_probe", None)
            rebuilt["status"] = "candidate"
            rebuilt = refresh_direct_sop_hash(rebuilt)
            artifacts["semi_open_problem_tasks"] = upsert_record(
                artifacts["semi_open_problem_tasks"], rebuilt
            )
            reprobe_seed_ids.add(str(seed.get("id", "")))
        _checkpoint(paths, artifacts)
    return reprobe_seed_ids




def _active_joint_projection_records(
    candidate: dict[str, Any],
    *,
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, list[dict[str, Any]]]:
    candidate_id = str(candidate.get("id", ""))
    candidate_hash = str(candidate.get("candidate_revision_hash", ""))
    kinds = (
        "target_capability_contracts",
        "frontier_items",
        "mechanisms",
        "mechanism_bundles",
        "semi_open_problem_tasks",
    )
    return {
        kind: [
            record
            for record in artifacts[kind]
            if record.get("status") != "invalidated"
            and str(_joint_candidate_reference(record).get("id", ""))
            == candidate_id
            and str(
                _joint_candidate_reference(record).get("revision_hash", "")
            )
            == candidate_hash
        ]
        for kind in kinds
    }




def _statement_normalization_count(candidate: dict[str, Any]) -> int:
    metadata = candidate.get("metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    normalization = metadata.get("problem_statement_normalization")
    normalization = normalization if isinstance(normalization, dict) else {}
    return max(0, int(normalization.get("count", 0) or 0))


def _statement_repair_receipt_for_trigger(
    records: list[dict[str, Any]], trigger_hash: str
) -> dict[str, Any] | None:
    return next(
        (
            item
            for item in records
            if str(item.get("trigger_hash", "")) == trigger_hash
        ),
        None,
    )


def _persist_statement_repair_receipt(
    path: pathlib.Path,
    receipt: dict[str, Any],
    *,
    records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    errors = statement_repair_receipt_errors(receipt)
    if errors:
        raise RuntimeError(
            "invalid problem statement repair receipt: " + "; ".join(errors)
        )
    records = copy.deepcopy(records)
    previous = next(
        (
            item
            for item in records
            if str(item.get("id", "")) == str(receipt.get("id", ""))
        ),
        None,
    )
    if previous is not None:
        if canonical_runtime_hash(previous) != canonical_runtime_hash(receipt):
            raise NonRetryablePipelineError(
                f"conflicting immutable problem statement repair {receipt.get('id', '')!r}"
            )
        return records
    records.append(receipt)
    write_jsonl(path, records)
    return records


def _run_problem_statement_normalization(
    candidate: dict[str, Any],
    *,
    failures: list[str],
    seed: dict[str, Any],
    anchor: dict[str, Any],
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    normalizer: ProblemStatementNormalizer,
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, Any] | None:
    if not failures or _statement_normalization_count(candidate) >= 1:
        return None
    trigger_hash = statement_repair_trigger_hash(candidate, failures)
    existing_receipt = _statement_repair_receipt_for_trigger(
        artifacts["problem_statement_repairs"], trigger_hash
    )
    if existing_receipt is not None and existing_receipt.get("decision") == "reject":
        return None
    if existing_receipt is not None:
        repaired_ref = existing_receipt.get("repaired_candidate_reference")
        repaired_ref = repaired_ref if isinstance(repaired_ref, dict) else {}
        if str(repaired_ref.get("revision_hash", "")) == str(
            candidate.get("candidate_revision_hash", "")
        ):
            return candidate

    attempt_file = _joint_attempt_file(
        paths,
        "problem-statement-normalization",
        str(candidate.get("id", "")),
        trigger_hash,
    )
    request_file = attempt_file.parent / "repair-request.json"
    prover_view_dir = paths["control"] / "prover_views"
    candidate_hash_prefix = str(candidate.get("candidate_revision_hash", ""))[:12]
    prover_views = (
        sorted(
            str(item.resolve())
            for item in prover_view_dir.glob(f"*{candidate_hash_prefix}*.json")
        )
        if prover_view_dir.exists() and candidate_hash_prefix
        else []
    )
    request = {
        "schema_version": "problem_statement_repair_request/v1",
        "candidate_reference": {
            "id": str(candidate.get("id", "")),
            "revision": int(candidate.get("revision", 0) or 0),
            "revision_hash": str(candidate.get("candidate_revision_hash", "")),
        },
        "trigger_hash": trigger_hash,
        "probe_failures": list(dict.fromkeys(failures)),
        "prover_view_files": prover_views,
        "allowed_frontier_fields": [
            "statement",
            "formal_context",
            "positive_target",
            "refutation_target",
        ],
        "repair_limit": 1,
    }
    write_json_file(request_file, request)

    def validate_response(value: Any) -> list[str]:
        errors = statement_repair_response_errors(value)
        if errors or not isinstance(value, dict) or value.get("decision") != "repair":
            return errors
        try:
            build_repaired_candidate(
                candidate,
                value,
                seed=seed,
                anchor=anchor,
                trigger_hash=trigger_hash,
            )
        except ValueError as exc:
            return [str(exc)]
        return []

    write_json_file(
        attempt_file.parent / "ready.json",
        {
            "schema_version": "joint_agent_attempt/v1",
            "kind": "problem-statement-normalization",
            "candidate_id": str(candidate.get("id", "")),
            "trigger_hash": trigger_hash,
        },
    )
    response = _run_local_contract_validated_call(
        attempt_file=attempt_file,
        stage="probe_statement_repair",
        record_id=str(candidate.get("id", "")),
        scope="candidate",
        candidate_id=str(candidate.get("id", "")),
        invoke=lambda response_file, contract_retry: normalizer.repair(
            candidate,
            repair_request_file=request_file,
            artifact_files=_agent_files(paths),
            dry_run=bool(args.dry_run),
            response_file=response_file,
            contract_retry=contract_retry,
        ),
        validate=validate_response,
        locked_fields={
            "candidate_id": str(candidate.get("id", "")),
            "candidate_revision_hash": str(
                candidate.get("candidate_revision_hash", "")
            ),
            "trigger_hash": trigger_hash,
        },
        **_joint_attempt_context(
            args=args,
            paths=paths,
            role_key="problem_statement_normalizer",
            semantic_inputs={
                "candidate": candidate,
                "repair_request": request,
            },
        ),
    )
    failure = response.get("_agent_contract_failure")
    if isinstance(failure, dict):
        _set_candidate_terminal(
            candidate,
            status="invalidated",
            reason=(
                "Statement repair output contract failed after bounded repair: "
                + "; ".join(failure.get("validation_errors", []))
            ),
            artifacts=artifacts,
        )
        _checkpoint(paths, artifacts)
        return None

    repaired: dict[str, Any] | None = None
    if response.get("decision") == "repair":
        repaired = build_repaired_candidate(
            candidate,
            response,
            seed=seed,
            anchor=anchor,
            trigger_hash=trigger_hash,
        )
        artifacts["research_candidates"] = upsert_record(
            artifacts["research_candidates"], repaired
        )
    receipt = build_statement_repair_receipt(
        source_candidate=candidate,
        trigger_hash=trigger_hash,
        probe_failures=failures,
        response=response,
        repaired_candidate=repaired,
        validation_mode="dry_run" if args.dry_run else "live",
    )
    artifacts["problem_statement_repairs"] = _persist_statement_repair_receipt(
        paths["problem_statement_repairs"],
        receipt,
        records=artifacts["problem_statement_repairs"],
    )
    if repaired is not None:
        _prepare_frontier_revalidation(
            repaired,
            seed=seed,
            anchor=anchor,
            artifacts=artifacts,
        )
        repaired = next(
            item
            for item in artifacts["research_candidates"]
            if str(item.get("id", "")) == str(repaired.get("id", ""))
        )
    return repaired


def _resume_legacy_problem_statement_repairs(
    seed: dict[str, Any],
    *,
    anchor: dict[str, Any],
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    normalizer: ProblemStatementNormalizer,
    state: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
) -> bool:
    changed = False
    candidates = _joint_candidates_by_id(artifacts, state)
    active_count = max(
        len([item for item in state.get("active_candidate_ids", []) if str(item)]),
        sum(
            item.get("status") in {"active", "emit_ready"}
            for item in candidates.values()
        ),
    )
    for candidate in sorted(
        candidates.values(), key=lambda item: str(item.get("id", ""))
    ):
        if active_count >= int(args.max_active_candidates):
            break
        failures = legacy_repairable_probe_failures(candidate)
        if not failures or _statement_normalization_count(candidate) >= 1:
            continue
        accepted_challenge = any(
            challenge.get("decision") == "accept"
            and str((challenge.get("candidate_reference") or {}).get("id", ""))
            == str(candidate.get("id", ""))
            and str(
                (challenge.get("candidate_reference") or {}).get(
                    "revision_hash", ""
                )
            )
            == str(candidate.get("candidate_revision_hash", ""))
            for challenge in artifacts.get("candidate_challenges", [])
        )
        if not accepted_challenge:
            continue
        repaired = _run_problem_statement_normalization(
            candidate,
            failures=failures,
            seed=seed,
            anchor=anchor,
            args=args,
            paths=paths,
            normalizer=normalizer,
            artifacts=artifacts,
        )
        if repaired is not None:
            changed = True
            active_count += 1
    return changed


def _joint_semi_open_repair_invariant_errors(
    repaired: dict[str, Any], previous: dict[str, Any]
) -> list[str]:
    errors: list[str] = []
    for field in (
        "id",
        "raw_seed_reference",
        "mechanism_bundle_reference",
        "frontier_item_reference",
        "global_impact_path",
        "outcome_effects",
        "formal_context",
        "positive_target",
        "refutation_target",
        "target_reduction",
        "open_obligations",
        "value_contract",
        "difficulty_contract",
        "scope_and_assumptions",
    ):
        if repaired.get(field) != previous.get(field):
            errors.append(f"semi-open lightweight repair must preserve {field}")
    previous_theoremization = previous.get("theoremization")
    repaired_theoremization = repaired.get("theoremization")
    if isinstance(previous_theoremization, dict) and isinstance(
        repaired_theoremization, dict
    ) and repaired_theoremization.get("assumptions") != previous_theoremization.get(
        "assumptions"
    ):
        errors.append("semi-open lightweight repair must preserve theorem assumptions")
    return errors




def _finalize_joint_candidates(
    seed: dict[str, Any],
    *,
    anchor: dict[str, Any],
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    memory: RunMemory,
    blackboard: BranchBlackboard,
    branch_id: str,
    state: dict[str, Any],
    statement_normalizer: ProblemStatementNormalizer,
    artifacts: dict[str, list[dict[str, Any]]],
) -> list[str]:
    """Finalize accepted candidates directly as v9 semi-open problems."""
    candidates = _joint_candidates_by_id(artifacts, state)
    existing_tasks = [
        item
        for item in artifacts["semi_open_problem_tasks"]
        if item.get("status") == "accepted"
        and item.get("schema_version") == DIRECT_SOP_SCHEMA_VERSION
        and str((item.get("raw_seed_reference") or {}).get("id", ""))
        == str(seed.get("id", ""))
    ]
    emitted_ids = [str(item.get("id", "")) for item in existing_tasks]
    emitted_candidate_ids = {
        str((item.get("candidate_reference") or {}).get("id", ""))
        for item in existing_tasks
    }
    pending = [
        item
        for item in candidates.values()
        if item.get("status") == "accepted"
        and str(item.get("id", "")) not in emitted_candidate_ids
    ]
    probe_passed: list[tuple[dict[str, Any], dict[str, Any]]] = []

    for candidate in sorted(pending, key=lambda item: str(item.get("id", ""))):
        coverage_assessment = _latest_joint_coverage_assessment(
            candidate, artifacts, decision="substantive_partial"
        )
        if coverage_assessment is None:
            _set_candidate_terminal(
                candidate,
                status="rejected",
                reason="accepted candidate has no current substantive partial-support assessment",
                artifacts=artifacts,
            )
            continue
        accept_challenges = _matching_current_accept_challenges(
            candidate,
            coverage_assessment=coverage_assessment,
            artifacts=artifacts,
        )
        if len(accept_challenges) != 1:
            _set_candidate_terminal(
                candidate,
                status="rejected",
                reason=(
                    "accepted candidate requires exactly one current Final Challenger "
                    "accept"
                ),
                artifacts=artifacts,
            )
            continue

        selected_ids = [
            str(item)
            for item in coverage_assessment.get("selected_mechanism_ids", [])
            if str(item)
        ]
        joint_by_id = {
            str(item.get("id", "")): item
            for item in artifacts["joint_mechanisms"]
            if isinstance(item, dict)
        }
        selected_mechanisms = [
            joint_by_id[item_id] for item_id in selected_ids if item_id in joint_by_id
        ]
        if len(selected_mechanisms) != len(selected_ids) or any(
            item.get("status") != "accepted" for item in selected_mechanisms
        ):
            _set_candidate_terminal(
                candidate,
                status="rejected",
                reason="coverage-selected accepted mechanism lineage is incomplete",
                artifacts=artifacts,
            )
            continue

        try:
            direct_task = build_direct_sop(
                candidate,
                seed=seed,
                anchor=anchor,
                coverage_assessment=coverage_assessment,
                joint_mechanisms=selected_mechanisms,
                final_challenge=accept_challenges[0],
            )
        except DirectSOPError as exc:
            _set_candidate_terminal(
                candidate,
                status="rejected",
                reason=f"direct SOP construction failed: {exc}",
                artifacts=artifacts,
            )
            continue

        previous_task = next(
            (
                item
                for item in artifacts["semi_open_problem_tasks"]
                if item.get("schema_version") == DIRECT_SOP_SCHEMA_VERSION
                and str((item.get("candidate_reference") or {}).get("id", ""))
                == str(candidate.get("id", ""))
                and str(
                    (item.get("candidate_reference") or {}).get(
                        "revision_hash", ""
                    )
                )
                == str(candidate.get("candidate_revision_hash", ""))
            ),
            None,
        )
        if previous_task is not None:
            direct_task = copy.deepcopy(previous_task)
        direct_task["status"] = "candidate"
        direct_task["validation_mode"] = "dry_run" if args.dry_run else "live"
        direct_task["acceptance_state"] = (
            "fixture" if args.dry_run else "accepted"
        )
        direct_task = refresh_direct_sop_hash(direct_task)
        artifacts["semi_open_problem_tasks"] = upsert_record(
            artifacts["semi_open_problem_tasks"], direct_task
        )
        _checkpoint(paths, artifacts)

        direct_errors = direct_sop_errors(
            direct_task,
            candidate=candidate,
            seed=seed,
            anchor=anchor,
            coverage_assessment=coverage_assessment,
            joint_mechanisms=selected_mechanisms,
            final_challenge=accept_challenges[0],
            require_probe=False,
        )
        if direct_errors:
            direct_task["status"] = "invalidated"
            direct_task["acceptance_state"] = "invalidated"
            direct_task.setdefault("metadata", {})["direct_sop_rejection"] = {
                "blocking_findings": direct_errors,
            }
            direct_task = refresh_direct_sop_hash(direct_task)
            artifacts["semi_open_problem_tasks"] = upsert_record(
                artifacts["semi_open_problem_tasks"], direct_task
            )
            _set_candidate_terminal(
                candidate,
                status="rejected",
                reason=direct_errors[0],
                artifacts=artifacts,
            )
            _checkpoint(paths, artifacts)
            continue

        stored_probe = direct_task.get("prover_probe")
        probe_is_current = bool(
            isinstance(stored_probe, dict)
            and str(stored_probe.get("record_id", ""))
            == str(direct_task.get("id", ""))
            and str(stored_probe.get("input_revision_hash", ""))
            == prover_probe_input_revision_hash(direct_task)
            and not _prover_probe_receipt_errors(
                stored_probe,
                record_id=str(direct_task.get("id", "")),
                record=direct_task,
            )
        )
        if not probe_is_current:
            probe = run_prover_probe(
                direct_task,
                dry_run=bool(args.dry_run),
                source_pack_file=paths["source_pack"],
                artifact_files=_agent_files(paths),
                memory_files=_memory_files(paths, blackboard, branch_id, args),
                counts={
                    "blind": int(args.blind_probes),
                    "refute": int(args.refute_probes),
                    "assisted": 0,
                },
                protocol="lean",
                gate_policy="difficult_open_problem/v2",
            )
            direct_task["prover_probe"] = probe
            direct_task = refresh_direct_sop_hash(direct_task)
            artifacts["semi_open_problem_tasks"] = upsert_record(
                artifacts["semi_open_problem_tasks"], direct_task
            )
            _checkpoint(paths, artifacts)
        else:
            probe = stored_probe

        resolution_attempts = [
            item
            for item in probe.get("attempts", [])
            if isinstance(item, dict)
            and item.get("outcome") in {"solved", "counterexample_found"}
        ]
        if resolution_attempts:
            counterexamples = [
                item
                for item in resolution_attempts
                if item.get("outcome") == "counterexample_found"
            ]
            blind_solutions = [
                item
                for item in resolution_attempts
                if item.get("mode") == "blind" and item.get("outcome") == "solved"
            ]
            other_solutions = [
                item
                for item in resolution_attempts
                if item not in counterexamples and item not in blind_solutions
            ]
            hardening_count = int(
                (candidate.get("search_control") or {}).get(
                    "prover_hardening_count", 0
                )
                or 0
            )
            should_harden = bool(
                blind_solutions
                and not counterexamples
                and not other_solutions
                and hardening_count < 1
            )
            reason = (
                "The first blind prover completed the candidate; return it to "
                "Explorer for one frontier hardening."
                if should_harden
                else "Prover probe produced a resolution candidate."
            )
            direct_task["status"] = "invalidated"
            direct_task["acceptance_state"] = "invalidated"
            direct_task.setdefault("metadata", {})[
                "prover_hardening" if should_harden else "resolution_quarantine"
            ] = {
                "reason": reason,
                "attempts": copy.deepcopy(resolution_attempts),
            }
            direct_task = refresh_direct_sop_hash(direct_task)
            artifacts["semi_open_problem_tasks"] = upsert_record(
                artifacts["semi_open_problem_tasks"], direct_task
            )
            if should_harden:
                _reopen_candidate_after_blind_solution(
                    candidate,
                    coverage_assessment=coverage_assessment,
                    probe=probe,
                    artifacts=artifacts,
                )
            else:
                _record_resolution_candidate(
                    candidate,
                    reason=reason,
                    artifacts=artifacts,
                    probe=probe,
                )
            _checkpoint(paths, artifacts)
            continue

        statement_failures = repairable_probe_failures(probe)
        if statement_failures and _statement_normalization_count(candidate) < 1:
            repaired_candidate = _run_problem_statement_normalization(
                candidate,
                failures=statement_failures,
                seed=seed,
                anchor=anchor,
                args=args,
                paths=paths,
                normalizer=statement_normalizer,
                artifacts=artifacts,
            )
            if repaired_candidate is not None:
                direct_task["status"] = "invalidated"
                direct_task["acceptance_state"] = "invalidated"
                direct_task.setdefault("metadata", {})["statement_normalization"] = {
                    "reason": "Prover probe found a repairable statement defect.",
                    "probe_failures": statement_failures,
                    "repaired_candidate_revision_hash": str(
                        repaired_candidate.get("candidate_revision_hash", "")
                    ),
                }
                direct_task = refresh_direct_sop_hash(direct_task)
                artifacts["semi_open_problem_tasks"] = upsert_record(
                    artifacts["semi_open_problem_tasks"], direct_task
                )
                _checkpoint(paths, artifacts)
                continue

        probe_errors = _prover_probe_receipt_errors(
            probe,
            record_id=str(direct_task.get("id", "")),
            record=direct_task,
        )
        if probe_errors:
            direct_task["status"] = "invalidated"
            direct_task["acceptance_state"] = "invalidated"
            direct_task.setdefault("metadata", {})["probe_rejection"] = {
                "blocking_findings": probe_errors,
            }
            direct_task = refresh_direct_sop_hash(direct_task)
            artifacts["semi_open_problem_tasks"] = upsert_record(
                artifacts["semi_open_problem_tasks"], direct_task
            )
            _set_candidate_terminal(
                candidate,
                status="rejected",
                reason=probe_errors[0],
                artifacts=artifacts,
            )
            _checkpoint(paths, artifacts)
            continue
        probe_passed.append((candidate, direct_task))

    existing_keys = {
        candidate_deduplication_key(
            candidates[candidate_id],
            _coverage_selected_joint_mechanisms(
                candidates[candidate_id], artifacts=artifacts
            ),
        )
        for candidate_id in emitted_candidate_ids
        if candidate_id in candidates
    }
    grouped: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = {}
    for item in probe_passed:
        grouped.setdefault(
            candidate_deduplication_key(
                item[0],
                _coverage_selected_joint_mechanisms(item[0], artifacts=artifacts),
            ),
            [],
        ).append(item)
    deduplicated: list[tuple[dict[str, Any], dict[str, Any]]] = []
    duplicates: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for key in sorted(grouped):
        ranked = sorted(
            grouped[key],
            key=lambda item: candidate_evidence_rank(
                item[0],
                _coverage_selected_joint_mechanisms(item[0], artifacts=artifacts),
            ),
        )
        if key in existing_keys:
            duplicates.extend(ranked)
            continue
        deduplicated.append(ranked[0])
        duplicates.extend(ranked[1:])
    available = max(0, int(args.max_output_tasks_per_seed) - len(existing_tasks))
    deduplicated.sort(
        key=lambda item: candidate_evidence_rank(
            item[0],
            _coverage_selected_joint_mechanisms(item[0], artifacts=artifacts),
        )
    )
    winners = deduplicated[:available]
    duplicates.extend(deduplicated[available:])

    for candidate, direct_task in duplicates:
        _set_candidate_terminal(
            candidate,
            status="rejected",
            reason="semantic duplicate or per-seed output budget exceeded",
            artifacts=artifacts,
        )
        direct_task["status"] = "invalidated"
        direct_task["acceptance_state"] = "invalidated"
        direct_task = refresh_direct_sop_hash(direct_task)
        artifacts["semi_open_problem_tasks"] = upsert_record(
            artifacts["semi_open_problem_tasks"], direct_task
        )

    for candidate, direct_task in winners:
        direct_task["status"] = "accepted"
        direct_task["validation_mode"] = "dry_run" if args.dry_run else "live"
        direct_task["acceptance_state"] = "fixture" if args.dry_run else "accepted"
        direct_task = refresh_direct_sop_hash(direct_task)
        accepted_errors = direct_sop_errors(direct_task, require_probe=True)
        accepted_errors.extend(
            _prover_probe_receipt_errors(
                direct_task.get("prover_probe"),
                record_id=str(direct_task.get("id", "")),
                record=direct_task,
            )
        )
        if accepted_errors:
            direct_task["status"] = "invalidated"
            direct_task["acceptance_state"] = "invalidated"
            direct_task = refresh_direct_sop_hash(direct_task)
            artifacts["semi_open_problem_tasks"] = upsert_record(
                artifacts["semi_open_problem_tasks"], direct_task
            )
            _set_candidate_terminal(
                candidate,
                status="rejected",
                reason=accepted_errors[0],
                artifacts=artifacts,
            )
            continue
        artifacts["semi_open_problem_tasks"] = upsert_record(
            artifacts["semi_open_problem_tasks"], direct_task
        )
        artifacts["research_candidates"] = upsert_record(
            artifacts["research_candidates"], candidate
        )
        _record_direct_sop_promotion(
            direct_task,
            final_challenge_reference=direct_task["final_challenge_reference"],
            artifacts=artifacts,
            paths=paths,
            memory=memory,
            blackboard=blackboard,
            branch_id=branch_id,
        )
        emitted_ids.append(str(direct_task.get("id", "")))
        _checkpoint(paths, artifacts)
    return list(dict.fromkeys(emitted_ids))


def _record_direct_sop_promotion(
    record: dict[str, Any],
    *,
    final_challenge_reference: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
    paths: dict[str, pathlib.Path],
    memory: RunMemory,
    blackboard: BranchBlackboard,
    branch_id: str,
) -> None:
    revision_hash = _record_revision_hash(record)
    if any(
        item.get("stage") == "semi_open_problem"
        and str(item.get("record_id", "")) == str(record.get("id", ""))
        and str(item.get("record_revision_hash", "")) == revision_hash
        for item in artifacts["promotion_receipts"]
    ):
        return
    decision = {
        "decision": "promote",
        "stage": "semi_open_problem",
        "record_id": str(record.get("id", "")),
        "input_revision_hash": revision_hash,
        "attempt": 1,
        "repair_instructions": [],
        "blocking_findings": [],
        "warnings_to_carry": [],
        "strongest_objection": "",
        "decision_reason": (
            "Direct SOP preserves the accepted candidate, current partial-support "
            "coverage, Final Challenger acceptance, and passing prover gate."
        ),
        "final_challenge_reference": copy.deepcopy(final_challenge_reference),
    }
    _record_decision(
        decision,
        record,
        artifacts,
        paths,
        memory,
        blackboard,
        branch_id,
    )




def _joint_candidate_reference(record: dict[str, Any]) -> dict[str, Any]:
    direct = record.get("candidate_reference")
    if isinstance(direct, dict):
        return direct
    metadata = record.get("metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    reference = metadata.get("joint_candidate_reference")
    return reference if isinstance(reference, dict) else {}


def _invalidate_joint_projection(
    projected: dict[str, Any],
    *,
    artifacts: dict[str, list[dict[str, Any]]],
    reason: str,
    preserve_task: dict[str, Any] | None = None,
) -> None:
    """Remove a rejected candidate's transient compatibility projection.

    Joint candidates, challenges, critic decisions, and resolution records are
    the durable audit trail. The projected v3/v6 artifacts are the public
    handoff view, so retaining an invalidated alternative there would leave an
    orphaned target chain and make checkpoint recovery republish it.
    """

    del reason, preserve_task
    mappings = (
        ("target_capability_contract", "target_capability_contracts"),
        ("frontier_item", "frontier_items"),
        ("mechanism_bundle", "mechanism_bundles"),
        ("semi_open_problem", "semi_open_problem_tasks"),
    )
    for projection_key, artifact_key in mappings:
        projected_id = str(projected[projection_key].get("id", ""))
        artifacts[artifact_key] = [
            record
            for record in artifacts[artifact_key]
            if str(record.get("id", "")) != projected_id
        ]
    mechanism_ids = {
        str(mechanism.get("id", ""))
        for mechanism in projected.get("mechanisms", [])
        if str(mechanism.get("id", ""))
    }
    artifacts["mechanisms"] = [
        mechanism
        for mechanism in artifacts["mechanisms"]
        if str(mechanism.get("id", "")) not in mechanism_ids
    ]
    request_ids = {
        str(request.get("id", ""))
        for request in projected.get("mechanism_support_requests", [])
        if str(request.get("id", ""))
    }
    artifacts["mechanism_support_requests"] = [
        request
        for request in artifacts["mechanism_support_requests"]
        if str(request.get("id", "")) not in request_ids
    ]
    artifacts["mechanism_relations"] = [
        relation
        for relation in artifacts["mechanism_relations"]
        if str(relation.get("source_mechanism_id", "")) not in mechanism_ids
        and str(relation.get("target_mechanism_id", "")) not in mechanism_ids
    ]




def _deterministic_projection_promotion_decision(
    *,
    stage: str,
    record: dict[str, Any],
    action: str,
) -> dict[str, Any]:
    return {
        "decision": action,
        "stage": stage,
        "record_id": str(record.get("id", "")),
        "input_revision_hash": _record_revision_hash(record),
        "attempt": 1,
        "repair_instructions": [],
        "blocking_findings": [],
        "warnings_to_carry": [],
        "strongest_objection": "",
        "decision_reason": (
            "Deterministic compatibility projection of a Final-Challenger-accepted "
            "joint candidate."
        ),
    }


def _ensure_seed_generation_plan(
    *,
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    source_pack: dict[str, Any],
    planner: SeedPortfolioPlanner,
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    requested = max(1, int(args.num_seeds))
    source_hash = canonical_hash(source_pack)
    existing = next(
        (
            item
            for item in reversed(artifacts["seed_generation_plans"])
            if int(item.get("requested_seed_count", 0) or 0) == requested
            and str(item.get("source_pack_hash", "")) == source_hash
        ),
        None,
    )
    if existing is not None:
        return existing
    existing_seeds = _portfolio_seed_records(
        artifacts,
        requested=requested,
        selected_seed_id="",
    )
    if len(existing_seeds) >= requested:
        raw = _seed_plan_from_existing_records(existing_seeds[:requested])
    else:
        attempt_file = _joint_attempt_file(
            paths,
            "seed-portfolio-plan",
            "global-portfolio",
            f"{source_hash}-{requested}",
        )
        write_json_file(
            attempt_file.parent / "ready.json",
            {
                "schema_version": "joint_agent_attempt/v1",
                "kind": "seed-portfolio-plan",
                "requested_seed_count": requested,
            },
        )
        raw = _run_contract_validated_call(
            attempt_file=attempt_file,
            stage="seed_portfolio_plan",
            record_id=f"portfolio-{source_hash[:12]}",
            invoke=lambda response_file, contract_retry: planner.plan(
                requested_seed_count=requested,
                artifact_files=_agent_files(paths),
                dry_run=bool(args.dry_run),
                source_pack_file=paths["source_pack"],
                response_file=response_file,
                contract_retry=contract_retry,
            ),
            validate=lambda value: _seed_portfolio_plan_errors(
                value, requested=requested
            ),
            locked_fields={"requested_seed_count": requested},
            **_joint_attempt_context(
                args=args,
                paths=paths,
                role_key="seed_portfolio_plan",
                semantic_inputs={
                    "requested_seed_count": requested,
                    "source_pack": source_pack,
                },
            ),
        )
    plan = {
        "id": f"seed-generation-plan::{source_hash[:12]}::{requested}",
        "schema_version": SEED_GENERATION_PLAN_SCHEMA_VERSION,
        "requested_seed_count": requested,
        "source_pack_hash": source_hash,
        "seed_briefs": copy.deepcopy(raw.get("seed_briefs", [])),
        "portfolio_rationale": str(raw.get("portfolio_rationale", "")),
        "status": "current",
    }
    plan["plan_hash"] = canonical_runtime_hash(plan)
    artifacts["seed_generation_plans"] = upsert_record(
        artifacts["seed_generation_plans"], plan
    )
    _checkpoint(paths, artifacts)
    return plan


def _seed_portfolio_plan_errors(
    value: Any, *, requested: int
) -> list[str]:
    if not isinstance(value, dict):
        return ["seed portfolio response must be an object"]
    errors: list[str] = []
    briefs = value.get("seed_briefs")
    if not isinstance(briefs, list) or len(briefs) != requested:
        return [f"seed portfolio must contain exactly {requested} slot briefs"]
    slots: list[int] = []
    for index, brief in enumerate(briefs):
        if not isinstance(brief, dict):
            errors.append(f"seed brief {index + 1} must be an object")
            continue
        try:
            slot = int(brief.get("slot", 0) or 0)
        except (TypeError, ValueError):
            slot = 0
        slots.append(slot)
        for field in ("title", "source_focus", "route_type", "novelty_axis"):
            if not str(brief.get(field, "")).strip():
                errors.append(f"seed brief slot {slot or index + 1} requires {field}")
        avoid = brief.get("avoid_overlap_with_slots")
        if not isinstance(avoid, list):
            errors.append(
                f"seed brief slot {slot or index + 1} avoid list must be an array"
            )
            continue
        normalized_avoid: list[int] = []
        for item in avoid:
            try:
                normalized_avoid.append(int(item))
            except (TypeError, ValueError):
                normalized_avoid.append(0)
        if (
            len(normalized_avoid) != len(set(normalized_avoid))
            or slot in normalized_avoid
            or any(item < 1 or item > requested for item in normalized_avoid)
        ):
            errors.append(
                f"seed brief slot {slot or index + 1} avoid list is invalid"
            )
    if slots != list(range(1, requested + 1)):
        errors.append("seed portfolio slot numbers must be exactly 1..requested")
    if not str(value.get("portfolio_rationale", "")).strip():
        errors.append("seed portfolio rationale is required")
    return list(dict.fromkeys(errors))


def _seed_plan_from_existing_records(
    seeds: list[dict[str, Any]],
) -> dict[str, Any]:
    briefs: list[dict[str, Any]] = []
    for position, seed in enumerate(seeds, start=1):
        metadata = seed.get("metadata") if isinstance(seed.get("metadata"), dict) else {}
        readiness = (
            seed.get("readiness")
            if isinstance(seed.get("readiness"), dict)
            else {}
        )
        boundary = (
            seed.get("source_boundary")
            if isinstance(seed.get("source_boundary"), dict)
            else {}
        )
        slot = int(metadata.get("seed_slot", position) or position)
        briefs.append(
            {
                "slot": slot,
                "title": str(seed.get("title") or f"Existing seed slot {slot}"),
                "source_focus": str(
                    boundary.get("minimal_delta")
                    or seed.get("source_gap")
                    or seed.get("title")
                    or f"existing-seed-{slot}"
                ),
                "route_type": str(readiness.get("route_type") or "existing_seed"),
                "novelty_axis": str(
                    boundary.get("minimal_delta")
                    or seed.get("raw_conjecture")
                    or f"existing-seed-{slot}"
                ),
                "avoid_overlap_with_slots": list(range(1, slot)),
            }
        )
    return {
        "seed_briefs": briefs,
        "portfolio_rationale": (
            "Model-free plan reconstructed from explicitly supplied or committed raw seeds."
        ),
    }


def _ensure_raw_seeds(
    *,
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    source_pack: dict[str, Any],
    memory: RunMemory,
    scout: RawSeedScout,
    artifacts: dict[str, list[dict[str, Any]]],
    parallel_workers: int,
    seed_plan: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    requested = max(0, int(args.num_seeds))
    failure_file = paths["parallel"].parent / "raw_seed_generation_failures.json"
    claimed_indices: set[int] = set()
    for position, seed in enumerate(artifacts["raw_seeds"]):
        metadata = seed.get("metadata") if isinstance(seed.get("metadata"), dict) else {}
        raw_slot = metadata.get("seed_slot")
        raw_index = (
            int(raw_slot) - 1
            if str(raw_slot).isdigit() and int(raw_slot) > 0
            else metadata.get("generation_index")
        )
        try:
            index = int(raw_index)
        except (TypeError, ValueError):
            index = position if position < requested else -1
        if 0 <= index < requested:
            metadata.setdefault("generation_index", index)
            metadata.setdefault("seed_slot", index + 1)
            metadata.setdefault("seed_slot_attempt", 1)
            seed["metadata"] = metadata
            claimed_indices.add(index)
    missing_indices = [index for index in range(requested) if index not in claimed_indices]
    if not missing_indices:
        failure_file.unlink(missing_ok=True)
        return artifacts["raw_seeds"]
    generate_method = getattr(scout, "generate", None)
    generate_implementation = getattr(generate_method, "__func__", generate_method)
    uses_custom_batch_generator = (
        callable(generate_method)
        and generate_implementation is not _DEFAULT_RAW_SEED_GENERATE
    )
    if uses_custom_batch_generator or not callable(getattr(scout, "generate_one", None)):
        generated = scout.generate(
            source_pack,
            num_seeds=requested,
            memory_context=memory.compact(stage="raw_seed"),
            dry_run=bool(args.dry_run),
            memory_files=_run_level_reference_files(paths, args),
            source_pack_path=paths["source_pack"],
        )
        for index, seed in enumerate(generated):
            metadata = dict(seed.get("metadata", {}))
            metadata.setdefault("generation_index", index)
            metadata.setdefault("seed_slot", index + 1)
            metadata.setdefault("seed_slot_attempt", 1)
            seed["metadata"] = metadata
            artifacts["raw_seeds"] = upsert_record(artifacts["raw_seeds"], seed)
            _checkpoint(paths, artifacts)
        failure_file.unlink(missing_ok=True)
        return artifacts["raw_seeds"]

    def generate(index: int) -> dict[str, Any]:
        seed = scout.generate_one(
            seed_index=index,
            source_pack=source_pack,
            dry_run=bool(args.dry_run),
            memory_files=_run_level_reference_files(paths, args),
            source_pack_path=paths["source_pack"],
            seed_slot=index + 1,
            seed_plan_file=paths["seed_generation_plans"],
        )
        metadata = (
            dict(seed.get("metadata", {}))
            if isinstance(seed.get("metadata"), dict)
            else {}
        )
        metadata["generation_index"] = index
        metadata["seed_slot"] = index + 1
        metadata["seed_slot_attempt"] = int(
            metadata.get("seed_slot_attempt", 1) or 1
        )
        seed["metadata"] = metadata
        return seed

    workers = min(max(1, parallel_workers), len(missing_indices))
    if workers == 1:
        failures: list[dict[str, Any]] = []
        for index in missing_indices:
            try:
                seed = generate(index)
            except RetrievalPolicyError as exc:
                failures.append(
                    {
                        "seed_index": index,
                        "seed_slot": index + 1,
                        "error_type": type(exc).__name__,
                        "error": str(exc),
                    }
                )
                continue
            artifacts["raw_seeds"] = upsert_record(artifacts["raw_seeds"], seed)
            _checkpoint(paths, artifacts)
        if failures:
            write_json_file(
                failure_file,
                {
                    "schema_version": "raw_seed_generation_failure_summary/v1",
                    "failures": failures,
                },
            )
        else:
            failure_file.unlink(missing_ok=True)
        return artifacts["raw_seeds"]

    executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="seed-generate")
    futures: dict[Future[dict[str, Any]], int] = {
        executor.submit(generate, index): index for index in missing_indices
    }
    failures: list[dict[str, Any]] = []
    try:
        for future in as_completed(futures):
            index = futures[future]
            try:
                seed = future.result()
            except (KeyboardInterrupt, SystemExit):
                cancel_pending_codex_calls()
                for pending in futures:
                    pending.cancel()
                raise
            except Exception as exc:
                failures.append(
                    {
                        "seed_index": index,
                        "seed_slot": index + 1,
                        "error_type": type(exc).__name__,
                        "error": str(exc),
                    }
                )
                continue
            artifacts["raw_seeds"] = upsert_record(artifacts["raw_seeds"], seed)
            _checkpoint(paths, artifacts)
    finally:
        executor.shutdown(wait=True)
    if failures:
        write_json_file(
            failure_file,
            {
                "schema_version": "raw_seed_generation_failure_summary/v1",
                "failures": failures,
            },
        )
        fatal_failures = [
            item
            for item in failures
            if item["error_type"] != RetrievalPolicyError.__name__
        ]
        if not fatal_failures:
            return artifacts["raw_seeds"]
        raise RuntimeError(
            "parallel raw-seed generation failed after successful siblings were "
            "checkpointed: "
            + "; ".join(
                f"slot {item['seed_slot']}: {item['error']}"
                for item in fatal_failures
            )
            + f" (details={failure_file})"
        )
    failure_file.unlink(missing_ok=True)
    return artifacts["raw_seeds"]


def _run_seed_branches_parallel(
    *,
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    artifacts: dict[str, list[dict[str, Any]]],
    seeds: list[dict[str, Any]],
    retrieval_identity: dict[str, Any],
    retrieval_policy: dict[str, Any],
) -> dict[str, list[dict[str, Any]]]:
    workers = min(max(1, int(args.parallel)), len(seeds))
    attempts = [
        _prepare_parallel_attempt(
            args=args,
            paths=paths,
            artifacts=artifacts,
            seed=seed,
            retrieval_identity=retrieval_identity,
            retrieval_policy=retrieval_policy,
        )
        for seed in seeds
    ]
    executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="seed-branch")
    futures: dict[Future[dict[str, Any]], dict[str, Any]] = {
        executor.submit(_run_parallel_attempt, args, attempt): attempt
        for attempt in attempts
    }
    failures: list[dict[str, Any]] = []
    failure_file = paths["parallel"].parent / "parallel_failures.json"
    try:
        for future in as_completed(futures):
            source_attempt = futures[future]
            try:
                attempt = future.result()
            except (KeyboardInterrupt, SystemExit):
                cancel_pending_codex_calls()
                for pending in futures:
                    pending.cancel()
                executor.shutdown(wait=True, cancel_futures=True)
                raise
            except Exception as exc:
                failure = {
                    "seed_id": str(source_attempt.get("seed_id", "")),
                    "attempt_root": str(source_attempt.get("root", "")),
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                    "stage": str(getattr(exc, "stage", "")),
                    "candidate_id": str(getattr(exc, "candidate_id", "")),
                    "retryable": not isinstance(exc, JointProjectionError),
                }
                if isinstance(exc, AgentContractError):
                    failure.update(
                        {
                            "stage": exc.stage,
                            "record_id": exc.record_id,
                            "validation_errors": exc.errors,
                            "response_file": str(exc.response_file),
                            "validation_file": str(exc.validation_file),
                        }
                    )
                failures.append(failure)
                continue
            artifacts = _merge_parallel_attempt(paths, artifacts, attempt)
            _checkpoint(paths, artifacts)
            _mark_parallel_attempt_merged(attempt, status="completed")
    finally:
        executor.shutdown(wait=True)
    if failures:
        write_json_file(
            failure_file,
            {
                "schema_version": "parallel_failure_summary/v1",
                "failures": failures,
            },
        )
        error_type = (
            NonRetryablePipelineError
            if any(not item.get("retryable", True) for item in failures)
            else RuntimeError
        )
        raise error_type(
            "parallel seed branches failed after successful siblings were merged: "
            + "; ".join(
                f"{item['seed_id']}: {item['error']}" for item in failures
            )
            + f" (details={failure_file})"
        )
    failure_file.unlink(missing_ok=True)
    return artifacts


def _prepare_parallel_attempt(
    *,
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    artifacts: dict[str, list[dict[str, Any]]],
    seed: dict[str, Any],
    retrieval_identity: dict[str, Any],
    retrieval_policy: dict[str, Any],
) -> dict[str, Any]:
    seed_review_only = bool(getattr(args, "_seed_review_only", False))
    run_to_completion = not seed_review_only
    branch_root = paths["parallel"] / _slug(branch_id_for_seed(seed))
    branch_root.mkdir(parents=True, exist_ok=True)
    attempt_numbers = []
    for item in branch_root.glob("attempt-*"):
        try:
            attempt_numbers.append(int(item.name.split("-", 1)[1]))
        except (IndexError, ValueError):
            continue
    attempt_number = max(attempt_numbers, default=0) + 1
    attempt_root = branch_root / f"attempt-{attempt_number:06d}"
    attempt_output = attempt_root / "output"
    attempt_paths = _artifact_paths(
        attempt_output,
        attempt_output / "work",
    )
    local_artifacts = copy.deepcopy(artifacts)
    _checkpoint(attempt_paths, local_artifacts)
    baseline_file = attempt_root / "baseline_artifacts.json"
    write_json_file(baseline_file, local_artifacts)
    write_jsonl(attempt_paths["memory"], read_jsonl(paths["memory"]))
    write_jsonl(attempt_paths["retrieval_trace"], [])
    if paths["manifest"].exists():
        write_json_file(attempt_paths["manifest"], read_json_file(paths["manifest"]))
    ready_file = attempt_root / "ready.json"
    write_json_file(
        ready_file,
        {
            "schema_version": "parallel_seed_attempt/v1",
            "seed_id": str(seed.get("id", "")),
            "attempt": attempt_number,
            "seed_review_only": seed_review_only,
            "run_to_completion": run_to_completion,
            "portfolio_wave": int(getattr(args, "_portfolio_wave", 0) or 0),
        },
    )
    return {
        "root": attempt_root,
        "paths": attempt_paths,
        "baseline_file": baseline_file,
        "seed_id": str(seed.get("id", "")),
        "seed_review_only": seed_review_only,
        "run_to_completion": run_to_completion,
        "portfolio_wave": int(getattr(args, "_portfolio_wave", 0) or 0),
        "retrieval_identity": copy.deepcopy(retrieval_identity),
        "retrieval_policy": copy.deepcopy(retrieval_policy),
    }


def _run_parallel_attempt(
    parent_args: argparse.Namespace,
    attempt: dict[str, Any],
) -> dict[str, Any]:
    worker_args = argparse.Namespace(**vars(parent_args))
    worker_args.output_dir = str(attempt["paths"]["raw_seeds"].parent)
    worker_args.resume = True
    worker_args.raw_seed_input = ""
    worker_args.parallel = 1
    worker_args._parallel_worker = True
    worker_args._portfolio_single_wave = not bool(
        attempt.get("run_to_completion", True)
    )
    worker_args._parallel_seed_id = str(attempt["seed_id"])
    worker_args._seed_review_only = bool(attempt.get("seed_review_only", False))
    worker_args._portfolio_wave = int(attempt.get("portfolio_wave", 0) or 0)
    worker_args._parallel_retrieval_identity = copy.deepcopy(
        attempt["retrieval_identity"]
    )
    worker_args._parallel_retrieval_policy = copy.deepcopy(attempt["retrieval_policy"])
    parent_paths = _artifact_paths(
        pathlib.Path(parent_args.output_dir),
        pathlib.Path(parent_args.output_dir) / "work",
    )
    worker_args._parallel_shared_paths = {
        "source_pack": str(parent_paths["source_pack"]),
        "retrieval_index": str(parent_paths["retrieval_index"]),
    }
    run(worker_args)
    checkpoint_id = _checkpoint_id_from_current(attempt["paths"])
    write_json_file(
        pathlib.Path(attempt["root"]) / "completed.json",
        {
            "schema_version": "parallel_seed_attempt_completion/v1",
            "seed_id": str(attempt["seed_id"]),
            "checkpoint_id": checkpoint_id,
        },
    )
    return attempt


def _recover_parallel_attempts(
    paths: dict[str, pathlib.Path],
    artifacts: dict[str, list[dict[str, Any]]],
    *,
    args: argparse.Namespace | None = None,
    retrieval_identity: dict[str, Any] | None = None,
    retrieval_policy: dict[str, Any] | None = None,
) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    recovered: list[dict[str, Any]] = []
    parallel_root = paths.get("parallel")
    if parallel_root is None or not parallel_root.exists():
        return artifacts, recovered
    for ready_file in sorted(parallel_root.glob("*/attempt-*/ready.json")):
        attempt_root = ready_file.parent
        if (attempt_root / "merged.json").exists():
            continue
        attempt_paths = _artifact_paths(
            attempt_root / "output",
            attempt_root / "output" / "work",
        )
        baseline_file = attempt_root / "baseline_artifacts.json"
        if (
            not baseline_file.exists()
            or not attempt_paths["checkpoint_current"].exists()
        ):
            continue
        ready = read_json_file(ready_file)
        if not isinstance(ready, dict) or ready.get("schema_version") != (
            "parallel_seed_attempt/v1"
        ):
            raise RuntimeError(f"invalid parallel attempt marker: {ready_file}")
        seed_id = str(ready.get("seed_id", ""))
        baseline_payload = read_json_file(baseline_file)
        if not isinstance(baseline_payload, dict):
            raise RuntimeError(f"invalid parallel baseline: {baseline_file}")
        inferred_seed_review = not any(
            str(item.get("id", "")) == seed_id
            for item in baseline_payload.get("repaired_raw_seeds", [])
            if isinstance(item, dict)
        )
        attempt = {
            "root": attempt_root,
            "paths": attempt_paths,
            "baseline_file": baseline_file,
            "seed_id": seed_id,
            "seed_review_only": bool(
                ready.get("seed_review_only", inferred_seed_review)
            ),
            "run_to_completion": bool(
                ready.get(
                    "run_to_completion",
                    not bool(ready.get("seed_review_only", inferred_seed_review)),
                )
            ),
            "portfolio_wave": int(ready.get("portfolio_wave", 0) or 0),
            "retrieval_identity": copy.deepcopy(retrieval_identity or {}),
            "retrieval_policy": copy.deepcopy(retrieval_policy or {}),
        }
        completion_file = attempt_root / "completed.json"
        if completion_file.exists() and not _parallel_attempt_completion_is_valid(
            completion_file, attempt
        ):
            raise RuntimeError(
                f"parallel attempt completion marker is stale: {completion_file}"
            )
        if (
            args is not None
            and completion_file.exists()
            and not _parallel_attempt_work_is_complete(attempt)
        ):
            completion_file.unlink()
        if (
            args is not None
            and not completion_file.exists()
            and not _parallel_attempt_work_is_complete(attempt)
        ):
            _run_parallel_attempt(args, attempt)
        artifacts = _merge_parallel_attempt(paths, artifacts, attempt)
        recovered.append(attempt)
    return artifacts, recovered


def _parallel_attempt_completion_is_valid(
    completion_file: pathlib.Path,
    attempt: dict[str, Any],
) -> bool:
    completion = read_json_file(completion_file)
    checkpoint_id = _checkpoint_id_from_current(attempt["paths"])
    return bool(
        isinstance(completion, dict)
        and completion.get("schema_version")
        == "parallel_seed_attempt_completion/v1"
        and str(completion.get("seed_id", ""))
        == str(attempt.get("seed_id", ""))
        and str(completion.get("checkpoint_id", ""))
        and str(completion.get("checkpoint_id", ""))
        == checkpoint_id
    )


def _checkpoint_id_from_current(paths: dict[str, pathlib.Path]) -> str:
    current_path = paths["checkpoint_current"]
    current = read_json_file(current_path)
    if not isinstance(current, dict) or current.get("schema_version") != (
        CHECKPOINT_CURRENT_SCHEMA_VERSION
    ):
        raise RuntimeError(f"invalid checkpoint CURRENT record: {current_path}")
    checkpoint_id = str(current.get("checkpoint_id", ""))
    if not checkpoint_id:
        raise RuntimeError(f"checkpoint CURRENT has no checkpoint ID: {current_path}")
    return checkpoint_id


def _parallel_attempt_work_is_complete(attempt: dict[str, Any]) -> bool:
    baseline = read_json_file(attempt["baseline_file"])
    if not isinstance(baseline, dict):
        return False
    current = _load_artifacts(attempt["paths"])
    seed_id = str(attempt.get("seed_id", ""))
    if bool(attempt.get("seed_review_only", False)):
        repaired = any(
            str(item.get("id", "")) == seed_id
            for item in current.get("repaired_raw_seeds", [])
        )
        state = next(
            (
                item
                for item in current.get("branch_states", [])
                if str(item.get("raw_seed_id", "")) == seed_id
            ),
            {},
        )
        return repaired and state.get("stage") == "target_anchor"

    if bool(attempt.get("run_to_completion", True)):
        branch_state = next(
            (
                item
                for item in current.get("branch_states", [])
                if str(item.get("raw_seed_id", "")) == seed_id
            ),
            {},
        )
        if branch_state.get("status") == "complete" or branch_state.get(
            "status"
        ) in _TERMINAL_BRANCH_STATUSES:
            return True
        portfolio = next(
            (
                item
                for item in reversed(current.get("seed_portfolios", []))
                if str((item.get("raw_seed_reference") or {}).get("id", ""))
                == seed_id
            ),
            {},
        )
        return portfolio.get("status") in {
            "covered",
            "exhausted",
            "cap_reached",
            "budget_exhausted",
            "seed_quota_exhausted",
        }

    def generation(artifacts: dict[str, Any]) -> int:
        return max(
            (
                int(item.get("generation", 0) or 0)
                for item in artifacts.get("seed_portfolios", [])
                if str((item.get("raw_seed_reference") or {}).get("id", ""))
                == seed_id
            ),
            default=0,
        )

    if generation(current) <= generation(baseline):
        return False
    state = next(
        (
            item
            for item in current.get("joint_search_states", [])
            if str((item.get("raw_seed_reference") or {}).get("id", ""))
            == seed_id
        ),
        {},
    )
    return state.get("last_transition") == "portfolio_generation_finalized"


def _restore_resume_placeholders(
    artifacts: dict[str, list[dict[str, Any]]],
) -> bool:
    """Repair a current-schema scheduler checkpoint that dropped active roots."""
    portfolios = {
        str((item.get("raw_seed_reference") or {}).get("id", "")): item
        for item in artifacts.get("seed_portfolios", [])
        if isinstance(item, dict)
    }
    changed = False
    for state in artifacts.get("joint_search_states", []):
        if not isinstance(state, dict):
            continue
        seed_id = str((state.get("raw_seed_reference") or {}).get("id", ""))
        portfolio = portfolios.get(seed_id)
        if portfolio is None or not _restore_unmaterialized_candidate_placeholders(
            state, portfolio=portfolio, artifacts=artifacts
        ):
            continue
        state["last_transition"] = "unmaterialized_candidates_recovered"
        state["revision"] = int(state.get("revision", 0) or 0) + 1
        state["state_hash"] = canonical_runtime_hash(
            {key: item for key, item in state.items() if key != "state_hash"}
        )
        changed = True
    return changed


def _restore_runtime_failed_prover_probe_candidates(
    artifacts: dict[str, list[dict[str, Any]]],
) -> bool:
    """Reopen candidates that were rejected only because a prover probe crashed."""
    accepted_challenge_keys = {
        (
            str((challenge.get("candidate_reference") or {}).get("id", "")),
            str(
                (challenge.get("candidate_reference") or {}).get(
                    "revision_hash", ""
                )
            ),
        )
        for challenge in artifacts.get("candidate_challenges", [])
        if isinstance(challenge, dict)
        and challenge.get("decision") == "accept"
        and challenge.get("acceptance_state") in {"accepted", "fixture"}
    }
    restored_by_seed: dict[str, list[str]] = {}
    changed = False
    for candidate in artifacts.get("research_candidates", []):
        if not isinstance(candidate, dict) or candidate.get("status") != "rejected":
            continue
        metadata = (
            candidate.get("metadata")
            if isinstance(candidate.get("metadata"), dict)
            else {}
        )
        reason = str(metadata.get("terminal_reason", ""))
        if not (
            "probe call failed: LLMCallError:" in reason
            or "probe call failed: CodexCallCancelled:" in reason
        ):
            continue
        key = (
            str(candidate.get("id", "")),
            str(candidate.get("candidate_revision_hash", "")),
        )
        if key not in accepted_challenge_keys:
            continue
        restored_metadata = dict(metadata)
        restored_metadata.pop("terminal_reason", None)
        restored_metadata["restored_after_runtime_probe_failure"] = reason
        candidate["metadata"] = restored_metadata
        candidate["status"] = "accepted"
        artifacts["research_candidates"] = upsert_record(
            artifacts["research_candidates"], candidate
        )
        seed_id = str((candidate.get("raw_seed_reference") or {}).get("id", ""))
        restored_by_seed.setdefault(seed_id, []).append(str(candidate.get("id", "")))
        changed = True
    if not changed:
        return False
    for state in artifacts.get("joint_search_states", []):
        if not isinstance(state, dict):
            continue
        seed_id = str((state.get("raw_seed_reference") or {}).get("id", ""))
        candidate_ids = restored_by_seed.get(seed_id, [])
        if not candidate_ids:
            continue
        state["accepted_candidate_ids"] = list(
            dict.fromkeys([*state.get("accepted_candidate_ids", []), *candidate_ids])
        )
        state["rejected_candidate_ids"] = [
            item
            for item in state.get("rejected_candidate_ids", [])
            if str(item) not in set(candidate_ids)
        ]
        state["active_candidate_ids"] = [
            item
            for item in state.get("active_candidate_ids", [])
            if str(item) not in set(candidate_ids)
        ]
        state["status"] = "active"
        state["last_transition"] = "runtime_probe_failures_reopened"
        state["revision"] = int(state.get("revision", 0) or 0) + 1
        state["state_hash"] = canonical_runtime_hash(
            {key: item for key, item in state.items() if key != "state_hash"}
        )
    for portfolio in artifacts.get("seed_portfolios", []):
        if not isinstance(portfolio, dict):
            continue
        seed_id = str((portfolio.get("raw_seed_reference") or {}).get("id", ""))
        if seed_id not in restored_by_seed:
            continue
        if portfolio.get("status") == "budget_exhausted":
            portfolio["status"] = "active"
            portfolio["stop_reason"] = ""
            portfolio["stop_budget"] = {}
            portfolio["revision"] = int(portfolio.get("revision", 0) or 0) + 1
        portfolio["state_hash"] = canonical_runtime_hash(
            {key: item for key, item in portfolio.items() if key != "state_hash"}
        )
    return True


def _restore_interrupted_joint_projection_promotions(
    artifacts: dict[str, list[dict[str, Any]]],
    *,
    expected_validation_mode: str,
) -> bool:
    """Finish the deterministic receipt half of an interrupted projection commit."""
    seeds_by_id = {
        str(item.get("id", "")): item
        for item in artifacts.get("raw_seeds", [])
        if isinstance(item, dict)
    }
    anchors_by_id = {
        str(item.get("id", "")): item
        for item in artifacts.get("target_anchors", [])
        if isinstance(item, dict)
    }
    receipt_keys = {
        (
            str(item.get("stage", "")),
            str(item.get("record_id", "")),
            str(item.get("record_revision_hash", "")),
        )
        for item in artifacts.get("promotion_receipts", [])
        if isinstance(item, dict)
    }
    expected_acceptance_state = (
        "fixture" if expected_validation_mode == "dry_run" else "accepted"
    )
    restored = False
    for candidate in artifacts.get("research_candidates", []):
        if not isinstance(candidate, dict) or candidate.get("status") != "accepted":
            continue
        raw_ref = candidate.get("raw_seed_reference")
        raw_ref = raw_ref if isinstance(raw_ref, dict) else {}
        anchor_ref = candidate.get("target_anchor_reference")
        anchor_ref = anchor_ref if isinstance(anchor_ref, dict) else {}
        seed = seeds_by_id.get(str(raw_ref.get("id", "")))
        anchor = anchors_by_id.get(str(anchor_ref.get("id", "")))
        if seed is None or anchor is None:
            continue
        coverage_assessment = _latest_joint_coverage_assessment(
            candidate,
            artifacts,
            decision="substantive_partial",
        )
        if coverage_assessment is None or len(
            _matching_current_accept_challenges(
                candidate,
                coverage_assessment=coverage_assessment,
                artifacts=artifacts,
            )
        ) != 1:
            continue
        related = _active_joint_projection_records(candidate, artifacts=artifacts)
        selected_ids = {
            str(item)
            for item in coverage_assessment.get("selected_mechanism_ids", [])
            if str(item)
        }
        expected_counts = {
            "target_capability_contracts": 1,
            "frontier_items": 1,
            "mechanisms": len(selected_ids),
            "mechanism_bundles": 1,
            "semi_open_problem_tasks": 1,
        }
        if any(
            len(related[kind]) != count
            for kind, count in expected_counts.items()
        ) or not all(
            joint_projection_record_is_current(
                record,
                candidate=candidate,
                anchor=anchor,
                coverage_assessment=coverage_assessment,
            )
            for records in related.values()
            for record in records
        ):
            continue
        semi_open = related["semi_open_problem_tasks"][0]
        if semi_open.get("status") != "candidate":
            continue
        stage_records = [
            (
                "target_capability_contract",
                related["target_capability_contracts"][0],
                "frozen",
                "promote",
            ),
            (
                "research_frontier_item",
                related["frontier_items"][0],
                "frozen",
                "promote",
            ),
            *[
                ("mechanism", record, "accepted", "promote")
                for record in related["mechanisms"]
            ],
            (
                "mechanism_coverage",
                related["mechanism_bundles"][0],
                "frozen",
                "substantive_partial",
            ),
        ]
        if any(
            record.get("status") != required_status
            or record.get("validation_mode") != expected_validation_mode
            or record.get("acceptance_state") != expected_acceptance_state
            for _, record, required_status, _ in stage_records
        ):
            continue
        missing = [
            (stage, record, action)
            for stage, record, _, action in stage_records
            if (
                stage,
                str(record.get("id", "")),
                _record_revision_hash(record),
            )
            not in receipt_keys
        ]
        if not missing:
            continue
        branch_id = branch_id_for_seed(seed)
        for stage, record, action in missing:
            decision = _deterministic_projection_promotion_decision(
                stage=stage,
                record=record,
                action=action,
            )
            _bind_recorded_decision_identity(
                decision,
                record=record,
                branch_id=branch_id,
            )
            artifacts["critic_decisions"] = upsert_record(
                artifacts["critic_decisions"], decision
            )
            receipt = _build_promotion_receipt(
                decision,
                record,
                validation_mode=expected_validation_mode,
            )
            artifacts["promotion_receipts"] = upsert_record(
                artifacts["promotion_receipts"], receipt
            )
            receipt_keys.add(
                (
                    stage,
                    str(record.get("id", "")),
                    _record_revision_hash(record),
                )
            )
            restored = True
    return restored


def _merge_parallel_attempt(
    parent_paths: dict[str, pathlib.Path],
    artifacts: dict[str, list[dict[str, Any]]],
    attempt: dict[str, Any],
) -> dict[str, list[dict[str, Any]]]:
    baseline = read_json_file(attempt["baseline_file"])
    if not isinstance(baseline, dict):
        raise RuntimeError(f"invalid parallel baseline: {attempt['baseline_file']}")
    current = _load_artifacts(attempt["paths"])
    delta = _artifact_delta(baseline, current)
    merged = _apply_artifact_delta(artifacts, delta)
    _merge_jsonl_unique(attempt["paths"]["memory"], parent_paths["memory"])
    _merge_jsonl_unique(
        attempt["paths"]["retrieval_trace"], parent_paths["retrieval_trace"]
    )
    return merged


def _artifact_delta(
    baseline: dict[str, Any],
    current: dict[str, list[dict[str, Any]]],
) -> dict[str, list[dict[str, Any]]]:
    delta = _empty_artifacts()
    for kind in delta:
        base_records = baseline.get(kind, [])
        if not isinstance(base_records, list):
            raise RuntimeError(f"parallel baseline {kind!r} must be a list")
        base_index = {
            _artifact_record_key(kind, record): record
            for record in base_records
            if isinstance(record, dict)
        }
        for record in current.get(kind, []):
            key = _artifact_record_key(kind, record)
            if key not in base_index or canonical_runtime_hash(
                base_index[key]
            ) != canonical_runtime_hash(
                record
            ):
                delta[kind].append(record)
    return delta


def _apply_artifact_delta(
    artifacts: dict[str, list[dict[str, Any]]],
    delta: dict[str, list[dict[str, Any]]],
) -> dict[str, list[dict[str, Any]]]:
    merged = copy.deepcopy(artifacts)
    for kind, records in delta.items():
        key_field = "raw_seed_id" if kind == "branch_states" else "id"
        for record in records:
            if kind in {"critic_evidence", "problem_statement_repairs"}:
                record_id = str(record.get(key_field, ""))
                previous = next(
                    (
                        item
                        for item in merged[kind]
                        if str(item.get(key_field, "")) == record_id
                    ),
                    None,
                )
                if previous is not None and canonical_runtime_hash(
                    previous
                ) != canonical_runtime_hash(record):
                    raise NonRetryablePipelineError(
                        f"conflicting immutable {kind} record {record_id!r}"
                    )
            merged[kind] = upsert_record(merged[kind], dict(record), key=key_field)
    return merged


def _artifact_record_key(kind: str, record: dict[str, Any]) -> str:
    key_field = "raw_seed_id" if kind == "branch_states" else "id"
    value = str(record.get(key_field, ""))
    return (
        f"{key_field}:{value}"
        if value
        else f"content:{canonical_runtime_hash(record)}"
    )


def _merge_jsonl_unique(source: pathlib.Path, target: pathlib.Path) -> None:
    if not source.exists():
        return
    records = read_jsonl(target)
    fingerprints = {canonical_runtime_hash(record) for record in records}
    changed = False
    for record in read_jsonl(source):
        fingerprint = canonical_runtime_hash(record)
        if fingerprint in fingerprints:
            continue
        fingerprints.add(fingerprint)
        records.append(record)
        changed = True
    if changed:
        write_jsonl(target, records)






def _mark_parallel_attempt_merged(attempt: dict[str, Any], *, status: str) -> None:
    write_json_file(
        pathlib.Path(attempt["root"]) / "merged.json",
        {
            "schema_version": "parallel_seed_attempt_merge/v1",
            "status": status,
        },
    )


def _summarize_llm_calls(events: list[dict[str, Any]]) -> dict[str, Any]:
    calls = [
        event
        for event in events
        if isinstance(event, dict)
        and event.get("schema_version") == "retrieval_event/v1"
    ]

    def counts(field: str) -> dict[str, int]:
        values: dict[str, int] = {}
        for event in calls:
            value = str(event.get(field, "")).strip() or "unassigned"
            values[value] = values.get(value, 0) + 1
        return dict(sorted(values.items()))

    model_effort: dict[str, int] = {}
    for event in calls:
        model = str(event.get("model", "")).strip() or "unassigned"
        effort = str(event.get("reasoning_effort", "")).strip() or "unassigned"
        key = f"{model}::{effort}"
        model_effort[key] = model_effort.get(key, 0) + 1
    return {
        "total": len(calls),
        "by_status": counts("call_status"),
        "by_role_key": counts("role_key"),
        "by_profile": counts("profile"),
        "by_model": counts("model"),
        "by_reasoning_effort": counts("reasoning_effort"),
        "by_model_and_effort": dict(sorted(model_effort.items())),
    }


def _ensure_target_capability_contract(
    seed: dict[str, Any],
    *,
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    memory: RunMemory,
    blackboard: BranchBlackboard,
    branch_id: str,
    planner: TargetCapabilityPlanner,
    artifacts: dict[str, list[dict[str, Any]]],
    state: dict[str, Any],
) -> dict[str, Any]:
    seed_id = str(seed.get("id", ""))
    state["stage"] = "target_capability_contract"
    previous = _latest_target_capability_contract(
        artifacts["target_capability_contracts"], seed_id
    )
    current = previous
    if current and current.get("status") == "frozen":
        errors = target_capability_contract_errors(
            current,
            seed=seed,
            require_frozen=True,
        )
        if not errors:
            state["frozen_target_capability_contract_hash"] = str(
                current.get("target_capability_contract_revision_hash", "")
            )
            return {"status": "promote", "record": current, "decision": {}}
        invalidation_reason = "; ".join(errors)
        current = {
            **current,
            "status": "invalidated",
            "invalidation_reason": invalidation_reason,
        }
        artifacts["target_capability_contracts"] = upsert_record(
            artifacts["target_capability_contracts"], current
        )
        _invalidate_target_contract_dependents(
            seed_id,
            artifacts,
            reason="target capability contract invalidated: " + invalidation_reason,
        )
        state["coverage_rounds"] = 0
        state["support_rounds"] = 0
        previous = current
        current = None

    if current is None or current.get("status") != "candidate":
        _log(args, "TargetContract", "deriving target capability contract")
        current = planner.plan(
            seed,
            previous=previous,
            artifact_files=_target_agent_files(paths),
            dry_run=bool(args.dry_run),
            source_pack_file=paths["source_pack"],
            memory_files=_memory_files(paths, blackboard, branch_id, args),
        )
        current["status"] = "candidate"
        artifacts["target_capability_contracts"] = upsert_record(
            artifacts["target_capability_contracts"], current
        )
        _checkpoint(paths, artifacts)

    result = _review_target_capability_loop(
        current,
        seed=seed,
        args=args,
        paths=paths,
        memory=memory,
        blackboard=blackboard,
        branch_id=branch_id,
        planner=planner,
        artifacts=artifacts,
    )
    if result["status"] != "promote":
        return result
    current = result["record"]
    current["status"] = "frozen"
    errors = target_capability_contract_errors(
        current,
        seed=seed,
        require_frozen=True,
    )
    if errors:
        current["status"] = "rejected"
        current["rejection_reason"] = "; ".join(errors)
        artifacts["target_capability_contracts"] = upsert_record(
            artifacts["target_capability_contracts"], current
        )
        _checkpoint(paths, artifacts)
        return {
            "status": "target_capability_rejected",
            "record": current,
            "decision": result.get("decision", {}),
        }
    previous_hash = str(
        (previous or {}).get("target_capability_contract_revision_hash", "")
    )
    current_hash = str(current.get("target_capability_contract_revision_hash", ""))
    if previous_hash and previous_hash != current_hash:
        _invalidate_target_contract_dependents(
            seed_id,
            artifacts,
            reason="target capability contract revision changed",
        )
        state["coverage_rounds"] = 0
        state["support_rounds"] = 0
    artifacts["target_capability_contracts"] = upsert_record(
        artifacts["target_capability_contracts"], current
    )
    state["frozen_target_capability_contract_hash"] = str(
        current.get("target_capability_contract_revision_hash", "")
    )
    state["stage"] = "mechanism"
    _checkpoint(paths, artifacts)
    return {"status": "promote", "record": current, "decision": result.get("decision", {})}
































def _task_frontier_id(task: dict[str, Any]) -> str:
    bundle_ref = task.get("mechanism_bundle_reference")
    bundle_ref = bundle_ref if isinstance(bundle_ref, dict) else {}
    frontier_ref = bundle_ref.get("frontier_item_reference")
    frontier_ref = frontier_ref if isinstance(frontier_ref, dict) else {}
    return str(frontier_ref.get("id", ""))




def _process_seed(
    seed: dict[str, Any],
    *,
    target_capability_contract: dict[str, Any],
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    source_pack: dict[str, Any],
    memory: RunMemory,
    blackboard: BranchBlackboard,
    branch_id: str,
    explorer: MechanismExplorer,
    planner: MechanismCoveragePlanner,
    composer: SemiOpenComposer,
    artifacts: dict[str, list[dict[str, Any]]],
    state: dict[str, Any],
    frontier_item: dict[str, Any] | None = None,
    coverage_architect: CoverageArchitect | None = None,
) -> dict[str, Any]:
    raw_seed_id = str(seed.get("id", ""))
    coverage_architect = coverage_architect or CoverageArchitect()
    frontier_item_id = str((frontier_item or {}).get("id", ""))
    mechanism_id_base = (
        f"mech-{raw_seed_id}::frontier::{_slug(frontier_item_id)}"
        if frontier_item_id
        else f"mech-{raw_seed_id}"
    )
    state["stage"] = "mechanism"
    primary = (
        primary_for_frontier(
            artifacts["mechanisms"],
            raw_seed_id,
            frontier_item_id,
            include_fixtures=bool(args.dry_run),
        )
        if frontier_item_id
        else primary_for_seed(
            artifacts["mechanisms"], raw_seed_id, include_fixtures=bool(args.dry_run)
        )
    )
    if primary is None:
        candidate_limit = max(1, int(getattr(args, "max_primary_candidates", 2) or 2))
        candidate_indices = []
        for existing in artifacts["mechanisms"]:
            if (
                str(existing.get("parent_seed_id", "")) != raw_seed_id
                or existing.get("role") != "primary"
                or (
                    frontier_item_id
                    and frontier_item_id
                    not in [
                        str(value)
                        for value in existing.get(
                            "applicable_frontier_item_ids", []
                        )
                    ]
                )
            ):
                continue
            metadata = existing.get("metadata") if isinstance(existing.get("metadata"), dict) else {}
            try:
                index = int(metadata.get("primary_candidate_index", 0) or 0)
            except (TypeError, ValueError):
                index = 0
            if not index:
                existing_id = str(existing.get("id", ""))
                if existing_id == mechanism_id_base:
                    index = 1
                else:
                    suffix = f"{mechanism_id_base}::primary::"
                    if existing_id.startswith(suffix):
                        try:
                            index = int(existing_id[len(suffix) :])
                        except (TypeError, ValueError):
                            index = 0
            if index:
                candidate_indices.append(index)
        candidate_start = max(candidate_indices, default=0) + 1
        promoted_candidates = _recover_promoted_primary_candidates(
            artifacts,
            raw_seed_id=raw_seed_id,
            records=[
                item
                for item in artifacts.get("mechanisms", [])
                if not frontier_item_id
                or frontier_item_id
                in [
                    str(value)
                    for value in item.get("applicable_frontier_item_ids", [])
                ]
            ],
        )
        if candidate_start > candidate_limit and not promoted_candidates:
            return {
                "status": "no_valid_mechanism_found",
                "stage": "mechanism",
                "decision": {
                    "decision": "no_valid_mechanism_found",
                    "stage": "mechanism",
                    "raw_seed_id": raw_seed_id,
                    "candidate_budget": candidate_limit,
                    "candidate_ids": [
                        mechanism_id_base
                        if index == 1
                        else f"{mechanism_id_base}::primary::{index}"
                        for index in range(1, candidate_limit + 1)
                    ],
                    "decision_reason": "Primary candidate budget was exhausted before resume.",
                },
            }
        for candidate_index in range(candidate_start, candidate_limit + 1):
            candidate_id = (
                f"{mechanism_id_base}::primary::{candidate_index}"
                if candidate_index > 1
                else mechanism_id_base
            )
            _log(
                args,
                "Mechanism",
                f"generating primary candidate {candidate_index}/{candidate_limit}",
            )
            candidate = explorer.generate_primary(
                seed,
                candidate_id=candidate_id,
                candidate_index=candidate_index,
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
                artifact_files=_agent_files(paths),
                dry_run=bool(args.dry_run),
                source_pack_file=paths["source_pack"],
                memory_files=_memory_files(paths, blackboard, branch_id, args),
            )
            candidate["status"] = "candidate"
            artifacts["mechanisms"] = upsert_record(artifacts["mechanisms"], candidate)
            _checkpoint(paths, artifacts)
            mechanism_result = _review_mechanism_loop(
                candidate,
                seed=seed,
                support_request=None,
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
                args=args,
                paths=paths,
                memory=memory,
                blackboard=blackboard,
                branch_id=branch_id,
                explorer=explorer,
                artifacts=artifacts,
            )
            if mechanism_result["status"] == "rollback":
                return _rollback_result(mechanism_result, "mechanism")
            if mechanism_result["status"] == "critic_step_limit":
                return {"status": "critic_step_limit", "stage": "mechanism", "decision": {}}
            if mechanism_result["status"] == "promote":
                promoted = dict(mechanism_result["record"])
                promoted_candidates.append(
                    (promoted, dict(mechanism_result.get("decision") or {}))
                )
                # Lean and shadow use later candidates only as fallbacks. Legacy
                # retains the eager multi-candidate comparison experiment.
                if args.dry_run or str(
                    getattr(args, "critic_rollout", "lean")
                ) != "legacy":
                    break
                continue
            # Preserve the rejected candidate and its revision-bound decision
            # for auditability, then continue with an independent candidate.
            rejected = dict(mechanism_result.get("record") or candidate)
            rejected.setdefault("metadata", {})["primary_candidate_index"] = candidate_index
            rejected["status"] = "rejected"
            rejected["rejection_reason"] = str(
                (mechanism_result.get("decision") or {}).get(
                    "decision_reason", "primary candidate did not pass mechanism review"
                )
            )
            artifacts["mechanisms"] = upsert_record(artifacts["mechanisms"], rejected)
            _checkpoint(paths, artifacts)
        if promoted_candidates:
            primary, selection = _select_primary_candidate(promoted_candidates)
            selected_id = str(primary.get("id", ""))
            for promoted, decision in promoted_candidates:
                item = dict(promoted)
                metadata = (
                    dict(item.get("metadata", {}))
                    if isinstance(item.get("metadata"), dict)
                    else {}
                )
                metadata["primary_selection"] = selection
                metadata["primary_selection_key"] = selection["selected_key"]
                item["metadata"] = metadata
                if str(item.get("id", "")) == selected_id:
                    item["status"] = "accepted"
                    item["validation_mode"] = "dry_run" if args.dry_run else "live"
                else:
                    item["status"] = "rejected"
                    item["rejection_reason"] = (
                        "Primary candidate passed mechanism review but lost the "
                        "deterministic multi-candidate selection."
                    )
                artifacts["mechanisms"] = upsert_record(artifacts["mechanisms"], item)
            _checkpoint(paths, artifacts)
        else:
            decision = {
                "decision": "no_valid_mechanism_found",
                "stage": "mechanism",
                "raw_seed_id": raw_seed_id,
                "candidate_budget": candidate_limit,
                "candidate_ids": [
                    mechanism_id_base
                    if index == 1
                    else f"{mechanism_id_base}::primary::{index}"
                    for index in range(1, candidate_limit + 1)
                ],
                "decision_reason": (
                    "No independently reviewed primary mechanism candidate passed "
                    f"within the budget of {candidate_limit}."
                ),
            }
            return {
                "status": "no_valid_mechanism_found",
                "stage": "mechanism",
                "decision": decision,
            }

    bundle_iterations = (
        max(0, int(state.get("coverage_rounds", 0) or 0)) if args.resume else 0
    )
    last_coverage_decision = (
        dict(state.get("last_coverage_decision", {}))
        if isinstance(state.get("last_coverage_decision"), dict)
        else {}
    )
    while bundle_iterations < max(1, int(args.max_coverage_rounds)):
        bundle_iterations += 1
        state["stage"] = "mechanism_coverage"
        state["coverage_rounds"] = bundle_iterations
        pending = [
            request
            for request in artifacts["mechanism_support_requests"]
            if str(request.get("raw_seed_id", "")) == raw_seed_id and request.get("status") == "pending"
            and (
                not frontier_item_id
                or str(request.get("frontier_item_id", "")) == frontier_item_id
            )
        ]
        if pending:
            _log(args, "Support", f"fulfilling {len(pending)} support request(s)")
            support_result = _fulfill_support_requests(
                pending,
                seed=seed,
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
                args=args,
                paths=paths,
                memory=memory,
                blackboard=blackboard,
                branch_id=branch_id,
                explorer=explorer,
                artifacts=artifacts,
            )
            if support_result.get("status") == "rollback_raw_seed":
                return support_result
            if support_result.get("status") == "critic_step_limit":
                return support_result
            if support_result.get("status") != "promote":
                return {
                    "status": "mechanism_rejected",
                    "stage": "mechanism",
                    "decision": support_result.get("decision", {}),
                }

        active = (
            active_mechanisms_for_frontier(
                artifacts["mechanisms"],
                raw_seed_id,
                frontier_item_id,
                include_fixtures=bool(args.dry_run),
            )
            if frontier_item_id
            else active_mechanisms_for_seed(
                artifacts["mechanisms"],
                raw_seed_id,
                include_fixtures=bool(args.dry_run),
            )
        )
        primary = (
            primary_for_frontier(
                artifacts["mechanisms"],
                raw_seed_id,
                frontier_item_id,
                include_fixtures=bool(args.dry_run),
            )
            if frontier_item_id
            else primary_for_seed(
                artifacts["mechanisms"],
                raw_seed_id,
                include_fixtures=bool(args.dry_run),
            )
        )
        if primary is None:
            return {"status": "mechanism_rejected", "stage": "mechanism", "decision": {}}
        previous_bundle = _latest_bundle_for_primary(
            artifacts["mechanism_bundles"], primary, frontier_item_id=frontier_item_id
        )
        _log(args, "Coverage", f"planning round {bundle_iterations}")
        rollout = str(getattr(args, "critic_rollout", "lean"))
        if rollout == "legacy":
            bundle = planner.plan(
                seed,
                primary,
                active,
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
                previous=previous_bundle,
                artifact_files=_agent_files(paths),
                dry_run=bool(args.dry_run),
                source_pack_file=paths["source_pack"],
                memory_files=_memory_files(paths, blackboard, branch_id, args),
            )
            bundle["status"] = "candidate"
            artifacts["mechanism_bundles"] = upsert_record(
                artifacts["mechanism_bundles"], bundle
            )
            _checkpoint(paths, artifacts)
            bundle_result = _review_coverage_loop(
                bundle,
                seed=seed,
                mechanisms=active,
                primary=primary,
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
                args=args,
                paths=paths,
                memory=memory,
                blackboard=blackboard,
                branch_id=branch_id,
                planner=planner,
                artifacts=artifacts,
            )
        else:
            architecture = coverage_architect.plan(
                seed,
                primary,
                active,
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
                previous=previous_bundle,
                artifact_files=_agent_files(paths),
                dry_run=bool(args.dry_run),
                source_pack_file=paths["source_pack"],
                memory_files=_memory_files(paths, blackboard, branch_id, args),
            )
            bundle = {**architecture["bundle"], "status": "candidate"}
            artifacts["mechanism_bundles"] = upsert_record(
                artifacts["mechanism_bundles"], bundle
            )
            _checkpoint(paths, artifacts)
            bundle_result = _normalize_coverage_architect_result(
                architecture,
                bundle=bundle,
                seed=seed,
                mechanisms=active,
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
                dry_run=bool(args.dry_run),
            )
            architect_decision = _bind_decision(
                bundle_result["decision"], bundle, attempt=bundle_iterations
            )
            bundle_result["decision"] = architect_decision
            _record_decision(
                architect_decision,
                bundle,
                artifacts,
                paths,
                memory,
                blackboard,
                branch_id,
            )
            if rollout == "shadow" and not args.dry_run:
                shadow = review_coverage_plan(
                    bundle,
                    seed=seed,
                    mechanisms=active,
                    target_capability_contract=target_capability_contract,
                    frontier_item=frontier_item,
                    dry_run=False,
                    source_pack_file=paths["source_pack"],
                    artifact_files=_agent_files(paths),
                    memory_files=_memory_files(paths, blackboard, branch_id, args),
                )
                _record_shadow_decision(
                    artifacts,
                    paths,
                    stage="mechanism_coverage",
                    lean_decision=architect_decision,
                    shadow_decision=shadow,
                )
        decision = bundle_result.get("decision", {})
        last_coverage_decision = decision
        state["last_coverage_decision"] = decision
        bundle = bundle_result["record"]
        artifacts["mechanism_bundles"] = upsert_record(artifacts["mechanism_bundles"], bundle)

        if bundle_result["status"] == "needs_support":
            supports = [item for item in active if item.get("role") == "support"]
            if len(supports) >= max(0, int(args.max_support_mechanisms)):
                bundle["status"] = "rejected"
                bundle["rejection_reason"] = "support mechanism budget exhausted"
                artifacts["mechanism_bundles"] = upsert_record(artifacts["mechanism_bundles"], bundle)
                return {
                    "status": "locally_uncovered" if frontier_item_id else "coverage_failed",
                    "stage": "mechanism_coverage",
                    "decision": decision,
                }
            requests = decision.get("support_requests", [])[:1]
            remaining_slots = max(0, int(args.max_support_mechanisms)) - len(supports)
            requests = requests[:remaining_slots]
            if not requests:
                bundle["status"] = "rejected"
                bundle["rejection_reason"] = "coverage critic requested support without a usable support request"
                artifacts["mechanism_bundles"] = upsert_record(artifacts["mechanism_bundles"], bundle)
                return {
                    "status": "locally_uncovered" if frontier_item_id else "coverage_failed",
                    "stage": "mechanism_coverage",
                    "decision": decision,
                }
            support_rounds = int(state.get("support_rounds", 0) or 0) + 1
            state["support_rounds"] = support_rounds
            for index, request in enumerate(requests, start=1):
                request = normalize_support_request(request, seed=seed, bundle=bundle, index=index)
                request["id"] = _unique_request_id(request["id"], artifacts["mechanism_support_requests"], support_rounds)
                artifacts["mechanism_support_requests"] = upsert_record(
                    artifacts["mechanism_support_requests"], request
                )
            _checkpoint(paths, artifacts)
            continue

        if bundle_result["status"] in {"needs_split", "locally_uncovered"}:
            bundle["status"] = "rejected"
            artifacts["mechanism_bundles"] = upsert_record(
                artifacts["mechanism_bundles"], bundle
            )
            return {
                "status": bundle_result["status"],
                "stage": "mechanism_coverage",
                "decision": decision,
            }

        if bundle_result["status"] == "rollback":
            rollback_result = _rollback_mechanism_from_decision(
                decision,
                seed=seed,
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
                args=args,
                paths=paths,
                memory=memory,
                blackboard=blackboard,
                branch_id=branch_id,
                explorer=explorer,
                artifacts=artifacts,
            )
            if rollback_result["status"] == "rollback_raw_seed":
                return rollback_result
            if rollback_result["status"] != "promote":
                return {
                    "status": rollback_result["status"],
                    "stage": rollback_result.get("stage", "mechanism"),
                    "decision": rollback_result.get("decision", decision),
                }
            continue

        if bundle_result["status"] == "critic_step_limit":
            return {"status": "critic_step_limit", "stage": "mechanism_coverage", "decision": decision}

        if bundle_result["status"] != "sufficient":
            bundle["status"] = "rejected"
            artifacts["mechanism_bundles"] = upsert_record(artifacts["mechanism_bundles"], bundle)
            return {
                "status": "locally_uncovered" if frontier_item_id else "coverage_failed",
                "stage": "mechanism_coverage",
                "decision": decision,
            }

        frozen_bundle = {**bundle, "status": "frozen"}
        closed_errors = bundle_contract_errors(
            frozen_bundle,
            active,
            require_closed=True,
            target_capability_contract=target_capability_contract,
            frontier_item=frontier_item,
        )
        if closed_errors:
            bundle["status"] = "rejected"
            bundle["rejection_reason"] = "; ".join(closed_errors)
            artifacts["mechanism_bundles"] = upsert_record(
                artifacts["mechanism_bundles"], bundle
            )
            decision = {
                **decision,
                "decision": "locally_uncovered" if frontier_item_id else "coverage_failed",
                "blocking_findings": closed_errors,
                "decision_reason": closed_errors[0],
            }
            return {
                "status": "locally_uncovered" if frontier_item_id else "coverage_failed",
                "stage": "mechanism_coverage",
                "decision": decision,
            }
        bundle = frozen_bundle
        if args.dry_run:
            bundle["validation_mode"] = "dry_run"
        artifacts["mechanism_bundles"] = upsert_record(artifacts["mechanism_bundles"], bundle)
        _checkpoint(paths, artifacts)
        _log(args, "Coverage", "sufficient; frozen bundle advancing to semi-open composition")
        state["stage"] = "semi_open_problem"
        _log(args, "SemiOpen", "generating semi-open problem")
        semi_open = composer.generate(
            seed,
            bundle,
            active,
            target_capability_contract=target_capability_contract,
            frontier_item=frontier_item,
            artifact_files=_agent_files(paths),
            dry_run=bool(args.dry_run),
            source_pack_file=paths["source_pack"],
            memory_files=_memory_files(paths, blackboard, branch_id, args),
        )
        semi_open["status"] = "candidate"
        artifacts["semi_open_problem_tasks"] = upsert_record(artifacts["semi_open_problem_tasks"], semi_open)
        _checkpoint(paths, artifacts)
        semi_result = _review_semi_open_loop(
            semi_open,
            seed=seed,
            bundle=bundle,
            mechanisms=active,
            target_capability_contract=target_capability_contract,
            frontier_item=frontier_item,
            args=args,
            paths=paths,
            memory=memory,
            blackboard=blackboard,
            branch_id=branch_id,
            composer=composer,
            artifacts=artifacts,
        )
        semi_decision = semi_result.get("decision", {})
        if semi_result["status"] == "promote":
            semi_open = semi_result["record"]
            semi_open["status"] = "accepted"
            semi_open["validation_mode"] = "dry_run" if args.dry_run else "live"
            semi_open["acceptance_state"] = "fixture" if args.dry_run else "accepted"
            artifacts["semi_open_problem_tasks"] = upsert_record(artifacts["semi_open_problem_tasks"], semi_open)
            _log(args, "SemiOpen", "accepted")
            return {"status": "complete", "stage": "complete", "decision": semi_decision}
        if semi_result["status"] == "rollback":
            target = str(semi_decision.get("target_stage", ""))
            if target == "raw_seed":
                return {"status": "rollback_raw_seed", "stage": "raw_seed", "decision": semi_decision}
            if target == "mechanism":
                rollback_result = _rollback_mechanism_from_decision(
                    semi_decision,
                    seed=seed,
                    target_capability_contract=target_capability_contract,
                    frontier_item=frontier_item,
                    args=args,
                    paths=paths,
                    memory=memory,
                    blackboard=blackboard,
                    branch_id=branch_id,
                    explorer=explorer,
                    artifacts=artifacts,
                )
                if rollback_result["status"] == "rollback_raw_seed":
                    return rollback_result
                if rollback_result["status"] != "promote":
                    return {
                        "status": rollback_result["status"],
                        "stage": rollback_result.get("stage", "mechanism"),
                        "decision": rollback_result.get("decision", semi_decision),
                    }
                continue
        if semi_result["status"] == "critic_step_limit":
            return {"status": "critic_step_limit", "stage": "semi_open_problem", "decision": semi_decision}
        return {"status": "semi_open_rejected", "stage": "semi_open_problem", "decision": semi_decision}

    return {
        "status": "coverage_round_budget_exhausted",
        "stage": "mechanism_coverage",
        "decision": last_coverage_decision,
    }


def _select_primary_candidate(
    candidates: list[tuple[dict[str, Any], dict[str, Any]]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Select a promoted primary deterministically from independent reviews.

    Critic promotion is a hard gate, not a scalar score.  Once several
    candidates pass that gate, prefer the candidate with the strongest
    independent mathematical evidence, then use the runner-owned candidate
    index as a stable tie-breaker.  This keeps selection reproducible without
    pretending that heterogeneous mathematical judgments are commensurable.
    """

    def audit_pass(decision: dict[str, Any], field: str, outcome: str) -> int:
        audit = decision.get(field)
        return int(isinstance(audit, dict) and str(audit.get("outcome", "")) == outcome)

    def evidence_count(decision: dict[str, Any]) -> int:
        total = 0
        for audit in decision.values():
            if not isinstance(audit, dict):
                continue
            for value in audit.values():
                if isinstance(value, list):
                    total += len(value)
                elif isinstance(value, str) and value.strip():
                    total += 1
        return total

    ranked: list[tuple[tuple[int, ...], dict[str, Any], dict[str, Any]]] = []
    for record, decision in candidates:
        metadata = record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
        try:
            index = int(metadata.get("primary_candidate_index", 0) or 0)
        except (TypeError, ValueError):
            index = 0
        key = (
            audit_pass(decision, "correctness_audit", "passes"),
            audit_pass(decision, "counterexample_audit", "survives_named_tests"),
            audit_pass(decision, "value_audit", "valuable"),
            audit_pass(decision, "difficulty_audit", "calibrated"),
            audit_pass(decision, "novelty_source_audit", "distinct"),
            audit_pass(decision, "interface_audit", "closed"),
            evidence_count(decision),
            -index,
        )
        ranked.append((key, record, decision))
    ranked.sort(key=lambda item: item[0], reverse=True)
    selected_key, selected_record, _selected_decision = ranked[0]
    selection = {
        "selected_key": list(selected_key),
        "candidate_ids": [str(item[1].get("id", "")) for item in ranked],
        "candidate_keys": {
            str(item[1].get("id", "")): list(item[0]) for item in ranked
        },
        "criterion": "independent audit outcomes, evidence count, runner-owned candidate index",
    }
    return selected_record, selection


def _recover_promoted_primary_candidates(
    artifacts: dict[str, list[dict[str, Any]]],
    *,
    raw_seed_id: str,
    records: list[dict[str, Any]],
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Recover live candidates whose promote decision was persisted before selection.

    The runner writes the critic decision before mutating the mechanism status
    to ``accepted``.  A process interruption in that narrow window must not
    discard a mathematically reviewed candidate or regenerate it with a new
    identity on resume.
    """
    decisions_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for decision in artifacts.get("critic_decisions", []):
        if not isinstance(decision, dict):
            continue
        if decision.get("stage") != "mechanism" or decision.get("decision") != "promote":
            continue
        decisions_by_key[
            (str(decision.get("record_id", "")), str(decision.get("input_revision_hash", "")))
        ] = decision
    recovered: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for record in records:
        if not isinstance(record, dict):
            continue
        if str(record.get("parent_seed_id", "")) != raw_seed_id or record.get("role") != "primary":
            continue
        if record.get("status") in {"accepted", "rejected", "invalidated"}:
            continue
        key = (str(record.get("id", "")), _record_revision_hash(record))
        decision = decisions_by_key.get(key)
        if decision is not None:
            recovered.append((dict(record), dict(decision)))
    return recovered


def _review_target_capability_loop(
    contract: dict[str, Any],
    *,
    seed: dict[str, Any],
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    memory: RunMemory,
    blackboard: BranchBlackboard,
    branch_id: str,
    planner: TargetCapabilityPlanner,
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    current = {**contract, "status": "candidate"}
    max_repairs = max(0, int(args.max_repair_iterations))
    decision: dict[str, Any] = {}
    for attempt in range(max_repairs + 1):
        if _critic_budget_exhausted(args, artifacts, branch_id):
            return {"status": "critic_step_limit", "record": current, "decision": {}}
        artifacts["target_capability_contracts"] = upsert_record(
            artifacts["target_capability_contracts"], current
        )
        _checkpoint(paths, artifacts)
        _log(args, "Critic", "reviewing target capability contract")
        decision = review_target_capability_contract(
            current,
            seed=seed,
            dry_run=bool(
                args.dry_run
                or str(getattr(args, "critic_rollout", "lean")) != "legacy"
            ),
            source_pack_file=paths["source_pack"],
            artifact_files=_target_agent_files(paths),
            memory_files=_memory_files(paths, blackboard, branch_id, args),
        )
        decision = _bind_decision(decision, current, attempt=attempt + 1)
        _record_decision(decision, current, artifacts, paths, memory, blackboard, branch_id)
        _log_decision(args, "target_capability_contract", decision)
        if decision["decision"] == "promote":
            return {"status": "promote", "record": current, "decision": decision}
        if decision["decision"] == "rollback":
            return {"status": "rollback", "record": current, "decision": decision}
        if decision["decision"] != "repair":
            return {"status": "reject_to_memory", "record": current, "decision": decision}
        if attempt >= max_repairs:
            return {"status": "max_repair_iterations", "record": current, "decision": decision}
        _log(args, "Repair", "repairing target capability contract")
        contract_file = _write_control_file(
            paths, "target_capability_contract", current, decision
        )
        current = planner.repair(
            current,
            seed,
            artifact_files={**_target_agent_files(paths), "repair_contract": contract_file},
            dry_run=bool(args.dry_run),
            source_pack_file=paths["source_pack"],
            memory_files=_memory_files(paths, blackboard, branch_id, args),
        )
        current["status"] = "candidate"
    return {"status": "max_repair_iterations", "record": current, "decision": decision}


def _review_raw_seed(
    seed: dict[str, Any],
    *,
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    source_pack: dict[str, Any],
    chunks: list[dict[str, Any]],
    memory: RunMemory,
    scout: RawSeedScout,
    artifacts: dict[str, list[dict[str, Any]]],
    branch_id: str,
    blackboard: BranchBlackboard,
) -> dict[str, Any]:
    current = seed
    max_repairs = max(0, int(args.max_repair_iterations))
    decision: dict[str, Any] = {}
    for attempt in range(max_repairs + 1):
        recorded = _recorded_critic_decision(
            artifacts["critic_decisions"],
            stage="raw_seed",
            record=current,
            attempt=attempt + 1,
            branch_id=branch_id,
        )
        if recorded is not None:
            decision = recorded
            _log(args, "Critic", "replaying recorded raw-seed decision")
        else:
            if _critic_budget_exhausted(args, artifacts, branch_id):
                return {"status": "critic_step_limit", "record": current, "decision": {}}
            _log(args, "Critic", "reviewing raw seed")
            path_only_review: dict[str, Any] = {}
            if not args.dry_run:
                artifacts["raw_seeds"] = upsert_record(artifacts["raw_seeds"], current)
                _checkpoint(paths, artifacts)
                path_only_review = {
                    "record_file": paths["raw_seeds"],
                    "contract_decision_file": (
                        paths["control"]
                        / "raw_seed_review"
                        / (
                            f"{_slug(current.get('id', 'record'))}."
                            f"revision-{_record_revision_hash(current)[:16]}."
                            f"attempt-{attempt + 1}.json"
                        )
                    ),
                }
            decision = review_raw_seed(
                current,
                source_pack=source_pack,
                chunks=chunks,
                memory_context=memory.compact(stage="raw_seed"),
                dry_run=bool(args.dry_run),
                overlap_threshold=float(args.overlap_threshold),
                memory_files=_memory_files(paths, blackboard, branch_id, args),
                source_pack_path=paths["source_pack"],
                critic_rollout=str(getattr(args, "critic_rollout", "lean")),
                raw_seed_gate_mode=str(
                    getattr(args, "raw_seed_gate_mode", "research_novelty")
                ),
                **path_only_review,
            )
            decision = _bind_decision(decision, current, attempt=attempt + 1)
            _record_decision(
                decision,
                current,
                artifacts,
                paths,
                memory,
                blackboard,
                branch_id,
            )
        _log_decision(args, "raw_seed", decision)
        if decision.get("decision") == "promote":
            return {"status": "promote", "record": current, "decision": decision}
        if decision.get("decision") != "repair":
            return {"status": str(decision.get("decision", "reject_to_memory")), "record": current, "decision": decision}
        if attempt >= max_repairs:
            return {"status": "max_repair_iterations", "record": current, "decision": decision}
        _log(args, "Repair", "repairing raw seed")
        contract_file = _write_control_file(paths, "raw_seed", current, decision)
        try:
            repaired = scout.repair(
                current,
                repair_contract=decision,
                source_pack=source_pack,
                memory_context=memory.compact(stage="raw_seed"),
                dry_run=bool(args.dry_run),
                memory_files=_memory_files(paths, blackboard, branch_id, args),
                source_pack_path=paths["source_pack"],
                record_file=paths["raw_seeds"],
                repair_contract_file=contract_file,
            )
        except RetrievalPolicyError as exc:
            _log(
                args,
                "Repair",
                "raw-seed repair exhausted its retrieval correction; rejecting "
                f"this seed without terminating the run ({exc})",
            )
            return {
                "status": "reject_to_memory",
                "record": current,
                "decision": decision,
                "retrieval_error": str(exc),
            }
        current = _preserve_raw_seed_lineage(repaired, current)
        metadata = (
            dict(current.get("metadata", {}))
            if isinstance(current.get("metadata"), dict)
            else {}
        )
        metadata["pending_repair_contract_file"] = str(contract_file.resolve())
        current["metadata"] = metadata
        artifacts["raw_seeds"] = upsert_record(artifacts["raw_seeds"], current)
        del contract_file
        _checkpoint(paths, artifacts)
    return {"status": "max_repair_iterations", "record": current, "decision": decision}


def _review_mechanism_loop(
    mechanism: dict[str, Any],
    *,
    seed: dict[str, Any],
    support_request: dict[str, Any] | None,
    target_capability_contract: dict[str, Any],
    frontier_item: dict[str, Any] | None = None,
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    memory: RunMemory,
    blackboard: BranchBlackboard,
    branch_id: str,
    explorer: MechanismExplorer,
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    current = {**mechanism, "status": "candidate"}
    stage_name = "support mechanism" if support_request else "primary mechanism"
    max_repairs = max(0, int(args.max_repair_iterations))
    decision: dict[str, Any] = {}
    for attempt in range(max_repairs + 1):
        if _critic_budget_exhausted(args, artifacts, branch_id):
            return {"status": "critic_step_limit", "record": current, "decision": {}}
        artifacts["mechanisms"] = upsert_record(artifacts["mechanisms"], current)
        _checkpoint(paths, artifacts)
        _log(args, "Critic", f"reviewing {stage_name}")
        decision = review_mechanism(
            current,
            support_request=support_request,
            target_capability_contract=target_capability_contract,
            frontier_item=frontier_item,
            dry_run=bool(args.dry_run),
            source_pack_file=paths["source_pack"],
            artifact_files=_agent_files(paths),
            memory_files=_memory_files(paths, blackboard, branch_id, args),
        )
        decision = _bind_decision(decision, current, attempt=attempt + 1)
        _record_decision(decision, current, artifacts, paths, memory, blackboard, branch_id)
        _log_decision(args, "mechanism", decision)
        if decision["decision"] == "promote":
            return {"status": "promote", "record": current, "decision": decision}
        if decision["decision"] == "rollback":
            return {"status": "rollback", "record": current, "decision": decision}
        if decision["decision"] != "repair":
            return {"status": "reject_to_memory", "record": current, "decision": decision}
        if attempt >= max_repairs:
            return {"status": "max_repair_iterations", "record": current, "decision": decision}
        _log(args, "Repair", f"repairing {stage_name}")
        contract_file = _write_control_file(paths, "mechanism", current, decision)
        current = explorer.repair(
            current,
            seed,
            support_request=support_request,
            target_capability_contract=target_capability_contract,
            frontier_item=frontier_item,
            artifact_files={**_agent_files(paths), "repair_contract": contract_file},
            dry_run=bool(args.dry_run),
            source_pack_file=paths["source_pack"],
            memory_files=_memory_files(paths, blackboard, branch_id, args),
        )
        current["status"] = "candidate"
    return {"status": "max_repair_iterations", "record": current, "decision": decision}


def _review_coverage_loop(
    bundle: dict[str, Any],
    *,
    seed: dict[str, Any],
    mechanisms: list[dict[str, Any]],
    primary: dict[str, Any],
    target_capability_contract: dict[str, Any],
    frontier_item: dict[str, Any] | None = None,
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    memory: RunMemory,
    blackboard: BranchBlackboard,
    branch_id: str,
    planner: MechanismCoveragePlanner,
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    current = {**bundle, "status": "candidate"}
    max_repairs = max(0, int(args.max_repair_iterations))
    decision: dict[str, Any] = {}
    for attempt in range(max_repairs + 1):
        if _critic_budget_exhausted(args, artifacts, branch_id):
            return {"status": "critic_step_limit", "record": current, "decision": {}}
        artifacts["mechanism_bundles"] = upsert_record(artifacts["mechanism_bundles"], current)
        _checkpoint(paths, artifacts)
        _log(args, "Critic", "reviewing mechanism coverage")
        decision = review_coverage_plan(
            current,
            seed=seed,
            mechanisms=mechanisms,
            target_capability_contract=target_capability_contract,
            frontier_item=frontier_item,
            dry_run=bool(args.dry_run),
            source_pack_file=paths["source_pack"],
            artifact_files=_agent_files(paths),
            memory_files=_memory_files(paths, blackboard, branch_id, args),
        )
        decision = _bind_decision(decision, current, attempt=attempt + 1)
        _record_decision(decision, current, artifacts, paths, memory, blackboard, branch_id)
        _log_decision(args, "mechanism_coverage", decision)
        if decision["decision"] in {
            "sufficient",
            "needs_support",
            "needs_split",
            "locally_uncovered",
            "coverage_failed",
            "rollback",
        }:
            return {"status": decision["decision"], "record": current, "decision": decision}
        if decision["decision"] != "repair_plan":
            return {"status": "reject_to_memory", "record": current, "decision": decision}
        if attempt >= max_repairs:
            return {"status": "max_repair_iterations", "record": current, "decision": decision}
        _log(args, "Repair", "repairing mechanism coverage plan")
        contract_file = _write_control_file(paths, "mechanism_coverage", current, decision)
        current = planner.repair(
            current,
            seed,
            primary,
            mechanisms,
            target_capability_contract=target_capability_contract,
            frontier_item=frontier_item,
            artifact_files={**_agent_files(paths), "repair_contract": contract_file},
            dry_run=bool(args.dry_run),
            source_pack_file=paths["source_pack"],
            memory_files=_memory_files(paths, blackboard, branch_id, args),
        )
        current["status"] = "candidate"
    return {"status": "max_repair_iterations", "record": current, "decision": decision}


def _normalize_coverage_architect_result(
    architecture: dict[str, Any],
    *,
    bundle: dict[str, Any],
    seed: dict[str, Any],
    mechanisms: list[dict[str, Any]],
    target_capability_contract: dict[str, Any],
    frontier_item: dict[str, Any] | None,
    dry_run: bool,
) -> dict[str, Any]:
    raw = (
        dict(architecture.get("architect_result", {}))
        if isinstance(architecture.get("architect_result"), dict)
        else {}
    )
    requested = str(raw.get("decision", ""))
    common = {
        "stage": "mechanism_coverage",
        "decision_reason": str(raw.get("decision_reason", "")),
        "strongest_objection": str(raw.get("strongest_objection", "")),
        "target_stage": str(raw.get("target_stage", "")),
        "target_mechanism_ids": [
            str(item) for item in raw.get("target_mechanism_ids", [])
        ]
        if isinstance(raw.get("target_mechanism_ids"), list)
        else [],
        "preserve_mechanism_ids": list(bundle.get("source_mechanism_ids", [])),
        "repair_instructions": [],
        "blocking_findings": [],
        "warnings_to_carry": [],
        "support_requests": [],
        "frontier_splits": [
            dict(item)
            for item in raw.get("frontier_splits", [])
            if isinstance(item, dict)
        ],
        "promote_rationale": str(raw.get("decision_reason", "")),
    }
    structural_errors = bundle_contract_errors(
        bundle,
        mechanisms,
        require_closed=False,
        target_capability_contract=target_capability_contract,
        frontier_item=frontier_item,
    )
    if structural_errors:
        decision = {
            **common,
            "decision": "locally_uncovered" if frontier_item else "coverage_failed",
            "decision_reason": structural_errors[0],
            "strongest_objection": structural_errors[0],
            "blocking_findings": structural_errors,
        }
        return {"status": decision["decision"], "record": bundle, "decision": decision}

    if requested in {"needs_split", "locally_uncovered", "rollback"}:
        decision = {**common, "decision": requested}
        if requested == "needs_split" and not decision["frontier_splits"]:
            decision["decision"] = "locally_uncovered"
            decision["decision_reason"] = (
                "Coverage Architect requested a split without child frontiers."
            )
        return {"status": decision["decision"], "record": bundle, "decision": decision}

    deterministic = review_coverage_plan(
        bundle,
        seed=seed,
        mechanisms=mechanisms,
        target_capability_contract=target_capability_contract,
        frontier_item=frontier_item,
        dry_run=True,
        source_pack_file=".",
        artifact_files={},
        memory_files=None,
    )
    if requested == "sufficient" and deterministic.get("decision") == "sufficient":
        semantic_audit = raw.get("semantic_reduction_audit")
        semantic_audit = semantic_audit if isinstance(semantic_audit, dict) else {}
        if not dry_run and semantic_audit.get("outcome") != "sufficient":
            deterministic = {
                **common,
                "decision": "locally_uncovered" if frontier_item else "coverage_failed",
                "decision_reason": (
                    "Coverage Architect did not certify the semantic reduction."
                ),
                "strongest_objection": str(
                    semantic_audit.get("outcome", "missing semantic audit")
                ),
            }
    deterministic = {
        **deterministic,
        "decision_reason": str(
            raw.get("decision_reason") or deterministic.get("decision_reason", "")
        ),
        "strongest_objection": str(
            raw.get("strongest_objection")
            or deterministic.get("strongest_objection", "")
        ),
        "frontier_splits": common["frontier_splits"],
    }
    status = str(deterministic.get("decision", "locally_uncovered"))
    return {"status": status, "record": bundle, "decision": deterministic}


def _record_shadow_decision(
    artifacts: dict[str, list[dict[str, Any]]],
    paths: dict[str, pathlib.Path],
    *,
    stage: str,
    lean_decision: dict[str, Any],
    shadow_decision: dict[str, Any],
) -> None:
    record = {
        "schema_version": "shadow_critic_decision/v1",
        "stage": stage,
        "record_id": str(lean_decision.get("record_id", "")),
        "input_revision_hash": str(lean_decision.get("input_revision_hash", "")),
        "lean_decision": str(lean_decision.get("decision", "")),
        "shadow_decision": str(shadow_decision.get("decision", "")),
        "would_change_gate": str(lean_decision.get("decision", ""))
        != str(shadow_decision.get("decision", "")),
        "shadow_finding": str(
            shadow_decision.get("strongest_objection")
            or shadow_decision.get("decision_reason", "")
        ),
    }
    artifacts["shadow_critic_decisions"].append(record)
    write_jsonl(paths["shadow_critic_decisions"], artifacts["shadow_critic_decisions"])


def _review_semi_open_loop(
    record: dict[str, Any],
    *,
    seed: dict[str, Any],
    bundle: dict[str, Any],
    mechanisms: list[dict[str, Any]],
    target_capability_contract: dict[str, Any],
    frontier_item: dict[str, Any] | None = None,
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    memory: RunMemory,
    blackboard: BranchBlackboard,
    branch_id: str,
    composer: SemiOpenComposer,
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    current = {**record, "status": "candidate"}
    max_repairs = max(0, int(args.max_repair_iterations))
    decision: dict[str, Any] = {}
    for attempt in range(max_repairs + 1):
        if _critic_budget_exhausted(args, artifacts, branch_id):
            return {"status": "critic_step_limit", "record": current, "decision": {}}
        artifacts["semi_open_problem_tasks"] = upsert_record(artifacts["semi_open_problem_tasks"], current)
        _checkpoint(paths, artifacts)
        contract_errors = semi_open_contract_errors(
            current,
            bundle,
            mechanisms,
            target_capability_contract=target_capability_contract,
            frontier_item=frontier_item,
        )
        if contract_errors:
            decision = review_semi_open_problem(
                current,
                bundle=bundle,
                mechanisms=mechanisms,
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
                dry_run=True,
                source_pack_file=paths["source_pack"],
                artifact_files=_agent_files(paths),
                memory_files=_memory_files(paths, blackboard, branch_id, args),
                prover_probe=None,
            )
            if _unrepairable_semi_open_errors(contract_errors):
                decision = {
                    **decision,
                    "decision": "reject_to_memory",
                    "repair_instructions": [],
                    "blocking_findings": contract_errors,
                    "decision_reason": contract_errors[0],
                    "strongest_objection": contract_errors[0],
                }
            decision = _bind_decision(decision, current, attempt=attempt + 1)
            _record_decision(
                decision,
                current,
                artifacts,
                paths,
                memory,
                blackboard,
                branch_id,
            )
            _log_decision(args, "semi_open_problem", decision)
            if decision["decision"] != "repair":
                return {
                    "status": "reject_to_memory",
                    "record": current,
                    "decision": decision,
                }
            if attempt >= max_repairs:
                return {
                    "status": "max_repair_iterations",
                    "record": current,
                    "decision": decision,
                }
            _log(args, "Repair", "repairing semi-open problem before prover probes")
            contract_file = _write_control_file(
                paths, "semi_open_problem", current, decision
            )
            current = composer.repair(
                current,
                seed,
                bundle,
                mechanisms,
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
                artifact_files={
                    **_agent_files(paths),
                    "repair_contract": contract_file,
                },
                dry_run=bool(args.dry_run),
                source_pack_file=paths["source_pack"],
                memory_files=_memory_files(paths, blackboard, branch_id, args),
            )
            current["status"] = "candidate"
            continue
        probe = run_prover_probe(
            current,
            dry_run=bool(args.dry_run),
            source_pack_file=paths["source_pack"],
            artifact_files=_agent_files(paths),
            memory_files=_memory_files(paths, blackboard, branch_id, args),
            counts={
                "blind": int(args.blind_probes),
                "refute": int(args.refute_probes),
                "assisted": int(args.assisted_probes),
            },
            protocol=(
                "legacy"
                if str(getattr(args, "critic_rollout", "lean")) == "legacy"
                else "lean"
            ),
            gate_policy=(
                "difficult_open_problem/v2"
                if _uses_partial_support_policy(args)
                else "calibrated_problem/v1"
            ),
        )
        current = {**current, "prover_probe": probe}
        current["semi_open_revision_hash"] = canonical_hash(current)
        artifacts["semi_open_problem_tasks"] = upsert_record(
            artifacts["semi_open_problem_tasks"], current
        )
        _checkpoint(paths, artifacts)
        _log(args, "Critic", "reviewing semi-open problem")
        decision = review_semi_open_problem(
            current,
            bundle=bundle,
            mechanisms=mechanisms,
            target_capability_contract=target_capability_contract,
            frontier_item=frontier_item,
            dry_run=bool(
                args.dry_run
                or str(getattr(args, "critic_rollout", "lean")) != "legacy"
            ),
            source_pack_file=paths["source_pack"],
            artifact_files=_agent_files(paths),
            memory_files=_memory_files(paths, blackboard, branch_id, args),
            prover_probe=probe,
        )
        decision = _bind_decision(decision, current, attempt=attempt + 1)
        _record_decision(decision, current, artifacts, paths, memory, blackboard, branch_id)
        if (
            str(getattr(args, "critic_rollout", "lean")) == "shadow"
            and not args.dry_run
            and decision.get("decision") == "promote"
        ):
            shadow = review_semi_open_problem(
                current,
                bundle=bundle,
                mechanisms=mechanisms,
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
                dry_run=False,
                source_pack_file=paths["source_pack"],
                artifact_files=_agent_files(paths),
                memory_files=_memory_files(paths, blackboard, branch_id, args),
                prover_probe=probe,
            )
            _record_shadow_decision(
                artifacts,
                paths,
                stage="semi_open_problem",
                lean_decision=decision,
                shadow_decision=shadow,
            )
        _log_decision(args, "semi_open_problem", decision)
        if decision["decision"] in {"promote", "rollback"}:
            return {"status": decision["decision"], "record": current, "decision": decision}
        if decision["decision"] != "repair":
            return {"status": "reject_to_memory", "record": current, "decision": decision}
        if attempt >= max_repairs:
            return {"status": "max_repair_iterations", "record": current, "decision": decision}
        _log(args, "Repair", "repairing semi-open problem")
        contract_file = _write_control_file(paths, "semi_open_problem", current, decision)
        current = composer.repair(
            current,
            seed,
            bundle,
            mechanisms,
            target_capability_contract=target_capability_contract,
            frontier_item=frontier_item,
            artifact_files={**_agent_files(paths), "repair_contract": contract_file},
            dry_run=bool(args.dry_run),
            source_pack_file=paths["source_pack"],
            memory_files=_memory_files(paths, blackboard, branch_id, args),
        )
        current["status"] = "candidate"
    return {"status": "max_repair_iterations", "record": current, "decision": decision}


_IMMUTABLE_SEMI_OPEN_ERROR_MARKERS = (
    "semi-open.formal_context",
    "semi-open formal_context",
    "semi-open.target_reduction",
    "semi-open target_reduction",
    "semi-open.open_obligations",
    "semi-open open_obligations",
    "semi-open.value_contract",
    "semi-open value_contract",
    "semi-open.difficulty_contract",
    "semi-open difficulty_contract",
    "semi-open raw seed lineage",
    "semi-open task references",
    "semi-open task bundle hash",
    "semi-open task mechanism lineage",
    "semi-open task target capability contract lineage",
    "semi-open task frontier item lineage",
    "semi-open top-level frontier item lineage",
    "semi-open global impact path",
    "semi-open outcome effects",
    "semi-open composition must preserve",
    "changes the frozen interface",
    "semi-open audit trace",
    "semi_open.raw_seed_reference",
    "semi_open.mechanism_bundle_reference",
    "semi_open.frontier_item_reference",
    "semi_open mechanism record references",
    "semi-open frozen bundle:",
)


def _unrepairable_semi_open_errors(errors: list[str]) -> list[str]:
    """Select failures owned by normalization or frozen parent artifacts."""
    return [
        error
        for error in errors
        if any(marker in error for marker in _IMMUTABLE_SEMI_OPEN_ERROR_MARKERS)
    ]


def _fulfill_support_requests(
    requests: list[dict[str, Any]],
    *,
    seed: dict[str, Any],
    target_capability_contract: dict[str, Any],
    frontier_item: dict[str, Any] | None = None,
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    memory: RunMemory,
    blackboard: BranchBlackboard,
    branch_id: str,
    explorer: MechanismExplorer,
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    for request in requests:
        existing = support_for_request(
            artifacts["mechanisms"],
            str(request.get("id", "")),
            include_fixtures=bool(args and getattr(args, "dry_run", False)),
        )
        if existing:
            artifacts["mechanism_support_requests"] = upsert_record(
                artifacts["mechanism_support_requests"],
                mark_support_request_fulfilled(request, str(existing.get("id", ""))),
            )
            continue
        _log(args, "Support", "generating support mechanism")
        mechanism = explorer.generate_support(
            seed,
            request,
            target_capability_contract=target_capability_contract,
            frontier_item=frontier_item,
            artifact_files=_agent_files(paths),
            dry_run=bool(args.dry_run),
            source_pack_file=paths["source_pack"],
            memory_files=_memory_files(paths, blackboard, branch_id, args),
        )
        mechanism["status"] = "candidate"
        result = _review_mechanism_loop(
            mechanism,
            seed=seed,
            support_request=request,
            target_capability_contract=target_capability_contract,
            frontier_item=frontier_item,
            args=args,
            paths=paths,
            memory=memory,
            blackboard=blackboard,
            branch_id=branch_id,
            explorer=explorer,
            artifacts=artifacts,
        )
        if result["status"] == "rollback":
            return _rollback_result(result, "mechanism")
        if result["status"] == "critic_step_limit":
            return {"status": "critic_step_limit", "stage": "mechanism", "decision": {}}
        if result["status"] != "promote":
            failed = dict(request)
            failed["status"] = "exhausted"
            artifacts["mechanism_support_requests"] = upsert_record(
                artifacts["mechanism_support_requests"], failed
            )
            continue
        mechanism = result["record"]
        mechanism["status"] = "accepted"
        artifacts["mechanisms"] = upsert_record(artifacts["mechanisms"], mechanism)
        artifacts["mechanism_support_requests"] = upsert_record(
            artifacts["mechanism_support_requests"],
            mark_support_request_fulfilled(request, str(mechanism.get("id", ""))),
        )
        _checkpoint(paths, artifacts)
    return {"status": "promote"}


def _rollback_mechanism_from_decision(
    decision: dict[str, Any],
    *,
    seed: dict[str, Any],
    target_capability_contract: dict[str, Any],
    frontier_item: dict[str, Any] | None = None,
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    memory: RunMemory,
    blackboard: BranchBlackboard,
    branch_id: str,
    explorer: MechanismExplorer,
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    if str(decision.get("target_stage", "")) == "raw_seed":
        return {"status": "rollback_raw_seed", "stage": "raw_seed", "decision": decision}
    target_ids = [str(item) for item in decision.get("target_mechanism_ids", []) if str(item)]
    if not target_ids:
        return {
            "status": "invalid_rollback_target",
            "stage": "mechanism",
            "decision": decision,
        }
    frontier_item_id = str((frontier_item or {}).get("id", ""))
    active = (
        active_mechanisms_for_frontier(
            artifacts["mechanisms"],
            str(seed.get("id", "")),
            frontier_item_id,
            include_fixtures=bool(args and getattr(args, "dry_run", False)),
        )
        if frontier_item_id
        else active_mechanisms_for_seed(
            artifacts["mechanisms"],
            str(seed.get("id", "")),
            include_fixtures=bool(args and getattr(args, "dry_run", False)),
        )
    )
    known = {
        str(item.get("id", "")): item
        for item in active
    }
    if any(target_id not in known for target_id in target_ids):
        return {
            "status": "invalid_rollback_target",
            "stage": "mechanism",
            "decision": decision,
        }
    for target_id in target_ids:
        mechanism = known[target_id]
        request = next(
            (
                item
                for item in artifacts["mechanism_support_requests"]
                if str(item.get("id", "")) == str(mechanism.get("support_request_id", ""))
            ),
            None,
        )
        contract_file = _write_control_file(paths, "mechanism_rollback", mechanism, decision)
        revised = explorer.repair(
            mechanism,
            seed,
            support_request=request,
            target_capability_contract=target_capability_contract,
            frontier_item=frontier_item,
            artifact_files={**_agent_files(paths), "repair_contract": contract_file},
            dry_run=bool(args.dry_run),
            source_pack_file=paths["source_pack"],
            memory_files=_memory_files(paths, blackboard, branch_id, args),
        )
        result = _review_mechanism_loop(
            revised,
            seed=seed,
            support_request=request,
            target_capability_contract=target_capability_contract,
            frontier_item=frontier_item,
            args=args,
            paths=paths,
            memory=memory,
            blackboard=blackboard,
            branch_id=branch_id,
            explorer=explorer,
            artifacts=artifacts,
        )
        if result["status"] == "rollback":
            return _rollback_result(result, "mechanism")
        if result["status"] != "promote":
            return result
        revised = result["record"]
        revised["status"] = "accepted"
        artifacts["mechanisms"] = upsert_record(artifacts["mechanisms"], revised)
    artifacts["mechanism_bundles"], artifacts["semi_open_problem_tasks"] = refresh_dependency_statuses(
        artifacts["mechanisms"],
        artifacts["mechanism_bundles"],
        artifacts["semi_open_problem_tasks"],
        artifacts["target_capability_contracts"],
        artifacts["raw_seeds"],
        artifacts["frontier_items"],
        include_fixtures=bool(args and getattr(args, "dry_run", False)),
    )
    _checkpoint(paths, artifacts)
    return {"status": "promote", "decision": decision}


def _repair_raw_seed_after_rollback(
    seed: dict[str, Any],
    *,
    decision: dict[str, Any],
    rollback_count: int,
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    source_pack: dict[str, Any],
    memory: RunMemory,
    scout: RawSeedScout,
    artifacts: dict[str, list[dict[str, Any]]],
    branch_id: str,
) -> dict[str, Any]:
    contract_file = _write_control_file(paths, "raw_seed_rollback", seed, decision)
    repaired = scout.repair(
        seed,
        repair_contract=decision,
        source_pack=source_pack,
        memory_context=memory.compact(stage="raw_seed"),
        dry_run=bool(args.dry_run),
        memory_files=_run_level_reference_files(paths, args),
        source_pack_path=paths["source_pack"],
        record_file=paths["raw_seeds"],
        repair_contract_file=contract_file,
    )
    revised = _preserve_raw_seed_lineage(repaired, seed)
    metadata = dict(revised.get("metadata", {})) if isinstance(revised.get("metadata"), dict) else {}
    metadata["raw_seed_revision"] = rollback_count
    metadata["rollback_contract_file"] = str(contract_file.resolve())
    metadata["pending_repair_contract_file"] = str(contract_file.resolve())
    revised["metadata"] = metadata
    return revised


def _preserve_raw_seed_lineage(
    revised: dict[str, Any],
    previous: dict[str, Any],
) -> dict[str, Any]:
    out = dict(revised)
    out["id"] = str(previous.get("id", ""))
    previous_metadata = (
        dict(previous.get("metadata", {}))
        if isinstance(previous.get("metadata"), dict)
        else {}
    )
    revised_metadata = (
        dict(out.get("metadata", {}))
        if isinstance(out.get("metadata"), dict)
        else {}
    )
    out["metadata"] = {**previous_metadata, **revised_metadata}
    return out


def _resume_after_promoted_raw_seed(
    args: argparse.Namespace,
    state: dict[str, Any],
    repaired_raw_seeds: list[dict[str, Any]],
    seed: dict[str, Any],
) -> bool:
    if not args.resume:
        return False
    if str(state.get("stage", "")) not in {
        "mechanism",
        "target_capability_contract",
        "mechanism_coverage",
        "semi_open_problem",
    }:
        return False
    raw_seed_id = str(seed.get("id", ""))
    if str(state.get("promoted_raw_seed_hash", "")) != canonical_hash(seed):
        return False
    return any(
        str(record.get("id", "")) == raw_seed_id and canonical_hash(record) == canonical_hash(seed)
        for record in repaired_raw_seeds
    )




def _rollback_result(result: dict[str, Any], stage: str) -> dict[str, Any]:
    decision = result.get("decision", {})
    if str(decision.get("target_stage", "")) == "raw_seed":
        return {"status": "rollback_raw_seed", "stage": "raw_seed", "decision": decision}
    return {"status": "mechanism_rejected", "stage": stage, "decision": decision}


def _invalidate_seed_descendants(
    seed: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
    *,
    reason: str,
) -> None:
    raw_seed_id = str(seed.get("id", ""))
    _invalidate_target_contract_dependents(raw_seed_id, artifacts, reason=reason)
    artifacts["target_capability_contracts"] = [
        {
            **item,
            "status": "invalidated",
            "acceptance_state": "invalidated",
            "invalidation_reason": reason,
        }
        if str(item.get("raw_seed_reference", {}).get("id", "")) == raw_seed_id
        else item
        for item in artifacts["target_capability_contracts"]
    ]


def _invalidate_target_contract_dependents(
    raw_seed_id: str,
    artifacts: dict[str, list[dict[str, Any]]],
    *,
    reason: str,
) -> None:
    artifacts["frontier_items"] = [
        {
            **item,
            "status": "invalidated",
            "acceptance_state": "invalidated",
            "invalidation_reason": reason,
        }
        if str((item.get("raw_seed_reference") or {}).get("id", "")) == raw_seed_id
        else item
        for item in artifacts["frontier_items"]
    ]
    artifacts["frontier_states"] = [
        {**item, "status": "invalidated", "status_reason": reason}
        if str(item.get("raw_seed_id", "")) == raw_seed_id
        else item
        for item in artifacts["frontier_states"]
    ]
    artifacts["frontier_results"] = [
        {**item, "status": "invalidated", "invalidation_reason": reason}
        if str(item.get("raw_seed_id", "")) == raw_seed_id
        else item
        for item in artifacts["frontier_results"]
    ]
    artifacts["program_coverage"] = [
        {**item, "status": "invalidated", "invalidation_reason": reason}
        if str((item.get("raw_seed_reference") or {}).get("id", "")) == raw_seed_id
        else item
        for item in artifacts["program_coverage"]
    ]
    artifacts["mechanisms"] = [
        {**item, "status": "invalidated", "invalidation_reason": reason}
        if str(item.get("parent_seed_id", "")) == raw_seed_id
        else item
        for item in artifacts["mechanisms"]
    ]
    artifacts["mechanism_bundles"] = [
        {**item, "status": "invalidated", "invalidation_reason": reason}
        if str(item.get("raw_seed_id", "")) == raw_seed_id
        else item
        for item in artifacts["mechanism_bundles"]
    ]
    artifacts["mechanism_support_requests"] = [
        {**item, "status": "cancelled", "invalidation_reason": reason}
        if str(item.get("raw_seed_id", "")) == raw_seed_id
        and item.get("status") in {"pending", "fulfilled"}
        else item
        for item in artifacts["mechanism_support_requests"]
    ]
    artifacts["semi_open_problem_tasks"] = [
        {**item, "status": "invalidated", "invalidation_reason": reason}
        if str(
            (
                item.get("raw_seed_reference")
                if isinstance(item.get("raw_seed_reference"), dict)
                else {}
            ).get("id", "")
        )
        == raw_seed_id
        else item
        for item in artifacts["semi_open_problem_tasks"]
    ]


def _invalidate_frontier_descendants(
    frontier_item_id: str,
    artifacts: dict[str, list[dict[str, Any]]],
    *,
    reason: str,
    include_root: bool,
) -> None:
    """Invalidate one frontier's local lineage while preserving sibling work."""
    descendant_ids: set[str] = set()
    changed = True
    while changed:
        changed = False
        parents = {frontier_item_id, *descendant_ids}
        for item in artifacts["frontier_items"]:
            item_id = str(item.get("id", ""))
            parent_ids = {
                str(value) for value in item.get("parent_frontier_item_ids", [])
            }
            if item_id and item_id not in descendant_ids and parent_ids & parents:
                descendant_ids.add(item_id)
                changed = True
    downstream_ids = {frontier_item_id, *descendant_ids}
    item_ids = downstream_ids if include_root else descendant_ids
    artifacts["frontier_items"] = [
        {**item, "status": "invalidated", "invalidation_reason": reason}
        if str(item.get("id", "")) in item_ids
        else item
        for item in artifacts["frontier_items"]
    ]
    artifacts["frontier_states"] = [
        {**item, "status": "invalidated", "status_reason": reason}
        if str(item.get("frontier_item_id", "")) in downstream_ids
        else item
        for item in artifacts["frontier_states"]
    ]
    artifacts["frontier_results"] = [
        {**item, "status": "invalidated", "invalidation_reason": reason}
        if str((item.get("frontier_item_reference") or {}).get("id", ""))
        in downstream_ids
        else item
        for item in artifacts["frontier_results"]
    ]
    artifacts["mechanisms"] = [
        {**item, "status": "invalidated", "invalidation_reason": reason}
        if downstream_ids
        & {str(value) for value in item.get("applicable_frontier_item_ids", [])}
        else item
        for item in artifacts["mechanisms"]
    ]
    artifacts["mechanism_support_requests"] = [
        {**item, "status": "cancelled", "invalidation_reason": reason}
        if str(item.get("frontier_item_id", "")) in downstream_ids
        and item.get("status") in {"pending", "fulfilled"}
        else item
        for item in artifacts["mechanism_support_requests"]
    ]
    artifacts["mechanism_bundles"] = [
        {**item, "status": "invalidated", "invalidation_reason": reason}
        if str((item.get("frontier_item_reference") or {}).get("id", ""))
        in downstream_ids
        else item
        for item in artifacts["mechanism_bundles"]
    ]
    artifacts["semi_open_problem_tasks"] = [
        {**item, "status": "invalidated", "invalidation_reason": reason}
        if _task_frontier_id(item) in downstream_ids
        else item
        for item in artifacts["semi_open_problem_tasks"]
    ]
    for coverage in artifacts["program_coverage"]:
        rows = coverage.get("frontiers", [])
        if any(
            str((row.get("frontier_item_reference") or {}).get("id", ""))
            in downstream_ids
            for row in rows
            if isinstance(row, dict)
        ):
            coverage["status"] = "invalidated"
            coverage["invalidation_reason"] = reason


def _record_decision(
    decision: dict[str, Any],
    record: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
    paths: dict[str, pathlib.Path],
    memory: RunMemory,
    blackboard: BranchBlackboard,
    branch_id: str,
) -> dict[str, Any] | None:
    _bind_recorded_decision_identity(
        decision,
        record=record,
        branch_id=branch_id,
    )
    compact_decision, evidence = externalize_raw_critic_evidence(decision)
    decision.clear()
    decision.update(compact_decision)
    if evidence is not None:
        committed_evidence_ids = {
            str(reference.get("id", ""))
            for stored_decision in artifacts["critic_decisions"]
            for reference in stored_decision.get("evidence_references", [])
            if isinstance(reference, dict) and str(reference.get("id", ""))
        }
        artifacts["critic_evidence"] = _persist_critic_evidence(
            paths["critic_evidence"],
            evidence,
            records=artifacts["critic_evidence"],
            committed_evidence_ids=committed_evidence_ids,
        )
    artifacts["critic_decisions"] = upsert_record(
        artifacts["critic_decisions"], decision
    )
    action = str(decision.get("decision", ""))
    receipt: dict[str, Any] | None = None
    if action in {"promote", "sufficient", "substantive_partial"}:
        validation_mode = "dry_run" if os.environ.get("CONJECTURER_DRY_RUN") == "1" else "live"
        receipt = _build_promotion_receipt(
            decision,
            record,
            validation_mode=validation_mode,
        )
        artifacts["promotion_receipts"] = upsert_record(
            artifacts["promotion_receipts"], receipt
        )
    memory.add(
        kind="critic_decision",
        stage=str(decision.get("stage", "")),
        source_record_id=str(record.get("id", "")),
        content=decision,
        reason=str(decision.get("decision_reason", "")),
    )
    _record_event(
        blackboard,
        branch_id,
        stage=str(decision.get("stage", "")),
        actor="Multi-Mechanism Pipeline Critic",
        event_type="critic_decision",
        record=record,
        summary=str(decision.get("decision_reason", "")),
        payload=decision,
    )
    write_jsonl(paths["critic_decisions"], artifacts["critic_decisions"])
    return receipt


def _bind_recorded_decision_identity(
    decision: dict[str, Any],
    *,
    record: dict[str, Any],
    branch_id: str,
) -> None:
    decision["branch_id"] = branch_id
    decision["id"] = _critic_decision_id(
        stage=str(decision.get("stage", "")),
        record_id=str(record.get("id", "")),
        input_revision_hash=str(decision.get("input_revision_hash", "")),
        attempt=int(decision.get("attempt", 0) or 0),
    )


def _critic_decision_id(
    *, stage: str, record_id: str, input_revision_hash: str, attempt: int
) -> str:
    return (
        f"critic-decision::{stage}::{record_id}::{input_revision_hash}::"
        f"attempt-{int(attempt)}"
    )


def _recorded_critic_decision(
    decisions: list[dict[str, Any]],
    *,
    stage: str,
    record: dict[str, Any],
    attempt: int,
    branch_id: str,
) -> dict[str, Any] | None:
    """Return the committed decision for an interrupted review, if present."""
    expected_id = _critic_decision_id(
        stage=stage,
        record_id=str(record.get("id", "")),
        input_revision_hash=_record_revision_hash(record),
        attempt=attempt,
    )
    for decision in decisions:
        if str(decision.get("id", "")) != expected_id:
            continue
        if str(decision.get("branch_id", "")) != branch_id:
            raise RuntimeError(
                f"recorded critic decision {expected_id!r} has the wrong branch"
            )
        return copy.deepcopy(decision)
    return None


def _build_promotion_receipt(
    decision: dict[str, Any],
    record: dict[str, Any],
    *,
    validation_mode: str,
) -> dict[str, Any]:
    receipt = {
        "schema_version": PROMOTION_RECEIPT_SCHEMA_VERSION,
        "id": (
            f"{decision.get('stage', '')}:{record.get('id', '')}:"
            f"{decision.get('input_revision_hash', '')}:{decision.get('attempt', 0)}"
        ),
        "stage": str(decision.get("stage", "")),
        "record_id": str(record.get("id", "")),
        "record_revision_hash": str(decision.get("input_revision_hash", "")),
        "record_trust_hash": artifact_trust_hash(record),
        "decision_hash": canonical_hash(decision),
        "decision": str(decision.get("decision", "")),
        "attempt": int(decision.get("attempt", 0) or 0),
        "validation_mode": validation_mode,
        "acceptance_state": (
            "fixture" if validation_mode == "dry_run" else "accepted"
        ),
    }
    receipt["receipt_hash"] = _promotion_receipt_hash(receipt)
    return receipt


def _persist_critic_evidence(
    path: pathlib.Path,
    evidence: dict[str, Any],
    *,
    records: list[dict[str, Any]] | None = None,
    committed_evidence_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    errors = critic_evidence_errors(evidence)
    if errors:
        raise RuntimeError("invalid critic evidence: " + "; ".join(errors))
    records = copy.deepcopy(records if records is not None else read_jsonl(path))
    evidence_id = str(evidence.get("id", ""))
    previous = next(
        (item for item in records if str(item.get("id", "")) == evidence_id),
        None,
    )
    if previous is not None:
        if canonical_runtime_hash(previous) != canonical_runtime_hash(evidence):
            if (
                committed_evidence_ids is not None
                and evidence_id not in committed_evidence_ids
            ):
                records = [
                    evidence
                    if str(item.get("id", "")) == evidence_id
                    else item
                    for item in records
                ]
                write_jsonl(path, records)
                return records
            raise NonRetryablePipelineError(
                f"conflicting immutable critic evidence {evidence_id!r}"
            )
        return records
    records.append(evidence)
    write_jsonl(path, records)
    return records


def _critic_budget_exhausted(
    args: argparse.Namespace,
    artifacts: dict[str, list[dict[str, Any]]],
    branch_id: str,
) -> bool:
    branch_steps = sum(
        1
        for decision in artifacts["critic_decisions"]
        if str(decision.get("branch_id", "")) == branch_id
    )
    return branch_steps >= max(1, int(args.max_critic_steps))


def _record_event(
    blackboard: BranchBlackboard,
    branch_id: str,
    *,
    stage: str,
    actor: str,
    event_type: str,
    record: dict[str, Any],
    summary: str,
    payload: Any,
) -> None:
    blackboard.add_event(
        branch_id,
        stage=stage,
        actor=actor,
        event_type=event_type,
        record_id=str(record.get("id", "")),
        summary=summary,
        payload_compact=payload,
    )


def _load_source_pack(args: argparse.Namespace, paths: dict[str, pathlib.Path]) -> dict[str, Any]:
    source_pack = load_source_pack(
        args.source,
        args.focus,
        max_files=int(args.max_source_files),
        max_chars=int(args.max_source_chars),
        repo_root=_REPO_ROOT,
    )
    if args.resume and paths["source_pack"].exists():
        persisted = read_json_file(paths["source_pack"])
        if _json_hash(persisted) != _json_hash(source_pack):
            raise RuntimeError(
                "Resume source pack does not match the current source/focus/limits; "
                "start a new output directory."
            )
        return persisted
    write_json_file(paths["source_pack"], source_pack)
    return source_pack


def _prepare_retrieval(
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    *,
    source_pack: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    shared_identity = getattr(args, "_parallel_retrieval_identity", None)
    shared_policy = getattr(args, "_parallel_retrieval_policy", None)
    if isinstance(shared_identity, dict) and isinstance(shared_policy, dict):
        return dict(shared_identity), copy.deepcopy(shared_policy)
    mode = str(args.retrieval_mode)
    top_k = int(args.retrieval_top_k)
    if top_k < 1:
        raise ValueError("--retrieval-top-k must be at least 1")
    scholar_domain_ids = sorted(
        {int(value) for value in getattr(args, "scholar_domain_id", [])}
    )
    if any(value < 1 for value in scholar_domain_ids):
        raise ValueError("--scholar-domain-id must be positive")
    if scholar_domain_ids and mode != "scholar_only":
        raise ValueError("--scholar-domain-id requires --retrieval-mode scholar_only")
    scholar_max_year = getattr(args, "scholar_max_year", None)
    if scholar_max_year is not None:
        scholar_max_year = int(scholar_max_year)
        if scholar_max_year < 1:
            raise ValueError("--scholar-max-year must be positive")
        if mode != "scholar_only":
            raise ValueError(
                "--scholar-max-year requires --retrieval-mode scholar_only"
            )
    scholar_max_retries = int(getattr(args, "scholar_max_retries", 0))
    scholar_retry_backoff = float(
        getattr(args, "scholar_retry_backoff_seconds", 0)
    )
    if scholar_max_retries < 0:
        raise ValueError("--scholar-max-retries must be nonnegative")
    if scholar_retry_backoff < 0:
        raise ValueError("--scholar-retry-backoff-seconds must be nonnegative")
    corpus_root = pathlib.Path(args.source).expanduser().resolve()
    index_file = ""
    index_schema_version = ""
    file_count = len(source_pack.get("documents", []))
    chunk_count = len(source_chunks(source_pack))
    if mode in {"frozen_corpus", "open_web"}:
        index_manifest = retrieval.build_index(
            corpus_root,
            paths["retrieval_index"],
            excluded_paths=(pathlib.Path(args.output_dir),),
        )
        corpus_hash = index_manifest.corpus_hash
        index_schema_version = index_manifest.schema_version
        file_count = index_manifest.file_count
        chunk_count = index_manifest.chunk_count
        index_file = str(paths["retrieval_index"].resolve())
    else:
        corpus_hash = _json_hash(
            {
                "focus": source_pack.get("focus", ""),
                "documents": source_pack.get("documents", []),
            }
        )

    tool_file = pathlib.Path(retrieval.__file__).resolve()
    output_root = pathlib.Path(args.output_dir).expanduser().resolve()
    try:
        excluded_output = output_root.relative_to(corpus_root).as_posix()
    except ValueError:
        excluded_output = ""
    policy: dict[str, Any] = {
        "schema_version": "retrieval_policy/v1",
        "mode": mode,
        "corpus_root": str(corpus_root),
        "corpus_hash": corpus_hash,
        "index_schema_version": index_schema_version,
        "index_file": index_file,
        "tool_file": str(tool_file),
        "tool_hash": hashlib.sha256(tool_file.read_bytes()).hexdigest(),
        "top_k": top_k,
        "max_per_paper": retrieval.DEFAULT_MAX_PER_PAPER,
        "max_local_rounds": 2,
        "web_search_enabled": mode == "open_web",
        "scholar_api_enabled": mode == "scholar_only",
        "excluded_path_names": list(retrieval.EXCLUDED_DIR_NAMES),
        "excluded_file_stems": list(retrieval.EXCLUDED_FILE_STEMS),
        "excluded_corpus_paths": [excluded_output] if excluded_output else [],
        "authority": {
            "discovery": ["seed", "target", "primary", "support"],
            "audit_only": ["coverage", "composer", "critic"],
            "solve_only": ["prover_probe"],
            "frozen_change_route": ["support", "repair", "rollback"],
        },
    }
    if mode == "scholar_only":
        policy["scholar_api"] = {
            "base_url": retrieval.normalize_scholar_base_url(
                args.scholar_api_base_url
            ),
            "search_modes": list(retrieval.SCHOLAR_SEARCH_MODES),
            "default_search_mode": "fast",
            "timeout_seconds": retrieval.DEFAULT_SCHOLAR_TIMEOUT_SECONDS,
            "max_retries": scholar_max_retries,
            "retry_backoff_seconds": scholar_retry_backoff,
            "allowed_l2_domain_ids": scholar_domain_ids,
            "include_details_in_search": False,
            "local_corpus_enabled": False,
            "built_in_web_search_enabled": False,
        }
        if scholar_max_year is not None:
            policy["scholar_api"]["max_publication_year"] = scholar_max_year
    policy_hash = _json_hash(
        {
            key: value
            for key, value in policy.items()
            if key not in {"corpus_root", "index_file", "tool_file"}
        }
    )
    policy["policy_hash"] = policy_hash
    identity = {
        "mode": mode,
        "corpus_root": str(corpus_root),
        "corpus_hash": corpus_hash,
        "policy_hash": policy_hash,
        "index_schema_version": index_schema_version,
        "top_k": top_k,
        "file_count": file_count,
        "chunk_count": chunk_count,
    }
    return identity, policy


def _validate_resume_retrieval_identity(
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    identity: dict[str, Any],
) -> None:
    if not args.resume:
        return
    if not paths["manifest"].exists():
        if _resume_identity_bootstrap_allowed(paths):
            return
        raise RuntimeError(
            "Resume output has pipeline artifacts but no retrieval-aware run manifest. "
            "Start a new output directory."
        )
    manifest = read_json_file(paths["manifest"])
    previous = manifest.get("retrieval") if isinstance(manifest, dict) else None
    if not isinstance(previous, dict):
        raise RuntimeError(
            "Resume manifest has no retrieval identity; start a new output directory."
        )
    identity_fields = (
        "mode",
        "corpus_root",
        "corpus_hash",
        "policy_hash",
        "index_schema_version",
        "top_k",
    )
    mismatches = [
        f"{field}: persisted={previous.get(field)!r}, current={identity.get(field)!r}"
        for field in identity_fields
        if previous.get(field) != identity.get(field)
    ]
    if mismatches:
        raise RuntimeError(
            "Resume retrieval identity mismatch; start a new output directory. "
            + "; ".join(mismatches)
        )


def _resume_identity_bootstrap_allowed(paths: dict[str, pathlib.Path]) -> bool:
    """Allow the benchmark's pre-seeded raw input, but no progressed branch."""
    progressed = (
        "target_anchors",
        "research_candidates",
        "joint_mechanisms",
        "joint_coverage_assessments",
        "mechanism_acceptance_receipts",
        "candidate_challenges",
        "resolution_candidates",
        "joint_search_states",
        "seed_generation_plans",
        "seed_portfolios",
        "portfolio_dedup_decisions",
        "seed_continuation_decisions",
        "mechanism_catalog",
        "target_capability_contracts",
        "mechanisms",
        "mechanism_support_requests",
        "mechanism_relations",
        "mechanism_bundles",
        "semi_open_problem_tasks",
        "critic_decisions",
        "promotion_receipts",
        "branch_states",
    )
    return not any(
        paths[name].is_file() and bool(paths[name].read_text(encoding="utf-8").strip())
        for name in progressed
    )


def _coverage_candidate_snapshot(
    candidate: dict[str, Any],
    assessment: dict[str, Any],
    *,
    candidate_reference: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Reconstruct the candidate fields needed to validate historical lineage."""
    reference = candidate_reference or assessment.get("candidate_reference")
    reference = reference if isinstance(reference, dict) else {}
    snapshot = copy.deepcopy(candidate)
    snapshot["revision"] = int(reference.get("revision", 0) or 0)
    snapshot["candidate_revision_hash"] = str(reference.get("revision_hash", ""))
    snapshot["frontier_signature"] = str(
        assessment.get("frontier_signature", "")
    )
    accepted_hashes = assessment.get("accepted_mechanism_revision_hashes")
    accepted_hashes = accepted_hashes if isinstance(accepted_hashes, dict) else {}
    mechanism_set = _candidate_mechanism_state(snapshot)
    mechanism_set = copy.deepcopy(mechanism_set)
    accepted_ids = [str(item) for item in accepted_hashes]
    mechanism_set.update(
        {
            "mechanism_ids": accepted_ids,
            "accepted_mechanism_ids": accepted_ids,
            "rejected_mechanism_ids": [],
            "pending_mechanism_id": "",
            "coverage_assessment_reference": {},
        }
    )
    snapshot["mechanism_set"] = mechanism_set
    snapshot.pop("mechanism_chain", None)
    return snapshot


def _joint_coverage_resume_errors(
    artifacts: dict[str, list[dict[str, Any]]],
    *,
    candidates_by_id: dict[str, dict[str, Any]],
    mechanisms_by_id: dict[str, dict[str, Any]],
) -> list[str]:
    """Validate current assessments fully and historical ones by immutable envelope."""
    errors: list[str] = []
    assessments = artifacts.get("joint_coverage_assessments", [])
    ids = [str(item.get("id", "")) for item in assessments]
    if len(ids) != len(set(ids)):
        errors.append("joint coverage assessment IDs must be unique")
    current_keys: set[tuple[str, str]] = set()
    for assessment in assessments:
        label = f"joint_coverage_assessment[{assessment.get('id', '')!r}]"
        reference = assessment.get("candidate_reference")
        reference = reference if isinstance(reference, dict) else {}
        candidate_id = str(reference.get("id", ""))
        frontier = str(assessment.get("frontier_signature", ""))
        if not candidate_id or candidate_id not in candidates_by_id:
            errors.append(f"{label} references an unknown candidate")
            continue
        if str(reference.get("frontier_signature", "")) != frontier:
            errors.append(f"{label} candidate frontier reference is stale")
        if assessment.get("status") not in {"current", "invalidated"}:
            errors.append(f"{label} status is invalid")
        payload = {
            key: copy.deepcopy(value)
            for key, value in assessment.items()
            if key not in {"assessment_hash", "status"}
        }
        if str(assessment.get("assessment_hash", "")) != canonical_hash(payload):
            errors.append(f"{label} assessment_hash is stale")

        accepted_hashes = assessment.get("accepted_mechanism_revision_hashes")
        selected_hashes = assessment.get("mechanism_revision_hashes")
        selected_ids = [
            str(item) for item in assessment.get("selected_mechanism_ids", [])
        ]
        if not isinstance(accepted_hashes, dict) or not accepted_hashes:
            errors.append(f"{label} accepted mechanism revision hashes are required")
            continue
        if not isinstance(selected_hashes, dict) or set(selected_hashes) != set(
            selected_ids
        ):
            errors.append(f"{label} selected mechanism revision set is stale")
        elif any(
            str(selected_hashes.get(mechanism_id, ""))
            != str(accepted_hashes.get(mechanism_id, ""))
            for mechanism_id in selected_ids
        ):
            errors.append(f"{label} selected mechanism revisions disagree with accepted revisions")
        if not set(selected_ids) <= set(accepted_hashes):
            errors.append(f"{label} selects a mechanism outside its accepted set")

        if assessment.get("status") != "current":
            continue
        current_key = (candidate_id, frontier)
        if current_key in current_keys:
            errors.append(
                f"{label} duplicates a current assessment for candidate/frontier {current_key!r}"
            )
            continue
        current_keys.add(current_key)
        candidate = candidates_by_id[candidate_id]
        current_accepted = set(_candidate_accepted_mechanism_ids(candidate))
        if str(candidate.get("frontier_signature", "")) != frontier:
            errors.append(f"{label} is current for a stale frontier")
            continue
        if current_accepted != set(accepted_hashes):
            errors.append(f"{label} is current for a stale accepted mechanism set")
            continue
        mechanisms: list[dict[str, Any]] = []
        unresolved = False
        for mechanism_id, revision_hash in accepted_hashes.items():
            mechanism = mechanisms_by_id.get(str(mechanism_id))
            if mechanism is None or str(
                mechanism.get("joint_mechanism_revision_hash", "")
            ) != str(revision_hash):
                errors.append(
                    f"{label} cannot resolve accepted mechanism revision {mechanism_id!r}"
                )
                unresolved = True
                continue
            mechanisms.append(mechanism)
        if unresolved:
            continue
        snapshot = _coverage_candidate_snapshot(candidate, assessment)
        errors.extend(
            f"{label}: {error}"
            for error in joint_coverage_assessment_errors(
                assessment,
                candidate=snapshot,
                mechanisms=mechanisms,
            )
        )
    return list(dict.fromkeys(errors))


def _joint_challenge_resume_errors(
    artifacts: dict[str, list[dict[str, Any]]],
    *,
    candidates_by_id: dict[str, dict[str, Any]],
) -> list[str]:
    """Validate current challenges and replay invalidated historical receipts."""
    errors: list[str] = []
    for challenge in artifacts.get("candidate_challenges", []):
        label = f"candidate_challenge[{challenge.get('id', '')!r}]"
        candidate_reference = challenge.get("candidate_reference")
        candidate_reference = (
            candidate_reference if isinstance(candidate_reference, dict) else {}
        )
        candidate_id = str(candidate_reference.get("id", ""))
        candidate = candidates_by_id.get(candidate_id)
        if candidate is None:
            errors.append(f"{label} references an unknown candidate")
            continue
        current_reference = {
            "id": str(candidate.get("id", "")),
            "revision": int(candidate.get("revision", 0) or 0),
            "revision_hash": str(candidate.get("candidate_revision_hash", "")),
        }
        if candidate_reference != current_reference:
            # Historical challenger receipts are inert after a frontier revision.
            expected_hash = canonical_runtime_hash(
                {
                    key: copy.deepcopy(value)
                    for key, value in challenge.items()
                    if key != "challenge_hash"
                }
            )
            if str(challenge.get("challenge_hash", "")) != expected_hash:
                errors.append(
                    f"{label}: candidate_challenge.challenge_hash is stale"
                )
            continue
        errors.extend(
            f"{label}: {error}"
            for error in candidate_challenge_errors(
                challenge,
                candidate=candidate,
            )
        )
    for candidate in candidates_by_id.values():
        if candidate.get("status") != "accepted":
            continue
        coverage_assessment = _latest_joint_coverage_assessment(
            candidate,
            artifacts,
            decision="substantive_partial",
        )
        if coverage_assessment is None:
            errors.append(
                f"accepted candidate {candidate.get('id', '')!r} must have a "
                "current substantive partial-support assessment"
            )
            continue
        matches = _matching_current_accept_challenges(
            candidate,
            coverage_assessment=coverage_assessment,
            artifacts=artifacts,
        )
        if len(matches) != 1:
            errors.append(
                f"accepted candidate {candidate.get('id', '')!r} must have exactly "
                "one current Final Challenger accept receipt"
            )
    return list(dict.fromkeys(errors))


def _matching_current_accept_challenges(
    candidate: dict[str, Any],
    *,
    coverage_assessment: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    return [
        challenge
        for challenge in artifacts.get("candidate_challenges", [])
        if isinstance(challenge, dict)
        and challenge.get("decision") == "accept"
        and not candidate_challenge_errors(
            challenge,
            candidate=candidate,
            coverage_assessment=coverage_assessment,
        )
    ]


def _write_manifest_identity(
    args: argparse.Namespace,
    paths: dict[str, pathlib.Path],
    identity: dict[str, Any],
) -> None:
    existing = read_json_file(paths["manifest"]) if paths["manifest"].exists() else {}
    manifest = dict(existing) if isinstance(existing, dict) else {}
    manifest.update(
        {
            "pipeline": "joint_frontier_mechanism",
            "schema_version": str(
                getattr(args, "_pipeline_schema_version", JOINT_PIPELINE_SCHEMA_VERSION)
            ),
            "dry_run": bool(args.dry_run),
            "retrieval": identity,
        }
    )
    write_json_file(paths["manifest"], manifest)


def _safe_read_jsonl(path: pathlib.Path) -> list[dict[str, Any]]:
    try:
        return [item for item in read_jsonl(path) if isinstance(item, dict)]
    except (OSError, ValueError, json.JSONDecodeError):
        return []


def _parallel_attempt_summary(paths: dict[str, pathlib.Path]) -> dict[str, Any]:
    parallel_root = paths.get("parallel")
    parent_tasks = _safe_read_jsonl(paths["semi_open_problem_tasks"])
    summary: dict[str, Any] = {
        "merged_accepted_sops": sum(
            1 for item in parent_tasks if item.get("status") == "accepted"
        ),
        "unmerged_accepted_sops": 0,
        "final_challenger_accepts_awaiting_projection": 0,
        "projected_candidates_awaiting_gate": 0,
        "incomplete_attempts": 0,
        "attempts": [],
    }
    if parallel_root is None or not parallel_root.exists():
        return summary
    for ready_file in sorted(parallel_root.glob("*/attempt-*/ready.json")):
        attempt_root = ready_file.parent
        if (attempt_root / "merged.json").exists():
            continue
        summary["incomplete_attempts"] += 1
        baseline_file = attempt_root / "baseline_artifacts.json"
        try:
            baseline = read_json_file(baseline_file) if baseline_file.exists() else {}
        except (OSError, ValueError, json.JSONDecodeError):
            baseline = {}
        baseline = baseline if isinstance(baseline, dict) else {}
        output = attempt_root / "output"
        candidates = _safe_read_jsonl(output / "research_candidates.jsonl")
        challenges = _safe_read_jsonl(output / "candidate_challenges.jsonl")
        tasks = _safe_read_jsonl(output / "semi_open_problem_tasks.jsonl")
        baseline_candidate_ids = {
            str(item.get("id", ""))
            for item in baseline.get("research_candidates", [])
            if isinstance(item, dict)
        }
        baseline_challenge_ids = {
            str(item.get("id", ""))
            for item in baseline.get("candidate_challenges", [])
            if isinstance(item, dict)
        }
        baseline_task_ids = {
            str(item.get("id", ""))
            for item in baseline.get("semi_open_problem_tasks", [])
            if isinstance(item, dict)
        }
        new_candidates = [
            item
            for item in candidates
            if str(item.get("id", "")) not in baseline_candidate_ids
        ]
        new_challenges = [
            item
            for item in challenges
            if str(item.get("id", "")) not in baseline_challenge_ids
        ]
        new_tasks = [
            item for item in tasks if str(item.get("id", "")) not in baseline_task_ids
        ]
        projected_candidate_ids = {
            str((_joint_candidate_reference(item) or {}).get("id", ""))
            for item in new_tasks
        }
        awaiting_projection = {
            str(item.get("id", ""))
            for item in new_candidates
            if item.get("status") == "accepted"
            and str(item.get("id", "")) not in projected_candidate_ids
        }
        challenge_accept_ids = {
            str((item.get("candidate_reference") or {}).get("id", ""))
            for item in new_challenges
            if item.get("decision") == "accept"
        }
        summary["unmerged_accepted_sops"] += sum(
            1 for item in new_tasks if item.get("status") == "accepted"
        )
        summary["final_challenger_accepts_awaiting_projection"] += len(
            awaiting_projection | (challenge_accept_ids - projected_candidate_ids)
        )
        summary["projected_candidates_awaiting_gate"] += sum(
            1 for item in new_tasks if item.get("status") == "candidate"
        )
        worker_status_file = output / "work" / "run_status.json"
        try:
            worker_status = (
                read_json_file(worker_status_file)
                if worker_status_file.exists()
                else {}
            )
        except (OSError, ValueError, json.JSONDecodeError):
            worker_status = {}
        try:
            ready = read_json_file(ready_file)
        except (OSError, ValueError, json.JSONDecodeError):
            ready = {}
        summary["attempts"].append(
            {
                "seed_id": str((ready or {}).get("seed_id", "")),
                "attempt_root": str(attempt_root),
                "status": (
                    "completed"
                    if (attempt_root / "completed.json").exists()
                    else str((worker_status or {}).get("status", "ready"))
                ),
                "last_stage": str((worker_status or {}).get("last_stage", "")),
                "last_candidate_id": str(
                    (worker_status or {}).get("last_candidate_id", "")
                ),
            }
        )
    return summary


def _update_run_status_progress(
    status: dict[str, Any],
    *,
    paths: dict[str, pathlib.Path],
    artifacts: dict[str, list[dict[str, Any]]],
) -> None:
    if paths["checkpoint_current"].exists():
        try:
            status["last_checkpoint_id"] = _checkpoint_id_from_current(paths)
        except RuntimeError:
            pass
    states = artifacts.get("joint_search_states", [])
    if states:
        state = states[-1]
        raw_reference = state.get("raw_seed_reference")
        raw_reference = raw_reference if isinstance(raw_reference, dict) else {}
        status["last_seed_id"] = str(raw_reference.get("id", ""))
        status["last_stage"] = str(state.get("last_transition", "joint_search"))
        candidate_ids = [
            *state.get("active_candidate_ids", []),
            *state.get("accepted_candidate_ids", []),
        ]
        status["last_candidate_id"] = str(candidate_ids[-1]) if candidate_ids else ""
        return
    branches = artifacts.get("branch_states", [])
    if branches:
        branch = branches[-1]
        status["last_seed_id"] = str(branch.get("raw_seed_id", ""))
        status["last_stage"] = str(branch.get("stage", ""))


def _json_hash(value: Any) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _artifact_paths(output_dir: pathlib.Path, work_dir: pathlib.Path) -> dict[str, pathlib.Path]:
    return {
        "run_lock": work_dir / "run.lock",
        "run_status": work_dir / "run_status.json",
        "source_pack": work_dir / "source_pack.json",
        "retrieval_index": work_dir / "retrieval.sqlite",
        "retrieval_policy": work_dir / "retrieval_policy.json",
        "retrieval_trace": work_dir / "retrieval_events.jsonl",
        "memory": work_dir / "memory.jsonl",
        "branch_blackboard": work_dir / "branch_blackboard",
        "memory_index": work_dir / "memory_index.jsonl",
        "critic_decisions": work_dir / "critic_decisions.jsonl",
        "critic_evidence": work_dir / "critic_evidence.jsonl",
        "problem_statement_repairs": work_dir / "problem_statement_repairs.jsonl",
        "shadow_critic_decisions": work_dir / "shadow_critic_decisions.jsonl",
        "promotion_receipts": work_dir / "promotion_receipts.jsonl",
        "branch_states": work_dir / "branch_states.jsonl",
        "control": work_dir / "control",
        "manifest": work_dir / "run_manifest.json",
        "checkpoint_current": work_dir / "checkpoints" / "CURRENT",
        "checkpoint_generations": work_dir / "checkpoints" / "generations",
        "checkpoint_snapshot": work_dir / "checkpoint_snapshot.json",
        "checkpoint_commit": work_dir / "checkpoint_commit.json",
        "parallel": work_dir / "parallel",
        "joint_attempts": work_dir / "joint_attempts",
        "joint_search_states": work_dir / "joint_search_states.jsonl",
        "seed_generation_plans": work_dir / "seed_generation_plans.jsonl",
        "seed_portfolios": work_dir / "seed_portfolios.jsonl",
        "portfolio_dedup_decisions": work_dir / "portfolio_dedup_decisions.jsonl",
        "seed_continuation_decisions": work_dir / "seed_continuation_decisions.jsonl",
        "raw_seeds": output_dir / "raw_seeds.jsonl",
        "repaired_raw": output_dir / "repaired_raw_seeds.jsonl",
        "target_anchors": output_dir / "target_anchors.jsonl",
        "research_candidates": output_dir / "research_candidates.jsonl",
        "joint_mechanisms": output_dir / "joint_mechanisms.jsonl",
        "joint_coverage_assessments": output_dir / "joint_coverage_assessments.jsonl",
        "mechanism_catalog": output_dir / "mechanism_catalog.jsonl",
        "mechanism_acceptance_receipts": output_dir / "mechanism_acceptance_receipts.jsonl",
        "candidate_challenges": output_dir / "candidate_challenges.jsonl",
        "resolution_candidates": output_dir / "resolution_candidates.jsonl",
        "target_capability_contracts": output_dir / "target_capability_contracts.jsonl",
        "frontier_items": output_dir / "frontier_items.jsonl",
        "frontier_states": work_dir / "frontier_states.jsonl",
        "frontier_results": output_dir / "frontier_results.jsonl",
        "program_coverage": output_dir / "program_coverage.jsonl",
        "mechanisms": output_dir / "mechanisms.jsonl",
        "mechanism_support_requests": output_dir / "mechanism_support_requests.jsonl",
        "mechanism_relations": output_dir / "mechanism_relations.jsonl",
        "mechanism_bundles": output_dir / "mechanism_bundles.jsonl",
        "semi_open_problem_tasks": output_dir / "semi_open_problem_tasks.jsonl",
        "sop_capabilities": output_dir / "sop_capabilities.jsonl",
        "sop_coverage_assessments": output_dir / "sop_coverage_assessments.jsonl",
        "sop_bundles": output_dir / "sop_bundles.jsonl",
        "paper_level_challenges": output_dir / "paper_level_challenges.jsonl",
        "paper_level_conjectures": output_dir / "paper_level_conjectures.jsonl",
    }


def _reject_accidental_output_reuse(
    args: argparse.Namespace,
    *,
    output_dir: pathlib.Path,
    paths: dict[str, pathlib.Path],
) -> None:
    """Require explicit resume semantics before touching an existing run."""

    if args.resume:
        return
    ignored = {
        paths["run_lock"].absolute(),
        paths["run_status"].absolute(),
        (paths["parallel"].parent / "parallel_failures.json").absolute(),
    }
    existing = sorted(
        (
            candidate
            for candidate in output_dir.rglob("*")
            if (candidate.is_file() or candidate.is_symlink())
            and candidate.absolute() not in ignored
        ),
        key=lambda candidate: candidate.as_posix(),
    )
    if not existing:
        return
    shown = ", ".join(
        candidate.relative_to(output_dir).as_posix() for candidate in existing[:5]
    )
    if len(existing) > 5:
        shown += f", ... ({len(existing)} files total)"
    raise RuntimeError(
        "output directory already contains pipeline state but --resume was not "
        f"supplied: {shown}. Re-run with --resume or choose a new --output-dir."
    )


def _empty_artifacts() -> dict[str, list[dict[str, Any]]]:
    return {
        "raw_seeds": [],
        "repaired_raw_seeds": [],
        "target_anchors": [],
        "research_candidates": [],
        "joint_mechanisms": [],
        "joint_coverage_assessments": [],
        "mechanism_catalog": [],
        "mechanism_acceptance_receipts": [],
        "candidate_challenges": [],
        "resolution_candidates": [],
        "joint_search_states": [],
        "seed_generation_plans": [],
        "seed_portfolios": [],
        "portfolio_dedup_decisions": [],
        "seed_continuation_decisions": [],
        "target_capability_contracts": [],
        "frontier_items": [],
        "frontier_states": [],
        "frontier_results": [],
        "program_coverage": [],
        "mechanisms": [],
        "mechanism_support_requests": [],
        "mechanism_relations": [],
        "mechanism_bundles": [],
        "semi_open_problem_tasks": [],
        "sop_capabilities": [],
        "sop_coverage_assessments": [],
        "sop_bundles": [],
        "paper_level_challenges": [],
        "paper_level_conjectures": [],
        "critic_decisions": [],
        "critic_evidence": [],
        "problem_statement_repairs": [],
        "shadow_critic_decisions": [],
        "promotion_receipts": [],
        "branch_states": [],
    }


def _load_artifacts(paths: dict[str, pathlib.Path]) -> dict[str, list[dict[str, Any]]]:
    try:
        loaded = load_checkpoint(
            public_paths=_public_artifact_paths(paths),
            generations_dir=paths["checkpoint_generations"],
            current_path=paths["checkpoint_current"],
            legacy_snapshot_path=paths.get("checkpoint_snapshot"),
            legacy_commit_path=paths.get("checkpoint_commit"),
            legacy_artifact_defaults={
                "critic_evidence": _legacy_sidecar_records(
                    paths["critic_evidence"]
                ),
                "problem_statement_repairs": lambda committed_artifacts: (
                    _legacy_committed_statement_repair_records(
                        paths["problem_statement_repairs"], committed_artifacts
                    )
                ),
            },
        )
    except RuntimeError as exc:
        raise NonRetryablePipelineError(
            f"checkpoint recovery invariant failed: {exc}"
        ) from exc
    return loaded if loaded is not None else _empty_artifacts()


def _legacy_sidecar_records(path: pathlib.Path) -> list[dict[str, Any]]:
    """Best-effort input used only when upgrading a pre-sidecar checkpoint."""

    try:
        return read_jsonl(path)
    except (OSError, ValueError, json.JSONDecodeError):
        return []


def _legacy_committed_statement_repair_records(
    path: pathlib.Path,
    committed_artifacts: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Keep only legacy receipts whose repair is visible in the checkpoint."""

    candidates = {
        str(candidate.get("id", "")): candidate
        for candidate in committed_artifacts.get("research_candidates", [])
        if isinstance(candidate, dict) and str(candidate.get("id", ""))
    }
    retained: list[dict[str, Any]] = []
    for receipt in _legacy_sidecar_records(path):
        if receipt.get("decision") != "repair":
            continue
        repaired_ref = receipt.get("repaired_candidate_reference")
        repaired_ref = repaired_ref if isinstance(repaired_ref, dict) else {}
        source_ref = receipt.get("source_candidate_reference")
        source_ref = source_ref if isinstance(source_ref, dict) else {}
        candidate_id = str(repaired_ref.get("id", ""))
        candidate = candidates.get(candidate_id)
        if (
            candidate is None
            or candidate_id != str(source_ref.get("id", ""))
            or not str(repaired_ref.get("revision_hash", ""))
        ):
            continue
        metadata = candidate.get("metadata")
        metadata = metadata if isinstance(metadata, dict) else {}
        normalization = metadata.get("problem_statement_normalization")
        normalization = normalization if isinstance(normalization, dict) else {}
        try:
            candidate_revision = int(candidate.get("revision", 0) or 0)
            repaired_revision = int(repaired_ref.get("revision", 0) or 0)
            normalization_count = int(normalization.get("count", 0) or 0)
        except (TypeError, ValueError):
            continue
        exact_revision = (
            candidate_revision == repaired_revision
            and str(candidate.get("candidate_revision_hash", ""))
            == str(repaired_ref.get("revision_hash", ""))
        )
        committed_lineage = (
            candidate_revision >= repaired_revision
            and normalization_count >= 1
            and str(normalization.get("trigger_hash", ""))
            == str(receipt.get("trigger_hash", ""))
            and str(normalization.get("source_revision_hash", ""))
            == str(source_ref.get("revision_hash", ""))
        )
        if exact_revision or committed_lineage:
            retained.append(receipt)
    return retained


def _load_raw_seed_input(
    path_value: str | pathlib.Path,
    *,
    expected_count: int,
    output_raw_seed_path: pathlib.Path,
) -> list[dict[str, Any]]:
    """Load an explicit new-run seed input without treating it as resume state."""

    path = pathlib.Path(path_value).expanduser().resolve()
    if path == output_raw_seed_path.expanduser().resolve():
        raise ValueError("--raw-seed-input must not point at the output raw_seeds.jsonl")
    if not path.is_file():
        raise FileNotFoundError(f"raw seed input does not exist: {path}")
    records = read_jsonl(path)
    if len(records) != expected_count:
        raise ValueError(
            f"raw seed input contains {len(records)} records; expected {expected_count}"
        )
    ids = [str(record.get("id", "")).strip() for record in records]
    if any(not record_id for record_id in ids):
        raise ValueError("every raw seed input record requires a nonempty id")
    if len(set(ids)) != len(ids):
        raise ValueError("raw seed input record ids must be unique")
    prepared: list[dict[str, Any]] = []
    for record in records:
        seed = copy.deepcopy(record)
        seed.pop("validation_mode", None)
        seed.pop("acceptance_state", None)
        prepared.append(seed)
    return prepared


def _validate_critic_evidence_references(
    artifacts: dict[str, list[dict[str, Any]]],
    evidence_source: str | pathlib.Path | list[dict[str, Any]],
) -> None:
    evidence_records = (
        read_jsonl(evidence_source)
        if isinstance(evidence_source, (str, pathlib.Path))
        else copy.deepcopy(evidence_source)
    )
    evidence_by_id: dict[str, dict[str, Any]] = {}
    failures: list[str] = []
    for evidence in evidence_records:
        evidence_id = str(evidence.get("id", ""))
        if evidence_id in evidence_by_id:
            failures.append(f"duplicate critic evidence ID {evidence_id!r}")
            continue
        evidence_by_id[evidence_id] = evidence
        failures.extend(
            f"critic_evidence[{evidence_id!r}]: {error}"
            for error in critic_evidence_errors(evidence)
        )
    for decision in artifacts.get("critic_decisions", []):
        decision_id = str(decision.get("id", ""))
        failures.extend(
            f"critic_decision[{decision_id!r}]: {error}"
            for error in critic_evidence_reference_errors(
                decision, evidence_by_id
            )
        )
    if failures:
        raise NonRetryablePipelineError(
            "critic evidence validation failed: "
            + "; ".join(dict.fromkeys(failures))
        )


def _reconcile_checkpoint_sidecars(
    paths: dict[str, pathlib.Path],
    artifacts: dict[str, list[dict[str, Any]]],
) -> None:
    """Materialize checkpoint-owned sidecars and discard orphan evidence."""

    referenced_ids = {
        str(reference.get("id", ""))
        for decision in artifacts.get("critic_decisions", [])
        if isinstance(decision, dict)
        for reference in decision.get("evidence_references", [])
        if isinstance(reference, dict) and str(reference.get("id", ""))
    }
    evidence = [
        record
        for record in artifacts.get("critic_evidence", [])
        if isinstance(record, dict) and str(record.get("id", "")) in referenced_ids
    ]
    if evidence != artifacts.get("critic_evidence", []):
        artifacts["critic_evidence"] = evidence
    write_jsonl(paths["critic_evidence"], artifacts["critic_evidence"])
    write_jsonl(
        paths["problem_statement_repairs"],
        artifacts.get("problem_statement_repairs", []),
    )


def _rebuild_committed_runtime_context(
    paths: dict[str, pathlib.Path],
    artifacts: dict[str, list[dict[str, Any]]],
    *,
    enabled: bool,
    max_records: int,
) -> None:
    """Rebuild prompt-visible memory solely from CURRENT checkpoint records."""

    try:
        memory = RunMemory(
            paths["memory"],
            enabled=enabled,
            max_records=max_records,
        )
    except (OSError, ValueError, json.JSONDecodeError):
        # Runtime memory is a checkpoint-derived prompt cache.  A torn or
        # otherwise corrupt cache must not make an intact CURRENT unusable.
        write_jsonl(paths["memory"], [])
        memory = RunMemory(
            paths["memory"],
            enabled=enabled,
            max_records=max_records,
        )
    if enabled:
        memory.reconcile_critic_decisions(artifacts.get("critic_decisions", []))
    else:
        write_jsonl(paths["memory"], [])

    root = paths["branch_blackboard"]
    blackboard = BranchBlackboard(root, enabled=enabled)
    existing_events: dict[str, dict[str, Any]] = {}
    if root.exists():
        for path in root.glob("*.jsonl"):
            try:
                events = read_jsonl(path)
            except (OSError, ValueError, json.JSONDecodeError):
                events = []
            for event in events:
                event_id = str(event.get("id", ""))
                if event_id:
                    existing_events[event_id] = event

    by_branch: dict[str, list[dict[str, Any]]] = {}

    def add_event(
        *,
        branch_id: str,
        stage: str,
        actor: str,
        event_type: str,
        record_id: str,
        summary: str,
        payload: Any,
    ) -> None:
        if not enabled or not branch_id:
            return
        identity = {
            "branch_id": branch_id,
            "stage": stage,
            "actor": actor,
            "event_type": event_type,
            "record_id": record_id,
            "summary": summary,
            "payload": payload,
        }
        event_id = "bb-committed-" + canonical_runtime_hash(identity)[:16]
        previous = existing_events.get(event_id, {})
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        compact_payload: Any = payload if len(encoded) <= 1800 else encoded[:1797] + "..."
        committed_created_at = ""
        if isinstance(payload, dict):
            committed_created_at = str(
                payload.get("created_at")
                or payload.get("created_at_utc")
                or payload.get("timestamp")
                or ""
            )
        by_branch.setdefault(branch_id, []).append(
            {
                "id": event_id,
                "created_at": str(previous.get("created_at", ""))
                or committed_created_at,
                "branch_id": branch_id,
                "stage": stage,
                "actor": actor,
                "event_type": event_type,
                "record_id": record_id,
                "summary": summary[:600],
                "summary_prompt": "",
                "payload_compact": compact_payload,
            }
        )

    for decision in artifacts.get("critic_decisions", []):
        if not isinstance(decision, dict):
            continue
        add_event(
            branch_id=str(decision.get("branch_id", "")),
            stage=str(decision.get("stage", "")),
            actor="Multi-Mechanism Pipeline Critic",
            event_type="critic_decision",
            record_id=str(decision.get("record_id", "")),
            summary=str(decision.get("decision_reason", "")),
            payload=decision,
        )

    if root.exists():
        expected_names = {blackboard.path(branch_id).name for branch_id in by_branch}
        for path in root.glob("*.jsonl"):
            if path.name not in expected_names:
                path.unlink(missing_ok=True)
    for branch_id, events in by_branch.items():
        write_jsonl(blackboard.path(branch_id), events)


def _validate_problem_statement_repairs(path: pathlib.Path) -> None:
    records = read_jsonl(path)
    seen_ids: set[str] = set()
    failures: list[str] = []
    for record in records:
        record_id = str(record.get("id", ""))
        if not record_id or record_id in seen_ids:
            failures.append(
                f"duplicate or empty problem statement repair ID {record_id!r}"
            )
        seen_ids.add(record_id)
        failures.extend(
            f"problem_statement_repair[{record_id!r}]: {error}"
            for error in statement_repair_receipt_errors(record)
        )
    if failures:
        raise NonRetryablePipelineError(
            "problem statement repair validation failed: "
            + "; ".join(dict.fromkeys(failures))
        )


def _validate_resume_artifact_versions(
    artifacts: dict[str, list[dict[str, Any]]],
    *,
    expected_validation_mode: str | None = None,
    expected_pipeline_schema: str | None = None,
) -> None:
    expected = {
        "target_anchors": TARGET_ANCHOR_SCHEMA_VERSION,
        "research_candidates": RESEARCH_CANDIDATE_SCHEMA_VERSION,
        "joint_mechanisms": JOINT_MECHANISM_SCHEMA_VERSION,
        "joint_coverage_assessments": JOINT_COVERAGE_ASSESSMENT_SCHEMA_VERSION,
        "mechanism_catalog": MECHANISM_CATALOG_SCHEMA_VERSION,
        "mechanism_acceptance_receipts": MECHANISM_ACCEPTANCE_RECEIPT_SCHEMA_VERSION,
        "resolution_candidates": RESEARCH_CANDIDATE_SCHEMA_VERSION,
        "seed_portfolios": SEED_PORTFOLIO_SCHEMA_VERSION,
        "portfolio_dedup_decisions": PORTFOLIO_DEDUP_SCHEMA_VERSION,
        "seed_continuation_decisions": SEED_CONTINUATION_SCHEMA_VERSION,
        "seed_generation_plans": SEED_GENERATION_PLAN_SCHEMA_VERSION,
        "target_capability_contracts": TARGET_CAPABILITY_CONTRACT_SCHEMA_VERSION,
        "frontier_items": FRONTIER_ITEM_SCHEMA_VERSION,
        "frontier_results": FRONTIER_RESULT_SCHEMA_VERSION,
        "mechanisms": MECHANISM_SCHEMA_VERSION,
        "mechanism_bundles": MECHANISM_BUNDLE_SCHEMA_VERSION,
        "semi_open_problem_tasks": SEMI_OPEN_SCHEMA_VERSION,
        "sop_capabilities": SOP_CAPABILITY_SCHEMA_VERSION,
        "sop_coverage_assessments": SOP_COVERAGE_SCHEMA_VERSION,
        "sop_bundles": SOP_BUNDLE_SCHEMA_VERSION,
        "paper_level_challenges": PAPER_LEVEL_CHALLENGE_SCHEMA_VERSION,
        "paper_level_conjectures": PAPER_LEVEL_CONJECTURE_SCHEMA_VERSION,
    }
    legacy_versions = {
        "research_candidates": {"research_candidate/v5"},
        "resolution_candidates": {"research_candidate/v5"},
        "joint_mechanisms": {"joint_mechanism/v3"},
    }
    failures = [
        f"{kind}[{record.get('id', '')!r}] uses {record.get('schema_version')!r}; expected {version!r}"
        for kind, version in expected.items()
        for record in artifacts[kind]
        if record.get("schema_version") != version
        and record.get("schema_version") not in legacy_versions.get(kind, set())
    ]
    failures.extend(
        "candidate_challenges["
        f"{record.get('id', '')!r}] uses {record.get('schema_version')!r}; "
        f"expected one of {sorted(SUPPORTED_CANDIDATE_CHALLENGE_SCHEMA_VERSIONS)!r}"
        for record in artifacts["candidate_challenges"]
        if record.get("schema_version")
        not in SUPPORTED_CANDIDATE_CHALLENGE_SCHEMA_VERSIONS
    )
    allowed_state_schemas = (
        {expected_pipeline_schema}
        if expected_pipeline_schema
        else SUPPORTED_JOINT_PIPELINE_SCHEMA_VERSIONS
    )
    allowed_state_schemas = {
        *allowed_state_schemas,
        LEGACY_JOINT_PIPELINE_SCHEMA_VERSION,
    }
    failures.extend(
        "joint_search_states["
        f"{record.get('id', '')!r}] uses {record.get('schema_version')!r}; "
        f"expected one of {sorted(allowed_state_schemas)!r}"
        for record in artifacts["joint_search_states"]
        if record.get("schema_version") not in allowed_state_schemas
    )
    if (
        not artifacts["target_capability_contracts"]
        and any(
            artifacts[kind]
            for kind in (
                "frontier_items",
                "mechanisms",
                "mechanism_bundles",
            )
        )
        or (
            not artifacts["target_capability_contracts"]
            and any(
                item.get("schema_version") != DIRECT_SOP_SCHEMA_VERSION
                for item in artifacts["semi_open_problem_tasks"]
            )
        )
    ):
        failures.append(
            "downstream artifacts exist without target_capability_contract/v4 lineage"
        )
    failures.extend(_promotion_receipt_errors(artifacts))
    seeds_by_id = {
        str(item.get("id", "")): item
        for item in artifacts.get("raw_seeds", [])
        if isinstance(item, dict)
    }
    anchors_by_id = {
        str(item.get("id", "")): item
        for item in artifacts.get("target_anchors", [])
        if isinstance(item, dict)
    }
    candidates_by_id = {
        str(item.get("id", "")): item
        for item in artifacts.get("research_candidates", [])
        if isinstance(item, dict)
    }
    mechanisms_by_id = {
        str(item.get("id", "")): item
        for item in artifacts.get("joint_mechanisms", [])
        if isinstance(item, dict)
    }
    receipts_by_id = {
        str(item.get("id", "")): item
        for item in artifacts.get("mechanism_acceptance_receipts", [])
        if isinstance(item, dict)
    }
    tasks_by_id = {
        str(item.get("id", "")): item
        for item in artifacts.get("semi_open_problem_tasks", [])
        if isinstance(item, dict)
    }
    all_seeds_by_id = {
        str(item.get("id", "")): item
        for item in [
            *artifacts.get("raw_seeds", []),
            *artifacts.get("repaired_raw_seeds", []),
        ]
        if isinstance(item, dict)
    }
    sop_capabilities_by_id = {
        str(item.get("id", "")): item
        for item in artifacts.get("sop_capabilities", [])
        if isinstance(item, dict)
    }
    for capability in artifacts.get("sop_capabilities", []):
        task_id = str((capability.get("sop_reference") or {}).get("id", ""))
        failures.extend(
            f"sop_capability[{capability.get('id', '')!r}]: {error}"
            for error in sop_capability_errors(
                capability,
                task=tasks_by_id.get(task_id),
            )
        )
    coverages_by_id = {
        str(item.get("id", "")): item
        for item in artifacts.get("sop_coverage_assessments", [])
        if isinstance(item, dict)
    }
    for coverage in artifacts.get("sop_coverage_assessments", []):
        seed_id = str((coverage.get("raw_seed_reference") or {}).get("id", ""))
        anchor_id = str(
            (coverage.get("target_anchor_reference") or {}).get("id", "")
        )
        snapshot = [
            item
            for item in artifacts.get("sop_capabilities", [])
            if str((item.get("raw_seed_reference") or {}).get("id", ""))
            == seed_id
        ]
        seed = all_seeds_by_id.get(seed_id)
        anchor = anchors_by_id.get(anchor_id)
        if seed is None or anchor is None:
            failures.append(
                f"sop_coverage[{coverage.get('id', '')!r}] has missing seed or anchor"
            )
        else:
            failures.extend(
                f"sop_coverage[{coverage.get('id', '')!r}]: {error}"
                for error in sop_coverage_errors(
                    coverage,
                    seed=seed,
                    anchor=anchor,
                    capability_records=snapshot,
                )
            )
    bundles_by_id = {
        str(item.get("id", "")): item
        for item in artifacts.get("sop_bundles", [])
        if isinstance(item, dict)
    }
    for bundle in artifacts.get("sop_bundles", []):
        coverage = coverages_by_id.get(
            str((bundle.get("coverage_assessment_reference") or {}).get("id", ""))
        )
        snapshot = [
            sop_capabilities_by_id[item_id]
            for item_id in bundle.get("selected_sop_capability_ids", [])
            if item_id in sop_capabilities_by_id
        ]
        if coverage is None:
            failures.append(f"sop_bundle[{bundle.get('id', '')!r}] has missing coverage")
        else:
            failures.extend(
                f"sop_bundle[{bundle.get('id', '')!r}]: {error}"
                for error in sop_bundle_errors(
                    bundle,
                    capability_records=snapshot,
                    coverage=coverage,
                )
            )
    papers_by_id = {
        str(item.get("id", "")): item
        for item in artifacts.get("paper_level_conjectures", [])
        if isinstance(item, dict)
    }
    for paper in artifacts.get("paper_level_conjectures", []):
        bundle = bundles_by_id.get(
            str((paper.get("sop_bundle_reference") or {}).get("id", ""))
        )
        if bundle is None:
            failures.append(
                f"paper_level_conjecture[{paper.get('id', '')!r}] has missing SOP bundle"
            )
        else:
            failures.extend(
                f"paper_level_conjecture[{paper.get('id', '')!r}]: {error}"
                for error in paper_level_conjecture_errors(paper, bundle=bundle)
            )
    for challenge in artifacts.get("paper_level_challenges", []):
        paper = papers_by_id.get(
            str((challenge.get("paper_conjecture_reference") or {}).get("id", ""))
        )
        bundle = bundles_by_id.get(
            str((challenge.get("sop_bundle_reference") or {}).get("id", ""))
        )
        if paper is None or bundle is None:
            failures.append(
                f"paper_level_challenge[{challenge.get('id', '')!r}] has missing lineage"
            )
        else:
            failures.extend(
                f"paper_level_challenge[{challenge.get('id', '')!r}]: {error}"
                for error in paper_level_challenge_errors(
                    challenge,
                    paper=paper,
                    bundle=bundle,
                )
            )
    catalog_by_id = {
        str(item.get("id", "")): item
        for item in artifacts.get("mechanism_catalog", [])
        if isinstance(item, dict)
    }
    dedup_by_id = {
        str(item.get("id", "")): item
        for item in artifacts.get("portfolio_dedup_decisions", [])
        if isinstance(item, dict)
    }
    continuation_by_id = {
        str(item.get("id", "")): item
        for item in artifacts.get("seed_continuation_decisions", [])
        if isinstance(item, dict)
    }
    portfolios_by_seed = {
        str((item.get("raw_seed_reference") or {}).get("id", "")): item
        for item in artifacts.get("seed_portfolios", [])
        if isinstance(item, dict)
    }
    if len(receipts_by_id) != len(
        artifacts.get("mechanism_acceptance_receipts", [])
    ):
        failures.append("mechanism acceptance receipt IDs must be unique")
    failures.extend(
        _joint_coverage_resume_errors(
            artifacts,
            candidates_by_id=candidates_by_id,
            mechanisms_by_id=mechanisms_by_id,
        )
    )
    failures.extend(
        _joint_challenge_resume_errors(
            artifacts,
            candidates_by_id=candidates_by_id,
        )
    )
    for anchor in artifacts.get("target_anchors", []):
        raw_ref = anchor.get("raw_seed_reference")
        raw_ref = raw_ref if isinstance(raw_ref, dict) else {}
        seed = seeds_by_id.get(str(raw_ref.get("id", "")))
        if seed is None:
            failures.append(
                f"target_anchor[{anchor.get('id', '')!r}] references an unknown raw seed"
            )
            continue
        failures.extend(
            f"target_anchor[{anchor.get('id', '')!r}]: {error}"
            for error in target_anchor_errors(anchor, seed=seed)
        )
    for candidate in [
        *artifacts.get("research_candidates", []),
        *artifacts.get("resolution_candidates", []),
    ]:
        if candidate.get("schema_version") == "research_candidate/v5":
            continue
        raw_ref = candidate.get("raw_seed_reference")
        raw_ref = raw_ref if isinstance(raw_ref, dict) else {}
        anchor_ref = candidate.get("target_anchor_reference")
        anchor_ref = anchor_ref if isinstance(anchor_ref, dict) else {}
        seed = seeds_by_id.get(str(raw_ref.get("id", "")))
        anchor = anchors_by_id.get(str(anchor_ref.get("id", "")))
        if seed is None or anchor is None:
            failures.append(
                f"research_candidate[{candidate.get('id', '')!r}] has unresolved lineage"
            )
            continue
        failures.extend(
            f"research_candidate[{candidate.get('id', '')!r}]: {error}"
            for error in research_candidate_errors(
                candidate, seed=seed, anchor=anchor
            )
        )
    for mechanism in artifacts.get("joint_mechanisms", []):
        if mechanism.get("schema_version") == "joint_mechanism/v3":
            continue
        raw_ref = mechanism.get("raw_seed_reference")
        raw_ref = raw_ref if isinstance(raw_ref, dict) else {}
        anchor_ref = mechanism.get("target_anchor_reference")
        anchor_ref = anchor_ref if isinstance(anchor_ref, dict) else {}
        seed = seeds_by_id.get(str(raw_ref.get("id", "")))
        anchor = anchors_by_id.get(str(anchor_ref.get("id", "")))
        candidate = candidates_by_id.get(str(mechanism.get("candidate_id", "")))
        if seed is None or anchor is None or candidate is None:
            failures.append(
                f"joint_mechanism[{mechanism.get('id', '')!r}] has unresolved lineage"
            )
            continue
        historical = mechanism.get("status") in {
            "rejected",
            "invalidated",
            "resolution_candidate",
        }
        failures.extend(
            f"joint_mechanism[{mechanism.get('id', '')!r}]: {error}"
            for error in joint_mechanism_errors(
                mechanism,
                seed=seed,
                anchor=anchor,
                candidate=None if historical else candidate,
            )
        )
    decisions_by_hash = {
        canonical_hash(item): item
        for item in artifacts.get("critic_decisions", [])
        if isinstance(item, dict) and item.get("stage") == "joint_mechanism"
    }
    for receipt in artifacts.get("mechanism_acceptance_receipts", []):
        receipt_label = f"mechanism_receipt[{receipt.get('id', '')!r}]"
        failures.extend(
            f"{receipt_label}: {error}"
            for error in mechanism_acceptance_receipt_envelope_errors(receipt)
        )
        mechanism_ref = receipt.get("mechanism_reference")
        mechanism_ref = mechanism_ref if isinstance(mechanism_ref, dict) else {}
        mechanism = mechanisms_by_id.get(str(mechanism_ref.get("id", "")))
        candidate = candidates_by_id.get(str(receipt.get("candidate_id", "")))
        anchor = next(
            (
                item
                for item in anchors_by_id.values()
                if str(item.get("anchor_hash", ""))
                == str(receipt.get("target_anchor_hash", ""))
            ),
            None,
        )
        decision = decisions_by_hash.get(str(receipt.get("critic_decision_hash", "")))
        if mechanism is None or candidate is None or anchor is None or decision is None:
            failures.append(
                f"{receipt_label} has unresolved lineage"
            )
            continue
        unknown_dependencies = set(receipt.get("dependency_receipt_ids", [])) - set(
            receipts_by_id
        )
        if unknown_dependencies:
            failures.append(
                f"{receipt_label} has unknown dependencies "
                f"{sorted(unknown_dependencies)!r}"
            )
        if expected_validation_mode is not None and str(
            receipt.get("validation_mode", "")
        ) != expected_validation_mode:
            failures.append(
                f"{receipt_label} validation_mode={receipt.get('validation_mode')!r} "
                f"cannot resume in {expected_validation_mode!r} mode"
            )
        if receipt.get("status") == "invalidated":
            if decision.get("decision") != "promote":
                failures.append(f"{receipt_label} does not reference a promote decision")
            continue
        dependency_receipt_ids: list[str] = []
        for dependency_id in mechanism.get("depends_on_mechanism_ids", []):
            dependency_receipt = _current_mechanism_receipt(
                str(dependency_id), candidate=candidate, artifacts=artifacts
            )
            if dependency_receipt is None:
                failures.append(
                    f"{receipt_label} dependency {dependency_id!r} has no current receipt"
                )
                continue
            dependency_receipt_ids.append(str(dependency_receipt.get("id", "")))
        failures.extend(
            f"{receipt_label}: {error}"
            for error in mechanism_acceptance_receipt_errors(
                receipt,
                mechanism=mechanism,
                candidate=candidate,
                anchor=anchor,
                critic_decision=decision,
                dependency_receipt_ids=dependency_receipt_ids,
            )
        )
        accepted_ids = set(_candidate_accepted_mechanism_ids(candidate))
        if str(mechanism.get("id", "")) not in accepted_ids:
            failures.append(
                f"{receipt_label} authorizes a mechanism not accepted by its candidate"
            )
    for candidate in artifacts.get("research_candidates", []):
        if candidate.get("schema_version") == "research_candidate/v5":
            continue
        anchor_ref = candidate.get("target_anchor_reference")
        anchor_ref = anchor_ref if isinstance(anchor_ref, dict) else {}
        anchor = anchors_by_id.get(str(anchor_ref.get("id", "")))
        if anchor is None:
            continue
        failures.extend(
            f"research_candidate[{candidate.get('id', '')!r}]: {error}"
            for error in _candidate_receipt_errors(
                candidate, anchor=anchor, artifacts=artifacts
            )
        )
    for state in artifacts.get("joint_search_states", []):
        if state.get("schema_version") == LEGACY_JOINT_PIPELINE_SCHEMA_VERSION:
            continue
        raw_ref = state.get("raw_seed_reference")
        raw_ref = raw_ref if isinstance(raw_ref, dict) else {}
        anchor_ref = state.get("target_anchor_reference")
        anchor_ref = anchor_ref if isinstance(anchor_ref, dict) else {}
        seed = seeds_by_id.get(str(raw_ref.get("id", "")))
        anchor = anchors_by_id.get(str(anchor_ref.get("id", "")))
        if seed is None or anchor is None:
            failures.append(
                f"joint_search_state[{state.get('id', '')!r}] has unresolved lineage"
            )
            continue
        failures.extend(
            f"joint_search_state[{state.get('id', '')!r}]: {error}"
            for error in joint_pipeline_state_errors(
                state, seed=seed, anchor=anchor
            )
        )
    for portfolio in artifacts.get("seed_portfolios", []):
        raw_ref = portfolio.get("raw_seed_reference")
        raw_ref = raw_ref if isinstance(raw_ref, dict) else {}
        anchor_ref = portfolio.get("target_anchor_reference")
        anchor_ref = anchor_ref if isinstance(anchor_ref, dict) else {}
        seed = seeds_by_id.get(str(raw_ref.get("id", "")))
        anchor = anchors_by_id.get(str(anchor_ref.get("id", "")))
        if seed is None or anchor is None:
            failures.append(
                f"seed_portfolio[{portfolio.get('id', '')!r}] has unresolved lineage"
            )
            continue
        failures.extend(
            f"seed_portfolio[{portfolio.get('id', '')!r}]: {error}"
            for error in seed_portfolio_errors(portfolio, seed=seed, anchor=anchor)
        )
        seed_id = str(seed.get("id", ""))
        accepted_for_seed = {
            task_id
            for task_id, task in tasks_by_id.items()
            if task.get("status") == "accepted"
            and str((task.get("raw_seed_reference") or {}).get("id", ""))
            == seed_id
        }
        stored_accepted = {
            str(item) for item in portfolio.get("accepted_sop_ids", []) if str(item)
        }
        if stored_accepted != accepted_for_seed:
            failures.append(
                f"seed_portfolio[{portfolio.get('id', '')!r}] accepted SOP references "
                "do not match current accepted tasks"
            )
        unknown_candidates = {
            str(item)
            for item in portfolio.get("latest_candidate_ids", [])
            if str(item) and str(item) not in candidates_by_id
        }
        state_for_seed = next(
            (
                item
                for item in artifacts.get("joint_search_states", [])
                if str((item.get("raw_seed_reference") or {}).get("id", ""))
                == seed_id
            ),
            {},
        )
        active_placeholders = {
            str(item) for item in state_for_seed.get("active_candidate_ids", [])
        }
        if unknown_candidates - active_placeholders:
            failures.append(
                f"seed_portfolio[{portfolio.get('id', '')!r}] references unknown "
                f"latest candidates {sorted(unknown_candidates - active_placeholders)!r}"
            )
        unknown_cores = {
            str(item)
            for item in portfolio.get("mechanism_core_ids", [])
            if str(item) and str(item) not in catalog_by_id
        }
        if unknown_cores:
            failures.append(
                f"seed_portfolio[{portfolio.get('id', '')!r}] references unknown "
                f"mechanism cores {sorted(unknown_cores)!r}"
            )
        continuation_id = str(portfolio.get("continuation_decision_id", ""))
        if continuation_id:
            continuation = continuation_by_id.get(continuation_id)
            if continuation is None or str(continuation.get("raw_seed_id", "")) != seed_id:
                failures.append(
                    f"seed_portfolio[{portfolio.get('id', '')!r}] has an unknown or "
                    "cross-seed continuation decision"
                )

    for state in artifacts.get("joint_search_states", []):
        seed_id = str((state.get("raw_seed_reference") or {}).get("id", ""))
        portfolio = portfolios_by_seed.get(seed_id)
        if portfolio is None:
            failures.append(
                f"joint_search_state[{state.get('id', '')!r}] has no seed portfolio"
            )
            continue
        if str(state.get("portfolio_state_hash", "")) != str(
            portfolio.get("state_hash", "")
        ):
            failures.append(
                f"joint_search_state[{state.get('id', '')!r}] has a stale portfolio link"
            )
        for field in ("generation", "frontier_attempts"):
            if int(state.get(field, 0) or 0) != int(portfolio.get(field, 0) or 0):
                failures.append(
                    f"joint_search_state[{state.get('id', '')!r}].{field} "
                    "does not match its seed portfolio"
                )
        active_ids = {str(item) for item in state.get("active_candidate_ids", [])}
        unknown_candidates = {
            str(item)
            for item in state.get("candidate_ids", [])
            if str(item) and str(item) not in candidates_by_id
        }
        if unknown_candidates - active_ids:
            failures.append(
                f"joint_search_state[{state.get('id', '')!r}] references unknown "
                f"candidates {sorted(unknown_candidates - active_ids)!r}"
            )
        unknown_tasks = {
            str(item)
            for item in state.get("emitted_task_ids", [])
            if str(item) and str(item) not in tasks_by_id
        }
        if unknown_tasks:
            failures.append(
                f"joint_search_state[{state.get('id', '')!r}] references unknown "
                f"tasks {sorted(unknown_tasks)!r}"
            )
        dedup_id = str(state.get("last_dedup_decision_id", ""))
        if dedup_id and dedup_id not in dedup_by_id:
            failures.append(
                f"joint_search_state[{state.get('id', '')!r}] references unknown "
                f"dedup decision {dedup_id!r}"
            )

    for decision in artifacts.get("portfolio_dedup_decisions", []):
        failures.extend(
            f"portfolio_dedup_decision[{decision.get('id', '')!r}]: {error}"
            for error in _portfolio_dedup_decision_errors(
                decision,
                wave=int(decision.get("wave", 0) or 0),
                new_task_ids=list(decision.get("new_task_ids", [])),
                tasks=artifacts.get("semi_open_problem_tasks", []),
            )
        )
        referenced_ids = {
            str(item) for item in decision.get("new_task_ids", []) if str(item)
        }
        for cluster in decision.get("duplicate_clusters", []):
            if not isinstance(cluster, dict):
                continue
            referenced_ids.add(str(cluster.get("representative_id", "")))
            referenced_ids.update(
                str(item) for item in cluster.get("duplicate_ids", []) if str(item)
            )
        unknown = referenced_ids - set(tasks_by_id) - {""}
        if unknown:
            failures.append(
                f"portfolio_dedup_decision[{decision.get('id', '')!r}] references "
                f"unknown tasks {sorted(unknown)!r}"
            )

    for decision in artifacts.get("seed_continuation_decisions", []):
        payload = dict(decision)
        stored_hash = str(payload.pop("decision_hash", ""))
        if not stored_hash or stored_hash != canonical_hash(payload):
            failures.append(
                f"seed_continuation_decision[{decision.get('id', '')!r}] has a stale hash"
            )
        seed_id = str(decision.get("raw_seed_id", ""))
        if seed_id not in seeds_by_id:
            failures.append(
                f"seed_continuation_decision[{decision.get('id', '')!r}] references "
                "an unknown raw seed"
            )
        candidate_id = str(decision.get("candidate_id", ""))
        if candidate_id not in candidates_by_id:
            failures.append(
                f"seed_continuation_decision[{decision.get('id', '')!r}] references "
                "an unknown candidate"
            )

    for plan in artifacts.get("seed_generation_plans", []):
        payload = dict(plan)
        stored_hash = str(payload.pop("plan_hash", ""))
        if not stored_hash or stored_hash != canonical_runtime_hash(payload):
            failures.append(
                f"seed_generation_plan[{plan.get('id', '')!r}] has a stale plan_hash"
            )
        requested = int(plan.get("requested_seed_count", 0) or 0)
        slots = sorted(
            int(item.get("slot", 0) or 0)
            for item in plan.get("seed_briefs", [])
            if isinstance(item, dict)
        )
        if requested < 1 or slots != list(range(1, requested + 1)):
            failures.append(
                f"seed_generation_plan[{plan.get('id', '')!r}] has invalid seed slots"
            )
    for entry in artifacts.get("mechanism_catalog", []):
        payload = dict(entry)
        stored_hash = str(payload.pop("catalog_hash", ""))
        if not stored_hash or stored_hash != canonical_runtime_hash(payload):
            failures.append(
                f"mechanism_catalog[{entry.get('id', '')!r}] has a stale catalog_hash"
            )
    if failures:
        raise NonRetryablePipelineError(
            "Resume artifacts are intentionally incompatible with the hardened pipeline; "
            "regenerate the output directory. "
            + "; ".join(failures)
        )

    receipt_failures: list[str] = []
    for receipt in artifacts.get("promotion_receipts", []):
        if not isinstance(receipt, dict):
            receipt_failures.append("promotion receipt must be an object")
            continue
        stored_receipt_hash = str(receipt.get("receipt_hash", "")).strip()
        if not stored_receipt_hash or stored_receipt_hash != _promotion_receipt_hash(
            receipt
        ):
            receipt_failures.append(
                f"promotion receipt {receipt.get('id', '')!r} has a stale receipt_hash"
            )
    receipts_by_key = {
        (
            str(item.get("stage", "")),
            str(item.get("record_id", "")),
            str(item.get("record_revision_hash", "")),
        ): item
        for item in artifacts.get("promotion_receipts", [])
        if isinstance(item, dict)
    }
    for kind, records in artifacts.items():
        if kind not in {
            "target_capability_contracts",
            "frontier_items",
            "frontier_results",
            "mechanisms",
            "mechanism_bundles",
            "semi_open_problem_tasks",
        }:
            continue
        for record in records:
            if record.get("status") not in {"accepted", "frozen"}:
                continue
            if expected_validation_mode is not None:
                actual_mode = str(record.get("validation_mode", "")).strip()
                if actual_mode != expected_validation_mode:
                    receipt_failures.append(
                        f"{kind}[{record.get('id', '')!r}] validation_mode={actual_mode!r} "
                        f"cannot resume in {expected_validation_mode!r} mode"
                    )
            stage = {
                "target_capability_contracts": "target_capability_contract",
                "frontier_items": "research_frontier_item",
                "frontier_results": "frontier_result",
                "mechanisms": "mechanism",
                "mechanism_bundles": "mechanism_coverage",
                "semi_open_problem_tasks": "semi_open_problem",
            }[kind]
            revision_hash = _record_revision_hash(record)
            receipt = receipts_by_key.get((stage, str(record.get("id", "")), revision_hash))
            if receipt is None:
                receipt_failures.append(
                    f"{kind}[{record.get('id', '')!r}] has no promotion receipt for its current revision"
                )
            else:
                record_mode = str(record.get("validation_mode", ""))
                record_acceptance = str(record.get("acceptance_state", ""))
                if receipt.get("validation_mode") != record_mode:
                    receipt_failures.append(
                        f"{kind}[{record.get('id', '')!r}] trust mode disagrees "
                        "with its promotion receipt"
                    )
                if receipt.get("acceptance_state") != record_acceptance:
                    receipt_failures.append(
                        f"{kind}[{record.get('id', '')!r}] acceptance state disagrees "
                        "with its promotion receipt"
                    )
                if (
                    kind == "semi_open_problem_tasks"
                    and receipt.get("record_trust_hash")
                    != artifact_trust_hash(record)
                ):
                    receipt_failures.append(
                        f"{kind}[{record.get('id', '')!r}] exact trust hash disagrees "
                        "with its promotion receipt"
                    )
            if kind == "semi_open_problem_tasks" and record.get("status") == "accepted":
                receipt_failures.extend(
                    f"{kind}[{record.get('id', '')!r}]: {error}"
                    for error in _prover_probe_receipt_errors(
                        record.get("prover_probe"),
                        record_id=str(record.get("id", "")),
                        record=record,
                    )
                )
    if receipt_failures:
        raise NonRetryablePipelineError(
            "Resume promotion receipts are stale or incomplete; regenerate or repair the output directory. "
            + "; ".join(receipt_failures)
        )




def _promotion_receipt_errors(
    artifacts: dict[str, list[dict[str, Any]]],
) -> list[str]:
    """Validate persisted promotion receipts against their source decisions.

    Receipts are audit artifacts, not a second acceptance mechanism.  Resume
    must nevertheless reject forged or detached receipts so an output folder
    cannot claim a promotion that has no matching, revision-bound Critic
    decision.  Historical receipts remain valid when a later repair supersedes
    the same record ID; validation therefore binds to the recorded decision,
    not only to the latest record in the stage artifact.
    """
    receipts = artifacts.get("promotion_receipts", [])
    decisions = artifacts.get("critic_decisions", [])
    if not isinstance(receipts, list):
        return ["promotion_receipts must be an array"]
    if not isinstance(decisions, list):
        return ["critic_decisions must be an array before promotion receipts can be checked"]
    failures: list[str] = []
    decision_index: dict[tuple[str, str, str, int], dict[str, Any]] = {}
    for decision in decisions:
        if not isinstance(decision, dict):
            continue
        stage = str(decision.get("stage", ""))
        record_id = str(decision.get("record_id", ""))
        revision_hash = str(decision.get("input_revision_hash", ""))
        try:
            attempt = int(decision.get("attempt", 0) or 0)
        except (TypeError, ValueError):
            attempt = 0
        decision_index[(stage, record_id, revision_hash, attempt)] = decision

    for index, receipt in enumerate(receipts):
        prefix = f"promotion_receipts[{index}]"
        if not isinstance(receipt, dict):
            failures.append(f"{prefix} must be an object")
            continue
        for field in (
            "schema_version",
            "id",
            "stage",
            "record_id",
            "record_revision_hash",
            "record_trust_hash",
            "decision_hash",
            "decision",
            "attempt",
            "validation_mode",
            "acceptance_state",
            "receipt_hash",
        ):
            if field not in receipt:
                failures.append(f"{prefix}.{field} is required")
        if receipt.get("schema_version") != PROMOTION_RECEIPT_SCHEMA_VERSION:
            failures.append(
                f"{prefix}.schema_version must be {PROMOTION_RECEIPT_SCHEMA_VERSION}"
            )
        action = str(receipt.get("decision", ""))
        if action not in {"promote", "sufficient", "substantive_partial"}:
            failures.append(
                f"{prefix}.decision must be promote, sufficient, or substantive_partial"
            )
        if not re.fullmatch(
            r"[0-9a-f]{64}", str(receipt.get("record_trust_hash", ""))
        ):
            failures.append(f"{prefix}.record_trust_hash must be a SHA-256 hash")
        mode = str(receipt.get("validation_mode", ""))
        expected_acceptance = "accepted" if mode == "live" else "fixture"
        if mode not in {"live", "dry_run"}:
            failures.append(f"{prefix}.validation_mode must be live or dry_run")
        elif receipt.get("acceptance_state") != expected_acceptance:
            failures.append(
                f"{prefix}.acceptance_state must be {expected_acceptance!r}"
            )
        try:
            attempt = int(receipt.get("attempt", 0) or 0)
        except (TypeError, ValueError):
            attempt = 0
            failures.append(f"{prefix}.attempt must be a positive integer")
        if attempt < 1:
            failures.append(f"{prefix}.attempt must be a positive integer")
        expected_id = (
            f"{receipt.get('stage', '')}:{receipt.get('record_id', '')}:"
            f"{receipt.get('record_revision_hash', '')}:{attempt}"
        )
        if str(receipt.get("id", "")) != expected_id:
            failures.append(f"{prefix}.id is not bound to its receipt fields")
        stored_hash = str(receipt.get("receipt_hash", ""))
        if not stored_hash:
            failures.append(f"{prefix}.receipt_hash is required")
        elif stored_hash != _promotion_receipt_hash(receipt):
            failures.append(f"{prefix}.receipt_hash is stale")
        key = (
            str(receipt.get("stage", "")),
            str(receipt.get("record_id", "")),
            str(receipt.get("record_revision_hash", "")),
            attempt,
        )
        decision = decision_index.get(key)
        if decision is None:
            failures.append(f"{prefix} has no matching Critic decision")
        else:
            if str(receipt.get("decision_hash", "")) != canonical_hash(decision):
                failures.append(f"{prefix}.decision_hash does not match its Critic decision")
            if str(decision.get("decision", "")) != action:
                failures.append(f"{prefix}.decision disagrees with its Critic decision")
    return list(dict.fromkeys(failures))


def _promotion_receipt_hash(receipt: dict[str, Any]) -> str:
    """Hash immutable receipt fields without recursively hashing the hash."""
    payload = dict(receipt)
    payload.pop("receipt_hash", None)
    return canonical_runtime_hash(payload)


def _public_artifact_paths(
    paths: dict[str, pathlib.Path],
) -> dict[str, pathlib.Path]:
    return {
        "raw_seeds": paths["raw_seeds"],
        "repaired_raw_seeds": paths["repaired_raw"],
        "target_anchors": paths["target_anchors"],
        "research_candidates": paths["research_candidates"],
        "joint_mechanisms": paths["joint_mechanisms"],
        "joint_coverage_assessments": paths["joint_coverage_assessments"],
        "mechanism_catalog": paths["mechanism_catalog"],
        "mechanism_acceptance_receipts": paths["mechanism_acceptance_receipts"],
        "candidate_challenges": paths["candidate_challenges"],
        "resolution_candidates": paths["resolution_candidates"],
        "joint_search_states": paths["joint_search_states"],
        "seed_generation_plans": paths["seed_generation_plans"],
        "seed_portfolios": paths["seed_portfolios"],
        "portfolio_dedup_decisions": paths["portfolio_dedup_decisions"],
        "seed_continuation_decisions": paths["seed_continuation_decisions"],
        "target_capability_contracts": paths["target_capability_contracts"],
        "frontier_items": paths["frontier_items"],
        "frontier_states": paths["frontier_states"],
        "frontier_results": paths["frontier_results"],
        "program_coverage": paths["program_coverage"],
        "mechanisms": paths["mechanisms"],
        "mechanism_support_requests": paths["mechanism_support_requests"],
        "mechanism_relations": paths["mechanism_relations"],
        "mechanism_bundles": paths["mechanism_bundles"],
        "semi_open_problem_tasks": paths["semi_open_problem_tasks"],
        "sop_capabilities": paths["sop_capabilities"],
        "sop_coverage_assessments": paths["sop_coverage_assessments"],
        "sop_bundles": paths["sop_bundles"],
        "paper_level_challenges": paths["paper_level_challenges"],
        "paper_level_conjectures": paths["paper_level_conjectures"],
        "critic_decisions": paths["critic_decisions"],
        "critic_evidence": paths["critic_evidence"],
        "problem_statement_repairs": paths["problem_statement_repairs"],
        "shadow_critic_decisions": paths["shadow_critic_decisions"],
        "promotion_receipts": paths["promotion_receipts"],
        "branch_states": paths["branch_states"],
    }


def _checkpoint(paths: dict[str, pathlib.Path], artifacts: dict[str, list[dict[str, Any]]], *, include_fixtures: bool = False) -> None:
    include_fixtures = include_fixtures or os.environ.get("CONJECTURER_DRY_RUN") == "1"
    _synchronize_runtime_state(artifacts)
    artifacts["mechanism_relations"] = build_mechanism_relations(
        artifacts["mechanisms"], include_fixtures=include_fixtures
    )
    validation_mode = "dry_run" if os.environ.get("CONJECTURER_DRY_RUN") == "1" else "live"
    for kind, records in artifacts.items():
        if kind in {
            "critic_decisions",
            "critic_evidence",
            "problem_statement_repairs",
            "branch_states",
            "frontier_states",
            "promotion_receipts",
            "mechanism_relations",
            "program_coverage",
            "joint_search_states",
            "joint_coverage_assessments",
            "seed_generation_plans",
            "seed_portfolios",
            "portfolio_dedup_decisions",
            "seed_continuation_decisions",
            "mechanism_catalog",
            "sop_capabilities",
            "sop_coverage_assessments",
            "sop_bundles",
            "paper_level_challenges",
            "paper_level_conjectures",
        }:
            continue
        for record in records:
            if isinstance(record, dict):
                record.setdefault("validation_mode", validation_mode)
                if record.get("status") in {"accepted", "frozen"}:
                    record["acceptance_state"] = (
                        "fixture" if record.get("validation_mode") == "dry_run" else "accepted"
                    )
                else:
                    record.setdefault("acceptance_state", "unreviewed")
    commit_checkpoint(
        artifacts=artifacts,
        public_paths=_public_artifact_paths(paths),
        generations_dir=paths["checkpoint_generations"],
        current_path=paths["checkpoint_current"],
        snapshot_mirror_path=paths.get("checkpoint_snapshot"),
        current_mirror_path=paths.get("checkpoint_commit"),
    )
    if paths["run_status"].exists():
        status = read_json_file(paths["run_status"])
        if isinstance(status, dict) and status.get("status") == "running":
            _write_run_status(paths, status, artifacts=artifacts)


def _agent_files(paths: dict[str, pathlib.Path]) -> dict[str, pathlib.Path]:
    return {
        "raw_seeds": paths["raw_seeds"],
        "target_anchors": paths["target_anchors"],
        "research_candidates": paths["research_candidates"],
        "joint_mechanisms": paths["joint_mechanisms"],
        "joint_coverage_assessments": paths["joint_coverage_assessments"],
        "mechanism_catalog": paths["mechanism_catalog"],
        "mechanism_acceptance_receipts": paths[
            "mechanism_acceptance_receipts"
        ],
        "candidate_challenges": paths["candidate_challenges"],
        "resolution_candidates": paths["resolution_candidates"],
        "joint_search_states": paths["joint_search_states"],
        "seed_portfolios": paths["seed_portfolios"],
        "portfolio_dedup_decisions": paths["portfolio_dedup_decisions"],
        "seed_continuation_decisions": paths["seed_continuation_decisions"],
        "target_capability_contracts": paths["target_capability_contracts"],
        "frontier_items": paths["frontier_items"],
        "frontier_states": paths["frontier_states"],
        "frontier_results": paths["frontier_results"],
        "program_coverage": paths["program_coverage"],
        "mechanisms": paths["mechanisms"],
        "mechanism_support_requests": paths["mechanism_support_requests"],
        "mechanism_relations": paths["mechanism_relations"],
        "mechanism_bundles": paths["mechanism_bundles"],
        "semi_open_problem_tasks": paths["semi_open_problem_tasks"],
        "sop_capabilities": paths["sop_capabilities"],
        "sop_coverage_assessments": paths["sop_coverage_assessments"],
        "sop_bundles": paths["sop_bundles"],
        "paper_level_challenges": paths["paper_level_challenges"],
        "paper_level_conjectures": paths["paper_level_conjectures"],
        "critic_decisions": paths["critic_decisions"],
        "promotion_receipts": paths["promotion_receipts"],
        "branch_states": paths["branch_states"],
    }


def _target_agent_files(paths: dict[str, pathlib.Path]) -> dict[str, pathlib.Path]:
    """Expose only upstream material while the target contract is frozen."""
    return {
        "raw_seeds": paths["raw_seeds"],
        "target_capability_contracts": paths["target_capability_contracts"],
        "critic_decisions": paths["critic_decisions"],
        "promotion_receipts": paths["promotion_receipts"],
    }


def _memory_files(
    paths: dict[str, pathlib.Path],
    blackboard: BranchBlackboard,
    branch_id: str,
    args: argparse.Namespace,
) -> dict[str, pathlib.Path]:
    files = _retrieval_reference_files(paths, args)
    if args.memory_enabled:
        files.update(
            {
                "run_memory": paths["memory"],
                "branch_blackboard": blackboard.ensure(branch_id),
            }
        )
        shared_memory = _shared_memory_file(args)
        if shared_memory is not None:
            files["shared_portfolio_memory"] = shared_memory
    return files


def _retrieval_reference_files(
    paths: dict[str, pathlib.Path],
    args: argparse.Namespace,
) -> dict[str, pathlib.Path]:
    files = {
        "retrieval_policy_file": paths["retrieval_policy"],
        "retrieval_trace_file": paths["retrieval_trace"],
    }
    if str(args.retrieval_mode) in {"frozen_corpus", "open_web"}:
        files["retrieval_index_file"] = paths["retrieval_index"]
    return files


def _run_level_reference_files(
    paths: dict[str, pathlib.Path],
    args: argparse.Namespace,
) -> dict[str, pathlib.Path]:
    files = _retrieval_reference_files(paths, args)
    if args.memory_enabled:
        files["run_memory"] = paths["memory"]
        shared_memory = _shared_memory_file(args)
        if shared_memory is not None:
            files["shared_portfolio_memory"] = shared_memory
    return files


def _shared_memory_file(args: argparse.Namespace) -> pathlib.Path | None:
    value = str(getattr(args, "shared_memory_file", "") or "").strip()
    if not value:
        return None
    path = pathlib.Path(value).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"shared memory file does not exist: {path}")
    return path


def _write_control_file(
    paths: dict[str, pathlib.Path],
    stage: str,
    record: dict[str, Any],
    decision: dict[str, Any],
) -> pathlib.Path:
    attempt = max(1, int(decision.get("attempt", 1) or 1))
    bound = _bind_decision(decision, record, attempt=attempt)
    revision = _record_revision_hash(record)[:16]
    decision_hash = canonical_runtime_hash(bound)
    record_component = _bounded_control_record_component(record.get("id", "record"))
    path = (
        paths["control"]
        / _slug(stage)
        / (
            f"{record_component}."
            f"revision-{revision}.attempt-{attempt}."
            f"decision-{decision_hash[:24]}.json"
        )
    )
    if path.exists():
        try:
            existing = read_json_file(path)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"invalid immutable control file: {path}") from exc
        if existing != bound:
            raise RuntimeError(f"conflicting immutable control file: {path}")
        return path
    write_json_file(path, bound)
    if read_json_file(path) != bound:
        raise RuntimeError(f"failed to persist immutable control file: {path}")
    return path


def _bounded_control_record_component(value: Any, *, max_length: int = 120) -> str:
    component = _slug(value)
    if len(component) <= max_length:
        return component
    suffix = hashlib.sha256(str(value).encode("utf-8")).hexdigest()[:16]
    prefix_length = max(1, max_length - len(suffix) - 1)
    return f"{component[:prefix_length]}.{suffix}"


def _bind_decision(
    decision: dict[str, Any],
    record: dict[str, Any],
    *,
    attempt: int,
) -> dict[str, Any]:
    """Bind a control decision to the exact artifact revision it reviewed."""
    out = dict(decision)
    out["record_id"] = str(record.get("id", ""))
    out["input_revision_hash"] = _record_revision_hash(record)
    out["attempt"] = max(1, int(attempt))
    return out


def _record_revision_hash(record: dict[str, Any]) -> str:
    for field in (
        "joint_mechanism_revision_hash",
        "target_capability_contract_revision_hash",
        "frontier_item_revision_hash",
        "frontier_result_hash",
        "mechanism_revision_hash",
        "bundle_revision_hash",
        "semi_open_revision_hash",
    ):
        value = str(record.get(field, "")).strip()
        if value:
            return value
    return canonical_hash(record)


def _branch_state(states: list[dict[str, Any]], seed: dict[str, Any]) -> dict[str, Any]:
    raw_seed_id = str(seed.get("id", ""))
    existing = next((dict(item) for item in states if str(item.get("raw_seed_id", "")) == raw_seed_id), None)
    return existing or {
        "raw_seed_id": raw_seed_id,
        "stage": "raw_seed",
        "status": "active",
        "support_rounds": 0,
        "coverage_rounds": 0,
        "rollback_revisions": 0,
        "last_decision": {},
    }


def _latest_seed(records: list[dict[str, Any]], raw_seed_id: str) -> dict[str, Any] | None:
    for record in reversed(records):
        if str(record.get("id", "")) == raw_seed_id:
            return record
    return None


def _latest_target_capability_contract(
    records: list[dict[str, Any]], raw_seed_id: str
) -> dict[str, Any] | None:
    for record in reversed(records):
        raw_ref = (
            record.get("raw_seed_reference")
            if isinstance(record.get("raw_seed_reference"), dict)
            else {}
        )
        if str(raw_ref.get("id", "")) == raw_seed_id:
            return record
    return None


def _latest_bundle_for_primary(
    bundles: list[dict[str, Any]],
    primary: dict[str, Any],
    *,
    frontier_item_id: str = "",
) -> dict[str, Any] | None:
    primary_id = str(primary.get("id", ""))
    candidates = [
        item
        for item in bundles
        if str(item.get("primary_mechanism_id", "")) == primary_id
        and (
            not frontier_item_id
            or str((item.get("frontier_item_reference") or {}).get("id", ""))
            == frontier_item_id
        )
    ]
    return candidates[-1] if candidates else None


def _unique_request_id(base: str, requests: list[dict[str, Any]], round_number: int) -> str:
    by_id = {str(item.get("id", "")): item for item in requests}
    existing = by_id.get(base)
    if existing is None or existing.get("status") == "pending":
        return base
    return f"{base}::round::{round_number}"


def _slug(value: Any) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", str(value or "")).strip("._-") or "record"


def _log(args: argparse.Namespace, actor: str, message: str) -> None:
    if args.quiet:
        return
    print(f"[MultiMechanism][{actor}] {message}", flush=True)


def _log_decision(
    args: argparse.Namespace,
    stage: str,
    decision: dict[str, Any],
) -> None:
    action = str(decision.get("decision", "unknown"))
    _log(args, "Critic", f"{stage}: decision={action}")


def _print_header(args: argparse.Namespace, output_dir: pathlib.Path) -> None:
    if args.quiet:
        return
    print("=" * 72)
    print("[MultiMechanism] Joint Frontier-Mechanism Research Process")
    print(f"[MultiMechanism] Source:  {args.source}")
    print(f"[MultiMechanism] Output:  {output_dir}")
    print(f"[MultiMechanism] Focus:   {args.focus or '(none)'}")
    print(f"[MultiMechanism] Retrieval: {args.retrieval_mode} (top_k={args.retrieval_top_k})")
    print(
        f"[MultiMechanism] Parallel workers: "
        f"{max(1, int(getattr(args, 'parallel', 1) or 1))}"
    )
    print(f"[MultiMechanism] Requested seed slots: {int(args.num_seeds)}")
    print(f"[MultiMechanism] Raw-seed gate: {args.raw_seed_gate_mode}")
    print(
        f"[MultiMechanism] Replacements per slot: "
        f"{int(args.max_regeneration_rounds)}"
    )
    print(f"[MultiMechanism] Dry-run: {args.dry_run}")
    print("=" * 72)


def _exit_on_termination_signal(signum: int, frame: Any) -> None:
    del frame
    cancel_pending_codex_calls()
    raise SystemExit(128 + signum)


def main(argv: list[str] | None = None) -> None:
    termination_signals = [signal.SIGTERM]
    if hasattr(signal, "SIGHUP"):
        termination_signals.append(signal.SIGHUP)
    previous_handlers = {
        signum: signal.getsignal(signum) for signum in termination_signals
    }
    for signum in termination_signals:
        signal.signal(signum, _exit_on_termination_signal)
    try:
        args = parse_args(argv)
        result = run(args)
        if not args.quiet:
            print(result)
    except (JointProjectionError, NonRetryablePipelineError) as exc:
        cancel_pending_codex_calls()
        print(f"[MultiMechanism] NON-RETRYABLE: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(NON_RETRYABLE_EXIT_CODE) from exc
    except KeyboardInterrupt:
        cancel_pending_codex_calls()
        raise
    finally:
        for signum, handler in previous_handlers.items():
            signal.signal(signum, handler)


if __name__ == "__main__":
    main()
