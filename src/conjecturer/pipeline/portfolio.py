"""Portfolio state, mechanism reuse, and global problem fingerprints."""

from __future__ import annotations

import copy
from typing import Any

from conjecturer.pipeline.contracts import canonical_hash, canonical_runtime_hash
from conjecturer.pipeline.registry import upsert_record

SEED_PORTFOLIO_SCHEMA_VERSION = "seed_portfolio/v2"
MECHANISM_CATALOG_SCHEMA_VERSION = "mechanism_catalog_entry/v1"
PORTFOLIO_DEDUP_SCHEMA_VERSION = "portfolio_dedup_decision/v1"
SEED_CONTINUATION_SCHEMA_VERSION = "seed_continuation_decision/v1"
SEED_GENERATION_PLAN_SCHEMA_VERSION = "seed_generation_plan/v1"

PORTFOLIO_STATUSES = {
    "active",
    "covered",
    "exhausted",
    "cap_reached",
    "budget_exhausted",
    "seed_quota_exhausted",
}
CATALOG_STATUSES = {"critic_accepted", "sop_survived", "challenged", "quarantined"}


def raw_seed_fingerprint(seed: dict[str, Any]) -> str:
    readiness = _dict(seed.get("readiness"))
    claim = _dict(readiness.get("claim_shape"))
    source = _dict(seed.get("source_boundary"))
    return canonical_hash(
        {
            "route_type": _text(readiness.get("route_type")),
            "central_object": _text(claim.get("central_object")),
            "controlled_quantity": _text(claim.get("controlled_quantity")),
            "assumption_to_conclusion": _text(
                claim.get("assumption_to_conclusion")
            ),
            "assumptions": [
                _text(item.get("statement"))
                for item in claim.get("assumptions", [])
                if isinstance(item, dict)
            ],
            "minimal_delta": _text(source.get("minimal_delta")),
        }
    )


def candidate_problem_fingerprint(
    candidate: dict[str, Any], *, anchor: dict[str, Any]
) -> str:
    frontier = _dict(candidate.get("frontier"))
    assumption_by_id = {
        _text(item.get("id")): _text(item.get("statement"))
        for item in anchor.get("assumption_boundary", [])
        if isinstance(item, dict)
    }
    assumptions = [
        assumption_by_id.get(_text(item), _text(item))
        for item in frontier.get("base_assumption_ids", [])
        if _text(item)
    ]
    return canonical_hash(
        {
            "formal_context": copy.deepcopy(frontier.get("formal_context", {})),
            "assumptions": assumptions,
            "scope": _text(frontier.get("scope")),
            "scope_constraints": [
                _text(item.get("statement"))
                for item in frontier.get("scope_constraints", [])
                if isinstance(item, dict)
            ],
            "positive_target": _target_payload(frontier.get("positive_target")),
            "refutation_target": _target_payload(frontier.get("refutation_target")),
        }
    )


def semi_open_problem_fingerprint(record: dict[str, Any]) -> str:
    theoremization = _dict(record.get("theoremization"))
    scope = _dict(record.get("scope_and_assumptions"))
    assumptions = theoremization.get("assumptions", [])
    scope_constraints = [
        _text(item.get("statement"))
        for item in scope.get("scope_constraints", [])
        if isinstance(item, dict) and _text(item.get("statement"))
    ]
    return canonical_hash(
        {
            "formal_context": copy.deepcopy(record.get("formal_context", {})),
            "assumptions": [
                _text(item.get("statement"))
                for item in assumptions
                if isinstance(item, dict)
            ],
            "scope": _text(scope.get("scope")),
            "scope_limits": _strings(scope.get("scope_limits")),
            "scope_constraints": scope_constraints,
            "positive_target": _target_payload(record.get("positive_target")),
            "refutation_target": _target_payload(record.get("refutation_target")),
        }
    )


