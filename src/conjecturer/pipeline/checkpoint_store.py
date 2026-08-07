"""Snapshot-authoritative checkpoint storage for pipeline artifacts."""

from __future__ import annotations

import copy
import json
import pathlib
from collections.abc import Callable
from typing import Any

from conjecturer.infrastructure.io_utils import (
    read_json_file,
    write_json_file,
    write_jsonl,
)
from conjecturer.pipeline.contracts import canonical_runtime_hash

CHECKPOINT_SCHEMA_VERSION = "multi_mechanism_checkpoint/v4"
CHECKPOINT_CURRENT_SCHEMA_VERSION = "multi_mechanism_checkpoint_current/v4"

LegacyArtifactDefault = list[dict[str, Any]] | Callable[
    [dict[str, list[dict[str, Any]]]], list[dict[str, Any]]
]


def commit_checkpoint(
    *,
    artifacts: dict[str, list[dict[str, Any]]],
    public_paths: dict[str, pathlib.Path],
    generations_dir: pathlib.Path,
    current_path: pathlib.Path,
    snapshot_mirror_path: pathlib.Path | None = None,
    current_mirror_path: pathlib.Path | None = None,
) -> str:
    """Commit one immutable generation, materialize it, then advance CURRENT."""

    normalized = _validated_artifacts(artifacts, tuple(public_paths))
    kind_hashes = _artifact_kind_hashes(normalized)
    checkpoint_id = canonical_runtime_hash(
        {
            "schema_version": CHECKPOINT_SCHEMA_VERSION,
            "artifact_kind_hashes": kind_hashes,
            "artifacts": normalized,
        }
    )
    snapshot = {
        "schema_version": CHECKPOINT_SCHEMA_VERSION,
        "checkpoint_id": checkpoint_id,
        "artifact_kind_hashes": kind_hashes,
        "artifacts": normalized,
    }
    generations_dir.mkdir(parents=True, exist_ok=True)
    generation_path = generations_dir / f"{checkpoint_id}.json"
    if generation_path.exists():
        existing = read_json_file(generation_path)
        _validate_snapshot(existing, expected_kinds=tuple(public_paths), path=generation_path)
        if existing != snapshot:
            raise RuntimeError(
                f"immutable checkpoint generation conflicts with existing file: {generation_path}"
            )
    else:
        write_json_file(generation_path, snapshot)

    # Public JSONL files are a materialized view. They are updated before CURRENT
    # so an interruption cannot commit a partially materialized generation.
    materialize_public_artifacts(normalized, public_paths=public_paths)
    current = {
        "schema_version": CHECKPOINT_CURRENT_SCHEMA_VERSION,
        "checkpoint_id": checkpoint_id,
        "snapshot_file": f"generations/{checkpoint_id}.json",
        "artifact_kind_hashes": kind_hashes,
    }
    write_json_file(current_path, current)

    # These mirrors keep the checkpoint inspectable at the historical filenames.
    # Recovery never consults them; CURRENT is the sole commit point.
    if snapshot_mirror_path is not None:
        write_json_file(snapshot_mirror_path, snapshot)
    if current_mirror_path is not None:
        write_json_file(current_mirror_path, current)
    return checkpoint_id


def load_checkpoint(
    *,
    public_paths: dict[str, pathlib.Path],
    generations_dir: pathlib.Path,
    current_path: pathlib.Path,
    legacy_snapshot_path: pathlib.Path | None = None,
    legacy_commit_path: pathlib.Path | None = None,
    legacy_artifact_defaults: dict[str, LegacyArtifactDefault] | None = None,
) -> dict[str, list[dict[str, Any]]] | None:
    """Load CURRENT and repair public JSONL files from its immutable snapshot."""

    if not current_path.exists():
        stale_paths = [
            path
            for path in (legacy_snapshot_path, legacy_commit_path)
            if path is not None and path.exists()
        ]
        generation_paths = sorted(generations_dir.glob("*.json"))
        if generation_paths:
            if stale_paths:
                found = ", ".join(str(path) for path in stale_paths)
                raise RuntimeError(
                    "checkpoint CURRENT is missing and legacy checkpoint mirrors "
                    f"make orphan recovery unsafe: {found}"
                )
            if len(generation_paths) != 1:
                found = ", ".join(str(path) for path in generation_paths)
                raise RuntimeError(
                    "checkpoint CURRENT is missing and multiple orphan generations "
                    f"are ambiguous: {found}"
                )
            generation_path = generation_paths[0]
            snapshot = read_json_file(generation_path)
            artifacts = _validate_snapshot(
                snapshot,
                expected_kinds=tuple(public_paths),
                path=generation_path,
                legacy_artifact_defaults=legacy_artifact_defaults,
            )
            checkpoint_id = str(snapshot.get("checkpoint_id", ""))
            if generation_path.name != f"{checkpoint_id}.json":
                raise RuntimeError(
                    "orphan checkpoint generation is not bound to its filename: "
                    f"{generation_path}"
                )
            materialize_public_artifacts(artifacts, public_paths=public_paths)
            write_json_file(
                current_path,
                {
                    "schema_version": CHECKPOINT_CURRENT_SCHEMA_VERSION,
                    "checkpoint_id": checkpoint_id,
                    "snapshot_file": f"generations/{checkpoint_id}.json",
                    "artifact_kind_hashes": snapshot["artifact_kind_hashes"],
                },
            )
            return artifacts
        public_state = [path for path in public_paths.values() if path.exists()]
        if stale_paths or public_state:
            found = ", ".join(str(path) for path in [*stale_paths, *public_state])
            raise RuntimeError(
                "checkpoint CURRENT is missing; legacy or uncommitted artifacts are "
                f"not resumable: {found}"
            )
        return None

    current = read_json_file(current_path)
    if not isinstance(current, dict):
        raise RuntimeError(f"invalid checkpoint CURRENT record: {current_path}")
    if current.get("schema_version") != CHECKPOINT_CURRENT_SCHEMA_VERSION:
        raise RuntimeError(
            f"unsupported checkpoint CURRENT schema in {current_path}: "
            f"{current.get('schema_version')!r}"
        )
    checkpoint_id = str(current.get("checkpoint_id", ""))
    expected_snapshot_file = f"generations/{checkpoint_id}.json"
    if not checkpoint_id or current.get("snapshot_file") != expected_snapshot_file:
        raise RuntimeError(f"checkpoint CURRENT is not bound to its generation: {current_path}")
    generation_path = generations_dir / f"{checkpoint_id}.json"
    snapshot = read_json_file(generation_path)
    artifacts = _validate_snapshot(
        snapshot,
        expected_kinds=tuple(public_paths),
        path=generation_path,
        legacy_artifact_defaults=legacy_artifact_defaults,
    )
    if str(snapshot.get("checkpoint_id", "")) != checkpoint_id:
        raise RuntimeError(f"checkpoint CURRENT references the wrong generation: {current_path}")
    if current.get("artifact_kind_hashes") != snapshot.get("artifact_kind_hashes"):
        raise RuntimeError(f"checkpoint CURRENT kind hashes are stale: {current_path}")

    materialize_public_artifacts(artifacts, public_paths=public_paths)
    return artifacts


