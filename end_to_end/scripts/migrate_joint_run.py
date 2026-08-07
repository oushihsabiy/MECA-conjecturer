#!/usr/bin/env python3
"""One-shot v3 joint-run migration into current v4 checkpoint storage."""

from __future__ import annotations

import argparse
import copy
import json
import pathlib
import shutil
import sys
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from conjecturer.infrastructure.io_utils import read_json_file, read_jsonl, write_json_file, write_jsonl
from conjecturer.pipeline import runner
from conjecturer.pipeline.checkpoint_store import commit_checkpoint
from conjecturer.pipeline.contracts import canonical_hash, canonical_runtime_hash
from conjecturer.pipeline.joint_contracts import (
    CANDIDATE_CHALLENGE_SCHEMA_VERSION,
    JOINT_COVERAGE_ASSESSMENT_SCHEMA_VERSION,
    LEGACY_JOINT_PIPELINE_SCHEMA_VERSION,
    RESEARCH_CANDIDATE_SCHEMA_VERSION,
    _candidate_revision_hash,
    frontier_signature,
)
from conjecturer.pipeline.portfolio import SEED_PORTFOLIO_SCHEMA_VERSION


NON_RETRYABLE_EXIT_CODE = 78
V3_CHECKPOINT_SCHEMA = "multi_mechanism_checkpoint/v3"
V3_CURRENT_SCHEMA = "multi_mechanism_checkpoint_current/v3"
MIGRATION_SCHEMA = "joint_run_migration_report/v1"
EXCLUDED_TARGET_FILES = {
    "run.lock",
    "run_status.json",
    "parallel_failures.json",
}
SIDE_CAR_FILES = (
    "source_pack.json",
    "retrieval.sqlite",
    "retrieval_policy.json",
    "retrieval_events.jsonl",
    "memory.jsonl",
    "critic_evidence.jsonl",
    "problem_statement_repairs.jsonl",
    "memory_index.jsonl",
)


class MigrationError(RuntimeError):
    """Fail-closed migration error."""


def _artifact_kind_hashes(artifacts: dict[str, list[dict[str, Any]]]) -> dict[str, str]:
    return {kind: canonical_runtime_hash(records) for kind, records in artifacts.items()}


def _read_v3_checkpoint(run_dir: pathlib.Path) -> tuple[dict[str, Any], dict[str, Any], pathlib.Path]:
    current_path = run_dir / "work" / "checkpoints" / "CURRENT"
    if not current_path.is_file():
        raise MigrationError(f"missing checkpoint CURRENT: {current_path}")
    current = read_json_file(current_path)
    if not isinstance(current, dict) or current.get("schema_version") != V3_CURRENT_SCHEMA:
        raise MigrationError(
            f"unsupported checkpoint CURRENT schema: {current.get('schema_version')!r}"
        )
    checkpoint_id = str(current.get("checkpoint_id", ""))
    snapshot_file = str(current.get("snapshot_file", ""))
    if not checkpoint_id or snapshot_file != f"generations/{checkpoint_id}.json":
        raise MigrationError("checkpoint CURRENT is not bound to its immutable generation")
    snapshot_path = current_path.parent / snapshot_file
    snapshot = read_json_file(snapshot_path)
    if not isinstance(snapshot, dict) or snapshot.get("schema_version") != V3_CHECKPOINT_SCHEMA:
        raise MigrationError(
            f"unsupported checkpoint snapshot schema: {snapshot.get('schema_version')!r}"
        )
    if snapshot_path.name != f"{checkpoint_id}.json":
        raise MigrationError("checkpoint snapshot filename does not match CURRENT")
    if snapshot.get("checkpoint_id") != checkpoint_id:
        raise MigrationError("checkpoint snapshot ID does not match CURRENT")
    artifacts = snapshot.get("artifacts")
    if not isinstance(artifacts, dict) or not all(isinstance(v, list) for v in artifacts.values()):
        raise MigrationError("checkpoint snapshot artifacts are malformed")
    kind_hashes = _artifact_kind_hashes(artifacts)
    if snapshot.get("artifact_kind_hashes") != kind_hashes:
        raise MigrationError("checkpoint snapshot kind hashes are stale")
    expected_id = canonical_runtime_hash(
        {
            "schema_version": V3_CHECKPOINT_SCHEMA,
            "artifact_kind_hashes": kind_hashes,
            "artifacts": artifacts,
        }
    )
    if checkpoint_id != expected_id:
        raise MigrationError("checkpoint snapshot integrity check failed")
    if current.get("artifact_kind_hashes") != kind_hashes:
        raise MigrationError("checkpoint CURRENT kind hashes are stale")
    return copy.deepcopy(artifacts), snapshot, snapshot_path


