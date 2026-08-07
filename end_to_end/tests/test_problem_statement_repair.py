"""Regressions for bounded Prover-Probe statement normalization."""

from __future__ import annotations

import copy
import pathlib

import pytest

_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
from end_to_end.tests.test_joint_contracts import _accepted_chain
from conjecturer.pipeline import runner
from conjecturer.pipeline.problem_statement_repair import (
    build_repaired_candidate,
    build_statement_repair_receipt,
    legacy_repairable_probe_failures,
    normalize_statement_repair_response,
    repairable_probe_failures,
    statement_repair_receipt_errors,
    statement_repair_trigger_hash,
)


def _repair_response(candidate: dict) -> dict:
    frontier = candidate["frontier"]
    formal_context = copy.deepcopy(frontier["formal_context"])
    formal_context["definitions"].append(
        {
            "id": "explicit_parameter_choice",
            "definition": "alpha is the unique root of x^2-2 in (7/5,3/2).",
            "mathematical_type": "definition",
            "domain": "alpha in (7/5,3/2)",
            "quantifiers": [],
            "provenance_refs": [],
        }
    )
    return normalize_statement_repair_response(
        {
            "decision": "repair",
            "defect_classes": ["definition_closure", "target_duality"],
            "repaired_frontier_fields": {
                "statement": frontier["statement"] + " All parameters are explicit.",
                "formal_context": formal_context,
                "positive_target": copy.deepcopy(frontier["positive_target"]),
                "refutation_target": copy.deepcopy(frontier["refutation_target"]),
            },
            "preservation_audit": {
                "core_predicate_preserved": True,
                "assumptions_preserved": True,
                "scope_preserved": True,
                "mechanism_claims_not_assumed": True,
            },
            "repair_summary": "Closed the parameter definition and target dual.",
            "rejection_reason": "",
        }
    )


def _candidate_invalid_repair_response(candidate: dict) -> dict:
    response = _repair_response(candidate)
    response["repaired_frontier_fields"]["formal_context"]["assumptions"] = [
        {
            "id": "copied_anchor_assumption",
            "statement": "An anchor assumption copied into the formal context.",
        }
    ]
    return response


def _normalization_case(
    tmp_path: pathlib.Path,
    mechanism_count: int = 1,
) -> tuple[
    dict,
    dict,
    dict,
    dict[str, pathlib.Path],
    dict[str, list[dict]],
    object,
    list[str],
]:
    seed, anchor, candidate, mechanisms, assessment = _accepted_chain(
        mechanism_count
    )
    paths = runner._artifact_paths(tmp_path / "output", tmp_path / "output" / "work")
    artifacts = runner._empty_artifacts()
    artifacts["research_candidates"] = [candidate]
    artifacts["joint_mechanisms"] = mechanisms
    artifacts["joint_coverage_assessments"] = [assessment]
    runner.write_jsonl(paths["problem_statement_repairs"], [])
    args = runner.parse_args(
        [
            "--quiet",
            "--source",
            str(tmp_path),
            "--output-dir",
            str(tmp_path / "output"),
        ]
    )
    failures = ["blind prover probe 1 is invalid: target duality is malformed"]
    return seed, anchor, candidate, paths, artifacts, args, failures


def test_only_mathematical_invalid_probe_failures_trigger_statement_repair() -> None:
    probe = {
        "attempts": [
            {
                "mode": "blind",
                "index": 1,
                "outcome": "invalid",
                "reason": "The positive and refutation targets are not exact duals.",
            },
            {
                "mode": "refute",
                "index": 1,
                "outcome": "invalid",
                "reason": "probe call failed: Codex CLI exited with code 1",
            },
            {
                "mode": "assisted",
                "index": 1,
                "outcome": "invalid",
                "reason": "The route is incomplete.",
            },
        ]
    }

    assert repairable_probe_failures(probe) == [
        "blind prover probe 1 is invalid: The positive and refutation targets are not exact duals."
    ]


