"""Validation gates for canonical and resolved prover handoffs."""

from __future__ import annotations

import pathlib
import re
from typing import Any

from conjecturer.pipeline.contracts import (
    TARGET_CAPABILITY_CONTRACT_SCHEMA_VERSION,
    capability_signature_hash,
)

from .hashing import projection_hash
from .lineage import resolve_handoff_lineage

SCHEMA_VERSION = "prover_handoff_bundle/v6"
VIEW_SCHEMA_VERSION = "prover_handoff_view/v6"
VIEW_MODES = {"blind", "assisted", "refute"}
_HASH_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_GUIDANCE_FIELDS = {
    "mechanism_interfaces",
    "mechanism_references",
    "mechanism_bundle_reference",
    "raw_seed_reference",
    "bundle_revision_hash",
    "composition_chain",
    "entry_obligations",
    "projection_obligations",
    "compatibility_obligations",
    "target_capability_contract",
    "target_capability_contract_reference",
    "frontier_item_reference",
    "target_reduction",
    "global_impact_path",
    "outcome_effects",
    "value_contract",
    "difficulty_contract",
    "prover_probe",
    "supporting_joint_mechanisms",
    "validation_checks",
    "candidate_reference",
    "target_anchor_reference",
    "coverage_assessment_reference",
    "final_challenge_reference",
}


