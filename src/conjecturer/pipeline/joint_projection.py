"""Project accepted joint candidates to frozen handoff artifacts."""

from __future__ import annotations

import copy
import re
from typing import Any

from conjecturer.pipeline.agents import deterministic_semi_open_payload
from conjecturer.pipeline.contracts import (
    bundle_contract_errors,
    canonical_hash,
    frontier_item_contract_errors,
    mechanism_contract_errors,
    normalize_bundle,
    normalize_mechanism,
    normalize_semi_open_problem,
    normalize_target_capability_contract,
    semi_open_contract_errors,
    synthetic_global_frontier_item,
    target_capability_contract_errors,
)
from conjecturer.pipeline.fixtures import (
    build_target_capability_payload,
    mock_refined_mechanism,
)
from conjecturer.pipeline.joint_contracts import slug

JOINT_PROJECTION_VERSION = "joint_frontier_mechanism/v5"


class JointProjectionError(ValueError):
    """A deterministic accepted-candidate projection failure."""

    def __init__(
        self,
        message: str,
        *,
        candidate_id: str = "",
        stage: str = "joint_projection",
    ) -> None:
        super().__init__(message)
        self.candidate_id = candidate_id
        self.stage = stage


def project_accepted_candidate(
    candidate: dict[str, Any],
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
    joint_mechanisms: list[dict[str, Any]],
    coverage_assessment: dict[str, Any],
    artifact_files: dict[str, Any],
) -> dict[str, Any]:
    """Project one coverage-selected mechanism set into frozen handoff artifacts."""
    try:
        return _project_accepted_candidate(
            candidate,
            seed=seed,
            anchor=anchor,
            joint_mechanisms=joint_mechanisms,
            coverage_assessment=coverage_assessment,
            artifact_files=artifact_files,
        )
    except JointProjectionError:
        raise
    except (KeyError, ValueError) as exc:
        raise JointProjectionError(
            str(exc), candidate_id=str(candidate.get("id", ""))
        ) from exc


