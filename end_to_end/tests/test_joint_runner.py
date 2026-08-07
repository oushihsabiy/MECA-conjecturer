"""End-to-end regressions for the joint frontier-mechanism scheduler."""

from __future__ import annotations

import copy
import json
import pathlib

import pytest

_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
from conjecturer.pipeline import critic, joint_agents, runner
from conjecturer.pipeline.contracts import canonical_hash, canonical_runtime_hash
from conjecturer.pipeline.joint_contracts import (
    bind_candidate_coverage_assessment,
    emit_eligibility_errors,
    mechanism_acceptance_receipt_envelope_errors,
    joint_coverage_assessment_errors,
    normalize_candidate_challenge,
    normalize_joint_capability,
    normalize_joint_coverage_assessment,
    normalize_research_candidate,
    refresh_research_candidate_hash,
    research_candidate_errors,
)
from conjecturer.pipeline.joint_projection import (
    JOINT_PROJECTION_VERSION,
    JointProjectionError,
)
from end_to_end.tests.test_joint_contracts import _accepted_chain, _challenge_payload


def _promote_raw(seed: dict, **kwargs: object) -> dict:
    del kwargs
    return {
        "decision": "promote",
        "stage": "raw_seed",
        "decision_reason": "test fixture seed is already reviewed",
    }


def _args(tmp_path: pathlib.Path, *extra: str) -> object:
    source = tmp_path / "source"
    source.mkdir(exist_ok=True)
    args = runner.parse_args(
        [
            "--dry-run",
            "--quiet",
            "--disable-memory",
            "--retrieval-mode",
            "pack_only",
            "--request-delay",
            "0",
            "--num-seeds",
            "1",
            "--initial-candidates",
            "1",
            "--max-sops-per-seed",
            "1",
            "--max-sops-total",
            "1",
            "--source",
            str(source),
            "--output-dir",
            str(tmp_path / "output"),
            *extra,
        ]
    )
    args._portfolio_single_wave = True
    return args


def _read(path: pathlib.Path) -> list[dict]:
    return runner.read_jsonl(path)


def _attempt_identity_kwargs(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "role_key": "test_role",
        "validation_mode": "live",
        "committed_checkpoint_id": "checkpoint-1",
        "pipeline_schema_version": "test_pipeline/v1",
        "semantic_inputs": {"input": "stable"},
    }
    values.update(overrides)
    return values


def test_joint_coverage_classifies_exact_target_as_full_coverage() -> None:
    seed = {
        "id": "seed-1",
        "title": "Seed",
        "readiness": {
            "claim_shape": {
                "central_object": "object",
                "controlled_quantity": "quantity",
                "assumptions": [{"id": "A1", "statement": "Assume A1."}],
            }
        },
        "source_boundary": {"minimal_delta": "delta"},
    }
    anchor = {
        "id": "anchor::seed-1",
        "anchor_hash": "anchor-hash",
        "assumption_boundary": [{"id": "A1", "statement": "Assume A1."}],
    }
    candidate = normalize_research_candidate(
        {
            "frontier": {
                "title": "Target",
                "statement": "Study the target.",
                "scope": "Fixed scope.",
                "base_assumption_ids": ["A1"],
                "positive_target": {
                    "id": "prove_target",
                    "statement": "Prove P.",
                },
                "refutation_target": {
                    "id": "refute_target",
                    "statement": "Refute P.",
                },
                "formal_context": {},
                "value_if_proved": "value",
                "value_if_refuted": "value",
            },
            "evidence": {
                "source_refs": [],
                "toy_checks": [],
                "counterexample_checks": [],
                "failed_attempts": [],
            },
            "search_control": {
                "counterexample_risk": "low",
                "counterexample_risk_reason": (
                    "The fixture has no focused counterexample route requiring a probe."
                ),
                "action": "awaiting_coverage_review",
                "action_reason": "assess coverage",
            },
        },
        seed=seed,
        anchor=anchor,
        candidate_id="candidate::seed-1::generation-0001::root-1",
        round_number=1,
        mechanism_ids=["mechanism-1"],
        accepted_mechanism_ids=["mechanism-1"],
        primary_mechanism_id="mechanism-1",
    )
    provided = normalize_joint_capability(
        {
            "id": "prove_target",
            "statement": "Prove P.",
            "kind": "mechanism_output",
            "mathematical_type": "exact_restricted_minimax_theorem",
            "domain": "terminal fiber",
        }
    )
    mechanism = {
        "id": "mechanism-1",
        "status": "accepted",
        "joint_mechanism_revision_hash": "m" * 64,
        "interface": {
            "base_assumption_ids": ["A1"],
            "requires": [],
            "provides": [provided],
        },
        "dependency_bindings": [],
        "depends_on_mechanism_ids": [],
    }

    assessment = normalize_joint_coverage_assessment(
        {
            "decision": "full_coverage",
            "decision_reason": "same target statement is already provided",
            "strongest_objection": "no remaining capability gap",
            "primary_mechanism_id": "mechanism-1",
            "selected_mechanism_ids": ["mechanism-1"],
            "composition_steps": [
                {
                    "mechanism_id": "mechanism-1",
                    "composition_claim": "Use the accepted target theorem.",
                }
            ],
            "unresolved_cores": [],
            "support_assessment": {
                "outcome": "complete",
                "supported_path": "mechanism-1 provides prove_target",
                "substantive_contribution": "The mechanism closes the target.",
                "nonredundancy_check": "Removing mechanism-1 removes the target.",
            },
            "frontier_audit": {
                "outcome": "stable",
                "reason": "frontier unchanged",
            },
            "semantic_reduction_audit": {
                "outcome": "full_coverage",
                "checked_mechanism_ids": ["mechanism-1"],
                "checked_dependency_bindings": [],
                "target_path": "mechanism-1 provides prove_target",
                "hidden_moves": [],
            },
        },
        candidate=candidate,
        mechanisms=[mechanism],
        attempt=1,
    )

    assert assessment["missing_capabilities"] == []
    assert joint_coverage_assessment_errors(
        assessment, candidate=candidate, mechanisms=[mechanism]
    ) == []


def test_joint_coverage_can_request_support_for_a_hidden_move() -> None:
    seed, anchor, candidate, mechanisms, _ = _accepted_chain(1)
    mechanism = mechanisms[0]
    assessment = normalize_joint_coverage_assessment(
        {
            "decision": "insufficient_support",
            "decision_reason": "The declared output hides one unproved lemma.",
            "strongest_objection": "The semantic derivation is incomplete.",
            "primary_mechanism_id": mechanism["id"],
            "selected_mechanism_ids": [mechanism["id"]],
            "composition_steps": [{"mechanism_id": mechanism["id"], "composition_claim": "Replay the claimed derivation."}],
            "next_support_brief": {
                "gap_id": "hidden_lemma",
                "gap_statement": "Prove the hidden compactness lemma.",
                "suggested_kind": "independent_ingredient",
                "available_input_capability_ids": [],
                "recommended_input_capability_ids": [],
                "success_condition": "Supply a complete route to the target.",
                "nonredundancy_requirement": "Do not repeat the overclaimed route.",
            },
            "unresolved_cores": copy.deepcopy(
                candidate["frontier"]["unresolved_cores"]
            ),
            "support_assessment": {
                "outcome": "insufficient",
                "supported_path": "The current route hides a lemma.",
                "substantive_contribution": "The current output is not yet usable support.",
                "nonredundancy_check": "A separate lemma would add information.",
            },
            "frontier_audit": {"outcome": "stable", "reason": "Target unchanged."},
            "semantic_reduction_audit": {
                "outcome": "insufficient_support",
                "checked_mechanism_ids": [mechanism["id"]],
                "checked_dependency_bindings": [],
                "target_path": "The claimed final step depends on hidden_lemma.",
                "hidden_moves": ["hidden_lemma"],
            },
        },
        candidate=candidate,
        mechanisms=mechanisms,
        attempt=1,
        seed=seed,
        anchor=anchor,
    )
    assert [item["id"] for item in assessment["missing_capabilities"]] == [
        "positive"
    ]
    assert not joint_coverage_assessment_errors(
        assessment, candidate=candidate, mechanisms=mechanisms
    )


def test_routine_signature_projection_is_full_coverage_not_adapter_work() -> None:
    seed, anchor, candidate, mechanisms, _ = _accepted_chain(1)
    mechanism = copy.deepcopy(mechanisms[0])
    mechanism["interface"]["provides"] = [
        normalize_joint_capability(
            {
                "id": "expanded_target",
                "statement": "The definition-expanded form of the target.",
                "kind": "mechanism_output",
            }
        )
    ]
    _rehash_joint_mechanism(mechanism)
    assessment = normalize_joint_coverage_assessment(
        {
            "decision": "full_coverage",
            "decision_reason": "Only definition expansion separates output and target.",
            "strongest_objection": "Notation differs but the claim does not.",
            "primary_mechanism_id": mechanism["id"],
            "selected_mechanism_ids": [mechanism["id"]],
            "composition_steps": [{"mechanism_id": mechanism["id"], "composition_claim": "Expand the definition."}],
            "unresolved_cores": [],
            "support_assessment": {
                "outcome": "complete",
                "supported_path": "Routine definition expansion reaches the target.",
                "substantive_contribution": "The mechanism supplies the nonroutine input.",
                "nonredundancy_check": "Without the output the target is unavailable.",
            },
            "frontier_audit": {"outcome": "stable", "reason": "Target unchanged."},
            "semantic_reduction_audit": {
                "outcome": "full_coverage",
                "checked_mechanism_ids": [mechanism["id"]],
                "checked_dependency_bindings": [],
                "target_path": "expanded_target is definitionally equal to the target.",
                "hidden_moves": [],
            },
        },
        candidate=candidate,
        mechanisms=[mechanism],
        attempt=1,
        seed=seed,
        anchor=anchor,
    )
    assert assessment["missing_capabilities"]
    assert not joint_coverage_assessment_errors(
        assessment, candidate=candidate, mechanisms=[mechanism]
    )
    assessment["status"] = "current"
    bound = bind_candidate_coverage_assessment(candidate, assessment)
    assert any(
        "substantively partial" in error
        for error in emit_eligibility_errors(
            bound, stable_rounds_required=1, coverage_assessment=assessment
        )
    )


def _candidate_raw(candidate: dict, *, action: str) -> dict:
    return {
        "frontier": copy.deepcopy(candidate["frontier"]),
        "validation_checks": copy.deepcopy(candidate["validation_checks"]),
        "search_control": {
            "counterexample_risk": "low",
            "counterexample_risk_reason": (
                "The fixture has no focused counterexample route requiring a probe."
            ),
            "action": action,
            "action_reason": f"test fixture requests {action}",
            "semantic_delta": (
                ["The frontier scope changed after the mechanism attack."]
                if action == "revise_frontier"
                else []
            ),
            "next_experiment": "run the next bounded check",
        },
    }


def _rehash_joint_mechanism(mechanism: dict) -> None:
    mechanism["joint_mechanism_revision_hash"] = canonical_hash(
        {
            key: copy.deepcopy(value)
            for key, value in mechanism.items()
            if key not in {"joint_mechanism_revision_hash", "status"}
        }
    )


def _target_output(candidate: dict, mechanism_id: str) -> dict:
    target = candidate["frontier"]["positive_target"]
    return normalize_joint_capability(
        {
            "id": target["id"],
            "statement": target["statement"],
            "kind": "mechanism_output",
        },
        default_provenance_refs=[f"joint_mechanism:{mechanism_id}"],
    )


def _insufficient_support_raw(
    candidate: dict,
    mechanisms: list[dict],
) -> dict:
    raw = joint_agents._dry_run_coverage_assessment(candidate, mechanisms)
    available_ids = [
        str(capability.get("id", ""))
        for mechanism in mechanisms
        for capability in (mechanism.get("interface") or {}).get("provides", [])
        if isinstance(capability, dict) and str(capability.get("id", ""))
    ]
    raw.update(
        {
            "decision": "insufficient_support",
            "decision_reason": (
                "The accepted mechanisms are relevant but do not yet give enough "
                "substantive support."
            ),
            "strongest_objection": "One additional nonredundant ingredient is required.",
            "next_support_brief": {
                "gap_id": "additional_support",
                "gap_statement": "Establish one more candidate-relevant intermediate.",
                "suggested_kind": "dependent_extension",
                "available_input_capability_ids": available_ids,
                "recommended_input_capability_ids": available_ids,
                "success_condition": "Add substantive support without resolving an open core.",
                "nonredundancy_requirement": "Do not restate an accepted mechanism.",
            },
            "support_assessment": {
                "outcome": "insufficient",
                "supported_path": "The current path stops before a useful reduction.",
                "substantive_contribution": "The ingredients remain too weak in combination.",
                "nonredundancy_check": "A further ingredient would add a new intermediate.",
            },
            "semantic_reduction_audit": {
                "outcome": "insufficient_support",
                "checked_mechanism_ids": [
                    str(mechanism.get("id", "")) for mechanism in mechanisms
                ],
                "checked_dependency_bindings": [
                    copy.deepcopy(binding)
                    for mechanism in mechanisms
                    for binding in mechanism.get("dependency_bindings", [])
                    if isinstance(binding, dict)
                ],
                "target_path": "The support path still lacks one useful intermediate.",
                "hidden_moves": ["additional_support"],
            },
        }
    )
    return raw


