"""Authoritative prompt and skill manifest for multi-mechanism runtime roles."""

from __future__ import annotations

import pathlib

from conjecturer.infrastructure.prompt_loader import (
    common_skill_file_paths,
    common_skills_root,
    prompt_file_path,
)

_PROMPT_PIPELINE = "single_mechanism/multi_mechanism"

_ROLE_PROMPT_FILES: dict[str, str] = {
    "raw_seed_generate": "raw_seed_generate.md",
    "raw_seed_distill": "raw_seed_distill.md",
    "seed_portfolio_plan": "seed_portfolio_plan.md",
    "raw_seed_replacement": "raw_seed_replacement.md",
    "raw_seed_repair": "raw_seed_repair.md",
    "target_capability_plan": "target_capability_plan.md",
    "target_capability_repair": "target_capability_repair.md",
    "frontier_architect": "frontier_architect.md",
    "mechanism_frontier_explorer": "mechanism_frontier_explorer.md",
    "joint_mechanism_coverage_judge": "joint_mechanism_coverage_judge.md",
    "portfolio_semantic_dedup": "portfolio_semantic_dedup.md",
    "seed_continuation_critic": "seed_continuation_critic.md",
    "sop_portfolio_coverage": "sop_portfolio_coverage.md",
    "paper_level_compose": "paper_level_compose.md",
    "paper_level_challenger": "paper_level_challenger.md",
    "final_challenger": "final_challenger.md",
    "problem_statement_normalizer": "problem_statement_normalizer.md",
    "final_handoff": "final_handoff.md",
    "final_handoff_fidelity": "final_handoff_fidelity.md",
    "mechanism_primary_generate": "mechanism_primary_generate.md",
    "mechanism_support_generate": "mechanism_support_generate.md",
    "mechanism_repair": "mechanism_repair.md",
    "coverage_plan": "coverage_plan.md",
    "coverage_architect": "coverage_architect.md",
    "coverage_repair": "coverage_repair.md",
    "semi_open_compose": "semi_open_compose.md",
    "semi_open_repair": "semi_open_repair.md",
    "critic_raw_seed": "critic_raw_seed.md",
    "critic_raw_math": "critic_raw_math.md",
    "critic_raw_research": "critic_raw_research.md",
    "critic_triage": "critic_triage.md",
    "critic_deep_attack": "critic_deep_attack.md",
    "critic_repair_contract_check": "critic_repair_contract_check.md",
    "critic_target_capability": "critic_target_capability.md",
    "critic_frontier_item": "critic_frontier_item.md",
    "critic_frontier_result": "critic_frontier_result.md",
    "critic_mechanism": "critic_mechanism.md",
    "critic_coverage": "critic_coverage.md",
    "critic_semi_open": "critic_semi_open.md",
    "prover_probe": "prover_probe.md",
    "runtime_remits": "runtime_remits.md",
    "literature_policy_validator": "literature_policy_validator.md",
}

_STANDALONE_ROLE_PROMPTS = frozenset(
    {
        "runtime_remits",
        "literature_policy_validator",
        "final_handoff",
        "final_handoff_fidelity",
    }
)
_UNIVERSAL_RETRIEVAL_SKILL = "literature_web_search.md"
_INACTIVE_SKILL_FILES = frozenset({"evidence/evidence_ledger.md"})
_RETRIEVAL_SKILL_ROLES = frozenset(
    {
        "raw_seed_generate",
        "raw_seed_distill",
        "raw_seed_replacement",
        "critic_raw_research",
    }
)

_RAW_SEED_SKILLS = (
    "raw_seed/source_gap_seed_discovery.md",
    "raw_seed/memory_aware_seed_selection.md",
    "raw_seed/seed_route_taxonomy.md",
    "raw_seed/claim_shape_contract.md",
    "raw_seed/attack_surface_failure_tests.md",
    "raw_seed/contribution_boundary.md",
)

