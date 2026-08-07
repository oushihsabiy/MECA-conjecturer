from __future__ import annotations

import copy
import json
import pathlib

import pytest

_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
from conjecturer.pipeline import critic, joint_agents
from conjecturer.pipeline.contracts import (
    bundle_contract_errors,
    canonical_hash,
    canonical_runtime_hash,
    mechanism_contract_errors,
    semi_open_contract_errors,
)
from conjecturer.pipeline.fixtures import mock_raw_seeds
from conjecturer.pipeline.joint_agents import (
    FinalChallenger,
    MechanismFrontierExplorer,
)
from conjecturer.pipeline.joint_contracts import (
    bind_candidate_coverage_assessment,
    bind_joint_mechanism_dependencies,
    build_mechanism_acceptance_receipt,
    build_target_anchor,
    candidate_challenge_errors,
    emit_eligibility_errors,
    joint_coverage_assessment_errors,
    joint_mechanism_errors,
    joint_mechanism_dependency_errors,
    joint_mechanism_repair_invariant_errors,
    joint_pipeline_state_errors,
    mechanism_acceptance_receipt_envelope_errors,
    mechanism_acceptance_receipt_errors,
    normalize_candidate_challenge,
    normalize_joint_capability,
    normalize_joint_coverage_assessment,
    normalize_joint_mechanism,
    normalize_joint_pipeline_state,
    normalize_research_candidate,
    refresh_research_candidate_hash,
    research_candidate_errors,
    select_candidate_mechanisms,
    target_anchor_errors,
    transition_research_candidate,
)
from conjecturer.pipeline.joint_projection import (
    JOINT_PROJECTION_VERSION,
    _joint_projection_semantic_errors,
    project_accepted_candidate,
)


def _seed() -> dict:
    return copy.deepcopy(mock_raw_seeds()[1])


def _candidate_payload(*, action: str = "awaiting_explorer") -> dict:
    semantic_delta = (
        ["Restrict the frontier to one-dimensional entropy geometry."]
        if action == "revise_frontier"
        else []
    )
    return {
        "frontier": {
            "title": "Boundary-safe accepted-step decrease",
            "statement": (
                "Determine whether the local entropy certificate implies accepted-step "
                "potential decrease."
            ),
            "scope": "Two-coordinate entropy geometry on certified accepted steps.",
            "base_assumption_ids": [],
            "scope_constraints": [
                {
                    "id": "local_only",
                    "statement": "Only certified accepted steps are in scope.",
                    "rationale": "This excludes the known global-TSE restatement.",
                }
            ],
            "formal_context": {},
            "positive_target": {
                "id": "positive",
                "statement": "The accepted-step potential does not increase.",
                "verification_conditions": [
                    "Derive the decrease from primitive data."
                ],
            },
            "refutation_target": {
                "id": "refute",
                "statement": (
                    "Exhibit a certified accepted step with increasing potential."
                ),
                "verification_conditions": [
                    "Check the certificate and potential change."
                ],
            },
            "unresolved_cores": [
                {
                    "id": "uniform_boundary_margin",
                    "statement": (
                        "Prove a uniform boundary-margin estimate for every "
                        "certified accepted step in scope."
                    ),
                    "obstruction_class": "structural_bridge",
                    "why_nonformal": (
                        "The estimate needs a new uniform inequality, not a "
                        "definition, notation, type, or domain adapter."
                    ),
                    "boundedness": "Only the declared two-coordinate geometry is in scope.",
                    "smallest_progress_certificate": (
                        "Prove the estimate for one boundary-adjacent one-parameter family."
                    ),
                    "coupling_rationale": "This is the sole residual mathematical core.",
                }
            ],
            "value_if_proved": "Supplies a local route to acceleration.",
            "value_if_refuted": (
                "Locates a concrete obstruction to the local route."
            ),
        },
        "evidence": {
            "source_refs": [
                {
                    "locator": "source/paper_analysis/example.md",
                    "claim": "Existing work uses a global condition.",
                    "relation": "closest_result",
                    "evidence_level": "source_card",
                }
            ],
            "toy_checks": [
                {
                    "id": "toy_check_1",
                    "setup": "Two-coordinate simplex.",
                    "calculation": "Evaluate one accepted update.",
                    "outcome": "The margin remains positive.",
                }
            ],
            "counterexample_checks": [
                {
                    "id": "counterexample_1",
                    "setup": "Drive one coordinate to the boundary.",
                    "assumption_check": "Check the local certificate explicitly.",
                    "outcome": "No in-scope witness found in the toy family.",
                }
            ],
            "failed_attempts": [],
        },
        "search_control": {
            "counterexample_risk": "low",
            "counterexample_risk_reason": (
                "The fixture has no focused counterexample route requiring a probe."
            ),
            "action": action,
            "action_reason": "The frontier is explicit and bounded.",
            "semantic_delta": semantic_delta,
            "next_experiment": "Challenge the boundary-margin step.",
        },
    }


def test_research_candidate_preserves_optional_latex_round_trip() -> None:
    seed = _seed()
    anchor = build_target_anchor(seed, source_pack_hash="pack-hash")
    payload = _candidate_payload()
    frontier = payload["frontier"]
    frontier["scope_constraints"][0]["latex"] = r"x \in \mathcal{X}"
    frontier["formal_context"] = {
        "definitions": [
            {
                "id": "energy",
                "definition": "Define the energy E at x.",
                "mathematical_type": "definition",
                "domain": "x in X",
                "quantifiers": [],
                "latex": r"E(x) := f(x) + g(x)",
            }
        ]
    }
    frontier["positive_target"]["latex"] = r"E(x_{k+1}) \le E(x_k)"
    frontier["positive_target"]["verification_conditions"] = [
        {
            "statement": "Verify the energy decrease.",
            "latex": r"E(x_{k+1}) - E(x_k) \le 0",
        }
    ]

    candidate = normalize_research_candidate(
        payload,
        seed=seed,
        anchor=anchor,
        candidate_id="candidate-latex",
        round_number=1,
    )

    normalized = candidate["frontier"]
    assert normalized["scope_constraints"][0]["latex"] == r"x \in \mathcal{X}"
    assert normalized["formal_context"]["definitions"][0]["latex"] == (
        r"E(x) := f(x) + g(x)"
    )
    assert normalized["positive_target"]["latex"] == (
        r"E(x_{k+1}) \le E(x_k)"
    )
    assert normalized["positive_target"]["verification_conditions"] == [
        {
            "statement": "Verify the energy decrease.",
            "latex": r"E(x_{k+1}) - E(x_k) \le 0",
        }
    ]


def test_research_candidate_validates_counterexample_risk_when_present() -> None:
    seed = _seed()
    anchor = build_target_anchor(seed, source_pack_hash="pack-hash")
    payload = _candidate_payload()
    payload["search_control"]["counterexample_risk"] = "medium"
    candidate = normalize_research_candidate(
        payload,
        seed=seed,
        anchor=anchor,
        candidate_id="candidate-risk",
        round_number=1,
    )

    assert (
        "research_candidate.search_control.counterexample_risk must be low or high"
        in research_candidate_errors(candidate, seed=seed, anchor=anchor)
    )

    payload["search_control"]["counterexample_risk"] = "high"
    payload["search_control"]["counterexample_risk_reason"] = ""
    candidate = normalize_research_candidate(
        payload,
        seed=seed,
        anchor=anchor,
        candidate_id="candidate-risk",
        round_number=1,
    )
    assert (
        "research_candidate.search_control.counterexample_risk_reason is required"
        in research_candidate_errors(candidate, seed=seed, anchor=anchor)
    )


