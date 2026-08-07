"""Stage critics and normalized decisions for multi-mechanism research."""

from __future__ import annotations

import copy
import pathlib
import re
from typing import Any

from conjecturer.infrastructure.codex_client import CodexCallCancelled, LLMCallError
from conjecturer.infrastructure.io_utils import write_json_file
from conjecturer.infrastructure.llm import call_llm
from conjecturer.pipeline.assets import (
    load_role_prompt,
    memory_prompt_paths,
    skill_paths_for,
)
from conjecturer.pipeline.contracts import (
    PROVER_PROBE_SCHEMA_VERSION,
    build_prover_view,
    bundle_contract_errors,
    canonical_runtime_hash,
    capability_signature_hash,
    frontier_item_contract_errors,
    frontier_result_contract_errors,
    mechanism_contract_errors,
    normalize_support_request,
    prover_probe_flag,
    prover_probe_hard_gate_errors,
    prover_probe_input_revision_hash,
    prover_probe_view_receipts,
    semi_open_contract_errors,
    support_request_contract_errors,
    target_capability_contract_errors,
)
from conjecturer.pipeline.joint_contracts import (
    FRONTIER_REFUTATION_PROBE_SCHEMA_VERSION,
    joint_mechanism_errors,
)
from conjecturer.pipeline.joint_contracts import (
    frontier_refutation_probe_errors as frontier_refutation_probe_errors,
)
from conjecturer.pipeline.response_journal import (
    format_attempt_response_file,
    record_response,
    recorded_response,
)

_ROLES = {
    "research_frontier_item": "critic_frontier_item",
    "frontier_result": "critic_frontier_result",
    "mechanism": "critic_mechanism",
    "joint_mechanism": "critic_mechanism",
    "target_capability_contract": "critic_target_capability",
    "mechanism_coverage": "critic_coverage",
    "semi_open_problem": "critic_semi_open",
}

_MAX_FORMAT_RETRIES = 1
DEFAULT_PROVER_PROBE_COUNTS = {"blind": 1, "refute": 1, "assisted": 0}
LEGACY_PROVER_PROBE_COUNTS = {"blind": 2, "refute": 2, "assisted": 1}
_ACTIONS_BY_STAGE = {
    "research_frontier_item": {"repair", "promote", "rollback", "reject_to_memory"},
    "frontier_result": {"repair", "promote", "reject_to_memory"},
    "mechanism": {"repair", "promote", "rollback", "reject_to_memory"},
    "joint_mechanism": {
        "repair",
        "promote",
        "reject_to_memory",
        "revise_frontier",
        "claim_resolved",
    },
    "target_capability_contract": {
        "repair",
        "promote",
        "rollback",
        "reject_to_memory",
    },
    "mechanism_coverage": {
        "repair_plan",
        "sufficient",
        "needs_support",
        "needs_split",
        "locally_uncovered",
        "coverage_failed",
        "rollback",
        "reject_to_memory",
    },
    "semi_open_problem": {"repair", "promote", "rollback", "reject_to_memory"},
}
_ROLLBACK_TARGETS_BY_STAGE = {
    "research_frontier_item": {"raw_seed"},
    "frontier_result": set(),
    "mechanism": {"raw_seed"},
    "joint_mechanism": set(),
    "target_capability_contract": {"raw_seed"},
    "mechanism_coverage": {"mechanism", "raw_seed"},
    "semi_open_problem": {"mechanism", "raw_seed"},
}
_REVISION_HASH_FIELDS_BY_STAGE = {
    "research_frontier_item": ("frontier_item_revision_hash",),
    "frontier_result": ("frontier_result_hash",),
    "mechanism": ("mechanism_revision_hash",),
    "joint_mechanism": ("joint_mechanism_revision_hash",),
    "target_capability_contract": ("target_capability_contract_revision_hash",),
    "mechanism_coverage": ("bundle_revision_hash",),
    "semi_open_problem": ("semi_open_revision_hash",),
}
_AUDIT_SCHEMAS = {
    "research_frontier_item": {
        "frontier_scope_audit": (
            {"bounded", "too_broad", "irrelevant", "inconclusive"},
            {"narrowing_checks": list, "hidden_full_target_steps": list},
        ),
        "impact_path_audit": (
            {"connected", "disconnected", "circular", "inconclusive"},
            {"checked_nodes": list, "checked_edges": list},
        ),
        "activation_audit": (
            {"valid", "premature", "unreachable", "inconclusive"},
            {"checked_conditions": list},
        ),
        "value_audit": (
            {"valuable", "routine_only", "low_value", "inconclusive"},
            {"source_comparisons": list, "outcome_value_checks": list, "progress_checks": list},
        ),
        "difficulty_audit": (
            {"calibrated", "too_easy", "too_hard", "inconclusive"},
            {"bottleneck_checks": list, "certificate_checks": list, "scope_checks": list},
        ),
    },
    "frontier_result": {
        "result_lineage_audit": (
            {"exact", "stale", "mismatched", "inconclusive"},
            {"checked_references": list},
        ),
        "result_evidence_audit": (
            {"sufficient", "insufficient", "contradictory", "inconclusive"},
            {"checked_evidence": list},
        ),
    },
    "target_capability_contract": {
        "target_completeness_audit": (
            {"complete", "under_required", "over_required", "incoherent"},
            {"claim_shape_check": str, "missing_or_extraneous_requirements": list},
        ),
        "primitive_registry_audit": (
            {"valid", "laundering_detected", "provenance_invalid", "inconclusive"},
            {"checked_primitives": list, "laundered_outputs": list},
        ),
        "requirement_independence_audit": (
            {"target_derived", "mechanism_tailored", "circular", "inconclusive"},
            {
                "necessity_checks": list,
                "routine_items_misclassified_nonroutine": list,
            },
        ),
        "source_evidence_audit": (
            {"grounded", "repair_required", "wrong_direction"},
            {"source_boundary_check": str, "value_check": str},
        ),
        # These are deliberately separate from structural completeness.  The
        # target contract must state why the direction matters and what makes
        # it a bounded, non-routine research task before mechanisms exist.
        "value_audit": (
            {"valuable", "routine_only", "low_value", "inconclusive"},
            {"source_comparisons": list, "outcome_value_checks": list, "progress_checks": list},
        ),
        "difficulty_audit": (
            {"calibrated", "too_easy", "too_hard", "inconclusive"},
            {"bottleneck_checks": list, "certificate_checks": list, "scope_checks": list},
        ),
    },
    "mechanism": {
        "correctness_audit": (
            {"passes", "repair_required", "false_or_circular", "inconclusive"},
            {"first_failed_step": str, "checked_derivation": str},
        ),
        "counterexample_audit": (
            {"survives_named_tests", "counterexample_found", "inconclusive"},
            {
                "positive_cell_check": str,
                "obstruction_cell_check": str,
                "computed_observables": list,
            },
        ),
        "novelty_source_audit": (
            {"distinct", "duplicate", "audit_incomplete"},
            {"closest_source_comparison": str, "nonroutine_delta_after_subtraction": str},
        ),
        "interface_audit": (
            {"closed", "repair_required", "circular", "provenance_invalid"},
            {
                "primitive_signature_checks": list,
                "output_derivation_checks": list,
                "support_request_match": str,
            },
        ),
        "value_audit": (
            {"valuable", "routine_only", "low_value", "inconclusive"},
            {"source_comparisons": list, "outcome_value_checks": list, "progress_checks": list},
        ),
        "difficulty_audit": (
            {"calibrated", "too_easy", "too_hard", "inconclusive"},
            {"bottleneck_checks": list, "certificate_checks": list, "scope_checks": list},
        ),
    },
    "mechanism_coverage": {
        "topology_closure_audit": (
            {"closed", "unavailable_input", "signature_mismatch", "incompatible"},
            {"checked_edges": list, "failed_edges": list},
        ),
        "routine_obligation_audit": (
            {"routine_only", "hidden_nonroutine_move", "inconclusive"},
            {"checked_obligations": list},
        ),
        "minimality_audit": (
            {"minimal", "redundant_support", "incoherent_scope"},
            {"unused_or_duplicate_mechanism_ids": list},
        ),
        "value_audit": (
            {"valuable", "routine_only", "low_value", "inconclusive"},
            {"source_comparisons": list, "outcome_value_checks": list, "progress_checks": list},
        ),
        "difficulty_audit": (
            {"calibrated", "too_easy", "too_hard", "inconclusive"},
            {"bottleneck_checks": list, "certificate_checks": list, "scope_checks": list},
        ),
    },
    "semi_open_problem": {
        "assumption_smuggling_audit": (
            {"clean", "smuggled_output", "smuggled_target", "provenance_invalid"},
            {"checked_assumptions": list, "violations": list},
        ),
        "definition_closure_audit": (
            {"closed", "undefined_object", "ambiguous_scope"},
            {"checked_objects": list, "failures": list},
        ),
        "composition_fidelity_audit": (
            {"exact", "signature_changed", "order_changed", "hidden_move"},
            {"checked_capability_signatures": list, "failures": list},
        ),
        "target_duality_audit": (
            {"valid_dual", "overclaim", "invalid_refutation", "incoherent"},
            {"positive_scope_check": str, "witness_falsification_check": str},
        ),
        "counterexample_audit": (
            {"survives_named_tests", "counterexample_found", "inconclusive"},
            {
                "tested_instance": str,
                "assumption_check": str,
                "failure_attribution": str,
            },
        ),
        "provenance_audit": (
            {"complete", "missing_reference", "unauthorized_content", "stale_lineage"},
            {"checked_records": list, "introduced_capabilities": list},
        ),
        "value_audit": (
            {"valuable", "routine_only", "low_value", "inconclusive"},
            {"source_comparisons": list, "outcome_value_checks": list, "progress_checks": list},
        ),
        "difficulty_audit": (
            {"calibrated", "too_easy", "too_hard", "inconclusive"},
            {"bottleneck_checks": list, "certificate_checks": list, "scope_checks": list},
        ),
    },
}
_PROMOTION_AUDIT_OUTCOMES = {
    "research_frontier_item": {
        "frontier_scope_audit": "bounded",
        "impact_path_audit": "connected",
        "activation_audit": "valid",
        "value_audit": "valuable",
        "difficulty_audit": "calibrated",
    },
    "frontier_result": {
        "result_lineage_audit": "exact",
        "result_evidence_audit": "sufficient",
    },
    "target_capability_contract": {
        "target_completeness_audit": "complete",
        "primitive_registry_audit": "valid",
        "requirement_independence_audit": "target_derived",
        "source_evidence_audit": "grounded",
        "value_audit": "valuable",
        "difficulty_audit": "calibrated",
    },
    "mechanism": {
        "correctness_audit": "passes",
        "counterexample_audit": "survives_named_tests",
        "novelty_source_audit": "distinct",
        "interface_audit": "closed",
        "value_audit": "valuable",
        "difficulty_audit": "calibrated",
    },
    "mechanism_coverage": {
        "topology_closure_audit": "closed",
        "routine_obligation_audit": "routine_only",
        "minimality_audit": "minimal",
        "value_audit": "valuable",
        "difficulty_audit": "calibrated",
    },
    "semi_open_problem": {
        "assumption_smuggling_audit": "clean",
        "definition_closure_audit": "closed",
        "composition_fidelity_audit": "exact",
        "target_duality_audit": "valid_dual",
        "counterexample_audit": "survives_named_tests",
        "provenance_audit": "complete",
        "value_audit": "valuable",
        "difficulty_audit": "calibrated",
    },
}
_PROMOTION_NONEMPTY_AUDIT_ARRAYS = {
    "research_frontier_item": {
        ("frontier_scope_audit", "narrowing_checks"),
        ("impact_path_audit", "checked_nodes"),
        ("impact_path_audit", "checked_edges"),
        ("activation_audit", "checked_conditions"),
        ("value_audit", "source_comparisons"),
        ("value_audit", "outcome_value_checks"),
        ("value_audit", "progress_checks"),
        ("difficulty_audit", "bottleneck_checks"),
        ("difficulty_audit", "certificate_checks"),
        ("difficulty_audit", "scope_checks"),
    },
    "frontier_result": {
        ("result_lineage_audit", "checked_references"),
        ("result_evidence_audit", "checked_evidence"),
    },
    "target_capability_contract": {
        ("primitive_registry_audit", "checked_primitives"),
        ("requirement_independence_audit", "necessity_checks"),
        ("value_audit", "source_comparisons"),
        ("value_audit", "outcome_value_checks"),
        ("value_audit", "progress_checks"),
        ("difficulty_audit", "bottleneck_checks"),
        ("difficulty_audit", "certificate_checks"),
        ("difficulty_audit", "scope_checks"),
    },
    "mechanism": {
        ("counterexample_audit", "computed_observables"),
        ("interface_audit", "output_derivation_checks"),
        ("value_audit", "source_comparisons"),
        ("value_audit", "outcome_value_checks"),
        ("value_audit", "progress_checks"),
        ("difficulty_audit", "bottleneck_checks"),
        ("difficulty_audit", "certificate_checks"),
        ("difficulty_audit", "scope_checks"),
    },
    "mechanism_coverage": {
        ("topology_closure_audit", "checked_edges"),
        ("value_audit", "source_comparisons"),
        ("value_audit", "outcome_value_checks"),
        ("value_audit", "progress_checks"),
        ("difficulty_audit", "bottleneck_checks"),
        ("difficulty_audit", "certificate_checks"),
        ("difficulty_audit", "scope_checks"),
    },
    "semi_open_problem": {
        ("definition_closure_audit", "checked_objects"),
        ("composition_fidelity_audit", "checked_capability_signatures"),
        ("provenance_audit", "checked_records"),
        ("value_audit", "source_comparisons"),
        ("value_audit", "outcome_value_checks"),
        ("value_audit", "progress_checks"),
        ("difficulty_audit", "bottleneck_checks"),
        ("difficulty_audit", "certificate_checks"),
        ("difficulty_audit", "scope_checks"),
    },
}

