"""Focused regression tests for the multi-mechanism prover calibration gate."""

from __future__ import annotations

import pathlib

import pytest

_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
from conjecturer.infrastructure.codex_client import LLMCallError  # noqa: E402
from conjecturer.pipeline import critic  # noqa: E402
from conjecturer.pipeline.critic import (  # noqa: E402
    DEFAULT_PROVER_PROBE_COUNTS,
    LEGACY_PROVER_PROBE_COUNTS,
    prover_probe_gate_errors,
    run_prover_probe,
)
from conjecturer.pipeline.contracts import (  # noqa: E402
    _prover_probe_receipt_errors,
    build_prover_view,
    prover_probe_input_revision_hash,
    prover_probe_view_receipts,
)


def _probe_fixture() -> dict:
    probe = {
        "schema_version": "prover_probe/v2",
        "record_id": "task-1",
        "input_revision_hash": "a" * 64,
        "requested_counts": dict(LEGACY_PROVER_PROBE_COUNTS),
        "protocol": "legacy",
        "attempts": [
            {
                "mode": "blind",
                "index": 1,
                "outcome": "first_step_identified",
                "first_step": "derive the endpoint recurrence",
                "progress_certificate": "",
                "named_bottleneck": "endpoint barrier",
                "counterexample": "",
                "assumption_check": "",
                "value_frontier": False,
                "nonroutine_steps": 2,
                "reason": "first step is identifiable",
            },
            {
                "mode": "blind",
                "index": 2,
                "outcome": "first_step_identified",
                "first_step": "derive the endpoint recurrence",
                "progress_certificate": "",
                "named_bottleneck": "endpoint barrier",
                "counterexample": "",
                "assumption_check": "",
                "value_frontier": False,
                "nonroutine_steps": 2,
                "reason": "first step is identifiable",
            },
            {
                "mode": "refute",
                "index": 1,
                "outcome": "no_counterexample",
                "first_step": "",
                "progress_certificate": "",
                "named_bottleneck": "endpoint barrier",
                "counterexample": "",
                "assumption_check": "checked shared assumptions",
                "value_frontier": False,
                "nonroutine_steps": 0,
                "reason": "no witness found",
            },
            {
                "mode": "refute",
                "index": 2,
                "outcome": "no_counterexample",
                "first_step": "",
                "progress_certificate": "",
                "named_bottleneck": "endpoint barrier",
                "counterexample": "",
                "assumption_check": "checked shared assumptions",
                "value_frontier": False,
                "nonroutine_steps": 0,
                "reason": "no witness found",
            },
            {
                "mode": "assisted",
                "index": 1,
                "outcome": "progress",
                "first_step": "",
                "progress_certificate": "verified the first endpoint inequality",
                "named_bottleneck": "endpoint barrier",
                "counterexample": "",
                "assumption_check": "",
                "value_frontier": True,
                "nonroutine_steps": 1,
                "reason": "one open obligation was reduced",
            },
        ],
        "gate_decision": "pass",
        "gate_failures": [],
        "validation_mode": "live",
    }
    for attempt in probe["attempts"]:
        attempt["validation_mode"] = "live"
    return probe


def test_default_dry_run_probe_is_schema_valid_and_1_1_0() -> None:
    probe = run_prover_probe(
        {
            "id": "task-1",
            "semi_open_revision_hash": "a" * 64,
            "difficulty_contract": {
                "expected_bottleneck": "endpoint barrier",
                "smallest_progress_certificate": "verify one endpoint inequality",
            },
            "open_obligations": [{"id": "endpoint_barrier"}],
        },
        dry_run=True,
        source_pack_file="/tmp/source-pack.json",
        artifact_files={},
    )

    assert probe["requested_counts"] == DEFAULT_PROVER_PROBE_COUNTS
    assert len(probe["attempts"]) == 2
    assert probe["gate_decision"] == "pass"
    assert probe["gate_failures"] == []


