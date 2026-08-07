"""Regression tests for mechanism coverage and strict semi-open composition."""

from __future__ import annotations

import json
import os
import pathlib
import copy
import argparse

import pytest

_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
from conjecturer.pipeline import (
    agents,
    critic,
    critic_evidence,
    raw_seed,
    raw_seed_critic,
    runner,
)
from conjecturer.pipeline.contracts import (
    FRONTIER_RESULT_SCHEMA_VERSION,
    PROMOTION_RECEIPT_SCHEMA_VERSION,
    bundle_contract_errors,
    canonical_hash,
    capability_signature_hash,
    frontier_items_from_target_contract,
    frontier_item_reference,
    mechanism_contract_errors,
    normalize_bundle,
    normalize_mechanism,
    normalize_semi_open_problem,
    normalize_support_request,
    normalize_target_capability_contract,
    semi_open_contract_errors,
    support_request_contract_errors,
    target_capability_contract_errors,
)
from conjecturer.pipeline.fixtures import (
    mock_refined_mechanism,
    mock_target_capability_payload,
)
from conjecturer.pipeline.direct_sop import DIRECT_SOP_SCHEMA_VERSION
from conjecturer.pipeline.registry import (
    active_mechanisms_for_seed,
    refresh_dependency_statuses,
)


PRIMITIVE = [
    {
        "id": "raw_recurrence",
        "statement": "the scalar recurrence declared by the raw seed",
        "kind": "primitive",
    }
]


