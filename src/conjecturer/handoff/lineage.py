"""Resolve strict JSONL lineage for handoff distillation."""

from __future__ import annotations

import copy
import json
import pathlib
from typing import Any

from conjecturer.pipeline.contracts import (
    SEMI_OPEN_SCHEMA_VERSION,
    bundle_contract_errors,
    canonical_hash,
    frontier_item_contract_errors,
    frontier_item_reference,
    semi_open_contract_errors,
    target_capability_contract_errors,
)
from conjecturer.pipeline.direct_sop import (
    DIRECT_SOP_PROJECTION_VERSION,
    direct_sop_errors,
)


def resolve_semi_open_lineage(
    semi_open: dict[str, Any],
    *,
    source_file: str = "",
) -> tuple[dict[str, Any], list[str]]:
    """Resolve and revalidate every immutable artifact referenced by a v6 task."""
    if semi_open.get("projection_version") == DIRECT_SOP_PROJECTION_VERSION:
        return _resolve_direct_sop_lineage(semi_open, source_file=source_file)
    failures: list[str] = []
    raw_ref = _mapping(semi_open.get("raw_seed_reference"))
    bundle_ref = _mapping(semi_open.get("mechanism_bundle_reference"))
    target_ref = _mapping(bundle_ref.get("target_capability_contract_reference"))
    frontier_ref = _mapping(semi_open.get("frontier_item_reference"))

    raw_seed, error = resolve_jsonl_record(
        raw_ref.get("record_file"), raw_ref.get("id"), "raw seed"
    )
    if error:
        failures.append(error)
    target_contract, error = resolve_jsonl_record(
        target_ref.get("record_file"),
        target_ref.get("id"),
        "target capability contract",
    )
    if error:
        failures.append(error)
    bundle, error = resolve_jsonl_record(
        bundle_ref.get("record_file"), bundle_ref.get("id"), "mechanism bundle"
    )
    if error:
        failures.append(error)
    frontier_item, error = resolve_jsonl_record(
        frontier_ref.get("record_file"),
        frontier_ref.get("id"),
        "research frontier item",
    )
    if error:
        failures.append(error)

    mechanisms, mechanism_failures = _resolve_mechanisms(
        bundle_ref.get("mechanism_record_references")
    )
    failures.extend(mechanism_failures)
    artifacts = {
        "raw_seed": raw_seed,
        "target_capability_contract": target_contract,
        "mechanism_bundle": bundle,
        "frontier_item": frontier_item,
        "mechanisms": mechanisms,
    }

    failures.extend(
        _artifact_contract_failures(
            raw_seed=raw_seed,
            target_contract=target_contract,
            bundle=bundle,
            frontier_item=frontier_item,
            mechanisms=mechanisms,
        )
    )
    failures.extend(
        _source_reference_failures(
            semi_open,
            raw_seed=raw_seed,
            target_contract=target_contract,
            bundle=bundle,
            frontier_item=frontier_item,
            mechanisms=mechanisms,
        )
    )
    if raw_seed and target_contract and frontier_item and bundle and mechanisms:
        failures.extend(
            f"source semi-open: {error}"
            for error in semi_open_contract_errors(
                semi_open,
                bundle,
                mechanisms,
                target_capability_contract=target_contract,
                frontier_item=frontier_item,
            )
        )
    return artifacts, _unique(failures)


