"""Content-addressed evidence for compact critic decisions."""

from __future__ import annotations

import copy
from typing import Any

from conjecturer.pipeline.contracts import canonical_runtime_hash

CRITIC_EVIDENCE_SCHEMA_VERSION = "critic_evidence/v1"
CRITIC_EVIDENCE_STORAGE = "external_v1"


def critic_evidence_hash(evidence: dict[str, Any]) -> str:
    payload = copy.deepcopy(evidence)
    payload.pop("evidence_hash", None)
    return canonical_runtime_hash(payload)


def externalize_raw_critic_evidence(
    decision: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Move a raw Critic's detailed audit into a separately stored record."""
    compact = copy.deepcopy(decision)
    review = compact.pop("math_review", None)
    if compact.get("stage") != "raw_seed" or not isinstance(review, dict):
        return compact, None
    if isinstance(review.get("review_groups"), list):
        review.pop("deep_attacks", None)

    decision_id = str(compact.get("id", ""))
    evidence_id = decision_id.replace("critic-decision::", "critic-evidence::", 1)
    if not evidence_id or evidence_id == decision_id:
        evidence_id = f"critic-evidence::{decision_id}"
    evidence = {
        "schema_version": CRITIC_EVIDENCE_SCHEMA_VERSION,
        "id": evidence_id,
        "critic_decision_id": decision_id,
        "stage": "raw_seed",
        "record_id": str(compact.get("record_id", "")),
        "input_revision_hash": str(compact.get("input_revision_hash", "")),
        "attempt": int(compact.get("attempt", 0) or 0),
        "branch_id": str(compact.get("branch_id", "")),
        "review": review,
    }
    evidence["evidence_hash"] = critic_evidence_hash(evidence)
    compact["evidence_storage"] = CRITIC_EVIDENCE_STORAGE
    compact["evidence_references"] = [
        {
            "artifact_kind": "critic_evidence",
            "id": evidence_id,
            "evidence_hash": evidence["evidence_hash"],
        }
    ]
    return compact, evidence


def critic_evidence_errors(evidence: Any) -> list[str]:
    if not isinstance(evidence, dict):
        return ["critic evidence must be an object"]
    errors: list[str] = []
    if evidence.get("schema_version") != CRITIC_EVIDENCE_SCHEMA_VERSION:
        errors.append("critic evidence schema_version is invalid")
    for field in (
        "id",
        "critic_decision_id",
        "stage",
        "record_id",
        "input_revision_hash",
        "branch_id",
    ):
        if not str(evidence.get(field, "")).strip():
            errors.append(f"critic evidence {field} is required")
    if evidence.get("stage") != "raw_seed":
        errors.append("critic evidence stage must be raw_seed")
    if not isinstance(evidence.get("review"), dict):
        errors.append("critic evidence review must be an object")
    try:
        attempt = int(evidence.get("attempt", 0) or 0)
    except (TypeError, ValueError):
        attempt = 0
    if attempt < 1:
        errors.append("critic evidence attempt must be positive")
    if str(evidence.get("evidence_hash", "")) != critic_evidence_hash(evidence):
        errors.append("critic evidence hash is stale")
    return errors


def critic_evidence_reference_errors(
    decision: dict[str, Any],
    evidence_by_id: dict[str, dict[str, Any]],
) -> list[str]:
    if decision.get("evidence_storage") != CRITIC_EVIDENCE_STORAGE:
        return []
    references = decision.get("evidence_references")
    if not isinstance(references, list) or len(references) != 1:
        return ["external raw Critic decision requires exactly one evidence reference"]
    reference = references[0]
    if not isinstance(reference, dict):
        return ["critic evidence reference must be an object"]
    if reference.get("artifact_kind") != "critic_evidence":
        return ["critic evidence reference artifact_kind is invalid"]
    evidence = evidence_by_id.get(str(reference.get("id", "")))
    if evidence is None:
        return ["critic evidence reference cannot be resolved"]
    errors = critic_evidence_errors(evidence)
    if str(reference.get("evidence_hash", "")) != str(
        evidence.get("evidence_hash", "")
    ):
        errors.append("critic evidence reference hash does not match")
    bindings = {
        "critic_decision_id": "id",
        "stage": "stage",
        "record_id": "record_id",
        "input_revision_hash": "input_revision_hash",
        "attempt": "attempt",
        "branch_id": "branch_id",
    }
    for evidence_field, decision_field in bindings.items():
        if evidence.get(evidence_field) != decision.get(decision_field):
            errors.append(
                f"critic evidence {evidence_field} does not match its decision"
            )
    return list(dict.fromkeys(errors))


__all__ = [
    "CRITIC_EVIDENCE_SCHEMA_VERSION",
    "CRITIC_EVIDENCE_STORAGE",
    "critic_evidence_errors",
    "critic_evidence_hash",
    "critic_evidence_reference_errors",
    "externalize_raw_critic_evidence",
]
