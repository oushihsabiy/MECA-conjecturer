"""Statement-normalization contracts for invalid prover probes."""

from __future__ import annotations

import copy
import re
from typing import Any

from conjecturer.pipeline.contracts import canonical_runtime_hash
from conjecturer.pipeline.joint_contracts import (
    normalize_research_candidate,
    research_candidate_errors,
)

PROBLEM_STATEMENT_REPAIR_SCHEMA_VERSION = "problem_statement_repair/v1"
REPAIRABLE_DEFECT_CLASSES = frozenset(
    {
        "definition_closure",
        "target_duality",
        "quantifier_closure",
        "notation_collision",
        "route_constraint_leak",
        "context_reference",
    }
)
_LOCKED_FRONTIER_FIELDS = (
    "title",
    "scope",
    "base_assumption_ids",
    "scope_constraints",
    "value_if_proved",
    "value_if_refuted",
)
_REPAIRABLE_FRONTIER_FIELDS = (
    "statement",
    "formal_context",
    "positive_target",
    "refutation_target",
)
_LEGACY_INVALID_PROBE = re.compile(
    r"^(blind|refute) prover probe \d+ is invalid:\s*(.+)$",
    re.IGNORECASE | re.DOTALL,
)


def repairable_probe_failures(probe: Any) -> list[str]:
    """Return mathematical statement-invalid failures, excluding runtime faults."""
    if not isinstance(probe, dict):
        return []
    failures: list[str] = []
    for attempt in probe.get("attempts", []):
        if not isinstance(attempt, dict) or attempt.get("outcome") != "invalid":
            continue
        mode = str(attempt.get("mode", "")).strip().lower()
        reason = str(attempt.get("reason", "")).strip()
        if mode not in {"blind", "refute"} or not reason:
            continue
        lowered = reason.lower()
        if lowered.startswith("probe call failed:") or any(
            marker in lowered
            for marker in (
                "codex cli exited",
                "empty response",
                "non_zero_exit",
                "non-zero exit",
                "timed out",
                "timeout",
                "cancelled",
                "canceled",
            )
        ):
            continue
        failures.append(
            f"{mode} prover probe {attempt.get('index', '?')} is invalid: {reason}"
        )
    return list(dict.fromkeys(failures))