def _resolve_direct_sop_lineage(
    semi_open: dict[str, Any], *, source_file: str
) -> tuple[dict[str, Any], list[str]]:
    source_path = pathlib.Path(str(source_file)).expanduser().resolve()
    root = source_path.parent
    references = {
        "raw_seed": ("raw_seeds.jsonl", _mapping(semi_open.get("raw_seed_reference"))),
        "candidate": (
            "research_candidates.jsonl",
            _mapping(semi_open.get("candidate_reference")),
        ),
        "target_anchor": (
            "target_anchors.jsonl",
            _mapping(semi_open.get("target_anchor_reference")),
        ),
        "coverage_assessment": (
            "joint_coverage_assessments.jsonl",
            _mapping(semi_open.get("coverage_assessment_reference")),
        ),
        "final_challenge": (
            "candidate_challenges.jsonl",
            _mapping(semi_open.get("final_challenge_reference")),
        ),
    }
    artifacts: dict[str, Any] = {}
    failures: list[str] = []
    for kind, (filename, reference) in references.items():
        record, error = resolve_jsonl_record(
            root / filename,
            reference.get("id"),
            f"direct SOP {kind}",
        )
        artifacts[kind] = record
        if error:
            failures.append(error)
    mechanism_file = root / "joint_mechanisms.jsonl"
    mechanisms: list[dict[str, Any]] = []
    for index, reference in enumerate(
        semi_open.get("supporting_joint_mechanisms", [])
    ):
        if not isinstance(reference, dict):
            failures.append(
                f"direct SOP supporting mechanism {index} must be an object"
            )
            continue
        mechanism, error = resolve_jsonl_record(
            mechanism_file,
            reference.get("id"),
            f"direct SOP supporting mechanism {index}",
        )
        if error:
            failures.append(error)
        else:
            mechanisms.append(mechanism)
    artifacts["joint_mechanisms"] = mechanisms
    if not failures:
        failures.extend(
            direct_sop_errors(
                semi_open,
                candidate=artifacts["candidate"],
                seed=artifacts["raw_seed"],
                anchor=artifacts["target_anchor"],
                coverage_assessment=artifacts["coverage_assessment"],
                joint_mechanisms=mechanisms,
                final_challenge=artifacts["final_challenge"],
                require_probe=semi_open.get("status") == "accepted",
            )
        )
    return artifacts, _unique(failures)


