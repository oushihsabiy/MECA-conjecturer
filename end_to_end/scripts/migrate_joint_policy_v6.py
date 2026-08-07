#!/usr/bin/env python3
"""Migrate the one approved distilled joint run from policy v5 to v6."""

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

from conjecturer.infrastructure.io_utils import read_json_file, write_json_file
from conjecturer.pipeline import checkpoint_store, runner
from conjecturer.pipeline.checkpoint_store import commit_checkpoint
from conjecturer.pipeline.contracts import canonical_runtime_hash
from conjecturer.pipeline.joint_contracts import (
    JOINT_PIPELINE_SCHEMA_VERSION,
    LEGACY_JOINT_PIPELINE_SCHEMA_VERSION,
)


NON_RETRYABLE_EXIT_CODE = 78
MIGRATION_SCHEMA_VERSION = "joint_policy_migration/v1"
APPROVED_RUN = (
    REPO_ROOT
    / "end_to_end"
    / "output"
    / "multi_mechanism_process_openproblems_distilled"
    / "20260717_232637_mechanism"
).resolve()


class MigrationError(RuntimeError):
    """Fail-closed policy migration error."""


def _paths(run_dir: pathlib.Path) -> dict[str, pathlib.Path]:
    return runner._artifact_paths(run_dir, run_dir / "work")


def _read_committed_artifacts(
    run_dir: pathlib.Path,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any], pathlib.Path]:
    paths = _paths(run_dir)
    current = read_json_file(paths["checkpoint_current"])
    if not isinstance(current, dict):
        raise MigrationError("checkpoint CURRENT must be a JSON object")
    if current.get("schema_version") != checkpoint_store.CHECKPOINT_CURRENT_SCHEMA_VERSION:
        raise MigrationError("checkpoint CURRENT is not a supported v4 checkpoint")
    checkpoint_id = str(current.get("checkpoint_id", ""))
    snapshot_file = str(current.get("snapshot_file", ""))
    if not checkpoint_id or snapshot_file != f"generations/{checkpoint_id}.json":
        raise MigrationError("checkpoint CURRENT is not bound to its generation")
    snapshot_path = paths["checkpoint_current"].parent / snapshot_file
    snapshot = read_json_file(snapshot_path)
    artifacts = checkpoint_store._validate_snapshot(
        snapshot,
        expected_kinds=tuple(runner._public_artifact_paths(paths)),
        path=snapshot_path,
    )
    if current.get("artifact_kind_hashes") != snapshot.get("artifact_kind_hashes"):
        raise MigrationError("checkpoint CURRENT has stale artifact hashes")
    return artifacts, current, snapshot_path


def _manifest(run_dir: pathlib.Path) -> dict[str, Any]:
    value = read_json_file(_paths(run_dir)["manifest"])
    if not isinstance(value, dict):
        raise MigrationError("run manifest must be a JSON object")
    if value.get("pipeline") != "joint_frontier_mechanism":
        raise MigrationError("run manifest names the wrong pipeline")
    return value


def _migrated_artifacts(
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, list[dict[str, Any]]]:
    migrated = copy.deepcopy(artifacts)
    for state in migrated.get("joint_search_states", []):
        state["schema_version"] = JOINT_PIPELINE_SCHEMA_VERSION
        state["state_hash"] = canonical_runtime_hash(
            {key: item for key, item in state.items() if key != "state_hash"}
        )
    return migrated


def inspect_migration(run_dir: pathlib.Path) -> tuple[dict[str, Any], dict[str, list[dict[str, Any]]]]:
    if run_dir.resolve() != APPROVED_RUN:
        raise MigrationError(
            "policy v6 migration is approved only for " + str(APPROVED_RUN)
        )
    manifest = _manifest(run_dir)
    artifacts, current, snapshot_path = _read_committed_artifacts(run_dir)
    schema_version = str(manifest.get("schema_version", ""))
    if schema_version not in {
        LEGACY_JOINT_PIPELINE_SCHEMA_VERSION,
        JOINT_PIPELINE_SCHEMA_VERSION,
    }:
        raise MigrationError(f"unsupported source policy {schema_version!r}")
    expected_schema = schema_version
    runner._validate_resume_artifact_versions(
        artifacts,
        expected_validation_mode="live",
        expected_pipeline_schema=expected_schema,
    )
    migrated = _migrated_artifacts(artifacts)
    runner._validate_resume_artifact_versions(
        migrated,
        expected_validation_mode="live",
        expected_pipeline_schema=JOINT_PIPELINE_SCHEMA_VERSION,
    )
    report = {
        "schema_version": MIGRATION_SCHEMA_VERSION,
        "run_dir": str(run_dir),
        "source_policy": schema_version,
        "target_policy": JOINT_PIPELINE_SCHEMA_VERSION,
        "source_checkpoint_id": str(current.get("checkpoint_id", "")),
        "source_snapshot_file": str(snapshot_path.relative_to(run_dir)),
        "artifact_counts": {
            kind: len(records) for kind, records in migrated.items()
        },
        "policy_defaults": {
            "initial_candidates": 1,
            "max_active_candidates": 2,
            "max_splits_per_candidate": 1,
            "semi_open_repairs": 1,
        },
        "already_migrated": schema_version == JOINT_PIPELINE_SCHEMA_VERSION,
    }
    return report, migrated