def test_repaired_candidate_changes_only_allowed_frontier_fields() -> None:
    seed, anchor, candidate, _mechanisms, _assessment = _accepted_chain(1)
    response = _repair_response(candidate)
    failures = ["refute prover probe 1 is invalid: parameter choice is undefined"]
    trigger_hash = statement_repair_trigger_hash(candidate, failures)

    repaired = build_repaired_candidate(
        candidate,
        response,
        seed=seed,
        anchor=anchor,
        trigger_hash=trigger_hash,
    )

    assert repaired["id"] == candidate["id"]
    assert repaired["revision"] == candidate["revision"] + 1
    assert repaired["status"] == "active"
    assert repaired["validation_checks"] == candidate["validation_checks"]
    for field in (
        "title",
        "scope",
        "base_assumption_ids",
        "scope_constraints",
        "value_if_proved",
        "value_if_refuted",
    ):
        assert repaired["frontier"][field] == candidate["frontier"][field]
    assert repaired["mechanism_set"]["accepted_mechanism_ids"] == (
        candidate["mechanism_set"]["accepted_mechanism_ids"]
    )
    assert repaired["search_control"]["action"] == "revise_frontier"
    assert repaired["metadata"]["problem_statement_normalization"]["count"] == 1


def test_repaired_candidate_rejects_target_id_change() -> None:
    seed, anchor, candidate, _mechanisms, _assessment = _accepted_chain(1)
    response = _repair_response(candidate)
    response["repaired_frontier_fields"]["positive_target"]["id"] = "weakened"

    with pytest.raises(ValueError, match="changed positive_target ID"):
        build_repaired_candidate(
            candidate,
            response,
            seed=seed,
            anchor=anchor,
            trigger_hash="trigger",
        )


def test_statement_repair_receipt_is_hash_bound() -> None:
    seed, anchor, candidate, _mechanisms, _assessment = _accepted_chain(1)
    failures = ["blind prover probe 1 is invalid: target duality failed"]
    trigger_hash = statement_repair_trigger_hash(candidate, failures)
    repaired = build_repaired_candidate(
        candidate,
        _repair_response(candidate),
        seed=seed,
        anchor=anchor,
        trigger_hash=trigger_hash,
    )
    receipt = build_statement_repair_receipt(
        source_candidate=candidate,
        trigger_hash=trigger_hash,
        probe_failures=failures,
        response=_repair_response(candidate),
        repaired_candidate=repaired,
        validation_mode="live",
    )

    assert statement_repair_receipt_errors(receipt) == []
    receipt["repair_summary"] = "tampered"
    assert "problem statement repair hash is stale" in statement_repair_receipt_errors(
        receipt
    )


def test_legacy_terminal_reason_recovers_only_probe_statement_invalidity() -> None:
    candidate = {
        "status": "rejected",
        "metadata": {
            "terminal_reason": (
                "refute prover probe 1 is invalid: The parameter-selection layer is undefined."
            )
        },
    }
    assert legacy_repairable_probe_failures(candidate) == [
        "refute prover probe 1 is invalid: The parameter-selection layer is undefined."
    ]
    candidate["metadata"]["terminal_reason"] = (
        "blind prover probe 1 is invalid: probe call failed: timeout"
    )
    assert legacy_repairable_probe_failures(candidate) == []


def test_normalization_uses_cached_attempt_and_persists_audit_sidecar(
    tmp_path: pathlib.Path,
) -> None:
    seed, anchor, candidate, mechanisms, assessment = _accepted_chain(1)
    paths = runner._artifact_paths(tmp_path / "output", tmp_path / "output" / "work")
    artifacts = runner._empty_artifacts()
    artifacts["research_candidates"] = [candidate]
    artifacts["joint_mechanisms"] = mechanisms
    artifacts["joint_coverage_assessments"] = [assessment]
    runner.write_jsonl(paths["problem_statement_repairs"], [])
    runner._checkpoint(paths, artifacts)
    failures = ["blind prover probe 1 is invalid: target duality is malformed"]

    class Normalizer:
        calls = 0

        def repair(self, current: dict, **kwargs: object) -> dict:
            del kwargs
            self.calls += 1
            return _repair_response(current)

    normalizer = Normalizer()
    args = runner.parse_args(
        [
            "--quiet",
            "--source",
            str(tmp_path),
            "--output-dir",
            str(tmp_path / "output"),
        ]
    )
    repaired = runner._run_problem_statement_normalization(
        candidate,
        failures=failures,
        seed=seed,
        anchor=anchor,
        args=args,
        paths=paths,
        normalizer=normalizer,
        artifacts=artifacts,
    )
    assert repaired is not None
    assert normalizer.calls == 1
    assert len(runner.read_jsonl(paths["problem_statement_repairs"])) == 1

    attempt = runner._joint_attempt_file(
        paths,
        "problem-statement-normalization",
        candidate["id"],
        statement_repair_trigger_hash(candidate, failures),
    )
    assert attempt.exists()
    paths["problem_statement_repairs"].unlink()
    runner.write_jsonl(paths["problem_statement_repairs"], [])
    artifacts["research_candidates"] = [candidate]
    repaired_again = runner._run_problem_statement_normalization(
        candidate,
        failures=failures,
        seed=seed,
        anchor=anchor,
        args=args,
        paths=paths,
        normalizer=normalizer,
        artifacts=artifacts,
    )
    assert repaired_again is not None
    assert normalizer.calls == 1


