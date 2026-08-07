"""Codex agent for strict one-question raw-seed extraction."""

from __future__ import annotations

import copy
import hashlib
import json
import pathlib
import re
from typing import Any

from conjecturer.infrastructure.io_utils import read_json_file, write_json_file
from conjecturer.infrastructure.llm import call_llm
from conjecturer.ingest.openproblems.catalog import OpenProblemQuestion
from conjecturer.pipeline.assets import load_role_prompt, skill_paths_for
from conjecturer.pipeline.raw_seed import normalize_seed
from conjecturer.pipeline.raw_seed_critic import raw_seed_contract_errors

_AGENT_NAME = "OpenProblems Raw Seed Distiller"


class RawSeedDistillationError(RuntimeError):
    """Raised when one source question cannot produce a contract-valid seed."""


def seed_id_for(question: OpenProblemQuestion) -> str:
    """Return a stable filesystem-friendly seed id for a source question."""

    stem = re.sub(r"[^a-z0-9]+", "-", question.problem_title.casefold()).strip("-")
    stem = stem[:48].rstrip("-") or "open-problem"
    label = question.label.replace(".", "-")
    digest = hashlib.sha256(question.id.encode("utf-8")).hexdigest()[:10]
    return f"raw-seed-openproblems-{stem}-{question.kind.casefold()}-{label}-{digest}"


def extract_question(
    question: OpenProblemQuestion,
    *,
    slot: int,
    work_dir: pathlib.Path,
    dry_run: bool,
    resume: bool,
    max_attempts: int,
) -> dict[str, Any]:
    """Extract and validate one seed, retaining per-attempt audit artifacts."""

    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")
    item_dir = work_dir / seed_id_for(question)
    seed_file = item_dir / "seed.json"
    if resume and seed_file.is_file():
        stored = read_json_file(seed_file)
        if isinstance(stored, dict) and not _seed_errors(
            stored, question, dry_run=dry_run
        ):
            return stored

    item_dir.mkdir(parents=True, exist_ok=True)
    if dry_run:
        seed = _prepare_seed(
            _dry_run_seed(question),
            question=question,
            slot=slot,
            dry_run=True,
        )
        errors = _seed_errors(seed, question, dry_run=True)
        write_json_file(item_dir / "attempt-001.response.json", {"raw_seed": seed})
        write_json_file(
            item_dir / "attempt-001.validation.json",
            {"valid": not errors, "errors": errors},
        )
        if errors:
            raise RawSeedDistillationError(
                f"dry-run seed {seed['id']} is invalid: {'; '.join(errors)}"
            )
        write_json_file(seed_file, seed)
        return seed

    prompt = load_role_prompt("raw_seed_distill")
    previous_response: pathlib.Path | None = None
    previous_validation: pathlib.Path | None = None
    last_errors: list[str] = []
    for attempt in range(1, max_attempts + 1):
        response_file = item_dir / f"attempt-{attempt:03d}.response.json"
        validation_file = item_dir / f"attempt-{attempt:03d}.validation.json"
        memory_files: dict[str, str] = {}
        if previous_response is not None and previous_validation is not None:
            memory_files = {
                "previous_response": str(previous_response.resolve()),
                "previous_validation": str(previous_validation.resolve()),
            }
        result = call_llm(
            prompt,
            {
                "stage": "raw_seed_distillation",
                "source_problem_id": question.id,
                "source_problem_kind": question.kind,
                "source_problem_label": question.label,
                "source_problem_title": question.problem_title,
                "source_question_title": question.question_title,
                "source_question_line": question.question_line,
                "source_question_end_line": question.question_end_line,
                "source_section_start_line": question.section_start_line,
                "source_section_end_line": question.section_end_line,
                "seed_slot": slot,
                "contract_retry": attempt > 1,
                "source_pack_file": str(question.source_file),
                "skill_reference_files": skill_paths_for("raw_seed_distill"),
                "memory_files": memory_files,
                "memory_prompt_files": {},
            },
            system_prompt=f"You are {_AGENT_NAME}. Return valid JSON only.",
            role_key="raw_seed_distill",
        )
        write_json_file(response_file, result)
        seed = _prepare_seed(
            _extract_raw_seed(result),
            question=question,
            slot=slot,
            dry_run=False,
        )
        last_errors = _seed_errors(seed, question, dry_run=False)
        write_json_file(
            validation_file,
            {"valid": not last_errors, "errors": last_errors},
        )
        if not last_errors:
            write_json_file(seed_file, seed)
            return seed
        previous_response = response_file
        previous_validation = validation_file

    raise RawSeedDistillationError(
        f"{question.id} failed raw-seed validation after {max_attempts} attempt(s): "
        + "; ".join(last_errors)
    )


def _extract_raw_seed(result: Any) -> Any:
    if not isinstance(result, dict):
        return result
    if isinstance(result.get("raw_seed"), dict):
        return result["raw_seed"]
    raw_seeds = result.get("raw_seeds")
    if isinstance(raw_seeds, list):
        return raw_seeds[0] if raw_seeds else {}
    if isinstance(raw_seeds, dict):
        return raw_seeds
    return result