def test_joint_mechanism_critic_profile_escalates_after_repair() -> None:
    assert runner._joint_mechanism_critic_profile({}) == "strong_high"
    assert runner._joint_mechanism_critic_profile({"metadata": {}}) == "strong_high"
    assert (
        runner._joint_mechanism_critic_profile(
            {"metadata": {"critic_repair_count": 1}}
        )
        == "strong_xhigh"
    )
    assert (
        runner._joint_mechanism_critic_profile(
            {"metadata": {"critic_repair_count": 3}}
        )
        == "strong_xhigh"
    )


@pytest.mark.parametrize("identity_change", ["validation_mode", "semantic_input"])
def test_joint_mechanism_critic_cache_rejects_changed_identity(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    identity_change: str,
) -> None:
    seed, anchor, candidate, mechanisms, _ = _accepted_chain(1)
    mechanism = mechanisms[0]
    args = _args(tmp_path)
    output = pathlib.Path(args.output_dir)
    paths = runner._artifact_paths(output, output / "work")
    artifacts = runner._empty_artifacts()
    runner.write_json_file(paths["source_pack"], {"source": "stable"})
    runner._checkpoint(paths, artifacts)
    attempt_file = runner._joint_attempt_file(
        paths,
        "mechanism-critic",
        str(mechanism["id"]),
        "stable-token",
    )
    calls = 0
    original_review = runner.review_joint_mechanism

    def counted_review(*args_: object, **kwargs: object) -> dict:
        nonlocal calls
        calls += 1
        if calls > 1:
            raise RuntimeError("fresh critic invoked")
        return original_review(*args_, **kwargs)

    monkeypatch.setattr(runner, "review_joint_mechanism", counted_review)
    first = runner._run_identity_bound_joint_mechanism_critic(
        attempt_file=attempt_file,
        dependency_receipt_hash="same-dependencies",
        mechanism=mechanism,
        seed=seed,
        anchor=anchor,
        candidate=candidate,
        args=args,
        paths=paths,
        artifact_files=runner._agent_files(paths),
        memory_files={},
    )
    reused = runner._run_identity_bound_joint_mechanism_critic(
        attempt_file=attempt_file,
        dependency_receipt_hash="same-dependencies",
        mechanism=mechanism,
        seed=seed,
        anchor=anchor,
        candidate=candidate,
        args=args,
        paths=paths,
        artifact_files=runner._agent_files(paths),
        memory_files={},
    )
    assert reused == first
    assert calls == 1
    identity = runner.read_json_file(attempt_file.parent / "attempt-identity.json")
    assert identity["validation_mode"] == "dry_run"
    assert identity["committed_checkpoint_id"] == runner._checkpoint_id_from_current(
        paths
    )
    assert identity["role_key"] == "joint_mechanism_critic"

    if identity_change == "validation_mode":
        args.dry_run = False
    else:
        seed = copy.deepcopy(seed)
        seed["resume_semantic_context"] = "changed"

    with pytest.raises(RuntimeError, match="fresh critic invoked"):
        runner._run_identity_bound_joint_mechanism_critic(
            attempt_file=attempt_file,
            dependency_receipt_hash="same-dependencies",
            mechanism=mechanism,
            seed=seed,
            anchor=anchor,
            candidate=candidate,
            args=args,
            paths=paths,
            artifact_files=runner._agent_files(paths),
            memory_files={},
        )
    assert not attempt_file.exists()


def test_contract_validation_retries_once_with_diagnostic_files(
    tmp_path: pathlib.Path,
) -> None:
    attempt_file = tmp_path / "attempt" / "result.json"
    calls: list[tuple[pathlib.Path, dict | None]] = []

    def invoke(response_file: pathlib.Path, contract_retry: dict | None) -> dict:
        calls.append((response_file, copy.deepcopy(contract_retry)))
        response = {"valid": contract_retry is not None}
        runner.write_json_file(response_file, response)
        return response

    result = runner._run_contract_validated_call(
        attempt_file=attempt_file,
        stage="test-stage",
        record_id="record-1",
        invoke=invoke,
        validate=lambda value: [] if value.get("valid") else ["field is invalid"],
        locked_fields={"candidate_id": "candidate-1"},
        **_attempt_identity_kwargs(),
    )

    assert result == {"valid": True}
    assert [path.name for path, _ in calls] == [
        "response-attempt-01.json",
        "response-attempt-02.json",
    ]
    assert calls[0][1] is None
    assert calls[1][1] == {
        "attempt": 2,
        "previous_response_file": str(calls[0][0].resolve()),
        "validation_errors_file": str(
            (attempt_file.parent / "validation-attempt-01.json").resolve()
        ),
        "locked_fields": {"candidate_id": "candidate-1"},
        "instruction": (
            "Keep valid mathematics and decisions fixed; correct only the "
            "listed contract failures."
        ),
    }
    assert runner.read_json_file(
        attempt_file.parent / "validation-attempt-01.json"
    )["errors"] == ["field is invalid"]
    assert not (attempt_file.parent / "validation-attempt-02.json").exists()


def test_contract_validation_fails_after_bounded_retry(
    tmp_path: pathlib.Path,
) -> None:
    attempt_file = tmp_path / "attempt" / "result.json"
    calls: list[pathlib.Path] = []

    def invoke(response_file: pathlib.Path, contract_retry: dict | None) -> dict:
        del contract_retry
        calls.append(response_file)
        response = {"valid": False}
        runner.write_json_file(response_file, response)
        return response

    with pytest.raises(runner.AgentContractError) as raised:
        runner._run_contract_validated_call(
            attempt_file=attempt_file,
            stage="test-stage",
            record_id="record-2",
            invoke=invoke,
            validate=lambda value: ["field remains invalid"],
            **_attempt_identity_kwargs(semantic_inputs={"record_id": "record-2"}),
        )

    assert [path.name for path in calls] == [
        "response-attempt-01.json",
        "response-attempt-02.json",
    ]
    assert raised.value.errors == ["field remains invalid"]
    assert raised.value.response_file == calls[-1]
    assert raised.value.validation_file.name == "validation-attempt-02.json"
    assert raised.value.validation_file.exists()


def test_contract_validation_reuses_same_identity_without_invoking_again(
    tmp_path: pathlib.Path,
) -> None:
    attempt_file = tmp_path / "attempt" / "result.json"
    calls = 0

    def invoke(response_file: pathlib.Path, contract_retry: dict | None) -> dict:
        nonlocal calls
        del contract_retry
        calls += 1
        result = {"valid": True, "call": calls}
        runner.write_json_file(response_file, result)
        return result

    kwargs = _attempt_identity_kwargs()
    first = runner._run_contract_validated_call(
        attempt_file=attempt_file,
        stage="test-stage",
        record_id="record-reuse",
        invoke=invoke,
        validate=lambda value: [] if value.get("valid") else ["invalid"],
        **kwargs,
    )
    second = runner._run_contract_validated_call(
        attempt_file=attempt_file,
        stage="test-stage",
        record_id="record-reuse",
        invoke=invoke,
        validate=lambda value: [] if value.get("valid") else ["invalid"],
        **kwargs,
    )

    assert first == second == {"valid": True, "call": 1}
    assert calls == 1
    normalized = runner.read_json_file(
        attempt_file.parent / "normalized-attempt-01.json"
    )
    identity = runner.read_json_file(attempt_file.parent / "attempt-identity.json")
    assert normalized["schema_version"] == "joint_agent_normalized_attempt/v1"
    assert normalized["attempt_identity_hash"] == identity["identity_hash"]
    assert normalized["result"] == first


@pytest.mark.parametrize(
    ("identity_field", "changed_value"),
    [
        ("validation_mode", "dry_run"),
        ("committed_checkpoint_id", "checkpoint-2"),
        ("pipeline_schema_version", "test_pipeline/v2"),
        ("role_key", "different_role"),
        ("semantic_inputs", {"input": "changed"}),
    ],
)
def test_contract_validation_identity_change_starts_fresh_attempt_one(
    tmp_path: pathlib.Path,
    identity_field: str,
    changed_value: object,
) -> None:
    attempt_file = tmp_path / "attempt" / "result.json"
    calls: list[str] = []

    def invoke(response_file: pathlib.Path, contract_retry: dict | None) -> dict:
        assert contract_retry is None
        calls.append(response_file.name)
        result = {"valid": True, "generation": len(calls)}
        runner.write_json_file(response_file, result)
        return result

    base = _attempt_identity_kwargs()
    runner._run_contract_validated_call(
        attempt_file=attempt_file,
        stage="test-stage",
        record_id="record-change",
        invoke=invoke,
        validate=lambda value: [] if value.get("valid") else ["invalid"],
        **base,
    )
    changed = dict(base)
    changed[identity_field] = changed_value
    result = runner._run_contract_validated_call(
        attempt_file=attempt_file,
        stage="test-stage",
        record_id="record-change",
        invoke=invoke,
        validate=lambda value: [] if value.get("valid") else ["invalid"],
        **changed,
    )

    assert result == {"valid": True, "generation": 2}
    assert calls == ["response-attempt-01.json", "response-attempt-01.json"]


def test_contract_validation_does_not_adopt_identityless_legacy_cache(
    tmp_path: pathlib.Path,
) -> None:
    attempt_file = tmp_path / "attempt" / "result.json"
    runner.write_json_file(attempt_file, {"valid": True, "source": "legacy-result"})
    runner.write_json_file(
        attempt_file.parent / "normalized-attempt-01.json",
        {"valid": True, "source": "legacy-normalized"},
    )
    runner.write_json_file(
        attempt_file.parent / "response-attempt-01.json",
        {"valid": True, "source": "legacy-response"},
    )
    calls = 0

    def invoke(response_file: pathlib.Path, contract_retry: dict | None) -> dict:
        nonlocal calls
        del contract_retry
        calls += 1
        result = {"valid": True, "source": "fresh"}
        runner.write_json_file(response_file, result)
        return result

    result = runner._run_contract_validated_call(
        attempt_file=attempt_file,
        stage="test-stage",
        record_id="record-legacy",
        invoke=invoke,
        validate=lambda value: [] if value.get("valid") else ["invalid"],
        **_attempt_identity_kwargs(),
    )

    assert result == {"valid": True, "source": "fresh"}
    assert calls == 1


def test_contract_validation_success_removes_stale_failure_file(
    tmp_path: pathlib.Path,
) -> None:
    attempt_file = tmp_path / "attempt" / "result.json"
    calls = 0

    def invoke(response_file: pathlib.Path, contract_retry: dict | None) -> dict:
        nonlocal calls
        del response_file, contract_retry
        calls += 1
        return {"valid": True}

    kwargs = _attempt_identity_kwargs()
    runner._run_contract_validated_call(
        attempt_file=attempt_file,
        stage="test-stage",
        record_id="record-failure-cleanup",
        invoke=invoke,
        validate=lambda value: [] if value.get("valid") else ["invalid"],
        **kwargs,
    )
    failure_file = attempt_file.parent / "failure.json"
    runner.write_json_file(failure_file, {"stale": True})

    recovered = runner._run_contract_validated_call(
        attempt_file=attempt_file,
        stage="test-stage",
        record_id="record-failure-cleanup",
        invoke=invoke,
        validate=lambda value: [] if value.get("valid") else ["invalid"],
        **kwargs,
    )

    assert recovered == {"valid": True}
    assert calls == 1
    assert not failure_file.exists()


def test_seed_plan_outer_stage_cannot_bypass_attempt_identity(
    tmp_path: pathlib.Path,
) -> None:
    args = _args(tmp_path)
    output = pathlib.Path(args.output_dir)
    paths = runner._artifact_paths(output, output / "work")
    artifacts = runner._empty_artifacts()
    source_pack = {"schema_version": "source_pack/v1", "chunks": []}
    source_hash = canonical_hash(source_pack)
    attempt_file = runner._joint_attempt_file(
        paths,
        "seed-portfolio-plan",
        "global-portfolio",
        f"{source_hash}-1",
    )
    legacy = {
        "seed_briefs": [
            {
                "slot": 1,
                "title": "legacy",
                "source_focus": "legacy",
                "route_type": "legacy",
                "novelty_axis": "legacy",
                "avoid_overlap_with_slots": [],
            }
        ],
        "portfolio_rationale": "legacy cache without identity",
    }
    runner.write_json_file(attempt_file, legacy)
    calls = 0

    class Planner:
        def plan(self, **kwargs: object) -> dict:
            nonlocal calls
            calls += 1
            fresh = copy.deepcopy(legacy)
            fresh["seed_briefs"][0]["title"] = "fresh"
            fresh["portfolio_rationale"] = "fresh identity-bound result"
            runner.write_json_file(pathlib.Path(kwargs["response_file"]), fresh)
            return fresh

    plan = runner._ensure_seed_generation_plan(
        args=args,
        paths=paths,
        source_pack=source_pack,
        planner=Planner(),
        artifacts=artifacts,
    )

    assert calls == 1
    assert plan["portfolio_rationale"] == "fresh identity-bound result"
    assert (attempt_file.parent / "attempt-identity.json").exists()


def test_candidate_local_contract_failure_preserves_parallel_sibling(
    tmp_path: pathlib.Path,
) -> None:
    def execute(record_id: str) -> tuple[str, dict]:
        result = runner._run_local_contract_validated_call(
            attempt_file=tmp_path / record_id / "result.json",
            stage="candidate-test",
            record_id=record_id,
            scope="candidate",
            candidate_id=record_id,
            invoke=lambda response_file, contract_retry: {
                "valid": record_id == "good"
            },
            validate=lambda value: [] if value.get("valid") else ["bad shape"],
            **_attempt_identity_kwargs(semantic_inputs={"record_id": record_id}),
        )
        return record_id, result

    completed = runner._run_joint_parallel_jobs(
        ["bad", "good"],
        execute,
        workers=2,
        thread_name="candidate-local-test",
    )
    by_id = dict(completed)

    assert by_id["good"] == {"valid": True}
    failure = by_id["bad"]["_agent_contract_failure"]
    assert failure["schema_version"] == "joint_agent_failure/v1"
    assert failure["disposition"] == "candidate_local"
    assert (tmp_path / "bad" / "failure.json").exists()