def gate_handoff(record: dict[str, Any]) -> list[str]:
    """Validate one canonical handoff bundle and all referenced artifacts."""
    if record.get("projection_version") == "direct_prover_handoff/v1":
        return _gate_direct_handoff(record)
    failures: list[str] = []
    required = (
        "id",
        "schema_version",
        "source_semi_open_problem_id",
        "source_semi_open_problem_reference",
        "title",
        "definitions",
        "assumptions",
        "target_question",
        "positive_target",
        "refutation_target",
        "scope_limits",
        "scope_constraints",
        "forbidden_shortcuts",
        "formal_context",
        "target_reduction",
        "open_obligations",
        "value_contract",
        "difficulty_contract",
        "prover_probe",
        "composition_chain",
        "entry_obligations",
        "projection_obligations",
        "compatibility_obligations",
        "mechanism_interfaces",
        "raw_seed_reference",
        "target_capability_contract",
        "target_capability_contract_reference",
        "frontier_item_reference",
        "mechanism_bundle_reference",
        "mechanism_references",
        "bundle_revision_hash",
        "global_impact_path",
        "outcome_effects",
        "audit_ref",
        "canonical_projection_hash",
        "validation_mode",
        "acceptance_state",
    )
    for field in required:
        if not _is_present(record, field):
            failures.append(f"handoff.{field} is required")
    if record.get("schema_version") != SCHEMA_VERSION:
        failures.append(f"handoff.schema_version must be {SCHEMA_VERSION}")
    if record.get("validation_mode") not in {"live", "dry_run", "fixture"}:
        failures.append("handoff.validation_mode must be live, dry_run, or fixture")
    expected_acceptance = (
        "accepted" if record.get("validation_mode") == "live" else "schema_validated"
    )
    if record.get("acceptance_state") != expected_acceptance:
        failures.append(
            "handoff.acceptance_state must be "
            f"{expected_acceptance} for validation_mode={record.get('validation_mode')!r}"
        )
    if not _valid_hash(record.get("canonical_projection_hash")):
        failures.append("handoff.canonical_projection_hash must be a SHA-256 hash")
    elif record.get("canonical_projection_hash") != projection_hash(record):
        failures.append("handoff.canonical_projection_hash is stale")
    for field in ("formal_setup", "formal_target", "assumption_variants", "primary_contract"):
        if field in record:
            failures.append(f"legacy handoff field {field!r} is forbidden")

    failures.extend(
        _provenance_record_failures(
            record.get("definitions"), "handoff.definitions", "definition"
        )
    )
    if not isinstance(record.get("formal_context"), dict):
        failures.append("handoff.formal_context must be an object")
    if not isinstance(record.get("target_reduction"), dict):
        failures.append("handoff.target_reduction must be an object")
    obligations = record.get("open_obligations")
    if not isinstance(obligations, list) or not 1 <= len(obligations) <= 2:
        failures.append("handoff.open_obligations must contain one or two obligations")
    for field in ("value_contract", "difficulty_contract", "prover_probe"):
        if not isinstance(record.get(field), dict):
            failures.append(f"handoff.{field} must be an object")
    for field in ("global_impact_path", "outcome_effects"):
        if not isinstance(record.get(field), dict):
            failures.append(f"handoff.{field} must be an object")
    failures.extend(
        _provenance_record_failures(
            record.get("assumptions"), "handoff.assumptions", "statement"
        )
    )
    for field in (
        "entry_obligations",
        "projection_obligations",
        "compatibility_obligations",
    ):
        failures.extend(
            _provenance_record_failures(
                record.get(field), f"handoff.{field}", "statement"
            )
        )
    failures.extend(_target_failures(record.get("positive_target"), "positive_target"))
    failures.extend(
        _refutation_failures(record.get("refutation_target"), record.get("positive_target"))
    )
    failures.extend(
        _target_contract_projection_failures(record.get("target_capability_contract"))
    )

    source_ref = _mapping(record.get("source_semi_open_problem_reference"))
    failures.extend(
        _artifact_reference_failures(
            source_ref,
            "source_semi_open_problem_reference",
            status_required=False,
        )
    )
    if str(source_ref.get("id", "")) != str(
        record.get("source_semi_open_problem_id", "")
    ):
        failures.append(
            "source_semi_open_problem_reference.id must match source_semi_open_problem_id"
        )
    failures.extend(
        _artifact_reference_failures(
            record.get("raw_seed_reference"),
            "raw_seed_reference",
            status_required=False,
            revision_required=False,
        )
    )
    failures.extend(
        _artifact_reference_failures(
            record.get("target_capability_contract_reference"),
            "target_capability_contract_reference",
            expected_status="frozen",
        )
    )
    failures.extend(
        _artifact_reference_failures(
            record.get("mechanism_bundle_reference"),
            "mechanism_bundle_reference",
            expected_status="frozen",
        )
    )
    failures.extend(
        _artifact_reference_failures(
            record.get("frontier_item_reference"),
            "frontier_item_reference",
            expected_status="frozen",
        )
    )

    refs = record.get("mechanism_references")
    if isinstance(refs, list):
        for index, item in enumerate(refs):
            failures.extend(
                _artifact_reference_failures(
                    item,
                    f"mechanism_references[{index}]",
                    expected_status="accepted",
                )
            )
            if isinstance(item, dict) and item.get("role") not in {"primary", "support"}:
                failures.append(f"mechanism_references[{index}].role is invalid")
    else:
        failures.append("handoff.mechanism_references must be a list")

    failures.extend(_interface_and_chain_failures(record))
    failures.extend(_guidance_reference_failures(record))
    audit = _mapping(record.get("audit_ref"))
    if not _absolute_path(audit.get("source_file")):
        failures.append("handoff.audit_ref.source_file must be an absolute path")
    if audit.get("source_file") != source_ref.get("record_file"):
        failures.append("handoff.audit_ref.source_file must match source lineage")
    if str(audit.get("source_record_id", "")) != str(source_ref.get("id", "")):
        failures.append("handoff.audit_ref.source_record_id must match source lineage")
    if str(audit.get("source_revision_hash", "")) != str(
        source_ref.get("revision_hash", "")
    ):
        failures.append("handoff.audit_ref.source_revision_hash must match source lineage")
    if str(record.get("bundle_revision_hash", "")) != str(
        _mapping(record.get("mechanism_bundle_reference")).get("revision_hash", "")
    ):
        failures.append("handoff.bundle_revision_hash must match mechanism bundle reference")

    _, lineage_failures = resolve_handoff_lineage(record)
    failures.extend(lineage_failures)
    return _unique(failures)