def mechanism_core_payload(mechanism: dict[str, Any]) -> dict[str, Any]:
    interface = _dict(mechanism.get("interface"))
    return {
        "proof_object": _text(mechanism.get("proof_object")),
        "key_move": _text(mechanism.get("key_move")),
        "first_nonroutine_step": _text(mechanism.get("first_nonroutine_step")),
        "derived_steps": copy.deepcopy(mechanism.get("derived_steps", [])),
        "support_boundary": copy.deepcopy(mechanism.get("support_boundary", {})),
        "equations": _strings(mechanism.get("equations")),
        "requires": copy.deepcopy(interface.get("requires", [])),
        "provides": copy.deepcopy(interface.get("provides", [])),
        "base_assumption_ids": _strings(interface.get("base_assumption_ids")),
    }


def mechanism_core_hash(mechanism: dict[str, Any]) -> str:
    return canonical_hash(mechanism_core_payload(mechanism))


def route_fingerprint(
    candidate: dict[str, Any],
    *,
    anchor: dict[str, Any],
    mechanisms: list[dict[str, Any]],
) -> str:
    accepted = set(
        _strings(
            _dict(candidate.get("mechanism_set")).get("accepted_mechanism_ids")
        )
    )
    cores = [
        mechanism_core_hash(item)
        for item in mechanisms
        if _text(item.get("id")) in accepted
    ]
    return canonical_hash(
        {
            "problem_fingerprint": candidate_problem_fingerprint(
                candidate, anchor=anchor
            ),
            "mechanism_core_hashes": sorted(cores),
        }
    )


def normalize_seed_portfolio(
    value: Any,
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
) -> dict[str, Any]:
    raw = _dict(value)
    status = _text(raw.get("status") or "active").lower()
    if status not in PORTFOLIO_STATUSES:
        status = "active"
    out = {
        "id": _text(raw.get("id")) or f"seed-portfolio::{seed.get('id', '')}",
        "schema_version": SEED_PORTFOLIO_SCHEMA_VERSION,
        "raw_seed_reference": {
            "id": _text(seed.get("id")),
            "revision_hash": canonical_hash(seed),
        },
        "target_anchor_reference": {
            "id": _text(anchor.get("id")),
            "anchor_hash": _text(anchor.get("anchor_hash")),
        },
        "seed_slot": max(1, int(raw.get("seed_slot", 1) or 1)),
        "generation": max(0, int(raw.get("generation", 0) or 0)),
        "frontier_attempts": max(0, int(raw.get("frontier_attempts", 0) or 0)),
        "accepted_sop_ids": _strings(raw.get("accepted_sop_ids")),
        "attempted_problem_fingerprints": _strings(
            raw.get("attempted_problem_fingerprints")
        ),
        "mechanism_core_ids": _strings(raw.get("mechanism_core_ids")),
        "latest_candidate_ids": _strings(raw.get("latest_candidate_ids")),
        "continuation_decision_id": _text(raw.get("continuation_decision_id")),
        "catalog_snapshot_hash": _text(raw.get("catalog_snapshot_hash")),
        "last_wave": max(0, int(raw.get("last_wave", 0) or 0)),
        "status": status,
        "stop_reason": _text(raw.get("stop_reason")),
        "stop_budget": copy.deepcopy(raw.get("stop_budget", {}))
        if isinstance(raw.get("stop_budget"), dict)
        else {},
        "revision": max(0, int(raw.get("revision", 0) or 0)) + 1,
    }
    out["state_hash"] = canonical_runtime_hash(
        {key: item for key, item in out.items() if key != "state_hash"}
    )
    return out


def seed_portfolio_errors(
    portfolio: dict[str, Any],
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
) -> list[str]:
    errors: list[str] = []
    if portfolio.get("schema_version") != SEED_PORTFOLIO_SCHEMA_VERSION:
        errors.append(
            f"seed_portfolio.schema_version must be {SEED_PORTFOLIO_SCHEMA_VERSION}"
        )
    if portfolio.get("raw_seed_reference") != {
        "id": _text(seed.get("id")),
        "revision_hash": canonical_hash(seed),
    }:
        errors.append("seed portfolio raw seed reference is stale")
    if portfolio.get("target_anchor_reference") != {
        "id": _text(anchor.get("id")),
        "anchor_hash": _text(anchor.get("anchor_hash")),
    }:
        errors.append("seed portfolio target anchor reference is stale")
    if portfolio.get("status") not in PORTFOLIO_STATUSES:
        errors.append("seed portfolio status is invalid")
    payload = {key: item for key, item in portfolio.items() if key != "state_hash"}
    if _text(portfolio.get("state_hash")) != canonical_runtime_hash(payload):
        errors.append("seed portfolio state_hash is stale")
    return errors