def materialize_public_artifacts(
    artifacts: dict[str, list[dict[str, Any]]],
    *,
    public_paths: dict[str, pathlib.Path],
    writer: Callable[[pathlib.Path, list[dict[str, Any]]], None] | None = None,
) -> list[str]:
    """Rewrite only public artifact kinds that differ from the committed state."""

    changed: list[str] = []
    writer = writer or write_jsonl
    for kind, path in public_paths.items():
        expected = artifacts[kind]
        try:
            current_text = path.read_text(encoding="utf-8") if path.exists() else None
        except OSError:
            current_text = None
        expected_text = "".join(
            json.dumps(record, ensure_ascii=False) + "\n" for record in expected
        )
        if current_text == expected_text:
            continue
        writer(path, expected)
        changed.append(kind)
    return changed


def _validate_snapshot(
    value: Any,
    *,
    expected_kinds: tuple[str, ...],
    path: pathlib.Path,
    legacy_artifact_defaults: dict[str, LegacyArtifactDefault] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    if not isinstance(value, dict):
        raise RuntimeError(f"invalid checkpoint snapshot: {path}")
    if value.get("schema_version") != CHECKPOINT_SCHEMA_VERSION:
        raise RuntimeError(
            f"unsupported checkpoint snapshot schema in {path}: "
            f"{value.get('schema_version')!r}"
        )
    raw_artifacts = value.get("artifacts")
    if not isinstance(raw_artifacts, dict):
        raise RuntimeError(f"checkpoint artifacts must be an object: {path}")
    defaults = legacy_artifact_defaults or {}
    actual_kinds = tuple(str(kind) for kind in raw_artifacts)
    missing = set(expected_kinds) - set(actual_kinds)
    extra = set(actual_kinds) - set(expected_kinds)
    if extra or any(kind not in defaults for kind in missing):
        raise RuntimeError("checkpoint artifact kinds do not match the runtime contract")
    artifacts = _validated_artifacts(raw_artifacts, actual_kinds)
    kind_hashes = _artifact_kind_hashes(artifacts)
    if value.get("artifact_kind_hashes") != kind_hashes:
        raise RuntimeError(f"checkpoint snapshot kind hash check failed: {path}")
    expected_id = canonical_runtime_hash(
        {
            "schema_version": CHECKPOINT_SCHEMA_VERSION,
            "artifact_kind_hashes": kind_hashes,
            "artifacts": artifacts,
        }
    )
    if value.get("checkpoint_id") != expected_id:
        raise RuntimeError(f"checkpoint snapshot integrity check failed: {path}")
    if not missing:
        return artifacts
    hydrated: dict[str, list[dict[str, Any]]] = {}
    for kind in expected_kinds:
        records = artifacts.get(kind)
        if records is None:
            default = defaults.get(kind)
            records = default(copy.deepcopy(artifacts)) if callable(default) else default
        if not isinstance(records, list) or not all(
            isinstance(record, dict) for record in records
        ):
            raise RuntimeError(f"legacy checkpoint default {kind!r} is invalid")
        hydrated[kind] = copy.deepcopy(records)
    return hydrated


def _validated_artifacts(
    value: Any,
    expected_kinds: tuple[str, ...],
) -> dict[str, list[dict[str, Any]]]:
    if not isinstance(value, dict) or set(value) != set(expected_kinds):
        raise RuntimeError("checkpoint artifact kinds do not match the runtime contract")
    out: dict[str, list[dict[str, Any]]] = {}
    for kind in expected_kinds:
        records = value.get(kind)
        if not isinstance(records, list) or not all(
            isinstance(record, dict) for record in records
        ):
            raise RuntimeError(f"checkpoint artifact {kind!r} must be a list of objects")
        out[kind] = copy.deepcopy(records)
    return out


def _artifact_kind_hashes(
    artifacts: dict[str, list[dict[str, Any]]],
) -> dict[str, str]:
    return {
        kind: canonical_runtime_hash(records)
        for kind, records in artifacts.items()
    }


__all__ = [
    "CHECKPOINT_CURRENT_SCHEMA_VERSION",
    "CHECKPOINT_SCHEMA_VERSION",
    "commit_checkpoint",
    "load_checkpoint",
    "materialize_public_artifacts",
]
