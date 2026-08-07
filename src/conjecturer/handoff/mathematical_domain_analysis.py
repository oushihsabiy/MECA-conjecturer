#!/usr/bin/env python3
"""Write an audited mathematical-domain analysis for handoffs."""

from __future__ import annotations

import html
import json
import math
from collections import Counter
from pathlib import Path
from typing import Any

DETAILED_DOMAIN_MEMBERS: dict[tuple[str, str], set[str]] = {
    (
        "Optimization algorithms and complexity",
        "Decentralized gradient tracking, delays, and communication complexity",
    ): {
        "20260719_explorer_refutation_100_v2__one_coordinate_edge_memory_sufficiency_in_the_minimal_delayed_maximal_signature",
        "20260719_explorer_refutation_100_v2__sharp_robust_stepsize_boundary_for_constant_two_agent_push_pull_tracking",
        "20260719_explorer_refutation_100_v2__quadratic_static_topology_penalty_for_three_agent_directed_gradient_tracking",
        "20260719_explorer_refutation_100_v2__frozen_period_three_sufficiency_versus_arbitrary_delay_switching",
        "20260719_explorer_refutation_100_v2__memory_dependent_switch_of_the_most_stable_directed_weight_corner",
        "20260719_explorer_refutation_100_v2__existence_of_a_pure_topology_exponent_for_the_full_three_agent_two_window_class",
        "20260719_explorer_refutation_100_v2__positive_edge_memory_under_maximal_local_tracker_update_access",
        "20260719_explorer_refutation_100_v2__strict_compression_regularization_at_the_half_stepsize_endpoint",
        "20260719_explorer_refutation_100_v2__sharp_first_complex_mode_threshold_for_nine_round_stale_exact_gradient_tracking",
        "20260719_explorer_refutation_100_v2__sharp_fixed_accuracy_penalty_for_the_sparse_directed_cycle_switching_family",
        "20260719_hard_frontier_100__eventual_fixed_tuple_projective_diameter",
        "20260719_hard_frontier_100__unbounded_exact_profile_rate_distortion",
    },
    (
        "Optimization algorithms and complexity",
        "Derivative-free Lipschitz optimization and information-based complexity",
    ): {
        "20260720_explorer_refutation_new_domains_100_v1__finite_horizon_adaptivity_gap_in_one_dimensional_bounded_bias_lipschitz_search",
        "20260720_explorer_refutation_new_domains_100_v1__exact_four_query_minimax_regret_under_fixed_bounded_bias",
        "20260720_explorer_refutation_new_domains_100_v1__exact_thirteen_versus_fourteen_adaptive_query_threshold_on_the_square",
        "20260720_explorer_refutation_new_domains_100_v1__exact_fifteen_versus_sixteen_fixed_design_threshold_on_the_square",
        "20260720_explorer_refutation_new_domains_100_v1__intermediate_bias_phase_diagram_for_one_dimensional_fixed_bias_lipschitz_search",
        "20260720_explorer_refutation_new_domains_100_v1__exact_general_budget_low_bias_phase_for_one_dimensional_deterministic_lipschitz",
        "20260720_explorer_refutation_new_domains_100_v1__sharp_uniform_strong_bias_constant_for_one_persistent_jump",
        "20260720_explorer_refutation_new_domains_100_v1__sharp_joint_resolution_constant_for_biased_noisy_lipschitz_optimization",
        "20260720_explorer_refutation_new_domains_100_v1__self_contained_universal_scaling_crossover_for_a_persistent_single_jump_bias",
        "20260720_explorer_refutation_new_domains_100_v1__fixed_confidence_sharp_constant_beyond_the_rare_error_scaling_ray",
    },
    (
        "Optimization algorithms and complexity",
        "Stochastic finite-sum optimization and variance reduction",
    ): {
        "20260719_explorer_refutation_100_v2__universal_mixed_term_lower_bound_beyond_zero_respecting_algorithms",
        "20260719_explorer_refutation_100_v2__log_squared_tail_index_adaptation_for_proximal_stationarity_under_fresh_pointwis",
        "20260719_explorer_refutation_100_v2__leading_order_minimax_equivalence_on_the_normalized_heavy_tail_ray",
        "20260719_explorer_refutation_100_v2__weighted_nonsmooth_objective_gap_frontier_for_adaptively_sampled_clipped_proxima",
        "20260719_explorer_refutation_100_v2__balanced_scale_finite_sum_tail_adaptation_for_proximal_excess_risk",
        "20260719_explorer_refutation_100_v2__exact_one_update_contraction_modulus_for_finite_offset_proximal_importance_sampl",
        "20260719_explorer_refutation_100_v2__pointwise_moment_stability_of_adaptively_sampled_clipped_proximal_saga",
        "20260719_explorer_refutation_100_v2__one_step_fractional_moment_contraction_versus_growing_epoch_endpoint_stability",
    },
    (
        "Optimization algorithms and complexity",
        "Performance estimation and fixed-step first-order methods",
    ): {
        "20260716_185221_v5__bdca_rank_two_attainment",
        "20260716_185221_v5__sharp_permutation_margin",
        "20260716_185221_v5__four_step_positive_schedule_gap",
        "20260716_185221_v5__strict_four_step_minimax_gain",
        "20260716_185221_v5__bdca_dimension_jump",
    },
    (
        "Variational analysis and operator methods",
        "Bregman geometry, relative proximal maps, and envelope sensitivity",
    ): {
        "20260719_explorer_refutation_100_v2__endpoint_p0_univalence_for_diagonal_bregman_faithfulness",
        "20260719_explorer_refutation_100_v2__fixed_landscape_saddle_accumulation_under_uniform_kernel_hessian_convergence",
        "20260719_explorer_refutation_100_v2__distortion_regularized_approach_to_the_sharp_seven_sixths_maxwell_span",
        "20260719_explorer_refutation_100_v2__temporal_compatibility_dichotomy_for_bounded_variable_kernel_bregman_proximal_gr",
        "20260719_explorer_refutation_100_v2__self_contained_quantitative_maxwell_graph_compactification_for_critical_state_in",
        "20260719_explorer_refutation_100_v2__attained_intrinsic_distortion_window_for_anchored_boundary_layer_maxwell_bifurca",
        "20260719_hard_frontier_100__critical_channel_second_order_no_escape_boundary",
        "20260719_hard_frontier_100__class_wide_hyperbolic_sharpness",
        "20260719_hard_frontier_100__realized_chord_longitudinal_cone_cell",
        "20260719_hard_frontier_100__cross_kernel_bregman_sensitivity_relaxations",
    },
    (
        "Variational analysis and operator methods",
        "Monotone operator splitting and variable-metric stability",
    ): {
        "20260719_explorer_refutation_100_v2__harmonic_canonical_metric_drift_versus_strong_convergence_in_genuinely_split_frb",
        "20260719_explorer_refutation_100_v2__exact_replay_persistence_of_harmonic_metric_frb_strong_failure",
        "20260719_explorer_refutation_100_v2__finite_length_sharpness_of_anchored_variable_metric_inexact_proximal_selection",
        "20260719_explorer_refutation_100_v2__square_summable_noncommuting_metric_drift_at_the_graph_relative_proximal_endpoin",
        "20260719_explorer_refutation_100_v2__dispensability_of_the_metric_drift_tail_in_variable_metric_inexact_pdhg",
        "20260719_explorer_refutation_100_v2__pointwise_error_sufficiency_for_variable_metric_inexact_pdhg_last_iterates",
        "20260719_explorer_refutation_100_v2__weak_only_convergence_for_one_sided_variable_metric_proximal_products",
        "20260719_explorer_refutation_100_v2__atomic_rank_one_realization_of_one_sided_metric_induced_weak_only_convergence",
        "20260719_explorer_refutation_100_v2__strong_convergence_stability_of_douglasrachford_shadows_under_one_sided_metric_d",
        "20260719_hard_frontier_100__single_robust_instability_tongue",
    },
    (
        "Variational analysis and operator methods",
        "Variational regularity, PL exponents, and error bounds",
    ): {
        "20260719_explorer_refutation_100_v2__second_epi_criterion_for_pl_transfer_across_a_polyhedral_minimum_set",
        "20260719_explorer_refutation_100_v2__coordinate_stratified_newton_formula_for_pl_exponents_near_a_minimum_sphere",
        "20260719_explorer_refutation_100_v2__full_exponent_proximal_decay_below_the_strict_holder_robustness_threshold",
        "20260719_explorer_refutation_100_v2__transversality_threshold_for_pl_tails_of_scalar_smooth_exact_penalties",
        "20260719_explorer_refutation_100_v2__sharp_unit_prefactor_selected_limit_envelope_below_the_local_pl_trapping_frontie",
        "20260719_explorer_refutation_100_v2__instancewise_condition_number_corrected_smooth_four_cycle_frontier_via_planar_re",
    },
    (
        "Variational analysis and operator methods",
        "Bilevel optimization, complementarity, and Clarke sensitivity",
    ): {
        "20260720_explorer_refutation_new_domains_100_v1__directionally_extremized_accessibility_pruned_metric_regularization_for_clarke_e",
        "20260720_explorer_refutation_new_domains_100_v1__finite_stationary_exactness_with_a_frozen_lower_normal_fan",
        "20260720_explorer_refutation_new_domains_100_v1__explicit_two_sheeted_positive_output_lobe_of_the_coupled_lcp_gaussian_gradient_m",
        "20260720_explorer_refutation_new_domains_100_v1__uniform_d_squared_polynomial_arc_completeness_for_planar_three_state_selection_r",
    },
    (
        "Variational analysis and operator methods",
        "Adaptive and inexact proximal scheduling",
    ): {
        "20260719_explorer_refutation_100_v2__excursion_local_matrix_exposure_boundary_for_vanishing_strictness_proximal_steps",
        "20260719_explorer_refutation_100_v2__geometrically_discounted_anti_hoarding_beyond_age_one_balance_caps",
    },
    (
        "Variational analysis and operator methods",
        "Maximal monotone operators in nonreflexive Banach spaces",
    ): {
        "20260717_112005_v5__bounded_split_certificates_defect_one",
        "20260717_112005_v5__rockafellar_sum_defect_one",
    },
    (
        "Control, probability, and stochastic systems",
        "Exit-time, survival, and risk-sensitive diffusions",
    ): {
        "20260720_explorer_refutation_new_domains_100_v1__sharp_sampled_information_exit_exponent_for_a_controlled_jacobi_diffusion",
        "20260720_explorer_refutation_new_domains_100_v1__sharp_gaussian_envelope_for_observation_radius_exit_risk_sensitivity",
        "20260720_explorer_refutation_new_domains_100_v1__universal_single_crossing_and_tie_endpoint_law_for_a_one_hold_disk_diffusion",
        "20260720_explorer_refutation_new_domains_100_v1__strict_survival_rate_loss_under_two_knot_affine_budget_propagation",
    },
    (
        "Control, probability, and stochastic systems",
        "HJB selector lattices and feedback phase transitions",
    ): {
        "20260720_explorer_refutation_new_domains_100_v1__canonical_sharp_temporal_residual_threshold_for_moving_hjb_selector_lattices",
        "20260720_explorer_refutation_new_domains_100_v1__hjb_realizable_safe_reset_to_zero_control_phase_transition",
    },
    (
        "Control, probability, and stochastic systems",
        "Small-noise control, reset policies, and recursive feasibility",
    ): {
        "20260720_explorer_refutation_new_domains_100_v1__worst_reset_selector_rate_under_an_endogenous_feasibility_screen",
        "20260720_explorer_refutation_new_domains_100_v1__resonant_grid_small_noise_phase_transition_under_insufficient_control_authority",
        "20260720_explorer_refutation_new_domains_100_v1__small_observation_noise_limit_of_the_recursively_feasible_horizon_under_insuffic",
    },
    (
        "Control, probability, and stochastic systems",
        "Viability, safe signaling, and first-variation control",
    ): {
        "20260720_explorer_refutation_new_domains_100_v1__attainment_of_stationary_viable_drift_energy_on_a_finite_horizon",
        "20260720_explorer_refutation_new_domains_100_v1__exact_hybrid_overlap_quantization_coefficient_for_hard_safe_signaling",
        "20260720_explorer_refutation_new_domains_100_v1__stratified_surface_first_variation_of_adversarial_observation_error_exit_risk",
    },
    (
        "Game theory and learning dynamics",
        "OMWU stability and nonconvergence in cyclic finite games",
    ): {
        "20260720_explorer_refutation_new_domains_100_v1__short_period_supercritical_orbit_classification",
        "20260720_explorer_refutation_new_domains_100_v1__robust_remote_nonconvergence_around_the_locally_attracting_defective_triangle_wi",
        "20260720_explorer_refutation_new_domains_100_v1__open_basin_robustness_of_canonical_cyclic_omwu_failure",
        "20260720_explorer_refutation_new_domains_100_v1__reciprocal_defect_escape_scale_for_one_edge_four_cycle_perturbations",
        "20260720_explorer_refutation_new_domains_100_v1__quadratic_radius_global_tail_bound_in_cyclic_binary_omwu_cells",
    },
    (
        "Game theory and learning dynamics",
        "Optimistic learning and no-regret cycling",
    ): {
        "20260720_explorer_refutation_new_domains_100_v1__arbitrarily_weak_frustration_with_diminishing_step_optimistic_cycling_and_no_reg",
    },
    (
        "Algebraic geometry, inverse problems, and semialgebraic methods",
        "Sparse corruption and secant identifiability",
    ): {
        "20260720_explorer_refutation_new_domains_100_v1__exact_degree_two_corruption_threshold_for_thirteen_rank_five_unit_vectors",
        "20260720_explorer_refutation_new_domains_100_v1__three_fifths_threshold_for_global_attained_kernels",
        "20260720_explorer_refutation_new_domains_100_v1__one_eighth_trimmed_secant_boundary_on_the_eight_phase_rank_three_subsequence",
    },
    (
        "Algebraic geometry, inverse problems, and semialgebraic methods",
        "Low-rank completion and incoherence geometry",
    ): {
        "20260720_explorer_refutation_new_domains_100_v1__optimal_perfect_incoherence_endpoint_collision_constant",
        "20260720_explorer_refutation_new_domains_100_v1__conditional_local_to_global_separation_for_incoherent_rank_two_completion",
    },
    (
        "Algebraic geometry, inverse problems, and semialgebraic methods",
        "Elliptic moment circuits and separator geometry",
    ): {
        "20260720_explorer_refutation_new_domains_100_v1__unit_weight_subcritical_obstructions_on_the_elliptic_separator",
        "20260720_explorer_refutation_new_domains_100_v1__sharp_gap_to_weight_law_for_minimal_elliptic_moment_circuits",
    },
    (
        "Algebraic geometry, inverse problems, and semialgebraic methods",
        "Atomic moment thresholds and semialgebraic SDP certificates",
    ): {
        "20260720_explorer_refutation_new_domains_100_v1__quadratic_poised_ten_atom_threshold_on_a_three_dimensional_separator",
        "20260720_explorer_refutation_new_domains_100_v1__sharp_square_root_stability_for_conditioned_rank_two_sparse_moment_gluing",
    },
    (
        "Discrete mathematics and convex geometry",
        "Colored Tverberg partitions on convex point configurations",
    ): {
        "20260716_185221_v5__universal_two_partition_floor",
        "20260716_185221_v5__dyadic_extremal_coloring_classification",
        "20260716_185221_v5__subdyadic_two_partition_threshold",
    },
    (
        "Discrete mathematics and convex geometry",
        "Graph realization, treewidth, and Gram dimension",
    ): {
        "20260717_112005_v5__rank_six_graph_comparison_cells",
    },
}