_RAW_CRITIC_SKILLS = (
    "critic/index.md",
    "critic/raw_seed/attack_correctness.md",
    "critic/raw_seed/attack_counterexamples.md",
    "critic/raw_seed/attack_novelty_value.md",
    "critic/raw_seed/attack_readiness_for_next_stage.md",
)

_ROLE_SKILL_FILES: dict[str, tuple[str, ...]] = {
    "raw_seed_generate": _RAW_SEED_SKILLS,
    "raw_seed_distill": _RAW_SEED_SKILLS,
    "seed_portfolio_plan": (
        "raw_seed/source_gap_seed_discovery.md",
        "raw_seed/seed_route_taxonomy.md",
        "raw_seed/contribution_boundary.md",
    ),
    "raw_seed_replacement": _RAW_SEED_SKILLS,
    "raw_seed_repair": (*_RAW_SEED_SKILLS, "raw_seed/raw_seed_repair.md"),
    "target_capability_plan": (
        "multi_mechanism/evidence_ledger.md",
        "multi_mechanism/target_capability_contract.md",
    ),
    "target_capability_repair": (
        "multi_mechanism/evidence_ledger.md",
        "multi_mechanism/target_capability_contract.md",
    ),
    "frontier_architect": (
        "multi_mechanism/target_capability_audit.md",
        "multi_mechanism/target_capability_contract.md",
    ),
    "mechanism_frontier_explorer": (
        "mechanism/expert_mechanism_discovery.md",
        "multi_mechanism/joint_frontier_mechanism_discovery.md",
        "multi_mechanism/capability_interface_contract.md",
    ),
    "joint_mechanism_coverage_judge": (
        "multi_mechanism/bundle_composition.md",
        "multi_mechanism/bundle_closure_audit.md",
        "multi_mechanism/joint_chain_frontier_audit.md",
    ),
    "portfolio_semantic_dedup": (
        "critic/raw_seed/attack_correctness.md",
        "critic/raw_seed/attack_novelty_value.md",
    ),
    "seed_continuation_critic": (
        "critic/raw_seed/attack_novelty_value.md",
        "critic/raw_seed/attack_readiness_for_next_stage.md",
        "multi_mechanism/joint_frontier_mechanism_discovery.md",
    ),
    "sop_portfolio_coverage": (
        "critic/raw_seed/attack_novelty_value.md",
        "critic/raw_seed/attack_readiness_for_next_stage.md",
        "multi_mechanism/joint_chain_frontier_audit.md",
    ),
    "paper_level_compose": (
        "multi_mechanism/joint_chain_frontier_audit.md",
    ),
    "paper_level_challenger": (
        "critic/raw_seed/attack_correctness.md",
        "critic/raw_seed/attack_novelty_value.md",
        "multi_mechanism/joint_chain_frontier_audit.md",
    ),
    "final_challenger": (),
    "problem_statement_normalizer": (),
    "mechanism_primary_generate": (
        "multi_mechanism/evidence_ledger.md",
        "mechanism/expert_mechanism_discovery.md",
        "mechanism/proof_pattern_mechanism_extraction.md",
        "multi_mechanism/capability_interface_contract.md",
    ),
    "mechanism_support_generate": (
        "multi_mechanism/evidence_ledger.md",
        "mechanism/proof_mechanism.md",
        "multi_mechanism/capability_interface_contract.md",
        "multi_mechanism/targeted_support_generation.md",
    ),
    "mechanism_repair": (
        "mechanism/mechanism_repair.md",
        "multi_mechanism/capability_interface_contract.md",
        "multi_mechanism/targeted_support_generation.md",
    ),
    "coverage_plan": (
        "multi_mechanism/evidence_ledger.md",
        "multi_mechanism/bundle_composition.md",
        "multi_mechanism/bundle_closure_audit.md",
    ),
    "coverage_architect": (
        "multi_mechanism/evidence_ledger.md",
        "multi_mechanism/bundle_composition.md",
        "multi_mechanism/bundle_closure_audit.md",
    ),
    "coverage_repair": (
        "multi_mechanism/evidence_ledger.md",
        "multi_mechanism/bundle_composition.md",
        "multi_mechanism/bundle_closure_audit.md",
    ),
    "semi_open_compose": (
        "multi_mechanism/evidence_ledger.md",
        "multi_mechanism/theoremization.md",
    ),
    "semi_open_repair": (
        "multi_mechanism/evidence_ledger.md",
        "multi_mechanism/theoremization.md",
    ),
    "critic_raw_seed": _RAW_CRITIC_SKILLS,
    "critic_raw_math": (
        "critic/index.md",
        "critic/raw_seed/attack_correctness.md",
        "critic/raw_seed/attack_counterexamples.md",
    ),
    "critic_raw_research": (
        "critic/index.md",
        "critic/raw_seed/attack_novelty_value.md",
        "critic/raw_seed/attack_readiness_for_next_stage.md",
    ),
    "critic_triage": _RAW_CRITIC_SKILLS,
    "critic_deep_attack": _RAW_CRITIC_SKILLS,
    "critic_repair_contract_check": _RAW_CRITIC_SKILLS,
    "critic_target_capability": (
        "multi_mechanism/target_capability_audit.md",
        "multi_mechanism/target_capability_contract.md",
    ),
    "critic_frontier_item": (
        "multi_mechanism/target_capability_audit.md",
        "multi_mechanism/target_capability_contract.md",
    ),
    "critic_frontier_result": (
        "multi_mechanism/semi_open_audit.md",
        "multi_mechanism/theoremization.md",
    ),
    "critic_mechanism": (
        "multi_mechanism/mechanism_audit.md",
        "multi_mechanism/capability_interface_contract.md",
    ),
    "critic_coverage": (
        "multi_mechanism/bundle_closure_audit.md",
        "multi_mechanism/bundle_composition.md",
    ),
    "critic_semi_open": (
        "multi_mechanism/semi_open_audit.md",
        "multi_mechanism/theoremization.md",
    ),
    "literature_policy_validator": (
        "validation/literature_policy_validation.md",
    ),
}

