"""Raw-seed contract and mathematical critic."""

from __future__ import annotations

import json
import pathlib
from typing import Any

from conjecturer.infrastructure.codex_client import CodexCallCancelled, LLMCallError
from conjecturer.infrastructure.llm import RetrievalPolicyError, call_llm
from conjecturer.infrastructure.novelty_gate import gate_seed
from conjecturer.pipeline.assets import (
    critic_skill_path,
    load_role_prompt,
    memory_prompt_paths,
    skill_paths_for,
)
from conjecturer.pipeline.contracts import canonical_hash

STAGE = "raw_seed"
RAW_SEED_GATE_MODES = {"research_novelty", "benchmark_recovery"}
ATTACK_DIMENSIONS = ("correctness", "counterexamples", "novelty_value", "readiness")
ATTACK_SKILL_BY_DIMENSION = {
    "correctness": "attack_correctness.md",
    "counterexamples": "attack_counterexamples.md",
    "novelty_value": "attack_novelty_value.md",
    "readiness": "attack_readiness_for_next_stage.md",
}
DEEP_VERDICTS = {
    "survives_deep_attack",
    "repair_needed",
    "reject_needed",
    "audit_incomplete",
}
_MAX_FORMAT_RETRIES = 1
_MAX_RETRIEVAL_RETRIES = 1
ATTACK_GROUPS = {
    "mathematical": ("correctness", "counterexamples"),
    "research": ("novelty_value", "readiness"),
}

_COUNTEREXAMPLE_INSTANCE_MARKERS = (
    "toy",
    "case",
    "instance",
    "example",
    "boundary",
    "endpoint",
    "limit",
    "equality",
    "parameter",
    "choose",
    "set ",
    "let ",
    "take ",
    "k=",
    "n=",
    "x=",
)
_COUNTEREXAMPLE_ASSUMPTION_MARKERS = (
    "assumption",
    "hypothesis",
    "condition",
    "primitive",
    "satisfies",
    "holds",
    "nonnegative",
    "0 <",
    "0<=",
)
_COUNTEREXAMPLE_TARGET_MARKERS = (
    "target",
    "claim",
    "conclusion",
    "inequality",
    "bound",
    "rate",
    "residual",
    "mechanism",
)
_COUNTEREXAMPLE_CALCULATION_MARKERS = (
    "compute",
    "calculation",
    "slack",
    "sign",
    "residual",
    "limit",
    "coefficient",
    "gap",
    "margin",
    "ratio",
    "fails",
    "violat",
    "<=",
    ">=",
    "=",
)