def refresh_mechanism_catalog(
    artifacts: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    candidates = {
        _text(item.get("id")): item
        for item in artifacts.get("research_candidates", [])
        if isinstance(item, dict)
    }
    accepted_candidate_ids = {
        _text(_dict(_dict(item.get("metadata")).get("joint_candidate_reference")).get("id"))
        for item in artifacts.get("semi_open_problem_tasks", [])
        if isinstance(item, dict) and item.get("status") == "accepted"
    }
    successful_ids = {
        _text(_dict(item.get("mechanism_reference")).get("id"))
        for item in artifacts.get("mechanism_acceptance_receipts", [])
        if isinstance(item, dict)
        and item.get("status") in {"current", "invalidated"}
        and _text(_dict(item.get("mechanism_reference")).get("id"))
    }
    mechanisms = [
        item
        for item in artifacts.get("joint_mechanisms", [])
        if isinstance(item, dict)
        and _text(item.get("id")) in successful_ids
        and item.get("status") not in {"rejected", "resolution_candidate"}
    ]
    core_by_mechanism_id = {
        _text(item.get("id")): mechanism_core_hash(item) for item in mechanisms
    }
    catalog = [
        copy.deepcopy(item)
        for item in artifacts.get("mechanism_catalog", [])
        if isinstance(item, dict)
    ]
    for mechanism in mechanisms:
        core_hash = mechanism_core_hash(mechanism)
        candidate = candidates.get(_text(mechanism.get("candidate_id")), {})
        existing = next(
            (item for item in catalog if _text(item.get("core_hash")) == core_hash),
            None,
        )
        sources = copy.deepcopy((existing or {}).get("source_instances", []))
        source = {
            "mechanism_id": _text(mechanism.get("id")),
            "revision_hash": _text(mechanism.get("joint_mechanism_revision_hash")),
            "candidate_id": _text(mechanism.get("candidate_id")),
            "frontier_signature": _text(mechanism.get("frontier_signature")),
            "raw_seed_id": _text(_dict(mechanism.get("raw_seed_reference")).get("id")),
        }
        if source not in sources:
            sources.append(source)
        status = (
            "sop_survived"
            if _text(mechanism.get("candidate_id")) in accepted_candidate_ids
            else "critic_accepted"
        )
        if (existing or {}).get("status") in {"challenged", "quarantined"}:
            status = _text((existing or {}).get("status"))
        entry = {
            "id": f"mechanism-core::{core_hash}",
            "schema_version": MECHANISM_CATALOG_SCHEMA_VERSION,
            "core_hash": core_hash,
            "core": mechanism_core_payload(mechanism),
            "dependency_core_hashes": [
                core_by_mechanism_id[item]
                for item in _strings(mechanism.get("depends_on_mechanism_ids"))
                if item in core_by_mechanism_id
            ],
            "validation_envelopes": _catalog_envelopes(
                existing,
                candidate=candidate,
                mechanism=mechanism,
            ),
            "source_instances": sources,
            "status": status,
        }
        entry["catalog_hash"] = canonical_runtime_hash(entry)
        catalog = upsert_record(catalog, entry)
    return catalog


def catalog_snapshot_hash(catalog: list[dict[str, Any]]) -> str:
    return canonical_hash(
        sorted(
            [
                {
                    "id": _text(item.get("id")),
                    "catalog_hash": _text(item.get("catalog_hash")),
                    "status": _text(item.get("status")),
                }
                for item in catalog
                if isinstance(item, dict)
            ],
            key=lambda item: item["id"],
        )
    )


def normalize_dedup_decision(
    value: Any,
    *,
    wave: int,
    new_task_ids: list[str],
) -> dict[str, Any]:
    raw = _dict(value)
    clusters: list[dict[str, Any]] = []
    for item in raw.get("duplicate_clusters", []):
        if not isinstance(item, dict):
            continue
        duplicate_values = item.get("duplicate_ids")
        duplicate_ids = (
            [_text(value) for value in duplicate_values if _text(value)]
            if isinstance(duplicate_values, list)
            else []
        )
        clusters.append(
            {
                "representative_id": _text(item.get("representative_id")),
                "duplicate_ids": duplicate_ids,
                "relation": _text(item.get("relation")),
                "mathematical_comparison": _text(
                    item.get("mathematical_comparison")
                ),
            }
        )
    out = {
        "id": f"portfolio-dedup::wave-{max(1, int(wave)):06d}",
        "schema_version": PORTFOLIO_DEDUP_SCHEMA_VERSION,
        "wave": max(1, int(wave)),
        "new_task_ids": _strings(new_task_ids),
        "duplicate_clusters": clusters,
        "strongest_objection": _text(raw.get("strongest_objection")),
    }
    out["decision_hash"] = canonical_hash(out)
    return out


def portfolio_dedup_decision_errors(
    decision: dict[str, Any],
    *,
    wave: int,
    new_task_ids: list[str],
    tasks: list[dict[str, Any]],
) -> list[str]:
    errors: list[str] = []
    expected_id = f"portfolio-dedup::wave-{max(1, int(wave)):06d}"
    if decision.get("schema_version") != PORTFOLIO_DEDUP_SCHEMA_VERSION:
        errors.append("wrong schema_version")
    if _text(decision.get("id")) != expected_id:
        errors.append("wrong decision id")
    if int(decision.get("wave", 0) or 0) != max(1, int(wave)):
        errors.append("wrong wave")
    if list(decision.get("new_task_ids", [])) != list(new_task_ids):
        errors.append("new task references are stale")
    payload = dict(decision)
    stored_hash = _text(payload.pop("decision_hash", ""))
    if not stored_hash or stored_hash != canonical_hash(payload):
        errors.append("decision_hash is stale")
    if not _text(decision.get("strongest_objection")):
        errors.append("strongest_objection is required")

    tasks_by_id = {
        _text(task.get("id")): task for task in tasks if isinstance(task, dict)
    }
    allowed_new = set(new_task_ids)
    used_ids: set[str] = set()
    clusters = decision.get("duplicate_clusters")
    if not isinstance(clusters, list):
        return [*errors, "duplicate_clusters must be an array"]
    for cluster in clusters:
        if not isinstance(cluster, dict):
            errors.append("duplicate cluster must be an object")
            continue
        representative = _text(cluster.get("representative_id"))
        duplicate_values = cluster.get("duplicate_ids")
        duplicates = _strings(duplicate_values)
        if representative not in tasks_by_id:
            errors.append("duplicate representative is unknown")
        elif tasks_by_id[representative].get("status") != "accepted":
            errors.append("duplicate representative must be a current accepted task")
        if cluster.get("relation") != "equivalent":
            errors.append("duplicate cluster relation must be equivalent")
        if not _text(cluster.get("mathematical_comparison")):
            errors.append("duplicate cluster mathematical comparison is required")
        if (
            not isinstance(duplicate_values, list)
            or len(duplicates) != len(duplicate_values)
            or not duplicates
            or not set(duplicates) <= allowed_new
        ):
            errors.append("duplicate IDs must be unique nonempty newly accepted task IDs")
        if representative in duplicates:
            errors.append("duplicate representative cannot invalidate itself")
        for duplicate_id in duplicates:
            task = tasks_by_id.get(duplicate_id)
            if task is None or task.get("status") != "accepted":
                errors.append(
                    "duplicate IDs must reference current accepted tasks"
                )
                break
        members = {representative, *duplicates} - {""}
        if used_ids & members:
            errors.append("duplicate clusters must be disjoint and cannot form chains or cycles")
        used_ids.update(members)
    return list(dict.fromkeys(errors))


def normalize_continuation_decision(
    value: Any,
    *,
    seed: dict[str, Any],
    portfolio: dict[str, Any],
    candidate: dict[str, Any],
) -> dict[str, Any]:
    raw = _dict(value)
    decision = _text(raw.get("decision")).lower()
    if decision not in {"exhausted", "continue"}:
        decision = "continue"
    candidate_token = canonical_hash(
        {
            "id": _text(candidate.get("id")),
            "revision_hash": _text(candidate.get("candidate_revision_hash")),
        }
    )[:16]
    out = {
        "id": (
            f"seed-continuation::{seed.get('id', '')}::"
            f"generation-{int(portfolio.get('generation', 0) or 0):04d}::"
            f"candidate-{candidate_token}"
        ),
        "schema_version": SEED_CONTINUATION_SCHEMA_VERSION,
        "raw_seed_id": _text(seed.get("id")),
        "portfolio_state_hash": _text(portfolio.get("state_hash")),
        "candidate_id": _text(candidate.get("id")),
        "candidate_revision_hash": _text(candidate.get("candidate_revision_hash")),
        "decision": decision,
        "residual_direction": _text(raw.get("residual_direction")),
        "reviewed_sop_ids": _strings(raw.get("reviewed_sop_ids")),
        "reviewed_mechanism_core_ids": _strings(
            raw.get("reviewed_mechanism_core_ids")
        ),
        "strongest_objection": _text(raw.get("strongest_objection")),
    }
    out["decision_hash"] = canonical_hash(out)
    return out


def _catalog_envelopes(
    existing: dict[str, Any] | None,
    *,
    candidate: dict[str, Any],
    mechanism: dict[str, Any],
) -> list[dict[str, Any]]:
    envelopes = copy.deepcopy((existing or {}).get("validation_envelopes", []))
    frontier = _dict(candidate.get("frontier"))
    envelope = {
        "raw_seed_id": _text(_dict(mechanism.get("raw_seed_reference")).get("id")),
        "anchor_hash": _text(_dict(mechanism.get("target_anchor_reference")).get("anchor_hash")),
        "frontier_signature": _text(mechanism.get("frontier_signature")),
        "base_assumption_ids": _strings(frontier.get("base_assumption_ids")),
        "formal_context": copy.deepcopy(frontier.get("formal_context", {})),
        "scope": _text(frontier.get("scope")),
    }
    if envelope not in envelopes:
        envelopes.append(envelope)
    return envelopes


def _target_payload(value: Any) -> dict[str, Any]:
    raw = _dict(value)
    conditions = raw.get("verification_conditions")
    if not isinstance(conditions, list):
        conditions = raw.get("validation_conditions")
    return {
        "statement": _text(raw.get("statement")),
        "conditions": [
            _text(item.get("statement")) if isinstance(item, dict) else _text(item)
            for item in (conditions if isinstance(conditions, list) else [])
            if (
                _text(item.get("statement"))
                if isinstance(item, dict)
                else _text(item)
            )
        ],
        "witness_requirements": [
            _text(item.get("statement")) if isinstance(item, dict) else _text(item)
            for item in raw.get("witness_requirements", [])
            if (
                _text(item.get("statement"))
                if isinstance(item, dict)
                else _text(item)
            )
        ],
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
    "MECHANISM_CATALOG_SCHEMA_VERSION",
    "PORTFOLIO_DEDUP_SCHEMA_VERSION",
    "SEED_CONTINUATION_SCHEMA_VERSION",
    "SEED_GENERATION_PLAN_SCHEMA_VERSION",
    "SEED_PORTFOLIO_SCHEMA_VERSION",
    "candidate_problem_fingerprint",
    "catalog_snapshot_hash",
    "mechanism_core_hash",
    "normalize_continuation_decision",
    "normalize_dedup_decision",
    "portfolio_dedup_decision_errors",
    "normalize_seed_portfolio",
    "raw_seed_fingerprint",
    "refresh_mechanism_catalog",
    "route_fingerprint",
    "seed_portfolio_errors",
    "semi_open_problem_fingerprint",
]
