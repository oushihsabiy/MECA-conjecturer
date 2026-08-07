"""Strict contracts for coverage and semi-open theoremization."""

from __future__ import annotations

import copy
import hashlib
import json
import pathlib
import re
from typing import Any

from conjecturer.pipeline.contract_hashing import (
    artifact_trust_hash as artifact_trust_hash,
)
from conjecturer.pipeline.contract_hashing import (
    canonical_hash,
    canonical_runtime_hash,
    prover_probe_input_revision_hash,
)

MECHANISM_SCHEMA_VERSION = "mechanism/v6"
MECHANISM_BUNDLE_SCHEMA_VERSION = "mechanism_bundle/v6"
SEMI_OPEN_SCHEMA_VERSION = "semi_open_problem/v9"
PROVER_VIEW_SCHEMA_VERSION = "prover_view/v2"
PROVER_PROBE_SCHEMA_VERSION = "prover_probe/v2"
PROMOTION_RECEIPT_SCHEMA_VERSION = "promotion_receipt/v2"
MULTI_MECHANISM_SCHEMA_VERSION = "mechanism_first_pipeline/v5"
TARGET_CAPABILITY_CONTRACT_SCHEMA_VERSION = "target_capability_contract/v4"
FRONTIER_ITEM_SCHEMA_VERSION = "research_frontier_item/v2"
FRONTIER_RESULT_SCHEMA_VERSION = "frontier_result/v1"

MECHANISM_TYPES = {
    "core_inequality",
    "descent_principle",
    "domination_principle",
    "decomposition_rule",
    "localization_certificate",
    "comparison_certificate",
    "proof_mechanism",
}
MECHANISM_ROLES = {"primary", "support"}
CAPABILITY_KINDS = {"primitive", "mechanism_output", "unresolved_core"}
EPISTEMIC_STATUSES = {"primitive", "established", "candidate", "open_obligation"}
QUANTIFIER_KINDS = {"forall", "exists", "unique", "for_all", "there_exists"}
FORMAL_VARIABLE_ROLES = {"object", "parameter", "index", "function", "witness", "unknown"}
OPEN_OBLIGATION_TYPES = {"proof", "refutation", "compatibility", "projection", "definition"}
OPEN_OBLIGATION_STATUSES = {"open", "resolved", "blocked"}
REFUTATION_MODES = {
    "negated_predicate_witness",
    "counterexample_witness",
    "boundary_witness",
}
COVERAGE_DECISIONS = {
    "substantive_partial",
    "insufficient_support",
    "full_coverage",
    "needs_split",
    "locally_uncovered",
    "coverage_failed",
}
BUNDLE_STATUSES = {"candidate", "frozen", "invalidated", "rejected"}
REQUEST_STATUSES = {"pending", "fulfilled", "exhausted", "cancelled"}
SUPPORT_GAP_TYPES = {"target_requirement", "mechanism_input"}
FRONTIER_ITEM_STATUSES = {"candidate", "frozen", "invalidated", "rejected"}
FRONTIER_RUNTIME_STATUSES = {
    "ready",
    "blocked",
    "mechanism_search",
    "locally_covered",
    "task_emitted",
    "exhausted",
    "invalidated",
}
FRONTIER_RESULT_OUTCOMES = {"proved", "refuted", "inconclusive"}
_LEGACY_SEMI_OPEN_FIELDS = {
    "formal_setup",
    "formal_target",
    "mechanism_trace",
    "branch_surface",
    "scope_limits",
}
_LEGACY_MECHANISM_FIELDS = {
    "refined_conjecture_statement",
    "mechanism_core",
    "validation",
}


def build_prover_view(record: Any, *, mode: str) -> dict[str, Any]:
    """Build the exact mode-specific input visible to a prover probe.

    Blind and refutation probes intentionally receive no lineage, evidence,
    composition, difficulty, or mechanism material.  The assisted view may
    expose the frozen route, but remains a projection of the candidate rather
    than an untracked collection of runtime files.
    """
    if not isinstance(record, dict):
        raise ValueError("prover view source must be an object")
    normalized_mode = str(mode).strip().lower()
    if normalized_mode not in {"blind", "refute", "assisted"}:
        raise ValueError(f"unsupported prover view mode {mode!r}")

    theoremization = record.get("theoremization")
    theoremization = theoremization if isinstance(theoremization, dict) else {}
    formal_problem = {
        "id": str(record.get("id", "")),
        "title": str(record.get("title", "")),
        "problem_type": str(record.get("problem_type", "")),
        "formal_context": copy.deepcopy(record.get("formal_context", {})),
        "theoremization": {
            "defined_objects": copy.deepcopy(
                theoremization.get("defined_objects", [])
            ),
            "assumptions": copy.deepcopy(theoremization.get("assumptions", [])),
        },
        "scope_and_assumptions": copy.deepcopy(
            record.get("scope_and_assumptions", {})
        ),
    }
    if normalized_mode == "blind":
        formal_problem["theoremization"]["target_question"] = str(
            theoremization.get("target_question", "")
        )
        formal_problem["positive_target"] = copy.deepcopy(
            record.get("positive_target", {})
        )
        formal_problem["refutation_target"] = copy.deepcopy(
            record.get("refutation_target", {})
        )
    elif normalized_mode == "refute":
        formal_problem["refutation_target"] = copy.deepcopy(
            record.get("refutation_target", {})
        )
    else:
        formal_problem.update(
            {
                "theoremization": copy.deepcopy(theoremization),
                "positive_target": copy.deepcopy(record.get("positive_target", {})),
                "refutation_target": copy.deepcopy(
                    record.get("refutation_target", {})
                ),
                "composition": copy.deepcopy(record.get("composition", {})),
                "target_reduction": copy.deepcopy(
                    record.get("target_reduction", {})
                ),
                "open_obligations": copy.deepcopy(
                    record.get("open_obligations", [])
                ),
                "value_contract": copy.deepcopy(record.get("value_contract", {})),
                "difficulty_contract": copy.deepcopy(
                    record.get("difficulty_contract", {})
                ),
                "global_impact_path": copy.deepcopy(
                    record.get("global_impact_path", {})
                ),
                "outcome_effects": copy.deepcopy(record.get("outcome_effects", {})),
                "mechanism_bundle_reference": copy.deepcopy(
                    record.get("mechanism_bundle_reference", {})
                ),
                "supporting_joint_mechanisms": copy.deepcopy(
                    record.get("supporting_joint_mechanisms", [])
                ),
                "validation_checks": copy.deepcopy(
                    record.get("validation_checks", {})
                ),
            }
        )

    return {
        "schema_version": PROVER_VIEW_SCHEMA_VERSION,
        "record_id": str(record.get("id", "")),
        "mode": normalized_mode,
        "input_revision_hash": prover_probe_input_revision_hash(record),
        "problem": _strip_prover_view_metadata(
            formal_problem,
            include_guidance=normalized_mode == "assisted",
        ),
    }


def prover_view_revision_hash(record: Any, *, mode: str) -> str:
    """Return the runtime-exact hash bound into a prover-probe receipt."""
    try:
        return canonical_runtime_hash(build_prover_view(record, mode=mode))
    except ValueError:
        return ""


def prover_probe_view_receipts(record: Any) -> dict[str, dict[str, str]]:
    """Return the complete v2 mode/view binding for a candidate."""
    return {
        mode: {
            "schema_version": PROVER_VIEW_SCHEMA_VERSION,
            "mode": mode,
            "validation_mode": str(record.get("validation_mode", ""))
            if isinstance(record, dict)
            else "",
            "view_hash": prover_view_revision_hash(record, mode=mode),
        }
        for mode in ("blind", "refute", "assisted")
    }


def prover_probe_flag(value: Any) -> bool:
    """Parse a persisted probe boolean without treating ``"false"`` as true."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y", "on"}
    return False


def _strip_prover_view_metadata(
    value: Any, *, include_guidance: bool = False
) -> Any:
    """Remove operational lineage and, for isolated modes, route guidance."""
    always_forbidden = {
        "provenance_refs",
        "record_file",
        "raw_seed_reference",
        "frontier_item_reference",
        "target_capability_contract_reference",
        "mechanism_record_references",
        "evidence_ledger",
        "audit_trace",
        "metadata",
        "prover_probe",
        "validation_mode",
        "acceptance_state",
    }
    isolated_forbidden = {
        "source_mechanism_ids",
        "primary_mechanism_id",
        "supporting_mechanism_ids",
        "proof_object",
        "key_move",
        "mechanism",
        "mechanism_hint",
        "mechanism_interfaces",
        "composition_chain",
        "supporting_joint_mechanisms",
        "validation_checks",
    }
    forbidden = always_forbidden | (set() if include_guidance else isolated_forbidden)
    if isinstance(value, dict):
        return {
            str(key): _strip_prover_view_metadata(
                item, include_guidance=include_guidance
            )
            for key, item in value.items()
            if key not in forbidden
        }
    if isinstance(value, list):
        return [
            _strip_prover_view_metadata(item, include_guidance=include_guidance)
            for item in value
        ]
    return copy.deepcopy(value)


def prover_probe_hard_gate_errors(
    value: Any,
    *,
    difficulty_contract: dict[str, Any] | None = None,
    open_obligations: Any = None,
) -> list[str]:
    """Recheck the mathematical-readiness conditions for a probe receipt.

    This helper is shared by the runtime probe and the persisted-record
    validator.  It deliberately checks only receipt-level evidence; it does
    not claim to independently prove the underlying mathematics.
    """
    if not isinstance(value, dict):
        return ["prover probe result must be an object"]
    attempts = value.get("attempts")
    if not isinstance(attempts, list):
        return ["prover probe attempts must be an array"]
    protocol = str(value.get("protocol") or "legacy")
    difficult_open_policy = str(value.get("gate_policy", "")) in {
        "difficult_open_problem/v1",
        "difficult_open_problem/v2",
    }
    defaults = (
        {"blind": 1, "refute": 1, "assisted": 0}
        if protocol == "lean"
        else {"blind": 2, "refute": 2, "assisted": 1}
    )
    requested = value.get("requested_counts")
    requested_is_missing = not isinstance(requested, dict)
    if not isinstance(requested, dict):
        requested = defaults
    failures: list[str] = []
    for index, item in enumerate(attempts):
        if not isinstance(item, dict):
            failures.append(f"prover probe attempts[{index}] must be an object")
            continue
        mode = str(item.get("mode", "")).strip().lower()
        if mode not in defaults:
            failures.append(f"prover probe attempts[{index}].mode is invalid")
    if requested_is_missing:
        failures.append("prover probe requested_counts must be an object")
    if isinstance(requested, dict):
        unknown_requested = set(requested) - set(defaults)
        if unknown_requested:
            failures.append(
                "prover probe requested_counts contains unknown mode(s): "
                + ", ".join(sorted(str(item) for item in unknown_requested))
            )
    by_mode: dict[str, list[dict[str, Any]]] = {
        mode: [
            item
            for item in attempts
            if isinstance(item, dict)
            and str(item.get("mode", "")).strip().lower() == mode
        ]
        for mode in defaults
    }
    parsed_counts: dict[str, int] = {}
    for mode, default in defaults.items():
        try:
            raw_expected = requested.get(mode, default)
            if isinstance(raw_expected, bool):
                raise ValueError("boolean is not a probe count")
            expected = max(0, int(raw_expected or 0))
        except (TypeError, ValueError):
            expected = default
            failures.append(
                f"prover probe requested_counts.{mode} must be a nonnegative integer"
            )
        parsed_counts[mode] = expected
        if expected < default:
            failures.append(
                f"prover probe requires at least {default} {mode} attempt(s)"
            )
        if len(by_mode[mode]) != expected:
            failures.append(
                f"prover probe requires exactly {expected} {mode} attempt(s)"
            )
        for item in by_mode[mode]:
            if item.get("outcome") == "invalid":
                failures.append(
                    f"{mode} prover probe {item.get('index', '?')} is invalid: "
                    f"{item.get('reason', '')}"
                )

    blind = by_mode["blind"]
    for item in blind:
        if item.get("outcome") != "solved":
            continue
        raw_steps = item.get("nonroutine_steps", 1)
        try:
            if isinstance(raw_steps, bool):
                raise ValueError("boolean is not a step count")
            int(raw_steps or 0)
        except (TypeError, ValueError):
            failures.append("blind prover nonroutine_steps must be an integer")
        failures.append(
            "blind prover reported a complete solution; quarantine as a resolution candidate"
        )
    if not difficult_open_policy and blind and all(
        item.get("outcome") in {"no_first_step", "invalid"}
        or not str(item.get("first_step", "")).strip()
        for item in blind
    ):
        failures.append(
            "blind provers could not identify a first mathematical step; target is too hard or unclear"
        )

    for item in by_mode["refute"]:
        if item.get("outcome") != "counterexample_found":
            continue
        failures.append(
            "refute prover reported a counterexample; quarantine as a resolution candidate"
        )
        if not str(item.get("assumption_check", "")).strip():
            failures.append("refute prover counterexample lacks an assumption check")

    assisted = by_mode["assisted"]
    if not difficult_open_policy and assisted and not any(
        str(item.get("progress_certificate", "")).strip() for item in assisted
    ):
        failures.append(
            "assisted prover produced no independently checkable progress certificate"
        )

    if protocol == "lean":
        # Blind and refute probes intentionally cannot see internal obligation
        # IDs or mechanism-derived bottleneck labels.
        bottlenecks: set[str] = set()
    else:
        missing_bottleneck = any(
            not str(item.get("named_bottleneck", "")).strip()
            for item in attempts
            if isinstance(item, dict)
        )
        bottlenecks = {
            str(item.get("named_bottleneck", "")).strip()
            for item in attempts
            if isinstance(item, dict)
            and str(item.get("named_bottleneck", "")).strip()
        }
        if (
            not difficult_open_policy
            and (missing_bottleneck or len(bottlenecks) != 1)
        ):
            failures.append("prover probes must agree on exactly one named bottleneck")
    if not difficult_open_policy and not any(
        str(item.get("progress_certificate", "")).strip()
        or str(item.get("first_step", "")).strip()
        for item in attempts
        if isinstance(item, dict)
    ):
        failures.append("prover probes produced no verifiable progress signal")
    if isinstance(difficulty_contract, dict):
        expected_bottleneck = str(
            difficulty_contract.get("expected_bottleneck", "")
        ).strip()
        if (
            protocol != "lean"
            and expected_bottleneck
            and bottlenecks
            and expected_bottleneck not in bottlenecks
        ):
            failures.append(
                "prover probe bottleneck must match difficulty_contract.expected_bottleneck"
            )
        expected_certificate = str(
            difficulty_contract.get("smallest_progress_certificate", "")
        ).strip().lower()
        if expected_certificate and assisted:
            certificates = " ".join(
                str(item.get("progress_certificate", "")).strip().lower()
                for item in assisted
            )
            # Require the assisted receipt to refer to the declared certificate
            # or to a named open obligation, without enforcing prose equality.
            obligation_ids = {
                str(item.get("id", "")).strip().lower()
                for item in _as_list(open_obligations)
                if isinstance(item, dict)
            }
            if not any(token and token in certificates for token in (expected_certificate, *obligation_ids)):
                failures.append(
                    "assisted prover progress must address the declared smallest progress certificate or an open obligation"
                )
    return list(dict.fromkeys(failures))


def capability_signature_hash(capability: dict[str, Any]) -> str:
    """Hash the identity and mathematical meaning of one capability."""
    payload = {
        "id": _slug(capability.get("id")),
        "statement": str(capability.get("statement", "")).strip(),
        "kind": str(capability.get("kind", "")).strip(),
        "mathematical_type": str(capability.get("mathematical_type", "assertion")).strip(),
        "domain": str(capability.get("domain", "")).strip(),
        "quantifiers": _canonical_quantifiers(capability.get("quantifiers", [])),
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _canonical_quantifiers(value: Any) -> list[dict[str, str]]:
    """Return a deterministic, typed quantifier projection for hashing."""
    if not isinstance(value, list):
        return []
    out: list[dict[str, str]] = []
    for item in value:
        if isinstance(item, dict):
            kind = str(item.get("kind", item.get("quantifier", ""))).strip().lower()
            variable = _slug(item.get("variable") or item.get("id"))
            domain = str(item.get("domain", "")).strip()
        else:
            text = str(item).strip()
            parts = text.split(":", 1)
            kind = parts[0].strip().lower() if parts else ""
            variable = _slug(parts[1]) if len(parts) == 2 else ""
            domain = ""
        out.append({"kind": kind, "variable": variable, "domain": domain})
    return out


def _normalize_quantifiers(value: Any) -> list[dict[str, str]]:
    out = _canonical_quantifiers(value)
    return [item for item in out if item["kind"] or item["variable"] or item["domain"]]


def _optional_latex(item: dict[str, Any]) -> dict[str, str]:
    latex = item.get("latex")
    if isinstance(latex, str) and latex.strip():
        return {"latex": latex.strip()}
    return {}


def _normalize_typed_variables(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    out: list[dict[str, Any]] = []
    for index, raw in enumerate(value):
        item = dict(raw) if isinstance(raw, dict) else {"id": raw}
        identifier = _slug(item.get("id") or item.get("name") or f"var_{index + 1}")
        if not identifier:
            continue
        out.append(
            {
                "id": identifier,
                "role": str(item.get("role") or "object").strip().lower(),
                "sort": str(item.get("sort") or item.get("type") or "object").strip(),
                "domain": str(item.get("domain", "")).strip(),
                "description": str(item.get("description", "")).strip(),
                "quantifier": str(item.get("quantifier", "")).strip().lower(),
                "provenance_refs": _unique_strings(item.get("provenance_refs")),
                **_optional_latex(item),
            }
        )
    return out


def _normalize_typed_records(
    value: Any,
    *,
    text_field: str = "statement",
    default_type: str = "assertion",
) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    out: list[dict[str, Any]] = []
    for index, raw in enumerate(value):
        item = dict(raw) if isinstance(raw, dict) else {text_field: raw}
        identifier = _slug(item.get("id") or f"record_{index + 1}")
        statement = str(item.get(text_field) or item.get("formula") or "").strip()
        out.append(
            {
                "id": identifier,
                text_field: statement,
                "mathematical_type": str(
                    item.get("mathematical_type") or item.get("type") or default_type
                ).strip(),
                "domain": str(item.get("domain", "")).strip(),
                "quantifiers": _normalize_quantifiers(item.get("quantifiers", [])),
                "provenance_refs": _unique_strings(item.get("provenance_refs")),
                **_optional_latex(item),
            }
        )
    return out


def _normalize_formal_context(value: Any) -> dict[str, Any]:
    raw = dict(value) if isinstance(value, dict) else {}
    variables = _normalize_typed_variables(raw.get("variables", []))
    quantifiers = _normalize_quantifiers(raw.get("quantifiers", []))
    assumptions = _normalize_typed_records(raw.get("assumptions", []))
    definitions = _normalize_typed_records(raw.get("definitions", []), text_field="definition", default_type="definition")
    domains = _normalize_typed_records(raw.get("domains", []), text_field="statement", default_type="domain")
    return {
        "variables": variables,
        "domains": domains,
        "quantifiers": quantifiers,
        "definitions": definitions,
        "assumptions": assumptions,
    }


def normalize_formal_context(value: Any) -> dict[str, Any]:
    """Normalize a typed formal context for upstream joint-search contracts."""
    return _normalize_formal_context(value)


def formal_context_contract_errors(
    value: Any, *, path: str = "formal_context"
) -> list[str]:
    """Validate the shared typed-context shape without authorizing assumptions."""
    return _typed_context_errors(value, path=path)


def _normalize_open_obligations(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    out: list[dict[str, Any]] = []
    for index, raw in enumerate(value):
        item = dict(raw) if isinstance(raw, dict) else {"statement": raw}
        identifier = _slug(item.get("id") or f"obligation_{index + 1}")
        if not identifier:
            continue
        out.append(
            {
                "id": identifier,
                "type": str(item.get("type") or "proof").strip().lower(),
                "statement": str(item.get("statement") or item.get("formula") or "").strip(),
                "inputs": _capabilities(item.get("inputs", []), default_kind=""),
                "outputs": _capabilities(item.get("outputs", []), default_kind=""),
                "status": str(item.get("status") or "open").strip().lower(),
                "epistemic_status": str(item.get("epistemic_status") or "open_obligation").strip().lower(),
                "validation_conditions": _normalize_typed_records(item.get("validation_conditions", [])),
                "provenance_refs": _unique_strings(item.get("provenance_refs")),
            }
        )
    return out


def _normalize_target_reduction(
    value: Any,
) -> dict[str, Any]:
    raw = dict(value) if isinstance(value, dict) else {}
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    for index, raw_node in enumerate(raw.get("nodes", [])):
        item = dict(raw_node) if isinstance(raw_node, dict) else {"statement": raw_node}
        node_id = _slug(item.get("id") or f"node_{index + 1}")
        node_kind = str(item.get("kind") or item.get("epistemic_status") or "open_obligation").strip().lower()
        nodes.append(
            {
                "id": node_id,
                "kind": node_kind,
                "capability_id": (
                    ""
                    if node_kind == "target" and not item.get("capability_id")
                    else _slug(item.get("capability_id") or item.get("id"))
                ),
                "statement": str(item.get("statement") or "").strip(),
                "epistemic_status": str(item.get("epistemic_status") or ("primitive" if node_kind == "primitive" else "open_obligation")).strip().lower(),
                "provenance_refs": _unique_strings(item.get("provenance_refs")),
            }
        )
    for index, raw_edge in enumerate(raw.get("edges", [])):
        item = dict(raw_edge) if isinstance(raw_edge, dict) else {}
        edges.append(
            {
                "id": _slug(item.get("id") or f"edge_{index + 1}"),
                "premises": [_slug(entry) for entry in item.get("premises", []) if str(entry).strip()],
                "conclusion": _slug(item.get("conclusion", "")),
                "obligation": _slug(item.get("obligation") or item.get("open_obligation_id", "")),
                "statement": str(item.get("statement") or item.get("mathematical_obligation") or "").strip(),
                "provenance_refs": _unique_strings(item.get("provenance_refs")),
            }
        )
    return {"nodes": nodes, "edges": edges}


def _normalize_value_contract(value: Any) -> dict[str, Any]:
    raw = dict(value) if isinstance(value, dict) else {}
    return {
        "contribution_type": str(raw.get("contribution_type", "")).strip(),
        "closest_result_delta": str(raw.get("closest_result_delta", "")).strip(),
        "positive_outcome_value": str(raw.get("positive_outcome_value", "")).strip(),
        "negative_outcome_value": str(raw.get("negative_outcome_value", "")).strip(),
        "raw_seed_progress_measure": str(raw.get("raw_seed_progress_measure", "")).strip(),
        "degenerate_outcomes": _string_list(raw.get("degenerate_outcomes")),
        "source_evidence_refs": _unique_strings(raw.get("source_evidence_refs")),
    }


def _normalize_difficulty_contract(value: Any) -> dict[str, Any]:
    raw = dict(value) if isinstance(value, dict) else {}
    return {
        "target_band": str(raw.get("target_band", "")).strip(),
        "known_prerequisites": _string_list(raw.get("known_prerequisites")),
        "routine_step_budget": _nonnegative_int(raw.get("routine_step_budget"), 0),
        "nonroutine_obligation_count": _nonnegative_int(
            raw.get("nonroutine_obligation_count"), 0
        ),
        "expected_bottleneck": str(raw.get("expected_bottleneck", "")).strip(),
        "smallest_progress_certificate": str(
            raw.get("smallest_progress_certificate", "")
        ).strip(),
        "too_easy_signals": _string_list(raw.get("too_easy_signals")),
        "too_hard_signals": _string_list(raw.get("too_hard_signals")),
        "allowed_solver_resources": copy.deepcopy(raw.get("allowed_solver_resources", {})) if isinstance(raw.get("allowed_solver_resources"), dict) else {},
    }


def normalize_target_capability_contract(
    result: Any,
    *,
    seed: dict[str, Any],
    previous: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Normalize the immutable capability requirements derived from one raw seed."""
    raw = dict(result) if isinstance(result, dict) else {}
    seed_id = str(seed.get("id", ""))
    contract_id = str(
        (previous or {}).get("id")
        or raw.get("id")
        or f"target-capabilities::{seed_id or 'seed'}"
    )
    revision = int((previous or {}).get("revision", 0) or 0) + 1
    primitive_provenance = [f"raw_seed:{seed_id}"] if seed_id else []
    requirement_provenance = [
        f"target_capability_contract:{contract_id}@revision:{revision}"
    ]
    normalized_primitives = _capabilities(
        raw.get("primitive_capabilities", []),
        default_kind="primitive",
        default_provenance_refs=primitive_provenance,
    )
    requirements = _capabilities(
        raw.get("required_nonroutine_capabilities", []),
        default_kind="unresolved_core",
        default_provenance_refs=requirement_provenance,
    )
    for capability in normalized_primitives:
        capability["provenance_refs"] = list(primitive_provenance)
    for capability in requirements:
        capability["provenance_refs"] = list(requirement_provenance)
        capability["epistemic_status"] = "open_obligation"
    required_inputs = _capabilities(raw.get("required_inputs", []), default_kind="")
    out = {
        "id": contract_id,
        "schema_version": TARGET_CAPABILITY_CONTRACT_SCHEMA_VERSION,
        "raw_seed_reference": {
            "id": seed_id,
            "revision_hash": canonical_hash(seed),
        },
        "target_claim_shape": str(raw.get("target_claim_shape", "")).strip(),
        "target_claim": _normalize_typed_records(
            raw.get("target_claim"),
            default_type="predicate",
        )[:1],
        "formal_context": _normalize_formal_context(raw.get("formal_context")),
        "primitive_capabilities": normalized_primitives,
        "required_nonroutine_capabilities": requirements,
        "required_inputs": required_inputs,
        "target_reduction": _normalize_target_reduction(raw.get("target_reduction")),
        "open_obligations": _normalize_open_obligations(raw.get("open_obligations")),
        "epistemic_status": str(raw.get("epistemic_status") or "candidate").strip().lower(),
        "value_contract": _normalize_value_contract(raw.get("value_contract")),
        "difficulty_contract": _normalize_difficulty_contract(raw.get("difficulty_contract")),
        "evidence_ledger": _normalize_evidence(raw.get("evidence_ledger")),
        "status": "candidate",
        "metadata": {
            **(dict(raw.get("metadata", {})) if isinstance(raw.get("metadata"), dict) else {}),
            "generation_pipeline": "multi_mechanism_process",
            "schema_version": TARGET_CAPABILITY_CONTRACT_SCHEMA_VERSION,
        },
    }
    _stamp_revision(
        out,
        previous,
        "target_capability_contract_revision_hash",
    )
    return out