def _mechanism_payload(
    *,
    output_id: str,
    output_statement: str,
    requires: list[dict] | None = None,
    metadata: dict | None = None,
) -> dict:
    payload = {
        "title": f"Derive {output_id}",
        "proof_object": f"a certificate for {output_statement}",
        "key_move": "Control boundary motion before applying relative smoothness.",
        "first_nonroutine_step": (
            "Derive a finite boundary margin from the local certificate."
        ),
        "derived_steps": [
            {
                "id": f"derive_{output_id}",
                "statement": output_statement,
                "status": "conjectural",
                "basis": "toy_check_1",
            }
        ],
        "support_boundary": {
            "supported_claim": output_statement,
            "excluded_core_ids": ["uniform_boundary_margin"],
            "noncoverage_statement": (
                "This intermediate does not prove the uniform boundary-margin core."
            ),
            "correctness_scope": "The declared two-coordinate accepted-step regime.",
        },
        "equations": [f"certificate(step) => {output_id}"],
        "interface": {
            "requires": copy.deepcopy(requires or []),
            "provides": {"id": output_id, "statement": output_statement}
        },
        "evidence": copy.deepcopy(_candidate_payload()["evidence"]),
    }
    if metadata is not None:
        payload["metadata"] = copy.deepcopy(metadata)
    return payload


def _challenge_payload(
    candidate: dict,
    *,
    coverage_assessment: dict | None = None,
    decision: str = "accept",
) -> dict:
    del candidate, coverage_assessment
    return {
        "decision": decision,
        "statement_audit": {
            "outcome": "pass",
            "definition_closure_check": "Every object is defined.",
            "assumption_check": "All assumptions come from the anchor.",
            "target_duality_check": "The targets are exact scoped alternatives.",
        },
        "counterexample_audit": {
            "outcome": "pass",
            "tested_instance": "Two-coordinate boundary-adjacent instance.",
            "assumption_check": "The local certificate remains valid.",
            "calculation": "The potential change is nonpositive.",
            "failure_target": "none",
        },
        "value_audit": {
            "outcome": "pass",
            "closest_result_delta": "The source only proves the global condition.",
            "proof_value": "A proof establishes the local route.",
            "refutation_value": "A refutation locates a local obstruction.",
            "partial_progress_value": "A margin bound narrows the gap.",
        },
        "difficulty_audit": {
            "outcome": "pass",
            "bottleneck": "Control the boundary margin uniformly.",
            "boundedness_check": "The scope is finite and local.",
            "progress_certificate": "Prove one boundary-margin estimate.",
        },
        "strongest_objection": "Boundary uniformity remains delicate.",
        "repair_instructions": [],
        "split_rationale": "",
        "resolution_kind": "none",
        "resolution_summary": "",
    }


def _accepted_chain(
    count: int,
    *,
    seed: dict | None = None,
    base_assumption_ids: list[str] | None = None,
    verification_conditions: list[str] | None = None,
) -> tuple[dict, dict, dict, list[dict], dict]:
    seed = copy.deepcopy(seed) if seed is not None else _seed()
    anchor = build_target_anchor(seed, source_pack_hash="pack-hash")
    candidate_payload = _candidate_payload()
    if base_assumption_ids is not None:
        candidate_payload["frontier"]["base_assumption_ids"] = list(
            base_assumption_ids
        )
    if verification_conditions is not None:
        candidate_payload["frontier"]["positive_target"][
            "verification_conditions"
        ] = list(verification_conditions)
    candidate = normalize_research_candidate(
        candidate_payload,
        seed=seed,
        anchor=anchor,
        candidate_id="candidate-1",
        round_number=1,
    )
    mechanism_ids: list[str] = []
    accepted_ids: list[str] = []
    mechanisms: list[dict] = []
    for position in range(1, count + 1):
        mechanism_id = f"joint-mechanism-{position}"
        mechanism_ids.append(mechanism_id)
        proposal_payload = _candidate_payload(
            action="propose_mechanism" if position == 1 else "add_mechanism"
        )
        proposal_payload["frontier"]["base_assumption_ids"] = list(
            candidate["frontier"]["base_assumption_ids"]
        )
        if verification_conditions is not None:
            proposal_payload["frontier"]["positive_target"][
                "verification_conditions"
            ] = list(verification_conditions)
        proposal = normalize_research_candidate(
            proposal_payload,
            seed=seed,
            anchor=anchor,
            candidate_id="candidate-1",
            round_number=position + 1,
            previous=candidate,
            mechanism_ids=mechanism_ids,
            accepted_mechanism_ids=accepted_ids,
            rejected_mechanism_ids=[],
            pending_mechanism_id=mechanism_id,
        )
        is_primary = position == count
        output_id = f"supporting_intermediate_{position}"
        output_statement = f"Supporting intermediate {position} is available."
        requires = (
            [
                copy.deepcopy(item["interface"]["provides"][0])
                for item in mechanisms[-1:]
            ]
            if is_primary
            else []
        )
        mechanism = normalize_joint_mechanism(
            _mechanism_payload(
                output_id=output_id,
                output_statement=output_statement,
                requires=requires,
            ),
            seed=seed,
            anchor=anchor,
            candidate=proposal,
            mechanism_id=mechanism_id,
            chain_position=position,
            role="primary" if is_primary else "support",
        )
        if is_primary and mechanisms:
            mechanism = bind_joint_mechanism_dependencies(
                mechanism,
                candidate=proposal,
                mechanisms=mechanisms,
            )
        assert joint_mechanism_errors(
            mechanism,
            seed=seed,
            anchor=anchor,
            candidate=proposal,
            mechanisms=[*mechanisms, mechanism],
        ) == []
        mechanism["status"] = "accepted"
        accepted_ids.append(mechanism_id)
        mechanisms.append(mechanism)
        candidate = transition_research_candidate(
            proposal,
            mechanism_ids=mechanism_ids,
            accepted_mechanism_ids=accepted_ids,
            rejected_mechanism_ids=[],
            pending_mechanism_id="",
            action="awaiting_explorer",
            action_reason="Mechanism Critic promoted the proposal.",
        )
    candidate = transition_research_candidate(
        candidate,
        mechanism_ids=mechanism_ids,
        accepted_mechanism_ids=accepted_ids,
        rejected_mechanism_ids=[],
        pending_mechanism_id="",
        action="emit",
        action_reason="Coverage review may now select substantive partial support.",
    )
    assert candidate["mechanism_set"]["primary_mechanism_id"] == ""
    assert candidate["mechanism_set"]["support_mechanism_ids"] == []
    composition_steps = [
        {
            "mechanism_id": mechanism["id"],
            "composition_claim": (
                "Produce an independent ingredient."
                if mechanism["id"] != mechanisms[-1]["id"]
                else "Use the latest intermediate to support the open target."
            ),
        }
        for mechanism in mechanisms
    ]
    assessment = normalize_joint_coverage_assessment(
        {
            "decision": "substantive_partial",
            "decision_reason": "The mechanisms support the route while its core stays open.",
            "strongest_objection": "The uniform boundary estimate remains nonroutine.",
            "primary_mechanism_id": mechanisms[-1]["id"],
            "selected_mechanism_ids": [item["id"] for item in mechanisms],
            "composition_steps": composition_steps,
            "unresolved_cores": copy.deepcopy(
                candidate["frontier"]["unresolved_cores"]
            ),
            "support_assessment": {
                "outcome": "substantive_partial",
                "supported_path": " -> ".join(item["id"] for item in mechanisms),
                "substantive_contribution": (
                    "The selected intermediates constrain the boundary argument."
                ),
                "nonredundancy_check": (
                    "Removing a selected intermediate removes a declared support step."
                ),
            },
            "frontier_audit": {
                "outcome": "stable",
                "reason": "The mechanism search did not alter the frozen target.",
                "semantic_delta": [],
            },
            "semantic_reduction_audit": {
                "outcome": "substantive_partial",
                "checked_mechanism_ids": [item["id"] for item in mechanisms],
                "checked_dependency_bindings": [
                    copy.deepcopy(binding)
                    for mechanism in mechanisms
                    for binding in mechanism["dependency_bindings"]
                ],
                "target_path": "Apply the intermediates, then confront the open core.",
                "hidden_moves": [
                    item["statement"]
                    for item in candidate["frontier"]["unresolved_cores"]
                ],
            },
        },
        candidate=candidate,
        mechanisms=mechanisms,
        attempt=1,
    )
    assessment["status"] = "current"
    assert joint_coverage_assessment_errors(
        assessment,
        candidate=candidate,
        mechanisms=mechanisms,
    ) == []
    candidate = bind_candidate_coverage_assessment(candidate, assessment)
    candidate["status"] = "accepted"
    return seed, anchor, candidate, mechanisms, assessment