def gate_handoff_view(
    view: dict[str, Any], *, canonical: dict[str, Any] | None = None
) -> list[str]:
    """Validate one resolved information-visibility view."""
    if canonical is not None and canonical.get("projection_version") == (
        "direct_prover_handoff/v1"
    ):
        return _gate_direct_handoff_view(view, canonical=canonical)
    failures: list[str] = []
    mode = str(view.get("view", ""))
    if view.get("schema_version") != VIEW_SCHEMA_VERSION:
        failures.append(f"view.schema_version must be {VIEW_SCHEMA_VERSION}")
    if mode not in VIEW_MODES:
        failures.append("view.view must be blind, assisted, or refute")
    for field in (
        "id",
        "source_handoff_id",
        "title",
        "definitions",
        "assumptions",
        "scope_limits",
        "forbidden_shortcuts",
        "formal_context",
        "open_obligations",
    ):
        if not _is_present(view, field):
            failures.append(f"view.{field} is required")
    for field in ("canonical_projection_hash", "view_projection_hash"):
        if not _is_present(view, field):
            failures.append(f"view.{field} is required")
    if not _valid_hash(view.get("canonical_projection_hash")):
        failures.append("view.canonical_projection_hash must be a SHA-256 hash")
    elif canonical is not None and view.get("canonical_projection_hash") != canonical.get(
        "canonical_projection_hash"
    ):
        failures.append("view.canonical_projection_hash does not match canonical handoff")
    if not _valid_hash(view.get("view_projection_hash")):
        failures.append("view.view_projection_hash must be a SHA-256 hash")
    elif view.get("view_projection_hash") != projection_hash(view):
        failures.append("view.view_projection_hash is stale")
    if view.get("validation_mode") not in {"live", "dry_run", "fixture"}:
        failures.append("view.validation_mode must be live, dry_run, or fixture")
    expected_acceptance = (
        "accepted" if view.get("validation_mode") == "live" else "schema_validated"
    )
    if view.get("acceptance_state") != expected_acceptance:
        failures.append(
            "view.acceptance_state must be "
            f"{expected_acceptance} for validation_mode={view.get('validation_mode')!r}"
        )
    failures.extend(
        _provenance_record_failures(
            view.get("definitions"),
            "view.definitions",
            "definition",
            require_provenance=mode == "assisted",
        )
    )
    failures.extend(
        _provenance_record_failures(
            view.get("assumptions"),
            "view.assumptions",
            "statement",
            require_provenance=mode == "assisted",
        )
    )
    if mode in {"blind", "assisted"}:
        failures.extend(
            _target_failures(
                view.get("positive_target"),
                "positive_target",
                require_provenance=mode == "assisted",
            )
        )
        failures.extend(
            _refutation_failures(
                view.get("refutation_target"),
                view.get("positive_target"),
                require_provenance=mode == "assisted",
            )
        )
        if not _is_present(view, "target_question"):
            failures.append("view.target_question is required")
    if mode == "refute":
        failures.extend(
            _refutation_failures(
                view.get("refutation_target"), None, require_provenance=False
            )
        )
        if "positive_target" in view:
            failures.append("refute view must not expose positive_target")
    if mode in {"blind", "refute"}:
        for field in sorted(_GUIDANCE_FIELDS & set(view)):
            failures.append(f"{mode} view must not expose {field}")
        if _contains_key(view, "provenance_refs"):
            failures.append(f"{mode} view must not expose provenance_refs")
    if mode == "assisted":
        for field in (
            "target_reduction",
            "value_contract",
            "difficulty_contract",
            "prover_probe",
            "global_impact_path",
            "outcome_effects",
        ):
            if not isinstance(view.get(field), dict):
                failures.append(f"assisted view.{field} must be an object")
        for field in sorted(_GUIDANCE_FIELDS):
            if field not in view:
                failures.append(f"assisted view.{field} is required")
        failures.extend(_interface_and_chain_failures(view, prefix="view."))
        failures.extend(_guidance_reference_failures(view, prefix="assisted "))
        failures.extend(
            _target_contract_projection_failures(view.get("target_capability_contract"))
        )
        failures.extend(
            _artifact_reference_failures(
                view.get("target_capability_contract_reference"),
                "assisted target_capability_contract_reference",
                expected_status="frozen",
            )
        )
        failures.extend(
            _artifact_reference_failures(
                view.get("mechanism_bundle_reference"),
                "assisted mechanism_bundle_reference",
                expected_status="frozen",
            )
        )
        failures.extend(
            _artifact_reference_failures(
                view.get("frontier_item_reference"),
                "assisted frontier_item_reference",
                expected_status="frozen",
            )
        )
        for index, item in enumerate(view.get("mechanism_references", [])):
            failures.extend(
                _artifact_reference_failures(
                    item,
                    f"assisted mechanism_references[{index}]",
                    expected_status="accepted",
                )
            )
        if str(view.get("bundle_revision_hash", "")) != str(
            _mapping(view.get("mechanism_bundle_reference")).get("revision_hash", "")
        ):
            failures.append(
                "assisted bundle_revision_hash must match mechanism bundle reference"
            )
        _, lineage_failures = resolve_handoff_lineage(view)
        failures.extend(f"assisted: {item}" for item in lineage_failures)
    return _unique(failures)