def test_live_probe_reraises_transport_failures(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    def fail_call(*_args: object, **_kwargs: object) -> dict:
        raise LLMCallError("upstream transport failed")

    monkeypatch.setattr(critic, "call_llm", fail_call)

    with pytest.raises(LLMCallError, match="upstream transport failed"):
        run_prover_probe(
            {
                "id": "task-1",
                "semi_open_revision_hash": "a" * 64,
                "difficulty_contract": {
                    "expected_bottleneck": "endpoint barrier",
                    "smallest_progress_certificate": "verify one endpoint inequality",
                },
                "open_obligations": [{"id": "endpoint_barrier"}],
            },
            dry_run=False,
            source_pack_file=tmp_path / "source-pack.json",
            artifact_files={
                "semi_open_problem_tasks": tmp_path / "semi_open_problem_tasks.jsonl"
            },
            counts={"blind": 1, "refute": 0, "assisted": 0},
        )


def test_probe_gate_quarantines_any_blind_solution() -> None:
    probe = _probe_fixture()
    probe["attempts"][0]["outcome"] = "solved"
    probe["attempts"][0]["nonroutine_steps"] = 1

    failures = prover_probe_gate_errors(probe)

    assert any("complete solution" in failure for failure in failures)


def test_probe_gate_rejects_unidentifiable_task_and_split_bottleneck() -> None:
    probe = _probe_fixture()
    for attempt in probe["attempts"][:2]:
        attempt["outcome"] = "no_first_step"
        attempt["first_step"] = ""
    probe["attempts"][1]["named_bottleneck"] = "different bottleneck"

    failures = prover_probe_gate_errors(probe)

    assert any("too hard or unclear" in failure for failure in failures)
    assert any("one named bottleneck" in failure for failure in failures)


def test_difficult_open_policy_accepts_no_first_step_and_persists() -> None:
    probe = _probe_fixture()
    probe["gate_policy"] = "difficult_open_problem/v1"
    for attempt in probe["attempts"]:
        attempt["first_step"] = ""
        attempt["progress_certificate"] = ""
        attempt["named_bottleneck"] = f"different-{attempt['index']}"
        if attempt["mode"] == "blind":
            attempt["outcome"] = "no_first_step"
    probe["gate_decision"] = "pass"
    probe["gate_failures"] = []

    assert prover_probe_gate_errors(probe) == []

    record = {
        "id": "task-1",
        "title": "A difficult semi-open task",
        "semi_open_revision_hash": "bookkeeping",
        "prover_probe": probe,
    }
    probe["input_revision_hash"] = prover_probe_input_revision_hash(record)
    probe["prover_views"] = prover_probe_view_receipts(record)
    assert _prover_probe_receipt_errors(
        probe, record_id=record["id"], record=record
    ) == []


def test_probe_gate_requires_assumption_check_for_counterexample() -> None:
    probe = _probe_fixture()
    refute = probe["attempts"][2]
    refute["outcome"] = "counterexample_found"
    refute["counterexample"] = "x = 0"
    refute["value_frontier"] = True
    refute["assumption_check"] = ""

    failures = prover_probe_gate_errors(probe)

    assert any("assumption check" in failure for failure in failures)


def test_probe_receipt_validator_fail_closes_on_malformed_counts() -> None:
    probe = _probe_fixture()
    probe["requested_counts"]["blind"] = "not-an-integer"

    failures = prover_probe_gate_errors(probe)

    # The runtime probe gate must report a repair condition, not raise while
    # attempting to parse an attacker-controlled persisted receipt.
    assert failures


def test_persisted_receipt_binds_to_candidate_without_receipt() -> None:
    probe = _probe_fixture()
    record = {
        "id": "task-1",
        "title": "A semi-open task",
        "semi_open_revision_hash": "stale-bookkeeping-is-ignored",
        "prover_probe": probe,
    }
    probe["input_revision_hash"] = prover_probe_input_revision_hash(record)
    probe["prover_views"] = prover_probe_view_receipts(record)

    assert _prover_probe_receipt_errors(
        probe,
        record_id=record["id"],
        record=record,
    ) == []


def test_persisted_receipt_rejects_forged_pass_and_stale_revision() -> None:
    probe = _probe_fixture()
    record = {
        "id": "task-1",
        "title": "A semi-open task",
        "semi_open_revision_hash": "stale-bookkeeping-is-ignored",
        "prover_probe": probe,
    }
    probe["input_revision_hash"] = "f" * 64
    probe["prover_views"] = prover_probe_view_receipts(record)
    probe["attempts"][0]["outcome"] = "solved"
    probe["attempts"][0]["nonroutine_steps"] = 1
    # The attacker changes the receipt and recomputes only its superficial
    # gate labels. The persisted validator must re-run the hard gate and bind
    # the receipt to the candidate revision.
    probe["gate_decision"] = "pass"
    probe["gate_failures"] = []

    failures = _prover_probe_receipt_errors(
        probe,
        record_id=record["id"],
        record=record,
    )

    assert any("candidate revision" in failure for failure in failures)
    assert any("complete solution" in failure for failure in failures)


def test_live_acceptance_cannot_use_dry_run_probe_receipt() -> None:
    probe = _probe_fixture()
    probe["validation_mode"] = "dry_run"
    record = {
        "id": "task-1",
        "title": "A semi-open task",
        "validation_mode": "live",
        "acceptance_state": "accepted",
        "prover_probe": probe,
    }
    probe["input_revision_hash"] = prover_probe_input_revision_hash(record)
    probe["prover_views"] = prover_probe_view_receipts(record)

    failures = _prover_probe_receipt_errors(
        probe,
        record_id=record["id"],
        record=record,
    )

    assert any("requires a live" in failure for failure in failures)


def test_probe_gate_rejects_unknown_attempt_mode() -> None:
    probe = _probe_fixture()
    probe["attempts"][0]["mode"] = "unknown"

    failures = prover_probe_gate_errors(probe)

    assert any("mode is invalid" in failure for failure in failures)


def test_probe_gate_rejects_unknown_requested_mode() -> None:
    probe = _probe_fixture()
    probe["requested_counts"]["oracle"] = 1

    failures = prover_probe_gate_errors(probe)

    assert any("unknown mode" in failure for failure in failures)


def test_probe_gate_normalizes_case_for_attempt_mode() -> None:
    probe = _probe_fixture()
    probe["attempts"][0]["mode"] = "BLIND"

    failures = prover_probe_gate_errors(probe)

    assert not any("mode is invalid" in failure for failure in failures)


def test_probe_receipt_rejects_unknown_validation_mode() -> None:
    probe = _probe_fixture()
    probe["validation_mode"] = "spoofed"
    record = {"id": "task-1", "title": "A semi-open task", "prover_probe": probe}
    probe["input_revision_hash"] = prover_probe_input_revision_hash(record)
    probe["prover_views"] = prover_probe_view_receipts(record)

    failures = _prover_probe_receipt_errors(
        probe,
        record_id=record["id"],
        record=record,
    )

    assert any("validation_mode" in failure for failure in failures)


def test_probe_receipt_rejects_stale_mode_view_hash() -> None:
    probe = _probe_fixture()
    record = {
        "id": "task-1",
        "title": "A semi-open task",
        "problem_type": "prove_or_refute",
        "formal_context": {},
        "theoremization": {"defined_objects": [], "assumptions": []},
        "scope_and_assumptions": {},
        "positive_target": {"statement": "P"},
        "refutation_target": {"statement": "not P"},
        "prover_probe": probe,
    }
    probe["input_revision_hash"] = prover_probe_input_revision_hash(record)
    probe["prover_views"] = prover_probe_view_receipts(record)
    probe["prover_views"]["blind"]["view_hash"] = "f" * 64

    failures = _prover_probe_receipt_errors(
        probe,
        record_id=record["id"],
        record=record,
    )

    assert any("mode view" in failure for failure in failures)


def test_probe_views_isolate_mechanism_guidance_by_mode() -> None:
    record = {
        "id": "task-1",
        "title": "A semi-open task",
        "problem_type": "prove_or_refute",
        "formal_context": {"definitions": []},
        "theoremization": {
            "defined_objects": [{"id": "x", "definition": "x is real"}],
            "assumptions": [],
            "target_question": "Prove or refute P.",
        },
        "scope_and_assumptions": {"scope_limits": ["real x"]},
        "positive_target": {"statement": "P"},
        "refutation_target": {
            "statement": "Find x with not P",
            "witness_requirements": [{"statement": "give x"}],
        },
        "composition": {"steps": [{"proof_object": "secret route"}]},
        "difficulty_contract": {"expected_bottleneck": "secret bottleneck"},
        "mechanism_bundle_reference": {
            "primary_mechanism_id": "secret-mechanism",
        },
    }

    blind = build_prover_view(record, mode="blind")
    refute = build_prover_view(record, mode="refute")
    assisted = build_prover_view(record, mode="assisted")

    blind_text = str(blind)
    refute_text = str(refute)
    assert blind["schema_version"] == "prover_view/v2"
    assert "secret route" not in blind_text
    assert "secret bottleneck" not in blind_text
    assert "positive_target" not in refute_text
    assert "target_question" not in refute_text
    assert "composition" in assisted["problem"]
