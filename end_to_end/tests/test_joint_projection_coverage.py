from __future__ import annotations

import copy
import pathlib

import pytest

_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
from conjecturer.pipeline.contracts import (
    canonical_hash,
    capability_signature_hash,
    semi_open_contract_errors,
)
from conjecturer.pipeline.fixtures import mock_raw_seeds
from conjecturer.pipeline.joint_contracts import (
    build_target_anchor,
    normalize_formal_context,
)
from conjecturer.pipeline.joint_projection import (
    joint_projection_record_is_current,
    project_accepted_candidate,
)


def _capability(capability_id: str, statement: str) -> dict:
    capability = {
        "id": capability_id,
        "statement": statement,
        "kind": "mechanism_output",
        "mathematical_type": "assertion",
        "domain": "",
        "quantifiers": [],
        "provenance_refs": [],
    }
    capability["signature_hash"] = capability_signature_hash(capability)
    return capability


def _joint_mechanism(
    mechanism_id: str,
    output: dict,
    *,
    evidence: dict,
    dependencies: list[tuple[str, dict]] | None = None,
    anchor_requirements: list[dict] | None = None,
) -> dict:
    dependencies = dependencies or []
    anchor_requirements = anchor_requirements or []
    return {
        "id": mechanism_id,
        "title": f"Derive {mechanism_id}",
        "proof_object": f"a certificate for {output['statement']}",
        "key_move": "Control boundary motion before applying relative smoothness.",
        "first_nonroutine_step": (
            "Derive a finite boundary margin from the local certificate."
        ),
        "derived_steps": [
            {
                "id": f"derive_{mechanism_id}",
                "statement": output["statement"],
                "status": "conjectural",
                "basis": "toy_check",
            }
        ],
        "support_boundary": {
            "supported_claim": output["statement"],
            "excluded_core_ids": ["uniform_boundary_margin"],
            "noncoverage_statement": "The uniform core remains open.",
            "correctness_scope": "The declared two-coordinate regime.",
        },
        "equations": [f"certificate => {mechanism_id}"],
        "interface": {
            "requires": [
                *copy.deepcopy(anchor_requirements),
                *[copy.deepcopy(item[1]) for item in dependencies],
            ],
            "provides": [copy.deepcopy(output)],
        },
        "evidence": copy.deepcopy(evidence),
        "joint_mechanism_revision_hash": f"hash-{mechanism_id}",
        "status": "accepted",
        "depends_on_mechanism_ids": [item[0] for item in dependencies],
        "dependency_bindings": [
            {
                "mechanism_id": producer_id,
                "mechanism_revision_hash": f"hash-{producer_id}",
                "output_id": capability["id"],
                "output_signature_hash": capability["signature_hash"],
                "input_id": capability["id"],
                "input_signature_hash": capability["signature_hash"],
            }
            for producer_id, capability in dependencies
        ],
    }


