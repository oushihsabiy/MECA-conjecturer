"""Mechanism registry, relations, and dependency-currentness."""

from __future__ import annotations

from typing import Any

from conjecturer.pipeline.contracts import (
    bundle_contract_errors,
    frontier_item_contract_errors,
    semi_open_contract_errors,
    target_capability_contract_errors,
)


def _is_accepted(record: dict[str, Any], *, include_fixtures: bool = False) -> bool:
    """Return whether a record may participate in the requested registry view.

    Dry-run records are useful for completing an in-memory fixture topology, but
    must stay out of the formal live/current view.  Callers therefore opt into
    them explicitly instead of weakening the default registry boundary.
    """
    if record.get("status") != "accepted":
        return False
    return _has_trusted_acceptance(record, include_fixtures=include_fixtures)


def _has_trusted_acceptance(
    record: dict[str, Any], *, include_fixtures: bool = False
) -> bool:
    allowed = {"accepted", "fixture"} if include_fixtures else {"accepted"}
    return record.get("acceptance_state") in allowed


def upsert_record(
    records: list[dict[str, Any]],
    record: dict[str, Any],
    *,
    key: str = "id",
) -> list[dict[str, Any]]:
    record_key = str(record.get(key, ""))
    if not record_key:
        return [*records, record]
    out: list[dict[str, Any]] = []
    replaced = False
    for existing in records:
        if str(existing.get(key, "")) == record_key:
            if not replaced:
                out.append(record)
                replaced = True
            continue
        out.append(existing)
    if not replaced:
        out.append(record)
    return out


def active_mechanisms_for_seed(
    mechanisms: list[dict[str, Any]],
    raw_seed_id: str,
    *,
    include_fixtures: bool = False,
) -> list[dict[str, Any]]:
    return [
        item
        for item in mechanisms
        if _is_accepted(item, include_fixtures=include_fixtures)
        and (
            str(item.get("parent_seed_id", "")) == raw_seed_id
            or raw_seed_id in [str(value) for value in item.get("applicable_raw_seed_ids", [])]
        )
    ]


def primary_for_seed(
    mechanisms: list[dict[str, Any]],
    raw_seed_id: str,
    *,
    include_fixtures: bool = False,
) -> dict[str, Any] | None:
    for mechanism in active_mechanisms_for_seed(
        mechanisms, raw_seed_id, include_fixtures=include_fixtures
    ):
        if mechanism.get("role") == "primary" and str(mechanism.get("parent_seed_id", "")) == raw_seed_id:
            return mechanism
    return None


def active_mechanisms_for_frontier(
    mechanisms: list[dict[str, Any]],
    raw_seed_id: str,
    frontier_item_id: str,
    *,
    include_fixtures: bool = False,
) -> list[dict[str, Any]]:
    """Return accepted mechanisms explicitly applicable to one local frontier."""
    return [
        item
        for item in active_mechanisms_for_seed(
            mechanisms, raw_seed_id, include_fixtures=include_fixtures
        )
        if frontier_item_id
        in [str(value) for value in item.get("applicable_frontier_item_ids", [])]
    ]


def primary_for_frontier(
    mechanisms: list[dict[str, Any]],
    raw_seed_id: str,
    frontier_item_id: str,
    *,
    include_fixtures: bool = False,
) -> dict[str, Any] | None:
    for mechanism in active_mechanisms_for_frontier(
        mechanisms,
        raw_seed_id,
        frontier_item_id,
        include_fixtures=include_fixtures,
    ):
        if mechanism.get("role") == "primary":
            return mechanism
    return None


def support_for_request(
    mechanisms: list[dict[str, Any]],
    request_id: str,
    *,
    include_fixtures: bool = False,
) -> dict[str, Any] | None:
    for mechanism in mechanisms:
        if (
            _is_accepted(mechanism, include_fixtures=include_fixtures)
            and str(mechanism.get("support_request_id", "")) == request_id
        ):
            return mechanism
    return None