def _coverage_raw(
    mechanisms: list[dict],
    *,
    decision: str,
    primary_mechanism_id: str,
    selected_mechanism_ids: list[str],
    composition_order: list[str] | None = None,
    next_support_brief: dict | None = None,
) -> dict:
    by_id = {item["id"]: item for item in mechanisms}
    ordered_ids = composition_order or selected_mechanism_ids
    available_ids = [
        output["id"]
        for mechanism_id in selected_mechanism_ids
        for output in by_id[mechanism_id]["interface"]["provides"]
    ]
    if decision == "insufficient_support":
        missing = next(
            (
                capability
                for mechanism_id in ordered_ids
                for capability in by_id[mechanism_id]["interface"]["requires"]
                if capability["id"] not in available_ids
            ),
            None,
        )
        brief = next_support_brief or {
            "gap_id": missing["id"] if missing else "semantic_gap",
            "gap_statement": (
                missing["statement"]
                if missing
                else "Find another nonredundant ingredient for the target route."
            ),
            "suggested_kind": "independent_ingredient",
            "available_input_capability_ids": available_ids,
            "recommended_input_capability_ids": available_ids[:1],
            "success_condition": "The new ingredient creates a credible route to a merge.",
            "nonredundancy_requirement": "It must add information not contained in the current move.",
        }
    else:
        brief = next_support_brief or {}
    unresolved_cores = copy.deepcopy(
        _candidate_payload()["frontier"]["unresolved_cores"]
    )
    return {
        "decision": decision,
        "decision_reason": "The selected interfaces need a semantic coverage judgment.",
        "strongest_objection": "One nonroutine implication still needs independent scrutiny.",
        "primary_mechanism_id": primary_mechanism_id,
        "selected_mechanism_ids": selected_mechanism_ids,
        "composition_steps": [
            {
                "mechanism_id": mechanism_id,
                "composition_claim": f"Apply {mechanism_id} at its declared interface.",
            }
            for mechanism_id in ordered_ids
        ],
        "next_support_brief": brief,
        "unresolved_cores": [] if decision == "full_coverage" else unresolved_cores,
        "support_assessment": {
            "outcome": (
                "substantive_partial"
                if decision == "substantive_partial"
                else "insufficient"
                if decision == "insufficient_support"
                else "complete"
                if decision == "full_coverage"
                else ""
            ),
            "supported_path": "Compose the selected support interfaces.",
            "substantive_contribution": "The selected intermediates constrain the route.",
            "nonredundancy_check": "Each selected output adds a declared intermediate.",
        },
        "frontier_audit": {
            "outcome": "stable",
            "reason": "The frozen frontier remains the right target.",
            "semantic_delta": [],
        },
        "semantic_reduction_audit": {
            "outcome": (
                decision
                if decision in {
                    "substantive_partial",
                    "insufficient_support",
                    "full_coverage",
                }
                else "inconclusive"
            ),
            "checked_mechanism_ids": selected_mechanism_ids,
            "checked_dependency_bindings": [
                copy.deepcopy(binding)
                for mechanism_id in selected_mechanism_ids
                for binding in by_id[mechanism_id]["dependency_bindings"]
            ],
            "target_path": "Compose the selected mechanism interfaces toward the target.",
            "hidden_moves": (
                [item["statement"] for item in unresolved_cores]
                if decision == "substantive_partial"
                else []
            ),
        },
    }


def _rehash_receipt(receipt: dict) -> None:
    receipt["receipt_hash"] = canonical_runtime_hash(
        {
            key: copy.deepcopy(value)
            for key, value in receipt.items()
            if key not in {"receipt_hash", "status", "metadata"}
        }
    )


def _rehash_assessment(assessment: dict) -> None:
    assessment["assessment_hash"] = canonical_hash(
        {
            key: copy.deepcopy(value)
            for key, value in assessment.items()
            if key not in {"assessment_hash", "status"}
        }
    )


def test_target_anchor_is_deterministic_and_hash_bound() -> None:
    seed = _seed()
    anchor = build_target_anchor(seed, source_pack_hash="pack-hash")

    assert target_anchor_errors(anchor, seed=seed) == []
    assert anchor == build_target_anchor(seed, source_pack_hash="pack-hash")
    assert anchor["assumption_boundary"] == [
        {
            **item,
            "source": "raw_seed",
        }
        for item in seed["readiness"]["claim_shape"]["assumptions"]
    ]

    tampered = copy.deepcopy(anchor)
    tampered["target_family"] = "forged target"
    assert "target_anchor.anchor_hash is stale" in target_anchor_errors(
        tampered, seed=seed
    )


def test_emit_requires_a_critic_accepted_mechanism() -> None:
    seed = _seed()
    anchor = build_target_anchor(seed, source_pack_hash="pack-hash")
    empty = normalize_research_candidate(
        _candidate_payload(action="emit"),
        seed=seed,
        anchor=anchor,
        candidate_id="candidate-empty",
        round_number=2,
    )
    assert "at least one Critic-accepted mechanism is required before emit" in (
        emit_eligibility_errors(empty, stable_rounds_required=1)
    )

    _, _, accepted, _, assessment = _accepted_chain(1)
    assert research_candidate_errors(accepted, seed=seed, anchor=anchor) == []
    assert emit_eligibility_errors(
        accepted,
        stable_rounds_required=2,
        coverage_assessment=assessment,
    ) == []


def test_emit_requires_a_current_probe_for_high_counterexample_risk() -> None:
    _, _, candidate, _, assessment = _accepted_chain(1)
    candidate = copy.deepcopy(candidate)
    candidate["search_control"]["counterexample_risk"] = "high"
    candidate["search_control"]["counterexample_risk_reason"] = (
        "A boundary family remains a credible direct attack."
    )
    candidate = refresh_research_candidate_hash(candidate)

    assert (
        "high-risk candidate requires a current no-counterexample frontier "
        "refutation probe before emit"
        in emit_eligibility_errors(
            candidate,
            stable_rounds_required=2,
            coverage_assessment=assessment,
        )
    )


def test_candidate_does_not_preassign_primary_or_support_roles() -> None:
    _, _, candidate, _, assessment = _accepted_chain(2)
    mechanism_set = candidate["mechanism_set"]

    assert mechanism_set["primary_mechanism_id"] == ""
    assert mechanism_set["support_mechanism_ids"] == []

    unbound = copy.deepcopy(candidate)
    unbound["mechanism_set"]["coverage_assessment_reference"] = {}
    rebound = bind_candidate_coverage_assessment(unbound, assessment)
    assert rebound["revision"] == unbound["revision"]
    assert rebound["candidate_revision_hash"] == unbound["candidate_revision_hash"]
    assert rebound["mechanism_set"]["coverage_assessment_reference"] == {
        "id": assessment["id"],
        "assessment_hash": assessment["assessment_hash"],
    }


def test_coverage_can_choose_any_selected_mechanism_as_packaging_lead() -> None:
    _, _, candidate, mechanisms, _ = _accepted_chain(2)
    ingredient_id, merge_id = [item["id"] for item in mechanisms]
    derived_candidate = select_candidate_mechanisms(
        candidate,
        primary_mechanism_id=ingredient_id,
        selected_mechanism_ids=[ingredient_id, merge_id],
    )
    assessment = normalize_joint_coverage_assessment(
        _coverage_raw(
            mechanisms,
            decision="substantive_partial",
            primary_mechanism_id=merge_id,
            selected_mechanism_ids=[ingredient_id, merge_id],
        ),
        candidate=derived_candidate,
        mechanisms=mechanisms,
        attempt=2,
    )
    assert joint_coverage_assessment_errors(
        assessment,
        candidate=derived_candidate,
        mechanisms=mechanisms,
    ) == []
    assert derived_candidate["mechanism_set"]["primary_mechanism_id"] == ingredient_id
    assert assessment["primary_mechanism_id"] == merge_id


