"""CLI tests for the public raw-seed multi-mechanism benchmark wrapper."""

from __future__ import annotations

import importlib.util
import json
import os
import pathlib
import subprocess
import sys
from typing import Any

_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
_SCRIPT = _PROJECT_ROOT / "end_to_end" / "scripts" / "run_multi_mechanism_benchmark.py"
_IMPLEMENTATION = (
    _PROJECT_ROOT / "src" / "conjecturer" / "benchmarks" / "chung.py"
)


def _load_benchmark_module():
    spec = importlib.util.spec_from_file_location(
        "multi_mechanism_benchmark", _IMPLEMENTATION
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _read_jsonl(path: pathlib.Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _command(output_dir: pathlib.Path, case_dir: pathlib.Path, *, resume: bool = False) -> list[str]:
    command = [
        sys.executable,
        str(_SCRIPT),
        "--dry-run",
        "--eval-mode",
        "deterministic",
        "--output-dir",
        str(output_dir),
        "--case-dir",
        str(case_dir),
        "--disable-memory",
        "--request-delay",
        "0",
        "--quiet",
    ]
    if resume:
        command.append("--resume")
    return command


def test_first_raw_seed_benchmark_wrapper_runs_and_scores(tmp_path: pathlib.Path) -> None:
    output_dir = tmp_path / "r1_run"
    case_dir = tmp_path / "r1_case"
    completed = subprocess.run(
        _command(output_dir, case_dir),
        cwd=_PROJECT_ROOT,
        env={**os.environ, "CONJECTURER_DRY_RUN": "1"},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    seeds = _read_jsonl(output_dir / "raw_seeds.jsonl")
    mechanisms = _read_jsonl(output_dir / "joint_mechanisms.jsonl")
    requests = _read_jsonl(output_dir / "mechanism_support_requests.jsonl")
    bundles = _read_jsonl(output_dir / "mechanism_bundles.jsonl")
    tasks = _read_jsonl(output_dir / "semi_open_problem_tasks.jsonl")
    report = json.loads(
        (output_dir / "work" / "benchmark_deterministic_report.json").read_text(encoding="utf-8")
    )
    run_manifest = json.loads(
        (output_dir / "work" / "run_manifest.json").read_text(encoding="utf-8")
    )

    assert [seed["id"] for seed in seeds] == ["seed_schedule_comparison"]
    assert [item["role"] for item in mechanisms] == ["primary"]
    assert requests == []
    assert bundles == []
    assert len(tasks) == 1 and tasks[0]["status"] == "accepted"
    assert tasks[0]["schema_version"] == "semi_open_problem/v9"
    assert report["case_id"] == "seed_schedule_comparison"
    assert report["evaluation_mode"] == "deterministic"
    assert run_manifest["retrieval"]["mode"] == "frozen_corpus"
    assert run_manifest["retrieval"]["corpus_hash"]
    assert run_manifest["budgets"]["max_output_tasks_per_seed"] == 1
    assert (case_dir / "manifest.json").exists()


def test_first_raw_seed_benchmark_resume_does_not_duplicate_outputs(tmp_path: pathlib.Path) -> None:
    output_dir = tmp_path / "resume_run"
    case_dir = tmp_path / "resume_case"
    first = subprocess.run(
        _command(output_dir, case_dir),
        cwd=_PROJECT_ROOT,
        env={**os.environ, "CONJECTURER_DRY_RUN": "1"},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    seeds = _read_jsonl(output_dir / "raw_seeds.jsonl")
    seeds[0]["metadata"].pop("benchmark_case_id", None)
    (output_dir / "raw_seeds.jsonl").write_text(
        "\n".join(json.dumps(seed) for seed in seeds) + "\n",
        encoding="utf-8",
    )
    resumed = subprocess.run(
        _command(output_dir, case_dir, resume=True),
        cwd=_PROJECT_ROOT,
        env={**os.environ, "CONJECTURER_DRY_RUN": "1"},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert first.returncode == 0, first.stderr
    assert resumed.returncode == 0, resumed.stderr
    assert len(_read_jsonl(output_dir / "raw_seeds.jsonl")) == 1
    assert len(_read_jsonl(output_dir / "joint_mechanisms.jsonl")) == 1
    assert len(_read_jsonl(output_dir / "mechanism_support_requests.jsonl")) == 0
    assert _read_jsonl(output_dir / "mechanism_bundles.jsonl") == []
    assert len(_read_jsonl(output_dir / "semi_open_problem_tasks.jsonl")) == 1


def test_pipeline_roles_run_from_public_case_with_web_disabled(
    tmp_path: pathlib.Path,
    monkeypatch,
) -> None:
    benchmark = _load_benchmark_module()
    case_dir = tmp_path / "prepared_case"
    output_dir = tmp_path / "pipeline_output"
    case_dir.mkdir()
    captured: dict[str, Any] = {}

    monkeypatch.setenv("CONJECTURER_CODEX_SEARCH", "1")
    monkeypatch.setenv("CONJECTURER_CODEX_WORKING_DIR", "/previous/workdir")
    monkeypatch.setenv("CONJECTURER_CODEX_BYPASS_SANDBOX", "1")

    def fake_run_pipeline(pipeline_args):
        captured["source"] = pipeline_args.source
        captured["retrieval_mode"] = pipeline_args.retrieval_mode
        captured["max_tasks"] = pipeline_args.max_output_tasks_per_seed
        captured["search"] = os.environ.get("CONJECTURER_CODEX_SEARCH")
        captured["working_dir"] = os.environ.get("CONJECTURER_CODEX_WORKING_DIR")
        captured["bypass"] = os.environ.get("CONJECTURER_CODEX_BYPASS_SANDBOX")
        return {"status": "ok"}

    monkeypatch.setattr(benchmark, "run_pipeline", fake_run_pipeline)
    args = benchmark.parse_args(["--dry-run", "--no-eval", "--quiet"])

    result = benchmark._run_pipeline_isolated(
        args,
        case_dir=case_dir,
        output_dir=output_dir,
    )

    assert result == {"status": "ok"}
    assert pathlib.Path(captured["source"]).resolve() == case_dir.resolve()
    assert captured["retrieval_mode"] == "frozen_corpus"
    assert captured["max_tasks"] == 1
    assert captured["search"] == "0"
    assert captured["working_dir"] == str(case_dir.resolve())
    assert captured["bypass"] == "0"
    assert os.environ["CONJECTURER_CODEX_SEARCH"] == "1"
    assert os.environ["CONJECTURER_CODEX_WORKING_DIR"] == "/previous/workdir"
    assert os.environ["CONJECTURER_CODEX_BYPASS_SANDBOX"] == "1"


def test_evaluator_process_runs_from_public_case_with_web_disabled(
    tmp_path: pathlib.Path,
    monkeypatch,
) -> None:
    benchmark = _load_benchmark_module()
    case_dir = tmp_path / "prepared_case"
    case_dir.mkdir()
    captured: dict[str, Any] = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured.update(kwargs)
        return subprocess.CompletedProcess(command, 0, "{}", "")

    monkeypatch.setattr(benchmark.subprocess, "run", fake_run)
    args = benchmark.parse_args(["--eval-mode", "deterministic"])

    completed = benchmark._run_evaluator(
        ["python", "evaluate_submission.py"],
        args,
        working_dir=case_dir,
    )

    assert completed.returncode == 0
    assert captured["cwd"] == case_dir
    env = captured["env"]
    assert env["CONJECTURER_CODEX_SEARCH"] == "0"
    assert env["CONJECTURER_CODEX_WORKING_DIR"] == str(case_dir.resolve())
    assert env["CONJECTURER_CODEX_BYPASS_SANDBOX"] == "0"
