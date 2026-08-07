"""Discoverable registry of persisted public schema versions.

The individual contract modules still export their historical constant names
for compatibility. New code and documentation can use this registry when it
needs a complete view of the persistence surface.
"""

from __future__ import annotations

from types import MappingProxyType

PUBLIC_SCHEMA_VERSIONS = MappingProxyType(
    {
        "candidate_challenge": "candidate_challenge/v7",
        "checkpoint": "multi_mechanism_checkpoint/v4",
        "checkpoint_current": "multi_mechanism_checkpoint_current/v4",
        "final_handoff": "final_prover_handoff/v5",
        "frontier_result": "frontier_result/v1",
        "handoff_bundle": "prover_handoff_bundle/v6",
        "handoff_view": "prover_handoff_view/v6",
        "joint_coverage_assessment": "joint_coverage_assessment/v3",
        "joint_mechanism": "joint_mechanism/v4",
        "joint_pipeline": "joint_research_pipeline/v8",
        "mechanism_acceptance_receipt": "mechanism_acceptance_receipt/v3",
        "paper_level_challenge": "paper_level_challenge/v1",
        "paper_level_conjecture": "paper_level_conjecture/v1",
        "research_candidate": "research_candidate/v6",
        "semi_open_problem": "semi_open_problem/v9",
        "seed_portfolio": "seed_portfolio/v2",
        "sop_bundle": "sop_bundle/v1",
        "sop_capability": "sop_capability/v1",
        "sop_coverage_assessment": "sop_coverage_assessment/v1",
        "target_anchor": "target_anchor/v1",
    }
)

# v7 runs retain their original policy when resumed; new runs always use v8.
RESUMABLE_PIPELINE_SCHEMAS = frozenset(
    {"joint_research_pipeline/v7", PUBLIC_SCHEMA_VERSIONS["joint_pipeline"]}
)