def test_normalization_retries_candidate_invalid_response(
    tmp_path: pathlib.Path,
) -> None:
    seed, anchor, candidate, paths, artifacts, args, failures = _normalization_case(
        tmp_path
    )

    class Normalizer:
        calls = 0
        contract_retries: list[object] = []

        def repair(self, current: dict, **kwargs: object) -> dict:
            self.calls += 1
            self.contract_retries.append(kwargs.get("contract_retry"))
            if self.calls == 1:
                return _candidate_invalid_repair_response(current)
            return _repair_response(current)

    normalizer = Normalizer()
    repaired = runner._run_problem_statement_normalization(
        candidate,
        failures=failures,
        seed=seed,
        anchor=anchor,
        args=args,
        paths=paths,
        normalizer=normalizer,
        artifacts=artifacts,
    )

    attempt = runner._joint_attempt_file(
        paths,
        "problem-statement-normalization",
        candidate["id"],
        statement_repair_trigger_hash(candidate, failures),
    )
    validation = runner.read_json_file(
        attempt.parent / "validation-attempt-01.json"
    )
    assert repaired is not None
    assert normalizer.calls == 2
    assert normalizer.contract_retries[0] is None
    assert isinstance(normalizer.contract_retries[1], dict)
    assert any(
        "formal-context assumptions are forbidden" in error
        for error in validation["errors"]
    )
    assert attempt.exists()
    assert len(runner.read_jsonl(paths["problem_statement_repairs"])) == 1


def test_normalization_invalidates_candidate_invalid_cache(
    tmp_path: pathlib.Path,
) -> None:
    seed, anchor, candidate, paths, artifacts, args, failures = _normalization_case(
        tmp_path
    )
    attempt = runner._joint_attempt_file(
        paths,
        "problem-statement-normalization",
        candidate["id"],
        statement_repair_trigger_hash(candidate, failures),
    )
    runner.write_json_file(attempt, _candidate_invalid_repair_response(candidate))

    class Normalizer:
        calls = 0

        def repair(self, current: dict, **kwargs: object) -> dict:
            del kwargs
            self.calls += 1
            return _repair_response(current)

    normalizer = Normalizer()
    repaired = runner._run_problem_statement_normalization(
        candidate,
        failures=failures,
        seed=seed,
        anchor=anchor,
        args=args,
        paths=paths,
        normalizer=normalizer,
        artifacts=artifacts,
    )

    assert repaired is not None
    assert normalizer.calls == 1
    assert runner.read_json_file(attempt) == _repair_response(candidate)


def test_normalization_atomically_prepares_frontier_revalidation(
    tmp_path: pathlib.Path,
) -> None:
    seed, anchor, candidate, paths, artifacts, args, failures = _normalization_case(
        tmp_path, mechanism_count=2
    )

    class Normalizer:
        def repair(self, current: dict, **kwargs: object) -> dict:
            del kwargs
            return _repair_response(current)

    repaired = runner._run_problem_statement_normalization(
        candidate,
        failures=failures,
        seed=seed,
        anchor=anchor,
        args=args,
        paths=paths,
        normalizer=Normalizer(),
        artifacts=artifacts,
    )

    assert repaired is not None
    assert repaired["frontier_signature"] != candidate["frontier_signature"]
    assert repaired["mechanism_set"]["accepted_mechanism_ids"] == []
    assert repaired["mechanism_set"]["pending_mechanism_id"]
    assert repaired["search_control"]["action"] == "awaiting_mechanism_review"
    assert artifacts["joint_coverage_assessments"][0]["status"] == "invalidated"
    pending_id = repaired["mechanism_set"]["pending_mechanism_id"]
    pending = next(
        item for item in artifacts["joint_mechanisms"] if item["id"] == pending_id
    )
    assert pending["status"] == "proposed"
    assert pending["frontier_signature"] == repaired["frontier_signature"]
    dependent = next(
        item
        for item in artifacts["joint_mechanisms"]
        if item["id"] != pending_id
    )
    assert dependent["status"] == "needs_revalidation"
    assert dependent["dependency_bindings"][0][
        "mechanism_revision_hash"
    ] == pending["joint_mechanism_revision_hash"]