def _projection_case() -> tuple[dict, dict, dict, list[dict], dict]:
    seed = copy.deepcopy(mock_raw_seeds()[1])
    anchor = build_target_anchor(seed, source_pack_hash="pack-hash")
    evidence = {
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
                "id": "toy_check",
                "setup": "Two-coordinate simplex.",
                "calculation": "Evaluate one accepted update.",
                "outcome": "The margin remains positive.",
            }
        ],
        "counterexample_checks": [
            {
                "id": "counterexample_check",
                "setup": "Drive one coordinate to the boundary.",
                "assumption_check": "Check the local certificate explicitly.",
                "outcome": "No in-scope witness was found.",
            }
        ],
        "failed_attempts": [],
    }
    frontier = {
        "title": "Boundary-safe accepted-step decrease",
        "statement": (
            "Determine whether the local entropy certificate implies accepted-step "
            "potential decrease."
        ),
        "scope": "Two-coordinate entropy geometry on certified accepted steps.",
        "base_assumption_ids": ["entropy_domain_well_posedness"],
        "scope_constraints": [
            {
                "id": "local_only",
                "statement": "Only certified accepted steps are in scope.",
                "rationale": "This excludes the known global restatement.",
            }
        ],
        "formal_context": normalize_formal_context({}),
        "positive_target": {
            "id": "positive",
            "statement": "The accepted-step potential does not increase.",
            "verification_conditions": [
                "Derive the decrease from the declared mechanism outputs."
            ],
        },
        "refutation_target": {
            "id": "refute",
            "statement": "Exhibit a certified accepted step with increasing potential.",
            "verification_conditions": [
                "Check the certificate and potential change."
            ],
        },
        "unresolved_cores": [
            {
                "id": "uniform_boundary_margin",
                "statement": "Prove the uniform boundary-margin implication.",
                "obstruction_class": "structural_bridge",
                "why_nonformal": "This needs a new inequality rather than an adapter.",
                "boundedness": "Only the declared two-coordinate regime is in scope.",
                "smallest_progress_certificate": "Prove one boundary family.",
                "coupling_rationale": "This is the sole open core.",
            }
        ],
        "value_if_proved": "Supplies a local route to acceleration.",
        "value_if_refuted": "Locates a concrete obstruction to the local route.",
    }
    frontier_signature = canonical_hash({"frontier": frontier})
    output_a = _capability("capability_a", "Ingredient A is available.")
    output_b = _capability("capability_b", "Ingredient B is available.")
    anchor_requirement = {
        "id": "entropy_domain_well_posedness",
        "statement": (
            "The entropy-kernel NoLips subproblems are well posed on the declared "
            "interior domain."
        ),
        "kind": "anchor_assumption",
        "mathematical_type": "assertion",
        "domain": "",
        "quantifiers": [],
        "provenance_refs": [],
    }
    anchor_requirement["signature_hash"] = capability_signature_hash(
        anchor_requirement
    )
    final_output = _capability(
        "combined_support", "Ingredients A and B jointly constrain the target."
    )
    mechanisms = [
        _joint_mechanism(
            "A",
            output_a,
            evidence=evidence,
            anchor_requirements=[anchor_requirement],
        ),
        _joint_mechanism(
            "B",
            output_b,
            evidence=evidence,
            anchor_requirements=[anchor_requirement],
        ),
        _joint_mechanism(
            "C",
            final_output,
            evidence=evidence,
            dependencies=[("A", output_a), ("B", output_b)],
        ),
        _joint_mechanism(
            "unused",
            _capability("unused_capability", "An unused capability is available."),
            evidence=evidence,
        ),
    ]
    assessment = {
        "id": "coverage-1",
        "assessment_hash": "coverage-hash",
        "candidate_reference": {
            "id": "candidate-1",
            "revision": 4,
            "revision_hash": "candidate-hash",
            "frontier_signature": frontier_signature,
        },
        "status": "current",
        "decision": "substantive_partial",
        "decision_reason": "Independent ingredients A and B jointly support the open core.",
        "unresolved_cores": copy.deepcopy(frontier["unresolved_cores"]),
        "primary_mechanism_id": "C",
        "selected_mechanism_ids": ["C", "A", "B"],
        "mechanism_revision_hashes": {
            "A": "hash-A",
            "B": "hash-B",
            "C": "hash-C",
        },
        "composition_steps": [
            {"order": 1, "mechanism_id": "A", "composition_claim": "Build A."},
            {"order": 2, "mechanism_id": "B", "composition_claim": "Build B."},
            {
                "order": 3,
                "mechanism_id": "C",
                "composition_claim": "Merge A and B.",
            },
        ],
    }
    candidate = {
        "id": "candidate-1",
        "revision": 4,
        "candidate_revision_hash": "candidate-hash",
        "frontier_signature": frontier_signature,
        "frontier": frontier,
        "evidence": evidence,
        "mechanism_set": {
            "mechanism_ids": ["A", "B", "C", "unused"],
            "accepted_mechanism_ids": ["A", "B", "C", "unused"],
            "rejected_mechanism_ids": [],
            "pending_mechanism_id": "",
            "primary_mechanism_id": "",
            "support_mechanism_ids": [],
            "coverage_assessment_reference": {},
        },
        "status": "accepted",
    }
    return seed, anchor, candidate, mechanisms, assessment


