"""Project an accepted joint candidate directly to a semi-open problem."""

from __future__ import annotations

import copy
import hashlib
import json
import re
from typing import Any

DIRECT_SOP_SCHEMA_VERSION = "semi_open_problem/v9"
DIRECT_SOP_PROJECTION_VERSION = "direct_joint_candidate/v1"

_FORBIDDEN_KEYS = {
    "citation_receipts",
    "evidence",
    "evidence_ledger",
    "evidence_receipt",
    "evidence_receipts",
    "evidence_refs",
    "paper_receipt",
    "paper_receipts",
    "provenance",
    "provenance_refs",
    "source_evidence_refs",
    "source_refs",
}


class DirectSOPError(ValueError):
    """A candidate-local deterministic direct-SOP construction failure."""

    def __init__(self, message: str, *, candidate_id: str = "") -> None:
        super().__init__(message)
        self.candidate_id = candidate_id


def strip_evidence_provenance(value: Any) -> Any:
    """Remove legacy evidence, receipt, and field-level provenance payloads."""
    if isinstance(value, dict):
        return {
            str(key): strip_evidence_provenance(item)
            for key, item in value.items()
            if str(key) not in _FORBIDDEN_KEYS
            and "provenance" not in str(key).lower()
            and "receipt" not in str(key).lower()
        }
    if isinstance(value, list):
        return [strip_evidence_provenance(item) for item in value]
    return copy.deepcopy(value)