def _load_attempt_artifacts(attempt_dir: pathlib.Path) -> dict[str, list[dict[str, Any]]] | None:
    current_path = attempt_dir / "output" / "work" / "checkpoints" / "CURRENT"
    if not current_path.is_file():
        return None
    output_run = attempt_dir / "output"
    paths = runner._artifact_paths(output_run, output_run / "work")
    artifacts, _, _ = _read_v3_checkpoint(output_run)
    # Require the public v3 output to have at least one coherent checkpoint.
    if not paths["checkpoint_current"].is_file():
        raise MigrationError(f"attempt has no checkpoint CURRENT: {attempt_dir}")
    return artifacts


def _records_by_id(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for record in records:
        record_id = str(record.get("id", ""))
        if record_id:
            out[record_id] = record
    return out


def _attempt_has_split_delta(
    baseline: dict[str, list[dict[str, Any]]],
    current: dict[str, list[dict[str, Any]]],
) -> bool:
    for kind in ("research_candidates", "resolution_candidates", "candidate_challenges"):
        old = _records_by_id(baseline.get(kind, []))
        for record in current.get(kind, []):
            record_id = str(record.get("id", ""))
            if old.get(record_id) == record:
                continue
            control = record.get("search_control") if isinstance(record.get("search_control"), dict) else {}
            if (
                record.get("status") == "split"
                or record.get("decision") == "split"
                or control.get("action") == "split"
                or int(control.get("split_count", 0) or 0) != 0
                or "::split-" in record_id
            ):
                return True
    return False


def _merge_delta(
    base: dict[str, list[dict[str, Any]]],
    baseline: dict[str, list[dict[str, Any]]],
    current: dict[str, list[dict[str, Any]]],
) -> dict[str, list[dict[str, Any]]]:
    merged = copy.deepcopy(base)
    for kind, records in current.items():
        if kind not in merged:
            continue
        old_by_id = _records_by_id(baseline.get(kind, []))
        changed_by_id = {
            str(record.get("id", "")): record
            for record in records
            if str(record.get("id", "")) and old_by_id.get(str(record.get("id", ""))) != record
        }
        if not changed_by_id:
            continue
        kept: list[dict[str, Any]] = []
        replaced = set()
        for record in merged[kind]:
            record_id = str(record.get("id", ""))
            if record_id in changed_by_id:
                kept.append(copy.deepcopy(changed_by_id[record_id]))
                replaced.add(record_id)
            else:
                kept.append(record)
        for record in records:
            record_id = str(record.get("id", ""))
            if record_id in changed_by_id and record_id not in replaced:
                kept.append(copy.deepcopy(record))
        merged[kind] = kept
    return merged


def _candidate_seed_id(candidate: dict[str, Any]) -> str:
    ref = candidate.get("raw_seed_reference")
    return str(ref.get("id", "")) if isinstance(ref, dict) else ""


def _strip_split_lineage(artifacts: dict[str, list[dict[str, Any]]]) -> tuple[set[str], list[str]]:
    candidates = [
        *artifacts.get("research_candidates", []),
        *artifacts.get("resolution_candidates", []),
    ]
    split_parents = {
        str(record.get("id", ""))
        for record in candidates
        if record.get("status") == "split"
        or (isinstance(record.get("search_control"), dict) and record["search_control"].get("action") == "split")
    }
    removed = {
        str(record.get("id", ""))
        for record in candidates
        if "::split-" in str(record.get("id", ""))
        or any(parent in split_parents for parent in record.get("parent_candidate_ids", []))
        or int((record.get("search_control") or {}).get("split_count", 0) or 0) != 0
    }
    for record in artifacts.get("research_candidates", []):
        if str(record.get("id", "")) in split_parents:
            record["status"] = "rejected"
            control = record.setdefault("search_control", {})
            if isinstance(control, dict):
                control["action"] = "reject"
                control["split_count"] = 0
                control.setdefault("action_reason", "Legacy split lineage removed during v5 migration.")
    for kind in ("research_candidates", "resolution_candidates"):
        artifacts[kind] = [
            record for record in artifacts.get(kind, []) if str(record.get("id", "")) not in removed
        ]
    dependent_kinds = (
        "joint_mechanisms",
        "joint_coverage_assessments",
        "candidate_challenges",
        "mechanism_acceptance_receipts",
        "mechanism_catalog",
        "critic_decisions",
        "promotion_receipts",
    )
    for kind in dependent_kinds:
        kept = []
        for record in artifacts.get(kind, []):
            serialized = json.dumps(record, ensure_ascii=False, sort_keys=True)
            if any(candidate_id and candidate_id in serialized for candidate_id in removed):
                continue
            candidate_id = str(record.get("candidate_id", ""))
            reference = record.get("candidate_reference")
            if isinstance(reference, dict):
                candidate_id = str(reference.get("id", candidate_id))
            if candidate_id in removed or record.get("decision") == "split":
                continue
            kept.append(record)
        artifacts[kind] = kept
    return removed, sorted(split_parents)


def _current_artifact_shell(artifacts: dict[str, list[dict[str, Any]]]) -> dict[str, list[dict[str, Any]]]:
    out = runner._empty_artifacts()
    for kind in out:
        out[kind] = copy.deepcopy(artifacts.get(kind, []))
    return out


def _set_hashes(artifacts: dict[str, list[dict[str, Any]]]) -> dict[str, str]:
    old_to_new: dict[str, str] = {}
    candidates_by_id: dict[str, dict[str, Any]] = {}
    for candidate in [*artifacts["research_candidates"], *artifacts["resolution_candidates"]]:
        old_hash = str(candidate.get("candidate_revision_hash", ""))
        candidate["schema_version"] = RESEARCH_CANDIDATE_SCHEMA_VERSION
        control = candidate.setdefault("search_control", {})
        if isinstance(control, dict):
            control["split_count"] = 0
            if control.get("action") == "split":
                control["action"] = "reject"
        candidate["frontier_signature"] = frontier_signature(candidate)
        candidate["candidate_revision_hash"] = _candidate_revision_hash(candidate)
        if old_hash and old_hash != candidate["candidate_revision_hash"]:
            old_to_new[old_hash] = candidate["candidate_revision_hash"]
        candidates_by_id[str(candidate.get("id", ""))] = candidate

    for assessment in artifacts["joint_coverage_assessments"]:
        old_hash = str(assessment.get("assessment_hash", ""))
        assessment["schema_version"] = JOINT_COVERAGE_ASSESSMENT_SCHEMA_VERSION
        ref = assessment.get("candidate_reference")
        if isinstance(ref, dict):
            candidate = candidates_by_id.get(str(ref.get("id", "")))
            if candidate is not None:
                ref["revision"] = int(candidate.get("revision", 0) or 0)
                ref["revision_hash"] = str(candidate.get("candidate_revision_hash", ""))
                ref["frontier_signature"] = str(candidate.get("frontier_signature", ""))
                assessment["frontier_signature"] = str(candidate.get("frontier_signature", ""))
        payload = {
            key: copy.deepcopy(value)
            for key, value in assessment.items()
            if key not in {"assessment_hash", "status"}
        }
        assessment["assessment_hash"] = canonical_hash(payload)
        if old_hash and old_hash != assessment["assessment_hash"]:
            old_to_new[old_hash] = assessment["assessment_hash"]

    assessments_by_id = _records_by_id(artifacts["joint_coverage_assessments"])
    for candidate in candidates_by_id.values():
        ref = (candidate.get("mechanism_set") or {}).get("coverage_assessment_reference")
        if isinstance(ref, dict) and ref.get("id") in assessments_by_id:
            assessment = assessments_by_id[str(ref["id"])]
            ref["assessment_hash"] = assessment.get("assessment_hash", "")
            candidate["candidate_revision_hash"] = _candidate_revision_hash(candidate)

    for challenge in artifacts["candidate_challenges"]:
        old_hash = str(challenge.get("challenge_hash", ""))
        challenge["schema_version"] = CANDIDATE_CHALLENGE_SCHEMA_VERSION
        ref = challenge.get("candidate_reference")
        if isinstance(ref, dict):
            candidate = candidates_by_id.get(str(ref.get("id", "")))
            if candidate is not None:
                ref["revision"] = int(candidate.get("revision", 0) or 0)
                ref["revision_hash"] = str(candidate.get("candidate_revision_hash", ""))
        coverage_ref = challenge.get("coverage_assessment_reference")
        if isinstance(coverage_ref, dict) and coverage_ref.get("id") in assessments_by_id:
            coverage_ref["assessment_hash"] = assessments_by_id[str(coverage_ref["id"])].get("assessment_hash", "")
        challenge["challenge_hash"] = canonical_runtime_hash(
            {key: item for key, item in challenge.items() if key != "challenge_hash"}
        )
        if old_hash and old_hash != challenge["challenge_hash"]:
            old_to_new[old_hash] = challenge["challenge_hash"]

    portfolios_by_seed: dict[str, dict[str, Any]] = {}
    for portfolio in artifacts["seed_portfolios"]:
        portfolio["schema_version"] = SEED_PORTFOLIO_SCHEMA_VERSION
        latest = [
            candidate_id
            for candidate_id in portfolio.get("latest_candidate_ids", [])
            if candidate_id in candidates_by_id
        ]
        portfolio["latest_candidate_ids"] = latest
        portfolio["accepted_sop_ids"] = []
        payload = {key: item for key, item in portfolio.items() if key != "state_hash"}
        portfolio["state_hash"] = canonical_runtime_hash(payload)
        seed_id = str((portfolio.get("raw_seed_reference") or {}).get("id", ""))
        portfolios_by_seed[seed_id] = portfolio

    for state in artifacts["joint_search_states"]:
        state["schema_version"] = LEGACY_JOINT_PIPELINE_SCHEMA_VERSION
        state["candidate_ids"] = [
            candidate_id for candidate_id in state.get("candidate_ids", []) if candidate_id in candidates_by_id
        ]
        for field in ("active_candidate_ids", "accepted_candidate_ids", "resolution_candidate_ids", "rejected_candidate_ids"):
            state[field] = [
                candidate_id for candidate_id in state.get(field, []) if candidate_id in candidates_by_id
            ]
        state["emitted_task_ids"] = [
            task_id
            for task_id in state.get("emitted_task_ids", [])
            if any(str(task.get("id", "")) == str(task_id) for task in artifacts["semi_open_problem_tasks"])
        ]
        seed_id = str((state.get("raw_seed_reference") or {}).get("id", ""))
        portfolio = portfolios_by_seed.get(seed_id)
        if portfolio is not None:
            state["portfolio_state_hash"] = portfolio["state_hash"]
            state["generation"] = int(portfolio.get("generation", 0) or 0)
            state["frontier_attempts"] = int(portfolio.get("frontier_attempts", 0) or 0)
        payload = {key: item for key, item in state.items() if key != "state_hash"}
        state["state_hash"] = canonical_runtime_hash(payload)
    return old_to_new


def _repair_catalog_hashes(artifacts: dict[str, list[dict[str, Any]]]) -> None:
    for entry in artifacts.get("mechanism_catalog", []):
        if "catalog_hash" in entry:
            payload = dict(entry)
            payload.pop("catalog_hash", None)
            entry["catalog_hash"] = canonical_runtime_hash(payload)
    for plan in artifacts.get("seed_generation_plans", []):
        if "plan_hash" in plan:
            payload = dict(plan)
            payload.pop("plan_hash", None)
            plan["plan_hash"] = canonical_runtime_hash(payload)


def _select_attempts(
    source_run: pathlib.Path,
    artifacts: dict[str, list[dict[str, Any]]],
) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]], list[dict[str, Any]]]:
    included: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    out = copy.deepcopy(artifacts)
    for seed_dir in sorted((source_run / "work" / "parallel").glob("raw_seed__*")):
        attempts = sorted(seed_dir.glob("attempt-*"))
        if not attempts:
            continue
        latest = attempts[-1]
        if (latest / "merged.json").exists():
            continue
        baseline_path = latest / "baseline_artifacts.json"
        if not baseline_path.is_file():
            raise MigrationError(f"missing attempt baseline: {baseline_path}")
        baseline = read_json_file(baseline_path)
        if not isinstance(baseline, dict):
            raise MigrationError(f"malformed attempt baseline: {baseline_path}")
        current = _load_attempt_artifacts(latest)
        if current is None:
            excluded.append({"attempt": str(latest.relative_to(source_run)), "reason": "no checkpoint"})
            continue
        if _attempt_has_split_delta(baseline, current):
            excluded.append({"attempt": str(latest.relative_to(source_run)), "reason": "split delta"})
            continue
        out = _merge_delta(out, baseline, current)
        ready = read_json_file(latest / "ready.json") if (latest / "ready.json").exists() else {}
        included.append(
            {
                "attempt": str(latest.relative_to(source_run)),
                "seed_id": ready.get("seed_id", ""),
                "attempt_number": ready.get("attempt", ""),
            }
        )
    return out, included, excluded