def review_raw_seed(
    record: dict[str, Any],
    *,
    source_pack: dict[str, Any],
    chunks: list[dict[str, Any]],
    memory_context: list[dict[str, Any]],
    dry_run: bool,
    overlap_threshold: float,
    memory_files: dict[str, Any] | None = None,
    source_pack_path: str | pathlib.Path | None = None,
    record_file: str | pathlib.Path | None = None,
    contract_decision_file: str | pathlib.Path | None = None,
    critic_rollout: str = "lean",
    raw_seed_gate_mode: str = "research_novelty",
) -> dict[str, Any]:
    """Review one raw seed without importing any legacy pipeline stage."""
    if raw_seed_gate_mode not in RAW_SEED_GATE_MODES:
        raise ValueError(f"unknown raw-seed gate mode {raw_seed_gate_mode!r}")
    if (record_file is None) != (contract_decision_file is None):
        raise ValueError("record_file and contract_decision_file must be provided together")
    if not dry_run and (
        source_pack_path is None
        or record_file is None
        or contract_decision_file is None
    ):
        raise ValueError(
            "live raw-seed review requires source_pack_path, record_file, and "
            "contract_decision_file"
        )

    contract_errors = raw_seed_contract_errors(record)
    if contract_errors:
        return _decision(
            "repair",
            record,
            reason="Raw seed deterministic contract failed.",
            objection=contract_errors[0],
            repairs=contract_errors,
            blocking_dimension="claim_shape_quality",
        )
    if dry_run:
        return _project_dry_run_gate(
            _dry_run_review(record, chunks, overlap_threshold),
            record,
            gate_mode=raw_seed_gate_mode,
        )

    contract_decision = {
        "decision": "contract_pass",
        "stage": STAGE,
        "record_id": str(record.get("id", "")),
        "input_revision_hash": canonical_hash(record),
        "decision_reason": "Strict raw-seed structure and evidence contract passed.",
    }
    if contract_decision_file is not None:
        path = pathlib.Path(contract_decision_file).resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(contract_decision, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    payload = _base_payload(
        record,
        source_pack=source_pack,
        chunks=chunks,
        memory_context=memory_context,
        overlap_threshold=overlap_threshold,
        contract_decision=contract_decision,
        memory_files=memory_files,
        source_pack_path=source_pack_path,
        record_file=record_file,
        contract_decision_file=contract_decision_file,
    )
    payload["raw_seed_gate_mode"] = raw_seed_gate_mode
    if critic_rollout == "legacy":
        return _legacy_adaptive_review(record, payload, record_file=record_file)
    if critic_rollout not in {"lean", "shadow"}:
        raise ValueError(f"unknown critic rollout mode {critic_rollout!r}")
    return _grouped_review(
        record,
        payload,
        record_file=record_file,
        gate_mode=raw_seed_gate_mode,
    )


def _grouped_review(
    record: dict[str, Any],
    payload: dict[str, Any],
    *,
    record_file: str | pathlib.Path | None,
    gate_mode: str = "research_novelty",
) -> dict[str, Any]:
    pending = _pending_repair_contract(record)
    pending_file = _pending_repair_contract_file(record) if record_file else ""
    if pending and record_file is not None and not pending_file:
        return _decision(
            "repair",
            record,
            reason="The revision-bound repair contract could not be resolved.",
            objection="pending_repair_contract_file is missing or not an absolute file",
            repairs=["Restore the revision-bound repair control file and retry."],
            blocking_dimension=_dimension_for_attack(
                _attack_dimension_for_contract(pending)
            ),
        )

    group_results: list[dict[str, Any]] = []
    deep_results: list[dict[str, Any]] = []
    carried_warnings: list[dict[str, str]] = []
    termination_reason = ""
    for group, dimensions in ATTACK_GROUPS.items():
        role = "critic_raw_math" if group == "mathematical" else "critic_raw_research"
        group_payload = {
            **payload,
            "critic_phase": f"consolidated_{group}_review",
            "review_group": group,
            "attack_dimensions": list(dimensions),
            "skill_reference_files": skill_paths_for(role),
        }
        if pending_file:
            group_payload["previous_repair_contract_file"] = pending_file
        elif pending:
            group_payload["previous_repair_contract"] = pending
        result = _call_group_with_retries(
            role,
            group_payload,
            record,
            group=group,
            dimensions=dimensions,
        )
        if result.get("format_error"):
            if group == "research" and result.get("retrieval_error"):
                return _decision(
                    "reject_to_memory",
                    record,
                    reason=(
                        "The research critic could not complete its required "
                        "scholar retrieval after one bounded retry."
                    ),
                    objection="; ".join(result.get("schema_errors", [])),
                    blocking_dimension="evidence_grounding",
                )
            return _fallback_full_review(record, payload)
        normalized_dimensions: list[dict[str, Any]] = []
        for item in result.get("dimension_results", []):
            deep = dict(item)
            selected = str(deep.get("selected_dimension", ""))
            deep = _enforce_counterexample_substance(deep, selected)
            normalized_dimensions.append(deep)
            deep_results.append(deep)
            carried_warnings.extend(_warnings(deep.get("warnings_to_carry")))
        group_results.append({**result, "dimension_results": normalized_dimensions})
        if group == "mathematical" and any(
            item.get("verdict") == "reject_needed"
            for item in normalized_dimensions
        ):
            termination_reason = "decisive_mathematical_rejection"
            break

    completed_dimensions = list(
        dict.fromkeys(
            str(item.get("selected_dimension", ""))
            for item in deep_results
            if str(item.get("selected_dimension", ""))
        )
    )
    skipped_dimensions = [
        dimension
        for dimension in ATTACK_DIMENSIONS
        if dimension not in completed_dimensions
    ]

    all_blockers = [
        item
        for item in deep_results
        if str(item.get("verdict", "")) != "survives_deep_attack"
    ]
    advisory_findings: list[dict[str, Any]] = []
    blockers = all_blockers
    if gate_mode == "benchmark_recovery":
        advisory_findings = [
            item
            for item in all_blockers
            if str(item.get("selected_dimension", "")) == "novelty_value"
        ]
        blockers = [item for item in all_blockers if item not in advisory_findings]
        carried_warnings.extend(
            {
                "kind": "benchmark_recovery_novelty_advisory",
                "dimension": "novelty_source_coverage",
                "warning": str(
                    item.get("failed_inequality_or_test")
                    or item.get("failed_step")
                    or item.get("verdict")
                ),
            }
            for item in advisory_findings
        )
    if blockers:
        action = (
            "reject_to_memory"
            if any(item.get("verdict") == "reject_needed" for item in blockers)
            else "repair"
        )
        repairs = [
            str(item.get("minimal_repair", "")).strip()
            for item in blockers
            if str(item.get("minimal_repair", "")).strip()
        ]
        first = blockers[0]
        selected = str(first.get("selected_dimension", "correctness"))
        objection = str(
            first.get("failed_inequality_or_test")
            or first.get("failed_step")
            or first.get("verdict")
        )
        result = _decision(
            action,
            record,
            reason=(
                "Raw seed failed consolidated review in: "
                + ", ".join(
                    str(item.get("selected_dimension", "")) for item in blockers
                )
                + "."
            ),
            objection=objection,
            repairs=repairs or ["Repair every failed consolidated raw-seed audit."],
            blocking_dimension=_dimension_for_attack(selected),
        )
        result["blocking_dimensions"] = [
            _dimension_for_attack(str(item.get("selected_dimension", "")))
            for item in blockers
        ]
        result["blocking_findings"] = [
            {
                "kind": "raw_seed_consolidated_attack",
                "dimension": _dimension_for_attack(
                    str(item.get("selected_dimension", ""))
                ),
                "finding": str(
                    item.get("failed_inequality_or_test")
                    or item.get("failed_step")
                    or item.get("verdict")
                ),
                "minimal_repair": str(item.get("minimal_repair", "")),
            }
            for item in blockers
        ]
        result["promote_blockers"] = [
            str(item["finding"]) for item in result["blocking_findings"]
        ]
    else:
        novelty_advisory = bool(advisory_findings)
        result = _decision(
            "promote",
            record,
            reason=(
                "The raw seed passed benchmark-recovery correctness, "
                "counterexample, and readiness gates; novelty findings are advisory."
                if novelty_advisory
                else "The raw seed survived both consolidated review groups."
            ),
            objection=(
                "Global novelty is not required for recovery of a frozen known result."
                if novelty_advisory
                else "No blocking correctness, counterexample, novelty/value, or "
                "readiness objection remains."
            ),
            promote_rationale=(
                "Mathematical validity and mechanism-stage readiness survived; "
                "novelty/value remains recorded as a non-blocking advisory."
                if novelty_advisory
                else "All four dimensions survived concrete attacks."
            ),
        )
        if novelty_advisory:
            result["required_evidence_to_promote"] = [
                "A concrete first-step proof audit.",
                "A named toy or boundary falsification test.",
                "A mechanism-ready handoff grounded in the frozen source pack.",
            ]
    result["warnings_to_carry"] = carried_warnings
    result["math_review"] = {
        "review_protocol": "grouped",
        "raw_seed_gate_mode": gate_mode,
        "completed_attack_dimensions": completed_dimensions,
        "skipped_attack_dimensions": skipped_dimensions,
        "termination_reason": termination_reason,
        "review_groups": group_results,
    }
    return result


def _project_dry_run_gate(
    decision: dict[str, Any],
    record: dict[str, Any],
    *,
    gate_mode: str,
) -> dict[str, Any]:
    if gate_mode != "benchmark_recovery":
        return decision
    blocking_dimensions = {
        str(item) for item in decision.get("blocking_dimensions", []) if str(item)
    }
    if not blocking_dimensions or blocking_dimensions != {"novelty_source_coverage"}:
        return decision
    promoted = _decision(
        "promote",
        record,
        reason=(
            "The dry-run seed passed the benchmark-recovery gate; deterministic "
            "novelty findings are advisory."
        ),
        objection="Global novelty is not required for recovery of a frozen known result.",
        promote_rationale="The dry-run seed may proceed to mechanism-stage wiring checks.",
    )
    promoted["warnings_to_carry"] = [
        {
            "kind": "benchmark_recovery_novelty_advisory",
            "dimension": "novelty_source_coverage",
            "warning": str(decision.get("strongest_objection", "")),
        }
    ]
    return promoted


def _legacy_adaptive_review(
    record: dict[str, Any],
    payload: dict[str, Any],
    *,
    record_file: str | pathlib.Path | None,
) -> dict[str, Any]:
    pending = _pending_repair_contract(record)
    pending_file = _pending_repair_contract_file(record) if record_file else ""
    carried_warnings: list[dict[str, str]] = []
    if pending:
        if record_file is not None and not pending_file:
            return _decision(
                "repair",
                record,
                reason="The revision-bound repair contract could not be resolved.",
                objection="pending_repair_contract_file is missing or not an absolute file",
                repairs=["Restore the revision-bound repair control file and retry."],
                blocking_dimension=_dimension_for_attack(_attack_dimension_for_contract(pending)),
            )
        check_payload = {
            **payload,
            "critic_phase": "repair_contract_check",
            "selected_dimension": _attack_dimension_for_contract(pending),
            "skill_reference_files": skill_paths_for("critic_repair_contract_check"),
            **(
                {"repair_contract_to_verify_file": pending_file}
                if pending_file
                else {"repair_contract_to_verify": pending}
            ),
        }
        checked = _call_with_retries(
            "critic_repair_contract_check",
            check_payload,
            record,
            schema="deep",
        )
        if checked.get("format_error"):
            return _fallback_full_review(record, payload)
        if str(checked.get("verdict", "")) != "survives_deep_attack":
            return _decision_from_deep(record, checked)
        carried_warnings.extend(_warnings(checked.get("warnings_to_carry")))

    remaining = list(ATTACK_DIMENSIONS)
    completed: list[str] = []
    triage_results: list[dict[str, Any]] = []
    deep_results: list[dict[str, Any]] = []
    while remaining:
        triage_payload = {
            **payload,
            "critic_phase": "math_triage",
            "candidate_attack_dimensions": remaining,
            "completed_attack_dimensions": completed,
            "previous_deep_attacks": deep_results,
            "skill_reference_files": skill_paths_for("critic_raw_seed"),
        }
        triage = _call_with_retries(
            "critic_triage",
            triage_payload,
            record,
            schema="triage",
            candidates=remaining,
        )
        if triage.get("format_error"):
            return _fallback_full_review(record, payload)
        selected = str(triage["selected_dimension"])
        selected_skill = ATTACK_SKILL_BY_DIMENSION[selected]
        selected_skill_file = critic_skill_path(selected)
        if pathlib.Path(selected_skill_file).name != selected_skill:
            raise RuntimeError(f"raw critic skill manifest is invalid for {selected!r}")
        literature_skill_file = next(
            path
            for path in skill_paths_for("critic_deep_attack")
            if pathlib.Path(path).name == "literature_web_search.md"
        )
        deep_payload = {
            **payload,
            "critic_phase": "math_deep_attack",
            "triage_result": triage,
            "selected_dimension": selected,
            "selected_attack_skill": selected_skill,
            "candidate_attack_dimensions": remaining,
            "completed_attack_dimensions": completed,
            "previous_deep_attacks": deep_results,
            "skill_reference_files": [literature_skill_file, selected_skill_file],
        }
        deep = _call_with_retries(
            "critic_deep_attack",
            deep_payload,
            record,
            schema="deep",
        )
        if deep.get("format_error"):
            return _fallback_full_review(record, payload)
        deep = _enforce_counterexample_substance(deep, selected)
        triage_results.append(triage)
        deep_results.append(deep)
        carried_warnings.extend(_warnings(deep.get("warnings_to_carry")))
        if str(deep.get("verdict", "")) != "survives_deep_attack":
            decision = _decision_from_deep(record, deep)
            decision["triage_result"] = triage
            decision["deep_attack"] = deep
            return decision
        completed.append(selected)
        remaining.remove(selected)

    result = _decision(
        "promote",
        record,
        reason="The raw seed survived all four independent mathematical attacks.",
        objection="No blocking correctness, counterexample, novelty/value, or readiness objection remains.",
        promote_rationale="All adaptive deep attacks survived with concrete evidence.",
    )
    result["warnings_to_carry"] = carried_warnings
    result["math_review"] = {
        "completed_attack_dimensions": completed,
        "triage_results": triage_results,
        "deep_attacks": deep_results,
    }
    return result


def raw_seed_contract_errors(record: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for field in ("id", "raw_conjecture"):
        if not _has_value(record.get(field)):
            errors.append(f"raw_seed.{field} is required")
    boundary = record.get("source_boundary")
    if not isinstance(boundary, dict):
        errors.append("raw_seed.source_boundary must be an object")
    else:
        for field in ("closest_results", "minimal_delta", "unsolved_reason", "risks"):
            value = boundary.get(field)
            if field in {"closest_results", "risks"}:
                if not isinstance(value, list):
                    errors.append(f"raw_seed.source_boundary.{field} must be an array")
            elif not _has_value(value):
                errors.append(f"raw_seed.source_boundary.{field} is required")
    readiness = record.get("readiness")
    if not isinstance(readiness, dict):
        errors.append("raw_seed.readiness must be an object")
    else:
        if not _has_value(readiness.get("route_type")):
            errors.append("raw_seed.readiness.route_type is required")
        claim = readiness.get("claim_shape")
        if not isinstance(claim, dict):
            errors.append("raw_seed.readiness.claim_shape must be an object")
        else:
            for field in ("central_object", "controlled_quantity", "assumption_to_conclusion"):
                if not _has_value(claim.get(field)):
                    errors.append(f"raw_seed.readiness.claim_shape.{field} is required")
            assumptions = claim.get("assumptions")
            if not isinstance(assumptions, list):
                errors.append(
                    "raw_seed.readiness.claim_shape.assumptions must be an array"
                )
            elif any(
                not isinstance(item, dict)
                or not _has_value(item.get("id"))
                or not _has_value(item.get("statement"))
                for item in assumptions
            ):
                errors.append(
                    "raw_seed.readiness.claim_shape assumptions require id and statement"
                )
            elif len({str(item["id"]).strip() for item in assumptions}) != len(
                assumptions
            ):
                errors.append(
                    "raw_seed.readiness.claim_shape assumption IDs must be unique"
                )
        attack = readiness.get("attack_surface")
        if not isinstance(attack, dict):
            errors.append("raw_seed.readiness.attack_surface must be an object")
        else:
            for field in ("bottleneck", "toy_case"):
                if not _has_value(attack.get(field)):
                    errors.append(f"raw_seed.readiness.attack_surface.{field} is required")
            tests = attack.get("failure_tests")
            if not isinstance(tests, list) or len([item for item in tests if _has_value(item)]) < 2:
                errors.append("raw_seed.readiness.attack_surface.failure_tests requires at least two tests")
    return errors


def _dry_run_review(
    record: dict[str, Any],
    chunks: list[dict[str, Any]],
    overlap_threshold: float,
) -> dict[str, Any]:
    report = gate_seed(record, chunks, overlap_threshold)
    repair_count = _repair_count(record)
    if report.get("status") != "pass":
        reasons = {str(item) for item in report.get("rejection_reasons", [])}
        soft = reasons and reasons <= {
            "missing_source_boundary_closest_results",
            "missing_clear_source_boundary_delta",
            "high_local_overlap_without_strong_delta",
        }
        if soft and repair_count == 0:
            return _decision(
                "repair",
                record,
                reason="Raw seed is mathematically shaped, but its source contrast is provisional.",
                objection=next(iter(reasons)),
                repairs=[
                    "Sharpen source_boundary.minimal_delta without changing the mathematical direction.",
                    "Record the unresolved closest-result risk explicitly.",
                ],
                blocking_dimension="novelty_source_coverage",
            )
        if soft:
            return _decision(
                "promote",
                record,
                reason="Raw seed is direction-ready after its source-risk repair.",
                objection="Novelty remains a recorded downstream audit risk.",
                promote_rationale="The repaired seed has a concrete claim shape and attack surface.",
            )
        decision = _decision(
            "reject_to_memory",
            record,
            reason="Raw seed failed deterministic novelty pressure.",
            objection="; ".join(sorted(reasons)) or "source coverage blocks the direction",
            blocking_dimension="novelty_source_coverage",
        )
        decision["promote_blockers"] = sorted(reasons)
        return decision
    if repair_count == 0:
        return _decision(
            "repair",
            record,
            reason="Dry-run adversarial review requires one explicit source-boundary repair.",
            objection="The closest-result contrast must survive a repair cycle before promotion.",
            repairs=[
                "Clarify why the local direction is not covered by the closest result.",
                "State the operational novelty boundary and strongest falsification test.",
            ],
            blocking_dimension="novelty_source_coverage",
        )
    return _decision(
        "promote",
        record,
        reason="Repaired raw seed passed deterministic novelty and readiness pressure.",
        objection="No blocking dry-run objection remains.",
        promote_rationale="The seed is ready for target capability planning.",
    )


def _base_payload(
    record: dict[str, Any],
    *,
    source_pack: dict[str, Any],
    chunks: list[dict[str, Any]],
    memory_context: list[dict[str, Any]],
    overlap_threshold: float,
    contract_decision: dict[str, Any],
    memory_files: dict[str, Any] | None,
    source_pack_path: str | pathlib.Path | None,
    record_file: str | pathlib.Path | None,
    contract_decision_file: str | pathlib.Path | None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "stage": STAGE,
        "record_id": str(record.get("id", "")),
        "source_document_count": len(source_pack.get("documents", [])),
        "source_chunk_count": len(chunks),
        "memory_context_count": len(memory_context),
        "overlap_threshold": overlap_threshold,
        "memory_files": {
            str(key): str(pathlib.Path(str(value)).resolve())
            for key, value in (memory_files or {}).items()
            if value
        },
        "memory_prompt_files": memory_prompt_paths() if memory_files else {},
    }
    if source_pack_path is None or record_file is None or contract_decision_file is None:
        raise ValueError("raw critic payload requires absolute artifact paths")
    payload["source_pack_file"] = str(pathlib.Path(source_pack_path).resolve())
    payload["record_reference"] = {
        "id": str(record.get("id", "")),
        "record_file": str(pathlib.Path(record_file).resolve()),
        "revision_hash": canonical_hash(record),
    }
    payload["contract_decision_file"] = str(pathlib.Path(contract_decision_file).resolve())
    return payload


def _call_group_with_retries(
    role: str,
    payload: dict[str, Any],
    record: dict[str, Any],
    *,
    group: str,
    dimensions: tuple[str, ...],
) -> dict[str, Any]:
    prompt = load_role_prompt(role)
    errors: list[str] = []
    last: Any = None
    retrieval_error = False
    retrieval_retries = 0
    format_retries = 0
    max_calls = 1 + _MAX_RETRIEVAL_RETRIES + _MAX_FORMAT_RETRIES
    for attempt in range(1, max_calls + 1):
        call_payload = {**payload, "attempt": attempt}
        if errors:
            retry_key = "retrieval_retry" if retrieval_error else "format_retry"
            call_payload[retry_key] = {
                (
                    "retrieval_errors" if retrieval_error else "schema_errors"
                ): errors,
                "instruction": (
                    "Repeat the required ReaScholar search and include a complete "
                    "_retrieval report without changing the mathematical judgment."
                    if retrieval_error
                    else "Keep every mathematical judgment fixed and return exactly "
                    "one corrected JSON object."
                ),
            }
        try:
            result = call_llm(
                prompt,
                call_payload,
                system_prompt=(
                    f"You are the consolidated raw-seed {group} critic. "
                    "Return valid JSON only."
                ),
                role_key=(
                    role
                    if role == "critic_raw_research" or attempt == 1
                    else "format_repair"
                ),
            )
        except (LLMCallError, CodexCallCancelled):
            raise
        except RetrievalPolicyError as exc:
            retrieval_error = True
            errors = [f"required scholar retrieval failed: {exc}"]
            last = None
            if retrieval_retries >= _MAX_RETRIEVAL_RETRIES:
                break
            retrieval_retries += 1
            continue
        except Exception:
            raise
        last = result
        retrieval_error = False
        errors = _group_schema_errors(
            result,
            record=record,
            group=group,
            dimensions=dimensions,
        )
        if not errors:
            return result
        if format_retries >= _MAX_FORMAT_RETRIES:
            break
        format_retries += 1
    return {
        "format_error": True,
        "retrieval_error": retrieval_error,
        "schema_errors": errors,
        "last_result": last,
    }


def _call_with_retries(
    role: str,
    payload: dict[str, Any],
    record: dict[str, Any],
    *,
    schema: str,
    candidates: list[str] | None = None,
) -> dict[str, Any]:
    prompt = load_role_prompt(role)
    errors: list[str] = []
    last: Any = None
    for attempt in range(1, _MAX_FORMAT_RETRIES + 2):
        call_payload = {**payload, "attempt": attempt}
        if errors:
            call_payload["format_retry"] = {
                "schema_errors": errors,
                "instruction": "Keep the mathematical judgment fixed and return exactly one corrected JSON object.",
            }
        try:
            result = call_llm(
                prompt,
                call_payload,
                system_prompt=f"You are the multi-mechanism raw-seed {role} critic. Return valid JSON only.",
                role_key=role if attempt == 1 else "format_repair",
            )
        except (LLMCallError, CodexCallCancelled):
            raise
        except Exception as exc:
            errors = [f"LLM call failed: {type(exc).__name__}: {exc}"]
            last = None
            continue
        last = result
        errors = (
            _triage_schema_errors(result, candidates or list(ATTACK_DIMENSIONS))
            if schema == "triage"
            else _deep_schema_errors(result)
        )
        if not errors:
            return result
    return {"format_error": True, "schema_errors": errors, "last_result": last}


def _fallback_full_review(record: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    full_payload = {
        **payload,
        "critic_phase": "full_raw_seed_fallback",
        "skill_reference_files": skill_paths_for("critic_raw_seed"),
    }
    prompt = load_role_prompt("critic_raw_seed")
    errors: list[str] = []
    last: Any = None
    for attempt in range(1, _MAX_FORMAT_RETRIES + 2):
        call_payload = {**full_payload, "attempt": attempt}
        if errors:
            call_payload["format_retry"] = {"schema_errors": errors}
        try:
            result = call_llm(
                prompt,
                call_payload,
                system_prompt="You are the complete raw-seed mathematical critic. Return valid JSON only.",
                role_key="critic_raw_seed" if attempt == 1 else "format_repair",
            )
        except (LLMCallError, CodexCallCancelled):
            raise
        except Exception as exc:
            errors = [f"LLM call failed: {type(exc).__name__}: {exc}"]
            continue
        last = result
        errors = _full_schema_errors(result, record)
        if not errors:
            return _normalize_full_decision(result, record)
    return _decision(
        "reject_to_memory",
        record,
        reason="Raw critic output remained invalid after format retries.",
        objection="; ".join(errors) or f"invalid critic output: {last!r}",
        blocking_dimension="evidence_grounding",
    )


def _triage_schema_errors(result: Any, candidates: list[str]) -> list[str]:
    if not isinstance(result, dict):
        return ["response must be an object"]
    errors: list[str] = []
    selected = str(result.get("selected_dimension", ""))
    if selected not in candidates:
        errors.append("selected_dimension must be one of candidate_attack_dimensions")
    expected = ATTACK_SKILL_BY_DIMENSION.get(selected, "")
    if str(result.get("deep_critic_to_call", "")) != expected:
        errors.append("deep_critic_to_call does not match selected_dimension")
    for field in ("attack_hypothesis", "why_this_is_the_best_attack"):
        if not _has_value(result.get(field)):
            errors.append(f"{field} is required")
    why_not = result.get("why_not_the_other_dimensions")
    if not isinstance(why_not, dict):
        errors.append("why_not_the_other_dimensions must be an object")
    elif any(not _has_value(why_not.get(item)) for item in candidates):
        errors.append("why_not_the_other_dimensions must cover every candidate")
    if str(result.get("confidence", "")) not in {"low", "medium", "high"}:
        errors.append("confidence is invalid")
    return errors


def _group_schema_errors(
    result: Any,
    *,
    record: dict[str, Any],
    group: str,
    dimensions: tuple[str, ...],
) -> list[str]:
    if not isinstance(result, dict):
        return ["response must be an object"]
    errors: list[str] = []
    if str(result.get("stage", "")) != STAGE:
        errors.append("stage must be raw_seed")
    if str(result.get("record_id", "")) != str(record.get("id", "")):
        errors.append("record_id does not match")
    if str(result.get("review_group", "")) != group:
        errors.append(f"review_group must be {group}")
    raw_items = result.get("dimension_results")
    if not isinstance(raw_items, list):
        return [*errors, "dimension_results must be an array"]
    actual = [
        str(item.get("selected_dimension", ""))
        for item in raw_items
        if isinstance(item, dict)
    ]
    if actual != list(dimensions):
        errors.append(
            "dimension_results must contain the requested dimensions in order"
        )
    for index, item in enumerate(raw_items):
        item_errors = _deep_schema_errors(item)
        errors.extend(f"dimension_results[{index}]: {error}" for error in item_errors)
    return errors


def _deep_schema_errors(result: Any) -> list[str]:
    if not isinstance(result, dict):
        return ["response must be an object"]
    errors: list[str] = []
    if str(result.get("selected_dimension", "")) not in ATTACK_DIMENSIONS:
        errors.append("selected_dimension is invalid")
    verdict = str(result.get("verdict", ""))
    if verdict not in DEEP_VERDICTS:
        errors.append("verdict is invalid")
    for field in ("attack_attempt", "failed_step", "failed_inequality_or_test", "minimal_repair"):
        if field not in result:
            errors.append(f"{field} is required")
    if str(result.get("confidence", "")) not in {"low", "medium", "high"}:
        errors.append("confidence is invalid")
    if not isinstance(result.get("warnings_to_carry", []), list):
        errors.append("warnings_to_carry must be an array")
    return errors


def _full_schema_errors(result: Any, record: dict[str, Any]) -> list[str]:
    if not isinstance(result, dict):
        return ["response must be an object"]
    errors: list[str] = []
    if str(result.get("decision", "")) not in {"repair", "reject_to_memory", "promote"}:
        errors.append("decision is invalid")
    if str(result.get("stage", STAGE)) != STAGE:
        errors.append("stage must be raw_seed")
    if str(result.get("record_id", record.get("id", ""))) != str(record.get("id", "")):
        errors.append("record_id does not match")
    for field in (
        "correctness_review",
        "counterexample_review",
        "duplicate_review",
        "value_review",
        "next_stage_readiness_review",
    ):
        if not isinstance(result.get(field), dict):
            errors.append(f"{field} must be an object")
    if not isinstance(result.get("blocking_findings"), list):
        errors.append("blocking_findings must be an array")
    if not isinstance(result.get("warnings_to_carry"), list):
        errors.append("warnings_to_carry must be an array")
    for field in ("decision_reason", "strongest_objection"):
        if not _has_value(result.get(field)):
            errors.append(f"{field} is required")
    return errors


def _normalize_full_decision(result: dict[str, Any], record: dict[str, Any]) -> dict[str, Any]:
    blockers: list[str] = []
    repairs = _strings(result.get("repair_instructions"))
    correctness = result.get("correctness_review", {})
    if correctness.get("verdict") != "proof_survives_local_audit":
        blockers.append("correctness audit did not pass")
        repairs.extend(_strings(correctness.get("minimal_repair")))
    counterexample = result.get("counterexample_review", {})
    if counterexample.get("outcome") != "survives_named_tests":
        blockers.append("counterexample audit did not survive")
        repairs.extend(_strings(counterexample.get("minimal_repair")))
    duplicate = result.get("duplicate_review", {})
    if duplicate.get("relation") == "duplicate":
        blockers.append("closest source duplicates the seed")
    value = result.get("value_review", {})
    if value.get("verdict") in {"bookkeeping_only", "duplicate_risk_blocks"}:
        blockers.append("research value audit blocks promotion")
    readiness = result.get("next_stage_readiness_review", {})
    if readiness.get("verdict") != "ready_for_next_stage":
        blockers.append("mechanism-stage readiness audit blocks promotion")
        repairs.extend(_strings(readiness.get("minimal_repair")))

    requested = str(result.get("decision", "repair"))
    if requested == "promote" and blockers:
        requested = "repair"
    decision = _decision(
        requested,
        record,
        reason=str(result.get("decision_reason", "")),
        objection=str(result.get("strongest_objection", "")),
        repairs=repairs or blockers,
        blocking_dimension="correctness_obligation" if blockers else "",
        promote_rationale=str(result.get("promote_rationale", "")),
    )
    decision["blocking_findings"] = [
        item for item in result.get("blocking_findings", []) if isinstance(item, dict)
    ]
    decision["warnings_to_carry"] = _warnings(result.get("warnings_to_carry"))
    decision["promote_blockers"] = blockers
    decision["math_review"] = {
        key: result.get(key, {})
        for key in (
            "correctness_review",
            "counterexample_review",
            "duplicate_review",
            "value_review",
            "next_stage_readiness_review",
        )
    }
    return decision


def _decision_from_deep(record: dict[str, Any], deep: dict[str, Any]) -> dict[str, Any]:
    verdict = str(deep.get("verdict", "audit_incomplete"))
    action = "reject_to_memory" if verdict == "reject_needed" else "repair"
    selected = str(deep.get("selected_dimension", "correctness"))
    repair = str(deep.get("minimal_repair", "")).strip()
    decision = _decision(
        action,
        record,
        reason=f"Raw seed failed the selected {selected} deep attack.",
        objection=str(deep.get("failed_inequality_or_test") or deep.get("failed_step") or verdict),
        repairs=[repair] if repair else [f"Repair the failed {selected} attack."],
        blocking_dimension=_dimension_for_attack(selected),
    )
    decision["warnings_to_carry"] = _warnings(deep.get("warnings_to_carry"))
    return decision


def _decision(
    action: str,
    record: dict[str, Any],
    *,
    reason: str,
    objection: str,
    repairs: list[str] | None = None,
    blocking_dimension: str = "",
    promote_rationale: str = "",
) -> dict[str, Any]:
    repair_list = _strings(repairs or [])
    blocking_dimensions = [blocking_dimension] if blocking_dimension else []
    return {
        "decision": action,
        "stage": STAGE,
        "record_id": str(record.get("id", "")),
        "target_stage": "",
        "repair_instructions": repair_list,
        "decision_reason": reason,
        "strongest_objection": objection,
        "objection_type": "non_blocking" if action == "promote" else "mathematical_blocker",
        "what_would_falsify_this": "A concrete source comparison or toy calculation reverses the critic's stated objection.",
        "required_evidence_to_promote": [
            "A concrete first-step proof audit.",
            "A named toy or boundary falsification test.",
            "A closest-source theorem-shape comparison.",
            "A non-routine value remainder and mechanism-ready handoff.",
        ],
        "blocking_findings": (
            [
                {
                    "kind": "raw_seed_deep_attack",
                    "dimension": blocking_dimension,
                    "finding": objection,
                    "minimal_repair": repair_list[0] if repair_list else "",
                }
            ]
            if blocking_dimension
            else []
        ),
        "warnings_to_carry": [],
        "promote_rationale": promote_rationale,
        "promote_blockers": [objection] if blocking_dimension else [],
        "blocking_dimensions": blocking_dimensions,
        "proof_feasibility": "not_applicable",
        "memory_items": [],
        "next_action_summary": action,
    }


def _enforce_counterexample_substance(
    deep: dict[str, Any], selected: str
) -> dict[str, Any]:
    if selected != "counterexamples" or deep.get("verdict") != "survives_deep_attack":
        return deep
    text = " ".join(
        str(deep.get(field, "")).lower()
        for field in ("attack_attempt", "failed_step", "failed_inequality_or_test", "minimal_repair")
    )
    missing: list[str] = []
    if len(text) < 220 or not any(marker in text for marker in _COUNTEREXAMPLE_INSTANCE_MARKERS):
        missing.append("a specified toy or boundary instance")
    if not any(marker in text for marker in _COUNTEREXAMPLE_ASSUMPTION_MARKERS):
        missing.append("an assumption check")
    if not any(marker in text for marker in _COUNTEREXAMPLE_TARGET_MARKERS):
        missing.append("the tested target")
    if not any(marker in text for marker in _COUNTEREXAMPLE_CALCULATION_MARKERS):
        missing.append("a computed observable")
    if not missing:
        return deep
    out = dict(deep)
    out["verdict"] = "audit_incomplete"
    out["failed_inequality_or_test"] = "Counterexample audit lacks " + ", ".join(missing) + "."
    out["minimal_repair"] = (
        "Run one explicit toy or boundary calculation, verify its assumptions, and compute the target observable."
    )
    return out


def _pending_repair_contract(record: dict[str, Any]) -> dict[str, Any]:
    metadata = record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
    notes = metadata.get("multi_agent_repair_notes", [])
    if not isinstance(notes, list):
        return {}
    for note in reversed(notes):
        if not isinstance(note, dict) or note.get("stage") != STAGE:
            continue
        summary = note.get("repair_contract_summary")
        summary = summary if isinstance(summary, dict) else {}
        return {
            "stage": STAGE,
            "instructions": _strings(note.get("instructions")),
            "blocking_dimensions": _strings(summary.get("blocking_dimensions")),
            "strongest_objection": str(summary.get("strongest_objection", "")),
            "blocking_findings": [
                item for item in note.get("blocking_findings", []) if isinstance(item, dict)
            ],
        }
    return {}


def _pending_repair_contract_file(record: dict[str, Any]) -> str:
    metadata = record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
    value = str(metadata.get("pending_repair_contract_file", "")).strip()
    if not value:
        return ""
    path = pathlib.Path(value)
    return str(path.resolve()) if path.is_absolute() and path.is_file() else ""


def _attack_dimension_for_contract(contract: dict[str, Any]) -> str:
    text = json.dumps(contract, ensure_ascii=False).lower()
    if any(marker in text for marker in ("counterexample", "falsif", "stress")):
        return "counterexamples"
    if any(marker in text for marker in ("duplicate", "novel", "source", "value", "routine")):
        return "novelty_value"
    if any(marker in text for marker in ("readiness", "handoff", "attack surface")):
        return "readiness"
    return "correctness"


def _dimension_for_attack(value: str) -> str:
    return {
        "correctness": "correctness_obligation",
        "counterexamples": "counterexample_pressure",
        "novelty_value": "novelty_source_coverage",
        "readiness": "attack_surface_readiness",
    }.get(value, "correctness_obligation")


def _repair_count(record: dict[str, Any]) -> int:
    metadata = record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
    notes = metadata.get("multi_agent_repair_notes", [])
    if isinstance(notes, list):
        return sum(
            1
            for note in notes
            if isinstance(note, dict) and note.get("stage") == STAGE
        )
    stages = metadata.get("_multi_agent_repaired_stages", [])
    return 1 if isinstance(stages, list) and STAGE in stages else 0


def _warnings(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    result: list[dict[str, str]] = []
    for item in value:
        if isinstance(item, dict):
            result.append(
                {
                    "kind": str(item.get("kind", "critic_warning")),
                    "dimension": str(item.get("dimension", "")),
                    "warning": str(item.get("warning", item.get("finding", ""))),
                }
            )
        elif _has_value(item):
            result.append({"kind": "critic_warning", "dimension": "", "warning": str(item)})
    return result


def _strings(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if _has_value(item)]
    return [str(value)] if _has_value(value) else []


def _has_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict, tuple, set)):
        return bool(value)
    return True
