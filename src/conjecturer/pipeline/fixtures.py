"""Deterministic fixtures used by API-free pipeline runs."""

from __future__ import annotations

from typing import Any


def mock_raw_seeds() -> list[dict[str, Any]]:
    """Return the duplicate-control and promotable raw-seed dry-run pair."""
    return [
        {
            "id": "seed-mock-duplicate-triangle",
            "title": "Triangle-Scaled Acceleration for Composite NoLips Methods",
            "raw_conjecture": (
                "Composite NoLips methods may accelerate when Bregman triangle scaling "
                "replaces Euclidean estimate-sequence cancellation."
            ),
            "source_boundary": {
                "closest_results": [
                    {
                        "title": (
                            "Accelerated Bregman Proximal Gradient Methods for Relatively "
                            "Smooth Convex Optimization"
                        ),
                        "source_path": (
                            "source/paper_analysis/004_accelerated_bregman/structure.md"
                        ),
                        "relation": "directly_covers",
                    }
                ],
                "minimal_delta": (
                    "Mostly a terminology reframing of accelerated Bregman proximal gradient "
                    "under triangle scaling."
                ),
                "unsolved_reason": (
                    "It appears already covered by the ABPG triangle-scaling framework."
                ),
                "risks": ["This is repackaging unless narrowed substantially."],
            },
            "readiness": {
                "route_type": "assumption_transfer_driven",
                "claim_shape": {
                    "central_object": (
                        "Composite NoLips acceleration under Bregman triangle-scaling assumptions"
                    ),
                    "controlled_quantity": (
                        "accelerated descent certificate for composite NoLips iterates"
                    ),
                    "assumption_to_conclusion": (
                        "Replace Euclidean estimate-sequence cancellation with a Bregman "
                        "triangle-scaling condition and ask whether the same acceleration "
                        "conclusion remains meaningful."
                    ),
                    "assumptions": [
                        {
                            "id": "composite_relative_smoothness",
                            "statement": (
                                "The composite objective satisfies the declared relative-smoothness "
                                "and domain conditions for the Bregman proximal steps."
                            ),
                        }
                    ],
                },
                "attack_surface": {
                    "bottleneck": (
                        "Show that the triangle-scaling condition supplies more than a "
                        "restatement of the existing accelerated Bregman proximal gradient theorem."
                    ),
                    "toy_case": (
                        "one-dimensional entropy kernel with a single composite nonsmooth term"
                    ),
                    "failure_tests": [
                        "Check whether the closest ABPG theorem directly covers the proposed triangle-scaling condition.",
                        "Test whether the NoLips specialization changes any required inequality in the one-step proof.",
                    ],
                },
            },
            "evidence_ledger": [
                {
                    "id": "E1",
                    "claim": "the proposed direction is directly adjacent to the ABPG result",
                    "status": "literature_risk",
                    "source_refs": [
                        "source/paper_analysis/004_accelerated_bregman/structure.md"
                    ],
                    "basis": ["source_boundary.closest_results"],
                    "supports_fields": ["raw_conjecture", "source_boundary"],
                    "limits": "The fixture intentionally represents a duplicate-risk seed.",
                }
            ],
        },
        {
            "id": "seed-mock-pass-local-entropy",
            "title": "Local Boundary-Safe Acceleration for Entropy-Kernel NoLips",
            "raw_conjecture": (
                "Entropy-kernel NoLips acceleration may be possible with a local, boundary-safe "
                "triangle-scaling certificate instead of a global uniform TSE assumption."
            ),
            "source_boundary": {
                "closest_results": [
                    {
                        "title": (
                            "Accelerated Bregman Proximal Gradient Methods for Relatively "
                            "Smooth Convex Optimization"
                        ),
                        "source_path": (
                            "source/paper_analysis/004_accelerated_bregman/structure.md"
                        ),
                        "relation": "adjacent_uniform_global_tse_result",
                    },
                    {
                        "title": "A Descent Lemma Beyond Lipschitz Gradient Continuity",
                        "source_path": (
                            "source/paper_analysis/001_nolips_descent_lemma/gaps_openproblems.md"
                        ),
                        "relation": "open_direction_baseline",
                    },
                ],
                "minimal_delta": (
                    "Unlike the global uniform TSE ABPG result, this seed asks for a local "
                    "trajectory certificate that prevents entropy-kernel boundary exit and only "
                    "proves acceleration on runs where the needed oriented scaling tests pass."
                ),
                "unsolved_reason": (
                    "The closest source card gives global or posterior ABPG certificates, but not "
                    "a NoLips-specific local boundary-safety condition for entropy kernels."
                ),
                "risks": [
                    "The claim must stay narrowed to local boundary-safe certificates and entropy-domain stability."
                ],
            },
            "readiness": {
                "route_type": "limitation_driven",
                "claim_shape": {
                    "central_object": (
                        "entropy-kernel NoLips trajectories with local boundary-safe certificates"
                    ),
                    "controlled_quantity": (
                        "trajectory-local Bregman scaling and boundary-exit risk"
                    ),
                    "assumption_to_conclusion": (
                        "If accepted trajectory steps satisfy a local boundary-safe scaling "
                        "certificate, then acceleration may hold on those runs without a global "
                        "uniform TSE assumption."
                    ),
                    "assumptions": [
                        {
                            "id": "entropy_domain_well_posedness",
                            "statement": (
                                "The entropy-kernel NoLips subproblems are well posed on the "
                                "declared interior domain."
                            ),
                        }
                    ],
                },
                "attack_surface": {
                    "bottleneck": (
                        "Find a primitive local certificate that prevents entropy-domain boundary "
                        "exit without smuggling in global TSE."
                    ),
                    "toy_case": (
                        "two-coordinate simplex entropy kernel with one accepted and one rejected step"
                    ),
                    "failure_tests": [
                        "Drive one coordinate toward the entropy boundary and check whether the local certificate degenerates.",
                        "Compare an accepted step against the global TSE inequality to see whether the seed is a restatement.",
                    ],
                },
            },
            "evidence_ledger": [
                {
                    "id": "E1",
                    "claim": (
                        "the sources expose an open local boundary-safe alternative to uniform TSE"
                    ),
                    "status": "source_gap",
                    "source_refs": [
                        "source/paper_analysis/004_accelerated_bregman/structure.md",
                        "source/paper_analysis/001_nolips_descent_lemma/gaps_openproblems.md",
                    ],
                    "basis": ["source_boundary", "readiness"],
                    "supports_fields": ["raw_conjecture", "source_boundary"],
                    "limits": (
                        "This motivates exploration but does not establish novelty or prove the claim."
                    ),
                }
            ],
        },
    ]