def _gate_direct_handoff(record: dict[str, Any]) -> list[str]:
    failures: list[str] = []
    required = (
        "id",
        "schema_version",
        "source_semi_open_problem_id",
        "source_semi_open_problem_reference",
        "title",
        "definitions",
        "assumptions",
        "target_question",
        "positive_target",
        "refutation_target",
        "scope_limits",
        "scope_constraints",
        "forbidden_shortcuts",
        "formal_context",
        "open_obligations",
        "value_contract",
        "difficulty_contract",
        "validation_checks",
        "prover_probe",
        "mechanism_interfaces",
        "supporting_joint_mechanisms",
        "raw_seed_reference",
        "candidate_reference",
        "target_anchor_reference",
        "coverage_assessment_reference",
        "final_challenge_reference",
        "audit_ref",
        "canonical_projection_hash",
        "validation_mode",
        "acceptance_state",
    )
    for field in required:
        if not _is_present(record, field):
            failures.append(f"handoff.{field} is required")
    if record.get("schema_version") != SCHEMA_VERSION:
        failures.append(f"handoff.schema_version must be {SCHEMA_VERSION}")
    mode = record.get("validation_mode")
    if mode not in {"live", "dry_run", "fixture"}:
        failures.append("handoff.validation_mode must be live, dry_run, or fixture")
    expected = "accepted" if mode == "live" else "schema_validated"
    if record.get("acceptance_state") != expected:
        failures.append(f"handoff.acceptance_state must be {expected}")
    if not _valid_hash(record.get("canonical_projection_hash")):
        failures.append("handoff.canonical_projection_hash must be a SHA-256 hash")
    elif record.get("canonical_projection_hash") != projection_hash(record):
        failures.append("handoff.canonical_projection_hash is stale")
    obligations = record.get("open_obligations")
    if not isinstance(obligations, list) or not 1 <= len(obligations) <= 3:
        failures.append("handoff.open_obligations must contain one to three cores")
    if not isinstance(record.get("supporting_joint_mechanisms"), list) or not record.get(
        "supporting_joint_mechanisms"
    ):
        failures.append("handoff.supporting_joint_mechanisms is required")
    if not isinstance(record.get("mechanism_interfaces"), list):
        failures.append("handoff.mechanism_interfaces must be an array")
    if not isinstance(record.get("validation_checks"), dict):
        failures.append("handoff.validation_checks must be an object")
    for field in ("definitions", "assumptions", "scope_constraints"):
        if not isinstance(record.get(field), list):
            failures.append(f"handoff.{field} must be an array")
    for field in (
        "formal_context",
        "positive_target",
        "refutation_target",
        "value_contract",
        "difficulty_contract",
        "prover_probe",
    ):
        if not isinstance(record.get(field), dict):
            failures.append(f"handoff.{field} must be an object")
    if _contains_key(record, "provenance_refs") or _contains_key(
        record, "evidence_ledger"
    ):
        failures.append("direct handoff must not contain evidence or provenance fields")
    source_ref = _mapping(record.get("source_semi_open_problem_reference"))
    audit = _mapping(record.get("audit_ref"))
    if not _absolute_path(source_ref.get("record_file")):
        failures.append("handoff source record_file must be absolute")
    if audit.get("source_file") != source_ref.get("record_file"):
        failures.append("handoff audit_ref must match its source record")
    if str(audit.get("source_revision_hash", "")) != str(
        source_ref.get("revision_hash", "")
    ):
        failures.append("handoff audit_ref source revision is stale")
    _, lineage_failures = resolve_handoff_lineage(record)
    failures.extend(lineage_failures)
    return _unique(failures)


