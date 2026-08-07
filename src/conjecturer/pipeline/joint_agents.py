"""Runtime roles for joint frontier and mechanism search."""

from __future__ import annotations

import copy
import pathlib
from typing import Any

from conjecturer.infrastructure.llm import call_llm
from conjecturer.pipeline.assets import (
    load_role_prompt,
    memory_prompt_paths,
    skill_paths_for,
)
from conjecturer.pipeline.joint_contracts import (
    normalize_candidate_challenge,
    normalize_joint_capability,
    normalize_joint_coverage_assessment,
    normalize_joint_mechanism,
    normalize_research_candidate,
)
from conjecturer.pipeline.portfolio import (
    normalize_continuation_decision,
    normalize_dedup_decision,
    semi_open_problem_fingerprint,
)
from conjecturer.pipeline.problem_statement_repair import (
    normalize_statement_repair_response,
)
from conjecturer.pipeline.response_journal import (
    record_response as _record_response,
)
from conjecturer.pipeline.response_journal import (
    recorded_response as _recorded_response,
)
from conjecturer.pipeline.sop_portfolio import (
    dry_run_paper_payload,
    normalize_paper_level_challenge,
    normalize_paper_level_conjecture,
    normalize_sop_coverage_assessment,
)

_ROLE_ARTIFACT_KEYS: dict[str, frozenset[str]] = {
    "seed_portfolio_plan": frozenset(),
    "mechanism_frontier_explorer": frozenset(
        {
            "raw_seeds",
            "target_anchors",
            "research_candidates",
            "joint_mechanisms",
            "joint_coverage_assessments",
            "candidate_challenges",
            "critic_decisions",
            "semi_open_problem_tasks",
            "seed_portfolios",
            "mechanism_catalog",
            "portfolio_dedup_decisions",
            "seed_continuation_decisions",
        }
    ),
    "joint_mechanism_coverage_judge": frozenset(
        {
            "target_anchors",
            "research_candidates",
            "joint_mechanisms",
        }
    ),
    "final_challenger": frozenset(
        {
            "raw_seeds",
            "target_anchors",
            "research_candidates",
        }
    ),
    "problem_statement_normalizer": frozenset(
        {
            "target_anchors",
            "research_candidates",
        }
    ),
    "portfolio_semantic_dedup": frozenset(
        {
            "semi_open_problem_tasks",
            "research_candidates",
            "seed_portfolios",
        }
    ),
    "seed_continuation_critic": frozenset(
        {
            "raw_seeds",
            "target_anchors",
            "research_candidates",
            "semi_open_problem_tasks",
            "seed_portfolios",
            "mechanism_catalog",
        }
    ),
    "sop_portfolio_coverage": frozenset(
        {
            "raw_seeds",
            "target_anchors",
            "research_candidates",
            "semi_open_problem_tasks",
            "sop_capabilities",
            "sop_coverage_assessments",
            "seed_portfolios",
        }
    ),
    "paper_level_compose": frozenset(
        {
            "raw_seeds",
            "target_anchors",
            "semi_open_problem_tasks",
            "sop_capabilities",
            "sop_coverage_assessments",
            "sop_bundles",
        }
    ),
    "paper_level_challenger": frozenset(
        {
            "raw_seeds",
            "target_anchors",
            "semi_open_problem_tasks",
            "sop_capabilities",
            "sop_coverage_assessments",
            "sop_bundles",
            "paper_level_conjectures",
        }
    ),
}

_ROLES_WITH_MEMORY_REFERENCES = frozenset({"mechanism_frontier_explorer"})