def test_lead_with_uncovered_input_requests_another_support() -> None:
    _, _, candidate, mechanisms, _ = _accepted_chain(2)
    merge = mechanisms[-1]
    assessment = normalize_joint_coverage_assessment(
        _coverage_raw(
            mechanisms,
            decision="insufficient_support",
            primary_mechanism_id=merge["id"],
            selected_mechanism_ids=[merge["id"]],
        ),
        candidate=candidate,
        mechanisms=mechanisms,
        attempt=2,
    )

    assert [item["id"] for item in assessment["missing_capabilities"]] == [
        "positive",
        "supporting_intermediate_1",
    ]
    assert any(
        "composition is not topological" in error
        for error in joint_coverage_assessment_errors(
            assessment,
            candidate=candidate,
            mechanisms=mechanisms,
        )
    )


def test_insufficient_support_accepts_a_lightweight_semantic_brief() -> None:
    _, _, candidate, mechanisms, _ = _accepted_chain(1)
    current = mechanisms[0]
    assessment = normalize_joint_coverage_assessment(
        _coverage_raw(
            mechanisms,
            decision="insufficient_support",
            primary_mechanism_id=current["id"],
            selected_mechanism_ids=[current["id"]],
            next_support_brief={
                "gap_id": "independent_check",
                "gap_statement": "Find a structurally independent ingredient.",
                "suggested_kind": "independent_ingredient",
                "available_input_capability_ids": ["supporting_intermediate_1"],
                "recommended_input_capability_ids": [],
                "success_condition": "The ingredient survives a different toy family.",
                "nonredundancy_requirement": "It cannot restate the current target route.",
            },
        ),
        candidate=candidate,
        mechanisms=mechanisms,
        attempt=2,
    )
    assert [item["id"] for item in assessment["missing_capabilities"]] == [
        "positive"
    ]
    errors = joint_coverage_assessment_errors(
        assessment,
        candidate=candidate,
        mechanisms=mechanisms,
    )
    assert errors == []


def test_coverage_rejects_the_legacy_needs_mechanism_alias() -> None:
    _, _, candidate, mechanisms, _ = _accepted_chain(1)
    current = mechanisms[0]
    raw = _coverage_raw(
        mechanisms,
        decision="substantive_partial",
        primary_mechanism_id=current["id"],
        selected_mechanism_ids=[current["id"]],
    )
    raw["decision"] = "needs_mechanism"
    assessment = normalize_joint_coverage_assessment(
        raw,
        candidate=candidate,
        mechanisms=mechanisms,
        attempt=2,
    )

    assert assessment["decision"] == "needs_mechanism"
    assert (
        "joint coverage assessment decision is invalid"
        in joint_coverage_assessment_errors(
            assessment,
            candidate=candidate,
            mechanisms=mechanisms,
        )
    )


def test_partial_support_rejects_wrong_composition_order() -> None:
    _, _, candidate, mechanisms, _ = _accepted_chain(2)
    ingredient_id, merge_id = [item["id"] for item in mechanisms]
    assessment = normalize_joint_coverage_assessment(
        _coverage_raw(
            mechanisms,
            decision="substantive_partial",
            primary_mechanism_id=merge_id,
            selected_mechanism_ids=[ingredient_id, merge_id],
            composition_order=[merge_id, ingredient_id],
        ),
        candidate=candidate,
        mechanisms=mechanisms,
        attempt=2,
    )

    assert [item["id"] for item in assessment["missing_capabilities"]] == [
        "positive"
    ]
    errors = joint_coverage_assessment_errors(
        assessment,
        candidate=candidate,
        mechanisms=mechanisms,
    )
    assert any("composition is not topological" in error for error in errors)


def test_dependency_bindings_are_producer_revision_and_output_bound() -> None:
    _, _, candidate, mechanisms, _ = _accepted_chain(2)
    ingredient, merge = mechanisms
    assert joint_mechanism_dependency_errors(
        merge,
        candidate=candidate,
        mechanisms=mechanisms,
        require_all=True,
    ) == []

    revised_ingredient = copy.deepcopy(ingredient)
    revised_ingredient["joint_mechanism_revision_hash"] = "revised"
    assert any(
        "revision is stale" in error
        for error in joint_mechanism_dependency_errors(
            merge,
            candidate=candidate,
            mechanisms=[revised_ingredient, merge],
            require_all=True,
        )
    )

    changed_output = copy.deepcopy(ingredient)
    changed_output["interface"]["provides"][0]["signature_hash"] = "changed"
    assert any(
        "output binding is stale" in error
        for error in joint_mechanism_dependency_errors(
            merge,
            candidate=candidate,
            mechanisms=[changed_output, merge],
            require_all=True,
        )
    )

    malformed = copy.deepcopy(merge)
    malformed["dependency_bindings"][0]["input_id"] = ""
    malformed["joint_mechanism_revision_hash"] = canonical_hash(
        {
            key: copy.deepcopy(value)
            for key, value in malformed.items()
            if key not in {"joint_mechanism_revision_hash", "status"}
        }
    )
    assert any(
        "dependency_bindings[0].input_id is required" in error
        for error in joint_mechanism_errors(
            malformed,
            candidate=candidate,
            mechanisms=[ingredient, malformed],
        )
    )


def test_coverage_binds_the_exact_gap_and_every_dependency_edge() -> None:
    _, _, candidate, mechanisms, _ = _accepted_chain(2)
    merge = mechanisms[-1]
    assessment = normalize_joint_coverage_assessment(
        _coverage_raw(
            mechanisms,
            decision="insufficient_support",
            primary_mechanism_id=merge["id"],
            selected_mechanism_ids=[item["id"] for item in mechanisms],
        ),
        candidate=candidate,
        mechanisms=mechanisms,
        attempt=2,
    )
    assert joint_coverage_assessment_errors(
        assessment,
        candidate=candidate,
        mechanisms=mechanisms,
    ) == []

    wrong_gap = copy.deepcopy(assessment)
    wrong_gap["next_support_brief"]["gap_id"] = "semantic_gap"
    _rehash_assessment(wrong_gap)
    assert "joint coverage next-support brief gap_id is stale" in (
        joint_coverage_assessment_errors(
            wrong_gap,
            candidate=candidate,
            mechanisms=mechanisms,
        )
    )

    unchecked_binding = copy.deepcopy(assessment)
    unchecked_binding["semantic_reduction_audit"][
        "checked_dependency_bindings"
    ] = []
    _rehash_assessment(unchecked_binding)
    assert (
        "joint coverage semantic audit must check every dependency binding"
        in joint_coverage_assessment_errors(
            unchecked_binding,
            candidate=candidate,
            mechanisms=mechanisms,
        )
    )


def test_compact_coverage_response_derives_runtime_bookkeeping() -> None:
    _, _, candidate, mechanisms, _ = _accepted_chain(2)
    raw = _coverage_raw(
        mechanisms,
        decision="substantive_partial",
        primary_mechanism_id=mechanisms[-1]["id"],
        selected_mechanism_ids=[item["id"] for item in mechanisms],
    )
    for field in (
        "primary_mechanism_id",
        "selected_mechanism_ids",
        "unresolved_cores",
    ):
        raw.pop(field)
    raw["strongest_objection"] = ""
    raw["semantic_reduction_audit"] = {
        "target_path": "Compose the mathematical intermediates toward the target."
    }

    assessment = normalize_joint_coverage_assessment(
        raw,
        candidate=candidate,
        mechanisms=mechanisms,
        attempt=2,
    )

    assert assessment["selected_mechanism_ids"] == [
        item["id"] for item in mechanisms
    ]
    assert assessment["primary_mechanism_id"] == mechanisms[-1]["id"]
    assert assessment["unresolved_cores"] == candidate["frontier"][
        "unresolved_cores"
    ]
    assert assessment["semantic_reduction_audit"]["checked_dependency_bindings"]
    assert joint_coverage_assessment_errors(
        assessment,
        candidate=candidate,
        mechanisms=mechanisms,
    ) == []