def test_partial_support_mechanism_critic_requires_only_mathematical_audits() -> None:
    result = {
        "correctness_audit": {
            "outcome": "passes",
            "first_failed_step": "",
            "checked_derivation": "Replay the stated derivation line by line.",
        },
        "counterexample_audit": {
            "outcome": "survives_named_tests",
            "positive_cell_check": "The positive cell has the stated sign.",
            "obstruction_cell_check": "The boundary cell remains in scope.",
            "computed_observables": ["boundary residual = 0"],
        },
        "interface_audit": {
            "outcome": "closed",
            "primitive_signature_checks": [],
            "output_derivation_checks": ["the output follows from the named inputs"],
            "support_request_match": "The declared support boundary is honest.",
        },
    }

    assert critic._audit_schema_errors(
        result,
        "joint_mechanism",
        strict_joint_mechanism_audits=False,
    ) == []
    assert "novelty_source_audit must be an object" in critic._audit_schema_errors(
        result,
        "joint_mechanism",
        strict_joint_mechanism_audits=True,
    )


def test_explorer_transition_contract_catches_required_action_and_validates_split() -> None:
    _, _, previous, _, _ = _accepted_chain(1)
    candidate = copy.deepcopy(previous)
    candidate["search_control"]["action"] = "reject"

    errors = runner._joint_explorer_transition_errors(
        candidate,
        None,
        previous=previous,
        required_action="revise_frontier",
        split_candidates=[],
    )
    assert "explorer must perform required action 'revise_frontier'" in errors

    candidate["search_control"]["action"] = "split"
    errors = runner._joint_explorer_transition_errors(
        candidate,
        None,
        previous=previous,
        split_candidates=[{}],
    )
    assert "split requires exactly two complete child candidates" in errors

    assert not runner._joint_explorer_transition_errors(
        candidate,
        None,
        previous=previous,
        split_candidates=[{}, {}],
    )


def test_high_counterexample_risk_requires_one_refutation_probe() -> None:
    _, _, previous, _, _ = _accepted_chain(1)
    candidate = copy.deepcopy(previous)
    candidate["search_control"].update(
        {
            "counterexample_risk": "high",
            "counterexample_risk_reason": (
                "A boundary degeneration is a credible in-scope attack."
            ),
            "action": "emit",
        }
    )

    errors = runner._joint_explorer_transition_errors(
        candidate,
        None,
        previous=previous,
    )
    assert "high counterexample risk requires request_refutation_probe" in errors

    candidate["search_control"]["action"] = "request_refutation_probe"
    assert not runner._joint_explorer_transition_errors(
        candidate,
        None,
        previous=previous,
    )

    required_revision = copy.deepcopy(previous)
    required_revision["frontier"]["scope"] += " Exclude the diagnosed endpoint."
    required_revision["search_control"].update(
        {
            "counterexample_risk": "high",
            "counterexample_risk_reason": (
                "The required semantic repair still leaves a degeneration to reassess."
            ),
            "action": "revise_frontier",
            "semantic_delta": ["Exclude the diagnosed endpoint."],
        }
    )
    required_revision = refresh_research_candidate_hash(required_revision)
    assert not runner._joint_explorer_transition_errors(
        required_revision,
        None,
        previous=previous,
        required_action="revise_frontier",
    )


def test_legacy_emit_ready_candidate_reopens_for_risk_assessment() -> None:
    _, _, candidate, _, _ = _accepted_chain(1)
    candidate = copy.deepcopy(candidate)
    candidate["status"] = "emit_ready"
    candidate["search_control"].pop("counterexample_risk", None)
    candidate["search_control"].pop("counterexample_risk_reason", None)
    candidate = refresh_research_candidate_hash(candidate)

    assert runner._candidate_requires_counterexample_risk_refresh(candidate)
    reopened = runner._reopen_candidate_for_counterexample_risk_refresh(candidate)

    assert reopened["status"] == "active"
    assert reopened["search_control"]["action"] == "awaiting_explorer"
    assert reopened["metadata"]["pending_counterexample_risk_refresh"] == (
        reopened["frontier_signature"]
    )
    assert not research_candidate_errors(reopened)


def test_current_refutation_probe_cannot_repeat_and_blocking_result_forces_disposition() -> None:
    _, anchor, previous, _, _ = _accepted_chain(1)
    probe = critic.run_frontier_refutation_probe(
        previous,
        anchor=anchor,
        dry_run=True,
        artifact_files={},
    )
    assert critic.frontier_refutation_probe_errors(probe, candidate=previous) == []
    inconsistent_probe = copy.deepcopy(probe)
    inconsistent_probe["reason"] = "A forged top-level reason."
    inconsistent_probe["probe_hash"] = canonical_runtime_hash(
        {
            key: value
            for key, value in inconsistent_probe.items()
            if key != "probe_hash"
        }
    )
    assert (
        "frontier refutation probe attempt reason is inconsistent"
        in critic.frontier_refutation_probe_errors(
            inconsistent_probe,
            candidate=previous,
        )
    )

    previous = copy.deepcopy(previous)
    previous.setdefault("metadata", {})["frontier_refutation_probe"] = probe
    previous = refresh_research_candidate_hash(previous)
    candidate = copy.deepcopy(previous)
    candidate["search_control"].update(
        {
            "counterexample_risk": "high",
            "counterexample_risk_reason": "Recheck the same boundary route.",
            "action": "request_refutation_probe",
        }
    )
    errors = runner._joint_explorer_transition_errors(
        candidate,
        None,
        previous=previous,
    )
    assert "current frontier signature already has a refutation probe" in errors

    blocking_probe = copy.deepcopy(probe)
    blocking_probe.update(
        {
            "outcome": "counterexample_found",
            "counterexample": "Take the boundary point x = 0.",
            "assumption_check": "The declared local certificate holds at x = 0.",
            "reason": "The target inequality fails at x = 0.",
        }
    )
    blocking_probe["attempt"].update(
        {
            "outcome": "counterexample_found",
            "counterexample": blocking_probe["counterexample"],
            "assumption_check": blocking_probe["assumption_check"],
            "reason": blocking_probe["reason"],
        }
    )
    blocking_probe["probe_hash"] = canonical_runtime_hash(
        {
            key: value
            for key, value in blocking_probe.items()
            if key != "probe_hash"
        }
    )
    previous["metadata"]["frontier_refutation_probe"] = blocking_probe
    previous = refresh_research_candidate_hash(previous)
    candidate = copy.deepcopy(previous)
    candidate["search_control"].update(
        {
            "counterexample_risk": "low",
            "counterexample_risk_reason": "The probe has resolved the risk.",
            "action": "emit",
        }
    )
    errors = runner._joint_explorer_transition_errors(
        candidate,
        None,
        previous=previous,
    )
    assert (
        "a blocking frontier refutation result requires revise_frontier, "
        "claim_resolved, or reject"
        in errors
    )

    candidate["search_control"]["action"] = "reject"
    assert not runner._joint_explorer_transition_errors(
        candidate,
        None,
        previous=previous,
    )