def mock_replacement_seed(attempt: int) -> dict[str, Any]:
    """Return the memory-aware replacement used by dry-run regeneration."""
    return {
        "id": f"seed-mock-memory-aware-{attempt}",
        "title": "Memory-Aware Local Certificate for Boundary-Safe NoLips",
        "raw_conjecture": (
            "A boundary-safe NoLips acceleration direction may be obtained by searching for "
            "local certificates that avoid previously rejected global triangle-scaling restatements."
        ),
        "source_boundary": {
            "closest_results": [
                {
                    "title": "A Descent Lemma Beyond Lipschitz Gradient Continuity",
                    "source_path": (
                        "source/paper_analysis/001_nolips_descent_lemma/gaps_openproblems.md"
                    ),
                    "relation": "open_direction_baseline",
                }
            ],
            "minimal_delta": (
                "Unlike previously rejected restatements, this asks for a local adaptive boundary "
                "certificate for entropy-domain NoLips trajectories that is not covered by global "
                "uniform triangle scaling."
            ),
            "unsolved_reason": (
                "The source cards identify NoLips and Bregman acceleration gaps, but not this "
                "memory-aware local boundary certificate."
            ),
            "risks": [
                "The rejected global triangle-scaling restatement must remain excluded by a local adaptive boundary certificate."
            ],
        },
        "readiness": {
            "route_type": "bottleneck_gap_driven",
            "claim_shape": {
                "central_object": "local entropy-domain NoLips subproblem certificates",
                "controlled_quantity": "trajectory-local boundary and descent residual",
                "assumption_to_conclusion": (
                    "If a checkable local certificate controls accepted NoLips steps, then it may "
                    "replace the rejected global triangle-scaling restatement for those steps."
                ),
                "assumptions": [
                    {
                        "id": "local_subproblem_well_posedness",
                        "statement": (
                            "Each accepted entropy-domain NoLips subproblem has a well-defined "
                            "interior solution."
                        ),
                    }
                ],
            },
            "attack_surface": {
                "bottleneck": (
                    "Derive the local certificate from primitive entropy-domain conditions rather "
                    "than assuming the desired descent conclusion."
                ),
                "toy_case": (
                    "one entropy-coordinate approaching the boundary under one accepted update"
                ),
                "failure_tests": [
                    "Check whether the certificate is still nontrivial when the accepted step is infinitesimal.",
                    "Search for a boundary approach where the local residual stays finite but the update leaves the domain.",
                ],
            },
        },
        "evidence_ledger": [
            {
                "id": "E1",
                "claim": "the replacement stays inside the source gap while avoiding the rejected route",
                "status": "source_gap",
                "source_refs": [
                    "source/paper_analysis/001_nolips_descent_lemma/gaps_openproblems.md"
                ],
                "basis": ["source_boundary", "run_memory"],
                "supports_fields": ["raw_conjecture", "source_boundary"],
                "limits": "Novelty remains provisional until the mechanism-stage audit.",
            }
        ],
    }