def test_compact_insufficient_coverage_derives_gap_and_available_inputs() -> None:
    _, _, candidate, mechanisms, _ = _accepted_chain(2)
    raw = _coverage_raw(
        mechanisms,
        decision="insufficient_support",
        primary_mechanism_id=mechanisms[-1]["id"],
        selected_mechanism_ids=[item["id"] for item in mechanisms],
    )
    for field in (
        "primary_mechanism_id",
        "selected_mechanism_ids",
        "unresolved_cores",
    ):
        raw.pop(field)
    raw["next_support_brief"] = {
        "gap_statement": "Establish one additional mathematical intermediate.",
        "suggested_kind": "independent_ingredient",
        "success_condition": "The intermediate materially constrains the target.",
        "nonredundancy_requirement": "It is not implied by current outputs.",
    }
    raw["semantic_reduction_audit"] = {
        "target_path": "Compose current support and identify the remaining gap."
    }

    assessment = normalize_joint_coverage_assessment(
        raw,
        candidate=candidate,
        mechanisms=mechanisms,
        attempt=2,
    )
    brief = assessment["next_support_brief"]

    assert brief["gap_id"]
    assert brief["available_input_capability_ids"]
    assert brief["recommended_input_capability_ids"] == brief[
        "available_input_capability_ids"
    ]
    assert joint_coverage_assessment_errors(
        assessment,
        candidate=candidate,
        mechanisms=mechanisms,
    ) == []


def test_dependency_binding_uses_candidate_acceptance_order_for_duplicate_signature() -> None:
    _, _, candidate, mechanisms, _ = _accepted_chain(2)
    original = mechanisms[0]
    duplicate = copy.deepcopy(original)
    duplicate["id"] = "mechanism-duplicate-provider"
    duplicate["joint_mechanism_revision_hash"] = "duplicate-revision"
    consumer = copy.deepcopy(mechanisms[-1])
    candidate["mechanism_set"]["accepted_mechanism_ids"] = [
        duplicate["id"],
        original["id"],
    ]

    rebound = bind_joint_mechanism_dependencies(
        consumer,
        candidate=candidate,
        mechanisms=[original, duplicate, consumer],
    )

    assert rebound["depends_on_mechanism_ids"] == [duplicate["id"]]


def test_coverage_assessment_binds_every_accepted_mechanism_revision() -> None:
    _, _, candidate, mechanisms, assessment = _accepted_chain(3)
    assert set(assessment["accepted_mechanism_revision_hashes"]) == {
        item["id"] for item in mechanisms
    }

    stale = copy.deepcopy(assessment)
    stale["accepted_mechanism_revision_hashes"].pop(mechanisms[0]["id"])
    stale["assessment_hash"] = canonical_hash(
        {
            key: copy.deepcopy(value)
            for key, value in stale.items()
            if key not in {"assessment_hash", "status"}
        }
    )
    assert (
        "joint coverage assessment accepted mechanism revision set is stale"
        in joint_coverage_assessment_errors(
            stale,
            candidate=candidate,
            mechanisms=mechanisms,
        )
    )


def test_candidate_rejects_assumptions_outside_anchor() -> None:
    seed = _seed()
    anchor = build_target_anchor(seed, source_pack_hash="pack-hash")
    payload = _candidate_payload()
    payload["frontier"]["base_assumption_ids"].append("desired_conclusion")
    candidate = normalize_research_candidate(
        payload,
        seed=seed,
        anchor=anchor,
        candidate_id="candidate-1",
        round_number=1,
    )

    errors = research_candidate_errors(candidate, seed=seed, anchor=anchor)
    assert any("unknown base assumptions" in error for error in errors)


def test_formal_context_rejects_invalid_and_ambiguous_identity_fields() -> None:
    seed = _seed()
    anchor = build_target_anchor(seed, source_pack_hash="pack-hash")
    payload = _candidate_payload()
    payload["frontier"]["formal_context"] = {
        "variables": [
            {
                "id": "x",
                "role": "parameter",
                "sort": "real",
                "domain": "R",
                "quantifier": "forall",
                "provenance_refs": [],
            },
            {
                "id": "x",
                "role": "coefficient",
                "sort": "real",
                "domain": "",
                "quantifier": "sometimes",
                "provenance_refs": [],
            },
        ],
        "domains": [],
        "quantifiers": [
            {"kind": "forall", "variable": "ghost", "domain": "R"},
            {"kind": "forall", "variable": "ghost", "domain": "R"},
        ],
        "definitions": [
            {
                "id": "energy",
                "definition": "E(x) is the scoped energy.",
                "provenance_refs": [],
            },
            {
                "id": "energy",
                "definition": "E(x) is the desired conclusion.",
                "provenance_refs": [],
            },
        ],
        "assumptions": [],
    }
    candidate = normalize_research_candidate(
        payload,
        seed=seed,
        anchor=anchor,
        candidate_id="candidate-formal-context",
        round_number=1,
    )

    errors = research_candidate_errors(candidate, seed=seed, anchor=anchor)
    assert any("variables[1].id must be unique" in error for error in errors)
    assert any("variables[1].role is invalid" in error for error in errors)
    assert any("variables[1].domain is required" in error for error in errors)
    assert any("variables[1].quantifier is invalid" in error for error in errors)
    assert any("must reference a declared variable" in error for error in errors)
    assert any("duplicates an earlier quantifier" in error for error in errors)
    assert any("definitions[1].id must be unique" in error for error in errors)


def test_mechanism_rejects_forged_selected_anchor_assumption() -> None:
    seed = _seed()
    anchor = build_target_anchor(seed, source_pack_hash="pack-hash")
    assumption_id = anchor["assumption_boundary"][0]["id"]
    payload = _candidate_payload()
    payload["frontier"]["base_assumption_ids"] = [assumption_id]
    candidate = normalize_research_candidate(
        payload,
        seed=seed,
        anchor=anchor,
        candidate_id="candidate-forged-assumption",
        round_number=1,
    )
    mechanism = normalize_joint_mechanism(
        _mechanism_payload(
            output_id="ingredient",
            output_statement="A legitimate intermediate ingredient is available.",
            requires=[
                {
                    "id": assumption_id,
                    "statement": "Assume the desired conclusion outright.",
                    "kind": "anchor_assumption",
                }
            ],
        ),
        seed=seed,
        anchor=anchor,
        candidate=candidate,
        mechanism_id="joint-mechanism-forged-assumption",
    )

    errors = joint_mechanism_errors(
        mechanism,
        seed=seed,
        anchor=anchor,
        candidate=candidate,
    )
    assert any("reuses capability ID" in error for error in errors)
    assert any("must exactly match" in error for error in errors)


@pytest.mark.parametrize(
    "provides",
    [
        [],
        [
            {"id": "shared", "statement": "First output."},
            {"id": "shared", "statement": "Second output."},
        ],
    ],
)
def test_mechanism_requires_exactly_one_declared_output(provides: list[dict]) -> None:
    seed = _seed()
    anchor = build_target_anchor(seed, source_pack_hash="pack-hash")
    candidate = normalize_research_candidate(
        _candidate_payload(),
        seed=seed,
        anchor=anchor,
        candidate_id="candidate-output-count",
        round_number=1,
    )
    raw = _mechanism_payload(
        output_id="unused",
        output_statement="This default output is replaced by the test.",
    )
    raw["interface"]["provides"] = provides
    mechanism = normalize_joint_mechanism(
        raw,
        seed=seed,
        anchor=anchor,
        candidate=candidate,
        mechanism_id="joint-mechanism-output-count",
    )

    assert len(mechanism["interface"]["provides"]) == len(provides)
    errors = joint_mechanism_errors(
        mechanism,
        seed=seed,
        anchor=anchor,
        candidate=candidate,
    )
    assert "joint_mechanism.interface.provides must contain exactly one output" in errors
    if len(provides) > 1:
        assert any("reuses capability ID" in error for error in errors)


