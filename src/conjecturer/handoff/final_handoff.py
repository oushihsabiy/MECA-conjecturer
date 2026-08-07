"""Generate paired prover-facing handoffs from an accepted task."""

from __future__ import annotations

import copy
import pathlib
import re
from collections.abc import Callable
from typing import Any

from conjecturer.infrastructure.io_utils import read_jsonl, write_json_file
from conjecturer.infrastructure.llm import call_llm
from conjecturer.infrastructure.prompt_loader import prompt_file_path
from conjecturer.pipeline.contracts import canonical_hash
from conjecturer.pipeline.direct_sop import strip_evidence_provenance
from conjecturer.pipeline.joint_projection import JOINT_PROJECTION_VERSION

from .distiller import distill_audit_record
from .hashing import projection_hash
from .renderers import render_latex_text

FINAL_SCHEMA_VERSION = "final_prover_handoff/v5"
FINAL_LINEAGE_SCHEMA_VERSION = "final_handoff_lineage_binding/v2"
FINAL_VARIANTS = ("blind", "assisted")
_DIRECT_HANDOFF_PROJECTION_VERSION = "direct_prover_handoff/v1"
_DIRECT_SOP_PROJECTION_VERSION = "direct_joint_candidate/v1"
_PROMPT_PIPELINE = "single_mechanism/multi_mechanism"
_PROMPT_FILE = "final_handoff.md"
_FIDELITY_PROMPT_FILE = "final_handoff_fidelity.md"
_FIDELITY_FIELDS = (
    "definitions",
    "assumptions",
    "quantifiers",
    "scope",
    "target_question",
    "positive_target",
    "refutation_target",
    "mechanism_hint",
)