def _project_accepted_candidate(
    candidate: dict[str, Any],
    *,
    seed: dict[str, Any],
    anchor: dict[str, Any],
    joint_mechanisms: list[dict[str, Any]],
    coverage_assessment: dict[str, Any],
    artifact_files: dict[str, Any],
) -> dict[str, Any]:
    suffix = _projection_suffix(candidate)
    frontier = _dict(candidate.get("frontier"))
    by_id = {str(item.get("id", "")): item for item in joint_mechanisms}
    primary_id, selected_ids, topological_ids = _projection_selection(
        candidate,
        coverage_assessment=coverage_assessment,
        mechanisms_by_id=by_id,
    )
    primary_joint_mechanism = by_id[primary_id]
    positive = _dict(frontier.get("positive_target"))
    refutation = _dict(frontier.get("refutation_target"))
    unresolved_cores = [
        copy.deepcopy(item)
        for item in frontier.get("unresolved_cores", [])
        if isinstance(item, dict)
    ]
    if not 1 <= len(unresolved_cores) <= 3:
        raise ValueError("joint projection requires one to three unresolved cores")
    proof_object = str(
        primary_joint_mechanism.get("proof_object")
        or positive.get("statement")
        or ""
    ).strip()
    positive_statement = str(
        positive.get("statement") or frontier.get("statement") or proof_object
    ).strip()
    assumptions = _candidate_primitives(candidate, anchor=anchor)
    contract_id = f"target-capabilities::{seed.get('id', 'seed')}::{suffix}"
    target_raw = build_target_capability_payload(
        seed,
        proof_object=proof_object,
        primitive_capabilities=assumptions,
        required_capabilities=[
            {
                "id": str(core.get("id", "")),
                "statement": str(core.get("statement", "")),
                "mathematical_type": "assertion",
                "domain": "",
                "quantifiers": [],
            }
            for core in unresolved_cores
        ],
        contract_id=contract_id,
        target_statement=positive_statement,
    )
    target_raw["id"] = contract_id
    target_raw["formal_context"] = copy.deepcopy(
        frontier.get("formal_context", {})
    )
    for obligation, core in zip(
        target_raw["open_obligations"], unresolved_cores, strict=True
    ):
        core_id = str(core.get("id", ""))
        obligation["id"] = f"resolve_{slug(core_id).lower()}"
        obligation["statement"] = str(core.get("statement", ""))
        obligation["validation_conditions"] = [
            {
                "id": f"progress_{slug(core_id).lower()}",
                "statement": str(core.get("smallest_progress_certificate", "")),
                "provenance_refs": [
                    f"raw_seed:{seed.get('id', '')}",
                    f"target_capability_contract:{contract_id}@revision:1",
                ],
            },
            {
                "id": f"scope_{slug(core_id).lower()}",
                "statement": str(core.get("boundedness", "")),
                "provenance_refs": [
                    f"raw_seed:{seed.get('id', '')}",
                    f"target_capability_contract:{contract_id}@revision:1",
                ],
            },
        ]
    target_raw["value_contract"].update(
        {
            "positive_outcome_value": str(frontier.get("value_if_proved", "")),
            "negative_outcome_value": str(frontier.get("value_if_refuted", "")),
            "raw_seed_progress_measure": str(frontier.get("statement", "")),
        }
    )
    target_raw["difficulty_contract"].update(
        {
            "expected_bottleneck": " | ".join(
                str(core.get("statement", "")) for core in unresolved_cores
            ),
            "smallest_progress_certificate": " | ".join(
                str(core.get("smallest_progress_certificate", ""))
                for core in unresolved_cores
            ),
            "nonroutine_obligation_count": len(unresolved_cores),
        }
    )
    target_raw["evidence_ledger"] = [
        _projection_evidence(
            candidate,
            claim="The joint candidate fixes one bounded target before compatibility projection.",
            supports_fields=[
                "target_claim_shape",
                "target_reduction",
                "open_obligations",
                "value_contract",
                "difficulty_contract",
            ],
        )
    ]
    target_raw["metadata"] = _joint_metadata(
        candidate,
        anchor=anchor,
        coverage_assessment=coverage_assessment,
    )
    target_contract = normalize_target_capability_contract(target_raw, seed=seed)
    target_contract["status"] = "frozen"
    _raise_contract_errors(
        "target capability projection",
        target_capability_contract_errors(
            target_contract, seed=seed, require_frozen=True
        ),
    )

    frontier_item = synthetic_global_frontier_item(seed, target_contract)
    frontier_item["title"] = str(frontier.get("title", ""))
    frontier_item["status"] = "frozen"
    frontier_item.setdefault("metadata", {}).update(
        _joint_metadata(
            candidate,
            anchor=anchor,
            coverage_assessment=coverage_assessment,
        )
    )
    frontier_item["frontier_item_revision_hash"] = canonical_hash(frontier_item)
    _raise_contract_errors(
        "frontier projection",
        frontier_item_contract_errors(
            frontier_item,
            seed=seed,
            target_capability_contract=target_contract,
            require_frozen=True,
        ),
    )

    bundle_id = f"bundle::{seed.get('id', 'seed')}::{suffix}"
    source_joint_ids = list(topological_ids)
    projected_id_by_joint_id = {
        item_id: f"mechanism::{seed.get('id', 'seed')}::{suffix}::{index}"
        for index, item_id in enumerate(source_joint_ids, start=1)
    }
    projected_by_joint_id: dict[str, dict[str, Any]] = {}
    support_requests: list[dict[str, Any]] = []
    coverage_claims = {
        str(item.get("mechanism_id", "")): str(item.get("composition_claim", ""))
        for item in coverage_assessment.get("composition_steps", [])
        if isinstance(item, dict)
    }
    for topological_index, joint_id in enumerate(topological_ids, start=1):
        joint_mechanism = by_id[joint_id]
        mechanism_raw = mock_refined_mechanism(seed)
        mechanism_id = projected_id_by_joint_id[joint_id]
        joint_output = _joint_provides(joint_mechanism)[0]
        provides = [
            {
                **_capability_shape(joint_output),
                "id": str(joint_output.get("id", "")),
                "statement": str(joint_output.get("statement", "")),
                "kind": "mechanism_output",
            }
        ]
        requires = _projected_requires(
            joint_mechanism,
            target_contract=target_contract,
            projected_by_joint_id=projected_by_joint_id,
        )
        mechanism_evidence = _dict(joint_mechanism.get("evidence"))
        mechanism_raw.update(
            {
                "id": mechanism_id,
                "title": str(joint_mechanism.get("title", "")),
                "equations": _strings(joint_mechanism.get("equations")),
                "formal_context": copy.deepcopy(frontier_item.get("formal_context", {})),
                "open_obligations": [],
                "value_contract": copy.deepcopy(frontier_item.get("value_contract", {})),
                "difficulty_contract": copy.deepcopy(frontier_item.get("difficulty_contract", {})),
                "mechanism": {
                    "statement": str(joint_output.get("statement", positive_statement)),
                    "bottleneck": str(
                        _dict(joint_mechanism.get("support_boundary")).get(
                            "noncoverage_statement", ""
                        )
                    ),
                    "proof_object": str(joint_mechanism.get("proof_object", "")),
                    "key_move": str(joint_mechanism.get("key_move", "")),
                    "nonroutine_delta": str(
                        joint_mechanism.get("first_nonroutine_step", "")
                    ),
                },
                "handoff": {
                    "semi_open_seed": str(frontier.get("statement", "")),
                    "must_test": [
                        *_strings(positive.get("verification_conditions")),
                        *_strings(refutation.get("verification_conditions")),
                    ],
                },
                "checks": {
                    "positive_cell": _first_check(mechanism_evidence.get("toy_checks")),
                    "obstruction_cell": _first_check(
                        mechanism_evidence.get("counterexample_checks")
                    ),
                    "falsification_test": str(refutation.get("statement", "")),
                    "scope_limits": [str(frontier.get("scope", ""))],
                },
                "interface": {
                    "requires": requires,
                    "provides": provides,
                    "assumptions": [],
                    "outputs": [str(joint_output.get("statement", ""))],
                },
                "evidence_ledger": [
                    _projection_evidence(
                        candidate,
                        claim=(
                            "The projected mechanism preserves one Critic-accepted "
                            "joint mechanism revision."
                        ),
                        supports_fields=["mechanism", "interface", "checks", "handoff"],
                    )
                ],
                "metadata": {
                    **_joint_metadata(
                        candidate,
                        anchor=anchor,
                        coverage_assessment=coverage_assessment,
                    ),
                    "joint_mechanism_reference": {
                        "id": str(joint_mechanism.get("id", "")),
                        "revision_hash": str(
                            joint_mechanism.get("joint_mechanism_revision_hash", "")
                        ),
                        "record_file": str(
                            artifact_files.get("joint_mechanisms", "")
                        ),
                    },
                    "joint_derivation_outline": copy.deepcopy(
                        joint_mechanism.get("derived_steps", [])
                    ),
                },
            }
        )
        if not mechanism_raw["equations"]:
            mechanism_raw["equations"] = [
                "The accepted mechanism output follows from its declared inputs."
            ]
        support_request = None
        role = "primary" if joint_id == primary_id else "support"
        mechanism = normalize_mechanism(
            mechanism_raw,
            seed,
            role=role,
            support_request=support_request,
            target_capability_contract=target_contract,
            frontier_item=frontier_item,
        )
        mechanism["status"] = "accepted"
        _raise_contract_errors(
            f"mechanism projection {topological_index}",
            mechanism_contract_errors(
                mechanism,
                support_request=support_request,
                target_capability_contract=target_contract,
                frontier_item=frontier_item,
            ),
        )
        projected_by_joint_id[joint_id] = mechanism

    projected_mechanisms = [
        projected_by_joint_id[item_id] for item_id in topological_ids
    ]
    primary = projected_by_joint_id[primary_id]
    support_ids = [
        projected_id_by_joint_id[item_id]
        for item_id in topological_ids
        if item_id != primary_id
    ]

    bundle_raw = {
        "id": bundle_id,
        "supporting_mechanism_ids": support_ids,
        "composition_steps": [
            {
                "mechanism_id": projected_id_by_joint_id[item_id],
                "composition_claim": coverage_claims.get(item_id)
                or "Apply this Critic-accepted mechanism in dependency order.",
            }
            for item_id in topological_ids
        ],
        "compatibility_obligations": [],
        "coverage_assessment": {
            "target_bottleneck": " | ".join(
                str(core.get("statement", "")) for core in unresolved_cores
            ),
            "sufficiency_rationale": str(
                coverage_assessment.get("decision_reason")
                or "The selected mechanisms provide substantive, nonredundant support while the named mathematical cores remain open."
            ),
            "planner_decision": "substantive_partial",
            "routine_theoremization_obligations": [
                "Instantiate the declared primitives without treating any mechanism output as a proof of an unresolved core."
            ],
            "established_capabilities": [],
        },
        "evidence_ledger": [
            _projection_evidence(
                candidate,
                claim=(
                    "The coverage-selected mechanisms substantively support the candidate "
                    "without resolving its named mathematical cores."
                ),
                supports_fields=[
                    "composition_steps",
                    "coverage_assessment",
                ],
            )
        ],
        "metadata": _joint_metadata(
            candidate,
            anchor=anchor,
            coverage_assessment=coverage_assessment,
        ),
    }
    bundle = normalize_bundle(
        bundle_raw,
        seed=seed,
        primary=primary,
        mechanisms=projected_mechanisms,
        target_capability_contract=target_contract,
        frontier_item=frontier_item,
    )
    bundle["status"] = "frozen"
    _raise_contract_errors(
        "bundle projection",
        bundle_contract_errors(
            bundle,
            projected_mechanisms,
            require_closed=True,
            target_capability_contract=target_contract,
            frontier_item=frontier_item,
        ),
    )

    semi_raw = deterministic_semi_open_payload(
        seed,
        bundle,
        projected_mechanisms,
        target_capability_contract=target_contract,
    )
    semi_raw["id"] = f"{bundle.get('id', 'bundle')}::semi_open_problem"
    semi_raw["title"] = str(frontier.get("title", ""))
    semi_raw["theoremization"]["target_question"] = str(
        frontier.get("statement", "")
    )
    semi_raw["scope_and_assumptions"]["scope_limits"] = [
        str(frontier.get("scope", "")),
        *[
            str(item.get("statement", ""))
            for item in frontier.get("scope_constraints", [])
            if isinstance(item, dict)
        ],
    ]
    positive_conditions = _strings(positive.get("verification_conditions"))
    if positive_conditions:
        positive_provenance = copy.deepcopy(
            semi_raw["positive_target"]["verification_conditions"][0].get(
                "provenance_refs", []
            )
        )
        semi_raw["positive_target"]["verification_conditions"] = [
            {
                "id": f"positive_verification_{index}",
                "statement": condition,
                "provenance_refs": positive_provenance,
            }
            for index, condition in enumerate(positive_conditions, start=1)
        ]
    if str(refutation.get("statement", "")).strip():
        semi_raw["refutation_target"]["statement"] = str(
            refutation.get("statement", "")
        )
    conditions = _strings(refutation.get("verification_conditions"))
    if conditions:
        provenance = copy.deepcopy(
            semi_raw["refutation_target"]["validation_conditions"][0].get(
                "provenance_refs", []
            )
        )
        semi_raw["refutation_target"]["validation_conditions"] = [
            {
                "id": f"refutation_validation_{index}",
                "statement": condition,
                "provenance_refs": provenance,
            }
            for index, condition in enumerate(conditions, start=1)
        ]
    semi_raw["metadata"] = _joint_metadata(
        candidate,
        anchor=anchor,
        coverage_assessment=coverage_assessment,
    )
    semi_open = normalize_semi_open_problem(
        semi_raw,
        seed=seed,
        bundle=bundle,
        mechanisms=projected_mechanisms,
        artifact_files=artifact_files,
        target_capability_contract=target_contract,
        frontier_item=frontier_item,
    )
    _raise_contract_errors(
        "semi-open projection",
        semi_open_contract_errors(
            semi_open,
            bundle,
            projected_mechanisms,
            target_capability_contract=target_contract,
            frontier_item=frontier_item,
        ),
    )
    _raise_contract_errors(
        "joint projection semantics",
        _joint_projection_semantic_errors(
            candidate,
            anchor=anchor,
            target_contract=target_contract,
            semi_open=semi_open,
        ),
    )
    return {
        "target_capability_contract": target_contract,
        "frontier_item": frontier_item,
        "mechanism": primary,
        "mechanisms": projected_mechanisms,
        "mechanism_support_requests": support_requests,
        "mechanism_bundle": bundle,
        "semi_open_problem": semi_open,
    }