def test_mechanism_repair_cannot_mutate_its_output_capability() -> None:
    seed, anchor, candidate, mechanisms, _ = _accepted_chain(1)
    previous = mechanisms[0]
    repaired = normalize_joint_mechanism(
        _mechanism_payload(
            output_id="replacement_output",
            output_statement="A different output is now claimed.",
        ),
        seed=seed,
        anchor=anchor,
        candidate=candidate,
        mechanism_id=previous["id"],
        chain_position=int(previous["proposal_index"]),
        role=str(previous["role"]),
        previous=previous,
    )

    assert (
        "joint mechanism repair must preserve its output capability"
        in joint_mechanism_repair_invariant_errors(repaired, previous=previous)
    )

    empty_raw = _mechanism_payload(
        output_id="unused",
        output_statement="This output is deliberately removed.",
    )
    empty_raw["interface"]["provides"] = []
    empty_repair = normalize_joint_mechanism(
        empty_raw,
        seed=seed,
        anchor=anchor,
        candidate=candidate,
        mechanism_id=previous["id"],
        chain_position=int(previous["proposal_index"]),
        role=str(previous["role"]),
        previous=previous,
    )
    assert empty_repair["interface"]["provides"] == []
    assert (
        "joint mechanism repair must preserve its output capability"
        in joint_mechanism_repair_invariant_errors(
            empty_repair,
            previous=previous,
        )
    )

    added_input_raw = {
        field: copy.deepcopy(previous.get(field))
        for field in (
            "title",
            "proof_object",
            "key_move",
            "first_nonroutine_step",
            "derived_steps",
            "support_boundary",
            "equations",
            "interface",
            "evidence",
        )
    }
    added_input_raw["interface"]["requires"].append(
        {
            "id": "new_unreviewed_input",
            "statement": "An unreviewed extra input is available.",
            "kind": "mechanism_output",
        }
    )
    added_input_repair = normalize_joint_mechanism(
        added_input_raw,
        seed=seed,
        anchor=anchor,
        candidate=candidate,
        mechanism_id=previous["id"],
        chain_position=int(previous["proposal_index"]),
        role=str(previous["role"]),
        previous=previous,
    )
    assert (
        "joint mechanism repair must preserve its required capabilities"
        in joint_mechanism_repair_invariant_errors(
            added_input_repair,
            previous=previous,
        )
    )


def test_mechanism_receipt_is_revision_dependency_and_frontier_bound() -> None:
    seed, anchor, candidate, mechanisms, _ = _accepted_chain(2)
    mechanism = mechanisms[1]
    dependency_decision = {"decision": "promote", "record_id": mechanisms[0]["id"]}
    dependency_receipt = build_mechanism_acceptance_receipt(
        mechanisms[0],
        candidate=candidate,
        anchor=anchor,
        critic_decision=dependency_decision,
        dependency_receipt_ids=[],
        validation_mode="dry_run",
    )
    decision = {"decision": "promote", "record_id": mechanism["id"]}
    receipt = build_mechanism_acceptance_receipt(
        mechanism,
        candidate=candidate,
        anchor=anchor,
        critic_decision=decision,
        dependency_receipt_ids=[dependency_receipt["id"]],
        validation_mode="dry_run",
    )

    assert mechanism_acceptance_receipt_errors(
        receipt,
        mechanism=mechanism,
        candidate=candidate,
        anchor=anchor,
        critic_decision=decision,
        dependency_receipt_ids=[dependency_receipt["id"]],
    ) == []

    forged = copy.deepcopy(receipt)
    forged["dependency_receipt_ids"] = ["forged-receipt"]
    _rehash_receipt(forged)
    assert "mechanism acceptance receipt dependencies are stale" in (
        mechanism_acceptance_receipt_errors(
            forged,
            mechanism=mechanism,
            candidate=candidate,
            anchor=anchor,
            critic_decision=decision,
            dependency_receipt_ids=[dependency_receipt["id"]],
        )
    )

    invalidated = copy.deepcopy(receipt)
    invalidated["status"] = "invalidated"
    invalidated["metadata"] = {"invalidation_reason": "frontier changed"}
    _rehash_receipt(invalidated)
    assert mechanism_acceptance_receipt_envelope_errors(invalidated) == []


def _projection_files(tmp_path: pathlib.Path) -> dict[str, pathlib.Path]:
    return {
        name: tmp_path / f"{name}.jsonl"
        for name in (
            "raw_seeds",
            "target_capability_contracts",
            "frontier_items",
            "joint_mechanisms",
            "mechanisms",
            "mechanism_bundles",
        )
    }


@pytest.mark.parametrize("count", [1, 2, 3])
def test_accepted_chain_projects_to_frozen_compatibility_contracts(
    tmp_path: pathlib.Path, count: int
) -> None:
    seed, anchor, candidate, joint_mechanisms, assessment = _accepted_chain(count)
    files = _projection_files(tmp_path)
    projected = project_accepted_candidate(
        candidate,
        seed=seed,
        anchor=anchor,
        joint_mechanisms=joint_mechanisms,
        coverage_assessment=assessment,
        artifact_files=files,
    )

    mechanisms = projected["mechanisms"]
    bundle = projected["mechanism_bundle"]
    target = projected["target_capability_contract"]
    frontier = projected["frontier_item"]
    semi_open = projected["semi_open_problem"]
    assert len(mechanisms) == count
    assert [item["role"] for item in mechanisms] == [
        *(["support"] * (count - 1)),
        "primary",
    ]
    assert bundle["source_mechanism_ids"] == [
        item["id"] for item in mechanisms
    ]
    assert [
        item["mechanism_id"] for item in bundle["composition_steps"]
    ] == bundle["source_mechanism_ids"]
    assert bundle["primary_mechanism_id"] == mechanisms[-1]["id"]
    assert projected["mechanism_support_requests"] == []
    assert bundle_contract_errors(
        bundle,
        mechanisms,
        require_closed=True,
        target_capability_contract=target,
        frontier_item=frontier,
    ) == []
    assert semi_open_contract_errors(
        semi_open,
        bundle,
        mechanisms,
        target_capability_contract=target,
        frontier_item=frontier,
    ) == []
    for mechanism in mechanisms:
        assert mechanism_contract_errors(
            mechanism,
            target_capability_contract=target,
            frontier_item=frontier,
        ) == []
        joint_id = mechanism["metadata"]["joint_mechanism_reference"]["id"]
        joint = next(item for item in joint_mechanisms if item["id"] == joint_id)
        assert mechanism["metadata"]["joint_mechanism_reference"] == {
            "id": joint["id"],
            "revision_hash": joint["joint_mechanism_revision_hash"],
            "record_file": str(files["joint_mechanisms"]),
        }
        assert mechanism["metadata"]["joint_derivation_outline"] == joint[
            "derived_steps"
        ]


def test_projection_assigns_unique_ids_to_multiple_verification_conditions(
    tmp_path: pathlib.Path,
) -> None:
    conditions = [
        "Give exact unrestricted upper and lower certificates.",
        "Prove the lower bound over all real coordinates.",
        "Exclude floating-point-only evidence.",
        "Do not infer a complete optimizer classification.",
    ]
    seed, anchor, candidate, mechanisms, assessment = _accepted_chain(
        1, verification_conditions=conditions
    )
    projected = project_accepted_candidate(
        candidate,
        seed=seed,
        anchor=anchor,
        joint_mechanisms=mechanisms,
        coverage_assessment=assessment,
        artifact_files=_projection_files(tmp_path),
    )

    validation_conditions = projected["semi_open_problem"]["positive_target"][
        "verification_conditions"
    ]
    ids = [item["id"] for item in validation_conditions]
    assert ids == [f"positive_verification_{index}" for index in range(1, 5)]
    assert len(ids) == len(set(ids))
    assert [item["statement"] for item in validation_conditions] == conditions
    assert projected["semi_open_problem"]["metadata"][
        "compatibility_projection"
    ] == JOINT_PROJECTION_VERSION


def test_projection_preserves_exact_candidate_assumption_subset(
    tmp_path: pathlib.Path,
) -> None:
    seed = _seed()
    seed["readiness"]["claim_shape"]["assumptions"] = [
        {"id": "assumption_a", "statement": "Assumption A holds."},
        {"id": "assumption_b", "statement": "Assumption B holds."},
    ]
    seed, anchor, candidate, joint_mechanisms, assessment = _accepted_chain(
        2, seed=seed, base_assumption_ids=["assumption_a"]
    )
    projected = project_accepted_candidate(
        candidate,
        seed=seed,
        anchor=anchor,
        joint_mechanisms=joint_mechanisms,
        coverage_assessment=assessment,
        artifact_files=_projection_files(tmp_path),
    )

    expected = [{"id": "assumption_a", "statement": "Assumption A holds."}]
    assert [
        {"id": item["id"], "statement": item["statement"]}
        for item in projected["target_capability_contract"][
            "primitive_capabilities"
        ]
    ] == expected
    assert [
        {"id": item["id"], "statement": item["statement"]}
        for item in projected["semi_open_problem"]["theoremization"][
            "assumptions"
        ]
    ] == expected
    assert [
        {"id": item["id"], "statement": item["statement"]}
        for item in projected["mechanisms"][0]["interface"]["requires"]
        if item.get("kind") == "primitive"
    ] == expected
    assert "assumption_b" not in json.dumps(projected)