def resolve_handoff_lineage(
    handoff: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    """Resolve a canonical handoff's refs and reject stale or tampered lineage."""
    if handoff.get("projection_version") == "direct_prover_handoff/v1":
        source_ref = _mapping(
            handoff.get("source_semi_open_problem_reference")
        )
        source, error = resolve_jsonl_record(
            source_ref.get("record_file"),
            source_ref.get("id"),
            "direct handoff source semi-open problem",
        )
        if error:
            return {}, [error]
        artifacts, failures = resolve_semi_open_lineage(
            source,
            source_file=str(source_ref.get("record_file", "")),
        )
        if source.get("status") != "accepted":
            failures.append("direct handoff source must be accepted")
        if str(source_ref.get("revision_hash", "")) != str(
            source.get("semi_open_revision_hash", "")
        ):
            failures.append("direct handoff source revision is stale")
        projection_fields = (
            "title",
            "formal_context",
            "positive_target",
            "refutation_target",
            "open_obligations",
            "value_contract",
            "difficulty_contract",
            "validation_checks",
            "prover_probe",
            "supporting_joint_mechanisms",
        )
        for field in projection_fields:
            if handoff.get(field) != source.get(field):
                failures.append(
                    f"direct handoff {field} must match its accepted source"
                )
        artifacts["source_semi_open_problem"] = source
        return artifacts, _unique(failures)
    failures: list[str] = []
    source_ref = _mapping(handoff.get("source_semi_open_problem_reference"))
    raw_ref = _mapping(handoff.get("raw_seed_reference"))
    target_ref = _mapping(handoff.get("target_capability_contract_reference"))
    bundle_ref = _mapping(handoff.get("mechanism_bundle_reference"))
    frontier_ref = _mapping(handoff.get("frontier_item_reference"))

    # Assisted views intentionally omit the source-task reference. Canonical
    # handoffs always carry audit_ref/source_semi_open_problem_id and must
    # re-resolve the exact source task on every gate invocation.
    source_required = (
        "audit_ref" in handoff or "source_semi_open_problem_id" in handoff
    )
    source_semi_open: dict[str, Any] = {}
    if source_required or source_ref:
        source_semi_open, error = resolve_jsonl_record(
            source_ref.get("record_file"),
            source_ref.get("id"),
            "handoff source semi-open problem",
        )
        if error:
            failures.append(error)

    raw_seed, error = resolve_jsonl_record(
        raw_ref.get("record_file"), raw_ref.get("id"), "handoff raw seed"
    )
    if error:
        failures.append(error)
    target_contract, error = resolve_jsonl_record(
        target_ref.get("record_file"),
        target_ref.get("id"),
        "handoff target capability contract",
    )
    if error:
        failures.append(error)
    bundle, error = resolve_jsonl_record(
        bundle_ref.get("record_file"),
        bundle_ref.get("id"),
        "handoff mechanism bundle",
    )
    if error:
        failures.append(error)
    frontier_item, error = resolve_jsonl_record(
        frontier_ref.get("record_file"),
        frontier_ref.get("id"),
        "handoff research frontier item",
    )
    if error:
        failures.append(error)
    mechanisms, mechanism_failures = _resolve_mechanisms(
        handoff.get("mechanism_references"), label_prefix="handoff mechanism reference"
    )
    failures.extend(mechanism_failures)

    artifacts = {
        "source_semi_open_problem": source_semi_open,
        "raw_seed": raw_seed,
        "target_capability_contract": target_contract,
        "mechanism_bundle": bundle,
        "frontier_item": frontier_item,
        "mechanisms": mechanisms,
    }
    failures.extend(
        _artifact_contract_failures(
            raw_seed=raw_seed,
            target_contract=target_contract,
            bundle=bundle,
            frontier_item=frontier_item,
            mechanisms=mechanisms,
            prefix="handoff ",
        )
    )
    if source_semi_open:
        failures.extend(
            _handoff_source_semi_open_failures(
                handoff,
                source_semi_open,
                raw_seed=raw_seed,
                target_contract=target_contract,
                bundle=bundle,
                frontier_item=frontier_item,
                mechanisms=mechanisms,
            )
        )
    failures.extend(
        _handoff_reference_failures(
            handoff,
            raw_seed=raw_seed,
            target_contract=target_contract,
            bundle=bundle,
            frontier_item=frontier_item,
            mechanisms=mechanisms,
        )
    )
    return artifacts, _unique(failures)


def build_handoff_references(
    semi_open: dict[str, Any],
    artifacts: dict[str, Any],
    *,
    source_file: str,
) -> dict[str, Any]:
    """Build hash-bound canonical references from already validated artifacts."""
    raw_seed = _mapping(artifacts.get("raw_seed"))
    target_contract = _mapping(artifacts.get("target_capability_contract"))
    frontier_item = _mapping(artifacts.get("frontier_item"))
    bundle = _mapping(artifacts.get("mechanism_bundle"))
    mechanisms = [
        item for item in artifacts.get("mechanisms", []) if isinstance(item, dict)
    ]
    source_bundle_ref = _mapping(semi_open.get("mechanism_bundle_reference"))
    source_raw_ref = _mapping(semi_open.get("raw_seed_reference"))
    source_target_ref = _mapping(
        source_bundle_ref.get("target_capability_contract_reference")
    )
    source_frontier_ref = _mapping(semi_open.get("frontier_item_reference"))
    source_mechanism_refs = {
        str(item.get("id", "")): item
        for item in source_bundle_ref.get("mechanism_record_references", [])
        if isinstance(item, dict)
    }
    return {
        "source_semi_open_problem_reference": {
            "id": str(semi_open.get("id", "")),
            "record_file": _absolute_string(source_file),
            "revision": int(semi_open.get("revision", 0) or 0),
            "revision_hash": str(semi_open.get("semi_open_revision_hash", "")),
        },
        "raw_seed_reference": {
            "id": str(raw_seed.get("id", "")),
            "record_file": _absolute_string(source_raw_ref.get("record_file")),
            "revision_hash": canonical_hash(raw_seed),
        },
        "target_capability_contract_reference": {
            "id": str(target_contract.get("id", "")),
            "record_file": _absolute_string(source_target_ref.get("record_file")),
            "revision": int(target_contract.get("revision", 0) or 0),
            "revision_hash": str(
                target_contract.get("target_capability_contract_revision_hash", "")
            ),
            "status": str(target_contract.get("status", "")),
        },
        "frontier_item_reference": {
            "id": str(frontier_item.get("id", "")),
            "record_file": _absolute_string(source_frontier_ref.get("record_file")),
            "revision": int(frontier_item.get("revision", 0) or 0),
            "revision_hash": str(frontier_item.get("frontier_item_revision_hash", "")),
            "status": str(frontier_item.get("status", "")),
        },
        "mechanism_bundle_reference": {
            "id": str(bundle.get("id", "")),
            "record_file": _absolute_string(source_bundle_ref.get("record_file")),
            "revision": int(bundle.get("revision", 0) or 0),
            "revision_hash": str(bundle.get("bundle_revision_hash", "")),
            "status": str(bundle.get("status", "")),
        },
        "mechanism_references": [
            {
                "id": str(mechanism.get("id", "")),
                "record_file": _absolute_string(
                    _mapping(source_mechanism_refs.get(str(mechanism.get("id", "")))).get(
                        "record_file"
                    )
                ),
                "revision": int(mechanism.get("revision", 0) or 0),
                "revision_hash": str(mechanism.get("mechanism_revision_hash", "")),
                "role": str(mechanism.get("role", "")),
                "status": str(mechanism.get("status", "")),
            }
            for mechanism in mechanisms
        ],
    }


def project_target_capability_contract(contract: dict[str, Any]) -> dict[str, Any]:
    """Copy the frozen target contract fields needed for an auditable handoff."""
    return {
        "id": str(contract.get("id", "")),
        "schema_version": str(contract.get("schema_version", "")),
        "revision": int(contract.get("revision", 0) or 0),
        "revision_hash": str(
            contract.get("target_capability_contract_revision_hash", "")
        ),
        "status": str(contract.get("status", "")),
        "raw_seed_reference": copy.deepcopy(contract.get("raw_seed_reference", {})),
        "target_claim_shape": str(contract.get("target_claim_shape", "")),
        "target_claim": copy.deepcopy(contract.get("target_claim", [])),
        "formal_context": copy.deepcopy(contract.get("formal_context", {})),
        "target_reduction": copy.deepcopy(contract.get("target_reduction", {})),
        "open_obligations": copy.deepcopy(contract.get("open_obligations", [])),
        "epistemic_status": str(contract.get("epistemic_status", "")),
        "value_contract": copy.deepcopy(contract.get("value_contract", {})),
        "difficulty_contract": copy.deepcopy(contract.get("difficulty_contract", {})),
        "primitive_capabilities": copy.deepcopy(
            contract.get("primitive_capabilities", [])
        ),
        "required_inputs": copy.deepcopy(contract.get("required_inputs", [])),
        "required_nonroutine_capabilities": copy.deepcopy(
            contract.get("required_nonroutine_capabilities", [])
        ),
        "evidence_ledger": copy.deepcopy(contract.get("evidence_ledger", [])),
    }


def resolve_jsonl_record(
    file_value: Any, record_id: Any, label: str
) -> tuple[dict[str, Any], str]:
    """Resolve one unique object by ID from an absolute JSONL artifact path."""
    path_text = str(file_value or "").strip()
    identifier = str(record_id or "").strip()
    path = pathlib.Path(path_text)
    if not path_text or not path.is_absolute():
        return {}, f"{label} record_file must be an absolute path"
    if not identifier:
        return {}, f"{label} id is required"
    if not path.is_file():
        return {}, f"{label} record_file does not exist: {path}"
    matches: list[dict[str, Any]] = []
    try:
        for line_number, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                return {}, f"{label} record_file has invalid JSON on line {line_number}: {exc}"
            if not isinstance(item, dict):
                return {}, f"{label} record_file line {line_number} must be an object"
            if str(item.get("id", "")) == identifier:
                matches.append(item)
    except OSError as exc:
        return {}, f"{label} record_file is unreadable: {exc}"
    if not matches:
        return {}, f"{label} {identifier!r} was not found in {path}"
    if len(matches) != 1:
        return {}, f"{label} {identifier!r} is ambiguous in {path}"
    return matches[0], ""


def _resolve_mechanisms(
    value: Any, *, label_prefix: str = "mechanism reference"
) -> tuple[list[dict[str, Any]], list[str]]:
    failures: list[str] = []
    mechanisms: list[dict[str, Any]] = []
    if not isinstance(value, list) or not value:
        return [], ["source mechanism record references are required"]
    for index, reference in enumerate(value):
        if not isinstance(reference, dict):
            failures.append(f"{label_prefix} {index} must be an object")
            continue
        mechanism, error = resolve_jsonl_record(
            reference.get("record_file"),
            reference.get("id"),
            f"{label_prefix} {index}",
        )
        if error:
            failures.append(error)
        else:
            mechanisms.append(mechanism)
    return mechanisms, failures


def _artifact_contract_failures(
    *,
    raw_seed: dict[str, Any],
    target_contract: dict[str, Any],
    frontier_item: dict[str, Any],
    bundle: dict[str, Any],
    mechanisms: list[dict[str, Any]],
    prefix: str = "source ",
) -> list[str]:
    failures: list[str] = []
    if target_contract:
        failures.extend(
            f"{prefix}target capability contract: {error}"
            for error in target_capability_contract_errors(
                target_contract,
                seed=raw_seed or None,
                require_frozen=True,
            )
        )
    if frontier_item:
        failures.extend(
            f"{prefix}research frontier item: {error}"
            for error in frontier_item_contract_errors(
                frontier_item,
                seed=raw_seed or None,
                target_capability_contract=target_contract or None,
                require_frozen=True,
            )
        )
    if bundle and mechanisms:
        failures.extend(
            f"{prefix}bundle: {error}"
            for error in bundle_contract_errors(
                bundle,
                mechanisms,
                require_closed=True,
                target_capability_contract=target_contract or None,
                frontier_item=frontier_item or None,
            )
        )
    return failures


def _source_reference_failures(
    semi_open: dict[str, Any],
    *,
    raw_seed: dict[str, Any],
    target_contract: dict[str, Any],
    frontier_item: dict[str, Any],
    bundle: dict[str, Any],
    mechanisms: list[dict[str, Any]],
) -> list[str]:
    failures: list[str] = []
    if semi_open.get("status") != "accepted":
        failures.append("source semi-open status must be accepted")
    stored_semi_hash = str(semi_open.get("semi_open_revision_hash", ""))
    if not stored_semi_hash:
        failures.append("source semi-open revision hash is required")
    elif stored_semi_hash != canonical_hash(semi_open):
        failures.append("source semi-open semantic hash is stale")

    raw_ref = _mapping(semi_open.get("raw_seed_reference"))
    bundle_ref = _mapping(semi_open.get("mechanism_bundle_reference"))
    target_ref = _mapping(bundle_ref.get("target_capability_contract_reference"))
    frontier_ref = _mapping(semi_open.get("frontier_item_reference"))
    if raw_seed and str(raw_ref.get("id", "")) != str(raw_seed.get("id", "")):
        failures.append("source raw seed reference resolves to the wrong record")
    if target_contract:
        failures.extend(
            _reference_hash_failures(
                target_ref,
                target_contract,
                hash_field="target_capability_contract_revision_hash",
                label="source target capability contract",
            )
        )
    if frontier_item:
        failures.extend(
            _reference_hash_failures(
                frontier_ref,
                frontier_item,
                hash_field="frontier_item_revision_hash",
                label="source research frontier item",
            )
        )
        if {
            key: frontier_ref.get(key)
            for key in ("id", "revision", "revision_hash")
        } != frontier_item_reference(frontier_item):
            failures.append("source research frontier item reference is stale")
    if bundle:
        failures.extend(
            _reference_hash_failures(
                bundle_ref,
                bundle,
                hash_field="bundle_revision_hash",
                label="source mechanism bundle",
            )
        )
    expected_ids = [str(item.get("id", "")) for item in mechanisms]
    bundle_ids = [str(item) for item in bundle.get("source_mechanism_ids", [])] if bundle else []
    if mechanisms and expected_ids != bundle_ids:
        failures.append("resolved mechanism records do not match the frozen bundle order")
    for mechanism in mechanisms:
        mechanism_id = str(mechanism.get("id", ""))
        expected_hash = str(
            _mapping(bundle.get("mechanism_revision_hashes")).get(mechanism_id, "")
        )
        actual_hash = str(mechanism.get("mechanism_revision_hash", ""))
        if expected_hash != actual_hash:
            failures.append(f"source mechanism hash is stale for {mechanism_id!r}")
    return failures


def _handoff_source_semi_open_failures(
    handoff: dict[str, Any],
    semi_open: dict[str, Any],
    *,
    raw_seed: dict[str, Any],
    target_contract: dict[str, Any],
    bundle: dict[str, Any],
    frontier_item: dict[str, Any],
    mechanisms: list[dict[str, Any]],
) -> list[str]:
    """Revalidate the exact accepted v6 task referenced by a canonical handoff."""
    failures: list[str] = []
    source_ref = _mapping(handoff.get("source_semi_open_problem_reference"))
    if semi_open.get("schema_version") != SEMI_OPEN_SCHEMA_VERSION:
        failures.append(
            "handoff source semi-open schema_version must be "
            f"{SEMI_OPEN_SCHEMA_VERSION}"
        )
    if semi_open.get("status") != "accepted":
        failures.append("handoff source semi-open status must be accepted")
    if source_ref.get("revision") != semi_open.get("revision"):
        failures.append("handoff source semi-open revision is stale")
    if str(source_ref.get("revision_hash", "")) != str(
        semi_open.get("semi_open_revision_hash", "")
    ):
        failures.append("handoff source semi-open revision hash is stale")

    stored_hash = str(semi_open.get("semi_open_revision_hash", ""))
    if not stored_hash:
        failures.append("handoff source semi-open revision hash is required")
    elif stored_hash != canonical_hash(semi_open):
        failures.append("handoff source semi-open semantic hash is stale")

    failures.extend(_source_to_handoff_reference_failures(handoff, semi_open))
    failures.extend(_source_to_handoff_projection_failures(handoff, semi_open))
    if raw_seed and target_contract and frontier_item and bundle and mechanisms:
        failures.extend(
            f"handoff source semi-open: {error}"
            for error in semi_open_contract_errors(
                semi_open,
                bundle,
                mechanisms,
                target_capability_contract=target_contract,
                frontier_item=frontier_item,
            )
        )
        failures.extend(
            f"handoff source semi-open: {error}"
            for error in _source_reference_failures(
                semi_open,
                raw_seed=raw_seed,
                target_contract=target_contract,
                bundle=bundle,
                frontier_item=frontier_item,
                mechanisms=mechanisms,
            )
        )
    return failures


def _source_to_handoff_projection_failures(
    handoff: dict[str, Any], semi_open: dict[str, Any]
) -> list[str]:
    """Bind every prover-visible mathematical field to the source task."""
    theoremization = _mapping(semi_open.get("theoremization"))
    composition = _mapping(semi_open.get("composition"))
    scope = _mapping(semi_open.get("scope_and_assumptions"))
    chain = copy.deepcopy(composition.get("steps", []))
    expected = {
        "title": str(semi_open.get("title", "")),
        "definitions": copy.deepcopy(theoremization.get("defined_objects", [])),
        "assumptions": copy.deepcopy(theoremization.get("assumptions", [])),
        "target_question": str(theoremization.get("target_question", "")),
        "positive_target": copy.deepcopy(semi_open.get("positive_target", {})),
        "refutation_target": copy.deepcopy(semi_open.get("refutation_target", {})),
        "scope_limits": _string_list(scope.get("scope_limits")),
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
        "entry_obligations": copy.deepcopy(
            composition.get("entry_obligations", [])
        ),
        "projection_obligations": copy.deepcopy(
            composition.get("projection_obligations", [])
        ),
        "compatibility_obligations": copy.deepcopy(
            composition.get("compatibility_obligations", [])
        ),
        "mechanism_interfaces": [
            {
                "mechanism_id": str(step.get("mechanism_id", "")),
                "requires": copy.deepcopy(step.get("consumes", [])),
                "provides": copy.deepcopy(step.get("produces", [])),
            }
            for step in chain
            if isinstance(step, dict)
        ],
    }
    return [
        f"handoff.{field} does not match source semi-open projection"
        for field, value in expected.items()
        if handoff.get(field) != value
    ]


def _source_to_handoff_reference_failures(
    handoff: dict[str, Any], semi_open: dict[str, Any]
) -> list[str]:
    """Reject a handoff assembled from artifacts other than its source task's lineage."""
    failures: list[str] = []
    source_raw_ref = _mapping(semi_open.get("raw_seed_reference"))
    handoff_raw_ref = _mapping(handoff.get("raw_seed_reference"))
    for field in ("id", "record_file"):
        if str(source_raw_ref.get(field, "")) != str(
            handoff_raw_ref.get(field, "")
        ):
            failures.append(
                f"handoff raw seed {field} does not match the source semi-open task"
            )

    source_bundle_ref = _mapping(semi_open.get("mechanism_bundle_reference"))
    handoff_bundle_ref = _mapping(handoff.get("mechanism_bundle_reference"))
    for field in ("id", "record_file", "revision_hash"):
        if str(source_bundle_ref.get(field, "")) != str(
            handoff_bundle_ref.get(field, "")
        ):
            failures.append(
                f"handoff mechanism bundle {field} does not match the source semi-open task"
            )

    source_frontier_ref = _mapping(semi_open.get("frontier_item_reference"))
    handoff_frontier_ref = _mapping(handoff.get("frontier_item_reference"))
    for field in ("id", "record_file", "revision", "revision_hash"):
        if str(source_frontier_ref.get(field, "")) != str(
            handoff_frontier_ref.get(field, "")
        ):
            failures.append(
                f"handoff research frontier item {field} does not match the source semi-open task"
            )

    source_target_ref = _mapping(
        source_bundle_ref.get("target_capability_contract_reference")
    )
    handoff_target_ref = _mapping(handoff.get("target_capability_contract_reference"))
    for field in ("id", "record_file", "revision_hash"):
        if str(source_target_ref.get(field, "")) != str(
            handoff_target_ref.get(field, "")
        ):
            failures.append(
                "handoff target capability contract "
                f"{field} does not match the source semi-open task"
            )

    source_mechanism_refs = [
        (str(item.get("id", "")), str(item.get("record_file", "")))
        for item in source_bundle_ref.get("mechanism_record_references", [])
        if isinstance(item, dict)
    ]
    handoff_mechanism_refs = [
        (str(item.get("id", "")), str(item.get("record_file", "")))
        for item in handoff.get("mechanism_references", [])
        if isinstance(item, dict)
    ]
    if source_mechanism_refs != handoff_mechanism_refs:
        failures.append(
            "handoff mechanism references do not match the source semi-open task"
        )
    return failures


def _handoff_reference_failures(
    handoff: dict[str, Any],
    *,
    raw_seed: dict[str, Any],
    target_contract: dict[str, Any],
    bundle: dict[str, Any],
    frontier_item: dict[str, Any],
    mechanisms: list[dict[str, Any]],
) -> list[str]:
    failures: list[str] = []
    raw_ref = _mapping(handoff.get("raw_seed_reference"))
    target_ref = _mapping(handoff.get("target_capability_contract_reference"))
    bundle_ref = _mapping(handoff.get("mechanism_bundle_reference"))
    frontier_ref = _mapping(handoff.get("frontier_item_reference"))
    mechanism_refs = [
        item for item in handoff.get("mechanism_references", []) if isinstance(item, dict)
    ]
    if raw_seed:
        if str(raw_ref.get("id", "")) != str(raw_seed.get("id", "")):
            failures.append("handoff raw seed reference resolves to the wrong record")
        if str(raw_ref.get("revision_hash", "")) != canonical_hash(raw_seed):
            failures.append("handoff raw seed revision hash is stale")
    if target_contract:
        failures.extend(
            _reference_hash_failures(
                target_ref,
                target_contract,
                hash_field="target_capability_contract_revision_hash",
                label="handoff target capability contract",
            )
        )
        if handoff.get("target_capability_contract") != project_target_capability_contract(
            target_contract
        ):
            failures.append("handoff target capability contract projection is stale")
    if frontier_item:
        failures.extend(
            _reference_hash_failures(
                frontier_ref,
                frontier_item,
                hash_field="frontier_item_revision_hash",
                label="handoff research frontier item",
            )
        )
        if frontier_ref.get("revision") != frontier_item.get("revision"):
            failures.append("handoff research frontier item revision is stale")
        if handoff.get("global_impact_path") != frontier_item.get("global_impact_path"):
            failures.append("handoff global impact path is stale")
        if handoff.get("outcome_effects") != frontier_item.get("outcome_effects"):
            failures.append("handoff outcome effects are stale")
    if bundle:
        failures.extend(
            _reference_hash_failures(
                bundle_ref,
                bundle,
                hash_field="bundle_revision_hash",
                label="handoff mechanism bundle",
            )
        )
        if str(handoff.get("bundle_revision_hash", "")) != str(
            bundle.get("bundle_revision_hash", "")
        ):
            failures.append("handoff bundle revision hash is stale")
        bundle_target_ref = _mapping(bundle.get("target_capability_contract_reference"))
        if target_contract and (
            str(bundle_target_ref.get("id", "")) != str(target_contract.get("id", ""))
            or str(bundle_target_ref.get("revision_hash", ""))
            != str(target_contract.get("target_capability_contract_revision_hash", ""))
        ):
            failures.append("handoff bundle has stale target capability lineage")
        bundle_frontier_ref = _mapping(bundle.get("frontier_item_reference"))
        if frontier_item and bundle_frontier_ref != frontier_item_reference(frontier_item):
            failures.append("handoff bundle has stale research frontier lineage")
        handoff_steps = [
            item
            for item in handoff.get("composition_chain", [])
            if isinstance(item, dict)
        ]
        bundle_steps = [
            item
            for item in bundle.get("composition_steps", [])
            if isinstance(item, dict)
        ]
        if [str(item.get("mechanism_id", "")) for item in handoff_steps] != [
            str(item.get("mechanism_id", "")) for item in bundle_steps
        ]:
            failures.append("handoff composition order is stale")
        for index, (handoff_step, bundle_step) in enumerate(
            zip(handoff_steps, bundle_steps, strict=False)
        ):
            for handoff_field, bundle_field in (
                ("consumes", "consumes"),
                ("produces", "produces"),
            ):
                if handoff_step.get(handoff_field) != bundle_step.get(bundle_field):
                    failures.append(
                        f"handoff composition step {index} {handoff_field} is stale"
                    )

    expected_ids = [str(item.get("id", "")) for item in mechanisms]
    bundle_ids = [str(item) for item in bundle.get("source_mechanism_ids", [])] if bundle else []
    if expected_ids != bundle_ids:
        failures.append("handoff mechanism references do not match the frozen bundle order")
    if len(mechanism_refs) != len(mechanisms):
        failures.append("handoff mechanism references did not resolve completely")
    for reference, mechanism in zip(mechanism_refs, mechanisms, strict=False):
        failures.extend(
            _reference_hash_failures(
                reference,
                mechanism,
                hash_field="mechanism_revision_hash",
                label=f"handoff mechanism {mechanism.get('id', '')!r}",
            )
        )
        for field in ("revision", "role", "status"):
            if reference.get(field) != mechanism.get(field):
                failures.append(
                    f"handoff mechanism {mechanism.get('id', '')!r} {field} is stale"
                )
    return failures


def _reference_hash_failures(
    reference: dict[str, Any],
    artifact: dict[str, Any],
    *,
    hash_field: str,
    label: str,
) -> list[str]:
    failures: list[str] = []
    if str(reference.get("id", "")) != str(artifact.get("id", "")):
        failures.append(f"{label} reference resolves to the wrong record")
    expected_hash = str(artifact.get(hash_field, ""))
    if str(reference.get("revision_hash", "")) != expected_hash:
        failures.append(f"{label} revision hash is stale")
    return failures


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _absolute_string(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return str(pathlib.Path(text).expanduser().resolve())


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(item for item in values if item))