def _gate_direct_handoff_view(
    view: dict[str, Any], *, canonical: dict[str, Any]
) -> list[str]:
    failures: list[str] = []
    mode = str(view.get("view", ""))
    if view.get("schema_version") != VIEW_SCHEMA_VERSION:
        failures.append(f"view.schema_version must be {VIEW_SCHEMA_VERSION}")
    if mode not in VIEW_MODES:
        failures.append("view.view must be blind, assisted, or refute")
    for field in (
        "id",
        "source_handoff_id",
        "title",
        "definitions",
        "assumptions",
        "scope_limits",
        "scope_constraints",
        "forbidden_shortcuts",
        "formal_context",
        "open_obligations",
        "canonical_projection_hash",
        "view_projection_hash",
    ):
        if not _is_present(view, field):
            failures.append(f"view.{field} is required")
    if view.get("canonical_projection_hash") != canonical.get(
        "canonical_projection_hash"
    ):
        failures.append("view canonical projection hash is stale")
    if not _valid_hash(view.get("view_projection_hash")) or view.get(
        "view_projection_hash"
    ) != projection_hash(view):
        failures.append("view.view_projection_hash is stale")
    if mode in {"blind", "refute"}:
        for field in sorted(_GUIDANCE_FIELDS & set(view)):
            failures.append(f"{mode} view must not expose {field}")
        if _contains_key(view, "provenance_refs"):
            failures.append(f"{mode} view must not expose provenance_refs")
    if mode == "assisted":
        for field in (
            "supporting_joint_mechanisms",
            "validation_checks",
            "mechanism_interfaces",
        ):
            if field not in view:
                failures.append(f"assisted view.{field} is required")
    if mode == "refute" and "positive_target" in view:
        failures.append("refute view must not expose positive_target")
    if mode in {"blind", "assisted"} and not _is_present(
        view, "positive_target"
    ):
        failures.append("view.positive_target is required")
    return _unique(failures)


def gate_handoff_tex(
    tex: str,
    *,
    mode: str | None = None,
    projection_version: str = "",
) -> list[str]:
    """Validate deterministic QED-facing LaTeX."""
    text = str(tex or "")
    lower = text.lower()
    failures: list[str] = []
    if "\\begin{problem}" not in lower or "\\end{problem}" not in lower:
        failures.append("handoff.tex must contain one problem environment")
    if "\\textbf{definitions" not in lower:
        failures.append("handoff.tex missing definitions")
    if mode == "refute" and "refutation target" not in lower:
        failures.append("refute handoff.tex missing refutation target")
    if mode != "refute" and "verification conditions" not in lower:
        failures.append("handoff.tex missing verification conditions")
    direct = projection_version == "direct_prover_handoff/v1"
    if not direct and "witness requirements" not in lower:
        failures.append("handoff.tex missing witness requirements")
    if direct and "refutation verification conditions" not in lower:
        failures.append("direct handoff.tex missing refutation verification conditions")
    elif not direct and "validation conditions" not in lower:
        failures.append("handoff.tex missing validation conditions")
    if mode in {"blind", "refute"} and any(
        marker in lower
        for marker in (
            "mechanism interface",
            "composition chain",
            "mechanism record",
            "target capability",
        )
    ):
        failures.append(f"{mode} handoff.tex leaks mechanism guidance")
    if mode == "assisted" and "mechanism interfaces" not in lower:
        failures.append("assisted handoff.tex missing mechanism interfaces")
    if direct and mode == "assisted" and "target capability contract" in lower:
        failures.append("direct assisted handoff.tex exposes a legacy target contract")
    return failures