def generate_final_handoff_pair(
    semi_open: dict[str, Any],
    *,
    source_file: str,
    dry_run: bool = False,
    generator: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
    fidelity_auditor: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Validate lineage and mathematical presentation fidelity before paired views."""
    canonical, failures = distill_audit_record(
        semi_open,
        source_file=source_file,
        dry_run=dry_run,
    )
    if failures:
        return {}, failures
    mechanism_context, mechanism_failures = _resolve_mechanism_context(
        semi_open,
        source_file=source_file,
    )
    if mechanism_failures:
        return {}, mechanism_failures
    bundle_ref = semi_open.get("mechanism_bundle_reference")
    bundle_ref = bundle_ref if isinstance(bundle_ref, dict) else {}
    mechanism_files = list(mechanism_context["projected_mechanism_files"])
    is_direct = canonical.get("projection_version") == (
        _DIRECT_HANDOFF_PROJECTION_VERSION
    )
    artifact_files: dict[str, Any] = {
        "semi_open_problem_tasks": source_file,
    }
    if not is_direct:
        artifact_files.update(
            {
                "mechanism_bundles": str(bundle_ref.get("record_file", "")),
                "mechanisms": mechanism_files,
            }
        )
    joint_files = list(mechanism_context["joint_mechanism_files"])
    if joint_files:
        artifact_files["joint_mechanisms"] = joint_files
    payload = {
        "stage": "final_handoff",
        "semi_open_problem_id": str(semi_open.get("id", "")),
        "projection_version": str(canonical.get("projection_version", "legacy")),
        "mechanism_ids": list(mechanism_context["projected_mechanism_ids"]),
        "joint_mechanism_ids": list(mechanism_context["joint_mechanism_ids"]),
        "artifact_files": artifact_files,
    }
    if not is_direct:
        payload["mechanism_bundle_id"] = str(bundle_ref.get("id", ""))
    if generator is not None:
        result = generator(
            str(prompt_file_path(_PROMPT_PIPELINE, _PROMPT_FILE)), payload
        )
    elif dry_run:
        result = _dry_run_presentation(
            canonical,
            mechanism_contract=mechanism_context["mechanism_contract"],
        )
    else:
        prompt = prompt_file_path(_PROMPT_PIPELINE, _PROMPT_FILE).read_text(
            encoding="utf-8"
        )
        result = call_llm(
            prompt,
            payload,
            system_prompt=(
                "You prepare a concise mathematical prover handoff. "
                "Read the referenced artifacts and return valid JSON only."
            ),
            role_key="final_handoff",
            profile="strong_high",
        )
    presentation, presentation_failures = _normalize_presentation(result)
    if presentation_failures:
        return {}, presentation_failures
    lineage_binding = _build_final_lineage_binding(
        canonical,
        mechanism_context=mechanism_context,
    )
    common = _common_final_record(
        canonical,
        presentation,
        lineage_binding=lineage_binding,
    )
    fidelity_receipt, fidelity_failures = _audit_presentation_fidelity(
        common,
        mechanism_contract=mechanism_context["mechanism_contract"],
        presentation=presentation,
        source_file=source_file,
        dry_run=dry_run,
        auditor=fidelity_auditor,
    )
    if fidelity_failures:
        return {}, fidelity_failures
    common["fidelity_receipt"] = fidelity_receipt
    core_hash = projection_hash(common)
    views: dict[str, dict[str, Any]] = {}
    for variant in FINAL_VARIANTS:
        view = {
            **copy.deepcopy(common),
            "id": f"{canonical.get('id', '')}__final_{variant}",
            "schema_version": FINAL_SCHEMA_VERSION,
            "variant": variant,
            "problem_core_hash": core_hash,
        }
        if variant == "assisted":
            view["mechanism_hint"] = presentation["mechanism_hint"]
            view["mechanism_hint_latex"] = presentation["mechanism_hint_latex"]
        view["final_projection_hash"] = projection_hash(view)
        views[variant] = view
    failures = gate_final_handoff_pair(views)
    return views, failures


def gate_final_handoff_pair(views: dict[str, dict[str, Any]]) -> list[str]:
    failures: list[str] = []
    if set(views) != set(FINAL_VARIANTS):
        return ["final handoff must contain blind and assisted views"]
    blind = views["blind"]
    assisted = views["assisted"]
    for variant, view in views.items():
        if view.get("schema_version") != FINAL_SCHEMA_VERSION:
            failures.append(
                f"{variant}.schema_version must be {FINAL_SCHEMA_VERSION}"
            )
        if view.get("variant") != variant:
            failures.append(f"{variant}.variant is stale")
        for field in (
            "id",
            "source_handoff_id",
            "source_canonical_projection_hash",
            "mechanism_contract_hash",
            "title",
            "problem_contract",
            "problem_presentation",
            "problem_core_hash",
            "final_projection_hash",
            "validation_mode",
            "acceptance_state",
            "lineage_binding",
            "fidelity_receipt",
        ):
            if not view.get(field):
                failures.append(f"{variant}.{field} is required")
        if view.get("final_projection_hash") != projection_hash(view):
            failures.append(f"{variant}.final_projection_hash is stale")
        if (
            str(view.get("validation_mode", "")),
            str(view.get("acceptance_state", "")),
        ) not in {
            ("live", "accepted"),
            ("dry_run", "schema_validated"),
        }:
            failures.append(
                f"{variant} final handoff trust labels are inconsistent"
            )
        failures.extend(
            _final_lineage_binding_failures(
                view.get("lineage_binding"), view=view
            )
        )
        failures.extend(
            _final_fidelity_receipt_failures(
                view.get("fidelity_receipt"),
                view=view,
            )
        )
    if "mechanism_hint" in blind:
        failures.append("blind final handoff must not contain mechanism_hint")
    if _contains_key(blind, "mechanism_contract"):
        failures.append("blind final handoff must not contain mechanism_contract")
    if not str(assisted.get("mechanism_hint", "")).strip():
        failures.append("assisted final handoff requires mechanism_hint")
    if blind.get("fidelity_receipt") != assisted.get("fidelity_receipt"):
        failures.append("final handoff views must share one fidelity receipt")
    assisted_hint_hash = projection_hash(
        {
            "markdown": assisted.get("mechanism_hint", ""),
            "latex": assisted.get("mechanism_hint_latex", ""),
        }
    )
    if (
        assisted.get("fidelity_receipt", {}).get("mechanism_hint_hash")
        != assisted_hint_hash
    ):
        failures.append("final handoff fidelity receipt mechanism hint is stale")
    blind_core = _pair_core(blind)
    assisted_core = _pair_core(assisted)
    if blind_core != assisted_core:
        failures.append("blind and assisted final handoffs must share one problem core")
    expected_core_hash = projection_hash(blind_core)
    if any(view.get("problem_core_hash") != expected_core_hash for view in views.values()):
        failures.append("final handoff problem_core_hash is stale")
    forbidden = ("record_file", "provenance_refs", "prover_probe")
    for variant, view in views.items():
        for token in forbidden:
            if _contains_key(view, token):
                failures.append(f"{variant} final handoff exposes {token}")
    return list(dict.fromkeys(failures))


def render_final_markdown(view: dict[str, Any]) -> str:
    presentation = view.get("problem_presentation", {})
    lines = [f"# {view.get('title', '')}", "", str(presentation.get("markdown", "")).strip()]
    if view.get("variant") == "assisted":
        lines.extend(
            [
                "",
                "## Mechanism hint",
                "",
                "The following is a candidate route, not an additional assumption.",
                "",
                str(view.get("mechanism_hint", "")).strip(),
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def render_final_latex(view: dict[str, Any]) -> str:
    presentation = view.get("problem_presentation", {})
    body = str(presentation.get("latex", "")).strip()
    hint = str(view.get("mechanism_hint_latex") or view.get("mechanism_hint", "")).strip()
    lines = [
        "\\documentclass[11pt]{article}",
        "\\usepackage{amsmath,amssymb,mathtools}",
        "\\usepackage[margin=1in]{geometry}",
        "\\begin{document}",
        f"\\section*{{{_latex_escape(str(view.get('title', '')))}}}",
        body,
    ]
    if view.get("variant") == "assisted":
        lines.extend(
            [
                "\\subsection*{Mechanism hint}",
                "The following is a candidate route, not an additional assumption.",
                hint,
            ]
        )
    lines.extend(["\\end{document}", ""])
    return "\n\n".join(lines)


def _common_final_record(
    canonical: dict[str, Any],
    presentation: dict[str, str],
    *,
    lineage_binding: dict[str, Any],
) -> dict[str, Any]:
    contract_fields = (
        "definitions",
        "assumptions",
        "target_question",
        "positive_target",
        "refutation_target",
        "scope_limits",
        "scope_constraints",
        "forbidden_shortcuts",
        "formal_context",
    )
    contract = {
        field: _without_provenance(copy.deepcopy(canonical.get(field)))
        for field in contract_fields
    }
    return {
        "source_handoff_id": str(canonical.get("id", "")),
        "source_canonical_projection_hash": str(
            lineage_binding.get("source_canonical_projection_hash", "")
        ),
        "mechanism_contract_hash": str(
            lineage_binding.get("mechanism_contract_hash", "")
        ),
        "title": str(canonical.get("title", "")),
        "problem_contract": contract,
        "problem_presentation": {
            "markdown": presentation["problem_markdown"],
            "latex": presentation["problem_latex"],
        },
        "validation_mode": str(canonical.get("validation_mode", "")),
        "acceptance_state": str(canonical.get("acceptance_state", "")),
        "lineage_binding": copy.deepcopy(lineage_binding),
    }


def _normalize_presentation(value: Any) -> tuple[dict[str, str], list[str]]:
    raw = value if isinstance(value, dict) else {}
    fields = (
        "problem_markdown",
        "problem_latex",
        "mechanism_hint",
        "mechanism_hint_latex",
    )
    out = {field: str(raw.get(field, "")).strip() for field in fields}
    failures = [f"final handoff generator must return {field}" for field in fields if not out[field]]
    if out["problem_latex"].count("\\begin{document}") or out["problem_latex"].count(
        "\\end{document}"
    ):
        failures.append("problem_latex must be a document body, not a complete document")
    generated_text = "\n".join(
        out[field]
        for field in (
            "problem_markdown",
            "problem_latex",
            "mechanism_hint",
            "mechanism_hint_latex",
        )
    )
    if re.search(
        r"(?:/(?:root|tmp|home)/\S+|\S+\.jsonl\b|record_file|revision_hash|provenance_refs)",
        generated_text,
    ):
        failures.append(
            "final handoff presentation exposes artifact paths or lineage metadata"
        )
    return out, failures


def _dry_run_presentation(
    canonical: dict[str, Any],
    *,
    mechanism_contract: dict[str, Any],
) -> dict[str, str]:
    """Build a deterministic schema fixture without making a model call."""

    theoremization = canonical.get("theoremization")
    theoremization = theoremization if isinstance(theoremization, dict) else {}
    positive = canonical.get("positive_target")
    positive = positive if isinstance(positive, dict) else {}
    refutation = canonical.get("refutation_target")
    refutation = refutation if isinstance(refutation, dict) else {}
    target_question = str(
        canonical.get("target_question")
        or theoremization.get("target_question")
        or positive.get("statement")
        or canonical.get("title")
        or "Resolve the stated mathematical problem."
    ).strip()
    positive_text = str(positive.get("statement", "")).strip()
    refutation_text = str(refutation.get("statement", "")).strip()
    markdown_parts = ["## Problem", "", target_question]
    if positive_text and positive_text != target_question:
        markdown_parts.extend(["", "### Positive target", "", positive_text])
    if refutation_text:
        markdown_parts.extend(["", "### Refutation target", "", refutation_text])
    problem_markdown = "\n".join(markdown_parts)
    problem_latex = "\\paragraph{Problem.} " + _escape_latex_text(target_question)

    route_steps: list[str] = []
    support_limits: list[str] = []
    for item in mechanism_contract.get("ordered_mechanisms", []):
        if not isinstance(item, dict):
            continue
        step = str(
            item.get("key_move")
            or item.get("first_nonroutine_step")
            or item.get("proof_object")
            or ""
        ).strip()
        if step:
            route_steps.append(step)
        boundary = item.get("support_boundary")
        boundary = boundary if isinstance(boundary, dict) else {}
        statement = str(boundary.get("noncoverage_statement", "")).strip()
        if statement:
            support_limits.append(statement)
    if route_steps:
        mechanism_hint = "Candidate route: " + " Then ".join(route_steps) + "."
    else:
        mechanism_hint = (
            "Candidate route: follow the ordered mechanism interfaces and preserve "
            "each dependency as an explicit proof obligation."
        )
    if support_limits:
        mechanism_hint += " Support boundary: " + support_limits[-1]
    return {
        "problem_markdown": problem_markdown,
        "problem_latex": problem_latex,
        "mechanism_hint": mechanism_hint,
        "mechanism_hint_latex": _escape_latex_text(mechanism_hint),
    }


def _escape_latex_text(value: str) -> str:
    return render_latex_text(value)


def _audit_presentation_fidelity(
    common: dict[str, Any],
    *,
    mechanism_contract: dict[str, Any],
    presentation: dict[str, str],
    source_file: str,
    dry_run: bool,
    auditor: Callable[[str, dict[str, Any]], dict[str, Any]] | None,
) -> tuple[dict[str, Any], list[str]]:
    record_id = str(common.get("source_handoff_id", ""))
    safe_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", record_id).strip("._-")
    source_path = pathlib.Path(source_file).expanduser().resolve()
    candidate_record = {
        "schema_version": "final_handoff_presentation_candidate/v3",
        "record_id": record_id,
        "problem_contract": copy.deepcopy(common.get("problem_contract", {})),
        "problem_presentation": copy.deepcopy(
            common.get("problem_presentation", {})
        ),
        "mechanism_contract": copy.deepcopy(mechanism_contract),
        "mechanism_hint": {
            "markdown": presentation["mechanism_hint"],
            "latex": presentation["mechanism_hint_latex"],
        },
    }
    candidate_path = (
        source_path.parent
        / "work"
        / "control"
        / "final_handoff_fidelity"
        / f"{safe_id or 'handoff'}-{projection_hash(candidate_record)[:12]}.json"
    )
    write_json_file(candidate_path, candidate_record)
    prompt_path = prompt_file_path(_PROMPT_PIPELINE, _FIDELITY_PROMPT_FILE)
    payload = {
        "stage": "final_handoff_fidelity",
        "record_id": record_id,
        "artifact_files": {
            "presentation_candidate": str(candidate_path.resolve()),
        },
    }
    if dry_run:
        raw = {
            "decision": "pass",
            "checked_fields": list(_FIDELITY_FIELDS),
            "omissions": [],
            "alterations": [],
            "unsupported_additions": [],
            "mechanism_leakage": [],
            "strongest_objection": (
                "Dry-run fixture checks the fidelity gate shape, not mathematical equivalence."
            ),
        }
    elif auditor is not None:
        raw = auditor(str(prompt_path), payload)
    else:
        raw = call_llm(
            prompt_path.read_text(encoding="utf-8"),
            payload,
            system_prompt=(
                "You independently audit whether a prover-facing presentation preserves "
                "the exact mathematical problem. Return valid JSON only."
            ),
            role_key="final_handoff_fidelity",
            profile="strong_high",
        )
    audit = _normalize_fidelity_audit(raw)
    failures = _fidelity_audit_failures(audit)
    receipt = _build_fidelity_receipt(
        record_id=record_id,
        candidate_record=candidate_record,
        audit=audit,
        validation_mode="dry_run" if dry_run else "live",
    )
    receipt_path = candidate_path.with_name(
        f"{safe_id or 'handoff'}-{receipt['receipt_hash'][:12]}-receipt.json"
    )
    write_json_file(receipt_path, receipt)
    return receipt, failures


def _normalize_fidelity_audit(value: Any) -> dict[str, Any]:
    raw = value if isinstance(value, dict) else {}
    return {
        "decision": str(raw.get("decision", "")).strip().lower(),
        "checked_fields": _string_items(raw.get("checked_fields")),
        "omissions": _string_items(raw.get("omissions")),
        "alterations": _string_items(raw.get("alterations")),
        "unsupported_additions": _string_items(raw.get("unsupported_additions")),
        "mechanism_leakage": _string_items(raw.get("mechanism_leakage")),
        "strongest_objection": str(raw.get("strongest_objection", "")).strip(),
    }


def _fidelity_audit_failures(audit: dict[str, Any]) -> list[str]:
    failures: list[str] = []
    if audit.get("decision") != "pass":
        failures.append(
            "final handoff fidelity audit did not pass: "
            + str(audit.get("strongest_objection") or "unspecified objection")
        )
    checked_fields = audit.get("checked_fields", [])
    if len(checked_fields) != len(_FIDELITY_FIELDS) or set(checked_fields) != set(
        _FIDELITY_FIELDS
    ):
        failures.append("final handoff fidelity audit did not check every required field")
    for field in (
        "omissions",
        "alterations",
        "unsupported_additions",
        "mechanism_leakage",
    ):
        for item in audit.get(field, []):
            failures.append(f"final handoff fidelity {field}: {item}")
    if not str(audit.get("strongest_objection", "")).strip():
        failures.append("final handoff fidelity audit requires a strongest objection")
    return list(dict.fromkeys(failures))


def _build_fidelity_receipt(
    *,
    record_id: str,
    candidate_record: dict[str, Any],
    audit: dict[str, Any],
    validation_mode: str,
) -> dict[str, Any]:
    issue_fields = (
        "omissions",
        "alterations",
        "unsupported_additions",
        "mechanism_leakage",
    )
    receipt = {
        "schema_version": "final_handoff_fidelity_receipt/v1",
        "record_id": record_id,
        "presentation_candidate_schema_version": str(
            candidate_record.get("schema_version", "")
        ),
        "presentation_candidate_hash": projection_hash(candidate_record),
        "problem_contract_hash": projection_hash(
            candidate_record.get("problem_contract", {})
        ),
        "problem_presentation_hash": projection_hash(
            candidate_record.get("problem_presentation", {})
        ),
        "mechanism_contract_hash": projection_hash(
            candidate_record.get("mechanism_contract", {})
        ),
        "mechanism_hint_hash": projection_hash(
            candidate_record.get("mechanism_hint", {})
        ),
        "decision": str(audit.get("decision", "")),
        "checked_fields": copy.deepcopy(audit.get("checked_fields", [])),
        "issue_counts": {
            field: len(audit.get(field, [])) for field in issue_fields
        },
        "audit_hash": projection_hash(audit),
        "audit": copy.deepcopy(audit),
        "validation_mode": validation_mode,
    }
    receipt["receipt_hash"] = _receipt_hash(receipt)
    return receipt


def _final_fidelity_receipt_failures(
    value: Any,
    *,
    view: dict[str, Any],
) -> list[str]:
    receipt = value if isinstance(value, dict) else {}
    failures: list[str] = []
    if receipt.get("schema_version") != "final_handoff_fidelity_receipt/v1":
        failures.append(
            "final handoff fidelity receipt schema_version must be "
            "final_handoff_fidelity_receipt/v1"
        )
    if str(receipt.get("record_id", "")) != str(
        view.get("source_handoff_id", "")
    ):
        failures.append("final handoff fidelity receipt record_id is stale")
    if (
        receipt.get("presentation_candidate_schema_version")
        != "final_handoff_presentation_candidate/v3"
    ):
        failures.append("final handoff fidelity receipt candidate schema is stale")
    for field in (
        "presentation_candidate_hash",
        "problem_contract_hash",
        "problem_presentation_hash",
        "mechanism_contract_hash",
        "mechanism_hint_hash",
        "audit_hash",
        "receipt_hash",
    ):
        if not re.fullmatch(r"[0-9a-f]{64}", str(receipt.get(field, ""))):
            failures.append(f"final handoff fidelity receipt {field} is invalid")
    if receipt.get("receipt_hash") != _receipt_hash(receipt):
        failures.append("final handoff fidelity receipt hash is stale")
    audit = receipt.get("audit")
    audit = audit if isinstance(audit, dict) else {}
    if receipt.get("audit_hash") != projection_hash(audit):
        failures.append("final handoff fidelity receipt audit hash is stale")
    failures.extend(_fidelity_audit_failures(audit))
    if receipt.get("decision") != "pass":
        failures.append("final handoff fidelity receipt did not pass")
    if set(receipt.get("checked_fields", [])) != set(_FIDELITY_FIELDS):
        failures.append("final handoff fidelity receipt checked fields are incomplete")
    issue_counts = receipt.get("issue_counts")
    if not isinstance(issue_counts, dict) or issue_counts != {
        "omissions": 0,
        "alterations": 0,
        "unsupported_additions": 0,
        "mechanism_leakage": 0,
    }:
        failures.append("final handoff fidelity receipt contains unresolved issues")
    if receipt.get("validation_mode") != view.get("validation_mode"):
        failures.append("final handoff fidelity receipt validation_mode is stale")
    if receipt.get("problem_contract_hash") != projection_hash(
        view.get("problem_contract", {})
    ):
        failures.append("final handoff fidelity receipt problem contract is stale")
    if receipt.get("problem_presentation_hash") != projection_hash(
        view.get("problem_presentation", {})
    ):
        failures.append("final handoff fidelity receipt presentation is stale")
    if receipt.get("mechanism_contract_hash") != view.get(
        "mechanism_contract_hash"
    ):
        failures.append("final handoff fidelity receipt mechanism contract is stale")
    return failures


def _build_final_lineage_binding(
    canonical: dict[str, Any],
    *,
    mechanism_context: dict[str, Any],
) -> dict[str, Any]:
    source_ref = canonical.get("source_semi_open_problem_reference")
    source_ref = source_ref if isinstance(source_ref, dict) else {}
    bundle_ref = canonical.get("mechanism_bundle_reference")
    bundle_ref = bundle_ref if isinstance(bundle_ref, dict) else {}
    target_ref = canonical.get("target_capability_contract_reference")
    target_ref = target_ref if isinstance(target_ref, dict) else {}
    frontier_ref = canonical.get("frontier_item_reference")
    frontier_ref = frontier_ref if isinstance(frontier_ref, dict) else {}
    projected_refs = [
        {
            "id": str(item.get("id", "")),
            "revision_hash": str(item.get("revision_hash", "")),
            "role": str(item.get("role", "")),
        }
        for item in canonical.get("mechanism_references", [])
        if isinstance(item, dict)
    ]
    is_direct = canonical.get("projection_version") == (
        _DIRECT_HANDOFF_PROJECTION_VERSION
    )
    if is_direct:
        artifact_bindings = [
            _lineage_reference(
                "candidate",
                canonical.get("candidate_reference"),
            ),
            _lineage_reference(
                "target_anchor",
                canonical.get("target_anchor_reference"),
                hash_field="anchor_hash",
            ),
            _lineage_reference(
                "coverage_assessment",
                canonical.get("coverage_assessment_reference"),
                hash_field="assessment_hash",
            ),
            _lineage_reference(
                "final_challenge",
                canonical.get("final_challenge_reference"),
                hash_field="challenge_hash",
            ),
        ]
        mechanism_bindings = [
            {
                "kind": "joint_mechanism",
                "id": str(item.get("id", "")),
                "revision_hash": str(item.get("revision_hash", "")),
                "role": str(item.get("role", "")),
            }
            for item in mechanism_context.get("joint_mechanism_revisions", [])
            if isinstance(item, dict)
        ]
        projection_kind = "direct_joint_candidate"
    else:
        artifact_bindings = [
            _lineage_reference("target_capability_contract", target_ref),
            _lineage_reference("frontier_item", frontier_ref),
            _lineage_reference("mechanism_bundle", bundle_ref),
        ]
        mechanism_bindings = [
            {"kind": "projected_mechanism", **item}
            for item in projected_refs
        ]
        mechanism_bindings.extend(
            {
                "kind": "joint_mechanism",
                "id": str(item.get("id", "")),
                "revision_hash": str(item.get("revision_hash", "")),
                "role": str(item.get("role", "")),
            }
            for item in mechanism_context.get("joint_mechanism_revisions", [])
            if isinstance(item, dict)
        )
        projection_kind = "legacy_mechanism_bundle"
    binding = {
        "schema_version": FINAL_LINEAGE_SCHEMA_VERSION,
        "projection_kind": projection_kind,
        "source_handoff_id": str(canonical.get("id", "")),
        "source_canonical_projection_hash": str(
            canonical.get("canonical_projection_hash", "")
        ),
        "mechanism_contract_hash": projection_hash(
            mechanism_context.get("mechanism_contract", {})
        ),
        "source_semi_open_problem": _lineage_reference(
            "semi_open_problem",
            source_ref,
        ),
        "artifact_bindings": artifact_bindings,
        "mechanism_bindings": mechanism_bindings,
        "compatibility_projection": str(
            mechanism_context.get("compatibility_projection", "")
        ),
    }
    binding["binding_hash"] = _receipt_hash(binding, hash_field="binding_hash")
    return binding


def _lineage_reference(
    kind: str,
    value: Any,
    *,
    hash_field: str = "revision_hash",
) -> dict[str, Any]:
    reference = value if isinstance(value, dict) else {}
    out: dict[str, Any] = {
        "kind": kind,
        "id": str(reference.get("id", "")),
        "revision_hash": str(reference.get(hash_field, "")),
    }
    revision = int(reference.get("revision", 0) or 0)
    if revision:
        out["revision"] = revision
    return out


def _final_lineage_binding_failures(
    value: Any, *, view: dict[str, Any]
) -> list[str]:
    binding = value if isinstance(value, dict) else {}
    failures: list[str] = []
    if binding.get("schema_version") != FINAL_LINEAGE_SCHEMA_VERSION:
        failures.append(
            "final handoff lineage binding schema_version must be "
            + FINAL_LINEAGE_SCHEMA_VERSION
        )
    if binding.get("binding_hash") != _receipt_hash(
        binding, hash_field="binding_hash"
    ):
        failures.append("final handoff lineage binding hash is stale")
    if binding.get("projection_kind") not in {
        "direct_joint_candidate",
        "legacy_mechanism_bundle",
    }:
        failures.append("final handoff lineage binding projection kind is invalid")
    if binding.get("source_handoff_id") != view.get("source_handoff_id"):
        failures.append("final handoff lineage binding source handoff is stale")
    if binding.get("source_canonical_projection_hash") != view.get(
        "source_canonical_projection_hash"
    ):
        failures.append("final handoff lineage binding canonical source is stale")
    if binding.get("mechanism_contract_hash") != view.get(
        "mechanism_contract_hash"
    ):
        failures.append("final handoff lineage binding mechanism contract is stale")
    source = binding.get("source_semi_open_problem")
    if _lineage_reference_failures(source, expected_kind="semi_open_problem"):
        failures.append("final handoff lineage binding source is incomplete")
    artifacts = binding.get("artifact_bindings")
    if not isinstance(artifacts, list) or not artifacts:
        failures.append("final handoff lineage binding requires source artifacts")
        artifacts = []
    elif any(_lineage_reference_failures(item) for item in artifacts):
        failures.append("final handoff lineage binding source artifacts are invalid")
    mechanisms = binding.get("mechanism_bindings")
    if not isinstance(mechanisms, list) or not mechanisms:
        failures.append("final handoff lineage binding requires mechanisms")
        mechanisms = []
    elif any(
        _lineage_reference_failures(item)
        or item.get("kind") not in {"projected_mechanism", "joint_mechanism"}
        or (
            item.get("role")
            and item.get("role") not in {"primary", "support"}
        )
        for item in mechanisms
    ):
        failures.append("final handoff lineage binding mechanisms are invalid")
    artifact_kinds = {
        str(item.get("kind", "")) for item in artifacts if isinstance(item, dict)
    }
    mechanism_kinds = {
        str(item.get("kind", "")) for item in mechanisms if isinstance(item, dict)
    }
    if binding.get("projection_kind") == "direct_joint_candidate":
        if artifact_kinds != {
            "candidate",
            "target_anchor",
            "coverage_assessment",
            "final_challenge",
        }:
            failures.append("direct final handoff lineage artifacts are incomplete")
        if mechanism_kinds != {"joint_mechanism"}:
            failures.append("direct final handoff must bind joint mechanisms directly")
        if binding.get("compatibility_projection"):
            failures.append("direct final handoff must not claim a compatibility projection")
    marker = str(binding.get("compatibility_projection", ""))
    if marker and marker != JOINT_PROJECTION_VERSION:
        failures.append("final handoff lineage binding projection version is unsupported")
    if marker and "joint_mechanism" not in mechanism_kinds:
        failures.append("joint final handoff lineage binding requires joint mechanisms")
    return failures


def _lineage_reference_failures(
    value: Any,
    *,
    expected_kind: str = "",
) -> list[str]:
    reference = value if isinstance(value, dict) else {}
    failures: list[str] = []
    if expected_kind and reference.get("kind") != expected_kind:
        failures.append("kind")
    if not str(reference.get("kind", "")).strip():
        failures.append("kind")
    if not str(reference.get("id", "")).strip():
        failures.append("id")
    if not re.fullmatch(r"[0-9a-f]{64}", str(reference.get("revision_hash", ""))):
        failures.append("revision_hash")
    return failures


def _receipt_hash(
    value: dict[str, Any],
    *,
    hash_field: str = "receipt_hash",
) -> str:
    payload = copy.deepcopy(value)
    payload.pop(hash_field, None)
    return projection_hash(payload)


def _string_items(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _resolve_mechanism_context(
    semi_open: dict[str, Any],
    *,
    source_file: str,
) -> tuple[dict[str, Any], list[str]]:
    if semi_open.get("projection_version") == _DIRECT_SOP_PROJECTION_VERSION:
        return _resolve_direct_mechanism_context(
            semi_open,
            source_file=source_file,
        )
    bundle_ref = semi_open.get("mechanism_bundle_reference")
    bundle_ref = bundle_ref if isinstance(bundle_ref, dict) else {}
    raw_refs = bundle_ref.get("mechanism_record_references", [])
    refs = [item for item in raw_refs if isinstance(item, dict)]
    ordered_ids = [
        str(item).strip()
        for item in bundle_ref.get("source_mechanism_ids", [])
        if str(item).strip()
    ]
    refs_by_id = {
        str(item.get("id", "")).strip(): item
        for item in refs
        if str(item.get("id", "")).strip()
    }
    if not ordered_ids:
        ordered_ids = list(refs_by_id)
    failures: list[str] = []
    if not ordered_ids:
        failures.append("final handoff requires at least one referenced mechanism")
    projected: list[dict[str, Any]] = []
    projected_files: list[str] = []
    record_cache: dict[str, list[dict[str, Any]]] = {}
    for mechanism_id in ordered_ids:
        reference = refs_by_id.get(mechanism_id)
        if reference is None:
            failures.append(
                f"final handoff mechanism {mechanism_id!r} has no record reference"
            )
            continue
        record_file = str(reference.get("record_file", "")).strip()
        if not record_file:
            failures.append(
                f"final handoff mechanism {mechanism_id!r} has no record file"
            )
            continue
        records, read_failures = _read_artifact_records(
            record_file, cache=record_cache, label="projected mechanism"
        )
        failures.extend(read_failures)
        matches = [
            item for item in records if str(item.get("id", "")) == mechanism_id
        ]
        if not matches:
            failures.append(
                f"final handoff cannot resolve projected mechanism {mechanism_id!r}"
            )
            continue
        projected.append(matches[-1])
        projected_files.append(str(pathlib.Path(record_file).expanduser().resolve()))
    if failures:
        return {}, list(dict.fromkeys(failures))

    semi_metadata = semi_open.get("metadata")
    semi_metadata = semi_metadata if isinstance(semi_metadata, dict) else {}
    projection_markers = {
        str(semi_metadata.get("compatibility_projection", "")).strip()
    }
    projection_markers.update(
        str(item["metadata"].get("compatibility_projection", "")).strip()
        for item in projected
        if isinstance(item.get("metadata"), dict)
    )
    projection_markers.discard("")
    is_joint_projection = any(
        marker.startswith("joint_frontier_mechanism/")
        for marker in projection_markers
    ) or any(
        isinstance((item.get("metadata") or {}).get("joint_mechanism_reference"), dict)
        for item in projected
        if isinstance(item.get("metadata"), dict)
    )
    if is_joint_projection and projection_markers != {JOINT_PROJECTION_VERSION}:
        return {}, [
            "joint final handoff requires a rebuilt "
            f"{JOINT_PROJECTION_VERSION} projection"
        ]

    joint_records: list[dict[str, Any]] = []
    joint_files: list[str] = []
    if is_joint_projection:
        seen_joint_ids: set[str] = set()
        for projected_record in projected:
            metadata = projected_record.get("metadata")
            metadata = metadata if isinstance(metadata, dict) else {}
            reference = metadata.get("joint_mechanism_reference")
            reference = reference if isinstance(reference, dict) else {}
            joint_id = str(reference.get("id", "")).strip()
            revision_hash = str(reference.get("revision_hash", "")).strip()
            record_file = str(reference.get("record_file", "")).strip()
            if not joint_id or not revision_hash or not record_file:
                failures.append(
                    f"projected mechanism {projected_record.get('id', '')!r} lacks an exact joint mechanism reference"
                )
                continue
            if joint_id in seen_joint_ids:
                failures.append(
                    f"joint mechanism {joint_id!r} is referenced more than once"
                )
                continue
            seen_joint_ids.add(joint_id)
            records, read_failures = _read_artifact_records(
                record_file, cache=record_cache, label="joint mechanism"
            )
            failures.extend(read_failures)
            matches = [
                item
                for item in records
                if str(item.get("id", "")) == joint_id
                and str(item.get("joint_mechanism_revision_hash", ""))
                == revision_hash
            ]
            if not matches:
                failures.append(
                    f"projected mechanism {projected_record.get('id', '')!r} has a stale joint mechanism reference"
                )
                continue
            joint_record = matches[-1]
            expected_joint_hash = canonical_hash(
                {
                    key: copy.deepcopy(value)
                    for key, value in joint_record.items()
                    if key not in {"joint_mechanism_revision_hash", "status"}
                }
            )
            if revision_hash != expected_joint_hash:
                failures.append(
                    f"joint mechanism {joint_id!r} has a stale semantic revision hash"
                )
                continue
            if metadata.get("joint_derivation_outline") != joint_record.get(
                "derived_steps", []
            ):
                failures.append(
                    f"projected mechanism {projected_record.get('id', '')!r} does not preserve the exact joint derivation outline"
                )
                continue
            projected_candidate_ref = metadata.get("joint_candidate_reference")
            projected_candidate_ref = (
                projected_candidate_ref
                if isinstance(projected_candidate_ref, dict)
                else {}
            )
            task_candidate_ref = semi_metadata.get("joint_candidate_reference")
            task_candidate_ref = (
                task_candidate_ref
                if isinstance(task_candidate_ref, dict)
                else {}
            )
            if task_candidate_ref and projected_candidate_ref != task_candidate_ref:
                failures.append(
                    f"projected mechanism {projected_record.get('id', '')!r} "
                    "has stale joint candidate lineage"
                )
                continue
            candidate_id = str(joint_record.get("candidate_id", ""))
            expected_candidate_id = str(task_candidate_ref.get("id", ""))
            if expected_candidate_id and candidate_id != expected_candidate_id:
                failures.append(
                    f"joint mechanism {joint_id!r} belongs to the wrong candidate"
                )
                continue
            mapping_failures = _projected_joint_mapping_failures(
                projected_record,
                joint_record,
            )
            if mapping_failures:
                failures.extend(mapping_failures)
                continue
            joint_records.append(joint_record)
            joint_files.append(str(pathlib.Path(record_file).expanduser().resolve()))
        seen_joint_ids: set[str] = set()
        for joint_record in joint_records:
            dependencies = [
                str(item)
                for item in joint_record.get("depends_on_mechanism_ids", [])
                if str(item)
            ]
            unresolved = [item for item in dependencies if item not in seen_joint_ids]
            if unresolved:
                failures.append(
                    f"joint mechanism {joint_record.get('id', '')!r} has unresolved or reordered dependencies {unresolved!r}"
                )
            seen_joint_ids.add(str(joint_record.get("id", "")))
        primary_positions = [
            index
            for index, item in enumerate(projected)
            if item.get("role") == "primary"
        ]
        if primary_positions != [len(projected) - 1]:
            failures.append(
                "joint final handoff requires exactly one terminal projected primary"
            )
    if failures:
        return {}, list(dict.fromkeys(failures))

    mechanism_contract = _mechanism_contract(
        projected,
        joint_records=joint_records if is_joint_projection else None,
    )
    return {
        "projected_mechanism_ids": ordered_ids,
        "projected_mechanism_files": list(dict.fromkeys(projected_files)),
        "joint_mechanism_ids": [str(item.get("id", "")) for item in joint_records],
        "joint_mechanism_revisions": [
            {
                "id": str(item.get("id", "")),
                "revision_hash": str(item.get("joint_mechanism_revision_hash", "")),
            }
            for item in joint_records
        ],
        "joint_mechanism_files": list(dict.fromkeys(joint_files)),
        "mechanism_contract": mechanism_contract,
        "compatibility_projection": (
            next(iter(projection_markers)) if projection_markers else ""
        ),
    }, []


def _resolve_direct_mechanism_context(
    semi_open: dict[str, Any],
    *,
    source_file: str,
) -> tuple[dict[str, Any], list[str]]:
    mechanisms = semi_open.get("supporting_joint_mechanisms")
    mechanisms = mechanisms if isinstance(mechanisms, list) else []
    summaries = [item for item in mechanisms if isinstance(item, dict)]
    failures: list[str] = []
    if not summaries:
        failures.append("direct final handoff requires at least one joint mechanism")
    if len(summaries) != len(mechanisms):
        failures.append("direct final handoff mechanisms must be objects")
    seen_ids: set[str] = set()
    for index, mechanism in enumerate(summaries):
        mechanism_id = str(mechanism.get("id", "")).strip()
        revision_hash = str(mechanism.get("revision_hash", "")).strip()
        role = str(mechanism.get("role", "")).strip()
        if not mechanism_id:
            failures.append(f"direct final handoff mechanism {index} has no id")
        elif mechanism_id in seen_ids:
            failures.append(
                f"direct final handoff mechanism {mechanism_id!r} is duplicated"
            )
        seen_ids.add(mechanism_id)
        if not re.fullmatch(r"[0-9a-f]{64}", revision_hash):
            failures.append(
                f"direct final handoff mechanism {mechanism_id!r} has an invalid revision"
            )
        if role not in {"primary", "support"}:
            failures.append(
                f"direct final handoff mechanism {mechanism_id!r} has an invalid role"
            )
    if failures:
        return {}, list(dict.fromkeys(failures))
    joint_file = (
        pathlib.Path(source_file).expanduser().resolve().parent
        / "joint_mechanisms.jsonl"
    )
    records, read_failures = _read_artifact_records(
        str(joint_file),
        cache={},
        label="direct joint mechanism",
    )
    failures.extend(read_failures)
    resolved: list[dict[str, Any]] = []
    seen_ids.clear()
    for summary in summaries:
        mechanism_id = str(summary.get("id", ""))
        revision_hash = str(summary.get("revision_hash", ""))
        matches = [item for item in records if str(item.get("id", "")) == mechanism_id]
        if len(matches) != 1:
            failures.append(
                f"direct final handoff cannot uniquely resolve joint mechanism {mechanism_id!r}"
            )
            continue
        mechanism = matches[0]
        stored_hash = str(mechanism.get("joint_mechanism_revision_hash", ""))
        expected_hash = canonical_hash(
            {
                key: copy.deepcopy(value)
                for key, value in mechanism.items()
                if key not in {"joint_mechanism_revision_hash", "status"}
            }
        )
        if revision_hash != stored_hash or stored_hash != expected_hash:
            failures.append(
                f"direct final handoff joint mechanism {mechanism_id!r} has a stale revision"
            )
            continue
        normalized_summary = copy.deepcopy(summary)
        normalized_summary.setdefault("depends_on_mechanism_ids", [])
        if normalized_summary != _direct_mechanism_summary(mechanism):
            failures.append(
                f"direct final handoff joint mechanism {mechanism_id!r} summary is stale"
            )
            continue
        dependencies = [
            str(item).strip()
            for item in mechanism.get("depends_on_mechanism_ids", [])
            if str(item).strip()
        ]
        unresolved = [item for item in dependencies if item not in seen_ids]
        if unresolved:
            failures.append(
                f"direct final handoff joint mechanism {mechanism_id!r} has unresolved or reordered dependencies {unresolved!r}"
            )
            continue
        seen_ids.add(mechanism_id)
        resolved.append(mechanism)
    primary_positions = [
        index
        for index, item in enumerate(resolved)
        if str(item.get("role", "")) == "primary"
    ]
    if resolved and primary_positions != [len(resolved) - 1]:
        failures.append(
            "direct final handoff requires exactly one terminal primary mechanism"
        )
    if failures:
        return {}, list(dict.fromkeys(failures))
    return {
        "projected_mechanism_ids": [str(item.get("id", "")) for item in resolved],
        "projected_mechanism_files": [],
        "joint_mechanism_ids": [str(item.get("id", "")) for item in resolved],
        "joint_mechanism_revisions": [
            {
                "id": str(item.get("id", "")),
                "revision_hash": str(item.get("joint_mechanism_revision_hash", "")),
                "role": str(item.get("role", "")),
            }
            for item in resolved
        ],
        "joint_mechanism_files": [str(joint_file)],
        "mechanism_contract": _mechanism_contract(
            resolved,
            joint_records=resolved,
        ),
        "compatibility_projection": "",
    }, []


def _direct_mechanism_summary(mechanism: dict[str, Any]) -> dict[str, Any]:
    return strip_evidence_provenance(
        {
            "id": str(mechanism.get("id", "")),
            "revision_hash": str(
                mechanism.get("joint_mechanism_revision_hash", "")
            ),
            "role": str(mechanism.get("role", "")),
            "depends_on_mechanism_ids": list(
                dict.fromkeys(
                    str(item).strip()
                    for item in mechanism.get("depends_on_mechanism_ids", [])
                    if str(item).strip()
                )
            ),
            "title": str(mechanism.get("title", "")),
            "proof_object": str(mechanism.get("proof_object", "")),
            "key_move": str(mechanism.get("key_move", "")),
            "first_nonroutine_step": str(
                mechanism.get("first_nonroutine_step", "")
            ),
            "derived_steps": copy.deepcopy(mechanism.get("derived_steps", [])),
            "support_boundary": copy.deepcopy(
                mechanism.get("support_boundary", {})
            ),
            "interface": copy.deepcopy(mechanism.get("interface", {})),
        }
    )


def _projected_joint_mapping_failures(
    projected: dict[str, Any],
    joint: dict[str, Any],
) -> list[str]:
    """Verify fields copied deterministically out of one joint mechanism."""

    failures: list[str] = []
    projected_id = str(projected.get("id", ""))
    mechanism = projected.get("mechanism")
    mechanism = mechanism if isinstance(mechanism, dict) else {}
    for projected_field, joint_field in (
        ("proof_object", "proof_object"),
        ("key_move", "key_move"),
        ("nonroutine_delta", "first_nonroutine_step"),
    ):
        joint_value = str(joint.get(joint_field, "")).strip()
        if joint_value and str(mechanism.get(projected_field, "")).strip() != joint_value:
            failures.append(
                f"projected mechanism {projected_id!r} changes joint {joint_field}"
            )
    boundary = joint.get("support_boundary")
    boundary = boundary if isinstance(boundary, dict) else {}
    noncoverage = str(boundary.get("noncoverage_statement", "")).strip()
    if noncoverage and str(mechanism.get("bottleneck", "")).strip() != noncoverage:
        failures.append(
            f"projected mechanism {projected_id!r} changes the joint support boundary"
        )

    projected_interface = projected.get("interface")
    projected_interface = (
        projected_interface if isinstance(projected_interface, dict) else {}
    )
    joint_interface = joint.get("interface")
    joint_interface = joint_interface if isinstance(joint_interface, dict) else {}
    for field in ("requires", "provides"):
        projected_capabilities = [
            item
            for item in projected_interface.get(field, [])
            if isinstance(item, dict)
        ]
        joint_capabilities = [
            item for item in joint_interface.get(field, []) if isinstance(item, dict)
        ]
        projected_by_id = {
            str(item.get("id", "")): item for item in projected_capabilities
        }
        for capability in joint_capabilities:
            capability_id = str(capability.get("id", ""))
            mapped = projected_by_id.get(capability_id)
            if mapped is None:
                failures.append(
                    f"projected mechanism {projected_id!r} omits joint {field} "
                    f"capability {capability_id!r}"
                )
                continue
            if str(mapped.get("statement", "")).strip() != str(
                capability.get("statement", "")
            ).strip():
                failures.append(
                    f"projected mechanism {projected_id!r} changes joint {field} "
                    f"capability {capability_id!r}"
                )
            joint_signature = str(capability.get("signature_hash", ""))
            if (
                capability.get("kind") == "mechanism_output"
                and joint_signature
                and str(mapped.get("signature_hash", "")) != joint_signature
            ):
                failures.append(
                    f"projected mechanism {projected_id!r} changes joint {field} "
                    f"signature {capability_id!r}"
                )
    return failures


def _read_artifact_records(
    record_file: str,
    *,
    cache: dict[str, list[dict[str, Any]]],
    label: str,
) -> tuple[list[dict[str, Any]], list[str]]:
    path = pathlib.Path(record_file).expanduser().resolve()
    key = str(path)
    if key in cache:
        return cache[key], []
    if not path.is_file():
        return [], [f"{label} artifact does not exist: {path}"]
    try:
        records = read_jsonl(path)
    except (OSError, ValueError) as exc:
        return [], [f"cannot read {label} artifact {path}: {exc}"]
    cache[key] = records
    return records, []


def _mechanism_contract(
    projected: list[dict[str, Any]],
    *,
    joint_records: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    ordered: list[dict[str, Any]] = []
    for index, projected_record in enumerate(projected):
        projected_interface = projected_record.get("interface")
        projected_interface = (
            projected_interface if isinstance(projected_interface, dict) else {}
        )
        if joint_records is not None:
            source = joint_records[index]
            support_boundary = copy.deepcopy(source.get("support_boundary", {}))
            dependencies = list(source.get("depends_on_mechanism_ids", []))
            proof_object = str(source.get("proof_object", ""))
            key_move = str(source.get("key_move", ""))
            equations = _string_items(source.get("equations"))
            derived_steps = copy.deepcopy(source.get("derived_steps", []))
            first_nonroutine_step = str(source.get("first_nonroutine_step", ""))
            source_interface = source.get("interface")
            source_interface = (
                source_interface if isinstance(source_interface, dict) else {}
            )
            provided_outputs = copy.deepcopy(source_interface.get("provides", []))
            mechanism_id = str(source.get("id", ""))
        else:
            source_mechanism = projected_record.get("mechanism")
            source_mechanism = (
                source_mechanism if isinstance(source_mechanism, dict) else {}
            )
            support_boundary = {
                "supported_claim": str(source_mechanism.get("statement", "")),
                "excluded_core_ids": [],
                "noncoverage_statement": str(
                    source_mechanism.get("bottleneck", "")
                ),
                "correctness_scope": "",
            }
            dependencies = []
            proof_object = str(source_mechanism.get("proof_object", ""))
            key_move = str(source_mechanism.get("key_move", ""))
            equations = _string_items(projected_record.get("equations"))
            derived_steps = []
            first_nonroutine_step = str(
                source_mechanism.get("nonroutine_delta", "")
            )
            provided_outputs = copy.deepcopy(projected_interface.get("provides", []))
            mechanism_id = str(projected_record.get("id", ""))
        ordered.append(
            {
                "id": mechanism_id,
                "dependencies": dependencies,
                "proof_object": proof_object,
                "key_move": key_move,
                "equations": equations,
                "derived_steps": derived_steps,
                "first_nonroutine_step": first_nonroutine_step,
                "support_boundary": support_boundary,
                "consumed_outputs": copy.deepcopy(
                    projected_interface.get("requires", [])
                ),
                "provided_outputs": provided_outputs,
            }
        )
    return {
        "schema_version": "final_handoff_mechanism_contract/v2",
        "source": (
            "exact_joint_mechanisms"
            if joint_records is not None
            else "projected_mechanism_v5"
        ),
        "ordered_mechanisms": ordered,
    }


def _pair_core(view: dict[str, Any]) -> dict[str, Any]:
    return {
        key: copy.deepcopy(value)
        for key, value in view.items()
        if key
        not in {
            "id",
            "schema_version",
            "variant",
            "mechanism_hint",
            "mechanism_hint_latex",
            "problem_core_hash",
            "final_projection_hash",
        }
    }


def _without_provenance(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(key): _without_provenance(item)
            for key, item in value.items()
            if key != "provenance_refs"
        }
    if isinstance(value, list):
        return [_without_provenance(item) for item in value]
    return value


def _contains_key(value: Any, key: str) -> bool:
    if isinstance(value, dict):
        return key in value or any(
            _contains_key(item, key) for item in value.values()
        )
    if isinstance(value, list):
        return any(_contains_key(item, key) for item in value)
    return False


def _latex_escape(value: str) -> str:
    return render_latex_text(value)


__all__ = [
    "FINAL_LINEAGE_SCHEMA_VERSION",
    "FINAL_SCHEMA_VERSION",
    "gate_final_handoff_pair",
    "generate_final_handoff_pair",
    "render_final_latex",
    "render_final_markdown",
]