def _projection_selection(
    candidate: dict[str, Any],
    *,
    coverage_assessment: dict[str, Any],
    mechanisms_by_id: dict[str, dict[str, Any]],
) -> tuple[str, list[str], list[str]]:
    """Validate and resolve the exact partial-support mechanism topology."""
    if not isinstance(coverage_assessment, dict):
        raise ValueError("joint projection requires a coverage assessment")
    assessment_status = str(coverage_assessment.get("status", ""))
    if assessment_status and assessment_status != "current":
        raise ValueError("joint projection requires a current coverage assessment")
    if str(coverage_assessment.get("decision", "")) != "substantive_partial":
        raise ValueError(
            "joint projection requires a substantive partial-support assessment"
        )
    if coverage_assessment.get("unresolved_cores") != (
        candidate.get("frontier") or {}
    ).get("unresolved_cores"):
        raise ValueError("partial-support assessment has stale unresolved cores")

    mechanism_set = candidate.get("mechanism_set")
    if not isinstance(mechanism_set, dict):
        raise ValueError("joint projection requires research_candidate.mechanism_set")
    expected_candidate_reference = {
        "id": str(candidate.get("id", "")),
        "revision": int(candidate.get("revision", 0) or 0),
        "revision_hash": str(candidate.get("candidate_revision_hash", "")),
        "frontier_signature": str(candidate.get("frontier_signature", "")),
    }
    if coverage_assessment.get("candidate_reference") != expected_candidate_reference:
        raise ValueError("coverage assessment candidate reference is stale")
    assessment_id = str(coverage_assessment.get("id", ""))
    assessment_hash = str(coverage_assessment.get("assessment_hash", ""))
    if not assessment_id or not assessment_hash:
        raise ValueError("coverage assessment id and assessment_hash are required")

    accepted_ids = _unique_strings(mechanism_set.get("accepted_mechanism_ids"))
    selected_ids = _unique_strings(coverage_assessment.get("selected_mechanism_ids"))
    if not 1 <= len(selected_ids) <= 3:
        raise ValueError("coverage assessment must select one to three mechanisms")
    if len(selected_ids) != len(coverage_assessment.get("selected_mechanism_ids", [])):
        raise ValueError("coverage assessment selected mechanism IDs must be unique")
    unknown = [item_id for item_id in selected_ids if item_id not in mechanisms_by_id]
    if unknown:
        raise ValueError(f"coverage assessment selects unknown mechanisms {unknown!r}")
    unaccepted = [item_id for item_id in selected_ids if item_id not in accepted_ids]
    if unaccepted:
        raise ValueError(
            f"coverage assessment selects non-accepted mechanisms {unaccepted!r}"
        )

    primary_id = str(coverage_assessment.get("primary_mechanism_id", ""))
    if not primary_id or primary_id not in selected_ids:
        raise ValueError("coverage assessment primary must be selected")

    revision_hashes = coverage_assessment.get("mechanism_revision_hashes")
    if not isinstance(revision_hashes, dict):
        raise ValueError("coverage assessment mechanism revision hashes are required")
    for item_id in selected_ids:
        mechanism = mechanisms_by_id[item_id]
        if str(mechanism.get("status", "")) != "accepted":
            raise ValueError(f"selected mechanism {item_id!r} is not accepted")
        expected_hash = str(revision_hashes.get(item_id, ""))
        actual_hash = str(mechanism.get("joint_mechanism_revision_hash", ""))
        if not expected_hash or expected_hash != actual_hash:
            raise ValueError(f"coverage mechanism revision is stale for {item_id!r}")

    steps = coverage_assessment.get("composition_steps")
    if not isinstance(steps, list):
        raise ValueError("coverage assessment composition_steps must be an array")
    ordered_steps = sorted(
        (item for item in steps if isinstance(item, dict)),
        key=lambda item: int(item.get("order", 0) or 0),
    )
    step_ids = [str(item.get("mechanism_id", "")) for item in ordered_steps]
    if (
        len(ordered_steps) != len(steps)
        or len(step_ids) != len(set(step_ids))
        or set(step_ids) != set(selected_ids)
    ):
        raise ValueError(
            "coverage composition steps must cover the selected mechanisms exactly once"
        )
    if [int(item.get("order", 0) or 0) for item in ordered_steps] != list(
        range(1, len(step_ids) + 1)
    ):
        raise ValueError("coverage composition step order must be contiguous")

    dependencies: dict[str, list[str]] = {}
    selected_set = set(selected_ids)
    for item_id in selected_ids:
        mechanism = mechanisms_by_id[item_id]
        dependency_ids = _joint_dependency_ids(mechanism)
        outside = [dependency_id for dependency_id in dependency_ids if dependency_id not in selected_set]
        if outside:
            raise ValueError(
                f"selected mechanism {item_id!r} depends outside the selected set: {outside!r}"
            )
        _validate_dependency_bindings(
            mechanism,
            mechanisms_by_id=mechanisms_by_id,
        )
        dependencies[item_id] = dependency_ids

    topological_ids = _topological_order(
        step_ids,
        dependencies=dependencies,
    )
    if topological_ids != step_ids:
        raise ValueError("coverage composition order is not topological")
    return primary_id, selected_ids, topological_ids