_STAGE_ROLE_SKILL_FILES: dict[tuple[str, str], tuple[str, ...]] = {
    ("critic_mechanism", "joint_mechanism"): (
        "multi_mechanism/mechanism_audit.md",
        "multi_mechanism/joint_mechanism_interface.md",
    ),
}

_CRITIC_DIMENSION_SKILLS = {
    "correctness": "critic/raw_seed/attack_correctness.md",
    "counterexamples": "critic/raw_seed/attack_counterexamples.md",
    "novelty_value": "critic/raw_seed/attack_novelty_value.md",
    "readiness": "critic/raw_seed/attack_readiness_for_next_stage.md",
}

_MEMORY_PROMPT_FILES = {
    "reading_policy": "memory/reading_policy.md",
    "branch_blackboard_event": "memory/branch_blackboard_event.md",
    "critic_decision_compaction": "memory/critic_decision_compaction.md",
}

_BENCHMARK_PROMPT_FILE = "benchmark_graph_judge.md"


def load_role_prompt(role: str) -> str:
    """Load a registered role prompt under the current asset policy."""
    filename = _role_prompt_file(role)
    return prompt_file_path(_PROMPT_PIPELINE, filename).read_text(encoding="utf-8")


def role_prompt_path(role: str) -> str:
    """Return the absolute path of one registered role prompt."""
    return str(prompt_file_path(_PROMPT_PIPELINE, _role_prompt_file(role)))


def skill_paths_for(role: str, stage: str | None = None) -> list[str]:
    """Return the registered absolute skill paths for one runtime role."""
    _role_prompt_file(role)
    skill_files = _STAGE_ROLE_SKILL_FILES.get(
        (role, str(stage or "")),
        _ROLE_SKILL_FILES.get(role, ()),
    )
    return common_skill_file_paths(
        skill_files,
        include_literature_skill=role in _RETRIEVAL_SKILL_ROLES,
    )