def build_direct_sop(
    candidate: dict[str, Any],
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
    coverage_assessment: dict[str, Any],
    joint_mechanisms: list[dict[str, Any]],
    final_challenge: dict[str, Any],
) -> dict[str, Any]:
    """Build the authoritative v9 SOP without compatibility artifacts."""
    candidate_id = str(candidate.get("id", "")).strip()
    try:
        frontier = _mapping(candidate.get("frontier"))
        cores = [
            item
            for item in frontier.get("unresolved_cores", [])
            if isinstance(item, dict)
        ]
        if not 1 <= len(cores) <= 3:
            raise ValueError("direct SOP requires one to three unresolved cores")

        base_assumption_ids = _unique_strings(frontier.get("base_assumption_ids"))
        anchor_assumptions = {
            str(item.get("id", "")): item
            for item in anchor.get("assumption_boundary", [])
            if isinstance(item, dict) and str(item.get("id", "")).strip()
        }
        missing_assumptions = [
            item_id for item_id in base_assumption_ids if item_id not in anchor_assumptions
        ]
        if missing_assumptions:
            raise ValueError(
                "candidate uses assumptions absent from the target anchor: "
                + ", ".join(missing_assumptions)
            )
        assumptions = [
            strip_evidence_provenance(anchor_assumptions[item_id])
            for item_id in base_assumption_ids
        ]

        selected_ids = _unique_strings(
            coverage_assessment.get("selected_mechanism_ids")
        )
        mechanisms_by_id = {
            str(item.get("id", "")): item
            for item in joint_mechanisms
            if isinstance(item, dict)
        }
        missing_mechanisms = [
            item_id for item_id in selected_ids if item_id not in mechanisms_by_id
        ]
        if missing_mechanisms:
            raise ValueError(
                "coverage-selected mechanism lineage is incomplete: "
                + ", ".join(missing_mechanisms)
            )
        selected_mechanisms = [mechanisms_by_id[item_id] for item_id in selected_ids]

        formal_context = strip_evidence_provenance(frontier.get("formal_context", {}))
        if isinstance(formal_context, dict):
            formal_context["assumptions"] = []
        open_obligations = [
            _direct_core(core, index=index)
            for index, core in enumerate(cores, start=1)
        ]
        progress_certificates = [
            str(item.get("smallest_progress_certificate", "")).strip()
            for item in open_obligations
            if str(item.get("smallest_progress_certificate", "")).strip()
        ]
        expected_bottlenecks = [
            str(item.get("statement", "")).strip()
            for item in open_obligations
            if str(item.get("statement", "")).strip()
        ]
        definitions = [
            strip_evidence_provenance(item)
            for item in _mapping(formal_context).get("definitions", [])
            if isinstance(item, dict)
        ]

        task = {
            "id": f"sop::{candidate_id}",
            "schema_version": DIRECT_SOP_SCHEMA_VERSION,
            "projection_version": DIRECT_SOP_PROJECTION_VERSION,
            "title": str(frontier.get("title", "")).strip(),
            "problem_type": "prove_or_refute",
            "raw_seed_reference": {
                "id": str(seed.get("id", "")),
                "revision_hash": _semantic_hash(seed),
            },
            "candidate_reference": _candidate_reference(candidate),
            "target_anchor_reference": {
                "id": str(anchor.get("id", "")),
                "anchor_hash": str(anchor.get("anchor_hash", "")),
            },
            "coverage_assessment_reference": {
                "id": str(coverage_assessment.get("id", "")),
                "assessment_hash": str(coverage_assessment.get("assessment_hash", "")),
                "decision": str(coverage_assessment.get("decision", "")),
            },
            "final_challenge_reference": {
                "id": str(final_challenge.get("id", "")),
                "challenge_hash": str(final_challenge.get("challenge_hash", "")),
                "decision": str(final_challenge.get("decision", "")),
            },
            "formal_context": formal_context,
            "theoremization": {
                "defined_objects": definitions,
                "assumptions": assumptions,
                "target_question": str(frontier.get("statement", "")).strip(),
            },
            "positive_target": strip_evidence_provenance(
                frontier.get("positive_target", {})
            ),
            "refutation_target": strip_evidence_provenance(
                frontier.get("refutation_target", {})
            ),
            "open_obligations": open_obligations,
            "scope_and_assumptions": {
                "scope": str(frontier.get("scope", "")).strip(),
                "base_assumption_ids": base_assumption_ids,
                "scope_constraints": strip_evidence_provenance(
                    frontier.get("scope_constraints", [])
                ),
                "forbidden_shortcuts": _unique_strings(
                    anchor.get("forbidden_trivializations")
                ),
            },
            "value_contract": {
                "positive_outcome_value": str(
                    frontier.get("value_if_proved", "")
                ).strip(),
                "negative_outcome_value": str(
                    frontier.get("value_if_refuted", "")
                ).strip(),
            },
            "difficulty_contract": {
                "target_band": "hard_frontier",
                "expected_bottleneck": " | ".join(expected_bottlenecks),
                "smallest_progress_certificate": " | ".join(
                    progress_certificates
                ),
                "nonroutine_obligation_count": len(open_obligations),
            },
            "supporting_joint_mechanisms": [
                _assisted_mechanism(item) for item in selected_mechanisms
            ],
            "validation_checks": _validation_checks(
                candidate, selected_mechanisms
            ),
            "status": "candidate",
            "validation_mode": "unreviewed",
            "acceptance_state": "unreviewed",
            "metadata": {
                "generation_pipeline": "multi_mechanism_process",
                "direct_projection": True,
            },
        }
        task["semi_open_revision_hash"] = direct_sop_revision_hash(task)
        errors = direct_sop_errors(
            task,
            candidate=candidate,
            seed=seed,
            anchor=anchor,
            coverage_assessment=coverage_assessment,
            joint_mechanisms=selected_mechanisms,
            final_challenge=final_challenge,
            require_probe=False,
        )
        if errors:
            raise ValueError("; ".join(errors))
        return task
    except DirectSOPError:
        raise
    except (KeyError, TypeError, ValueError) as exc:
        raise DirectSOPError(str(exc), candidate_id=candidate_id) from exc


def direct_sop_revision_hash(record: dict[str, Any]) -> str:
    payload = copy.deepcopy(record)
    payload.pop("semi_open_revision_hash", None)
    return _runtime_hash(payload)


