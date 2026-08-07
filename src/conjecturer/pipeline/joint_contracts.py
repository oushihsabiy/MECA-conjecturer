"""Contracts for joint frontier and mechanism research."""

from __future__ import annotations

import copy
import re
from typing import Any

from conjecturer.pipeline.contracts import (
    canonical_hash,
    canonical_runtime_hash,
    capability_signature_hash,
    formal_context_contract_errors,
    normalize_formal_context,
)
from conjecturer.pipeline.direct_sop import strip_evidence_provenance

TARGET_ANCHOR_SCHEMA_VERSION = "target_anchor/v1"
RESEARCH_CANDIDATE_SCHEMA_VERSION = "research_candidate/v6"
JOINT_MECHANISM_SCHEMA_VERSION = "joint_mechanism/v4"
JOINT_COVERAGE_ASSESSMENT_SCHEMA_VERSION = "joint_coverage_assessment/v3"
MECHANISM_ACCEPTANCE_RECEIPT_SCHEMA_VERSION = "mechanism_acceptance_receipt/v3"
FRONTIER_REFUTATION_PROBE_SCHEMA_VERSION = "frontier_refutation_probe/v1"
LEGACY_CANDIDATE_CHALLENGE_SCHEMA_VERSION = "candidate_challenge/v6"
CANDIDATE_CHALLENGE_SCHEMA_VERSION = "candidate_challenge/v7"
SUPPORTED_CANDIDATE_CHALLENGE_SCHEMA_VERSIONS = {
    CANDIDATE_CHALLENGE_SCHEMA_VERSION
}
LEGACY_JOINT_PIPELINE_SCHEMA_VERSION = "joint_research_pipeline/v7"
JOINT_PIPELINE_SCHEMA_VERSION = "joint_research_pipeline/v8"
SUPPORTED_JOINT_PIPELINE_SCHEMA_VERSIONS = {
    LEGACY_JOINT_PIPELINE_SCHEMA_VERSION,
    JOINT_PIPELINE_SCHEMA_VERSION,
}

CANDIDATE_ACTIONS = {
    "propose_mechanism",
    "add_mechanism",
    "request_refutation_probe",
    "revise_frontier",
    "harden_frontier",
    "split",
    "emit",
    "reject",
    "claim_resolved",
    "assess_coverage",
    "awaiting_explorer",
    "awaiting_mechanism_review",
    "awaiting_coverage_review",
}
CANDIDATE_STATUSES = {
    "active",
    "emit_ready",
    "challenged",
    "accepted",
    "rejected",
    "resolution_candidate",
    "budget_exhausted",
    "invalidated",
    "split",
}
JOINT_MECHANISM_STATUSES = {
    "proposed",
    "repairing",
    "accepted",
    "rejected",
    "needs_revalidation",
    "invalidated",
    "resolution_candidate",
}
JOINT_MECHANISM_ROLES = {"primary", "support"}
JOINT_CAPABILITY_KINDS = {"anchor_assumption", "mechanism_output"}
JOINT_COVERAGE_DECISIONS = {
    "substantive_partial",
    "insufficient_support",
    "full_coverage",
    "split",
    "revise_frontier",
    "resolution_candidate",
    "reject",
}
UNRESOLVED_CORE_CLASSES = {
    "sharpness",
    "globalization",
    "necessity",
    "endpoint",
    "classification",
    "robustness",
    "structural_bridge",
    "other_mathematical",
}
JOINT_COVERAGE_STATUSES = {"candidate", "current", "invalidated", "rejected"}
JOINT_COVERAGE_SUGGESTED_KINDS = {
    "independent_ingredient",
    "dependent_extension",
    "merge",
}
CHALLENGE_DECISIONS = {
    "accept",
    "repair",
    "reject",
    "resolution_candidate",
    "split",
}
JOINT_PIPELINE_STATUSES = {
    "active",
    "generation_complete",
    "complete",
    "exhausted",
    "cap_reached",
    "budget_exhausted",
    "seed_quota_exhausted",
    "rejected",
}


def build_target_anchor(seed: dict[str, Any], *, source_pack_hash: str) -> dict[str, Any]:
    """Build the immutable search boundary directly from a reviewed raw seed."""
    readiness = seed.get("readiness") if isinstance(seed.get("readiness"), dict) else {}
    claim_shape = (
        readiness.get("claim_shape")
        if isinstance(readiness.get("claim_shape"), dict)
        else {}
    )
    seed_id = str(seed.get("id", ""))
    assumptions = _explicit_anchor_assumptions(seed, readiness, claim_shape)
    anchor = {
        "id": f"anchor::{seed_id}",
        "schema_version": TARGET_ANCHOR_SCHEMA_VERSION,
        "raw_seed_reference": {
            "id": seed_id,
            "revision_hash": canonical_hash(seed),
        },
        "source_pack_hash": str(source_pack_hash),
        "research_object": str(
            claim_shape.get("central_object") or seed.get("title", "")
        ).strip(),
        "target_family": str(
            claim_shape.get("controlled_quantity") or seed.get("raw_conjecture", "")
        ).strip(),
        "assumption_boundary": assumptions,
        "source_boundary": copy.deepcopy(seed.get("source_boundary", {})),
        "forbidden_trivializations": [
            "Do not add the desired conclusion as an assumption.",
            "Do not replace the reviewed research object.",
            "Do not restate a closest source result without a nonroutine delta.",
            "Do not hide the unresolved bottleneck in a definition.",
        ],
        "status": "frozen",
    }
    anchor["anchor_hash"] = _semantic_hash(anchor, ignored={"anchor_hash"})
    return anchor


def target_anchor_errors(
    anchor: dict[str, Any],
    *,
    seed: dict[str, Any] | None = None,
    source_pack_hash: str | None = None,
) -> list[str]:
    errors: list[str] = []
    if anchor.get("schema_version") != TARGET_ANCHOR_SCHEMA_VERSION:
        errors.append(f"target_anchor.schema_version must be {TARGET_ANCHOR_SCHEMA_VERSION}")
    if not _text(anchor.get("id")):
        errors.append("target_anchor.id is required")
    if anchor.get("status") != "frozen":
        errors.append("target_anchor.status must be frozen")
    raw_ref = anchor.get("raw_seed_reference")
    raw_ref = raw_ref if isinstance(raw_ref, dict) else {}
    if seed is not None:
        if _text(raw_ref.get("id")) != _text(seed.get("id")):
            errors.append("target_anchor references the wrong raw seed")
        if _text(raw_ref.get("revision_hash")) != canonical_hash(seed):
            errors.append("target_anchor raw seed revision is stale")
    for field in ("research_object", "target_family", "source_pack_hash"):
        if not _text(anchor.get(field)):
            errors.append(f"target_anchor.{field} is required")
    if source_pack_hash is not None and _text(anchor.get("source_pack_hash")) != _text(
        source_pack_hash
    ):
        errors.append("target_anchor source pack hash is stale")
    assumptions = anchor.get("assumption_boundary")
    if not isinstance(assumptions, list):
        errors.append("target_anchor.assumption_boundary must be an array")
    elif any(
        not isinstance(item, dict)
        or not _text(item.get("id"))
        or not _text(item.get("statement"))
        for item in assumptions
    ):
        errors.append("target_anchor assumptions require id and statement")
    boundary = anchor.get("source_boundary")
    if not isinstance(boundary, dict):
        errors.append("target_anchor.source_boundary must be an object")
    elif not _text(boundary.get("minimal_delta")):
        errors.append("target_anchor.source_boundary.minimal_delta is required")
    if not isinstance(anchor.get("forbidden_trivializations"), list):
        errors.append("target_anchor.forbidden_trivializations must be an array")
    stored_hash = _text(anchor.get("anchor_hash"))
    expected_hash = _semantic_hash(anchor, ignored={"anchor_hash"})
    if not stored_hash or stored_hash != expected_hash:
        errors.append("target_anchor.anchor_hash is stale")
    return list(dict.fromkeys(errors))


def normalize_research_candidate(
    value: Any,
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
    candidate_id: str,
    round_number: int,
    previous: dict[str, Any] | None = None,
    parent_candidate_ids: list[str] | None = None,
    split_count: int = 0,
    final_repairs: int = 0,
    mechanism_ids: list[str] | None = None,
    accepted_mechanism_ids: list[str] | None = None,
    rejected_mechanism_ids: list[str] | None = None,
    pending_mechanism_id: str | None = None,
    primary_mechanism_id: str | None = None,
    support_mechanism_ids: list[str] | None = None,
    coverage_assessment_reference: dict[str, Any] | None = None,
) -> dict[str, Any]:
    raw = dict(value) if isinstance(value, dict) else {}
    frontier_raw = raw.get("frontier") if isinstance(raw.get("frontier"), dict) else {}
    checks_raw = raw.get("validation_checks")
    if not isinstance(checks_raw, dict):
        checks_raw = raw.get("evidence")
    checks_raw = checks_raw if isinstance(checks_raw, dict) else {}
    control_raw = raw.get("search_control")
    control_raw = control_raw if isinstance(control_raw, dict) else {}
    previous_revision = int((previous or {}).get("revision", 0) or 0)
    previous_signature = frontier_signature(previous or {}) if previous else ""
    frontier = {
        "title": _text(frontier_raw.get("title")),
        "statement": _text(frontier_raw.get("statement")),
        "scope": _text(frontier_raw.get("scope")),
        "base_assumption_ids": _strings(frontier_raw.get("base_assumption_ids")),
        "scope_constraints": _records(
            frontier_raw.get("scope_constraints"),
            fields=("id", "statement", "rationale"),
        ),
        "formal_context": strip_evidence_provenance(
            normalize_formal_context(frontier_raw.get("formal_context", {}))
        ),
        "positive_target": _target(frontier_raw.get("positive_target")),
        "refutation_target": _target(frontier_raw.get("refutation_target")),
        "unresolved_cores": _normalize_unresolved_cores(
            frontier_raw.get("unresolved_cores")
        ),
        "value_if_proved": _text(frontier_raw.get("value_if_proved")),
        "value_if_refuted": _text(frontier_raw.get("value_if_refuted")),
    }
    validation_checks = {
        "toy_checks": _records(
            checks_raw.get("toy_checks"),
            fields=("id", "setup", "calculation", "outcome"),
        ),
        "counterexample_checks": _records(
            checks_raw.get("counterexample_checks"),
            fields=("id", "setup", "assumption_check", "outcome"),
        ),
        "failed_attempts": _records(
            checks_raw.get("failed_attempts"),
            fields=("id", "approach", "failure", "lesson"),
        ),
    }
    action = _text(control_raw.get("action") or raw.get("action")).lower()
    previous_set = _mechanism_set(previous or {})
    raw_set = _mechanism_set(raw)
    mechanism_set_ids = _strings(
        mechanism_ids
        if mechanism_ids is not None
        else raw_set.get("mechanism_ids", previous_set.get("mechanism_ids", []))
    )
    accepted_ids = _strings(
        accepted_mechanism_ids
        if accepted_mechanism_ids is not None
        else raw_set.get(
            "accepted_mechanism_ids",
            previous_set.get("accepted_mechanism_ids", []),
        )
    )
    rejected_ids = _strings(
        rejected_mechanism_ids
        if rejected_mechanism_ids is not None
        else raw_set.get(
            "rejected_mechanism_ids",
            previous_set.get("rejected_mechanism_ids", []),
        )
    )
    pending_id = _text(
        pending_mechanism_id
        if pending_mechanism_id is not None
        else raw_set.get(
            "pending_mechanism_id",
            previous_set.get("pending_mechanism_id", ""),
        )
    )
    primary_id = _text(
        primary_mechanism_id
        if primary_mechanism_id is not None
        else raw_set.get(
            "primary_mechanism_id",
            previous_set.get("primary_mechanism_id", ""),
        )
    )
    support_ids = _strings(
        support_mechanism_ids
        if support_mechanism_ids is not None
        else raw_set.get(
            "support_mechanism_ids",
            previous_set.get("support_mechanism_ids", []),
        )
    )
    coverage_reference = _coverage_assessment_reference(
        coverage_assessment_reference
        if coverage_assessment_reference is not None
        else raw_set.get(
            "coverage_assessment_reference",
            previous_set.get("coverage_assessment_reference", {}),
        )
    )
    signature_payload = {"frontier": frontier}
    signature = canonical_hash(signature_payload)
    stable_rounds = (
        int((previous or {}).get("search_control", {}).get("stable_rounds", 0) or 0) + 1
        if previous_signature and previous_signature == signature
        else 1
    )
    candidate = {
        "id": str(candidate_id),
        "schema_version": RESEARCH_CANDIDATE_SCHEMA_VERSION,
        "raw_seed_reference": {
            "id": _text(seed.get("id")),
            "revision_hash": canonical_hash(seed),
        },
        "target_anchor_reference": {
            "id": _text(anchor.get("id")),
            "anchor_hash": _text(anchor.get("anchor_hash")),
        },
        "parent_candidate_ids": _strings(parent_candidate_ids),
        "revision": previous_revision + 1,
        "frontier": frontier,
        "mechanism_set": {
            "mechanism_ids": mechanism_set_ids,
            "accepted_mechanism_ids": accepted_ids,
            "rejected_mechanism_ids": rejected_ids,
            "pending_mechanism_id": pending_id,
            "primary_mechanism_id": primary_id,
            "support_mechanism_ids": support_ids,
            "coverage_assessment_reference": coverage_reference,
        },
        "validation_checks": validation_checks,
        "search_control": {
            "round": max(0, int(round_number)),
            "explorer_steps_used": max(
                0,
                int(
                    control_raw.get(
                        "explorer_steps_used",
                        round_number,
                    )
                    or 0
                ),
            ),
            "stable_rounds": stable_rounds,
            "split_count": max(0, int(split_count)),
            "final_repairs": max(0, int(final_repairs)),
            "coverage_hardening_count": max(
                0,
                int(
                    control_raw.get(
                        "coverage_hardening_count",
                        ((previous or {}).get("search_control") or {}).get(
                            "coverage_hardening_count", 0
                        ),
                    )
                    or 0
                ),
            ),
            "prover_hardening_count": max(
                0,
                int(
                    control_raw.get(
                        "prover_hardening_count",
                        ((previous or {}).get("search_control") or {}).get(
                            "prover_hardening_count", 0
                        ),
                    )
                    or 0
                ),
            ),
            "counterexample_risk": _text(
                control_raw.get("counterexample_risk")
            ).lower(),
            "counterexample_risk_reason": _text(
                control_raw.get("counterexample_risk_reason")
            ),
            "action": action,
            "action_reason": _text(control_raw.get("action_reason")),
            "semantic_delta": _strings(control_raw.get("semantic_delta")),
            "next_experiment": _text(control_raw.get("next_experiment")),
        },
        "status": "active",
        "metadata": copy.deepcopy(raw.get("metadata", {}))
        if isinstance(raw.get("metadata"), dict)
        else {},
    }
    candidate["frontier_signature"] = signature
    candidate["candidate_revision_hash"] = _candidate_revision_hash(candidate)
    return candidate


