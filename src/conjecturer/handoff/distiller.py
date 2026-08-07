"""Project current semi-open tasks into prover handoffs deterministically."""

from __future__ import annotations

import copy
import hashlib
import pathlib
import re
from typing import Any

from conjecturer.infrastructure.io_utils import read_jsonl
from conjecturer.pipeline.contracts import (
    PROMOTION_RECEIPT_SCHEMA_VERSION,
    SEMI_OPEN_SCHEMA_VERSION,
    artifact_trust_hash,
    canonical_hash,
    canonical_runtime_hash,
)
from conjecturer.pipeline.direct_sop import DIRECT_SOP_PROJECTION_VERSION

from .gates import SCHEMA_VERSION, VIEW_SCHEMA_VERSION, gate_handoff, gate_handoff_view
from .hashing import projection_hash
from .lineage import (
    build_handoff_references,
    project_target_capability_contract,
    resolve_semi_open_lineage,
)


def distill_audit_record(
    audit: dict[str, Any],
    *,
    source_file: str,
    dry_run: bool = False,
    max_retries: int = 0,
) -> tuple[dict[str, Any], list[str]]:
    """Build one canonical handoff without model rewriting or schema fallback."""
    del max_retries
    if audit.get("schema_version") != SEMI_OPEN_SCHEMA_VERSION:
        return {}, [
            "source schema_version must be "
            f"{SEMI_OPEN_SCHEMA_VERSION}; legacy distillation is unsupported"
        ]
    lineage, source_failures = resolve_semi_open_lineage(
        audit, source_file=source_file
    )
    if source_failures:
        return {}, source_failures
    source_mode = str(audit.get("validation_mode", ""))
    source_acceptance = str(audit.get("acceptance_state", ""))
    expected_source_acceptance = {
        "live": "accepted",
        "dry_run": "fixture",
    }.get(source_mode)
    if expected_source_acceptance is None or source_acceptance != expected_source_acceptance:
        return {}, [
            "semi-open source requires explicit live/accepted or dry_run/fixture trust labels"
        ]
    if not dry_run and (
        source_mode != "live" or source_acceptance != "accepted"
    ):
        return {}, [
            "non-live or schema-only semi-open source cannot be promoted to a live handoff"
        ]
    trust_failures = (
        []
        if audit.get("projection_version") == DIRECT_SOP_PROJECTION_VERSION
        else _source_trust_receipt_failures(audit, source_file=source_file)
    )
    if trust_failures:
        return {}, trust_failures
    handoff = build_handoff_bundle(
        audit,
        source_file=source_file,
        lineage=lineage,
        validation_mode="dry_run" if dry_run or source_mode != "live" else "live",
    )
    return handoff, gate_handoff(handoff)


def _source_trust_receipt_failures(
    audit: dict[str, Any],
    *,
    source_file: str,
) -> list[str]:
    """Verify the committed SOP promotion decision instead of trusting labels."""

    source_path = pathlib.Path(source_file).expanduser().resolve()
    work_dir = source_path.parent / "work"
    receipt_path = work_dir / "promotion_receipts.jsonl"
    decision_path = work_dir / "critic_decisions.jsonl"
    for path, label in (
        (receipt_path, "promotion receipts"),
        (decision_path, "critic decisions"),
    ):
        if not path.is_file():
            return [f"semi-open source {label} artifact does not exist: {path}"]
    try:
        receipts = read_jsonl(receipt_path)
        decisions = read_jsonl(decision_path)
    except (OSError, ValueError) as exc:
        return [f"cannot read semi-open trust artifacts: {exc}"]

    record_id = str(audit.get("id", ""))
    revision_hash = str(audit.get("semi_open_revision_hash", ""))
    matches = [
        item
        for item in receipts
        if item.get("stage") == "semi_open_problem"
        and str(item.get("record_id", "")) == record_id
        and str(item.get("record_revision_hash", "")) == revision_hash
    ]
    if len(matches) != 1:
        return [
            "semi-open source requires exactly one revision-bound promotion receipt"
        ]
    receipt = matches[0]
    failures: list[str] = []
    if receipt.get("schema_version") != PROMOTION_RECEIPT_SCHEMA_VERSION:
        failures.append(
            "semi-open promotion receipt schema_version must be "
            f"{PROMOTION_RECEIPT_SCHEMA_VERSION}"
        )
    if receipt.get("decision") != "promote":
        failures.append("semi-open promotion receipt decision must be promote")
    if receipt.get("validation_mode") != audit.get("validation_mode"):
        failures.append("semi-open trust mode disagrees with its promotion receipt")
    if receipt.get("acceptance_state") != audit.get("acceptance_state"):
        failures.append(
            "semi-open acceptance state disagrees with its promotion receipt"
        )
    if receipt.get("record_trust_hash") != artifact_trust_hash(audit):
        failures.append("semi-open exact trust hash disagrees with its promotion receipt")
    receipt_payload = dict(receipt)
    stored_receipt_hash = str(receipt_payload.pop("receipt_hash", ""))
    if not stored_receipt_hash or stored_receipt_hash != canonical_runtime_hash(
        receipt_payload
    ):
        failures.append("semi-open promotion receipt hash is stale")

    decision_hash = str(receipt.get("decision_hash", ""))
    matching_decisions = [
        item
        for item in decisions
        if canonical_hash(item) == decision_hash
        and item.get("stage") == "semi_open_problem"
        and item.get("decision") == "promote"
        and str(item.get("record_id", "")) == record_id
        and str(item.get("input_revision_hash", "")) == revision_hash
    ]
    if len(matching_decisions) != 1:
        failures.append(
            "semi-open promotion receipt has no unique matching Critic decision"
        )
    return list(dict.fromkeys(failures))