def critic_skill_path(dimension: str) -> str:
    """Return the one raw-seed deep-attack skill selected by triage."""
    try:
        relative = _CRITIC_DIMENSION_SKILLS[dimension]
    except KeyError as exc:
        choices = ", ".join(sorted(_CRITIC_DIMENSION_SKILLS))
        raise ValueError(f"unknown raw critic dimension {dimension!r}; expected one of: {choices}") from exc
    return common_skill_file_paths(
        (relative,),
        include_literature_skill=False,
    )[0]


def memory_prompt_paths() -> dict[str, str]:
    """Return the registered memory-contract prompt paths."""
    return {
        name: str(prompt_file_path(_PROMPT_PIPELINE, relative))
        for name, relative in _MEMORY_PROMPT_FILES.items()
    }


def benchmark_prompt_path() -> str:
    """Return the required graph-benchmark judge prompt path."""
    return str(prompt_file_path(_PROMPT_PIPELINE, _BENCHMARK_PROMPT_FILE))


def validate_runtime_assets(*, include_benchmark: bool = False) -> None:
    """Fail closed on missing or unregistered current runtime assets."""
    prompt_file_path(_PROMPT_PIPELINE, "pipeline_overview.md")
    for role in _ROLE_PROMPT_FILES:
        role_prompt_path(role)
        skill_paths_for(role)
    for role, stage in _STAGE_ROLE_SKILL_FILES:
        skill_paths_for(role, stage=stage)
    memory_prompt_paths()
    if include_benchmark:
        benchmark_prompt_path()

    prompt_dir = prompt_file_path(_PROMPT_PIPELINE, "pipeline_overview.md").parent
    registered_prompts = {
        "pipeline_overview.md",
        _BENCHMARK_PROMPT_FILE,
        *_ROLE_PROMPT_FILES.values(),
        *_MEMORY_PROMPT_FILES.values(),
    }
    _reject_unregistered(
        root=prompt_dir,
        actual=_relative_markdown_files(prompt_dir),
        registered=registered_prompts,
        kind="runtime prompt",
        optional_missing=set() if include_benchmark else {_BENCHMARK_PROMPT_FILE},
    )

    registered_skills = {_UNIVERSAL_RETRIEVAL_SKILL, *_INACTIVE_SKILL_FILES} | {
        skill
        for skill_files in (
            *_ROLE_SKILL_FILES.values(),
            *_STAGE_ROLE_SKILL_FILES.values(),
        )
        for skill in skill_files
    }
    skills_root = common_skills_root()
    _reject_unregistered(
        root=skills_root,
        actual=_relative_markdown_files(skills_root),
        registered=registered_skills,
        kind="common skill",
        optional_missing=set(),
    )


def registered_roles() -> tuple[str, ...]:
    """Return the stable role names accepted by the asset API."""
    return tuple(_ROLE_PROMPT_FILES)


def _role_prompt_file(role: str) -> str:
    try:
        return _ROLE_PROMPT_FILES[role]
    except KeyError as exc:
        choices = ", ".join(_ROLE_PROMPT_FILES)
        raise ValueError(f"unknown runtime role {role!r}; expected one of: {choices}") from exc


def _relative_markdown_files(root: pathlib.Path) -> set[str]:
    return {
        path.relative_to(root).as_posix()
        for path in root.rglob("*.md")
        if path.is_file()
    }


def _reject_unregistered(
    *,
    root: pathlib.Path,
    actual: set[str],
    registered: set[str],
    kind: str,
    optional_missing: set[str],
) -> None:
    unexpected = sorted(actual - registered)
    if unexpected:
        listing = ", ".join(unexpected)
        raise RuntimeError(f"unregistered {kind} files below {root}: {listing}")

    missing = sorted(registered - actual - optional_missing)
    if missing:
        listing = ", ".join(missing)
        raise FileNotFoundError(f"registered {kind} files are missing below {root}: {listing}")