def target_capability_contract_errors(
    contract: dict[str, Any],
    *,
    seed: dict[str, Any] | None = None,
    require_frozen: bool = False,
) -> list[str]:
    """Return schema, lineage, capability, and semantic-hash failures."""
    errors: list[str] = []
    if contract.get("schema_version") != TARGET_CAPABILITY_CONTRACT_SCHEMA_VERSION:
        errors.append(
            "target_capability_contract.schema_version must be "
            f"{TARGET_CAPABILITY_CONTRACT_SCHEMA_VERSION}"
        )
    if not _has_value(contract.get("id")):
        errors.append("target_capability_contract.id is required")
    seed_ref = (
        contract.get("raw_seed_reference")
        if isinstance(contract.get("raw_seed_reference"), dict)
        else {}
    )
    if not _has_value(seed_ref.get("id")):
        errors.append("target_capability_contract.raw_seed_reference.id is required")
    if not _has_value(seed_ref.get("revision_hash")):
        errors.append(
            "target_capability_contract.raw_seed_reference.revision_hash is required"
        )
    if seed is not None:
        if str(seed_ref.get("id")) != str(seed.get("id", "")):
            errors.append("target capability contract references the wrong raw seed")
        if str(seed_ref.get("revision_hash", "")) != canonical_hash(seed):
            errors.append("target capability contract raw seed revision is stale")
    if not _has_value(contract.get("target_claim_shape")):
        errors.append("target_capability_contract.target_claim_shape is required")
    target_claim = contract.get("target_claim")
    if not isinstance(target_claim, list) or len(target_claim) != 1:
        errors.append("target_capability_contract.target_claim must contain exactly one typed predicate")
    else:
        errors.extend(
            _provenance_record_errors(
                target_claim,
                path="target_capability_contract.target_claim",
                text_field="statement",
            )
        )
        if str(target_claim[0].get("statement", "")).strip() != str(
            contract.get("target_claim_shape", "")
        ).strip():
            errors.append(
                "target_capability_contract.target_claim must match target_claim_shape"
            )
    if str(contract.get("epistemic_status", "")) not in EPISTEMIC_STATUSES:
        errors.append("target_capability_contract.epistemic_status is invalid")
    errors.extend(_typed_context_errors(contract.get("formal_context"), path="target_capability_contract.formal_context"))
    errors.extend(_target_reduction_errors(contract.get("target_reduction"), path="target_capability_contract.target_reduction"))
    errors.extend(
        _formal_context_assumption_errors(
            contract.get("formal_context"),
            contract.get("primitive_capabilities", []),
            path="target_capability_contract.formal_context",
        )
    )
    obligations = contract.get("open_obligations")
    if not isinstance(obligations, list):
        errors.append("target_capability_contract.open_obligations must be an array")
    elif len(obligations) > 12:
        errors.append("target_capability_contract.open_obligations may contain at most twelve obligations")
    else:
        if not obligations:
            errors.append(
                "target_capability_contract.open_obligations must contain at least one obligation"
            )
        errors.extend(_open_obligation_errors(obligations, path="target_capability_contract.open_obligations"))
    errors.extend(_value_contract_errors(contract.get("value_contract"), path="target_capability_contract.value_contract"))
    errors.extend(_difficulty_contract_errors(contract.get("difficulty_contract"), path="target_capability_contract.difficulty_contract"))
    if isinstance(obligations, list) and obligations and int(
        (contract.get("difficulty_contract") or {}).get(
            "nonroutine_obligation_count", 0
        )
        or 0
    ) != len(obligations):
        errors.append(
            "target_capability_contract.difficulty_contract.nonroutine_obligation_count "
            "must match open_obligations"
        )
    primitives = contract.get("primitive_capabilities", [])
    requirements = contract.get("required_nonroutine_capabilities", [])
    if not isinstance(primitives, list):
        errors.append("target_capability_contract.primitive_capabilities must be an array")
    if not requirements:
        errors.append(
            "target_capability_contract.required_nonroutine_capabilities is required"
        )
    errors.extend(
        _capability_contract_errors(
            primitives,
            path="target_capability_contract.primitive_capabilities",
            expected_kind="primitive",
        )
    )
    primitive_ref = f"raw_seed:{seed_ref.get('id', '')}"
    for index, capability in enumerate(primitives if isinstance(primitives, list) else []):
        if isinstance(capability, dict) and capability.get("provenance_refs") != [
            primitive_ref
        ]:
            errors.append(
                "target_capability_contract.primitive_capabilities"
                f"[{index}] has invalid raw-seed provenance"
            )
    errors.extend(
        _capability_contract_errors(
            requirements,
            path="target_capability_contract.required_nonroutine_capabilities",
            expected_kind="unresolved_core",
        )
    )
    errors.extend(
        _formal_context_authorization_errors(
            contract.get("formal_context"),
            primitive_capabilities=primitives,
            path="target_capability_contract.formal_context",
        )
    )
    errors.extend(
        _target_reduction_binding_errors(
            contract.get("target_reduction"),
            capabilities=[*primitives, *requirements],
            open_obligations=contract.get("open_obligations", []),
            target_statement=str(contract.get("target_claim_shape", "")),
            path="target_capability_contract.target_reduction",
        )
    )
    requirement_ref = _target_contract_provenance_ref(contract)
    for index, capability in enumerate(
        requirements if isinstance(requirements, list) else []
    ):
        if isinstance(capability, dict) and capability.get("provenance_refs") != [
            requirement_ref
        ]:
            errors.append(
                "target_capability_contract.required_nonroutine_capabilities"
                f"[{index}] has invalid contract provenance"
            )
    overlap = capability_ids(primitives) & capability_ids(requirements)
    if overlap:
        errors.append(
            "target capability primitive and nonroutine IDs overlap: "
            f"{sorted(overlap)!r}"
        )
    if not contract.get("evidence_ledger"):
        errors.append("target_capability_contract.evidence_ledger is required")
    errors.extend(
        _evidence_ledger_errors(
            contract.get("evidence_ledger"),
            path="target_capability_contract.evidence_ledger",
        )
    )
    status = str(contract.get("status", ""))
    if status not in BUNDLE_STATUSES:
        errors.append("target_capability_contract.status is invalid")
    if require_frozen and status != "frozen":
        errors.append("target capability contract must be frozen")
    errors.extend(
        _semantic_hash_errors(
            contract,
            "target_capability_contract_revision_hash",
            "target capability contract",
        )
    )
    return errors