def build_handoff_bundle(
    semi_open: dict[str, Any],
    *,
    source_file: str,
    lineage: dict[str, Any] | None = None,
    validation_mode: str,
) -> dict[str, Any]:
    """Project current fields faithfully into a canonical, auditable bundle."""
    if validation_mode not in {"live", "dry_run"}:
        raise ValueError("handoff validation_mode must be explicitly live or dry_run")
    if lineage is None:
        lineage, failures = resolve_semi_open_lineage(
            semi_open, source_file=source_file
        )
        if failures:
            raise ValueError("invalid semi-open lineage: " + "; ".join(failures))
    if semi_open.get("projection_version") == DIRECT_SOP_PROJECTION_VERSION:
        return _build_direct_handoff_bundle(
            semi_open,
            source_file=source_file,
            lineage=lineage,
            validation_mode=validation_mode,
        )
    theoremization = (
        semi_open.get("theoremization")
        if isinstance(semi_open.get("theoremization"), dict)
        else {}
    )
    composition = (
        semi_open.get("composition")
        if isinstance(semi_open.get("composition"), dict)
        else {}
    )
    scope = (
        semi_open.get("scope_and_assumptions")
        if isinstance(semi_open.get("scope_and_assumptions"), dict)
        else {}
    )
    bundle_ref = (
        semi_open.get("mechanism_bundle_reference")
        if isinstance(semi_open.get("mechanism_bundle_reference"), dict)
        else {}
    )
    chain = copy.deepcopy(composition.get("steps", []))
    interfaces = [
        {
            "mechanism_id": str(step.get("mechanism_id", "")),
            "requires": copy.deepcopy(step.get("consumes", [])),
            "provides": copy.deepcopy(step.get("produces", [])),
        }
        for step in chain
        if isinstance(step, dict)
    ]
    target_contract = lineage.get("target_capability_contract", {})
    references = build_handoff_references(
        semi_open,
        lineage,
        source_file=source_file,
    )
    source_id = str(semi_open.get("id", ""))
    handoff = {
        "id": _slug(f"{source_id}__handoff"),
        "schema_version": SCHEMA_VERSION,
        "source_semi_open_problem_id": source_id,
        "title": str(semi_open.get("title", "")),
        "problem_type": "prove_or_refute",
        "definitions": copy.deepcopy(theoremization.get("defined_objects", [])),
        "assumptions": copy.deepcopy(theoremization.get("assumptions", [])),
        "target_question": str(theoremization.get("target_question", "")),
        "positive_target": copy.deepcopy(semi_open.get("positive_target", {})),
        "refutation_target": copy.deepcopy(semi_open.get("refutation_target", {})),
        "scope_limits": _string_list(scope.get("scope_limits")),
        "scope_constraints": copy.deepcopy(scope.get("scope_constraints", [])),
        "forbidden_shortcuts": _string_list(scope.get("forbidden_shortcuts")),
        "formal_context": copy.deepcopy(semi_open.get("formal_context", {})),
        "target_reduction": copy.deepcopy(semi_open.get("target_reduction", {})),
        "open_obligations": copy.deepcopy(semi_open.get("open_obligations", [])),
        "value_contract": copy.deepcopy(semi_open.get("value_contract", {})),
        "difficulty_contract": copy.deepcopy(semi_open.get("difficulty_contract", {})),
        "prover_probe": copy.deepcopy(semi_open.get("prover_probe", {})),
        "global_impact_path": copy.deepcopy(semi_open.get("global_impact_path", {})),
        "outcome_effects": copy.deepcopy(semi_open.get("outcome_effects", {})),
        "composition_chain": chain,
        "entry_obligations": copy.deepcopy(composition.get("entry_obligations", [])),
        "projection_obligations": copy.deepcopy(
            composition.get("projection_obligations", [])
        ),
        "compatibility_obligations": copy.deepcopy(
            composition.get("compatibility_obligations", [])
        ),
        "mechanism_interfaces": interfaces,
        "target_capability_contract": project_target_capability_contract(
            target_contract
        ),
        **references,
        "bundle_revision_hash": str(bundle_ref.get("revision_hash", "")),
        # Dry-run projections are usable fixtures, but are never formal
        # accepted handoffs.  The state is intentionally explicit and is
        # included in the manifest without affecting the semantic hash.
        "validation_mode": validation_mode,
        "acceptance_state": "schema_validated" if validation_mode != "live" else "accepted",
        "audit_ref": {
            "source_file": references["source_semi_open_problem_reference"][
                "record_file"
            ],
            "source_record_id": source_id,
            "source_revision_hash": str(
                semi_open.get("semi_open_revision_hash", "")
            ),
        },
    }
    handoff["canonical_projection_hash"] = projection_hash(handoff)
    return handoff