def _joint_dependency_ids(mechanism: dict[str, Any]) -> list[str]:
    bindings = mechanism.get("dependency_bindings")
    bound_ids = _unique_strings(
        item.get("mechanism_id")
        for item in bindings or []
        if isinstance(item, dict)
    )
    declared_ids = _unique_strings(mechanism.get("depends_on_mechanism_ids"))
    if isinstance(bindings, list) and declared_ids != bound_ids:
        raise ValueError(
            f"mechanism {mechanism.get('id', '')!r} dependency bindings are stale"
        )
    return bound_ids if isinstance(bindings, list) else declared_ids


def _validate_dependency_bindings(
    mechanism: dict[str, Any],
    *,
    mechanisms_by_id: dict[str, dict[str, Any]],
) -> None:
    bindings = mechanism.get("dependency_bindings")
    if not isinstance(bindings, list):
        return
    requires = [
        item
        for item in _dict(mechanism.get("interface")).get("requires", [])
        if isinstance(item, dict) and item.get("kind") == "mechanism_output"
    ]
    binding_inputs: list[tuple[str, str]] = []
    for binding in bindings:
        if not isinstance(binding, dict):
            raise ValueError("dependency bindings must contain objects")
        dependency_id = str(binding.get("mechanism_id", ""))
        producer = mechanisms_by_id.get(dependency_id)
        if producer is None:
            raise ValueError(
                f"dependency binding references unknown mechanism {dependency_id!r}"
            )
        if str(binding.get("mechanism_revision_hash", "")) != str(
            producer.get("joint_mechanism_revision_hash", "")
        ):
            raise ValueError(
                f"dependency binding revision is stale for {dependency_id!r}"
            )
        producer_outputs = _joint_provides(producer)
        output_id = str(binding.get("output_id", ""))
        matching_outputs = [
            item for item in producer_outputs if str(item.get("id", "")) == output_id
        ]
        if len(matching_outputs) != 1 or str(
            matching_outputs[0].get("signature_hash", "")
        ) != str(binding.get("output_signature_hash", "")):
            raise ValueError(
                f"dependency binding output is stale for {dependency_id!r}"
            )
        input_id = str(binding.get("input_id", ""))
        input_signature = str(binding.get("input_signature_hash", ""))
        matching_inputs = [
            item
            for item in requires
            if str(item.get("id", "")) == input_id
            and str(item.get("signature_hash", "")) == input_signature
        ]
        if len(matching_inputs) != 1:
            raise ValueError(
                f"dependency binding input is stale for mechanism {mechanism.get('id', '')!r}"
            )
        if input_signature != str(binding.get("output_signature_hash", "")):
            raise ValueError("dependency binding changes capability semantics")
        binding_inputs.append((input_id, input_signature))
    expected_inputs = [
        (str(item.get("id", "")), str(item.get("signature_hash", "")))
        for item in requires
    ]
    if sorted(binding_inputs) != sorted(expected_inputs):
        raise ValueError(
            f"mechanism {mechanism.get('id', '')!r} dependency bindings do not cover its inputs"
        )