def refresh_direct_sop_hash(record: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(record)
    out["semi_open_revision_hash"] = direct_sop_revision_hash(out)
    return out


def direct_sop_errors(
    record: dict[str, Any],
    *,
    candidate: dict[str, Any] | None = None,
    seed: dict[str, Any] | None = None,
    anchor: dict[str, Any] | None = None,
    coverage_assessment: dict[str, Any] | None = None,
    joint_mechanisms: list[dict[str, Any]] | None = None,
    final_challenge: dict[str, Any] | None = None,
    require_probe: bool = False,
) -> list[str]:
    """Validate a direct SOP and, when supplied, its exact accepted inputs."""
    errors: list[str] = []
    if not isinstance(record, dict):
        return ["direct SOP must be an object"]
    if record.get("schema_version") != DIRECT_SOP_SCHEMA_VERSION:
        errors.append(f"direct SOP schema_version must be {DIRECT_SOP_SCHEMA_VERSION}")
    if record.get("projection_version") != DIRECT_SOP_PROJECTION_VERSION:
        errors.append(
            f"direct SOP projection_version must be {DIRECT_SOP_PROJECTION_VERSION}"
        )
    for field in ("id", "title"):
        if not str(record.get(field, "")).strip():
            errors.append(f"direct SOP {field} is required")
    if record.get("problem_type") != "prove_or_refute":
        errors.append("direct SOP problem_type must be prove_or_refute")
    forbidden = _forbidden_paths(record)
    errors.extend(f"direct SOP contains forbidden legacy field {path}" for path in forbidden)

    theoremization = _mapping(record.get("theoremization"))
    if not str(theoremization.get("target_question", "")).strip():
        errors.append("direct SOP theoremization.target_question is required")
    if not isinstance(theoremization.get("defined_objects"), list):
        errors.append("direct SOP theoremization.defined_objects must be an array")
    if not isinstance(theoremization.get("assumptions"), list):
        errors.append("direct SOP theoremization.assumptions must be an array")
    for field in ("positive_target", "refutation_target", "formal_context"):
        if not isinstance(record.get(field), dict):
            errors.append(f"direct SOP {field} must be an object")

    cores = record.get("open_obligations")
    if not isinstance(cores, list) or not 1 <= len(cores) <= 3:
        errors.append("direct SOP open_obligations must contain one to three cores")
        cores = []
    seen_core_ids: set[str] = set()
    seen_source_core_ids: set[str] = set()
    for index, core in enumerate(cores):
        if not isinstance(core, dict):
            errors.append(f"direct SOP open_obligations[{index}] must be an object")
            continue
        for field in (
            "id",
            "source_core_id",
            "statement",
            "why_nonformal",
            "boundedness",
            "smallest_progress_certificate",
        ):
            if not str(core.get(field, "")).strip():
                errors.append(
                    f"direct SOP open_obligations[{index}].{field} is required"
                )
        if core.get("status") != "open":
            errors.append(f"direct SOP open_obligations[{index}].status must be open")
        core_id = str(core.get("id", ""))
        source_core_id = str(core.get("source_core_id", ""))
        if core_id in seen_core_ids:
            errors.append("direct SOP canonical core IDs must be unique")
        if source_core_id in seen_source_core_ids:
            errors.append("direct SOP source core IDs must be unique")
        seen_core_ids.add(core_id)
        seen_source_core_ids.add(source_core_id)

    checks = record.get("validation_checks")
    if not isinstance(checks, dict):
        errors.append("direct SOP validation_checks must be an object")
    else:
        for field in ("toy_checks", "counterexample_checks", "failed_attempts"):
            if not isinstance(checks.get(field), list):
                errors.append(f"direct SOP validation_checks.{field} must be an array")

    if record.get("semi_open_revision_hash") != direct_sop_revision_hash(record):
        errors.append("direct SOP semi_open_revision_hash is stale")

    if candidate is not None:
        expected_candidate_ref = _candidate_reference(candidate)
        if record.get("candidate_reference") != expected_candidate_ref:
            errors.append("direct SOP candidate reference is stale")
        frontier = _mapping(candidate.get("frontier"))
        if str(theoremization.get("target_question", "")) != str(
            frontier.get("statement", "")
        ):
            errors.append("direct SOP target question must match the candidate")
        candidate_source_ids = [
            str(item.get("id", ""))
            for item in frontier.get("unresolved_cores", [])
            if isinstance(item, dict)
        ]
        if [str(item.get("source_core_id", "")) for item in cores] != candidate_source_ids:
            errors.append("direct SOP unresolved cores do not map one-to-one to the candidate")
    if seed is not None and record.get("raw_seed_reference") != {
        "id": str(seed.get("id", "")),
        "revision_hash": _semantic_hash(seed),
    }:
        errors.append("direct SOP raw seed reference is stale")
    if anchor is not None:
        expected_anchor_ref = {
            "id": str(anchor.get("id", "")),
            "anchor_hash": str(anchor.get("anchor_hash", "")),
        }
        if record.get("target_anchor_reference") != expected_anchor_ref:
            errors.append("direct SOP target anchor reference is stale")
        if candidate is not None:
            ids = _unique_strings(
                _mapping(candidate.get("frontier")).get("base_assumption_ids")
            )
            anchor_by_id = {
                str(item.get("id", "")): strip_evidence_provenance(item)
                for item in anchor.get("assumption_boundary", [])
                if isinstance(item, dict)
            }
            expected_assumptions = [anchor_by_id[item_id] for item_id in ids if item_id in anchor_by_id]
            if theoremization.get("assumptions") != expected_assumptions:
                errors.append("direct SOP assumptions must be the candidate-selected anchor assumptions")
    if coverage_assessment is not None:
        expected_coverage_ref = {
            "id": str(coverage_assessment.get("id", "")),
            "assessment_hash": str(coverage_assessment.get("assessment_hash", "")),
            "decision": str(coverage_assessment.get("decision", "")),
        }
        if record.get("coverage_assessment_reference") != expected_coverage_ref:
            errors.append("direct SOP coverage assessment reference is stale")
        if coverage_assessment.get("status") != "current" or coverage_assessment.get(
            "decision"
        ) != "substantive_partial":
            errors.append("direct SOP requires current substantive partial support")
    if joint_mechanisms is not None and coverage_assessment is not None:
        expected_ids = _unique_strings(
            coverage_assessment.get("selected_mechanism_ids")
        )
        actual_ids = [
            str(item.get("id", ""))
            for item in record.get("supporting_joint_mechanisms", [])
            if isinstance(item, dict)
        ]
        if actual_ids != expected_ids:
            errors.append("direct SOP supporting mechanisms do not match coverage selection")
        by_id = {
            str(item.get("id", "")): item
            for item in joint_mechanisms
            if isinstance(item, dict)
        }
        for support in record.get("supporting_joint_mechanisms", []):
            if not isinstance(support, dict):
                continue
            mechanism = by_id.get(str(support.get("id", "")))
            normalized_support = copy.deepcopy(support)
            normalized_support.setdefault("depends_on_mechanism_ids", [])
            if mechanism is None or normalized_support != _assisted_mechanism(mechanism):
                errors.append("direct SOP supporting mechanism reference is stale")
                break
    if final_challenge is not None:
        expected_challenge_ref = {
            "id": str(final_challenge.get("id", "")),
            "challenge_hash": str(final_challenge.get("challenge_hash", "")),
            "decision": str(final_challenge.get("decision", "")),
        }
        if record.get("final_challenge_reference") != expected_challenge_ref:
            errors.append("direct SOP Final Challenger reference is stale")
        if final_challenge.get("decision") != "accept":
            errors.append("direct SOP requires a Final Challenger accept")
    if require_probe:
        probe = record.get("prover_probe")
        if not isinstance(probe, dict) or probe.get("gate_decision") != "pass":
            errors.append("accepted direct SOP requires a passing prover probe")
        else:
            from conjecturer.pipeline.contracts import (
                _prover_probe_receipt_errors,
            )

            errors.extend(
                _prover_probe_receipt_errors(
                    probe,
                    record_id=str(record.get("id", "")),
                    record=record,
                )
            )
    return list(dict.fromkeys(errors))


def direct_sop_is_current(
    record: dict[str, Any],
    *,
    candidate: dict[str, Any],
    seed: dict[str, Any],
    anchor: dict[str, Any],
    coverage_assessment: dict[str, Any],
    joint_mechanisms: list[dict[str, Any]],
    final_challenge: dict[str, Any],
) -> bool:
    return not direct_sop_errors(
        record,
        candidate=candidate,
        seed=seed,
        anchor=anchor,
        coverage_assessment=coverage_assessment,
        joint_mechanisms=joint_mechanisms,
        final_challenge=final_challenge,
        require_probe=record.get("status") == "accepted",
    )


def _direct_core(core: dict[str, Any], *, index: int) -> dict[str, Any]:
    source_core_id = str(core.get("id", "")).strip()
    return {
        "id": f"core-{index:02d}-{_slug(source_core_id)}",
        "source_core_id": source_core_id,
        "statement": str(core.get("statement", "")).strip(),
        "obstruction_class": str(core.get("obstruction_class", "")).strip(),
        "why_nonformal": str(core.get("why_nonformal", "")).strip(),
        "boundedness": str(core.get("boundedness", "")).strip(),
        "smallest_progress_certificate": str(
            core.get("smallest_progress_certificate", "")
        ).strip(),
        "coupling_rationale": str(core.get("coupling_rationale", "")).strip(),
        "status": "open",
    }


def _assisted_mechanism(mechanism: dict[str, Any]) -> dict[str, Any]:
    return strip_evidence_provenance(
        {
            "id": str(mechanism.get("id", "")),
            "revision_hash": str(
                mechanism.get("joint_mechanism_revision_hash", "")
            ),
            "role": str(mechanism.get("role", "")),
            "depends_on_mechanism_ids": _unique_strings(
                mechanism.get("depends_on_mechanism_ids")
            ),
            "title": str(mechanism.get("title", "")),
            "proof_object": str(mechanism.get("proof_object", "")),
            "key_move": str(mechanism.get("key_move", "")),
            "first_nonroutine_step": str(
                mechanism.get("first_nonroutine_step", "")
            ),
            "derived_steps": copy.deepcopy(mechanism.get("derived_steps", [])),
            "support_boundary": copy.deepcopy(
                mechanism.get("support_boundary", {})
            ),
            "interface": copy.deepcopy(mechanism.get("interface", {})),
        }
    )


def _validation_checks(
    candidate: dict[str, Any], mechanisms: list[dict[str, Any]]
) -> dict[str, list[dict[str, Any]]]:
    out = {"toy_checks": [], "counterexample_checks": [], "failed_attempts": []}
    for record in [candidate, *mechanisms]:
        checks = record.get("validation_checks")
        if not isinstance(checks, dict):
            checks = record.get("evidence")
        checks = checks if isinstance(checks, dict) else {}
        for field in out:
            for item in checks.get(field, []):
                if isinstance(item, dict):
                    cleaned = strip_evidence_provenance(item)
                    if cleaned not in out[field]:
                        out[field].append(cleaned)
    return out


def _candidate_reference(candidate: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(candidate.get("id", "")),
        "revision": int(candidate.get("revision", 0) or 0),
        "revision_hash": str(candidate.get("candidate_revision_hash", "")),
    }


def _forbidden_paths(value: Any, path: str = "$") -> list[str]:
    failures: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            key_text = str(key)
            child = f"{path}.{key_text}"
            if (
                key_text in _FORBIDDEN_KEYS
                or "provenance" in key_text.lower()
                or "receipt" in key_text.lower()
            ):
                failures.append(child)
            failures.extend(_forbidden_paths(item, child))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            failures.extend(_forbidden_paths(item, f"{path}[{index}]"))
    return failures


def _semantic_hash(value: Any) -> str:
    if not isinstance(value, dict):
        return _runtime_hash(value)
    payload = copy.deepcopy(value)
    for key in (
        "revision",
        "status",
        "validation_mode",
        "acceptance_state",
        "metadata",
    ):
        payload.pop(key, None)
    for key in list(payload):
        if key.endswith("_hash"):
            payload.pop(key, None)
    return _runtime_hash(payload)


def _runtime_hash(value: Any) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _unique_strings(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(str(item).strip() for item in value if str(item).strip()))


def _slug(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(value).strip().lower()).strip("-") or "core"


__all__ = [
    "DIRECT_SOP_PROJECTION_VERSION",
    "DIRECT_SOP_SCHEMA_VERSION",
    "DirectSOPError",
    "build_direct_sop",
    "direct_sop_errors",
    "direct_sop_is_current",
    "direct_sop_revision_hash",
    "refresh_direct_sop_hash",
    "strip_evidence_provenance",
]