def _require_target_capability_contract(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("target_capability_contract is required")
    return value


def frontier_item_reference(item: dict[str, Any] | None) -> dict[str, Any]:
    """Return immutable lineage for one local research frontier."""
    if not isinstance(item, dict):
        return {}
    return {
        "id": str(item.get("id", "")),
        "revision": int(item.get("revision", 0) or 0),
        "revision_hash": str(item.get("frontier_item_revision_hash", "")),
    }


def frontier_item_provenance_ref(item: dict[str, Any] | None) -> str:
    if not isinstance(item, dict):
        return ""
    return (
        f"research_frontier_item:{item.get('id', '')}@revision:"
        f"{int(item.get('revision', 0) or 0)}"
    )


def normalize_frontier_item(
    result: Any,
    *,
    seed: dict[str, Any],
    target_capability_contract: dict[str, Any],
    previous: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Normalize one immutable, locally coverable slice of a global target."""
    _require_target_capability_contract(target_capability_contract)
    raw = dict(result) if isinstance(result, dict) else {}
    seed_id = str(seed.get("id", ""))
    target_ref = _target_contract_reference(target_capability_contract)
    item_id = str(
        (previous or {}).get("id")
        or raw.get("id")
        or f"frontier::{target_capability_contract.get('id', seed_id)}::item"
    )
    depth = _nonnegative_int(raw.get("depth"), 0)
    target_capabilities = _capabilities(
        raw.get("local_target_capabilities", []), default_kind="mechanism_output"
    )
    prerequisites = _capabilities(
        raw.get("prerequisite_capabilities", []), default_kind=""
    )
    open_obligations = _normalize_open_obligations(raw.get("open_obligations"))
    difficulty = _normalize_difficulty_contract(raw.get("difficulty_contract"))
    if open_obligations:
        difficulty["nonroutine_obligation_count"] = len(open_obligations)
    activation_raw = (
        raw.get("activation_condition")
        if isinstance(raw.get("activation_condition"), dict)
        else {}
    )
    activation = {
        "all_of": _unique_strings(activation_raw.get("all_of")),
        "any_of": _unique_strings(activation_raw.get("any_of")),
        "none_of": _unique_strings(activation_raw.get("none_of")),
    }
    effects_raw = (
        raw.get("outcome_effects")
        if isinstance(raw.get("outcome_effects"), dict)
        else {}
    )
    proved_raw = effects_raw.get("proved") if isinstance(effects_raw.get("proved"), dict) else {}
    refuted_raw = effects_raw.get("refuted") if isinstance(effects_raw.get("refuted"), dict) else {}
    target_ids = [str(item.get("id", "")) for item in target_capabilities]
    outcome_effects = {
        "proved": {
            "establishes": _unique_strings(proved_raw.get("establishes") or target_ids),
            "refutes": _unique_strings(proved_raw.get("refutes")),
            "unlocks": _unique_strings(proved_raw.get("unlocks")),
        },
        "refuted": {
            "establishes": _unique_strings(refuted_raw.get("establishes")),
            "refutes": _unique_strings(refuted_raw.get("refutes") or target_ids),
            "unlocks": _unique_strings(refuted_raw.get("unlocks")),
        },
    }
    impact_raw = (
        raw.get("global_impact_path")
        if isinstance(raw.get("global_impact_path"), dict)
        else {}
    )
    out = {
        "id": item_id,
        "schema_version": FRONTIER_ITEM_SCHEMA_VERSION,
        "raw_seed_reference": {
            "id": seed_id,
            "revision_hash": canonical_hash(seed),
        },
        "target_capability_contract_reference": target_ref,
        "parent_frontier_item_ids": _unique_strings(raw.get("parent_frontier_item_ids")),
        "depth": depth,
        "priority": _positive_int(raw.get("priority"), 1),
        "title": str(raw.get("title", "")).strip(),
        "local_target_claim_shape": str(
            raw.get("local_target_claim_shape")
            or raw.get("target_claim_shape")
            or ""
        ).strip(),
        "local_target_capabilities": target_capabilities,
        "prerequisite_capabilities": prerequisites,
        "formal_context": _normalize_formal_context(
            raw.get("formal_context")
            if isinstance(raw.get("formal_context"), dict)
            else target_capability_contract.get("formal_context")
        ),
        "local_reduction": _normalize_target_reduction(
            raw.get("local_reduction") or raw.get("target_reduction")
        ),
        "open_obligations": open_obligations,
        "global_impact_path": {
            "target_node_id": str(impact_raw.get("target_node_id", "target")),
            "node_ids": _unique_strings(impact_raw.get("node_ids")),
            "edge_ids": _unique_strings(impact_raw.get("edge_ids")),
            "explanation": str(impact_raw.get("explanation", "")).strip(),
        },
        "activation_condition": activation,
        "outcome_effects": outcome_effects,
        "value_contract": _normalize_value_contract(raw.get("value_contract")),
        "difficulty_contract": difficulty,
        "evidence_ledger": _normalize_evidence(raw.get("evidence_ledger")),
        "status": "candidate",
        "metadata": {
            **(dict(raw.get("metadata", {})) if isinstance(raw.get("metadata"), dict) else {}),
            "generation_pipeline": "multi_mechanism_process",
            "schema_version": FRONTIER_ITEM_SCHEMA_VERSION,
        },
    }
    _stamp_revision(out, previous, "frontier_item_revision_hash")
    return out


def frontier_item_contract_errors(
    item: dict[str, Any],
    *,
    seed: dict[str, Any] | None,
    target_capability_contract: dict[str, Any] | None,
    require_frozen: bool = False,
    max_depth: int = 3,
) -> list[str]:
    """Validate one local frontier and its path back to the global target."""
    errors: list[str] = []
    if item.get("schema_version") != FRONTIER_ITEM_SCHEMA_VERSION:
        errors.append(f"frontier_item.schema_version must be {FRONTIER_ITEM_SCHEMA_VERSION}")
    if not _has_value(item.get("id")):
        errors.append("frontier_item.id is required")
    if item.get("status") not in FRONTIER_ITEM_STATUSES:
        errors.append("frontier_item.status is invalid")
    if require_frozen and item.get("status") != "frozen":
        errors.append("frontier item must be frozen")
    try:
        depth = int(item.get("depth", 0) or 0)
        if depth < 0 or depth > max(0, int(max_depth)):
            errors.append(f"frontier_item.depth must be between 0 and {max_depth}")
    except (TypeError, ValueError):
        errors.append("frontier_item.depth must be an integer")
    raw_ref = item.get("raw_seed_reference") if isinstance(item.get("raw_seed_reference"), dict) else {}
    if seed is not None:
        if str(raw_ref.get("id", "")) != str(seed.get("id", "")):
            errors.append("frontier item references the wrong raw seed")
        if str(raw_ref.get("revision_hash", "")) != canonical_hash(seed):
            errors.append("frontier item raw seed revision is stale")
    if not isinstance(target_capability_contract, dict):
        errors.append("frontier item target capability contract is required")
        primitives: list[dict[str, Any]] = []
    else:
        errors.extend(
            target_capability_contract_errors(
                target_capability_contract, seed=seed, require_frozen=True
            )
        )
        if item.get("target_capability_contract_reference") != _target_contract_reference(
            target_capability_contract
        ):
            errors.append("frontier item target capability contract reference is stale")
        primitives = _as_list(target_capability_contract.get("primitive_capabilities"))
    targets = item.get("local_target_capabilities", [])
    prerequisites = item.get("prerequisite_capabilities", [])
    if not isinstance(targets, list) or not targets:
        errors.append("frontier_item.local_target_capabilities is required")
    elif len(targets) > 2 and not bool((item.get("metadata") or {}).get("synthetic_global")):
        errors.append("frontier item may target at most two local capabilities")
    errors.extend(
        _capability_contract_errors(
            targets,
            path="frontier_item.local_target_capabilities",
            expected_kind="unresolved_core",
        )
    )
    errors.extend(
        _capability_contract_errors(
            prerequisites, path="frontier_item.prerequisite_capabilities"
        )
    )
    if not _has_value(item.get("local_target_claim_shape")):
        errors.append("frontier_item.local_target_claim_shape is required")
    errors.extend(_typed_context_errors(item.get("formal_context"), path="frontier_item.formal_context"))
    obligations = item.get("open_obligations", [])
    errors.extend(_open_obligation_errors(obligations, path="frontier_item.open_obligations"))
    if not obligations:
        errors.append("frontier_item.open_obligations must contain at least one obligation")
    elif len(obligations) > 2 and not bool((item.get("metadata") or {}).get("synthetic_global")):
        errors.append("frontier item may contain at most two nonroutine obligations")
    errors.extend(_value_contract_errors(item.get("value_contract"), path="frontier_item.value_contract"))
    errors.extend(
        _difficulty_contract_errors(
            item.get("difficulty_contract"), path="frontier_item.difficulty_contract"
        )
    )
    if obligations and int((item.get("difficulty_contract") or {}).get("nonroutine_obligation_count", 0) or 0) != len(obligations):
        errors.append("frontier item difficulty count must match open obligations")
    local_reduction = item.get("local_reduction")
    errors.extend(_target_reduction_errors(local_reduction, path="frontier_item.local_reduction"))
    errors.extend(
        _target_reduction_binding_errors(
            local_reduction,
            capabilities=[*primitives, *prerequisites, *_as_list(targets)],
            open_obligations=obligations,
            target_statement=str(item.get("local_target_claim_shape", "")),
            path="frontier_item.local_reduction",
        )
    )
    activation = item.get("activation_condition") if isinstance(item.get("activation_condition"), dict) else {}
    for field in ("all_of", "any_of", "none_of"):
        if not isinstance(activation.get(field), list):
            errors.append(f"frontier_item.activation_condition.{field} must be an array")
    effects = item.get("outcome_effects") if isinstance(item.get("outcome_effects"), dict) else {}
    for outcome in ("proved", "refuted"):
        effect = effects.get(outcome) if isinstance(effects.get(outcome), dict) else {}
        for field in ("establishes", "refutes", "unlocks"):
            if not isinstance(effect.get(field), list):
                errors.append(f"frontier_item.outcome_effects.{outcome}.{field} must be an array")
    impact = item.get("global_impact_path") if isinstance(item.get("global_impact_path"), dict) else {}
    if not impact.get("node_ids") or not impact.get("edge_ids"):
        errors.append("frontier_item.global_impact_path must name nodes and edges")
    if not _has_value(impact.get("explanation")):
        errors.append("frontier_item.global_impact_path.explanation is required")
    if isinstance(target_capability_contract, dict):
        global_graph = target_capability_contract.get("target_reduction", {})
        global_nodes = {
            str(node.get("id", ""))
            for node in _as_list((global_graph or {}).get("nodes"))
            if isinstance(node, dict)
        }
        global_edges = {
            str(edge.get("id", ""))
            for edge in _as_list((global_graph or {}).get("edges"))
            if isinstance(edge, dict)
        }
        unknown_nodes = set(_unique_strings(impact.get("node_ids"))) - global_nodes
        unknown_edges = set(_unique_strings(impact.get("edge_ids"))) - global_edges
        if unknown_nodes:
            errors.append(f"frontier impact path has unknown global nodes {sorted(unknown_nodes)!r}")
        if unknown_edges:
            errors.append(f"frontier impact path has unknown global edges {sorted(unknown_edges)!r}")
        if str(impact.get("target_node_id", "")) not in global_nodes:
            errors.append("frontier impact path target node is unknown")
    if not item.get("evidence_ledger"):
        errors.append("frontier_item.evidence_ledger is required")
    errors.extend(
        _evidence_ledger_errors(item.get("evidence_ledger"), path="frontier_item.evidence_ledger")
    )
    errors.extend(
        _semantic_hash_errors(item, "frontier_item_revision_hash", "frontier item")
    )
    return list(dict.fromkeys(errors))


def frontier_items_from_target_contract(
    seed: dict[str, Any],
    target_capability_contract: dict[str, Any],
    *,
    limit: int = 12,
) -> list[dict[str, Any]]:
    """Deterministically materialize one local frontier per global obligation."""
    obligations = _as_list(target_capability_contract.get("open_obligations"))
    graph = target_capability_contract.get("target_reduction", {})
    primitives = _as_list(target_capability_contract.get("primitive_capabilities"))
    out: list[dict[str, Any]] = []
    for index, obligation in enumerate(obligations[: max(0, int(limit))], start=1):
        if not isinstance(obligation, dict):
            continue
        outputs = _capabilities(obligation.get("outputs", []), default_kind="mechanism_output")
        if not outputs:
            continue
        inputs = _capabilities(obligation.get("inputs", []), default_kind="")
        if not inputs:
            inputs = copy.deepcopy(primitives)
        output_ids = [str(item.get("id", "")) for item in outputs]
        impact = _find_global_impact_path(graph, output_ids)
        local_target = str(obligation.get("statement") or outputs[0].get("statement") or "").strip()
        local_nodes = [
            {
                "id": str(item.get("id", "")),
                "kind": str(item.get("kind", "")),
                "capability_id": str(item.get("id", "")),
                "statement": str(item.get("statement", "")),
                "epistemic_status": (
                    "primitive" if item.get("kind") == "primitive" else "established"
                ),
                "provenance_refs": copy.deepcopy(item.get("provenance_refs", [])),
            }
            for item in inputs
        ]
        local_nodes.extend(
            {
                "id": str(item.get("id", "")),
                "kind": str(item.get("kind", "")),
                "capability_id": str(item.get("id", "")),
                "statement": str(item.get("statement", "")),
                "epistemic_status": "open_obligation",
                "provenance_refs": copy.deepcopy(item.get("provenance_refs", [])),
            }
            for item in outputs
        )
        local_nodes.append(
            {
                "id": "target",
                "kind": "target",
                "capability_id": "",
                "statement": local_target,
                "epistemic_status": "open_obligation",
                "provenance_refs": copy.deepcopy(obligation.get("provenance_refs", [])),
            }
        )
        premise_ids = [str(item.get("id", "")) for item in inputs if item.get("id")]
        local_edges = []
        for output in outputs:
            local_edges.append(
                {
                    "id": f"derive_{output.get('id', 'output')}",
                    "premises": premise_ids,
                    "conclusion": str(output.get("id", "")),
                    "obligation": str(output.get("id", "")),
                    "statement": str(obligation.get("statement", "")),
                    "provenance_refs": copy.deepcopy(obligation.get("provenance_refs", [])),
                }
            )
        local_edges.append(
            {
                "id": "project_to_local_target",
                "premises": output_ids,
                "conclusion": "target",
                "obligation": "target_projection",
                "statement": f"Project {', '.join(output_ids)} to the local frontier target.",
                "provenance_refs": copy.deepcopy(obligation.get("provenance_refs", [])),
            }
        )
        activation_ids = [
            str(item.get("id", ""))
            for item in inputs
            if item.get("kind") != "primitive" and item.get("id")
        ]
        raw = {
            "id": (
                f"frontier::{target_capability_contract.get('id', seed.get('id', 'seed'))}::"
                f"{obligation.get('id', index)}"
            ),
            "title": str(obligation.get("statement", ""))[:160],
            "depth": 0,
            "priority": index,
            "local_target_claim_shape": local_target,
            "local_target_capabilities": outputs,
            "prerequisite_capabilities": inputs,
            "formal_context": target_capability_contract.get("formal_context", {}),
            "local_reduction": {"nodes": local_nodes, "edges": local_edges},
            "open_obligations": [obligation],
            "global_impact_path": impact,
            "activation_condition": {
                "all_of": activation_ids,
                "any_of": [],
                "none_of": [],
            },
            "outcome_effects": {
                "proved": {"establishes": output_ids, "refutes": [], "unlocks": []},
                "refuted": {"establishes": [], "refutes": output_ids, "unlocks": []},
            },
            "value_contract": target_capability_contract.get("value_contract", {}),
            "difficulty_contract": {
                **copy.deepcopy(target_capability_contract.get("difficulty_contract", {})),
                "nonroutine_obligation_count": 1,
            },
            "evidence_ledger": target_capability_contract.get("evidence_ledger", []),
        }
        item = normalize_frontier_item(
            raw,
            seed=seed,
            target_capability_contract=target_capability_contract,
        )
        out.append(item)
    return out


def synthetic_global_frontier_item(
    seed: dict[str, Any], target_capability_contract: dict[str, Any]
) -> dict[str, Any]:
    """Compatibility slice used only by direct callers that omit local scope."""
    graph = target_capability_contract.get("target_reduction", {})
    target_nodes = [
        node
        for node in _as_list((graph or {}).get("nodes"))
        if isinstance(node, dict) and node.get("kind") == "target"
    ]
    raw = {
        "id": f"frontier::{target_capability_contract.get('id', seed.get('id', 'seed'))}::global",
        "title": str(target_capability_contract.get("target_claim_shape", ""))[:160],
        "depth": 0,
        "priority": 1,
        "local_target_claim_shape": target_capability_contract.get("target_claim_shape", ""),
        "local_target_capabilities": target_capability_contract.get(
            "required_nonroutine_capabilities", []
        ),
        "prerequisite_capabilities": target_capability_contract.get(
            "primitive_capabilities", []
        ),
        "formal_context": target_capability_contract.get("formal_context", {}),
        "local_reduction": graph,
        "open_obligations": target_capability_contract.get("open_obligations", []),
        "global_impact_path": {
            "target_node_id": str((target_nodes[0] if target_nodes else {}).get("id", "target")),
            "node_ids": [
                str(node.get("id", ""))
                for node in _as_list((graph or {}).get("nodes"))
                if isinstance(node, dict)
            ],
            "edge_ids": [
                str(edge.get("id", ""))
                for edge in _as_list((graph or {}).get("edges"))
                if isinstance(edge, dict)
            ],
            "explanation": "Compatibility projection of the complete frozen target graph.",
        },
        "activation_condition": {"all_of": [], "any_of": [], "none_of": []},
        "outcome_effects": {},
        "value_contract": target_capability_contract.get("value_contract", {}),
        "difficulty_contract": target_capability_contract.get("difficulty_contract", {}),
        "evidence_ledger": target_capability_contract.get("evidence_ledger", []),
        "metadata": {"synthetic_global": True},
    }
    item = normalize_frontier_item(
        raw,
        seed=seed,
        target_capability_contract=target_capability_contract,
    )
    item["status"] = "frozen"
    return item


def _find_global_impact_path(
    graph: Any, start_ids: list[str]
) -> dict[str, Any]:
    raw = graph if isinstance(graph, dict) else {}
    nodes = [item for item in _as_list(raw.get("nodes")) if isinstance(item, dict)]
    edges = [item for item in _as_list(raw.get("edges")) if isinstance(item, dict)]
    target_ids = [str(item.get("id", "")) for item in nodes if item.get("kind") == "target"]
    target_id = target_ids[0] if target_ids else "target"
    adjacency: dict[str, list[tuple[str, str]]] = {}
    for edge in edges:
        conclusion = str(edge.get("conclusion", ""))
        edge_id = str(edge.get("id", ""))
        for premise in _as_list(edge.get("premises")):
            adjacency.setdefault(str(premise), []).append((conclusion, edge_id))
    queue: list[tuple[str, list[str], list[str]]] = [
        (start, [start], []) for start in start_ids if start
    ]
    seen: set[str] = set()
    while queue:
        node_id, node_path, edge_path = queue.pop(0)
        if node_id == target_id:
            return {
                "target_node_id": target_id,
                "node_ids": node_path,
                "edge_ids": edge_path,
                "explanation": "The local capability lies on a declared reduction path to the global target.",
            }
        if node_id in seen:
            continue
        seen.add(node_id)
        for successor, edge_id in adjacency.get(node_id, []):
            queue.append((successor, [*node_path, successor], [*edge_path, edge_id]))
    return {
        "target_node_id": target_id,
        "node_ids": start_ids,
        "edge_ids": [],
        "explanation": "No declared global impact path was found.",
    }


def normalize_frontier_result(
    result: Any,
    *,
    frontier_item: dict[str, Any],
    semi_open_task: dict[str, Any],
    previous: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Bind one prover outcome to the exact emitted task and frontier revision."""
    raw = dict(result) if isinstance(result, dict) else {}
    outcome = str(raw.get("outcome", "")).strip().lower()
    effects = (
        frontier_item.get("outcome_effects", {}).get(outcome, {})
        if outcome in {"proved", "refuted"}
        else {}
    )
    task_ref = {
        "id": str(semi_open_task.get("id", "")),
        "revision": int(semi_open_task.get("revision", 0) or 0),
        "revision_hash": str(semi_open_task.get("semi_open_revision_hash", "")),
    }
    out = {
        "id": str(
            (previous or {}).get("id")
            or raw.get("id")
            or f"frontier-result::{semi_open_task.get('id', 'task')}"
        ),
        "schema_version": FRONTIER_RESULT_SCHEMA_VERSION,
        "raw_seed_id": str(
            (semi_open_task.get("raw_seed_reference") or {}).get("id", "")
        ),
        "frontier_item_reference": frontier_item_reference(frontier_item),
        "semi_open_problem_reference": task_ref,
        "outcome": outcome,
        "established_capability_ids": _unique_strings(effects.get("establishes")),
        "refuted_capability_ids": _unique_strings(effects.get("refutes")),
        "unlocked_frontier_item_ids": _unique_strings(effects.get("unlocks")),
        "validation_summary": str(raw.get("validation_summary", "")).strip(),
        "evidence_refs": _unique_strings(raw.get("evidence_refs")),
        "status": "candidate",
        "metadata": {
            **(dict(raw.get("metadata", {})) if isinstance(raw.get("metadata"), dict) else {}),
            "generation_pipeline": "multi_mechanism_process",
            "schema_version": FRONTIER_RESULT_SCHEMA_VERSION,
        },
    }
    _stamp_revision(out, previous, "frontier_result_hash")
    return out


def frontier_result_contract_errors(
    result: dict[str, Any],
    *,
    frontier_item: dict[str, Any] | None,
    semi_open_task: dict[str, Any] | None,
    require_accepted: bool = False,
) -> list[str]:
    errors: list[str] = []
    if result.get("schema_version") != FRONTIER_RESULT_SCHEMA_VERSION:
        errors.append(f"frontier_result.schema_version must be {FRONTIER_RESULT_SCHEMA_VERSION}")
    if not _has_value(result.get("id")):
        errors.append("frontier_result.id is required")
    outcome = str(result.get("outcome", ""))
    if outcome not in FRONTIER_RESULT_OUTCOMES:
        errors.append("frontier_result.outcome is invalid")
    if result.get("status") not in {"candidate", "accepted", "rejected", "invalidated"}:
        errors.append("frontier_result.status is invalid")
    if require_accepted and result.get("status") != "accepted":
        errors.append("frontier result must be accepted")
    if not isinstance(frontier_item, dict):
        errors.append("frontier result frontier item is missing")
    else:
        if result.get("frontier_item_reference") != frontier_item_reference(frontier_item):
            errors.append("frontier result frontier item reference is stale")
        effects = (
            frontier_item.get("outcome_effects", {}).get(outcome, {})
            if outcome in {"proved", "refuted"}
            else {}
        )
        if _unique_strings(result.get("established_capability_ids")) != _unique_strings(
            effects.get("establishes")
        ):
            errors.append("frontier result established capabilities do not match outcome effects")
        if _unique_strings(result.get("refuted_capability_ids")) != _unique_strings(
            effects.get("refutes")
        ):
            errors.append("frontier result refuted capabilities do not match outcome effects")
        if _unique_strings(result.get("unlocked_frontier_item_ids")) != _unique_strings(
            effects.get("unlocks")
        ):
            errors.append("frontier result unlocked frontiers do not match outcome effects")
    if not isinstance(semi_open_task, dict):
        errors.append("frontier result semi-open task is missing")
    else:
        expected_task_ref = {
            "id": str(semi_open_task.get("id", "")),
            "revision": int(semi_open_task.get("revision", 0) or 0),
            "revision_hash": str(semi_open_task.get("semi_open_revision_hash", "")),
        }
        if result.get("semi_open_problem_reference") != expected_task_ref:
            errors.append("frontier result semi-open task reference is stale")
        if semi_open_task.get("status") != "accepted":
            errors.append("frontier result requires an accepted semi-open task")
    if not _has_value(result.get("validation_summary")):
        errors.append("frontier_result.validation_summary is required")
    if not isinstance(result.get("evidence_refs"), list) or not result.get("evidence_refs"):
        errors.append("frontier_result.evidence_refs is required")
    errors.extend(_semantic_hash_errors(result, "frontier_result_hash", "frontier result"))
    return list(dict.fromkeys(errors))


def _normalize_current_mechanism(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize only the current mechanism/v6 surface.

    Legacy compact-mechanism aliases are deliberately preserved in ``out`` so
    the validator can reject them instead of silently translating them.
    """
    out = copy.deepcopy(raw)
    out["id"] = str(raw.get("id", "")).strip()
    out["parent_seed_id"] = str(raw.get("parent_seed_id", "")).strip()
    out["title"] = str(raw.get("title", "")).strip()
    out["mechanism_type"] = str(raw.get("mechanism_type", "")).strip()
    out["equations"] = _string_list(raw.get("equations"))

    mechanism = raw.get("mechanism") if isinstance(raw.get("mechanism"), dict) else {}
    out["mechanism"] = {
        field: str(mechanism.get(field, "")).strip()
        for field in (
            "statement",
            "bottleneck",
            "proof_object",
            "key_move",
            "nonroutine_delta",
        )
    }
    source_boundary = (
        raw.get("source_boundary")
        if isinstance(raw.get("source_boundary"), dict)
        else {}
    )
    out["source_boundary"] = {
        "closest_results": copy.deepcopy(
            source_boundary.get("closest_results")
            if isinstance(source_boundary.get("closest_results"), list)
            else []
        ),
        "minimal_delta": str(source_boundary.get("minimal_delta", "")).strip(),
        "risks": copy.deepcopy(
            source_boundary.get("risks")
            if isinstance(source_boundary.get("risks"), list)
            else []
        ),
    }
    handoff = raw.get("handoff") if isinstance(raw.get("handoff"), dict) else {}
    out["handoff"] = {
        "semi_open_seed": str(handoff.get("semi_open_seed", "")).strip(),
        "must_test": _string_list(handoff.get("must_test")),
    }
    checks = raw.get("checks") if isinstance(raw.get("checks"), dict) else {}
    out["checks"] = {
        "positive_cell": str(checks.get("positive_cell", "")).strip(),
        "obstruction_cell": str(checks.get("obstruction_cell", "")).strip(),
        "falsification_test": str(checks.get("falsification_test", "")).strip(),
        "scope_limits": _string_list(checks.get("scope_limits")),
    }
    return out


def normalize_mechanism(
    result: Any,
    seed: dict[str, Any],
    *,
    role: str,
    support_request: dict[str, Any] | None = None,
    previous: dict[str, Any] | None = None,
    target_capability_contract: dict[str, Any],
    frontier_item: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Canonicalize one mechanism without manufacturing missing interfaces or evidence."""
    _require_target_capability_contract(target_capability_contract)
    raw = dict(result) if isinstance(result, dict) else {}
    out = _normalize_current_mechanism(raw)
    if previous is not None:
        out["id"] = str(previous.get("id", ""))
    out["parent_seed_id"] = str(seed.get("id", ""))
    mechanism_id = str(out.get("id", ""))
    next_revision = int((previous or {}).get("revision", 0) or 0) + 1
    out["role"] = role
    out["support_request_id"] = (
        str((support_request or {}).get("id", "")) if role == "support" else ""
    )
    out["support_request_reference"] = (
        _support_request_reference(support_request) if role == "support" else {}
    )
    out["frontier_item_reference"] = frontier_item_reference(frontier_item)
    out["interface"] = _normalize_interface(
        out.get("interface"),
        mechanism_id=mechanism_id,
        mechanism_revision=next_revision,
        target_capability_contract=target_capability_contract,
    )
    out["formal_context"] = _normalize_formal_context(out.get("formal_context"))
    out["epistemic_status"] = str(out.get("epistemic_status") or "candidate").strip().lower()
    out["open_obligations"] = _normalize_open_obligations(out.get("open_obligations"))
    _stamp_mechanism_owned_provenance(
        out["open_obligations"],
        mechanism_id=mechanism_id,
        mechanism_revision=next_revision,
    )
    out["value_contract"] = _normalize_value_contract(out.get("value_contract"))
    out["difficulty_contract"] = _normalize_difficulty_contract(out.get("difficulty_contract"))
    out["compatibility"] = _normalize_compatibility(out.get("compatibility"))
    out["applicable_raw_seed_ids"] = _unique_strings(
        out.get("applicable_raw_seed_ids") or [str(seed.get("id", ""))]
    )
    out["applicable_frontier_item_ids"] = _unique_strings(
        out.get("applicable_frontier_item_ids")
        or ([str(frontier_item.get("id", ""))] if isinstance(frontier_item, dict) else [])
    )
    out["schema_version"] = MECHANISM_SCHEMA_VERSION
    out["status"] = "candidate"
    out["epistemic_status"] = "candidate"
    out["evidence_ledger"] = _normalize_evidence(out.get("evidence_ledger"))
    metadata = dict(out.get("metadata", {})) if isinstance(out.get("metadata"), dict) else {}
    metadata.update(
        {
            "generation_pipeline": "multi_mechanism_process",
            "schema_version": MECHANISM_SCHEMA_VERSION,
        }
    )
    out["metadata"] = metadata
    _stamp_revision(out, previous, "mechanism_revision_hash")
    return out


def _stamp_mechanism_owned_provenance(
    value: Any,
    *,
    mechanism_id: str,
    mechanism_revision: int,
) -> None:
    """Bind mechanism-owned obligation records to the revision runtime will stamp."""
    if not mechanism_id:
        return
    prefix = f"mechanism:{mechanism_id}@revision:"
    producer_ref = f"{prefix}{mechanism_revision}"

    def stamp_record(item: Any) -> None:
        if isinstance(item, dict):
            if "provenance_refs" in item:
                refs = [
                    producer_ref if str(ref).startswith(prefix) else str(ref)
                    for ref in _unique_strings(item.get("provenance_refs"))
                ]
                if not any(ref.startswith(prefix) for ref in refs):
                    refs.append(producer_ref)
                item["provenance_refs"] = _unique_strings(refs)
    for obligation in value if isinstance(value, list) else []:
        if not isinstance(obligation, dict):
            continue
        stamp_record(obligation)
        for field in ("outputs", "validation_conditions"):
            for item in obligation.get(field, []):
                stamp_record(item)


def mechanism_contract_errors(
    mechanism: dict[str, Any],
    *,
    support_request: dict[str, Any] | None = None,
    target_capability_contract: dict[str, Any] | None,
    frontier_item: dict[str, Any] | None = None,
) -> list[str]:
    errors: list[str] = []
    if not isinstance(target_capability_contract, dict):
        errors.append("mechanism target capability contract is required")
    if mechanism.get("schema_version") != MECHANISM_SCHEMA_VERSION:
        errors.append(f"mechanism.schema_version must be {MECHANISM_SCHEMA_VERSION}")
    for field in sorted(_LEGACY_MECHANISM_FIELDS & set(mechanism)):
        errors.append(f"mechanism legacy field {field!r} is forbidden")
    if not _has_value(mechanism.get("id")):
        errors.append("mechanism.id is required")
    if not _has_value(mechanism.get("parent_seed_id")):
        errors.append("mechanism.parent_seed_id is required")
    if frontier_item is not None:
        errors.extend(
            frontier_item_contract_errors(
                frontier_item,
                seed=None,
                target_capability_contract=target_capability_contract,
                require_frozen=True,
            )
        )
        if mechanism.get("frontier_item_reference") != frontier_item_reference(frontier_item):
            errors.append("mechanism frontier item reference is stale")
        if str(frontier_item.get("id", "")) not in _unique_strings(
            mechanism.get("applicable_frontier_item_ids")
        ):
            errors.append("mechanism is not scoped to the reviewed frontier item")
    if mechanism.get("role") not in MECHANISM_ROLES:
        errors.append("mechanism.role must be primary or support")
    if not _has_value(mechanism.get("title")):
        errors.append("mechanism.title is required")
    if mechanism.get("mechanism_type") not in MECHANISM_TYPES:
        errors.append("mechanism.mechanism_type is invalid")
    if not isinstance(mechanism.get("equations"), list):
        errors.append("mechanism.equations must be explicit")
    if mechanism.get("status") not in {"candidate", "accepted", "invalidated", "rejected"}:
        errors.append("mechanism.status is invalid")
    if str(mechanism.get("epistemic_status", "")) not in EPISTEMIC_STATUSES:
        errors.append("mechanism.epistemic_status is invalid")
    errors.extend(_typed_context_errors(mechanism.get("formal_context"), path="mechanism.formal_context"))
    errors.extend(_open_obligation_errors(mechanism.get("open_obligations"), path="mechanism.open_obligations"))
    errors.extend(_value_contract_errors(mechanism.get("value_contract"), path="mechanism.value_contract"))
    errors.extend(_difficulty_contract_errors(mechanism.get("difficulty_contract"), path="mechanism.difficulty_contract"))
    source_boundary = (
        mechanism.get("source_boundary")
        if isinstance(mechanism.get("source_boundary"), dict)
        else {}
    )
    if not isinstance(source_boundary.get("closest_results"), list):
        errors.append("mechanism.source_boundary.closest_results must be an array")
    if not _has_value(source_boundary.get("minimal_delta")):
        errors.append("mechanism.source_boundary.minimal_delta is required")
    if not isinstance(source_boundary.get("risks"), list):
        errors.append("mechanism.source_boundary.risks must be an array")
    handoff = mechanism.get("handoff") if isinstance(mechanism.get("handoff"), dict) else {}
    if not _has_value(handoff.get("semi_open_seed")):
        errors.append("mechanism.handoff.semi_open_seed is required")
    if not isinstance(handoff.get("must_test"), list):
        errors.append("mechanism.handoff.must_test must be an array")
    checks = mechanism.get("checks") if isinstance(mechanism.get("checks"), dict) else {}
    for field in ("positive_cell", "obstruction_cell", "falsification_test"):
        if not _has_value(checks.get(field)):
            errors.append(f"mechanism.checks.{field} is required")
    if not isinstance(checks.get("scope_limits"), list):
        errors.append("mechanism.checks.scope_limits must be an array")
    body = mechanism.get("mechanism") if isinstance(mechanism.get("mechanism"), dict) else {}
    for field in ("statement", "bottleneck", "proof_object", "key_move", "nonroutine_delta"):
        if not _has_value(body.get(field)):
            errors.append(f"mechanism.mechanism.{field} is required")
    interface = mechanism.get("interface") if isinstance(mechanism.get("interface"), dict) else {}
    if "requires" not in interface or not isinstance(interface.get("requires"), list):
        errors.append("mechanism.interface.requires must be explicit")
    if not interface.get("provides"):
        errors.append("mechanism.interface.provides must name at least one capability")
    if "assumptions" not in interface:
        errors.append("mechanism.interface.assumptions must be explicit")
    elif not isinstance(interface.get("assumptions"), list):
        errors.append("mechanism.interface.assumptions must be an array")
    elif interface.get("assumptions"):
        # Free-text interface assumptions are not trusted inputs.  They can
        # silently turn a desired output into an authorized theoremization
        # premise.  A legitimate assumption must instead be copied as a
        # frozen primitive capability in ``requires``.
        errors.append(
            "mechanism.interface.assumptions must be empty; declare assumptions "
            "as frozen primitive requirements"
        )
    if not interface.get("outputs"):
        errors.append("mechanism.interface.outputs must be explicit")
    errors.extend(
        _capability_contract_errors(
            interface.get("requires", []), path="mechanism.interface.requires"
        )
    )
    errors.extend(
        _capability_contract_errors(
            interface.get("provides", []),
            path="mechanism.interface.provides",
            expected_kind="mechanism_output",
        )
    )
    producer_ref = (
        f"mechanism:{mechanism.get('id', '')}@revision:{int(mechanism.get('revision', 0) or 0)}"
    )
    for index, capability in enumerate(_as_list(interface.get("provides"))):
        if isinstance(capability, dict) and producer_ref not in capability.get(
            "provenance_refs", []
        ):
            errors.append(
                f"mechanism.interface.provides[{index}] does not reference its "
                "producing mechanism revision"
            )
    if isinstance(target_capability_contract, dict):
        errors.extend(
            target_capability_contract_errors(
                target_capability_contract,
                require_frozen=True,
            )
        )
        errors.extend(
            _formal_context_assumption_errors(
                mechanism.get("formal_context"),
                target_capability_contract.get("primitive_capabilities", []),
                path="mechanism.formal_context",
            )
        )
        target_seed_ref = (
            target_capability_contract.get("raw_seed_reference")
            if isinstance(target_capability_contract.get("raw_seed_reference"), dict)
            else {}
        )
        if str(mechanism.get("parent_seed_id", "")) != str(
            target_seed_ref.get("id", "")
        ):
            errors.append(
                "mechanism.parent_seed_id does not match the target capability contract"
            )
        primitive_by_signature = _capability_by_signature(
            target_capability_contract.get("primitive_capabilities", [])
        )
        contract_ref = _target_contract_provenance_ref(target_capability_contract)
        for index, capability in enumerate(_as_list(interface.get("requires"))):
            if not isinstance(capability, dict) or capability.get("kind") != "primitive":
                continue
            signature = str(capability.get("signature_hash", ""))
            if signature not in primitive_by_signature:
                errors.append(
                    f"mechanism.interface.requires[{index}] is not declared by the "
                    "frozen target capability contract"
                )
            if contract_ref and contract_ref not in capability.get("provenance_refs", []):
                errors.append(
                    f"mechanism.interface.requires[{index}] does not reference the "
                    "target capability contract"
                )
        errors.extend(
            _formal_context_authorization_errors(
                mechanism.get("formal_context"),
                primitive_capabilities=target_capability_contract.get(
                    "primitive_capabilities", []
                ),
                path="mechanism.formal_context",
                allowed_provenance_refs={
                    str(contract_ref),
                    f"raw_seed:{target_seed_ref.get('id', '')}",
                },
            )
        )
    if mechanism.get("role") == "support":
        request_id = str(mechanism.get("support_request_id", ""))
        bound_request = support_request
        if bound_request is None and request_id:
            reference = mechanism.get("support_request_reference")
            if isinstance(reference, dict) and reference.get("expected_outputs"):
                bound_request = reference
            else:
                errors.append(
                    "support mechanism validation requires its support request reference"
                )
        elif bound_request is not None and not request_id:
            errors.append("requested support mechanism must reference support_request_id")
        if bound_request is not None:
            expected_outputs = _as_list(bound_request.get("expected_outputs"))
            provided_outputs = _as_list(interface.get("provides"))
            if len(expected_outputs) != 1:
                errors.append("support request must specify exactly one expected output")
            if len(provided_outputs) != 1:
                errors.append(
                    "support mechanism must provide exactly the one requested output"
                )
            expected = _capability_by_signature(expected_outputs)
            provided = _capability_by_signature(provided_outputs)
            for signature, capability in expected.items():
                if signature not in provided:
                    errors.append(
                        "support mechanism does not provide requested capability "
                        f"{capability.get('id', '')!r}"
                    )
            if expected and provided and set(expected) == set(provided):
                expected_item = next(iter(expected.values()))
                provided_item = next(iter(provided.values()))
                for field in ("id", "statement", "kind", "signature_hash"):
                    if str(provided_item.get(field, "")) != str(
                        expected_item.get(field, "")
                    ):
                        errors.append(
                            "support mechanism output changes the requested "
                            f"capability {field}"
                        )
            required_inputs = _as_list(bound_request.get("required_inputs"))
            actual_inputs = _as_list(interface.get("requires"))
            if bool(bound_request.get("required_inputs_explicit", True)) and not _capability_lists_semantically_equal(actual_inputs, required_inputs):
                errors.append(
                    "support mechanism interface.requires must exactly match "
                    "support_request.required_inputs"
                )
            reference = mechanism.get("support_request_reference")
            if support_request is not None and isinstance(reference, dict):
                expected_reference = _support_request_reference(support_request)
                if str(reference.get("revision_hash", "")) != str(
                    expected_reference.get("revision_hash", "")
                ):
                    errors.append("support mechanism support request reference is stale")
    if not mechanism.get("evidence_ledger"):
        errors.append("mechanism.evidence_ledger is required")
    errors.extend(
        _evidence_ledger_errors(
            mechanism.get("evidence_ledger"), path="mechanism.evidence_ledger"
        )
    )
    errors.extend(
        _semantic_hash_errors(
            mechanism, "mechanism_revision_hash", "mechanism"
        )
    )
    return errors


def normalize_support_request(
    result: Any,
    *,
    seed: dict[str, Any],
    bundle: dict[str, Any],
    index: int,
) -> dict[str, Any]:
    """Canonicalize one planner/critic-authored support request."""
    raw = dict(result) if isinstance(result, dict) else {}
    missing = raw.get("missing_capability")
    if isinstance(missing, dict):
        normalized_missing = _capabilities([missing], default_kind="")
        missing_record = normalized_missing[0] if normalized_missing else {}
        capability_id = _slug(missing.get("id"))
    else:
        missing_record = {}
        capability_id = _slug(raw.get("capability_id"))
    expected_outputs = _capabilities(raw.get("expected_outputs", []))
    if not capability_id and expected_outputs:
        capability_id = str(expected_outputs[0].get("id", ""))
    required_inputs = _capabilities(raw.get("required_inputs", []), default_kind="")
    bundle_id = str(bundle.get("id", ""))
    request_id = str(raw.get("id") or f"{bundle_id}::support_request::{index}")
    out = {
        "id": request_id,
        "raw_seed_id": str(raw.get("raw_seed_id") or seed.get("id", "")),
        "bundle_id": bundle_id,
        "frontier_item_id": str(
            raw.get("frontier_item_id")
            or (bundle.get("frontier_item_reference") or {}).get("id", "")
        ),
        "frontier_item_reference": copy.deepcopy(
            bundle.get("frontier_item_reference", {})
        ),
        "capability_id": capability_id,
        "gap_type": str(raw.get("gap_type", "")),
        "missing_capability": missing_record,
        "why_required": str(raw.get("why_required", "")),
        "required_inputs": required_inputs,
        "expected_outputs": expected_outputs,
        "composition_position": str(raw.get("composition_position", "")),
        "evidence_requirements": _string_list(raw.get("evidence_requirements")),
        "compatibility_with_mechanism_ids": _unique_strings(
            raw.get("compatibility_with_mechanism_ids")
        ),
        "forbidden_redundancy": _string_list(raw.get("forbidden_redundancy")),
        "priority": _positive_int(raw.get("priority"), index),
        "status": "pending",
        "fulfilled_by_mechanism_ids": [],
        "metadata": {
            "schema_version": MECHANISM_BUNDLE_SCHEMA_VERSION,
            "generation_pipeline": "multi_mechanism_process",
        },
    }
    out["required_inputs_explicit"] = "required_inputs" in raw
    out["revision_hash"] = _support_request_revision_hash(out)
    return out


def _support_request_revision_hash(request: dict[str, Any]) -> str:
    """Hash only immutable request semantics, excluding fulfillment bookkeeping."""
    payload = {
        field: copy.deepcopy(request.get(field))
        for field in (
            "id",
            "raw_seed_id",
            "bundle_id",
            "frontier_item_id",
            "frontier_item_reference",
            "capability_id",
            "gap_type",
            "missing_capability",
            "why_required",
            "required_inputs",
            "expected_outputs",
            "composition_position",
            "evidence_requirements",
            "compatibility_with_mechanism_ids",
            "forbidden_redundancy",
            "priority",
        )
    }
    return canonical_hash(payload)


def _support_request_reference(request: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(request, dict):
        return {}
    normalized = {
        "id": str(request.get("id", "")),
        "required_inputs": _capabilities(request.get("required_inputs", []), default_kind=""),
        "expected_outputs": _capabilities(request.get("expected_outputs", [])),
        "required_inputs_explicit": bool(request.get("required_inputs_explicit", False)),
        "revision_hash": str(request.get("revision_hash", "")),
    }
    if not normalized["revision_hash"]:
        normalized["revision_hash"] = _support_request_revision_hash(
            {
                **request,
                **normalized,
            }
        )
    return normalized


def support_request_contract_errors(
    request: dict[str, Any],
    *,
    bundle: dict[str, Any] | None = None,
    mechanisms: list[dict[str, Any]] | None = None,
    target_capability_contract: dict[str, Any] | None = None,
    frontier_item: dict[str, Any] | None = None,
) -> list[str]:
    errors: list[str] = []
    for field in (
        "id",
        "raw_seed_id",
        "bundle_id",
        "frontier_item_id",
        "frontier_item_reference",
        "capability_id",
        "missing_capability",
        "why_required",
        "composition_position",
    ):
        if not _has_value(request.get(field)):
            errors.append(f"support_request.{field} is required")
    if "required_inputs" not in request or not isinstance(
        request.get("required_inputs"), list
    ):
        errors.append("support_request.required_inputs must be explicit")
    if not request.get("expected_outputs"):
        errors.append("support_request.expected_outputs is required")
    missing_capability = request.get("missing_capability")
    if not isinstance(missing_capability, dict):
        errors.append("support_request.missing_capability must be a capability record")
    else:
        errors.extend(
            _capability_contract_errors(
                [missing_capability],
                path="support_request.missing_capability",
                expected_kind="mechanism_output",
            )
        )
        expected_outputs = _as_list(request.get("expected_outputs"))
        if len(expected_outputs) != 1 or not _capability_lists_semantically_equal(
            [missing_capability], expected_outputs
        ):
            errors.append(
                "support_request.missing_capability must equal its sole expected output"
            )
        if str(request.get("capability_id", "")) != str(
            missing_capability.get("id", "")
        ):
            errors.append(
                "support_request.capability_id must match missing_capability.id"
            )
    errors.extend(
        _capability_contract_errors(
            request.get("required_inputs", []), path="support_request.required_inputs"
        )
    )
    errors.extend(
        _capability_contract_errors(
            request.get("expected_outputs", []),
            path="support_request.expected_outputs",
            expected_kind="mechanism_output",
        )
    )
    if not request.get("evidence_requirements"):
        errors.append("support_request.evidence_requirements is required")
    if request.get("status") not in REQUEST_STATUSES:
        errors.append("support_request.status is invalid")
    gap_type = str(request.get("gap_type", ""))
    if gap_type not in SUPPORT_GAP_TYPES:
        errors.append("support_request.gap_type is invalid")
    if str(request.get("status", "")) == "pending" and request.get(
        "fulfilled_by_mechanism_ids"
    ):
        errors.append("pending support request cannot name fulfilling mechanisms")
    if bundle is not None:
        if str(request.get("bundle_id", "")) != str(bundle.get("id", "")):
            errors.append("support request references the wrong bundle")
        if str(request.get("raw_seed_id", "")) != str(
            bundle.get("raw_seed_id", "")
        ):
            errors.append("support request references the wrong raw seed")
        if request.get("frontier_item_reference") != bundle.get(
            "frontier_item_reference", {}
        ):
            errors.append("support request references the wrong frontier item")
        coverage = (
            bundle.get("coverage_assessment")
            if isinstance(bundle.get("coverage_assessment"), dict)
            else {}
        )
        missing = _capability_by_signature(coverage.get("missing_capabilities", []))
        expected = _capability_by_signature(request.get("expected_outputs", []))
        unrelated = [
            item.get("id", "")
            for signature, item in expected.items()
            if signature not in missing
        ]
        if unrelated:
            errors.append(
                "support request outputs do not match a bundle capability gap: "
                f"{sorted(unrelated)!r}"
            )
        for signature, capability in expected.items():
            if signature not in missing:
                continue
            expected_gap_type, expected_position = _support_gap_boundary(
                bundle,
                signature,
                target_capability_contract=target_capability_contract,
            )
            if expected_gap_type and gap_type != expected_gap_type:
                errors.append(
                    "support request gap_type does not match the recomputed gap "
                    f"for capability {capability.get('id', '')!r}: expected "
                    f"{expected_gap_type!r}"
                )
            if expected_position and str(
                request.get("composition_position", "")
            ) != expected_position:
                errors.append(
                    "support request composition_position does not match the "
                    f"recomputed gap boundary for capability {capability.get('id', '')!r}: "
                    f"expected {expected_position!r}"
                )
        known_mechanism_ids = set(_unique_strings(bundle.get("source_mechanism_ids")))
        unknown_compatibility = set(
            _unique_strings(request.get("compatibility_with_mechanism_ids"))
        ) - known_mechanism_ids
        if unknown_compatibility:
            errors.append(
                "support request names unknown compatibility mechanisms: "
                f"{sorted(unknown_compatibility)!r}"
            )
        available, position_error = _capabilities_available_at_position(
            bundle,
            str(request.get("composition_position", "")),
            target_capability_contract=target_capability_contract,
        )
        if position_error:
            errors.append(position_error)
        else:
            for capability in _capabilities(
                request.get("required_inputs", []), default_kind=""
            ):
                signature = str(capability.get("signature_hash", ""))
                available_capability = available.get(signature)
                if available_capability is None:
                    errors.append(
                        "support request input is unavailable at its composition position: "
                        f"{capability.get('id', '')!r}"
                    )
                elif set(capability.get("provenance_refs", [])) != set(
                    available_capability.get("provenance_refs", [])
                ):
                    errors.append(
                        "support request input changes available capability provenance: "
                        f"{capability.get('id', '')!r}"
                    )
    if target_capability_contract is not None and gap_type == "target_requirement":
        requirements = _capability_by_signature(
            frontier_item.get("local_target_capabilities", [])
            if isinstance(frontier_item, dict)
            else target_capability_contract.get("required_nonroutine_capabilities", [])
        )
        for signature, capability in _capability_by_signature(
            request.get("expected_outputs", [])
        ).items():
            if signature not in requirements:
                errors.append(
                    "target-requirement support output is not in the frozen target contract: "
                    f"{capability.get('id', '')!r}"
                )
    if mechanisms is not None and gap_type == "mechanism_input":
        mechanism_inputs = _capability_by_signature(
            [
                capability
                for mechanism in mechanisms
                for capability in (
                    mechanism.get("interface", {}).get("requires", [])
                    if isinstance(mechanism.get("interface"), dict)
                    else []
                )
                if isinstance(capability, dict)
                and capability.get("kind") != "primitive"
            ]
        )
        for signature, capability in _capability_by_signature(
            request.get("expected_outputs", [])
        ).items():
            if signature not in mechanism_inputs:
                errors.append(
                    "mechanism-input support output is not required by a selected mechanism: "
                    f"{capability.get('id', '')!r}"
                )
    return errors


def normalize_bundle(
    result: Any,
    *,
    seed: dict[str, Any],
    primary: dict[str, Any],
    mechanisms: list[dict[str, Any]],
    previous: dict[str, Any] | None = None,
    target_capability_contract: dict[str, Any],
    frontier_item: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Normalize a coverage plan over accepted mechanisms."""
    _require_target_capability_contract(target_capability_contract)
    frontier = frontier_item or synthetic_global_frontier_item(
        seed, target_capability_contract
    )
    raw = dict(result) if isinstance(result, dict) else {}
    mechanism_by_id = {
        str(item.get("id", "")): item for item in mechanisms if _has_value(item.get("id"))
    }
    primary_id = str(primary.get("id", ""))
    support_ids = _unique_strings(raw.get("supporting_mechanism_ids"))
    declared_source_ids = [
        primary_id,
        *[item_id for item_id in support_ids if item_id != primary_id],
    ]
    raw_steps = raw.get("composition_steps")
    raw_step_ids = [
        str(item.get("mechanism_id", "")).strip()
        for item in raw_steps or []
        if isinstance(item, dict) and str(item.get("mechanism_id", "")).strip()
    ]
    source_ids = raw_step_ids or declared_source_ids
    support_ids = [item_id for item_id in source_ids if item_id != primary_id]
    coverage_raw = (
        raw.get("coverage_assessment")
        if isinstance(raw.get("coverage_assessment"), dict)
        else {}
    )
    steps = _normalize_composition_steps(
        raw.get("composition_steps"), source_ids, mechanism_by_id
    )
    step_ids = [
        str(step.get("mechanism_id", ""))
        for step in steps
        if isinstance(step, dict)
    ]
    required = copy.deepcopy(frontier.get("local_target_capabilities", []))
    required = _capabilities(required)
    required.extend(
        _unavailable_nonprimitive_inputs(
            step_ids,
            mechanism_by_id,
            target_capability_contract=target_capability_contract,
        )
    )
    required = _dedupe_capabilities(required)
    provided = _provided_capabilities(source_ids, mechanism_by_id)
    provided_signatures = set(_capability_by_signature(provided))
    missing = [
        item
        for item in required
        if str(item.get("signature_hash", "")) not in provided_signatures
    ]
    target_reference = _target_contract_reference(target_capability_contract)
    target_reduction = copy.deepcopy(frontier.get("local_reduction", {}))
    open_obligations = copy.deepcopy(frontier.get("open_obligations", []))
    difficulty_contract = copy.deepcopy(frontier.get("difficulty_contract", {}))
    projection_mismatches: list[str] = []
    expected_projection = {
        "formal_context": frontier.get("formal_context", {}),
        "target_reduction": frontier.get("local_reduction", {}),
        "open_obligations": frontier.get("open_obligations", []),
        "value_contract": frontier.get("value_contract", {}),
        "difficulty_contract": frontier.get("difficulty_contract", {}),
    }
    supplied_projection = {
        "formal_context": raw.get("formal_context"),
        "target_reduction": raw.get("target_reduction"),
        "open_obligations": raw.get("open_obligations"),
        "value_contract": raw.get("value_contract"),
        "difficulty_contract": raw.get("difficulty_contract"),
    }
    for field, supplied in supplied_projection.items():
        if supplied is not None and canonical_hash(supplied) != canonical_hash(
            expected_projection[field]
        ):
            projection_mismatches.append(field)
    out = {
        "id": str(
            (previous or {}).get("id")
            or raw.get("id")
            or (
                f"bundle::{seed.get('id', 'seed')}::"
                f"{frontier.get('id', 'frontier')}::{primary_id}"
            )
        ),
        "schema_version": MECHANISM_BUNDLE_SCHEMA_VERSION,
        "raw_seed_id": str(seed.get("id", "")),
        "target_capability_contract_reference": target_reference,
        "frontier_item_reference": frontier_item_reference(frontier),
        "global_impact_path": copy.deepcopy(frontier.get("global_impact_path", {})),
        "outcome_effects": copy.deepcopy(frontier.get("outcome_effects", {})),
        "primary_mechanism_id": primary_id,
        "supporting_mechanism_ids": support_ids,
        "source_mechanism_ids": source_ids,
        "composition_steps": steps,
        "compatibility_obligations": _string_list(raw.get("compatibility_obligations")),
        "coverage_assessment": {
            "target_bottleneck": str(coverage_raw.get("target_bottleneck", "")),
            "target_claim_shape": str(
                frontier.get("local_target_claim_shape", "")
            ),
            "required_capabilities": required,
            "covered_capabilities": provided,
            "missing_capabilities": missing,
            "routine_theoremization_obligations": _string_list(
                coverage_raw.get("routine_theoremization_obligations")
            ),
            "sufficiency_rationale": str(coverage_raw.get("sufficiency_rationale", "")),
            "planner_decision": str(coverage_raw.get("planner_decision", "")),
            "established_capabilities": _capabilities(
                coverage_raw.get("established_capabilities", [])
            ),
            "candidate_capabilities": _capabilities(
                coverage_raw.get("candidate_capabilities", provided)
            ),
            "open_obligations": copy.deepcopy(open_obligations),
        },
        "formal_context": copy.deepcopy(frontier.get("formal_context", {})),
        "target_reduction": target_reduction,
        "value_contract": copy.deepcopy(frontier.get("value_contract", {})),
        "difficulty_contract": difficulty_contract,
        "open_obligations": open_obligations,
        "projection_mismatches": projection_mismatches,
        "mechanism_revision_hashes": {
            item_id: str(mechanism_by_id.get(item_id, {}).get("mechanism_revision_hash", ""))
            for item_id in source_ids
        },
        "status": "candidate",
        "epistemic_status": "candidate",
        "evidence_ledger": _normalize_evidence(raw.get("evidence_ledger")),
        "metadata": {
            **(dict(raw.get("metadata", {})) if isinstance(raw.get("metadata"), dict) else {}),
            "generation_pipeline": "multi_mechanism_process",
            "schema_version": MECHANISM_BUNDLE_SCHEMA_VERSION,
        },
    }
    _stamp_revision(out, previous, "bundle_revision_hash")
    return out


def bundle_contract_errors(
    bundle: dict[str, Any],
    mechanisms: list[dict[str, Any]],
    *,
    require_closed: bool = False,
    target_capability_contract: dict[str, Any] | None,
    frontier_item: dict[str, Any] | None = None,
) -> list[str]:
    errors: list[str] = []
    if not isinstance(target_capability_contract, dict):
        errors.append("bundle target capability contract is required")
    if bundle.get("schema_version") != MECHANISM_BUNDLE_SCHEMA_VERSION:
        errors.append(f"bundle.schema_version must be {MECHANISM_BUNDLE_SCHEMA_VERSION}")
    if str(bundle.get("epistemic_status", "")) not in EPISTEMIC_STATUSES:
        errors.append("bundle.epistemic_status is invalid")
    errors.extend(_target_reduction_errors(bundle.get("target_reduction"), path="bundle.target_reduction"))
    if bundle.get("projection_mismatches"):
        errors.append(
            "bundle projection fields differ from the frozen target contract: "
            + ", ".join(str(item) for item in bundle.get("projection_mismatches", []))
        )
    projection = frontier_item if isinstance(frontier_item, dict) else target_capability_contract
    projection_fields = {
        "formal_context": "formal_context",
        "target_reduction": "local_reduction" if frontier_item is not None else "target_reduction",
        "open_obligations": "open_obligations",
        "value_contract": "value_contract",
        "difficulty_contract": "difficulty_contract",
    }
    if isinstance(frontier_item, dict):
        errors.extend(
            frontier_item_contract_errors(
                frontier_item,
                seed=None,
                target_capability_contract=target_capability_contract,
                require_frozen=True,
            )
        )
        if bundle.get("frontier_item_reference") != frontier_item_reference(frontier_item):
            errors.append("bundle frontier item reference is stale")
        if bundle.get("global_impact_path") != frontier_item.get("global_impact_path"):
            errors.append("bundle global impact path must match the frozen frontier item")
        if bundle.get("outcome_effects") != frontier_item.get("outcome_effects"):
            errors.append("bundle outcome effects must match the frozen frontier item")
    if isinstance(projection, dict):
        for bundle_field, projection_field in projection_fields.items():
            if bundle.get(bundle_field) != projection.get(projection_field):
                errors.append(
                    f"bundle.{bundle_field} must match the frozen local frontier projection"
                )
    errors.extend(_value_contract_errors(bundle.get("value_contract"), path="bundle.value_contract"))
    errors.extend(_difficulty_contract_errors(bundle.get("difficulty_contract"), path="bundle.difficulty_contract"))
    errors.extend(_open_obligation_errors(bundle.get("open_obligations"), path="bundle.open_obligations"))
    if not bundle.get("open_obligations"):
        errors.append("bundle.open_obligations must contain at least one proof frontier")
    if bundle.get("open_obligations") and int(
        (bundle.get("difficulty_contract") or {}).get(
            "nonroutine_obligation_count", 0
        )
        or 0
    ) != len(bundle.get("open_obligations", [])):
        errors.append(
            "bundle.difficulty_contract.nonroutine_obligation_count must match open_obligations"
        )
    bundle_primitives = []
    bundle_capabilities = []
    if isinstance(target_capability_contract, dict):
        bundle_primitives = _as_list(
            target_capability_contract.get("primitive_capabilities", [])
        )
        bundle_capabilities = [
            *bundle_primitives,
            *(
                _as_list(frontier_item.get("prerequisite_capabilities", []))
                if isinstance(frontier_item, dict)
                else []
            ),
            *(
                _as_list(frontier_item.get("local_target_capabilities", []))
                if isinstance(frontier_item, dict)
                else _as_list(
                    target_capability_contract.get(
                        "required_nonroutine_capabilities", []
                    )
                )
            ),
        ]
    errors.extend(
        _formal_context_authorization_errors(
            bundle.get("formal_context"),
            primitive_capabilities=bundle_primitives,
            path="bundle.formal_context",
        )
    )
    errors.extend(
        _target_reduction_binding_errors(
            bundle.get("target_reduction"),
            capabilities=bundle_capabilities,
            open_obligations=bundle.get("open_obligations", []),
            target_statement=str(
                frontier_item.get("local_target_claim_shape", "")
                if isinstance(frontier_item, dict)
                else target_capability_contract.get("target_claim_shape", "")
                if isinstance(target_capability_contract, dict)
                else ""
            ),
            path="bundle.target_reduction",
        )
    )
    mechanism_by_id = {
        str(item.get("id", "")): item for item in mechanisms if _has_value(item.get("id"))
    }
    primary_id = str(bundle.get("primary_mechanism_id", ""))
    source_ids = _unique_strings(bundle.get("source_mechanism_ids"))
    support_ids = _unique_strings(bundle.get("supporting_mechanism_ids"))
    if not primary_id or source_ids.count(primary_id) != 1:
        errors.append("bundle must contain exactly one primary mechanism")
    if len(support_ids) > 2:
        errors.append("bundle may contain at most two supporting mechanisms")
    if set(source_ids) != {primary_id, *support_ids}:
        errors.append(
            "source_mechanism_ids must contain exactly the primary and supporting mechanisms"
        )
    if support_ids != [item_id for item_id in source_ids if item_id != primary_id]:
        errors.append(
            "supporting_mechanism_ids must preserve source_mechanism_ids topological order"
        )
    for item_id in source_ids:
        mechanism = mechanism_by_id.get(item_id)
        if mechanism is None:
            errors.append(f"bundle references unknown mechanism {item_id!r}")
            continue
        errors.extend(
            f"bundle mechanism {item_id!r}: {error}"
            for error in mechanism_contract_errors(
                mechanism,
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
            )
        )
        if mechanism.get("status") != "accepted":
            errors.append(f"bundle references non-accepted mechanism {item_id!r}")
        expected_role = "primary" if item_id == primary_id else "support"
        if mechanism.get("role") != expected_role:
            errors.append(f"bundle mechanism {item_id!r} must have role {expected_role!r}")
        expected_hash = str(bundle.get("mechanism_revision_hashes", {}).get(item_id, ""))
        if expected_hash != str(mechanism.get("mechanism_revision_hash", "")):
            errors.append(f"bundle mechanism hash is stale for {item_id!r}")
        incompatible = set(mechanism.get("compatibility", {}).get("incompatible_with", []))
        conflicts = incompatible & set(source_ids)
        if conflicts:
            errors.append(
                f"bundle mechanism {item_id!r} is explicitly incompatible with {sorted(conflicts)!r}"
            )
    steps = (
        bundle.get("composition_steps")
        if isinstance(bundle.get("composition_steps"), list)
        else []
    )
    step_ids = [str(step.get("mechanism_id", "")) for step in steps if isinstance(step, dict)]
    if (
        len(step_ids) != len(source_ids)
        or len(set(step_ids)) != len(step_ids)
        or step_ids != source_ids
    ):
        errors.append(
            "bundle.composition_steps must equal source_mechanism_ids in dependency order"
        )
    unavailable_inputs = _capability_by_signature(
        _unavailable_nonprimitive_inputs(
            step_ids,
            mechanism_by_id,
            target_capability_contract=target_capability_contract,
        )
    )
    stored_missing_signatures = set(
        _capability_by_signature(
            (
                bundle.get("coverage_assessment", {})
                if isinstance(bundle.get("coverage_assessment"), dict)
                else {}
            ).get("missing_capabilities", [])
        )
    )
    primitive_signatures = set()
    if isinstance(target_capability_contract, dict):
        primitive_signatures = set(
            _capability_by_signature(
                target_capability_contract.get("primitive_capabilities", [])
            )
        )
    available = set(primitive_signatures)
    available_capabilities: dict[str, dict[str, Any]] = {}
    if isinstance(target_capability_contract, dict):
        available_capabilities.update(
            _capability_by_signature(
                target_capability_contract.get("primitive_capabilities", [])
            )
        )
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            continue
        mechanism_id = str(step.get("mechanism_id", ""))
        mechanism = mechanism_by_id.get(mechanism_id, {})
        interface = (
            mechanism.get("interface")
            if isinstance(mechanism.get("interface"), dict)
            else {}
        )
        for field, interface_field in (("consumes", "requires"), ("produces", "provides")):
            errors.extend(
                _capability_contract_errors(
                    step.get(field, []),
                    path=f"bundle.composition_steps[{index}].{field}",
                )
            )
            same_interface = (
                _capability_signature_lists_equal(
                    step.get(field, []), interface.get(interface_field, [])
                )
                if field == "consumes"
                else _capability_lists_semantically_equal(
                    step.get(field, []), interface.get(interface_field, [])
                )
            )
            if not same_interface:
                errors.append(
                    f"bundle.composition_steps[{index}].{field} changes mechanism "
                    f"{mechanism_id!r} interface semantics"
                )
        for capability in _as_list(step.get("consumes")):
            if not isinstance(capability, dict):
                continue
            signature = str(capability.get("signature_hash", ""))
            interface_capability = _capability_by_signature(
                interface.get("requires", [])
            ).get(signature, {})
            if interface_capability and capability.get("satisfied_by", []) != (
                interface_capability.get("satisfied_by", [])
            ):
                errors.append(
                    f"composition step {mechanism_id!r} changes satisfaction metadata "
                    f"for consumed capability {capability.get('id', '')!r}"
                )
            if capability.get("kind") == "primitive":
                if isinstance(target_capability_contract, dict) and signature not in primitive_signatures:
                    errors.append(
                        f"composition step {mechanism_id!r} consumes undeclared "
                        f"primitive capability {capability.get('id', '')!r}"
                    )
                if interface_capability and capability.get("provenance_refs", []) != (
                    interface_capability.get("provenance_refs", [])
                ):
                    errors.append(
                        f"composition step {mechanism_id!r} changes interface provenance "
                        f"for primitive capability {capability.get('id', '')!r}"
                    )
                continue
            if signature and signature not in available:
                if (
                    require_closed
                    or signature not in unavailable_inputs
                    or signature not in stored_missing_signatures
                ):
                    errors.append(
                        f"composition step {mechanism_id!r} consumes unavailable "
                        f"capability {capability.get('id', '')!r}"
                    )
                elif interface_capability and capability.get(
                    "provenance_refs", []
                ) != interface_capability.get("provenance_refs", []):
                    errors.append(
                        f"composition step {mechanism_id!r} changes interface provenance "
                        f"for unresolved capability {capability.get('id', '')!r}"
                    )
            elif signature:
                producer = available_capabilities.get(signature, {})
                if producer and capability.get("provenance_refs", []) != producer.get(
                    "provenance_refs", []
                ):
                    errors.append(
                        f"composition step {mechanism_id!r} changes provenance for "
                        f"consumed capability {capability.get('id', '')!r}"
                    )
        produced = _capability_by_signature(step.get("produces", []))
        available.update(produced)
        available_capabilities.update(produced)
    coverage = (
        bundle.get("coverage_assessment")
        if isinstance(bundle.get("coverage_assessment"), dict)
        else {}
    )
    stored_target_ref = bundle.get("target_capability_contract_reference", {})
    if stored_target_ref and target_capability_contract is None:
        errors.append("bundle target capability contract cannot be resolved")
    for field in (
        "target_bottleneck",
        "target_claim_shape",
        "required_capabilities",
        "sufficiency_rationale",
        "planner_decision",
    ):
        if not _has_value(coverage.get(field)):
            errors.append(f"bundle.coverage_assessment.{field} is required")
    if "routine_theoremization_obligations" not in coverage:
        errors.append(
            "bundle.coverage_assessment.routine_theoremization_obligations must be explicit"
        )
    decision = str(coverage.get("planner_decision", ""))
    required = coverage.get("required_capabilities", [])
    covered = coverage.get("covered_capabilities", [])
    missing = coverage.get("missing_capabilities", [])
    errors.extend(
        _capability_contract_errors(
            required, path="bundle.coverage_assessment.required_capabilities"
        )
    )
    errors.extend(
        _capability_contract_errors(
            covered, path="bundle.coverage_assessment.covered_capabilities"
        )
    )
    errors.extend(
        _capability_contract_errors(
            missing, path="bundle.coverage_assessment.missing_capabilities"
        )
    )
    for field in ("established_capabilities", "candidate_capabilities"):
        errors.extend(
            _capability_contract_errors(
                coverage.get(field, []), path=f"bundle.coverage_assessment.{field}"
            )
        )
    established = _capability_by_signature(coverage.get("established_capabilities", []))
    candidate = _capability_by_signature(coverage.get("candidate_capabilities", []))
    if set(established) & set(candidate):
        errors.append(
            "bundle capability cannot be both established and candidate"
        )
    if any(
        item.get("epistemic_status") not in {"primitive", "established"}
        for item in established.values()
    ):
        errors.append(
            "bundle.established_capabilities may contain only primitive or established facts"
        )
    recomputed_covered = _provided_capabilities(source_ids, mechanism_by_id)
    if not _capability_lists_semantically_equal(
        coverage.get("candidate_capabilities", []), recomputed_covered
    ):
        errors.append(
            "bundle candidate capabilities must equal selected mechanism outputs"
        )
    expected_required = _capabilities(required)
    if isinstance(target_capability_contract, dict):
        errors.extend(
            target_capability_contract_errors(
                target_capability_contract,
                require_frozen=True,
            )
        )
        expected_required = _capabilities(
            frontier_item.get("local_target_capabilities", [])
            if isinstance(frontier_item, dict)
            else target_capability_contract.get("required_nonroutine_capabilities", [])
        )
        expected_required.extend(
            _unavailable_nonprimitive_inputs(
                step_ids,
                mechanism_by_id,
                target_capability_contract=target_capability_contract,
            )
        )
        expected_required = _dedupe_capabilities(expected_required)
        target_ref = (
            bundle.get("target_capability_contract_reference")
            if isinstance(bundle.get("target_capability_contract_reference"), dict)
            else {}
        )
        if target_ref != _target_contract_reference(target_capability_contract):
            errors.append("bundle target capability contract reference is stale")
        if str(coverage.get("target_claim_shape", "")) != str(
            frontier_item.get("local_target_claim_shape", "")
            if isinstance(frontier_item, dict)
            else target_capability_contract.get("target_claim_shape", "")
        ):
            errors.append(
                "bundle target claim shape does not match the frozen local frontier"
            )
        target_seed_ref = target_capability_contract.get("raw_seed_reference", {})
        if not isinstance(target_seed_ref, dict) or str(
            target_seed_ref.get("id", "")
        ) != str(bundle.get("raw_seed_id", "")):
            errors.append("bundle target capability contract references the wrong raw seed")
        if not _capability_lists_semantically_equal(required, expected_required):
            errors.append(
                "bundle required capabilities do not match the frozen target contract and mechanism inputs"
            )
    recomputed_provided_signatures = set(_capability_by_signature(recomputed_covered))
    recomputed_missing = [
        item
        for item in expected_required
        if str(item.get("signature_hash", "")) not in recomputed_provided_signatures
    ]
    if not _capability_lists_semantically_equal(covered, recomputed_covered):
        errors.append("bundle covered capabilities do not match selected mechanism outputs")
    if not _capability_lists_semantically_equal(missing, recomputed_missing):
        errors.append("bundle missing capabilities do not match recomputed closure")
    if decision and decision not in COVERAGE_DECISIONS:
        errors.append("bundle.coverage_assessment.planner_decision is invalid")
    if decision == "substantive_partial" and not 1 <= len(missing) <= 3:
        errors.append(
            "substantive partial support must preserve one to three missing mathematical cores"
        )
    if decision == "insufficient_support" and not missing:
        errors.append("coverage planner requested support without a missing capability")
    if decision == "full_coverage" and missing:
        errors.append("full coverage cannot retain a missing capability")
    if not steps:
        errors.append("bundle.composition_steps is required")
    if not bundle.get("evidence_ledger"):
        errors.append("bundle.evidence_ledger is required")
    errors.extend(
        _evidence_ledger_errors(bundle.get("evidence_ledger"), path="bundle.evidence_ledger")
    )
    if bundle.get("status") not in BUNDLE_STATUSES:
        errors.append("bundle.status is invalid")
    errors.extend(_semantic_hash_errors(bundle, "bundle_revision_hash", "bundle"))
    if require_closed:
        if bundle.get("status") != "frozen":
            errors.append("accepted support bundle must have status frozen")
        if decision not in {"substantive_partial", "full_coverage"}:
            errors.append(
                "frozen bundle requires substantive partial support or full coverage"
            )
    if bundle.get("status") == "frozen" and decision not in {
        "substantive_partial",
        "full_coverage",
    }:
        errors.append(
            "only a substantive partial or fully covered support plan may be frozen"
        )
    return errors


def normalize_semi_open_problem(
    result: Any,
    *,
    seed: dict[str, Any],
    bundle: dict[str, Any],
    mechanisms: list[dict[str, Any]],
    artifact_files: dict[str, Any] | None = None,
    target_capability_contract: dict[str, Any],
    frontier_item: dict[str, Any] | None = None,
    previous: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Normalize composer output while stamping immutable lineage only."""
    _require_target_capability_contract(target_capability_contract)
    raw = dict(result) if isinstance(result, dict) else {}
    artifact_files = artifact_files or {}
    source_ids = _unique_strings(bundle.get("source_mechanism_ids"))

    # These fields describe the mathematical target, rather than packaging
    # choices made by the semi-open composer.  Once the bundle is frozen they
    # are immutable parent projections: a composer may add theoremization
    # detail and routine composition obligations, but cannot redefine the
    # context, reduction frontier, value, or difficulty of the task.
    parent_projection = frontier_item or target_capability_contract
    parent_formal_context = copy.deepcopy(
        parent_projection.get("formal_context", {})
        if isinstance(parent_projection, dict)
        else {}
    )
    parent_target_reduction = copy.deepcopy(
        parent_projection.get(
            "local_reduction" if frontier_item is not None else "target_reduction",
            {},
        )
        if isinstance(parent_projection, dict)
        else {}
    )
    parent_open_obligations = copy.deepcopy(
        parent_projection.get("open_obligations", [])
        if isinstance(parent_projection, dict)
        else []
    )
    parent_value_contract = copy.deepcopy(
        parent_projection.get("value_contract", {})
        if isinstance(parent_projection, dict)
        else {}
    )
    parent_difficulty_contract = copy.deepcopy(
        parent_projection.get("difficulty_contract", {})
        if isinstance(parent_projection, dict)
        else {}
    )
    theoremization_raw = raw.get("theoremization")
    theoremization = {}
    if isinstance(theoremization_raw, dict):
        theoremization = {
            **copy.deepcopy(theoremization_raw),
            "defined_objects": _normalize_provenance_records(
                theoremization_raw.get("defined_objects"), text_field="definition"
            ),
            "assumptions": _normalize_provenance_records(
                theoremization_raw.get("assumptions"), text_field="statement"
            ),
            "target_question": str(theoremization_raw.get("target_question", "")),
        }
    composition_raw = (
        raw.get("composition") if isinstance(raw.get("composition"), dict) else {}
    )
    raw_steps = {
        str(item.get("mechanism_id", "")): item
        for item in composition_raw.get("steps", [])
        if isinstance(item, dict) and _has_value(item.get("mechanism_id"))
    }
    bundle_steps = bundle.get("composition_steps")
    authoritative_steps = (
        bundle_steps
        if isinstance(bundle_steps, list)
        else _as_list(composition_raw.get("steps"))
    )
    composition = {
        "steps": [
            {
                "order": index,
                "mechanism_id": str(bundle_step.get("mechanism_id", "")),
                "consumes": copy.deepcopy(bundle_step.get("consumes", [])),
                "produces": copy.deepcopy(bundle_step.get("produces", [])),
                "composition_claim": str(
                    raw_steps.get(str(bundle_step.get("mechanism_id", "")), {}).get(
                        "composition_claim", ""
                    )
                ),
            }
            for index, bundle_step in enumerate(authoritative_steps, start=1)
            if isinstance(bundle_step, dict)
        ],
        "entry_obligations": _normalize_provenance_records(
            composition_raw.get("entry_obligations"), text_field="statement"
        ),
        "projection_obligations": _normalize_provenance_records(
            composition_raw.get("projection_obligations"), text_field="statement"
        ),
        "compatibility_obligations": _normalize_provenance_records(
            composition_raw.get("compatibility_obligations"), text_field="statement"
        ),
    }
    scope = (
        copy.deepcopy(raw.get("scope_and_assumptions"))
        if isinstance(raw.get("scope_and_assumptions"), dict)
        else {}
    )
    audit_trace = (
        copy.deepcopy(raw.get("audit_trace"))
        if isinstance(raw.get("audit_trace"), dict)
        else {}
    )
    audit_trace.update(
        {
            "bundle_revision_hash": str(bundle.get("bundle_revision_hash", "")),
            "mechanism_revision_hashes": copy.deepcopy(
                bundle.get("mechanism_revision_hashes", {})
            ),
            "introduced_capabilities": _capabilities(
                audit_trace.get("introduced_capabilities", []), default_kind=""
            ),
            "composition_capability_signatures": _bundle_capability_signatures(bundle),
        }
    )
    audit_trace.pop("introduced_capability_ids", None)
    raw_seed_file = _absolute_or_empty(artifact_files.get("raw_seeds"))
    bundle_file = _absolute_or_empty(artifact_files.get("mechanism_bundles"))
    mechanism_file = _absolute_or_empty(artifact_files.get("mechanisms"))
    target_contract_file = _absolute_or_empty(
        artifact_files.get("target_capability_contracts")
    )
    frontier_item_file = _absolute_or_empty(artifact_files.get("frontier_items"))
    target_reference = copy.deepcopy(
        bundle.get("target_capability_contract_reference", {})
    )
    if isinstance(target_reference, dict) and target_reference:
        target_reference["record_file"] = target_contract_file
    frontier_reference = (
        frontier_item_reference(frontier_item)
        or copy.deepcopy(bundle.get("frontier_item_reference", {}))
    )
    top_level_frontier_reference = copy.deepcopy(frontier_reference)
    if isinstance(frontier_item, dict) and top_level_frontier_reference:
        top_level_frontier_reference["record_file"] = frontier_item_file
    out = {
        "id": str(
            (previous or {}).get("id")
            or raw.get("id")
            or f"{bundle.get('id', 'bundle')}::semi_open_problem"
        ),
        "schema_version": SEMI_OPEN_SCHEMA_VERSION,
        "title": str(raw.get("title", "")),
        "problem_type": str(raw.get("problem_type", "")),
        "raw_seed_reference": {
            "id": str(seed.get("id", "")),
            "record_file": raw_seed_file,
        },
        "mechanism_bundle_reference": {
            "id": str(bundle.get("id", "")),
            "revision_hash": str(bundle.get("bundle_revision_hash", "")),
            "primary_mechanism_id": str(bundle.get("primary_mechanism_id", "")),
            "supporting_mechanism_ids": _unique_strings(
                bundle.get("supporting_mechanism_ids")
            ),
            "source_mechanism_ids": source_ids,
            "record_file": bundle_file,
            "mechanism_record_references": [
                {"id": item_id, "record_file": mechanism_file} for item_id in source_ids
            ],
            "target_capability_contract_reference": target_reference,
            "frontier_item_reference": frontier_reference,
        },
        "frontier_item_reference": top_level_frontier_reference,
        "global_impact_path": copy.deepcopy(
            (frontier_item or {}).get(
                "global_impact_path", bundle.get("global_impact_path", {})
            )
        ),
        "outcome_effects": copy.deepcopy(
            (frontier_item or {}).get(
                "outcome_effects", bundle.get("outcome_effects", {})
            )
        ),
        "composition": composition,
        "theoremization": theoremization,
        "formal_context": parent_formal_context,
        "positive_target": (
            _normalize_target(
                raw.get("positive_target"), condition_field="verification_conditions"
            )
            if isinstance(raw.get("positive_target"), dict)
            else {}
        ),
        "refutation_target": (
            _normalize_target(
                raw.get("refutation_target"),
                condition_field="validation_conditions",
                extra_record_field="witness_requirements",
            )
            if isinstance(raw.get("refutation_target"), dict)
            else {}
        ),
        "target_reduction": parent_target_reduction,
        "open_obligations": parent_open_obligations,
        "epistemic_status": str(raw.get("epistemic_status") or "candidate").strip().lower(),
        "value_contract": parent_value_contract,
        "difficulty_contract": parent_difficulty_contract,
        "scope_and_assumptions": scope,
        "evidence_ledger": _normalize_evidence(raw.get("evidence_ledger")),
        "audit_trace": audit_trace,
        "status": "candidate",
        "validation_mode": "unreviewed",
        "acceptance_state": "unreviewed",
        "metadata": {
            **(dict(raw.get("metadata", {})) if isinstance(raw.get("metadata"), dict) else {}),
            "generation_pipeline": "multi_mechanism_process",
            "schema_version": SEMI_OPEN_SCHEMA_VERSION,
        },
    }
    _stamp_revision(out, previous, "semi_open_revision_hash")
    return out


def semi_open_contract_errors(
    record: dict[str, Any],
    bundle: dict[str, Any],
    mechanisms: list[dict[str, Any]] | None = None,
    *,
    target_capability_contract: dict[str, Any] | None,
    frontier_item: dict[str, Any] | None = None,
) -> list[str]:
    """Return strict v4 theoremization, provenance, and lineage failures."""
    errors: list[str] = []
    if not isinstance(target_capability_contract, dict):
        errors.append("semi-open target capability contract is required")
    if record.get("schema_version") != SEMI_OPEN_SCHEMA_VERSION:
        errors.append(f"semi_open.schema_version must be {SEMI_OPEN_SCHEMA_VERSION}")
    for field in sorted(_LEGACY_SEMI_OPEN_FIELDS & set(record)):
        errors.append(f"semi_open legacy field {field!r} is forbidden")
    for field in ("id", "title", "problem_type"):
        if not _has_value(record.get(field)):
            errors.append(f"semi_open.{field} is required")
    if record.get("problem_type") != "prove_or_refute":
        errors.append("semi_open.problem_type must be prove_or_refute")
    if str(record.get("epistemic_status", "")) not in EPISTEMIC_STATUSES:
        errors.append("semi_open.epistemic_status is invalid")
    errors.extend(_typed_context_errors(record.get("formal_context"), path="semi-open.formal_context"))
    errors.extend(
        _target_reduction_errors(
            record.get("target_reduction"), path="semi-open.target_reduction"
        )
    )
    errors.extend(_open_obligation_errors(record.get("open_obligations"), path="semi-open.open_obligations"))
    if not record.get("open_obligations"):
        errors.append("semi-open.open_obligations must contain at least one proof frontier")
    if record.get("open_obligations") and int(
        (record.get("difficulty_contract") or {}).get(
            "nonroutine_obligation_count", 0
        )
        or 0
    ) != len(record.get("open_obligations", [])):
        errors.append(
            "semi-open.difficulty_contract.nonroutine_obligation_count must match open_obligations"
        )
    errors.extend(_value_contract_errors(record.get("value_contract"), path="semi-open.value_contract"))
    errors.extend(_difficulty_contract_errors(record.get("difficulty_contract"), path="semi-open.difficulty_contract"))
    # The composer owns only task packaging (theoremization, targets, and
    # routine obligations).  The mathematical projection is frozen upstream
    # and must be byte-for-byte equivalent to the parent bundle, and—when the
    # target contract is available—to that immutable contract as well.
    for field in (
        "formal_context",
        "target_reduction",
        "open_obligations",
        "value_contract",
        "difficulty_contract",
    ):
        # Do not use ``canonical_hash`` here: its operational-key exclusions
        # intentionally ignore status/revision fields for artifact identity,
        # while projection integrity must detect even an open-obligation
        # status change in the child task.
        if record.get(field) != bundle.get(field):
            errors.append(f"semi-open {field} must match the frozen bundle")
        projection_field = (
            "local_reduction"
            if frontier_item is not None and field == "target_reduction"
            else field
        )
        projection = frontier_item if frontier_item is not None else target_capability_contract
        if isinstance(projection, dict) and record.get(field) != projection.get(projection_field):
            errors.append(
                f"semi-open {field} must match the frozen "
                + (
                    "local frontier projection"
                    if frontier_item is not None
                    else "target capability contract"
                )
            )
    semi_primitives = (
        _as_list(target_capability_contract.get("primitive_capabilities", []))
        if isinstance(target_capability_contract, dict)
        else []
    )
    semi_capabilities = [
        *semi_primitives,
        *(
            [
                *_as_list(frontier_item.get("prerequisite_capabilities", [])),
                *_as_list(frontier_item.get("local_target_capabilities", [])),
            ]
            if isinstance(frontier_item, dict)
            else _as_list(target_capability_contract.get("required_nonroutine_capabilities", []))
            if isinstance(target_capability_contract, dict)
            else []
        ),
    ]
    errors.extend(
        _formal_context_authorization_errors(
            record.get("formal_context"),
            primitive_capabilities=semi_primitives,
            path="semi-open.formal_context",
        )
    )
    errors.extend(
        _target_reduction_binding_errors(
            record.get("target_reduction"),
            capabilities=semi_capabilities,
            open_obligations=record.get("open_obligations", []),
            target_statement=str(
                
                    bundle.get("coverage_assessment", {}).get("target_claim_shape", "")
                    if isinstance(bundle.get("coverage_assessment"), dict)
                    else ""
                
            ),
            path="semi-open.target_reduction",
        )
    )
    if mechanisms is not None:
        errors.extend(
            f"semi-open frozen bundle: {error}"
            for error in bundle_contract_errors(
                bundle,
                mechanisms,
                require_closed=True,
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
            )
        )
    elif bundle.get("status") != "frozen":
        errors.append("semi-open task requires a frozen bundle")
    raw_ref = (
        record.get("raw_seed_reference")
        if isinstance(record.get("raw_seed_reference"), dict)
        else {}
    )
    bundle_ref = (
        record.get("mechanism_bundle_reference")
        if isinstance(record.get("mechanism_bundle_reference"), dict)
        else {}
    )
    if str(raw_ref.get("id", "")) != str(bundle.get("raw_seed_id", "")):
        errors.append("semi-open raw seed lineage does not match the bundle")
    if str(bundle_ref.get("id", "")) != str(bundle.get("id", "")):
        errors.append("semi-open task references the wrong mechanism bundle")
    if str(bundle_ref.get("revision_hash", "")) != str(
        bundle.get("bundle_revision_hash", "")
    ):
        errors.append("semi-open task bundle hash is stale")
    if _unique_strings(bundle_ref.get("source_mechanism_ids")) != _unique_strings(
        bundle.get("source_mechanism_ids")
    ):
        errors.append("semi-open task mechanism lineage does not match the bundle")
    semi_target_ref = bundle_ref.get("target_capability_contract_reference", {})
    bundle_target_ref = bundle.get("target_capability_contract_reference", {})
    if not isinstance(semi_target_ref, dict):
        semi_target_ref = {}
    if not isinstance(bundle_target_ref, dict):
        bundle_target_ref = {}
    if any(
        str(semi_target_ref.get(field, ""))
        != str(bundle_target_ref.get(field, ""))
        for field in ("id", "revision_hash")
    ):
        errors.append("semi-open task target capability contract lineage is stale")
    semi_frontier_ref = bundle_ref.get("frontier_item_reference", {})
    bundle_frontier_ref = bundle.get("frontier_item_reference", {})
    if semi_frontier_ref != bundle_frontier_ref:
        errors.append("semi-open task frontier item lineage is stale")
    if record.get("global_impact_path") != bundle.get("global_impact_path"):
        errors.append("semi-open global impact path must match the frozen bundle")
    if record.get("outcome_effects") != bundle.get("outcome_effects"):
        errors.append("semi-open outcome effects must match the frozen bundle")
    if isinstance(frontier_item, dict):
        if semi_frontier_ref != frontier_item_reference(frontier_item):
            errors.append("semi-open task references the wrong frontier item")
        top_level_frontier_ref = record.get("frontier_item_reference")
        top_level_frontier_ref = (
            top_level_frontier_ref
            if isinstance(top_level_frontier_ref, dict)
            else {}
        )
        if any(
            str(top_level_frontier_ref.get(field, ""))
            != str(frontier_item_reference(frontier_item).get(field, ""))
            for field in ("id", "revision", "revision_hash")
        ):
            errors.append("semi-open top-level frontier item lineage is stale")
        if not _is_absolute_path(top_level_frontier_ref.get("record_file")):
            errors.append("semi_open.frontier_item_reference.record_file must be an absolute path")
        if record.get("global_impact_path") != frontier_item.get("global_impact_path"):
            errors.append("semi-open global impact path must match the frozen frontier item")
        if record.get("outcome_effects") != frontier_item.get("outcome_effects"):
            errors.append("semi-open outcome effects must match the frozen frontier item")
    if bundle_target_ref and not _is_absolute_path(semi_target_ref.get("record_file")):
        errors.append(
            "semi_open.mechanism_bundle_reference.target_capability_contract_reference"
            ".record_file must be an absolute path"
        )
    for label, value in (
        ("raw_seed_reference.record_file", raw_ref.get("record_file")),
        ("mechanism_bundle_reference.record_file", bundle_ref.get("record_file")),
    ):
        if not _is_absolute_path(value):
            errors.append(f"semi_open.{label} must be an absolute path")
    mechanism_refs = bundle_ref.get("mechanism_record_references", [])
    if not isinstance(mechanism_refs, list) or [
        str(item.get("id", "")) for item in mechanism_refs if isinstance(item, dict)
    ] != _unique_strings(bundle.get("source_mechanism_ids")):
        errors.append("semi_open mechanism record references must cover the frozen bundle in order")
    elif any(
        not _is_absolute_path(item.get("record_file"))
        for item in mechanism_refs
        if isinstance(item, dict)
    ):
        errors.append("semi_open mechanism record references must use absolute paths")

    composition = (
        record.get("composition") if isinstance(record.get("composition"), dict) else {}
    )
    steps = composition.get("steps") if isinstance(composition.get("steps"), list) else []
    bundle_steps = (
        bundle.get("composition_steps")
        if isinstance(bundle.get("composition_steps"), list)
        else []
    )
    if [str(item.get("mechanism_id", "")) for item in steps if isinstance(item, dict)] != [
        str(item.get("mechanism_id", "")) for item in bundle_steps if isinstance(item, dict)
    ]:
        errors.append("semi-open composition must preserve the frozen bundle order")
    for index, (step, bundle_step) in enumerate(zip(steps, bundle_steps, strict=False)):
        if not isinstance(step, dict) or not isinstance(bundle_step, dict):
            continue
        for field in ("consumes", "produces"):
            errors.extend(
                _capability_contract_errors(
                    step.get(field, []),
                    path=f"semi-open composition.steps[{index}].{field}",
                )
            )
            if not _capability_lists_semantically_equal(
                step.get(field, []), bundle_step.get(field, [])
            ):
                errors.append(
                    f"semi-open composition.steps[{index}].{field} changes the frozen interface"
                )
        if not _has_value(step.get("composition_claim")):
            errors.append(
                f"semi-open composition.steps[{index}].composition_claim is required"
            )
    for field in ("entry_obligations", "projection_obligations", "compatibility_obligations"):
        if field not in composition or not isinstance(composition.get(field), list):
            errors.append(f"semi-open composition.{field} must be explicit")
        else:
            errors.extend(
                _provenance_record_errors(
                    composition.get(field),
                    path=f"semi-open composition.{field}",
                    text_field="statement",
                )
            )

    theoremization = (
        record.get("theoremization")
        if isinstance(record.get("theoremization"), dict)
        else {}
    )
    if not isinstance(theoremization.get("defined_objects"), list) or not theoremization.get(
        "defined_objects"
    ):
        errors.append("semi-open theoremization.defined_objects must be explicit")
    else:
        errors.extend(
            _provenance_record_errors(
                theoremization.get("defined_objects"),
                path="semi-open theoremization.defined_objects",
                text_field="definition",
            )
        )
    if "assumptions" not in theoremization or not isinstance(
        theoremization.get("assumptions"), list
    ):
        errors.append("semi-open theoremization.assumptions must be explicit")
    else:
        errors.extend(
            _provenance_record_errors(
                theoremization.get("assumptions"),
                path="semi-open theoremization.assumptions",
                text_field="statement",
            )
        )
    if not _has_value(theoremization.get("target_question")):
        errors.append("semi-open theoremization.target_question is required")
    if mechanisms is not None:
        allowed_assumptions = _allowed_theoremization_assumptions(mechanisms)
        for index, assumption in enumerate(_as_list(theoremization.get("assumptions"))):
            if not isinstance(assumption, dict):
                continue
            statement = str(assumption.get("statement", "")).strip()
            allowed_refs = allowed_assumptions.get(statement)
            if allowed_refs is None:
                errors.append(
                    f"semi-open theoremization.assumptions[{index}] introduces an "
                    "assumption outside frozen mechanism interfaces"
                )
            elif not set(_unique_strings(assumption.get("provenance_refs"))) <= allowed_refs:
                errors.append(
                    f"semi-open theoremization.assumptions[{index}] has incorrect "
                    "interface provenance"
                )
        proof_objects = {
            " ".join(
                str(
                    (
                        mechanism.get("mechanism")
                        if isinstance(mechanism.get("mechanism"), dict)
                        else {}
                    ).get("proof_object", "")
                )
                .split()
            )
            for mechanism in mechanisms
            if str(
                (
                    mechanism.get("mechanism")
                    if isinstance(mechanism.get("mechanism"), dict)
                    else {}
                ).get("proof_object", "")
            ).strip()
        }
        for index, defined_object in enumerate(
            _as_list(theoremization.get("defined_objects"))
        ):
            if not isinstance(defined_object, dict):
                continue
            definition = " ".join(
                str(defined_object.get("definition", "")).split()
            )
            if definition and definition in proof_objects:
                errors.append(
                    f"semi-open theoremization.defined_objects[{index}] exposes a "
                    "mechanism proof_object as a formal definition"
                )

    positive = (
        record.get("positive_target")
        if isinstance(record.get("positive_target"), dict)
        else {}
    )
    for field in ("id", "statement", "verification_conditions"):
        if not _has_value(positive.get(field)):
            errors.append(f"semi-open positive_target.{field} is required")
    coverage = (
        bundle.get("coverage_assessment")
        if isinstance(bundle.get("coverage_assessment"), dict)
        else {}
    )
    if str(positive.get("statement", "")).strip() != str(
        coverage.get("target_claim_shape", "")
    ).strip():
        errors.append("semi-open positive target changes the frozen target claim")
    if not isinstance(positive.get("provenance_refs"), list) or not _unique_strings(
        positive.get("provenance_refs")
    ):
        errors.append("semi-open positive_target.provenance_refs is required")
    errors.extend(
        _provenance_record_errors(
            positive.get("verification_conditions", []),
            path="semi-open positive_target.verification_conditions",
            text_field="statement",
        )
    )
    refutation = (
        record.get("refutation_target")
        if isinstance(record.get("refutation_target"), dict)
        else {}
    )
    refutation_mode = str(refutation.get("mode") or "").strip().lower()
    if refutation_mode not in REFUTATION_MODES:
        errors.append("semi-open refutation_target.mode is invalid")
    positive_formula = str(positive.get("predicate") or positive.get("statement") or "").strip()
    negated_formula = str(refutation.get("negated_predicate") or "").strip()
    if refutation_mode == "negated_predicate_witness" and not negated_formula:
        errors.append("semi-open refutation_target.negated_predicate is required for logical duality")
    if positive_formula and negated_formula and positive_formula == negated_formula:
        errors.append("semi-open refutation target cannot repeat positive predicate")
    for field in (
        "id",
        "statement",
        "refutes_positive_target_id",
        "witness_requirements",
        "validation_conditions",
        "duality_explanation",
    ):
        if not _has_value(refutation.get(field)):
            errors.append(f"semi-open refutation_target.{field} is required")
    if str(refutation.get("mode", "")) not in REFUTATION_MODES:
        errors.append("semi-open refutation_target.mode is invalid")
    if not _has_value(refutation.get("predicate")):
        errors.append("semi-open refutation_target.predicate is required")
    if not _has_value(refutation.get("negated_predicate")):
        errors.append("semi-open refutation_target.negated_predicate is required")
    if not isinstance(refutation.get("shared_assumptions"), list):
        errors.append("semi-open refutation_target.shared_assumptions must be an array")
    if not isinstance(refutation.get("provenance_refs"), list) or not _unique_strings(
        refutation.get("provenance_refs")
    ):
        errors.append("semi-open refutation_target.provenance_refs is required")
    for field in ("witness_requirements", "validation_conditions"):
        errors.extend(
            _provenance_record_errors(
                refutation.get(field, []),
                path=f"semi-open refutation_target.{field}",
                text_field="statement",
            )
        )
    if _has_value(positive.get("id")) and str(refutation.get("refutes_positive_target_id", "")) != str(
        positive.get("id", "")
    ):
        errors.append("refutation target must explicitly reference the positive target")
    if str(positive.get("statement", "")).strip() == str(
        refutation.get("statement", "")
    ).strip():
        errors.append("positive and refutation target statements must be distinct")

    scope = (
        record.get("scope_and_assumptions")
        if isinstance(record.get("scope_and_assumptions"), dict)
        else {}
    )
    for field in ("scope_limits", "forbidden_shortcuts"):
        if not _has_value(scope.get(field)):
            errors.append(f"semi-open scope_and_assumptions.{field} is required")
    if not record.get("evidence_ledger"):
        errors.append("semi-open evidence_ledger is required")
    errors.extend(
        _evidence_ledger_errors(record.get("evidence_ledger"), path="semi-open evidence_ledger")
    )
    if record.get("status") not in {"candidate", "accepted", "invalidated", "rejected"}:
        errors.append("semi-open status is invalid")
    validation_mode = str(record.get("validation_mode", ""))
    acceptance_state = str(record.get("acceptance_state", ""))
    if validation_mode not in {"unreviewed", "dry_run", "live"}:
        errors.append("semi-open validation_mode must be unreviewed, dry_run, or live")
    if acceptance_state not in {
        "unreviewed",
        "fixture",
        "accepted",
        "invalidated",
        "rejected",
    }:
        errors.append("semi-open acceptance_state is invalid")
    expected_trust_state = {
        "invalidated": (validation_mode, "invalidated"),
        "rejected": (validation_mode, "rejected"),
    }.get(str(record.get("status", "")))
    if expected_trust_state is not None and (
        validation_mode,
        acceptance_state,
    ) != expected_trust_state:
        errors.append(
            "semi-open trust labels are inconsistent with its lifecycle status"
        )
    if record.get("status") == "accepted":
        if (validation_mode, acceptance_state) not in {
            ("live", "accepted"),
            ("dry_run", "fixture"),
        }:
            errors.append(
                "accepted semi-open task requires live/accepted or dry_run/fixture trust labels"
            )
        errors.extend(
            _prover_probe_receipt_errors(
                record.get("prover_probe"),
                record_id=str(record.get("id", "")),
                record=record,
            )
        )
    errors.extend(
        _semantic_hash_errors(record, "semi_open_revision_hash", "semi-open task")
    )
    audit = record.get("audit_trace") if isinstance(record.get("audit_trace"), dict) else {}
    if "introduced_capabilities" not in audit or not isinstance(
        audit.get("introduced_capabilities"), list
    ):
        errors.append("semi-open audit_trace.introduced_capabilities must be explicit")
    elif audit.get("introduced_capabilities"):
        errors.append("semi-open composer introduced capabilities outside the frozen bundle")
    expected_signatures = _bundle_capability_signatures(bundle)
    if audit.get("composition_capability_signatures") != expected_signatures:
        errors.append(
            "semi-open audit trace capability signatures do not match the frozen bundle"
        )
    if str(audit.get("bundle_revision_hash", "")) != str(bundle.get("bundle_revision_hash", "")):
        errors.append("semi-open audit trace has a stale bundle hash")
    known_provenance = _known_provenance_refs(
        bundle,
        mechanisms or [],
        target_capability_contract=target_capability_contract,
        frontier_item=frontier_item,
    )
    for path, refs in _iter_semi_open_provenance_refs(record):
        unknown = set(refs) - known_provenance
        if unknown:
            errors.append(
                f"{path} contains unresolved provenance references {sorted(unknown)!r}"
            )
    if mechanisms is not None:
        known_ids = {str(item.get("id", "")) for item in mechanisms}
        if not set(_unique_strings(bundle.get("source_mechanism_ids"))) <= known_ids:
            errors.append("semi-open critic cannot resolve every frozen mechanism")
    return errors


def support_request_capability_id(request: dict[str, Any]) -> str:
    return _slug(request.get("capability_id"))


def capability_ids(value: Any) -> set[str]:
    return {item["id"] for item in _capabilities(value) if item.get("id")}


def mark_support_request_fulfilled(
    request: dict[str, Any], mechanism_id: str
) -> dict[str, Any]:
    out = dict(request)
    out["status"] = "fulfilled"
    out["fulfilled_by_mechanism_ids"] = _unique_strings(
        [*out.get("fulfilled_by_mechanism_ids", []), mechanism_id]
    )
    return out


def _normalize_interface(
    value: Any,
    *,
    mechanism_id: str,
    mechanism_revision: int,
    target_capability_contract: dict[str, Any],
) -> dict[str, Any]:
    raw = dict(value) if isinstance(value, dict) else {}
    requires = _capabilities(
        raw.get("requires", []),
        default_kind="",
        default_provenance_refs=[],
    )
    primitive_by_signature = _capability_by_signature(
        target_capability_contract.get("primitive_capabilities", [])
    )
    target_ref = _target_contract_provenance_ref(target_capability_contract)
    for capability in requires:
        if capability.get("kind") != "primitive":
            continue
        signature = str(capability.get("signature_hash", ""))
        if signature in primitive_by_signature and target_ref:
            capability["provenance_refs"] = [target_ref]
    producer_ref = (
        f"mechanism:{mechanism_id}@revision:{mechanism_revision}"
        if mechanism_id
        else ""
    )
    provides = _capabilities(
        raw.get("provides", []),
        default_kind="mechanism_output",
        default_provenance_refs=[producer_ref] if producer_ref else [],
    )
    if producer_ref:
        for capability in provides:
            capability["provenance_refs"] = [producer_ref]
            capability["epistemic_status"] = "candidate"
            capability["satisfied_by"] = _unique_strings(
                [*capability.get("satisfied_by", []), mechanism_id]
            )
    return {
        "requires": requires,
        "provides": provides,
        "assumptions": _string_list(raw.get("assumptions")),
        "outputs": _string_list(raw.get("outputs")),
    }


def _normalize_compatibility(value: Any) -> dict[str, list[str]]:
    raw = dict(value) if isinstance(value, dict) else {}
    return {
        "supports_mechanism_ids": _unique_strings(raw.get("supports_mechanism_ids")),
        "alternative_to": _unique_strings(raw.get("alternative_to")),
        "incompatible_with": _unique_strings(raw.get("incompatible_with")),
    }


def _normalize_composition_steps(
    value: Any,
    source_ids: list[str],
    mechanisms: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    out: list[dict[str, Any]] = []
    available_outputs: dict[str, dict[str, Any]] = {}
    for index, item in enumerate(value, start=1):
        if not isinstance(item, dict):
            continue
        mechanism_id = str(item.get("mechanism_id", ""))
        mechanism = mechanisms.get(mechanism_id, {})
        interface = (
            mechanism.get("interface")
            if isinstance(mechanism.get("interface"), dict)
            else {}
        )
        consumes = copy.deepcopy(interface.get("requires", []))
        for capability in consumes:
            if not isinstance(capability, dict) or capability.get("kind") == "primitive":
                continue
            producer = available_outputs.get(str(capability.get("signature_hash", "")))
            if producer is not None:
                capability["provenance_refs"] = copy.deepcopy(
                    producer.get("provenance_refs", [])
                )
        produces = copy.deepcopy(interface.get("provides", []))
        out.append(
            {
                "order": index,
                "mechanism_id": mechanism_id,
                "consumes": consumes,
                "produces": produces,
                "composition_claim": str(item.get("composition_claim", "")),
            }
        )
        available_outputs.update(_capability_by_signature(produces))
    return out


def _provided_capabilities(
    source_ids: list[str], mechanisms: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for mechanism_id in source_ids:
        for capability in _capabilities(
            mechanisms.get(mechanism_id, {}).get("interface", {}).get("provides", [])
        ):
            item = dict(capability)
            item["satisfied_by"] = _unique_strings(
                [*item.get("satisfied_by", []), mechanism_id]
            )
            out.append(item)
    return _dedupe_capabilities(out)


def _unavailable_nonprimitive_inputs(
    source_ids: list[str],
    mechanisms: dict[str, dict[str, Any]],
    *,
    target_capability_contract: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    available = set()
    if target_capability_contract is not None:
        available.update(
            _capability_by_signature(
                target_capability_contract.get("primitive_capabilities", [])
            )
        )
    missing: list[dict[str, Any]] = []
    for mechanism_id in source_ids:
        interface = mechanisms.get(mechanism_id, {}).get("interface", {})
        if not isinstance(interface, dict):
            continue
        for capability in _capabilities(interface.get("requires", []), default_kind=""):
            signature = str(capability.get("signature_hash", ""))
            if capability.get("kind") != "primitive" and signature not in available:
                missing.append(capability)
        available.update(_capability_by_signature(interface.get("provides", [])))
    return _dedupe_capabilities(missing)


def _capabilities_available_at_position(
    bundle: dict[str, Any],
    position: str,
    *,
    target_capability_contract: dict[str, Any] | None,
) -> tuple[dict[str, dict[str, Any]], str]:
    match = re.fullmatch(r"(before|after):(.+)", position.strip())
    if match is None:
        return (
            {},
            "support_request.composition_position must be before:<mechanism_id> "
            "or after:<mechanism_id>",
        )
    boundary, mechanism_id = match.groups()
    source_ids = _unique_strings(bundle.get("source_mechanism_ids"))
    if mechanism_id not in source_ids:
        return {}, "support_request.composition_position names an unknown mechanism"
    available: dict[str, dict[str, Any]] = {}
    if target_capability_contract is not None:
        target_ref = _target_contract_provenance_ref(target_capability_contract)
        for signature, capability in _capability_by_signature(
            target_capability_contract.get("primitive_capabilities", [])
        ).items():
            item = copy.deepcopy(capability)
            if target_ref:
                item["provenance_refs"] = [target_ref]
            available[signature] = item
    for step in bundle.get("composition_steps", []):
        if not isinstance(step, dict):
            continue
        step_id = str(step.get("mechanism_id", ""))
        if step_id == mechanism_id and boundary == "before":
            break
        available.update(_capability_by_signature(step.get("produces", [])))
        if step_id == mechanism_id:
            break
    return available, ""


def _support_gap_boundary(
    bundle: dict[str, Any],
    signature: str,
    *,
    target_capability_contract: dict[str, Any] | None,
) -> tuple[str, str]:
    """Return the deterministic gap kind and insertion boundary for a signature."""
    available: set[str] = set()
    steps = [
        step for step in bundle.get("composition_steps", []) if isinstance(step, dict)
    ]
    for step in steps:
        mechanism_id = str(step.get("mechanism_id", ""))
        if any(
            isinstance(capability, dict)
            and capability.get("kind") != "primitive"
            and str(capability.get("signature_hash", "")) == signature
            and signature not in available
            for capability in _as_list(step.get("consumes"))
        ):
            return "mechanism_input", f"before:{mechanism_id}"
        available.update(_capability_by_signature(step.get("produces", [])))
    target_requirements = (
        _capability_by_signature(
            target_capability_contract.get("required_nonroutine_capabilities", [])
        )
        if target_capability_contract is not None
        else {}
    )
    if signature in target_requirements and steps:
        return (
            "target_requirement",
            f"after:{steps[-1].get('mechanism_id', '')}",
        )
    return "", ""


def _capability_by_signature(value: Any) -> dict[str, dict[str, Any]]:
    return {
        str(item.get("signature_hash", "")): item
        for item in _capabilities(value, default_kind="")
        if item.get("signature_hash")
    }


def _capability_lists_semantically_equal(left: Any, right: Any) -> bool:
    left_items = _capabilities(left, default_kind="")
    right_items = _capabilities(right, default_kind="")
    return [item.get("signature_hash") for item in left_items] == [
        item.get("signature_hash") for item in right_items
    ] and [item.get("provenance_refs") for item in left_items] == [
        item.get("provenance_refs") for item in right_items
    ] and [item.get("satisfied_by") for item in left_items] == [
        item.get("satisfied_by") for item in right_items
    ] and [item.get("epistemic_status") for item in left_items] == [
        item.get("epistemic_status") for item in right_items
    ]


def _capability_signature_lists_equal(left: Any, right: Any) -> bool:
    left_items = _capabilities(left, default_kind="")
    right_items = _capabilities(right, default_kind="")
    return [item.get("signature_hash") for item in left_items] == [
        item.get("signature_hash") for item in right_items
    ]


def _capability_contract_errors(
    value: Any,
    *,
    path: str,
    expected_kind: str | None = None,
) -> list[str]:
    errors: list[str] = []
    if not isinstance(value, list):
        return [f"{path} must be a list"]
    ids: dict[str, str] = {}
    signatures: set[str] = set()
    for index, capability in enumerate(value):
        item_path = f"{path}[{index}]"
        if not isinstance(capability, dict):
            errors.append(f"{item_path} must be an object")
            continue
        capability_id = str(capability.get("id", ""))
        statement = str(capability.get("statement", "")).strip()
        kind = str(capability.get("kind", ""))
        if not capability_id:
            errors.append(f"{item_path}.id is required")
        elif capability_id != _slug(capability_id):
            errors.append(f"{item_path}.id must be canonical snake_case")
        if not statement:
            errors.append(f"{item_path}.statement is required")
        elif statement != str(capability.get("statement", "")):
            errors.append(f"{item_path}.statement must not have surrounding whitespace")
        if kind not in CAPABILITY_KINDS:
            errors.append(f"{item_path}.kind is invalid")
        elif expected_kind is not None and kind != expected_kind:
            errors.append(f"{item_path}.kind must be {expected_kind}")
        epistemic_status = str(capability.get("epistemic_status", ""))
        if epistemic_status not in EPISTEMIC_STATUSES:
            errors.append(f"{item_path}.epistemic_status is invalid")
        elif kind == "primitive" and epistemic_status != "primitive":
            errors.append(f"{item_path}.epistemic_status must be primitive")
        elif kind == "mechanism_output" and epistemic_status == "primitive":
            errors.append(
                f"{item_path}.mechanism_output cannot have primitive epistemic status"
            )
        expected_signature = capability_signature_hash(capability)
        signature = str(capability.get("signature_hash", ""))
        if not signature:
            errors.append(f"{item_path}.signature_hash is required")
        elif signature != expected_signature:
            errors.append(f"{item_path}.signature_hash is stale")
        refs = capability.get("provenance_refs")
        if not isinstance(refs, list) or not _unique_strings(refs):
            errors.append(f"{item_path}.provenance_refs is required")
        elif refs != _unique_strings(refs):
            errors.append(f"{item_path}.provenance_refs must be canonical and unique")
        satisfied_by = capability.get("satisfied_by")
        if not isinstance(satisfied_by, list):
            errors.append(f"{item_path}.satisfied_by must be explicit")
        elif satisfied_by != _unique_strings(satisfied_by):
            errors.append(f"{item_path}.satisfied_by must be canonical and unique")
        if capability_id in ids and ids[capability_id] != expected_signature:
            errors.append(
                f"{path} reuses capability ID {capability_id!r} with different semantics"
            )
        ids[capability_id] = expected_signature
        if expected_signature in signatures:
            errors.append(f"{path} duplicates capability signature {expected_signature!r}")
        signatures.add(expected_signature)
    return errors


def _semantic_hash_errors(
    artifact: dict[str, Any], hash_field: str, label: str
) -> list[str]:
    stored = str(artifact.get(hash_field, ""))
    if not stored:
        return [f"{hash_field} is required"]
    if stored != canonical_hash(artifact):
        return [f"{label} semantic hash is stale"]
    return []


def _target_contract_reference(
    target_capability_contract: dict[str, Any],
) -> dict[str, str]:
    return {
        "id": str(target_capability_contract.get("id", "")),
        "revision_hash": str(
            target_capability_contract.get(
                "target_capability_contract_revision_hash", ""
            )
        ),
    }


def _target_contract_provenance_ref(
    target_capability_contract: dict[str, Any],
) -> str:
    contract_id = str(target_capability_contract.get("id", ""))
    revision = int(target_capability_contract.get("revision", 0) or 0)
    if not contract_id or revision < 1:
        return ""
    return f"target_capability_contract:{contract_id}@revision:{revision}"


def _normalize_provenance_records(value: Any, *, text_field: str) -> list[Any]:
    if not isinstance(value, list):
        return []
    out: list[Any] = []
    for item in value:
        if not isinstance(item, dict):
            out.append(copy.deepcopy(item))
            continue
        out.append(
            {
                "id": str(item.get("id", "")),
                text_field: str(item.get(text_field, "")),
                "provenance_refs": _unique_strings(item.get("provenance_refs")),
                **_optional_latex(item),
            }
        )
    return out


def _normalize_target(
    value: Any,
    *,
    condition_field: str,
    extra_record_field: str | None = None,
) -> dict[str, Any]:
    raw = dict(value) if isinstance(value, dict) else {}
    out = copy.deepcopy(raw)
    out["id"] = str(raw.get("id", ""))
    out["statement"] = str(raw.get("statement", ""))
    out["predicate"] = str(raw.get("predicate") or raw.get("statement", "")).strip()
    out["domain"] = str(raw.get("domain", "")).strip()
    out["quantifiers"] = _normalize_quantifiers(raw.get("quantifiers", []))
    out["provenance_refs"] = _unique_strings(raw.get("provenance_refs"))
    out[condition_field] = _normalize_provenance_records(
        raw.get(condition_field), text_field="statement"
    )
    if extra_record_field is not None:
        out["mode"] = str(raw.get("mode") or "negated_predicate_witness").strip().lower()
        out["negated_predicate"] = str(
            raw.get("negated_predicate")
            or f"not ({out['predicate']})"
        ).strip()
        out["shared_assumptions"] = _normalize_typed_records(
            raw.get("shared_assumptions", []), default_type="assumption"
        )
        out[extra_record_field] = _normalize_provenance_records(
            raw.get(extra_record_field), text_field="statement"
        )
    return out


def _provenance_record_errors(
    value: Any,
    *,
    path: str,
    text_field: str,
) -> list[str]:
    if not isinstance(value, list):
        return [f"{path} must be a list"]
    errors: list[str] = []
    seen: set[str] = set()
    for index, item in enumerate(value):
        item_path = f"{path}[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{item_path} must be an object")
            continue
        item_id = str(item.get("id", ""))
        if not item_id:
            errors.append(f"{item_path}.id is required")
        elif item_id in seen:
            errors.append(f"{path} duplicates record ID {item_id!r}")
        seen.add(item_id)
        if not _has_value(item.get(text_field)):
            errors.append(f"{item_path}.{text_field} is required")
        if not isinstance(item.get("provenance_refs"), list) or not _unique_strings(
            item.get("provenance_refs")
        ):
            errors.append(f"{item_path}.provenance_refs is required")
    return errors


def _typed_context_errors(value: Any, *, path: str) -> list[str]:
    if not isinstance(value, dict):
        return [f"{path} must be an object"]
    errors: list[str] = []
    variables = value.get("variables")
    variable_ids: set[str] = set()
    if not isinstance(variables, list):
        errors.append(f"{path}.variables must be an array")
    else:
        for index, item in enumerate(variables):
            item_path = f"{path}.variables[{index}]"
            if not isinstance(item, dict):
                errors.append(f"{item_path} must be an object")
                continue
            identifier = str(item.get("id", ""))
            if not identifier or identifier in variable_ids:
                errors.append(f"{item_path}.id must be unique and nonempty")
            variable_ids.add(identifier)
            if str(item.get("role", "")) not in FORMAL_VARIABLE_ROLES:
                errors.append(f"{item_path}.role is invalid")
            for field in ("sort", "domain"):
                if not _has_value(item.get(field)):
                    errors.append(f"{item_path}.{field} is required")
            variable_quantifier = str(item.get("quantifier", ""))
            if variable_quantifier and variable_quantifier not in QUANTIFIER_KINDS:
                errors.append(f"{item_path}.quantifier is invalid")
    quantifiers = value.get("quantifiers")
    if not isinstance(quantifiers, list):
        errors.append(f"{path}.quantifiers must be an array")
    else:
        seen_quantifiers: set[tuple[str, str, str]] = set()
        for index, item in enumerate(quantifiers):
            item_path = f"{path}.quantifiers[{index}]"
            if not isinstance(item, dict):
                errors.append(f"{item_path} must be an object")
                continue
            kind = str(item.get("kind", ""))
            variable = str(item.get("variable", ""))
            domain = str(item.get("domain", ""))
            if kind not in QUANTIFIER_KINDS:
                errors.append(f"{item_path}.kind is invalid")
            if not _has_value(variable):
                errors.append(f"{item_path}.variable is required")
            elif variable not in variable_ids:
                errors.append(f"{item_path}.variable must reference a declared variable")
            if not _has_value(domain):
                errors.append(f"{item_path}.domain is required")
            quantifier_key = (kind, variable, domain)
            if quantifier_key in seen_quantifiers:
                errors.append(f"{item_path} duplicates an earlier quantifier")
            seen_quantifiers.add(quantifier_key)
    for field in ("domains", "definitions", "assumptions"):
        records = value.get(field)
        if not isinstance(records, list):
            errors.append(f"{path}.{field} must be an array")
            continue
        seen_record_ids: set[str] = set()
        for index, item in enumerate(records):
            item_path = f"{path}.{field}[{index}]"
            if not isinstance(item, dict):
                errors.append(f"{item_path} must be an object")
                continue
            identifier = str(item.get("id", ""))
            if not identifier or identifier in seen_record_ids:
                errors.append(f"{item_path}.id must be unique and nonempty")
            seen_record_ids.add(identifier)
            text_key = "definition" if field == "definitions" else "statement"
            if not _has_value(item.get(text_key)):
                errors.append(f"{item_path}.{text_key} is required")
    return errors


def _formal_context_assumption_errors(
    value: Any,
    primitive_capabilities: Any,
    *,
    path: str,
) -> list[str]:
    """Ensure context assumptions are authorized primitive facts only.

    A formal context is shared notation, not an escape hatch for inserting a
    mechanism output, the target predicate, or a desired certificate as an
    untracked premise.  Matching uses the complete capability signature and
    requires the primitive's raw-seed provenance.
    """
    if not isinstance(value, dict):
        return []
    statements = {
        str(item.get("statement", "")).strip(): item
        for item in _as_list(primitive_capabilities)
        if isinstance(item, dict) and str(item.get("statement", "")).strip()
    }
    errors: list[str] = []
    for index, assumption in enumerate(_as_list(value.get("assumptions"))):
        item_path = f"{path}.assumptions[{index}]"
        if not isinstance(assumption, dict):
            continue
        statement = str(assumption.get("statement", "")).strip()
        if not statement:
            continue
        match = statements.get(statement)
        if match is None:
            errors.append(
                f"{item_path} must match a frozen primitive capability; "
                "mechanism outputs and target predicates are not authorized assumptions"
            )
            continue
        expected_refs = set(_unique_strings(match.get("provenance_refs")))
        actual_refs = set(_unique_strings(assumption.get("provenance_refs")))
        if expected_refs and actual_refs != expected_refs:
            errors.append(
                f"{item_path}.provenance_refs must exactly match the primitive raw-seed provenance"
            )
        if assumption.get("kind") not in (None, "", "assumption"):
            errors.append(f"{item_path}.kind must be assumption when supplied")
        signature = str(assumption.get("signature_hash", "")).strip()
        if signature and signature != str(match.get("signature_hash", "")):
            errors.append(f"{item_path}.signature_hash does not match the primitive capability")
    return errors


def _formal_context_authorization_errors(
    value: Any,
    *,
    primitive_capabilities: Any,
    path: str,
    allowed_provenance_refs: set[str] | None = None,
) -> list[str]:
    """Ensure formal assumptions are exact projections of frozen primitives.

    A typed context is not an authorization boundary by itself: a model could
    otherwise insert a target claim, mechanism output, or desired certificate
    as an ``assumption`` and simply attach a plausible-looking provenance
    label.  Assumptions therefore match a primitive capability by statement,
    domain, and quantifiers, and retain that primitive's provenance exactly.
    """
    if not isinstance(value, dict):
        return []
    primitives = [
        item
        for item in _as_list(primitive_capabilities)
        if isinstance(item, dict) and item.get("kind") == "primitive"
    ]
    registry: dict[tuple[str, str, tuple[tuple[str, str, str], ...]], list[dict[str, Any]]] = {}
    for primitive in primitives:
        key = (
            str(primitive.get("statement", "")).strip(),
            str(primitive.get("domain", "")).strip(),
            tuple(
                (
                    str(item.get("kind", "")),
                    str(item.get("variable", "")),
                    str(item.get("domain", "")),
                )
                for item in _canonical_quantifiers(primitive.get("quantifiers", []))
            ),
        )
        registry.setdefault(key, []).append(primitive)
    errors: list[str] = []
    for index, assumption in enumerate(_as_list(value.get("assumptions"))):
        item_path = f"{path}.assumptions[{index}]"
        if not isinstance(assumption, dict):
            continue
        statement = str(assumption.get("statement", "")).strip()
        domain = str(assumption.get("domain", "")).strip()
        quantifiers = tuple(
            (
                str(item.get("kind", "")),
                str(item.get("variable", "")),
                str(item.get("domain", "")),
            )
            for item in _canonical_quantifiers(assumption.get("quantifiers", []))
        )
        matches = registry.get((statement, domain, quantifiers), [])
        if not matches:
            errors.append(
                f"{item_path} must match a frozen primitive capability; "
                "target claims, mechanism outputs, and certificates cannot be assumptions"
            )
            continue
        if str(assumption.get("mathematical_type", "")) not in {
            "assumption",
            "assertion",
        }:
            errors.append(
                f"{item_path}.mathematical_type must describe an assumption, not a derived result"
            )
        primitive_refs = _unique_strings(matches[0].get("provenance_refs"))
        refs = _unique_strings(assumption.get("provenance_refs"))
        if refs != primitive_refs:
            errors.append(
                f"{item_path}.provenance_refs must equal the matched primitive provenance"
            )
        if allowed_provenance_refs is not None and not set(refs) <= allowed_provenance_refs:
            errors.append(
                f"{item_path}.provenance_refs contains an unauthorized source reference"
            )
    return errors


def _target_reduction_binding_errors(
    value: Any,
    *,
    capabilities: Any,
    open_obligations: Any,
    target_statement: str,
    path: str,
) -> list[str]:
    """Bind reduction-DAG nodes and edge obligations to declared records."""
    if not isinstance(value, dict):
        return []
    capability_by_id = {
        str(item.get("id")): item
        for item in _capabilities(capabilities, default_kind="")
        if item.get("id")
    }
    obligation_by_id = {
        str(item.get("id")): item
        for item in _as_list(open_obligations)
        if isinstance(item, dict) and item.get("id")
    }
    output_by_id: dict[str, dict[str, Any]] = {}
    for obligation in obligation_by_id.values():
        for output in _as_list(obligation.get("outputs")):
            if isinstance(output, dict) and output.get("id"):
                output_by_id[str(output["id"])] = output
    nodes = value.get("nodes") if isinstance(value.get("nodes"), list) else []
    edges = value.get("edges") if isinstance(value.get("edges"), list) else []
    errors: list[str] = []
    node_by_id = {
        str(item.get("id")): item
        for item in nodes
        if isinstance(item, dict) and item.get("id")
    }
    for index, node in enumerate(nodes):
        if not isinstance(node, dict):
            continue
        item_path = f"{path}.nodes[{index}]"
        kind = str(node.get("kind", ""))
        node_id = str(node.get("id", ""))
        if kind == "target":
            if node.get("capability_id"):
                errors.append(f"{item_path}.capability_id must be empty for the target node")
            if target_statement and str(node.get("statement", "")).strip() != target_statement.strip():
                errors.append(f"{item_path}.statement must match the frozen target claim")
            continue
        capability_id = str(node.get("capability_id") or node_id)
        capability = capability_by_id.get(capability_id)
        obligation = obligation_by_id.get(capability_id)
        output = output_by_id.get(capability_id)
        if kind == "primitive":
            if capability is None or capability.get("kind") != "primitive":
                errors.append(f"{item_path} must reference a declared primitive capability")
            else:
                if str(node.get("statement", "")).strip() != str(capability.get("statement", "")).strip():
                    errors.append(f"{item_path}.statement changes the primitive capability")
                if _unique_strings(node.get("provenance_refs")) != _unique_strings(capability.get("provenance_refs")):
                    errors.append(f"{item_path}.provenance_refs changes the primitive capability")
        elif kind in {"mechanism_output", "unresolved_core"}:
            if capability is None or capability.get("kind") != kind:
                label = "mechanism output" if kind == "mechanism_output" else "unresolved core"
                errors.append(f"{item_path} must reference a declared {label} capability")
            else:
                if str(node.get("statement", "")).strip() != str(capability.get("statement", "")).strip():
                    errors.append(f"{item_path}.statement changes the {kind} capability")
                if _unique_strings(node.get("provenance_refs")) != _unique_strings(capability.get("provenance_refs")):
                    errors.append(f"{item_path}.provenance_refs changes the {kind} capability")
        elif kind == "open_obligation":
            expected = obligation or output
            if expected is None:
                errors.append(f"{item_path} must reference a declared open obligation or its output")
            else:
                expected_statement = expected.get("statement", "")
                if obligation is not None:
                    expected_statement = obligation.get("statement", expected_statement)
                if str(node.get("statement", "")).strip() != str(expected_statement).strip():
                    errors.append(f"{item_path}.statement changes the open obligation")
        else:
            # _target_reduction_errors reports the invalid kind; keep binding
            # diagnostics focused on recognized node classes.
            continue
    target_ids = {
        node_id for node_id, item in node_by_id.items() if item.get("kind") == "target"
    }
    known_obligation_ids = set(obligation_by_id) | set(output_by_id) | set(capability_by_id)
    for index, edge in enumerate(edges):
        if not isinstance(edge, dict):
            continue
        item_path = f"{path}.edges[{index}]"
        conclusion = str(edge.get("conclusion", ""))
        obligation_id = str(edge.get("obligation", ""))
        if conclusion not in node_by_id:
            continue
        conclusion_node = node_by_id[conclusion]
        if conclusion_node.get("kind") == "target":
            if obligation_id not in {"target_projection", *known_obligation_ids}:
                errors.append(f"{item_path}.obligation must identify target_projection or a declared obligation")
        elif obligation_id not in {conclusion, *known_obligation_ids}:
            errors.append(f"{item_path}.obligation must bind to its conclusion or a declared obligation")
        if conclusion_node.get("kind") in {"primitive", "target"} and conclusion_node.get("kind") == "primitive":
            errors.append(f"{item_path} cannot derive a primitive node")
        premise_ids = [str(item) for item in _as_list(edge.get("premises"))]
        if target_ids and conclusion in target_ids and any(item in target_ids for item in premise_ids):
            errors.append(f"{item_path} cannot use the target node as a premise")
    return errors


def _open_obligation_errors(value: Any, *, path: str) -> list[str]:
    if not isinstance(value, list):
        return [f"{path} must be an array"]
    errors: list[str] = []
    seen: set[str] = set()
    for index, item in enumerate(value):
        item_path = f"{path}[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{item_path} must be an object")
            continue
        identifier = str(item.get("id", ""))
        if not identifier or identifier in seen:
            errors.append(f"{item_path}.id must be unique and nonempty")
        seen.add(identifier)
        if str(item.get("type", "")) not in OPEN_OBLIGATION_TYPES:
            errors.append(f"{item_path}.type is invalid")
        if str(item.get("status", "")) not in OPEN_OBLIGATION_STATUSES:
            errors.append(f"{item_path}.status is invalid")
        if str(item.get("epistemic_status", "")) != "open_obligation":
            errors.append(f"{item_path}.epistemic_status must be open_obligation")
        if not _has_value(item.get("statement")):
            errors.append(f"{item_path}.statement is required")
        if not isinstance(item.get("provenance_refs"), list):
            errors.append(f"{item_path}.provenance_refs must be an array")
        errors.extend(_capability_contract_errors(item.get("inputs", []), path=f"{item_path}.inputs"))
        errors.extend(_capability_contract_errors(item.get("outputs", []), path=f"{item_path}.outputs"))
        if not item.get("outputs"):
            errors.append(f"{item_path}.outputs must name the open result")
        elif any(
            output.get("epistemic_status") != "open_obligation"
            for output in item.get("outputs", [])
            if isinstance(output, dict)
        ):
            errors.append(
                f"{item_path}.outputs must have open_obligation epistemic status"
            )
        errors.extend(_provenance_record_errors(item.get("validation_conditions", []), path=f"{item_path}.validation_conditions", text_field="statement"))
    if len(value) > 12:
        errors.append(f"{path} may contain at most twelve obligations")
    return errors


def _target_reduction_errors(value: Any, *, path: str) -> list[str]:
    if not isinstance(value, dict):
        return [f"{path} must be an object"]
    errors: list[str] = []
    nodes = value.get("nodes")
    edges = value.get("edges")
    if not isinstance(nodes, list) or not nodes:
        errors.append(f"{path}.nodes must be a nonempty array")
        nodes = []
    if not isinstance(edges, list):
        errors.append(f"{path}.edges must be an array")
        edges = []
    node_ids = set()
    node_kind_by_id: dict[str, str] = {}
    node_by_id: dict[str, dict[str, Any]] = {}
    for index, item in enumerate(nodes):
        item_path = f"{path}.nodes[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{item_path} must be an object")
            continue
        node_id = str(item.get("id", ""))
        if not node_id or node_id in node_ids:
            errors.append(f"{item_path}.id must be unique and nonempty")
        node_ids.add(node_id)
        node_by_id[node_id] = item
        node_kind_by_id[node_id] = str(item.get("kind", ""))
        node_kind = str(item.get("kind", ""))
        if node_kind not in (*CAPABILITY_KINDS, "open_obligation", "target"):
            errors.append(f"{item_path}.kind is invalid")
        if str(item.get("epistemic_status", "")) not in EPISTEMIC_STATUSES:
            errors.append(f"{item_path}.epistemic_status is invalid")
        if not _has_value(item.get("statement")):
            errors.append(f"{item_path}.statement is required")
        if not isinstance(item.get("provenance_refs"), list):
            errors.append(f"{item_path}.provenance_refs must be an array")
        if node_kind == "target" and str(item.get("capability_id", "")).strip():
            errors.append(f"{item_path}.target capability_id must be empty")
        elif node_kind != "target" and not _has_value(item.get("capability_id")):
            errors.append(f"{item_path}.capability_id is required for non-target nodes")
    target_ids = [
        node_id for node_id, kind in node_kind_by_id.items() if kind == "target"
    ]
    if len(target_ids) != 1:
        errors.append(f"{path}.nodes must contain exactly one target node")
    if not edges:
        errors.append(f"{path}.edges must be nonempty")
    adjacency: dict[str, set[str]] = {node_id: set() for node_id in node_ids}
    incoming: dict[str, set[str]] = {node_id: set() for node_id in node_ids}
    incoming_edges: set[str] = set()
    for index, item in enumerate(edges):
        item_path = f"{path}.edges[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{item_path} must be an object")
            continue
        premises = item.get("premises")
        if not isinstance(premises, list):
            errors.append(f"{item_path}.premises must be an array")
        elif any(str(entry) not in node_ids for entry in premises):
            errors.append(f"{item_path}.premises reference unknown nodes")
        elif any(str(entry) in target_ids for entry in premises):
            errors.append(f"{item_path}.target node cannot be used as a reduction premise")
        conclusion = str(item.get("conclusion", ""))
        if not conclusion:
            errors.append(f"{item_path}.conclusion is required")
        elif conclusion not in node_ids:
            errors.append(f"{item_path}.conclusion references an unknown node")
        elif isinstance(premises, list):
            incoming_edges.add(conclusion)
            if conclusion in {str(entry) for entry in premises}:
                errors.append(f"{item_path} contains a self dependency")
            for premise in premises:
                premise_id = str(premise)
                if premise_id in node_ids:
                    adjacency[premise_id].add(conclusion)
                    incoming[conclusion].add(premise_id)
        if not _has_value(item.get("obligation")):
            errors.append(f"{item_path}.obligation is required")
        if not _has_value(item.get("statement")):
            errors.append(f"{item_path}.statement is required")
        if not isinstance(item.get("provenance_refs"), list):
            errors.append(f"{item_path}.provenance_refs must be an array")
        elif conclusion in node_ids and conclusion not in target_ids:
            obligation = str(item.get("obligation", "")).strip()
            if obligation not in node_ids and obligation != "target_projection":
                errors.append(
                    f"{item_path}.obligation must bind to the concluded capability or open obligation"
                )
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node_id: str) -> bool:
        if node_id in visiting:
            return False
        if node_id in visited:
            return True
        visiting.add(node_id)
        for successor in adjacency.get(node_id, set()):
            if not visit(successor):
                return False
        visiting.remove(node_id)
        visited.add(node_id)
        return True

    if any(not visit(node_id) for node_id in node_ids if node_id not in visited):
        errors.append(f"{path} must be acyclic")
    if len(target_ids) == 1:
        target_id = target_ids[0]
        if target_id not in incoming_edges:
            errors.append(f"{path} target node must have an incoming reduction edge")
        roots = [
            node_id
            for node_id, kind in node_kind_by_id.items()
            if kind in {"mechanism_output", "open_obligation"}
            and str(node_by_id.get(node_id, {}).get("epistemic_status", ""))
            != "established"
            and node_id not in incoming_edges
        ]
        for node_id in roots:
            errors.append(
                f"{path} {node_kind_by_id.get(node_id, 'derivable')} node {node_id!r} "
                "must have an incoming reduction edge"
            )
        reverse_reachable = {target_id}
        changed = True
        while changed:
            changed = False
            for node_id, successors in adjacency.items():
                if node_id not in reverse_reachable and successors & reverse_reachable:
                    reverse_reachable.add(node_id)
                    changed = True
        unused = sorted(
            node_id
            for node_id, kind in node_kind_by_id.items()
            if kind in {"mechanism_output", "open_obligation"}
            and node_id not in reverse_reachable
        )
        if unused:
            errors.append(
                f"{path} has non-target-relevant capability nodes {unused!r}"
            )
    return errors


def _value_contract_errors(value: Any, *, path: str) -> list[str]:
    if not isinstance(value, dict):
        return [f"{path} must be an object"]
    errors: list[str] = []
    for field in (
        "contribution_type",
        "closest_result_delta",
        "positive_outcome_value",
        "negative_outcome_value",
        "raw_seed_progress_measure",
    ):
        if not _has_value(value.get(field)):
            errors.append(f"{path}.{field} is required")
    for field in ("degenerate_outcomes", "source_evidence_refs"):
        if not isinstance(value.get(field), list):
            errors.append(f"{path}.{field} must be an array")
    return errors


def _difficulty_contract_errors(value: Any, *, path: str) -> list[str]:
    if not isinstance(value, dict):
        return [f"{path} must be an object"]
    errors: list[str] = []
    for field in ("target_band", "expected_bottleneck", "smallest_progress_certificate"):
        if not _has_value(value.get(field)):
            errors.append(f"{path}.{field} is required")
    for field in ("known_prerequisites", "too_easy_signals", "too_hard_signals"):
        if not isinstance(value.get(field), list):
            errors.append(f"{path}.{field} must be an array")
    for field in ("routine_step_budget", "nonroutine_obligation_count"):
        try:
            if int(value.get(field, 0)) < 0:
                errors.append(f"{path}.{field} must be nonnegative")
        except (TypeError, ValueError):
            errors.append(f"{path}.{field} must be an integer")
    if not isinstance(value.get("allowed_solver_resources"), dict):
        errors.append(f"{path}.allowed_solver_resources must be an object")
    return errors


def _prover_probe_receipt_errors(
    value: Any,
    *,
    record_id: str = "",
    record: dict[str, Any] | None = None,
) -> list[str]:
    """Validate the persisted hard-gate receipt without re-running a prover."""
    if not isinstance(value, dict):
        return ["accepted live semi-open task requires prover_probe receipt"]
    errors: list[str] = []
    if value.get("schema_version") != PROVER_PROBE_SCHEMA_VERSION:
        errors.append(
            "semi-open prover_probe.schema_version must be "
            f"{PROVER_PROBE_SCHEMA_VERSION}"
        )
    if record_id and str(value.get("record_id", "")) != record_id:
        errors.append("semi-open prover_probe.record_id must match the semi-open task")
    if record is not None and record.get("validation_mode") == "live":
        if value.get("validation_mode") != "live":
            errors.append(
                "accepted live semi-open task requires a live prover_probe receipt"
            )
    if record is not None:
        expected_hash = prover_probe_input_revision_hash(record)
        if not isinstance(value.get("input_revision_hash"), str) or not str(
            value.get("input_revision_hash", "")
        ).strip():
            errors.append("semi-open prover_probe.input_revision_hash is required")
        elif value["input_revision_hash"].strip() != expected_hash:
            errors.append(
                "semi-open prover_probe.input_revision_hash must match the candidate revision"
            )
        if value.get("validation_mode") not in {"dry_run", "live"}:
            errors.append("semi-open prover_probe.validation_mode must be dry_run or live")
        expected_views = prover_probe_view_receipts(record)
        if value.get("prover_views") != expected_views:
            errors.append(
                "semi-open prover_probe.prover_views must bind every current "
                f"{PROVER_VIEW_SCHEMA_VERSION} mode view"
            )
    requested = value.get("requested_counts")
    protocol = str(value.get("protocol") or "legacy")
    expected_counts = (
        {"blind": 1, "refute": 1, "assisted": 0}
        if protocol == "lean"
        else {"blind": 2, "refute": 2, "assisted": 1}
    )
    if not isinstance(requested, dict):
        errors.append("semi-open prover_probe.requested_counts must be an object")
    else:
        try:
            below_minimum = any(
                int(requested.get(mode, -1) or 0) < count
                for mode, count in expected_counts.items()
            )
            invalid_counts = any(
                isinstance(requested.get(mode), bool)
                or int(requested.get(mode, -1) or 0) < 0
                for mode in expected_counts
            )
        except (TypeError, ValueError):
            below_minimum = True
            invalid_counts = True
        if below_minimum:
            errors.append(
                "semi-open prover_probe does not meet the selected protocol minimums"
            )
        if invalid_counts:
            errors.append("semi-open prover_probe.requested_counts must contain nonnegative integers")
    attempts = value.get("attempts")
    parsed_counts: dict[str, int] | None = None
    if isinstance(requested, dict):
        try:
            parsed_counts = {
                mode: int(requested.get(mode, 0) or 0) for mode in expected_counts
            }
        except (TypeError, ValueError):
            # Keep the validator fail-closed without allowing malformed
            # counts to escape as an exception from this structural gate.
            parsed_counts = None
    expected_attempts = (
        sum(parsed_counts.values())
        if parsed_counts is not None
        else sum(expected_counts.values())
    )
    if not isinstance(attempts, list) or len(attempts) != expected_attempts:
        errors.append("semi-open prover_probe must persist every requested attempt")
    elif isinstance(requested, dict) and parsed_counts is not None:
        expected_by_mode = {
            mode: parsed_counts[mode] for mode in expected_counts
        }
        seen_indices: dict[str, set[int]] = {mode: set() for mode in expected_counts}
        named_bottlenecks: set[str] = set()
        progress_signal = False
        for index, attempt in enumerate(attempts):
            if not isinstance(attempt, dict):
                errors.append(f"semi-open prover_probe.attempts[{index}] must be an object")
                continue
            mode = str(attempt.get("mode", "")).strip().lower()
            if mode not in expected_counts:
                errors.append(f"semi-open prover_probe.attempts[{index}].mode is invalid")
                continue
            if str(attempt.get("validation_mode", "")) != str(
                value.get("validation_mode", "")
            ):
                errors.append(
                    f"semi-open prover_probe.attempts[{index}].validation_mode "
                    "must match the probe receipt"
                )
            try:
                attempt_index = int(attempt.get("index", 0))
            except (TypeError, ValueError):
                attempt_index = 0
            if attempt_index < 1 or attempt_index > expected_by_mode[mode]:
                errors.append(
                    f"semi-open prover_probe.attempts[{index}].index is invalid for {mode}"
                )
            elif attempt_index in seen_indices[mode]:
                errors.append(
                    f"semi-open prover_probe.attempts[{index}] duplicates its mode/index"
                )
            else:
                seen_indices[mode].add(attempt_index)
            outcome = str(attempt.get("outcome", "")).strip().lower()
            if outcome == "invalid":
                errors.append(f"semi-open prover_probe.attempts[{index}] is invalid")
            bottleneck = str(
                attempt.get(
                    "bottleneck_id" if protocol == "lean" else "named_bottleneck",
                    "",
                )
            ).strip()
            if bottleneck:
                named_bottlenecks.add(bottleneck)
            if str(attempt.get("first_step", "")).strip() or str(
                attempt.get("progress_certificate", "")
            ).strip():
                progress_signal = True
            if mode == "refute" and outcome == "counterexample_found":
                if not str(attempt.get("assumption_check", "")).strip():
                    errors.append(
                        f"semi-open prover_probe.attempts[{index}] counterexample lacks assumption_check"
                    )
        if any(
            len(seen_indices[mode]) != expected_by_mode[mode]
            for mode in expected_counts
        ):
            errors.append("semi-open prover_probe must cover every requested mode/index")
        difficult_open_policy = str(value.get("gate_policy", "")) in {
            "difficult_open_problem/v1",
            "difficult_open_problem/v2",
        }
        if not difficult_open_policy and len(named_bottlenecks) != 1:
            errors.append("semi-open prover_probe attempts must agree on one bottleneck")
        if not difficult_open_policy and not progress_signal:
            errors.append("semi-open prover_probe attempts must contain a progress signal")
    if value.get("gate_decision") != "pass":
        errors.append("semi-open prover_probe hard gate did not pass")
    if value.get("gate_failures") not in ([], None):
        errors.append("semi-open prover_probe has unresolved gate failures")
    hard_gate_failures = prover_probe_hard_gate_errors(
        value,
        difficulty_contract=record.get("difficulty_contract")
        if isinstance(record, dict) and isinstance(record.get("difficulty_contract"), dict)
        else None,
        open_obligations=record.get("open_obligations", [])
        if isinstance(record, dict)
        else None,
    )
    errors.extend(
        f"semi-open prover_probe hard gate receipt is inconsistent: {failure}"
        for failure in hard_gate_failures
    )
    return errors


def _bundle_capability_signatures(bundle: dict[str, Any]) -> list[str]:
    return list(
        dict.fromkeys(
            str(capability.get("signature_hash", ""))
            for step in bundle.get("composition_steps", [])
            if isinstance(step, dict)
            for field in ("consumes", "produces")
            for capability in _as_list(step.get(field))
            if isinstance(capability, dict) and capability.get("signature_hash")
        )
    )


def _known_provenance_refs(
    bundle: dict[str, Any],
    mechanisms: list[dict[str, Any]],
    *,
    target_capability_contract: dict[str, Any] | None,
    frontier_item: dict[str, Any] | None = None,
) -> set[str]:
    known = {
        f"bundle:{bundle.get('id', '')}@revision:{int(bundle.get('revision', 0) or 0)}",
        f"raw_seed:{bundle.get('raw_seed_id', '')}",
    }
    for mechanism in mechanisms:
        mechanism_id = str(mechanism.get("id", ""))
        revision = int(mechanism.get("revision", 0) or 0)
        known.add(f"mechanism:{mechanism_id}@revision:{revision}")
    if target_capability_contract is not None:
        known.add(_target_contract_provenance_ref(target_capability_contract))
        metadata = target_capability_contract.get("metadata")
        metadata = metadata if isinstance(metadata, dict) else {}
        anchor_reference = metadata.get("target_anchor_reference")
        anchor_reference = (
            anchor_reference if isinstance(anchor_reference, dict) else {}
        )
        anchor_id = str(anchor_reference.get("id", "")).strip()
        anchor_hash = str(anchor_reference.get("anchor_hash", "")).strip()
        if anchor_id and anchor_hash:
            known.add(f"target_anchor:{anchor_id}")
    if frontier_item is not None:
        known.add(frontier_item_provenance_ref(frontier_item))
    for artifact in (
        bundle,
        target_capability_contract,
        frontier_item,
        *mechanisms,
    ):
        known.update(_declared_source_refs(artifact))
    return {item for item in known if item}


def _declared_source_refs(artifact: Any) -> set[str]:
    """Return source locators explicitly authorized by a trusted parent artifact."""
    if not isinstance(artifact, dict):
        return set()
    refs: set[str] = set()
    for item in _as_list(artifact.get("evidence_ledger")):
        if isinstance(item, dict):
            refs.update(_unique_strings(item.get("source_refs")))
    return refs


def _allowed_theoremization_assumptions(
    mechanisms: list[dict[str, Any]],
) -> dict[str, set[str]]:
    allowed: dict[str, set[str]] = {}
    for mechanism in mechanisms:
        interface = (
            mechanism.get("interface")
            if isinstance(mechanism.get("interface"), dict)
            else {}
        )
        # Do not authorize free-text interface assumptions.  They are checked
        # as a contract violation in ``mechanism_contract_errors`` and must not
        # become theoremization premises merely because a caller skipped that
        # earlier gate.
        for capability in _as_list(interface.get("requires")):
            if not isinstance(capability, dict) or capability.get("kind") != "primitive":
                continue
            statement = str(capability.get("statement", "")).strip()
            if statement:
                allowed.setdefault(statement, set()).update(
                    _unique_strings(capability.get("provenance_refs"))
                )
    return allowed


def _iter_semi_open_provenance_refs(
    value: Any, path: str = "semi-open"
) -> list[tuple[str, list[str]]]:
    found: list[tuple[str, list[str]]] = []
    if isinstance(value, dict):
        for key, item in value.items():
            item_path = f"{path}.{key}"
            if key == "provenance_refs":
                found.append((item_path, _unique_strings(item)))
            else:
                found.extend(_iter_semi_open_provenance_refs(item, item_path))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found.extend(_iter_semi_open_provenance_refs(item, f"{path}[{index}]"))
    return found


def _stamp_revision(
    out: dict[str, Any], previous: dict[str, Any] | None, hash_field: str
) -> None:
    previous_revision = int((previous or {}).get("revision", 0) or 0)
    out["revision"] = previous_revision + 1
    out[hash_field] = canonical_hash(out)


def _capabilities(
    value: Any,
    *,
    default_kind: str = "mechanism_output",
    default_provenance_refs: list[str] | None = None,
) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    out: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            item = {}
        capability_id = _slug(item.get("id"))
        statement = str(item.get("statement", "")).strip()
        if not capability_id and statement:
            capability_id = _slug(statement)
        normalized = {
            "id": capability_id,
            "statement": statement,
            "kind": str(item.get("kind") or default_kind).strip(),
            "mathematical_type": str(
                item.get("mathematical_type") or item.get("type") or "assertion"
            ).strip(),
            "domain": str(item.get("domain", "")).strip(),
            "quantifiers": _normalize_quantifiers(item.get("quantifiers", [])),
            "epistemic_status": str(
                item.get("epistemic_status")
                or (
                    "primitive"
                    if str(item.get("kind") or default_kind).strip() == "primitive"
                    else "candidate"
                )
            ).strip().lower(),
            "provenance_refs": _unique_strings(
                item.get("provenance_refs") or default_provenance_refs or []
            ),
            "satisfied_by": _unique_strings(item.get("satisfied_by")),
        }
        normalized["signature_hash"] = capability_signature_hash(normalized)
        out.append(normalized)
    return _dedupe_capabilities(out)


def _dedupe_capabilities(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    positions: dict[str, int] = {}
    for item in items:
        key = str(item.get("signature_hash", "")) or capability_signature_hash(item)
        if not key:
            continue
        if key in positions:
            current = out[positions[key]]
            current["satisfied_by"] = _unique_strings(
                [*current.get("satisfied_by", []), *item.get("satisfied_by", [])]
            )
            current["provenance_refs"] = _unique_strings(
                [
                    *current.get("provenance_refs", []),
                    *item.get("provenance_refs", []),
                ]
            )
            continue
        positions[key] = len(out)
        out.append(item)
    return out


def _normalize_evidence(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [copy.deepcopy(item) for item in value if isinstance(item, dict)]


_EVIDENCE_STATUSES = {
    "source_proven",
    "source_gap",
    "proof_pattern_inferred",
    "directly_derived",
    "conjectural",
    "literature_risk",
    "unsupported",
}


def _evidence_ledger_errors(value: Any, *, path: str) -> list[str]:
    """Validate evidence records without pretending they prove the mathematics.

    This is deliberately a narrow structural gate: it checks that each record
    says what it supports, where its basis is, and what it does not establish.
    The mathematical critic still has to evaluate the claim itself.
    """
    if not isinstance(value, list):
        return [f"{path} must be a list"]
    errors: list[str] = []
    seen: set[str] = set()
    for index, item in enumerate(value):
        item_path = f"{path}[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{item_path} must be an object")
            continue
        record_id = str(item.get("id", "")).strip()
        if not record_id:
            errors.append(f"{item_path}.id is required")
        elif record_id in seen:
            errors.append(f"{path} duplicates record ID {record_id!r}")
        seen.add(record_id)
        claim = item.get("claim")
        if not isinstance(claim, str) or not claim.strip():
            errors.append(f"{item_path}.claim must be a nonempty string")
        status = str(item.get("status", "")).strip()
        if status not in _EVIDENCE_STATUSES:
            errors.append(f"{item_path}.status is invalid")
        for field in ("source_refs", "basis", "supports_fields"):
            field_value = item.get(field)
            if not isinstance(field_value, list):
                errors.append(f"{item_path}.{field} must be an array")
            elif any(not isinstance(entry, str) or not entry.strip() for entry in field_value):
                errors.append(f"{item_path}.{field} entries must be nonempty strings")
        limits = item.get("limits")
        if not isinstance(limits, str) or not limits.strip():
            errors.append(f"{item_path}.limits must be a nonempty string")
    return errors


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _unique_strings(value: Any) -> list[str]:
    if not isinstance(value, (list, tuple, set)):
        return []
    return list(dict.fromkeys(str(item).strip() for item in value if str(item).strip()))


def _slug(value: Any) -> str:
    text = re.sub(r"[^a-zA-Z0-9]+", "_", str(value or "").strip().lower()).strip("_")
    return text[:96]


def _positive_int(value: Any, default: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return max(1, default)
    return max(1, parsed)


def _nonnegative_int(value: Any, default: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return max(0, default)
    return max(0, parsed)


def _absolute_or_empty(value: Any) -> str:
    if not value:
        return ""
    return str(pathlib.Path(str(value)).expanduser().resolve())


def _is_absolute_path(value: Any) -> bool:
    return bool(str(value or "").strip()) and pathlib.Path(str(value)).is_absolute()


def _has_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, set, dict)):
        return bool(value)
    return True
