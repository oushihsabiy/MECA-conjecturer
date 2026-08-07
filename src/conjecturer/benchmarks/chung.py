#!/usr/bin/env python3
"""Run the public Chung raw-seed benchmark through the production pipeline."""

from __future__ import annotations

import argparse
import contextlib
import importlib.resources
import json
import os
import pathlib
import subprocess
import sys
import time
from collections.abc import Iterator
from typing import Any

from conjecturer.infrastructure.io_utils import read_jsonl, write_jsonl
from conjecturer.paths import project_root
from conjecturer.pipeline.runner import parse_args as parse_pipeline_args
from conjecturer.pipeline.runner import run as run_pipeline

_REPO_ROOT = project_root()

_BENCHMARK_ROOT = pathlib.Path(
    str(importlib.resources.files("conjecturer.benchmarks.chung_data"))
)
_CASES_FILE = _BENCHMARK_ROOT / "public" / "test_cases.jsonl"
_PREPARE_CASE = _BENCHMARK_ROOT / "evaluation" / "prepare_case.py"
_EVALUATOR = _BENCHMARK_ROOT / "evaluation" / "evaluate_submission.py"
_DEFAULT_CASE_ID = "seed_schedule_comparison"
_DEFAULT_OUTPUT_ROOT = _REPO_ROOT / "end_to_end" / "output" / "benchmarks" / "multi_mechanism"
_DEFAULT_CASE_ROOT = _REPO_ROOT / "end_to_end" / "output" / "benchmark_cases" / "multi_mechanism"