SUBDOMAIN_MERGES = {
    "Bregman geometry, relative proximal maps, and envelope sensitivity": (
        "Bregman and relative proximal geometry"
    ),
    "Monotone operator splitting and variable-metric stability": (
        "Operator splitting, monotone operators, and proximal methods"
    ),
    "Adaptive and inexact proximal scheduling": (
        "Operator splitting, monotone operators, and proximal methods"
    ),
    "Maximal monotone operators in nonreflexive Banach spaces": (
        "Operator splitting, monotone operators, and proximal methods"
    ),
    "Variational regularity, PL exponents, and error bounds": (
        "Variational regularity, error bounds, and complementarity"
    ),
    "Bilevel optimization, complementarity, and Clarke sensitivity": (
        "Variational regularity, error bounds, and complementarity"
    ),
    "HJB selector lattices and feedback phase transitions": (
        "HJB, small-noise, viability, and safe feedback"
    ),
    "Small-noise control, reset policies, and recursive feasibility": (
        "HJB, small-noise, viability, and safe feedback"
    ),
    "Viability, safe signaling, and first-variation control": (
        "HJB, small-noise, viability, and safe feedback"
    ),
    "OMWU stability and nonconvergence in cyclic finite games": (
        "Game-theoretic learning and OMWU dynamics"
    ),
    "Optimistic learning and no-regret cycling": (
        "Game-theoretic learning and OMWU dynamics"
    ),
    "Sparse corruption and secant identifiability": (
        "Low-rank recovery, sparse corruption, and incoherence"
    ),
    "Low-rank completion and incoherence geometry": (
        "Low-rank recovery, sparse corruption, and incoherence"
    ),
    "Elliptic moment circuits and separator geometry": (
        "Moment geometry, semialgebraic SDP, and elliptic separators"
    ),
    "Atomic moment thresholds and semialgebraic SDP certificates": (
        "Moment geometry, semialgebraic SDP, and elliptic separators"
    ),
    "Colored Tverberg partitions on convex point configurations": (
        "Graph and convex-combinatorial geometry"
    ),
    "Graph realization, treewidth, and Gram dimension": (
        "Graph and convex-combinatorial geometry"
    ),
}