def _build_direct_handoff_bundle(
    semi_open: dict[str, Any],
    *,
    source_file: str,
    lineage: dict[str, Any],
    validation_mode: str,
) -> dict[str, Any]:
    theoremization = (
        semi_open.get("theoremization")
        if isinstance(semi_open.get("theoremization"), dict)
        else {}
    )
    scope = (
        semi_open.get("scope_and_assumptions")
        if isinstance(semi_open.get("scope_and_assumptions"), dict)
        else {}
    )
    mechanisms = copy.deepcopy(semi_open.get("supporting_joint_mechanisms", []))
    source_path = pathlib.Path(source_file).expanduser().resolve()
    source_id = str(semi_open.get("id", ""))
    handoff = {
        "id": _slug(f"{source_id}__handoff"),
        "schema_version": SCHEMA_VERSION,
        "projection_version": "direct_prover_handoff/v1",
        "source_semi_open_problem_id": source_id,
        "title": str(semi_open.get("title", "")),
        "problem_type": "prove_or_refute",
        "definitions": copy.deepcopy(theoremization.get("defined_objects", [])),
        "assumptions": copy.deepcopy(theoremization.get("assumptions", [])),
        "target_question": str(theoremization.get("target_question", "")),
        "positive_target": copy.deepcopy(semi_open.get("positive_target", {})),
        "refutation_target": copy.deepcopy(semi_open.get("refutation_target", {})),
        "scope_limits": [str(scope.get("scope", ""))]
        if str(scope.get("scope", "")).strip()
        else [],
        "scope_constraints": copy.deepcopy(scope.get("scope_constraints", [])),
        "forbidden_shortcuts": _string_list(scope.get("forbidden_shortcuts")),
        "formal_context": copy.deepcopy(semi_open.get("formal_context", {})),
        "open_obligations": copy.deepcopy(semi_open.get("open_obligations", [])),
        "value_contract": copy.deepcopy(semi_open.get("value_contract", {})),
        "difficulty_contract": copy.deepcopy(
            semi_open.get("difficulty_contract", {})
        ),
        "validation_checks": copy.deepcopy(semi_open.get("validation_checks", {})),
        "prover_probe": copy.deepcopy(semi_open.get("prover_probe", {})),
        "mechanism_interfaces": [
            {
                "mechanism_id": str(item.get("id", "")),
                "requires": copy.deepcopy(
                    (item.get("interface") or {}).get("requires", [])
                ),
                "provides": copy.deepcopy(
                    (item.get("interface") or {}).get("provides", [])
                ),
            }
            for item in mechanisms
            if isinstance(item, dict)
        ],
        "supporting_joint_mechanisms": mechanisms,
        "source_semi_open_problem_reference": {
            "id": source_id,
            "record_file": str(source_path),
            "revision_hash": str(semi_open.get("semi_open_revision_hash", "")),
        },
        "raw_seed_reference": {
            **copy.deepcopy(semi_open.get("raw_seed_reference", {})),
            "record_file": str(source_path.parent / "raw_seeds.jsonl"),
        },
        "candidate_reference": {
            **copy.deepcopy(semi_open.get("candidate_reference", {})),
            "record_file": str(source_path.parent / "research_candidates.jsonl"),
        },
        "target_anchor_reference": {
            **copy.deepcopy(semi_open.get("target_anchor_reference", {})),
            "record_file": str(source_path.parent / "target_anchors.jsonl"),
        },
        "coverage_assessment_reference": {
            **copy.deepcopy(semi_open.get("coverage_assessment_reference", {})),
            "record_file": str(
                source_path.parent / "joint_coverage_assessments.jsonl"
            ),
        },
        "final_challenge_reference": {
            **copy.deepcopy(semi_open.get("final_challenge_reference", {})),
            "record_file": str(source_path.parent / "candidate_challenges.jsonl"),
        },
        "joint_mechanism_record_file": str(
            source_path.parent / "joint_mechanisms.jsonl"
        ),
        "validation_mode": validation_mode,
        "acceptance_state": (
            "schema_validated" if validation_mode != "live" else "accepted"
        ),
        "audit_ref": {
            "source_file": str(source_path),
            "source_record_id": source_id,
            "source_revision_hash": str(
                semi_open.get("semi_open_revision_hash", "")
            ),
        },
    }
    del lineage
    handoff["canonical_projection_hash"] = projection_hash(handoff)
    return handoff