def mock_refined_mechanism(seed: dict[str, Any]) -> dict[str, Any]:
    """Return an explicit current-schema mechanism payload for dry runs."""
    seed_id = str(seed.get("id") or "seed")
    return {
        "id": f"mech-{seed_id}",
        "parent_seed_id": seed_id,
        "title": f"Mechanism for {seed.get('title', 'seed')}",
        "mechanism_type": "proof_mechanism",
        "equations": [
            "local_certificate(step) >= 0 implies potential(next) <= potential(current)"
        ],
        "formal_context": {
            "variables": [],
            "domains": [],
            "quantifiers": [],
            "definitions": [],
            "assumptions": [],
        },
        "open_obligations": [],
        "value_contract": {
            "contribution_type": "local_certificate_frontier",
            "closest_result_delta": (
                "Replace a global triangle-scaling premise by a trajectory-local, "
                "boundary-safe certificate that can fail on rejected steps."
            ),
            "positive_outcome_value": (
                "A positive result isolates a checkable local route to entropy-domain acceleration."
            ),
            "negative_outcome_value": (
                "A counterexample identifies which local geometry cannot replace global scaling."
            ),
            "raw_seed_progress_measure": (
                "Resolve whether the accepted-step certificate yields one-step potential decrease."
            ),
            "degenerate_outcomes": ["The certificate is equivalent to global triangle scaling."],
            "source_evidence_refs": [f"raw_seed:{seed_id}"],
        },
        "difficulty_contract": {
            "target_band": "bounded_research_frontier",
            "known_prerequisites": ["relative smoothness", "Bregman divergence calculus"],
            "routine_step_budget": 3,
            "nonroutine_obligation_count": 1,
            "expected_bottleneck": (
                "derive boundary-safe decrease without assuming the desired descent inequality"
            ),
            "smallest_progress_certificate": (
                "verify the local certificate on one boundary-adjacent accepted step"
            ),
            "too_easy_signals": ["the certificate reduces to a known global scaling premise"],
            "too_hard_signals": ["the task requires a complete unrestricted acceleration theory"],
            "allowed_solver_resources": {
                "symbolic_algebra": True,
                "small_numerical_checks": True,
                "literature_lookup": True,
            },
        },
        "mechanism": {
            "statement": str(seed.get("raw_conjecture") or ""),
            "bottleneck": (
                "global triangle-scaling is too strong for accepted entropy-domain steps"
            ),
            "proof_object": "accepted-step potential decrease certificate",
            "key_move": (
                "Use a trajectory-local certificate to control accepted step geometry before "
                "theorem packaging."
            ),
            "nonroutine_delta": (
                "The certificate must be generated from local step geometry rather than assumed "
                "as the final descent."
            ),
        },
        "source_boundary": {
            "closest_results": list(
                (seed.get("source_boundary") or {}).get("closest_results", [])
            )
            if isinstance(seed.get("source_boundary"), dict)
            else [],
            "minimal_delta": str(
                (seed.get("source_boundary") or {}).get("minimal_delta") or ""
            )
            if isinstance(seed.get("source_boundary"), dict)
            else "",
            "risks": list((seed.get("source_boundary") or {}).get("risks", []))
            if isinstance(seed.get("source_boundary"), dict)
            else [],
        },
        "handoff": {
            "semi_open_seed": (
                "Package local accepted-step certificates into a prove-or-refute handoff."
            ),
            "must_test": ["entropy-boundary step", "low accepted-step frequency"],
        },
        "checks": {
            "positive_cell": (
                "one-dimensional entropy kernel with a boundary-adjacent accepted step"
            ),
            "obstruction_cell": "trajectory where the local certificate rejects most steps",
            "falsification_test": (
                "Find an accepted step satisfying the certificate but violating one-step "
                "potential decrease."
            ),
            "scope_limits": [
                "Applies only to certified accepted steps, not arbitrary global TSE replacements."
            ],
        },
    }


