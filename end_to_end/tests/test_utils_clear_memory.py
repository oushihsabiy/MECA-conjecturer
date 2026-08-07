"""Tests for the current memory maintenance utility."""

from __future__ import annotations

import pathlib

from conjecturer.maintenance.clear_memory import clear_memory, memory_path, parse_args


def test_clear_memory_truncates_existing_file(tmp_path: pathlib.Path) -> None:
    memory_file = tmp_path / "work" / "memory.jsonl"
    memory_file.parent.mkdir()
    memory_file.write_text('{"kind":"critic_decision"}\n', encoding="utf-8")

    result = clear_memory(memory_file)

    assert result["existed"] is True
    assert result["previous_bytes"] > 0
    assert memory_file.exists()
    assert memory_file.read_text(encoding="utf-8") == ""


def test_clear_memory_dry_run_preserves_contents(tmp_path: pathlib.Path) -> None:
    memory_file = tmp_path / "work" / "memory.jsonl"
    memory_file.parent.mkdir()
    memory_file.write_text('{"kind":"critic_decision"}\n', encoding="utf-8")

    result = clear_memory(memory_file, dry_run=True)

    assert result["cleared"] is False
    assert memory_file.read_text(encoding="utf-8") == '{"kind":"critic_decision"}\n'


def test_memory_path_uses_output_dir_work_memory() -> None:
    args = parse_args(["--output-dir", "/tmp/example-output"])

    assert memory_path(args) == pathlib.Path("/tmp/example-output/work/memory.jsonl")


def test_default_memory_path_targets_current_pipeline() -> None:
    args = parse_args([])

    assert memory_path(args).parts[-4:] == (
        "output",
        "multi_mechanism_process",
        "work",
        "memory.jsonl",
    )
