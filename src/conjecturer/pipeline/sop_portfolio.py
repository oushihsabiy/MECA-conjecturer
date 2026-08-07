"""Contracts for SOP portfolios and paper-level composition."""

from __future__ import annotations

import copy
from typing import Any

from conjecturer.pipeline.contracts import (
    canonical_hash,
    canonical_runtime_hash,
    capability_signature_hash,
)

SOP_CAPABILITY_SCHEMA_VERSION = "sop_capability/v1"
SOP_COVERAGE_SCHEMA_VERSION = "sop_coverage_assessment/v1"
SOP_BUNDLE_SCHEMA_VERSION = "sop_bundle/v1"
PAPER_LEVEL_CONJECTURE_SCHEMA_VERSION = "paper_level_conjecture/v1"
PAPER_LEVEL_CHALLENGE_SCHEMA_VERSION = "paper_level_challenge/v1"

SOP_COVERAGE_DECISIONS = {"needs_sop", "sufficient"}
SOP_COVERAGE_STATUSES = {"current", "invalidated", "rejected"}
PAPER_LEVEL_DECISIONS = {"accept", "reject"}


def build_sop_capability(
    task: dict[str, Any],
    *,
    required_capability_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Promote one accepted SOP's positive target to an established capability."""
    task_id = _text(task.get("id"))
    target = _dict(task.get("positive_target"))
    statement = _text(target.get("statement"))
    capability = {
        "id": f"sop-output::{task_id}",
        "statement": statement,
        "kind": "sop_output",
        "mathematical_type": "assertion",
        "domain": _text(target.get("domain")),
        "quantifiers": copy.deepcopy(target.get("quantifiers", []))
        if isinstance(target.get("quantifiers"), list)
        else [],
        "epistemic_status": "established",
        "satisfied_by": [task_id],
    }
    capability["signature_hash"] = capability_signature_hash(capability)
    out = {
        "id": f"sop-capability::{task_id}",
        "schema_version": SOP_CAPABILITY_SCHEMA_VERSION,
        "raw_seed_reference": copy.deepcopy(task.get("raw_seed_reference", {})),
        "sop_reference": {
            "id": task_id,
            "revision": int(task.get("revision", 0) or 0),
            "revision_hash": _text(task.get("semi_open_revision_hash")),
        },
        "requires": _strings(required_capability_ids),
        "provides": [capability],
        "status": "established",
    }
    out["capability_hash"] = canonical_runtime_hash(out)
    return out


def sop_capability_errors(
    record: dict[str, Any],
    *,
    task: dict[str, Any] | None,
) -> list[str]:
    errors: list[str] = []
    if record.get("schema_version") != SOP_CAPABILITY_SCHEMA_VERSION:
        errors.append(
            f"sop capability schema must be {SOP_CAPABILITY_SCHEMA_VERSION}"
        )
    if record.get("status") != "established":
        errors.append("sop capability status must be established")
    if not isinstance(task, dict) or task.get("status") != "accepted":
        errors.append("sop capability requires a current accepted SOP")
    else:
        expected_ref = {
            "id": _text(task.get("id")),
            "revision": int(task.get("revision", 0) or 0),
            "revision_hash": _text(task.get("semi_open_revision_hash")),
        }
        if record.get("sop_reference") != expected_ref:
            errors.append("sop capability SOP reference is stale")
        if record.get("raw_seed_reference") != task.get("raw_seed_reference"):
            errors.append("sop capability raw seed reference is stale")
        expected = build_sop_capability(
            task,
            required_capability_ids=_strings(record.get("requires")),
        )
        if record.get("provides") != expected.get("provides"):
            errors.append("sop capability output must equal the SOP positive target")
    if not isinstance(record.get("requires"), list):
        errors.append("sop capability requires must be an array")
    if not isinstance(record.get("provides"), list) or len(record.get("provides", [])) != 1:
        errors.append("sop capability must provide exactly one established output")
    stored = _text(record.get("capability_hash"))
    payload = {key: value for key, value in record.items() if key != "capability_hash"}
    if stored != canonical_runtime_hash(payload):
        errors.append("sop capability hash is stale")
    return list(dict.fromkeys(errors))


def normalize_sop_coverage_assessment(
    value: Any,
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
    capability_records: list[dict[str, Any]],
    status: str = "current",
) -> dict[str, Any]:
    raw = _dict(value)
    decision = _text(raw.get("decision")).lower()
    if decision not in SOP_COVERAGE_DECISIONS:
        decision = "needs_sop"
    capability_ids = [_text(item.get("id")) for item in capability_records]
    selected = _strings(raw.get("selected_sop_capability_ids"))
    if decision == "sufficient" and not selected:
        selected = list(capability_ids)
    roles_raw = _dict(raw.get("sop_roles"))
    roles = {
        capability_id: _text(roles_raw.get(capability_id) or (
            "main_result" if capability_id == (selected[-1] if selected else "") else "bridge_result"
        ))
        for capability_id in selected
    }
    brief_raw = _dict(raw.get("next_frontier_brief"))
    next_brief = {
        "gap_id": _text(brief_raw.get("gap_id")),
        "gap_statement": _text(brief_raw.get("gap_statement")),
        "relationship_to_existing_sops": _text(
            brief_raw.get("relationship_to_existing_sops")
        ),
        "success_condition": _text(brief_raw.get("success_condition")),
    }
    if decision == "sufficient":
        next_brief = {}
    out = {
        "id": f"sop-coverage::{seed.get('id', '')}::snapshot::{canonical_runtime_hash(capability_ids)[:12]}",
        "schema_version": SOP_COVERAGE_SCHEMA_VERSION,
        "raw_seed_reference": {
            "id": _text(seed.get("id")),
            "revision_hash": canonical_hash(seed),
        },
        "target_anchor_reference": {
            "id": _text(anchor.get("id")),
            "anchor_hash": _text(anchor.get("anchor_hash")),
        },
        "sop_capability_ids": capability_ids,
        "sop_capability_hashes": {
            _text(item.get("id")): _text(item.get("capability_hash"))
            for item in capability_records
        },
        "decision": decision,
        "decision_reason": _text(raw.get("decision_reason")),
        "covered_raw_seed_aspects": _strings(raw.get("covered_raw_seed_aspects")),
        "remaining_gaps": _strings(raw.get("remaining_gaps")),
        "selected_sop_capability_ids": selected,
        "main_sop_capability_id": _text(
            raw.get("main_sop_capability_id") or (selected[-1] if selected else "")
        ),
        "sop_roles": roles,
        "composition_order": _strings(raw.get("composition_order")) or selected,
        "next_frontier_brief": next_brief,
        "strongest_objection": _text(raw.get("strongest_objection")),
        "status": status if status in SOP_COVERAGE_STATUSES else "rejected",
    }
    out["assessment_hash"] = canonical_runtime_hash(out)
    return out


def build_budget_limited_coverage(
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
    capability_records: list[dict[str, Any]],
    reason: str,
) -> dict[str, Any]:
    return normalize_sop_coverage_assessment(
        {
            "decision": "needs_sop",
            "decision_reason": reason,
            "remaining_gaps": [reason],
            "next_frontier_brief": {
                "gap_id": "budget_limited_residual",
                "gap_statement": reason,
                "relationship_to_existing_sops": "Uncovered after the configured budget.",
                "success_condition": "Resolve the remaining raw-seed coverage gap.",
            },
        },
        seed=seed,
        anchor=anchor,
        capability_records=capability_records,
    )


def sop_coverage_errors(
    record: dict[str, Any],
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
    capability_records: list[dict[str, Any]],
) -> list[str]:
    errors: list[str] = []
    expected_ids = [_text(item.get("id")) for item in capability_records]
    expected_hashes = {
        _text(item.get("id")): _text(item.get("capability_hash"))
        for item in capability_records
    }
    if record.get("schema_version") != SOP_COVERAGE_SCHEMA_VERSION:
        errors.append(f"SOP coverage schema must be {SOP_COVERAGE_SCHEMA_VERSION}")
    if record.get("status") not in SOP_COVERAGE_STATUSES:
        errors.append("SOP coverage status is invalid")
    if record.get("raw_seed_reference") != {
        "id": _text(seed.get("id")),
        "revision_hash": canonical_hash(seed),
    }:
        errors.append("SOP coverage raw seed reference is stale")
    if record.get("target_anchor_reference") != {
        "id": _text(anchor.get("id")),
        "anchor_hash": _text(anchor.get("anchor_hash")),
    }:
        errors.append("SOP coverage target anchor reference is stale")
    if record.get("sop_capability_ids") != expected_ids:
        errors.append("SOP coverage must review the complete current capability snapshot")
    if record.get("sop_capability_hashes") != expected_hashes:
        errors.append("SOP coverage capability hashes are stale")
    decision = _text(record.get("decision"))
    selected = _strings(record.get("selected_sop_capability_ids"))
    if set(selected) - set(expected_ids):
        errors.append("SOP coverage selects an unknown capability")
    if decision == "sufficient":
        if not selected:
            errors.append("sufficient SOP coverage requires a nonempty selection")
        if record.get("next_frontier_brief"):
            errors.append("sufficient SOP coverage must not request another frontier")
        if set(_strings(record.get("composition_order"))) != set(selected):
            errors.append("SOP coverage composition order must cover the selection")
    elif decision == "needs_sop":
        brief = _dict(record.get("next_frontier_brief"))
        for field in ("gap_id", "gap_statement", "success_condition"):
            if not _text(brief.get(field)):
                errors.append(f"needs_sop coverage requires next_frontier_brief.{field}")
    else:
        errors.append("SOP coverage decision is invalid")
    if not _text(record.get("decision_reason")):
        errors.append("SOP coverage decision reason is required")
    stored = _text(record.get("assessment_hash"))
    payload = {key: value for key, value in record.items() if key != "assessment_hash"}
    if stored != canonical_runtime_hash(payload):
        errors.append("SOP coverage assessment hash is stale")
    return list(dict.fromkeys(errors))


def build_sop_bundle(
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
    capability_records: list[dict[str, Any]],
    coverage: dict[str, Any],
    coverage_status: str,
) -> dict[str, Any]:
    selected = _strings(coverage.get("selected_sop_capability_ids"))
    if not selected:
        selected = [_text(item.get("id")) for item in capability_records]
    by_id = {_text(item.get("id")): item for item in capability_records}
    selected = [item for item in selected if item in by_id]
    order = [
        item
        for item in _strings(coverage.get("composition_order"))
        if item in set(selected)
    ]
    order.extend(item for item in selected if item not in order)
    main = _text(coverage.get("main_sop_capability_id"))
    if main not in selected:
        main = selected[-1] if selected else ""
    roles = _dict(coverage.get("sop_roles"))
    steps = []
    available: set[str] = set()
    for index, capability_id in enumerate(order, start=1):
        capability = by_id[capability_id]
        requires = _strings(capability.get("requires"))
        steps.append(
            {
                "order": index,
                "sop_capability_id": capability_id,
                "sop_id": _text(_dict(capability.get("sop_reference")).get("id")),
                "role": _text(roles.get(capability_id)) or (
                    "main_result" if capability_id == main else "bridge_result"
                ),
                "requires": requires,
                "provides": [
                    _text(item.get("id"))
                    for item in capability.get("provides", [])
                    if isinstance(item, dict)
                ],
                "available_requirements": sorted(set(requires) & available),
            }
        )
        available.add(capability_id)
    out = {
        "id": f"sop-bundle::{seed.get('id', '')}",
        "schema_version": SOP_BUNDLE_SCHEMA_VERSION,
        "raw_seed_reference": {
            "id": _text(seed.get("id")),
            "revision_hash": canonical_hash(seed),
        },
        "target_anchor_reference": {
            "id": _text(anchor.get("id")),
            "anchor_hash": _text(anchor.get("anchor_hash")),
        },
        "coverage_assessment_reference": {
            "id": _text(coverage.get("id")),
            "assessment_hash": _text(coverage.get("assessment_hash")),
        },
        "selected_sop_capability_ids": selected,
        "sop_capability_hashes": {
            item: _text(by_id[item].get("capability_hash")) for item in selected
        },
        "main_sop_capability_id": main,
        "supporting_sop_capability_ids": [item for item in selected if item != main],
        "composition_steps": steps,
        "coverage_status": coverage_status,
        "uncovered_directions": _strings(coverage.get("remaining_gaps")),
        "status": "frozen",
    }
    out["bundle_hash"] = canonical_runtime_hash(out)
    return out


def sop_bundle_errors(
    bundle: dict[str, Any],
    *,
    capability_records: list[dict[str, Any]],
    coverage: dict[str, Any],
) -> list[str]:
    errors: list[str] = []
    by_id = {_text(item.get("id")): item for item in capability_records}
    selected = _strings(bundle.get("selected_sop_capability_ids"))
    if bundle.get("schema_version") != SOP_BUNDLE_SCHEMA_VERSION:
        errors.append(f"SOP bundle schema must be {SOP_BUNDLE_SCHEMA_VERSION}")
    if bundle.get("status") != "frozen":
        errors.append("SOP bundle must be frozen")
    if not selected:
        errors.append("SOP bundle requires at least one SOP capability")
    if set(selected) - set(by_id):
        errors.append("SOP bundle selects an unknown capability")
    if bundle.get("coverage_assessment_reference") != {
        "id": _text(coverage.get("id")),
        "assessment_hash": _text(coverage.get("assessment_hash")),
    }:
        errors.append("SOP bundle coverage reference is stale")
    expected_hashes = {
        item: _text(by_id[item].get("capability_hash"))
        for item in selected
        if item in by_id
    }
    if bundle.get("sop_capability_hashes") != expected_hashes:
        errors.append("SOP bundle capability hashes are stale")
    order = [
        _text(item.get("sop_capability_id"))
        for item in bundle.get("composition_steps", [])
        if isinstance(item, dict)
    ]
    if len(order) != len(set(order)) or set(order) != set(selected):
        errors.append("SOP bundle composition must be an exact permutation")
    available: set[str] = set()
    for capability_id in order:
        required = set(_strings(by_id.get(capability_id, {}).get("requires")))
        if not required <= available:
            errors.append(
                f"SOP bundle uses unavailable requirements for {capability_id!r}"
            )
        available.add(capability_id)
    if _text(bundle.get("main_sop_capability_id")) not in set(selected):
        errors.append("SOP bundle main capability must be selected")
    if bundle.get("coverage_status") not in {"sufficient", "budget_limited"}:
        errors.append("SOP bundle coverage status is invalid")
    stored = _text(bundle.get("bundle_hash"))
    payload = {key: value for key, value in bundle.items() if key != "bundle_hash"}
    if stored != canonical_runtime_hash(payload):
        errors.append("SOP bundle hash is stale")
    return list(dict.fromkeys(errors))


def normalize_paper_level_conjecture(
    value: Any,
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
    bundle: dict[str, Any],
) -> dict[str, Any]:
    raw = _dict(value)
    out = {
        "id": f"paper-level::{seed.get('id', '')}",
        "schema_version": PAPER_LEVEL_CONJECTURE_SCHEMA_VERSION,
        "raw_seed_reference": copy.deepcopy(bundle.get("raw_seed_reference", {})),
        "target_anchor_reference": copy.deepcopy(
            bundle.get("target_anchor_reference", {})
        ),
        "sop_bundle_reference": {
            "id": _text(bundle.get("id")),
            "bundle_hash": _text(bundle.get("bundle_hash")),
        },
        "title": _text(raw.get("title")) or _text(seed.get("title")),
        "central_thesis": _text(raw.get("central_thesis")),
        "main_conjecture": _dict(raw.get("main_conjecture")),
        "component_results": copy.deepcopy(raw.get("component_results", []))
        if isinstance(raw.get("component_results"), list)
        else [],
        "composition_narrative": _text(raw.get("composition_narrative")),
        "proof_program": _strings(raw.get("proof_program")),
        "refutation_program": _strings(raw.get("refutation_program")),
        "closest_existing_results": copy.deepcopy(
            raw.get("closest_existing_results", [])
        )
        if isinstance(raw.get("closest_existing_results"), list)
        else [],
        "minimal_novelty_delta": _text(raw.get("minimal_novelty_delta")),
        "value_if_positive": _text(raw.get("value_if_positive")),
        "value_if_negative": _text(raw.get("value_if_negative")),
        "coverage_status": _text(bundle.get("coverage_status")),
        "remaining_open_directions": copy.deepcopy(
            bundle.get("uncovered_directions", [])
        ),
        "status": "candidate",
    }
    out["paper_conjecture_hash"] = canonical_runtime_hash(
        {key: value for key, value in out.items() if key != "status"}
    )
    return out


def paper_level_conjecture_errors(
    record: dict[str, Any],
    *,
    bundle: dict[str, Any],
) -> list[str]:
    errors: list[str] = []
    if record.get("schema_version") != PAPER_LEVEL_CONJECTURE_SCHEMA_VERSION:
        errors.append(
            f"paper-level conjecture schema must be {PAPER_LEVEL_CONJECTURE_SCHEMA_VERSION}"
        )
    if record.get("sop_bundle_reference") != {
        "id": _text(bundle.get("id")),
        "bundle_hash": _text(bundle.get("bundle_hash")),
    }:
        errors.append("paper-level conjecture SOP bundle reference is stale")
    for field in (
        "title",
        "central_thesis",
        "composition_narrative",
        "minimal_novelty_delta",
        "value_if_positive",
        "value_if_negative",
    ):
        if not _text(record.get(field)):
            errors.append(f"paper-level conjecture {field} is required")
    main = _dict(record.get("main_conjecture"))
    if not _text(main.get("informal")) or not _text(main.get("semi_formal")):
        errors.append("paper-level main conjecture requires informal and semi_formal statements")
    components = record.get("component_results")
    selected = set(_strings(bundle.get("selected_sop_capability_ids")))
    component_ids = {
        _text(item.get("sop_capability_id"))
        for item in components or []
        if isinstance(item, dict)
    }
    if not isinstance(components, list) or component_ids != selected:
        errors.append("paper-level component results must cover the SOP bundle exactly")
    if not isinstance(record.get("proof_program"), list) or not record.get("proof_program"):
        errors.append("paper-level proof program is required")
    if not isinstance(record.get("refutation_program"), list) or not record.get("refutation_program"):
        errors.append("paper-level refutation program is required")
    if record.get("coverage_status") != bundle.get("coverage_status"):
        errors.append("paper-level coverage status must match the SOP bundle")
    if record.get("remaining_open_directions") != bundle.get("uncovered_directions"):
        errors.append("paper-level remaining directions must match the SOP bundle")
    if record.get("status") not in {"candidate", "accepted", "rejected", "invalidated"}:
        errors.append("paper-level conjecture status is invalid")
    stored = _text(record.get("paper_conjecture_hash"))
    payload = {
        key: value
        for key, value in record.items()
        if key not in {"paper_conjecture_hash", "status"}
    }
    if stored != canonical_runtime_hash(payload):
        errors.append("paper-level conjecture hash is stale")
    return list(dict.fromkeys(errors))


def normalize_paper_level_challenge(
    value: Any,
    *,
    paper: dict[str, Any],
    bundle: dict[str, Any],
) -> dict[str, Any]:
    raw = _dict(value)
    decision = _text(raw.get("decision")).lower()
    if decision not in PAPER_LEVEL_DECISIONS:
        decision = "reject"
    out = {
        "id": f"paper-challenge::{paper.get('id', '')}",
        "schema_version": PAPER_LEVEL_CHALLENGE_SCHEMA_VERSION,
        "paper_conjecture_reference": {
            "id": _text(paper.get("id")),
            "paper_conjecture_hash": _text(paper.get("paper_conjecture_hash")),
        },
        "sop_bundle_reference": {
            "id": _text(bundle.get("id")),
            "bundle_hash": _text(bundle.get("bundle_hash")),
        },
        "decision": decision,
        "coherence_audit": _text(raw.get("coherence_audit")),
        "coverage_audit": _text(raw.get("coverage_audit")),
        "lineage_audit": _text(raw.get("lineage_audit")),
        "novelty_value_audit": _text(raw.get("novelty_value_audit")),
        "strongest_objection": _text(raw.get("strongest_objection")),
        "status": "current",
    }
    out["challenge_hash"] = canonical_runtime_hash(out)
    return out


def paper_level_challenge_errors(
    challenge: dict[str, Any],
    *,
    paper: dict[str, Any],
    bundle: dict[str, Any],
) -> list[str]:
    errors: list[str] = []
    if challenge.get("schema_version") != PAPER_LEVEL_CHALLENGE_SCHEMA_VERSION:
        errors.append(
            f"paper-level challenge schema must be {PAPER_LEVEL_CHALLENGE_SCHEMA_VERSION}"
        )
    if challenge.get("paper_conjecture_reference") != {
        "id": _text(paper.get("id")),
        "paper_conjecture_hash": _text(paper.get("paper_conjecture_hash")),
    }:
        errors.append("paper-level challenge conjecture reference is stale")
    if challenge.get("sop_bundle_reference") != {
        "id": _text(bundle.get("id")),
        "bundle_hash": _text(bundle.get("bundle_hash")),
    }:
        errors.append("paper-level challenge bundle reference is stale")
    if challenge.get("decision") not in PAPER_LEVEL_DECISIONS:
        errors.append("paper-level challenge decision is invalid")
    for field in (
        "coherence_audit",
        "coverage_audit",
        "lineage_audit",
        "novelty_value_audit",
    ):
        if not _text(challenge.get(field)):
            errors.append(f"paper-level challenge {field} is required")
    stored = _text(challenge.get("challenge_hash"))
    payload = {key: value for key, value in challenge.items() if key != "challenge_hash"}
    if stored != canonical_runtime_hash(payload):
        errors.append("paper-level challenge hash is stale")
    return list(dict.fromkeys(errors))


def dry_run_paper_payload(
    *,
    seed: dict[str, Any],
    bundle: dict[str, Any],
    capabilities: list[dict[str, Any]],
) -> dict[str, Any]:
    by_id = {_text(item.get("id")): item for item in capabilities}
    components = []
    for step in bundle.get("composition_steps", []):
        if not isinstance(step, dict):
            continue
        capability_id = _text(step.get("sop_capability_id"))
        capability = by_id.get(capability_id, {})
        output = next(
            (item for item in capability.get("provides", []) if isinstance(item, dict)),
            {},
        )
        components.append(
            {
                "sop_capability_id": capability_id,
                "role": _text(step.get("role")),
                "statement": _text(output.get("statement")),
            }
        )
    title = _text(seed.get("title")) or _text(seed.get("id"))
    thesis = _text(seed.get("raw_conjecture")) or title
    return {
        "title": f"Paper-level program for {title}",
        "central_thesis": thesis,
        "main_conjecture": {
            "informal": thesis,
            "semi_formal": (
                "The established SOP components compose, under the frozen target anchor, "
                "into the declared raw-seed research thesis."
            ),
        },
        "component_results": components,
        "composition_narrative": (
            "Use the established SOP results in frozen dependency order, with the "
            "terminal component carrying the main paper-level claim."
        ),
        "proof_program": [
            f"Apply established SOP component {item['sop_capability_id']}."
            for item in components
        ],
        "refutation_program": [
            "Test the central thesis against the component SOP scope boundaries."
        ],
        "closest_existing_results": copy.deepcopy(
            _dict(seed.get("source_boundary")).get("closest_results", [])
        ),
        "minimal_novelty_delta": _text(
            _dict(seed.get("source_boundary")).get("minimal_delta")
        ),
        "value_if_positive": "Unifies the accepted SOP results into one paper-level contribution.",
        "value_if_negative": "Identifies which established SOPs fail to cover the raw-seed synthesis.",
    }


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _strings(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(_text(item) for item in value if _text(item)))


__all__ = [
    "PAPER_LEVEL_CHALLENGE_SCHEMA_VERSION",
    "PAPER_LEVEL_CONJECTURE_SCHEMA_VERSION",
    "SOP_BUNDLE_SCHEMA_VERSION",
    "SOP_CAPABILITY_SCHEMA_VERSION",
    "SOP_COVERAGE_SCHEMA_VERSION",
    "build_budget_limited_coverage",
    "build_sop_bundle",
    "build_sop_capability",
    "dry_run_paper_payload",
    "normalize_paper_level_challenge",
    "normalize_paper_level_conjecture",
    "normalize_sop_coverage_assessment",
    "paper_level_challenge_errors",
    "paper_level_conjecture_errors",
    "sop_bundle_errors",
    "sop_capability_errors",
    "sop_coverage_errors",
]
