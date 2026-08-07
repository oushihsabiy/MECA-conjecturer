"""Deterministic checks for the code/data publication boundary."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import pathlib

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]


def _load_script(name: str):
    path = PROJECT_ROOT / "scripts" / name
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_public_export_contains_code_and_excludes_research_artifacts(
    tmp_path: pathlib.Path,
) -> None:
    exporter = _load_script("export_public_repository.py")
    destination = tmp_path / "public"

    manifest = exporter.export(destination)

    assert manifest["file_count"] > 100
    assert (destination / "pyproject.toml").is_file()
    assert (destination / "src/conjecturer/benchmarks/chung_data/public/test_cases.jsonl").is_file()
    assert not (destination / "evaluation").exists()
    assert not (destination / "Final-Conjectures-Handoff").exists()
    assert not (destination / "source/papers_for_test").exists()
    assert not (destination / "utils/build_sufficient_raw_seed_catalog.py").exists()


def test_data_release_archive_is_reproducible_and_manifest_is_checksummed(
    tmp_path: pathlib.Path,
) -> None:
    builder = _load_script("build_data_release.py")
    inputs = tmp_path / "input"
    inputs.mkdir()
    (inputs / "records.jsonl").write_text('{"id": 1}\n', encoding="utf-8")
    (inputs / "notes.md").write_text("provenance\n", encoding="utf-8")

    first = builder.build_release(
        inputs=[inputs],
        output_dir=tmp_path / "release-1",
        release_tag="dataset-v1",
        provenance="test fixture",
    )
    second = builder.build_release(
        inputs=[inputs],
        output_dir=tmp_path / "release-2",
        release_tag="dataset-v1",
        provenance="test fixture",
    )

    first_archive = tmp_path / "release-1/conjecturer-data-dataset-v1.tar.gz"
    second_archive = tmp_path / "release-2/conjecturer-data-dataset-v1.tar.gz"
    assert _sha256(first_archive) == _sha256(second_archive)
    assert first["archives"][0]["sha256"] == _sha256(first_archive)
    assert second["archives"][0]["sha256"] == _sha256(second_archive)
    assert {item["path"] for item in first["items"]} == {
        "input/notes.md",
        "input/records.jsonl",
    }


def test_artifact_pointer_fails_closed_until_a_real_release_exists() -> None:
    pointer = json.loads((PROJECT_ROOT / "artifact-pointer.json").read_text(encoding="utf-8"))

    assert pointer["status"] == "pending_publication"
    assert pointer["archive_sha256"] is None
    assert pointer["manifest_url"] is None