def resolve_handoff_views(canonical: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Resolve blind, assisted, and refutation-only visibility views."""
    common = {
        "schema_version": VIEW_SCHEMA_VERSION,
        "projection_version": str(canonical.get("projection_version", "legacy")),
        "source_handoff_id": str(canonical.get("id", "")),
        "title": str(canonical.get("title", "")),
        "problem_type": "prove_or_refute",
        "scope_limits": copy.deepcopy(canonical.get("scope_limits", [])),
        "scope_constraints": copy.deepcopy(
            canonical.get("scope_constraints", [])
        ),
        "forbidden_shortcuts": copy.deepcopy(canonical.get("forbidden_shortcuts", [])),
        "formal_context": copy.deepcopy(canonical.get("formal_context", {})),
        "open_obligations": copy.deepcopy(canonical.get("open_obligations", [])),
        "canonical_projection_hash": str(
            canonical.get("canonical_projection_hash") or projection_hash(canonical)
        ),
        "validation_mode": str(canonical.get("validation_mode", "")),
        "acceptance_state": str(canonical.get("acceptance_state", "")),
    }
    blind_common = {
        **copy.deepcopy(common),
        "definitions": _without_provenance(canonical.get("definitions", [])),
        "assumptions": _without_provenance(canonical.get("assumptions", [])),
        "formal_context": _without_provenance(canonical.get("formal_context", {})),
        "open_obligations": _without_provenance(canonical.get("open_obligations", [])),
    }
    assisted_common = {
        **copy.deepcopy(common),
        "definitions": copy.deepcopy(canonical.get("definitions", [])),
        "assumptions": copy.deepcopy(canonical.get("assumptions", [])),
    }
    blind = {
        **copy.deepcopy(blind_common),
        "id": f"{canonical.get('id', '')}__blind",
        "view": "blind",
        "target_question": str(canonical.get("target_question", "")),
        "positive_target": _without_provenance(canonical.get("positive_target", {})),
        "refutation_target": _without_provenance(
            canonical.get("refutation_target", {})
        ),
    }
    assisted = {
        **assisted_common,
        "id": f"{canonical.get('id', '')}__assisted",
        "view": "assisted",
        "target_question": str(canonical.get("target_question", "")),
        "positive_target": copy.deepcopy(canonical.get("positive_target", {})),
        "refutation_target": copy.deepcopy(canonical.get("refutation_target", {})),
        "target_reduction": copy.deepcopy(canonical.get("target_reduction", {})),
        "value_contract": copy.deepcopy(canonical.get("value_contract", {})),
        "difficulty_contract": copy.deepcopy(canonical.get("difficulty_contract", {})),
        "prover_probe": copy.deepcopy(canonical.get("prover_probe", {})),
        "global_impact_path": copy.deepcopy(canonical.get("global_impact_path", {})),
        "outcome_effects": copy.deepcopy(canonical.get("outcome_effects", {})),
        "mechanism_interfaces": copy.deepcopy(canonical.get("mechanism_interfaces", [])),
        "composition_chain": copy.deepcopy(canonical.get("composition_chain", [])),
        "entry_obligations": copy.deepcopy(canonical.get("entry_obligations", [])),
        "projection_obligations": copy.deepcopy(
            canonical.get("projection_obligations", [])
        ),
        "compatibility_obligations": copy.deepcopy(
            canonical.get("compatibility_obligations", [])
        ),
        "mechanism_references": copy.deepcopy(canonical.get("mechanism_references", [])),
        "supporting_joint_mechanisms": copy.deepcopy(
            canonical.get("supporting_joint_mechanisms", [])
        ),
        "validation_checks": copy.deepcopy(canonical.get("validation_checks", {})),
        "target_capability_contract": copy.deepcopy(
            canonical.get("target_capability_contract", {})
        ),
        "target_capability_contract_reference": copy.deepcopy(
            canonical.get("target_capability_contract_reference", {})
        ),
        "frontier_item_reference": copy.deepcopy(
            canonical.get("frontier_item_reference", {})
        ),
        "mechanism_bundle_reference": copy.deepcopy(
            canonical.get("mechanism_bundle_reference", {})
        ),
        "raw_seed_reference": copy.deepcopy(
            canonical.get("raw_seed_reference", {})
        ),
        "bundle_revision_hash": str(canonical.get("bundle_revision_hash", "")),
        "candidate_reference": copy.deepcopy(
            canonical.get("candidate_reference", {})
        ),
        "target_anchor_reference": copy.deepcopy(
            canonical.get("target_anchor_reference", {})
        ),
        "coverage_assessment_reference": copy.deepcopy(
            canonical.get("coverage_assessment_reference", {})
        ),
        "final_challenge_reference": copy.deepcopy(
            canonical.get("final_challenge_reference", {})
        ),
    }
    refute = {
        **copy.deepcopy(blind_common),
        "id": f"{canonical.get('id', '')}__refute",
        "view": "refute",
        "target_question": str(
            canonical.get("refutation_target", {}).get("statement", "")
        ),
        "refutation_target": _without_provenance(
            canonical.get("refutation_target", {})
        ),
    }
    for view in (blind, assisted, refute):
        view["view_projection_hash"] = projection_hash(view)
    return {"blind": blind, "assisted": assisted, "refute": refute}


def gate_resolved_views(
    views: dict[str, dict[str, Any]],
    canonical: dict[str, Any] | None = None,
) -> list[str]:
    failures: list[str] = []
    expected_views = resolve_handoff_views(canonical) if canonical else {}
    for mode in ("blind", "assisted", "refute"):
        view = views.get(mode, {})
        failures.extend(
            f"{mode}: {item}"
            for item in gate_handoff_view(view, canonical=canonical)
        )
        if canonical and view != expected_views.get(mode):
            failures.append(f"{mode}: view projection does not match canonical handoff")
    return failures


def safe_dir_name(record_id: str, *, existing: set[str] | None = None) -> str:
    base = _slug(record_id)
    if not existing or base not in existing:
        return base
    digest = hashlib.sha1(record_id.encode("utf-8")).hexdigest()[:8]
    return f"{base}_{digest}"


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _slug(value: Any) -> str:
    text = re.sub(r"[^a-zA-Z0-9._-]+", "_", str(value or "").strip()).strip("._-")
    return text[:160] or "handoff"


def _without_provenance(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(key): _without_provenance(item)
            for key, item in value.items()
            if key != "provenance_refs"
        }
    if isinstance(value, list):
        return [_without_provenance(item) for item in value]
    return copy.deepcopy(value)