def test_projection_uses_coverage_selection_and_multi_parent_topology(
    tmp_path: pathlib.Path,
) -> None:
    seed, anchor, candidate, mechanisms, assessment = _projection_case()
    artifact_files = {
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

    projected = project_accepted_candidate(
        candidate,
        seed=seed,
        anchor=anchor,
        joint_mechanisms=mechanisms,
        coverage_assessment=assessment,
        artifact_files=artifact_files,
    )

    projected_mechanisms = projected["mechanisms"]
    projected_ids = [item["id"] for item in projected_mechanisms]
    assert [
        item["metadata"]["joint_mechanism_reference"]["id"]
        for item in projected_mechanisms
    ] == ["A", "B", "C"]
    assert [item["role"] for item in projected_mechanisms] == [
        "support",
        "support",
        "primary",
    ]
    assert projected["mechanism_bundle"]["source_mechanism_ids"] == projected_ids
    assert [
        item["mechanism_id"]
        for item in projected["mechanism_bundle"]["composition_steps"]
    ] == projected_ids
    assert [
        item["id"] for item in projected_mechanisms[0]["interface"]["requires"]
    ] == ["entropy_domain_well_posedness"]
    assert [
        item["id"] for item in projected_mechanisms[1]["interface"]["requires"]
    ] == ["entropy_domain_well_posedness"]
    assert [
        item["id"] for item in projected_mechanisms[2]["interface"]["requires"]
    ] == ["capability_a", "capability_b"]
    assert projected["mechanism_support_requests"] == []
    assert "unused" not in [
        item["metadata"]["joint_mechanism_reference"]["id"]
        for item in projected_mechanisms
    ]
    assert joint_projection_record_is_current(
        projected["mechanism_bundle"],
        candidate=candidate,
        anchor=anchor,
        coverage_assessment=assessment,
    )


def test_projection_authorizes_its_hash_bound_target_anchor_provenance(
    tmp_path: pathlib.Path,
) -> None:
    seed, anchor, candidate, mechanisms, assessment = _projection_case()
    anchor_ref = f"target_anchor:{anchor['id']}"
    candidate["frontier"]["formal_context"] = normalize_formal_context(
        {
            "domains": [
                {
                    "id": "anchored_domain",
                    "statement": "The candidate is restricted to the frozen anchor domain.",
                    "provenance_refs": [anchor_ref],
                }
            ]
        }
    )
    frontier_signature = canonical_hash({"frontier": candidate["frontier"]})
    candidate["frontier_signature"] = frontier_signature
    assessment["candidate_reference"]["frontier_signature"] = frontier_signature
    artifact_files = {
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

    projected = project_accepted_candidate(
        candidate,
        seed=seed,
        anchor=anchor,
        joint_mechanisms=mechanisms,
        coverage_assessment=assessment,
        artifact_files=artifact_files,
    )

    assert projected["semi_open_problem"]["formal_context"]["domains"][0][
        "provenance_refs"
    ] == [anchor_ref]

    tampered = copy.deepcopy(projected["semi_open_problem"])
    unknown_ref = "target_anchor:anchor::unknown"
    tampered["formal_context"]["domains"][0]["provenance_refs"] = [unknown_ref]
    tampered["semi_open_revision_hash"] = canonical_hash(tampered)
    failures = semi_open_contract_errors(
        tampered,
        projected["mechanism_bundle"],
        projected["mechanisms"],
        target_capability_contract=projected["target_capability_contract"],
        frontier_item=projected["frontier_item"],
    )
    assert any(
        unknown_ref in failure and "unresolved provenance" in failure
        for failure in failures
    )


def test_projection_rejects_noncurrent_or_stale_coverage(
    tmp_path: pathlib.Path,
) -> None:
    seed, anchor, candidate, mechanisms, assessment = _projection_case()
    assessment["status"] = "candidate"

    with pytest.raises(ValueError, match="current coverage assessment"):
        project_accepted_candidate(
            candidate,
            seed=seed,
            anchor=anchor,
            joint_mechanisms=mechanisms,
            coverage_assessment=assessment,
            artifact_files={"joint_mechanisms": tmp_path / "joint.jsonl"},
        )

    assessment["status"] = "current"
    assessment.pop("status")
    assessment["candidate_reference"]["revision_hash"] = "stale-hash"
    with pytest.raises(ValueError, match="candidate reference is stale"):
        project_accepted_candidate(
            candidate,
            seed=seed,
            anchor=anchor,
            joint_mechanisms=mechanisms,
            coverage_assessment=assessment,
            artifact_files={"joint_mechanisms": tmp_path / "joint.jsonl"},
        )
