"""Regression tests for current raw-seed, memory, and runtime assets."""

from __future__ import annotations

import pathlib

import pytest

_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
from conjecturer.infrastructure.io_utils import write_jsonl
from conjecturer.infrastructure.prompt_loader import prompt_file_path
from conjecturer.pipeline import assets, raw_seed
from conjecturer.pipeline.evidence import validate_evidence
from conjecturer.pipeline.fixtures import mock_raw_seeds
from conjecturer.pipeline.memory import (
    BranchBlackboard,
    RunMemory,
    branch_id_for_seed,
)
from conjecturer.pipeline.memory_index import write_memory_index
from conjecturer.pipeline.raw_seed import RawSeedScout
from conjecturer.pipeline.raw_seed_critic import raw_seed_contract_errors


def test_current_asset_manifest_is_complete_and_absolute() -> None:
    assets.validate_runtime_assets(include_benchmark=True)

    assert len(assets.registered_roles()) == 42
    for role in assets.registered_roles():
        assert pathlib.Path(assets.role_prompt_path(role)).is_absolute()
        role_skills = assets.skill_paths_for(role)
        assert all(pathlib.Path(path).is_absolute() for path in role_skills)
        literature_count = sum(
            pathlib.Path(path).name == "literature_web_search.md"
            for path in role_skills
        )
        assert literature_count == (
            1
            if role
            in {
                "raw_seed_generate",
                "raw_seed_distill",
                "raw_seed_replacement",
                "critic_raw_research",
            }
            else 0
        )
    assert all(
        pathlib.Path(path).is_absolute()
        for path in assets.memory_prompt_paths().values()
    )
    assert pathlib.Path(assets.benchmark_prompt_path()).is_absolute()


def test_runtime_role_prompts_exclude_pipeline_overview() -> None:
    for role in assets.registered_roles():
        prompt = assets.load_role_prompt(role)
        assert "# Joint Frontier-Mechanism Pipeline" not in prompt


def test_joint_search_roles_use_stage_specific_mathematical_skills() -> None:
    explorer = {
        pathlib.Path(path).name
        for path in assets.skill_paths_for("mechanism_frontier_explorer")
    }
    joint_critic = {
        pathlib.Path(path).name
        for path in assets.skill_paths_for(
            "critic_mechanism", stage="joint_mechanism"
        )
    }
    legacy_critic = {
        pathlib.Path(path).name
        for path in assets.skill_paths_for("critic_mechanism", stage="mechanism")
    }

    assert "joint_frontier_mechanism_discovery.md" in explorer
    assert "evidence_ledger.md" not in explorer
    assert "target_capability_contract.md" not in explorer
    assert "joint_mechanism_interface.md" in joint_critic
    assert "capability_interface_contract.md" not in joint_critic
    assert "capability_interface_contract.md" in legacy_critic
    assert "joint_mechanism_interface.md" not in legacy_critic

    for role in (
        "raw_seed_generate",
        "raw_seed_distill",
        "raw_seed_replacement",
        "raw_seed_repair",
    ):
        assert "evidence_ledger.md" not in {
            pathlib.Path(path).name for path in assets.skill_paths_for(role)
        }


def test_asset_resolution_rejects_unknown_roles_and_path_escape() -> None:
    with pytest.raises(ValueError, match="unknown runtime role"):
        assets.load_role_prompt("removed_role")
    with pytest.raises(ValueError, match="escapes"):
        prompt_file_path(
            "single_mechanism/multi_mechanism",
            "../../common/skills/literature_web_search.md",
        )


def test_asset_manifest_fails_closed_when_registered_prompt_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(assets._ROLE_PROMPT_FILES, "missing_test_role", "missing.md")

    with pytest.raises(FileNotFoundError, match="prompt file does not exist"):
        assets.validate_runtime_assets()


def test_raw_seed_scout_dry_run_generate_replace_and_repair() -> None:
    scout = RawSeedScout()
    seeds = scout.generate(
        {},
        num_seeds=2,
        memory_context=[],
        dry_run=True,
    )

    assert len(seeds) == 2
    assert all(raw_seed_contract_errors(seed) == [] for seed in seeds)
    replacement = scout.generate_replacement(
        {}, memory_context=[], dry_run=True, attempt=2
    )
    repaired = scout.repair(
        replacement,
        repair_contract={
            "decision": "repair",
            "repair_instructions": ["sharpen the boundary"],
            "blocking_dimensions": ["novelty_value"],
            "strongest_objection": "the source delta is provisional",
        },
        source_pack={},
        memory_context=[],
        dry_run=True,
    )

    assert replacement["id"] == "seed-mock-memory-aware-2"
    assert "raw_seed" in repaired["metadata"]["_multi_agent_repaired_stages"]
    assert repaired["metadata"]["multi_agent_repair_notes"]
    assert raw_seed_contract_errors(repaired) == []