def _target_failures(
    value: Any, label: str, *, require_provenance: bool = True
) -> list[str]:
    target = _mapping(value)
    failures: list[str] = []
    for field in ("id", "statement", "verification_conditions"):
        if not _has_value(target.get(field)):
            failures.append(f"{label}.{field} is required")
    if not _has_value(target.get("predicate")):
        failures.append(f"{label}.predicate is required")
    if "domain" not in target or not isinstance(target.get("domain"), str):
        failures.append(f"{label}.domain must be explicit")
    if not isinstance(target.get("quantifiers"), list):
        failures.append(f"{label}.quantifiers must be an array")
    if require_provenance:
        failures.extend(_provenance_refs_failures(target, label))
    failures.extend(
        _provenance_record_failures(
            target.get("verification_conditions"),
            f"{label}.verification_conditions",
            "statement",
            require_provenance=require_provenance,
        )
    )
    return failures


def _refutation_failures(
    value: Any, positive: Any, *, require_provenance: bool = True
) -> list[str]:
    target = _mapping(value)
    failures: list[str] = []
    for field in (
        "id",
        "statement",
        "refutes_positive_target_id",
        "witness_requirements",
        "validation_conditions",
        "duality_explanation",
        "mode",
        "predicate",
        "negated_predicate",
    ):
        if not _has_value(target.get(field)):
            failures.append(f"refutation_target.{field} is required")
    if target.get("mode") not in {
        "negated_predicate_witness",
        "counterexample_witness",
        "boundary_witness",
    }:
        failures.append("refutation_target.mode is invalid")
    if not isinstance(target.get("shared_assumptions"), list):
        failures.append("refutation_target.shared_assumptions must be an array")
    if str(target.get("predicate", "")).strip() == str(
        target.get("negated_predicate", "")
    ).strip():
        failures.append("refutation_target.negated_predicate must differ from predicate")
    if require_provenance:
        failures.extend(_provenance_refs_failures(target, "refutation_target"))
    for field in ("witness_requirements", "validation_conditions"):
        failures.extend(
            _provenance_record_failures(
                target.get(field),
                f"refutation_target.{field}",
                "statement",
                require_provenance=require_provenance,
            )
        )
    if isinstance(positive, dict) and str(
        target.get("refutes_positive_target_id", "")
    ) != str(positive.get("id", "")):
        failures.append("refutation_target must reference positive_target.id")
    return failures


def _target_contract_projection_failures(value: Any) -> list[str]:
    contract = _mapping(value)
    failures: list[str] = []
    for field in (
        "id",
        "schema_version",
        "revision",
        "revision_hash",
        "status",
        "raw_seed_reference",
        "target_claim_shape",
        "target_claim",
        "formal_context",
        "target_reduction",
        "open_obligations",
        "epistemic_status",
        "value_contract",
        "difficulty_contract",
        "primitive_capabilities",
        "required_nonroutine_capabilities",
        "evidence_ledger",
    ):
        if not _has_value(contract.get(field)):
            failures.append(f"target_capability_contract.{field} is required")
    if "required_inputs" not in contract or not isinstance(
        contract.get("required_inputs"), list
    ):
        failures.append("target_capability_contract.required_inputs must be an explicit array")
    if contract.get("status") != "frozen":
        failures.append("target_capability_contract.status must be frozen")
    if contract.get("schema_version") != TARGET_CAPABILITY_CONTRACT_SCHEMA_VERSION:
        failures.append(
            "target_capability_contract.schema_version must be "
            f"{TARGET_CAPABILITY_CONTRACT_SCHEMA_VERSION}"
        )
    if not _valid_hash(contract.get("revision_hash")):
        failures.append("target_capability_contract.revision_hash must be a SHA-256 hash")
    failures.extend(
        _capability_failures(
            contract.get("primitive_capabilities"),
            "target_capability_contract.primitive_capabilities",
            expected_kind="primitive",
        )
    )
    failures.extend(
        _capability_failures(
            contract.get("required_nonroutine_capabilities"),
            "target_capability_contract.required_nonroutine_capabilities",
            expected_kind="unresolved_core",
        )
    )
    return failures