_AUDIT_SCHEMAS["joint_mechanism"] = copy.deepcopy(_AUDIT_SCHEMAS["mechanism"])
_PROMOTION_AUDIT_OUTCOMES["joint_mechanism"] = copy.deepcopy(
    _PROMOTION_AUDIT_OUTCOMES["mechanism"]
)
_PROMOTION_NONEMPTY_AUDIT_ARRAYS["joint_mechanism"] = copy.deepcopy(
    _PROMOTION_NONEMPTY_AUDIT_ARRAYS["mechanism"]
)


def review_mechanism(
    mechanism: dict[str, Any],
    *,
    support_request: dict[str, Any] | None,
    target_capability_contract: dict[str, Any],
    frontier_item: dict[str, Any] | None = None,
    dry_run: bool,
    source_pack_file: str | pathlib.Path,
    artifact_files: dict[str, Any],
    memory_files: dict[str, Any] | None = None,
) -> dict[str, Any]:
    errors = mechanism_contract_errors(
        mechanism,
        support_request=support_request,
        target_capability_contract=target_capability_contract,
        frontier_item=frontier_item,
    )
    if errors:
        return _decision(
            "repair",
            "mechanism",
            mechanism,
            repair_instructions=errors,
            strongest_objection=errors[0],
        )
    if dry_run:
        return _decision("promote", "mechanism", mechanism, promote_rationale="Dry-run mechanism contract passed.")
    result = _call_critic(
        "mechanism",
        record=mechanism,
        source_pack_file=source_pack_file,
        artifact_files=artifact_files,
        memory_files=memory_files,
        extra={
            "mechanism_role": str(mechanism.get("role", "")),
            "support_request_id": str((support_request or {}).get("id", "")),
            "frontier_item_id": str((frontier_item or {}).get("id", "")),
        },
        schema_context={
            "target_capability_contract": target_capability_contract,
        },
    )
    return normalize_decision(
        result,
        "mechanism",
        mechanism,
        target_capability_contract=target_capability_contract,
    )


def review_joint_mechanism(
    mechanism: dict[str, Any],
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
    candidate: dict[str, Any],
    dry_run: bool,
    source_pack_file: str | pathlib.Path,
    artifact_files: dict[str, Any],
    memory_files: dict[str, Any] | None = None,
    profile: str = "",
    strict_research_audits: bool = True,
    response_file: str | pathlib.Path | None = None,
) -> dict[str, Any]:
    """Run the existing mathematical mechanism Critic on a provisional chain node."""
    errors = joint_mechanism_errors(
        mechanism,
        seed=seed,
        anchor=anchor,
        candidate=candidate,
    )
    if errors:
        return _decision(
            "repair",
            "joint_mechanism",
            mechanism,
            repair_instructions=errors,
            strongest_objection=errors[0],
        )
    if dry_run:
        return _decision(
            "promote",
            "joint_mechanism",
            mechanism,
            promote_rationale="Dry-run joint mechanism contract passed.",
        )
    result = _call_critic(
        "joint_mechanism",
        record=mechanism,
        source_pack_file=source_pack_file,
        artifact_files=artifact_files,
        memory_files=memory_files,
        extra={
            "candidate_id": str(candidate.get("id", "")),
            "target_anchor_id": str(anchor.get("id", "")),
            "frontier_signature": str(candidate.get("frontier_signature", "")),
            "chain_position": int(mechanism.get("chain_position", 0) or 0),
            "depends_on_mechanism_ids": list(
                mechanism.get("depends_on_mechanism_ids", [])
            ),
            "review_policy": (
                "legacy_research_audits"
                if strict_research_audits
                else "correct_closed_useful"
            ),
        },
        profile=profile,
        strict_joint_mechanism_audits=strict_research_audits,
        response_file=response_file,
    )
    return normalize_decision(
        result,
        "joint_mechanism",
        mechanism,
        strict_joint_mechanism_audits=strict_research_audits,
    )