def research_candidate_errors(
    candidate: dict[str, Any],
    *,
    seed: dict[str, Any] | None = None,
    anchor: dict[str, Any] | None = None,
) -> list[str]:
    errors: list[str] = []
    if candidate.get("schema_version") != RESEARCH_CANDIDATE_SCHEMA_VERSION:
        errors.append(
            f"research_candidate.schema_version must be {RESEARCH_CANDIDATE_SCHEMA_VERSION}"
        )
    if not _text(candidate.get("id")):
        errors.append("research_candidate.id is required")
    if candidate.get("status") not in CANDIDATE_STATUSES:
        errors.append("research_candidate.status is invalid")
    raw_ref = candidate.get("raw_seed_reference")
    raw_ref = raw_ref if isinstance(raw_ref, dict) else {}
    if seed is not None:
        if _text(raw_ref.get("id")) != _text(seed.get("id")):
            errors.append("research_candidate references the wrong raw seed")
        if _text(raw_ref.get("revision_hash")) != canonical_hash(seed):
            errors.append("research_candidate raw seed revision is stale")
    anchor_ref = candidate.get("target_anchor_reference")
    anchor_ref = anchor_ref if isinstance(anchor_ref, dict) else {}
    if anchor is not None:
        if _text(anchor_ref.get("id")) != _text(anchor.get("id")):
            errors.append("research_candidate references the wrong target anchor")
        if _text(anchor_ref.get("anchor_hash")) != _text(anchor.get("anchor_hash")):
            errors.append("research_candidate target anchor is stale")
        allowed_assumptions = {
            _text(item.get("id"))
            for item in anchor.get("assumption_boundary", [])
            if isinstance(item, dict)
        }
        candidate_assumptions = set(
            _strings((candidate.get("frontier") or {}).get("base_assumption_ids"))
        )
        unknown = candidate_assumptions - allowed_assumptions
        if unknown:
            errors.append(f"research_candidate uses unknown base assumptions {sorted(unknown)!r}")
    frontier = candidate.get("frontier")
    frontier = frontier if isinstance(frontier, dict) else {}
    for field in ("title", "statement", "scope"):
        if not _text(frontier.get(field)):
            errors.append(f"research_candidate.frontier.{field} is required")
    for field in ("positive_target", "refutation_target", "formal_context"):
        if not isinstance(frontier.get(field), dict):
            errors.append(f"research_candidate.frontier.{field} must be an object")
    errors.extend(
        _unresolved_core_errors(
            frontier.get("unresolved_cores"),
            path="research_candidate.frontier.unresolved_cores",
        )
    )
    for field in ("positive_target", "refutation_target"):
        target = frontier.get(field) if isinstance(frontier.get(field), dict) else {}
        if not _text(target.get("id")):
            errors.append(f"research_candidate.frontier.{field}.id is required")
    errors.extend(
        formal_context_contract_errors(
            frontier.get("formal_context"),
            path="research_candidate.frontier.formal_context",
        )
    )
    if (frontier.get("formal_context") or {}).get("assumptions"):
        errors.append(
            "research_candidate formal-context assumptions are forbidden; use anchor assumption IDs"
        )
    for item in frontier.get("scope_constraints", []):
        if not all(_text(item.get(field)) for field in ("id", "statement", "rationale")):
            errors.append("research_candidate scope constraints require id, statement, and rationale")
            break
    mechanism_set = candidate.get("mechanism_set")
    mechanism_set = mechanism_set if isinstance(mechanism_set, dict) else {}
    if not mechanism_set:
        errors.append("research_candidate.mechanism_set must be an object")
    for field in (
        "mechanism_ids",
        "accepted_mechanism_ids",
        "rejected_mechanism_ids",
        "support_mechanism_ids",
    ):
        values = mechanism_set.get(field)
        if not isinstance(values, list):
            errors.append(f"research_candidate.mechanism_set.{field} must be an array")
        elif len(values) != len(_strings(values)):
            errors.append(
                f"research_candidate.mechanism_set.{field} must contain unique strings"
            )
    mechanism_ids = set(_strings(mechanism_set.get("mechanism_ids")))
    accepted_ids = set(_strings(mechanism_set.get("accepted_mechanism_ids")))
    rejected_ids = set(_strings(mechanism_set.get("rejected_mechanism_ids")))
    support_ids = set(_strings(mechanism_set.get("support_mechanism_ids")))
    pending_id = _text(mechanism_set.get("pending_mechanism_id"))
    primary_id = _text(mechanism_set.get("primary_mechanism_id"))
    unknown = (accepted_ids | rejected_ids | ({pending_id} if pending_id else set())) - mechanism_ids
    if unknown:
        errors.append(f"research_candidate mechanism set has unknown IDs {sorted(unknown)!r}")
    overlap = accepted_ids & rejected_ids
    if overlap:
        errors.append(f"research_candidate mechanisms are both accepted and rejected {sorted(overlap)!r}")
    if pending_id and pending_id in accepted_ids | rejected_ids:
        errors.append("research_candidate pending mechanism must not be terminal")
    if primary_id and primary_id not in accepted_ids | ({pending_id} if pending_id else set()):
        errors.append("research_candidate primary mechanism must be accepted or pending")
    unknown_supports = support_ids - accepted_ids
    if unknown_supports:
        errors.append(
            "research_candidate support mechanisms must be accepted: "
            f"{sorted(unknown_supports)!r}"
        )
    if primary_id and primary_id in support_ids:
        errors.append("research_candidate primary mechanism cannot also be support")
    coverage_reference = mechanism_set.get("coverage_assessment_reference")
    if not isinstance(coverage_reference, dict):
        errors.append(
            "research_candidate.mechanism_set.coverage_assessment_reference must be an object"
        )
    elif bool(_text(coverage_reference.get("id"))) != bool(
        _text(coverage_reference.get("assessment_hash"))
    ):
        errors.append(
            "research_candidate coverage assessment reference requires both id and assessment_hash"
        )
    checks = candidate.get("validation_checks")
    checks = checks if isinstance(checks, dict) else {}
    for field in ("toy_checks", "counterexample_checks", "failed_attempts"):
        if not isinstance(checks.get(field), list):
            errors.append(f"research_candidate.validation_checks.{field} must be an array")
    check_requirements = {
        "toy_checks": ("id", "setup", "calculation", "outcome"),
        "counterexample_checks": ("id", "setup", "assumption_check", "outcome"),
        "failed_attempts": ("id", "approach", "failure", "lesson"),
    }
    for field, required_fields in check_requirements.items():
        for index, item in enumerate(checks.get(field, [])):
            if not isinstance(item, dict) or any(
                not _text(item.get(required)) for required in required_fields
            ):
                errors.append(
                    f"research_candidate.validation_checks.{field}[{index}] requires "
                    + ", ".join(required_fields)
                )
    if "evidence" in candidate or _contains_legacy_audit_field(candidate):
        errors.append("research_candidate contains forbidden evidence or provenance fields")
    control = candidate.get("search_control")
    control = control if isinstance(control, dict) else {}
    if control.get("action") not in CANDIDATE_ACTIONS:
        errors.append("research_candidate.search_control.action is invalid")
    if not _text(control.get("action_reason")):
        errors.append("research_candidate.search_control.action_reason is required")
    risk = _text(control.get("counterexample_risk")).lower()
    risk_reason = _text(control.get("counterexample_risk_reason"))
    if risk and risk not in {"low", "high"}:
        errors.append(
            "research_candidate.search_control.counterexample_risk must be low or high"
        )
    if risk and not risk_reason:
        errors.append(
            "research_candidate.search_control.counterexample_risk_reason is required"
        )
    metadata = (
        candidate.get("metadata")
        if isinstance(candidate.get("metadata"), dict)
        else {}
    )
    probe = metadata.get("frontier_refutation_probe")
    if probe is not None:
        errors.extend(frontier_refutation_probe_errors(probe, candidate=candidate))
    for field in (
        "round",
        "explorer_steps_used",
        "stable_rounds",
        "split_count",
        "final_repairs",
        "coverage_hardening_count",
        "prover_hardening_count",
    ):
        try:
            if int(control.get(field, -1)) < 0:
                errors.append(f"research_candidate.search_control.{field} must be nonnegative")
        except (TypeError, ValueError):
            errors.append(f"research_candidate.search_control.{field} must be an integer")
    try:
        if int(control.get("split_count", 0) or 0) > 1:
            errors.append("research candidate lineage may split at most once")
    except (TypeError, ValueError):
        pass
    if control.get("action") == "revise_frontier" and not control.get("semantic_delta"):
        errors.append("revise_frontier action requires a semantic_delta")
    if control.get("action") == "harden_frontier" and not control.get("semantic_delta"):
        errors.append("harden_frontier action requires a semantic_delta")
    if control.get("action") in {
        "propose_mechanism",
        "add_mechanism",
        "awaiting_mechanism_review",
    } and not pending_id:
        errors.append(f"{control.get('action')} requires one pending mechanism")
    if control.get("action") not in {
        "propose_mechanism",
        "add_mechanism",
        "awaiting_mechanism_review",
    } and pending_id:
        errors.append("only a mechanism proposal action may leave a pending mechanism")
    expected_signature = canonical_hash({"frontier": frontier})
    if _text(candidate.get("frontier_signature")) != expected_signature:
        errors.append("research_candidate.frontier_signature is stale")
    expected_hash = _candidate_revision_hash(candidate)
    if _text(candidate.get("candidate_revision_hash")) != expected_hash:
        errors.append("research_candidate.candidate_revision_hash is stale")
    return list(dict.fromkeys(errors))


