from __future__ import annotations

import json
import pathlib

import pytest

from end_to_end.scripts import migrate_joint_run
from conjecturer.infrastructure.io_utils import write_json_file
from conjecturer.pipeline import runner
from conjecturer.pipeline.contracts import canonical_runtime_hash


def _v3_artifacts() -> dict[str, list[dict]]:
    artifacts = runner._empty_artifacts()
    for kind in (
        "sop_capabilities",
        "sop_coverage_assessments",
        "sop_bundles",
        "paper_level_challenges",
        "paper_level_conjectures",
    ):
        artifacts.pop(kind)
    return artifacts


def _write_v3_run(run_dir: pathlib.Path, artifacts: dict[str, list[dict]] | None = None) -> None:
    artifacts = artifacts or _v3_artifacts()
    kind_hashes = {
        kind: canonical_runtime_hash(records) for kind, records in artifacts.items()
    }
    checkpoint_id = canonical_runtime_hash(
        {
            "schema_version": migrate_joint_run.V3_CHECKPOINT_SCHEMA,
            "artifact_kind_hashes": kind_hashes,
            "artifacts": artifacts,
        }
    )
    checkpoint_dir = run_dir / "work" / "checkpoints"
    generation_dir = checkpoint_dir / "generations"
    generation_dir.mkdir(parents=True)
    write_json_file(
        generation_dir / f"{checkpoint_id}.json",
        {
            "schema_version": migrate_joint_run.V3_CHECKPOINT_SCHEMA,
            "checkpoint_id": checkpoint_id,
            "artifact_kind_hashes": kind_hashes,
            "artifacts": artifacts,
        },
    )
    write_json_file(
        checkpoint_dir / "CURRENT",
        {
            "schema_version": migrate_joint_run.V3_CURRENT_SCHEMA,
            "checkpoint_id": checkpoint_id,
            "snapshot_file": f"generations/{checkpoint_id}.json",
            "artifact_kind_hashes": kind_hashes,
        },
    )


def test_check_only_writes_nothing(tmp_path: pathlib.Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    _write_v3_run(source)

    assert (
        migrate_joint_run.main(
            [
                "--source-run",
                str(source),
                "--target-run",
                str(target),
                "--check-only",
            ]
        )
        == 0
    )

    report = json.loads(capsys.readouterr().out)
    assert report["artifact_counts"]["sop_capabilities"] == 0
    assert not target.exists()


def test_tampered_v3_checkpoint_fails_closed(tmp_path: pathlib.Path) -> None:
    source = tmp_path / "source"
    _write_v3_run(source)
    current = json.loads((source / "work" / "checkpoints" / "CURRENT").read_text())
    snapshot_path = source / "work" / "checkpoints" / current["snapshot_file"]
    snapshot = json.loads(snapshot_path.read_text())
    snapshot["artifact_kind_hashes"]["raw_seeds"] = "stale"
    snapshot_path.write_text(json.dumps(snapshot), encoding="utf-8")

    with pytest.raises(migrate_joint_run.MigrationError, match="kind hashes"):
        migrate_joint_run.build_migration(source, tmp_path / "target")


def test_apply_rejects_existing_target(tmp_path: pathlib.Path) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    target.mkdir()
    _write_v3_run(source)
    artifacts, report = migrate_joint_run.build_migration(source, target)

    with pytest.raises(migrate_joint_run.MigrationError, match="already exists"):
        migrate_joint_run.apply_migration(source, target, artifacts, report)