def _merge_domain_members() -> dict[tuple[str, str], set[str]]:
    merged: dict[tuple[str, str], set[str]] = {}
    for (major, detailed_subdomain), members in DETAILED_DOMAIN_MEMBERS.items():
        subdomain = SUBDOMAIN_MERGES.get(detailed_subdomain, detailed_subdomain)
        merged.setdefault((major, subdomain), set()).update(members)
    return merged


DOMAIN_MEMBERS = _merge_domain_members()


MAJOR_COLORS = {
    "Optimization algorithms and complexity": "#4C78A8",
    "Variational analysis and operator methods": "#D66B55",
    "Control, probability, and stochastic systems": "#5A9B68",
    "Algebraic geometry, inverse problems, and semialgebraic methods": "#9B72B0",
    "Game theory and learning dynamics": "#D39A3B",
    "Discrete mathematics and convex geometry": "#6F8793",
}


MAJOR_CHART_LABELS = {
    "Optimization algorithms and complexity": ("Optimization",),
    "Variational analysis and operator methods": ("Variational", "& operator"),
    "Control, probability, and stochastic systems": ("Control &", "stochastic"),
    "Algebraic geometry, inverse problems, and semialgebraic methods": (
        "Algebraic &",
        "inverse",
    ),
    "Game theory and learning dynamics": ("Games",),
    "Discrete mathematics and convex geometry": ("Discrete &", "convex"),
}