def test_normalization_does_not_cache_candidate_invalid_response(
    tmp_path: pathlib.Path,
) -> None:
    seed, anchor, candidate, paths, artifacts, args, failures = _normalization_case(
        tmp_path
    )

    class Normalizer:
        calls = 0

        def repair(self, current: dict, **kwargs: object) -> dict:
            del kwargs
            self.calls += 1
            return _candidate_invalid_repair_response(current)

    normalizer = Normalizer()
    repaired = runner._run_problem_statement_normalization(
        candidate,
        failures=failures,
        seed=seed,
        anchor=anchor,
        args=args,
        paths=paths,
        normalizer=normalizer,
        artifacts=artifacts,
    )

    attempt = runner._joint_attempt_file(
        paths,
        "problem-statement-normalization",
        candidate["id"],
        statement_repair_trigger_hash(candidate, failures),
    )
    assert normalizer.calls == runner._MAX_JOINT_CONTRACT_RETRIES + 1
    assert repaired is None
    assert not attempt.exists()
    failure = runner.read_json_file(attempt.parent / "failure.json")
    assert failure["schema_version"] == "joint_agent_failure/v1"
    assert failure["stage"] == "probe_statement_repair"
    assert candidate["status"] == "invalidated"
    assert runner.read_jsonl(paths["problem_statement_repairs"]) == []


def test_legacy_rejected_candidate_is_reactivated_for_one_repair(
    tmp_path: pathlib.Path,
) -> None:
    seed, anchor, candidate, mechanisms, _assessment = _accepted_chain(1)
    candidate = copy.deepcopy(candidate)
    candidate["status"] = "rejected"
    candidate.setdefault("metadata", {})["terminal_reason"] = (
        "blind prover probe 1 is invalid: The targets are not exact logical duals."
    )
    # The live pipeline hashes the terminal metadata before persisting rejection.
    from conjecturer.pipeline.joint_contracts import _candidate_revision_hash

    candidate["candidate_revision_hash"] = _candidate_revision_hash(candidate)
    paths = runner._artifact_paths(tmp_path / "output", tmp_path / "output" / "work")
    artifacts = runner._empty_artifacts()
    artifacts["research_candidates"] = [candidate]
    artifacts["joint_mechanisms"] = mechanisms
    artifacts["candidate_challenges"] = [
        {
            "decision": "accept",
            "candidate_reference": {
                "id": candidate["id"],
                "revision_hash": candidate["candidate_revision_hash"],
            },
        }
    ]
    runner.write_jsonl(paths["problem_statement_repairs"], [])
    runner._checkpoint(paths, artifacts)
    state = {
        "candidate_ids": [candidate["id"]],
        "active_candidate_ids": [],
    }

    class Normalizer:
        def repair(self, current: dict, **kwargs: object) -> dict:
            del kwargs
            return _repair_response(current)

    args = runner.parse_args(
        [
            "--quiet",
            "--source",
            str(tmp_path),
            "--output-dir",
            str(tmp_path / "output"),
        ]
    )
    changed = runner._resume_legacy_problem_statement_repairs(
        seed,
        anchor=anchor,
        args=args,
        paths=paths,
        normalizer=Normalizer(),
        state=state,
        artifacts=artifacts,
    )

    repaired = artifacts["research_candidates"][0]
    assert changed is True
    assert repaired["status"] == "active"
    assert repaired["search_control"]["action"] == "awaiting_mechanism_review"
    assert repaired["mechanism_set"]["accepted_mechanism_ids"] == []
    assert repaired["mechanism_set"]["pending_mechanism_id"]
    assert repaired["metadata"]["problem_statement_normalization"]["count"] == 1