def _prepare_seed(
    raw: Any,
    *,
    question: OpenProblemQuestion,
    slot: int,
    dry_run: bool,
) -> dict[str, Any]:
    seed = normalize_seed(copy.deepcopy(raw), slot - 1)
    seed["id"] = seed_id_for(question)
    if not str(seed.get("title", "")).strip():
        seed["title"] = question.question_title or question.problem_title
    seed.pop("validation_mode", None)
    seed.pop("acceptance_state", None)
    metadata = (
        dict(seed.get("metadata", {}))
        if isinstance(seed.get("metadata"), dict)
        else {}
    )
    history = [str(item) for item in metadata.get("_agent_history", []) if str(item)]
    if not history or history[-1] != _AGENT_NAME:
        history.append(_AGENT_NAME)
    metadata.update(
        {
            "generation_index": slot - 1,
            "seed_slot": slot,
            "seed_slot_attempt": 1,
            "last_agent": _AGENT_NAME,
            "_agent_history": history,
            "distillation": {
                "schema_version": "openproblems_raw_seed_distillation/v1",
                "source_problem_id": question.id,
                "source_file": str(question.source_file),
                "source_sha256": question.source_sha256,
                "validation_mode": "dry_run" if dry_run else "live",
                "question_line": question.question_line,
                "question_end_line": question.question_end_line,
                "section_start_line": question.section_start_line,
                "section_end_line": question.section_end_line,
            },
        }
    )
    seed["metadata"] = metadata
    return seed


def _seed_errors(
    seed: dict[str, Any],
    question: OpenProblemQuestion,
    *,
    dry_run: bool,
) -> list[str]:
    errors = list(raw_seed_contract_errors(seed))
    if str(seed.get("id", "")) != seed_id_for(question):
        errors.append("raw seed id does not match its deterministic source identity")
    metadata = seed.get("metadata")
    distillation = metadata.get("distillation") if isinstance(metadata, dict) else None
    if not isinstance(distillation, dict):
        errors.append("raw seed metadata.distillation is required")
    elif distillation.get("source_problem_id") != question.id:
        errors.append("raw seed source_problem_id is stale")
    else:
        if distillation.get("source_sha256") != question.source_sha256:
            errors.append("raw seed source_sha256 is stale")
        expected_mode = "dry_run" if dry_run else "live"
        if distillation.get("validation_mode") != expected_mode:
            errors.append("raw seed distillation validation mode is stale")
    return errors


def _dry_run_seed(question: OpenProblemQuestion) -> dict[str, Any]:
    source_ref = question.source_ref
    direction = " ".join(question.question_text.split())
    return {
        "title": question.question_title or question.problem_title,
        "raw_conjecture": direction,
        "source_boundary": {
            "closest_results": [
                {
                    "title": f"Known results in {question.problem_title}",
                    "source_path": (
                        f"{question.source_file}#L{question.section_start_line}-"
                        f"L{question.section_end_line}"
                    ),
                    "relation": "source_context",
                }
            ],
            "minimal_delta": (
                f"Resolve the explicitly stated {question.kind} {question.label} "
                "without broadening or weakening its source formulation."
            ),
            "unsolved_reason": (
                "The source records this statement as an open problem and does not "
                "supply a resolution."
            ),
            "risks": [
                "Dry-run mode checks structure only; mathematical distillation and "
                "literature comparison have not been performed."
            ],
        },
        "readiness": {
            "route_type": "source_open_problem_distillation",
            "claim_shape": {
                "central_object": question.problem_title,
                "controlled_quantity": question.question_title or question.kind,
                "assumption_to_conclusion": direction,
                "assumptions": [],
            },
            "attack_surface": {
                "bottleneck": (
                    "Identify the first nonroutine implication needed to resolve the "
                    "source question."
                ),
                "toy_case": f"The smallest nondegenerate instance of {question.problem_title}",
                "failure_tests": [
                    "Check all boundary and degenerate cases allowed by the source statement.",
                    "Check whether a known result in the same source section already resolves the claim.",
                ],
            },
        },
        "evidence_ledger": [
            {
                "id": "E1",
                "claim": (
                    f"The source explicitly records {question.kind} {question.label} "
                    "as open."
                ),
                "status": "source_gap",
                "source_refs": [source_ref],
                "basis": ["The explicit OpenProblems question text."],
                "supports_fields": ["raw_conjecture", "source_boundary"],
                "limits": "Dry-run evidence records source placement, not global novelty.",
            }
        ],
    }


def read_valid_seed(path: pathlib.Path) -> dict[str, Any]:
    """Read a seed artifact for tests and external audit tooling."""

    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"seed artifact must be an object: {path}")
    return payload


__all__ = [
    "RawSeedDistillationError",
    "extract_question",
    "read_valid_seed",
    "seed_id_for",
]