SUBDOMAIN_CHART_LABELS = {
    "Decentralized gradient tracking, delays, and communication complexity": (
        "Decentralized",
        "tracking",
    ),
    "Derivative-free Lipschitz optimization and information-based complexity": (
        "Derivative-free",
        "optimization",
    ),
    "Stochastic finite-sum optimization and variance reduction": (
        "Stochastic finite-sum",
        "optimization",
    ),
    "Performance estimation and fixed-step first-order methods": (
        "Performance",
        "estimation",
    ),
    "Bregman and relative proximal geometry": ("Bregman proximal", "geometry"),
    "Operator splitting, monotone operators, and proximal methods": (
        "Operator splitting",
        "& proximal methods",
    ),
    "Variational regularity, error bounds, and complementarity": (
        "Variational regularity",
        "& error bounds",
    ),
    "Exit-time, survival, and risk-sensitive diffusions": (
        "Exit-time &",
        "risk-sensitive",
        "diffusions",
    ),
    "HJB, small-noise, viability, and safe feedback": (
        "HJB, small-noise",
        "& safe feedback",
    ),
    "Game-theoretic learning and OMWU dynamics": ("Game learning", "& OMWU"),
    "Low-rank recovery, sparse corruption, and incoherence": (
        "Low-rank recovery",
        "& incoherence",
    ),
    "Moment geometry, semialgebraic SDP, and elliptic separators": (
        "Moment geometry",
        "& SDP",
    ),
    "Graph and convex-combinatorial geometry": ("Graph & convex", "geometry"),
}