def _interface_and_chain_failures(
    record: dict[str, Any], *, prefix: str = "handoff."
) -> list[str]:
    failures: list[str] = []
    interfaces = record.get("mechanism_interfaces")
    chain = record.get("composition_chain")
    if not isinstance(interfaces, list):
        return [f"{prefix}mechanism_interfaces must be a list"]
    if not isinstance(chain, list):
        return [f"{prefix}composition_chain must be a list"]
    interface_ids: list[str] = []
    chain_ids: list[str] = []
    for index, item in enumerate(interfaces):
        if not isinstance(item, dict):
            failures.append(f"{prefix}mechanism_interfaces[{index}] must be an object")
            continue
        interface_ids.append(str(item.get("mechanism_id", "")))
        if not str(item.get("mechanism_id", "")).strip():
            failures.append(f"{prefix}mechanism_interfaces[{index}].mechanism_id is required")
        failures.extend(
            _capability_failures(
                item.get("requires"),
                f"{prefix}mechanism_interfaces[{index}].requires",
            )
        )
        failures.extend(
            _capability_failures(
                item.get("provides"),
                f"{prefix}mechanism_interfaces[{index}].provides",
            )
        )
    for index, item in enumerate(chain):
        if not isinstance(item, dict):
            failures.append(f"{prefix}composition_chain[{index}] must be an object")
            continue
        chain_ids.append(str(item.get("mechanism_id", "")))
        failures.extend(
            _capability_failures(
                item.get("consumes"),
                f"{prefix}composition_chain[{index}].consumes",
            )
        )
        failures.extend(
            _capability_failures(
                item.get("produces"),
                f"{prefix}composition_chain[{index}].produces",
            )
        )
        if not _has_value(item.get("composition_claim")):
            failures.append(
                f"{prefix}composition_chain[{index}].composition_claim is required"
            )
    if interface_ids != chain_ids:
        failures.append("mechanism_interfaces must match composition_chain order")
    for index, (interface, step) in enumerate(zip(interfaces, chain, strict=False)):
        if not isinstance(interface, dict) or not isinstance(step, dict):
            continue
        if interface.get("requires") != step.get("consumes"):
            failures.append(f"mechanism interface {index} requires do not match composition")
        if interface.get("provides") != step.get("produces"):
            failures.append(f"mechanism interface {index} provides do not match composition")
    return failures


def _guidance_reference_failures(
    record: dict[str, Any], *, prefix: str = "handoff "
) -> list[str]:
    failures: list[str] = []
    contract = _mapping(record.get("target_capability_contract"))
    target_ref = _mapping(record.get("target_capability_contract_reference"))
    if str(contract.get("id", "")) != str(target_ref.get("id", "")):
        failures.append(f"{prefix}target capability projection ID is stale")
    if str(contract.get("revision_hash", "")) != str(
        target_ref.get("revision_hash", "")
    ):
        failures.append(f"{prefix}target capability projection hash is stale")
    if contract.get("revision") != target_ref.get("revision"):
        failures.append(f"{prefix}target capability projection revision is stale")
    reference_ids = [
        str(item.get("id", ""))
        for item in record.get("mechanism_references", [])
        if isinstance(item, dict)
    ]
    chain_ids = [
        str(item.get("mechanism_id", ""))
        for item in record.get("composition_chain", [])
        if isinstance(item, dict)
    ]
    if reference_ids != chain_ids:
        failures.append(f"{prefix}mechanism references must match composition order")
    return failures