def _positive_parallelism(value: str) -> int:
    try:
        workers = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("parallelism must be an integer") from exc
    if workers < 1:
        raise argparse.ArgumentTypeError("parallelism must be at least 1")
    return workers


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run a public raw-seed case through the multi-mechanism process and score it."
    )
    parser.add_argument(
        "--case-id",
        default=_DEFAULT_CASE_ID,
        help=f"Public seed-expansion case id. Defaults to {_DEFAULT_CASE_ID}.",
    )
    parser.add_argument("--output-dir", default="", help="Pipeline output directory.")
    parser.add_argument("--case-dir", default="", help="Prepared public-case directory.")
    parser.add_argument("--dry-run", action="store_true", help="Use deterministic pipeline agents.")
    parser.add_argument("--resume", action="store_true", help="Resume artifacts in --output-dir.")
    parser.add_argument(
        "--critic-rollout",
        choices=("lean", "shadow"),
        default="lean",
    )
    parser.add_argument(
        "--skip-run",
        action="store_true",
        help="Only score existing pipeline artifacts.",
    )
    parser.add_argument("--no-eval", action="store_true", help="Run the pipeline without scoring.")
    parser.add_argument("--eval-mode", choices=("codex", "deterministic"), default="codex")
    parser.add_argument("--model", default="", help="Optional Codex judge model override.")
    parser.add_argument(
        "--reasoning-effort",
        choices=("minimal", "low", "medium", "high", "xhigh"),
        default="",
    )
    parser.add_argument("--judge-timeout-seconds", type=float, default=3600.0)
    parser.add_argument("--initial-candidates", type=int, choices=(1,), default=1)
    parser.add_argument("--max-search-rounds", type=int, default=4)
    parser.add_argument("--max-active-candidates", type=int, choices=(1, 2), default=2)
    parser.add_argument("--max-splits-per-candidate", type=int, choices=(0, 1), default=1)
    parser.add_argument(
        "--max-sops-per-seed",
        "--max-output-tasks-per-seed",
        dest="max_output_tasks_per_seed",
        type=int,
        default=1,
    )
    parser.add_argument("--stable-rounds", type=int, default=2)
    parser.add_argument("--max-final-repairs", type=int, default=1)
    parser.add_argument(
        "--max-mechanisms-per-candidate",
        type=int,
        choices=(1, 2, 3),
        default=3,
    )
    parser.add_argument("--max-mechanism-repairs", type=int, default=3)
    parser.add_argument("--max-critic-steps", type=int, default=30)
    parser.add_argument("--request-delay", type=float, default=0.5)
    parser.add_argument(
        "--parallel",
        nargs="?",
        const=2,
        default=1,
        type=_positive_parallelism,
        metavar="N",
        help="Forward candidate-level parallelism to the pipeline (default N: 2).",
    )
    parser.add_argument("--disable-memory", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    return parser.parse_args(argv)


def run(args: argparse.Namespace) -> dict[str, Any]:
    if int(getattr(args, "parallel", 1) or 1) < 1:
        raise ValueError("--parallel must be at least 1")
    _require_benchmark_files()
    case = _load_case(args.case_id)
    if str(case.get("track", "")) != "seed_expansion":
        raise ValueError(
            f"multi-mechanism benchmark wrapper requires a seed_expansion case; "
            f"{args.case_id!r} has track={case.get('track')!r}"
        )
    visible_raw = case.get("visible_input", {}).get("raw_seed")
    if not isinstance(visible_raw, dict):
        raise ValueError(f"case {args.case_id!r} does not contain visible_input.raw_seed")

    output_dir = pathlib.Path(args.output_dir).resolve() if args.output_dir else (
        _DEFAULT_OUTPUT_ROOT / args.case_id
    ).resolve()
    case_dir = pathlib.Path(args.case_dir).resolve() if args.case_dir else (
        _DEFAULT_CASE_ROOT / args.case_id
    ).resolve()
    report_path = output_dir / "work" / f"benchmark_{args.eval_mode}_report.json"
    if not args.quiet:
        print(
            f"[MultiMechanismBenchmark] case={args.case_id} "
            f"case_dir={case_dir} output_dir={output_dir}",
            flush=True,
        )
        if not args.no_eval:
            print(
                f"[MultiMechanismBenchmark] eval_mode={args.eval_mode} "
                f"report={report_path}",
                flush=True,
            )

    pipeline_result: dict[str, Any] = {}
    if not args.skip_run:
        if not args.resume and (output_dir / "raw_seeds.jsonl").exists():
            raise FileExistsError(
                f"benchmark output already exists: {output_dir}; "
                "use --resume or choose a new --output-dir"
            )
        _prepare_public_case(args.case_id, case_dir, resume=bool(args.resume))
        output_dir.mkdir(parents=True, exist_ok=True)
        _seed_pipeline_output(case, case_dir, output_dir, resume=bool(args.resume))
        pipeline_result = _run_pipeline_isolated(
            args,
            case_dir=case_dir,
            output_dir=output_dir,
        )
    elif not args.no_eval:
        # Evaluation also runs from the public case directory, so make sure a
        # skip-run invocation cannot silently fall back to the repository root.
        _prepare_public_case(args.case_id, case_dir, resume=True)

    evaluation: dict[str, Any] = {}
    if not args.no_eval:
        evaluation = _evaluate(
            args,
            case_dir=case_dir,
            output_dir=output_dir,
            report_path=report_path,
        )

    result = {
        "case_id": args.case_id,
        "track": case.get("track", ""),
        "case_dir": str(case_dir),
        "output_dir": str(output_dir),
        "pipeline": pipeline_result,
        "evaluation_mode": "" if args.no_eval else args.eval_mode,
        "evaluation_report": "" if args.no_eval else str(report_path),
        "score": evaluation.get("score") if evaluation else None,
    }
    if not args.quiet:
        print(
            f"[MultiMechanismBenchmark] DONE case={args.case_id} "
            f"output_dir={output_dir}"
        )
        if evaluation:
            print(
                f"[MultiMechanismBenchmark] mode={args.eval_mode} "
                f"score={float(evaluation.get('score', 0.0)):.4f} report={report_path}"
            )
    return result


def _pipeline_argv(
    args: argparse.Namespace,
    case_dir: pathlib.Path,
    output_dir: pathlib.Path,
) -> list[str]:
    argv = [
        "--source",
        str(case_dir),
        "--output-dir",
        str(output_dir),
        "--retrieval-mode",
        "frozen_corpus",
        "--critic-rollout",
        str(args.critic_rollout),
        "--max-seed-replacements",
        "0",
        "--initial-candidates",
        str(max(1, int(args.initial_candidates))),
        "--max-search-rounds",
        str(max(1, int(args.max_search_rounds))),
        "--max-active-candidates",
        str(max(1, int(args.max_active_candidates))),
        "--max-splits-per-candidate",
        str(max(0, int(args.max_splits_per_candidate))),
        "--max-sops-per-seed",
        str(max(1, int(args.max_output_tasks_per_seed))),
        "--stable-rounds",
        str(max(1, int(args.stable_rounds))),
        "--max-final-repairs",
        str(max(0, int(args.max_final_repairs))),
        "--max-mechanisms-per-candidate",
        str(max(1, min(3, int(args.max_mechanisms_per_candidate)))),
        "--max-mechanism-repairs",
        str(max(0, int(args.max_mechanism_repairs))),
        "--max-critic-steps",
        str(max(1, int(args.max_critic_steps))),
        "--request-delay",
        str(max(0.0, float(args.request_delay))),
        "--parallel",
        str(int(getattr(args, "parallel", 1) or 1)),
    ]
    if args.resume:
        argv.append("--resume")
    else:
        argv.extend(
            ["--raw-seed-input", str((case_dir / "raw_seed_input.jsonl").resolve())]
        )
    if args.dry_run:
        argv.append("--dry-run")
    if args.disable_memory:
        argv.append("--disable-memory")
    if args.quiet:
        argv.append("--quiet")
    return argv


def _run_pipeline_isolated(
    args: argparse.Namespace,
    *,
    case_dir: pathlib.Path,
    output_dir: pathlib.Path,
) -> dict[str, Any]:
    """Run benchmark roles from the prepared case with web search disabled."""
    overrides = _codex_isolation_environment(case_dir)
    with _temporary_environment(overrides):
        return run_pipeline(
            parse_pipeline_args(_pipeline_argv(args, case_dir, output_dir))
        )


@contextlib.contextmanager
def _temporary_environment(overrides: dict[str, str]) -> Iterator[None]:
    previous = {key: os.environ.get(key) for key in overrides}
    os.environ.update(overrides)
    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _codex_isolation_environment(working_dir: pathlib.Path) -> dict[str, str]:
    return {
        "CONJECTURER_CODEX_SEARCH": "0",
        "CONJECTURER_CODEX_WORKING_DIR": str(working_dir.resolve()),
        "CONJECTURER_CODEX_BYPASS_SANDBOX": "0",
    }


def _seed_pipeline_output(
    case: dict[str, Any],
    case_dir: pathlib.Path,
    output_dir: pathlib.Path,
    *,
    resume: bool,
) -> None:
    committed_raw_path = output_dir / "raw_seeds.jsonl"
    if resume and committed_raw_path.exists():
        records = read_jsonl(committed_raw_path)
        if not records:
            raise ValueError(f"resume raw seed file is empty: {committed_raw_path}")
        case_id = str(case.get("id", ""))
        benchmark_case_ids = {
            str(record.get("metadata", {}).get("benchmark_case_id", ""))
            for record in records
            if isinstance(record.get("metadata"), dict)
        }
        raw_seed_ids = {str(record.get("id", "")) for record in records}
        if case_id not in benchmark_case_ids and case_id not in raw_seed_ids:
            raise ValueError(
                f"resume output {output_dir} was not seeded for benchmark case {case.get('id')!r}"
            )
        return
    if resume:
        raise ValueError(f"resume raw seed file does not exist: {committed_raw_path}")
    write_jsonl(
        case_dir / "raw_seed_input.jsonl",
        [_canonical_raw_seed(case, case_dir / "case.json")],
    )


def _canonical_raw_seed(case: dict[str, Any], case_file: pathlib.Path) -> dict[str, Any]:
    visible_input = case.get("visible_input") if isinstance(case.get("visible_input"), dict) else {}
    raw = visible_input.get("raw_seed") if isinstance(visible_input.get("raw_seed"), dict) else {}
    title = str(raw.get("title", "")).strip()
    summary = str(raw.get("summary", "")).strip()
    task = str(visible_input.get("task", "")).strip()
    case_id = str(case.get("id", "")).strip()
    return {
        "id": case_id,
        "title": title,
        "summary": summary,
        "raw_conjecture": summary,
        "mechanism_ids": [],
        "source_boundary": {
            "closest_results": [],
            "minimal_delta": summary,
            "unsolved_reason": task,
            "risks": [
                "The public benchmark case supplies a research direction, "
                "not a theorem-level novelty certificate."
            ],
        },
        "readiness": {
            "route_type": "benchmark_seed_expansion",
            "claim_shape": {
                "central_object": title,
                "controlled_quantity": (
                    "the finite-time target and transient named by the public seed"
                ),
                "assumption_to_conclusion": task,
            },
            "attack_surface": {
                "bottleneck": summary,
                "toy_case": "a minimal scalar or one-regime instance of the public seed",
                "failure_tests": [
                    "check whether a proposed mechanism collapses to routine "
                    "unrolling or bookkeeping",
                    "check a boundary regime where the proposed mechanism "
                    "should fail or require support",
                ],
            },
        },
        "evidence_ledger": [
            {
                "id": "E1",
                "claim": "The raw seed is supplied by the isolated public benchmark case.",
                "status": "conjectural",
                "source_refs": [str(case_file.resolve())],
                "basis": ["visible_input.raw_seed"],
                "supports_fields": ["raw_conjecture", "source_boundary", "readiness"],
                "limits": (
                    "This establishes the benchmark direction, not the truth "
                    "of a mechanism or theorem."
                ),
            }
        ],
        "metadata": {
            "benchmark_id": "chung_mechanism_lineage_v2",
            "benchmark_case_id": case_id,
            "benchmark_track": str(case.get("track", "")),
        },
    }


def _prepare_public_case(case_id: str, case_dir: pathlib.Path, *, resume: bool) -> None:
    if resume and (case_dir / "manifest.json").exists():
        manifest = json.loads((case_dir / "manifest.json").read_text(encoding="utf-8"))
        if str(manifest.get("case_id", "")) != case_id:
            raise ValueError(f"case directory {case_dir} contains a different benchmark case")
        return
    completed = subprocess.run(
        [
            sys.executable,
            str(_PREPARE_CASE),
            "--case",
            case_id,
            "--output",
            str(case_dir),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"benchmark case preparation failed ({completed.returncode}): "
            f"{completed.stderr.strip()}"
        )


def _evaluate(
    args: argparse.Namespace,
    *,
    case_dir: pathlib.Path,
    output_dir: pathlib.Path,
    report_path: pathlib.Path,
) -> dict[str, Any]:
    command = [
        sys.executable,
        str(_EVALUATOR),
        "--mode",
        args.eval_mode,
        "--case-id",
        args.case_id,
        "--pipeline-output-dir",
        str(output_dir),
        "--report",
        str(report_path),
        "--timeout-seconds",
        str(max(1.0, float(args.judge_timeout_seconds))),
    ]
    if args.model:
        command.extend(["--model", args.model])
    if args.reasoning_effort:
        command.extend(["--reasoning-effort", args.reasoning_effort])
    completed = _run_evaluator(command, args, working_dir=case_dir)
    if completed.returncode != 0:
        raise RuntimeError(
            f"benchmark evaluation failed ({completed.returncode}): "
            f"{(completed.stderr or completed.stdout).strip()}"
        )
    try:
        result = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("benchmark evaluator did not return a JSON object") from exc
    if not isinstance(result, dict):
        raise RuntimeError("benchmark evaluator returned a non-object result")
    return result


def _run_evaluator(
    command: list[str],
    args: argparse.Namespace,
    *,
    working_dir: pathlib.Path,
) -> subprocess.CompletedProcess[str]:
    evaluator_env = {
        **os.environ,
        **_codex_isolation_environment(working_dir),
    }
    package_parent = pathlib.Path(__file__).resolve().parents[2]
    if (package_parent / "conjecturer").is_dir():
        existing_python_path = evaluator_env.get("PYTHONPATH", "")
        evaluator_env["PYTHONPATH"] = os.pathsep.join(
            item
            for item in (str(package_parent), existing_python_path)
            if item
        )
    if args.eval_mode != "codex":
        return subprocess.run(
            command,
            cwd=working_dir,
            env=evaluator_env,
            capture_output=True,
            text=True,
            check=False,
        )

    started = time.monotonic()
    _benchmark_progress("START Codex benchmark judge", stage="judge")
    process = subprocess.Popen(
        command,
        cwd=working_dir,
        env=evaluator_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    outer_timeout = max(1.0, float(args.judge_timeout_seconds)) + 30.0
    try:
        stdout, stderr = process.communicate(timeout=outer_timeout)
    except subprocess.TimeoutExpired:
        elapsed = time.monotonic() - started
        process.kill()
        stdout, stderr = process.communicate()
        _benchmark_progress(
            f"FAIL Codex benchmark judge: outer timeout after {elapsed:.1f}s",
            stage="judge",
        )
        return subprocess.CompletedProcess(command, 124, stdout, stderr)

    elapsed = time.monotonic() - started
    outcome = "DONE" if process.returncode == 0 else "FAIL"
    _benchmark_progress(
        f"{outcome} Codex benchmark judge (exit {process.returncode}, {elapsed:.1f}s)",
        stage="judge",
    )
    return subprocess.CompletedProcess(
        command,
        int(process.returncode or 0),
        stdout,
        stderr,
    )


def _benchmark_progress(message: str, *, stage: str) -> None:
    timestamp = time.strftime("%H:%M:%S")
    print(f"[{timestamp}] [{stage}] {message}", flush=True)


def _load_case(case_id: str) -> dict[str, Any]:
    for case in read_jsonl(_CASES_FILE):
        if str(case.get("id", "")) == case_id:
            return case
    known = ", ".join(str(case.get("id", "")) for case in read_jsonl(_CASES_FILE))
    raise ValueError(f"unknown benchmark case {case_id!r}; known cases: {known}")


def _require_benchmark_files() -> None:
    for path in (_CASES_FILE, _PREPARE_CASE, _EVALUATOR):
        if not path.exists():
            raise FileNotFoundError(f"required benchmark file does not exist: {path}")


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    run(args)


if __name__ == "__main__":
    main()