def _topological_order(
    selected_ids: list[str],
    *,
    dependencies: dict[str, list[str]],
) -> list[str]:
    rank = {item_id: index for index, item_id in enumerate(selected_ids)}
    remaining = set(selected_ids)
    emitted: list[str] = []
    while remaining:
        ready = sorted(
            (
                item_id
                for item_id in remaining
                if set(dependencies.get(item_id, [])) <= set(emitted)
            ),
            key=lambda item_id: rank[item_id],
        )
        if not ready:
            raise ValueError("selected mechanism dependencies contain a cycle")
        for item_id in ready:
            remaining.remove(item_id)
            emitted.append(item_id)
    return emitted


def _joint_provides(mechanism: dict[str, Any]) -> list[dict[str, Any]]:
    provides = _dict(mechanism.get("interface")).get("provides")
    if isinstance(provides, dict):
        provides = [provides]
    records = [copy.deepcopy(item) for item in provides or [] if isinstance(item, dict)]
    if len(records) != 1:
        raise ValueError(
            f"selected mechanism {mechanism.get('id', '')!r} must provide one capability"
        )
    return records


def _projected_requires(
    mechanism: dict[str, Any],
    *,
    target_contract: dict[str, Any],
    projected_by_joint_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Translate joint typed inputs to exact standard capability records."""
    interface = _dict(mechanism.get("interface"))
    raw_requires = interface.get("requires")
    if not isinstance(raw_requires, list):
        return _legacy_projected_requires(
            mechanism,
            target_contract=target_contract,
            projected_by_joint_id=projected_by_joint_id,
        )
    primitives_by_id = {
        str(item.get("id", "")): item
        for item in target_contract.get("primitive_capabilities", [])
        if isinstance(item, dict)
    }
    bindings = [
        item
        for item in mechanism.get("dependency_bindings", [])
        if isinstance(item, dict)
    ]
    projected: list[dict[str, Any]] = []
    used_dependencies: list[str] = []
    for requirement in raw_requires:
        if not isinstance(requirement, dict):
            raise ValueError("joint mechanism requires must contain capability records")
        kind = str(requirement.get("kind", ""))
        if kind in {"anchor_assumption", "primitive"}:
            capability_id = str(requirement.get("id", ""))
            primitive = primitives_by_id.get(
                _compatibility_capability_id(capability_id)
            )
            if primitive is None or str(primitive.get("statement", "")) != str(
                requirement.get("statement", "")
            ):
                raise ValueError(
                    f"joint mechanism requires unknown anchor assumption {capability_id!r}"
                )
            projected.append(copy.deepcopy(primitive))
            continue
        if kind != "mechanism_output":
            raise ValueError(f"unsupported joint capability kind {kind!r}")
        matches = [
            binding
            for binding in bindings
            if (
                str(binding.get("input_id", ""))
                == str(requirement.get("id", ""))
                and str(binding.get("input_signature_hash", ""))
                == str(requirement.get("signature_hash", ""))
            )
        ]
        if len(matches) != 1:
            raise ValueError(
                f"joint mechanism input {requirement.get('id', '')!r} must have one dependency binding"
            )
        dependency_id = str(matches[0].get("mechanism_id", ""))
        producer = projected_by_joint_id.get(dependency_id)
        if producer is None:
            raise ValueError(
                f"joint mechanism input depends on unavailable producer {dependency_id!r}"
            )
        producer_outputs = _dict(producer.get("interface")).get("provides", [])
        output_id = str(matches[0].get("output_id", ""))
        outputs = [
            item
            for item in producer_outputs
            if isinstance(item, dict) and str(item.get("id", "")) == output_id
        ]
        if len(outputs) != 1:
            raise ValueError(
                f"dependency binding references unknown producer output {output_id!r}"
            )
        projected.append(copy.deepcopy(outputs[0]))
        used_dependencies.append(dependency_id)
    if set(_unique_strings(used_dependencies)) != set(
        _joint_dependency_ids(mechanism)
    ):
        raise ValueError(
            f"mechanism {mechanism.get('id', '')!r} does not consume every dependency"
        )
    return projected


def _legacy_projected_requires(
    mechanism: dict[str, Any],
    *,
    target_contract: dict[str, Any],
    projected_by_joint_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    dependencies = _joint_dependency_ids(mechanism)
    if dependencies:
        outputs: list[dict[str, Any]] = []
        for dependency_id in dependencies:
            producer = projected_by_joint_id.get(dependency_id)
            if producer is None:
                raise ValueError(f"legacy dependency {dependency_id!r} is unavailable")
            outputs.extend(
                copy.deepcopy(_dict(producer.get("interface")).get("provides", []))
            )
        return outputs
    assumption_ids = _unique_strings(
        _dict(mechanism.get("interface")).get("base_assumption_ids")
    )
    primitives = {
        str(item.get("id", "")): item
        for item in target_contract.get("primitive_capabilities", [])
        if isinstance(item, dict)
    }
    unknown = [item_id for item_id in assumption_ids if item_id not in primitives]
    if unknown:
        raise ValueError(f"legacy mechanism uses unknown assumptions {unknown!r}")
    return [copy.deepcopy(primitives[item_id]) for item_id in assumption_ids]


def _capability_shape(capability: dict[str, Any]) -> dict[str, Any]:
    return {
        "mathematical_type": str(
            capability.get("mathematical_type")
            or capability.get("type")
            or "assertion"
        ),
        "domain": str(capability.get("domain", "")),
        "quantifiers": copy.deepcopy(capability.get("quantifiers", [])),
    }


def _candidate_primitives(
    candidate: dict[str, Any], *, anchor: dict[str, Any]
) -> list[dict[str, str]]:
    selected_ids = [
        str(item).strip()
        for item in _dict(candidate.get("frontier")).get("base_assumption_ids", [])
        if str(item).strip()
    ]
    if len(selected_ids) != len(set(selected_ids)):
        raise ValueError("candidate base assumption IDs must be unique")
    assumption_by_id = {
        str(item.get("id", "")).strip(): item
        for item in anchor.get("assumption_boundary", [])
        if isinstance(item, dict) and str(item.get("id", "")).strip()
    }
    unknown = [item_id for item_id in selected_ids if item_id not in assumption_by_id]
    if unknown:
        raise ValueError(f"candidate uses unknown base assumptions {unknown!r}")
    return [
        {
            "id": item_id,
            "statement": str(assumption_by_id[item_id].get("statement", "")).strip(),
        }
        for item_id in selected_ids
    ]


def _joint_projection_semantic_errors(
    candidate: dict[str, Any],
    *,
    anchor: dict[str, Any],
    target_contract: dict[str, Any],
    semi_open: dict[str, Any],
) -> list[str]:
    frontier = _dict(candidate.get("frontier"))
    expected_assumptions = [
        {
            **item,
            "id": _compatibility_capability_id(item.get("id", "")),
        }
        for item in _candidate_primitives(candidate, anchor=anchor)
    ]
    projected_assumptions = [
        {
            "id": str(item.get("id", "")),
            "statement": str(item.get("statement", "")),
        }
        for item in target_contract.get("primitive_capabilities", [])
        if isinstance(item, dict)
    ]
    theorem_assumptions = [
        {
            "id": str(item.get("id", "")),
            "statement": str(item.get("statement", "")),
        }
        for item in _dict(semi_open.get("theoremization")).get("assumptions", [])
        if isinstance(item, dict)
    ]
    positive = _dict(frontier.get("positive_target"))
    projected_positive = _dict(semi_open.get("positive_target"))
    refutation = _dict(frontier.get("refutation_target"))
    projected_refutation = _dict(semi_open.get("refutation_target"))
    expected_scope = [
        str(frontier.get("scope", "")),
        *[
            str(item.get("statement", ""))
            for item in frontier.get("scope_constraints", [])
            if isinstance(item, dict)
        ],
    ]
    expected_scope = [item for item in expected_scope if item.strip()]
    errors: list[str] = []
    if projected_assumptions != expected_assumptions:
        errors.append("projected primitive assumptions differ from the candidate subset")
    if theorem_assumptions != expected_assumptions:
        errors.append("theoremization assumptions differ from the candidate subset")
    expected_context = copy.deepcopy(frontier.get("formal_context", {}))
    if target_contract.get("formal_context") != expected_context:
        errors.append("target contract formal context differs from the candidate")
    if semi_open.get("formal_context") != expected_context:
        errors.append("semi-open formal context differs from the candidate")
    if str(target_contract.get("target_claim_shape", "")) != str(
        positive.get("statement", "")
    ):
        errors.append("target contract changes the positive target statement")
    if str(projected_positive.get("statement", "")) != str(
        positive.get("statement", "")
    ):
        errors.append("semi-open projection changes the positive target statement")
    if _record_statements(projected_positive.get("verification_conditions")) != _strings(
        positive.get("verification_conditions")
    ):
        errors.append("semi-open projection changes positive verification conditions")
    if str(projected_refutation.get("statement", "")) != str(
        refutation.get("statement", "")
    ):
        errors.append("semi-open projection changes the refutation target statement")
    if _record_statements(projected_refutation.get("validation_conditions")) != _strings(
        refutation.get("verification_conditions")
    ):
        errors.append("semi-open projection changes refutation validation conditions")
    if _strings(
        _dict(semi_open.get("scope_and_assumptions")).get("scope_limits")
    ) != expected_scope:
        errors.append("semi-open projection changes scope limits")
    value_contract = _dict(target_contract.get("value_contract"))
    if str(value_contract.get("positive_outcome_value", "")) != str(
        frontier.get("value_if_proved", "")
    ):
        errors.append("target contract changes the proof value")
    if str(value_contract.get("negative_outcome_value", "")) != str(
        frontier.get("value_if_refuted", "")
    ):
        errors.append("target contract changes the refutation value")
    expected_cores = [
        (str(item.get("id", "")), str(item.get("statement", "")))
        for item in frontier.get("unresolved_cores", [])
        if isinstance(item, dict)
    ]
    projected_cores = [
        (str(item.get("id", "")), str(item.get("statement", "")))
        for item in target_contract.get("required_nonroutine_capabilities", [])
        if isinstance(item, dict)
    ]
    if projected_cores != expected_cores:
        errors.append("target contract does not preserve unresolved cores one-to-one")
    obligation_outputs = [
        str(output.get("id", ""))
        for obligation in target_contract.get("open_obligations", [])
        if isinstance(obligation, dict)
        for output in obligation.get("outputs", [])
        if isinstance(output, dict)
    ]
    if obligation_outputs != [core_id for core_id, _ in expected_cores]:
        errors.append("target open obligations do not map one-to-one to unresolved cores")
    if semi_open.get("open_obligations") != target_contract.get("open_obligations"):
        errors.append("semi-open projection changes the unresolved core obligations")
    return errors


def _projection_evidence(
    candidate: dict[str, Any], *, claim: str, supports_fields: list[str]
) -> dict[str, Any]:
    source_refs = [
        str(item.get("locator", ""))
        for item in _dict(candidate.get("evidence")).get("source_refs", [])
        if isinstance(item, dict) and str(item.get("locator", "")).strip()
    ]
    return {
        "id": "joint_candidate_projection",
        "claim": claim,
        "status": "directly_derived",
        "source_refs": source_refs,
        "basis": [
            str(candidate.get("id", "")),
            str(candidate.get("candidate_revision_hash", "")),
        ],
        "supports_fields": supports_fields,
        "limits": (
            "Compatibility projection preserves the candidate contract but does not "
            "establish its mathematical claim."
        ),
    }


def _joint_metadata(
    candidate: dict[str, Any],
    *,
    anchor: dict[str, Any],
    coverage_assessment: dict[str, Any],
) -> dict[str, Any]:
    return {
        "joint_candidate_reference": {
            "id": str(candidate.get("id", "")),
            "revision": int(candidate.get("revision", 0) or 0),
            "revision_hash": str(candidate.get("candidate_revision_hash", "")),
        },
        "target_anchor_reference": {
            "id": str(anchor.get("id", "")),
            "anchor_hash": str(anchor.get("anchor_hash", "")),
        },
        "joint_coverage_assessment_reference": {
            "id": str(coverage_assessment.get("id", "")),
            "assessment_hash": str(coverage_assessment.get("assessment_hash", "")),
        },
        "compatibility_projection": JOINT_PROJECTION_VERSION,
        "projection_semantic_hash": joint_projection_semantic_hash(
            candidate,
            anchor=anchor,
            coverage_assessment=coverage_assessment,
        ),
    }


def joint_projection_semantic_hash(
    candidate: dict[str, Any],
    *,
    anchor: dict[str, Any],
    coverage_assessment: dict[str, Any],
) -> str:
    """Hash only the candidate mathematics preserved by compatibility projection."""
    return canonical_hash(
        _candidate_projection_semantics(
            candidate,
            anchor=anchor,
            coverage_assessment=coverage_assessment,
        )
    )


def joint_projection_record_is_current(
    record: dict[str, Any],
    *,
    candidate: dict[str, Any],
    anchor: dict[str, Any],
    coverage_assessment: dict[str, Any],
) -> bool:
    """Return whether a projected record exactly represents the current candidate."""
    metadata = record.get("metadata")
    if not isinstance(metadata, dict):
        return False
    candidate_ref = metadata.get("joint_candidate_reference")
    anchor_ref = metadata.get("target_anchor_reference")
    coverage_ref = metadata.get("joint_coverage_assessment_reference")
    if (
        not isinstance(candidate_ref, dict)
        or not isinstance(anchor_ref, dict)
        or not isinstance(coverage_ref, dict)
    ):
        return False
    return bool(
        metadata.get("compatibility_projection") == JOINT_PROJECTION_VERSION
        and metadata.get("projection_semantic_hash")
        == joint_projection_semantic_hash(
            candidate,
            anchor=anchor,
            coverage_assessment=coverage_assessment,
        )
        and str(candidate_ref.get("id", "")) == str(candidate.get("id", ""))
        and int(candidate_ref.get("revision", 0) or 0)
        == int(candidate.get("revision", 0) or 0)
        and str(candidate_ref.get("revision_hash", ""))
        == str(candidate.get("candidate_revision_hash", ""))
        and str(anchor_ref.get("id", "")) == str(anchor.get("id", ""))
        and str(anchor_ref.get("anchor_hash", ""))
        == str(anchor.get("anchor_hash", ""))
        and str(coverage_ref.get("id", ""))
        == str(coverage_assessment.get("id", ""))
        and str(coverage_ref.get("assessment_hash", ""))
        == str(coverage_assessment.get("assessment_hash", ""))
    )


def _candidate_projection_semantics(
    candidate: dict[str, Any],
    *,
    anchor: dict[str, Any],
    coverage_assessment: dict[str, Any],
) -> dict[str, Any]:
    frontier = _dict(candidate.get("frontier"))
    return {
        "assumptions": _candidate_primitives(candidate, anchor=anchor),
        "formal_context": copy.deepcopy(frontier.get("formal_context", {})),
        "positive_target": copy.deepcopy(frontier.get("positive_target", {})),
        "refutation_target": copy.deepcopy(frontier.get("refutation_target", {})),
        "unresolved_cores": copy.deepcopy(frontier.get("unresolved_cores", [])),
        "scope": str(frontier.get("scope", "")),
        "scope_constraints": copy.deepcopy(frontier.get("scope_constraints", [])),
        "value_if_proved": str(frontier.get("value_if_proved", "")),
        "value_if_refuted": str(frontier.get("value_if_refuted", "")),
        "coverage_selection": {
            "id": str(coverage_assessment.get("id", "")),
            "assessment_hash": str(coverage_assessment.get("assessment_hash", "")),
            "primary_mechanism_id": str(
                coverage_assessment.get("primary_mechanism_id", "")
            ),
            "selected_mechanism_ids": _unique_strings(
                coverage_assessment.get("selected_mechanism_ids")
            ),
            "composition_steps": copy.deepcopy(
                coverage_assessment.get("composition_steps", [])
            ),
            "mechanism_revision_hashes": copy.deepcopy(
                coverage_assessment.get("mechanism_revision_hashes", {})
            ),
        },
    }


def _projection_suffix(candidate: dict[str, Any]) -> str:
    fingerprint = str(candidate.get("candidate_revision_hash", ""))[:12]
    return slug(f"{candidate.get('id', 'candidate')}_{fingerprint}").lower()


def _compatibility_capability_id(value: Any) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "_", str(value or "").strip().lower()).strip(
        "_"
    )[:96]


def _first_check(value: Any) -> str:
    if not isinstance(value, list):
        return "No check was recorded."
    for item in value:
        if not isinstance(item, dict):
            continue
        text = str(
            item.get("setup") or item.get("calculation") or item.get("outcome") or ""
        ).strip()
        if text:
            return text
    return "No check was recorded."


def _record_statements(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [
        str(item.get("statement", "")).strip()
        for item in value
        if isinstance(item, dict) and str(item.get("statement", "")).strip()
    ]


def _strings(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(str(item).strip() for item in value if str(item).strip()))


def _unique_strings(value: Any) -> list[str]:
    if isinstance(value, (str, bytes, dict)) or value is None:
        return []
    try:
        items = list(value)
    except TypeError:
        return []
    return list(
        dict.fromkeys(str(item).strip() for item in items if str(item).strip())
    )


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _raise_contract_errors(label: str, errors: list[str]) -> None:
    if errors:
        raise ValueError(f"{label} failed: {'; '.join(errors)}")


__all__ = [
    "JOINT_PROJECTION_VERSION",
    "JointProjectionError",
    "joint_projection_record_is_current",
    "joint_projection_semantic_hash",
    "project_accepted_candidate",
]