def build_target_capability_payload(
    seed: dict[str, Any],
    *,
    proof_object: str = "accepted-step potential decrease certificate",
    revision: int = 1,
    primitive_capabilities: list[dict[str, Any]] | None = None,
    required_capabilities: list[dict[str, Any]] | None = None,
    contract_id: str | None = None,
    target_statement: str | None = None,
) -> dict[str, Any]:
    """Return an explicit target-capability payload with no synthesized DAG."""
    seed_id = str(seed.get("id") or "seed")
    contract_id = str(contract_id or f"target-capabilities::{seed_id}")
    raw_ref = f"raw_seed:{seed_id}"
    contract_ref = f"target_capability_contract:{contract_id}@revision:{revision}"
    target_statement = str(
        target_statement
        or seed.get("raw_conjecture")
        or seed.get("title")
        or seed_id
    )
    primitive_source = (
        [
            {
                "id": "raw_seed_primitives",
                "statement": "the primitive assumptions declared by the raw seed",
            }
        ]
        if primitive_capabilities is None
        else primitive_capabilities
    )
    primitives = [
        {
            **dict(item),
            "kind": "primitive",
            "provenance_refs": [raw_ref],
            "satisfied_by": [],
        }
        for item in primitive_source
    ]
    requirements = [
        {
            **dict(item),
            "kind": "unresolved_core",
            "epistemic_status": "open_obligation",
            "provenance_refs": [contract_ref],
            "satisfied_by": [],
        }
        for item in (
            required_capabilities
            or [{"id": "primary_core", "statement": proof_object}]
        )
    ]
    primitive_ids = [str(item["id"]) for item in primitives]
    requirement_ids = [str(item["id"]) for item in requirements]
    return {
        "id": contract_id,
        "target_claim_shape": target_statement,
        "target_claim": [
            {
                "id": "target_claim",
                "statement": target_statement,
                "mathematical_type": "predicate",
                "domain": "",
                "quantifiers": [],
                "provenance_refs": [raw_ref],
            }
        ],
        "formal_context": {
            "variables": [],
            "domains": [],
            "quantifiers": [],
            "definitions": [],
            "assumptions": [],
        },
        "primitive_capabilities": primitives,
        "required_nonroutine_capabilities": requirements,
        "required_inputs": [],
        "target_reduction": {
            "nodes": [
                *[
                    {
                        "id": str(item["id"]),
                        "kind": "primitive",
                        "capability_id": str(item["id"]),
                        "statement": str(item["statement"]),
                        "epistemic_status": "primitive",
                        "provenance_refs": [raw_ref],
                    }
                    for item in primitives
                ],
                *[
                    {
                        "id": str(item["id"]),
                        "kind": "unresolved_core",
                        "capability_id": str(item["id"]),
                        "statement": str(item["statement"]),
                        "epistemic_status": "open_obligation",
                        "provenance_refs": [contract_ref],
                    }
                    for item in requirements
                ],
                {
                    "id": "target",
                    "kind": "target",
                    "capability_id": "",
                    "statement": target_statement,
                    "epistemic_status": "open_obligation",
                    "provenance_refs": [raw_ref, contract_ref],
                },
            ],
            "edges": [
                *[
                    {
                        "id": f"derive_{item['id']}",
                        "premises": primitive_ids,
                        "conclusion": str(item["id"]),
                        "obligation": str(item["id"]),
                        "statement": (
                            f"Derive {item['statement']} from the declared primitives."
                        ),
                        "provenance_refs": [contract_ref],
                    }
                    for item in requirements
                ],
                {
                    "id": "derive_target",
                    "premises": requirement_ids,
                    "conclusion": "target",
                    "obligation": "target_projection",
                    "statement": "Project the primary proof object to the frozen target claim.",
                    "provenance_refs": [raw_ref, contract_ref],
                },
            ],
        },
        "open_obligations": [
            {
                "id": f"prove_{item['id']}",
                "type": "proof",
                "statement": (
                    f"Establish {item['statement']} from the raw-seed primitives."
                ),
                "inputs": primitives,
                "outputs": [item],
                "status": "open",
                "epistemic_status": "open_obligation",
                "validation_conditions": [
                    {
                        "id": f"validate_{item['id']}",
                        "statement": (
                            "Check this output on a boundary-adjacent instance without "
                            "assuming the target conclusion."
                        ),
                        "provenance_refs": [raw_ref, contract_ref],
                    }
                ],
                "provenance_refs": [raw_ref, contract_ref],
            }
            for item in requirements
        ],
        "value_contract": {
            "contribution_type": "bounded_prove_or_refute_frontier",
            "closest_result_delta": str(
                (seed.get("source_boundary") or {}).get("minimal_delta") or target_statement
            ),
            "positive_outcome_value": (
                "A proof supplies a reusable local certificate for the stated source gap."
            ),
            "negative_outcome_value": (
                "A valid counterexample identifies the exact boundary where the route fails."
            ),
            "raw_seed_progress_measure": (
                "Discharge or refute the named primary-core obligation under frozen primitives."
            ),
            "degenerate_outcomes": ["The required output is merely a renamed primitive."],
            "source_evidence_refs": [raw_ref],
        },
        "difficulty_contract": {
            "target_band": "bounded_research_frontier",
            "known_prerequisites": ["source definitions", "local inequality analysis"],
            "routine_step_budget": 3,
            "nonroutine_obligation_count": len(requirements),
            "expected_bottleneck": str(requirements[0]["statement"]),
            "smallest_progress_certificate": f"validate_{requirements[0]['id']}",
            "too_easy_signals": ["the output follows by direct definition expansion"],
            "too_hard_signals": ["the target requires an unrestricted global theory"],
            "allowed_solver_resources": {
                "symbolic_algebra": True,
                "small_numerical_checks": True,
                "literature_lookup": True,
            },
        },
        "evidence_ledger": [
            {
                "id": "E1",
                "claim": "The fixture target is derived from the raw seed before mechanisms.",
                "status": "directly_derived",
                "source_refs": [],
                "basis": [seed_id, "dry_run_fixture"],
                "supports_fields": [
                    "target_claim_shape",
                    "primitive_capabilities",
                    "required_nonroutine_capabilities",
                    "target_reduction",
                    "open_obligations",
                    "value_contract",
                    "difficulty_contract",
                ],
                "limits": "This validates orchestration and contracts, not the mathematical claim.",
            }
        ],
    }


def mock_target_capability_payload(
    seed: dict[str, Any],
    *,
    proof_object: str = "accepted-step potential decrease certificate",
    revision: int = 1,
    primitive_capabilities: list[dict[str, Any]] | None = None,
    required_capabilities: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Backward-compatible deterministic fixture for API-free dry runs."""
    return build_target_capability_payload(
        seed,
        proof_object=proof_object,
        revision=revision,
        primitive_capabilities=primitive_capabilities,
        required_capabilities=required_capabilities,
    )
