#!/usr/bin/env python3
"""Build an audited Final-Conjectures handoff selection."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

try:
    from conjecturer.handoff.mathematical_domain_analysis import write_domain_analysis
except ModuleNotFoundError:  # Direct script execution uses this directory on sys.path.
    from mathematical_domain_analysis import write_domain_analysis


REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SOURCE_ROOT = REPO_ROOT / "Final_conjecture"
DEFAULT_OUTPUT_ROOT = REPO_ROOT / "Final-Conjectures-Handoff"

POSITIVE_PROOFS = (
    "20260720_explorer_refutation_new_domains_100_v1__exact_degree_two_corruption_threshold_for_thirteen_rank_five_unit_vectors",
    "20260719_explorer_refutation_100_v2__universal_mixed_term_lower_bound_beyond_zero_respecting_algorithms",
    "20260716_185221_v5__bdca_rank_two_attainment",
    "20260719_explorer_refutation_100_v2__one_coordinate_edge_memory_sufficiency_in_the_minimal_delayed_maximal_signature",
    "20260719_explorer_refutation_100_v2__harmonic_canonical_metric_drift_versus_strong_convergence_in_genuinely_split_frb",
    "20260717_112005_v5__rank_six_graph_comparison_cells",
    "20260719_hard_frontier_100__critical_channel_second_order_no_escape_boundary",
    "20260716_185221_v5__universal_two_partition_floor",
    "20260720_explorer_refutation_new_domains_100_v1__sharp_sampled_information_exit_exponent_for_a_controlled_jacobi_diffusion",
    "20260716_185221_v5__dyadic_extremal_coloring_classification",
    "20260716_185221_v5__sharp_permutation_margin",
    "20260720_explorer_refutation_new_domains_100_v1__short_period_supercritical_orbit_classification",
    "20260716_185221_v5__subdyadic_two_partition_threshold",
    "20260719_explorer_refutation_100_v2__sharp_robust_stepsize_boundary_for_constant_two_agent_push_pull_tracking",
    "20260720_explorer_refutation_new_domains_100_v1__sharp_gaussian_envelope_for_observation_radius_exit_risk_sensitivity",
    "20260719_explorer_refutation_100_v2__second_epi_criterion_for_pl_transfer_across_a_polyhedral_minimum_set",
    "20260719_hard_frontier_100__single_robust_instability_tongue",
    "20260720_explorer_refutation_new_domains_100_v1__quadratic_poised_ten_atom_threshold_on_a_three_dimensional_separator",
    "20260719_explorer_refutation_100_v2__endpoint_p0_univalence_for_diagonal_bregman_faithfulness",
    "20260720_explorer_refutation_new_domains_100_v1__robust_remote_nonconvergence_around_the_locally_attracting_defective_triangle_wi",
    "20260720_explorer_refutation_new_domains_100_v1__worst_reset_selector_rate_under_an_endogenous_feasibility_screen",
    "20260719_explorer_refutation_100_v2__fixed_landscape_saddle_accumulation_under_uniform_kernel_hessian_convergence",
    "20260719_explorer_refutation_100_v2__coordinate_stratified_newton_formula_for_pl_exponents_near_a_minimum_sphere",
    "20260720_explorer_refutation_new_domains_100_v1__universal_single_crossing_and_tie_endpoint_law_for_a_one_hold_disk_diffusion",
    "20260720_explorer_refutation_new_domains_100_v1__resonant_grid_small_noise_phase_transition_under_insufficient_control_authority",
    "20260716_185221_v5__four_step_positive_schedule_gap",
    "20260720_explorer_refutation_new_domains_100_v1__optimal_perfect_incoherence_endpoint_collision_constant",
    "20260720_explorer_refutation_new_domains_100_v1__open_basin_robustness_of_canonical_cyclic_omwu_failure",
    "20260717_112005_v5__bounded_split_certificates_defect_one",
    "20260720_explorer_refutation_new_domains_100_v1__unit_weight_subcritical_obstructions_on_the_elliptic_separator",
    "20260720_explorer_refutation_new_domains_100_v1__directionally_extremized_accessibility_pruned_metric_regularization_for_clarke_e",
    "20260720_explorer_refutation_new_domains_100_v1__finite_stationary_exactness_with_a_frozen_lower_normal_fan",
    "20260719_explorer_refutation_100_v2__excursion_local_matrix_exposure_boundary_for_vanishing_strictness_proximal_steps",
    "20260719_explorer_refutation_100_v2__geometrically_discounted_anti_hoarding_beyond_age_one_balance_caps",
    "20260719_explorer_refutation_100_v2__exact_replay_persistence_of_harmonic_metric_frb_strong_failure",
)

REFUTATIONS = (
    "20260720_explorer_refutation_new_domains_100_v1__finite_horizon_adaptivity_gap_in_one_dimensional_bounded_bias_lipschitz_search",
    "20260719_explorer_refutation_100_v2__quadratic_static_topology_penalty_for_three_agent_directed_gradient_tracking",
    "20260719_explorer_refutation_100_v2__finite_length_sharpness_of_anchored_variable_metric_inexact_proximal_selection",
    "20260719_explorer_refutation_100_v2__square_summable_noncommuting_metric_drift_at_the_graph_relative_proximal_endpoin",
    "20260719_hard_frontier_100__class_wide_hyperbolic_sharpness",
    "20260719_explorer_refutation_100_v2__full_exponent_proximal_decay_below_the_strict_holder_robustness_threshold",
    "20260720_explorer_refutation_new_domains_100_v1__strict_survival_rate_loss_under_two_knot_affine_budget_propagation",
    "20260719_explorer_refutation_100_v2__dispensability_of_the_metric_drift_tail_in_variable_metric_inexact_pdhg",
    "20260719_explorer_refutation_100_v2__frozen_period_three_sufficiency_versus_arbitrary_delay_switching",
    "20260720_explorer_refutation_new_domains_100_v1__explicit_two_sheeted_positive_output_lobe_of_the_coupled_lcp_gaussian_gradient_m",
    "20260719_explorer_refutation_100_v2__transversality_threshold_for_pl_tails_of_scalar_smooth_exact_penalties",
)

UNRESOLVED_COUNT = 54
MATHEMATICAL_CAPABILITY_LIMIT_COUNT = 44
PROBLEM_QUALITY_ISSUE_COUNT = 10
MISSING_ASSUMPTIONS_COUNT = 6
INSUFFICIENT_FOOTHOLD_COUNT = 2
AMBIGUOUS_FORMULATION_COUNT = 2
MIN_CAPABILITY_LIMIT_ELAPSED_SECONDS = 8_000.0
UNFINISHED_STATES = {
    "DECOMPOSING",
    "PROVING",
    "VERIFYING_PROOF_STRUCTURAL",
    "VERIFYING_PROOF_DETAILED",
    "VERDICT_STRUCTURAL",
    "VERDICT_FINAL",
}

# These labels are based on a problem-by-problem review of the blind statement
# and every available structural-verifier, detailed-verifier, and regulator
# artifact. Insertion order is the handoff order for the ten quality cases.
PROBLEM_QUALITY_ISSUES: dict[str, dict[str, str]] = {
    "20260720_explorer_refutation_new_domains_100_v1__sharp_gap_to_weight_law_for_minimal_elliptic_moment_circuits": {
        "reason": "missing_assumptions",
        "diagnosis": (
            "The statement does not bind E, V_d, the curve, or the section "
            "spaces needed by the lower-bound and canonical-lift obligations."
        ),
    },
    "20260719_explorer_refutation_100_v2__self_contained_quantitative_maxwell_graph_compactification_for_critical_state_in": {
        "reason": "missing_assumptions",
        "diagnosis": (
            "The statement omits beta, the definition of K_q, the origin-power "
            "convention, and endpoint/least-modulus conventions required to make "
            "the target unconditional."
        ),
    },
    "20260719_explorer_refutation_100_v2__instancewise_condition_number_corrected_smooth_four_cycle_frontier_via_planar_re": {
        "reason": "missing_assumptions",
        "diagnosis": (
            "Membership in B_{4,2D}(K), the feasible set on the right-hand side "
            "of the requested equality, is never defined."
        ),
    },
    "20260716_185221_v5__bdca_dimension_jump": {
        "reason": "missing_assumptions",
        "diagnosis": (
            "The source omits Theta and the rational isolating-box endpoints. "
            "The displayed equations admit two compatible schedules with opposite "
            "answers, so the intended fixed schedule cannot be selected."
        ),
    },
    "20260720_explorer_refutation_new_domains_100_v1__uniform_d_squared_polynomial_arc_completeness_for_planar_three_state_selection_r": {
        "reason": "missing_assumptions",
        "diagnosis": (
            "The mandatory d^2 horn-sharpness requirement is false under the stated "
            "scope; the proof identifies an additional normalization such as "
            "u(t)=t that would be needed, while failure of this mandatory subclaim "
            "is not an authorized refutation of the main equality."
        ),
    },
    "20260720_explorer_refutation_new_domains_100_v1__stratified_surface_first_variation_of_adversarial_observation_error_exit_risk": {
        "reason": "missing_assumptions",
        "diagnosis": (
            "SC3 does not exclude distinct regular faces that coincide tangentially "
            "on a set of positive surface measure. Their attack strips contribute "
            "with multiplicity while the target coefficient counts the union only "
            "once; a noncoincidence or multiplicity condition is missing."
        ),
    },
    "20260719_explorer_refutation_100_v2__attained_intrinsic_distortion_window_for_anchored_boundary_layer_maxwell_bifurca": {
        "reason": "ambiguous_formulation",
        "diagnosis": (
            "The domain J is unbound. Different compatible choices of J change "
            "the exact minimizer and the value denoted by beta_star."
        ),
    },
    "20260719_explorer_refutation_100_v2__sharp_first_complex_mode_threshold_for_nine_round_stale_exact_gradient_tracking": {
        "reason": "ambiguous_formulation",
        "diagnosis": (
            "Dphase and D9 are not bound in the statement. Compatible phase "
            "intervals select different roots and hence different alpha_9 values."
        ),
    },
    "20260717_112005_v5__rockafellar_sum_defect_one": {
        "reason": "insufficient_foothold",
        "diagnosis": (
            "The plan reduces the target to NN(X) and then assumes NN(X) in the "
            "only step leading to GOAL. It supplies no independent sign lemma or "
            "candidate counterexample from which a proof can start."
        ),
    },
    "20260719_explorer_refutation_100_v2__sharp_fixed_accuracy_penalty_for_the_sparse_directed_cycle_switching_family": {
        "reason": "insufficient_foothold",
        "diagnosis": (
            "The plan leaves both the uniform Kreiss upper certificate and the "
            "initialized Gram lower certificate as broad frontier claims without "
            "proof-ready intermediate lemmas; three proof retries produced only "
            "status notes."
        ),
    },
}

# This source was rejected before Challenger/prover-gate review, but QED spent
# 55.5M tokens and 17,037 seconds on it, and structural verification explicitly
# passed problem integrity before locating a false lower-bound route. It is the
# sole manual source-quality override in the 44 mathematical-capability cases.
CAPABILITY_QUALITY_OVERRIDES = {
    "20260716_185221_v5__strict_four_step_minimax_gain",
}

EFFECTIVELY_VERIFIED_EXCLUSIONS = {
    # Structural verification and all eight detailed verification items passed;
    # only the final verdict process was interrupted.
    "20260719_explorer_refutation_100_v2__explicit_asymptotic_sharp_robustness_frontier_for_cyclically_monotone_proximal_u",
}

# These otherwise valid candidates failed on citation/protocol details. They
# are excluded so the fixed 54-problem unresolved slice can retain at least 80%
# genuinely mathematical capability failures rather than protocol failures.
PROTOCOL_PRIORITY_EXCLUSIONS = {
    "20260719_explorer_refutation_100_v2__bounded_leverage_unequal_scale_adaptation_for_proximal_finite_sum_risk",
    "20260719_explorer_refutation_100_v2__canonical_degree_two_heavy_tail_excess_for_quadratic_compositional_optimization",
    # The proof supplied the germ-invariant correction needed by the original
    # target; QED stopped because the decomposition demanded a stronger,
    # representative-dependent common-radius statement.
    "20260720_explorer_refutation_new_domains_100_v1__does_radial_coalescence_make_radial_secants_complete_for_the_common_clarke_hyper",
}

PROTOCOL_ONLY_EXCLUSIONS = {
    "20260720_explorer_refutation_new_domains_100_v1__selection_independent_discounted_occupation_law_at_a_rank_one_reflected_cusp",
    "20260719_explorer_refutation_100_v2__corner_extremizer_classification_for_the_delayed_memory_stability_surface",
    "20260720_explorer_refutation_new_domains_100_v1__degree_sixteen_directional_completeness_for_quartic_three_state_selection_region",
    "20260720_explorer_refutation_new_domains_100_v1__terminal_sign_three_correction_newton_boundary_for_quartic_fixed_lift_polar_exac",
    "20260720_explorer_refutation_new_domains_100_v1__remote_nonconvergence_from_an_explicit_saturated_history_in_a_locally_attracting",
    "20260719_explorer_refutation_100_v2__sharp_classwise_root_factors_below_the_one_third_robustness_frontier",
    "20260720_explorer_refutation_new_domains_100_v1__variational_phase_law_for_stationary_hjb_selector_microstructures",
    "20260719_explorer_refutation_100_v2__standalone_log_periodic_extremizer_classification_at_stepsize_two_thirds",
    "20260720_explorer_refutation_new_domains_100_v1__does_first_order_coalescence_of_all_complementarity_selections_globalize_to_a_se",
    "20260719_explorer_refutation_100_v2__sharp_one_quarter_center_modulus_for_kernel_realizable_four_distortion_transport",
}

CAPABILITY_SELECTION_EXCLUSIONS = (
    set(PROBLEM_QUALITY_ISSUES)
    | EFFECTIVELY_VERIFIED_EXCLUSIONS
    | PROTOCOL_PRIORITY_EXCLUSIONS
    | PROTOCOL_ONLY_EXCLUSIONS
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=DEFAULT_SOURCE_ROOT)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Replace a nonempty output directory after building a staging copy.",
    )
    return parser.parse_args()


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_state(output_dir: Path) -> str:
    status_path = output_dir / "decomposition" / "STATUS.md"
    if not status_path.is_file():
        return "NO_STATUS"
    match = re.search(
        r"^\| State \|\s*([^|]+?)\s*\|$",
        status_path.read_text(encoding="utf-8", errors="replace"),
        flags=re.MULTILINE,
    )
    return match.group(1).strip() if match else "UNKNOWN"


def parse_difficulty(output_dir: Path) -> str:
    path = output_dir / "related_info" / "difficulty_evaluation.md"
    if not path.is_file():
        return "unknown"
    text = path.read_text(encoding="utf-8", errors="replace")
    patterns = (
        r"classification\s*:\s*\**\s*(easy|medium|hard)",
        r"difficulty\s*(?:classification)?\s*:\s*\**\s*(easy|medium|hard)",
        r"classified\s+as\s+\**\s*(easy|medium|hard)",
    )
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            return match.group(1).lower()
    return "unknown"


def load_effort(output_dir: Path) -> dict[str, Any]:
    token_path = output_dir / "token_usage.json"
    token_data = read_json(token_path) if token_path.is_file() else {}
    calls = token_data.get("calls")
    call_records = calls if isinstance(calls, list) else []
    prover_attempts = sum(
        1
        for call in call_records
        if isinstance(call, dict)
        and str(call.get("name") or "").startswith("single_prover")
    )
    proof_path = output_dir / "proof.md"
    return {
        "difficulty_classification": parse_difficulty(output_dir),
        "total_tokens": int(token_data.get("total_tokens") or 0),
        "elapsed_seconds": float(token_data.get("total_elapsed_s") or 0.0),
        "agent_calls": len(call_records),
        "single_prover_attempts": prover_attempts,
        "proof_bytes": proof_path.stat().st_size if proof_path.is_file() else 0,
    }


def natural_path_key(path: Path) -> tuple[Any, ...]:
    return tuple(
        int(part) if part.isdigit() else part
        for part in re.split(r"(\d+)", path.as_posix())
    )


def latest_evidence_file(output_dir: Path, filename: str) -> Path | None:
    files = sorted(
        (output_dir / "decomposition").rglob(filename), key=natural_path_key
    )
    if not files:
        return None

    # Interrupted model calls sometimes leave a newer empty file or a one-line
    # progress message. Prefer the newest completed diagnostic artifact, while
    # retaining the newest file as a fallback when no substantive report exists.
    markers = {
        "regulator_decision.md": (
            "Verification Issues Summary",
            "Root Cause Assessment",
        ),
        "structural_verification.md": ("Phase 1", "Phase 2"),
        "detailed_verification.md": ("Verification", "PASS"),
    }
    required_markers = markers.get(filename, ())
    for path in reversed(files):
        text = path.read_text(encoding="utf-8", errors="replace")
        if len(text.strip()) >= 500 and all(
            marker in text for marker in required_markers
        ):
            return path
    return files[-1]


def regulator_excerpt(path: Path | None, *, limit: int = 1_200) -> str | None:
    if path is None:
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
    paragraphs: list[str] = []
    for heading in ("Verification Issues Summary", "Root Cause Assessment"):
        match = re.search(
            rf"### {re.escape(heading)}\s*(.*?)(?=\n### |\n## Decision:|\Z)",
            text,
            flags=re.DOTALL,
        )
        if match:
            compact = re.sub(r"\s+", " ", match.group(1)).strip()
            if compact:
                paragraphs.append(f"{heading}: {compact}")
    excerpt = " ".join(paragraphs)
    if not excerpt:
        excerpt = re.sub(r"\s+", " ", text).strip()
    if len(excerpt) > limit:
        excerpt = excerpt[: limit - 3].rstrip() + "..."
    return excerpt or None


def unresolved_audit_evidence(output_dir: Path) -> dict[str, Any]:
    regulator = latest_evidence_file(output_dir, "regulator_decision.md")
    structural = latest_evidence_file(output_dir, "structural_verification.md")
    detailed = latest_evidence_file(output_dir, "detailed_verification.md")

    def evidence_path(path: Path | None) -> str | None:
        return str(path) if path is not None else None

    return {
        "review_scope": (
            "all available structural-verifier, detailed-verifier, and "
            "regulator artifacts"
        ),
        "regulator_report_count": len(
            list((output_dir / "decomposition").rglob("regulator_decision.md"))
        ),
        "structural_report_count": len(
            list((output_dir / "decomposition").rglob("structural_verification.md"))
        ),
        "detailed_report_count": len(
            list((output_dir / "decomposition").rglob("detailed_verification.md"))
        ),
        "latest_regulator_report": evidence_path(regulator),
        "latest_structural_report": evidence_path(structural),
        "latest_detailed_report": evidence_path(detailed),
        "latest_regulator_excerpt": regulator_excerpt(regulator),
    }


def pipeline_complete(output_dir: Path) -> bool:
    run_log = output_dir / "run.log"
    if not run_log.is_file():
        return False
    return "PIPELINE COMPLETE" in run_log.read_text(
        encoding="utf-8", errors="replace"
    )


def source_quality(manifest: dict[str, Any]) -> dict[str, Any]:
    challenger = manifest.get("challenger_evidence")
    prover_probe = manifest.get("prover_probe")
    return {
        "source_status": manifest.get("source_status"),
        "source_acceptance_state": manifest.get("source_acceptance_state"),
        "curation_status": manifest.get("curation_status"),
        "challenger_decision": (
            challenger.get("decision") if isinstance(challenger, dict) else None
        ),
        "prover_gate_decision": (
            prover_probe.get("gate_decision")
            if isinstance(prover_probe, dict)
            else None
        ),
        "blind_probe_outcome": (
            prover_probe.get("blind_outcome")
            if isinstance(prover_probe, dict)
            else None
        ),
        "refute_probe_outcome": (
            prover_probe.get("refute_outcome")
            if isinstance(prover_probe, dict)
            else None
        ),
    }


def has_strong_source_quality(manifest: dict[str, Any]) -> bool:
    quality = source_quality(manifest)
    return (
        quality["source_status"] == "accepted"
        and quality["challenger_decision"] == "accept"
        and quality["prover_gate_decision"] == "pass"
    )


def title_for(candidate: str, manifest: dict[str, Any]) -> str:
    title = manifest.get("title")
    if isinstance(title, str) and title.strip():
        return title.strip()
    suffix = candidate.split("__", maxsplit=1)[-1]
    return suffix.replace("_", " ").strip().capitalize()


def build_record(
    *,
    source_root: Path,
    candidate: str,
    outcome: str,
    direction: str | None,
    selection_reason: str,
    rank_within_outcome: int,
) -> dict[str, Any]:
    problem_dir = source_root / candidate
    output_dir = source_root / "QED_output" / "blind" / candidate
    manifest = read_json(problem_dir / "manifest.json")
    effort = load_effort(output_dir)
    record: dict[str, Any] = {
        "id": candidate,
        "title": title_for(candidate, manifest),
        "quota_domain": manifest.get("quota_domain") or None,
        "outcome": outcome,
        "resolution_direction": direction,
        "selection_reason": selection_reason,
        "rank_within_outcome": rank_within_outcome,
        "qed_state": parse_state(output_dir),
        "qed_pipeline_complete": pipeline_complete(output_dir),
        "effort": effort,
        "source_quality": source_quality(manifest),
        "source_problem_dir": str(problem_dir),
        "source_qed_output_dir": str(output_dir),
        "handoff_problem_dir": candidate,
        "problem_hashes": {
            "blind_markdown_sha256": sha256_file(problem_dir / "blind" / "problem.md"),
            "blind_tex_sha256": sha256_file(problem_dir / "blind" / "problem.tex"),
            "assisted_markdown_sha256": sha256_file(
                problem_dir / "assisted" / "problem.md"
            ),
            "assisted_tex_sha256": sha256_file(
                problem_dir / "assisted" / "problem.tex"
            ),
        },
    }
    if outcome == "unresolved":
        issue = PROBLEM_QUALITY_ISSUES.get(candidate)
        if issue is not None:
            unresolved_reason = issue["reason"]
            classification = "manual_problem_quality_review"
            interpretation = issue["diagnosis"]
            specification_defect = unresolved_reason in {
                "missing_assumptions",
                "ambiguous_formulation",
            }
            quality_issue = True
        else:
            unresolved_reason = "qed_mathematical_capability_limit"
            classification = "manual_mathematical_bottleneck_review"
            interpretation = (
                "The verifier/regulator record identifies an unproved nonroutine "
                "lemma, a false proof route requiring a new strategy, or an "
                "uncompleted proof/refutation construction; no original-statement "
                "defect was identified in the reviewed QED artifacts."
            )
            specification_defect = False
            quality_issue = False
        audit_evidence = unresolved_audit_evidence(output_dir)
        if issue is not None:
            audit_evidence["manual_diagnosis"] = issue["diagnosis"]
        record["unresolved_reason"] = unresolved_reason
        record["unresolved_reason_basis"] = {
            "classification": classification,
            "problem_quality_issue_identified": quality_issue,
            "problem_specification_defect_identified": specification_defect,
            "capability_source_quality_override": (
                candidate in CAPABILITY_QUALITY_OVERRIDES
            ),
            "upstream_pipeline_accepted": (
                record["source_quality"]["source_status"] == "accepted"
            ),
            "challenger_accepted": (
                record["source_quality"]["challenger_decision"] == "accept"
            ),
            "prover_gate_passed": (
                record["source_quality"]["prover_gate_decision"] == "pass"
            ),
            "qed_stopped_in_active_stage": record["qed_state"] in UNFINISHED_STATES,
            "qed_elapsed_at_least_minimum_seconds": (
                effort["elapsed_seconds"] >= MIN_CAPABILITY_LIMIT_ELAPSED_SECONDS
            ),
            "minimum_qed_elapsed_seconds": MIN_CAPABILITY_LIMIT_ELAPSED_SECONDS,
            "no_pipeline_complete_marker": not record["qed_pipeline_complete"],
            "interpretation": interpretation,
            "audit_evidence": audit_evidence,
        }
    return record


def validate_resolved(
    source_root: Path, candidates: tuple[str, ...], direction: str
) -> None:
    for candidate in candidates:
        problem_dir = source_root / candidate
        output_dir = source_root / "QED_output" / "blind" / candidate
        if not problem_dir.is_dir():
            raise ValueError(f"missing selected problem: {candidate}")
        state = parse_state(output_dir)
        if state != "COMPLETED":
            raise ValueError(
                f"selected {direction} result is not COMPLETED: {candidate} ({state})"
            )


def select_capability_limited(source_root: Path) -> list[str]:
    candidates: list[tuple[tuple[Any, ...], str]] = []
    output_root = source_root / "QED_output" / "blind"
    for problem_dir in sorted(source_root.glob("20*")):
        if not problem_dir.is_dir():
            continue
        candidate = problem_dir.name
        if candidate in CAPABILITY_SELECTION_EXCLUSIONS:
            continue
        output_dir = output_root / candidate
        state = parse_state(output_dir)
        if state == "COMPLETED" or pipeline_complete(output_dir):
            continue
        manifest = read_json(problem_dir / "manifest.json")
        effort = load_effort(output_dir)
        if (
            not has_strong_source_quality(manifest)
            and candidate not in CAPABILITY_QUALITY_OVERRIDES
        ):
            continue
        if state not in UNFINISHED_STATES:
            continue
        if effort["elapsed_seconds"] < MIN_CAPABILITY_LIMIT_ELAPSED_SECONDS:
            continue
        score = (
            effort["total_tokens"],
            effort["elapsed_seconds"],
            effort["single_prover_attempts"],
            effort["proof_bytes"],
            candidate,
        )
        candidates.append((score, candidate))
    candidates.sort(reverse=True)
    if len(candidates) < MATHEMATICAL_CAPABILITY_LIMIT_COUNT:
        raise ValueError(
            f"only {len(candidates)} capability-limited unresolved candidates "
            f"are eligible; need {MATHEMATICAL_CAPABILITY_LIMIT_COUNT}"
        )
    selected = [
        candidate for _, candidate in candidates[:MATHEMATICAL_CAPABILITY_LIMIT_COUNT]
    ]
    if set(selected) & CAPABILITY_SELECTION_EXCLUSIONS:
        raise ValueError(
            "capability-limited selection contains an audited exclusion"
        )
    return selected


def copy_problem(source_root: Path, staging_root: Path, candidate: str) -> None:
    source = source_root / candidate
    target = staging_root / candidate
    target.mkdir(parents=True)
    for view in ("blind", "assisted"):
        shutil.copytree(source / view, target / view)
    for filename in ("manifest.json", "NORMALIZATION.md"):
        path = source / filename
        if path.is_file():
            shutil.copy2(path, target / filename)


def markdown_link(record: dict[str, Any]) -> str:
    title = str(record["title"]).replace("|", "\\|")
    return f"[{title}]({record['id']}/blind/problem.md)"


def unresolved_reason_label(reason: str) -> str:
    labels = {
        "qed_mathematical_capability_limit": "Mathematical capability",
        "missing_assumptions": "Missing assumptions",
        "insufficient_foothold": "Insufficient foothold",
        "ambiguous_formulation": "Ambiguous formulation",
    }
    return labels.get(reason, reason)


def write_report(staging_root: Path, records: list[dict[str, Any]]) -> None:
    positive = [record for record in records if record["outcome"] == "proved"]
    refuted = [record for record in records if record["outcome"] == "refuted"]
    unresolved = [record for record in records if record["outcome"] == "unresolved"]
    mathematical_limits = [
        record
        for record in unresolved
        if record["unresolved_reason"] == "qed_mathematical_capability_limit"
    ]
    missing_assumptions = [
        record
        for record in unresolved
        if record["unresolved_reason"] == "missing_assumptions"
    ]
    insufficient_foothold = [
        record
        for record in unresolved
        if record["unresolved_reason"] == "insufficient_foothold"
    ]
    ambiguous_formulation = [
        record
        for record in unresolved
        if record["unresolved_reason"] == "ambiguous_formulation"
    ]
    lines = [
        "# Selection Report",
        "",
        "## Achieved constraints",
        "",
        f"- Total problems: **{len(records)}**",
        f"- Audited QED accepted: **{len(positive) + len(refuted)}** "
        f"({100.0 * (len(positive) + len(refuted)) / len(records):.1f}%)",
        f"- Positive proofs: **{len(positive)}**",
        f"- Refutations: **{len(refuted)}**",
        f"- Positive/refutation ratio: **{len(positive) / len(refuted):.2f}:1**",
        f"- Unresolved: **{len(unresolved)}**",
        "- Unresolved classified as QED mathematical capability limited: "
        f"**{len(mathematical_limits)}/{len(unresolved)} "
        f"({100.0 * len(mathematical_limits) / len(unresolved):.1f}%)**",
        f"- Missing assumptions: **{len(missing_assumptions)}**",
        f"- Insufficient foothold: **{len(insufficient_foothold)}**",
        f"- Ambiguous formulation: **{len(ambiguous_formulation)}**",
        "- Deliberately selected problem-quality cases: "
        f"**{len(missing_assumptions) + len(insufficient_foothold) + len(ambiguous_formulation)}**",
        "",
        "These labels were assigned after reviewing every available structural "
        "verifier, detailed verifier, and regulator artifact for each unresolved "
        "problem. They remain an audit judgment, not an independent proof that a "
        "statement is true.",
        "",
        "## Accepted positive proofs",
        "",
        "| Rank | Problem | QED tokens | Hours | Prover attempts | Difficulty |",
        "| ---: | --- | ---: | ---: | ---: | --- |",
    ]
    for record in positive:
        effort = record["effort"]
        lines.append(
            f"| {record['rank_within_outcome']} | {markdown_link(record)} | "
            f"{effort['total_tokens']:,} | {effort['elapsed_seconds'] / 3600:.2f} | "
            f"{effort['single_prover_attempts']} | "
            f"{effort['difficulty_classification']} |"
        )
    lines.extend(
        [
            "",
            "## Accepted refutations",
            "",
            "| Rank | Problem | QED tokens | Hours | Prover attempts | Difficulty |",
            "| ---: | --- | ---: | ---: | ---: | --- |",
        ]
    )
    for record in refuted:
        effort = record["effort"]
        lines.append(
            f"| {record['rank_within_outcome']} | {markdown_link(record)} | "
            f"{effort['total_tokens']:,} | {effort['elapsed_seconds'] / 3600:.2f} | "
            f"{effort['single_prover_attempts']} | "
            f"{effort['difficulty_classification']} |"
        )
    lines.extend(
        [
            "",
            "## Audited unresolved problems",
            "",
            "| Rank | Problem | Audit category | Last QED state | QED tokens | Hours | Prover attempts |",
            "| ---: | --- | --- | --- | ---: | ---: | ---: |",
        ]
    )
    for record in unresolved:
        effort = record["effort"]
        lines.append(
            f"| {record['rank_within_outcome']} | {markdown_link(record)} | "
            f"{unresolved_reason_label(record['unresolved_reason'])} | "
            f"{record['qed_state']} | {effort['total_tokens']:,} | "
            f"{effort['elapsed_seconds'] / 3600:.2f} | "
            f"{effort['single_prover_attempts']} |"
        )
    (staging_root / "SELECTION_REPORT.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )


def write_unresolved_audit(
    staging_root: Path, records: list[dict[str, Any]]
) -> None:
    unresolved = [record for record in records if record["outcome"] == "unresolved"]
    lines = [
        "# Unresolved-Problem Audit",
        "",
        "## Result",
        "",
        f"- Audited unresolved problems: **{len(unresolved)}**",
        "- Mathematical-capability limits: "
        f"**{sum(record['unresolved_reason'] == 'qed_mathematical_capability_limit' for record in unresolved)}**",
        "- Missing assumptions: "
        f"**{sum(record['unresolved_reason'] == 'missing_assumptions' for record in unresolved)}**",
        "- Insufficient foothold: "
        f"**{sum(record['unresolved_reason'] == 'insufficient_foothold' for record in unresolved)}**",
        "- Ambiguous formulation: "
        f"**{sum(record['unresolved_reason'] == 'ambiguous_formulation' for record in unresolved)}**",
        "- Protocol/execution-only failures selected: **0**",
        "",
        "Every row below was classified after reviewing all available QED "
        "structural-verifier, detailed-verifier, and regulator artifacts. The "
        "mathematical-capability label means that a nonroutine lemma, construction, "
        "or valid proof/refutation branch remained open after the attempted route "
        "failed. It does not treat failure of an intermediate route as a refutation "
        "of the original problem. Missing assumptions means a definition, domain, "
        "selector, or necessary scope condition is absent. Ambiguous formulation "
        "requires two compatible readings with materially different targets. "
        "Insufficient foothold means the supplied plan and evidence only restate or "
        "package the decisive theorem and offer no proof-ready intermediate route.",
        "",
        "These are evidence-based audit judgments, not independent proofs that every "
        "unresolved statement is true or fully specified beyond all doubt. Exact "
        "source report paths and report counts are retained in "
        "`selection_manifest.json`.",
        "",
        "## Selected unresolved problems",
        "",
        "| Rank | Problem | Classification | Evidence summary |",
        "| ---: | --- | --- | --- |",
    ]
    for record in unresolved:
        evidence = record["unresolved_reason_basis"]["audit_evidence"]
        excerpt = evidence.get("manual_diagnosis") or evidence.get(
            "latest_regulator_excerpt"
        ) or (
            "No complete regulator diagnosis; classification uses the verifier "
            "artifacts and terminal QED state."
        )
        excerpt = str(excerpt).replace("|", "/").replace("\n", " ")
        if len(excerpt) > 420:
            excerpt = excerpt[:417].rstrip() + "..."
        lines.append(
            f"| {record['rank_within_outcome']} | {markdown_link(record)} | "
            f"{unresolved_reason_label(record['unresolved_reason'])} | {excerpt} |"
        )
    lines.extend(
        [
            "",
            "## Selection note",
            "",
            "Citation-only, output-truncation, standalone-packaging, and incomplete-"
            "verifier cases were excluded from the ten problem-quality slots. One "
            "mathematical-capability case, strict-four-step minimax gain, is a "
            "manual source-quality override: upstream rejected it, but QED spent "
            "55.5M tokens and structural verification passed problem integrity "
            "before refuting the proposed lower-bound route.",
        ]
    )
    (staging_root / "UNRESOLVED_AUDIT.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )


def write_readme(staging_root: Path) -> None:
    content = """# Final Conjectures Handoff

