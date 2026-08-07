"""API-free tests for OpenProblems raw-seed distillation."""

from __future__ import annotations

import argparse
import json
import pathlib

import pytest

from conjecturer.pipeline.raw_seed_critic import raw_seed_contract_errors
from conjecturer.pipeline import runner as joint_runner
from conjecturer.ingest.openproblems.catalog import discover_questions, select_questions
from conjecturer.ingest.openproblems.cli import build_pipeline_command
from conjecturer.ingest.openproblems.distiller import distill_open_problems


def _source_tree(tmp_path: pathlib.Path) -> pathlib.Path:
    source = tmp_path / "OpenProblems"
    chapter = source / "open_problems" / "part_1" / "01_sample.md"
    chapter.parent.mkdir(parents=True)
    chapter.write_text(
        """# Sample Chapter

<a id="problem-1"></a>

## 1. Sample Extremal Problem

Contributors: Example

### 1. Problem Background
Let X be a finite object with parameter n.

### 2. Open Problems
**Question 1.1. Tight upper bound.** Is q(X) at most n?

Equivalently, determine the sharp constant.

**Conjecture 1.2 (Sharp equality case).** Equality holds only for sample objects.

### 3. Known Results
The weaker bound q(X) <= 2n is known.

### 4. References
1. Example reference.
""",
        encoding="utf-8",
    )
    return source


def test_catalog_splits_explicit_questions_with_source_ranges(
    tmp_path: pathlib.Path,
) -> None:
    source = _source_tree(tmp_path)

    questions = discover_questions(source)

    assert [item.label for item in questions] == ["1.1", "1.2"]
    assert questions[0].question_title == "Tight upper bound"
    assert "sharp constant" in questions[0].question_text
    assert questions[0].question_end_line < questions[1].question_line
    assert questions[1].question_title == "Sharp equality case"
    assert questions[0].section_start_line == questions[1].section_start_line
    assert questions[0].section_end_line == questions[1].section_end_line
    assert questions[0].source_ref.startswith(str(source.resolve()))


def test_selection_supports_exact_ids_text_match_and_limit(
    tmp_path: pathlib.Path,
) -> None:
    questions = discover_questions(_source_tree(tmp_path))

    assert select_questions(questions, only=questions[1].id) == [questions[1]]
    assert select_questions(questions, match="upper bound") == [questions[0]]
    assert select_questions(questions, limit=1) == [questions[0]]


def test_dry_run_writes_contract_valid_pipeline_input(
    tmp_path: pathlib.Path,
) -> None:
    source = _source_tree(tmp_path)
    output = tmp_path / "distilled"

    result = distill_open_problems(
        source_dir=source,
        output_dir=output,
        parallel=2,
        dry_run=True,
    )

    seeds = result["seeds"]
    assert len(seeds) == 2
    assert all(not raw_seed_contract_errors(seed) for seed in seeds)
    assert [seed["metadata"]["seed_slot"] for seed in seeds] == [1, 2]
    assert all(
        seed["metadata"]["distillation"]["source_problem_id"]
        == result["selected_questions"][index].id
        for index, seed in enumerate(seeds)
    )
    written = [json.loads(line) for line in (output / "raw_seeds.jsonl").read_text().splitlines()]
    assert written == seeds
    assert json.loads((output / "manifest.json").read_text())["failure_count"] == 0


def test_pipeline_command_injects_only_for_fresh_run(
    tmp_path: pathlib.Path,
) -> None:
    source = tmp_path / "OpenProblems"
    raw_seed_file = tmp_path / "raw_seeds.jsonl"
    pipeline_output = tmp_path / "pipeline"

    fresh = build_pipeline_command(
        source_dir=source,
        raw_seed_file=raw_seed_file,
        pipeline_output_dir=pipeline_output,
        seed_count=2,
        parallel=4,
        retrieval_mode="frozen_corpus",
        retrieval_top_k=8,
        critic_rollout="lean",
        max_raw_seed_repairs=4,
        max_seed_replacements=0,
        max_sops_per_seed=3,
        enable_memory=True,
        dry_run=False,
    )

    assert fresh[fresh.index("--raw-seed-input") + 1] == str(raw_seed_file)
    assert fresh[fresh.index("--num-seeds") + 1] == "2"
    assert fresh[fresh.index("--parallel") + 1] == "4"
    assert "--resume" not in fresh

    checkpoint = pipeline_output / "work" / "checkpoints" / "CURRENT"
    checkpoint.parent.mkdir(parents=True)
    checkpoint.write_text("{}\n", encoding="utf-8")
    resumed = build_pipeline_command(
        source_dir=source,
        raw_seed_file=raw_seed_file,
        pipeline_output_dir=pipeline_output,
        seed_count=2,
        parallel=4,
        retrieval_mode="frozen_corpus",
        retrieval_top_k=8,
        critic_rollout="lean",
        max_raw_seed_repairs=4,
        max_seed_replacements=0,
        max_sops_per_seed=3,
        enable_memory=True,
        dry_run=False,
    )

    assert "--resume" in resumed
    assert "--raw-seed-input" not in resumed


def test_resume_rejects_validation_mode_or_selection_changes(
    tmp_path: pathlib.Path,
) -> None:
    source = _source_tree(tmp_path)
    output = tmp_path / "distilled"
    distill_open_problems(
        source_dir=source,
        output_dir=output,
        parallel=2,
        dry_run=True,
    )

    with pytest.raises(RuntimeError, match="validation mode"):
        distill_open_problems(
            source_dir=source,
            output_dir=output,
            parallel=2,
            dry_run=False,
            resume=True,
        )

    with pytest.raises(RuntimeError, match="selection"):
        distill_open_problems(
            source_dir=source,
            output_dir=output,
            only=discover_questions(source)[0].id,
            parallel=2,
            dry_run=True,
            resume=True,
        )


def test_parallel_worker_drops_fresh_raw_seed_input(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parent_output = tmp_path / "parent"
    attempt_root = tmp_path / "attempt"
    attempt_output = attempt_root / "output"
    attempt_root.mkdir()
    attempt_paths = joint_runner._artifact_paths(
        attempt_output,
        attempt_output / "work",
    )
    parent_args = argparse.Namespace(
        output_dir=str(parent_output),
        raw_seed_input=str(tmp_path / "raw_seeds.jsonl"),
        resume=False,
        parallel=4,
    )
    captured: dict[str, argparse.Namespace] = {}

    def capture_run(worker_args: argparse.Namespace) -> None:
        captured["args"] = worker_args

    monkeypatch.setattr(joint_runner, "run", capture_run)
    monkeypatch.setattr(
        joint_runner,
        "_checkpoint_id_from_current",
        lambda paths: "checkpoint-id",
    )

    joint_runner._run_parallel_attempt(
        parent_args,
        {
            "root": attempt_root,
            "paths": attempt_paths,
            "seed_id": "seed-1",
            "retrieval_identity": {},
            "retrieval_policy": {},
        },
    )

    assert captured["args"].resume is True
    assert captured["args"].raw_seed_input == ""
    assert captured["args"].parallel == 1