def test_projection_matches_uppercase_anchor_ids_after_contract_normalization(
    tmp_path: pathlib.Path,
) -> None:
    seed = _seed()
    seed["readiness"]["claim_shape"]["assumptions"] = [
        {"id": "A1", "statement": "Uppercase anchor assumption holds."}
    ]
    seed, anchor, candidate, joint_mechanisms, assessment = _accepted_chain(
        1, seed=seed, base_assumption_ids=["A1"]
    )
    projected = project_accepted_candidate(
        candidate,
        seed=seed,
        anchor=anchor,
        joint_mechanisms=joint_mechanisms,
        coverage_assessment=assessment,
        artifact_files=_projection_files(tmp_path),
    )

    target = projected["target_capability_contract"]
    assert [item["id"] for item in target["primitive_capabilities"]] == ["a1"]
    assert projected["mechanisms"][0]["interface"]["requires"][0]["id"] == "a1"
    assert _joint_projection_semantic_errors(
        candidate,
        anchor=anchor,
        target_contract=target,
        semi_open=projected["semi_open_problem"],
    ) == []


def test_unconditional_candidate_does_not_gain_a_generic_primitive(
    tmp_path: pathlib.Path,
) -> None:
    seed, anchor, candidate, joint_mechanisms, assessment = _accepted_chain(1)
    projected = project_accepted_candidate(
        candidate,
        seed=seed,
        anchor=anchor,
        joint_mechanisms=joint_mechanisms,
        coverage_assessment=assessment,
        artifact_files=_projection_files(tmp_path),
    )

    assert projected["target_capability_contract"]["primitive_capabilities"] == []
    assert projected["semi_open_problem"]["theoremization"]["assumptions"] == []
    assert "raw_seed_primitives" not in json.dumps(projected)


@pytest.mark.parametrize(
    "mutation",
    [
        "formal_context",
        "positive_target",
        "positive_conditions",
        "refutation_target",
        "refutation_conditions",
        "scope",
    ],
)
def test_projection_semantic_gate_rejects_candidate_drift(
    tmp_path: pathlib.Path, mutation: str
) -> None:
    seed, anchor, candidate, joint_mechanisms, assessment = _accepted_chain(1)
    projected = project_accepted_candidate(
        candidate,
        seed=seed,
        anchor=anchor,
        joint_mechanisms=joint_mechanisms,
        coverage_assessment=assessment,
        artifact_files=_projection_files(tmp_path),
    )
    target = copy.deepcopy(projected["target_capability_contract"])
    semi_open = copy.deepcopy(projected["semi_open_problem"])
    if mutation == "formal_context":
        semi_open["formal_context"] = {"definitions": ["invented"]}
    elif mutation == "positive_target":
        semi_open["positive_target"]["statement"] += " changed"
    elif mutation == "positive_conditions":
        semi_open["positive_target"]["verification_conditions"][0][
            "statement"
        ] += " changed"
    elif mutation == "refutation_target":
        semi_open["refutation_target"]["statement"] += " changed"
    elif mutation == "refutation_conditions":
        semi_open["refutation_target"]["validation_conditions"][0][
            "statement"
        ] += " changed"
    else:
        semi_open["scope_and_assumptions"]["scope_limits"].append("invented")

    assert _joint_projection_semantic_errors(
        candidate,
        anchor=anchor,
        target_contract=target,
        semi_open=semi_open,
    )


@pytest.mark.parametrize(
    ("audit_name", "bad_outcome"),
    [
        ("correctness_audit", "false_or_circular"),
        ("counterexample_audit", "counterexample_found"),
        ("novelty_source_audit", "duplicate"),
        ("interface_audit", "circular"),
        ("value_audit", "low_value"),
        ("difficulty_audit", "too_hard"),
    ],
)
def test_v7_mechanism_only_blocks_correctness_counterexample_and_interface(
    tmp_path: pathlib.Path, audit_name: str, bad_outcome: str
) -> None:
    seed, anchor, candidate, mechanisms, _ = _accepted_chain(1)
    mechanism = mechanisms[0]
    decision = critic.review_joint_mechanism(
        mechanism,
        seed=seed,
        anchor=anchor,
        candidate=candidate,
        dry_run=True,
        source_pack_file=tmp_path / "source_pack.json",
        artifact_files={},
    )
    decision.update(
        {
            "correctness_audit": {
                "outcome": "passes",
                "first_failed_step": "none",
                "checked_derivation": "Checked the certificate implication.",
            },
            "counterexample_audit": {
                "outcome": "survives_named_tests",
                "positive_cell_check": "The positive cell is consistent.",
                "obstruction_cell_check": "The boundary cell was computed.",
                "computed_observables": ["boundary margin"],
            },
            "novelty_source_audit": {
                "outcome": "distinct",
                "closest_source_comparison": "The source uses a global condition.",
                "nonroutine_delta_after_subtraction": "A local margin remains.",
            },
            "interface_audit": {
                "outcome": "closed",
                "primitive_signature_checks": ["Anchor inputs checked."],
                "output_derivation_checks": ["Output is derived, not assumed."],
                "support_request_match": "No support request is needed.",
            },
            "value_audit": {
                "outcome": "valuable",
                "source_comparisons": ["Global source theorem subtracted."],
                "outcome_value_checks": ["Proof and refutation both inform scope."],
                "progress_checks": ["The local certificate is reusable."],
            },
            "difficulty_audit": {
                "outcome": "calibrated",
                "bottleneck_checks": ["One boundary-margin bottleneck remains."],
                "certificate_checks": ["A finite progress certificate is named."],
                "scope_checks": ["The task is bounded to one update."],
            },
        }
    )
    assert critic.decision_schema_errors(
        decision, "joint_mechanism", mechanism
    ) == []

    decision[audit_name]["outcome"] = bad_outcome
    errors = critic.decision_schema_errors(
        decision, "joint_mechanism", mechanism
    )
    assert any(error.startswith(f"{audit_name}.outcome must be") for error in errors)
    v7_errors = critic.decision_schema_errors(
        decision,
        "joint_mechanism",
        mechanism,
        strict_joint_mechanism_audits=False,
    )
    if audit_name in {
        "correctness_audit",
        "counterexample_audit",
        "interface_audit",
    }:
        assert any(
            error.startswith(f"{audit_name}.outcome must be")
            for error in v7_errors
        )
    else:
        assert not any(
            error.startswith(f"{audit_name}.outcome must be")
            for error in v7_errors
        )


def test_final_challenge_accept_requires_all_audits_to_pass() -> None:
    _, _, candidate, _, assessment = _accepted_chain(1)
    raw = _challenge_payload(candidate, coverage_assessment=assessment)
    raw["strongest_objection"] = ""
    challenge = normalize_candidate_challenge(
        raw,
        candidate=candidate,
        attempt=1,
        validation_mode="live",
        coverage_assessment=assessment,
    )
    assert candidate_challenge_errors(
        challenge,
        candidate=candidate,
        coverage_assessment=assessment,
    ) == []
    assert "composition_correctness_audit" not in challenge
    assert "first_step" not in challenge["difficulty_audit"]

    raw["value_audit"]["outcome"] = "inconclusive"
    invalid = normalize_candidate_challenge(
        raw,
        candidate=candidate,
        attempt=1,
        validation_mode="live",
        coverage_assessment=assessment,
    )
    assert "candidate_challenge accept requires every audit to pass" in (
        candidate_challenge_errors(
            invalid,
            candidate=candidate,
            coverage_assessment=assessment,
        )
    )