def legacy_repairable_probe_failures(candidate: Any) -> list[str]:
    """Recover the exact pre-v1 trigger retained on rejected live candidates."""
    if not isinstance(candidate, dict) or candidate.get("status") != "rejected":
        return []
    metadata = candidate.get("metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    reason = str(metadata.get("terminal_reason", "")).strip()
    match = _LEGACY_INVALID_PROBE.match(reason)
    if not match:
        return []
    lowered = match.group(2).lower()
    if lowered.startswith("probe call failed:"):
        return []
    return [reason]


def statement_repair_trigger_hash(
    candidate: dict[str, Any], failures: list[str]
) -> str:
    return canonical_runtime_hash(
        {
            "candidate_id": str(candidate.get("id", "")),
            "candidate_revision": int(candidate.get("revision", 0) or 0),
            "candidate_revision_hash": str(
                candidate.get("candidate_revision_hash", "")
            ),
            "probe_failures": list(dict.fromkeys(str(item) for item in failures)),
        }
    )


def normalize_statement_repair_response(value: Any) -> dict[str, Any]:
    raw = dict(value) if isinstance(value, dict) else {}
    decision = str(raw.get("decision", "reject")).strip().lower()
    if decision not in {"repair", "reject"}:
        decision = "reject"
    repaired = raw.get("repaired_frontier_fields")
    repaired = repaired if isinstance(repaired, dict) else {}
    audit = raw.get("preservation_audit")
    audit = audit if isinstance(audit, dict) else {}
    return {
        "decision": decision,
        "defect_classes": list(
            dict.fromkeys(
                str(item).strip().lower()
                for item in raw.get("defect_classes", [])
                if str(item).strip()
            )
        ),
        "repaired_frontier_fields": {
            field: copy.deepcopy(repaired.get(field))
            for field in _REPAIRABLE_FRONTIER_FIELDS
        },
        "preservation_audit": {
            "core_predicate_preserved": audit.get("core_predicate_preserved")
            is True,
            "assumptions_preserved": audit.get("assumptions_preserved") is True,
            "scope_preserved": audit.get("scope_preserved") is True,
            "mechanism_claims_not_assumed": audit.get(
                "mechanism_claims_not_assumed"
            )
            is True,
        },
        "repair_summary": str(raw.get("repair_summary", "")).strip(),
        "rejection_reason": str(raw.get("rejection_reason", "")).strip(),
    }


def statement_repair_response_errors(response: Any) -> list[str]:
    if not isinstance(response, dict):
        return ["statement repair response must be an object"]
    errors: list[str] = []
    decision = response.get("decision")
    if decision not in {"repair", "reject"}:
        errors.append("statement repair decision must be repair or reject")
        return errors
    unknown = set(response.get("defect_classes", [])) - REPAIRABLE_DEFECT_CLASSES
    if unknown:
        errors.append(
            "statement repair contains unsupported defect classes "
            f"{sorted(unknown)!r}"
        )
    if decision == "reject":
        if not str(response.get("rejection_reason", "")).strip():
            errors.append("rejected statement repair requires rejection_reason")
        return errors
    if not response.get("defect_classes"):
        errors.append("statement repair requires at least one defect class")
    repaired = response.get("repaired_frontier_fields")
    if not isinstance(repaired, dict):
        errors.append("statement repair requires repaired_frontier_fields")
    else:
        if not str(repaired.get("statement", "")).strip():
            errors.append("statement repair requires a complete statement")
        for field in ("formal_context", "positive_target", "refutation_target"):
            if not isinstance(repaired.get(field), dict):
                errors.append(f"statement repair requires complete {field}")
    audit = response.get("preservation_audit")
    if not isinstance(audit, dict) or not all(
        audit.get(field) is True
        for field in (
            "core_predicate_preserved",
            "assumptions_preserved",
            "scope_preserved",
            "mechanism_claims_not_assumed",
        )
    ):
        errors.append("statement repair preservation audit must pass every lock")
    if not str(response.get("repair_summary", "")).strip():
        errors.append("statement repair requires repair_summary")
    return list(dict.fromkeys(errors))


def build_repaired_candidate(
    source: dict[str, Any],
    response: dict[str, Any],
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
    trigger_hash: str,
) -> dict[str, Any]:
    """Apply only the four model-owned statement fields to a new revision."""
    errors = statement_repair_response_errors(response)
    if errors or response.get("decision") != "repair":
        raise ValueError("invalid statement repair: " + "; ".join(errors))
    source_frontier = source.get("frontier")
    source_frontier = source_frontier if isinstance(source_frontier, dict) else {}
    repaired_frontier = copy.deepcopy(source_frontier)
    repaired_fields = response["repaired_frontier_fields"]
    for field in _REPAIRABLE_FRONTIER_FIELDS:
        repaired_frontier[field] = copy.deepcopy(repaired_fields[field])
    metadata = copy.deepcopy(source.get("metadata", {}))
    metadata = metadata if isinstance(metadata, dict) else {}
    metadata.pop("terminal_reason", None)
    metadata.pop("frontier_refutation_probe", None)
    metadata.pop("pending_refutation_followup", None)
    metadata.pop("pending_counterexample_risk_refresh", None)
    previous_normalization = metadata.get("problem_statement_normalization")
    previous_normalization = (
        previous_normalization
        if isinstance(previous_normalization, dict)
        else {}
    )
    metadata["problem_statement_normalization"] = {
        "count": int(previous_normalization.get("count", 0) or 0) + 1,
        "source_revision": int(source.get("revision", 0) or 0),
        "source_revision_hash": str(source.get("candidate_revision_hash", "")),
        "trigger_hash": trigger_hash,
        "defect_classes": list(response.get("defect_classes", [])),
        "repair_summary": str(response.get("repair_summary", "")),
    }
    control = source.get("search_control")
    control = control if isinstance(control, dict) else {}
    raw = {
        "frontier": repaired_frontier,
        "validation_checks": copy.deepcopy(source.get("validation_checks", {})),
        "metadata": metadata,
        "search_control": {
            "explorer_steps_used": int(control.get("explorer_steps_used", 0) or 0),
            "counterexample_risk": str(
                control.get("counterexample_risk", "")
            ),
            "counterexample_risk_reason": str(
                control.get("counterexample_risk_reason", "")
            ),
            "action": "revise_frontier",
            "action_reason": "Normalize a Prover-Probe-invalid problem statement.",
            "semantic_delta": [
                "definition/duality normalization with the core predicate locked"
            ],
            "next_experiment": (
                "Revalidate the existing mechanisms against the normalized statement."
            ),
        },
    }
    mechanism_set = source.get("mechanism_set")
    mechanism_set = mechanism_set if isinstance(mechanism_set, dict) else {}
    repaired = normalize_research_candidate(
        raw,
        seed=seed,
        anchor=anchor,
        candidate_id=str(source.get("id", "")),
        round_number=int(control.get("round", 0) or 0),
        previous=source,
        parent_candidate_ids=list(source.get("parent_candidate_ids", [])),
        split_count=int(control.get("split_count", 0) or 0),
        final_repairs=int(control.get("final_repairs", 0) or 0),
        mechanism_ids=list(mechanism_set.get("mechanism_ids", [])),
        accepted_mechanism_ids=list(
            mechanism_set.get("accepted_mechanism_ids", [])
        ),
        rejected_mechanism_ids=list(
            mechanism_set.get("rejected_mechanism_ids", [])
        ),
        pending_mechanism_id="",
        primary_mechanism_id=str(mechanism_set.get("primary_mechanism_id", "")),
        support_mechanism_ids=list(mechanism_set.get("support_mechanism_ids", [])),
        coverage_assessment_reference={},
    )
    invariant_errors: list[str] = []
    for field in _LOCKED_FRONTIER_FIELDS:
        if repaired["frontier"].get(field) != source_frontier.get(field):
            invariant_errors.append(f"statement repair changed locked frontier field {field}")
    for target_field in ("positive_target", "refutation_target"):
        if str(repaired["frontier"][target_field].get("id", "")) != str(
            (source_frontier.get(target_field) or {}).get("id", "")
        ):
            invariant_errors.append(f"statement repair changed {target_field} ID")
    if repaired.get("validation_checks") != source.get("validation_checks"):
        invariant_errors.append("statement repair changed candidate validation checks")
    invariant_errors.extend(research_candidate_errors(repaired, seed=seed, anchor=anchor))
    if invariant_errors:
        raise ValueError("invalid repaired candidate: " + "; ".join(invariant_errors))
    return repaired


def build_statement_repair_receipt(
    *,
    source_candidate: dict[str, Any],
    trigger_hash: str,
    probe_failures: list[str],
    response: dict[str, Any],
    repaired_candidate: dict[str, Any] | None,
    validation_mode: str,
) -> dict[str, Any]:
    payload = {
        "id": f"statement-repair::{source_candidate.get('id', '')}::{trigger_hash[:16]}",
        "schema_version": PROBLEM_STATEMENT_REPAIR_SCHEMA_VERSION,
        "source_candidate_reference": {
            "id": str(source_candidate.get("id", "")),
            "revision": int(source_candidate.get("revision", 0) or 0),
            "revision_hash": str(source_candidate.get("candidate_revision_hash", "")),
        },
        "trigger_hash": trigger_hash,
        "probe_failures": list(dict.fromkeys(probe_failures)),
        "decision": str(response.get("decision", "reject")),
        "defect_classes": list(response.get("defect_classes", [])),
        "repair_summary": str(response.get("repair_summary", "")),
        "rejection_reason": str(response.get("rejection_reason", "")),
        "repaired_candidate_reference": (
            {
                "id": str(repaired_candidate.get("id", "")),
                "revision": int(repaired_candidate.get("revision", 0) or 0),
                "revision_hash": str(
                    repaired_candidate.get("candidate_revision_hash", "")
                ),
            }
            if isinstance(repaired_candidate, dict)
            else {}
        ),
        "validation_mode": validation_mode,
    }
    payload["repair_hash"] = canonical_runtime_hash(payload)
    return payload


def statement_repair_receipt_errors(receipt: Any) -> list[str]:
    if not isinstance(receipt, dict):
        return ["problem statement repair receipt must be an object"]
    errors: list[str] = []
    if receipt.get("schema_version") != PROBLEM_STATEMENT_REPAIR_SCHEMA_VERSION:
        errors.append(
            "problem statement repair schema_version must be "
            f"{PROBLEM_STATEMENT_REPAIR_SCHEMA_VERSION}"
        )
    source = receipt.get("source_candidate_reference")
    source = source if isinstance(source, dict) else {}
    if not all(
        str(source.get(field, "")).strip()
        for field in ("id", "revision_hash")
    ):
        errors.append("problem statement repair requires a source candidate reference")
    if not str(receipt.get("trigger_hash", "")).strip():
        errors.append("problem statement repair requires trigger_hash")
    if not receipt.get("probe_failures"):
        errors.append("problem statement repair requires probe failures")
    if receipt.get("decision") not in {"repair", "reject"}:
        errors.append("problem statement repair decision is invalid")
    if receipt.get("validation_mode") not in {"dry_run", "live"}:
        errors.append("problem statement repair validation_mode is invalid")
    payload = copy.deepcopy(receipt)
    stored_hash = str(payload.pop("repair_hash", ""))
    if not stored_hash or stored_hash != canonical_runtime_hash(payload):
        errors.append("problem statement repair hash is stale")
    return list(dict.fromkeys(errors))


__all__ = [
    "PROBLEM_STATEMENT_REPAIR_SCHEMA_VERSION",
    "REPAIRABLE_DEFECT_CLASSES",
    "build_repaired_candidate",
    "build_statement_repair_receipt",
    "legacy_repairable_probe_failures",
    "normalize_statement_repair_response",
    "repairable_probe_failures",
    "statement_repair_receipt_errors",
    "statement_repair_response_errors",
    "statement_repair_trigger_hash",
]