def build_mechanism_relations(
    mechanisms: list[dict[str, Any]], *, include_fixtures: bool = False
) -> list[dict[str, Any]]:
    """Derive auditable relations from explicit interfaces and compatibility declarations."""
    accepted = [
        item
        for item in mechanisms
        if _is_accepted(item, include_fixtures=include_fixtures)
    ]
    by_id = {str(item.get("id", "")): item for item in accepted if item.get("id")}
    relations: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for source in accepted:
        source_id = str(source.get("id", ""))
        compatibility = source.get("compatibility") if isinstance(source.get("compatibility"), dict) else {}
        for relation_type, field in (
            ("supports", "supports_mechanism_ids"),
            ("alternative_to", "alternative_to"),
            ("incompatible_with", "incompatible_with"),
        ):
            for target_id in compatibility.get(field, []):
                target_id = str(target_id)
                if target_id in by_id:
                    _append_relation(relations, seen, source_id, target_id, relation_type, [])

        source_provides = {
            str(item.get("signature_hash", "")): str(item.get("id", ""))
            for item in source.get("interface", {}).get("provides", [])
            if isinstance(item, dict) and item.get("signature_hash")
        }
        for target in accepted:
            target_id = str(target.get("id", ""))
            if not target_id or target_id == source_id:
                continue
            target_requires = {
                str(item.get("signature_hash", ""))
                for item in target.get("interface", {}).get("requires", [])
                if isinstance(item, dict)
                and item.get("kind") == "mechanism_output"
                and item.get("signature_hash")
            }
            shared_signatures = sorted(set(source_provides) & target_requires)
            if shared_signatures:
                _append_relation(
                    relations,
                    seen,
                    source_id,
                    target_id,
                    "provides_to",
                    [source_provides[signature] for signature in shared_signatures],
                )
    return relations