def _copy_sidecars(source_run: pathlib.Path, target_run: pathlib.Path) -> list[str]:
    copied: list[str] = []
    source_work = source_run / "work"
    target_work = target_run / "work"
    target_work.mkdir(parents=True, exist_ok=True)
    for name in SIDE_CAR_FILES:
        src = source_work / name
        if not src.exists():
            if name in {"problem_statement_repairs.jsonl", "memory_index.jsonl"}:
                write_jsonl(target_work / name, [])
            continue
        dst = target_work / name
        if src.is_file():
            shutil.copy2(src, dst)
            copied.append(f"work/{name}")
    for dirname in ("branch_blackboard", "control"):
        src = source_work / dirname
        if src.is_dir():
            shutil.copytree(src, target_work / dirname)
            copied.append(f"work/{dirname}")
    return copied


def build_migration(source_run: pathlib.Path, target_run: pathlib.Path) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any]]:
    artifacts, snapshot, snapshot_path = _read_v3_checkpoint(source_run)
    artifacts, included, excluded = _select_attempts(source_run, artifacts)
    removed_split_ids, split_parents = _strip_split_lineage(artifacts)
    current_artifacts = _current_artifact_shell(artifacts)
    for kind in (
        "sop_capabilities",
        "sop_coverage_assessments",
        "sop_bundles",
        "paper_level_challenges",
        "paper_level_conjectures",
    ):
        current_artifacts[kind] = []
    old_to_new = _set_hashes(current_artifacts)
    _repair_catalog_hashes(current_artifacts)
    runner._synchronize_runtime_state(current_artifacts)
    report = {
        "schema_version": MIGRATION_SCHEMA,
        "source_run": str(source_run),
        "target_run": str(target_run),
        "source_checkpoint_id": snapshot["checkpoint_id"],
        "source_snapshot_file": str(snapshot_path.relative_to(source_run)),
        "source_snapshot_hash": canonical_runtime_hash(snapshot),
        "included_attempts": included,
        "excluded_attempts": excluded,
        "split_parent_ids": split_parents,
        "removed_split_candidate_ids": sorted(removed_split_ids),
        "old_to_new_hashes": old_to_new,
        "pending_revalidation_mechanism_ids": [
            str(item.get("id", ""))
            for item in current_artifacts.get("joint_mechanisms", [])
            if item.get("status") == "needs_revalidation"
        ],
        "statement_repair_candidate_ids": _statement_repair_candidates(current_artifacts),
        "artifact_counts": {kind: len(records) for kind, records in current_artifacts.items()},
        "suggested_resume_command": (
            f"./conjecturer multi-mechanism --resume --output-dir {target_run}"
        ),
    }
    return current_artifacts, report