def test_requested_refutation_probe_is_stored_and_returns_to_explorer(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed, anchor, candidate, _, _ = _accepted_chain(1)
    candidate = copy.deepcopy(candidate)
    candidate["search_control"].update(
        {
            "counterexample_risk": "high",
            "counterexample_risk_reason": (
                "A focused boundary attack warrants independent checking."
            ),
            "action": "request_refutation_probe",
        }
    )
    candidate = refresh_research_candidate_hash(candidate)
    artifacts = runner._empty_artifacts()
    artifacts["research_candidates"] = [candidate]
    paths = runner._artifact_paths(tmp_path / "output", tmp_path / "output" / "work")
    monkeypatch.setattr(runner, "_checkpoint", lambda *args, **kwargs: None)

    reopened = runner._run_requested_frontier_refutation_probe(
        candidate,
        anchor=anchor,
        args=_args(tmp_path),
        paths=paths,
        artifacts=artifacts,
    )

    assert reopened["search_control"]["action"] == "awaiting_explorer"
    assert reopened["status"] == "active"
    probe = reopened["metadata"]["frontier_refutation_probe"]
    assert reopened["metadata"]["pending_refutation_followup"] == probe["probe_hash"]
    assert probe["outcome"] == "no_counterexample"
    assert critic.frontier_refutation_probe_errors(probe, candidate=reopened) == []
    assert research_candidate_errors(reopened, seed=seed, anchor=anchor) == []
    assert runner._current_frontier_refutation_probe(reopened) == probe


def test_frontier_refutation_probe_receives_only_isolated_refute_view(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, anchor, candidate, _, _ = _accepted_chain(1)
    candidate = copy.deepcopy(candidate)
    candidate["metadata"]["hidden_runtime_note"] = "DO_NOT_EXPOSE_RUNTIME_NOTE"
    candidate["validation_checks"]["failed_attempts"].append(
        {
            "id": "hidden_attempt",
            "approach": "DO_NOT_EXPOSE_FAILED_ATTEMPT",
            "failure": "fixture",
            "lesson": "fixture",
        }
    )
    candidate = refresh_research_candidate_hash(candidate)
    paths = runner._artifact_paths(tmp_path / "output", tmp_path / "output" / "work")

    def fake_call_llm(prompt: str, payload: dict, **kwargs: object) -> dict:
        assert prompt
        assert kwargs["role_key"] == "prover_probe_refute"
        assert payload["stage"] == "frontier_refutation_probe"
        assert payload["mode"] == "refute"
        assert set(payload["artifact_files"]) == {"prover_view"}
        assert payload["skill_reference_files"] == []
        assert payload["memory_files"] == {}
        view = json.loads(
            pathlib.Path(payload["artifact_files"]["prover_view"]).read_text(
                encoding="utf-8"
            )
        )
        assert payload["input_revision_hash"] == view["input_revision_hash"]
        serialized = json.dumps(view)
        assert "DO_NOT_EXPOSE_RUNTIME_NOTE" not in serialized
        assert "DO_NOT_EXPOSE_FAILED_ATTEMPT" not in serialized
        assert "mechanism_set" not in serialized
        assert "validation_checks" not in serialized
        assert "positive_target" not in view["problem"]
        return {
            "mode": "refute",
            "outcome": "no_counterexample",
            "counterexample": "",
            "assumption_check": "The exact prover-facing assumptions were checked.",
            "reason": "No in-scope witness was found in the focused attack.",
        }

    monkeypatch.setattr(critic, "call_llm", fake_call_llm)
    probe = critic.run_frontier_refutation_probe(
        candidate,
        anchor=anchor,
        dry_run=False,
        artifact_files=runner._agent_files(paths),
    )

    assert probe["outcome"] == "no_counterexample"
    assert probe["validation_mode"] == "live"
    assert critic.frontier_refutation_probe_errors(probe, candidate=candidate) == []


def test_frontier_refutation_probe_normalizes_missing_reason_to_invalid(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, anchor, candidate, _, _ = _accepted_chain(1)
    paths = runner._artifact_paths(tmp_path / "output", tmp_path / "output" / "work")

    monkeypatch.setattr(
        critic,
        "call_llm",
        lambda *args, **kwargs: {
            "mode": "refute",
            "outcome": "no_counterexample",
            "counterexample": "",
            "assumption_check": "The stated assumptions were checked.",
            "reason": "",
        },
    )
    probe = critic.run_frontier_refutation_probe(
        candidate,
        anchor=anchor,
        dry_run=False,
        artifact_files=runner._agent_files(paths),
    )

    assert probe["outcome"] == "invalid"
    assert "omitted the required mathematical reason" in probe["reason"]
    assert critic.frontier_refutation_probe_errors(probe, candidate=candidate) == []


def test_requested_refutation_probe_reuses_raw_response_journal(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, anchor, candidate, _, _ = _accepted_chain(1)
    candidate = copy.deepcopy(candidate)
    candidate["search_control"].update(
        {
            "counterexample_risk": "high",
            "counterexample_risk_reason": "A focused endpoint attack needs checking.",
            "action": "request_refutation_probe",
        }
    )
    candidate = refresh_research_candidate_hash(candidate)
    artifacts = runner._empty_artifacts()
    artifacts["research_candidates"] = [candidate]
    paths = runner._artifact_paths(tmp_path / "output", tmp_path / "output" / "work")
    args = _args(tmp_path)
    args.dry_run = False
    calls = 0

    def fake_call_llm(*call_args: object, **call_kwargs: object) -> dict:
        nonlocal calls
        del call_args, call_kwargs
        calls += 1
        return {
            "mode": "refute",
            "outcome": "no_counterexample",
            "counterexample": "",
            "assumption_check": "The exact assumptions were checked.",
            "reason": "No in-scope endpoint witness was found.",
        }

    monkeypatch.setattr(critic, "call_llm", fake_call_llm)
    monkeypatch.setattr(runner, "_checkpoint", lambda *args, **kwargs: None)

    runner._run_requested_frontier_refutation_probe(
        candidate,
        anchor=anchor,
        args=args,
        paths=paths,
        artifacts=artifacts,
    )
    attempt_file = runner._joint_attempt_file(
        paths,
        "frontier-refutation",
        candidate["id"],
        candidate["candidate_revision_hash"],
    )
    assert (attempt_file.parent / "response-attempt-01.json").exists()
    attempt_file.unlink()
    (attempt_file.parent / "normalized-attempt-01.json").unlink()

    runner._run_requested_frontier_refutation_probe(
        candidate,
        anchor=anchor,
        args=args,
        paths=paths,
        artifacts=artifacts,
    )

    assert calls == 1


def test_final_round_refutation_request_gets_one_followup_explorer_call(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    original_transition = joint_agents._dry_run_transition
    explorer_calls = 0

    def request_probe_once(*args: object, **kwargs: object) -> dict:
        nonlocal explorer_calls
        explorer_calls += 1
        result = original_transition(*args, **kwargs)
        if explorer_calls == 1:
            result["candidate"]["search_control"].update(
                {
                    "counterexample_risk": "high",
                    "counterexample_risk_reason": (
                        "A final-round boundary degeneration needs an independent probe."
                    ),
                    "action": "request_refutation_probe",
                    "action_reason": "Request the focused boundary refutation probe.",
                }
            )
            result.pop("mechanism_proposal", None)
        return result

    monkeypatch.setattr(joint_agents, "_dry_run_transition", request_probe_once)

    result = runner.run(_args(tmp_path, "--max-search-rounds", "1"))
    candidates = _read(tmp_path / "output" / "research_candidates.jsonl")

    assert result["completed_raw_seed_count"] == 1
    assert explorer_calls == 2
    assert any(
        isinstance((item.get("metadata") or {}).get("frontier_refutation_probe"), dict)
        for item in candidates
    )
    assert all(
        "pending_refutation_followup" not in (item.get("metadata") or {})
        for item in candidates
        if int((item.get("search_control") or {}).get("round", 0) or 0) > 1
    )


def test_split_creates_two_independent_active_children() -> None:
    seed, anchor, candidate, _, _ = _accepted_chain(1)
    candidate = copy.deepcopy(candidate)
    candidate["status"] = "active"
    candidate["search_control"]["action"] = "split"
    child_a = _candidate_raw(candidate, action="awaiting_explorer")
    child_b = _candidate_raw(candidate, action="awaiting_explorer")
    child_a["frontier"]["positive_target"]["statement"] += " in case A"
    child_b["frontier"]["positive_target"]["statement"] += " in case B"
    candidate.setdefault("metadata", {})["pending_split_candidates"] = [
        child_a,
        child_b,
    ]
    state = {
        "candidate_ids": [candidate["id"]],
        "active_candidate_ids": [candidate["id"]],
    }
    artifacts = runner._empty_artifacts()
    artifacts["research_candidates"] = [candidate]
    args = runner.parse_args([])

    runner._apply_joint_split(
        candidate,
        seed=seed,
        anchor=anchor,
        args=args,
        state=state,
        artifacts=artifacts,
    )

    by_id = {item["id"]: item for item in artifacts["research_candidates"]}
    child_ids = [f"{candidate['id']}::split-a", f"{candidate['id']}::split-b"]
    assert by_id[candidate["id"]]["status"] == "split"
    assert state["active_candidate_ids"] == child_ids
    assert all(by_id[item]["status"] == "active" for item in child_ids)
    assert all(by_id[item]["mechanism_set"]["mechanism_ids"] == [] for item in child_ids)

    runner._set_candidate_terminal(
        by_id[child_ids[0]],
        status="rejected",
        reason="independent child failure",
        artifacts=artifacts,
    )
    assert by_id[child_ids[1]]["status"] == "active"


def test_v7_explorer_uses_prior_sops_for_dedup_not_automatic_dependencies(
    tmp_path: pathlib.Path,
) -> None:
    seed, anchor, _, _, _ = _accepted_chain(1)
    explorer = joint_agents.MechanismFrontierExplorer()
    common = {
        "candidate_id": "candidate::seed::generation-0002::root-1",
        "candidate_index": 1,
        "round_number": 1,
        "previous": None,
        "parent_candidate_ids": [],
        "split_count": 0,
        "final_repairs": 0,
        "artifact_files": {},
        "dry_run": True,
        "source_pack_file": tmp_path / "source.json",
        "required_sop_capability_ids": ["sop-capability::prior"],
        "portfolio": {"generation": 2},
    }
    v7 = explorer.explore(
        seed,
        anchor,
        **common,
        pipeline_schema_version="joint_research_pipeline/v7",
    )
    assert "required_sop_capability_ids" not in v7["candidate"]["metadata"]


def test_successful_sequential_run_clears_stale_parallel_failure_report(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    failure_file = tmp_path / "output" / "work" / "parallel_failures.json"
    runner.write_json_file(
        failure_file,
        {
            "schema_version": "parallel_failure_summary/v1",
            "failures": [{"seed_id": "stale"}],
        },
    )

    result = runner.run(_args(tmp_path, "--parallel", "1"))

    assert result["completed_raw_seed_count"] == 1
    assert not failure_file.exists()


def test_direct_finalization_never_calls_compatibility_projection(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    def fail_projection_once(*args: object, **kwargs: object) -> dict:
        del args, kwargs
        raise AssertionError("compatibility projection must not run")

    monkeypatch.setattr(runner, "project_accepted_candidate", fail_projection_once)
    result = runner.run(_args(tmp_path, "--initial-candidates", "1"))

    output = tmp_path / "output"
    candidates = _read(output / "research_candidates.jsonl")
    tasks = _read(output / "semi_open_problem_tasks.jsonl")
    assert result["semi_open_problem_task_count"] == 1
    assert tasks[0]["schema_version"] == "semi_open_problem/v9"
    assert [item["status"] for item in candidates] == ["accepted"]
    assert all("generation-0002" not in item["id"] for item in candidates)

    resumed = runner.run(_args(tmp_path, "--initial-candidates", "1", "--resume"))
    candidates = _read(output / "research_candidates.jsonl")
    assert resumed["semi_open_problem_task_count"] == 1
    assert all("generation-0002" not in item["id"] for item in candidates)
    status = runner.read_json_file(output / "work" / "run_status.json")
    assert status["status"] == "completed"
    assert status["resume_count"] == 1


def test_resume_restores_interrupted_projection_promotions(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    original_promotion = runner._record_direct_sop_promotion

    def interrupt_after_probe_checkpoint(*args: object, **kwargs: object) -> None:
        del args, kwargs
        raise KeyboardInterrupt("simulated post-probe interruption")

    monkeypatch.setattr(
        runner,
        "_record_direct_sop_promotion",
        interrupt_after_probe_checkpoint,
    )
    with pytest.raises(KeyboardInterrupt, match="post-probe interruption"):
        runner.run(_args(tmp_path))

    output = tmp_path / "output"
    pending = [
        item
        for item in _read(output / "semi_open_problem_tasks.jsonl")
        if item.get("status") == "candidate"
    ]
    assert len(pending) == 1
    assert isinstance(pending[0].get("prover_probe"), dict)

    monkeypatch.setattr(
        runner,
        "_record_direct_sop_promotion",
        original_promotion,
    )
    resumed = runner.run(_args(tmp_path, "--resume"))

    assert resumed["semi_open_problem_task_count"] == 1
    artifacts = runner._load_artifacts(
        runner._artifact_paths(output, output / "work")
    )
    runner._validate_resume_artifact_versions(
        artifacts,
        expected_validation_mode="dry_run",
    )


def test_pending_accept_is_finalized_before_newer_active_candidate_runs(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed = {"id": "seed-resume-order"}
    old_id = "candidate::seed-resume-order::generation-0001::root-1"
    new_id = "candidate::seed-resume-order::generation-0002::root-1"
    state = {
        "raw_seed_reference": {"id": seed["id"]},
        "candidate_ids": [old_id, new_id],
        "active_candidate_ids": [new_id],
        "accepted_candidate_ids": [old_id],
        "emitted_task_ids": [],
        "generation": 2,
        "status": "active",
        "last_transition": "portfolio_generation_started",
    }
    artifacts = runner._empty_artifacts()
    artifacts["research_candidates"] = [
        {"id": old_id, "status": "accepted"},
        {"id": new_id, "status": "active"},
    ]
    artifacts["joint_search_states"] = [state]
    portfolio = {
        "status": "active",
        "accepted_sop_ids": [],
        "frontier_attempts": 2,
        "generation": 2,
        "state_hash": "portfolio-hash",
    }
    finalized: list[str] = []

    monkeypatch.setattr(runner, "joint_pipeline_state_errors", lambda *a, **k: [])
    monkeypatch.setattr(runner, "_ensure_seed_portfolio", lambda *a, **k: portfolio)

    def finalize(*args: object, **kwargs: object) -> list[str]:
        del args, kwargs
        finalized.append(old_id)
        return ["semi-open-old"]

    def persist(current: dict, **kwargs: object) -> dict:
        current["last_transition"] = str(kwargs["last_transition"])
        return current

    monkeypatch.setattr(runner, "_finalize_joint_candidates", finalize)
    monkeypatch.setattr(runner, "_persist_joint_state", persist)
    paths = runner._artifact_paths(tmp_path / "output", tmp_path / "output" / "work")
    outcome = runner._schedule_joint_seed(
        seed,
        anchor={},
        args=_args(tmp_path),
        paths=paths,
        memory=runner.RunMemory(paths["memory"], enabled=False),
        blackboard=runner.BranchBlackboard(paths["branch_blackboard"], enabled=False),
        branch_id="raw_seed__seed-resume-order",
        explorer=object(),
        coverage_judge=object(),
        challenger=object(),
        statement_normalizer=object(),
        continuation_critic=object(),
        artifacts=artifacts,
    )

    assert finalized == [old_id]
    assert outcome["status"] == "generation_checkpointed"
    assert outcome["emitted_task_ids"] == ["semi-open-old"]
    assert state["active_candidate_ids"] == [new_id]
    assert state["last_transition"] == "accepted_candidates_finalized"


def test_interrupted_serial_explorer_resumes_from_checkpoint(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    original = joint_agents.MechanismFrontierExplorer

    class InterruptingExplorer(original):
        def explore(self, *args: object, **kwargs: object) -> dict:
            if (
                int(kwargs["candidate_index"]) == 1
                and int(kwargs["round_number"]) == 1
            ):
                raise KeyboardInterrupt("simulated explorer interruption")
            return super().explore(*args, **kwargs)

    monkeypatch.setattr(runner, "MechanismFrontierExplorer", InterruptingExplorer)
    with pytest.raises(KeyboardInterrupt, match="simulated explorer interruption"):
        runner.run(_args(tmp_path, "--parallel", "1"))

    output = tmp_path / "output"
    attempt_results = list(
        (output / "work" / "joint_attempts").glob(
            "candidate_*/explore/**/result.json"
        )
    )
    assert len(attempt_results) == 0
    assert _read(output / "research_candidates.jsonl") == []

    monkeypatch.setattr(runner, "MechanismFrontierExplorer", original)
    resumed = runner.run(_args(tmp_path, "--parallel", "1", "--resume"))

    assert resumed["completed_raw_seed_count"] == 1
    assert resumed["semi_open_problem_task_count"] == 1
    assert len(_read(output / "research_candidates.jsonl")) == 1
    assert len(_read(output / "semi_open_problem_tasks.jsonl")) == 1


def test_research_candidate_contract_allows_one_split_per_lineage() -> None:
    seed, anchor, candidate, _, _ = _accepted_chain(1)
    candidate = copy.deepcopy(candidate)
    candidate["search_control"]["split_count"] = 1
    errors = runner.research_candidate_errors(
        candidate,
        seed=seed,
        anchor=anchor,
    )
    assert "research candidate lineage may split at most once" not in errors

    candidate["search_control"]["split_count"] = 2
    errors = runner.research_candidate_errors(candidate, seed=seed, anchor=anchor)
    assert "research candidate lineage may split at most once" in errors


def test_lightweight_semi_open_repair_locks_mathematical_fields() -> None:
    previous = {
        "id": "task",
        "raw_seed_reference": {"id": "seed"},
        "mechanism_bundle_reference": {"id": "bundle"},
        "frontier_item_reference": {"id": "frontier"},
        "global_impact_path": {},
        "outcome_effects": {},
        "formal_context": {"definitions": []},
        "positive_target": {"statement": "P"},
        "refutation_target": {"statement": "not P"},
        "target_reduction": {},
        "open_obligations": [{"id": "gap"}],
        "value_contract": {"value": "fixed"},
        "difficulty_contract": {"difficulty": "fixed"},
        "scope_and_assumptions": {"scope": "fixed"},
        "theoremization": {"assumptions": [{"statement": "A"}]},
    }
    repaired = copy.deepcopy(previous)
    repaired["theoremization"]["target_question"] = "Clarified P?"
    assert not runner._joint_semi_open_repair_invariant_errors(repaired, previous)

    repaired["positive_target"]["statement"] = "Q"
    errors = runner._joint_semi_open_repair_invariant_errors(repaired, previous)
    assert "semi-open lightweight repair must preserve positive_target" in errors


def test_final_challenger_frontier_repair_is_rechallenged_per_candidate(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    original = joint_agents.FinalChallenger

    class RepairThenAccept(original):
        def challenge(self, candidate: dict, *, attempt: int, **kwargs: object) -> dict:
            if attempt > 1:
                return super().challenge(candidate, attempt=attempt, **kwargs)
            raw = copy.deepcopy(
                super().challenge(candidate, attempt=attempt, **kwargs)
            )
            raw["decision"] = "repair"
            raw["statement_audit"].update(
                {
                    "outcome": "repair",
                    "definition_closure_check": (
                        "One boundary convention needs to be stated explicitly."
                    ),
                }
            )
            raw["strongest_objection"] = (
                "The candidate leaves one boundary convention implicit."
            )
            raw["repair_instructions"] = [
                "State the boundary convention without weakening the target."
            ]
            return normalize_candidate_challenge(
                raw,
                candidate=candidate,
                coverage_assessment=kwargs.get("coverage_assessment"),
                attempt=attempt,
                validation_mode=(
                    "dry_run" if kwargs.get("dry_run") else "live"
                ),
            )

    monkeypatch.setattr(runner, "FinalChallenger", RepairThenAccept)
    result = runner.run(_args(tmp_path))
    output = tmp_path / "output"
    accepted = next(
        item
        for item in _read(output / "research_candidates.jsonl")
        if item["status"] == "accepted"
    )
    assert result["semi_open_problem_task_count"] == 1
    assert accepted["search_control"]["final_repairs"] == 1
    challenges = _read(output / "candidate_challenges.jsonl")
    assert len(challenges) == 2
    assert all(item["schema_version"] == "candidate_challenge/v7" for item in challenges)
    assert all("composition_correctness_audit" not in item for item in challenges)
    assert all("target_mechanism_id" not in item for item in challenges)
    accepted_task = next(
        item
        for item in _read(output / "semi_open_problem_tasks.jsonl")
        if item["status"] == "accepted"
    )
    assert (accepted_task["validation_mode"], accepted_task["acceptance_state"]) == (
        "dry_run",
        "fixture",
    )
    semi_decision = next(
        item
        for item in _read(output / "work" / "critic_decisions.jsonl")
        if item.get("stage") == "semi_open_problem"
    )
    assert "Deterministic compatibility projection" not in semi_decision[
        "decision_reason"
    ]


def test_resume_reopens_final_repairs_after_budget_increase() -> None:
    seed, anchor, candidate, mechanisms, assessment = _accepted_chain(1)
    candidate = copy.deepcopy(candidate)
    candidate["status"] = "rejected"
    candidate["search_control"]["final_repairs"] = 0
    challenge = normalize_candidate_challenge(
        {
            **_challenge_payload(candidate),
            "decision": "repair",
            "strongest_objection": "Close the remaining quantifier gap.",
            "repair_instructions": ["State the missing quantifier."],
        },
        candidate=candidate,
        coverage_assessment=assessment,
        attempt=1,
        validation_mode="dry_run",
    )
    candidate.setdefault("metadata", {})["terminal_reason"] = challenge[
        "strongest_objection"
    ]
    artifacts = runner._empty_artifacts()
    artifacts["research_candidates"] = [candidate]
    artifacts["joint_mechanisms"] = mechanisms
    artifacts["joint_coverage_assessments"] = [assessment]
    artifacts["candidate_challenges"] = [challenge]
    artifacts["joint_search_states"] = [
        {
            "raw_seed_reference": {"id": seed["id"]},
            "active_candidate_ids": [],
            "rejected_candidate_ids": [candidate["id"]],
            "status": "budget_exhausted",
            "revision": 1,
        }
    ]
    artifacts["seed_portfolios"] = [
        {
            "raw_seed_reference": {"id": seed["id"]},
            "status": "budget_exhausted",
            "revision": 1,
        }
    ]
    args = runner.parse_args(["--resume", "--max-final-repairs", "2"])

    assert runner._reopen_final_repair_candidates(args=args, artifacts=artifacts)

    reopened = artifacts["research_candidates"][0]
    assert reopened["status"] == "active"
    assert reopened["search_control"]["action"] == "awaiting_explorer"
    assert reopened["search_control"]["final_repairs"] == 1
    assert reopened["metadata"]["pending_final_repair"]["challenge_id"] == challenge["id"]
    assert "terminal_reason" not in reopened["metadata"]
    assert artifacts["joint_search_states"][0]["active_candidate_ids"] == [candidate["id"]]
    assert artifacts["seed_portfolios"][0]["status"] == "active"


def test_accepted_candidate_requires_one_current_accept_challenge() -> None:
    _, _, candidate, mechanisms, assessment = _accepted_chain(1)
    artifacts = runner._empty_artifacts()
    artifacts["research_candidates"] = [candidate]
    artifacts["joint_mechanisms"] = mechanisms
    artifacts["joint_coverage_assessments"] = [assessment]

    errors = runner._joint_challenge_resume_errors(
        artifacts,
        candidates_by_id={candidate["id"]: candidate},
    )

    assert any("exactly one current Final Challenger accept" in item for item in errors)

    challenge = normalize_candidate_challenge(
        _challenge_payload(candidate, coverage_assessment=assessment),
        candidate=candidate,
        coverage_assessment=assessment,
        attempt=1,
        validation_mode="live",
    )
    artifacts["candidate_challenges"] = [challenge]
    assert runner._joint_challenge_resume_errors(
        artifacts,
        candidates_by_id={candidate["id"]: candidate},
    ) == []


def test_resume_replays_historical_challenge_against_invalidated_coverage() -> None:
    _, _, candidate, mechanisms, assessment = _accepted_chain(1)
    challenge = normalize_candidate_challenge(
        _challenge_payload(candidate, coverage_assessment=assessment),
        candidate=candidate,
        coverage_assessment=assessment,
        attempt=1,
        validation_mode="live",
    )
    assessment["status"] = "invalidated"
    candidate["status"] = "active"
    candidate["revision"] += 1
    artifacts = runner._empty_artifacts()
    artifacts["research_candidates"] = [candidate]
    artifacts["joint_mechanisms"] = mechanisms
    artifacts["joint_coverage_assessments"] = [assessment]
    artifacts["candidate_challenges"] = [challenge]

    assert runner._joint_challenge_resume_errors(
        artifacts,
        candidates_by_id={candidate["id"]: candidate},
    ) == []

    candidate["status"] = "accepted"
    errors = runner._joint_challenge_resume_errors(
        artifacts,
        candidates_by_id={candidate["id"]: candidate},
    )
    assert any(
        "must have a current substantive partial-support assessment" in error
        for error in errors
    )
    candidate["status"] = "active"

    challenge["strongest_objection"] = "Tampered historical receipt."
    errors = runner._joint_challenge_resume_errors(
        artifacts,
        candidates_by_id={candidate["id"]: candidate},
    )
    assert any("challenge_hash is stale" in error for error in errors)


def test_serial_generation_emits_one_challenged_candidate(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    result = runner.run(_args(tmp_path))
    output = tmp_path / "output"
    candidates = _read(output / "research_candidates.jsonl")
    tasks = _read(output / "semi_open_problem_tasks.jsonl")

    assert result["candidate_challenge_count"] == 1
    assert result["semi_open_problem_task_count"] == 1
    assert len(candidates) == 1
    assert len(tasks) == 1
    assert candidates[0]["status"] == "accepted"
    assert tasks[0]["status"] == "accepted"


def test_probe_solution_becomes_resolution_candidate_not_open_task(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    original_probe = runner.run_prover_probe

    def resolving_probe(record: dict, **kwargs: object) -> dict:
        probe = original_probe(record, **kwargs)
        refute = next(
            item for item in probe["attempts"] if item["mode"] == "refute"
        )
        refute.update(
            {
                "outcome": "counterexample_found",
                "counterexample": "An explicit in-scope boundary witness.",
                "assumption_check": "Every declared assumption was checked.",
                "value_frontier": True,
            }
        )
        return probe

    monkeypatch.setattr(runner, "run_prover_probe", resolving_probe)
    result = runner.run(_args(tmp_path))
    output = tmp_path / "output"

    assert result["semi_open_problem_task_count"] == 0
    assert result["resolution_candidate_count"] == 1
    assert len(_read(output / "resolution_candidates.jsonl")) == 1
    assert _read(output / "resolution_candidates.jsonl")[0]["status"] == (
        "resolution_candidate"
    )
    quarantined_tasks = _read(output / "semi_open_problem_tasks.jsonl")
    assert len(quarantined_tasks) == 1
    assert quarantined_tasks[0]["status"] == "invalidated"


def test_probe_statement_invalidity_is_normalized_then_reprobed(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    original_probe = runner.run_prover_probe
    probe_calls = 0

    def statement_invalid_once(record: dict, **kwargs: object) -> dict:
        nonlocal probe_calls
        probe_calls += 1
        probe = original_probe(record, **kwargs)
        candidate_ref = record.get("candidate_reference", {})
        candidate = next(
            (
                item
                for item in _read(tmp_path / "output" / "research_candidates.jsonl")
                if item.get("id") == candidate_ref.get("id")
            ),
            {},
        )
        normalization = (candidate.get("metadata") or {}).get(
            "problem_statement_normalization", {}
        )
        if int(normalization.get("count", 0) or 0) == 0:
            blind = next(
                item for item in probe["attempts"] if item["mode"] == "blind"
            )
            blind["outcome"] = "invalid"
            blind["reason"] = (
                "The positive and refutation targets are not exact logical duals."
            )
            probe["gate_decision"] = "repair"
            probe["gate_failures"] = [blind["reason"]]
        return probe

    class Normalizer:
        calls = 0

        def repair(self, candidate: dict, **kwargs: object) -> dict:
            del kwargs
            self.calls += 1
            frontier = candidate["frontier"]
            return {
                "decision": "repair",
                "defect_classes": ["target_duality"],
                "repaired_frontier_fields": {
                    "statement": frontier["statement"],
                    "formal_context": copy.deepcopy(frontier["formal_context"]),
                    "positive_target": copy.deepcopy(frontier["positive_target"]),
                    "refutation_target": copy.deepcopy(frontier["refutation_target"]),
                },
                "preservation_audit": {
                    "core_predicate_preserved": True,
                    "assumptions_preserved": True,
                    "scope_preserved": True,
                    "mechanism_claims_not_assumed": True,
                },
                "repair_summary": "Made the logical dual explicit.",
                "rejection_reason": "",
            }

    normalizer = Normalizer()
    monkeypatch.setattr(runner, "run_prover_probe", statement_invalid_once)
    monkeypatch.setattr(runner, "ProblemStatementNormalizer", lambda: normalizer)

    first = runner.run(_args(tmp_path, "--initial-candidates", "1"))
    assert first["semi_open_problem_task_count"] == 0
    assert normalizer.calls == 1

    second = runner.run(
        _args(tmp_path, "--initial-candidates", "1", "--resume")
    )
    candidates = _read(tmp_path / "output" / "research_candidates.jsonl")
    repairs = _read(
        tmp_path / "output" / "work" / "problem_statement_repairs.jsonl"
    )
    assert second["semi_open_problem_task_count"] == 1
    assert probe_calls == 2
    assert normalizer.calls == 1
    assert len(repairs) == 1
    assert candidates[0]["metadata"]["problem_statement_normalization"]["count"] == 1


def test_multi_step_blind_solution_is_quarantined_before_probe_gate(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    original_probe = runner.run_prover_probe

    def resolving_probe(record: dict, **kwargs: object) -> dict:
        probe = original_probe(record, **kwargs)
        blind = next(
            item for item in probe["attempts"] if item["mode"] == "blind"
        )
        blind.update(
            {
                "outcome": "solved",
                "nonroutine_steps": 3,
                "progress_certificate": "A complete three-step derivation.",
            }
        )
        return probe

    monkeypatch.setattr(runner, "run_prover_probe", resolving_probe)
    result = runner.run(_args(tmp_path))

    assert result["semi_open_problem_task_count"] == 0
    assert result["resolution_candidate_count"] == 1


def test_blind_and_refute_receive_only_redacted_prover_view(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    runner.run(_args(tmp_path))
    output = tmp_path / "output"
    task = _read(output / "semi_open_problem_tasks.jsonl")[0]
    paths = runner._artifact_paths(output, output / "work")
    seen_modes: list[str] = []

    def fake_call_llm(prompt: str, payload: dict, **kwargs: object) -> dict:
        del prompt, kwargs
        mode = str(payload["mode"])
        seen_modes.append(mode)
        assert "source_pack_file" not in payload
        assert set(payload["artifact_files"]) == {"prover_view"}
        view = json.loads(
            pathlib.Path(payload["artifact_files"]["prover_view"]).read_text(
                encoding="utf-8"
            )
        )
        serialized = json.dumps(view)
        assert "record_file" not in serialized
        assert "mechanism_bundle_reference" not in serialized
        assert "provenance_refs" not in serialized
        assert "open_obligations" not in view["problem"]
        assert "target_reduction" not in view["problem"]
        assert "difficulty_contract" not in view["problem"]
        assert "value_contract" not in view["problem"]
        return {
            "mode": mode,
            "outcome": (
                "first_step_identified" if mode == "blind" else "no_counterexample"
            ),
            "first_step": "Attack the declared obligation." if mode == "blind" else "",
            "named_bottleneck": "The first nonroutine step visible in the statement.",
            "bottleneck_id": "",
            "counterexample": "",
            "assumption_check": "The prover-facing assumptions were checked.",
            "value_frontier": False,
            "nonroutine_steps": 1,
            "reason": "redacted-view fixture",
        }

    monkeypatch.setattr(critic, "call_llm", fake_call_llm)
    probe = critic.run_prover_probe(
        task,
        dry_run=False,
        source_pack_file=paths["source_pack"],
        artifact_files=runner._agent_files(paths),
        counts={"blind": 1, "refute": 1, "assisted": 0},
        protocol="lean",
    )

    assert seen_modes == ["blind", "refute"]
    assert probe["gate_decision"] == "pass"


def test_frontier_revision_invalidates_and_topologically_reissues_receipts(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    original = joint_agents.MechanismFrontierExplorer
    original_judge = joint_agents.JointMechanismCoverageJudge

    class RequireOneRevision(original_judge):
        calls = 0

        def judge(
            self,
            seed: dict,
            anchor: dict,
            candidate: dict,
            mechanisms: list[dict],
            *,
            attempt: int,
            **kwargs: object,
        ) -> dict:
            self.calls += 1
            if self.calls > 1:
                return super().judge(
                    seed,
                    anchor,
                    candidate,
                    mechanisms,
                    attempt=attempt,
                    **kwargs,
                )
            return normalize_joint_coverage_assessment(
                _insufficient_support_raw(candidate, mechanisms),
                candidate=candidate,
                mechanisms=mechanisms,
                attempt=attempt,
                seed=seed,
                anchor=anchor,
            )

    class ReviseAfterFirstReceipt(original):
        def explore(self, seed: dict, anchor: dict, **kwargs: object) -> dict:
            previous = kwargs.get("previous")
            accepted = (
                (previous or {}).get("mechanism_set", {}).get(
                    "accepted_mechanism_ids", []
                )
                if isinstance(previous, dict)
                else []
            )
            if (
                str(kwargs["candidate_id"]).endswith("root-1")
                and int(kwargs["round_number"]) == 2
                and len(accepted) == 1
            ):
                raw = _candidate_raw(previous, action="revise_frontier")
                raw["frontier"]["scope"] += " The boundary coordinate is fixed."
                mechanism_set = previous["mechanism_set"]
                candidate = normalize_research_candidate(
                    raw,
                    seed=seed,
                    anchor=anchor,
                    candidate_id=str(kwargs["candidate_id"]),
                    round_number=int(kwargs["round_number"]),
                    previous=previous,
                    parent_candidate_ids=list(kwargs.get("parent_candidate_ids", [])),
                    split_count=int(kwargs["split_count"]),
                    final_repairs=int(kwargs["final_repairs"]),
                    mechanism_ids=list(mechanism_set["mechanism_ids"]),
                    accepted_mechanism_ids=list(
                        mechanism_set["accepted_mechanism_ids"]
                    ),
                    rejected_mechanism_ids=list(
                        mechanism_set["rejected_mechanism_ids"]
                    ),
                    pending_mechanism_id="",
                )
                return {
                    "candidate": candidate,
                    "joint_mechanism": None,
                    "split_candidates": [],
                }
            return super().explore(seed, anchor, **kwargs)

    monkeypatch.setattr(runner, "MechanismFrontierExplorer", ReviseAfterFirstReceipt)
    monkeypatch.setattr(
        runner, "JointMechanismCoverageJudge", RequireOneRevision
    )
    result = runner.run(_args(tmp_path))
    output = tmp_path / "output"
    receipts = _read(output / "mechanism_acceptance_receipts.jsonl")
    mechanisms = _read(output / "joint_mechanisms.jsonl")
    accepted = next(
        item
        for item in _read(output / "research_candidates.jsonl")
        if item["status"] == "accepted"
    )

    assert result["semi_open_problem_task_count"] == 1
    assert sorted(item["status"] for item in receipts) == [
        "current",
        "invalidated",
    ]
    assert all(
        mechanism_acceptance_receipt_envelope_errors(item) == []
        for item in receipts
    )
    assert [item["revision"] for item in mechanisms] == [2]
    assert accepted["mechanism_set"]["accepted_mechanism_ids"] == [
        item["id"] for item in mechanisms
    ]
    current_by_mechanism = {
        item["mechanism_reference"]["id"]: item
        for item in receipts
        if item["status"] == "current"
    }
    assert current_by_mechanism[mechanisms[0]["id"]]["dependency_receipt_ids"] == []

    resumed = runner.run(_args(tmp_path, "--resume"))
    assert resumed["semi_open_problem_task_count"] == 1
    assert _read(output / "mechanism_acceptance_receipts.jsonl") == receipts


def test_rejected_first_proposal_allows_independent_alternative_then_dependency(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    original_review = runner.review_joint_mechanism
    original_explorer = joint_agents.MechanismFrontierExplorer
    add_checks = 0

    def reject_first(mechanism: dict, **kwargs: object) -> dict:
        if str(mechanism["id"]).endswith("slot-1::attempt-1"):
            return {
                "decision": "reject_to_memory",
                "stage": "joint_mechanism",
                "decision_reason": "The first proposal is mathematically dominated.",
                "strongest_objection": "Use an independent local certificate.",
            }
        return original_review(mechanism, **kwargs)

    class ReceiptCheckingExplorer(original_explorer):
        def explore(self, *args: object, **kwargs: object) -> dict:
            nonlocal add_checks
            result = super().explore(*args, **kwargs)
            if result["candidate"]["search_control"]["action"] == "add_mechanism":
                add_checks += 1
                dependencies = result["joint_mechanism"][
                    "depends_on_mechanism_ids"
                ]
                receipts = _read(
                    pathlib.Path(
                        kwargs["artifact_files"]["mechanism_acceptance_receipts"]
                    )
                )
                current_ids = {
                    item["mechanism_reference"]["id"]
                    for item in receipts
                    if item["status"] == "current"
                }
                assert set(dependencies) <= current_ids
            return result

    monkeypatch.setattr(runner, "review_joint_mechanism", reject_first)
    monkeypatch.setattr(runner, "MechanismFrontierExplorer", ReceiptCheckingExplorer)
    result = runner.run(_args(tmp_path))
    output = tmp_path / "output"
    mechanisms = _read(output / "joint_mechanisms.jsonl")

    assert result["semi_open_problem_task_count"] == 1
    assert add_checks == 0
    assert mechanisms[0]["status"] == "rejected"
    assert mechanisms[0]["depends_on_mechanism_ids"] == []
    assert mechanisms[1]["status"] == "accepted"
    assert mechanisms[1]["id"].endswith("slot-1::attempt-2")
    assert mechanisms[1]["depends_on_mechanism_ids"] == []


def test_mechanism_gets_exactly_three_repairs_before_rejection(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    original = joint_agents.MechanismFrontierExplorer
    repair_calls = 0
    critic_profiles: list[str] = []

    class StopAfterMechanismReject(original):
        def explore(self, seed: dict, anchor: dict, **kwargs: object) -> dict:
            previous = kwargs.get("previous")
            rejected = (
                (previous or {}).get("mechanism_set", {}).get(
                    "rejected_mechanism_ids", []
                )
                if isinstance(previous, dict)
                else []
            )
            if rejected:
                raw = _candidate_raw(previous, action="reject")
                mechanism_set = previous["mechanism_set"]
                candidate = normalize_research_candidate(
                    raw,
                    seed=seed,
                    anchor=anchor,
                    candidate_id=str(kwargs["candidate_id"]),
                    round_number=int(kwargs["round_number"]),
                    previous=previous,
                    parent_candidate_ids=list(kwargs.get("parent_candidate_ids", [])),
                    split_count=int(kwargs["split_count"]),
                    final_repairs=int(kwargs["final_repairs"]),
                    mechanism_ids=list(mechanism_set["mechanism_ids"]),
                    accepted_mechanism_ids=list(
                        mechanism_set["accepted_mechanism_ids"]
                    ),
                    rejected_mechanism_ids=list(
                        mechanism_set["rejected_mechanism_ids"]
                    ),
                    pending_mechanism_id="",
                )
                return {
                    "candidate": candidate,
                    "joint_mechanism": None,
                    "split_candidates": [],
                }
            return super().explore(seed, anchor, **kwargs)

        def repair_mechanism(self, *args: object, **kwargs: object) -> dict:
            nonlocal repair_calls
            repair_calls += 1
            return super().repair_mechanism(*args, **kwargs)

    def always_repair(mechanism: dict, **kwargs: object) -> dict:
        critic_profiles.append(str(kwargs["profile"]))
        return {
            "decision": "repair",
            "stage": "joint_mechanism",
            "decision_reason": "The local derivation still needs repair.",
            "strongest_objection": "Repair the first nonroutine step.",
            "repair_instructions": ["Recheck the boundary calculation."],
        }

    monkeypatch.setattr(runner, "MechanismFrontierExplorer", StopAfterMechanismReject)
    monkeypatch.setattr(runner, "review_joint_mechanism", always_repair)
    result = runner.run(_args(tmp_path, "--max-mechanism-repairs", "3"))
    output = tmp_path / "output"
    mechanism = _read(output / "joint_mechanisms.jsonl")[0]

    assert result["semi_open_problem_task_count"] == 0
    assert repair_calls == 3
    assert mechanism["revision"] == 4
    assert mechanism["metadata"]["critic_repair_count"] == 3
    assert mechanism["status"] == "rejected"
    assert critic_profiles == [
        "strong_high",
        "strong_xhigh",
        "strong_xhigh",
        "strong_xhigh",
    ]


def test_interrupted_mechanism_critic_resumes_from_the_saved_proposal(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    original_review = runner.review_joint_mechanism

    def interrupt_critic(*args: object, **kwargs: object) -> dict:
        del args, kwargs
        raise KeyboardInterrupt("simulated mechanism critic interruption")

    monkeypatch.setattr(runner, "review_joint_mechanism", interrupt_critic)
    with pytest.raises(KeyboardInterrupt, match="mechanism critic interruption"):
        runner.run(_args(tmp_path))

    output = tmp_path / "output"
    assert len(_read(output / "research_candidates.jsonl")) == 1
    assert len(_read(output / "joint_mechanisms.jsonl")) == 1
    monkeypatch.setattr(runner, "review_joint_mechanism", original_review)

    resumed = runner.run(_args(tmp_path, "--resume"))
    assert resumed["semi_open_problem_task_count"] == 1
    decision_ids = [
        item["id"] for item in _read(output / "work" / "critic_decisions.jsonl")
    ]
    assert len(decision_ids) == len(set(decision_ids))


def test_valid_cached_mechanism_critic_results_are_reused(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    original_record = runner._record_decision
    original_review = runner.review_joint_mechanism

    def interrupt_after_cache(
        decision: dict, record: dict, *args: object, **kwargs: object
    ) -> None:
        if decision.get("stage") == "joint_mechanism":
            raise KeyboardInterrupt("simulated post-cache interruption")
        original_record(decision, record, *args, **kwargs)

    monkeypatch.setattr(runner, "_record_decision", interrupt_after_cache)
    with pytest.raises(KeyboardInterrupt, match="post-cache interruption"):
        runner.run(_args(tmp_path))

    output = tmp_path / "output"
    cache_files = sorted(
        (output / "work" / "joint_attempts").glob(
            "*/mechanism-critic/*/result.json"
        )
    )
    assert cache_files
    cached_inputs = {
        (str(item["record_id"]), str(item["input_revision_hash"]))
        for item in (runner.read_json_file(path) for path in cache_files)
    }
    monkeypatch.setattr(runner, "_record_decision", original_record)

    def reject_cached_rerun(mechanism: dict, **kwargs: object) -> dict:
        binding = (
            str(mechanism.get("id", "")),
            str(mechanism.get("joint_mechanism_revision_hash", "")),
        )
        if binding in cached_inputs:
            raise AssertionError("valid cached critic result was rerun")
        return original_review(mechanism, **kwargs)

    monkeypatch.setattr(runner, "review_joint_mechanism", reject_cached_rerun)
    resumed = runner.run(_args(tmp_path, "--resume"))
    assert resumed["semi_open_problem_task_count"] == 1


def test_forged_cached_mechanism_promote_is_deleted_and_rerun(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    original_record = runner._record_decision
    original_review = runner.review_joint_mechanism

    def interrupt_after_cache(
        decision: dict, record: dict, *args: object, **kwargs: object
    ) -> None:
        if decision.get("stage") == "joint_mechanism":
            raise KeyboardInterrupt("simulated post-cache interruption")
        original_record(decision, record, *args, **kwargs)

    monkeypatch.setattr(runner, "_record_decision", interrupt_after_cache)
    with pytest.raises(KeyboardInterrupt, match="post-cache interruption"):
        runner.run(_args(tmp_path))

    output = tmp_path / "output"
    cache_file = sorted(
        (output / "work" / "joint_attempts").glob(
            "*/mechanism-critic/*/result.json"
        )
    )[0]
    cached = runner.read_json_file(cache_file)
    forged_binding = (
        str(cached["record_id"]),
        str(cached["input_revision_hash"]),
    )
    runner.write_json_file(
        cache_file,
        {
            "decision": "promote",
            "stage": "joint_mechanism",
            "record_id": forged_binding[0],
            "input_revision_hash": forged_binding[1],
            "attempt": 1,
        },
    )
    monkeypatch.setattr(runner, "_record_decision", original_record)

    def require_fresh_review(mechanism: dict, **kwargs: object) -> dict:
        binding = (
            str(mechanism.get("id", "")),
            str(mechanism.get("joint_mechanism_revision_hash", "")),
        )
        if binding == forged_binding:
            assert not cache_file.exists()
            raise RuntimeError("fresh critic review reached")
        return original_review(mechanism, **kwargs)

    monkeypatch.setattr(runner, "review_joint_mechanism", require_fresh_review)
    with pytest.raises(RuntimeError, match="fresh critic review reached"):
        runner.run(_args(tmp_path, "--resume"))
    assert not cache_file.exists()


def test_interrupted_mechanism_repair_resumes_at_the_pending_repair(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    original_explorer = joint_agents.MechanismFrontierExplorer
    original_review = runner.review_joint_mechanism

    def repair_then_promote(mechanism: dict, **kwargs: object) -> dict:
        repair_count = int(
            (mechanism.get("metadata") or {}).get("critic_repair_count", 0) or 0
        )
        if repair_count == 0:
            return {
                "decision": "repair",
                "stage": "joint_mechanism",
                "decision_reason": "One calculation needs repair.",
                "strongest_objection": "Repair the toy calculation.",
                "repair_instructions": ["Recompute the boundary cell."],
            }
        return original_review(mechanism, **kwargs)

    class InterruptingRepair(original_explorer):
        def repair_mechanism(self, *args: object, **kwargs: object) -> dict:
            del args, kwargs
            raise KeyboardInterrupt("simulated mechanism repair interruption")

    monkeypatch.setattr(runner, "review_joint_mechanism", repair_then_promote)
    monkeypatch.setattr(runner, "MechanismFrontierExplorer", InterruptingRepair)
    with pytest.raises(KeyboardInterrupt, match="mechanism repair interruption"):
        runner.run(_args(tmp_path))

    monkeypatch.setattr(runner, "MechanismFrontierExplorer", original_explorer)
    resumed = runner.run(_args(tmp_path, "--resume"))
    output = tmp_path / "output"
    first = _read(output / "joint_mechanisms.jsonl")[0]
    assert resumed["semi_open_problem_task_count"] == 1
    assert first["revision"] == 2
    assert first["metadata"]["critic_repair_count"] == 1


def test_valid_cached_mechanism_repair_is_reused(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    original_review = runner.review_joint_mechanism
    original_parallel = runner._run_joint_parallel_jobs
    original_repair = joint_agents.MechanismFrontierExplorer.repair_mechanism

    def repair_then_promote(mechanism: dict, **kwargs: object) -> dict:
        repair_count = int(
            (mechanism.get("metadata") or {}).get("critic_repair_count", 0) or 0
        )
        if repair_count == 0:
            return {
                "decision": "repair",
                "stage": "joint_mechanism",
                "decision_reason": "One calculation needs repair.",
                "strongest_objection": "Repair the toy calculation.",
                "repair_instructions": ["Recompute the boundary cell."],
            }
        return original_review(mechanism, **kwargs)

    def interrupt_after_repair_cache(
        values: list[object], function: object, *, workers: int, thread_name: str
    ) -> list[object]:
        completed = original_parallel(
            values, function, workers=workers, thread_name=thread_name
        )
        if thread_name == "joint-mechanism-repair":
            raise KeyboardInterrupt("simulated post-repair-cache interruption")
        return completed

    monkeypatch.setattr(runner, "review_joint_mechanism", repair_then_promote)
    monkeypatch.setattr(runner, "_run_joint_parallel_jobs", interrupt_after_repair_cache)
    with pytest.raises(KeyboardInterrupt, match="post-repair-cache interruption"):
        runner.run(_args(tmp_path, "--initial-candidates", "1"))

    output = tmp_path / "output"
    cache_file = next(
        (output / "work" / "joint_attempts").glob(
            "*/mechanism-repair/*/result.json"
        )
    )
    cached = runner.read_json_file(cache_file)
    monkeypatch.setattr(runner, "_run_joint_parallel_jobs", original_parallel)

    def reject_cached_rerun(
        self: object, mechanism: dict, **kwargs: object
    ) -> dict:
        if (
            str(mechanism.get("id", "")) == str(cached.get("id", ""))
            and int(mechanism.get("revision", 0) or 0) + 1
            == int(cached.get("revision", 0) or 0)
        ):
            raise AssertionError("valid cached mechanism repair was rerun")
        return original_repair(self, mechanism, **kwargs)

    monkeypatch.setattr(
        joint_agents.MechanismFrontierExplorer,
        "repair_mechanism",
        reject_cached_rerun,
    )
    resumed = runner.run(
        _args(tmp_path, "--initial-candidates", "1", "--resume")
    )
    assert resumed["semi_open_problem_task_count"] == 1


def test_stale_terminal_mechanism_cache_recovers_normalized_journal(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    original_review = runner.review_joint_mechanism
    original_parallel = runner._run_joint_parallel_jobs

    def repair_then_promote(mechanism: dict, **kwargs: object) -> dict:
        repair_count = int(
            (mechanism.get("metadata") or {}).get("critic_repair_count", 0) or 0
        )
        if repair_count == 0:
            return {
                "decision": "repair",
                "stage": "joint_mechanism",
                "decision_reason": "One calculation needs repair.",
                "strongest_objection": "Repair the toy calculation.",
                "repair_instructions": ["Recompute the boundary cell."],
            }
        return original_review(mechanism, **kwargs)

    def interrupt_after_repair_cache(
        values: list[object], function: object, *, workers: int, thread_name: str
    ) -> list[object]:
        completed = original_parallel(
            values, function, workers=workers, thread_name=thread_name
        )
        if thread_name == "joint-mechanism-repair":
            raise KeyboardInterrupt("simulated post-repair-cache interruption")
        return completed

    monkeypatch.setattr(runner, "review_joint_mechanism", repair_then_promote)
    monkeypatch.setattr(runner, "_run_joint_parallel_jobs", interrupt_after_repair_cache)
    with pytest.raises(KeyboardInterrupt, match="post-repair-cache interruption"):
        runner.run(_args(tmp_path, "--initial-candidates", "1"))

    output = tmp_path / "output"
    cache_file = next(
        (output / "work" / "joint_attempts").glob(
            "*/mechanism-repair/*/result.json"
        )
    )
    current = _read(output / "joint_mechanisms.jsonl")[0]
    runner.write_json_file(cache_file, current)
    monkeypatch.setattr(runner, "_run_joint_parallel_jobs", original_parallel)

    def reject_duplicate_repair(
        self: object, mechanism: dict, **kwargs: object
    ) -> dict:
        del self, mechanism, kwargs
        raise AssertionError("normalized repair result should be reused")

    monkeypatch.setattr(
        joint_agents.MechanismFrontierExplorer,
        "repair_mechanism",
        reject_duplicate_repair,
    )
    result = runner.run(_args(tmp_path, "--initial-candidates", "1", "--resume"))

    assert result["semi_open_problem_task_count"] == 1
    assert cache_file.exists()


def test_interruption_between_receipt_and_candidate_transition_replays_once(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    original_advance = runner._advance_candidate_after_mechanism_acceptance
    interrupted = False

    def interrupt_after_receipt(*args: object, **kwargs: object) -> dict:
        nonlocal interrupted
        if not interrupted:
            interrupted = True
            raise KeyboardInterrupt("simulated receipt transition interruption")
        return original_advance(*args, **kwargs)

    monkeypatch.setattr(
        runner,
        "_advance_candidate_after_mechanism_acceptance",
        interrupt_after_receipt,
    )
    with pytest.raises(KeyboardInterrupt, match="receipt transition interruption"):
        runner.run(_args(tmp_path))

    monkeypatch.setattr(
        runner, "_advance_candidate_after_mechanism_acceptance", original_advance
    )
    resumed = runner.run(_args(tmp_path, "--resume"))
    output = tmp_path / "output"
    decisions = _read(output / "work" / "critic_decisions.jsonl")
    receipts = _read(output / "mechanism_acceptance_receipts.jsonl")

    assert resumed["semi_open_problem_task_count"] == 1
    assert len([item for item in receipts if item["status"] == "current"]) == 1
    assert len({item["id"] for item in decisions}) == len(decisions)


@pytest.mark.parametrize(
    ("filename", "old_schema"),
    [
        ("research_candidates.jsonl", "research_candidate/v2"),
        ("joint_mechanisms.jsonl", "joint_mechanism/v1"),
        ("joint_coverage_assessments.jsonl", "joint_coverage_assessment/v0"),
        ("candidate_challenges.jsonl", "candidate_challenge/v3"),
    ],
)
def test_resume_repairs_tampered_public_joint_artifacts(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    filename: str,
    old_schema: str,
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    runner.run(_args(tmp_path, "--initial-candidates", "1"))
    output = tmp_path / "output"
    path = output / filename
    records = _read(path)
    assert records
    committed = copy.deepcopy(records)
    records[0]["schema_version"] = old_schema
    runner.write_jsonl(path, records)
    (output / "work" / "checkpoint_snapshot.json").unlink(missing_ok=True)
    (output / "work" / "checkpoint_commit.json").unlink(missing_ok=True)

    runner.run(_args(tmp_path, "--initial-candidates", "1", "--resume"))

    assert _read(path) == committed


def test_resume_rebuilds_old_projection_without_model_calls(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    runner.run(_args(tmp_path))
    output = tmp_path / "output"
    projection_files = (
        "target_capability_contracts.jsonl",
        "frontier_items.jsonl",
        "mechanisms.jsonl",
        "mechanism_bundles.jsonl",
        "semi_open_problem_tasks.jsonl",
    )
    for file_index, filename in enumerate(projection_files):
        path = output / filename
        records = _read(path)
        for record in records:
            metadata = record.get("metadata")
            if not isinstance(metadata, dict):
                continue
            if not isinstance(metadata.get("joint_candidate_reference"), dict):
                continue
            if file_index % 3 == 0:
                metadata["compatibility_projection"] = (
                    "joint_frontier_mechanism/v1"
                )
                metadata.pop("projection_semantic_hash", None)
            elif file_index % 3 == 1:
                metadata.pop("compatibility_projection", None)
                metadata.pop("projection_semantic_hash", None)
            else:
                metadata["compatibility_projection"] = (
                    "joint_frontier_mechanism/v2"
                )
                metadata["projection_semantic_hash"] = "stale"
        runner.write_jsonl(path, records)
    (output / "work" / "checkpoint_snapshot.json").unlink()
    (output / "work" / "checkpoint_commit.json").unlink()
    decision_count = len(_read(output / "work" / "critic_decisions.jsonl"))
    receipt_count = len(_read(output / "work" / "promotion_receipts.jsonl"))

    def unexpected_call(*args: object, **kwargs: object) -> dict:
        del args, kwargs
        raise AssertionError("resume projection rebuild must not call a model role")

    monkeypatch.setattr(runner, "run_prover_probe", unexpected_call)
    monkeypatch.setattr(runner, "review_joint_mechanism", unexpected_call)
    monkeypatch.setattr(
        joint_agents.MechanismFrontierExplorer, "explore", unexpected_call
    )
    monkeypatch.setattr(
        joint_agents.MechanismFrontierExplorer,
        "repair_mechanism",
        unexpected_call,
    )
    monkeypatch.setattr(joint_agents.FinalChallenger, "challenge", unexpected_call)

    resumed = runner.run(_args(tmp_path, "--resume"))

    assert resumed["semi_open_problem_task_count"] == 1
    assert len(_read(output / "work" / "critic_decisions.jsonl")) == decision_count
    assert len(_read(output / "work" / "promotion_receipts.jsonl")) == receipt_count
    for filename in projection_files:
        for record in _read(output / filename):
            metadata = record.get("metadata")
            if not isinstance(metadata, dict):
                continue
            if not isinstance(metadata.get("joint_candidate_reference"), dict):
                continue
            assert metadata["compatibility_projection"] == JOINT_PROJECTION_VERSION
            assert metadata["projection_semantic_hash"]


def test_configured_single_mechanism_cap_stops_when_coverage_needs_more(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    original_judge = joint_agents.JointMechanismCoverageJudge

    class AlwaysInsufficientCoverage(original_judge):
        def judge(
            self,
            seed: dict,
            anchor: dict,
            candidate: dict,
            mechanisms: list[dict],
            *,
            attempt: int,
            **kwargs: object,
        ) -> dict:
            del kwargs
            return normalize_joint_coverage_assessment(
                _insufficient_support_raw(candidate, mechanisms),
                candidate=candidate,
                mechanisms=mechanisms,
                attempt=attempt,
                seed=seed,
                anchor=anchor,
            )

    monkeypatch.setattr(
        runner, "JointMechanismCoverageJudge", AlwaysInsufficientCoverage
    )
    result = runner.run(
        _args(tmp_path, "--max-mechanisms-per-candidate", "1")
    )
    output = tmp_path / "output"

    assert result["semi_open_problem_task_count"] == 0
    assert len(_read(output / "joint_mechanisms.jsonl")) == 1
    assert _read(output / "mechanisms.jsonl") == []
    assert _read(output / "mechanism_support_requests.jsonl") == []
    assessments = _read(output / "joint_coverage_assessments.jsonl")
    assert [item["decision"] for item in assessments] == ["insufficient_support"]
    candidate = _read(output / "research_candidates.jsonl")[0]
    assert candidate["status"] == "budget_exhausted"
    assert candidate["metadata"]["terminal_reason"] == (
        "substantive support requires another mechanism but the mechanism budget is exhausted"
    )


def test_single_mechanism_partial_support_skips_more_exploration(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    original = joint_agents.MechanismFrontierExplorer
    explore_calls = 0

    class CountingExplorer(original):
        def explore(self, *args: object, **kwargs: object) -> dict:
            nonlocal explore_calls
            explore_calls += 1
            return super().explore(*args, **kwargs)

    monkeypatch.setattr(runner, "MechanismFrontierExplorer", CountingExplorer)
    result = runner.run(
        _args(
            tmp_path,
            "--initial-candidates",
            "1",
            "--max-mechanisms-per-candidate",
            "1",
        )
    )
    output = tmp_path / "output"
    assessments = _read(output / "joint_coverage_assessments.jsonl")

    assert result["semi_open_problem_task_count"] == 1
    assert explore_calls == 1
    assert len(_read(output / "joint_mechanisms.jsonl")) == 1
    assert [item["decision"] for item in assessments] == [
        "substantive_partial"
    ]
    assert assessments[0]["status"] == "current"


def test_coverage_drives_independent_ingredients_then_multi_parent_merge(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    original_explorer = joint_agents.MechanismFrontierExplorer
    original_judge = joint_agents.JointMechanismCoverageJudge
    explorer_assessment_ids: list[str] = []

    class ThreeStageExplorer(original_explorer):
        def explore(self, *args: object, **kwargs: object) -> dict:
            assessment = kwargs.get("coverage_assessment")
            if isinstance(assessment, dict):
                explorer_assessment_ids.append(str(assessment["id"]))
            result = super().explore(*args, **kwargs)
            mechanism = result.get("joint_mechanism")
            if not isinstance(mechanism, dict):
                return result
            if int(mechanism["proposal_index"]) == 2:
                mechanism["interface"]["requires"] = [
                    copy.deepcopy(item)
                    for item in mechanism["interface"]["requires"]
                    if item.get("kind") == "anchor_assumption"
                ]
                mechanism["interface"]["provides"] = [
                    normalize_joint_capability(
                        {
                            "id": "independent_ingredient_b",
                            "statement": "Independent ingredient B is available.",
                            "kind": "mechanism_output",
                        },
                        default_provenance_refs=[
                            f"joint_mechanism:{mechanism['id']}"
                        ],
                    )
                ]
                mechanism["depends_on_mechanism_ids"] = []
                mechanism["dependency_bindings"] = []
                mechanism["unresolved_input_signature_hashes"] = []
                metadata = dict(mechanism.get("metadata", {}))
                response = dict(metadata.get("coverage_response", {}))
                response["deviation_rationale"] = (
                    "Use an independent ingredient before constructing the merge."
                )
                metadata["coverage_response"] = response
                metadata["coverage_request_rationale"] = response[
                    "deviation_rationale"
                ]
                mechanism["metadata"] = metadata
                _rehash_joint_mechanism(mechanism)
            return result

    class MergeSelectingCoverageJudge(original_judge):
        def judge(
            self,
            seed: dict,
            anchor: dict,
            candidate: dict,
            mechanisms: list[dict],
            *,
            attempt: int,
            **kwargs: object,
        ) -> dict:
            del kwargs
            raw = (
                _insufficient_support_raw(candidate, mechanisms)
                if len(mechanisms) < 3
                else joint_agents._dry_run_coverage_assessment(
                    candidate, mechanisms
                )
            )
            if len(mechanisms) == 3:
                raw["primary_mechanism_id"] = str(mechanisms[-1]["id"])
                raw["composition_steps"] = [
                    {
                        "mechanism_id": str(item["id"]),
                        "composition_claim": (
                            "Build each independent ingredient before applying the merge."
                        ),
                    }
                    for item in mechanisms
                ]
            return normalize_joint_coverage_assessment(
                raw,
                candidate=candidate,
                mechanisms=mechanisms,
                attempt=attempt,
                seed=seed,
                anchor=anchor,
            )

    monkeypatch.setattr(runner, "MechanismFrontierExplorer", ThreeStageExplorer)
    monkeypatch.setattr(
        runner, "JointMechanismCoverageJudge", MergeSelectingCoverageJudge
    )
    result = runner.run(_args(tmp_path, "--initial-candidates", "1"))
    output = tmp_path / "output"
    mechanisms = _read(output / "joint_mechanisms.jsonl")
    assessments = _read(output / "joint_coverage_assessments.jsonl")

    assert result["semi_open_problem_task_count"] == 1
    assert [item["decision"] for item in assessments] == [
        "insufficient_support",
        "insufficient_support",
        "substantive_partial",
    ]
    assert [item["status"] for item in assessments] == [
        "invalidated",
        "invalidated",
        "current",
    ]
    assert explorer_assessment_ids == [
        assessments[0]["id"],
        assessments[1]["id"],
    ]
    assert mechanisms[0]["depends_on_mechanism_ids"] == []
    assert mechanisms[1]["depends_on_mechanism_ids"] == []
    assert mechanisms[2]["depends_on_mechanism_ids"] == [
        mechanisms[0]["id"],
        mechanisms[1]["id"],
    ]
    assert mechanisms[1]["metadata"]["responds_to_coverage_assessment_id"] == (
        assessments[0]["id"]
    )
    assert mechanisms[1]["metadata"]["coverage_response"][
        "deviation_rationale"
    ]
    assert [
        item["mechanism_id"]
        for item in assessments[-1]["composition_steps"]
    ] == [item["id"] for item in mechanisms]


def test_final_repair_invalidates_only_target_and_transitive_descendants() -> None:
    candidate = {
        "id": "candidate-repair",
        "revision": 5,
        "candidate_revision_hash": "candidate-revision",
        "frontier": {"title": "repair fixture"},
        "frontier_signature": "frontier-signature",
        "mechanism_set": {
            "mechanism_ids": ["A", "B", "C"],
            "accepted_mechanism_ids": ["A", "B", "C"],
            "rejected_mechanism_ids": [],
            "pending_mechanism_id": "",
            "primary_mechanism_id": "C",
            "support_mechanism_ids": ["A", "B"],
            "coverage_assessment_reference": {},
        },
        "search_control": {"final_repairs": 0},
        "metadata": {},
        "status": "emit_ready",
    }
    mechanisms = [
        {
            "id": "A",
            "status": "accepted",
            "depends_on_mechanism_ids": [],
            "metadata": {},
        },
        {
            "id": "B",
            "status": "accepted",
            "depends_on_mechanism_ids": [],
            "metadata": {},
        },
        {
            "id": "C",
            "status": "accepted",
            "depends_on_mechanism_ids": ["A", "B"],
            "metadata": {},
        },
    ]
    receipts = [
        {
            "id": f"receipt-{mechanism_id}",
            "candidate_id": candidate["id"],
            "mechanism_reference": {"id": mechanism_id},
            "status": "current",
            "receipt_hash": f"hash-{mechanism_id}",
        }
        for mechanism_id in ("A", "B", "C")
    ]
    artifacts = {
        "joint_mechanisms": mechanisms,
        "mechanism_acceptance_receipts": receipts,
    }
    challenge = {
        "id": "challenge-repair-A",
        "target_mechanism_id": "A",
        "repair_instructions": ["Repair ingredient A without changing B."],
    }

    transitioned = runner._prepare_final_mechanism_repair(
        candidate,
        challenge=challenge,
        artifacts=artifacts,
    )

    mechanism_by_id = {item["id"]: item for item in artifacts["joint_mechanisms"]}
    receipt_status = {
        item["mechanism_reference"]["id"]: item["status"]
        for item in artifacts["mechanism_acceptance_receipts"]
    }
    assert transitioned["mechanism_set"]["accepted_mechanism_ids"] == ["B"]
    assert transitioned["mechanism_set"]["pending_mechanism_id"] == "A"
    assert transitioned["metadata"]["revalidation_queue"] == ["A", "C"]
    assert mechanism_by_id["A"]["status"] == "repairing"
    assert mechanism_by_id["B"]["status"] == "accepted"
    assert mechanism_by_id["C"]["status"] == "needs_revalidation"
    assert receipt_status == {
        "A": "invalidated",
        "B": "current",
        "C": "invalidated",
    }


def test_joint_coverage_review_budget_is_candidate_local_and_terminal(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    original_explorer = joint_agents.MechanismFrontierExplorer
    original_judge = joint_agents.JointMechanismCoverageJudge
    judge_calls = 0

    class NeverClosingExplorer(original_explorer):
        def explore(self, *args: object, **kwargs: object) -> dict:
            result = super().explore(*args, **kwargs)
            mechanism = result.get("joint_mechanism")
            if not isinstance(mechanism, dict):
                return result
            proposal_index = int(mechanism["proposal_index"])
            if proposal_index > 1:
                mechanism["interface"]["requires"] = [
                    copy.deepcopy(item)
                    for item in mechanism["interface"]["requires"]
                    if item.get("kind") == "anchor_assumption"
                ]
                mechanism["interface"]["provides"] = [
                    normalize_joint_capability(
                        {
                            "id": f"independent_{proposal_index}",
                            "statement": (
                                f"Independent nonterminal ingredient {proposal_index}."
                            ),
                            "kind": "mechanism_output",
                        },
                        default_provenance_refs=[
                            f"joint_mechanism:{mechanism['id']}"
                        ],
                    )
                ]
                mechanism["depends_on_mechanism_ids"] = []
                mechanism["dependency_bindings"] = []
                mechanism["unresolved_input_signature_hashes"] = []
                _rehash_joint_mechanism(mechanism)
            return result

    class CountingCoverageJudge(original_judge):
        def judge(
            self,
            seed: dict,
            anchor: dict,
            candidate: dict,
            mechanisms: list[dict],
            *,
            attempt: int,
            **kwargs: object,
        ) -> dict:
            nonlocal judge_calls
            del kwargs
            judge_calls += 1
            return normalize_joint_coverage_assessment(
                _insufficient_support_raw(candidate, mechanisms),
                candidate=candidate,
                mechanisms=mechanisms,
                attempt=attempt,
                seed=seed,
                anchor=anchor,
            )

    monkeypatch.setattr(runner, "MechanismFrontierExplorer", NeverClosingExplorer)
    monkeypatch.setattr(runner, "JointMechanismCoverageJudge", CountingCoverageJudge)
    result = runner.run(
        _args(
            tmp_path,
            "--initial-candidates",
            "1",
            "--max-coverage-reviews",
            "2",
        )
    )
    output = tmp_path / "output"
    candidate = _read(output / "research_candidates.jsonl")[0]
    assessments = _read(output / "joint_coverage_assessments.jsonl")

    assert result["semi_open_problem_task_count"] == 0
    assert judge_calls == 2
    assert len(_read(output / "joint_mechanisms.jsonl")) == 3
    assert [item["decision"] for item in assessments] == [
        "insufficient_support",
        "insufficient_support",
    ]
    assert candidate["status"] == "budget_exhausted"
    assert candidate["metadata"]["terminal_reason"] == (
        "joint coverage review budget exhausted"
    )


@pytest.mark.parametrize(
    (
        "interrupt_stage",
        "expected_mechanisms",
        "expected_assessments",
        "final_decisions",
    ),
    [
        ("pending", 1, 0, ["substantive_partial"]),
        (
            "insufficient",
            1,
            1,
            ["insufficient_support", "substantive_partial"],
        ),
        ("partial", 1, 1, ["substantive_partial"]),
    ],
)
def test_resume_is_idempotent_across_joint_coverage_states(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    interrupt_stage: str,
    expected_mechanisms: int,
    expected_assessments: int,
    final_decisions: list[str],
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    original_explorer = joint_agents.MechanismFrontierExplorer
    original_judge = joint_agents.JointMechanismCoverageJudge
    original_challenger = joint_agents.FinalChallenger

    class InterruptingCoverageJudge(original_judge):
        def judge(self, *args: object, **kwargs: object) -> dict:
            del args, kwargs
            raise KeyboardInterrupt("coverage pending interruption")

    class OneInsufficientCoverageJudge(original_judge):
        def judge(
            self,
            seed: dict,
            anchor: dict,
            candidate: dict,
            mechanisms: list[dict],
            *,
            attempt: int,
            **kwargs: object,
        ) -> dict:
            del kwargs
            return normalize_joint_coverage_assessment(
                _insufficient_support_raw(candidate, mechanisms),
                candidate=candidate,
                mechanisms=mechanisms,
                attempt=attempt,
                seed=seed,
                anchor=anchor,
            )

    class InterruptingInsufficientExplorer(original_explorer):
        def explore(self, *args: object, **kwargs: object) -> dict:
            assessment = kwargs.get("coverage_assessment")
            if isinstance(assessment, dict) and assessment.get("decision") == (
                "insufficient_support"
            ):
                raise KeyboardInterrupt("coverage insufficient interruption")
            return super().explore(*args, **kwargs)

    class InterruptingPartialChallenger(original_challenger):
        def challenge(self, *args: object, **kwargs: object) -> dict:
            del args, kwargs
            raise KeyboardInterrupt("coverage partial interruption")

    if interrupt_stage == "pending":
        monkeypatch.setattr(
            runner, "JointMechanismCoverageJudge", InterruptingCoverageJudge
        )
    elif interrupt_stage == "insufficient":
        monkeypatch.setattr(
            runner, "JointMechanismCoverageJudge", OneInsufficientCoverageJudge
        )
        monkeypatch.setattr(
            runner,
            "MechanismFrontierExplorer",
            InterruptingInsufficientExplorer,
        )
    else:
        monkeypatch.setattr(
            runner, "FinalChallenger", InterruptingPartialChallenger
        )

    with pytest.raises(KeyboardInterrupt, match=f"coverage {interrupt_stage}"):
        runner.run(_args(tmp_path, "--initial-candidates", "1"))

    output = tmp_path / "output"
    assert len(_read(output / "joint_mechanisms.jsonl")) == expected_mechanisms
    assert len(
        _read(output / "joint_coverage_assessments.jsonl")
    ) == expected_assessments

    monkeypatch.setattr(runner, "MechanismFrontierExplorer", original_explorer)
    monkeypatch.setattr(runner, "JointMechanismCoverageJudge", original_judge)
    monkeypatch.setattr(runner, "FinalChallenger", original_challenger)
    resumed = runner.run(
        _args(tmp_path, "--initial-candidates", "1", "--resume")
    )

    mechanisms = _read(output / "joint_mechanisms.jsonl")
    assessments = _read(output / "joint_coverage_assessments.jsonl")
    receipts = _read(output / "mechanism_acceptance_receipts.jsonl")
    challenges = _read(output / "candidate_challenges.jsonl")
    assert resumed["semi_open_problem_task_count"] == 1
    assert len(mechanisms) == len(final_decisions)
    assert len({item["id"] for item in mechanisms}) == len(mechanisms)
    assert [item["decision"] for item in assessments] == final_decisions
    assert len({item["id"] for item in assessments}) == len(assessments)
    assert len({item["id"] for item in receipts}) == len(receipts)
    assert len(challenges) == 1