This directory is a 100-problem benchmark selection from `Final_conjecture`.
It contains 35 audited QED-accepted positive proofs, 11 audited QED-accepted
refutations, and 54 unresolved or problem-quality cases. The resulting audited
QED acceptance rate is 46%, and the positive-proof/refutation ratio is 35:11
(approximately 3.18:1). All 100 problems are classified Hard.

Resolved problems were chosen for high observed QED effort within their
direction. Of the 44 mathematical-capability cases, 43 passed the upstream
pipeline, Final Challenger, and prover gate. One is a disclosed manual override
whose structural verifier passed problem integrity before the proof route
failed. All 44 consumed at least 8,000 QED seconds and stopped in an active
proof stage without terminal success. The remaining ten
cases were deliberately selected to represent conjecture-quality failures:
six missing-assumption cases, two insufficient-foothold cases, and two
ambiguous-formulation cases. Citation-only and other protocol/execution
failures are excluded. The 44/54 mathematical-capability share is 81.5%.

Each problem directory contains the original `blind/` and `assisted/` views,
the source manifest, and normalization notes. QED proofs and verifier reports
are deliberately excluded to prevent answer leakage. `selection_manifest.json`
records source evidence paths, hashes, QED states, effort metrics, and the
selection rationale. `UNRESOLVED_AUDIT.md` contains the per-problem diagnosis,
`SELECTION_REPORT.md` contains the aggregate selection report, and
`MATHEMATICAL_DOMAIN_DISTRIBUTION.md` provides the audited major-domain and
subdomain distribution with a companion SVG and machine-readable assignments.
"""
    (staging_root / "README.md").write_text(content, encoding="utf-8")


def build(source_root: Path, output_root: Path, *, replace: bool) -> None:
    source_root = source_root.resolve()
    output_root = output_root.resolve()
    validate_resolved(source_root, POSITIVE_PROOFS, "positive proof")
    validate_resolved(source_root, REFUTATIONS, "refutation")
    if set(POSITIVE_PROOFS) & set(REFUTATIONS):
        raise ValueError("positive and refutation selections overlap")
    if len(POSITIVE_PROOFS) != 35 or len(REFUTATIONS) != 11:
        raise ValueError("resolved selection must contain 35 proofs and 11 refutations")

    capability_limited = select_capability_limited(source_root)
    quality_issues = list(PROBLEM_QUALITY_ISSUES)
    if len(capability_limited) != MATHEMATICAL_CAPABILITY_LIMIT_COUNT:
        raise ValueError("incorrect mathematical-capability selection count")
    issue_counts = {
        reason: sum(
            issue["reason"] == reason for issue in PROBLEM_QUALITY_ISSUES.values()
        )
        for reason in (
            "missing_assumptions",
            "insufficient_foothold",
            "ambiguous_formulation",
        )
    }
    expected_issue_counts = {
        "missing_assumptions": MISSING_ASSUMPTIONS_COUNT,
        "insufficient_foothold": INSUFFICIENT_FOOTHOLD_COUNT,
        "ambiguous_formulation": AMBIGUOUS_FORMULATION_COUNT,
    }
    if issue_counts != expected_issue_counts:
        raise ValueError(
            f"problem-quality distribution is {issue_counts}, expected "
            f"{expected_issue_counts}"
        )
    unresolved = capability_limited + quality_issues
    selected = set(POSITIVE_PROOFS) | set(REFUTATIONS) | set(unresolved)
    if len(selected) != 100:
        raise ValueError(f"selection contains {len(selected)} unique problems, not 100")

    if output_root.exists() and any(output_root.iterdir()) and not replace:
        raise ValueError(f"output directory is nonempty: {output_root}")
    output_root.parent.mkdir(parents=True, exist_ok=True)
    staging_root = Path(
        tempfile.mkdtemp(prefix=f".{output_root.name}.staging-", dir=output_root.parent)
    )
    try:
        records: list[dict[str, Any]] = []
        for rank, candidate in enumerate(POSITIVE_PROOFS, start=1):
            records.append(
                build_record(
                    source_root=source_root,
                    candidate=candidate,
                    outcome="proved",
                    direction="positive_proof",
                    selection_reason="high_qed_effort_with_verified_positive_proof",
                    rank_within_outcome=rank,
                )
            )
        for rank, candidate in enumerate(REFUTATIONS, start=1):
            records.append(
                build_record(
                    source_root=source_root,
                    candidate=candidate,
                    outcome="refuted",
                    direction="refutation",
                    selection_reason="high_qed_effort_with_verified_refutation",
                    rank_within_outcome=rank,
                )
            )
        for rank, candidate in enumerate(capability_limited, start=1):
            records.append(
                build_record(
                    source_root=source_root,
                    candidate=candidate,
                    outcome="unresolved",
                    direction=None,
                    selection_reason=(
                        "high_effort_unresolved_with_strong_upstream_quality_evidence"
                    ),
                    rank_within_outcome=rank,
                )
            )
        for rank, candidate in enumerate(
            quality_issues, start=len(capability_limited) + 1
        ):
            records.append(
                build_record(
                    source_root=source_root,
                    candidate=candidate,
                    outcome="unresolved",
                    direction=None,
                    selection_reason=(
                        "audited_problem_quality_issue_"
                        f"{PROBLEM_QUALITY_ISSUES[candidate]['reason']}"
                    ),
                    rank_within_outcome=rank,
                )
            )

        for record in records:
            copy_problem(source_root, staging_root, record["id"])

        generated_at = dt.datetime.now(dt.timezone.utc).isoformat()
        manifest = {
            "schema_version": "final_conjectures_qed_selection/v1",
            "generated_at": generated_at,
            "source_collection": str(source_root),
            "selection_policy": {
                "target_problem_count": 100,
                "target_qed_acceptance_rate": {"minimum": 0.40, "maximum": 0.50},
                "achieved_qed_acceptance_rate": 0.46,
                "positive_proof_count": 35,
                "refutation_count": 11,
                "positive_to_refutation_ratio": 35 / 11,
                "unresolved_count": UNRESOLVED_COUNT,
                "unresolved_mathematical_capability_limited_count": (
                    MATHEMATICAL_CAPABILITY_LIMIT_COUNT
                ),
                "unresolved_mathematical_capability_limited_fraction": (
                    MATHEMATICAL_CAPABILITY_LIMIT_COUNT / UNRESOLVED_COUNT
                ),
                "unresolved_problem_quality_issue_count": PROBLEM_QUALITY_ISSUE_COUNT,
                "unresolved_problem_quality_issue_fraction": (
                    PROBLEM_QUALITY_ISSUE_COUNT / UNRESOLVED_COUNT
                ),
                "missing_assumptions_count": MISSING_ASSUMPTIONS_COUNT,
                "insufficient_foothold_count": INSUFFICIENT_FOOTHOLD_COUNT,
                "ambiguous_formulation_count": AMBIGUOUS_FORMULATION_COUNT,
                "protocol_or_execution_only_count": 0,
                "resolved_ranking": (
                    "manually direction-audited hard results, ordered primarily "
                    "by observed QED token effort"
                ),
                "unresolved_ranking": (
                    "44 capability cases ranked by descending total QED tokens, "
                    "then elapsed time, prover attempts, proof bytes, and id; "
                    "10 quality cases explicitly selected by audited category"
                ),
                "capability_limited_eligibility": {
                    "standard_source_quality_count": 43,
                    "standard_source_status": "accepted",
                    "standard_challenger_decision": "accept",
                    "standard_prover_gate_decision": "pass",
                    "manual_source_quality_overrides": sorted(
                        CAPABILITY_QUALITY_OVERRIDES
                    ),
                    "override_basis": (
                        "hard high-effort unfinished run whose structural verifier "
                        "passed problem integrity and identified a mathematical "
                        "proof-route failure"
                    ),
                    "minimum_qed_elapsed_seconds": (
                        MIN_CAPABILITY_LIMIT_ELAPSED_SECONDS
                    ),
                    "required_terminal_condition": (
                        "unfinished active QED stage with no pipeline-complete marker"
                    ),
                },
                "problem_quality_distribution": {
                    "missing_assumptions": MISSING_ASSUMPTIONS_COUNT,
                    "insufficient_foothold": INSUFFICIENT_FOOTHOLD_COUNT,
                    "ambiguous_formulation": AMBIGUOUS_FORMULATION_COUNT,
                },
            },
            "counts": {"proved": 35, "refuted": 11, "unresolved": 54},
            "entries": records,
        }
        (staging_root / "selection_manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=True) + "\n",
            encoding="utf-8",
        )
        (staging_root / "qed_outcomes.json").write_text(
            json.dumps(manifest["counts"], indent=2) + "\n", encoding="utf-8"
        )
        (staging_root / "unresolved_reasons.json").write_text(
            json.dumps(
                {
                    "qed_mathematical_capability_limit": (
                        MATHEMATICAL_CAPABILITY_LIMIT_COUNT
                    ),
                    "missing_assumptions": MISSING_ASSUMPTIONS_COUNT,
                    "insufficient_foothold": INSUFFICIENT_FOOTHOLD_COUNT,
                    "ambiguous_formulation": AMBIGUOUS_FORMULATION_COUNT,
                    "qed_protocol_or_execution_limit": 0,
                    "other": 0,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        (staging_root / "selected_problems.txt").write_text(
            "\n".join(f"{record['id']}/blind/problem.tex" for record in records)
            + "\n",
            encoding="utf-8",
        )
        (staging_root / "qed_batch_blind.txt").write_text(
            "\n".join(
                str(output_root / record["id"] / "blind" / "problem.tex")
                for record in records
            )
            + "\n",
            encoding="utf-8",
        )
        write_readme(staging_root)
        write_report(staging_root, records)
        write_unresolved_audit(staging_root, records)
        write_domain_analysis(staging_root, records)

        if output_root.exists():
            if any(output_root.iterdir()):
                shutil.rmtree(output_root)
            else:
                output_root.rmdir()
        os.replace(staging_root, output_root)
    except Exception:
        shutil.rmtree(staging_root, ignore_errors=True)
        raise


def main() -> None:
    args = parse_args()
    build(args.source_root, args.output_root, replace=args.replace)


if __name__ == "__main__":
    main()