class SeedPortfolioPlanner:
    """Assign mathematically distinct source/route briefs before scouting."""

    name = "Seed Portfolio Planner"

    def plan(
        self,
        *,
        requested_seed_count: int,
        artifact_files: dict[str, Any],
        dry_run: bool,
        source_pack_file: str | pathlib.Path,
        response_file: str | pathlib.Path | None = None,
        contract_retry: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        count = max(1, int(requested_seed_count))
        if dry_run:
            route_types = (
                "limitation_driven",
                "bottleneck_gap_driven",
                "assumption_transfer_driven",
                "complexity_gap_driven",
                "geometry_mismatch_driven",
                "failure_case_driven",
            )
            raw = {
                "seed_briefs": [
                    {
                        "slot": slot,
                        "title": f"Deterministic portfolio direction {slot}",
                        "source_focus": f"source-gap-slot-{slot}",
                        "route_type": route_types[(slot - 1) % len(route_types)],
                        "novelty_axis": f"independent-axis-{slot}",
                        "avoid_overlap_with_slots": list(range(1, slot)),
                    }
                    for slot in range(1, count + 1)
                ],
                "portfolio_rationale": "Dry-run briefs are deterministically distinct.",
            }
        else:
            role = "seed_portfolio_plan"
            payload = {
                "stage": "seed_portfolio_plan",
                "requested_seed_count": count,
                **_reference_payload(
                    role,
                    source_pack_file=source_pack_file,
                    artifact_files=artifact_files,
                    memory_files=None,
                ),
            }
            recorded = _recorded_response(response_file)
            raw = (
                recorded
                if recorded is not None
                else call_llm(
                    load_role_prompt(role),
                    _with_contract_retry(payload, contract_retry),
                    system_prompt=(
                        "You plan a diverse mathematical raw-seed portfolio. "
                        "Return valid JSON only."
                    ),
                    role_key=role,
                )
            )
        raw = raw if isinstance(raw, dict) else {}
        _record_response(response_file, raw)
        briefs_by_slot = {
            int(item.get("slot", 0) or 0): item
            for item in raw.get("seed_briefs", [])
            if isinstance(item, dict)
        }
        briefs: list[dict[str, Any]] = []
        for slot in range(1, count + 1):
            item = briefs_by_slot.get(slot, {})
            briefs.append(
                {
                    "slot": slot,
                    "title": str(item.get("title", "")).strip(),
                    "source_focus": str(item.get("source_focus", "")).strip(),
                    "route_type": str(item.get("route_type", "")).strip(),
                    "novelty_axis": str(item.get("novelty_axis", "")).strip(),
                    "avoid_overlap_with_slots": [
                        int(value)
                        for value in item.get("avoid_overlap_with_slots", [])
                        if str(value).isdigit() and int(value) != slot
                    ],
                }
            )
        return {
            "seed_briefs": briefs,
            "portfolio_rationale": str(raw.get("portfolio_rationale", "")).strip(),
        }


class PortfolioSemanticDeduplicator:
    """Cluster globally equivalent SOPs once after each wave."""

    name = "Portfolio Semantic Deduplicator"

    def deduplicate(
        self,
        tasks: list[dict[str, Any]],
        *,
        new_task_ids: list[str],
        wave: int,
        artifact_files: dict[str, Any],
        dry_run: bool,
        source_pack_file: str | pathlib.Path,
        response_file: str | pathlib.Path | None = None,
        contract_retry: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        new_ids = [str(item) for item in new_task_ids if str(item)]
        if dry_run:
            by_fingerprint: dict[str, list[str]] = {}
            for task in tasks:
                if task.get("status") != "accepted":
                    continue
                by_fingerprint.setdefault(
                    semi_open_problem_fingerprint(task), []
                ).append(str(task.get("id", "")))
            clusters = []
            for ids in by_fingerprint.values():
                duplicates = [item for item in ids[1:] if item in set(new_ids)]
                if duplicates:
                    clusters.append(
                        {
                            "representative_id": ids[0],
                            "duplicate_ids": duplicates,
                            "relation": "equivalent",
                            "mathematical_comparison": (
                                "The deterministic normalized problem fingerprints agree."
                            ),
                        }
                    )
            raw = {
                "duplicate_clusters": clusters,
                "strongest_objection": "No additional dry-run duplicate was found.",
            }
        else:
            role = "portfolio_semantic_dedup"
            payload = {
                "stage": "portfolio_semantic_dedup",
                "wave": max(1, int(wave)),
                "new_task_ids": new_ids,
                **_reference_payload(
                    role,
                    source_pack_file=source_pack_file,
                    artifact_files=artifact_files,
                    memory_files=None,
                ),
            }
            recorded = _recorded_response(response_file)
            raw = (
                recorded
                if recorded is not None
                else call_llm(
                    load_role_prompt(role),
                    _with_contract_retry(payload, contract_retry),
                    system_prompt=(
                        "You compare mathematical problem statements for equivalence. "
                        "Return valid JSON only."
                    ),
                    role_key=role,
                )
            )
        _record_response(response_file, raw)
        return normalize_dedup_decision(raw, wave=wave, new_task_ids=new_ids)


class SeedContinuationCritic:
    """Independently review one seed-level exhaustion claim."""

    name = "Seed Continuation Critic"

    def review(
        self,
        seed: dict[str, Any],
        anchor: dict[str, Any],
        portfolio: dict[str, Any],
        candidate: dict[str, Any],
        *,
        artifact_files: dict[str, Any],
        dry_run: bool,
        source_pack_file: str | pathlib.Path,
        response_file: str | pathlib.Path | None = None,
        contract_retry: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if dry_run:
            raw = {
                "decision": "exhausted",
                "residual_direction": "",
                "reviewed_sop_ids": list(portfolio.get("accepted_sop_ids", [])),
                "reviewed_mechanism_core_ids": list(
                    portfolio.get("mechanism_core_ids", [])
                ),
                "strongest_objection": (
                    "Dry-run accepts the explicit exhaustion fixture."
                ),
            }
        else:
            role = "seed_continuation_critic"
            payload = {
                "stage": "seed_continuation_review",
                "raw_seed_id": str(seed.get("id", "")),
                "target_anchor_id": str(anchor.get("id", "")),
                "portfolio_id": str(portfolio.get("id", "")),
                "portfolio_state_hash": str(portfolio.get("state_hash", "")),
                "candidate_id": str(candidate.get("id", "")),
                "candidate_revision_hash": str(
                    candidate.get("candidate_revision_hash", "")
                ),
                **_reference_payload(
                    role,
                    source_pack_file=source_pack_file,
                    artifact_files=artifact_files,
                    memory_files=None,
                ),
            }
            recorded = _recorded_response(response_file)
            raw = (
                recorded
                if recorded is not None
                else call_llm(
                    load_role_prompt(role),
                    _with_contract_retry(payload, contract_retry),
                    system_prompt=(
                        "You independently audit whether one mathematical seed is exhausted. "
                        "Return valid JSON only."
                    ),
                    role_key=role,
                )
            )
        _record_response(response_file, raw)
        return normalize_continuation_decision(
            raw,
            seed=seed,
            portfolio=portfolio,
            candidate=candidate,
        )


class SopPortfolioCoverageArchitect:
    """Judge whether established SOP outputs cover one raw-seed program."""

    name = "SOP Portfolio Coverage Architect"

    def assess(
        self,
        seed: dict[str, Any],
        anchor: dict[str, Any],
        portfolio: dict[str, Any],
        capability_records: list[dict[str, Any]],
        *,
        artifact_files: dict[str, Any],
        dry_run: bool,
        source_pack_file: str | pathlib.Path,
        response_file: str | pathlib.Path | None = None,
        contract_retry: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if dry_run:
            generation = int(portfolio.get("generation", 0) or 0)
            raw = {
                "decision": "needs_sop",
                "decision_reason": (
                    "The deterministic portfolio remains open until a configured "
                    "SOP budget stops generation."
                ),
                "covered_raw_seed_aspects": [
                    str(item.get("id", "")) for item in capability_records
                ],
                "remaining_gaps": [f"dry-run residual direction {generation + 1}"],
                "selected_sop_capability_ids": [],
                "main_sop_capability_id": "",
                "sop_roles": {},
                "composition_order": [],
                "next_frontier_brief": {
                    "gap_id": f"dry-run-gap-{generation + 1}",
                    "gap_statement": (
                        "Propose one distinct bounded frontier not covered by the "
                        "established SOP outputs."
                    ),
                    "relationship_to_existing_sops": (
                        "Extend the same raw seed without duplicating an accepted SOP."
                    ),
                    "success_condition": (
                        "Produce one additional established SOP capability."
                    ),
                },
                "strongest_objection": "Dry-run does not establish semantic coverage.",
            }
        else:
            role = "sop_portfolio_coverage"
            payload = {
                "stage": "sop_portfolio_coverage",
                "raw_seed_id": str(seed.get("id", "")),
                "target_anchor_id": str(anchor.get("id", "")),
                "seed_portfolio_id": str(portfolio.get("id", "")),
                "seed_portfolio_state_hash": str(portfolio.get("state_hash", "")),
                "sop_capability_ids": [
                    str(item.get("id", "")) for item in capability_records
                ],
                **_reference_payload(
                    role,
                    source_pack_file=source_pack_file,
                    artifact_files=artifact_files,
                    memory_files=None,
                ),
            }
            recorded = _recorded_response(response_file)
            raw = (
                recorded
                if recorded is not None
                else call_llm(
                    load_role_prompt(role),
                    _with_contract_retry(payload, contract_retry),
                    system_prompt=(
                        "You audit established SOP coverage of one raw-seed research "
                        "program. Return valid JSON only."
                    ),
                    role_key=role,
                )
            )
        raw = raw if isinstance(raw, dict) else {}
        _record_response(response_file, raw)
        return normalize_sop_coverage_assessment(
            raw,
            seed=seed,
            anchor=anchor,
            capability_records=capability_records,
        )


class PaperLevelComposer:
    """Compose one frozen established-SOP bundle into a central conjecture."""

    name = "Paper-Level Composer"

    def compose(
        self,
        seed: dict[str, Any],
        anchor: dict[str, Any],
        bundle: dict[str, Any],
        capability_records: list[dict[str, Any]],
        *,
        artifact_files: dict[str, Any],
        dry_run: bool,
        source_pack_file: str | pathlib.Path,
        response_file: str | pathlib.Path | None = None,
        contract_retry: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if dry_run:
            raw = dry_run_paper_payload(
                seed=seed,
                bundle=bundle,
                capabilities=capability_records,
            )
        else:
            role = "paper_level_compose"
            payload = {
                "stage": "paper_level_compose",
                "raw_seed_id": str(seed.get("id", "")),
                "target_anchor_id": str(anchor.get("id", "")),
                "sop_bundle_id": str(bundle.get("id", "")),
                "sop_bundle_hash": str(bundle.get("bundle_hash", "")),
                **_reference_payload(
                    role,
                    source_pack_file=source_pack_file,
                    artifact_files=artifact_files,
                    memory_files=None,
                ),
            }
            recorded = _recorded_response(response_file)
            raw = (
                recorded
                if recorded is not None
                else call_llm(
                    load_role_prompt(role),
                    _with_contract_retry(payload, contract_retry),
                    system_prompt=(
                        "You compose established SOP results into one paper-level "
                        "mathematical conjecture. Return valid JSON only."
                    ),
                    role_key=role,
                )
            )
        raw = raw if isinstance(raw, dict) else {}
        _record_response(response_file, raw)
        return normalize_paper_level_conjecture(
            raw,
            seed=seed,
            anchor=anchor,
            bundle=bundle,
        )


class PaperLevelChallenger:
    """Independently gate paper-level SOP composition."""

    name = "Paper-Level Challenger"

    def review(
        self,
        paper: dict[str, Any],
        bundle: dict[str, Any],
        *,
        artifact_files: dict[str, Any],
        dry_run: bool,
        source_pack_file: str | pathlib.Path,
        response_file: str | pathlib.Path | None = None,
        contract_retry: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if dry_run:
            raw = {
                "decision": "accept",
                "coherence_audit": "The deterministic components share one raw seed.",
                "coverage_audit": (
                    "Coverage status and residual directions are stated explicitly."
                ),
                "lineage_audit": "Every component is bound by the frozen SOP bundle.",
                "novelty_value_audit": (
                    "The paper-level statement preserves the raw seed's minimal delta."
                ),
                "strongest_objection": "Dry-run does not verify the mathematics.",
            }
        else:
            role = "paper_level_challenger"
            payload = {
                "stage": "paper_level_challenge",
                "paper_level_conjecture_id": str(paper.get("id", "")),
                "paper_level_conjecture_hash": str(
                    paper.get("paper_conjecture_hash", "")
                ),
                "sop_bundle_id": str(bundle.get("id", "")),
                "sop_bundle_hash": str(bundle.get("bundle_hash", "")),
                **_reference_payload(
                    role,
                    source_pack_file=source_pack_file,
                    artifact_files=artifact_files,
                    memory_files=None,
                ),
            }
            recorded = _recorded_response(response_file)
            raw = (
                recorded
                if recorded is not None
                else call_llm(
                    load_role_prompt(role),
                    _with_contract_retry(payload, contract_retry),
                    system_prompt=(
                        "You independently audit a paper-level mathematical conjecture. "
                        "Return valid JSON only."
                    ),
                    role_key=role,
                )
            )
        raw = raw if isinstance(raw, dict) else {}
        _record_response(response_file, raw)
        return normalize_paper_level_challenge(raw, paper=paper, bundle=bundle)


class MechanismFrontierExplorer:
    name = "Mechanism-Frontier Explorer"

    def explore(
        self,
        seed: dict[str, Any],
        anchor: dict[str, Any],
        *,
        candidate_id: str,
        candidate_index: int,
        round_number: int,
        previous: dict[str, Any] | None,
        parent_candidate_ids: list[str] | None,
        split_count: int,
        final_repairs: int,
        mechanism_attempt: int = 1,
        artifact_files: dict[str, Any],
        dry_run: bool,
        source_pack_file: str | pathlib.Path,
        max_mechanisms_per_candidate: int = 3,
        required_action: str = "",
        coverage_assessment: dict[str, Any] | None = None,
        portfolio: dict[str, Any] | None = None,
        required_sop_capability_ids: list[str] | None = None,
        sop_coverage_assessment: dict[str, Any] | None = None,
        memory_files: dict[str, Any] | None = None,
        response_file: str | pathlib.Path | None = None,
        contract_retry: dict[str, Any] | None = None,
        pipeline_schema_version: str = "joint_research_pipeline/v8",
    ) -> dict[str, Any]:
        if dry_run:
            raw_result = _dry_run_transition(
                seed,
                anchor=anchor,
                candidate_index=max(1, int(candidate_index)),
                round_number=max(1, int(round_number)),
                previous=previous,
                max_mechanisms_per_candidate=max_mechanisms_per_candidate,
                required_action=required_action,
                coverage_assessment=coverage_assessment,
                portfolio_generation=int((portfolio or {}).get("generation", 0) or 0),
            )
        else:
            role = "mechanism_frontier_explorer"
            payload = {
                "stage": "joint_frontier_mechanism",
                "pipeline_schema_version": str(pipeline_schema_version),
                "raw_seed_id": str(seed.get("id", "")),
                "target_anchor_id": str(anchor.get("id", "")),
                "candidate_id": str(candidate_id),
                "candidate_index": max(1, int(candidate_index)),
                "round": max(1, int(round_number)),
                "max_mechanisms_per_candidate": max(
                    1, min(3, int(max_mechanisms_per_candidate))
                ),
                "required_action": str(required_action),
                "previous_candidate_revision_hash": str(
                    (previous or {}).get("candidate_revision_hash", "")
                ),
                "coverage_assessment_id": str(
                    (coverage_assessment or {}).get("id", "")
                ),
                "coverage_assessment_hash": str(
                    (coverage_assessment or {}).get("assessment_hash", "")
                ),
                "seed_portfolio_id": str((portfolio or {}).get("id", "")),
                "seed_portfolio_state_hash": str(
                    (portfolio or {}).get("state_hash", "")
                ),
                "portfolio_generation": int(
                    (portfolio or {}).get("generation", 0) or 0
                ),
                "established_sop_capability_ids": [
                    str(item) for item in (required_sop_capability_ids or [])
                ],
                "sop_coverage_assessment_id": str(
                    (sop_coverage_assessment or {}).get("id", "")
                ),
                "sop_coverage_assessment_hash": str(
                    (sop_coverage_assessment or {}).get("assessment_hash", "")
                ),
                **_reference_payload(
                    role,
                    source_pack_file=source_pack_file,
                    artifact_files=artifact_files,
                    memory_files=memory_files,
                ),
            }
            recorded = _recorded_response(response_file)
            result = (
                recorded
                if recorded is not None
                else call_llm(
                    load_role_prompt(role),
                    _with_contract_retry(payload, contract_retry),
                    system_prompt=(
                        "You jointly evolve one mathematical mechanism and its research "
                        "frontier. Return valid JSON only."
                    ),
                    role_key=role,
                )
            )
            raw_result = dict(result) if isinstance(result, dict) else {}
        _record_response(response_file, raw_result)
        candidate_value = raw_result.get("candidate")
        raw = (
            dict(candidate_value)
            if isinstance(candidate_value, dict)
            else dict(raw_result)
        )
        raw_metadata = (
            dict(raw.get("metadata", {}))
            if isinstance(raw.get("metadata"), dict)
            else {}
        )
        raw_metadata.pop("required_sop_capability_ids", None)
        raw_metadata.pop("frontier_refutation_probe", None)
        raw_metadata.pop("pending_refutation_followup", None)
        raw_metadata.pop("pending_counterexample_risk_refresh", None)
        raw["metadata"] = raw_metadata
        split_candidates = [
            dict(item)
            for item in raw_result.get("split_candidates", [])
            if isinstance(item, dict)
        ]
        previous_set = _candidate_mechanism_set(previous)
        mechanism_ids = [str(item) for item in previous_set.get("mechanism_ids", [])]
        accepted_ids = [
            str(item) for item in previous_set.get("accepted_mechanism_ids", [])
        ]
        rejected_ids = [
            str(item) for item in previous_set.get("rejected_mechanism_ids", [])
        ]
        action = str((raw.get("search_control") or {}).get("action", ""))
        proposal_raw = raw_result.get("mechanism_proposal")
        proposal: dict[str, Any] | None = None
        pending_id = ""
        if action in {"propose_mechanism", "add_mechanism"}:
            chain_position = len(accepted_ids) + 1
            pending_id = (
                f"joint-mechanism::{candidate_id}::slot-{chain_position}::"
                f"attempt-{max(1, int(mechanism_attempt))}"
            )
            mechanism_ids = list(dict.fromkeys([*mechanism_ids, pending_id]))
        candidate = normalize_research_candidate(
            raw,
            seed=seed,
            anchor=anchor,
            candidate_id=candidate_id,
            round_number=round_number,
            previous=previous,
            parent_candidate_ids=parent_candidate_ids,
            split_count=split_count,
            final_repairs=final_repairs,
            mechanism_ids=mechanism_ids,
            accepted_mechanism_ids=accepted_ids,
            rejected_mechanism_ids=rejected_ids,
            pending_mechanism_id=pending_id,
        )
        if pending_id:
            responds_to_coverage = (
                action in {"propose_mechanism", "add_mechanism"}
                and coverage_assessment is not None
            )
            normalized_proposal_raw = (
                dict(proposal_raw) if isinstance(proposal_raw, dict) else {}
            )
            reuse_core_id = str(
                normalized_proposal_raw.pop("reuse_core_id", "")
            ).strip()
            reuse_mode = str(
                normalized_proposal_raw.pop("reuse_mode", "")
            ).strip().lower()
            if reuse_core_id:
                reuse_metadata = (
                    dict(normalized_proposal_raw.get("metadata", {}))
                    if isinstance(normalized_proposal_raw.get("metadata"), dict)
                    else {}
                )
                reuse_metadata["reuse_core_reference"] = {
                    "id": reuse_core_id,
                    "mode": reuse_mode if reuse_mode in {"exact", "adapt"} else "adapt",
                    "catalog_snapshot_hash": str(
                        (portfolio or {}).get("catalog_snapshot_hash", "")
                    ),
                }
                normalized_proposal_raw["metadata"] = reuse_metadata
            if responds_to_coverage:
                coverage_response = (
                    normalized_proposal_raw.pop("coverage_response", {})
                    if isinstance(
                        normalized_proposal_raw.get("coverage_response"), dict
                    )
                    else {}
                )
                proposal_metadata = (
                    dict(normalized_proposal_raw.get("metadata", {}))
                    if isinstance(normalized_proposal_raw.get("metadata"), dict)
                    else {}
                )
                coverage_request_rationale = str(
                    coverage_response.get("response_rationale")
                    or coverage_response.get("deviation_rationale")
                )
                proposal_metadata.update(
                    {
                        "responds_to_coverage_assessment_id": str(
                            coverage_assessment.get("id", "")
                        ),
                        "responds_to_coverage_assessment_hash": str(
                            coverage_assessment.get("assessment_hash", "")
                        ),
                        "coverage_request_rationale": str(
                            coverage_request_rationale
                        ),
                        "coverage_response": {
                            "assessment_id": str(
                                coverage_assessment.get("id", "")
                            ),
                            "assessment_hash": str(
                                coverage_assessment.get("assessment_hash", "")
                            ),
                            "suggested_kind": str(
                                coverage_response.get("suggested_kind", "")
                            ),
                            "response_rationale": str(
                                coverage_response.get("response_rationale", "")
                            ),
                            "deviation_rationale": str(
                                coverage_response.get("deviation_rationale", "")
                            ),
                        },
                    }
                )
                normalized_proposal_raw["metadata"] = proposal_metadata
            proposal = normalize_joint_mechanism(
                normalized_proposal_raw,
                seed=seed,
                anchor=anchor,
                candidate=candidate,
                mechanism_id=pending_id,
                chain_position=len(accepted_ids) + 1,
                depends_on_mechanism_ids=None,
                # The stored role enum is a compatibility placeholder. Coverage chooses
                # the authoritative primary/support assignment after review.
                role="primary",
                coverage_assessment=(
                    coverage_assessment if responds_to_coverage else None
                ),
            )
        return {
            "candidate": candidate,
            "joint_mechanism": proposal,
            "split_candidates": split_candidates,
        }

    def repair_mechanism(
        self,
        mechanism: dict[str, Any],
        *,
        seed: dict[str, Any],
        anchor: dict[str, Any],
        candidate: dict[str, Any],
        artifact_files: dict[str, Any],
        dry_run: bool,
        source_pack_file: str | pathlib.Path,
        memory_files: dict[str, Any] | None = None,
        response_file: str | pathlib.Path | None = None,
        contract_retry: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if dry_run:
            raw = {
                field: copy.deepcopy(mechanism.get(field))
                for field in (
                    "title",
                    "proof_object",
                    "key_move",
                    "first_nonroutine_step",
                    "derived_steps",
                    "support_boundary",
                    "equations",
                    "interface",
                    "validation_checks",
                )
            }
            raw_result = {"mechanism": copy.deepcopy(raw)}
        else:
            role = "mechanism_frontier_explorer"
            payload = {
                "stage": "joint_mechanism_repair",
                "candidate_id": str(candidate.get("id", "")),
                "mechanism_id": str(mechanism.get("id", "")),
                "mechanism_revision_hash": str(
                    mechanism.get("joint_mechanism_revision_hash", "")
                ),
                **_reference_payload(
                    role,
                    source_pack_file=source_pack_file,
                    artifact_files=artifact_files,
                    memory_files=memory_files,
                ),
            }
            recorded = _recorded_response(response_file)
            result = (
                recorded
                if recorded is not None
                else call_llm(
                    load_role_prompt(role),
                    _with_contract_retry(payload, contract_retry),
                    system_prompt=(
                        "Repair one Critic-reviewed joint mechanism without changing its "
                        "frontier or dependencies. Return valid JSON only."
                    ),
                    role_key=role,
                )
            )
            raw_result = dict(result) if isinstance(result, dict) else {}
            raw_value = raw_result.get("mechanism")
            raw = dict(raw_value) if isinstance(raw_value, dict) else dict(result or {})
        _record_response(response_file, raw_result)
        raw["metadata"] = copy.deepcopy(mechanism.get("metadata", {}))
        return normalize_joint_mechanism(
            raw,
            seed=seed,
            anchor=anchor,
            candidate=candidate,
            mechanism_id=str(mechanism.get("id", "")),
            chain_position=int(
                mechanism.get("proposal_index", mechanism.get("chain_position", 1)) or 1
            ),
            depends_on_mechanism_ids=[
                str(item) for item in mechanism.get("depends_on_mechanism_ids", [])
            ],
            dependency_bindings=[
                dict(item)
                for item in mechanism.get("dependency_bindings", [])
                if isinstance(item, dict)
            ],
            role=str(mechanism.get("role", "") or "primary"),
            coverage_assessment=(
                mechanism.get("coverage_assessment_reference")
                if isinstance(
                    mechanism.get("coverage_assessment_reference"), dict
                )
                else None
            ),
            previous=mechanism,
        )


class JointMechanismCoverageJudge:
    """Assess accepted mechanism interfaces without proposing a mechanism."""

    name = "Joint Mechanism Coverage Judge"

    def judge(
        self,
        seed: dict[str, Any],
        anchor: dict[str, Any],
        candidate: dict[str, Any],
        mechanisms: list[dict[str, Any]],
        *,
        attempt: int,
        artifact_files: dict[str, Any],
        dry_run: bool,
        source_pack_file: str | pathlib.Path,
        memory_files: dict[str, Any] | None = None,
        response_file: str | pathlib.Path | None = None,
        contract_retry: dict[str, Any] | None = None,
        pipeline_schema_version: str = "joint_research_pipeline/v8",
    ) -> dict[str, Any]:
        if dry_run:
            raw = _dry_run_coverage_assessment(candidate, mechanisms)
        else:
            role = "joint_mechanism_coverage_judge"
            mechanism_hashes = {
                str(item.get("id", "")): str(
                    item.get("joint_mechanism_revision_hash", "")
                )
                for item in mechanisms
                if isinstance(item, dict) and item.get("id")
            }
            payload = {
                "stage": "joint_mechanism_coverage",
                "pipeline_schema_version": str(pipeline_schema_version),
                "raw_seed_id": str(seed.get("id", "")),
                "target_anchor_id": str(anchor.get("id", "")),
                "candidate_id": str(candidate.get("id", "")),
                "candidate_revision_hash": str(
                    candidate.get("candidate_revision_hash", "")
                ),
                "accepted_mechanism_ids": list(
                    _candidate_mechanism_set(candidate).get(
                        "accepted_mechanism_ids", []
                    )
                ),
                "mechanism_revision_hashes": mechanism_hashes,
                "attempt": max(1, int(attempt)),
                **_reference_payload(
                    role,
                    source_pack_file=source_pack_file,
                    artifact_files=artifact_files,
                    memory_files=memory_files,
                ),
            }
            recorded = _recorded_response(response_file)
            raw = (
                recorded
                if recorded is not None
                else call_llm(
                    load_role_prompt(role),
                    _with_contract_retry(payload, contract_retry),
                    system_prompt=(
                        "You judge whether accepted mechanism interfaces cover one "
                        "candidate frontier. Do not propose or rewrite a mechanism. "
                        "Return valid JSON only."
                    ),
                    role_key=role,
                )
            )
        _record_response(response_file, raw)
        return normalize_joint_coverage_assessment(
            raw,
            candidate=candidate,
            mechanisms=mechanisms,
            attempt=attempt,
            seed=seed,
            anchor=anchor,
        )


class ProblemStatementNormalizer:
    """Repair only prover-facing definition and logical-duality defects."""

    name = "Problem Statement Normalizer"

    def repair(
        self,
        candidate: dict[str, Any],
        *,
        repair_request_file: str | pathlib.Path,
        artifact_files: dict[str, Any],
        dry_run: bool,
        response_file: str | pathlib.Path | None = None,
        contract_retry: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if dry_run:
            raw = {
                "decision": "reject",
                "defect_classes": [],
                "repaired_frontier_fields": {},
                "preservation_audit": {},
                "repair_summary": "",
                "rejection_reason": (
                    "Dry-run probes do not authorize a live statement repair."
                ),
            }
        else:
            role = "problem_statement_normalizer"
            artifact_keys = _ROLE_ARTIFACT_KEYS[role]
            payload = {
                "stage": "probe_statement_repair",
                "candidate_id": str(candidate.get("id", "")),
                "candidate_revision_hash": str(
                    candidate.get("candidate_revision_hash", "")
                ),
                "repair_request_file": _absolute(repair_request_file),
                "artifact_files": {
                    str(key): _absolute(value)
                    for key, value in artifact_files.items()
                    if value and key in artifact_keys
                },
                "skill_reference_files": skill_paths_for(role),
                "memory_files": {},
                "memory_prompt_files": {},
            }
            recorded = _recorded_response(response_file)
            raw = (
                recorded
                if recorded is not None
                else call_llm(
                    load_role_prompt(role),
                    _with_contract_retry(payload, contract_retry),
                    system_prompt=(
                        "You are a bounded mathematical problem-statement normalizer. "
                        "Return valid JSON only."
                    ),
                    role_key=role,
                )
            )
        raw = raw if isinstance(raw, dict) else {}
        _record_response(response_file, raw)
        return normalize_statement_repair_response(raw)


class FinalChallenger:
    name = "Final Challenger"

    def challenge(
        self,
        candidate: dict[str, Any],
        *,
        attempt: int,
        artifact_files: dict[str, Any],
        dry_run: bool,
        source_pack_file: str | pathlib.Path,
        memory_files: dict[str, Any] | None = None,
        response_file: str | pathlib.Path | None = None,
        contract_retry: dict[str, Any] | None = None,
        pipeline_schema_version: str = "joint_research_pipeline/v8",
    ) -> dict[str, Any]:
        if dry_run:
            raw = {
                "decision": "accept",
                "statement_audit": {
                    "outcome": "pass",
                    "definition_closure_check": "Dry-run definitions are explicit.",
                    "assumption_check": "Dry-run assumptions match the target anchor.",
                    "target_duality_check": "Dry-run targets share one scope and are dual.",
                },
                "counterexample_audit": {
                    "outcome": "pass",
                    "tested_instance": "Dry-run boundary-adjacent fixture.",
                    "assumption_check": "All dry-run assumptions were checked.",
                    "calculation": "The fixture target observable has the required sign.",
                    "failure_target": "none",
                },
                "value_audit": {
                    "outcome": "pass",
                    "closest_result_delta": "The fixture preserves its declared source delta.",
                    "proof_value": "A proof resolves the fixture frontier.",
                    "refutation_value": "A refutation identifies the fixture obstruction.",
                    "partial_progress_value": "A partial certificate narrows the fixture gap.",
                },
                "difficulty_audit": {
                    "outcome": "pass",
                    "bottleneck": "The fixture has one named nonroutine bottleneck.",
                    "boundedness_check": "The fixture is finite and candidate-local.",
                    "progress_certificate": "Verify the first nonroutine inequality.",
                },
                "strongest_objection": (
                    "The dry-run fixture does not establish a live mathematical result."
                ),
                "repair_instructions": [],
                "split_rationale": "",
                "resolution_kind": "none",
                "resolution_summary": "",
            }
        else:
            role = "final_challenger"
            payload = {
                "stage": "candidate_challenge",
                "pipeline_schema_version": str(pipeline_schema_version),
                "candidate_id": str(candidate.get("id", "")),
                "candidate_revision_hash": str(
                    candidate.get("candidate_revision_hash", "")
                ),
                "attempt": max(1, int(attempt)),
                **_reference_payload(
                    role,
                    source_pack_file=source_pack_file,
                    artifact_files=artifact_files,
                    memory_files=None,
                ),
            }
            recorded = _recorded_response(response_file)
            raw = (
                recorded
                if recorded is not None
                else call_llm(
                    load_role_prompt(role),
                    _with_contract_retry(payload, contract_retry),
                    system_prompt=(
                        "You are the independent final challenger for one joint mathematical "
                        "research candidate. Return valid JSON only."
                    ),
                    role_key=role,
                )
            )
        _record_response(response_file, raw)
        challenge = normalize_candidate_challenge(
            raw,
            candidate=candidate,
            attempt=attempt,
            validation_mode="dry_run" if dry_run else "live",
        )
        return challenge


def _dry_run_transition(
    seed: dict[str, Any],
    *,
    anchor: dict[str, Any],
    candidate_index: int,
    round_number: int,
    previous: dict[str, Any] | None,
    max_mechanisms_per_candidate: int,
    required_action: str = "",
    coverage_assessment: dict[str, Any] | None = None,
    portfolio_generation: int = 0,
) -> dict[str, Any]:
    if previous:
        candidate_raw = {
            "frontier": copy.deepcopy(previous.get("frontier", {})),
            "validation_checks": copy.deepcopy(
                previous.get("validation_checks", {})
            ),
        }
        base = _dry_run_candidate_seed(
            seed,
            anchor=anchor,
            candidate_index=candidate_index,
        )
    else:
        base = _dry_run_candidate_seed(
            seed,
            anchor=anchor,
            candidate_index=candidate_index,
        )
        candidate_raw = {
            "frontier": copy.deepcopy(base.get("frontier", {})),
            "validation_checks": copy.deepcopy(base.get("validation_checks", {})),
        }
        generation = max(1, int(portfolio_generation or 1))
        if generation > 1:
            frontier = candidate_raw["frontier"]
            frontier["title"] = f"{frontier.get('title', '')} - generation {generation}"
            frontier["statement"] = (
                f"{frontier.get('statement', '')} [portfolio generation {generation}]"
            )
            frontier["scope"] = (
                f"{frontier.get('scope', '')} Portfolio regime {generation}."
            )
            frontier["positive_target"]["statement"] += (
                f" [portfolio regime {generation}]"
            )
            frontier["refutation_target"]["statement"] += (
                f" [portfolio regime {generation}]"
            )
    accepted_count = len(
        _candidate_mechanism_set(previous).get("accepted_mechanism_ids", [])
    )
    coverage_decision = str((coverage_assessment or {}).get("decision", ""))
    action = (
        "reject"
        if candidate_index > 1 and not previous
        else "propose_mechanism"
        if accepted_count == 0
        else "add_mechanism"
        if coverage_decision == "insufficient_support"
        else "emit"
        if coverage_decision == "substantive_partial"
        else "harden_frontier"
        if coverage_decision == "full_coverage"
        else "emit"
        if accepted_count >= max(1, min(3, int(max_mechanisms_per_candidate)))
        else "add_mechanism"
        if accepted_count == 1
        else "emit"
    )
    if required_action:
        action = str(required_action)
    if action in {"revise_frontier", "harden_frontier"}:
        candidate_raw["frontier"]["scope"] = (
            str(candidate_raw["frontier"].get("scope", ""))
            + (
                " The target is strengthened beyond the supported regime."
                if action == "harden_frontier"
                else " The closest-result boundary is excluded explicitly."
            )
        ).strip()
    candidate_raw["search_control"] = {
        "counterexample_risk": "low",
        "counterexample_risk_reason": (
            "The dry-run fixture found no focused reason to spend an independent "
            "refutation call on this frontier."
        ),
        "action": action,
        "action_reason": (
            "A second dry-run frontier is deliberately rejected as dominated."
            if action == "reject"
            else "The reviewed mechanism gives substantive support while the core remains open."
            if action == "emit"
            else "Propose the first mechanism under the provisional frontier."
            if action == "propose_mechanism"
            else "Add one dependent mechanism after the first acceptance receipt."
        ),
        "semantic_delta": (
            [
                "Strengthen the target beyond the supported regime."
                if action == "harden_frontier"
                else "Exclude the closest-result boundary explicitly."
            ]
            if action in {"revise_frontier", "harden_frontier"}
            else []
        ),
        "next_experiment": "Repeat the raw seed's declared toy and failure checks.",
    }
    result: dict[str, Any] = {
        "candidate": candidate_raw,
        "split_candidates": [],
    }
    if action == "split":
        children: list[dict[str, Any]] = []
        for label in ("interior", "boundary"):
            child = copy.deepcopy(candidate_raw)
            child["frontier"]["scope"] = (
                f"{child['frontier'].get('scope', '')} Restricted to the {label} regime."
            )
            child["frontier"]["positive_target"]["statement"] += (
                f" [{label} regime]"
            )
            child["frontier"]["refutation_target"]["statement"] += (
                f" [{label} regime]"
            )
            child["search_control"] = {
                "counterexample_risk": "low",
                "counterexample_risk_reason": (
                    f"The dry-run {label} child has no focused refutation risk."
                ),
                "action": "awaiting_explorer",
                "action_reason": f"Continue the {label} child frontier.",
                "semantic_delta": [],
                "next_experiment": f"Test the {label} regime.",
            }
            children.append(child)
        result["split_candidates"] = children
    if action in {"propose_mechanism", "add_mechanism"}:
        proposal = copy.deepcopy(base.get("mechanism", {}))
        proposal["title"] = (
            f"Initial bounded mechanism for {seed.get('title', seed.get('id', 'seed'))}"
            if action == "propose_mechanism"
            else f"Dependent closure mechanism for {seed.get('title', seed.get('id', 'seed'))}"
        )
        if action == "add_mechanism" and coverage_assessment:
            brief = (
                coverage_assessment.get("next_support_brief")
                if isinstance(
                    coverage_assessment.get("next_support_brief"), dict
                )
                else {}
            )
            gap = normalize_joint_capability(
                {
                    "id": str(brief.get("gap_id", "")),
                    "statement": str(brief.get("gap_statement", "")),
                    "kind": "mechanism_output",
                }
            )
            capability_catalog = _assessment_capability_catalog(
                coverage_assessment
            )
            recommended_ids = [
                str(item)
                for item in brief.get("recommended_input_capability_ids", [])
                if str(item)
            ]
            required_inputs = [
                copy.deepcopy(capability_catalog[item_id])
                for item_id in recommended_ids
                if item_id in capability_catalog
            ]
            suggested_kind = str(
                brief.get("suggested_kind") or "dependent_extension"
            )
            proposal["title"] = str(
                f"{suggested_kind.replace('_', ' ').title()} for "
                f"{gap.get('id', 'coverage gap')}"
            )
            proposal["proof_object"] = str(
                gap.get("statement")
                or brief.get("success_condition")
                or "coverage output"
            )
            proposal["key_move"] = str(
                brief.get("success_condition")
                or "Derive a capability that closes the assessed gap."
            )
            proposal["first_nonroutine_step"] = (
                "Verify the first nonroutine implication from the requested inputs "
                "to the exact missing capability."
            )
            proposal["support_boundary"] = {
                "supported_claim": str(gap.get("statement", "")),
                "excluded_core_ids": [
                    str(item.get("id", ""))
                    for item in candidate_raw["frontier"].get("unresolved_cores", [])
                ],
                "noncoverage_statement": (
                    "This ingredient does not discharge the candidate's open cores."
                ),
                "correctness_scope": str(candidate_raw["frontier"].get("scope", "")),
            }
            proposal["derived_steps"][0]["id"] = "coverage_response_step"
            proposal["interface"] = {
                "requires": required_inputs,
                "provides": [gap] if gap else [],
            }
            proposal["coverage_response"] = {
                "suggested_kind": suggested_kind,
                "response_rationale": str(
                    brief.get("success_condition")
                    or "The proposed move establishes the diagnosed supporting ingredient."
                ),
                "deviation_rationale": "",
            }
        elif action == "add_mechanism":
            proposal["proof_object"] = "a dependent bounded supporting certificate"
            proposal["key_move"] = (
                "Consume the first accepted output to establish a stronger intermediate bound."
            )
            proposal["first_nonroutine_step"] = (
                "Verify that the accepted intermediate capability supplies the exact input "
                "needed by the final projection."
            )
            proposal["support_boundary"] = {
                "supported_claim": "The supporting certificates are compatible.",
                "excluded_core_ids": [
                    str(item.get("id", ""))
                    for item in candidate_raw["frontier"].get("unresolved_cores", [])
                ],
                "noncoverage_statement": "The positive target remains unresolved.",
                "correctness_scope": str(candidate_raw["frontier"].get("scope", "")),
            }
            proposal["derived_steps"][0]["id"] = "dependent_projection_step"
            proposal["interface"] = {
                "requires": [],
                "provides": [{
                    "id": "final_projection_output",
                    "statement": "The bounded supporting certificates are compatible.",
                    "kind": "mechanism_output",
                }],
            }
        else:
            proposal["interface"] = {
                "requires": _anchor_capabilities(anchor),
                "provides": [{
                    "id": "intermediate_certificate",
                    "statement": proposal["proof_object"],
                    "kind": "mechanism_output",
                }],
            }
            proposal["support_boundary"] = {
                "supported_claim": proposal["proof_object"],
                "excluded_core_ids": [
                    str(item.get("id", ""))
                    for item in candidate_raw["frontier"].get("unresolved_cores", [])
                ],
                "noncoverage_statement": "The certificate supports but does not prove the target.",
                "correctness_scope": str(candidate_raw["frontier"].get("scope", "")),
            }
        proposal["validation_checks"] = copy.deepcopy(
            base.get("validation_checks", {})
        )
        result["mechanism_proposal"] = proposal
    return result


def _dry_run_coverage_assessment(
    candidate: dict[str, Any], mechanisms: list[dict[str, Any]]
) -> dict[str, Any]:
    state = _candidate_mechanism_set(candidate)
    accepted_ids = [str(item) for item in state.get("accepted_mechanism_ids", [])]
    by_id = {
        str(item.get("id", "")): item
        for item in mechanisms
        if isinstance(item, dict) and item.get("id")
    }
    selected_ids = [item_id for item_id in accepted_ids if item_id in by_id]
    composition_steps = [
        {
            "mechanism_id": item_id,
            "composition_claim": (
                "Apply the reviewed mechanism to its exact declared inputs and expose "
                "its single candidate output."
            ),
        }
        for item_id in selected_ids
    ]
    frontier = candidate.get("frontier", {})
    unresolved_cores = copy.deepcopy(frontier.get("unresolved_cores", []))
    decision = "substantive_partial" if selected_ids else "insufficient_support"
    primary_id = selected_ids[-1] if selected_ids else ""
    available_inputs = _anchor_capabilities_from_mechanisms(
        [by_id[item_id] for item_id in selected_ids]
    )
    available_input_ids = [str(item.get("id", "")) for item in available_inputs]
    return {
        "decision": decision,
        "decision_reason": (
            "The selected mechanism establishes a nontrivial intermediate while the core remains open."
            if selected_ids
            else "No reviewed mechanism yet gives substantive support."
        ),
        "strongest_objection": (
            "The candidate still requires a correct supporting intermediate."
            if not selected_ids
            else "The named mathematical core is intentionally unresolved."
        ),
        "primary_mechanism_id": primary_id,
        "selected_mechanism_ids": selected_ids,
        "composition_steps": composition_steps,
        "next_support_brief": (
            {
                "gap_id": "supporting_intermediate",
                "gap_statement": "Establish one nontrivial candidate-relevant intermediate.",
                "suggested_kind": "independent_ingredient",
                "available_input_capability_ids": available_input_ids,
                "recommended_input_capability_ids": available_input_ids,
                "success_condition": "Derive a useful intermediate without proving an open core.",
                "nonredundancy_requirement": "The result must materially reduce the candidate's proof search.",
            }
            if not selected_ids
            else {}
        ),
        "unresolved_cores": unresolved_cores,
        "support_assessment": {
            "outcome": "substantive_partial" if selected_ids else "insufficient",
            "supported_path": (
                " -> ".join(selected_ids) if selected_ids else "No support path yet."
            ),
            "substantive_contribution": (
                "A reviewed intermediate constrains the open target."
                if selected_ids
                else "No accepted contribution."
            ),
            "nonredundancy_check": (
                "Removing the selected mechanism removes the intermediate certificate."
                if selected_ids
                else "No mechanism is available to test."
            ),
        },
        "frontier_audit": {
            "outcome": "stable",
            "reason": "The bounded frontier and its mathematical core remain stable.",
            "semantic_delta": [],
        },
        "split_rationale": "",
        "resolution_kind": "none",
        "resolution_summary": "",
        "semantic_reduction_audit": {
            "outcome": decision,
            "checked_mechanism_ids": selected_ids,
            "checked_dependency_bindings": [
                copy.deepcopy(binding)
                for item_id in selected_ids
                for binding in by_id[item_id].get("dependency_bindings", [])
                if isinstance(binding, dict)
            ],
            "target_path": " -> ".join(
                [*selected_ids, str(frontier.get("positive_target", {}).get("id", ""))]
            ),
            "hidden_moves": [
                str(item.get("statement", "")) for item in unresolved_cores
            ],
        },
    }


def _candidate_mechanism_set(candidate: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(candidate, dict):
        return {}
    mechanism_set = candidate.get("mechanism_set")
    if isinstance(mechanism_set, dict):
        return mechanism_set
    legacy = candidate.get("mechanism_chain")
    return legacy if isinstance(legacy, dict) else {}


def _anchor_capabilities(anchor: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        normalize_joint_capability(
            {
                "id": str(item.get("id", "")),
                "statement": str(item.get("statement", "")),
                "kind": "anchor_assumption",
            },
            default_kind="anchor_assumption",
        )
        for item in anchor.get("assumption_boundary", [])
        if isinstance(item, dict) and item.get("id") and item.get("statement")
    ]


def _anchor_capabilities_from_mechanisms(
    mechanisms: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    capabilities: dict[str, dict[str, Any]] = {}
    for mechanism in mechanisms:
        interface = (
            mechanism.get("interface")
            if isinstance(mechanism.get("interface"), dict)
            else {}
        )
        for capability in interface.get("requires", []):
            if not isinstance(capability, dict) or capability.get("kind") != "anchor_assumption":
                continue
            signature = str(capability.get("signature_hash", ""))
            if signature:
                capabilities[signature] = copy.deepcopy(capability)
    return list(capabilities.values())


def _assessment_capability_catalog(
    assessment: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    capabilities: dict[str, dict[str, Any]] = {}
    for field in ("required_capabilities", "covered_capabilities"):
        for capability in assessment.get(field, []):
            if isinstance(capability, dict) and capability.get("id"):
                capabilities[str(capability["id"])] = capability
    for step in assessment.get("composition_steps", []):
        if not isinstance(step, dict):
            continue
        for field in ("consumes", "produces"):
            for capability in step.get(field, []):
                if isinstance(capability, dict) and capability.get("id"):
                    capabilities[str(capability["id"])] = capability
    return capabilities


def _dry_run_candidate_seed(
    seed: dict[str, Any], *, anchor: dict[str, Any], candidate_index: int
) -> dict[str, Any]:
    seed_id = str(seed.get("id", "seed"))
    source_boundary = (
        seed.get("source_boundary")
        if isinstance(seed.get("source_boundary"), dict)
        else {}
    )
    readiness = (
        seed.get("readiness") if isinstance(seed.get("readiness"), dict) else {}
    )
    claim_shape = (
        readiness.get("claim_shape")
        if isinstance(readiness.get("claim_shape"), dict)
        else {}
    )
    attack = (
        readiness.get("attack_surface")
        if isinstance(readiness.get("attack_surface"), dict)
        else {}
    )
    title = str(seed.get("title") or seed_id).strip()
    raw_conjecture = str(
        seed.get("raw_conjecture") or claim_shape.get("assumption_to_conclusion") or title
    ).strip()
    research_object = str(
        claim_shape.get("central_object") or title
    ).strip()
    controlled_quantity = str(
        claim_shape.get("controlled_quantity") or raw_conjecture
    ).strip()
    bottleneck = str(
        attack.get("bottleneck") or source_boundary.get("unsolved_reason") or raw_conjecture
    ).strip()
    toy_case = str(
        attack.get("toy_case") or f"a minimal instance of {research_object}"
    ).strip()
    failure_tests = [
        str(item).strip()
        for item in attack.get("failure_tests", [])
        if str(item).strip()
    ]
    minimal_delta = str(
        source_boundary.get("minimal_delta") or raw_conjecture
    ).strip()
    suffix = "bounded certificate" if candidate_index == 1 else "dominated alternate route"
    return {
        "frontier": {
            "title": f"{seed.get('title', seed_id)}: {suffix}",
            "statement": f"Determine the bounded prove-or-refute content of: {raw_conjecture}",
            "scope": f"The declared research object {research_object}, restricted to {toy_case}.",
            "base_assumption_ids": [
                str(item.get("id", ""))
                for item in anchor.get("assumption_boundary", [])
                if isinstance(item, dict) and str(item.get("id", "")).strip()
            ],
            "scope_constraints": [
                {
                    "id": "declared_toy_scope",
                    "statement": f"The first task is restricted to {toy_case}.",
                    "rationale": (
                        "A bounded instance exposes the first nonroutine step without "
                        "claiming the unrestricted research program."
                    ),
                }
            ],
            "formal_context": {},
            "positive_target": {
                "id": "positive_bounded_target",
                "statement": f"Establish the in-scope claim: {raw_conjecture}",
                "verification_conditions": [
                    f"Derive the claimed control of {controlled_quantity} on {toy_case}."
                ],
            },
            "refutation_target": {
                "id": "refute_bounded_target",
                "statement": (
                    f"Exhibit an in-scope instance of {research_object} for which the "
                    "positive bounded target fails."
                ),
                "verification_conditions": [
                    "Check every declared premise and calculate the target failure explicitly."
                ],
            },
            "unresolved_cores": [
                {
                    "id": "bounded_mathematical_core",
                    "statement": bottleneck,
                    "obstruction_class": "structural_bridge",
                    "why_nonformal": (
                        "Resolving this implication requires a new mathematical estimate, "
                        "not a change of notation or interface."
                    ),
                    "boundedness": f"Only the declared instance {toy_case} is in scope.",
                    "smallest_progress_certificate": (
                        "Prove one nontrivial special case of the certificate implication."
                    ),
                    "coupling_rationale": (
                        "This is the single residual mathematical obstruction in the fixture."
                    ),
                }
            ],
            "value_if_proved": (
                f"A proof supplies a reusable certificate for {controlled_quantity}."
            ),
            "value_if_refuted": (
                f"A witness isolates the missing condition in this source delta: {minimal_delta}"
            ),
        },
        "mechanism": {
            "proof_object": f"a checkable certificate controlling {controlled_quantity}",
            "key_move": f"Construct a local certificate that directly attacks: {bottleneck}",
            "first_nonroutine_step": f"Resolve the certificate implication on {toy_case}.",
            "derived_steps": [
                {
                    "id": "bounded_certificate_step",
                    "statement": f"The candidate certificate controls {controlled_quantity}.",
                    "status": "conjectural",
                    "basis": "declared_toy_check",
                }
            ],
            "support_boundary": {
                "supported_claim": f"A local certificate controls {controlled_quantity} in a special case.",
                "excluded_core_ids": ["bounded_mathematical_core"],
                "noncoverage_statement": (
                    "The fixture mechanism does not prove the full certificate implication."
                ),
                "correctness_scope": f"The declared bounded instance {toy_case}.",
            },
            "equations": [
                f"candidate_certificate(inputs) implies control_of({controlled_quantity})"
            ],
        },
        "validation_checks": {
            "toy_checks": [
                {
                    "id": "declared_toy_check",
                    "setup": toy_case,
                    "calculation": f"Evaluate the candidate certificate for {controlled_quantity}.",
                    "outcome": "The deterministic fixture leaves the named bottleneck open.",
                }
            ],
            "counterexample_checks": [
                {
                    "id": "declared_counterexample_check",
                    "setup": failure_tests[0] if failure_tests else toy_case,
                    "assumption_check": "Check every anchor-authorized premise before testing failure.",
                    "outcome": "No fixture counterexample is asserted.",
                }
            ],
            "failed_attempts": [
                {
                    "id": "closest_result_restatement",
                    "approach": "Restate the closest known result without the declared delta.",
                    "failure": f"It would erase the source delta: {minimal_delta}",
                    "lesson": "The mechanism must expose a nonroutine candidate-specific step.",
                }
            ],
        },
    }


def _reference_payload(
    role: str,
    *,
    source_pack_file: str | pathlib.Path,
    artifact_files: dict[str, Any],
    memory_files: dict[str, Any] | None,
) -> dict[str, Any]:
    artifact_keys = _ROLE_ARTIFACT_KEYS.get(role, frozenset(artifact_files))
    normalized_memory = {
        str(key): _absolute(value)
        for key, value in (memory_files or {}).items()
        if value and role in _ROLES_WITH_MEMORY_REFERENCES
    }
    return {
        "source_pack_file": _absolute(source_pack_file),
        "artifact_files": {
            str(key): _absolute(value)
            for key, value in artifact_files.items()
            if value and key in artifact_keys
        },
        "skill_reference_files": skill_paths_for(role),
        "memory_files": normalized_memory,
        "memory_prompt_files": memory_prompt_paths() if normalized_memory else {},
    }


def _with_contract_retry(
    payload: dict[str, Any], contract_retry: dict[str, Any] | None
) -> dict[str, Any]:
    if not contract_retry:
        return payload
    return {**payload, "contract_retry": copy.deepcopy(contract_retry)}


def _absolute(value: Any) -> str:
    return str(pathlib.Path(str(value)).resolve())


__all__ = [
    "FinalChallenger",
    "JointMechanismCoverageJudge",
    "MechanismFrontierExplorer",
    "PaperLevelChallenger",
    "PaperLevelComposer",
    "PortfolioSemanticDeduplicator",
    "ProblemStatementNormalizer",
    "SeedContinuationCritic",
    "SeedPortfolioPlanner",
    "SopPortfolioCoverageArchitect",
]
