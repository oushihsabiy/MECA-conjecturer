from __future__ import annotations

import copy
import pathlib

import pytest

_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
from conjecturer.infrastructure.io_utils import read_json_file
from conjecturer.pipeline import agents, critic, joint_agents, runner
from end_to_end.tests.test_joint_contracts import _accepted_chain


def test_seed_portfolio_plan_replays_persisted_raw_response(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    response = {
        "seed_briefs": [
            {
                "slot": 1,
                "title": "A bounded direction",
                "source_focus": "one source gap",
                "route_type": "bottleneck_gap_driven",
                "novelty_axis": "one axis",
                "avoid_overlap_with_slots": [],
            }
        ],
        "portfolio_rationale": "The direction is distinct.",
    }
    calls: list[dict] = []

    def fake_call_llm(prompt: str, payload: dict, **kwargs: object) -> dict:
        del prompt, kwargs
        calls.append(copy.deepcopy(payload))
        return copy.deepcopy(response)

    monkeypatch.setattr(joint_agents, "call_llm", fake_call_llm)
    response_file = tmp_path / "response-attempt-01.json"
    planner = joint_agents.SeedPortfolioPlanner()
    request = {
        "requested_seed_count": 1,
        "artifact_files": {},
        "dry_run": False,
        "source_pack_file": tmp_path / "source-pack.json",
        "response_file": response_file,
    }

    first = planner.plan(**request)
    second = planner.plan(**request)

    assert first == second
    assert len(calls) == 1
    assert read_json_file(response_file) == response


def test_record_response_is_idempotent_and_rejects_conflicting_content(
    tmp_path: pathlib.Path,
) -> None:
    response_file = tmp_path / "response-attempt-01.json"
    response = {"decision": "accept"}

    joint_agents._record_response(response_file, response)
    joint_agents._record_response(response_file, response)

    with pytest.raises(RuntimeError, match="response journal conflict"):
        joint_agents._record_response(response_file, {"decision": "reject"})


def test_contract_runner_normalizes_persisted_raw_response_without_second_model_call(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    response = {
        "seed_briefs": [
            {
                "slot": 1,
                "title": "Recovered direction",
                "source_focus": "one source gap",
                "route_type": "bottleneck_gap_driven",
                "novelty_axis": "one axis",
                "avoid_overlap_with_slots": [],
            }
        ],
        "portfolio_rationale": "Recovered from the raw journal.",
    }
    calls = 0

    def fake_call_llm(*args: object, **kwargs: object) -> dict:
        nonlocal calls
        del args, kwargs
        calls += 1
        return copy.deepcopy(response)

    monkeypatch.setattr(joint_agents, "call_llm", fake_call_llm)
    planner = joint_agents.SeedPortfolioPlanner()
    attempt_file = tmp_path / "attempt" / "result.json"

    def invoke(response_file: pathlib.Path, contract_retry: dict | None) -> dict:
        return planner.plan(
            requested_seed_count=1,
            artifact_files={},
            dry_run=False,
            source_pack_file=tmp_path / "source-pack.json",
            response_file=response_file,
            contract_retry=contract_retry,
        )

    identity = {
        "role_key": "seed_portfolio_plan",
        "validation_mode": "live",
        "committed_checkpoint_id": "checkpoint-1",
        "pipeline_schema_version": "test_pipeline/v1",
        "semantic_inputs": {"requested_seed_count": 1},
    }
    original_write_normalized = runner._write_normalized_joint_attempt

    def interrupt_normalized(*args: object, **kwargs: object) -> None:
        del args, kwargs
        raise KeyboardInterrupt("after raw response")

    monkeypatch.setattr(
        runner,
        "_write_normalized_joint_attempt",
        interrupt_normalized,
    )
    with pytest.raises(KeyboardInterrupt, match="after raw response"):
        runner._run_contract_validated_call(
            attempt_file=attempt_file,
            stage="seed_portfolio_plan",
            record_id="portfolio-test",
            invoke=invoke,
            validate=lambda value: [] if value.get("seed_briefs") else ["invalid"],
            **identity,
        )
    assert calls == 1
    assert (attempt_file.parent / "response-attempt-01.json").exists()
    assert not (attempt_file.parent / "normalized-attempt-01.json").exists()

    monkeypatch.setattr(
        runner,
        "_write_normalized_joint_attempt",
        original_write_normalized,
    )
    recovered = runner._run_contract_validated_call(
        attempt_file=attempt_file,
        stage="seed_portfolio_plan",
        record_id="portfolio-test",
        invoke=invoke,
        validate=lambda value: [] if value.get("seed_briefs") else ["invalid"],
        **identity,
    )

    assert recovered["portfolio_rationale"] == "Recovered from the raw journal."
    assert calls == 1


def test_joint_mechanism_critic_replays_raw_response_after_normalization_interrupt(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed, anchor, candidate, mechanisms, _ = _accepted_chain(1)
    mechanism = mechanisms[0]
    raw_response = critic.review_joint_mechanism(
        mechanism,
        seed=seed,
        anchor=anchor,
        candidate=candidate,
        dry_run=True,
        source_pack_file=tmp_path / "source-pack.json",
        artifact_files={},
    )
    calls = 0

    def fake_call_llm(*args: object, **kwargs: object) -> dict:
        nonlocal calls
        del args, kwargs
        calls += 1
        return copy.deepcopy(raw_response)

    monkeypatch.setattr(critic, "call_llm", fake_call_llm)
    monkeypatch.setattr(critic, "decision_schema_errors", lambda *args, **kwargs: [])
    original_normalize = critic.normalize_decision

    def interrupt_normalize(*args: object, **kwargs: object) -> dict:
        del args, kwargs
        raise KeyboardInterrupt("after critic raw response")

    monkeypatch.setattr(critic, "normalize_decision", interrupt_normalize)
    response_file = tmp_path / "critic" / "response-attempt-01.json"
    request = {
        "mechanism": mechanism,
        "seed": seed,
        "anchor": anchor,
        "candidate": candidate,
        "dry_run": False,
        "source_pack_file": tmp_path / "source-pack.json",
        "artifact_files": {},
        "strict_research_audits": False,
        "response_file": response_file,
    }
    with pytest.raises(KeyboardInterrupt, match="after critic raw response"):
        critic.review_joint_mechanism(**request)
    assert calls == 1
    assert read_json_file(response_file) == raw_response

    monkeypatch.setattr(critic, "normalize_decision", original_normalize)
    recovered = critic.review_joint_mechanism(**request)

    assert isinstance(recovered, dict)
    assert calls == 1


def test_semi_open_repair_replays_raw_response_after_normalization_interrupt(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw_response = {"id": "raw-semi-open", "title": "Recovered task"}
    calls = 0
    normalization_calls = 0

    def fake_call_llm(*args: object, **kwargs: object) -> dict:
        nonlocal calls
        del args, kwargs
        calls += 1
        return copy.deepcopy(raw_response)

    def normalize(*args: object, **kwargs: object) -> dict:
        nonlocal normalization_calls
        del args, kwargs
        normalization_calls += 1
        if normalization_calls == 1:
            raise KeyboardInterrupt("after semi-open raw response")
        return {"id": "normalized-semi-open", "metadata": {}}

    monkeypatch.setattr(agents, "call_llm", fake_call_llm)
    monkeypatch.setattr(agents, "normalize_semi_open_problem", normalize)
    response_file = tmp_path / "semi-open" / "response-attempt-01.json"
    request = {
        "record": {"id": "semi-open-1"},
        "seed": {"id": "seed-1"},
        "bundle": {"id": "bundle-1"},
        "mechanisms": [],
        "target_capability_contract": {"id": "target-1"},
        "frontier_item": None,
        "artifact_files": {},
        "dry_run": False,
        "source_pack_file": tmp_path / "source-pack.json",
        "response_file": response_file,
    }
    composer = agents.SemiOpenComposer()
    with pytest.raises(KeyboardInterrupt, match="after semi-open raw response"):
        composer.repair(**request)
    assert calls == 1
    assert read_json_file(response_file) == raw_response

    recovered = composer.repair(**request)

    assert recovered["id"] == "normalized-semi-open"
    assert calls == 1
