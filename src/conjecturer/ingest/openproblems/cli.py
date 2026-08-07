"""CLI for OpenProblems raw-seed ingestion."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import subprocess
from typing import Any

from conjecturer.ingest.openproblems.distiller import distill_open_problems

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
_DEFAULT_SOURCE = _REPO_ROOT.parent / "OpenProblems"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    run_id = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    parser = argparse.ArgumentParser(
        description=(
            "Extract explicit OpenProblems questions into contract-valid raw seeds "
            "and optionally start the joint mechanism pipeline."
        )
    )
    parser.add_argument("--source", default=str(_DEFAULT_SOURCE))
    parser.add_argument(
        "--output-dir",
        default=str(
            _REPO_ROOT / "end_to_end" / "output" / "raw_seed_distillation" / run_id
        ),
    )
    parser.add_argument(
        "--only", default="", help="Comma-separated exact ids from catalog.json."
    )
    parser.add_argument(
        "--match", default="", help="Case-insensitive question/title substring."
    )
    parser.add_argument("--limit", type=int, default=0, help="0 selects all matches.")
    parser.add_argument("--parallel", type=_positive_int, default=4)
    parser.add_argument("--max-attempts", type=_positive_int, default=2)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--quiet", action="store_true")

    parser.add_argument(
        "--run-mechanism",
        action="store_true",
        help="Start or resume multi-mechanism after all raw seeds validate.",
    )
    parser.add_argument("--pipeline-output-dir", default="")
    parser.add_argument(
        "--retrieval-mode",
        choices=("pack_only", "frozen_corpus", "open_web"),
        default="frozen_corpus",
    )
    parser.add_argument("--retrieval-top-k", type=_positive_int, default=8)
    parser.add_argument(
        "--critic-rollout", choices=("lean", "shadow"), default="lean"
    )
    parser.add_argument("--max-raw-seed-repairs", type=int, default=4)
    parser.add_argument("--max-seed-replacements", type=int, default=0)
    parser.add_argument("--max-sops-per-seed", type=int, default=3)
    parser.add_argument("--enable-memory", action="store_true")
    return parser.parse_args(argv)


def run(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = pathlib.Path(args.output_dir).expanduser().resolve()
    result = distill_open_problems(
        source_dir=args.source,
        output_dir=output_dir,
        only=args.only,
        match=args.match,
        limit=args.limit,
        parallel=args.parallel,
        max_attempts=args.max_attempts,
        dry_run=args.dry_run,
        resume=args.resume,
    )
    summary: dict[str, Any] = {
        "raw_seed_file": str(result["raw_seed_file"]),
        "raw_seed_count": len(result["seeds"]),
        "distillation_output_dir": str(output_dir),
        "pipeline_started": False,
    }
    if args.run_mechanism:
        pipeline_output = pathlib.Path(
            args.pipeline_output_dir or output_dir / "mechanism_run"
        ).expanduser().resolve()
        command = build_pipeline_command(
            source_dir=pathlib.Path(args.source).expanduser().resolve(),
            raw_seed_file=result["raw_seed_file"],
            pipeline_output_dir=pipeline_output,
            seed_count=len(result["seeds"]),
            parallel=args.parallel,
            retrieval_mode=args.retrieval_mode,
            retrieval_top_k=args.retrieval_top_k,
            critic_rollout=args.critic_rollout,
            max_raw_seed_repairs=args.max_raw_seed_repairs,
            max_seed_replacements=args.max_seed_replacements,
            max_sops_per_seed=args.max_sops_per_seed,
            enable_memory=args.enable_memory,
            dry_run=args.dry_run,
        )
        environment = os.environ.copy()
        environment.setdefault(
            "CONJECTURER_CONFIG_PATH",
            str(_REPO_ROOT / "end_to_end" / "config" / "config.json"),
        )
        subprocess.run(command, cwd=_REPO_ROOT, env=environment, check=True)
        summary.update(
            {
                "pipeline_started": True,
                "pipeline_output_dir": str(pipeline_output),
                "pipeline_resume": "--resume" in command,
            }
        )
    return summary


def build_pipeline_command(
    *,
    source_dir: pathlib.Path,
    raw_seed_file: pathlib.Path,
    pipeline_output_dir: pathlib.Path,
    seed_count: int,
    parallel: int,
    retrieval_mode: str,
    retrieval_top_k: int,
    critic_rollout: str,
    max_raw_seed_repairs: int,
    max_seed_replacements: int,
    max_sops_per_seed: int,
    enable_memory: bool,
    dry_run: bool,
) -> list[str]:
    """Build a fresh raw-seed injection or checkpoint-resume command."""

    checkpoint = pipeline_output_dir / "work" / "checkpoints" / "CURRENT"
    resume = checkpoint.is_file()
    if pipeline_output_dir.exists() and not resume:
        existing = [path for path in pipeline_output_dir.rglob("*") if path.is_file()]
        if existing:
            raise RuntimeError(
                "pipeline output contains files but no committed checkpoint; choose a "
                f"new --pipeline-output-dir: {pipeline_output_dir}"
            )
    command = [
        str(_REPO_ROOT / "conjecturer"),
        "multi-mechanism",
        "--source",
        str(source_dir),
        "--output-dir",
        str(pipeline_output_dir),
        "--num-seeds",
        str(seed_count),
        "--parallel",
        str(parallel),
        "--retrieval-mode",
        retrieval_mode,
        "--retrieval-top-k",
        str(retrieval_top_k),
        "--critic-rollout",
        critic_rollout,
        "--max-raw-seed-repairs",
        str(max_raw_seed_repairs),
        "--max-seed-replacements",
        str(max_seed_replacements),
        "--max-sops-per-seed",
        str(max_sops_per_seed),
    ]
    if resume:
        command.append("--resume")
    else:
        command.extend(["--raw-seed-input", str(raw_seed_file)])
    if enable_memory:
        command.append("--enable-memory")
    if dry_run:
        command.append("--dry-run")
    return command


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    result = run(args)
    if not args.quiet:
        print(json.dumps(result, ensure_ascii=False, indent=2))


def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected an integer") from exc
    if number < 1:
        raise argparse.ArgumentTypeError("expected an integer of at least 1")
    return number


if __name__ == "__main__":
    main()


__all__ = ["build_pipeline_command", "main", "parse_args", "run"]