def review_target_capability_contract(
    contract: dict[str, Any],
    *,
    seed: dict[str, Any],
    dry_run: bool,
    source_pack_file: str | pathlib.Path,
    artifact_files: dict[str, Any],
    memory_files: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Audit the frozen target requirements before mechanism generation starts."""
    errors = target_capability_contract_errors(
        contract,
        seed=seed,
        require_frozen=False,
    )
    if errors:
        return _decision(
            "repair",
            "target_capability_contract",
            contract,
            repair_instructions=errors,
            strongest_objection=errors[0],
        )
    if dry_run:
        return _decision(
            "promote",
            "target_capability_contract",
            contract,
            promote_rationale="Dry-run target capability contract passed.",
        )
    result = _call_critic(
        "target_capability_contract",
        record=contract,
        source_pack_file=source_pack_file,
        artifact_files=artifact_files,
        memory_files=memory_files,
        extra={"raw_seed_id": str(seed.get("id", ""))},
    )
    return normalize_decision(result, "target_capability_contract", contract)


def review_frontier_item(
    item: dict[str, Any],
    *,
    seed: dict[str, Any],
    target_capability_contract: dict[str, Any],
    dry_run: bool,
    source_pack_file: str | pathlib.Path,
    artifact_files: dict[str, Any],
    memory_files: dict[str, Any] | None = None,
    max_depth: int = 3,
) -> dict[str, Any]:
    errors = frontier_item_contract_errors(
        item,
        seed=seed,
        target_capability_contract=target_capability_contract,
        require_frozen=False,
        max_depth=max_depth,
    )
    if errors:
        return _decision(
            "repair",
            "research_frontier_item",
            item,
            repair_instructions=errors,
            strongest_objection=errors[0],
        )
    if dry_run:
        return _decision(
            "promote",
            "research_frontier_item",
            item,
            promote_rationale="Dry-run frontier scope and impact path passed.",
        )
    result = _call_critic(
        "research_frontier_item",
        record=item,
        source_pack_file=source_pack_file,
        artifact_files=artifact_files,
        memory_files=memory_files,
        extra={
            "raw_seed_id": str(seed.get("id", "")),
            "target_capability_contract_id": str(
                target_capability_contract.get("id", "")
            ),
        },
    )
    return normalize_decision(result, "research_frontier_item", item)


def review_frontier_result(
    result_record: dict[str, Any],
    *,
    frontier_item: dict[str, Any],
    semi_open_task: dict[str, Any],
    dry_run: bool,
    source_pack_file: str | pathlib.Path,
    artifact_files: dict[str, Any],
    memory_files: dict[str, Any] | None = None,
) -> dict[str, Any]:
    errors = frontier_result_contract_errors(
        result_record,
        frontier_item=frontier_item,
        semi_open_task=semi_open_task,
        require_accepted=False,
    )
    if errors:
        return _decision(
            "repair",
            "frontier_result",
            result_record,
            repair_instructions=errors,
            strongest_objection=errors[0],
        )
    if dry_run:
        return _decision(
            "promote",
            "frontier_result",
            result_record,
            promote_rationale="Dry-run frontier result lineage and evidence passed.",
        )
    result = _call_critic(
        "frontier_result",
        record=result_record,
        source_pack_file=source_pack_file,
        artifact_files=artifact_files,
        memory_files=memory_files,
        extra={
            "frontier_item_id": str(frontier_item.get("id", "")),
            "semi_open_problem_id": str(semi_open_task.get("id", "")),
        },
    )
    return normalize_decision(result, "frontier_result", result_record)


def review_coverage_plan(
    bundle: dict[str, Any],
    *,
    seed: dict[str, Any],
    mechanisms: list[dict[str, Any]],
    target_capability_contract: dict[str, Any],
    frontier_item: dict[str, Any] | None = None,
    dry_run: bool,
    source_pack_file: str | pathlib.Path,
    artifact_files: dict[str, Any],
    memory_files: dict[str, Any] | None = None,
) -> dict[str, Any]:
    errors = bundle_contract_errors(
        bundle,
        mechanisms,
        require_closed=False,
        target_capability_contract=target_capability_contract,
        frontier_item=frontier_item,
    )
    if errors:
        return _decision(
            "repair_plan",
            "mechanism_coverage",
            bundle,
            repair_instructions=errors,
            strongest_objection=errors[0],
        )
    if dry_run:
        coverage = bundle.get("coverage_assessment", {})
        planner_decision = str(coverage.get("planner_decision", ""))
        missing = coverage.get("missing_capabilities", [])
        if planner_decision == "insufficient_support":
            gap = next(
                (
                    item
                    for item in missing
                    if isinstance(item, dict)
                    and item.get("kind") != "unresolved_core"
                ),
                {},
            )
            if not gap:
                return _decision(
                    "repair_plan",
                    "mechanism_coverage",
                    bundle,
                    repair_instructions=[
                        "insufficient_support must identify a non-core capability gap"
                    ],
                    strongest_objection=(
                        "Unresolved cores are intentional and cannot become support requests."
                    ),
                )
            gap_type, composition_position = _support_gap_context(bundle, gap)
            request = normalize_support_request(
                {
                    "missing_capability": gap,
                    "gap_type": gap_type,
                    "why_required": (
                        "The candidate composition requires this nonroutine capability and no "
                        "accepted mechanism currently provides it at the required boundary."
                    ),
                    "required_inputs": _available_support_inputs(
                        bundle,
                        target_capability_contract=target_capability_contract,
                        position=composition_position,
                    ),
                    "expected_outputs": [gap],
                    "composition_position": composition_position,
                    "evidence_requirements": [
                        "Trace the support output to the named missing capability.",
                        "Provide a falsification test showing that the output is not assumed.",
                    ],
                    "compatibility_with_mechanism_ids": bundle.get("source_mechanism_ids", []),
                    "forbidden_redundancy": [
                        "Do not restate an accepted mechanism or assume the requested output."
                    ],
                },
                seed=seed,
                bundle=bundle,
                index=1,
            )
            request_errors = support_request_contract_errors(
                request,
                bundle=bundle,
                mechanisms=mechanisms,
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
            )
            request_errors.extend(_support_request_alignment_errors(request, bundle))
            if request_errors:
                return _decision(
                    "repair_plan",
                    "mechanism_coverage",
                    bundle,
                    repair_instructions=request_errors,
                    strongest_objection=request_errors[0],
                )
            decision = _decision(
                "needs_support",
                "mechanism_coverage",
                bundle,
                strongest_objection="The candidate bundle has unresolved mechanism capabilities.",
            )
            decision["support_requests"] = [request]
            decision["preserve_mechanism_ids"] = list(bundle.get("source_mechanism_ids", []))
            return decision
        if planner_decision == "coverage_failed":
            return _decision(
                "coverage_failed",
                "mechanism_coverage",
                bundle,
                strongest_objection=str(coverage.get("sufficiency_rationale", "")),
            )
        closed_errors = _pre_freeze_bundle_errors(
            bundle,
            mechanisms,
            target_capability_contract=target_capability_contract,
            frontier_item=frontier_item,
        )
        if closed_errors:
            return _decision(
                "repair_plan",
                "mechanism_coverage",
                bundle,
                repair_instructions=closed_errors,
                strongest_objection=closed_errors[0],
            )
        return _decision(
            "sufficient",
            "mechanism_coverage",
            bundle,
            promote_rationale="Dry-run coverage and composition interfaces are closed.",
        )
    result = _call_critic(
        "mechanism_coverage",
        record=bundle,
        source_pack_file=source_pack_file,
        artifact_files=artifact_files,
        memory_files=memory_files,
        extra={
            "raw_seed_id": str(seed.get("id", "")),
            "frontier_item_id": str((frontier_item or {}).get("id", "")),
        },
        schema_context={
            "seed": seed,
            "bundle": bundle,
            "mechanisms": mechanisms,
            "target_capability_contract": target_capability_contract,
            "frontier_item": frontier_item,
        },
    )
    decision = normalize_decision(
        result,
        "mechanism_coverage",
        bundle,
        seed=seed,
        bundle=bundle,
        mechanisms=mechanisms,
        target_capability_contract=target_capability_contract,
        frontier_item=frontier_item,
    )
    raw_requests = result.get("support_requests", []) if isinstance(result, dict) else []
    decision["support_requests"] = [
        normalize_support_request(item, seed=seed, bundle=bundle, index=index)
        for index, item in enumerate(raw_requests[:1], start=1)
        if isinstance(item, dict)
    ]
    if decision["decision"] == "needs_support":
        request_errors = [
            error
            for request in decision["support_requests"]
            for error in support_request_contract_errors(
                request,
                bundle=bundle,
                mechanisms=mechanisms,
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
            )
        ]
        request_errors.extend(
            error
            for request in decision["support_requests"]
            for error in _support_request_alignment_errors(request, bundle)
        )
        if not decision["support_requests"]:
            request_errors.append(
                "coverage critic selected needs_support without one explicit support request"
            )
        if request_errors:
            return _decision(
                "repair_plan",
                "mechanism_coverage",
                bundle,
                repair_instructions=request_errors,
                strongest_objection=request_errors[0],
            )
    if decision["decision"] == "sufficient":
        closed_errors = _pre_freeze_bundle_errors(
            bundle,
            mechanisms,
            target_capability_contract=target_capability_contract,
            frontier_item=frontier_item,
        )
        if closed_errors:
            return _decision(
                "repair_plan",
                "mechanism_coverage",
                bundle,
                repair_instructions=closed_errors,
                strongest_objection=closed_errors[0],
            )
    return decision


def review_semi_open_problem(
    record: dict[str, Any],
    *,
    bundle: dict[str, Any],
    mechanisms: list[dict[str, Any]],
    target_capability_contract: dict[str, Any],
    frontier_item: dict[str, Any] | None = None,
    dry_run: bool,
    source_pack_file: str | pathlib.Path,
    artifact_files: dict[str, Any],
    memory_files: dict[str, Any] | None = None,
    prover_probe: dict[str, Any] | None = None,
    packaging_only: bool = False,
) -> dict[str, Any]:
    errors = semi_open_contract_errors(
        record,
        bundle,
        mechanisms,
        target_capability_contract=target_capability_contract,
        frontier_item=frontier_item,
    )
    if errors:
        return _decision(
            "repair",
            "semi_open_problem",
            record,
            repair_instructions=errors,
            strongest_objection=errors[0],
        )
    if prover_probe is not None:
        probe_errors = prover_probe_gate_errors(
            prover_probe,
            difficulty_contract=record.get("difficulty_contract")
            if isinstance(record.get("difficulty_contract"), dict)
            else None,
            open_obligations=record.get("open_obligations", []),
        )
        expected_probe_hash = prover_probe_input_revision_hash(record)
        if str(prover_probe.get("input_revision_hash", "")).strip() != expected_probe_hash:
            probe_errors.append(
                "prover probe input_revision_hash must match the exact candidate revision"
            )
        if str(prover_probe.get("record_id", "")).strip() != str(record.get("id", "")):
            probe_errors.append("prover probe record_id must match the semi-open task")
        if prover_probe.get("schema_version") != PROVER_PROBE_SCHEMA_VERSION:
            probe_errors.append(
                f"prover probe schema_version must be {PROVER_PROBE_SCHEMA_VERSION}"
            )
        if prover_probe.get("prover_views") != prover_probe_view_receipts(record):
            probe_errors.append(
                "prover probe view receipts must match all current mode-specific views"
            )
        if prover_probe.get("gate_decision") != "pass":
            probe_errors.append("prover probe hard gate did not pass")
        if prover_probe.get("gate_failures") not in ([], None):
            probe_errors.append("prover probe has unresolved gate failures")
        if probe_errors:
            return _decision(
                "repair",
                "semi_open_problem",
                record,
                repair_instructions=probe_errors,
                strongest_objection=probe_errors[0],
            )
    if dry_run:
        return _decision("promote", "semi_open_problem", record, promote_rationale="Dry-run SOP contract passed.")
    result = _call_critic(
        "semi_open_problem",
        record=record,
        source_pack_file=source_pack_file,
        artifact_files=artifact_files,
        memory_files=memory_files,
        extra={
            "mechanism_bundle_id": str(bundle.get("id", "")),
            "frontier_item_id": str((frontier_item or {}).get("id", "")),
            "review_policy": (
                "packaging_fidelity"
                if packaging_only
                else "legacy_full_research_audits"
            ),
        },
        schema_context={
            "bundle": bundle,
            "mechanisms": mechanisms,
            "target_capability_contract": target_capability_contract,
            "frontier_item": frontier_item,
        },
        semi_open_packaging_only=packaging_only,
    )
    return normalize_decision(
        result,
        "semi_open_problem",
        record,
        bundle=bundle,
        mechanisms=mechanisms,
        target_capability_contract=target_capability_contract,
        frontier_item=frontier_item,
        semi_open_packaging_only=packaging_only,
    )


def run_prover_probe(
    record: dict[str, Any],
    *,
    dry_run: bool,
    source_pack_file: str | pathlib.Path,
    artifact_files: dict[str, Any],
    memory_files: dict[str, Any] | None = None,
    counts: dict[str, int] | None = None,
    protocol: str = "lean",
    gate_policy: str = "calibrated_problem/v1",
) -> dict[str, Any]:
    """Run independent blind/refute/assisted calibration probes.

    Probe payloads remain path-only.  Dry runs emit an explicitly marked
    fixture result so they exercise the hard gate without pretending that a
    mathematical prover was executed.
    """
    defaults = (
        LEGACY_PROVER_PROBE_COUNTS
        if protocol == "legacy"
        else DEFAULT_PROVER_PROBE_COUNTS
    )
    requested = {
        mode: max(default, int((counts or {}).get(mode, default)))
        for mode, default in defaults.items()
    }
    attempts: list[dict[str, Any]] = []
    view_receipts = prover_probe_view_receipts(record)
    if dry_run:
        bottleneck = str(
            (record.get("difficulty_contract") or {}).get("expected_bottleneck", "")
        ).strip()
        progress = str(
            (record.get("difficulty_contract") or {}).get(
                "smallest_progress_certificate", ""
            )
        ).strip()
        bottleneck_id = _probe_bottleneck_id(record)
        for mode, count in requested.items():
            for index in range(1, count + 1):
                attempts.append(
                    {
                        "mode": mode,
                        "index": index,
                        "outcome": (
                            "first_step_identified"
                            if mode == "blind"
                            else "no_counterexample"
                            if mode == "refute"
                            else "progress"
                        ),
                        "first_step": (
                            "Identify the first declared open obligation."
                            if mode == "blind"
                            else ""
                        ),
                        "progress_certificate": progress if mode == "assisted" else "",
                        "named_bottleneck": bottleneck,
                        "bottleneck_id": bottleneck_id,
                        "counterexample": "",
                        "assumption_check": "Dry-run fixture; no mathematical claim was checked.",
                        "value_frontier": False,
                        "reason": "Schema-valid dry-run prover-probe fixture.",
                        "validation_mode": "dry_run",
                    }
                )
    else:
        prompt = load_role_prompt("prover_probe")
        normalized_memory = {
            str(key): _absolute(value)
            for key, value in (memory_files or {}).items()
            if value
        }
        assisted_view = _write_prover_view(
            record,
            mode="assisted",
            artifact_files=artifact_files,
        )
        assisted_payload = {
            "stage": "prover_probe",
            "record_id": str(record.get("id", "")),
            "input_revision_hash": prover_probe_input_revision_hash(record),
            "source_pack_file": _absolute(source_pack_file),
            "artifact_files": {
                str(key): _absolute(value)
                for key, value in artifact_files.items()
                if value
            } | {"prover_view": str(assisted_view.resolve())},
            "skill_reference_files": skill_paths_for("prover_probe"),
            "memory_files": normalized_memory,
            "memory_prompt_files": memory_prompt_paths() if normalized_memory else {},
        }
        for mode, count in requested.items():
            if mode in {"blind", "refute"}:
                prover_view = _write_prover_view(
                    record,
                    mode=mode,
                    artifact_files=artifact_files,
                )
                base_payload = {
                    "stage": "prover_probe",
                    "record_id": str(record.get("id", "")),
                    "input_revision_hash": prover_probe_input_revision_hash(record),
                    "artifact_files": {"prover_view": str(prover_view.resolve())},
                    "skill_reference_files": [],
                    "memory_files": {},
                    "memory_prompt_files": {},
                }
            else:
                base_payload = assisted_payload
            for index in range(1, count + 1):
                try:
                    result = call_llm(
                        prompt,
                        {**base_payload, "mode": mode, "probe_index": index},
                        system_prompt=(
                            f"You are an independent {mode} mathematical prover probe. "
                            "Return valid JSON only."
                        ),
                        role_key=f"prover_probe_{mode}",
                    )
                except (LLMCallError, CodexCallCancelled):
                    raise
                except Exception as exc:
                    result = {
                        "mode": mode,
                        "outcome": "invalid",
                        "reason": f"probe call failed: {type(exc).__name__}: {exc}",
                    }
                attempts.append(_normalize_probe_attempt(result, mode=mode, index=index))
    probe = {
        "schema_version": PROVER_PROBE_SCHEMA_VERSION,
        "record_id": str(record.get("id", "")),
        "input_revision_hash": prover_probe_input_revision_hash(record),
        "requested_counts": requested,
        "protocol": protocol,
        "gate_policy": str(gate_policy),
        "prover_views": view_receipts,
        "attempts": attempts,
        "validation_mode": "dry_run" if dry_run else "live",
    }
    failures = prover_probe_hard_gate_errors(
        probe,
        difficulty_contract=record.get("difficulty_contract")
        if isinstance(record.get("difficulty_contract"), dict)
        else None,
        open_obligations=record.get("open_obligations", []),
    )
    probe["gate_decision"] = "pass" if not failures else "repair"
    probe["gate_failures"] = failures
    return probe


def run_frontier_refutation_probe(
    candidate: dict[str, Any],
    *,
    anchor: dict[str, Any],
    dry_run: bool,
    artifact_files: dict[str, Any],
    response_file: str | pathlib.Path | None = None,
    contract_retry: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run one isolated refutation attempt before mechanism development."""
    frontier = (
        candidate.get("frontier")
        if isinstance(candidate.get("frontier"), dict)
        else {}
    )
    selected_ids = {
        str(item).strip()
        for item in frontier.get("base_assumption_ids", [])
        if str(item).strip()
    }
    assumptions = []
    for item in anchor.get("assumption_boundary", []):
        if (
            not isinstance(item, dict)
            or str(item.get("id", "")).strip() not in selected_ids
        ):
            continue
        assumptions.append(
            {
                key: copy.deepcopy(item[key])
                for key in (
                    "id",
                    "statement",
                    "mathematical_type",
                    "domain",
                    "quantifiers",
                )
                if key in item
            }
        )
    formal_context = (
        copy.deepcopy(frontier.get("formal_context"))
        if isinstance(frontier.get("formal_context"), dict)
        else {}
    )
    record = {
        "id": str(candidate.get("id", "")),
        "title": str(frontier.get("title", "")),
        "problem_type": "prove_or_refute",
        "formal_context": formal_context,
        "theoremization": {
            "defined_objects": copy.deepcopy(formal_context.get("definitions", [])),
            "assumptions": assumptions,
        },
        "scope_and_assumptions": {
            "scope": str(frontier.get("scope", "")),
            "base_assumption_ids": sorted(selected_ids),
            "scope_constraints": copy.deepcopy(
                frontier.get("scope_constraints", [])
            ),
        },
        "refutation_target": copy.deepcopy(frontier.get("refutation_target", {})),
        "validation_mode": "dry_run" if dry_run else "live",
    }
    if dry_run:
        attempt = {
            "mode": "refute",
            "index": 1,
            "outcome": "no_counterexample",
            "first_step": "",
            "progress_certificate": "",
            "named_bottleneck": "",
            "bottleneck_id": "",
            "counterexample": "",
            "assumption_check": (
                "Dry-run fixture; no mathematical counterexample was checked."
            ),
            "value_frontier": False,
            "nonroutine_steps": 0,
            "reason": "Schema-valid dry-run frontier refutation fixture.",
            "validation_mode": "dry_run",
        }
    else:
        prover_view = _write_prover_view(
            record,
            mode="refute",
            artifact_files=artifact_files,
        )
        payload = {
            "stage": "frontier_refutation_probe",
            "record_id": str(candidate.get("id", "")),
            "input_revision_hash": prover_probe_input_revision_hash(record),
            "artifact_files": {"prover_view": str(prover_view.resolve())},
            "skill_reference_files": [],
            "memory_files": {},
            "memory_prompt_files": {},
            "mode": "refute",
            "probe_index": 1,
        }
        if contract_retry:
            payload["contract_retry"] = copy.deepcopy(contract_retry)
        result = recorded_response(response_file)
        if result is None:
            result = call_llm(
                load_role_prompt("prover_probe"),
                payload,
                system_prompt=(
                    "You are an independent refute mathematical prover probe for a "
                    "provisional research frontier. Return valid JSON only."
                ),
                role_key="prover_probe_refute",
            )
            record_response(response_file, result)
        attempt = _normalize_probe_attempt(result, mode="refute", index=1)
        if attempt.get("outcome") not in {
            "counterexample_found",
            "no_counterexample",
            "invalid",
        }:
            attempt["outcome"] = "invalid"
            attempt["reason"] = (
                "Frontier refutation probe returned an unsupported outcome."
            )
        if attempt.get("outcome") == "counterexample_found" and (
            not str(attempt.get("counterexample", "")).strip()
            or not str(attempt.get("assumption_check", "")).strip()
        ):
            attempt["outcome"] = "invalid"
            attempt["reason"] = (
                "Reported counterexample lacks a witness or assumption check."
            )
        if not str(attempt.get("reason", "")).strip():
            attempt["outcome"] = "invalid"
            attempt["reason"] = (
                "Frontier refutation probe omitted the required mathematical reason."
            )
    probe = {
        "schema_version": FRONTIER_REFUTATION_PROBE_SCHEMA_VERSION,
        "candidate_id": str(candidate.get("id", "")),
        "input_candidate_revision_hash": str(
            candidate.get("candidate_revision_hash", "")
        ),
        "frontier_signature": str(candidate.get("frontier_signature", "")),
        "outcome": str(attempt.get("outcome", "invalid")),
        "counterexample": str(attempt.get("counterexample", "")),
        "assumption_check": str(attempt.get("assumption_check", "")),
        "reason": str(attempt.get("reason", "")),
        "attempt": attempt,
        "validation_mode": "dry_run" if dry_run else "live",
    }
    probe["probe_hash"] = canonical_runtime_hash(probe)
    return probe


def _write_prover_view(
    record: dict[str, Any],
    *,
    mode: str,
    artifact_files: dict[str, Any],
) -> pathlib.Path:
    """Persist the exact mode-specific view bound by the probe receipt."""
    semi_path = pathlib.Path(
        str(artifact_files.get("semi_open_problem_tasks") or ".")
    ).resolve()
    safe_id = re.sub(
        r"[^A-Za-z0-9_.-]+", "_", str(record.get("id", "record"))
    )[:120]
    safe_id = f"{safe_id or 'record'}-{prover_probe_input_revision_hash(record)[:12]}"
    view_path = (
        semi_path.parent
        / "work"
        / "control"
        / "prover_views"
        / f"{safe_id}-{mode}.json"
    )
    view = build_prover_view(record, mode=mode)
    write_json_file(view_path, view)
    return view_path


def prover_probe_gate_errors(
    probe: dict[str, Any],
    *,
    difficulty_contract: dict[str, Any] | None = None,
    open_obligations: Any = None,
) -> list[str]:
    """Return hard-gate failures for the 2/2/1 prover calibration protocol."""
    return prover_probe_hard_gate_errors(
        probe,
        difficulty_contract=difficulty_contract,
        open_obligations=open_obligations,
    )


def _normalize_probe_attempt(result: Any, *, mode: str, index: int) -> dict[str, Any]:
    raw = dict(result) if isinstance(result, dict) else {}
    outcome = str(raw.get("outcome", "invalid")).strip().lower()
    allowed = {
        "solved",
        "first_step_identified",
        "no_first_step",
        "progress",
        "no_counterexample",
        "counterexample_found",
        "invalid",
    }
    if outcome not in allowed or str(raw.get("mode", mode)).strip().lower() != mode:
        outcome = "invalid"
    try:
        nonroutine_steps = max(0, int(raw.get("nonroutine_steps", 0) or 0))
    except (TypeError, ValueError):
        nonroutine_steps = 0
        outcome = "invalid"
    return {
        "mode": mode,
        "index": index,
        "outcome": outcome,
        "first_step": str(raw.get("first_step", "")).strip(),
        "progress_certificate": str(raw.get("progress_certificate", "")).strip(),
        "named_bottleneck": str(raw.get("named_bottleneck", "")).strip(),
        "bottleneck_id": str(raw.get("bottleneck_id", "")).strip(),
        "counterexample": str(raw.get("counterexample", "")).strip(),
        "assumption_check": str(raw.get("assumption_check", "")).strip(),
        "value_frontier": prover_probe_flag(raw.get("value_frontier", False)),
        "nonroutine_steps": nonroutine_steps,
        "reason": str(raw.get("reason", "")).strip(),
        "validation_mode": "live",
    }


def _probe_bottleneck_id(record: dict[str, Any]) -> str:
    obligations = record.get("open_obligations")
    obligations = obligations if isinstance(obligations, list) else []
    ids = [
        str(item.get("id", "")).strip()
        for item in obligations
        if isinstance(item, dict) and str(item.get("id", "")).strip()
    ]
    return ids[0] if len(ids) == 1 else ""


def normalize_decision(
    result: Any,
    stage: str,
    record: dict[str, Any],
    *,
    seed: dict[str, Any] | None = None,
    bundle: dict[str, Any] | None = None,
    mechanisms: list[dict[str, Any]] | None = None,
    target_capability_contract: dict[str, Any] | None = None,
    frontier_item: dict[str, Any] | None = None,
    strict_joint_mechanism_audits: bool = True,
    semi_open_packaging_only: bool = False,
) -> dict[str, Any]:
    """Normalize an already validated critic result, rejecting invalid direct callers."""
    internal_fallback = (
        isinstance(result, dict) and result.get("_internal_fail_closed") is True
    )
    errors = [] if internal_fallback else decision_schema_errors(
        result,
        stage,
        record,
        seed=seed,
        bundle=bundle,
        mechanisms=mechanisms,
        target_capability_contract=target_capability_contract,
        frontier_item=frontier_item,
        strict_joint_mechanism_audits=strict_joint_mechanism_audits,
        semi_open_packaging_only=semi_open_packaging_only,
    )
    if errors:
        fallback = _invalid_output_decision(record, stage, errors, attempt=1)
        fallback.pop("_internal_fail_closed", None)
        return fallback
    raw = dict(result)
    decision = str(raw.get("decision", "")).strip()
    out = _decision(
        decision,
        stage,
        record,
        repair_instructions=_string_list(raw.get("repair_instructions")),
        strongest_objection=str(raw.get("strongest_objection", "")),
        promote_rationale=str(raw.get("promote_rationale", "")),
        attempt=int(raw.get("attempt", 0)),
    )
    out["input_revision_hash"] = str(raw.get("input_revision_hash") or "")
    out["format_attempt"] = int(raw.get("attempt", 0))
    out["target_stage"] = _target_stage(raw.get("target_stage"))
    out["target_mechanism_ids"] = _string_list(raw.get("target_mechanism_ids"))
    out["preserve_mechanism_ids"] = _string_list(raw.get("preserve_mechanism_ids"))
    out["missing_capabilities"] = raw.get("missing_capabilities", []) if isinstance(raw.get("missing_capabilities"), list) else []
    out["blocking_findings"] = raw.get("blocking_findings", []) if isinstance(raw.get("blocking_findings"), list) else []
    out["warnings_to_carry"] = raw.get("warnings_to_carry", []) if isinstance(raw.get("warnings_to_carry"), list) else []
    out["decision_reason"] = str(raw.get("decision_reason", ""))
    if raw.get("format_error") is True:
        out["format_error"] = True
        out["schema_errors"] = _string_list(raw.get("schema_errors"))
    for audit_field in _AUDIT_SCHEMAS.get(stage, {}):
        if isinstance(raw.get(audit_field), dict):
            out[audit_field] = dict(raw[audit_field])
    if stage == "mechanism_coverage" and isinstance(raw.get("requirement_diff"), dict):
        out["requirement_diff"] = dict(raw["requirement_diff"])
    if stage == "mechanism_coverage":
        out["frontier_splits"] = (
            [dict(item) for item in raw.get("frontier_splits", []) if isinstance(item, dict)]
            if isinstance(raw.get("frontier_splits"), list)
            else []
        )
    return out


def decision_schema_errors(
    result: Any,
    stage: str,
    record: dict[str, Any],
    *,
    seed: dict[str, Any] | None = None,
    bundle: dict[str, Any] | None = None,
    mechanisms: list[dict[str, Any]] | None = None,
    target_capability_contract: dict[str, Any] | None = None,
    frontier_item: dict[str, Any] | None = None,
    expected_attempt: int | None = None,
    strict_joint_mechanism_audits: bool = True,
    semi_open_packaging_only: bool = False,
) -> list[str]:
    """Return stage-specific critic decision schema and routing failures."""
    if not isinstance(result, dict):
        return ["response is not a JSON object"]
    errors: list[str] = []
    if stage not in _ACTIONS_BY_STAGE:
        return [f"unsupported critic stage {stage!r}"]
    if not isinstance(result.get("stage"), str) or result["stage"].strip() != stage:
        errors.append(f"stage must equal {stage!r}")
    expected_record_id = str(record.get("id", ""))
    if (
        not isinstance(result.get("record_id"), str)
        or result["record_id"].strip() != expected_record_id
    ):
        errors.append(f"record_id must equal {expected_record_id!r}")
    expected_hash = _input_revision_hash(stage, record)
    if not isinstance(result.get("input_revision_hash"), str):
        errors.append("input_revision_hash must be a string")
    elif expected_hash and result["input_revision_hash"].strip() != expected_hash:
        errors.append("input_revision_hash must match the reviewed artifact revision hash")
    attempt = result.get("attempt")
    if not isinstance(attempt, int) or isinstance(attempt, bool) or attempt < 1:
        errors.append("attempt must be a positive integer")
    elif expected_attempt is not None and attempt != expected_attempt:
        errors.append(f"attempt must equal {expected_attempt}")

    decision = (
        result["decision"].strip()
        if isinstance(result.get("decision"), str)
        else ""
    )
    if decision not in _ACTIONS_BY_STAGE[stage]:
        errors.append(f"decision must be one of {sorted(_ACTIONS_BY_STAGE[stage])!r}")
    for field in ("repair_instructions", "blocking_findings", "warnings_to_carry"):
        if not isinstance(result.get(field), list):
            errors.append(f"{field} must be an array")
    for field in ("repair_instructions", "warnings_to_carry"):
        value = result.get(field)
        if isinstance(value, list) and any(
            not isinstance(item, str) or not item.strip() for item in value
        ):
            errors.append(f"{field} entries must be nonempty strings")
    if not isinstance(result.get("decision_reason"), str) or not result[
        "decision_reason"
    ].strip():
        errors.append("decision_reason is required")
    for field in ("promote_rationale", "strongest_objection"):
        if not isinstance(result.get(field), str):
            errors.append(f"{field} must be a string")
    errors.extend(
        _audit_schema_errors(
            result,
            stage,
            strict_joint_mechanism_audits=strict_joint_mechanism_audits,
            semi_open_packaging_only=semi_open_packaging_only,
        )
    )
    errors.extend(
        _audit_evidence_errors(
            result,
            stage,
            decision=decision,
            strict_joint_mechanism_audits=strict_joint_mechanism_audits,
            semi_open_packaging_only=semi_open_packaging_only,
        )
    )

    if "target_stage" not in result:
        errors.append("target_stage is required")
    if result.get("target_stage") is not None and not isinstance(
        result.get("target_stage"), str
    ):
        errors.append("target_stage must be a string or null")
    target_stage = _target_stage(result.get("target_stage"))
    for field in ("target_mechanism_ids", "preserve_mechanism_ids"):
        value = result.get(field)
        if not isinstance(value, list):
            errors.append(f"{field} must be an array")
        elif any(not isinstance(item, str) or not item.strip() for item in value):
            errors.append(f"{field} entries must be nonempty strings")
    target_ids = _string_list(result.get("target_mechanism_ids"))
    valid_ids = _valid_mechanism_ids(bundle, mechanisms)
    invalid_target_ids = sorted(set(target_ids) - valid_ids)
    if invalid_target_ids:
        errors.append(f"target_mechanism_ids contains unknown IDs {invalid_target_ids!r}")
    preserve_ids = _string_list(result.get("preserve_mechanism_ids"))
    invalid_preserve_ids = sorted(set(preserve_ids) - valid_ids)
    if invalid_preserve_ids:
        errors.append(f"preserve_mechanism_ids contains unknown IDs {invalid_preserve_ids!r}")

    if stage == "mechanism_coverage" and "support_requests" not in result:
        errors.append("support_requests is required at mechanism_coverage")
    support_requests = result.get("support_requests", [])
    if not isinstance(support_requests, list):
        errors.append("support_requests must be an array")
        support_requests = []
    frontier_splits = result.get("frontier_splits", [])
    if not isinstance(frontier_splits, list):
        errors.append("frontier_splits must be an array")
        frontier_splits = []
    if stage == "semi_open_problem" and "missing_capabilities" not in result:
        errors.append("missing_capabilities is required at semi_open_problem")
    missing_capabilities = result.get("missing_capabilities", [])
    if not isinstance(missing_capabilities, list):
        errors.append("missing_capabilities must be an array")
        missing_capabilities = []

    if decision in {"promote", "sufficient"}:
        if not isinstance(result.get("promote_rationale"), str) or not result[
            "promote_rationale"
        ].strip():
            errors.append(f"promote_rationale is required for {decision}")
        if result.get("blocking_findings"):
            errors.append(f"blocking_findings must be empty for {decision}")
        if result.get("repair_instructions"):
            errors.append(f"repair_instructions must be empty for {decision}")
        if target_stage:
            errors.append(f"target_stage must be empty for {decision}")
        promotion_outcomes = _PROMOTION_AUDIT_OUTCOMES.get(stage, {})
        if stage == "joint_mechanism" and not strict_joint_mechanism_audits:
            promotion_outcomes = {
                field: outcome
                for field, outcome in promotion_outcomes.items()
                if field in {"correctness_audit", "counterexample_audit", "interface_audit"}
            }
        if stage == "semi_open_problem" and semi_open_packaging_only:
            promotion_outcomes = {
                field: outcome
                for field, outcome in promotion_outcomes.items()
                if field
                in {
                    "assumption_smuggling_audit",
                    "definition_closure_audit",
                    "composition_fidelity_audit",
                    "target_duality_audit",
                    "provenance_audit",
                }
            }
        for field, expected_outcome in promotion_outcomes.items():
            audit = result.get(field) if isinstance(result.get(field), dict) else {}
            if str(audit.get("outcome", "")) != expected_outcome:
                errors.append(
                    f"{field}.outcome must be {expected_outcome!r} for {decision}"
                )
        required_arrays = _PROMOTION_NONEMPTY_AUDIT_ARRAYS.get(stage, set())
        if stage == "joint_mechanism" and not strict_joint_mechanism_audits:
            required_arrays = {
                item
                for item in required_arrays
                if item[0] in {"counterexample_audit", "interface_audit"}
            }
        if stage == "semi_open_problem" and semi_open_packaging_only:
            required_arrays = {
                item
                for item in required_arrays
                if item[0]
                in {
                    "definition_closure_audit",
                    "composition_fidelity_audit",
                    "provenance_audit",
                }
            }
        for audit_field, child_field in required_arrays:
            audit = result.get(audit_field) if isinstance(result.get(audit_field), dict) else {}
            if not audit.get(child_field):
                errors.append(
                    f"{audit_field}.{child_field} must be nonempty for {decision}"
                )
    elif decision in {"repair", "repair_plan"}:
        if not _string_list(result.get("repair_instructions")):
            errors.append(f"repair_instructions must be nonempty for {decision}")
        if target_stage:
            errors.append(f"target_stage must be empty for {decision}")
    elif decision == "rollback":
        if target_stage not in _ROLLBACK_TARGETS_BY_STAGE.get(stage, set()):
            errors.append(
                f"target_stage must be one of "
                f"{sorted(_ROLLBACK_TARGETS_BY_STAGE.get(stage, set()))!r} for rollback"
            )
        if not isinstance(result.get("strongest_objection"), str) or not result[
            "strongest_objection"
        ].strip():
            errors.append("strongest_objection is required for rollback")
        if target_stage == "mechanism":
            if not target_ids:
                errors.append("target_mechanism_ids must be nonempty for rollback to mechanism")
        elif target_ids:
            errors.append("target_mechanism_ids is only valid for rollback to mechanism")
        if missing_capabilities and stage == "semi_open_problem":
            errors.extend(
                _capability_records_errors(
                    missing_capabilities,
                    path="missing_capabilities",
                    expected_kind="mechanism_output",
                )
            )
    elif decision == "needs_support":
        if stage != "mechanism_coverage":
            errors.append("needs_support is only valid at mechanism_coverage")
        if target_stage:
            errors.append("target_stage must be empty for needs_support")
        if len(support_requests) != 1:
            errors.append("needs_support requires exactly one support request")
        elif seed is None or bundle is None:
            errors.append("support request validation requires seed and bundle context")
        elif isinstance(support_requests[0], dict):
            request = normalize_support_request(
                support_requests[0],
                seed=seed,
                bundle=bundle,
                index=1,
            )
            errors.extend(
                support_request_contract_errors(
                    request,
                    bundle=bundle,
                    mechanisms=mechanisms,
                    target_capability_contract=target_capability_contract,
                    frontier_item=frontier_item,
                )
            )
            errors.extend(_support_request_alignment_errors(request, bundle))
            errors.extend(_support_request_diff_alignment_errors(request, result))
        else:
            errors.append("support_requests[0] must be an object")
    elif decision == "needs_split":
        if stage != "mechanism_coverage":
            errors.append("needs_split is only valid at mechanism_coverage")
        if target_stage:
            errors.append("target_stage must be empty for needs_split")
        if not 1 <= len(frontier_splits) <= 3:
            errors.append("needs_split requires one to three frontier_splits")
        elif any(not isinstance(item, dict) for item in frontier_splits):
            errors.append("frontier_splits entries must be objects")
        if not isinstance(result.get("strongest_objection"), str) or not result[
            "strongest_objection"
        ].strip():
            errors.append("strongest_objection is required for needs_split")
    elif decision in {"locally_uncovered", "coverage_failed", "reject_to_memory"}:
        if target_stage:
            errors.append(f"target_stage must be empty for {decision}")
        if not isinstance(result.get("strongest_objection"), str) or not result[
            "strongest_objection"
        ].strip():
            errors.append(f"strongest_objection is required for {decision}")
    elif decision in {"revise_frontier", "claim_resolved"}:
        if stage != "joint_mechanism":
            errors.append(f"{decision} is only valid at joint_mechanism")
        if target_stage:
            errors.append(f"target_stage must be empty for {decision}")
        if not isinstance(result.get("strongest_objection"), str) or not result[
            "strongest_objection"
        ].strip():
            errors.append(f"strongest_objection is required for {decision}")
        if decision == "revise_frontier" and not _string_list(
            result.get("repair_instructions")
        ):
            errors.append("revise_frontier requires repair_instructions")
        if decision == "claim_resolved":
            counterexample = (
                result.get("counterexample_audit")
                if isinstance(result.get("counterexample_audit"), dict)
                else {}
            )
            if counterexample.get("outcome") != "counterexample_found":
                errors.append(
                    "claim_resolved requires counterexample_audit.outcome=counterexample_found"
                )

    if not (decision == "rollback" and target_stage == "mechanism") and target_ids:
        errors.append(
            "target_mechanism_ids must be empty unless rolling back to mechanism"
        )
    if decision != "needs_support" and support_requests:
        errors.append("support_requests must be empty unless decision is needs_support")
    if decision != "needs_split" and frontier_splits:
        errors.append("frontier_splits must be empty unless decision is needs_split")
    if stage == "mechanism_coverage":
        requirement_diff = (
            result.get("requirement_diff")
            if isinstance(result.get("requirement_diff"), dict)
            else {}
        )
        diff_missing = requirement_diff.get("missing", [])
        if decision == "sufficient" and diff_missing:
            errors.append("requirement_diff.missing must be empty for sufficient")
        if decision == "needs_support" and not diff_missing:
            errors.append("requirement_diff.missing must be nonempty for needs_support")
    return _unique_errors(errors)


def _audit_schema_errors(
    result: dict[str, Any],
    stage: str,
    *,
    strict_joint_mechanism_audits: bool = True,
    semi_open_packaging_only: bool = False,
) -> list[str]:
    errors: list[str] = []
    schemas = _AUDIT_SCHEMAS.get(stage, {})
    if stage == "joint_mechanism" and not strict_joint_mechanism_audits:
        schemas = {
            field: schema
            for field, schema in schemas.items()
            if field
            in {"correctness_audit", "counterexample_audit", "interface_audit"}
        }
    if stage == "semi_open_problem" and semi_open_packaging_only:
        schemas = {
            field: schema
            for field, schema in schemas.items()
            if field
            in {
                "assumption_smuggling_audit",
                "definition_closure_audit",
                "composition_fidelity_audit",
                "target_duality_audit",
                "counterexample_audit",
                "provenance_audit",
            }
        }
    for field, (outcomes, required_fields) in schemas.items():
        audit = result.get(field)
        if not isinstance(audit, dict):
            errors.append(f"{field} must be an object")
            continue
        if str(audit.get("outcome", "")).strip() not in outcomes:
            errors.append(f"{field}.outcome is invalid")
        for child_field, expected_type in required_fields.items():
            if not isinstance(audit.get(child_field), expected_type):
                errors.append(
                    f"{field}.{child_field} must be a {expected_type.__name__}"
                )
            elif (
                expected_type is str
                and child_field != "first_failed_step"
                and not audit[child_field].strip()
            ):
                errors.append(f"{field}.{child_field} must be nonempty")
    if stage == "mechanism_coverage":
        requirement_diff = result.get("requirement_diff")
        if not isinstance(requirement_diff, dict):
            errors.append("requirement_diff must be an object")
        else:
            for field in (
                "target_required",
                "mechanism_input_required",
                "provided_in_order",
                "missing",
            ):
                if not isinstance(requirement_diff.get(field), list):
                    errors.append(f"requirement_diff.{field} must be an array")
                else:
                    errors.extend(
                        _capability_records_errors(
                            requirement_diff[field],
                            path=f"requirement_diff.{field}",
                        )
                    )
    if stage == "semi_open_problem":
        counterexample = (
            result.get("counterexample_audit")
            if isinstance(result.get("counterexample_audit"), dict)
            else {}
        )
        if str(counterexample.get("failure_attribution", "")).strip() not in {
            "packaging",
            "coverage",
            "mechanism",
            "raw_seed",
            "none",
        }:
            errors.append("counterexample_audit.failure_attribution is invalid")
    return errors


_GENERIC_AUDIT_MARKERS = {
    "checked",
    "ok",
    "valid",
    "passed",
    "pass",
    "none",
}


def _audit_evidence_errors(
    result: dict[str, Any],
    stage: str,
    *,
    decision: str,
    strict_joint_mechanism_audits: bool = True,
    semi_open_packaging_only: bool = False,
) -> list[str]:
    """Reject placeholder audit evidence without turning audits into scores.

    The contract gate validates shape and lineage; this check only ensures that
    a promotion audit names an actual object, calculation, or record.  It is
    intentionally content-agnostic so the mathematical critic remains
    responsible for correctness, value, and difficulty.
    """
    if decision not in {"promote", "sufficient"}:
        return []
    errors: list[str] = []
    required_arrays = _PROMOTION_NONEMPTY_AUDIT_ARRAYS.get(stage, set())
    if stage == "joint_mechanism" and not strict_joint_mechanism_audits:
        required_arrays = {
            item
            for item in required_arrays
            if item[0] in {"counterexample_audit", "interface_audit"}
        }
    if stage == "semi_open_problem" and semi_open_packaging_only:
        required_arrays = {
            item
            for item in required_arrays
            if item[0]
            in {
                "definition_closure_audit",
                "composition_fidelity_audit",
                "provenance_audit",
            }
        }
    for audit_field, child_field in required_arrays:
        audit = result.get(audit_field)
        if not isinstance(audit, dict):
            continue
        value = audit.get(child_field)
        if not isinstance(value, list) or not value:
            continue  # shape errors are reported by _audit_schema_errors
        for index, item in enumerate(value):
            if isinstance(item, str):
                text = item.strip().lower()
                if not text or text in _GENERIC_AUDIT_MARKERS:
                    errors.append(
                        f"{audit_field}.{child_field}[{index}] must name a concrete "
                        "record, object, edge, or calculation"
                    )
            elif isinstance(item, dict):
                identity = (
                    item.get("id")
                    or item.get("record_id")
                    or item.get("capability_id")
                    or item.get("signature_hash")
                    or item.get("edge_id")
                    or item.get("name")
                    or item.get("reviewed_object")
                    or item.get("output_id")
                    or item.get("claim")
                    or item.get("check")
                    or item.get("quantity")
                    or item.get("statement")
                    or item.get("calculation")
                    or item.get("instance")
                )
                if not isinstance(identity, str) or not identity.strip():
                    errors.append(
                        f"{audit_field}.{child_field}[{index}] must identify the "
                        "reviewed object or calculation"
                    )
            else:
                errors.append(
                    f"{audit_field}.{child_field}[{index}] must be a string or object"
                )
    return errors


def _capability_records_errors(
    capabilities: list[Any],
    *,
    path: str,
    expected_kind: str | None = None,
) -> list[str]:
    errors: list[str] = []
    for index, capability in enumerate(capabilities):
        item_path = f"{path}[{index}]"
        if not isinstance(capability, dict):
            errors.append(f"{item_path} must be an object")
            continue
        for field in ("id", "statement", "kind", "signature_hash"):
            if not isinstance(capability.get(field), str) or not capability[field].strip():
                errors.append(f"{item_path}.{field} is required")
        if expected_kind and capability.get("kind") != expected_kind:
            errors.append(f"{item_path}.kind must be {expected_kind!r}")
        elif capability.get("kind") not in {
            "primitive",
            "mechanism_output",
            "unresolved_core",
        }:
            errors.append(f"{item_path}.kind is invalid")
        provenance_refs = capability.get("provenance_refs")
        if (
            not isinstance(provenance_refs, list)
            or not provenance_refs
            or any(
                not isinstance(item, str) or not item.strip()
                for item in provenance_refs
            )
        ):
            errors.append(f"{item_path}.provenance_refs must be nonempty strings")
        if (
            isinstance(capability.get("signature_hash"), str)
            and capability["signature_hash"].strip()
            and capability["signature_hash"] != capability_signature_hash(capability)
        ):
            errors.append(f"{item_path}.signature_hash does not match its semantics")
    return errors


def _support_request_diff_alignment_errors(
    request: dict[str, Any],
    result: dict[str, Any],
) -> list[str]:
    requirement_diff = (
        result.get("requirement_diff")
        if isinstance(result.get("requirement_diff"), dict)
        else {}
    )
    missing_signatures = {
        _capability_signature(item)
        for item in requirement_diff.get("missing", [])
        if isinstance(item, dict)
    }
    outputs = [
        item for item in request.get("expected_outputs", []) if isinstance(item, dict)
    ]
    if not missing_signatures:
        return ["needs_support requires a nonempty requirement_diff.missing list"]
    if any(_capability_signature(output) not in missing_signatures for output in outputs):
        return [
            "support request expected output must match requirement_diff.missing by signature"
        ]
    return []


def _support_gap_context(
    bundle: dict[str, Any], gap: dict[str, Any]
) -> tuple[str, str]:
    """Classify a missing capability and identify its exact insertion boundary."""
    gap_signature = str(gap.get("signature_hash", ""))
    available: set[str] = set()
    steps = [item for item in bundle.get("composition_steps", []) if isinstance(item, dict)]
    for step in steps:
        mechanism_id = str(step.get("mechanism_id", ""))
        consumes = {
            str(item.get("signature_hash", ""))
            for item in step.get("consumes", [])
            if isinstance(item, dict) and item.get("kind") != "primitive"
        }
        if gap_signature in consumes and gap_signature not in available:
            return "mechanism_input", f"before:{mechanism_id}"
        available.update(
            str(item.get("signature_hash", ""))
            for item in step.get("produces", [])
            if isinstance(item, dict) and item.get("signature_hash")
        )
    last_step_id = str(steps[-1].get("mechanism_id", "")) if steps else ""
    return "target_requirement", f"after:{last_step_id}"


def _available_support_inputs(
    bundle: dict[str, Any],
    *,
    target_capability_contract: dict[str, Any] | None,
    position: str,
) -> list[dict[str, Any]]:
    """Return only capabilities available at one composition boundary."""
    boundary, _, mechanism_id = position.partition(":")
    available: dict[str, dict[str, Any]] = {}
    if target_capability_contract is not None:
        contract_id = str(target_capability_contract.get("id", ""))
        revision = int(target_capability_contract.get("revision", 0) or 0)
        contract_ref = (
            f"target_capability_contract:{contract_id}@revision:{revision}"
            if contract_id and revision > 0
            else ""
        )
        for capability in target_capability_contract.get("primitive_capabilities", []):
            if not isinstance(capability, dict):
                continue
            item = dict(capability)
            if contract_ref:
                item["provenance_refs"] = [contract_ref]
            signature = str(item.get("signature_hash", ""))
            if signature:
                available[signature] = item
    for step in bundle.get("composition_steps", []):
        if not isinstance(step, dict):
            continue
        step_id = str(step.get("mechanism_id", ""))
        if boundary == "before" and step_id == mechanism_id:
            break
        for capability in step.get("produces", []):
            if not isinstance(capability, dict):
                continue
            signature = str(capability.get("signature_hash", ""))
            if signature:
                available[signature] = dict(capability)
        if boundary == "after" and step_id == mechanism_id:
            break
    return list(available.values())


def _call_critic(
    stage: str,
    *,
    record: dict[str, Any],
    source_pack_file: str | pathlib.Path,
    artifact_files: dict[str, Any],
    memory_files: dict[str, Any] | None,
    extra: dict[str, Any],
    schema_context: dict[str, Any] | None = None,
    profile: str = "",
    strict_joint_mechanism_audits: bool = True,
    semi_open_packaging_only: bool = False,
    response_file: str | pathlib.Path | None = None,
) -> dict[str, Any]:
    role = _ROLES[stage]
    prompt = load_role_prompt(role)
    normalized_memory = {
        str(key): _absolute(value)
        for key, value in (memory_files or {}).items()
        if value
    }
    base_payload = {
        "stage": stage,
        "record_id": str(record.get("id", "")),
        "input_revision_hash": _input_revision_hash(stage, record),
        **extra,
        "source_pack_file": _absolute(source_pack_file),
        "artifact_files": {str(key): _absolute(value) for key, value in artifact_files.items() if value},
        "skill_reference_files": skill_paths_for(role, stage=stage),
        "memory_files": normalized_memory,
        "memory_prompt_files": memory_prompt_paths() if normalized_memory else {},
    }
    last_errors: list[str] = []
    for attempt in range(1, _MAX_FORMAT_RETRIES + 2):
        attempt_response_file = format_attempt_response_file(response_file, attempt)
        payload = {**base_payload, "attempt": attempt}
        if last_errors:
            payload["format_retry"] = {
                "attempt": attempt,
                "schema_errors": last_errors,
                "instruction": (
                    "The previous response did not match the stage decision schema. "
                    "Keep the mathematical judgment fixed and return exactly one corrected JSON object."
                ),
            }
        result = recorded_response(attempt_response_file)
        if result is None:
            try:
                result = call_llm(
                    prompt,
                    payload,
                    system_prompt=(
                        f"You are Multi-Mechanism Pipeline Critic for stage {stage}. "
                        "Return valid JSON only."
                    ),
                    role_key=role if attempt == 1 else "format_repair",
                    profile=profile if attempt == 1 else "",
                )
            except (LLMCallError, CodexCallCancelled):
                raise
            except Exception as exc:
                last_errors = [
                    f"LLM call did not return parseable JSON: {type(exc).__name__}: {exc}"
                ]
                continue
            record_response(attempt_response_file, result)
        if result is not None:
            result = _canonicalize_critic_transport_fields(
                result,
                stage=stage,
                expected_attempt=attempt,
            )
            context = schema_context or {}
            last_errors = decision_schema_errors(
                result,
                stage,
                record,
                seed=context.get("seed"),
                bundle=context.get("bundle"),
                mechanisms=context.get("mechanisms"),
                target_capability_contract=context.get("target_capability_contract"),
                frontier_item=context.get("frontier_item"),
                expected_attempt=attempt,
                strict_joint_mechanism_audits=strict_joint_mechanism_audits,
                semi_open_packaging_only=semi_open_packaging_only,
            )
            if not last_errors:
                return result
    return _invalid_output_decision(
        record,
        stage,
        last_errors,
        attempt=_MAX_FORMAT_RETRIES + 1,
    )


def _canonicalize_critic_transport_fields(
    result: Any,
    *,
    stage: str,
    expected_attempt: int,
) -> Any:
    """Normalize critic transport metadata without changing its judgment.

    The response journal retains the raw model output.  This normalization is
    applied deterministically before schema validation, so harmless JSON-shape
    variation cannot discard an otherwise valid mathematical review.
    """
    if not isinstance(result, dict):
        return result
    normalized = copy.deepcopy(result)

    # The attempt number identifies the format-repair exchange, not any
    # mathematical revision.  Bind it to the request instead of trusting the
    # model to echo it.
    normalized["attempt"] = max(1, int(expected_attempt))

    for field in ("repair_instructions", "warnings_to_carry"):
        value = normalized.get(field)
        if not isinstance(value, list):
            continue
        entries: list[Any] = []
        for item in value:
            if isinstance(item, str):
                if item.strip():
                    entries.append(item.strip())
                continue
            if not isinstance(item, dict):
                entries.append(item)
                continue
            message = next(
                (
                    str(item.get(key, "")).strip()
                    for key in (
                        "warning",
                        "instruction",
                        "finding",
                        "message",
                        "reason",
                        "text",
                    )
                    if str(item.get(key, "")).strip()
                ),
                "",
            )
            if message:
                kind = str(item.get("kind", "")).strip()
                entries.append(f"{kind}: {message}" if kind else message)
            else:
                entries.append(item)
        normalized[field] = entries

    # Promotion has no routing or preservation action.  Ignore stale IDs in
    # these advisory fields rather than turning a successful audit into a
    # contract rejection.
    decision = str(normalized.get("decision", "")).strip()
    if decision in {"promote", "sufficient"}:
        normalized["target_stage"] = ""
        normalized["target_mechanism_ids"] = []
        normalized["preserve_mechanism_ids"] = []
    return normalized


def _decision(
    decision: str,
    stage: str,
    record: dict[str, Any],
    *,
    repair_instructions: list[str] | None = None,
    strongest_objection: str = "",
    promote_rationale: str = "",
    attempt: int = 1,
) -> dict[str, Any]:
    return {
        "decision": decision,
        "stage": stage,
        "record_id": str(record.get("id", "")),
        "input_revision_hash": _input_revision_hash(stage, record),
        "attempt": attempt,
        "target_stage": "",
        "target_mechanism_ids": [],
        "preserve_mechanism_ids": [],
        "repair_instructions": repair_instructions or [],
        "blocking_findings": [],
        "warnings_to_carry": [],
        "promote_rationale": promote_rationale,
        "decision_reason": promote_rationale or strongest_objection or f"Critic selected {decision}.",
        "strongest_objection": strongest_objection,
        "support_requests": [],
        "missing_capabilities": [],
    }


def _invalid_output_decision(
    record: dict[str, Any],
    stage: str,
    errors: list[str],
    *,
    attempt: int,
) -> dict[str, Any]:
    detail = _unique_errors(errors) or ["critic response did not match the decision schema"]
    decision = _decision(
        "repair_plan" if stage == "mechanism_coverage" else "repair",
        stage,
        record,
        repair_instructions=[
            "Re-run the critic with the required stage-specific JSON decision schema."
        ],
        strongest_objection="The critic did not return a valid, revision-bound decision.",
        attempt=attempt,
    )
    decision["decision_reason"] = (
        "Critic output schema mismatch after format retries: " + "; ".join(detail)
    )
    decision["blocking_findings"] = [
        {
            "kind": "critic_output_schema",
            "finding": error,
            "minimal_repair": "Return exactly one JSON object matching the stage schema.",
        }
        for error in detail
    ]
    decision["format_error"] = True
    decision["schema_errors"] = detail
    decision["_internal_fail_closed"] = True
    return decision


def _pre_freeze_bundle_errors(
    bundle: dict[str, Any],
    mechanisms: list[dict[str, Any]],
    *,
    target_capability_contract: dict[str, Any] | None,
    frontier_item: dict[str, Any] | None = None,
) -> list[str]:
    candidate_as_frozen = {**bundle, "status": "frozen"}
    return bundle_contract_errors(
        candidate_as_frozen,
        mechanisms,
        require_closed=True,
        target_capability_contract=target_capability_contract,
        frontier_item=frontier_item,
    )


def _support_request_alignment_errors(
    request: dict[str, Any],
    bundle: dict[str, Any],
) -> list[str]:
    coverage = (
        bundle.get("coverage_assessment")
        if isinstance(bundle.get("coverage_assessment"), dict)
        else {}
    )
    missing = [
        item
        for item in coverage.get("missing_capabilities", [])
        if isinstance(item, dict)
    ]
    if not missing:
        return ["support request is invalid because the bundle has no missing capabilities"]
    missing_signatures = {_capability_signature(item) for item in missing}
    outputs = [
        item for item in request.get("expected_outputs", []) if isinstance(item, dict)
    ]
    errors: list[str] = []
    for output in outputs:
        if _capability_signature(output) not in missing_signatures:
            errors.append(
                "support_request.expected_outputs must match a bundle missing capability signature"
            )
    matching_gaps = [
        item
        for item in missing
        if str(item.get("id", "")) == str(request.get("capability_id", ""))
    ]
    if not matching_gaps:
        errors.append("support_request.capability_id must name a bundle missing capability")
    elif outputs and not any(
        _capability_signature(output) == _capability_signature(gap)
        for output in outputs
        for gap in matching_gaps
    ):
        errors.append(
            "support_request capability_id and expected output must identify the same missing signature"
        )
    return _unique_errors(errors)


def _capability_signature(capability: dict[str, Any]) -> tuple[str, ...]:
    signature_hash = str(capability.get("signature_hash", "")).strip()
    if signature_hash:
        return ("signature_hash", signature_hash)
    return (
        "fields",
        str(capability.get("id", "")).strip(),
        str(capability.get("statement", "")).strip(),
        str(capability.get("kind", "")).strip(),
    )


def _input_revision_hash(stage: str, record: dict[str, Any]) -> str:
    for field in (*_REVISION_HASH_FIELDS_BY_STAGE.get(stage, ()), "semantic_hash"):
        value = str(record.get(field, "")).strip()
        if value:
            return value
    return ""


def _valid_mechanism_ids(
    bundle: dict[str, Any] | None,
    mechanisms: list[dict[str, Any]] | None,
) -> set[str]:
    selected = {
        str(item)
        for item in (bundle or {}).get("source_mechanism_ids", [])
        if str(item).strip()
    }
    if selected:
        return selected
    return {
        str(item.get("id", ""))
        for item in (mechanisms or [])
        if isinstance(item, dict) and str(item.get("id", "")).strip()
    }


def _target_stage(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _unique_errors(errors: list[str]) -> list[str]:
    return list(dict.fromkeys(str(error) for error in errors if str(error).strip()))


def _absolute(value: Any) -> str:
    return str(pathlib.Path(str(value)).resolve())


def _string_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    return [str(value)] if value not in (None, "") and str(value).strip() else []