def transition_research_candidate(
    candidate: dict[str, Any],
    *,
    mechanism_ids: list[str],
    accepted_mechanism_ids: list[str],
    rejected_mechanism_ids: list[str],
    pending_mechanism_id: str,
    action: str,
    action_reason: str,
    increment_stability: bool = True,
    final_repairs: int | None = None,
    primary_mechanism_id: str | None = None,
    support_mechanism_ids: list[str] | None = None,
    coverage_assessment_reference: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out = copy.deepcopy(candidate)
    out["revision"] = int(candidate.get("revision", 0) or 0) + 1
    previous_set = _mechanism_set(candidate)
    accepted_ids = _strings(accepted_mechanism_ids)
    primary_id = _text(
        primary_mechanism_id
        if primary_mechanism_id is not None
        else previous_set.get("primary_mechanism_id")
    )
    supports = _strings(
        support_mechanism_ids
        if support_mechanism_ids is not None
        else previous_set.get("support_mechanism_ids", [])
    )
    coverage_reference = _coverage_assessment_reference(
        coverage_assessment_reference
        if coverage_assessment_reference is not None
        else previous_set.get("coverage_assessment_reference", {})
    )
    out["mechanism_set"] = {
        "mechanism_ids": _strings(mechanism_ids),
        "accepted_mechanism_ids": accepted_ids,
        "rejected_mechanism_ids": _strings(rejected_mechanism_ids),
        "pending_mechanism_id": _text(pending_mechanism_id),
        "primary_mechanism_id": primary_id,
        "support_mechanism_ids": [
            item for item in supports if item in accepted_ids and item != primary_id
        ],
        "coverage_assessment_reference": coverage_reference,
    }
    out.pop("mechanism_chain", None)
    control = dict(out.get("search_control", {}))
    if increment_stability:
        control["stable_rounds"] = int(control.get("stable_rounds", 0) or 0) + 1
    if final_repairs is not None:
        control["final_repairs"] = max(0, int(final_repairs))
    control["action"] = _text(action)
    control["action_reason"] = _text(action_reason)
    out["search_control"] = control
    out["frontier_signature"] = canonical_hash({"frontier": out.get("frontier", {})})
    out["candidate_revision_hash"] = _candidate_revision_hash(out)
    return out


def select_candidate_mechanisms(
    candidate: dict[str, Any],
    *,
    primary_mechanism_id: str,
    selected_mechanism_ids: list[str],
) -> dict[str, Any]:
    """Persist the Coverage Judge's primary/support selection as a new revision."""
    out = copy.deepcopy(candidate)
    mechanism_set = _mechanism_set(out)
    accepted = set(_strings(mechanism_set.get("accepted_mechanism_ids")))
    selected = _strings(selected_mechanism_ids)
    primary_id = _text(primary_mechanism_id)
    if not primary_id or primary_id not in selected:
        raise ValueError("coverage selection requires one selected primary mechanism")
    unknown = set(selected) - accepted
    if unknown:
        raise ValueError(
            f"coverage selection contains unaccepted mechanisms {sorted(unknown)!r}"
        )
    mechanism_set["primary_mechanism_id"] = primary_id
    mechanism_set["support_mechanism_ids"] = [
        item for item in selected if item != primary_id
    ]
    mechanism_set["coverage_assessment_reference"] = {}
    out["mechanism_set"] = mechanism_set
    out["revision"] = int(out.get("revision", 0) or 0) + 1
    out["candidate_revision_hash"] = _candidate_revision_hash(out)
    return out


def bind_candidate_coverage_assessment(
    candidate: dict[str, Any],
    assessment: dict[str, Any],
) -> dict[str, Any]:
    """Attach one current assessment without creating a candidate/hash cycle."""
    if assessment.get("candidate_reference") != _candidate_reference(candidate):
        raise ValueError("coverage assessment references a stale candidate revision")
    if assessment.get("status") != "current":
        raise ValueError("only a current coverage assessment may bind to a candidate")
    out = copy.deepcopy(candidate)
    bound_set = _mechanism_set(out)
    bound_set["coverage_assessment_reference"] = _coverage_assessment_reference(
        assessment
    )
    out["mechanism_set"] = bound_set
    out["candidate_revision_hash"] = _candidate_revision_hash(out)
    return out


def normalize_joint_mechanism(
    value: Any,
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
    candidate: dict[str, Any],
    mechanism_id: str,
    chain_position: int = 1,
    depends_on_mechanism_ids: list[str] | None = None,
    dependency_bindings: list[dict[str, Any]] | None = None,
    role: str | None = None,
    coverage_assessment: dict[str, Any] | None = None,
    previous: dict[str, Any] | None = None,
) -> dict[str, Any]:
    raw = dict(value) if isinstance(value, dict) else {}
    checks_raw = raw.get("validation_checks")
    if not isinstance(checks_raw, dict):
        checks_raw = raw.get("evidence")
    checks_raw = checks_raw if isinstance(checks_raw, dict) else {}
    interface_raw = raw.get("interface") if isinstance(raw.get("interface"), dict) else {}
    requires = _joint_capabilities(
        interface_raw.get("requires", []),
        default_kind="mechanism_output",
    )
    required_signatures = {
        _text(item.get("signature_hash")) for item in requires
    }
    for assumption_id in _strings(
        (candidate.get("frontier") or {}).get("base_assumption_ids")
    ):
        capability = _normalized_anchor_capability(anchor, assumption_id)
        if capability["signature_hash"] not in required_signatures:
            requires.append(capability)
            required_signatures.add(capability["signature_hash"])
    provides = _joint_capabilities(
        interface_raw.get("provides", []),
        default_kind="mechanism_output",
    )
    previous_revision = int((previous or {}).get("revision", 0) or 0)
    mechanism_role = _text(
        role or raw.get("role") or (previous or {}).get("role")
    ).lower()
    candidate_set = _mechanism_set(candidate)
    if mechanism_role not in JOINT_MECHANISM_ROLES:
        candidate_primary = _text(candidate_set.get("primary_mechanism_id"))
        mechanism_role = (
            "primary"
            if not candidate_primary or candidate_primary == mechanism_id
            else "support"
        )
    raw_bindings = (
        dependency_bindings
        if dependency_bindings is not None
        else raw.get("dependency_bindings", interface_raw.get("dependency_bindings", []))
    )
    bindings = _normalize_dependency_bindings(raw_bindings)
    dependency_ids = _strings(depends_on_mechanism_ids)
    if not bindings and coverage_assessment is not None:
        bindings = _dependency_bindings_from_assessment(
            requires,
            coverage_assessment=coverage_assessment,
            consumer_mechanism_id=mechanism_id,
        )
    if not bindings and dependency_ids:
        raw_requires = (
            interface_raw.get("requires")
            if isinstance(interface_raw.get("requires"), list)
            else []
        )
        for index, dependency_id in enumerate(dependency_ids):
            raw_input = (
                raw_requires[index]
                if index < len(raw_requires) and isinstance(raw_requires[index], dict)
                else {}
            )
            normalized_input = requires[index] if index < len(requires) else {}
            bindings.append(
                _normalize_dependency_binding(
                    {
                        "mechanism_id": dependency_id,
                        "mechanism_revision_hash": raw_input.get(
                            "producer_revision_hash", ""
                        ),
                        "output_id": raw_input.get(
                            "producer_output_id", normalized_input.get("id", "")
                        ),
                        "output_signature_hash": raw_input.get(
                            "producer_output_signature_hash",
                            normalized_input.get("signature_hash", ""),
                        ),
                        "input_id": normalized_input.get("id", ""),
                        "input_signature_hash": normalized_input.get(
                            "signature_hash", ""
                        ),
                    }
                )
            )
    if bindings:
        dependency_ids = _strings(
            [binding.get("mechanism_id") for binding in bindings]
        )
    assessment_reference = _coverage_assessment_reference(coverage_assessment)
    mechanism = {
        "id": str((previous or {}).get("id") or mechanism_id),
        "schema_version": JOINT_MECHANISM_SCHEMA_VERSION,
        "raw_seed_reference": {
            "id": _text(seed.get("id")),
            "revision_hash": canonical_hash(seed),
        },
        "target_anchor_reference": {
            "id": _text(anchor.get("id")),
            "anchor_hash": _text(anchor.get("anchor_hash")),
        },
        "candidate_id": _text(candidate.get("id")),
        "frontier_signature": frontier_signature(candidate),
        "role": mechanism_role,
        "proposal_index": max(1, int(chain_position)),
        "depends_on_mechanism_ids": dependency_ids,
        "dependency_bindings": bindings,
        "unresolved_input_signature_hashes": [
            _text(item.get("signature_hash"))
            for item in requires
            if item.get("kind") == "mechanism_output"
            and _text(item.get("signature_hash"))
            not in {
                _text(binding.get("input_signature_hash")) for binding in bindings
            }
        ],
        "coverage_assessment_reference": assessment_reference,
        "revision": previous_revision + 1,
        "title": _text(raw.get("title")) or f"Mechanism {chain_position}",
        "proof_object": _text(raw.get("proof_object")),
        "key_move": _text(raw.get("key_move")),
        "first_nonroutine_step": _text(raw.get("first_nonroutine_step")),
        "derived_steps": _records(
            raw.get("derived_steps"),
            fields=("id", "statement", "status", "basis"),
        ),
        "support_boundary": _support_boundary(raw.get("support_boundary")),
        "equations": _strings(raw.get("equations")),
        "interface": {
            "base_assumption_ids": _strings(
                (candidate.get("frontier") or {}).get("base_assumption_ids")
            ),
            "requires": requires,
            "provides": provides,
        },
        "validation_checks": {
            "toy_checks": _records(
                checks_raw.get("toy_checks"),
                fields=("id", "setup", "calculation", "outcome"),
            ),
            "counterexample_checks": _records(
                checks_raw.get("counterexample_checks"),
                fields=("id", "setup", "assumption_check", "outcome"),
            ),
            "failed_attempts": _records(
                checks_raw.get("failed_attempts"),
                fields=("id", "approach", "failure", "lesson"),
            ),
        },
        "status": "repairing" if previous is not None else "proposed",
        "metadata": copy.deepcopy(raw.get("metadata", {}))
        if isinstance(raw.get("metadata"), dict)
        else {},
    }
    mechanism["joint_mechanism_revision_hash"] = _semantic_hash(
        mechanism,
        ignored={"joint_mechanism_revision_hash", "status"},
    )
    return mechanism


def joint_mechanism_errors(
    mechanism: dict[str, Any],
    *,
    seed: dict[str, Any] | None = None,
    anchor: dict[str, Any] | None = None,
    candidate: dict[str, Any] | None = None,
    mechanisms: list[dict[str, Any]] | None = None,
    coverage_assessment: dict[str, Any] | None = None,
) -> list[str]:
    errors: list[str] = []
    if mechanism.get("schema_version") != JOINT_MECHANISM_SCHEMA_VERSION:
        errors.append(f"joint_mechanism.schema_version must be {JOINT_MECHANISM_SCHEMA_VERSION}")
    if not _text(mechanism.get("id")):
        errors.append("joint_mechanism.id is required")
    if mechanism.get("status") not in JOINT_MECHANISM_STATUSES:
        errors.append("joint_mechanism.status is invalid")
    raw_ref = mechanism.get("raw_seed_reference")
    raw_ref = raw_ref if isinstance(raw_ref, dict) else {}
    if seed is not None and raw_ref != {
        "id": _text(seed.get("id")),
        "revision_hash": canonical_hash(seed),
    }:
        errors.append("joint_mechanism raw seed reference is stale")
    anchor_ref = mechanism.get("target_anchor_reference")
    anchor_ref = anchor_ref if isinstance(anchor_ref, dict) else {}
    if anchor is not None and anchor_ref != {
        "id": _text(anchor.get("id")),
        "anchor_hash": _text(anchor.get("anchor_hash")),
    }:
        errors.append("joint_mechanism target anchor reference is stale")
    if candidate is not None:
        if _text(mechanism.get("candidate_id")) != _text(candidate.get("id")):
            errors.append("joint_mechanism references the wrong candidate")
        if _text(mechanism.get("frontier_signature")) != frontier_signature(candidate):
            errors.append("joint_mechanism frontier reference is stale")
    if mechanism.get("role") not in JOINT_MECHANISM_ROLES:
        errors.append("joint_mechanism.role must be primary or support")
    try:
        if int(mechanism.get("proposal_index", 0)) < 1:
            errors.append("joint_mechanism.proposal_index must be positive")
    except (TypeError, ValueError):
        errors.append("joint_mechanism.proposal_index must be an integer")
    depends = mechanism.get("depends_on_mechanism_ids")
    if not isinstance(depends, list):
        errors.append("joint_mechanism.depends_on_mechanism_ids must be an array")
    elif len(depends) != len(set(_strings(depends))):
        errors.append("joint_mechanism dependencies must be unique")
    bindings = mechanism.get("dependency_bindings")
    if not isinstance(bindings, list):
        errors.append("joint_mechanism.dependency_bindings must be an array")
        bindings = []
    else:
        binding_keys: set[tuple[str, str]] = set()
        for index, binding in enumerate(bindings):
            binding_errors = _dependency_binding_errors(
                binding,
                path=f"joint_mechanism.dependency_bindings[{index}]",
            )
            errors.extend(binding_errors)
            if isinstance(binding, dict):
                key = (
                    _text(binding.get("mechanism_id")),
                    _text(binding.get("input_signature_hash")),
                )
                if key in binding_keys:
                    errors.append("joint_mechanism dependency bindings must be unique")
                binding_keys.add(key)
        binding_ids = _strings(
            [item.get("mechanism_id") for item in bindings if isinstance(item, dict)]
        )
        if _strings(depends) != binding_ids:
            errors.append(
                "joint_mechanism depends_on_mechanism_ids must match dependency bindings"
            )
    for field in (
        "title",
        "proof_object",
        "key_move",
        "first_nonroutine_step",
    ):
        if not _text(mechanism.get(field)):
            errors.append(f"joint_mechanism.{field} is required")
    if not isinstance(mechanism.get("derived_steps"), list) or not mechanism.get("derived_steps"):
        errors.append("joint_mechanism.derived_steps requires at least one step")
    boundary = mechanism.get("support_boundary")
    boundary = boundary if isinstance(boundary, dict) else {}
    for field in (
        "supported_claim",
        "noncoverage_statement",
        "correctness_scope",
    ):
        if not _text(boundary.get(field)):
            errors.append(f"joint_mechanism.support_boundary.{field} is required")
    excluded_core_ids = _strings(boundary.get("excluded_core_ids"))
    if not excluded_core_ids:
        errors.append(
            "joint_mechanism.support_boundary.excluded_core_ids must name at least one open core"
        )
    if candidate is not None:
        known_core_ids = {
            _text(item.get("id"))
            for item in ((candidate.get("frontier") or {}).get("unresolved_cores") or [])
            if isinstance(item, dict)
        }
        unknown_core_ids = set(excluded_core_ids) - known_core_ids
        if unknown_core_ids:
            errors.append(
                "joint_mechanism support boundary names unknown unresolved cores "
                f"{sorted(unknown_core_ids)!r}"
            )
    if not isinstance(mechanism.get("equations"), list):
        errors.append("joint_mechanism.equations must be an array")
    interface = mechanism.get("interface")
    interface = interface if isinstance(interface, dict) else {}
    base_assumption_ids = _strings(interface.get("base_assumption_ids"))
    if candidate is not None and base_assumption_ids != _strings(
        (candidate.get("frontier") or {}).get("base_assumption_ids")
    ):
        errors.append("joint_mechanism interface base assumptions are stale")
    requires = interface.get("requires")
    if not isinstance(requires, list):
        errors.append("joint_mechanism.interface.requires must be an array")
        requires = []
    errors.extend(
        _joint_capability_errors(
            requires,
            path="joint_mechanism.interface.requires",
            allowed_kinds=JOINT_CAPABILITY_KINDS,
        )
    )
    require_signatures = {
        _text(item.get("signature_hash"))
        for item in requires
        if isinstance(item, dict)
    }
    for binding in bindings:
        if isinstance(binding, dict) and _text(
            binding.get("input_signature_hash")
        ) not in require_signatures:
            errors.append(
                "joint_mechanism dependency binding does not match an interface input"
            )
    bound_signatures = {
        _text(item.get("input_signature_hash"))
        for item in bindings
        if isinstance(item, dict)
    }
    expected_unresolved = [
        _text(item.get("signature_hash"))
        for item in requires
        if isinstance(item, dict)
        and item.get("kind") == "mechanism_output"
        and _text(item.get("signature_hash")) not in bound_signatures
    ]
    if _strings(mechanism.get("unresolved_input_signature_hashes")) != _strings(
        expected_unresolved
    ):
        errors.append("joint_mechanism unresolved input signatures are stale")
    if anchor is not None:
        allowed_anchor_ids = (
            set(
                _strings(
                    (candidate.get("frontier") or {}).get("base_assumption_ids")
                )
            )
            if candidate is not None
            else {
                _text(item.get("id"))
                for item in anchor.get("assumption_boundary", [])
                if isinstance(item, dict) and _text(item.get("id"))
            }
        )
        for item in requires:
            if not isinstance(item, dict) or item.get("kind") != "anchor_assumption":
                continue
            assumption_id = _text(item.get("id"))
            if assumption_id not in allowed_anchor_ids:
                errors.append(
                    "joint_mechanism interface requires an unauthorized anchor assumption"
                )
                continue
            expected_anchor = _normalized_anchor_capability(anchor, assumption_id)
            if item != expected_anchor:
                errors.append(
                    "joint_mechanism anchor assumption must exactly match the "
                    "candidate-selected target anchor capability"
                )
    provides = interface.get("provides")
    if not isinstance(provides, list) or len(provides) != 1:
        errors.append("joint_mechanism.interface.provides must contain exactly one output")
    if isinstance(provides, list):
        errors.extend(
            _joint_capability_errors(
                provides,
                path="joint_mechanism.interface.provides",
                allowed_kinds={"mechanism_output"},
            )
        )
        if candidate is not None and len(provides) == 1:
            target = _candidate_target_capability(candidate)
            if _same_capability(provides[0], target):
                errors.append(
                    "joint_mechanism output must support the candidate, not provide its target"
                )
            core_ids = {
                _text(item.get("id"))
                for item in ((candidate.get("frontier") or {}).get("unresolved_cores") or [])
                if isinstance(item, dict)
            }
            if _text(provides[0].get("id")) in core_ids:
                errors.append(
                    "joint_mechanism output must not provide an unresolved core"
                )
            core_statements = {
                _normalized_capability_statement(item)
                for item in (
                    (candidate.get("frontier") or {}).get("unresolved_cores") or []
                )
                if isinstance(item, dict)
            }
            if _normalized_capability_statement(provides[0]) in core_statements:
                errors.append(
                    "joint_mechanism output must not restate an unresolved core under a new ID"
                )
    assessment_reference = mechanism.get("coverage_assessment_reference")
    if not isinstance(assessment_reference, dict):
        errors.append("joint_mechanism.coverage_assessment_reference must be an object")
    elif coverage_assessment is not None and assessment_reference != (
        _coverage_assessment_reference(coverage_assessment)
    ):
        errors.append("joint_mechanism coverage assessment reference is stale")
    checks = mechanism.get("validation_checks")
    checks = checks if isinstance(checks, dict) else {}
    requirements = {
        "toy_checks": ("id", "setup", "calculation", "outcome"),
        "counterexample_checks": ("id", "setup", "assumption_check", "outcome"),
        "failed_attempts": ("id", "approach", "failure", "lesson"),
    }
    for field, required in requirements.items():
        values = checks.get(field)
        if not isinstance(values, list):
            errors.append(f"joint_mechanism.validation_checks.{field} must be an array")
            continue
        for index, item in enumerate(values):
            if not isinstance(item, dict) or any(not _text(item.get(key)) for key in required):
                errors.append(
                    f"joint_mechanism.validation_checks.{field}[{index}] requires "
                    + ", ".join(required)
                )
    for field in ("toy_checks", "counterexample_checks"):
        if not checks.get(field):
            errors.append(f"joint_mechanism.validation_checks.{field} is required")
    if "evidence" in mechanism or _contains_legacy_audit_field(mechanism):
        errors.append("joint_mechanism contains forbidden evidence or provenance fields")
    expected_hash = _semantic_hash(
        mechanism,
        ignored={"joint_mechanism_revision_hash", "status"},
    )
    if _text(mechanism.get("joint_mechanism_revision_hash")) != expected_hash:
        errors.append("joint_mechanism revision hash is stale")
    if mechanisms is not None and candidate is not None:
        errors.extend(
            joint_mechanism_dependency_errors(
                mechanism,
                candidate=candidate,
                mechanisms=mechanisms,
            )
        )
    if coverage_assessment is not None:
        metadata = mechanism.get("metadata")
        metadata = metadata if isinstance(metadata, dict) else {}
        if _text(metadata.get("responds_to_coverage_assessment_id")) != _text(
            coverage_assessment.get("id")
        ):
            errors.append(
                "joint_mechanism metadata must reference the coverage assessment id"
            )
        if _text(metadata.get("responds_to_coverage_assessment_hash")) != _text(
            coverage_assessment.get("assessment_hash")
        ):
            errors.append(
                "joint_mechanism metadata must reference the coverage assessment hash"
            )
        if not _text(metadata.get("coverage_request_rationale")):
            errors.append(
                "joint_mechanism metadata coverage_request_rationale is required"
            )
    return list(dict.fromkeys(errors))


def joint_mechanism_repair_invariant_errors(
    repaired: dict[str, Any], *, previous: dict[str, Any]
) -> list[str]:
    """Reject repair responses that change lineage or the published interface."""
    errors: list[str] = []
    for field in (
        "id",
        "raw_seed_reference",
        "target_anchor_reference",
        "candidate_id",
        "frontier_signature",
        "role",
        "proposal_index",
        "depends_on_mechanism_ids",
        "dependency_bindings",
        "coverage_assessment_reference",
    ):
        if repaired.get(field) != previous.get(field):
            errors.append(f"joint mechanism repair must preserve {field}")
    repaired_interface = (
        repaired.get("interface")
        if isinstance(repaired.get("interface"), dict)
        else {}
    )
    previous_interface = (
        previous.get("interface")
        if isinstance(previous.get("interface"), dict)
        else {}
    )
    if repaired_interface.get("base_assumption_ids") != previous_interface.get(
        "base_assumption_ids"
    ):
        errors.append("joint mechanism repair must preserve base assumptions")
    if repaired_interface.get("requires") != previous_interface.get("requires"):
        errors.append("joint mechanism repair must preserve its required capabilities")
    if repaired_interface.get("provides") != previous_interface.get("provides"):
        errors.append("joint mechanism repair must preserve its output capability")
    return list(dict.fromkeys(errors))


def bind_joint_mechanism_dependencies(
    mechanism: dict[str, Any],
    *,
    candidate: dict[str, Any],
    mechanisms: list[dict[str, Any]],
) -> dict[str, Any]:
    """Bind each resolvable mechanism input to one accepted producer revision.

    Missing producers remain explicit in ``unresolved_input_signature_hashes`` so
    a target-facing primary can be reviewed conditionally before support search.
    If accepted producers expose the same signature, candidate acceptance order
    deterministically selects the producer and keeps resume behavior stable.
    """
    out = copy.deepcopy(mechanism)
    accepted_ids = _strings(
        _mechanism_set(candidate).get("accepted_mechanism_ids")
    )
    latest_by_id = {
        _text(item.get("id")): item
        for item in mechanisms
        if isinstance(item, dict)
        and _text(item.get("id")) != _text(mechanism.get("id"))
    }
    current = {
        mechanism_id: latest_by_id[mechanism_id]
        for mechanism_id in accepted_ids
        if mechanism_id in latest_by_id
    }
    providers: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = {}
    for producer in current.values():
        interface = producer.get("interface")
        interface = interface if isinstance(interface, dict) else {}
        for output in interface.get("provides", []):
            if not isinstance(output, dict):
                continue
            signature = _text(output.get("signature_hash"))
            if signature:
                providers.setdefault(signature, []).append((producer, output))

    interface = out.get("interface")
    interface = interface if isinstance(interface, dict) else {}
    bindings: list[dict[str, str]] = []
    unresolved: list[str] = []
    for required in interface.get("requires", []):
        if not isinstance(required, dict) or required.get("kind") != "mechanism_output":
            continue
        signature = _text(required.get("signature_hash"))
        matches = providers.get(signature, [])
        if not matches:
            if signature:
                unresolved.append(signature)
            continue
        producer, output = matches[0]
        bindings.append(
            _normalize_dependency_binding(
                {
                    "mechanism_id": producer.get("id", ""),
                    "mechanism_revision_hash": producer.get(
                        "joint_mechanism_revision_hash", ""
                    ),
                    "output_id": output.get("id", ""),
                    "output_signature_hash": output.get("signature_hash", ""),
                    "input_id": required.get("id", ""),
                    "input_signature_hash": required.get("signature_hash", ""),
                }
            )
        )
    out["dependency_bindings"] = bindings
    out["depends_on_mechanism_ids"] = _strings(
        [item.get("mechanism_id") for item in bindings]
    )
    out["unresolved_input_signature_hashes"] = _strings(unresolved)
    out["joint_mechanism_revision_hash"] = _semantic_hash(
        out,
        ignored={"joint_mechanism_revision_hash", "status"},
    )
    return out


def joint_mechanism_dependency_errors(
    mechanism: dict[str, Any],
    *,
    candidate: dict[str, Any],
    mechanisms: list[dict[str, Any]],
    require_all: bool = False,
) -> list[str]:
    """Validate producer revisions and exact capability signatures."""
    errors: list[str] = []
    accepted_ids = set(
        _strings(_mechanism_set(candidate).get("accepted_mechanism_ids"))
    )
    by_id = {
        _text(item.get("id")): item
        for item in mechanisms
        if isinstance(item, dict) and _text(item.get("id"))
    }
    requires = {
        _text(item.get("signature_hash")): item
        for item in (mechanism.get("interface") or {}).get("requires", [])
        if isinstance(item, dict) and item.get("kind") == "mechanism_output"
    }
    bound: set[str] = set()
    for binding in mechanism.get("dependency_bindings", []):
        if not isinstance(binding, dict):
            continue
        producer_id = _text(binding.get("mechanism_id"))
        producer = by_id.get(producer_id)
        if producer_id not in accepted_ids or producer is None:
            errors.append(
                f"joint_mechanism dependency {producer_id!r} is not an accepted mechanism"
            )
            continue
        if _text(binding.get("mechanism_revision_hash")) != _text(
            producer.get("joint_mechanism_revision_hash")
        ):
            errors.append(
                f"joint_mechanism dependency {producer_id!r} revision is stale"
            )
        outputs = {
            _text(item.get("signature_hash")): item
            for item in (producer.get("interface") or {}).get("provides", [])
            if isinstance(item, dict)
        }
        output_signature = _text(binding.get("output_signature_hash"))
        output = outputs.get(output_signature)
        if output is None or _text(output.get("id")) != _text(binding.get("output_id")):
            errors.append(
                f"joint_mechanism dependency {producer_id!r} output binding is stale"
            )
        input_signature = _text(binding.get("input_signature_hash"))
        if input_signature not in requires:
            errors.append(
                f"joint_mechanism dependency {producer_id!r} input binding is unknown"
            )
        elif output_signature != input_signature:
            errors.append(
                f"joint_mechanism dependency {producer_id!r} output does not satisfy its input"
            )
        bound.add(input_signature)
    unresolved = set(requires) - bound
    if set(_strings(mechanism.get("unresolved_input_signature_hashes"))) != unresolved:
        errors.append("joint_mechanism unresolved input bindings are stale")
    if require_all and unresolved:
        errors.append(
            "joint_mechanism has unresolved mechanism inputs "
            f"{sorted(unresolved)!r}"
        )
    return list(dict.fromkeys(errors))


def build_mechanism_acceptance_receipt(
    mechanism: dict[str, Any],
    *,
    candidate: dict[str, Any],
    anchor: dict[str, Any],
    critic_decision: dict[str, Any],
    dependency_receipt_ids: list[str],
    validation_mode: str,
    dependency_bindings: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    receipt = {
        "id": (
            f"mechanism-receipt::{mechanism.get('id', '')}::"
            f"{mechanism.get('joint_mechanism_revision_hash', '')}"
        ),
        "schema_version": MECHANISM_ACCEPTANCE_RECEIPT_SCHEMA_VERSION,
        "mechanism_reference": {
            "id": _text(mechanism.get("id")),
            "revision": int(mechanism.get("revision", 0) or 0),
            "revision_hash": _text(mechanism.get("joint_mechanism_revision_hash")),
        },
        "candidate_id": _text(candidate.get("id")),
        "target_anchor_hash": _text(anchor.get("anchor_hash")),
        "frontier_signature": frontier_signature(candidate),
        "dependency_receipt_ids": _strings(dependency_receipt_ids),
        "dependency_bindings": _normalize_dependency_bindings(
            dependency_bindings
            if dependency_bindings is not None
            else mechanism.get("dependency_bindings", [])
        ),
        "critic_decision_hash": canonical_hash(critic_decision),
        "validation_mode": _text(validation_mode),
        "acceptance_state": (
            "fixture" if _text(validation_mode) == "dry_run" else "accepted"
        ),
        "epistemic_status": "accepted_candidate",
        "status": "current",
    }
    receipt["receipt_hash"] = canonical_runtime_hash(
        {
            key: item
            for key, item in receipt.items()
            if key not in {"receipt_hash", "status", "metadata"}
        }
    )
    return receipt


def mechanism_acceptance_receipt_errors(
    receipt: dict[str, Any],
    *,
    mechanism: dict[str, Any],
    candidate: dict[str, Any],
    anchor: dict[str, Any],
    critic_decision: dict[str, Any] | None = None,
    dependency_receipt_ids: list[str] | None = None,
    dependency_bindings: list[dict[str, Any]] | None = None,
) -> list[str]:
    errors = mechanism_acceptance_receipt_envelope_errors(receipt)
    expected_reference = {
        "id": _text(mechanism.get("id")),
        "revision": int(mechanism.get("revision", 0) or 0),
        "revision_hash": _text(mechanism.get("joint_mechanism_revision_hash")),
    }
    if receipt.get("mechanism_reference") != expected_reference:
        errors.append("mechanism acceptance receipt reference is stale")
    if _text(receipt.get("candidate_id")) != _text(candidate.get("id")):
        errors.append("mechanism acceptance receipt candidate is stale")
    if _text(receipt.get("target_anchor_hash")) != _text(anchor.get("anchor_hash")):
        errors.append("mechanism acceptance receipt anchor is stale")
    if _text(receipt.get("frontier_signature")) != frontier_signature(candidate):
        errors.append("mechanism acceptance receipt frontier is stale")
    if dependency_receipt_ids is not None and _strings(
        receipt.get("dependency_receipt_ids")
    ) != _strings(dependency_receipt_ids):
        errors.append("mechanism acceptance receipt dependencies are stale")
    expected_bindings = _normalize_dependency_bindings(
        dependency_bindings
        if dependency_bindings is not None
        else mechanism.get("dependency_bindings", [])
    )
    if receipt.get("dependency_bindings") != expected_bindings:
        errors.append("mechanism acceptance receipt dependency bindings are stale")
    if critic_decision is not None:
        if critic_decision.get("decision") != "promote":
            errors.append("mechanism acceptance receipt requires a promote decision")
        if _text(receipt.get("critic_decision_hash")) != canonical_hash(critic_decision):
            errors.append("mechanism acceptance receipt critic decision is stale")
    return list(dict.fromkeys(errors))


def mechanism_acceptance_receipt_envelope_errors(
    receipt: dict[str, Any],
) -> list[str]:
    """Validate receipt identity and self-hash without requiring current lineage."""
    errors: list[str] = []
    if receipt.get("schema_version") != MECHANISM_ACCEPTANCE_RECEIPT_SCHEMA_VERSION:
        errors.append(
            "mechanism_acceptance_receipt.schema_version must be "
            f"{MECHANISM_ACCEPTANCE_RECEIPT_SCHEMA_VERSION}"
        )
    reference = receipt.get("mechanism_reference")
    reference = reference if isinstance(reference, dict) else {}
    if not _text(reference.get("id")):
        errors.append("mechanism acceptance receipt mechanism id is required")
    try:
        if int(reference.get("revision", 0) or 0) < 1:
            errors.append("mechanism acceptance receipt revision must be positive")
    except (TypeError, ValueError):
        errors.append("mechanism acceptance receipt revision must be an integer")
    if not _text(reference.get("revision_hash")):
        errors.append("mechanism acceptance receipt mechanism revision hash is required")
    expected_id = (
        f"mechanism-receipt::{_text(reference.get('id'))}::"
        f"{_text(reference.get('revision_hash'))}"
    )
    if _text(receipt.get("id")) != expected_id:
        errors.append("mechanism acceptance receipt id is stale")
    for field in (
        "candidate_id",
        "target_anchor_hash",
        "frontier_signature",
        "critic_decision_hash",
    ):
        if not _text(receipt.get(field)):
            errors.append(f"mechanism acceptance receipt {field} is required")
    dependencies = receipt.get("dependency_receipt_ids")
    if not isinstance(dependencies, list):
        errors.append("mechanism acceptance receipt dependencies must be an array")
    elif any(
        not isinstance(item, str) or not item.strip() for item in dependencies
    ) or len(dependencies) != len(set(dependencies)):
        errors.append("mechanism acceptance receipt dependencies must be unique strings")
    bindings = receipt.get("dependency_bindings")
    if not isinstance(bindings, list):
        errors.append("mechanism acceptance receipt dependency bindings must be an array")
    else:
        for index, binding in enumerate(bindings):
            errors.extend(
                _dependency_binding_errors(
                    binding,
                    path=f"mechanism_acceptance_receipt.dependency_bindings[{index}]",
                )
            )
        if isinstance(dependencies, list) and len(dependencies) != len(
            {
                _text(item.get("mechanism_id"))
                for item in bindings
                if isinstance(item, dict)
            }
        ):
            errors.append(
                "mechanism acceptance receipt must bind one dependency receipt per producer"
            )
    if receipt.get("validation_mode") not in {"dry_run", "live"}:
        errors.append("mechanism acceptance receipt validation mode is invalid")
    expected_acceptance = (
        "fixture" if receipt.get("validation_mode") == "dry_run" else "accepted"
    )
    if receipt.get("acceptance_state") != expected_acceptance:
        errors.append("mechanism acceptance receipt trust labels are inconsistent")
    if receipt.get("epistemic_status") != "accepted_candidate":
        errors.append("mechanism acceptance receipt epistemic status is invalid")
    if receipt.get("status") not in {"current", "invalidated"}:
        errors.append("mechanism acceptance receipt status is invalid")
    expected_hash = canonical_runtime_hash(
        {
            key: item
            for key, item in receipt.items()
            if key not in {"receipt_hash", "status", "metadata"}
        }
    )
    if _text(receipt.get("receipt_hash")) != expected_hash:
        errors.append("mechanism acceptance receipt hash is stale")
    return list(dict.fromkeys(errors))


def normalize_joint_coverage_assessment(
    value: Any,
    *,
    candidate: dict[str, Any],
    mechanisms: list[dict[str, Any]],
    attempt: int,
    seed: dict[str, Any] | None = None,
    anchor: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Normalize one planner judgment over a candidate-local mechanism set."""
    del seed, anchor
    raw = dict(value) if isinstance(value, dict) else {}
    mechanism_set = _mechanism_set(candidate)
    accepted_ids = _strings(mechanism_set.get("accepted_mechanism_ids"))
    by_id = {
        _text(item.get("id")): item
        for item in mechanisms
        if isinstance(item, dict) and _text(item.get("id"))
    }
    raw_steps = [
        item for item in raw.get("composition_steps", []) if isinstance(item, dict)
    ]
    selected_ids = (
        _strings([item.get("mechanism_id") for item in raw_steps])
        if raw_steps
        else _strings(raw.get("selected_mechanism_ids") or accepted_ids)
    )
    primary_id = selected_ids[-1] if selected_ids else ""
    if not raw_steps:
        raw_steps = [
            {
                "mechanism_id": mechanism_id,
                "composition_claim": "Apply the accepted mechanism at its typed interface.",
            }
            for mechanism_id in selected_ids
        ]
    steps: list[dict[str, Any]] = []
    for index, raw_step in enumerate(raw_steps, start=1):
        mechanism_id = _text(raw_step.get("mechanism_id"))
        mechanism = by_id.get(mechanism_id, {})
        interface = (
            mechanism.get("interface")
            if isinstance(mechanism.get("interface"), dict)
            else {}
        )
        steps.append(
            {
                "order": index,
                "mechanism_id": mechanism_id,
                "consumes": copy.deepcopy(interface.get("requires", [])),
                "produces": copy.deepcopy(interface.get("provides", [])),
                "dependency_bindings": copy.deepcopy(
                    mechanism.get("dependency_bindings", [])
                ),
                "composition_claim": _text(raw_step.get("composition_claim")),
            }
        )
    required, covered, missing = _joint_coverage_capability_sets(
        candidate,
        steps,
    )
    decision = _text(raw.get("decision")).lower()
    brief_raw = (
        raw.get("next_support_brief")
        if isinstance(raw.get("next_support_brief"), dict)
        else {}
    )
    available_input_ids = _strings(
        [
            *[
                _text(item.get("id"))
                for item in covered
                if isinstance(item, dict)
            ],
            *_strings(
                (candidate.get("frontier") or {}).get("base_assumption_ids")
            ),
        ]
    )
    first_missing = missing[0] if missing else {}
    next_brief = {
        "gap_id": _text(first_missing.get("id")) or (
            f"support-gap::{candidate.get('id', '')}"
        ),
        "gap_statement": _text(brief_raw.get("gap_statement"))
        or _text(first_missing.get("statement")),
        "suggested_kind": _text(brief_raw.get("suggested_kind")).lower(),
        "available_input_capability_ids": available_input_ids,
        "recommended_input_capability_ids": list(available_input_ids),
        "success_condition": _text(brief_raw.get("success_condition")),
        "nonredundancy_requirement": _text(
            brief_raw.get("nonredundancy_requirement")
        ),
    }
    if decision != "insufficient_support":
        next_brief = {
            "gap_id": "",
            "gap_statement": "",
            "suggested_kind": "",
            "available_input_capability_ids": [],
            "recommended_input_capability_ids": [],
            "success_condition": "",
            "nonredundancy_requirement": "",
        }
    frontier_raw = (
        raw.get("frontier_audit")
        if isinstance(raw.get("frontier_audit"), dict)
        else {}
    )
    semantic_raw = (
        raw.get("semantic_reduction_audit")
        if isinstance(raw.get("semantic_reduction_audit"), dict)
        else {}
    )
    support_raw = (
        raw.get("support_assessment")
        if isinstance(raw.get("support_assessment"), dict)
        else {}
    )
    unresolved_cores = copy.deepcopy(
        (candidate.get("frontier") or {}).get("unresolved_cores", [])
    )
    if decision == "full_coverage":
        unresolved_cores = []
    checked_bindings = _normalize_dependency_bindings(
        [
            binding
            for step in steps
            for binding in step.get("dependency_bindings", [])
            if isinstance(binding, dict)
        ]
    )
    semantic_outcome = {
        "insufficient_support": "insufficient_support",
        "substantive_partial": "substantive_partial",
        "full_coverage": "full_coverage",
    }.get(decision, _text(semantic_raw.get("outcome")).lower())
    support_outcome = {
        "insufficient_support": "insufficient",
        "substantive_partial": "substantive_partial",
        "full_coverage": "complete",
    }.get(decision, _text(support_raw.get("outcome")).lower())
    assessment = {
        "id": (
            f"coverage::{candidate.get('id', '')}::"
            f"revision-{int(candidate.get('revision', 0) or 0)}::"
            f"attempt-{max(1, int(attempt))}"
        ),
        "schema_version": JOINT_COVERAGE_ASSESSMENT_SCHEMA_VERSION,
        "candidate_reference": _candidate_reference(candidate),
        "frontier_signature": frontier_signature(candidate),
        "attempt": max(1, int(attempt)),
        "decision": decision,
        "decision_reason": _text(raw.get("decision_reason")),
        "strongest_objection": _text(raw.get("strongest_objection")),
        "split_rationale": _text(raw.get("split_rationale")),
        "resolution_kind": _text(raw.get("resolution_kind") or "none").lower(),
        "resolution_summary": _text(raw.get("resolution_summary")),
        "primary_mechanism_id": primary_id,
        "selected_mechanism_ids": selected_ids,
        "accepted_mechanism_revision_hashes": {
            mechanism_id: _text(
                by_id.get(mechanism_id, {}).get("joint_mechanism_revision_hash")
            )
            for mechanism_id in accepted_ids
        },
        "mechanism_revision_hashes": {
            mechanism_id: _text(
                by_id.get(mechanism_id, {}).get("joint_mechanism_revision_hash")
            )
            for mechanism_id in selected_ids
        },
        "composition_steps": steps,
        "required_capabilities": required,
        "covered_capabilities": covered,
        "missing_capabilities": missing,
        "next_support_brief": next_brief,
        "unresolved_cores": _normalize_unresolved_cores(unresolved_cores),
        "support_assessment": {
            "outcome": support_outcome,
            "supported_path": _text(support_raw.get("supported_path")),
            "substantive_contribution": _text(
                support_raw.get("substantive_contribution")
            ),
            "nonredundancy_check": _text(support_raw.get("nonredundancy_check")),
        },
        "frontier_audit": {
            "outcome": _text(frontier_raw.get("outcome")).lower(),
            "reason": _text(frontier_raw.get("reason")),
            "semantic_delta": _strings(frontier_raw.get("semantic_delta")),
        },
        "semantic_reduction_audit": {
            "outcome": semantic_outcome,
            "checked_mechanism_ids": list(selected_ids),
            "checked_dependency_bindings": checked_bindings,
            "target_path": _text(semantic_raw.get("target_path")),
            "hidden_moves": (
                [
                    _text(item.get("statement"))
                    for item in unresolved_cores
                    if isinstance(item, dict)
                ]
                if decision == "substantive_partial"
                else []
            ),
        },
        "status": "candidate",
    }
    assessment["assessment_hash"] = _semantic_hash(
        assessment,
        ignored={"assessment_hash", "status"},
    )
    return assessment


def joint_coverage_assessment_errors(
    assessment: dict[str, Any],
    *,
    candidate: dict[str, Any],
    mechanisms: list[dict[str, Any]],
) -> list[str]:
    """Fail closed on support relevance, open-core lineage, and interface replay."""
    errors: list[str] = []
    if assessment.get("schema_version") != JOINT_COVERAGE_ASSESSMENT_SCHEMA_VERSION:
        errors.append(
            "joint_coverage_assessment.schema_version must be "
            f"{JOINT_COVERAGE_ASSESSMENT_SCHEMA_VERSION}"
        )
    if assessment.get("candidate_reference") != _candidate_reference(candidate):
        errors.append("joint coverage assessment candidate reference is stale")
    if _text(assessment.get("frontier_signature")) != frontier_signature(candidate):
        errors.append("joint coverage assessment frontier signature is stale")
    try:
        if int(assessment.get("attempt", 0) or 0) < 1:
            errors.append("joint coverage assessment attempt must be positive")
    except (TypeError, ValueError):
        errors.append("joint coverage assessment attempt must be an integer")
    decision = _text(assessment.get("decision"))
    if decision not in JOINT_COVERAGE_DECISIONS:
        errors.append("joint coverage assessment decision is invalid")
    if assessment.get("status") not in JOINT_COVERAGE_STATUSES:
        errors.append("joint coverage assessment status is invalid")
    if not _text(assessment.get("decision_reason")):
        errors.append("joint_coverage_assessment.decision_reason is required")
    if decision not in {"substantive_partial", "full_coverage"} and not _text(
        assessment.get("strongest_objection")
    ):
        errors.append(
            "joint_coverage_assessment.strongest_objection is required for "
            f"{decision or 'an invalid decision'}"
        )

    mechanism_set = _mechanism_set(candidate)
    accepted_ids = set(_strings(mechanism_set.get("accepted_mechanism_ids")))
    selected = assessment.get("selected_mechanism_ids")
    if not isinstance(selected, list) or not selected:
        errors.append("joint coverage assessment selected mechanisms are required")
        selected_ids: list[str] = []
    else:
        selected_ids = _strings(selected)
        if len(selected_ids) != len(selected):
            errors.append("joint coverage assessment selected mechanisms must be unique strings")
    unknown_selected = set(selected_ids) - accepted_ids
    if unknown_selected:
        errors.append(
            "joint coverage assessment selects unaccepted mechanisms "
            f"{sorted(unknown_selected)!r}"
        )
    primary_id = _text(assessment.get("primary_mechanism_id"))
    if not primary_id or primary_id not in selected_ids:
        errors.append("joint coverage assessment primary must be selected")
    by_id = {
        _text(item.get("id")): item
        for item in mechanisms
        if isinstance(item, dict) and _text(item.get("id"))
    }
    stored_hashes = assessment.get("mechanism_revision_hashes")
    if not isinstance(stored_hashes, dict):
        errors.append("joint coverage assessment mechanism revision hashes are required")
        stored_hashes = {}
    for mechanism_id in selected_ids:
        mechanism = by_id.get(mechanism_id)
        if mechanism is None:
            errors.append(
                f"joint coverage assessment cannot resolve mechanism {mechanism_id!r}"
            )
            continue
        if mechanism.get("status") != "accepted":
            errors.append(
                f"joint coverage assessment mechanism {mechanism_id!r} is not accepted"
            )
        if _text(stored_hashes.get(mechanism_id)) != _text(
            mechanism.get("joint_mechanism_revision_hash")
        ):
            errors.append(
                f"joint coverage assessment mechanism {mechanism_id!r} revision is stale"
            )

    accepted_hashes = assessment.get("accepted_mechanism_revision_hashes")
    if not isinstance(accepted_hashes, dict):
        errors.append(
            "joint coverage assessment accepted mechanism revision hashes are required"
        )
        accepted_hashes = {}
    if set(accepted_hashes) != accepted_ids:
        errors.append(
            "joint coverage assessment accepted mechanism revision set is stale"
        )
    for mechanism_id in sorted(accepted_ids):
        mechanism = by_id.get(mechanism_id)
        if mechanism is None:
            errors.append(
                f"joint coverage assessment cannot resolve accepted mechanism {mechanism_id!r}"
            )
            continue
        if mechanism.get("status") != "accepted":
            errors.append(
                "joint coverage assessment accepted mechanism "
                f"{mechanism_id!r} is not accepted"
            )
        if _text(accepted_hashes.get(mechanism_id)) != _text(
            mechanism.get("joint_mechanism_revision_hash")
        ):
            errors.append(
                "joint coverage assessment accepted mechanism "
                f"{mechanism_id!r} revision is stale"
            )

    steps = assessment.get("composition_steps")
    if not isinstance(steps, list) or not steps:
        errors.append("joint coverage assessment composition steps are required")
        steps = []
    step_ids: list[str] = []
    for index, step in enumerate(steps, start=1):
        if not isinstance(step, dict):
            errors.append(f"joint coverage assessment composition step {index} is invalid")
            continue
        mechanism_id = _text(step.get("mechanism_id"))
        step_ids.append(mechanism_id)
        if step.get("order") != index:
            errors.append("joint coverage assessment composition order is not canonical")
        if not _text(step.get("composition_claim")):
            errors.append(
                f"joint coverage assessment composition step {index} requires a claim"
            )
        mechanism = by_id.get(mechanism_id, {})
        interface = (
            mechanism.get("interface")
            if isinstance(mechanism.get("interface"), dict)
            else {}
        )
        if not _same_capability_list(step.get("consumes", []), interface.get("requires", [])):
            errors.append(
                f"joint coverage assessment step {mechanism_id!r} changes required inputs"
            )
        if not _same_capability_list(step.get("produces", []), interface.get("provides", [])):
            errors.append(
                f"joint coverage assessment step {mechanism_id!r} changes outputs"
            )
        if step.get("dependency_bindings") != mechanism.get("dependency_bindings", []):
            errors.append(
                f"joint coverage assessment step {mechanism_id!r} changes dependency bindings"
            )
    if len(step_ids) != len(set(step_ids)) or set(step_ids) != set(selected_ids):
        errors.append(
            "joint coverage assessment steps must cover each selected mechanism exactly once"
        )
    elif step_ids != selected_ids:
        errors.append(
            "joint coverage assessment selected mechanisms must follow composition order"
        )
    emitted: set[str] = set()
    dependency_ids_by_mechanism: dict[str, set[str]] = {}
    for mechanism_id in step_ids:
        mechanism = by_id.get(mechanism_id, {})
        dependency_ids = set(_strings(mechanism.get("depends_on_mechanism_ids")))
        dependency_ids_by_mechanism[mechanism_id] = dependency_ids
        unavailable = dependency_ids - emitted
        if decision in {
            "substantive_partial",
            "insufficient_support",
            "full_coverage",
        } and unavailable:
            errors.append(
                "joint coverage assessment composition is not topological for "
                f"{mechanism_id!r}: {sorted(unavailable)!r}"
            )
        emitted.add(mechanism_id)

    required, covered, missing = _joint_coverage_capability_sets(candidate, steps)
    for field, expected in (
        ("required_capabilities", required),
        ("covered_capabilities", covered),
        ("missing_capabilities", missing),
    ):
        if not _same_capability_list(assessment.get(field, []), expected):
            errors.append(f"joint coverage assessment {field} is stale")
    brief = assessment.get("next_support_brief")
    brief = brief if isinstance(brief, dict) else {}
    if decision == "insufficient_support":
        for field in (
            "gap_id",
            "gap_statement",
            "success_condition",
            "nonredundancy_requirement",
        ):
            if not _text(brief.get(field)):
                errors.append(f"joint coverage next-support brief {field} is required")
        if brief.get("suggested_kind") not in JOINT_COVERAGE_SUGGESTED_KINDS:
            errors.append(
                "joint coverage next-support brief suggested_kind is invalid"
            )
        available_ids = brief.get("available_input_capability_ids")
        recommended_ids = brief.get("recommended_input_capability_ids")
        for field, values in (
            ("available_input_capability_ids", available_ids),
            ("recommended_input_capability_ids", recommended_ids),
        ):
            if not isinstance(values, list) or len(values) != len(_strings(values)):
                errors.append(
                    f"joint coverage next-support brief {field} "
                    "must contain unique strings"
                )
        expected_gap_id = _text((missing[0] if missing else {}).get("id")) or (
            f"support-gap::{candidate.get('id', '')}"
        )
        if _text(brief.get("gap_id")) != expected_gap_id:
            errors.append("joint coverage next-support brief gap_id is stale")
        expected_available_ids = _strings(
            [
                *[
                    _text(item.get("id"))
                    for item in covered
                    if isinstance(item, dict)
                ],
                *_strings(
                    (candidate.get("frontier") or {}).get(
                        "base_assumption_ids"
                    )
                ),
            ]
        )
        if _strings(available_ids) != expected_available_ids:
            errors.append(
                "joint coverage next-support brief available inputs are stale"
            )
        if _strings(recommended_ids) != expected_available_ids:
            errors.append(
                "joint coverage next-support brief recommendations are stale"
            )
    elif any(bool(value) for value in brief.values()):
        errors.append(
            "joint coverage next-support brief must be empty unless support is insufficient"
        )

    support = assessment.get("support_assessment")
    support = support if isinstance(support, dict) else {}
    expected_support_outcome = {
        "insufficient_support": "insufficient",
        "substantive_partial": "substantive_partial",
        "full_coverage": "complete",
    }.get(decision)
    if expected_support_outcome:
        if support.get("outcome") != expected_support_outcome:
            errors.append(
                "joint coverage support assessment outcome does not match its decision"
            )
        for field in (
            "supported_path",
            "substantive_contribution",
            "nonredundancy_check",
        ):
            if not _text(support.get(field)):
                errors.append(f"joint coverage support_assessment.{field} is required")

    unresolved = assessment.get("unresolved_cores")
    candidate_cores = (candidate.get("frontier") or {}).get("unresolved_cores", [])
    if decision in {"substantive_partial", "insufficient_support"}:
        errors.extend(
            _unresolved_core_errors(
                unresolved,
                path="joint_coverage_assessment.unresolved_cores",
            )
        )
        if unresolved != candidate_cores:
            errors.append(
                "joint coverage unresolved cores must exactly match the current frontier"
            )
    elif decision == "full_coverage" and unresolved:
        errors.append("full coverage cannot retain an unresolved core")

    frontier_audit = assessment.get("frontier_audit")
    frontier_audit = frontier_audit if isinstance(frontier_audit, dict) else {}
    if frontier_audit.get("outcome") not in {
        "stable",
        "revise",
        "resolved",
        "reject",
    }:
        errors.append("joint coverage frontier audit outcome is invalid")
    if not _text(frontier_audit.get("reason")):
        errors.append("joint coverage frontier audit reason is required")
    if decision in {
        "substantive_partial",
        "insufficient_support",
        "full_coverage",
    } and frontier_audit.get(
        "outcome"
    ) != "stable":
        errors.append("joint coverage continuation requires a stable frontier audit")
    if decision == "revise_frontier" and frontier_audit.get("outcome") != "revise":
        errors.append("joint coverage frontier revision requires a revise audit")
    if decision == "reject" and frontier_audit.get("outcome") != "reject":
        errors.append("joint coverage rejection requires a reject audit")
    if decision == "resolution_candidate" and frontier_audit.get("outcome") not in {
        "resolved",
        "stable",
    }:
        errors.append(
            "joint coverage resolution candidate requires a resolved frontier audit"
        )
    if decision == "split":
        if not _text(assessment.get("split_rationale")):
            errors.append("joint coverage split requires a nonempty rationale")
        if frontier_audit.get("outcome") != "revise":
            errors.append("joint coverage split requires a revise frontier audit")
    elif _text(assessment.get("split_rationale")):
        errors.append("joint coverage split rationale is only valid for split")
    if decision == "resolution_candidate":
        if assessment.get("resolution_kind") not in {
            "proof",
            "counterexample",
            "mechanism_closure",
        }:
            errors.append(
                "joint coverage resolution candidate requires proof or counterexample kind"
            )
        if not _text(assessment.get("resolution_summary")):
            errors.append("joint coverage resolution candidate requires a summary")

    semantic = assessment.get("semantic_reduction_audit")
    semantic = semantic if isinstance(semantic, dict) else {}
    if semantic.get("outcome") not in {
        "substantive_partial",
        "insufficient_support",
        "full_coverage",
        "disconnected",
        "inconclusive",
    }:
        errors.append("joint coverage semantic reduction audit outcome is invalid")
    if not _text(semantic.get("target_path")):
        errors.append("joint coverage semantic reduction target path is required")
    checked_ids = _strings(semantic.get("checked_mechanism_ids"))
    expected_checked_bindings = _normalize_dependency_bindings(
        [
            binding
            for step in steps
            if isinstance(step, dict)
            for binding in step.get("dependency_bindings", [])
            if isinstance(binding, dict)
        ]
    )
    if semantic.get("checked_dependency_bindings") != expected_checked_bindings:
        errors.append(
            "joint coverage semantic audit must check every dependency binding"
        )
    if decision in {
        "substantive_partial",
        "insufficient_support",
        "full_coverage",
    } and set(checked_ids) != set(
        selected_ids
    ):
        errors.append(
            "joint coverage continuation audit must check every selected mechanism"
        )
    expected_semantic_outcome = {
        "substantive_partial": "substantive_partial",
        "insufficient_support": "insufficient_support",
        "full_coverage": "full_coverage",
    }.get(decision)
    if expected_semantic_outcome and semantic.get("outcome") != expected_semantic_outcome:
        errors.append(
            "joint coverage semantic audit outcome does not match its decision"
        )
    if decision == "substantive_partial":
        expected_hidden_moves = [
            _text(item.get("statement"))
            for item in candidate_cores
            if isinstance(item, dict)
        ]
        if _strings(semantic.get("hidden_moves")) != expected_hidden_moves:
            errors.append(
                "substantive partial support must preserve exactly the named mathematical cores"
            )
    if decision == "full_coverage" and semantic.get("hidden_moves"):
        errors.append("full coverage cannot retain hidden mathematical moves")

    expected_hash = _semantic_hash(
        assessment,
        ignored={"assessment_hash", "status"},
    )
    if _text(assessment.get("assessment_hash")) != expected_hash:
        errors.append("joint coverage assessment hash is stale")
    return list(dict.fromkeys(errors))


def emit_eligibility_errors(
    candidate: dict[str, Any],
    *,
    stable_rounds_required: int,
    coverage_assessment: dict[str, Any] | None = None,
) -> list[str]:
    errors: list[str] = []
    frontier = candidate.get("frontier") if isinstance(candidate.get("frontier"), dict) else {}
    checks = (
        candidate.get("validation_checks")
        if isinstance(candidate.get("validation_checks"), dict)
        else {}
    )
    mechanism_set = _mechanism_set(candidate)
    control = (
        candidate.get("search_control")
        if isinstance(candidate.get("search_control"), dict)
        else {}
    )
    if int(control.get("stable_rounds", 0) or 0) < max(1, int(stable_rounds_required)):
        errors.append("frontier has not remained stable for the required rounds")
    for field in ("positive_target", "refutation_target"):
        target = frontier.get(field) if isinstance(frontier.get(field), dict) else {}
        if not _text(target.get("statement")):
            errors.append(f"frontier.{field}.statement is required before emit")
        if not target.get("verification_conditions"):
            errors.append(f"frontier.{field}.verification_conditions are required before emit")
    for field in ("value_if_proved", "value_if_refuted"):
        if not _text(frontier.get(field)):
            errors.append(f"frontier.{field} is required before emit")
    mechanism_ids = _strings(mechanism_set.get("mechanism_ids"))
    accepted_ids = _strings(mechanism_set.get("accepted_mechanism_ids"))
    if not accepted_ids:
        errors.append("at least one Critic-accepted mechanism is required before emit")
    if mechanism_set.get("pending_mechanism_id"):
        errors.append("pending mechanism must be reviewed before emit")
    if set(mechanism_ids) - set(accepted_ids) - set(
        _strings(mechanism_set.get("rejected_mechanism_ids"))
    ):
        errors.append("every mechanism must be accepted or rejected before emit")
    coverage_reference = _coverage_assessment_reference(
        mechanism_set.get("coverage_assessment_reference")
    )
    if not coverage_reference.get("id"):
        errors.append("candidate requires a current coverage assessment before emit")
    if coverage_assessment is not None:
        if coverage_reference != _coverage_assessment_reference(coverage_assessment):
            errors.append("candidate coverage assessment reference is stale")
        if coverage_assessment.get("status") != "current":
            errors.append("candidate coverage assessment must be current before emit")
        if coverage_assessment.get("decision") != "substantive_partial":
            errors.append(
                "candidate coverage assessment must be substantively partial before emit"
            )
        semantic = coverage_assessment.get("semantic_reduction_audit")
        semantic = semantic if isinstance(semantic, dict) else {}
        if semantic.get("outcome") != "substantive_partial":
            errors.append("candidate support assessment is not substantively partial")
        if coverage_assessment.get("unresolved_cores") != frontier.get(
            "unresolved_cores"
        ):
            errors.append("candidate unresolved cores are stale at emit")
    if not checks.get("toy_checks"):
        errors.append("candidate requires at least one toy check before emit")
    if not checks.get("counterexample_checks"):
        errors.append("candidate requires at least one counterexample check before emit")
    risk = _text(control.get("counterexample_risk")).lower()
    if risk not in {"low", "high"}:
        errors.append("candidate requires a current counterexample-risk assessment before emit")
    if not _text(control.get("counterexample_risk_reason")):
        errors.append("candidate counterexample-risk assessment requires a reason before emit")
    if risk == "high":
        metadata = (
            candidate.get("metadata")
            if isinstance(candidate.get("metadata"), dict)
            else {}
        )
        probe = metadata.get("frontier_refutation_probe")
        probe = probe if isinstance(probe, dict) else {}
        if (
            frontier_refutation_probe_errors(probe, candidate=candidate)
            or probe.get("outcome") != "no_counterexample"
        ):
            errors.append(
                "high-risk candidate requires a current no-counterexample "
                "frontier refutation probe before emit"
            )
    return list(dict.fromkeys(errors))


def frontier_refutation_probe_errors(
    probe: Any,
    *,
    candidate: dict[str, Any] | None = None,
) -> list[str]:
    """Validate a runtime-owned frontier refutation receipt."""
    if not isinstance(probe, dict):
        return ["frontier refutation probe must be an object"]
    errors: list[str] = []
    if probe.get("schema_version") != FRONTIER_REFUTATION_PROBE_SCHEMA_VERSION:
        errors.append("frontier refutation probe has an unsupported schema version")
    if probe.get("outcome") not in {
        "counterexample_found",
        "no_counterexample",
        "invalid",
    }:
        errors.append("frontier refutation probe outcome is invalid")
    if not _text(probe.get("reason")):
        errors.append("frontier refutation probe reason is required")
    if not _text(probe.get("input_candidate_revision_hash")):
        errors.append("frontier refutation probe input candidate hash is required")
    if probe.get("validation_mode") not in {"dry_run", "live"}:
        errors.append("frontier refutation probe validation mode is invalid")
    attempt = probe.get("attempt") if isinstance(probe.get("attempt"), dict) else {}
    if not attempt:
        errors.append("frontier refutation probe attempt is required")
    else:
        if attempt.get("mode") != "refute" or attempt.get("index") != 1:
            errors.append("frontier refutation probe must contain one refute attempt")
        if attempt.get("outcome") != probe.get("outcome"):
            errors.append("frontier refutation probe attempt outcome is inconsistent")
        for field in ("counterexample", "assumption_check", "reason"):
            if _text(attempt.get(field)) != _text(probe.get(field)):
                errors.append(
                    f"frontier refutation probe attempt {field} is inconsistent"
                )
        if attempt.get("validation_mode") != probe.get("validation_mode"):
            errors.append(
                "frontier refutation probe attempt validation mode is inconsistent"
            )
    if probe.get("outcome") == "counterexample_found":
        if not _text(probe.get("counterexample")):
            errors.append("frontier refutation counterexample is required")
        if not _text(probe.get("assumption_check")):
            errors.append("frontier refutation assumption check is required")
    if candidate is not None:
        if _text(probe.get("candidate_id")) != _text(candidate.get("id")):
            errors.append("frontier refutation probe references the wrong candidate")
        if _text(probe.get("frontier_signature")) != _text(
            candidate.get("frontier_signature")
        ):
            errors.append("frontier refutation probe references a stale frontier")
    expected_hash = canonical_runtime_hash(
        {key: value for key, value in probe.items() if key != "probe_hash"}
    )
    if _text(probe.get("probe_hash")) != expected_hash:
        errors.append("frontier refutation probe hash is stale")
    return list(dict.fromkeys(errors))


def refresh_research_candidate_hash(candidate: dict[str, Any]) -> dict[str, Any]:
    """Refresh hashes after runtime-owned candidate metadata changes."""
    out = copy.deepcopy(candidate)
    out["frontier_signature"] = canonical_hash({"frontier": out.get("frontier", {})})
    out["candidate_revision_hash"] = _candidate_revision_hash(out)
    return out


def normalize_candidate_challenge(
    value: Any,
    *,
    candidate: dict[str, Any],
    attempt: int,
    validation_mode: str,
    coverage_assessment: dict[str, Any] | None = None,
    schema_version: str = CANDIDATE_CHALLENGE_SCHEMA_VERSION,
) -> dict[str, Any]:
    raw = dict(value) if isinstance(value, dict) else {}
    decision = _text(raw.get("decision")).lower()
    if decision not in CHALLENGE_DECISIONS:
        decision = "reject"
    schema_version = _text(schema_version)
    if schema_version not in SUPPORTED_CANDIDATE_CHALLENGE_SCHEMA_VERSIONS:
        schema_version = CANDIDATE_CHALLENGE_SCHEMA_VERSION
    challenge: dict[str, Any] = {
        "id": f"challenge::{candidate.get('id', '')}::{candidate.get('revision', 0)}::{attempt}",
        "schema_version": schema_version,
        "candidate_reference": {
            "id": _text(candidate.get("id")),
            "revision": int(candidate.get("revision", 0) or 0),
            "revision_hash": _text(candidate.get("candidate_revision_hash")),
        },
        "attempt": max(1, int(attempt)),
        "validation_mode": _text(validation_mode),
        "acceptance_state": (
            "fixture" if _text(validation_mode) == "dry_run" else "accepted"
        ),
        "decision": decision,
        "statement_audit": (
            _statement_audit(raw.get("statement_audit"))
            if schema_version == LEGACY_CANDIDATE_CHALLENGE_SCHEMA_VERSION
            else _candidate_statement_audit(raw.get("statement_audit"))
        ),
        "counterexample_audit": _counterexample_audit(raw.get("counterexample_audit")),
        "value_audit": _value_audit(raw.get("value_audit")),
        "difficulty_audit": (
            _difficulty_audit(raw.get("difficulty_audit"))
            if schema_version == LEGACY_CANDIDATE_CHALLENGE_SCHEMA_VERSION
            else _candidate_difficulty_audit(raw.get("difficulty_audit"))
        ),
        "strongest_objection": _text(raw.get("strongest_objection")),
        "repair_instructions": _strings(raw.get("repair_instructions")),
        "split_rationale": _text(raw.get("split_rationale")),
        "resolution_kind": _text(raw.get("resolution_kind")).lower(),
        "resolution_summary": _text(raw.get("resolution_summary")),
    }
    if schema_version == LEGACY_CANDIDATE_CHALLENGE_SCHEMA_VERSION:
        challenge.update(
            {
                "coverage_assessment_reference": _coverage_assessment_reference(
                    coverage_assessment
                    if coverage_assessment is not None
                    else _mechanism_set(candidate).get(
                        "coverage_assessment_reference", {}
                    )
                ),
                "composition_correctness_audit": _composition_correctness_audit(
                    raw.get("composition_correctness_audit")
                    if isinstance(raw.get("composition_correctness_audit"), dict)
                    else raw.get("chain_correctness_audit")
                ),
                "repair_scope": _text(raw.get("repair_scope")).lower(),
                "target_mechanism_id": _text(raw.get("target_mechanism_id")),
            }
        )
    challenge["challenge_hash"] = canonical_runtime_hash(
        {
            key: item
            for key, item in challenge.items()
            if key != "challenge_hash"
        }
    )
    return challenge


def normalize_joint_pipeline_state(
    value: Any,
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
) -> dict[str, Any]:
    """Normalize the durable scheduler state for one reviewed seed."""
    raw = dict(value) if isinstance(value, dict) else {}
    previous_revision = int(raw.get("revision", 0) or 0)
    status = _text(raw.get("status") or "active").lower()
    if status not in JOINT_PIPELINE_STATUSES:
        status = "active"
    schema_version = _text(raw.get("schema_version"))
    if schema_version not in SUPPORTED_JOINT_PIPELINE_SCHEMA_VERSIONS:
        schema_version = JOINT_PIPELINE_SCHEMA_VERSION
    state = {
        "id": _text(raw.get("id")) or f"joint-search::{seed.get('id', '')}",
        "schema_version": schema_version,
        "raw_seed_reference": {
            "id": _text(seed.get("id")),
            "revision_hash": canonical_hash(seed),
        },
        "target_anchor_reference": {
            "id": _text(anchor.get("id")),
            "anchor_hash": _text(anchor.get("anchor_hash")),
        },
        "candidate_ids": _strings(raw.get("candidate_ids")),
        "active_candidate_ids": _strings(raw.get("active_candidate_ids")),
        "accepted_candidate_ids": _strings(raw.get("accepted_candidate_ids")),
        "resolution_candidate_ids": _strings(
            raw.get("resolution_candidate_ids")
        ),
        "rejected_candidate_ids": _strings(raw.get("rejected_candidate_ids")),
        "emitted_task_ids": _strings(raw.get("emitted_task_ids")),
        "generation": max(0, int(raw.get("generation", 0) or 0)),
        "frontier_attempts": max(0, int(raw.get("frontier_attempts", 0) or 0)),
        "portfolio_state_hash": _text(raw.get("portfolio_state_hash")),
        "last_dedup_decision_id": _text(raw.get("last_dedup_decision_id")),
        "shared_final_repairs": max(
            0, int(raw.get("shared_final_repairs", 0) or 0)
        ),
        "status": status,
        "last_transition": _text(raw.get("last_transition")),
        "revision": previous_revision + 1,
    }
    known = set(state["candidate_ids"])
    for field in (
        "active_candidate_ids",
        "accepted_candidate_ids",
        "resolution_candidate_ids",
        "rejected_candidate_ids",
    ):
        state[field] = [item for item in state[field] if item in known]
    state["state_hash"] = canonical_runtime_hash(
        {key: item for key, item in state.items() if key != "state_hash"}
    )
    return state


def joint_pipeline_state_errors(
    state: dict[str, Any],
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
) -> list[str]:
    errors: list[str] = []
    if state.get("schema_version") not in SUPPORTED_JOINT_PIPELINE_SCHEMA_VERSIONS:
        errors.append(
            "joint_pipeline.schema_version must be one of "
            f"{sorted(SUPPORTED_JOINT_PIPELINE_SCHEMA_VERSIONS)!r}"
        )
    raw_ref = state.get("raw_seed_reference")
    raw_ref = raw_ref if isinstance(raw_ref, dict) else {}
    if raw_ref != {
        "id": _text(seed.get("id")),
        "revision_hash": canonical_hash(seed),
    }:
        errors.append("joint_pipeline raw seed reference is stale")
    anchor_ref = state.get("target_anchor_reference")
    anchor_ref = anchor_ref if isinstance(anchor_ref, dict) else {}
    if anchor_ref != {
        "id": _text(anchor.get("id")),
        "anchor_hash": _text(anchor.get("anchor_hash")),
    }:
        errors.append("joint_pipeline target anchor reference is stale")
    if state.get("status") not in JOINT_PIPELINE_STATUSES:
        errors.append("joint_pipeline.status is invalid")
    candidate_ids = state.get("candidate_ids")
    if not isinstance(candidate_ids, list):
        errors.append("joint_pipeline.candidate_ids must be an array")
        candidate_ids = []
    known = set(_strings(candidate_ids))
    memberships: dict[str, set[str]] = {}
    for field in (
        "active_candidate_ids",
        "accepted_candidate_ids",
        "resolution_candidate_ids",
        "rejected_candidate_ids",
        "emitted_task_ids",
    ):
        values = state.get(field)
        if not isinstance(values, list):
            errors.append(f"joint_pipeline.{field} must be an array")
            continue
        if field != "emitted_task_ids":
            members = set(_strings(values))
            memberships[field] = members
            unknown = members - known
            if unknown:
                errors.append(
                    f"joint_pipeline.{field} has unknown candidates {sorted(unknown)!r}"
                )
    occupied: set[str] = set()
    for field, members in memberships.items():
        overlap = occupied & members
        if overlap:
            errors.append(
                f"joint_pipeline candidate membership overlaps at {field}: {sorted(overlap)!r}"
            )
        occupied.update(members)
    try:
        if int(state.get("shared_final_repairs", -1)) < 0:
            errors.append("joint_pipeline.shared_final_repairs must be nonnegative")
    except (TypeError, ValueError):
        errors.append("joint_pipeline.shared_final_repairs must be an integer")
    try:
        if int(state.get("revision", 0)) < 1:
            errors.append("joint_pipeline.revision must be positive")
    except (TypeError, ValueError):
        errors.append("joint_pipeline.revision must be an integer")
    if _text(state.get("state_hash")) != canonical_runtime_hash(
        {key: item for key, item in state.items() if key != "state_hash"}
    ):
        errors.append("joint_pipeline.state_hash is stale")
    return list(dict.fromkeys(errors))


def candidate_challenge_errors(
    challenge: dict[str, Any],
    *,
    candidate: dict[str, Any],
    coverage_assessment: dict[str, Any] | None = None,
) -> list[str]:
    if challenge.get("schema_version") == LEGACY_CANDIDATE_CHALLENGE_SCHEMA_VERSION:
        return _legacy_candidate_challenge_errors(
            challenge,
            candidate=candidate,
            coverage_assessment=coverage_assessment,
        )
    return _candidate_only_challenge_errors(
        challenge,
        candidate=candidate,
        coverage_assessment=coverage_assessment,
    )


def _legacy_candidate_challenge_errors(
    challenge: dict[str, Any],
    *,
    candidate: dict[str, Any],
    coverage_assessment: dict[str, Any] | None = None,
) -> list[str]:
    errors: list[str] = []
    if challenge.get("schema_version") != LEGACY_CANDIDATE_CHALLENGE_SCHEMA_VERSION:
        errors.append(
            "candidate_challenge.schema_version must be "
            f"{LEGACY_CANDIDATE_CHALLENGE_SCHEMA_VERSION}"
        )
    reference = challenge.get("candidate_reference")
    reference = reference if isinstance(reference, dict) else {}
    expected = {
        "id": _text(candidate.get("id")),
        "revision": int(candidate.get("revision", 0) or 0),
        "revision_hash": _text(candidate.get("candidate_revision_hash")),
    }
    if reference != expected:
        errors.append("candidate_challenge reference is stale")
    coverage_reference = challenge.get("coverage_assessment_reference")
    if not isinstance(coverage_reference, dict):
        errors.append("candidate_challenge coverage assessment reference must be an object")
    else:
        expected_coverage_reference = _coverage_assessment_reference(
            coverage_assessment
            if coverage_assessment is not None
            else _mechanism_set(candidate).get("coverage_assessment_reference", {})
        )
        if coverage_reference != expected_coverage_reference:
            errors.append("candidate_challenge coverage assessment reference is stale")
    if challenge.get("decision") not in CHALLENGE_DECISIONS:
        errors.append("candidate_challenge.decision is invalid")
    if challenge.get("validation_mode") not in {"dry_run", "live"}:
        errors.append("candidate_challenge.validation_mode is invalid")
    expected_acceptance = (
        "fixture"
        if challenge.get("validation_mode") == "dry_run"
        else "accepted"
    )
    if challenge.get("acceptance_state") != expected_acceptance:
        errors.append("candidate_challenge trust labels are inconsistent")
    audits = (
        "statement_audit",
        "composition_correctness_audit",
        "counterexample_audit",
        "value_audit",
        "difficulty_audit",
    )
    for field in audits:
        audit = challenge.get(field) if isinstance(challenge.get(field), dict) else {}
        if audit.get("outcome") not in {"pass", "repair", "fail", "inconclusive"}:
            errors.append(f"candidate_challenge.{field}.outcome is invalid")
    required_audit_fields = {
        "statement_audit": (
            "definition_closure_check",
            "assumption_check",
            "target_duality_check",
            "route_vs_target_refutation_check",
        ),
        "composition_correctness_audit": (
            "derivation_check",
            "closure_check",
            "simultaneous_realizability_check",
            "nonredundancy_check",
        ),
        "counterexample_audit": (
            "tested_instance",
            "assumption_check",
            "calculation",
        ),
        "value_audit": (
            "closest_result_delta",
            "proof_value",
            "refutation_value",
            "partial_progress_value",
        ),
        "difficulty_audit": (
            "first_step",
            "bottleneck",
            "boundedness_check",
            "progress_certificate",
        ),
    }
    for audit_name, fields in required_audit_fields.items():
        audit = challenge.get(audit_name)
        audit = audit if isinstance(audit, dict) else {}
        for field in fields:
            if not _text(audit.get(field)):
                errors.append(f"candidate_challenge.{audit_name}.{field} is required")
    candidate_set = candidate.get("mechanism_set")
    mechanism_set_is_available = isinstance(candidate_set, dict)
    accepted_ids = _strings(
        (candidate_set or {}).get("accepted_mechanism_ids")
    )
    composition_audit = challenge.get("composition_correctness_audit")
    composition_audit = (
        composition_audit if isinstance(composition_audit, dict) else {}
    )
    checked_ids = _strings(composition_audit.get("checked_mechanism_ids"))
    expected_checked_ids = (
        _strings(coverage_assessment.get("selected_mechanism_ids"))
        if isinstance(coverage_assessment, dict)
        else accepted_ids
    )
    if coverage_assessment is not None and challenge.get("decision") != "accept":
        if not checked_ids or set(checked_ids) != set(expected_checked_ids):
            errors.append(
                "candidate_challenge must check every selected mechanism"
            )
        checked_steps = composition_audit.get("checked_composition_steps")
        expected_step_ids = [
            _text(item.get("mechanism_id"))
            for item in coverage_assessment.get("composition_steps", [])
            if isinstance(item, dict)
        ]
        actual_step_ids = [
            _text(item.get("mechanism_id"))
            for item in checked_steps or []
            if isinstance(item, dict)
        ]
        if (
            not isinstance(checked_steps, list)
            or actual_step_ids != expected_step_ids
            or any(
                not isinstance(item, dict) or not _text(item.get("result"))
                for item in checked_steps or []
            )
        ):
            errors.append(
                "candidate_challenge must check the current composition order"
            )
        expected_bindings = _normalize_dependency_bindings(
            [
                binding
                for step in coverage_assessment.get("composition_steps", [])
                if isinstance(step, dict)
                for binding in step.get("dependency_bindings", [])
                if isinstance(binding, dict)
            ]
        )
        if composition_audit.get("checked_dependency_bindings") != expected_bindings:
            errors.append(
                "candidate_challenge must check every dependency binding"
            )
    if challenge.get("decision") == "accept":
        if not _text(coverage_reference.get("id")):
            errors.append(
                "candidate_challenge accept requires a coverage assessment reference"
            )
        if coverage_assessment is not None:
            if coverage_assessment.get("status") != "current":
                errors.append(
                    "candidate_challenge accept requires a current coverage assessment"
                )
            if coverage_assessment.get("decision") != "sufficient" or coverage_assessment.get(
                "missing_capabilities"
            ):
                errors.append(
                    "candidate_challenge accept requires closed sufficient coverage"
                )
        if not checked_ids:
            errors.append(
                "candidate_challenge accept requires checked mechanism IDs"
            )
        elif mechanism_set_is_available and set(checked_ids) != set(
            expected_checked_ids
        ):
            errors.append(
                "candidate_challenge accept requires every selected mechanism"
            )
        checked_steps = composition_audit.get("checked_composition_steps")
        if not isinstance(checked_steps, list) or not checked_steps:
            errors.append(
                "candidate_challenge accept requires checked composition steps"
            )
        elif coverage_assessment is not None:
            actual_step_ids = [
                _text(item.get("mechanism_id"))
                for item in checked_steps
                if isinstance(item, dict)
            ]
            expected_step_ids = [
                _text(item.get("mechanism_id"))
                for item in coverage_assessment.get("composition_steps", [])
                if isinstance(item, dict)
            ]
            if actual_step_ids != expected_step_ids:
                errors.append(
                    "candidate_challenge accept must check the current composition order"
                )
        if isinstance(checked_steps, list) and any(
            not isinstance(item, dict) or _text(item.get("result")).lower() != "pass"
            for item in checked_steps
        ):
            errors.append(
                "candidate_challenge accept requires every composition step to pass"
            )
        if not isinstance(
            composition_audit.get("checked_dependency_bindings"), list
        ):
            errors.append(
                "candidate_challenge checked dependency bindings must be an array"
            )
        elif coverage_assessment is not None:
            expected_bindings = _normalize_dependency_bindings(
                [
                    binding
                    for step in coverage_assessment.get("composition_steps", [])
                    if isinstance(step, dict)
                    for binding in step.get("dependency_bindings", [])
                    if isinstance(binding, dict)
                ]
            )
            if composition_audit.get("checked_dependency_bindings") != expected_bindings:
                errors.append(
                    "candidate_challenge accept must check every dependency binding"
                )
    counterexample_audit = challenge.get("counterexample_audit")
    counterexample_audit = (
        counterexample_audit if isinstance(counterexample_audit, dict) else {}
    )
    if counterexample_audit.get("failure_target") not in {
        "none",
        "frontier",
        "mechanism",
    }:
        errors.append(
            "candidate_challenge.counterexample_audit.failure_target is invalid"
        )
    if challenge.get("decision") == "accept" and any(
        (challenge.get(field) or {}).get("outcome") != "pass" for field in audits
    ):
        errors.append("candidate_challenge accept requires every audit to pass")
    if challenge.get("decision") == "accept":
        if challenge.get("repair_scope") not in {"", "none"} or challenge.get(
            "target_mechanism_id"
        ):
            errors.append("candidate_challenge accept cannot request a repair")
        if counterexample_audit.get("failure_target") != "none":
            errors.append("candidate_challenge accept requires no counterexample failure")
    if challenge.get("decision") == "repair":
        repair_scope = _text(challenge.get("repair_scope"))
        if repair_scope not in {"frontier", "mechanism"}:
            errors.append("candidate_challenge repair_scope must be frontier or mechanism")
        if not challenge.get("repair_instructions"):
            errors.append("candidate_challenge repair requires instructions")
        target_id = _text(challenge.get("target_mechanism_id"))
        if repair_scope == "mechanism":
            if not target_id:
                errors.append(
                    "candidate_challenge mechanism repair requires a target mechanism"
                )
            elif coverage_assessment is not None and target_id not in expected_checked_ids:
                errors.append(
                    "candidate_challenge mechanism repair must target a selected mechanism"
                )
            elif mechanism_set_is_available and target_id not in accepted_ids:
                errors.append(
                    "candidate_challenge mechanism repair must target an accepted mechanism"
                )
            if _text(composition_audit.get("first_failed_mechanism_id")) != target_id:
                errors.append(
                    "candidate_challenge mechanism repair must target the first failed mechanism"
                )
            if not _text(composition_audit.get("first_failed_step")):
                errors.append(
                    "candidate_challenge mechanism repair requires the first failed step"
                )
        elif target_id:
            errors.append(
                "candidate_challenge frontier repair cannot target a mechanism"
            )
    if challenge.get("decision") == "split":
        if not _text(challenge.get("split_rationale")):
            errors.append("candidate_challenge split requires a rationale")
    elif _text(challenge.get("split_rationale")):
        errors.append("candidate_challenge split rationale is only valid for split")
    if challenge.get("decision") == "resolution_candidate":
        if challenge.get("resolution_kind") not in {"proof", "counterexample"}:
            errors.append("resolution_candidate requires proof or counterexample kind")
        if not _text(challenge.get("resolution_summary")):
            errors.append("resolution_candidate requires a resolution summary")
    if challenge.get("decision") != "accept" and not _text(
        challenge.get("strongest_objection")
    ):
        errors.append("candidate_challenge.strongest_objection is required")
    expected_hash = canonical_runtime_hash(
        {
            key: item
            for key, item in challenge.items()
            if key != "challenge_hash"
        }
    )
    if _text(challenge.get("challenge_hash")) != expected_hash:
        errors.append("candidate_challenge.challenge_hash is stale")
    return list(dict.fromkeys(errors))


def _candidate_only_challenge_errors(
    challenge: dict[str, Any],
    *,
    candidate: dict[str, Any],
    coverage_assessment: dict[str, Any] | None = None,
) -> list[str]:
    errors: list[str] = []
    if challenge.get("schema_version") != CANDIDATE_CHALLENGE_SCHEMA_VERSION:
        errors.append(
            f"candidate_challenge.schema_version must be {CANDIDATE_CHALLENGE_SCHEMA_VERSION}"
        )
    reference = challenge.get("candidate_reference")
    reference = reference if isinstance(reference, dict) else {}
    expected = {
        "id": _text(candidate.get("id")),
        "revision": int(candidate.get("revision", 0) or 0),
        "revision_hash": _text(candidate.get("candidate_revision_hash")),
    }
    if reference != expected:
        errors.append("candidate_challenge reference is stale")

    if challenge.get("decision") not in CHALLENGE_DECISIONS:
        errors.append("candidate_challenge.decision is invalid")
    if challenge.get("validation_mode") not in {"dry_run", "live"}:
        errors.append("candidate_challenge.validation_mode is invalid")
    expected_acceptance = (
        "fixture" if challenge.get("validation_mode") == "dry_run" else "accepted"
    )
    if challenge.get("acceptance_state") != expected_acceptance:
        errors.append("candidate_challenge trust labels are inconsistent")

    audits = (
        "statement_audit",
        "counterexample_audit",
        "value_audit",
        "difficulty_audit",
    )
    for field in audits:
        audit = challenge.get(field) if isinstance(challenge.get(field), dict) else {}
        if audit.get("outcome") not in {"pass", "repair", "fail", "inconclusive"}:
            errors.append(f"candidate_challenge.{field}.outcome is invalid")
    required_audit_fields = {
        "statement_audit": (
            "definition_closure_check",
            "assumption_check",
            "target_duality_check",
        ),
        "counterexample_audit": (
            "tested_instance",
            "assumption_check",
            "calculation",
        ),
        "value_audit": (
            "closest_result_delta",
            "proof_value",
            "refutation_value",
            "partial_progress_value",
        ),
        "difficulty_audit": (
            "bottleneck",
            "boundedness_check",
            "progress_certificate",
        ),
    }
    for audit_name, fields in required_audit_fields.items():
        audit = challenge.get(audit_name)
        audit = audit if isinstance(audit, dict) else {}
        for field in fields:
            if not _text(audit.get(field)):
                errors.append(f"candidate_challenge.{audit_name}.{field} is required")

    forbidden_fields = (
        "coverage_assessment_reference",
        "composition_correctness_audit",
        "repair_scope",
        "target_mechanism_id",
    )
    for field in forbidden_fields:
        if field in challenge:
            errors.append(f"candidate_challenge/v7 forbids {field}")

    counterexample_audit = challenge.get("counterexample_audit")
    counterexample_audit = (
        counterexample_audit if isinstance(counterexample_audit, dict) else {}
    )
    if counterexample_audit.get("failure_target") not in {"none", "candidate"}:
        errors.append("candidate_challenge.counterexample_audit.failure_target is invalid")

    decision = _text(challenge.get("decision"))
    if decision == "accept":
        if any((challenge.get(field) or {}).get("outcome") != "pass" for field in audits):
            errors.append("candidate_challenge accept requires every audit to pass")
        if counterexample_audit.get("failure_target") != "none":
            errors.append("candidate_challenge accept requires no candidate counterexample")
    if decision == "repair":
        if not challenge.get("repair_instructions"):
            errors.append("candidate_challenge repair requires instructions")
    elif challenge.get("repair_instructions"):
        errors.append("candidate_challenge repair instructions require a repair decision")
    if decision == "split":
        if not _text(challenge.get("split_rationale")):
            errors.append("candidate_challenge split requires a rationale")
    elif _text(challenge.get("split_rationale")):
        errors.append("candidate_challenge split rationale is only valid for split")
    if decision == "resolution_candidate":
        if challenge.get("resolution_kind") not in {"proof", "counterexample"}:
            errors.append("resolution_candidate requires proof or counterexample kind")
        if not _text(challenge.get("resolution_summary")):
            errors.append("resolution_candidate requires a resolution summary")
    if decision != "accept" and not _text(challenge.get("strongest_objection")):
        errors.append("candidate_challenge.strongest_objection is required")
    expected_hash = canonical_runtime_hash(
        {key: item for key, item in challenge.items() if key != "challenge_hash"}
    )
    if _text(challenge.get("challenge_hash")) != expected_hash:
        errors.append("candidate_challenge.challenge_hash is stale")
    return list(dict.fromkeys(errors))


def frontier_signature(candidate: dict[str, Any]) -> str:
    stored = _text(candidate.get("frontier_signature"))
    if stored:
        return stored
    frontier = candidate.get("frontier") if isinstance(candidate.get("frontier"), dict) else {}
    return canonical_hash({"frontier": frontier}) if frontier else ""


def candidate_deduplication_key(
    candidate: dict[str, Any],
    mechanisms: list[dict[str, Any]] | None = None,
) -> str:
    """Hash mathematical content while discarding candidate-local lineage IDs."""
    frontier = candidate.get("frontier") if isinstance(candidate.get("frontier"), dict) else {}
    mechanism_set = _mechanism_set(candidate)
    accepted = set(_strings(mechanism_set.get("accepted_mechanism_ids")))
    selected = [
        item
        for item in (mechanisms or [])
        if str(item.get("id", "")) in accepted
    ]
    semantic_mechanisms = [
        {
            "proof_object": _text(item.get("proof_object")),
            "support_boundary": copy.deepcopy(item.get("support_boundary", {})),
            "requires": sorted(
                (
                    _dedup_capability(capability)
                    for capability in (item.get("interface") or {}).get(
                        "requires", []
                    )
                    if isinstance(capability, dict)
                ),
                key=canonical_hash,
            ),
            "provides": sorted(
                (
                    _dedup_capability(capability)
                    for capability in (item.get("interface") or {}).get(
                        "provides", []
                    )
                    if isinstance(capability, dict)
                ),
                key=canonical_hash,
            ),
        }
        for item in selected
    ]
    semantic_mechanisms.sort(key=canonical_hash)
    payload = {
        "positive_target": _dedup_target(frontier.get("positive_target")),
        "refutation_target": _dedup_target(frontier.get("refutation_target")),
        "base_assumption_ids": frontier.get("base_assumption_ids", []),
        "scope_constraints": sorted(
            [
                {
                    "statement": _text(item.get("statement")),
                    "rationale": _text(item.get("rationale")),
                }
                for item in frontier.get("scope_constraints", [])
                if isinstance(item, dict)
            ],
            key=canonical_hash,
        ),
        "mechanisms": semantic_mechanisms,
    }
    return canonical_hash(payload)


def _dedup_target(value: Any) -> dict[str, Any]:
    target = value if isinstance(value, dict) else {}
    conditions = _verification_conditions(
        target.get("verification_conditions")
        or target.get("validation_conditions")
    )
    return {
        "statement": _text(target.get("statement")),
        "verification_conditions": sorted(
            list(
                dict.fromkeys(
                    _verification_condition_statement(item)
                    for item in conditions
                    if _verification_condition_statement(item)
                )
            )
        ),
    }


def _dedup_capability(value: dict[str, Any]) -> dict[str, Any]:
    return {
        "statement": _text(value.get("statement")),
        "kind": _text(value.get("kind")),
        "mathematical_type": _text(
            value.get("mathematical_type") or value.get("type") or "assertion"
        ),
        "domain": _text(value.get("domain")),
        "quantifiers": copy.deepcopy(value.get("quantifiers", []))
        if isinstance(value.get("quantifiers"), list)
        else [],
    }


def candidate_evidence_rank(
    candidate: dict[str, Any],
    mechanisms: list[dict[str, Any]] | None = None,
) -> tuple[int, int, str]:
    validation = (
        candidate.get("validation_checks")
        if isinstance(candidate.get("validation_checks"), dict)
        else {}
    )
    checks = len(validation.get("toy_checks", [])) + len(
        validation.get("counterexample_checks", [])
    )
    checks += sum(
        len((item.get("validation_checks") or {}).get("toy_checks", []))
        + len(
            (item.get("validation_checks") or {}).get(
                "counterexample_checks", []
            )
        )
        for item in (mechanisms or [])
        if str(item.get("candidate_id", "")) == str(candidate.get("id", ""))
    )
    round_number = int((candidate.get("search_control") or {}).get("round", 0) or 0)
    return (-checks, round_number, _text(candidate.get("id")))


def normalize_joint_capability(
    value: Any,
    *,
    default_kind: str = "mechanism_output",
    default_provenance_refs: list[str] | None = None,
) -> dict[str, Any]:
    """Normalize one typed candidate capability and recompute its signature."""
    del default_provenance_refs
    raw = value if isinstance(value, dict) else {}
    kind = _text(raw.get("kind") or default_kind)
    if kind == "primitive":
        kind = "anchor_assumption"
    out = {
        "id": _text(raw.get("id")),
        "statement": _text(raw.get("statement")),
        "kind": kind,
        "mathematical_type": _text(
            raw.get("mathematical_type") or raw.get("type") or "assertion"
        ),
        "domain": _text(raw.get("domain")),
        "quantifiers": copy.deepcopy(raw.get("quantifiers", []))
        if isinstance(raw.get("quantifiers"), list)
        else [],
        "epistemic_status": _text(
            raw.get("epistemic_status")
            or ("primitive" if kind == "anchor_assumption" else "candidate")
        ).lower(),
        "satisfied_by": _strings(raw.get("satisfied_by")),
    }
    out["signature_hash"] = capability_signature_hash(out)
    return out


def joint_capability_signature(value: Any) -> str:
    """Return the canonical signature for one joint-search capability."""
    return _text(normalize_joint_capability(value).get("signature_hash"))


def _joint_capabilities(
    value: Any,
    *,
    default_kind: str,
    default_provenance_refs: list[str] | None = None,
) -> list[dict[str, Any]]:
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, list):
        return []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in value:
        capability = normalize_joint_capability(
            item,
            default_kind=default_kind,
            default_provenance_refs=default_provenance_refs,
        )
        signature = _text(capability.get("signature_hash"))
        if signature in seen:
            continue
        seen.add(signature)
        out.append(capability)
    return out


def _normalized_anchor_capability(
    anchor: dict[str, Any], assumption_id: str
) -> dict[str, Any]:
    assumption = next(
        (
            item
            for item in anchor.get("assumption_boundary", [])
            if isinstance(item, dict) and _text(item.get("id")) == assumption_id
        ),
        {},
    )
    return normalize_joint_capability(
        {
            "id": assumption_id,
            "statement": assumption.get("statement", ""),
            "kind": "anchor_assumption",
        },
        default_kind="anchor_assumption",
    )


def _joint_capability_errors(
    value: Any,
    *,
    path: str,
    allowed_kinds: set[str],
) -> list[str]:
    if not isinstance(value, list):
        return [f"{path} must be an array"]
    errors: list[str] = []
    signatures: set[str] = set()
    ids: dict[str, str] = {}
    for index, item in enumerate(value):
        item_path = f"{path}[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{item_path} must be an object")
            continue
        for field in ("id", "statement", "mathematical_type", "signature_hash"):
            if not _text(item.get(field)):
                errors.append(f"{item_path}.{field} is required")
        if item.get("kind") not in allowed_kinds:
            errors.append(f"{item_path}.kind is invalid")
        if not isinstance(item.get("quantifiers"), list):
            errors.append(f"{item_path}.quantifiers must be an array")
        if not isinstance(item.get("satisfied_by"), list):
            errors.append(f"{item_path}.satisfied_by must be an array")
        expected = capability_signature_hash(item)
        signature = _text(item.get("signature_hash"))
        if signature and signature != expected:
            errors.append(f"{item_path}.signature_hash is stale")
        if signature in signatures:
            errors.append(f"{path} contains duplicate capability signatures")
        signatures.add(signature)
        identifier = _text(item.get("id"))
        if identifier in ids and ids[identifier] != signature:
            errors.append(
                f"{path} reuses capability ID {identifier!r} with different semantics"
            )
        ids[identifier] = signature
    return errors


def _same_capability(left: Any, right: Any) -> bool:
    if not isinstance(left, dict) or not isinstance(right, dict):
        return False
    return _text(left.get("signature_hash")) == _text(right.get("signature_hash"))


def _same_capability_list(left: Any, right: Any) -> bool:
    if not isinstance(left, list) or not isinstance(right, list):
        return False
    return [
        _text(item.get("signature_hash")) for item in left if isinstance(item, dict)
    ] == [
        _text(item.get("signature_hash")) for item in right if isinstance(item, dict)
    ] and len(left) == len(right)


def _normalize_dependency_binding(value: Any) -> dict[str, str]:
    raw = value if isinstance(value, dict) else {}
    return {
        "mechanism_id": _text(
            raw.get("mechanism_id") or raw.get("producer_mechanism_id")
        ),
        "mechanism_revision_hash": _text(
            raw.get("mechanism_revision_hash")
            or raw.get("producer_revision_hash")
        ),
        "output_id": _text(raw.get("output_id") or raw.get("producer_output_id")),
        "output_signature_hash": _text(
            raw.get("output_signature_hash") or raw.get("producer_output_hash")
        ),
        "input_id": _text(raw.get("input_id") or raw.get("consumer_input_id")),
        "input_signature_hash": _text(raw.get("input_signature_hash")),
    }


def _normalize_dependency_bindings(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    return [
        _normalize_dependency_binding(item)
        for item in value
        if isinstance(item, dict)
    ]


def _dependency_binding_errors(value: Any, *, path: str) -> list[str]:
    if not isinstance(value, dict):
        return [f"{path} must be an object"]
    errors = [
        f"{path}.{field} is required"
        for field in (
            "mechanism_id",
            "mechanism_revision_hash",
            "output_id",
            "output_signature_hash",
            "input_id",
            "input_signature_hash",
        )
        if not _text(value.get(field))
    ]
    if _text(value.get("output_signature_hash")) != _text(
        value.get("input_signature_hash")
    ):
        errors.append(f"{path} output and input signatures must match")
    return errors


def _dependency_bindings_from_assessment(
    requires: list[dict[str, Any]],
    *,
    coverage_assessment: dict[str, Any],
    consumer_mechanism_id: str,
) -> list[dict[str, str]]:
    required_by_signature = {
        _text(item.get("signature_hash")): item
        for item in requires
        if isinstance(item, dict) and item.get("kind") == "mechanism_output"
    }
    hashes = coverage_assessment.get("mechanism_revision_hashes")
    hashes = hashes if isinstance(hashes, dict) else {}
    bindings: list[dict[str, str]] = []
    for step in coverage_assessment.get("composition_steps", []):
        if not isinstance(step, dict):
            continue
        producer_id = _text(step.get("mechanism_id"))
        if not producer_id or producer_id == consumer_mechanism_id:
            continue
        for output in step.get("produces", []):
            if not isinstance(output, dict):
                continue
            signature = _text(output.get("signature_hash"))
            required = required_by_signature.get(signature)
            if required is None:
                continue
            bindings.append(
                _normalize_dependency_binding(
                    {
                        "mechanism_id": producer_id,
                        "mechanism_revision_hash": hashes.get(producer_id, ""),
                        "output_id": output.get("id", ""),
                        "output_signature_hash": signature,
                        "input_id": required.get("id", ""),
                        "input_signature_hash": signature,
                    }
                )
            )
    return bindings


def _mechanism_set(candidate: dict[str, Any]) -> dict[str, Any]:
    current = candidate.get("mechanism_set")
    if isinstance(current, dict):
        return copy.deepcopy(current)
    legacy = candidate.get("mechanism_chain")
    return copy.deepcopy(legacy) if isinstance(legacy, dict) else {}


def _coverage_assessment_reference(value: Any) -> dict[str, str]:
    raw = value if isinstance(value, dict) else {}
    if not raw:
        return {}
    return {
        "id": _text(raw.get("id")),
        "assessment_hash": _text(raw.get("assessment_hash")),
    }


def _candidate_reference(candidate: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": _text(candidate.get("id")),
        "revision": int(candidate.get("revision", 0) or 0),
        "revision_hash": _text(candidate.get("candidate_revision_hash")),
        "frontier_signature": frontier_signature(candidate),
    }


def _candidate_revision_hash(candidate: dict[str, Any]) -> str:
    payload = copy.deepcopy(candidate)
    payload.pop("candidate_revision_hash", None)
    payload.pop("status", None)
    mechanism_set = payload.get("mechanism_set")
    if isinstance(mechanism_set, dict):
        mechanism_set["coverage_assessment_reference"] = {}
    return canonical_hash(payload)


def _candidate_target_capability(candidate: dict[str, Any]) -> dict[str, Any]:
    target = (candidate.get("frontier") or {}).get("positive_target", {})
    return normalize_joint_capability(
        {
            "id": _text(target.get("id")),
            "statement": _text(target.get("statement")),
            "kind": "mechanism_output",
        },
        default_kind="mechanism_output",
    )


def _joint_coverage_capability_sets(
    candidate: dict[str, Any],
    steps: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    target = _candidate_target_capability(candidate)
    required = [target]
    covered: list[dict[str, Any]] = []
    for step in steps:
        if not isinstance(step, dict):
            continue
        required.extend(
            copy.deepcopy(item)
            for item in step.get("consumes", [])
            if isinstance(item, dict) and item.get("kind") == "mechanism_output"
        )
        covered.extend(
            copy.deepcopy(item)
            for item in step.get("produces", [])
            if isinstance(item, dict)
        )
    required = _dedupe_joint_capabilities(required)
    covered = _dedupe_joint_capabilities(covered)
    covered_signatures = {_text(item.get("signature_hash")) for item in covered}
    missing = [
        item
        for item in required
        if _text(item.get("signature_hash")) not in covered_signatures
        and not any(
            _joint_capability_signature_aliases(item, covered_item)
            for covered_item in covered
        )
    ]
    return required, covered, missing


def _joint_coverage_ordered_gaps(
    candidate: dict[str, Any],
    steps: list[dict[str, Any]],
) -> list[str]:
    allowed_anchor_ids = set(
        _strings((candidate.get("frontier") or {}).get("base_assumption_ids"))
    )
    available: dict[str, dict[str, Any]] = {}
    gaps: list[str] = []
    for step in steps:
        if not isinstance(step, dict):
            continue
        for capability in step.get("consumes", []):
            if not isinstance(capability, dict):
                continue
            signature = _text(capability.get("signature_hash"))
            if capability.get("kind") == "anchor_assumption":
                if _text(capability.get("id")) not in allowed_anchor_ids:
                    gaps.append(signature)
            elif signature not in available and not any(
                _joint_capability_signature_aliases(capability, available_capability)
                for available_capability in available.values()
            ):
                gaps.append(signature)
        for item in step.get("produces", []):
            if isinstance(item, dict) and _text(item.get("signature_hash")):
                available[_text(item.get("signature_hash"))] = item
    target = _candidate_target_capability(candidate)
    target_signature = _text(target.get("signature_hash"))
    if target_signature not in available and not any(
        _joint_capability_signature_aliases(target, available_capability)
        for available_capability in available.values()
    ):
        gaps.append(target_signature)
    return _strings(gaps)


def _joint_capability_signature_aliases(
    required: dict[str, Any], provided: dict[str, Any]
) -> bool:
    """Permit deterministic closure for pure type/signature projections."""
    if _text(required.get("kind")) != _text(provided.get("kind")):
        return False
    if _text(required.get("id")) != _text(provided.get("id")):
        return False
    return _normalized_capability_statement(required) == _normalized_capability_statement(
        provided
    )


def _normalized_capability_statement(capability: dict[str, Any]) -> str:
    return re.sub(r"\s+", " ", _text(capability.get("statement"))).strip()


def _dedupe_joint_capabilities(
    capabilities: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for capability in capabilities:
        signature = _text(capability.get("signature_hash"))
        if not signature or signature in seen:
            continue
        seen.add(signature)
        out.append(capability)
    return out


def _target(value: Any) -> dict[str, Any]:
    raw = value if isinstance(value, dict) else {}
    conditions = raw.get("verification_conditions")
    if conditions is None:
        conditions = raw.get("validation_conditions")
    target = {
        "id": _text(raw.get("id")),
        "statement": _text(raw.get("statement")),
        "verification_conditions": _verification_conditions(conditions),
    }
    if _text(raw.get("latex")):
        target["latex"] = _text(raw.get("latex"))
    return target


def _verification_conditions(value: Any) -> list[Any]:
    if not isinstance(value, list):
        return []
    out: list[Any] = []
    seen: set[str] = set()
    for item in value:
        if isinstance(item, dict):
            statement = _text(item.get("statement"))
            if not statement:
                continue
            normalized: Any = {"statement": statement}
            if _text(item.get("latex")):
                normalized["latex"] = _text(item.get("latex"))
            key = canonical_runtime_hash(normalized)
        else:
            normalized = _text(item)
            if not normalized:
                continue
            key = f"statement::{normalized}"
        if key in seen:
            continue
        seen.add(key)
        out.append(normalized)
    return out


def _verification_condition_statement(value: Any) -> str:
    if isinstance(value, dict):
        return _text(value.get("statement"))
    return _text(value)


def _explicit_anchor_assumptions(
    seed: dict[str, Any],
    readiness: dict[str, Any],
    claim_shape: dict[str, Any],
) -> list[dict[str, str]]:
    raw = claim_shape.get("assumptions")
    if not isinstance(raw, list):
        raw = readiness.get("assumptions")
    if not isinstance(raw, list):
        raw = seed.get("assumptions")
    if not isinstance(raw, list):
        return []
    assumptions: list[dict[str, str]] = []
    for index, item in enumerate(raw, start=1):
        if isinstance(item, dict):
            statement = _text(item.get("statement"))
            assumption_id = slug(item.get("id") or f"anchor_assumption_{index}")
        else:
            statement = _text(item)
            assumption_id = f"anchor_assumption_{index}"
        if not statement:
            continue
        assumptions.append(
            {
                "id": assumption_id,
                "statement": statement,
                "source": "raw_seed",
            }
        )
    return assumptions


def _bottleneck(value: Any) -> dict[str, str]:
    raw = value if isinstance(value, dict) else {}
    return {"id": _text(raw.get("id")), "statement": _text(raw.get("statement"))}


def _support_boundary(value: Any) -> dict[str, Any]:
    raw = value if isinstance(value, dict) else {}
    return {
        "supported_claim": _text(raw.get("supported_claim")),
        "excluded_core_ids": _strings(raw.get("excluded_core_ids")),
        "noncoverage_statement": _text(raw.get("noncoverage_statement")),
        "correctness_scope": _text(raw.get("correctness_scope")),
    }


def _normalize_unresolved_cores(value: Any) -> list[dict[str, str]]:
    cores: list[dict[str, str]] = []
    for raw in value if isinstance(value, list) else []:
        if not isinstance(raw, dict):
            continue
        cores.append(
            {
                "id": _text(raw.get("id")),
                "statement": _text(raw.get("statement")),
                "obstruction_class": _text(raw.get("obstruction_class")).lower(),
                "why_nonformal": _text(raw.get("why_nonformal")),
                "boundedness": _text(raw.get("boundedness")),
                "smallest_progress_certificate": _text(
                    raw.get("smallest_progress_certificate")
                ),
                "coupling_rationale": _text(raw.get("coupling_rationale")),
            }
        )
    return cores


def _unresolved_core_errors(value: Any, *, path: str) -> list[str]:
    if not isinstance(value, list):
        return [f"{path} must be an array"]
    errors: list[str] = []
    if not 1 <= len(value) <= 3:
        errors.append(f"{path} must contain between one and three mathematical cores")
    ids: list[str] = []
    for index, item in enumerate(value):
        item_path = f"{path}[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{item_path} must be an object")
            continue
        core_id = _text(item.get("id"))
        ids.append(core_id)
        for field in (
            "id",
            "statement",
            "why_nonformal",
            "boundedness",
            "smallest_progress_certificate",
            "coupling_rationale",
        ):
            if not _text(item.get(field)):
                errors.append(f"{item_path}.{field} is required")
        if _text(item.get("obstruction_class")) not in UNRESOLVED_CORE_CLASSES:
            errors.append(f"{item_path}.obstruction_class is invalid")
    if len(ids) != len(set(ids)) or any(not item for item in ids):
        errors.append(f"{path} IDs must be unique nonempty strings")
    return errors


def _audit(value: Any) -> dict[str, str]:
    raw = value if isinstance(value, dict) else {}
    return {"outcome": _text(raw.get("outcome")).lower(), "reason": _text(raw.get("reason"))}


def _statement_audit(value: Any) -> dict[str, str]:
    raw = value if isinstance(value, dict) else {}
    return {
        "outcome": _text(raw.get("outcome")).lower(),
        "definition_closure_check": _text(raw.get("definition_closure_check")),
        "assumption_check": _text(raw.get("assumption_check")),
        "target_duality_check": _text(raw.get("target_duality_check")),
        "route_vs_target_refutation_check": _text(
            raw.get("route_vs_target_refutation_check")
        ),
    }


def _candidate_statement_audit(value: Any) -> dict[str, str]:
    raw = value if isinstance(value, dict) else {}
    return {
        "outcome": _text(raw.get("outcome")).lower(),
        "definition_closure_check": _text(raw.get("definition_closure_check")),
        "assumption_check": _text(raw.get("assumption_check")),
        "target_duality_check": _text(raw.get("target_duality_check")),
    }


def _composition_correctness_audit(value: Any) -> dict[str, Any]:
    raw = value if isinstance(value, dict) else {}
    return {
        "outcome": _text(raw.get("outcome")).lower(),
        "checked_mechanism_ids": _strings(raw.get("checked_mechanism_ids")),
        "checked_composition_steps": [
            {
                "order": int(item.get("order", index) or index),
                "mechanism_id": _text(item.get("mechanism_id")),
                "result": _text(item.get("result")),
            }
            for index, item in enumerate(
                raw.get("checked_composition_steps", []), start=1
            )
            if isinstance(item, dict)
        ],
        "checked_dependency_bindings": _normalize_dependency_bindings(
            raw.get("checked_dependency_bindings", [])
        ),
        "first_failed_mechanism_id": _text(raw.get("first_failed_mechanism_id")),
        "first_failed_step": _text(raw.get("first_failed_step")),
        "derivation_check": _text(raw.get("derivation_check")),
        "closure_check": _text(raw.get("closure_check")),
        "simultaneous_realizability_check": _text(
            raw.get("simultaneous_realizability_check")
        ),
        "nonredundancy_check": _text(raw.get("nonredundancy_check")),
    }


def _counterexample_audit(value: Any) -> dict[str, str]:
    raw = value if isinstance(value, dict) else {}
    return {
        "outcome": _text(raw.get("outcome")).lower(),
        "tested_instance": _text(raw.get("tested_instance")),
        "assumption_check": _text(raw.get("assumption_check")),
        "calculation": _text(raw.get("calculation")),
        "failure_target": _text(raw.get("failure_target")).lower(),
    }


def _value_audit(value: Any) -> dict[str, str]:
    raw = value if isinstance(value, dict) else {}
    return {
        "outcome": _text(raw.get("outcome")).lower(),
        "closest_result_delta": _text(raw.get("closest_result_delta")),
        "proof_value": _text(raw.get("proof_value")),
        "refutation_value": _text(raw.get("refutation_value")),
        "partial_progress_value": _text(raw.get("partial_progress_value")),
    }


def _difficulty_audit(value: Any) -> dict[str, str]:
    raw = value if isinstance(value, dict) else {}
    return {
        "outcome": _text(raw.get("outcome")).lower(),
        "first_step": _text(raw.get("first_step")),
        "bottleneck": _text(raw.get("bottleneck")),
        "boundedness_check": _text(raw.get("boundedness_check")),
        "progress_certificate": _text(raw.get("progress_certificate")),
    }


def _candidate_difficulty_audit(value: Any) -> dict[str, str]:
    raw = value if isinstance(value, dict) else {}
    return {
        "outcome": _text(raw.get("outcome")).lower(),
        "bottleneck": _text(raw.get("bottleneck")),
        "boundedness_check": _text(raw.get("boundedness_check")),
        "progress_certificate": _text(raw.get("progress_certificate")),
    }


def _records(value: Any, *, fields: tuple[str, ...]) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    out: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        record: dict[str, Any] = {}
        for field in fields:
            raw = item.get(field)
            if isinstance(raw, list):
                record[field] = copy.deepcopy(raw)
            else:
                record[field] = _text(raw)
        if _text(item.get("latex")):
            record["latex"] = _text(item.get("latex"))
        out.append(record)
    return out


def _strings(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(_text(item) for item in value if _text(item)))


def _text(value: Any) -> str:
    return str(value or "").strip()


def _contains_legacy_audit_field(value: Any) -> bool:
    forbidden = {
        "evidence",
        "evidence_ledger",
        "evidence_receipt",
        "evidence_refs",
        "provenance_refs",
        "source_evidence_refs",
        "source_refs",
    }
    if isinstance(value, dict):
        return any(
            str(key) in forbidden
            or "provenance" in str(key).lower()
            or "receipt" in str(key).lower()
            or _contains_legacy_audit_field(item)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(_contains_legacy_audit_field(item) for item in value)
    return False


def _semantic_hash(value: dict[str, Any], *, ignored: set[str]) -> str:
    clean = {key: copy.deepcopy(item) for key, item in value.items() if key not in ignored}
    return canonical_hash(clean)


def slug(value: Any) -> str:
    text = re.sub(r"[^A-Za-z0-9_.-]+", "_", _text(value)).strip("._-")
    return (text or "candidate")[:140]


__all__ = [
    "CANDIDATE_ACTIONS",
    "CANDIDATE_CHALLENGE_SCHEMA_VERSION",
    "FRONTIER_REFUTATION_PROBE_SCHEMA_VERSION",
    "LEGACY_CANDIDATE_CHALLENGE_SCHEMA_VERSION",
    "SUPPORTED_CANDIDATE_CHALLENGE_SCHEMA_VERSIONS",
    "CANDIDATE_STATUSES",
    "CHALLENGE_DECISIONS",
    "JOINT_PIPELINE_SCHEMA_VERSION",
    "LEGACY_JOINT_PIPELINE_SCHEMA_VERSION",
    "SUPPORTED_JOINT_PIPELINE_SCHEMA_VERSIONS",
    "JOINT_PIPELINE_STATUSES",
    "JOINT_CAPABILITY_KINDS",
    "JOINT_COVERAGE_ASSESSMENT_SCHEMA_VERSION",
    "JOINT_COVERAGE_DECISIONS",
    "JOINT_COVERAGE_SUGGESTED_KINDS",
    "JOINT_COVERAGE_STATUSES",
    "JOINT_MECHANISM_SCHEMA_VERSION",
    "JOINT_MECHANISM_ROLES",
    "JOINT_MECHANISM_STATUSES",
    "MECHANISM_ACCEPTANCE_RECEIPT_SCHEMA_VERSION",
    "RESEARCH_CANDIDATE_SCHEMA_VERSION",
    "TARGET_ANCHOR_SCHEMA_VERSION",
    "build_target_anchor",
    "build_mechanism_acceptance_receipt",
    "bind_candidate_coverage_assessment",
    "bind_joint_mechanism_dependencies",
    "candidate_challenge_errors",
    "candidate_deduplication_key",
    "candidate_evidence_rank",
    "emit_eligibility_errors",
    "frontier_refutation_probe_errors",
    "frontier_signature",
    "joint_capability_signature",
    "joint_coverage_assessment_errors",
    "joint_pipeline_state_errors",
    "joint_mechanism_errors",
    "joint_mechanism_repair_invariant_errors",
    "joint_mechanism_dependency_errors",
    "mechanism_acceptance_receipt_envelope_errors",
    "mechanism_acceptance_receipt_errors",
    "normalize_candidate_challenge",
    "normalize_joint_capability",
    "normalize_joint_coverage_assessment",
    "normalize_joint_pipeline_state",
    "normalize_joint_mechanism",
    "normalize_research_candidate",
    "refresh_research_candidate_hash",
    "research_candidate_errors",
    "select_candidate_mechanisms",
    "slug",
    "target_anchor_errors",
    "transition_research_candidate",
]
