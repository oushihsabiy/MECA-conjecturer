"""Parallel and resumable OpenProblems raw-seed ingestion."""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import os
import pathlib
from typing import Any

from conjecturer.infrastructure.io_utils import read_json_file, write_json_file, write_jsonl
from conjecturer.infrastructure.llm import require_local_file_capable_provider
from conjecturer.ingest.openproblems.catalog import discover_questions, select_questions
from conjecturer.ingest.openproblems.extractor import extract_question
from conjecturer.pipeline.contracts import canonical_hash

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
_DEFAULT_CONFIG = _REPO_ROOT / "end_to_end" / "config" / "config.json"


class DistillationBatchError(RuntimeError):
    """Raised after a batch persists all successful and failed item audits."""


def distill_open_problems(
    *,
    source_dir: str | pathlib.Path,
    output_dir: str | pathlib.Path,
    only: str = "",
    match: str = "",
    limit: int = 0,
    parallel: int = 4,
    max_attempts: int = 2,
    dry_run: bool = False,
    resume: bool = False,
) -> dict[str, Any]:
    """Distill selected explicit questions and write pipeline-ready JSONL."""

    source = pathlib.Path(source_dir).expanduser().resolve()
    output = pathlib.Path(output_dir).expanduser().resolve()
    if parallel < 1:
        raise ValueError("parallel must be at least 1")
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")
    if output.exists() and not resume and any(output.iterdir()):
        raise RuntimeError(
            f"distillation output is not empty; use --resume or a new directory: {output}"
        )
    output.mkdir(parents=True, exist_ok=True)
    work_dir = output / "work" / "items"
    work_dir.mkdir(parents=True, exist_ok=True)

    catalog = discover_questions(source)
    selected = select_questions(catalog, only=only, match=match, limit=limit)
    selection_hash = canonical_hash([item.to_dict() for item in selected])
    _validate_resume_identity(
        output=output,
        source=source,
        selected_ids=[item.id for item in selected],
        selection_hash=selection_hash,
        dry_run=dry_run,
        resume=resume,
    )
    write_json_file(
        output / "catalog.json",
        {
            "schema_version": "openproblems_question_catalog/v1",
            "source_dir": str(source),
            "question_count": len(catalog),
            "questions": [item.to_dict() for item in catalog],
        },
    )
    write_json_file(
        output / "selection.json",
        {
            "schema_version": "openproblems_question_selection/v1",
            "selected_count": len(selected),
            "selected_question_ids": [item.id for item in selected],
        },
    )

    if not dry_run:
        config_path = pathlib.Path(
            os.environ.get("CONJECTURER_CONFIG_PATH", str(_DEFAULT_CONFIG))
        ).expanduser()
        require_local_file_capable_provider(config_path)

    seeds_by_index: dict[int, dict[str, Any]] = {}
    failures: list[dict[str, Any]] = []

    def extract(index: int) -> dict[str, Any]:
        return extract_question(
            selected[index],
            slot=index + 1,
            work_dir=work_dir,
            dry_run=dry_run,
            resume=resume,
            max_attempts=max_attempts,
        )

    workers = min(parallel, len(selected))
    if workers == 1:
        for index in range(len(selected)):
            try:
                seeds_by_index[index] = extract(index)
            except Exception as exc:
                failures.append(_failure_record(selected[index], exc))
    else:
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=workers,
            thread_name_prefix="raw-seed-distill",
        ) as executor:
            futures = {
                executor.submit(extract, index): index
                for index in range(len(selected))
            }
            for future in concurrent.futures.as_completed(futures):
                index = futures[future]
                try:
                    seeds_by_index[index] = future.result()
                except Exception as exc:
                    failures.append(_failure_record(selected[index], exc))

    seeds = [seeds_by_index[index] for index in sorted(seeds_by_index)]
    failures.sort(key=lambda item: str(item["source_problem_id"]))
    raw_seed_file = output / "raw_seeds.jsonl"
    write_jsonl(raw_seed_file, seeds)
    write_jsonl(output / "failures.jsonl", failures)
    write_jsonl(
        output / "audit.jsonl",
        [
            {
                "schema_version": "openproblems_raw_seed_audit/v1",
                "raw_seed_id": seed["id"],
                "source_problem_id": selected[index].id,
                "source_ref": selected[index].source_ref,
                "status": "valid",
            }
            for index, seed in sorted(seeds_by_index.items())
        ],
    )
    manifest = {
        "schema_version": "openproblems_raw_seed_distillation_run/v1",
        "created_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "source_dir": str(source),
        "output_dir": str(output),
        "dry_run": dry_run,
        "resume": resume,
        "parallel": parallel,
        "max_attempts": max_attempts,
        "selected_count": len(selected),
        "valid_seed_count": len(seeds),
        "failure_count": len(failures),
        "raw_seed_file": str(raw_seed_file),
        "selection_hash": selection_hash,
    }
    write_json_file(output / "manifest.json", manifest)
    if failures:
        raise DistillationBatchError(
            f"{len(failures)} of {len(selected)} raw-seed distillation jobs failed; "
            f"inspect {output / 'failures.jsonl'} and rerun with --resume"
        )
    return {
        "manifest": manifest,
        "raw_seed_file": raw_seed_file,
        "seeds": seeds,
        "selected_questions": selected,
    }


def _failure_record(question: Any, exc: Exception) -> dict[str, Any]:
    return {
        "schema_version": "openproblems_raw_seed_failure/v1",
        "source_problem_id": question.id,
        "source_ref": question.source_ref,
        "error_type": type(exc).__name__,
        "error": str(exc),
    }


def _validate_resume_identity(
    *,
    output: pathlib.Path,
    source: pathlib.Path,
    selected_ids: list[str],
    selection_hash: str,
    dry_run: bool,
    resume: bool,
) -> None:
    if not resume:
        return
    selection_file = output / "selection.json"
    if selection_file.is_file():
        previous_selection = read_json_file(selection_file)
        previous_ids = (
            previous_selection.get("selected_question_ids")
            if isinstance(previous_selection, dict)
            else None
        )
        if previous_ids != selected_ids:
            raise RuntimeError(
                "distillation resume selection differs from the existing output"
            )
    manifest_file = output / "manifest.json"
    if not manifest_file.is_file():
        return
    previous = read_json_file(manifest_file)
    if not isinstance(previous, dict):
        raise RuntimeError(f"invalid distillation manifest: {manifest_file}")
    if pathlib.Path(str(previous.get("source_dir", ""))).resolve() != source:
        raise RuntimeError("distillation resume source directory has changed")
    if bool(previous.get("dry_run")) != dry_run:
        raise RuntimeError("distillation resume validation mode has changed")
    if str(previous.get("selection_hash", "")) != selection_hash:
        raise RuntimeError("distillation resume source content or selection has changed")


__all__ = ["DistillationBatchError", "distill_open_problems"]