def _capability_failures(
    value: Any, path: str, *, expected_kind: str | None = None
) -> list[str]:
    if not isinstance(value, list):
        return [f"{path} must be a list"]
    failures: list[str] = []
    seen_ids: dict[str, str] = {}
    seen_signatures: set[str] = set()
    for index, item in enumerate(value):
        item_path = f"{path}[{index}]"
        if not isinstance(item, dict):
            failures.append(f"{item_path} must be an object")
            continue
        for field in ("id", "statement", "kind", "signature_hash", "provenance_refs"):
            if not _has_value(item.get(field)):
                failures.append(f"{item_path}.{field} is required")
        kind = str(item.get("kind", ""))
        if kind not in {"primitive", "mechanism_output", "unresolved_core"}:
            failures.append(f"{item_path}.kind is invalid")
        elif expected_kind is not None and kind != expected_kind:
            failures.append(f"{item_path}.kind must be {expected_kind}")
        expected_hash = capability_signature_hash(item)
        signature = str(item.get("signature_hash", ""))
        if signature and signature != expected_hash:
            failures.append(f"{item_path}.signature_hash is stale")
        capability_id = str(item.get("id", ""))
        if capability_id in seen_ids and seen_ids[capability_id] != signature:
            failures.append(f"{path} reuses capability ID {capability_id!r}")
        if signature and signature in seen_signatures:
            failures.append(f"{path} duplicates capability signature {signature!r}")
        seen_ids[capability_id] = signature
        seen_signatures.add(signature)
    return failures


def _provenance_record_failures(
    value: Any,
    path: str,
    text_field: str,
    *,
    require_provenance: bool = True,
) -> list[str]:
    if not isinstance(value, list):
        return [f"{path} must be a list"]
    failures: list[str] = []
    seen: set[str] = set()
    for index, item in enumerate(value):
        item_path = f"{path}[{index}]"
        if not isinstance(item, dict):
            failures.append(f"{item_path} must be an object")
            continue
        item_id = str(item.get("id", ""))
        if not item_id:
            failures.append(f"{item_path}.id is required")
        elif item_id in seen:
            failures.append(f"{path} duplicates record ID {item_id!r}")
        seen.add(item_id)
        if not _has_value(item.get(text_field)):
            failures.append(f"{item_path}.{text_field} is required")
        if require_provenance:
            failures.extend(_provenance_refs_failures(item, item_path))
    return failures


def _provenance_refs_failures(value: dict[str, Any], path: str) -> list[str]:
    refs = value.get("provenance_refs")
    if not isinstance(refs, list) or not [str(item).strip() for item in refs if str(item).strip()]:
        return [f"{path}.provenance_refs is required"]
    return []


def _artifact_reference_failures(
    value: Any,
    path: str,
    *,
    expected_status: str | None = None,
    status_required: bool = True,
    revision_required: bool = True,
) -> list[str]:
    reference = _mapping(value)
    failures: list[str] = []
    if not str(reference.get("id", "")).strip():
        failures.append(f"{path}.id is required")
    if not _absolute_path(reference.get("record_file")):
        failures.append(f"{path}.record_file must be an absolute path")
    if not _valid_hash(reference.get("revision_hash")):
        failures.append(f"{path}.revision_hash must be a SHA-256 hash")
    if revision_required and not isinstance(reference.get("revision"), int):
        failures.append(f"{path}.revision must be an integer")
    if status_required and not str(reference.get("status", "")).strip():
        failures.append(f"{path}.status is required")
    if expected_status is not None and reference.get("status") != expected_status:
        failures.append(f"{path}.status must be {expected_status}")
    return failures


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _contains_key(value: Any, key: str) -> bool:
    if isinstance(value, dict):
        return key in value or any(_contains_key(item, key) for item in value.values())
    if isinstance(value, list):
        return any(_contains_key(item, key) for item in value)
    return False


def _valid_hash(value: Any) -> bool:
    return bool(_HASH_PATTERN.fullmatch(str(value or "")))


def _absolute_path(value: Any) -> bool:
    return bool(str(value or "").strip()) and pathlib.Path(str(value)).is_absolute()


def _has_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, set, dict)):
        return bool(value)
    return True


def _is_present(record: dict[str, Any], field: str) -> bool:
    """Treat empty lists/maps as valid explicit values, but reject omissions."""
    if field not in record:
        return False
    value = record.get(field)
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    return True


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(item for item in values if item))