def test_raw_seed_normalization_does_not_fabricate_evidence_or_claims() -> None:
    normalized = raw_seed.normalize_seed({}, 0)

    assert normalized["raw_conjecture"] == ""
    assert "evidence_ledger" not in normalized
    assert raw_seed_contract_errors(normalized)

    unsupported = mock_raw_seeds()[1]
    unsupported["evidence_ledger"][0]["supports_fields"] = []
    failures = validate_evidence(unsupported)
    assert {failure["problem"] for failure in failures} == {"unsupported_field"}


def test_live_raw_seed_roles_require_file_references(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scout = RawSeedScout()
    with pytest.raises(ValueError, match="source_pack_path"):
        scout.generate_one(seed_index=0, source_pack={}, dry_run=False)

    with pytest.raises(ValueError, match="record_file and repair_contract_file"):
        scout.repair(
            mock_raw_seeds()[1],
            repair_contract=["repair"],
            source_pack={},
            memory_context=[],
            dry_run=False,
            source_pack_path="/tmp/source-pack.json",
        )


def test_live_raw_seed_payload_contains_paths_not_artifact_bodies(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict = {}

    def fake_call(prompt: str, payload: dict, system_prompt: str, **kwargs) -> dict:
        captured.update(payload)
        assert "secret_body" not in prompt
        assert system_prompt
        return mock_raw_seeds()[1]

    monkeypatch.setattr(raw_seed, "call_llm", fake_call)
    source_pack = (tmp_path / "source-pack.json").resolve()
    memory = (tmp_path / "memory.jsonl").resolve()
    generated = RawSeedScout().generate_one(
        seed_index=0,
        source_pack={"secret_body": "must not be embedded"},
        dry_run=False,
        source_pack_path=source_pack,
        memory_files={"run_memory": memory},
    )

    assert generated["id"]
    assert captured["source_pack_file"] == str(source_pack)
    assert captured["memory_files"] == {"run_memory": str(memory)}
    assert all(pathlib.Path(path).is_absolute() for path in captured["skill_reference_files"])
    assert "source_pack" not in captured
    assert "memory_context" not in captured
    assert "secret_body" not in repr(captured)


def test_memory_and_blackboard_feed_current_typed_index(tmp_path: pathlib.Path) -> None:
    paths = {
        "raw_seeds": tmp_path / "raw_seeds.jsonl",
        "repaired_raw": tmp_path / "repaired_raw_seeds.jsonl",
        "memory": tmp_path / "work" / "memory.jsonl",
        "branch_blackboard": tmp_path / "work" / "branch_blackboard",
        "critic_decisions": tmp_path / "work" / "critic_decisions.jsonl",
        "memory_index": tmp_path / "work" / "memory_index.jsonl",
    }
    seed = mock_raw_seeds()[1]
    write_jsonl(paths["raw_seeds"], [seed])
    branch_id = branch_id_for_seed(seed)
    memory = RunMemory(paths["memory"], max_records=10)
    memory.add(
        kind="critic_decision",
        stage="raw_seed",
        source_record_id=seed["id"],
        content={"branch_id": branch_id, "decision": "repair"},
        reason="source delta needs pressure",
    )
    blackboard = BranchBlackboard(paths["branch_blackboard"])
    blackboard.add_event(
        branch_id,
        stage="raw_seed",
        actor="Pipeline Critic",
        event_type="critic_decision",
        record_id=seed["id"],
        summary="repair before promotion",
        payload_compact={"decision": "repair"},
    )

    index = write_memory_index(paths)
    channels = {item["channel"] for item in index}
    assert "raw_seed_artifact" in channels
    assert "critic_decision" in channels
    assert all(item["root_seed_id"] == seed["id"] for item in index)
    assert paths["memory_index"].is_file()
    assert memory.compact(stage="raw_seed")[0]["reason"] == "source delta needs pressure"