def _outcome_counts(records: list[dict[str, Any]]) -> dict[str, int]:
    counts = Counter(str(record["outcome"]) for record in records)
    return {
        "proved": counts["proved"],
        "refuted": counts["refuted"],
        "unresolved": counts["unresolved"],
    }


def build_analysis(records: list[dict[str, Any]]) -> dict[str, Any]:
    record_by_id = {str(record["id"]): record for record in records}
    if len(record_by_id) != len(records):
        raise ValueError("domain analysis received duplicate record ids")

    owner_by_id: dict[str, tuple[str, str]] = {}
    for domain, members in DOMAIN_MEMBERS.items():
        for candidate in members:
            if candidate in owner_by_id:
                raise ValueError(f"duplicate domain assignment: {candidate}")
            owner_by_id[candidate] = domain

    selected_ids = set(record_by_id)
    assigned_ids = set(owner_by_id)
    missing = sorted(selected_ids - assigned_ids)
    extra = sorted(assigned_ids - selected_ids)
    if missing or extra:
        raise ValueError(
            f"domain assignment mismatch; missing={missing}, extra={extra}"
        )

    assignments: list[dict[str, Any]] = []
    for record in records:
        candidate = str(record["id"])
        major, subdomain = owner_by_id[candidate]
        assignments.append(
            {
                "id": candidate,
                "title": record["title"],
                "outcome": record["outcome"],
                "quota_domain": record.get("quota_domain"),
                "major_domain": major,
                "subdomain": subdomain,
                "classification_basis": (
                    "quota domain plus manual audit of the blind problem's primary "
                    "mathematical object"
                ),
            }
        )

    major_records: dict[str, list[dict[str, Any]]] = {}
    for assignment in assignments:
        major_records.setdefault(assignment["major_domain"], []).append(assignment)

    major_domains: list[dict[str, Any]] = []
    total = len(assignments)
    for major, grouped in sorted(
        major_records.items(), key=lambda item: (-len(item[1]), item[0])
    ):
        by_subdomain: dict[str, list[dict[str, Any]]] = {}
        for assignment in grouped:
            by_subdomain.setdefault(assignment["subdomain"], []).append(assignment)
        subdomains = []
        for subdomain, sub_records in sorted(
            by_subdomain.items(), key=lambda item: (-len(item[1]), item[0])
        ):
            subdomains.append(
                {
                    "subdomain": subdomain,
                    "count": len(sub_records),
                    "percentage": round(100.0 * len(sub_records) / total, 1),
                    "outcomes": _outcome_counts(sub_records),
                    "problem_ids": [record["id"] for record in sub_records],
                }
            )
        major_domains.append(
            {
                "major_domain": major,
                "count": len(grouped),
                "percentage": round(100.0 * len(grouped) / total, 1),
                "outcomes": _outcome_counts(grouped),
                "subdomains": subdomains,
            }
        )

    return {
        "schema_version": "mathematical_domain_distribution/v1",
        "classification_policy": {
            "mode": "single_label_two_level_hierarchy",
            "primary_rule": (
                "Assign each conjecture to exactly one major domain and one "
                "subdomain according to its primary mathematical object and target."
            ),
            "counting_rule": "Each of the 100 conjectures contributes exactly once.",
            "cross_domain_note": (
                "Secondary techniques are not double-counted; for example, an SDP "
                "certificate used inside a control problem does not move that problem "
                "out of stochastic control."
            ),
        },
        "total_problems": total,
        "major_domain_count": len(major_domains),
        "subdomain_count": len(DOMAIN_MEMBERS),
        "major_domains": major_domains,
        "assignments": assignments,
    }


