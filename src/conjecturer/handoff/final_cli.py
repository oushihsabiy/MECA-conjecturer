#!/usr/bin/env python3
"""CLI for paired final handoff generation."""

from __future__ import annotations

import argparse
import pathlib
import subprocess
import tempfile
from typing import Any

from conjecturer.handoff.distiller import safe_dir_name
from conjecturer.handoff.final_handoff import (
    FINAL_SCHEMA_VERSION,
    generate_final_handoff_pair,
    render_final_latex,
    render_final_markdown,
)
from conjecturer.infrastructure.io_utils import read_jsonl, write_json_file
from conjecturer.paths import project_root

_REPO_ROOT = project_root()

_DEFAULT_INPUT = _REPO_ROOT / "end_to_end/output/multi_mechanism_process/semi_open_problem_tasks.jsonl"
_DEFAULT_OUTPUT = _REPO_ROOT / "final_handoff_version"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate paired final prover handoffs.")
    parser.add_argument("--input", default=str(_DEFAULT_INPUT))
    parser.add_argument("--output-dir", default=str(_DEFAULT_OUTPUT))
    parser.add_argument("--only", default="")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument(
        "--skip-tex-compile",
        action="store_true",
        help="Skip the pdflatex safety gate (development checks only).",
    )
    parser.add_argument("--quiet", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    result = run(args)
    if not args.quiet:
        print(result)


def run(
    args: argparse.Namespace,
    *,
    generator: Any = None,
    fidelity_auditor: Any = None,
) -> dict[str, Any]:
    input_path = pathlib.Path(args.input).expanduser().resolve()
    output_dir = pathlib.Path(args.output_dir).expanduser().resolve()
    rejected_dir = output_dir / "_rejected"
    output_dir.mkdir(parents=True, exist_ok=True)
    rejected_dir.mkdir(parents=True, exist_ok=True)
    only = {item.strip() for item in args.only.split(",") if item.strip()}
    existing = {path.name for path in output_dir.iterdir() if path.is_dir()}
    processed = written = rejected = skipped = 0
    for record in read_jsonl(input_path):
        record_id = str(record.get("id", ""))
        if only and record_id not in only:
            continue
        processed += 1
        dirname = safe_dir_name(record_id, existing=None if args.force else existing)
        target = output_dir / dirname
        if target.exists() and not args.force:
            skipped += 1
            continue
        try:
            views, failures = generate_final_handoff_pair(
                record,
                source_file=str(input_path),
                dry_run=bool(args.dry_run),
                generator=generator,
                fidelity_auditor=fidelity_auditor,
            )
        except (KeyboardInterrupt, SystemExit):
            raise
        except Exception as exc:
            views = {}
            failures = [
                f"final handoff generation failed: {type(exc).__name__}: {exc}"
            ]
        rendered_latex: dict[str, str] = {}
        if not failures:
            for variant, view in views.items():
                rendered_latex[variant] = render_final_latex(view)
                if not getattr(args, "skip_tex_compile", False):
                    tex_failures = compile_final_latex(rendered_latex[variant])
                    failures.extend(
                        f"{variant}: {failure}" for failure in tex_failures
                    )
        if failures:
            rejected += 1
            failure_dir = rejected_dir / dirname
            failure_dir.mkdir(parents=True, exist_ok=True)
            write_json_file(
                failure_dir / "handoff_failed.json",
                {"source_record_id": record_id, "gate_failures": failures},
            )
            continue
        target.mkdir(parents=True, exist_ok=True)
        existing.add(dirname)
        for variant, view in views.items():
            view_dir = target / variant
            view_dir.mkdir(parents=True, exist_ok=True)
            write_json_file(view_dir / "problem.json", view)
            (view_dir / "problem.md").write_text(
                render_final_markdown(view), encoding="utf-8"
            )
            (view_dir / "problem.tex").write_text(
                rendered_latex[variant], encoding="utf-8"
            )
        write_json_file(
            target / "manifest.json",
            {
                "schema_version": FINAL_SCHEMA_VERSION,
                "source_record_id": record_id,
                "source_revision": int(record.get("revision", 0) or 0),
                "source_revision_hash": str(record.get("semi_open_revision_hash", "")),
                "problem_core_hash": views["blind"]["problem_core_hash"],
                "model_profile": (
                    "deterministic_fixture" if args.dry_run else "strong_high"
                ),
                "fidelity_model_profile": (
                    "deterministic_fixture" if args.dry_run else "strong_high"
                ),
                "views": ["blind", "assisted"],
                "tex_compilation": (
                    "skipped"
                    if getattr(args, "skip_tex_compile", False)
                    else "passed"
                ),
                "validation_mode": "dry_run" if args.dry_run else "live",
            },
        )
        written += 1
    manifest = {
        "input": str(input_path),
        "output_dir": str(output_dir),
        "schema_version": FINAL_SCHEMA_VERSION,
        "processed": processed,
        "written": written,
        "rejected": rejected,
        "skipped": skipped,
    }
    write_json_file(output_dir / "manifest.json", manifest)
    return manifest


def compile_final_latex(tex: str, *, timeout_seconds: float = 60.0) -> list[str]:
    """Compile one final handoff with shell escape disabled."""
    with tempfile.TemporaryDirectory(prefix="final-handoff-tex-") as temp_dir:
        work_dir = pathlib.Path(temp_dir)
        source = work_dir / "problem.tex"
        source.write_text(str(tex), encoding="utf-8")
        command = [
            "pdflatex",
            "-no-shell-escape",
            "-halt-on-error",
            "-interaction=nonstopmode",
            source.name,
        ]
        try:
            completed = subprocess.run(
                command,
                cwd=work_dir,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
        except FileNotFoundError:
            return ["pdflatex executable is unavailable"]
        except subprocess.TimeoutExpired:
            return [f"pdflatex exceeded {timeout_seconds:g} seconds"]
        if completed.returncode != 0:
            lines = [line.strip() for line in completed.stdout.splitlines() if line.strip()]
            detail = " | ".join(lines[-8:])
            return [
                "pdflatex compilation failed"
                + (f": {detail}" if detail else "")
            ]
        if not (work_dir / "problem.pdf").is_file():
            return ["pdflatex completed without producing problem.pdf"]
    return []


if __name__ == "__main__":
    main()