def refresh_dependency_statuses(
    mechanisms: list[dict[str, Any]],
    bundles: list[dict[str, Any]],
    tasks: list[dict[str, Any]],
    target_capability_contracts: list[dict[str, Any]] | None = None,
    raw_seeds: list[dict[str, Any]] | None = None,
    frontier_items: list[dict[str, Any]] | None = None,
    *,
    include_fixtures: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Invalidate bundles and SOPs whose recorded parent hashes are no longer current."""
    mechanism_by_id = {str(item.get("id", "")): item for item in mechanisms if item.get("id")}
    target_by_id = {
        str(item.get("id", "")): item
        for item in (target_capability_contracts or [])
        if item.get("id")
    }
    seed_by_id = {
        str(item.get("id", "")): item for item in (raw_seeds or []) if item.get("id")
    }
    frontier_by_id = {
        str(item.get("id", "")): item
        for item in (frontier_items or [])
        if item.get("id")
    }
    refreshed_bundles: list[dict[str, Any]] = []
    for bundle in bundles:
        out = dict(bundle)
        if out.get("status") == "frozen" and _has_trusted_acceptance(
            out, include_fixtures=include_fixtures
        ):
            target_ref = (
                out.get("target_capability_contract_reference")
                if isinstance(out.get("target_capability_contract_reference"), dict)
                else {}
            )
            target = target_by_id.get(str(target_ref.get("id", "")))
            frontier_ref = (
                out.get("frontier_item_reference")
                if isinstance(out.get("frontier_item_reference"), dict)
                else {}
            )
            frontier = frontier_by_id.get(str(frontier_ref.get("id", "")))
            selected = [
                mechanism_by_id[item_id]
                for item_id in [str(value) for value in out.get("source_mechanism_ids", [])]
                if item_id in mechanism_by_id
            ]
            failures: list[str] = []
            if target_capability_contracts is not None:
                if target is None:
                    failures.append("target capability contract is missing")
                else:
                    seed = seed_by_id.get(str(out.get("raw_seed_id", "")))
                    failures.extend(
                        target_capability_contract_errors(
                            target,
                            seed=seed,
                            require_frozen=True,
                        )
                    )
                    if str(target_ref.get("revision_hash", "")) != str(
                        target.get("target_capability_contract_revision_hash", "")
                    ):
                        failures.append("target capability contract revision changed")
            if frontier_items is not None:
                if frontier is None:
                    failures.append("frontier item is missing")
                else:
                    failures.extend(
                        frontier_item_contract_errors(
                            frontier,
                            seed=seed_by_id.get(str(out.get("raw_seed_id", ""))),
                            target_capability_contract=target,
                            require_frozen=True,
                        )
                    )
                    if str(frontier_ref.get("revision_hash", "")) != str(
                        frontier.get("frontier_item_revision_hash", "")
                    ):
                        failures.append("frontier item revision changed")
            failures.extend(
                bundle_contract_errors(
                    out,
                    selected,
                    require_closed=True,
                    target_capability_contract=target,
                    frontier_item=frontier,
                )
            )
            if failures:
                out["status"] = "invalidated"
                out["invalidation_reason"] = failures[0]
        refreshed_bundles.append(out)
    bundle_by_id = {str(item.get("id", "")): item for item in refreshed_bundles if item.get("id")}
    refreshed_tasks: list[dict[str, Any]] = []
    for task in tasks:
        out = dict(task)
        if _is_accepted(out, include_fixtures=include_fixtures):
            bundle_ref = _task_bundle_reference(out)
            bundle = bundle_by_id.get(str(bundle_ref.get("id", "")))
            target_ref = (
                bundle.get("target_capability_contract_reference", {})
                if isinstance(bundle, dict)
                else {}
            )
            target = target_by_id.get(str(target_ref.get("id", "")))
            frontier_ref = (
                (bundle or {}).get("frontier_item_reference", {})
                if isinstance(bundle, dict)
                else {}
            )
            frontier = frontier_by_id.get(str(frontier_ref.get("id", "")))
            selected = [
                mechanism_by_id[item_id]
                for item_id in [str(value) for value in (bundle or {}).get("source_mechanism_ids", [])]
                if item_id in mechanism_by_id
            ]
            if (
                bundle is None
                or bundle.get("status") != "frozen"
                or str(bundle_ref.get("revision_hash", ""))
                != str(bundle.get("bundle_revision_hash", ""))
            ):
                out["status"] = "invalidated"
                out["invalidation_reason"] = "mechanism bundle is missing, stale, or invalidated"
            else:
                failures = semi_open_contract_errors(
                    out,
                    bundle,
                    selected,
                    target_capability_contract=target,
                    frontier_item=frontier,
                )
                if failures:
                    out["status"] = "invalidated"
                    out["invalidation_reason"] = failures[0]
        refreshed_tasks.append(out)
    return refreshed_bundles, refreshed_tasks


def current_task_for_seed(
    raw_seed_id: str,
    tasks: list[dict[str, Any]],
    bundles: list[dict[str, Any]],
    *,
    include_fixtures: bool = False,
) -> dict[str, Any] | None:
    accepted_bundles = {
        str(bundle.get("id", "")): bundle
        for bundle in bundles
        if bundle.get("status") == "frozen"
        and _has_trusted_acceptance(bundle, include_fixtures=include_fixtures)
        and str(bundle.get("raw_seed_id", "")) == raw_seed_id
    }
    for task in tasks:
        bundle_ref = _task_bundle_reference(task)
        bundle = accepted_bundles.get(str(bundle_ref.get("id", "")))
        if (
            bundle
            and task.get("status") == "accepted"
            and _is_accepted(task, include_fixtures=include_fixtures)
            and str(bundle_ref.get("revision_hash", "")) == str(bundle.get("bundle_revision_hash", ""))
        ):
            return task
    return None


def current_tasks_for_seed(
    raw_seed_id: str,
    tasks: list[dict[str, Any]],
    bundles: list[dict[str, Any]],
    *,
    include_fixtures: bool = False,
) -> list[dict[str, Any]]:
    """Return every current accepted task for a seed, preserving artifact order."""
    accepted_bundles = {
        str(bundle.get("id", "")): bundle
        for bundle in bundles
        if bundle.get("status") == "frozen"
        and _has_trusted_acceptance(bundle, include_fixtures=include_fixtures)
        and str(bundle.get("raw_seed_id", "")) == raw_seed_id
    }
    return [
        task
        for task in tasks
        if _is_accepted(task, include_fixtures=include_fixtures)
        and (
            (bundle := accepted_bundles.get(str(_task_bundle_reference(task).get("id", ""))))
            is not None
        )
        and str(_task_bundle_reference(task).get("revision_hash", ""))
        == str(bundle.get("bundle_revision_hash", ""))
    ]


def current_task_for_frontier(
    frontier_item_id: str,
    tasks: list[dict[str, Any]],
    bundles: list[dict[str, Any]],
    *,
    include_fixtures: bool = False,
) -> dict[str, Any] | None:
    for task in tasks:
        if not _is_accepted(task, include_fixtures=include_fixtures):
            continue
        bundle_ref = _task_bundle_reference(task)
        bundle = next(
            (
                item
                for item in bundles
                if str(item.get("id", "")) == str(bundle_ref.get("id", ""))
                and item.get("status") == "frozen"
                and _has_trusted_acceptance(
                    item, include_fixtures=include_fixtures
                )
            ),
            None,
        )
        if bundle is None:
            continue
        if str((bundle.get("frontier_item_reference") or {}).get("id", "")) != frontier_item_id:
            continue
        if str(bundle_ref.get("revision_hash", "")) == str(
            bundle.get("bundle_revision_hash", "")
        ):
            return task
    return None


def _task_bundle_reference(task: dict[str, Any]) -> dict[str, Any]:
    reference = task.get("mechanism_bundle_reference")
    return reference if isinstance(reference, dict) else {}


def _append_relation(
    relations: list[dict[str, Any]],
    seen: set[tuple[str, str, str]],
    source_id: str,
    target_id: str,
    relation_type: str,
    capabilities: list[str],
) -> None:
    key = (source_id, target_id, relation_type)
    if key in seen:
        return
    seen.add(key)
    relations.append(
        {
            "id": f"{source_id}::{relation_type}::{target_id}",
            "source_mechanism_id": source_id,
            "target_mechanism_id": target_id,
            "relation_type": relation_type,
            "capability_ids": capabilities,
        }
    )