def _read_jsonl(path: pathlib.Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _seed(seed_id: str = "R2") -> dict:
    return {
        "id": seed_id,
        "title": "Endpoint-Decaying Non-Polynomial Schedules",
        "raw_conjecture": "Prove terminal recursion rates despite endpoint degeneration.",
        "source_boundary": {
            "closest_results": [],
            "minimal_delta": "Coordinate convexification plus endpoint-safe comparison.",
            "unsolved_reason": "Global comparison fails near the terminal endpoint.",
            "risks": [],
        },
        "readiness": {
            "route_type": "schedule_comparison",
            "claim_shape": {
                "central_object": "cosine schedule scalar recursion",
                "controlled_quantity": "terminal recursion error",
                "assumption_to_conclusion": "schedule assumptions imply a terminal rate",
                "assumptions": [
                    {
                        "id": "schedule_regular",
                        "statement": "The schedule is nonnegative and follows one cosine half-wave.",
                    }
                ],
            },
            "attack_surface": {
                "bottleneck": "comparison degenerates at the endpoint",
                "toy_case": "one cosine half-wave",
                "failure_tests": [
                    "test the last two iterations",
                    "test the smallest nontrivial horizon",
                ],
            },
        },
        "evidence_ledger": [
            {
                "id": "E1",
                "claim": "test seed",
                "status": "conjectural",
                "source_refs": [],
                "basis": ["test"],
                "supports_fields": ["raw_conjecture", "source_boundary", "readiness"],
                "limits": "fixture",
            }
        ],
    }


def _mechanism_raw(
    mechanism_id: str,
    *,
    proof_object: str,
    key_move: str,
    requires: list,
    provides: list,
) -> dict:
    return {
        **mock_refined_mechanism(_seed()),
        "id": mechanism_id,
        "parent_seed_id": "R2",
        "title": mechanism_id,
        "mechanism_type": "proof_mechanism",
        "mechanism": {
            "statement": f"Statement for {mechanism_id}",
            "bottleneck": "endpoint comparison",
            "proof_object": proof_object,
            "key_move": key_move,
            "nonroutine_delta": f"Nonroutine move for {mechanism_id}",
        },
        "source_boundary": _seed()["source_boundary"],
        "handoff": {"semi_open_seed": "derive the terminal rate", "must_test": ["endpoint"]},
        "checks": {
            "positive_cell": "cosine schedule before the endpoint",
            "obstruction_cell": "terminal compatibility failure",
            "falsification_test": "test a two-step terminal tail",
            "scope_limits": [],
        },
        "interface": {
            "requires": requires,
            "provides": provides,
            "assumptions": [],
            "outputs": [proof_object],
        },
        "compatibility": {
            "supports_mechanism_ids": [],
            "alternative_to": [],
            "incompatible_with": [],
        },
        "evidence_ledger": [
            {
                "id": "E1",
                "claim": f"{mechanism_id} fixture",
                "status": "conjectural",
                "source_refs": [],
                "basis": ["R2"],
                "supports_fields": ["mechanism", "interface"],
                "limits": "fixture",
            }
        ],
    }


def _accepted_mechanism(
    mechanism_id: str,
    *,
    role: str,
    proof_object: str,
    key_move: str,
    requires: list,
    provides: list,
    request: dict | None = None,
    target_capability_contract: dict | None = None,
) -> dict:
    if target_capability_contract is None:
        target_capability_contract = _target_contract(
            required=provides,
            primitives=[item for item in requires if item.get("kind") == "primitive"]
            or PRIMITIVE,
        )
        target_capability_contract["status"] = "frozen"
    raw = _mechanism_raw(
        mechanism_id,
        proof_object=proof_object,
        key_move=key_move,
        requires=requires,
        provides=provides,
    )
    raw["formal_context"] = copy.deepcopy(
        target_capability_contract.get("formal_context", {})
    )
    mechanism = normalize_mechanism(
        raw,
        _seed(),
        role=role,
        support_request=request,
        target_capability_contract=target_capability_contract,
    )
    mechanism["status"] = "accepted"
    return mechanism


def _promote_raw(record, **kwargs) -> dict:
    return {
        "decision": "promote",
        "stage": "raw_seed",
        "record_id": record["id"],
        "promote_rationale": "fixture raw seed accepted",
        "decision_reason": "fixture raw seed accepted",
    }


def _valid_critic_promotion(stage: str, payload: dict) -> dict:
    decision = "sufficient" if stage == "mechanism_coverage" else "promote"
    result = {
        "decision": decision,
        "stage": stage,
        "record_id": payload["record_id"],
        "input_revision_hash": payload["input_revision_hash"],
        "attempt": payload["attempt"],
        "repair_instructions": [],
        "blocking_findings": [],
        "warnings_to_carry": [],
        "decision_reason": "All required audits passed.",
        "promote_rationale": "The reviewed artifact satisfies the frozen contract.",
        "strongest_objection": "",
        "target_stage": "",
        "target_mechanism_ids": [],
        "preserve_mechanism_ids": [],
        "missing_capabilities": [],
        "support_requests": [],
    }
    for field, (_, required) in critic._AUDIT_SCHEMAS[stage].items():
        result[field] = {
            "outcome": critic._PROMOTION_AUDIT_OUTCOMES[stage][field],
            **{
                key: (
                    [
                        {
                            "id": f"{stage}:{field}:{key}:fixture",
                            "record_id": str(payload["record_id"]),
                        }
                    ]
                    if value_type is list
                    and (field, key)
                    in critic._PROMOTION_NONEMPTY_AUDIT_ARRAYS.get(stage, set())
                    else ([] if value_type is list else f"{stage}:{field}:{key}:fixture")
                )
                for key, value_type in required.items()
            },
        }
    return result


def _target_contract(
    seed: dict | None = None,
    *,
    required: list[dict] | None = None,
    primitives: list[dict] | None = None,
    previous: dict | None = None,
) -> dict:
    seed = seed or _seed()
    proof_object = str(mock_refined_mechanism(seed)["mechanism"]["proof_object"])
    revision = int((previous or {}).get("revision", 0) or 0) + 1
    payload = mock_target_capability_payload(
        seed,
        proof_object=proof_object,
        revision=revision,
        primitive_capabilities=primitives or PRIMITIVE,
        required_capabilities=required
        or [
            {
                "id": "primary_core",
                "statement": proof_object,
                "kind": "mechanism_output",
            }
        ],
    )
    first_primitive = payload["primitive_capabilities"][0]
    payload["formal_context"]["assumptions"] = [
        {
            "id": "raw_seed_assumption",
            "statement": first_primitive["statement"],
            "mathematical_type": "assumption",
            "domain": str(first_primitive.get("domain", "")),
            "quantifiers": list(first_primitive.get("quantifiers", [])),
            "provenance_refs": list(first_primitive["provenance_refs"]),
        }
    ]
    contract = normalize_target_capability_contract(
        payload,
        seed=seed,
        previous=previous,
    )
    return contract


def _target_contract_with_gap(seed: dict, *, previous: dict | None = None, **kwargs) -> dict:
    del kwargs
    primary = str(mock_refined_mechanism(seed)["mechanism"]["proof_object"])
    return _target_contract(
        seed,
        previous=previous,
        primitives=[
            {
                "id": "raw_seed_primitives",
                "statement": "the primitive assumptions declared by the raw seed",
                "kind": "primitive",
            }
        ],
        required=[
            {"id": "primary_core", "statement": primary, "kind": "mechanism_output"},
            {
                "id": "terminal_extension",
                "statement": "extend the prefix estimate through the endpoint",
                "kind": "mechanism_output",
            },
        ],
    )


def _conditional_target_contract(
    seed: dict, *, previous: dict | None = None, **kwargs
) -> dict:
    del kwargs
    revision = int((previous or {}).get("revision", 0) or 0) + 1
    primary = str(mock_refined_mechanism(seed)["mechanism"]["proof_object"])
    payload = mock_target_capability_payload(
        seed,
        revision=revision,
        required_capabilities=[
            {
                "id": "primary_core",
                "statement": primary,
                "kind": "mechanism_output",
            },
            {
                "id": "terminal_extension",
                "statement": "an endpoint-safe extension",
                "kind": "mechanism_output",
            },
        ],
    )
    first_output = copy.deepcopy(payload["open_obligations"][0]["outputs"][0])
    payload["open_obligations"][1]["inputs"] = [first_output]
    for edge in payload["target_reduction"]["edges"]:
        if edge.get("conclusion") == "terminal_extension":
            edge["premises"] = ["primary_core"]
            edge["statement"] = "Derive the endpoint extension from the local coordinate."
    return normalize_target_capability_contract(payload, seed=seed, previous=previous)


def _result_input(frontier: dict, task: dict, *, outcome: str = "proved") -> dict:
    return {
        "id": f"result::{frontier['id']}::{outcome}",
        "schema_version": FRONTIER_RESULT_SCHEMA_VERSION,
        "raw_seed_id": task["raw_seed_reference"]["id"],
        "frontier_item_reference": frontier_item_reference(frontier),
        "semi_open_problem_reference": {
            "id": task["id"],
            "revision": int(task.get("revision", 0) or 0),
            "revision_hash": task["semi_open_revision_hash"],
        },
        "outcome": outcome,
        "validation_summary": "Fixture prover checked the local target and its declared boundary cases.",
        "evidence_refs": ["fixture:checked-proof"],
    }


def _coverage_plan(
    seed: dict,
    primary: dict,
    mechanisms: list[dict],
    previous=None,
    target_capability_contract=None,
) -> dict:
    supports = [
        item
        for item in mechanisms
        if item.get("role") == "support" and item.get("status") == "accepted"
    ]
    selected = [primary, *supports[:1]]
    gap = {
        "id": "terminal_extension",
        "statement": "extend the prefix estimate through the endpoint",
        "kind": "mechanism_output",
    }
    required = [*primary["interface"]["provides"], gap]
    return normalize_bundle(
        {
            "supporting_mechanism_ids": [item["id"] for item in selected[1:]],
            "composition_steps": [
                {
                    "mechanism_id": item["id"],
                    "composition_claim": "Expose this accepted mechanism output to the next edge.",
                }
                for item in selected
            ],
            "compatibility_obligations": ["Outputs must precede all nonprimitive uses."],
            "coverage_assessment": {
                "target_bottleneck": "endpoint comparison",
                "target_claim_shape": "a terminal recursion rate",
                "required_capabilities": required,
                "routine_theoremization_obligations": ["Instantiate the raw recurrence."],
                "sufficiency_rationale": (
                    "The endpoint extension is available."
                    if supports
                    else "The endpoint extension is still missing."
                ),
                "planner_decision": (
                    "substantive_partial" if supports else "insufficient_support"
                ),
            },
            "evidence_ledger": [
                {
                    "id": "E1",
                    "claim": "Coverage follows from declared interfaces.",
                    "status": "directly_derived",
                    "source_refs": [],
                    "basis": [item["id"] for item in selected],
                    "supports_fields": ["coverage_assessment", "composition_steps"],
                    "limits": "Coverage is not a proof.",
                }
            ],
        },
        seed=seed,
        primary=primary,
        mechanisms=mechanisms,
        previous=previous,
        target_capability_contract=target_capability_contract,
    )


def _singleton_bundle(
    seed: dict,
    mechanism: dict,
    *,
    target_capability_contract: dict | None = None,
) -> dict:
    target_capability_contract = target_capability_contract or _target_contract(
        seed,
        primitives=[
            item
            for item in mechanism.get("interface", {}).get("requires", [])
            if item.get("kind") == "primitive"
        ]
        or PRIMITIVE,
        required=list(mechanism.get("interface", {}).get("provides", [])),
    )
    target_capability_contract["status"] = "frozen"
    bundle = normalize_bundle(
        {
            "supporting_mechanism_ids": [],
            "composition_steps": [
                {
                    "mechanism_id": mechanism["id"],
                    "composition_claim": "Apply the accepted primary interface.",
                }
            ],
            "compatibility_obligations": [
                "Every consumed capability is available before the primary step."
            ],
            "coverage_assessment": {
                "target_bottleneck": mechanism["mechanism"]["bottleneck"],
                "routine_theoremization_obligations": [
                    "Project the provided capability to the frozen target."
                ],
                "sufficiency_rationale": "The primary provides every frozen target requirement.",
                "planner_decision": "substantive_partial",
            },
            "evidence_ledger": [
                {
                    "id": "E1",
                    "claim": "The singleton coverage follows from the accepted interface.",
                    "status": "directly_derived",
                    "source_refs": [],
                    "basis": [mechanism["id"]],
                    "supports_fields": ["coverage_assessment", "composition_steps"],
                    "limits": "Test fixture only.",
                }
            ],
        },
        seed=seed,
        primary=mechanism,
        mechanisms=[mechanism],
        target_capability_contract=target_capability_contract,
    )
    bundle["status"] = "frozen"
    return bundle


def test_dry_run_preserves_explorer_chain_and_builds_direct_sop(
    tmp_path: pathlib.Path, monkeypatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    output = tmp_path / "run"
    result = runner.run(
        runner.parse_args(
            [
                "--dry-run",
                "--quiet",
                "--disable-memory",
                "--request-delay",
                "0",
                "--max-sops-per-seed",
                "1",
                "--max-sops-total",
                "1",
                "--source",
                str(tmp_path),
                "--output-dir",
                str(output),
            ]
        )
    )

    joint_mechanisms = _read_jsonl(output / "joint_mechanisms.jsonl")
    legacy_mechanisms = _read_jsonl(output / "mechanisms.jsonl")
    target_contracts = _read_jsonl(output / "target_capability_contracts.jsonl")
    bundles = _read_jsonl(output / "mechanism_bundles.jsonl")
    tasks = _read_jsonl(output / "semi_open_problem_tasks.jsonl")
    manifest = json.loads(
        (output / "work" / "run_manifest.json").read_text(encoding="utf-8")
    )

    assert result["completed_raw_seed_count"] == 1
    assert len(joint_mechanisms) == 1
    assert joint_mechanisms[0]["schema_version"] == "joint_mechanism/v4"
    assert joint_mechanisms[0]["status"] == "accepted"
    assert target_contracts == []
    assert legacy_mechanisms == []
    requests = _read_jsonl(output / "mechanism_support_requests.jsonl")
    assert requests == []
    assert bundles == []
    assert tasks[0]["schema_version"] == DIRECT_SOP_SCHEMA_VERSION
    assert tasks[0]["status"] == "accepted"
    assert tasks[0]["supporting_joint_mechanisms"][0]["id"] == (
        joint_mechanisms[0]["id"]
    )
    assert tasks[0]["positive_target"]["statement"]
    assert tasks[0]["refutation_target"]["statement"]
    assert tasks[0]["refutation_target"]["id"] != tasks[0]["positive_target"]["id"]
    assert manifest["critic_rollout"] == "lean"
    assert manifest["llm_calls"]["total"] == 0
    assert manifest["lean_clean_path_call_budget"]["expected_calls"] == 12
    assert manifest["lean_clean_path_call_budget"]["role_keys"].count(
        "joint_mechanism_coverage_judge"
    ) == 2


def test_rejected_joint_projection_is_removed_from_compatibility_artifacts() -> None:
    artifacts = runner._empty_artifacts()
    projected = {
        "target_capability_contract": {"id": "target-loser"},
        "frontier_item": {"id": "frontier-loser"},
        "mechanisms": [{"id": "mechanism-loser-1"}, {"id": "mechanism-loser-2"}],
        "mechanism_support_requests": [{"id": "request-loser"}],
        "mechanism_bundle": {"id": "bundle-loser"},
        "semi_open_problem": {"id": "task-loser"},
    }
    survivors = {
        "target_capability_contracts": {"id": "target-winner"},
        "frontier_items": {"id": "frontier-winner"},
        "mechanisms": {"id": "mechanism-winner"},
        "mechanism_support_requests": {"id": "request-winner"},
        "mechanism_bundles": {"id": "bundle-winner"},
        "semi_open_problem_tasks": {"id": "task-winner"},
    }
    for kind, survivor in survivors.items():
        artifacts[kind] = [survivor]
    artifacts["target_capability_contracts"].append(
        projected["target_capability_contract"]
    )
    artifacts["frontier_items"].append(projected["frontier_item"])
    artifacts["mechanisms"].extend(projected["mechanisms"])
    artifacts["mechanism_support_requests"].extend(
        projected["mechanism_support_requests"]
    )
    artifacts["mechanism_bundles"].append(projected["mechanism_bundle"])
    artifacts["semi_open_problem_tasks"].append(projected["semi_open_problem"])
    artifacts["mechanism_relations"] = [
        {
            "id": "loser-relation",
            "source_mechanism_id": "mechanism-loser-1",
            "target_mechanism_id": "mechanism-loser-2",
        },
        {
            "id": "winner-relation",
            "source_mechanism_id": "mechanism-winner",
            "target_mechanism_id": "mechanism-winner",
        },
    ]

    runner._invalidate_joint_projection(
        projected,
        artifacts=artifacts,
        reason="output budget exceeded",
        preserve_task={"id": "task-loser", "status": "invalidated"},
    )

    for kind, survivor in survivors.items():
        assert artifacts[kind] == [survivor]
    assert artifacts["mechanism_relations"] == [
        {
            "id": "winner-relation",
            "source_mechanism_id": "mechanism-winner",
            "target_mechanism_id": "mechanism-winner",
        }
    ]


def _removed_staged_test_lean_clean_path_uses_exactly_eleven_model_calls(
    tmp_path: pathlib.Path, monkeypatch
) -> None:
    seed = _seed()
    source = tmp_path / "source"
    source.mkdir()
    output = tmp_path / "lean-clean"
    calls: list[str] = []

    def latest(payload: dict, key: str) -> dict:
        records = _read_jsonl(pathlib.Path(payload["artifact_files"][key]))
        assert records, key
        return records[-1]

    def grouped_raw_result(payload: dict) -> dict:
        dimensions = list(payload["attack_dimensions"])
        items = []
        for dimension in dimensions:
            attack = (
                "Take the smallest boundary instance n=2, verify every primitive "
                "assumption is nonnegative and holds, compute the target residual "
                "and inequality slack explicitly, and test whether the claimed "
                "rate or mechanism fails at the endpoint. "
            ) * 2
            items.append(
                {
                    "selected_dimension": dimension,
                    "verdict": "survives_deep_attack",
                    "attack_attempt": attack,
                    "failed_step": "No failed step was found.",
                    "failed_inequality_or_test": "The computed target test passed.",
                    "minimal_repair": "No repair is required.",
                    "confidence": "high",
                    "warnings_to_carry": [],
                }
            )
        return {
            "stage": "raw_seed",
            "record_id": seed["id"],
            "review_group": payload["review_group"],
            "dimension_results": items,
        }

    def fake_call(prompt, payload, system_prompt=None, *, role_key="", profile=""):
        del prompt, system_prompt, profile
        calls.append(role_key)
        if role_key == "raw_seed_generate":
            return {"raw_seed": copy.deepcopy(seed)}
        if role_key in {"critic_raw_math", "critic_raw_research"}:
            return grouped_raw_result(payload)
        if role_key == "target_capability_plan":
            return agents.TargetCapabilityPlanner().plan(
                seed,
                previous=None,
                artifact_files={},
                dry_run=True,
                source_pack_file=source,
            )
        if role_key == "critic_mechanism":
            return _valid_critic_promotion(str(payload["stage"]), payload)
        if role_key == "frontier_architect":
            target = latest(payload, "target_capability_contracts")
            items = frontier_items_from_target_contract(seed, target, limit=12)
            return {
                "frontier_items": items,
                "selected_frontier_id": items[0]["id"],
                "architect_audit": {
                    "primitive_registry": "valid",
                    "partition": "bounded",
                    "priority_rationale": "Single clean-path frontier.",
                },
            }
        if role_key == "mechanism_primary_generate":
            target = latest(payload, "target_capability_contracts")
            frontier = latest(payload, "frontier_items")
            return agents.MechanismExplorer().generate_primary(
                seed,
                candidate_id=str(payload["primary_candidate_id"]),
                candidate_index=int(payload["primary_candidate_index"]),
                target_capability_contract=target,
                frontier_item=frontier,
                artifact_files={},
                dry_run=True,
                source_pack_file=source,
            )
        if role_key == "coverage_architect":
            target = latest(payload, "target_capability_contracts")
            frontier = latest(payload, "frontier_items")
            mechanisms = _read_jsonl(
                pathlib.Path(payload["artifact_files"]["mechanisms"])
            )
            primary = next(
                item for item in reversed(mechanisms) if item.get("status") == "accepted"
            )
            bundle = agents.MechanismCoveragePlanner().plan(
                seed,
                primary,
                [primary],
                target_capability_contract=target,
                frontier_item=frontier,
                previous=None,
                artifact_files={},
                dry_run=True,
                source_pack_file=source,
            )
            return {
                **bundle,
                "decision": "sufficient",
                "decision_reason": "The singleton interface closes the local target.",
                "strongest_objection": "",
                "frontier_splits": [],
                "semantic_reduction_audit": {
                    "outcome": "sufficient",
                    "checked_reduction": "The required capability is provided.",
                },
            }
        if role_key == "semi_open_compose":
            target = latest(payload, "target_capability_contracts")
            frontier = latest(payload, "frontier_items")
            mechanisms = _read_jsonl(
                pathlib.Path(payload["artifact_files"]["mechanisms"])
            )
            primary = next(
                item for item in reversed(mechanisms) if item.get("status") == "accepted"
            )
            bundle = latest(payload, "mechanism_bundles")
            return agents.SemiOpenComposer().generate(
                seed,
                bundle,
                [primary],
                target_capability_contract=target,
                frontier_item=frontier,
                artifact_files={},
                dry_run=True,
                source_pack_file=source,
            )
        if role_key in {"prover_probe_blind", "prover_probe_refute"}:
            task = latest(payload, "semi_open_problem_tasks")
            bottleneck_id = str(task["open_obligations"][0]["id"])
            mode = "blind" if role_key.endswith("blind") else "refute"
            return {
                "mode": mode,
                "outcome": (
                    "first_step_identified" if mode == "blind" else "no_counterexample"
                ),
                "first_step": (
                    "Attack the declared open obligation." if mode == "blind" else ""
                ),
                "named_bottleneck": str(
                    task["difficulty_contract"]["expected_bottleneck"]
                ),
                "bottleneck_id": bottleneck_id,
                "counterexample": "",
                "assumption_check": "All declared assumptions were checked.",
                "value_frontier": False,
                "nonroutine_steps": 2,
                "reason": "Clean-path probe fixture.",
            }
        raise AssertionError(f"unexpected model role: {role_key}")

    monkeypatch.setattr(runner, "require_local_file_capable_provider", lambda *_: None)
    monkeypatch.setattr(raw_seed, "call_llm", fake_call)
    monkeypatch.setattr(raw_seed_critic, "call_llm", fake_call)
    monkeypatch.setattr(agents, "call_llm", fake_call)
    monkeypatch.setattr(critic, "call_llm", fake_call)

    result = runner.run(
        runner.parse_args(
            [
                "--quiet",
                "--disable-memory",
                "--critic-rollout",
                "lean",
                "--retrieval-mode",
                "pack_only",
                "--request-delay",
                "0",
                "--source",
                str(source),
                "--output-dir",
                str(output),
            ]
        )
    )

    assert result["completed_raw_seed_count"] == 1
    assert calls == list(runner.LEAN_CLEAN_PATH_ROLE_KEYS)
    assert len(calls) == 11
    assert len(_read_jsonl(output / "mechanisms.jsonl")) == 2
    assert calls.count("frontier_architect") == 1
    assert calls.count("coverage_architect") == 1


@pytest.mark.parametrize(
    ("rollout", "protocol", "counts"),
    [
        ("lean", "lean", {"blind": 1, "refute": 1, "assisted": 0}),
        ("shadow", "lean", {"blind": 1, "refute": 1, "assisted": 0}),
    ],
)
def test_rollout_modes_select_the_expected_probe_protocol(
    tmp_path: pathlib.Path,
    monkeypatch,
    rollout: str,
    protocol: str,
    counts: dict[str, int],
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    output = tmp_path / rollout

    result = runner.run(
        runner.parse_args(
            [
                "--dry-run",
                "--quiet",
                "--disable-memory",
                "--critic-rollout",
                rollout,
                "--request-delay",
                "0",
                "--source",
                str(tmp_path),
                "--output-dir",
                str(output),
            ]
        )
    )
    task = _read_jsonl(output / "semi_open_problem_tasks.jsonl")[0]
    manifest = json.loads(
        (output / "work" / "run_manifest.json").read_text(encoding="utf-8")
    )

    assert result["completed_raw_seed_count"] == 1
    assert task["prover_probe"]["protocol"] == protocol
    assert task["prover_probe"]["requested_counts"] == counts
    assert manifest["critic_rollout"] == rollout


def test_legacy_raw_critic_rollout_is_not_a_public_cli_mode() -> None:
    with pytest.raises(SystemExit):
        runner.parse_args(["--critic-rollout", "legacy"])


def test_raw_seed_gate_mode_defaults_to_research_and_allows_recovery() -> None:
    assert runner.parse_args([]).raw_seed_gate_mode == "research_novelty"
    assert (
        runner.parse_args(
            ["--raw-seed-gate-mode", "benchmark_recovery"]
        ).raw_seed_gate_mode
        == "benchmark_recovery"
    )


def _removed_staged_test_coverage_planner_adds_one_targeted_support_then_stops(
    tmp_path: pathlib.Path, monkeypatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    monkeypatch.setattr(
        agents.TargetCapabilityPlanner,
        "plan",
        lambda self, seed, previous=None, **kwargs: _target_contract_with_gap(
            seed, previous=previous
        ),
    )
    output = tmp_path / "support"

    result = runner.run(
        runner.parse_args(
            [
                "--dry-run",
                "--quiet",
                "--disable-memory",
                "--request-delay",
                "0",
                "--source",
                str(tmp_path),
                "--output-dir",
                str(output),
            ]
        )
    )

    mechanisms = _read_jsonl(output / "mechanisms.jsonl")
    requests = _read_jsonl(output / "mechanism_support_requests.jsonl")
    bundles = _read_jsonl(output / "mechanism_bundles.jsonl")
    assert result["completed_raw_seed_count"] == 1
    assert [item["role"] for item in mechanisms] == ["primary", "primary", "support"]
    assert len(requests) == 1
    assert requests[0]["status"] == "fulfilled"
    assert requests[0]["expected_outputs"][0]["id"] == "terminal_extension"
    assert [bundle["status"] for bundle in bundles] == ["frozen", "frozen"]
    assert [len(bundle["supporting_mechanism_ids"]) for bundle in bundles] == [0, 1]
    assert result["semi_open_problem_task_count"] == 2


def test_llm_call_summary_aggregates_role_profile_and_model_effort() -> None:
    events = [
        {
            "schema_version": "retrieval_event/v1",
            "role_key": "frontier_architect",
            "profile": "strong_xhigh",
            "model": "gpt-5.6-sol",
            "reasoning_effort": "xhigh",
            "call_status": "succeeded",
        },
        {
            "schema_version": "retrieval_event/v1",
            "role_key": "coverage_architect",
            "profile": "strong_xhigh",
            "model": "gpt-5.6-sol",
            "reasoning_effort": "xhigh",
            "call_status": "failed",
        },
        {
            "schema_version": "retrieval_event/v1",
            "role_key": "semi_open_compose",
            "profile": "contract_xhigh",
            "model": "gpt-5.5",
            "reasoning_effort": "xhigh",
            "call_status": "succeeded",
        },
        {"schema_version": "unrelated/v1"},
    ]

    summary = runner._summarize_llm_calls(events)

    assert summary["total"] == 3
    assert summary["by_status"] == {"failed": 1, "succeeded": 2}
    assert summary["by_profile"] == {"contract_xhigh": 1, "strong_xhigh": 2}
    assert summary["by_model_and_effort"] == {
        "gpt-5.5::xhigh": 1,
        "gpt-5.6-sol::xhigh": 2,
    }


def _removed_staged_test_zero_support_budget_fails_only_when_coverage_has_a_gap(
    tmp_path: pathlib.Path, monkeypatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    monkeypatch.setattr(
        agents.TargetCapabilityPlanner,
        "plan",
        lambda self, seed, previous=None, **kwargs: _target_contract_with_gap(
            seed, previous=previous
        ),
    )
    output = tmp_path / "budget"
    result = runner.run(
        runner.parse_args(
            [
                "--dry-run",
                "--quiet",
                "--disable-memory",
                "--request-delay",
                "0",
                "--max-support-mechanisms",
                "0",
                "--source",
                str(tmp_path),
                "--output-dir",
                str(output),
            ]
        )
    )

    state = _read_jsonl(output / "work" / "branch_states.jsonl")[0]
    assert result["semi_open_problem_task_count"] == 1
    assert state["status"] == "complete"
    assert [
        item["state"]
        for item in _read_jsonl(output / "program_coverage.jsonl")[0]["frontiers"]
    ] == ["task_emitted", "exhausted"]
    assert any(
        bundle["status"] == "rejected"
        for bundle in _read_jsonl(output / "mechanism_bundles.jsonl")
    )


def _removed_staged_test_task_budget_can_expand_on_resume(
    tmp_path: pathlib.Path, monkeypatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    monkeypatch.setattr(
        agents.TargetCapabilityPlanner,
        "plan",
        lambda self, seed, previous=None, **kwargs: _target_contract_with_gap(
            seed, previous=previous
        ),
    )
    output = tmp_path / "task-budget"
    base = [
        "--dry-run",
        "--quiet",
        "--disable-memory",
        "--request-delay",
        "0",
        "--source",
        str(tmp_path),
        "--output-dir",
        str(output),
    ]

    first = runner.run(
        runner.parse_args([*base, "--max-semi-open-tasks-per-seed", "1"])
    )
    resumed = runner.run(
        runner.parse_args(
            [*base, "--resume", "--max-semi-open-tasks-per-seed", "2"]
        )
    )

    assert first["semi_open_problem_task_count"] == 1
    assert resumed["semi_open_problem_task_count"] == 2
    assert len(_read_jsonl(output / "frontier_items.jsonl")) == 2
    assert len(_read_jsonl(output / "semi_open_problem_tasks.jsonl")) == 2


def _removed_staged_test_frontier_result_unlocks_conditional_sibling(
    tmp_path: pathlib.Path, monkeypatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    monkeypatch.setattr(
        agents.TargetCapabilityPlanner,
        "plan",
        lambda self, seed, previous=None, **kwargs: _conditional_target_contract(
            seed, previous=previous
        ),
    )
    output = tmp_path / "conditional"
    base = [
        "--dry-run",
        "--quiet",
        "--disable-memory",
        "--request-delay",
        "0",
        "--source",
        str(tmp_path),
        "--output-dir",
        str(output),
    ]
    first = runner.run(runner.parse_args(base))
    frontiers = _read_jsonl(output / "frontier_items.jsonl")
    tasks = _read_jsonl(output / "semi_open_problem_tasks.jsonl")
    coverage = _read_jsonl(output / "program_coverage.jsonl")[0]

    assert first["semi_open_problem_task_count"] == 1
    assert [item["state"] for item in coverage["frontiers"]] == [
        "task_emitted",
        "blocked",
    ]
    first_frontier = next(
        item
        for item in frontiers
        if item["local_target_capabilities"][0]["id"] == "primary_core"
    )
    result_file = output / "work" / "frontier_results_input.jsonl"
    result_file.write_text(
        json.dumps(_result_input(first_frontier, tasks[0])) + "\n",
        encoding="utf-8",
    )

    resumed = runner.run(
        runner.parse_args(
            [*base, "--resume", "--frontier-results", str(result_file)]
        )
    )
    coverage = _read_jsonl(output / "program_coverage.jsonl")[0]

    assert resumed["semi_open_problem_task_count"] == 2
    assert len(
        [
            item
            for item in _read_jsonl(output / "frontier_results.jsonl")
            if item["status"] == "accepted"
        ]
    ) == 1
    assert [item["state"] for item in coverage["frontiers"]] == [
        "established",
        "task_emitted",
    ]


def _removed_staged_test_stale_frontier_result_is_rejected_without_effects(
    tmp_path: pathlib.Path, monkeypatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    output = tmp_path / "stale-result"
    base = [
        "--dry-run",
        "--quiet",
        "--disable-memory",
        "--request-delay",
        "0",
        "--source",
        str(tmp_path),
        "--output-dir",
        str(output),
    ]
    runner.run(runner.parse_args(base))
    frontier = _read_jsonl(output / "frontier_items.jsonl")[0]
    task = _read_jsonl(output / "semi_open_problem_tasks.jsonl")[0]
    forged = _result_input(frontier, task)
    forged["frontier_item_reference"]["revision_hash"] = "0" * 64
    result_file = output / "work" / "forged_results.jsonl"
    result_file.write_text(json.dumps(forged) + "\n", encoding="utf-8")

    runner.run(
        runner.parse_args(
            [*base, "--resume", "--frontier-results", str(result_file)]
        )
    )
    results = _read_jsonl(output / "frontier_results.jsonl")
    coverage = _read_jsonl(output / "program_coverage.jsonl")[0]

    assert len(results) == 1 and results[0]["status"] == "rejected"
    assert "stale or forged" in results[0]["rejection_reason"]
    assert coverage["established_capability_ids"] == []


def _removed_staged_test_needs_split_creates_reviewed_child_frontier(
    tmp_path: pathlib.Path, monkeypatch
) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    original_review = runner._review_coverage_loop
    split_parent_ids: set[str] = set()

    def split_once(record, **kwargs):
        frontier = kwargs["frontier_item"]
        frontier_id = str(frontier["id"])
        if int(frontier.get("depth", 0) or 0) == 0 and frontier_id not in split_parent_ids:
            split_parent_ids.add(frontier_id)
            return {
                "status": "needs_split",
                "record": record,
                "decision": {
                    "decision": "needs_split",
                    "decision_reason": "The local target still contains two proof scales.",
                    "frontier_splits": [{"id": f"{frontier_id}::child"}],
                },
            }
        return original_review(record, **kwargs)

    monkeypatch.setattr(runner, "_review_coverage_loop", split_once)
    output = tmp_path / "split"
    result = runner.run(
        runner.parse_args(
            [
                "--dry-run",
                "--quiet",
                "--disable-memory",
                "--critic-rollout",
                "legacy",
                "--request-delay",
                "0",
                "--source",
                str(tmp_path),
                "--output-dir",
                str(output),
            ]
        )
    )
    frontiers = _read_jsonl(output / "frontier_items.jsonl")
    states = _read_jsonl(output / "work" / "frontier_states.jsonl")

    assert result["semi_open_problem_task_count"] == 1
    assert [item["depth"] for item in frontiers] == [0, 1]
    assert frontiers[1]["parent_frontier_item_ids"] == [frontiers[0]["id"]]
    assert [item["status"] for item in states] == ["exhausted", "task_emitted"]


def test_frontier_revision_invalidation_preserves_sibling_lineage() -> None:
    artifacts = runner._empty_artifacts()
    artifacts["frontier_items"] = [
        {"id": "A", "status": "frozen", "parent_frontier_item_ids": []},
        {"id": "A.child", "status": "frozen", "parent_frontier_item_ids": ["A"]},
        {"id": "B", "status": "frozen", "parent_frontier_item_ids": []},
    ]
    artifacts["mechanisms"] = [
        {"id": "MA", "status": "accepted", "applicable_frontier_item_ids": ["A"]},
        {"id": "MAC", "status": "accepted", "applicable_frontier_item_ids": ["A.child"]},
        {"id": "MB", "status": "accepted", "applicable_frontier_item_ids": ["B"]},
    ]
    artifacts["mechanism_bundles"] = [
        {"id": "BA", "status": "frozen", "frontier_item_reference": {"id": "A"}},
        {"id": "BB", "status": "frozen", "frontier_item_reference": {"id": "B"}},
    ]
    artifacts["semi_open_problem_tasks"] = [
        {
            "id": "TA",
            "status": "accepted",
            "mechanism_bundle_reference": {"frontier_item_reference": {"id": "A"}},
        },
        {
            "id": "TB",
            "status": "accepted",
            "mechanism_bundle_reference": {"frontier_item_reference": {"id": "B"}},
        },
    ]

    runner._invalidate_frontier_descendants(
        "A", artifacts, reason="frontier item revision changed", include_root=False
    )

    assert [item["status"] for item in artifacts["frontier_items"]] == [
        "frozen",
        "invalidated",
        "frozen",
    ]
    assert [item["status"] for item in artifacts["mechanisms"]] == [
        "invalidated",
        "invalidated",
        "accepted",
    ]
    assert [item["status"] for item in artifacts["mechanism_bundles"]] == [
        "invalidated",
        "frozen",
    ]
    assert [item["status"] for item in artifacts["semi_open_problem_tasks"]] == [
        "invalidated",
        "accepted",
    ]


def _removed_staged_test_primary_candidate_budget_exhaustion_is_explicit_and_auditable(
    tmp_path: pathlib.Path, monkeypatch
) -> None:
    """Rejected primary attempts must not silently become a missing mechanism."""
    seed = _seed()
    contract = _target_contract(seed)
    contract["status"] = "frozen"
    output = tmp_path / "primary-candidates"
    work = output / "work"
    output.mkdir()
    work.mkdir()
    paths = runner._artifact_paths(output, work)
    artifacts = runner._empty_artifacts()
    artifacts["raw_seeds"] = [seed]
    artifacts["repaired_raw_seeds"] = [seed]
    artifacts["target_capability_contracts"] = [contract]

    def reject_primary(record, **kwargs):
        del kwargs
        return {
            "decision": "reject_to_memory",
            "stage": "mechanism",
            "record_id": record["id"],
            "decision_reason": "fixture candidate is mathematically inadequate",
        }

    monkeypatch.setattr(runner, "review_mechanism", reject_primary)
    args = runner.parse_args(
        [
            "--dry-run",
            "--quiet",
            "--disable-memory",
            "--max-primary-candidates",
            "2",
            "--max-critic-steps",
            "10",
        ]
    )
    memory = runner.RunMemory(paths["memory"], enabled=False, max_records=10)
    blackboard = runner.BranchBlackboard(paths["branch_blackboard"], enabled=False)

    result = runner._process_seed(
        seed,
        target_capability_contract=contract,
        args=args,
        paths=paths,
        source_pack={},
        memory=memory,
        blackboard=blackboard,
        branch_id="R2",
        explorer=agents.MechanismExplorer(),
        planner=None,
        composer=None,
        artifacts=artifacts,
        state={"coverage_rounds": 0},
    )

    assert result["status"] == "no_valid_mechanism_found"
    candidates = artifacts["mechanisms"]
    assert [item["id"] for item in candidates] == [
        "mech-R2",
        "mech-R2::primary::2",
    ]
    assert all(item["status"] == "rejected" for item in candidates)
    assert result["decision"]["candidate_budget"] == 2
    assert len(artifacts["critic_decisions"]) == 2


def test_resume_does_not_duplicate_direct_sop_or_explorer_lineage(tmp_path: pathlib.Path, monkeypatch) -> None:
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    output = tmp_path / "resume"
    base = [
        "--dry-run",
        "--quiet",
        "--disable-memory",
        "--request-delay",
        "0",
        "--source",
        str(tmp_path),
        "--output-dir",
        str(output),
    ]
    runner.run(runner.parse_args(base))
    frozen_lineage_files = (
        output / "joint_mechanisms.jsonl",
        output / "joint_coverage_assessments.jsonl",
        output / "semi_open_problem_tasks.jsonl",
    )
    before_resume = {
        path: path.read_text(encoding="utf-8") for path in frozen_lineage_files
    }
    assert all(before_resume.values())

    runner.run(runner.parse_args([*base, "--resume"]))

    after_resume = {
        path: path.read_text(encoding="utf-8") for path in frozen_lineage_files
    }
    assert after_resume == before_resume


def test_three_mechanism_composition_allows_nonterminal_primary() -> None:
    terminal_capability = {
        "id": "terminal_rate",
        "statement": "terminal rate",
        "kind": "mechanism_output",
    }
    contract = _target_contract(required=[terminal_capability])
    contract["status"] = "frozen"
    m2 = _accepted_mechanism(
        "M2",
        role="primary",
        proof_object="convex coordinate",
        key_move="convexify the sampled rate",
        requires=PRIMITIVE,
        provides=[{"id": "coordinate", "statement": "rate coordinate", "kind": "mechanism_output"}],
        target_capability_contract=contract,
    )
    request_m1 = {
        "id": "G1",
        "expected_outputs": [
            {"id": "prefix_bound", "statement": "prefix comparison", "kind": "mechanism_output"}
        ],
    }
    m1 = _accepted_mechanism(
        "M1",
        role="support",
        proof_object="ratio envelope",
        key_move="prove a one-step supersolution inequality",
        requires=m2["interface"]["provides"],
        provides=request_m1["expected_outputs"],
        request=request_m1,
        target_capability_contract=contract,
    )
    request_m3 = {
        "id": "G2",
        "expected_outputs": [
            terminal_capability
        ],
    }
    m3 = _accepted_mechanism(
        "M3",
        role="support",
        proof_object="tail barrier",
        key_move="propagate beyond the maximal valid prefix",
        requires=m1["interface"]["provides"],
        provides=request_m3["expected_outputs"],
        request=request_m3,
        target_capability_contract=contract,
    )
    mechanisms = [m2, m1, m3]
    bundle = normalize_bundle(
        {
            "id": "B2.1",
            "supporting_mechanism_ids": ["M1", "M3"],
            "composition_steps": [
                {"mechanism_id": "M2", "composition_claim": "Create the coordinate."},
                {"mechanism_id": "M1", "composition_claim": "Control the prefix."},
                {"mechanism_id": "M3", "composition_claim": "Propagate the tail."},
            ],
            "compatibility_obligations": ["Each output is consumed only after production."],
            "coverage_assessment": {
                "target_bottleneck": "endpoint degeneration",
                "target_claim_shape": "terminal rate plus transient",
                "required_capabilities": m3["interface"]["provides"],
                "routine_theoremization_obligations": ["Instantiate the recurrence."],
                "sufficiency_rationale": "The final terminal-rate capability is provided.",
                "planner_decision": "substantive_partial",
            },
            "evidence_ledger": m2["evidence_ledger"],
        },
        seed=_seed(),
        primary=m2,
        mechanisms=mechanisms,
        target_capability_contract=contract,
    )
    bundle["status"] = "frozen"

    failures = bundle_contract_errors(
        bundle,
        mechanisms,
        require_closed=True,
        target_capability_contract=contract,
    )
    assert failures == []


def test_empty_semi_open_output_is_rejected_without_schema_fallback(tmp_path: pathlib.Path) -> None:
    target = {
        "id": "closed",
        "statement": "closed target",
        "kind": "mechanism_output",
    }
    contract = _target_contract(required=[target])
    contract["status"] = "frozen"
    mechanism = _accepted_mechanism(
        "M2",
        role="primary",
        proof_object="coordinate",
        key_move="convexify",
        requires=PRIMITIVE,
        provides=[target],
        target_capability_contract=contract,
    )
    bundle = _singleton_bundle(
        _seed(), mechanism, target_capability_contract=contract
    )
    bundle["status"] = "frozen"
    task = normalize_semi_open_problem(
        {},
        seed=_seed(),
        bundle=bundle,
        mechanisms=[mechanism],
        artifact_files={
            "raw_seeds": tmp_path / "raw.jsonl",
            "mechanisms": tmp_path / "mechanisms.jsonl",
            "mechanism_bundles": tmp_path / "bundles.jsonl",
        },
        target_capability_contract=contract,
    )

    failures = semi_open_contract_errors(
        task,
        bundle,
        [mechanism],
        target_capability_contract=contract,
    )
    assert "semi-open theoremization.defined_objects must be explicit" in failures
    assert "semi-open positive_target.statement is required" in failures
    assert "semi-open refutation_target.statement is required" in failures
    assert "formal_target" not in task


def test_mechanism_revision_invalidates_bundle_and_nested_task_reference() -> None:
    mechanism = _accepted_mechanism(
        "M2",
        role="primary",
        proof_object="coordinate",
        key_move="convexify",
        requires=PRIMITIVE,
        provides=[{"id": "closed", "statement": "closed target", "kind": "mechanism_output"}],
    )
    bundle = _singleton_bundle(_seed(), mechanism)
    bundle["status"] = "frozen"
    bundle["acceptance_state"] = "accepted"
    task = {
        "id": "task",
        "status": "accepted",
        "acceptance_state": "accepted",
        "mechanism_bundle_reference": {
            "id": bundle["id"],
            "revision_hash": bundle["bundle_revision_hash"],
        },
    }
    revised = {**mechanism, "mechanism_revision_hash": "new-hash"}

    bundles, tasks = refresh_dependency_statuses([revised], [bundle], [task])

    assert bundles[0]["status"] == "invalidated"
    assert tasks[0]["status"] == "invalidated"


def test_registry_requires_an_explicit_acceptance_state() -> None:
    mechanism = {
        "id": "M-trust",
        "status": "accepted",
        "parent_seed_id": "seed-trust",
    }

    assert active_mechanisms_for_seed([mechanism], "seed-trust") == []

    mechanism["acceptance_state"] = "fixture"
    assert active_mechanisms_for_seed([mechanism], "seed-trust") == []
    assert active_mechanisms_for_seed(
        [mechanism], "seed-trust", include_fixtures=True
    ) == [mechanism]

    mechanism["acceptance_state"] = "accepted"
    assert active_mechanisms_for_seed([mechanism], "seed-trust") == [mechanism]


def test_support_mechanism_must_provide_requested_capability() -> None:
    request = {
        "id": "G",
        "expected_outputs": [
            {"id": "tail_extension", "statement": "terminal bound", "kind": "mechanism_output"}
        ],
    }
    raw = _mechanism_raw(
        "M3",
        proof_object="unrelated certificate",
        key_move="prove something else",
        requires=PRIMITIVE,
        provides=[{"id": "unrelated", "statement": "unrelated", "kind": "mechanism_output"}],
    )
    contract = _target_contract(required=request["expected_outputs"])
    contract["status"] = "frozen"
    raw["formal_context"] = copy.deepcopy(contract["formal_context"])
    mechanism = normalize_mechanism(
        raw,
        _seed(),
        role="support",
        support_request=request,
        target_capability_contract=contract,
    )

    assert "support mechanism does not provide requested capability 'tail_extension'" in mechanism_contract_errors(
        mechanism,
        support_request=request,
        target_capability_contract=contract,
    )


def test_resume_and_logs_use_mechanism_coverage_stage(capsys) -> None:
    args = runner.parse_args(["--resume"])
    seed = _seed()
    state = {
        "raw_seed_id": "R2",
        "stage": "mechanism_coverage",
        "status": "active",
        "promoted_raw_seed_hash": canonical_hash(seed),
    }

    assert runner._resume_after_promoted_raw_seed(args, state, [seed], seed) is True
    assert runner._resume_after_promoted_raw_seed(
        args, state, [seed], {**seed, "raw_conjecture": "revised"}
    ) is False
    runner._log_decision(args, "mechanism_coverage", {"decision": "sufficient"})
    assert "mechanism_coverage: decision=sufficient" in capsys.readouterr().out


def test_runtime_agent_and_critic_payloads_are_path_only(
    tmp_path: pathlib.Path, monkeypatch
) -> None:
    captured: list[dict] = []
    source_pack = tmp_path / "source_pack.json"
    raw_file = tmp_path / "raw_seeds.jsonl"
    mechanisms_file = tmp_path / "mechanisms.jsonl"
    source_pack.write_text("{}\n", encoding="utf-8")
    raw_file.write_text(json.dumps(_seed()) + "\n", encoding="utf-8")
    target = {"id": "coordinate", "statement": "coordinate", "kind": "mechanism_output"}
    contract = _target_contract(required=[target])
    contract["status"] = "frozen"

    def fake_agent_call(prompt, payload, system_prompt=None, **kwargs):
        captured.append(payload)
        return _mechanism_raw(
            "M2",
            proof_object="coordinate",
            key_move="convexify the rate coordinate",
            requires=PRIMITIVE,
            provides=[{"id": "coordinate", "statement": "coordinate", "kind": "mechanism_output"}],
        )

    monkeypatch.setattr(agents, "call_llm", fake_agent_call)
    mechanism = agents.MechanismExplorer().generate_primary(
        _seed(),
        artifact_files={"raw_seeds": raw_file},
        dry_run=False,
        source_pack_file=source_pack,
        target_capability_contract=contract,
    )
    mechanism["status"] = "accepted"
    mechanisms_file.write_text(json.dumps(mechanism) + "\n", encoding="utf-8")

    def fake_critic_call(prompt, payload, system_prompt=None, **kwargs):
        captured.append(payload)
        return _valid_critic_promotion("mechanism", payload)

    monkeypatch.setattr(critic, "call_llm", fake_critic_call)
    decision = critic.review_mechanism(
        mechanism,
        support_request=None,
        dry_run=False,
        source_pack_file=source_pack,
        artifact_files={"mechanisms": mechanisms_file},
        target_capability_contract=contract,
    )

    assert decision["decision"] == "promote"
    for payload in captured:
        assert "seed" not in payload
        assert "record" not in payload
        assert pathlib.Path(payload["source_pack_file"]).is_absolute()
        assert all(pathlib.Path(path).is_absolute() for path in payload["artifact_files"].values())


def test_semantic_hashes_reject_retained_hash_after_content_tampering() -> None:
    contract = _target_contract()
    contract["status"] = "frozen"
    assert target_capability_contract_errors(
        contract, seed=_seed(), require_frozen=True
    ) == []
    tampered_contract = {**contract, "target_claim_shape": "a different target"}
    assert "target capability contract semantic hash is stale" in target_capability_contract_errors(
        tampered_contract, seed=_seed(), require_frozen=True
    )

    target = {"id": "closed", "statement": "closed target", "kind": "mechanism_output"}
    mechanism_contract = _target_contract(required=[target])
    mechanism_contract["status"] = "frozen"
    mechanism = _accepted_mechanism(
        "M2",
        role="primary",
        proof_object="coordinate",
        key_move="convexify",
        requires=PRIMITIVE,
        provides=[target],
        target_capability_contract=mechanism_contract,
    )
    tampered_mechanism = {
        **mechanism,
        "mechanism": {**mechanism["mechanism"], "key_move": "silently replaced"},
    }
    assert "mechanism semantic hash is stale" in mechanism_contract_errors(
        tampered_mechanism,
        target_capability_contract=mechanism_contract,
    )


def test_formal_context_assumptions_must_project_frozen_primitives() -> None:
    seed = _seed()
    contract = _target_contract(seed)
    contract["status"] = "frozen"
    forged = copy.deepcopy(contract)
    forged_assumption = forged["formal_context"]["assumptions"][0]
    forged_assumption["statement"] = forged["required_nonroutine_capabilities"][0][
        "statement"
    ]
    forged_assumption["provenance_refs"] = forged["required_nonroutine_capabilities"][0][
        "provenance_refs"
    ]
    forged["target_capability_contract_revision_hash"] = canonical_hash(forged)

    failures = target_capability_contract_errors(forged, seed=seed, require_frozen=True)
    assert any(
        "must match a frozen primitive capability" in item for item in failures
    )


def test_mechanism_formal_context_rejects_untrusted_provenance() -> None:
    seed = _seed()
    contract = _target_contract(seed)
    mechanism = _accepted_mechanism(
        "M2",
        role="primary",
        proof_object="coordinate",
        key_move="convexify",
        requires=contract["primitive_capabilities"],
        provides=[
            {"id": "closed", "statement": "closed target", "kind": "mechanism_output"}
        ],
        target_capability_contract=contract,
    )
    forged = copy.deepcopy(mechanism)
    forged["formal_context"]["assumptions"][0]["provenance_refs"] = [
        "mechanism:M2@revision:1"
    ]
    forged["mechanism_revision_hash"] = canonical_hash(forged)

    failures = mechanism_contract_errors(
        forged, target_capability_contract=contract
    )
    assert any(
        "provenance_refs must equal the matched primitive provenance" in item
        for item in failures
    )


def test_target_reduction_nodes_must_bind_declared_capabilities() -> None:
    seed = _seed()
    contract = _target_contract(seed)
    contract["status"] = "frozen"
    forged = copy.deepcopy(contract)
    forged["target_reduction"]["nodes"][0]["statement"] = "a different primitive"
    forged["target_capability_contract_revision_hash"] = canonical_hash(forged)

    failures = target_capability_contract_errors(forged, seed=seed, require_frozen=True)
    assert any(
        "changes the primitive capability" in item for item in failures
    )


def test_full_capability_signature_prevents_id_only_support_match() -> None:
    request = {
        "id": "G",
        "expected_outputs": [
            {
                "id": "tail_extension",
                "statement": "the actual terminal extension",
                "kind": "mechanism_output",
            }
        ],
    }
    contract = _target_contract(required=request["expected_outputs"])
    contract["status"] = "frozen"
    raw = _mechanism_raw(
            "M3",
            proof_object="wrong certificate",
            key_move="prove an unrelated bound",
            requires=PRIMITIVE,
            provides=[
                {
                    "id": "tail_extension",
                    "statement": "a different statement under the same ID",
                    "kind": "mechanism_output",
                }
            ],
        )
    raw["formal_context"] = copy.deepcopy(contract["formal_context"])
    mechanism = normalize_mechanism(
        raw,
        _seed(),
        role="support",
        support_request=request,
        target_capability_contract=contract,
    )

    assert "support mechanism does not provide requested capability 'tail_extension'" in mechanism_contract_errors(
        mechanism,
        support_request=request,
        target_capability_contract=contract,
    )


def test_closed_bundle_gate_rejects_candidate_and_fake_closure() -> None:
    contract = _target_contract(
        required=[
            {
                "id": "terminal_extension",
                "statement": "terminal extension",
                "kind": "mechanism_output",
            }
        ]
    )
    contract["status"] = "frozen"
    mechanism = _accepted_mechanism(
        "M2",
        role="primary",
        proof_object="coordinate",
        key_move="convexify",
        requires=PRIMITIVE,
        provides=[{"id": "coordinate", "statement": "coordinate", "kind": "mechanism_output"}],
        target_capability_contract=contract,
    )
    bundle = normalize_bundle(
        {
            "composition_steps": [
                {"mechanism_id": "M2", "composition_claim": "Expose the coordinate."}
            ],
            "compatibility_obligations": ["Use only declared outputs."],
            "coverage_assessment": {
                "target_bottleneck": "endpoint",
                "target_claim_shape": contract["target_claim_shape"],
                "required_capabilities": contract["required_nonroutine_capabilities"],
                "routine_theoremization_obligations": [],
                "sufficiency_rationale": "The terminal extension is missing.",
                "planner_decision": "substantive_partial",
            },
            "evidence_ledger": mechanism["evidence_ledger"],
        },
        seed=_seed(),
        primary=mechanism,
        mechanisms=[mechanism],
        target_capability_contract=contract,
    )
    assert "accepted support bundle must have status frozen" in bundle_contract_errors(
        bundle,
        [mechanism],
        require_closed=True,
        target_capability_contract=contract,
    )

    fake = {
        **bundle,
        "status": "frozen",
        "coverage_assessment": {
            **bundle["coverage_assessment"],
            "missing_capabilities": [],
            "planner_decision": "full_coverage",
        },
    }
    failures = bundle_contract_errors(
        fake,
        [mechanism],
        require_closed=True,
        target_capability_contract=contract,
    )
    assert "bundle missing capabilities do not match recomputed closure" in failures
    assert "bundle semantic hash is stale" in failures


def test_normalizers_cannot_self_promote_or_self_fulfill(tmp_path: pathlib.Path) -> None:
    seed = _seed()
    contract = _target_contract(seed)
    assert contract["status"] == "candidate"

    raw_mechanism = _mechanism_raw(
        "M2",
        proof_object="coordinate",
        key_move="convexify",
        requires=PRIMITIVE,
        provides=[{"id": "closed", "statement": "closed target", "kind": "mechanism_output"}],
    )
    raw_mechanism["status"] = "accepted"
    raw_mechanism["formal_context"] = copy.deepcopy(contract["formal_context"])
    mechanism = normalize_mechanism(
        raw_mechanism,
        seed,
        role="primary",
        target_capability_contract=contract,
    )
    assert mechanism["status"] == "candidate"
    mechanism["status"] = "accepted"

    bundle = _singleton_bundle(
        seed, mechanism, target_capability_contract=contract
    )
    renormalized_bundle = normalize_bundle(
        {**bundle, "status": "frozen"},
        seed=seed,
        primary=mechanism,
        mechanisms=[mechanism],
        previous=bundle,
        target_capability_contract=contract,
    )
    assert renormalized_bundle["status"] == "candidate"

    task = normalize_semi_open_problem(
        {"status": "accepted"},
        seed=seed,
        bundle={**bundle, "status": "frozen"},
        mechanisms=[mechanism],
        artifact_files={
            "raw_seeds": tmp_path / "raw.jsonl",
            "mechanisms": tmp_path / "mechanisms.jsonl",
            "mechanism_bundles": tmp_path / "bundles.jsonl",
        },
        target_capability_contract=contract,
    )
    assert task["status"] == "candidate"

    request = normalize_support_request(
        {
            "status": "fulfilled",
            "missing_capability": {
                "id": "closed",
                "statement": "closed target",
                "kind": "mechanism_output",
            },
            "expected_outputs": [
                {"id": "closed", "statement": "closed target", "kind": "mechanism_output"}
            ],
        },
        seed=seed,
        bundle=bundle,
        index=1,
    )
    assert request["status"] == "pending"


def test_critic_rejects_unknown_rollback_target_id() -> None:
    mechanism = _accepted_mechanism(
        "M2",
        role="primary",
        proof_object="coordinate",
        key_move="convexify",
        requires=PRIMITIVE,
        provides=[{"id": "closed", "statement": "closed target", "kind": "mechanism_output"}],
    )
    bundle = _singleton_bundle(_seed(), mechanism)
    payload = {
        "record_id": bundle["id"],
        "input_revision_hash": bundle["bundle_revision_hash"],
        "attempt": 1,
    }
    decision = _valid_critic_promotion("mechanism_coverage", payload)
    decision.update(
        {
            "decision": "rollback",
            "promote_rationale": "",
            "target_stage": "mechanism",
            "target_mechanism_ids": ["DOES_NOT_EXIST"],
            "strongest_objection": "The named mechanism must be revised.",
            "requirement_diff": {
                "target_required": [],
                "mechanism_input_required": [],
                "provided_in_order": [],
                "missing": [],
            },
        }
    )

    failures = critic.decision_schema_errors(
        decision,
        "mechanism_coverage",
        bundle,
        seed=_seed(),
        bundle=bundle,
        mechanisms=[mechanism],
        expected_attempt=1,
    )
    assert "target_mechanism_ids contains unknown IDs ['DOES_NOT_EXIST']" in failures


def test_critic_promotion_requires_independent_value_and_difficulty_audits() -> None:
    record = {"id": "M-value-difficulty", "mechanism_revision_hash": "m-hash"}
    decision = _valid_critic_promotion(
        "mechanism",
        {"record_id": record["id"], "input_revision_hash": "m-hash", "attempt": 1},
    )
    decision.pop("value_audit")
    decision.pop("difficulty_audit")

    failures = critic.decision_schema_errors(
        decision,
        "mechanism",
        record,
        expected_attempt=1,
    )

    assert "value_audit must be an object" in failures
    assert "difficulty_audit must be an object" in failures


def test_raw_revision_change_cancels_support_and_invalidates_descendants() -> None:
    artifacts = runner._empty_artifacts()
    artifacts["mechanism_support_requests"] = [
        {"id": "G", "raw_seed_id": "R2", "status": "pending"}
    ]
    artifacts["mechanisms"] = [
        {"id": "M2", "parent_seed_id": "R2", "status": "accepted"}
    ]
    artifacts["target_capability_contracts"] = [
        {
            "id": "T",
            "raw_seed_reference": {"id": "R2"},
            "status": "frozen",
        }
    ]

    runner._invalidate_seed_descendants(_seed(), artifacts, reason="raw revision changed")

    assert artifacts["mechanism_support_requests"][0]["status"] == "cancelled"
    assert artifacts["mechanisms"][0]["status"] == "invalidated"
    assert artifacts["target_capability_contracts"][0]["status"] == "invalidated"


def test_path_only_provider_guard_rejects_remote_api_config(tmp_path: pathlib.Path) -> None:
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps({"provider": "openai-compatible", "codex": {"enabled": False}}),
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError, match="local-file-capable Codex CLI"):
        runner.require_local_file_capable_provider(config)


def test_live_critic_retries_invalid_schema_then_accepts_valid_decision(
    tmp_path: pathlib.Path, monkeypatch
) -> None:
    target = {"id": "closed", "statement": "closed target", "kind": "mechanism_output"}
    contract = _target_contract(required=[target])
    contract["status"] = "frozen"
    mechanism = _accepted_mechanism(
        "M2",
        role="primary",
        proof_object="coordinate",
        key_move="convexify",
        requires=PRIMITIVE,
        provides=[target],
        target_capability_contract=contract,
    )
    attempts: list[int] = []

    def fake_call(prompt, payload, system_prompt=None, **kwargs):
        del prompt, system_prompt
        attempts.append(payload["attempt"])
        if payload["attempt"] == 1:
            return {"decision": "promote", "stage": "wrong"}
        return _valid_critic_promotion("mechanism", payload)

    monkeypatch.setattr(critic, "call_llm", fake_call)
    decision = critic.review_mechanism(
        mechanism,
        support_request=None,
        dry_run=False,
        source_pack_file=tmp_path / "source.json",
        artifact_files={"mechanisms": tmp_path / "mechanisms.jsonl"},
        target_capability_contract=contract,
    )

    assert attempts == [1, 2]
    assert decision["decision"] == "promote"
    assert decision["format_attempt"] == 2


def test_critic_format_retry_does_not_inherit_math_profile(
    tmp_path: pathlib.Path, monkeypatch
) -> None:
    target = {"id": "closed", "statement": "closed target", "kind": "mechanism_output"}
    contract = _target_contract(required=[target])
    contract["status"] = "frozen"
    mechanism = _accepted_mechanism(
        "M2",
        role="primary",
        proof_object="coordinate",
        key_move="convexify",
        requires=PRIMITIVE,
        provides=[target],
        target_capability_contract=contract,
    )
    routes: list[tuple[str, str]] = []

    def fake_call(prompt, payload, system_prompt=None, **kwargs):
        del prompt, system_prompt
        routes.append(
            (str(kwargs.get("role_key", "")), str(kwargs.get("profile", "")))
        )
        if payload["attempt"] == 1:
            return {"decision": "promote", "stage": "wrong"}
        return _valid_critic_promotion("mechanism", payload)

    monkeypatch.setattr(critic, "call_llm", fake_call)
    decision = critic._call_critic(
        "mechanism",
        record=mechanism,
        source_pack_file=tmp_path / "source.json",
        artifact_files={"mechanisms": tmp_path / "mechanisms.jsonl"},
        memory_files=None,
        extra={},
        schema_context={"target_capability_contract": contract},
        profile="strong_high",
    )

    assert decision["decision"] == "promote"
    assert routes == [
        ("critic_mechanism", "strong_high"),
        ("format_repair", ""),
    ]


def test_joint_critic_canonicalizes_nonsemantic_contract_variants(
    tmp_path: pathlib.Path, monkeypatch
) -> None:
    record = {
        "id": "joint-mechanism-1",
        "joint_mechanism_revision_hash": "revision-1",
    }
    attempts: list[int] = []

    def fake_call(prompt, payload, system_prompt=None, **kwargs):
        del prompt, system_prompt, kwargs
        attempts.append(payload["attempt"])
        if payload["attempt"] == 1:
            return {"decision": "promote", "stage": "wrong"}
        result = _valid_critic_promotion("joint_mechanism", payload)
        result["attempt"] = 1
        result["warnings_to_carry"] = [
            {"kind": "scope", "warning": "Keep the unresolved core open."}
        ]
        result["preserve_mechanism_ids"] = [record["id"]]
        result["counterexample_audit"]["computed_observables"] = [
            {"name": "boundary residual", "value": "0"}
        ]
        result["interface_audit"]["output_derivation_checks"] = [
            {"check": "The named output follows from the anchor assumptions."}
        ]
        return result

    monkeypatch.setattr(critic, "call_llm", fake_call)
    decision = critic._call_critic(
        "joint_mechanism",
        record=record,
        source_pack_file=tmp_path / "source.json",
        artifact_files={"joint_mechanisms": tmp_path / "mechanisms.jsonl"},
        memory_files=None,
        extra={},
        schema_context={},
        strict_joint_mechanism_audits=False,
    )

    assert attempts == [1, 2]
    assert decision["decision"] == "promote"
    assert decision["attempt"] == 2
    assert decision["warnings_to_carry"] == [
        "scope: Keep the unresolved core open."
    ]
    assert decision["preserve_mechanism_ids"] == []
    assert not critic.decision_schema_errors(
        decision,
        "joint_mechanism",
        record,
        expected_attempt=2,
        strict_joint_mechanism_audits=False,
    )


def test_joint_critic_format_failure_is_repair_only() -> None:
    mechanism = {
        "id": "joint-mechanism-1",
        "joint_mechanism_revision_hash": "revision-1",
    }
    decision = runner._bind_joint_mechanism_critic_decision(
        {
            "decision": "reject_to_memory",
            "stage": "joint_mechanism",
            "format_error": True,
            "schema_errors": ["attempt must equal 2"],
            "repair_instructions": [],
            "strongest_objection": "The response shape is invalid.",
        },
        mechanism,
        attempt=1,
    )

    assert decision["decision"] == "repair"
    assert decision["record_id"] == mechanism["id"]
    assert decision["input_revision_hash"] == "revision-1"
    assert any("attempt must equal 2" in item for item in decision["repair_instructions"])
    assert "preserved" in decision["decision_reason"]


def test_live_sufficient_decision_cannot_bypass_closed_bundle_gate(
    tmp_path: pathlib.Path, monkeypatch
) -> None:
    contract = _target_contract(
        required=[
            {
                "id": "terminal_extension",
                "statement": "terminal extension",
                "kind": "mechanism_output",
            }
        ]
    )
    contract["status"] = "frozen"
    mechanism = _accepted_mechanism(
        "M2",
        role="primary",
        proof_object="coordinate",
        key_move="convexify",
        requires=PRIMITIVE,
        provides=[{"id": "coordinate", "statement": "coordinate", "kind": "mechanism_output"}],
        target_capability_contract=contract,
    )
    bundle = normalize_bundle(
        {
            "composition_steps": [
                {"mechanism_id": "M2", "composition_claim": "Expose the coordinate."}
            ],
            "compatibility_obligations": ["Use declared interfaces."],
            "coverage_assessment": {
                "target_bottleneck": "endpoint",
                "target_claim_shape": contract["target_claim_shape"],
                "required_capabilities": contract["required_nonroutine_capabilities"],
                "routine_theoremization_obligations": [],
                "sufficiency_rationale": "The target capability is absent.",
                "planner_decision": "insufficient_support",
            },
            "evidence_ledger": mechanism["evidence_ledger"],
        },
        seed=_seed(),
        primary=mechanism,
        mechanisms=[mechanism],
        target_capability_contract=contract,
    )

    def fake_call(prompt, payload, system_prompt=None, **kwargs):
        del prompt, system_prompt
        result = _valid_critic_promotion("mechanism_coverage", payload)
        result["requirement_diff"] = {
            "target_required": contract["required_nonroutine_capabilities"],
            "mechanism_input_required": [],
            "provided_in_order": mechanism["interface"]["provides"],
            "missing": [],
        }
        return result

    monkeypatch.setattr(critic, "call_llm", fake_call)
    decision = critic.review_coverage_plan(
        bundle,
        seed=_seed(),
        mechanisms=[mechanism],
        target_capability_contract=contract,
        dry_run=False,
        source_pack_file=tmp_path / "source.json",
        artifact_files={"mechanism_bundles": tmp_path / "bundles.jsonl"},
    )

    assert decision["decision"] == "repair_plan"
    assert "format_error" not in decision
    assert decision["repair_instructions"]


def test_runner_rejects_unknown_rollback_target_without_silent_promotion() -> None:
    artifacts = runner._empty_artifacts()
    artifacts["mechanisms"] = [
        {"id": "M2", "parent_seed_id": "R2", "status": "accepted"}
    ]
    result = runner._rollback_mechanism_from_decision(
        {
            "decision": "rollback",
            "target_stage": "mechanism",
            "target_mechanism_ids": ["DOES_NOT_EXIST"],
        },
        seed=_seed(),
        target_capability_contract={},
        args=None,
        paths={},
        memory=None,
        blackboard=None,
        branch_id="branch",
        explorer=None,
        artifacts=artifacts,
    )
    assert result["status"] == "invalid_rollback_target"


def test_repair_budget_means_n_repairs_and_n_plus_one_reviews(
    tmp_path: pathlib.Path, monkeypatch
) -> None:
    output = tmp_path / "repair-budget"
    work = output / "work"
    output.mkdir()
    work.mkdir()
    paths = runner._artifact_paths(output, work)
    artifacts = runner._empty_artifacts()
    contract = _target_contract()
    contract["status"] = "frozen"
    mechanism = normalize_mechanism(
        _mechanism_raw(
            "M2",
            proof_object=str(mock_refined_mechanism(_seed())["mechanism"]["proof_object"]),
            key_move="convexify",
            requires=PRIMITIVE,
            provides=contract["required_nonroutine_capabilities"],
        ),
        _seed(),
        role="primary",
        target_capability_contract=contract,
    )
    reviews: list[int] = []
    repairs: list[int] = []

    def always_repair(record, **kwargs):
        del kwargs
        reviews.append(int(record.get("revision", 0)))
        return {
            "decision": "repair",
            "stage": "mechanism",
            "record_id": record["id"],
            "repair_instructions": ["repair the declared interface"],
            "decision_reason": "fixture repair",
        }

    class RepairingExplorer:
        def repair(self, record, seed, **kwargs):
            del kwargs
            repairs.append(int(record.get("revision", 0)))
            return normalize_mechanism(
                record,
                seed,
                role="primary",
                previous=record,
                target_capability_contract=contract,
            )

    monkeypatch.setattr(runner, "review_mechanism", always_repair)
    args = runner.parse_args(
        ["--dry-run", "--quiet", "--disable-memory", "--max-raw-seed-repairs", "2"]
    )
    memory = runner.RunMemory(paths["memory"], enabled=False, max_records=10)
    blackboard = runner.BranchBlackboard(paths["branch_blackboard"], enabled=False)
    result = runner._review_mechanism_loop(
        mechanism,
        seed=_seed(),
        support_request=None,
        target_capability_contract=contract,
        args=args,
        paths=paths,
        memory=memory,
        blackboard=blackboard,
        branch_id="R2",
        explorer=RepairingExplorer(),
        artifacts=artifacts,
    )

    assert result["status"] == "max_repair_iterations"
    assert len(repairs) == 2
    assert len(reviews) == 3


def test_control_file_is_bound_to_input_hash_and_attempt(tmp_path: pathlib.Path) -> None:
    output = tmp_path / "control"
    work = output / "work"
    paths = runner._artifact_paths(output, work)
    mechanism = _accepted_mechanism(
        "M2",
        role="primary",
        proof_object="coordinate",
        key_move="convexify",
        requires=PRIMITIVE,
        provides=[{"id": "closed", "statement": "closed target", "kind": "mechanism_output"}],
    )
    path = runner._write_control_file(
        paths,
        "mechanism",
        mechanism,
        {"decision": "repair", "attempt": 2, "input_revision_hash": "stale"},
    )
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["input_revision_hash"] == mechanism["mechanism_revision_hash"]
    assert stored["attempt"] == 2
    assert ".attempt-2.decision-" in path.name
    assert runner._write_control_file(
        paths,
        "mechanism",
        mechanism,
        {"decision": "repair", "attempt": 2, "input_revision_hash": "stale"},
    ) == path

    different = runner._write_control_file(
        paths,
        "mechanism",
        mechanism,
        {
            "decision": "repair",
            "attempt": 2,
            "input_revision_hash": "stale",
            "repair_instructions": ["different decision content"],
        },
    )
    assert different != path
    assert json.loads(path.read_text(encoding="utf-8")) == stored


def test_control_file_bounds_long_record_component_without_changing_record_id(
    tmp_path: pathlib.Path,
) -> None:
    output = tmp_path / "control"
    paths = runner._artifact_paths(output, output / "work")
    mechanism = _accepted_mechanism(
        "M-long",
        role="primary",
        proof_object="coordinate",
        key_move="convexify",
        requires=PRIMITIVE,
        provides=[
            {"id": "closed", "statement": "closed target", "kind": "mechanism_output"}
        ],
    )
    long_id = "mechanism::" + "very-long-component-" * 40
    mechanism["id"] = long_id
    decision = {"decision": "repair", "attempt": 1}

    path = runner._write_control_file(
        paths,
        "mechanism",
        mechanism,
        decision,
    )

    assert len(path.name.encode("utf-8")) <= 255
    assert runner.read_json_file(path)["record_id"] == long_id
    assert runner._write_control_file(
        paths,
        "mechanism",
        mechanism,
        decision,
    ) == path


def test_process_seed_propagates_invalid_semi_open_rollback_target(
    tmp_path: pathlib.Path, monkeypatch
) -> None:
    seed = _seed()
    required = [
        {"id": "closed", "statement": "closed target", "kind": "mechanism_output"}
    ]
    contract = _target_contract(seed, required=required)
    contract["status"] = "frozen"
    mechanism = _accepted_mechanism(
        "M2",
        role="primary",
        proof_object="coordinate",
        key_move="convexify",
        requires=PRIMITIVE,
        provides=required,
        target_capability_contract=contract,
    )
    mechanism["acceptance_state"] = "fixture"
    bundle = _singleton_bundle(
        seed,
        mechanism,
        target_capability_contract=contract,
    )

    class FixedPlanner:
        def plan(self, *args, **kwargs):
            return dict(bundle)

    class FixedComposer:
        def generate(self, *args, **kwargs):
            return {"id": "task", "status": "candidate"}

    monkeypatch.setattr(
        runner,
        "_review_coverage_loop",
        lambda record, **kwargs: {
            "status": "sufficient",
            "record": record,
            "decision": {"decision": "sufficient"},
        },
    )
    monkeypatch.setattr(
        runner,
        "_review_semi_open_loop",
        lambda record, **kwargs: {
            "status": "rollback",
            "record": record,
            "decision": {
                "decision": "rollback",
                "target_stage": "mechanism",
                "target_mechanism_ids": ["DOES_NOT_EXIST"],
            },
        },
    )
    output = tmp_path / "rollback-propagation"
    work = output / "work"
    output.mkdir()
    work.mkdir()
    paths = runner._artifact_paths(output, work)
    artifacts = runner._empty_artifacts()
    artifacts["raw_seeds"] = [seed]
    artifacts["repaired_raw_seeds"] = [seed]
    artifacts["target_capability_contracts"] = [contract]
    artifacts["mechanisms"] = [mechanism]
    args = runner.parse_args(["--dry-run", "--quiet", "--disable-memory"])
    memory = runner.RunMemory(paths["memory"], enabled=False, max_records=10)
    blackboard = runner.BranchBlackboard(paths["branch_blackboard"], enabled=False)

    result = runner._process_seed(
        seed,
        target_capability_contract=contract,
        args=args,
        paths=paths,
        source_pack={},
        memory=memory,
        blackboard=blackboard,
        branch_id="R2",
        explorer=agents.MechanismExplorer(),
        planner=FixedPlanner(),
        composer=FixedComposer(),
        artifacts=artifacts,
        state={"coverage_rounds": 0},
    )

    assert result["status"] == "invalid_rollback_target"


def test_resume_rejects_legacy_artifacts_without_migration() -> None:
    artifacts = runner._empty_artifacts()
    artifacts["mechanisms"] = [
        {"id": "legacy", "schema_version": "mechanism/v2", "status": "accepted"}
    ]
    with pytest.raises(RuntimeError, match="intentionally incompatible"):
        runner._validate_resume_artifact_versions(artifacts)


def test_resume_rejects_detached_or_tampered_promotion_receipts() -> None:
    artifacts = runner._empty_artifacts()
    decision = {
        "stage": "mechanism",
        "record_id": "M2",
        "input_revision_hash": "a" * 64,
        "attempt": 1,
        "decision": "promote",
    }
    artifacts["critic_decisions"] = [decision]
    receipt = {
        "schema_version": PROMOTION_RECEIPT_SCHEMA_VERSION,
        "id": "mechanism:M2:" + "a" * 64 + ":1",
        "stage": "mechanism",
        "record_id": "M2",
        "record_revision_hash": "a" * 64,
        "record_trust_hash": "c" * 64,
        "decision_hash": canonical_hash(decision),
        "decision": "promote",
        "attempt": 1,
        "validation_mode": "live",
        "acceptance_state": "accepted",
    }
    receipt["receipt_hash"] = runner._promotion_receipt_hash(receipt)
    artifacts["promotion_receipts"] = [receipt]

    assert runner._promotion_receipt_errors(artifacts) == []

    forged = copy.deepcopy(artifacts)
    forged["promotion_receipts"][0]["decision_hash"] = "b" * 64
    forged["promotion_receipts"][0]["receipt_hash"] = runner._promotion_receipt_hash(
        forged["promotion_receipts"][0]
    )
    assert any(
        "decision_hash does not match" in item
        for item in runner._promotion_receipt_errors(forged)
    )

    detached = copy.deepcopy(artifacts)
    detached["critic_decisions"] = []
    assert any(
        "no matching Critic decision" in item
        for item in runner._promotion_receipt_errors(detached)
    )


def test_run_resets_dry_run_environment_between_invocations(
    tmp_path: pathlib.Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("CONJECTURER_DRY_RUN", "1")
    args = runner.parse_args(
        [
            "--quiet",
            "--disable-memory",
            "--retrieval-mode",
            "pack_only",
            "--source",
            str(tmp_path),
            "--output-dir",
            str(tmp_path / "output"),
        ]
    )
    # Avoid running the pipeline; the assertion targets the invocation-bound
    # environment contract at the start of ``run``.
    monkeypatch.setattr(runner, "_load_source_pack", lambda args, paths: {})
    monkeypatch.setattr(runner, "source_chunks", lambda source_pack: [])
    monkeypatch.setattr(runner, "load_source_pack", lambda *args, **kwargs: {})
    monkeypatch.setattr(runner, "_checkpoint", lambda *args, **kwargs: None)
    monkeypatch.setattr(runner, "write_json_file", lambda *args, **kwargs: None)
    monkeypatch.setattr(runner, "write_jsonl", lambda *args, **kwargs: None)
    monkeypatch.setattr(runner, "_load_artifacts", lambda paths: runner._empty_artifacts())
    monkeypatch.setattr(
        runner,
        "_ensure_seed_generation_plan",
        lambda **kwargs: {"seed_briefs": []},
    )
    monkeypatch.setattr(runner, "_ensure_valid_seed_slots", lambda **kwargs: [])
    monkeypatch.setattr(runner, "_process_seed", lambda *args, **kwargs: {"status": "complete"})
    monkeypatch.setattr(runner, "RawSeedScout", lambda: type("Scout", (), {"generate": lambda self, *a, **k: []})())
    monkeypatch.setattr(runner, "require_local_file_capable_provider", lambda *_: None)
    result = runner.run(args)
    assert result["completed_raw_seed_count"] == 0
    assert os.environ["CONJECTURER_DRY_RUN"] == "0"


def test_repair_normalizers_preserve_artifact_identity(tmp_path: pathlib.Path) -> None:
    seed = _seed()
    contract = _target_contract(seed)
    repaired_contract = normalize_target_capability_contract(
        {
            **contract,
            "id": "replacement-target-contract",
        },
        seed=seed,
        previous=contract,
    )
    assert repaired_contract["id"] == contract["id"]
    contract["status"] = "frozen"

    mechanism = _accepted_mechanism(
        "M2",
        role="primary",
        proof_object="coordinate",
        key_move="convexify",
        requires=PRIMITIVE,
        provides=[
            {"id": "closed", "statement": "closed target", "kind": "mechanism_output"}
        ],
        target_capability_contract=contract,
    )
    repaired_mechanism = normalize_mechanism(
        {**mechanism, "id": "replacement-mechanism", "parent_seed_id": "wrong-seed"},
        seed,
        role="primary",
        previous=mechanism,
        target_capability_contract=contract,
    )
    assert repaired_mechanism["id"] == mechanism["id"]
    assert repaired_mechanism["parent_seed_id"] == seed["id"]

    bundle = _singleton_bundle(
        seed, mechanism, target_capability_contract=contract
    )
    repaired_bundle = normalize_bundle(
        {**bundle, "id": "replacement-bundle"},
        seed=seed,
        primary=mechanism,
        mechanisms=[mechanism],
        previous=bundle,
        target_capability_contract=contract,
    )
    assert repaired_bundle["id"] == bundle["id"]

    semi = normalize_semi_open_problem(
        {"id": "original-semi"},
        seed=seed,
        bundle={**bundle, "status": "frozen"},
        mechanisms=[mechanism],
        artifact_files={
            "raw_seeds": tmp_path / "raw.jsonl",
            "mechanisms": tmp_path / "mechanisms.jsonl",
            "mechanism_bundles": tmp_path / "bundles.jsonl",
        },
        target_capability_contract=contract,
    )
    repaired_semi = normalize_semi_open_problem(
        {"id": "replacement-semi"},
        seed=seed,
        bundle={**bundle, "status": "frozen"},
        mechanisms=[mechanism],
        artifact_files={
            "raw_seeds": tmp_path / "raw.jsonl",
            "mechanisms": tmp_path / "mechanisms.jsonl",
            "mechanism_bundles": tmp_path / "bundles.jsonl",
        },
        previous=semi,
        target_capability_contract=contract,
    )
    assert repaired_semi["id"] == semi["id"]


def test_mechanism_repair_stamps_owned_provenance_to_new_revision() -> None:
    seed = _seed()
    contract = _target_contract(seed)
    raw = mock_refined_mechanism(seed)
    raw["id"] = "M-revision"
    raw["open_obligations"] = [
        {
            "id": "prove-local-output",
            "type": "proof",
            "statement": "Establish the local mechanism output.",
            "inputs": list(contract["primitive_capabilities"]),
            "outputs": [
                {
                    "id": "local-output",
                    "statement": "the local mechanism output",
                    "kind": "mechanism_output",
                    "provenance_refs": ["mechanism:M-revision@revision:1"],
                }
            ],
            "status": "open",
            "epistemic_status": "open_obligation",
            "validation_conditions": [
                {
                    "id": "check-local-output",
                    "statement": "Check the output on the declared boundary case.",
                    "provenance_refs": ["mechanism:M-revision@revision:1"],
                }
            ],
            "provenance_refs": ["mechanism:M-revision@revision:1"],
        }
    ]
    first = normalize_mechanism(
        raw,
        seed,
        role="primary",
        target_capability_contract=contract,
    )
    repaired_raw = copy.deepcopy(first)
    repaired_raw["mechanism"]["key_move"] += " Then close the boundary case."
    repaired = normalize_mechanism(
        repaired_raw,
        seed,
        role="primary",
        previous=first,
        target_capability_contract=contract,
    )

    obligation = repaired["open_obligations"][0]
    owned_records = [
        obligation,
        *obligation["outputs"],
        *obligation["validation_conditions"],
    ]
    assert repaired["revision"] == 2
    for item in owned_records:
        mechanism_refs = [
            ref
            for ref in item["provenance_refs"]
            if ref.startswith("mechanism:M-revision@revision:")
        ]
        assert mechanism_refs == ["mechanism:M-revision@revision:2"]


def test_support_can_precede_and_feed_primary_mechanism() -> None:
    seed = _seed()
    gap = {
        "id": "bridge_input",
        "statement": "the bridge certificate consumed by the primary mechanism",
        "kind": "mechanism_output",
    }
    target = {
        "id": "closed_target",
        "statement": "the final target produced by the primary mechanism",
        "kind": "mechanism_output",
    }
    contract = _target_contract(seed, required=[target])
    contract["status"] = "frozen"
    contract_ref = (
        f"target_capability_contract:{contract['id']}@revision:{contract['revision']}"
    )
    gap["provenance_refs"] = [contract_ref]
    gap["satisfied_by"] = []
    primary = _accepted_mechanism(
        "M2",
        role="primary",
        proof_object="final target",
        key_move="consume the bridge certificate",
        requires=[gap],
        provides=[target],
        target_capability_contract=contract,
    )
    candidate = normalize_bundle(
        {
            "composition_steps": [
                {"mechanism_id": "M2", "composition_claim": "Use the missing bridge."}
            ],
            "compatibility_obligations": ["Every input must have an earlier producer."],
            "coverage_assessment": {
                "target_bottleneck": "bridge construction",
                "target_claim_shape": contract["target_claim_shape"],
                "required_capabilities": contract["required_nonroutine_capabilities"],
                "routine_theoremization_obligations": [],
                "sufficiency_rationale": "The bridge input is missing.",
                "planner_decision": "insufficient_support",
            },
            "evidence_ledger": primary["evidence_ledger"],
        },
        seed=seed,
        primary=primary,
        mechanisms=[primary],
        target_capability_contract=contract,
    )
    assert bundle_contract_errors(
        candidate,
        [primary],
        target_capability_contract=contract,
    ) == []

    decision = critic.review_coverage_plan(
        candidate,
        seed=seed,
        mechanisms=[primary],
        target_capability_contract=contract,
        dry_run=True,
        source_pack_file="/tmp/source-pack.json",
        artifact_files={},
    )
    assert decision["decision"] == "needs_support"
    request = decision["support_requests"][0]
    assert request["gap_type"] == "mechanism_input"
    assert request["composition_position"] == "before:M2"
    assert all(item["kind"] == "primitive" for item in request["required_inputs"])

    cyclic_request = copy.deepcopy(request)
    cyclic_request["composition_position"] = "after:M2"
    cyclic_request["required_inputs"] = copy.deepcopy(primary["interface"]["provides"])
    cyclic_failures = support_request_contract_errors(
        cyclic_request,
        bundle=candidate,
        mechanisms=[primary],
        target_capability_contract=contract,
    )
    assert any(
        "composition_position does not match the recomputed gap boundary" in item
        for item in cyclic_failures
    )

    support = _accepted_mechanism(
        "S1",
        role="support",
        proof_object="bridge certificate",
        key_move="construct the bridge from primitive data",
        requires=request["required_inputs"],
        provides=request["expected_outputs"],
        request=request,
        target_capability_contract=contract,
    )
    closed = normalize_bundle(
        {
            "id": candidate["id"],
            "supporting_mechanism_ids": ["S1"],
            "composition_steps": [
                {"mechanism_id": "S1", "composition_claim": "Construct the bridge."},
                {"mechanism_id": "M2", "composition_claim": "Consume the bridge."},
            ],
            "compatibility_obligations": ["The support output precedes the primary input."],
            "coverage_assessment": {
                "target_bottleneck": "bridge construction",
                "target_claim_shape": contract["target_claim_shape"],
                "required_capabilities": contract["required_nonroutine_capabilities"],
                "routine_theoremization_obligations": [],
                "sufficiency_rationale": "Every target and interface capability is closed.",
                "planner_decision": "substantive_partial",
            },
            "evidence_ledger": primary["evidence_ledger"],
        },
        seed=seed,
        primary=primary,
        mechanisms=[primary, support],
        previous=candidate,
        target_capability_contract=contract,
    )
    closed["status"] = "frozen"
    assert closed["source_mechanism_ids"] == ["S1", "M2"]
    assert [step["mechanism_id"] for step in closed["composition_steps"]] == ["S1", "M2"]
    assert (
        closed["composition_steps"][1]["consumes"][0]["provenance_refs"]
        == support["interface"]["provides"][0]["provenance_refs"]
    )
    assert bundle_contract_errors(
        closed,
        [primary, support],
        require_closed=True,
        target_capability_contract=contract,
    ) == []

    tampered = copy.deepcopy(closed)
    tampered["composition_steps"][0]["consumes"][0]["provenance_refs"] = [
        "raw_seed:R2"
    ]
    tampered["bundle_revision_hash"] = canonical_hash(tampered)
    assert any(
        "changes interface provenance for primitive capability" in item
        for item in bundle_contract_errors(
            tampered,
            [primary, support],
            require_closed=True,
            target_capability_contract=contract,
        )
    )


def test_semi_open_rejects_bare_provenance_even_after_rehash(
    tmp_path: pathlib.Path,
) -> None:
    seed = _seed()
    target = {"id": "closed", "statement": "closed target", "kind": "mechanism_output"}
    contract = _target_contract(seed, required=[target])
    contract["status"] = "frozen"
    mechanism = _accepted_mechanism(
        "M2",
        role="primary",
        proof_object="closed target",
        key_move="derive the closed target",
        requires=contract["primitive_capabilities"],
        provides=[target],
        target_capability_contract=contract,
    )
    mechanism["checks"]["scope_limits"] = ["Restrict to the declared recurrence domain."]
    mechanism["mechanism_revision_hash"] = canonical_hash(mechanism)
    bundle = _singleton_bundle(
        seed,
        mechanism,
        target_capability_contract=contract,
    )
    bundle["status"] = "frozen"
    task = agents.SemiOpenComposer().generate(
        seed,
        bundle,
        [mechanism],
        target_capability_contract=contract,
        artifact_files={
            "raw_seeds": tmp_path / "raw.jsonl",
            "target_capability_contracts": tmp_path / "target.jsonl",
            "mechanisms": tmp_path / "mechanisms.jsonl",
            "mechanism_bundles": tmp_path / "bundles.jsonl",
        },
        dry_run=True,
        source_pack_file=tmp_path / "source.json",
    )
    assert semi_open_contract_errors(
        task,
        bundle,
        [mechanism],
        target_capability_contract=contract,
    ) == []

    tampered = copy.deepcopy(task)
    tampered["theoremization"]["defined_objects"][0]["provenance_refs"] = ["M2"]
    tampered["semi_open_revision_hash"] = canonical_hash(tampered)
    failures = semi_open_contract_errors(
        tampered,
        bundle,
        [mechanism],
        target_capability_contract=contract,
    )
    assert any("unresolved provenance references ['M2']" in item for item in failures)


def test_semi_open_accepts_source_locator_declared_by_frozen_parent(
    tmp_path: pathlib.Path,
) -> None:
    seed = _seed()
    locator = str((tmp_path / "source.md").resolve()) + "#L4-L9"
    contract = _target_contract(seed)
    contract["formal_context"]["domains"].append(
        {
            "id": "source_domain",
            "statement": "The recurrence is evaluated on positive indices.",
            "mathematical_type": "domain",
            "domain": "n >= 1",
            "quantifiers": [],
            "provenance_refs": [locator],
        }
    )
    contract["evidence_ledger"].append(
        {
            "id": "source_context",
            "claim": "The source fixes the ambient domain.",
            "status": "source_proven",
            "source_refs": [locator],
            "basis": ["Read the cited source lines."],
            "supports_fields": ["formal_context.domains"],
            "limits": "This citation does not prove the target.",
        }
    )
    contract["target_capability_contract_revision_hash"] = canonical_hash(contract)
    contract["status"] = "frozen"
    mechanism = _accepted_mechanism(
        "M-source",
        role="primary",
        proof_object=str(contract["required_nonroutine_capabilities"][0]["statement"]),
        key_move="preserve the cited domain",
        requires=contract["primitive_capabilities"],
        provides=contract["required_nonroutine_capabilities"],
        target_capability_contract=contract,
    )
    bundle = _singleton_bundle(
        seed,
        mechanism,
        target_capability_contract=contract,
    )
    task = agents.SemiOpenComposer().generate(
        seed,
        bundle,
        [mechanism],
        target_capability_contract=contract,
        artifact_files={
            "raw_seeds": tmp_path / "raw.jsonl",
            "target_capability_contracts": tmp_path / "target.jsonl",
            "mechanisms": tmp_path / "mechanisms.jsonl",
            "mechanism_bundles": tmp_path / "bundles.jsonl",
        },
        dry_run=True,
        source_pack_file=tmp_path / "source.json",
    )

    failures = semi_open_contract_errors(
        task,
        bundle,
        [mechanism],
        target_capability_contract=contract,
    )
    assert not any("unresolved provenance references" in item for item in failures)

    tampered = copy.deepcopy(task)
    unknown = str((tmp_path / "unknown.md").resolve()) + "#L1-L2"
    tampered["formal_context"]["domains"][0]["provenance_refs"].append(unknown)
    tampered["semi_open_revision_hash"] = canonical_hash(tampered)
    failures = semi_open_contract_errors(
        tampered,
        bundle,
        [mechanism],
        target_capability_contract=contract,
    )
    assert any(unknown in item and "unresolved provenance" in item for item in failures)


def test_semi_open_frozen_context_errors_are_not_composer_repairable() -> None:
    errors = [
        "semi-open.formal_context.domains[0].provenance_refs contains "
        "unresolved provenance references ['/tmp/unknown.md#L1-L2']"
    ]

    assert runner._unrepairable_semi_open_errors(errors) == errors


def test_semi_open_projection_is_frozen_against_composer_overrides(
    tmp_path: pathlib.Path,
) -> None:
    """Composer output may package a task, but cannot redefine its math."""
    seed = _seed()
    target = {
        "id": "closed",
        "statement": "closed target",
        "kind": "mechanism_output",
    }
    contract = _target_contract(seed, required=[target])
    contract["status"] = "frozen"
    mechanism = _accepted_mechanism(
        "M2",
        role="primary",
        proof_object="closed target",
        key_move="derive the closed target",
        requires=contract["primitive_capabilities"],
        provides=[target],
        target_capability_contract=contract,
    )
    mechanism["checks"]["scope_limits"] = [
        "Restrict to the declared recurrence domain."
    ]
    mechanism["mechanism_revision_hash"] = canonical_hash(mechanism)
    bundle = _singleton_bundle(
        seed,
        mechanism,
        target_capability_contract=contract,
    )
    bundle["status"] = "frozen"
    artifact_files = {
        "raw_seeds": tmp_path / "raw.jsonl",
        "target_capability_contracts": tmp_path / "target.jsonl",
        "mechanisms": tmp_path / "mechanisms.jsonl",
        "mechanism_bundles": tmp_path / "bundles.jsonl",
    }

    raw = agents._dry_run_semi_open(  # noqa: SLF001 - fixture composer payload.
        seed,
        bundle,
        [mechanism],
        target_capability_contract=contract,
    )
    raw.update(
        {
            "formal_context": {"variables": [], "domains": [], "quantifiers": [], "definitions": [], "assumptions": []},
            "target_reduction": {"nodes": [], "edges": []},
            "open_obligations": [],
            "value_contract": {"contribution_type": "fabricated"},
            "difficulty_contract": {"target_band": "trivial"},
        }
    )
    task = normalize_semi_open_problem(
        raw,
        seed=seed,
        bundle=bundle,
        mechanisms=[mechanism],
        artifact_files=artifact_files,
        target_capability_contract=contract,
    )

    for field in (
        "formal_context",
        "target_reduction",
        "open_obligations",
        "value_contract",
        "difficulty_contract",
    ):
        assert task[field] == bundle[field] == contract[field]
    assert semi_open_contract_errors(
        task,
        bundle,
        [mechanism],
        target_capability_contract=contract,
    ) == []

    tampered = copy.deepcopy(task)
    tampered["value_contract"] = {**tampered["value_contract"], "contribution_type": "fabricated"}
    tampered["semi_open_revision_hash"] = canonical_hash(tampered)
    failures = semi_open_contract_errors(
        tampered,
        bundle,
        [mechanism],
        target_capability_contract=contract,
    )
    assert "semi-open value_contract must match the frozen bundle" in failures
    assert (
        "semi-open value_contract must match the frozen target capability contract"
        in failures
    )


def test_semi_open_critic_cannot_rollback_to_coverage() -> None:
    record = {"id": "task", "semi_open_revision_hash": "semi-hash"}
    decision = _valid_critic_promotion(
        "semi_open_problem",
        {"record_id": "task", "input_revision_hash": "semi-hash", "attempt": 1},
    )
    decision.update(
        {
            "decision": "rollback",
            "promote_rationale": "",
            "strongest_objection": "A hidden nonroutine move was found.",
            "target_stage": "mechanism_coverage",
            "missing_capabilities": [
                {
                    "id": "hidden_move",
                    "statement": "the hidden nonroutine move",
                    "kind": "mechanism_output",
                    "signature_hash": capability_signature_hash(
                        {
                            "id": "hidden_move",
                            "statement": "the hidden nonroutine move",
                            "kind": "mechanism_output",
                        }
                    ),
                    "provenance_refs": ["mechanism:M2@revision:1"],
                }
            ],
        }
    )
    failures = critic.decision_schema_errors(
        decision,
        "semi_open_problem",
        record,
        expected_attempt=1,
    )
    assert any("target_stage must be one of ['mechanism', 'raw_seed']" in item for item in failures)


def test_raw_critic_path_payload_omits_embedded_artifacts(tmp_path: pathlib.Path) -> None:
    seed = _seed()
    payload = raw_seed_critic._base_payload(
        seed,
        source_pack={"documents": []},
        chunks=[],
        memory_context=[],
        overlap_threshold=0.5,
        contract_decision={"decision": "contract_pass"},
        memory_files={"run_memory": tmp_path / "memory.jsonl"},
        source_pack_path=tmp_path / "source.json",
        record_file=tmp_path / "raw.jsonl",
        contract_decision_file=tmp_path / "contract.json",
    )
    assert "record" not in payload
    assert "contract_decision" not in payload
    assert payload["record_reference"]["id"] == seed["id"]
    assert payload["record_reference"]["revision_hash"] == canonical_hash(seed)
    assert pathlib.Path(payload["record_reference"]["record_file"]).is_absolute()
    assert pathlib.Path(payload["contract_decision_file"]).is_absolute()


def _grouped_attack_result(dimension: str, verdict: str) -> dict:
    return {
        "selected_dimension": dimension,
        "verdict": verdict,
        "attack_attempt": (
            "Take a specified boundary instance, verify every assumption holds, "
            "and compute the target inequality and residual exactly."
        ),
        "failed_step": "The selected attack outcome is recorded.",
        "failed_inequality_or_test": "The computed target residual is recorded.",
        "minimal_repair": "Repair the selected mathematical blocker.",
        "confidence": "high",
        "warnings_to_carry": [],
    }


def test_grouped_raw_critic_skips_research_after_mathematical_rejection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    def grouped(role, payload, record, *, group, dimensions):
        del payload, record
        calls.append(role)
        verdict = "reject_needed" if group == "mathematical" else "survives_deep_attack"
        return {
            "review_group": group,
            "dimension_results": [
                _grouped_attack_result(dimension, verdict)
                for dimension in dimensions
            ],
        }

    monkeypatch.setattr(raw_seed_critic, "_call_group_with_retries", grouped)
    result = raw_seed_critic._grouped_review(_seed(), {}, record_file=None)

    assert result["decision"] == "reject_to_memory"
    assert calls == ["critic_raw_math"]
    assert result["math_review"]["completed_attack_dimensions"] == [
        "correctness",
        "counterexamples",
    ]
    assert result["math_review"]["skipped_attack_dimensions"] == [
        "novelty_value",
        "readiness",
    ]
    assert result["math_review"]["termination_reason"] == (
        "decisive_mathematical_rejection"
    )
    assert "deep_attacks" not in result["math_review"]


def test_grouped_raw_critic_keeps_research_for_repair(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    def grouped(role, payload, record, *, group, dimensions):
        del payload, record
        calls.append(role)
        verdict = "repair_needed" if group == "mathematical" else "survives_deep_attack"
        return {
            "review_group": group,
            "dimension_results": [
                _grouped_attack_result(dimension, verdict)
                for dimension in dimensions
            ],
        }

    monkeypatch.setattr(raw_seed_critic, "_call_group_with_retries", grouped)
    result = raw_seed_critic._grouped_review(_seed(), {}, record_file=None)

    assert result["decision"] == "repair"
    assert calls == ["critic_raw_math", "critic_raw_research"]
    assert result["math_review"]["completed_attack_dimensions"] == list(
        raw_seed_critic.ATTACK_DIMENSIONS
    )
    assert result["math_review"]["skipped_attack_dimensions"] == []
    assert result["math_review"]["termination_reason"] == ""


def test_research_critic_uses_dedicated_bounded_retrieval_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payloads: list[dict] = []

    def missing_retrieval(prompt, payload, **kwargs):
        del prompt, kwargs
        payloads.append(copy.deepcopy(payload))
        raise raw_seed_critic.RetrievalPolicyError("retrieval report is missing")

    monkeypatch.setattr(raw_seed_critic, "call_llm", missing_retrieval)
    result = raw_seed_critic._call_group_with_retries(
        "critic_raw_research",
        {},
        _seed(),
        group="research",
        dimensions=("novelty_value", "readiness"),
    )

    assert len(payloads) == 2
    assert "retrieval_retry" not in payloads[0]
    assert "retrieval_retry" in payloads[1]
    assert "format_retry" not in payloads[1]
    assert result["retrieval_error"] is True


def test_research_critic_does_not_reclassify_unrelated_runtime_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        raw_seed_critic,
        "call_llm",
        lambda *args, **kwargs: (_ for _ in ()).throw(ValueError("host defect")),
    )

    with pytest.raises(ValueError, match="host defect"):
        raw_seed_critic._call_group_with_retries(
            "critic_raw_research",
            {},
            _seed(),
            group="research",
            dimensions=("novelty_value", "readiness"),
        )


def test_benchmark_recovery_gate_promotes_novelty_only_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def grouped(role, payload, record, *, group, dimensions):
        del role, payload, record
        results = []
        for dimension in dimensions:
            verdict = (
                "reject_needed"
                if dimension == "novelty_value"
                else "survives_deep_attack"
            )
            results.append(_grouped_attack_result(dimension, verdict))
        return {"review_group": group, "dimension_results": results}

    monkeypatch.setattr(raw_seed_critic, "_call_group_with_retries", grouped)

    research = raw_seed_critic._grouped_review(
        _seed(),
        {},
        record_file=None,
    )
    recovery = raw_seed_critic._grouped_review(
        _seed(),
        {},
        record_file=None,
        gate_mode="benchmark_recovery",
    )

    assert research["decision"] == "reject_to_memory"
    assert recovery["decision"] == "promote"
    assert recovery["blocking_dimensions"] == []
    assert recovery["math_review"]["raw_seed_gate_mode"] == "benchmark_recovery"
    assert recovery["warnings_to_carry"] == [
        {
            "kind": "benchmark_recovery_novelty_advisory",
            "dimension": "novelty_source_coverage",
            "warning": "The computed target residual is recorded.",
        }
    ]


def test_benchmark_recovery_gate_keeps_mathematical_repair_blocking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def grouped(role, payload, record, *, group, dimensions):
        del role, payload, record
        results = []
        for dimension in dimensions:
            verdict = (
                "repair_needed"
                if dimension == "correctness"
                else "reject_needed"
                if dimension == "novelty_value"
                else "survives_deep_attack"
            )
            results.append(_grouped_attack_result(dimension, verdict))
        return {"review_group": group, "dimension_results": results}

    monkeypatch.setattr(raw_seed_critic, "_call_group_with_retries", grouped)
    result = raw_seed_critic._grouped_review(
        _seed(),
        {},
        record_file=None,
        gate_mode="benchmark_recovery",
    )

    assert result["decision"] == "repair"
    assert result["blocking_dimensions"] == ["correctness_obligation"]
    assert result["warnings_to_carry"][0]["dimension"] == (
        "novelty_source_coverage"
    )


def test_record_raw_decision_externalizes_detailed_evidence(
    tmp_path: pathlib.Path,
) -> None:
    output = tmp_path / "evidence"
    work = output / "work"
    work.mkdir(parents=True)
    paths = runner._artifact_paths(output, work)
    artifacts = runner._empty_artifacts()
    seed = _seed()
    decision = {
        "decision": "promote",
        "stage": "raw_seed",
        "record_id": seed["id"],
        "input_revision_hash": canonical_hash(seed),
        "attempt": 1,
        "decision_reason": "All raw-seed audits passed.",
        "strongest_objection": "No blocker remains.",
        "math_review": {
            "review_protocol": "grouped",
            "completed_attack_dimensions": list(raw_seed_critic.ATTACK_DIMENSIONS),
            "skipped_attack_dimensions": [],
            "termination_reason": "",
            "review_groups": [],
        },
    }
    memory = runner.RunMemory(paths["memory"], enabled=False)
    blackboard = runner.BranchBlackboard(
        paths["branch_blackboard"], enabled=False
    )

    runner._record_decision(
        decision,
        seed,
        artifacts,
        paths,
        memory,
        blackboard,
        "branch-1",
    )

    stored = _read_jsonl(paths["critic_decisions"])[0]
    evidence = _read_jsonl(paths["critic_evidence"])[0]
    assert "math_review" not in stored
    assert "critic_evidence" not in runner._agent_files(paths)
    assert stored["evidence_storage"] == "external_v1"
    assert "deep_attacks" not in evidence["review"]
    assert critic_evidence.critic_evidence_errors(evidence) == []
    assert critic_evidence.critic_evidence_reference_errors(
        stored, {evidence["id"]: evidence}
    ) == []

    evidence["review"]["termination_reason"] = "tampered"
    runner.write_jsonl(paths["critic_evidence"], [evidence])
    with pytest.raises(RuntimeError, match="critic evidence validation failed"):
        runner._validate_critic_evidence_references(
            artifacts, paths["critic_evidence"]
        )


def test_record_raw_decision_replaces_only_uncommitted_orphan_evidence(
    tmp_path: pathlib.Path,
) -> None:
    output = tmp_path / "orphan-evidence"
    work = output / "work"
    work.mkdir(parents=True)
    paths = runner._artifact_paths(output, work)
    artifacts = runner._empty_artifacts()
    seed = _seed()
    memory = runner.RunMemory(paths["memory"], enabled=False)
    blackboard = runner.BranchBlackboard(
        paths["branch_blackboard"], enabled=False
    )

    def decision(termination_reason: str) -> dict:
        return {
            "decision": "repair",
            "stage": "raw_seed",
            "record_id": seed["id"],
            "input_revision_hash": canonical_hash(seed),
            "attempt": 1,
            "decision_reason": "The raw seed needs repair.",
            "strongest_objection": termination_reason,
            "math_review": {
                "review_protocol": "grouped",
                "completed_attack_dimensions": ["correctness"],
                "skipped_attack_dimensions": [
                    "counterexamples",
                    "novelty_value",
                    "readiness",
                ],
                "termination_reason": termination_reason,
                "review_groups": [],
            },
        }

    first = decision("first interrupted review")
    runner._record_decision(
        first, seed, artifacts, paths, memory, blackboard, "branch-1"
    )
    first_evidence = _read_jsonl(paths["critic_evidence"])[0]

    # CURRENT is the commit authority. Simulate interruption after evidence was
    # written but before the decision entered the committed artifact snapshot.
    artifacts["critic_decisions"] = []
    second = decision("replacement review")
    runner._record_decision(
        second, seed, artifacts, paths, memory, blackboard, "branch-1"
    )
    stored = _read_jsonl(paths["critic_evidence"])
    assert len(stored) == 1
    assert stored[0]["id"] == first_evidence["id"]
    assert stored[0]["evidence_hash"] != first_evidence["evidence_hash"]
    assert stored[0]["review"]["termination_reason"] == "replacement review"

    with pytest.raises(RuntimeError, match="conflicting immutable critic evidence"):
        runner._record_decision(
            decision("must not replace committed evidence"),
            seed,
            artifacts,
            paths,
            memory,
            blackboard,
            "branch-1",
        )


def test_raw_seed_review_replays_committed_decision_before_budget_check(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output = tmp_path / "recorded-review"
    work = output / "work"
    work.mkdir(parents=True)
    paths = runner._artifact_paths(output, work)
    artifacts = runner._empty_artifacts()
    seed = _seed()
    memory = runner.RunMemory(paths["memory"], enabled=False)
    blackboard = runner.BranchBlackboard(
        paths["branch_blackboard"], enabled=False
    )
    recorded = {
        "decision": "promote",
        "stage": "raw_seed",
        "record_id": seed["id"],
        "input_revision_hash": canonical_hash(seed),
        "attempt": 1,
        "decision_reason": "The committed review passed.",
        "strongest_objection": "No blocker remains.",
        "math_review": {
            "review_protocol": "grouped",
            "completed_attack_dimensions": list(raw_seed_critic.ATTACK_DIMENSIONS),
            "skipped_attack_dimensions": [],
            "termination_reason": "",
            "review_groups": [],
        },
    }
    runner._record_decision(
        recorded, seed, artifacts, paths, memory, blackboard, "branch-1"
    )

    def unexpected_review(*_args, **_kwargs):
        raise AssertionError("a committed review must not be repeated")

    monkeypatch.setattr(runner, "review_raw_seed", unexpected_review)
    args = argparse.Namespace(
        max_repair_iterations=0,
        max_critic_steps=1,
        quiet=True,
        dry_run=False,
        overlap_threshold=0.5,
        critic_rollout="lean",
        raw_seed_gate_mode="research_novelty",
    )
    result = runner._review_raw_seed(
        seed,
        args=args,
        paths=paths,
        source_pack={},
        chunks=[],
        memory=memory,
        scout=None,
        artifacts=artifacts,
        branch_id="branch-1",
        blackboard=blackboard,
    )

    assert result["status"] == "promote"
    assert result["decision"]["id"] == recorded["id"]


def test_raw_seed_replacement_retrieval_failure_consumes_attempt_without_crash(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output = tmp_path / "replacement-retrieval"
    work = output / "work"
    work.mkdir(parents=True)
    paths = runner._artifact_paths(output, work)
    artifacts = runner._empty_artifacts()
    seed = _seed("seed-original")
    seed["metadata"] = {
        **seed.get("metadata", {}),
        "seed_slot": 1,
        "seed_slot_attempt": 1,
        "generation_index": 0,
    }
    state = runner._branch_state([], seed)
    artifacts["raw_seeds"] = [seed]
    artifacts["branch_states"] = [state]
    memory = runner.RunMemory(paths["memory"], enabled=False)
    blackboard = runner.BranchBlackboard(
        paths["branch_blackboard"], enabled=False
    )
    replacement = _seed("seed-replacement")
    replacement["metadata"] = {
        **replacement.get("metadata", {}),
        "seed_slot": 1,
        "seed_slot_attempt": 3,
        "generation_index": 0,
    }
    reviews: list[str] = []

    def review(record, **_kwargs):
        reviews.append(str(record["id"]))
        if record["id"] == seed["id"]:
            return {
                "status": "reject_to_memory",
                "record": record,
                "decision": {"decision": "reject_to_memory"},
            }
        return {
            "status": "promote",
            "record": record,
            "decision": {"decision": "promote"},
        }

    class Scout:
        def __init__(self) -> None:
            self.attempts: list[int] = []

        def generate_replacement(self, *_args, attempt: int, **_kwargs):
            self.attempts.append(attempt)
            if attempt == 1:
                raise runner.RetrievalPolicyError(
                    "sources[0].locator is outside the retrieval policy"
                )
            return copy.deepcopy(replacement)

    scout = Scout()
    monkeypatch.setattr(runner, "_review_raw_seed", review)
    args = argparse.Namespace(
        max_regeneration_rounds=2,
        dry_run=False,
        quiet=True,
        retrieval_mode="scholar_only",
        memory_enabled=False,
        shared_memory_file="",
    )

    result = runner._review_joint_raw_seed(
        seed,
        state=state,
        branch_id=runner.branch_id_for_seed(seed),
        args=args,
        paths=paths,
        source_pack={},
        chunks=[],
        memory=memory,
        blackboard=blackboard,
        scout=scout,
        artifacts=artifacts,
    )

    assert result is not None
    assert result[0]["id"] == replacement["id"]
    assert scout.attempts == [1, 2]
    assert reviews == [seed["id"], replacement["id"]]
    assert result[1]["regeneration_rounds"] == 2
    assert paths["checkpoint_current"].exists()


def test_resumed_seed_slot_exhausts_retrieval_failure_without_process_error(
    tmp_path: pathlib.Path,
) -> None:
    output = tmp_path / "resumed-retrieval"
    work = output / "work"
    work.mkdir(parents=True)
    paths = runner._artifact_paths(output, work)
    artifacts = runner._empty_artifacts()
    seed = _seed("seed-rejected")
    seed["metadata"] = {
        **seed.get("metadata", {}),
        "seed_slot": 1,
        "seed_slot_attempt": 1,
        "generation_index": 0,
    }
    artifacts["raw_seeds"] = [seed]
    artifacts["branch_states"] = [
        {
            **runner._branch_state([], seed),
            "status": "raw_rejected",
            "regeneration_rounds": 0,
        }
    ]
    memory = runner.RunMemory(paths["memory"], enabled=False)
    blackboard = runner.BranchBlackboard(
        paths["branch_blackboard"], enabled=False
    )

    class Scout:
        def __init__(self) -> None:
            self.attempts: list[int] = []

        def generate_replacement(self, *_args, attempt: int, **_kwargs):
            self.attempts.append(attempt)
            raise runner.RetrievalPolicyError(
                "sources[0].locator is outside the retrieval policy"
            )

    scout = Scout()
    args = argparse.Namespace(
        num_seeds=1,
        max_regeneration_rounds=1,
        parallel=1,
        dry_run=False,
        quiet=True,
        retrieval_mode="scholar_only",
        memory_enabled=False,
        shared_memory_file="",
    )

    result = runner._ensure_valid_seed_slots(
        args=args,
        paths=paths,
        source_pack={},
        chunks=[],
        memory=memory,
        blackboard=blackboard,
        scout=scout,
        explorer=None,
        coverage_judge=None,
        challenger=None,
        statement_normalizer=None,
        continuation_critic=None,
        artifacts=artifacts,
        retrieval_identity={},
        retrieval_policy={},
    )

    assert result == []
    assert scout.attempts == [2]
    failure_state = artifacts["branch_states"][0]
    assert failure_state["regeneration_rounds"] == 1
    assert "outside the retrieval policy" in failure_state["last_retrieval_error"]


def test_initial_seed_retrieval_failure_is_recorded_for_slot_replacement(
    tmp_path: pathlib.Path,
) -> None:
    output = tmp_path / "initial-retrieval"
    work = output / "work"
    work.mkdir(parents=True)
    paths = runner._artifact_paths(output, work)
    artifacts = runner._empty_artifacts()
    memory = runner.RunMemory(paths["memory"], enabled=False)

    class Scout:
        def generate_one(self, **_kwargs):
            raise runner.RetrievalPolicyError(
                "scholar-only retrieval report is required"
            )

    args = argparse.Namespace(
        num_seeds=1,
        dry_run=False,
        retrieval_mode="scholar_only",
        memory_enabled=False,
        shared_memory_file="",
    )

    result = runner._ensure_raw_seeds(
        args=args,
        paths=paths,
        source_pack={},
        memory=memory,
        scout=Scout(),
        artifacts=artifacts,
        parallel_workers=1,
    )

    assert result == []
    failure_file = work / "raw_seed_generation_failures.json"
    failure = json.loads(failure_file.read_text(encoding="utf-8"))
    assert failure["failures"][0]["error_type"] == "RetrievalPolicyError"
    assert failure["failures"][0]["seed_slot"] == 1


@pytest.mark.parametrize(
    "invoke",
    [
        lambda record: raw_seed_critic._call_group_with_retries(
            "critic_raw_math",
            {},
            record,
            group="mathematical",
            dimensions=raw_seed_critic.ATTACK_GROUPS["mathematical"],
        ),
        lambda record: raw_seed_critic._call_with_retries(
            "critic_triage",
            {},
            record,
            schema="triage",
            candidates=list(raw_seed_critic.ATTACK_DIMENSIONS),
        ),
        lambda record: raw_seed_critic._fallback_full_review(record, {}),
    ],
)
def test_raw_seed_critic_transport_failures_are_not_format_retried(
    monkeypatch,
    invoke,
) -> None:
    calls = 0

    def fail_call(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        raise raw_seed_critic.LLMCallError("upstream transport failed")

    monkeypatch.setattr(raw_seed_critic, "call_llm", fail_call)

    with pytest.raises(raw_seed_critic.LLMCallError, match="upstream transport failed"):
        invoke({"id": "seed-transport-failure"})

    assert calls == 1


def test_path_only_pending_repair_check_uses_control_file(
    tmp_path: pathlib.Path, monkeypatch
) -> None:
    control_file = (tmp_path / "repair.json").resolve()
    control_file.write_text('{"decision":"repair"}\n', encoding="utf-8")
    record = _seed()
    record["metadata"] = {
        "pending_repair_contract_file": str(control_file),
        "multi_agent_repair_notes": [
            {
                "stage": "raw_seed",
                "instructions": ["repair the boundary"],
                "repair_contract_summary": {
                    "blocking_dimensions": ["correctness"],
                    "strongest_objection": "the boundary is unsupported",
                },
                "blocking_findings": [],
            }
        ],
    }
    pending = raw_seed_critic._pending_repair_contract(record)
    pending_file = raw_seed_critic._pending_repair_contract_file(record)
    captured: dict = {}

    def capture_call(role, payload, record, **kwargs):
        del record, kwargs
        assert role == "critic_repair_contract_check"
        captured.update(payload)
        return {
            "verdict": "repair_needed",
            "selected_dimension": "correctness",
            "strongest_objection": "the previous blocker remains",
            "repair_instructions": ["repair the boundary"],
            "blocking_findings": [],
            "warnings_to_carry": [],
            "target_stage": "",
        }

    monkeypatch.setattr(raw_seed_critic, "_call_with_retries", capture_call)
    result = raw_seed_critic.review_raw_seed(
        record,
        source_pack={"documents": []},
        chunks=[],
        memory_context=[],
        dry_run=False,
        overlap_threshold=0.5,
        source_pack_path=tmp_path / "source.json",
        record_file=tmp_path / "raw.jsonl",
        contract_decision_file=tmp_path / "contract.json",
        critic_rollout="legacy",
    )

    assert pending
    assert pending_file == str(control_file)
    assert result["decision"] == "repair"
    assert captured["repair_contract_to_verify_file"] == str(control_file)
    assert "repair_contract_to_verify" not in captured


def test_live_raw_review_passes_only_artifact_paths_to_shared_critic(
    tmp_path: pathlib.Path, monkeypatch
) -> None:
    seed = _seed()
    output = tmp_path / "raw-review"
    paths = runner._artifact_paths(output, output / "work")
    artifacts = runner._empty_artifacts()
    artifacts["raw_seeds"] = [seed]
    captured: dict = {}

    def capture_review(record, **kwargs):
        captured.update(kwargs)
        return _promote_raw(record)

    monkeypatch.setattr(runner, "review_raw_seed", capture_review)
    args = runner.parse_args(["--quiet", "--disable-memory"])
    memory = runner.RunMemory(paths["memory"], enabled=False, max_records=10)
    blackboard = runner.BranchBlackboard(paths["branch_blackboard"], enabled=False)
    result = runner._review_raw_seed(
        seed,
        args=args,
        paths=paths,
        source_pack={"documents": []},
        chunks=[],
        memory=memory,
        scout=object(),
        artifacts=artifacts,
        branch_id=seed["id"],
        blackboard=blackboard,
    )

    assert result["status"] == "promote"
    assert captured["record_file"] == paths["raw_seeds"]
    assert captured["contract_decision_file"].is_absolute()
    assert paths["raw_seeds"].is_file()


def _removed_staged_test_pending_raw_rollback_invalidates_before_repair_and_replays_on_resume(
    tmp_path: pathlib.Path, monkeypatch
) -> None:
    output = tmp_path / "rollback-resume"
    base = [
        "--dry-run",
        "--quiet",
        "--disable-memory",
        "--request-delay",
        "0",
        "--num-seeds",
        "1",
        "--source",
        str(tmp_path),
        "--output-dir",
        str(output),
    ]
    monkeypatch.setattr(runner, "review_raw_seed", _promote_raw)
    monkeypatch.setattr(
        runner,
        "_validate_resume_artifact_versions",
        lambda artifacts, **kwargs: None,
    )
    monkeypatch.setattr(
        runner,
        "_ensure_target_capability_contract",
        lambda seed, **kwargs: {
            "status": "promote",
            "record": {"id": "target", "status": "frozen"},
            "decision": {"decision": "promote"},
        },
    )
    process_calls = 0

    def process_then_complete(seed, **kwargs):
        nonlocal process_calls
        process_calls += 1
        artifacts = kwargs["artifacts"]
        if process_calls == 1:
            artifacts["target_capability_contracts"] = [
                {
                    "id": "target",
                    "status": "frozen",
                    "raw_seed_reference": {"id": seed["id"]},
                }
            ]
            artifacts["mechanisms"] = [
                {"id": "mechanism", "status": "accepted", "parent_seed_id": seed["id"]}
            ]
            artifacts["mechanism_bundles"] = [
                {"id": "bundle", "status": "frozen", "raw_seed_id": seed["id"]}
            ]
            artifacts["mechanism_support_requests"] = [
                {"id": "request", "status": "pending", "raw_seed_id": seed["id"]}
            ]
            artifacts["semi_open_problem_tasks"] = [
                {
                    "id": "task",
                    "status": "accepted",
                    "raw_seed_reference": {"id": seed["id"]},
                }
            ]
            return {
                "status": "rollback_raw_seed",
                "stage": "raw_seed",
                "decision": {
                    "decision": "rollback",
                    "target_stage": "raw_seed",
                    "decision_reason": "fixture downstream rollback",
                },
            }
        return {"status": "complete", "stage": "complete", "decision": {}}

    monkeypatch.setattr(runner, "_process_seed", process_then_complete)
    repair_calls = 0

    def crash_once_then_repair(seed, **kwargs):
        nonlocal repair_calls
        repair_calls += 1
        if repair_calls == 1:
            raise RuntimeError("simulated repair crash")
        revised = copy.deepcopy(seed)
        revised["raw_conjecture"] = str(seed.get("raw_conjecture", "")) + " [repaired]"
        return revised

    monkeypatch.setattr(runner, "_repair_raw_seed_after_rollback", crash_once_then_repair)

    with pytest.raises(RuntimeError, match="simulated repair crash"):
        runner.run(runner.parse_args(base))

    state = _read_jsonl(output / "work" / "branch_states.jsonl")[0]
    assert state["pending_raw_seed_rollback"] is True
    assert _read_jsonl(output / "mechanisms.jsonl")[0]["status"] == "invalidated"
    assert _read_jsonl(output / "mechanism_bundles.jsonl")[0]["status"] == "invalidated"
    assert _read_jsonl(output / "mechanism_support_requests.jsonl")[0]["status"] == "cancelled"
    assert _read_jsonl(output / "semi_open_problem_tasks.jsonl")[0]["status"] == "invalidated"

    result = runner.run(runner.parse_args([*base, "--resume"]))
    resumed_state = _read_jsonl(output / "work" / "branch_states.jsonl")[0]
    assert result["completed_raw_seed_count"] == 1
    assert repair_calls == 2
    assert "pending_raw_seed_rollback" not in resumed_state
    assert resumed_state["status"] == "complete"
    assert _read_jsonl(output / "raw_seeds.jsonl")[0]["raw_conjecture"].endswith(
        "[repaired]"
    )