def _statement_repair_candidates(artifacts: dict[str, list[dict[str, Any]]]) -> list[str]:
    accepted_challenge_ids = {
        str((challenge.get("candidate_reference") or {}).get("id", ""))
        for challenge in artifacts.get("candidate_challenges", [])
        if challenge.get("decision") == "accept"
    }
    return [
        str(candidate.get("id", ""))
        for candidate in artifacts.get("research_candidates", [])
        if str(candidate.get("id", "")) in accepted_challenge_ids
    ]


def apply_migration(source_run: pathlib.Path, target_run: pathlib.Path, artifacts: dict[str, list[dict[str, Any]]], report: dict[str, Any]) -> dict[str, Any]:
    if target_run.exists():
        raise MigrationError(f"target run already exists: {target_run}")
    target_run.mkdir(parents=True)
    copied = _copy_sidecars(source_run, target_run)
    paths = runner._artifact_paths(target_run, target_run / "work")
    checkpoint_id = commit_checkpoint(
        artifacts=artifacts,
        public_paths=runner._public_artifact_paths(paths),
        generations_dir=paths["checkpoint_generations"],
        current_path=paths["checkpoint_current"],
        snapshot_mirror_path=paths["checkpoint_snapshot"],
        current_mirror_path=paths["checkpoint_commit"],
    )
    manifest = {}
    source_manifest = source_run / "work" / "run_manifest.json"
    if source_manifest.is_file():
        loaded = read_json_file(source_manifest)
        if isinstance(loaded, dict):
            manifest.update(loaded)
    manifest.update(
        {
            "pipeline": "multi_mechanism_process",
            "schema_version": LEGACY_JOINT_PIPELINE_SCHEMA_VERSION,
            "migration": {
                "schema_version": MIGRATION_SCHEMA,
                "source_run": str(source_run),
                "source_checkpoint_id": report["source_checkpoint_id"],
                "target_checkpoint_id": checkpoint_id,
            },
        }
    )
    write_json_file(paths["manifest"], manifest)
    report = copy.deepcopy(report)
    report["target_checkpoint_id"] = checkpoint_id
    report["copied_sidecars"] = copied
    write_json_file(target_run / "work" / "migration_report.json", report)
    if not (target_run / "work" / "problem_statement_repairs.jsonl").exists():
        write_jsonl(target_run / "work" / "problem_statement_repairs.jsonl", [])
    # Fail before returning if the materialized target is not current-loadable.
    loaded = runner._load_artifacts(paths)
    runner._validate_resume_artifact_versions(loaded, expected_validation_mode="live")
    if paths["critic_evidence"].exists():
        runner._validate_critic_evidence_references(loaded, paths["critic_evidence"])
    runner._validate_problem_statement_repairs(paths["problem_statement_repairs"])
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-run", required=True, type=pathlib.Path)
    parser.add_argument("--target-run", required=True, type=pathlib.Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check-only", action="store_true")
    mode.add_argument("--apply", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        source_run = args.source_run.expanduser().resolve()
        target_run = args.target_run.expanduser().resolve()
        if not source_run.is_dir():
            raise MigrationError(f"source run does not exist: {source_run}")
        artifacts, report = build_migration(source_run, target_run)
        if args.apply:
            report = apply_migration(source_run, target_run, artifacts, report)
        print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))
        return 0
    except MigrationError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return NON_RETRYABLE_EXIT_CODE


if __name__ == "__main__":
    raise SystemExit(main())
