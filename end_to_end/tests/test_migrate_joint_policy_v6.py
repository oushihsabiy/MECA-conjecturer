from __future__ import annotations

import importlib.util
import pathlib

import pytest

from conjecturer.infrastructure.io_utils import read_json_file, write_json_file
from conjecturer.pipeline import runner
from conjecturer.pipeline.checkpoint_store import commit_checkpoint
from conjecturer.pipeline.joint_contracts import (
    JOINT_PIPELINE_SCHEMA_VERSION,
    LEGACY_JOINT_PIPELINE_SCHEMA_VERSION,
)


SCRIPT = pathlib.Path(__file__).parents[1] / "scripts" / "migrate_joint_policy_v6.py"
SPEC = importlib.util.spec_from_file_location("migrate_joint_policy_v6", SCRIPT)
assert SPEC and SPEC.loader
migration = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(migration)


def _run(tmp_path: pathlib.Path) -> pathlib.Path:
    run_dir = tmp_path / "20260717_232637_mechanism"
    paths = runner._artifact_paths(run_dir, run_dir / "work")
    artifacts = runner._empty_artifacts()
    artifacts["joint_search_states"] = [
        {
            "id": "joint-search::seed",
            "schema_version": LEGACY_JOINT_PIPELINE_SCHEMA_VERSION,
            "state_hash": "fixture",
        }
    ]
    commit_checkpoint(
        artifacts=artifacts,
        public_paths=runner._public_artifact_paths(paths),
        generations_dir=paths["checkpoint_generations"],
        current_path=paths["checkpoint_current"],
        snapshot_mirror_path=paths["checkpoint_snapshot"],
        current_mirror_path=paths["checkpoint_commit"],
    )
    write_json_file(
        paths["manifest"],
        {
            "pipeline": "joint_frontier_mechanism",
            "schema_version": LEGACY_JOINT_PIPELINE_SCHEMA_VERSION,
        },
    )
    return run_dir


def test_policy_migration_is_targeted_atomic_and_idempotent(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_dir = _run(tmp_path)
    monkeypatch.setattr(migration, "APPROVED_RUN", run_dir.resolve())
    monkeypatch.setattr(
        migration.runner, "_validate_resume_artifact_versions", lambda *a, **k: None
    )

    report, artifacts = migration.inspect_migration(run_dir)
    assert report["already_migrated"] is False
    assert read_json_file(run_dir / "work" / "run_manifest.json")[
        "schema_version"
    ] == LEGACY_JOINT_PIPELINE_SCHEMA_VERSION

    applied = migration.apply_migration(run_dir, report, artifacts)
    assert applied["status"] == "complete"
    assert read_json_file(run_dir / "work" / "run_manifest.json")[
        "schema_version"
    ] == JOINT_PIPELINE_SCHEMA_VERSION
    assert not (run_dir / "work" / "migrations" / "v5-to-v6.pending.json").exists()
    assert pathlib.Path(applied["backup_dir"]).is_dir()

    second, second_artifacts = migration.inspect_migration(run_dir)
    assert second["already_migrated"] is True
    assert migration.apply_migration(run_dir, second, second_artifacts) == second


def test_policy_migration_rejects_unapproved_output(
    tmp_path: pathlib.Path,
) -> None:
    run_dir = _run(tmp_path)
    with pytest.raises(migration.MigrationError, match="approved only"):
        migration.inspect_migration(run_dir)