def _problem_link(assignment: dict[str, Any]) -> str:
    title = str(assignment["title"]).replace("|", "\\|")
    return f"[{title}]({assignment['id']}/blind/problem.md)"


def write_markdown(root: Path, analysis: dict[str, Any]) -> None:
    assignments = {
        assignment["id"]: assignment for assignment in analysis["assignments"]
    }
    major_domains = analysis["major_domains"]
    optimization_share = sum(
        domain["count"]
        for domain in major_domains
        if domain["major_domain"]
        in {
            "Optimization algorithms and complexity",
            "Variational analysis and operator methods",
        }
    )
    lines = [
        "# Distribution of Conjectures Across Mathematical Domains",
        "",
        "## Method",
        "",
        "This is a single-label, two-level classification. Each conjecture is "
        "assigned to one major domain and one subdomain according to the primary "
        "mathematical object and target in its blind statement. Secondary methods "
        "are not double-counted. The hierarchy contains 6 major domains and 13 "
        "subdomains, and all counts sum to exactly 100.",
        "",
        "## Major-domain distribution",
        "",
        "| Major domain | Count | Share | Proved | Refuted | Unresolved | Subdomains |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for domain in major_domains:
        outcomes = domain["outcomes"]
        lines.append(
            f"| {domain['major_domain']} | {domain['count']} | "
            f"{domain['percentage']:.1f}% | {outcomes['proved']} | "
            f"{outcomes['refuted']} | {outcomes['unresolved']} | "
            f"{len(domain['subdomains'])} |"
        )

    lines.extend(
        [
            "",
            "## Main observations",
            "",
            f"- Optimization algorithms plus variational/operator methods account "
            f"for **{optimization_share}%** of the benchmark. This is the dominant "
            "research axis, but it is split almost evenly between algorithmic "
            "complexity and analytic/operator questions.",
            "- The largest single subdomain is operator splitting, monotone "
            "operators, and proximal methods (**14%**), followed by decentralized "
            "gradient tracking (**12%**). Derivative-free optimization, Bregman "
            "geometry, and variational regularity/error bounds each contribute "
            "**10%**.",
            "- Control and stochastic systems contribute **12%**, with coverage of "
            "exit risk, HJB selectors, small-noise feasibility, viability, and safe "
            "signaling rather than one repeated control template.",
            "- Algebraic/inverse problems and discrete geometry contribute **13%** "
            "together, providing a distinct structural tail of matrix recovery, "
            "moment geometry, Tverberg partitions, and graph realization problems.",
            "- Game-theoretic learning dynamics contribute **6%**, concentrated in "
            "OMWU stability and nonconvergence on cyclic finite games.",
            "",
            "The companion [two-ring pie SVG](MATHEMATICAL_DOMAIN_DISTRIBUTION.svg) "
            "visualizes the same counts. The machine-readable assignments are in "
            "[`mathematical_domain_assignments.json`](mathematical_domain_assignments.json).",
        ]
    )

    for domain in major_domains:
        lines.extend(["", f"## {domain['major_domain']}", ""])
        for subdomain in domain["subdomains"]:
            outcomes = subdomain["outcomes"]
            lines.extend(
                [
                    "",
                    f"### {subdomain['subdomain']} ({subdomain['count']}, "
                    f"{subdomain['percentage']:.1f}%)",
                    "",
                    f"Outcome mix: {outcomes['proved']} proved, "
                    f"{outcomes['refuted']} refuted, "
                    f"{outcomes['unresolved']} unresolved.",
                    "",
                ]
            )
            for candidate in subdomain["problem_ids"]:
                lines.append(f"- {_problem_link(assignments[candidate])}")

    (root / "MATHEMATICAL_DOMAIN_DISTRIBUTION.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )


def _polar_point(cx: float, cy: float, radius: float, angle: float) -> tuple[float, float]:
    radians = math.radians(angle)
    return cx + radius * math.cos(radians), cy + radius * math.sin(radians)


def _donut_path(
    cx: float,
    cy: float,
    inner_radius: float,
    outer_radius: float,
    start_angle: float,
    end_angle: float,
) -> str:
    outer_start = _polar_point(cx, cy, outer_radius, start_angle)
    outer_end = _polar_point(cx, cy, outer_radius, end_angle)
    inner_end = _polar_point(cx, cy, inner_radius, end_angle)
    inner_start = _polar_point(cx, cy, inner_radius, start_angle)
    large_arc = 1 if end_angle - start_angle > 180 else 0
    return (
        f"M {outer_start[0]:.2f} {outer_start[1]:.2f} "
        f"A {outer_radius:.2f} {outer_radius:.2f} 0 {large_arc} 1 "
        f"{outer_end[0]:.2f} {outer_end[1]:.2f} "
        f"L {inner_end[0]:.2f} {inner_end[1]:.2f} "
        f"A {inner_radius:.2f} {inner_radius:.2f} 0 {large_arc} 0 "
        f"{inner_start[0]:.2f} {inner_start[1]:.2f} Z"
    )


def _lighten(color: str, amount: float) -> str:
    channels = [int(color[index : index + 2], 16) for index in (1, 3, 5)]
    mixed = [round(channel + (255 - channel) * amount) for channel in channels]
    return "#" + "".join(f"{channel:02X}" for channel in mixed)


def _text_color(background: str) -> str:
    red, green, blue = [int(background[index : index + 2], 16) for index in (1, 3, 5)]
    luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    return "#17202A" if luminance >= 154 else "#FFFFFF"


def _rotation_for_slice(mid_angle: float) -> float:
    rotation = (mid_angle + 90.0) % 360.0
    if 90.0 < rotation < 270.0:
        rotation -= 180.0
    return rotation


def _slice_text(
    x: float,
    y: float,
    rotation: float,
    lines: tuple[str, ...],
    percentage: float,
    color: str,
    font_size: int,
) -> str:
    display_lines = (*lines, f"{percentage:.0f}%")
    line_height = font_size + 3
    first_y = -line_height * (len(display_lines) - 1) / 2
    tspans = "".join(
        f'<tspan x="0" y="{first_y + index * line_height:.1f}">'
        f"{html.escape(line)}</tspan>"
        for index, line in enumerate(display_lines)
    )
    return (
        f'<text transform="translate({x:.2f} {y:.2f}) rotate({rotation:.2f})" '
        'font-family="DejaVu Sans, sans-serif" '
        f'font-size="{font_size}" font-weight="700" fill="{color}" '
        f'text-anchor="middle" dominant-baseline="middle">{tspans}</text>'
    )


def write_svg(root: Path, analysis: dict[str, Any]) -> None:
    major_domains = analysis["major_domains"]
    width = 1160
    height = 1160
    cx = width / 2
    cy = 615.0
    center_radius = 112.0
    major_outer_radius = 290.0
    subdomain_inner_radius = 298.0
    subdomain_outer_radius = 510.0
    start_angle = -90.0

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
        f'height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#FFFFFF"/>',
        f'<text x="{cx:.0f}" y="48" font-family="DejaVu Sans, sans-serif" '
        'font-size="30" font-weight="700" fill="#17202A" text-anchor="middle">'
        'Distribution of Conjectures Across Mathematical Domains</text>',
        f'<text x="{cx:.0f}" y="80" font-family="DejaVu Sans, sans-serif" '
        'font-size="16" fill="#52606D" text-anchor="middle">'
        'Inner ring: 6 major domains | Outer ring: 13 subdomains</text>',
    ]

    current_angle = start_angle
    for domain in major_domains:
        angle = 360.0 * domain["count"] / analysis["total_problems"]
        end_angle = current_angle + angle
        color = MAJOR_COLORS[domain["major_domain"]]
        parts.append(
            f'<path d="{_donut_path(cx, cy, center_radius, major_outer_radius, current_angle, end_angle)}" '
            f'fill="{color}" stroke="#FFFFFF" stroke-width="3"/>'
        )
        mid_angle = (current_angle + end_angle) / 2
        label_radius = (center_radius + major_outer_radius) / 2
        label_x, label_y = _polar_point(cx, cy, label_radius, mid_angle)
        if domain["count"] <= 4:
            font_size = 9
        elif domain["count"] <= 6:
            font_size = 11
        else:
            font_size = 15
        parts.append(
            _slice_text(
                label_x,
                label_y,
                _rotation_for_slice(mid_angle),
                MAJOR_CHART_LABELS[domain["major_domain"]],
                domain["percentage"],
                _text_color(color),
                font_size,
            )
        )
        current_angle = end_angle

    current_angle = start_angle
    for domain in major_domains:
        base_color = MAJOR_COLORS[domain["major_domain"]]
        subdomain_count = len(domain["subdomains"])
        for index, subdomain in enumerate(domain["subdomains"]):
            angle = 360.0 * subdomain["count"] / analysis["total_problems"]
            end_angle = current_angle + angle
            shade = 0.10 + (0.30 * index / max(1, subdomain_count - 1))
            color = _lighten(base_color, shade)
            parts.append(
                f'<path d="{_donut_path(cx, cy, subdomain_inner_radius, subdomain_outer_radius, current_angle, end_angle)}" '
                f'fill="{color}" stroke="#FFFFFF" stroke-width="3"/>'
            )
            mid_angle = (current_angle + end_angle) / 2
            label_radius = (subdomain_inner_radius + subdomain_outer_radius) / 2
            label_x, label_y = _polar_point(cx, cy, label_radius, mid_angle)
            font_size = 11 if subdomain["count"] <= 5 else 13
            parts.append(
                _slice_text(
                    label_x,
                    label_y,
                    _rotation_for_slice(mid_angle),
                    SUBDOMAIN_CHART_LABELS[subdomain["subdomain"]],
                    subdomain["percentage"],
                    _text_color(color),
                    font_size,
                )
            )
            current_angle = end_angle

    parts.extend(
        [
            f'<circle cx="{cx:.0f}" cy="{cy:.0f}" r="{center_radius - 3:.0f}" fill="#FFFFFF"/>',
            f'<text x="{cx:.0f}" y="{cy - 5:.0f}" font-family="DejaVu Sans, sans-serif" '
            'font-size="38" font-weight="700" fill="#17202A" text-anchor="middle">100</text>',
            f'<text x="{cx:.0f}" y="{cy + 26:.0f}" font-family="DejaVu Sans, sans-serif" '
            'font-size="15" fill="#52606D" text-anchor="middle">conjectures</text>',
            "</svg>",
        ]
    )
    (root / "MATHEMATICAL_DOMAIN_DISTRIBUTION.svg").write_text(
        "\n".join(parts) + "\n", encoding="utf-8"
    )


def write_domain_analysis(root: Path, records: list[dict[str, Any]]) -> None:
    analysis = build_analysis(records)
    (root / "mathematical_domain_assignments.json").write_text(
        json.dumps(analysis, indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    write_markdown(root, analysis)
    write_svg(root, analysis)