def test_final_challenge_v7_forbids_mechanism_audits_and_repairs() -> None:
    _, _, candidate, _, assessment = _accepted_chain(2)
    raw = _challenge_payload(
        candidate,
        coverage_assessment=assessment,
        decision="repair",
    )
    raw["statement_audit"]["outcome"] = "repair"
    raw.update(
        {
            "composition_correctness_audit": {"outcome": "repair"},
            "repair_scope": "mechanism",
            "target_mechanism_id": "joint-mechanism-2",
            "repair_instructions": ["Clarify the candidate statement."],
        }
    )
    challenge = normalize_candidate_challenge(
        raw,
        candidate=candidate,
        attempt=1,
        validation_mode="live",
    )
    challenge["composition_correctness_audit"] = {"outcome": "repair"}
    challenge["repair_scope"] = "mechanism"
    challenge["target_mechanism_id"] = "joint-mechanism-2"
    challenge["challenge_hash"] = canonical_runtime_hash(
        {key: value for key, value in challenge.items() if key != "challenge_hash"}
    )
    errors = candidate_challenge_errors(challenge, candidate=candidate)
    assert "candidate_challenge/v7 forbids composition_correctness_audit" in errors
    assert "candidate_challenge/v7 forbids repair_scope" in errors
    assert "candidate_challenge/v7 forbids target_mechanism_id" in errors


def test_joint_pipeline_state_is_lineage_bound_and_disjoint() -> None:
    seed = _seed()
    anchor = build_target_anchor(seed, source_pack_hash="pack-hash")
    state = normalize_joint_pipeline_state(
        {
            "candidate_ids": ["candidate-1", "candidate-2"],
            "active_candidate_ids": ["candidate-1"],
            "accepted_candidate_ids": ["candidate-2"],
            "last_transition": "round-2",
        },
        seed=seed,
        anchor=anchor,
    )
    assert joint_pipeline_state_errors(state, seed=seed, anchor=anchor) == []

    invalid = copy.deepcopy(state)
    invalid["rejected_candidate_ids"] = ["candidate-1"]
    invalid["state_hash"] = "stale"
    errors = joint_pipeline_state_errors(invalid, seed=seed, anchor=anchor)
    assert any("membership overlaps" in error for error in errors)
    assert "joint_pipeline.state_hash is stale" in errors


def test_joint_agents_use_path_only_live_payloads(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed = _seed()
    anchor = build_target_anchor(seed, source_pack_hash="pack-hash")
    captured: list[dict] = []
    responses = [
        {
            "candidate": _candidate_payload(action="propose_mechanism"),
            "mechanism_proposal": _mechanism_payload(
                output_id="local_certificate",
                output_statement="A local certificate is available.",
            ),
            "split_candidates": [],
        },
            _challenge_payload(
                transition_research_candidate(
                normalize_research_candidate(
                    _candidate_payload(),
                    seed=seed,
                    anchor=anchor,
                    candidate_id="candidate-1",
                    round_number=1,
                ),
                mechanism_ids=[],
                accepted_mechanism_ids=[],
                rejected_mechanism_ids=[],
                pending_mechanism_id="",
                action="awaiting_explorer",
                    action_reason="fixture",
                ),
                decision="reject",
            ),
    ]
    responses[0]["candidate"]["metadata"] = {
        "frontier_refutation_probe": {"outcome": "no_counterexample"}
    }

    def fake_call_llm(prompt: str, payload: dict, **kwargs: object) -> dict:
        assert prompt
        assert kwargs["role_key"] in {
            "mechanism_frontier_explorer",
            "final_challenger",
        }
        captured.append(copy.deepcopy(payload))
        return responses.pop(0)

    monkeypatch.setattr(joint_agents, "call_llm", fake_call_llm)
    source_pack = tmp_path / "source_pack.json"
    artifact_files = {
        "target_anchors": tmp_path / "target_anchors.jsonl",
        "research_candidates": tmp_path / "research_candidates.jsonl",
        "joint_mechanisms": tmp_path / "joint_mechanisms.jsonl",
        "mechanism_acceptance_receipts": tmp_path / "receipts.jsonl",
    }
    result = MechanismFrontierExplorer().explore(
        seed,
        anchor,
        candidate_id="candidate-1",
        candidate_index=1,
        round_number=1,
        previous=None,
        parent_candidate_ids=[],
        split_count=0,
        final_repairs=0,
        artifact_files=artifact_files,
        dry_run=False,
        source_pack_file=source_pack,
        max_mechanisms_per_candidate=2,
    )
    candidate = result["candidate"]
    challenge = FinalChallenger().challenge(
        candidate,
        attempt=1,
        artifact_files=artifact_files,
        dry_run=False,
        source_pack_file=source_pack,
    )

    assert research_candidate_errors(candidate, seed=seed, anchor=anchor) == []
    assert "frontier_refutation_probe" not in candidate["metadata"]
    assert joint_mechanism_errors(
        result["joint_mechanism"], seed=seed, anchor=anchor, candidate=candidate
    ) == []
    assert candidate_challenge_errors(challenge, candidate=candidate) == []
    assert captured[0]["max_mechanisms_per_candidate"] == 2
    serialized = repr(captured)
    assert seed["raw_conjecture"] not in serialized
    assert anchor["forbidden_trivializations"][0] not in serialized
    for payload in captured:
        assert pathlib.Path(payload["source_pack_file"]).is_absolute()
        assert all(
            pathlib.Path(path).is_absolute()
            for path in payload["artifact_files"].values()
        )
    assert set(captured[1]["artifact_files"]) == {
        "target_anchors",
        "research_candidates",
    }
    assert "coverage_assessment_id" not in captured[1]
    assert "selected_mechanism_ids" not in captured[1]
    assert captured[1]["skill_reference_files"] == []


def test_dry_run_may_add_an_independent_mechanism_after_acceptance_transition(
    tmp_path: pathlib.Path,
) -> None:
    seed = _seed()
    anchor = build_target_anchor(seed, source_pack_hash="pack-hash")
    explorer = MechanismFrontierExplorer()
    first_result = explorer.explore(
        seed,
        anchor,
        candidate_id="candidate-1",
        candidate_index=1,
        round_number=1,
        previous=None,
        parent_candidate_ids=[],
        split_count=0,
        final_repairs=0,
        artifact_files={},
        dry_run=True,
        source_pack_file=tmp_path / "source_pack.json",
    )
    first = first_result["candidate"]
    first_id = first_result["joint_mechanism"]["id"]
    assert first["search_control"]["action"] == "propose_mechanism"

    accepted_first = transition_research_candidate(
        first,
        mechanism_ids=[first_id],
        accepted_mechanism_ids=[first_id],
        rejected_mechanism_ids=[],
        pending_mechanism_id="",
        action="awaiting_explorer",
        action_reason="Mechanism Critic issued a current receipt.",
    )
    second_result = explorer.explore(
        seed,
        anchor,
        candidate_id="candidate-1",
        candidate_index=1,
        round_number=2,
        previous=accepted_first,
        parent_candidate_ids=[],
        split_count=0,
        final_repairs=0,
        artifact_files={},
        dry_run=True,
        source_pack_file=tmp_path / "source_pack.json",
    )
    second = second_result["candidate"]
    second_id = second_result["joint_mechanism"]["id"]
    assert second["search_control"]["action"] == "add_mechanism"
    assert second_result["joint_mechanism"]["depends_on_mechanism_ids"] == []

    accepted_second = transition_research_candidate(
        second,
        mechanism_ids=[first_id, second_id],
        accepted_mechanism_ids=[first_id, second_id],
        rejected_mechanism_ids=[],
        pending_mechanism_id="",
        action="awaiting_explorer",
        action_reason="Second receipt is current.",
    )
    third = explorer.explore(
        seed,
        anchor,
        candidate_id="candidate-1",
        candidate_index=1,
        round_number=3,
        previous=accepted_second,
        parent_candidate_ids=[],
        split_count=0,
        final_repairs=0,
        artifact_files={},
        dry_run=True,
        source_pack_file=tmp_path / "source_pack.json",
    )["candidate"]
    assert third["search_control"]["action"] == "emit"
    assert emit_eligibility_errors(third, stable_rounds_required=2) == [
        "candidate requires a current coverage assessment before emit"
    ]
