"""Regressions for established SOP portfolios and paper-level composition."""

from __future__ import annotations

import copy
import pathlib

import pytest

_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
from conjecturer.pipeline import runner
from conjecturer.pipeline.contracts import canonical_hash
from conjecturer.pipeline.fixtures import mock_raw_seeds
from conjecturer.pipeline.joint_contracts import build_target_anchor
from conjecturer.pipeline.sop_portfolio import (
    build_sop_bundle,
    build_sop_capability,
    normalize_sop_coverage_assessment,
    sop_bundle_errors,
    sop_capability_errors,
    sop_coverage_errors,
)


def _task(task_id: str, seed_id: str, statement: str) -> dict:
    task = {
        "id": task_id,
        "raw_seed_reference": {"id": seed_id, "record_file": "/tmp/raw.jsonl"},
        "positive_target": {"id": f"positive-{task_id}", "statement": statement},
        "revision": 1,
        "status": "accepted",
    }
    task["semi_open_revision_hash"] = canonical_hash(task)
    return task


def _args(tmp_path: pathlib.Path, *extra: str) -> object:
    source = tmp_path / "source"
    source.mkdir(exist_ok=True)
    return runner.parse_args(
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
            "--source",
            str(source),
            "--output-dir",
            str(tmp_path / "output"),
            *extra,
        ]
    )


def test_sop_capabilities_form_a_closed_serial_bundle() -> None:
    seed = copy.deepcopy(mock_raw_seeds()[0])
    anchor = build_target_anchor(seed, source_pack_hash="pack-hash")
    first_task = _task("sop-1", seed["id"], "Established result one.")
    second_task = _task("sop-2", seed["id"], "Established result two.")
    first = build_sop_capability(first_task)
    second = build_sop_capability(
        second_task,
        required_capability_ids=[first["id"]],
    )
    assert sop_capability_errors(first, task=first_task) == []
    assert sop_capability_errors(second, task=second_task) == []

    coverage = normalize_sop_coverage_assessment(
        {
            "decision": "sufficient",
            "decision_reason": "The two established results cover the seed.",
            "covered_raw_seed_aspects": ["main route", "boundary route"],
            "remaining_gaps": [],
            "selected_sop_capability_ids": [first["id"], second["id"]],
            "main_sop_capability_id": second["id"],
            "sop_roles": {
                first["id"]: "bridge_result",
                second["id"]: "main_result",
            },
            "composition_order": [first["id"], second["id"]],
            "next_frontier_brief": {},
            "strongest_objection": "No remaining bounded gap.",
        },
        seed=seed,
        anchor=anchor,
        capability_records=[first, second],
    )
    assert sop_coverage_errors(
        coverage,
        seed=seed,
        anchor=anchor,
        capability_records=[first, second],
    ) == []
    bundle = build_sop_bundle(
        seed=seed,
        anchor=anchor,
        capability_records=[first, second],
        coverage=coverage,
        coverage_status="sufficient",
    )
    assert sop_bundle_errors(
        bundle,
        capability_records=[first, second],
        coverage=coverage,
    ) == []
    assert [
        item["sop_capability_id"] for item in bundle["composition_steps"]
    ] == [first["id"], second["id"]]


def test_v6_cli_allows_only_one_bounded_two_child_split() -> None:
    with pytest.raises(SystemExit):
        runner.parse_args(["--initial-candidates", "2"])
    assert runner.parse_args(["--max-active-candidates", "2"]).max_active_candidates == 2
    assert runner.parse_args(["--max-splits-per-candidate", "1"]).max_splits_per_candidate == 1
    with pytest.raises(SystemExit):
        runner.parse_args(["--max-active-candidates", "3"])
    with pytest.raises(SystemExit):
        runner.parse_args(["--max-splits-per-candidate", "2"])


def test_budget_limited_run_composes_paper_and_resumes_idempotently(
    tmp_path: pathlib.Path,
) -> None:
    first = runner.run(
        _args(
            tmp_path,
            "--max-sops-per-seed",
            "2",
            "--max-sops-total",
            "2",
        )
    )
    output = tmp_path / "output"
    papers_before = runner.read_jsonl(output / "paper_level_conjectures.jsonl")
    capabilities = runner.read_jsonl(output / "sop_capabilities.jsonl")
    bundles = runner.read_jsonl(output / "sop_bundles.jsonl")
    assert first["semi_open_problem_task_count"] == 2
    assert first["paper_level_conjecture_count"] == 1
    assert len(capabilities) == 2
    assert [item["requires"] for item in capabilities] == [[], []]
    assert bundles[0]["coverage_status"] == "budget_limited"
    assert papers_before[0]["status"] == "accepted"

    resumed = runner.run(
        _args(
            tmp_path,
            "--max-sops-per-seed",
            "2",
            "--max-sops-total",
            "2",
            "--resume",
        )
    )
    assert resumed["paper_level_conjecture_count"] == 1
    assert runner.read_jsonl(output / "paper_level_conjectures.jsonl") == papers_before


def test_sufficient_coverage_stops_before_sop_cap(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class SufficientCoverage:
        def assess(self, seed, anchor, portfolio, capability_records, **kwargs):
            del portfolio, kwargs
            capability_id = capability_records[0]["id"]
            return normalize_sop_coverage_assessment(
                {
                    "decision": "sufficient",
                    "decision_reason": "One established SOP covers the raw seed.",
                    "covered_raw_seed_aspects": ["complete seed"],
                    "remaining_gaps": [],
                    "selected_sop_capability_ids": [capability_id],
                    "main_sop_capability_id": capability_id,
                    "sop_roles": {capability_id: "main_result"},
                    "composition_order": [capability_id],
                    "next_frontier_brief": {},
                    "strongest_objection": "None.",
                },
                seed=seed,
                anchor=anchor,
                capability_records=capability_records,
            )

    monkeypatch.setattr(
        runner, "SopPortfolioCoverageArchitect", SufficientCoverage
    )
    result = runner.run(
        _args(
            tmp_path,
            "--max-sops-per-seed",
            "3",
            "--max-sops-total",
            "3",
        )
    )
    output = tmp_path / "output"
    portfolios = runner.read_jsonl(output / "work" / "seed_portfolios.jsonl")
    bundles = runner.read_jsonl(output / "sop_bundles.jsonl")
    assert result["semi_open_problem_task_count"] == 1
    assert result["paper_level_conjecture_count"] == 1
    assert portfolios[0]["status"] == "covered"
    assert bundles[0]["coverage_status"] == "sufficient"
