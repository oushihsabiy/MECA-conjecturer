#!/usr/bin/env python3
"""CLI for deterministic handoff projection."""

from __future__ import annotations

import argparse
import json
import pathlib
from typing import Any

from conjecturer.handoff.distiller import (
    distill_audit_record,
    gate_resolved_views,
    resolve_handoff_views,
    safe_dir_name,
)
from conjecturer.handoff.gates import SCHEMA_VERSION, VIEW_SCHEMA_VERSION
from conjecturer.handoff.tex_writer import write_handoff_latex
from conjecturer.paths import project_root
from conjecturer.pipeline.contracts import SEMI_OPEN_SCHEMA_VERSION

_REPO_ROOT = project_root()

_DEFAULT_INPUT = (
    _REPO_ROOT
    / "end_to_end"
    / "output"
    / "multi_mechanism_process"
    / "semi_open_problem_tasks.jsonl"
)
_DEFAULT_OUTPUT = _REPO_ROOT / "handoff_version"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            f"Project {SEMI_OPEN_SCHEMA_VERSION} JSONL into {SCHEMA_VERSION} "
            f"and three {VIEW_SCHEMA_VERSION} views."
        )
    )
    parser.add_argument("--input", default=str(_DEFAULT_INPUT))
    parser.add_argument("--output-dir", default=str(_DEFAULT_OUTPUT))
    parser.add_argument("--only", default="", help="Comma-separated semi-open problem ids.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "Validate dry-run fixture tasks in schema-validated mode; required "
            "when the source pipeline used --dry-run. Projection remains "
            "deterministic and model-free."
        ),
    )
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    result = run(args)
    if not args.quiet:
        print(result)


def run(args: argparse.Namespace) -> dict[str, Any]:
    input_path = pathlib.Path(args.input).expanduser().resolve()
    output_dir = pathlib.Path(args.output_dir).expanduser().resolve()
    rejected_dir = output_dir / "_rejected"
    output_dir.mkdir(parents=True, exist_ok=True)
    rejected_dir.mkdir(parents=True, exist_ok=True)

    records = _read_jsonl(input_path)
    only_ids = {item.strip() for item in args.only.split(",") if item.strip()}
    existing_dirs = {path.name for path in output_dir.iterdir() if path.is_dir()}
    processed = written = rejected = skipped = 0
    json_lengths: list[int] = []
    gate_failure_counts: dict[str, int] = {}
    rejected_ids: list[str] = []

    for semi_open in records:
        record_id = str(semi_open.get("id", ""))
        if only_ids and record_id not in only_ids:
            continue
        processed += 1
        dirname = safe_dir_name(record_id, existing=None if args.force else existing_dirs)
        target_dir = output_dir / dirname
        if target_dir.exists() and not args.force:
            skipped += 1
            _log(args, f"skip existing {target_dir}")
            continue

        canonical, failures = distill_audit_record(
            semi_open,
            source_file=str(input_path),
            dry_run=bool(args.dry_run),
        )
        views = resolve_handoff_views(canonical) if canonical else {}
        failures.extend(
            gate_resolved_views(views, canonical=canonical) if views else []
        )
        rendered: dict[str, str] = {}
        if not failures:
            for mode, view in views.items():
                tex, tex_failures = write_handoff_latex(view)
                rendered[mode] = tex
                failures.extend(f"{mode}: {item}" for item in tex_failures)
        if failures:
            rejected += 1
            rejected_ids.append(record_id)
            for failure in failures:
                _count_failure(gate_failure_counts, failure)
            failure_dir = rejected_dir / dirname
            failure_dir.mkdir(parents=True, exist_ok=True)
            _write_json(
                failure_dir / "handoff_failed.json",
                {
                    "source_semi_open_problem_id": record_id,
                    "gate_failures": failures,
                    "canonical": canonical,
                    "views": views,
                },
            )
            _log(args, f"reject {record_id}: {failures}")
            continue

        target_dir.mkdir(parents=True, exist_ok=True)
        existing_dirs.add(dirname)
        _write_json(target_dir / "canonical.json", canonical)
        for mode in ("blind", "assisted", "refute"):
            view_dir = target_dir / mode
            view_dir.mkdir(parents=True, exist_ok=True)
            _write_json(view_dir / "handoff.json", views[mode])
            (view_dir / "handoff.tex").write_text(rendered[mode], encoding="utf-8")
        json_lengths.append(len(json.dumps(canonical, ensure_ascii=False)))
        written += 1
        _log(args, f"wrote {target_dir}")

    manifest = {
        "input": str(input_path),
        "output_dir": str(output_dir),
        "schema_version": SCHEMA_VERSION,
        "view_schema_version": VIEW_SCHEMA_VERSION,
        "source_schema_version": SEMI_OPEN_SCHEMA_VERSION,
        "projection": "deterministic",
        "validation_mode": "dry_run" if args.dry_run else "live",
        "acceptance_state": "schema_validated" if args.dry_run else "accepted",
        "resolved_views": ["blind", "assisted", "refute"],
        "processed": processed,
        "written": written,
        "rejected": rejected,
        "skipped": skipped,
        "average_json_chars": round(sum(json_lengths) / len(json_lengths), 2)
        if json_lengths
        else 0,
        "gate_failure_counts": dict(sorted(gate_failure_counts.items())),
        "rejected_ids": rejected_ids,
    }
    _write_json(output_dir / "manifest.json", manifest)
    return manifest


def _read_jsonl(path: pathlib.Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(f"input JSONL does not exist: {path}")
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        if isinstance(item, dict):
            records.append(item)
    return records


def _write_json(path: pathlib.Path, data: dict[str, Any]) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _count_failure(counts: dict[str, int], failure: str) -> None:
    counts[failure] = counts.get(failure, 0) + 1


def _log(args: argparse.Namespace, message: str) -> None:
    if not args.quiet:
        print(f"[HandoffDistill] {message}", flush=True)


if __name__ == "__main__":
    main()