def apply_migration(
    run_dir: pathlib.Path,
    report: dict[str, Any],
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    if report["already_migrated"]:
        return report
    paths = _paths(run_dir)
    migration_dir = (
        run_dir
        / "work"
        / "migrations"
        / f"v5-to-v6-{report['source_checkpoint_id'][:12]}"
    )
    migration_dir.mkdir(parents=True, exist_ok=True)
    pending_path = run_dir / "work" / "migrations" / "v5-to-v6.pending.json"
    write_json_file(pending_path, report)

    for source, name in (
        (paths["manifest"], "run_manifest.v5.json"),
        (paths["checkpoint_current"], "CURRENT.v5.json"),
        (paths["run_status"], "run_status.v5.json"),
    ):
        if source.is_file() and not (migration_dir / name).exists():
            shutil.copy2(source, migration_dir / name)
    control_snapshot = {
        "joint_search_states": artifacts.get("joint_search_states", []),
        "promotion_receipts": artifacts.get("promotion_receipts", []),
        "mechanism_acceptance_receipts": artifacts.get(
            "mechanism_acceptance_receipts", []
        ),
    }
    control_path = migration_dir / "control_and_receipts.v5.json"
    if not control_path.exists():
        write_json_file(control_path, control_snapshot)

    checkpoint_id = commit_checkpoint(
        artifacts=artifacts,
        public_paths=runner._public_artifact_paths(paths),
        generations_dir=paths["checkpoint_generations"],
        current_path=paths["checkpoint_current"],
        snapshot_mirror_path=paths["checkpoint_snapshot"],
        current_mirror_path=paths["checkpoint_commit"],
    )
    manifest = _manifest(run_dir)
    manifest["schema_version"] = JOINT_PIPELINE_SCHEMA_VERSION
    manifest["migration"] = {
        "schema_version": MIGRATION_SCHEMA_VERSION,
        "source_policy": LEGACY_JOINT_PIPELINE_SCHEMA_VERSION,
        "target_policy": JOINT_PIPELINE_SCHEMA_VERSION,
        "source_checkpoint_id": report["source_checkpoint_id"],
        "target_checkpoint_id": checkpoint_id,
        "backup_dir": str(migration_dir.relative_to(run_dir)),
    }
    write_json_file(paths["manifest"], manifest)

    loaded, _, _ = _read_committed_artifacts(run_dir)
    runner._validate_resume_artifact_versions(
        loaded,
        expected_validation_mode="live",
        expected_pipeline_schema=JOINT_PIPELINE_SCHEMA_VERSION,
    )
    completed = copy.deepcopy(report)
    completed.update(
        {
            "already_migrated": False,
            "target_checkpoint_id": checkpoint_id,
            "backup_dir": str(migration_dir),
            "status": "complete",
        }
    )
    write_json_file(migration_dir / "migration_report.json", completed)
    pending_path.unlink(missing_ok=True)
    return completed


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=pathlib.Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check-only", action="store_true")
    mode.add_argument("--apply", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        run_dir = args.output_dir.expanduser().resolve()
        if not run_dir.is_dir():
            raise MigrationError(f"run directory does not exist: {run_dir}")
        report, artifacts = inspect_migration(run_dir)
        if args.apply:
            report = apply_migration(run_dir, report, artifacts)
        print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))
        return 0
    except (MigrationError, RuntimeError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return NON_RETRYABLE_EXIT_CODE


if __name__ == "__main__":
    raise SystemExit(main())
