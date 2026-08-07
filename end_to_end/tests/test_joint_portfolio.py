"""Regressions for parallel seed portfolios and iterative SOP generation."""

from __future__ import annotations

import copy
import pathlib

import pytest

_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
from conjecturer.pipeline import joint_agents, runner
from conjecturer.pipeline.contracts import canonical_hash
from conjecturer.pipeline.joint_agents import (
    PortfolioSemanticDeduplicator,
    SeedContinuationCritic,
    MechanismFrontierExplorer,
)
from conjecturer.pipeline.joint_contracts import (
    JOINT_PIPELINE_SCHEMA_VERSION,
    normalize_joint_pipeline_state,
    normalize_research_candidate,
)
from conjecturer.pipeline.portfolio import (
    candidate_problem_fingerprint,
    catalog_snapshot_hash,
    mechanism_core_hash,
    normalize_continuation_decision,
    normalize_dedup_decision,
    normalize_seed_portfolio,
    raw_seed_fingerprint,
    refresh_mechanism_catalog,
    route_fingerprint,
    semi_open_problem_fingerprint,
)

from end_to_end.tests.test_joint_contracts import (
    _accepted_chain,
    _candidate_payload,
    _mechanism_payload,
)
from end_to_end.tests.test_handoff_distillation import _strict_task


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
            "--source",
            str(source),
            "--output-dir",
            str(tmp_path / "output"),
            *extra,
        ]
    )


def _read(path: pathlib.Path) -> list[dict]:
    return runner.read_jsonl(path)


def test_parallel_defaults_seed_and_sop_portfolio_budgets() -> None:
    args = runner.parse_args(["--parallel", "10"])
    runner._resolve_portfolio_args(args)

    assert args.parallel == 10
    assert args.num_seeds == 10
    assert args.max_output_tasks_per_seed == 3
    assert args.max_sops_total == 30
    assert args.max_frontier_attempts_per_seed == 9

    explicit = runner.parse_args(["--parallel", "10", "--num-seeds", "4"])
    runner._resolve_portfolio_args(explicit)
    assert explicit.parallel == 10
    assert explicit.num_seeds == 4
    assert explicit.max_sops_total == 12
    assert explicit.max_regeneration_rounds == 3

    legacy_replacement_flag = runner.parse_args(
        ["--max-regeneration-rounds", "5"]
    )
    assert legacy_replacement_flag.max_regeneration_rounds == 5


def _slot_seed(slot: int, attempt: int = 1) -> dict:
    return {
        "id": f"seed-slot-{slot}-attempt-{attempt}",
        "source_boundary": {"minimal_delta": f"distinct delta {slot}"},
        "readiness": {
            "route_type": f"route-{slot}",
            "claim_shape": {
                "central_object": f"object-{slot}",
                "controlled_quantity": f"quantity-{slot}",
                "assumption_to_conclusion": f"implication-{slot}",
                "assumptions": [],
            },
        },
        "metadata": {
            "seed_slot": slot,
            "seed_slot_attempt": attempt,
            "generation_index": slot - 1,
        },
    }


def test_rejected_seed_slots_are_replaced_before_portfolio_search(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    args = _args(
        tmp_path,
        "--parallel",
        "4",
        "--num-seeds",
        "4",
        "--max-seed-replacements",
        "3",
    )
    runner._resolve_portfolio_args(args)
    output = tmp_path / "output"
    paths = runner._artifact_paths(output, output / "work")
    artifacts = runner._empty_artifacts()
    artifacts["raw_seeds"] = [_slot_seed(slot) for slot in range(1, 5)]
    replacement_slots: list[int] = []

    class ReplacementScout:
        def generate_replacement(self, source_pack, **kwargs):
            del source_pack
            slot = int(kwargs["seed_slot"])
            attempt = int(kwargs["seed_slot_attempt"])
            replacement_slots.append(slot)
            return _slot_seed(slot, attempt)

    def review_wave(**kwargs):
        current = copy.deepcopy(kwargs["artifacts"])
        for seed in kwargs["seeds"]:
            metadata = seed["metadata"]
            slot = int(metadata["seed_slot"])
            attempt = int(metadata["seed_slot_attempt"])
            if slot in {1, 2} and attempt == 1:
                current["branch_states"] = runner.upsert_record(
                    current["branch_states"],
                    {
                        "raw_seed_id": seed["id"],
                        "stage": "raw_seed",
                        "status": "raw_rejected",
                    },
                    key="raw_seed_id",
                )
                continue
            current["repaired_raw_seeds"] = runner.upsert_record(
                current["repaired_raw_seeds"], seed
            )
        return current

    monkeypatch.setattr(runner, "_run_seed_branches_parallel", review_wave)
    promoted = runner._ensure_valid_seed_slots(
        args=args,
        paths=paths,
        source_pack={},
        chunks=[],
        memory=runner.RunMemory(paths["memory"], enabled=False),
        blackboard=runner.BranchBlackboard(
            paths["branch_blackboard"], enabled=False
        ),
        scout=ReplacementScout(),
        explorer=object(),
        coverage_judge=object(),
        challenger=object(),
        statement_normalizer=object(),
        continuation_critic=object(),
        artifacts=artifacts,
        retrieval_identity={},
        retrieval_policy={},
    )

    assert replacement_slots == [1, 2]
    assert [item["metadata"]["seed_slot"] for item in promoted] == [1, 2, 3, 4]
    assert [item["metadata"]["seed_slot_attempt"] for item in promoted] == [
        2,
        2,
        1,
        1,
    ]


def test_seed_slot_replacement_budget_abandons_exhausted_slots(
    tmp_path: pathlib.Path,
) -> None:
    args = _args(
        tmp_path,
        "--parallel",
        "1",
        "--num-seeds",
        "2",
        "--max-seed-replacements",
        "0",
    )
    runner._resolve_portfolio_args(args)
    output = tmp_path / "output"
    paths = runner._artifact_paths(output, output / "work")
    artifacts = runner._empty_artifacts()
    promoted = _slot_seed(1)
    rejected = _slot_seed(2)
    artifacts["raw_seeds"] = [promoted, rejected]
    artifacts["repaired_raw_seeds"] = [promoted]
    artifacts["branch_states"] = [
        {
            "raw_seed_id": rejected["id"],
            "stage": "raw_seed",
            "status": "raw_rejected",
        }
    ]

    retained = runner._ensure_valid_seed_slots(
        args=args,
        paths=paths,
        source_pack={},
        chunks=[],
        memory=runner.RunMemory(paths["memory"], enabled=False),
        blackboard=runner.BranchBlackboard(
            paths["branch_blackboard"], enabled=False
        ),
        scout=object(),
        explorer=object(),
        coverage_judge=object(),
        challenger=object(),
        statement_normalizer=object(),
        continuation_critic=object(),
        artifacts=artifacts,
        retrieval_identity={},
        retrieval_policy={},
    )

    assert [item["id"] for item in retained] == [promoted["id"]]


def test_parallel_attempt_propagates_seed_review_scope(
    tmp_path: pathlib.Path,
) -> None:
    args = _args(tmp_path, "--parallel", "2", "--num-seeds", "2")
    output = tmp_path / "output"
    paths = runner._artifact_paths(output, output / "work")
    artifacts = runner._empty_artifacts()
    seed = _slot_seed(1)
    artifacts["raw_seeds"] = [seed]
    runner._checkpoint(paths, artifacts)

    args._seed_review_only = True
    review_attempt = runner._prepare_parallel_attempt(
        args=args,
        paths=paths,
        artifacts=artifacts,
        seed=seed,
        retrieval_identity={},
        retrieval_policy={},
    )
    review_ready = runner.read_json_file(
        pathlib.Path(review_attempt["root"]) / "ready.json"
    )

    assert review_attempt["seed_review_only"] is True
    assert review_attempt["run_to_completion"] is False
    assert review_ready["seed_review_only"] is True
    assert review_ready["run_to_completion"] is False

    args._seed_review_only = False
    deep_attempt = runner._prepare_parallel_attempt(
        args=args,
        paths=paths,
        artifacts=artifacts,
        seed=seed,
        retrieval_identity={},
        retrieval_policy={},
    )

    assert deep_attempt["seed_review_only"] is False
    assert deep_attempt["run_to_completion"] is True


def test_problem_fingerprint_ignores_route_but_route_fingerprint_does_not() -> None:
    seed, anchor, candidate, mechanisms, _ = _accepted_chain(2)
    alternate = copy.deepcopy(mechanisms)
    alternate[0]["key_move"] += " via an alternate decomposition"
    alternate[0]["joint_mechanism_revision_hash"] = "alternate"

    assert candidate_problem_fingerprint(candidate, anchor=anchor) == (
        candidate_problem_fingerprint(copy.deepcopy(candidate), anchor=anchor)
    )
    assert route_fingerprint(
        candidate, anchor=anchor, mechanisms=mechanisms
    ) != route_fingerprint(candidate, anchor=anchor, mechanisms=alternate)


def test_catalog_registers_every_critic_accepted_mechanism() -> None:
    seed, anchor, candidate, mechanisms, _ = _accepted_chain(2)
    receipts = [
        {
            "id": f"receipt-{index}",
            "status": "current",
            "mechanism_reference": {
                "id": mechanism["id"],
                "revision_hash": mechanism["joint_mechanism_revision_hash"],
            },
        }
        for index, mechanism in enumerate(mechanisms, start=1)
    ]
    artifacts = {
        "research_candidates": [candidate],
        "semi_open_problem_tasks": [],
        "mechanism_acceptance_receipts": receipts,
        "joint_mechanisms": mechanisms,
        "mechanism_catalog": [],
    }

    catalog = refresh_mechanism_catalog(artifacts)

    assert len(catalog) == 2
    assert {item["core_hash"] for item in catalog} == {
        mechanism_core_hash(item) for item in mechanisms
    }
    assert {item["status"] for item in catalog} == {"critic_accepted"}
    assert all(item["validation_envelopes"] for item in catalog)


def test_reused_core_is_candidate_local_and_cross_seed_requires_adaptation() -> None:
    seed, anchor, candidate, mechanisms, _ = _accepted_chain(1)
    artifacts = {
        "research_candidates": [candidate],
        "semi_open_problem_tasks": [],
        "mechanism_acceptance_receipts": [
            {
                "id": "receipt",
                "status": "current",
                "mechanism_reference": {
                    "id": mechanisms[0]["id"],
                    "revision_hash": mechanisms[0]["joint_mechanism_revision_hash"],
                },
            }
        ],
        "joint_mechanisms": mechanisms,
        "mechanism_catalog": [],
    }
    catalog = refresh_mechanism_catalog(artifacts)
    artifacts["mechanism_catalog"] = catalog
    portfolio = normalize_seed_portfolio(
        {"catalog_snapshot_hash": catalog_snapshot_hash(catalog)},
        seed=seed,
        anchor=anchor,
    )
    reused = copy.deepcopy(mechanisms[0])
    reused.setdefault("metadata", {})["reuse_core_reference"] = {
        "id": catalog[0]["id"],
        "mode": "exact",
        "catalog_snapshot_hash": portfolio["catalog_snapshot_hash"],
    }

    assert runner._mechanism_reuse_errors(
        reused,
        seed=seed,
        candidate=candidate,
        portfolio=portfolio,
        artifacts=artifacts,
    ) == []

    other_seed = copy.deepcopy(seed)
    other_seed["id"] = "other-seed"
    assert "cross-seed mechanism reuse must use adaptation mode" in (
        runner._mechanism_reuse_errors(
            reused,
            seed=other_seed,
            candidate=candidate,
            portfolio=portfolio,
            artifacts=artifacts,
        )
    )
    reused["metadata"]["reuse_core_reference"]["mode"] = "adapt"
    assert runner._mechanism_reuse_errors(
        reused,
        seed=other_seed,
        candidate=candidate,
        portfolio=portfolio,
        artifacts=artifacts,
    ) == []


def test_next_frontier_explorer_receives_prior_sops_and_catalog_by_path(
    tmp_path: pathlib.Path, monkeypatch
) -> None:
    seed, anchor, _, _, _ = _accepted_chain(1)
    portfolio = normalize_seed_portfolio(
        {
            "generation": 2,
            "accepted_sop_ids": ["sop-1"],
            "mechanism_core_ids": ["mechanism-core::one"],
            "catalog_snapshot_hash": "catalog-snapshot",
        },
        seed=seed,
        anchor=anchor,
    )
    captured: dict = {}

    def fake_call(prompt: str, payload: dict, **kwargs: object) -> dict:
        assert prompt
        captured.update(payload)
        proposal = _mechanism_payload(
            output_id="reused_output",
            output_statement="A reused mechanism output is available.",
        )
        proposal["reuse_core_id"] = "mechanism-core::one"
        proposal["reuse_mode"] = "exact"
        return {
            "candidate": _candidate_payload(action="propose_mechanism"),
            "mechanism_proposal": proposal,
            "split_candidates": [],
        }

    monkeypatch.setattr(joint_agents, "call_llm", fake_call)
    files = {
        name: (tmp_path / f"{name}.jsonl").resolve()
        for name in (
            "raw_seeds",
            "target_anchors",
            "research_candidates",
            "joint_mechanisms",
            "joint_coverage_assessments",
            "mechanism_acceptance_receipts",
            "candidate_challenges",
            "critic_decisions",
            "semi_open_problem_tasks",
            "seed_portfolios",
            "mechanism_catalog",
            "portfolio_dedup_decisions",
            "seed_continuation_decisions",
        )
    }
    result = MechanismFrontierExplorer().explore(
        seed,
        anchor,
        candidate_id="portfolio-candidate",
        candidate_index=1,
        round_number=1,
        previous=None,
        parent_candidate_ids=[],
        split_count=0,
        final_repairs=0,
        artifact_files=files,
        dry_run=False,
        source_pack_file=(tmp_path / "source.json").resolve(),
        portfolio=portfolio,
    )

    assert captured["portfolio_generation"] == 2
    assert captured["seed_portfolio_state_hash"] == portfolio["state_hash"]
    assert captured["artifact_files"]["semi_open_problem_tasks"] == str(
        files["semi_open_problem_tasks"]
    )
    assert captured["artifact_files"]["mechanism_catalog"] == str(
        files["mechanism_catalog"]
    )
    assert result["joint_mechanism"]["metadata"]["reuse_core_reference"] == {
        "id": "mechanism-core::one",
        "mode": "exact",
        "catalog_snapshot_hash": "catalog-snapshot",
    }

def test_dry_run_dedup_collapses_same_problem_with_different_routes(
    tmp_path: pathlib.Path,
) -> None:
    first = _strict_task(tmp_path)
    first["id"] = "task-a"
    second = copy.deepcopy(first)
    second["id"] = "task-b"
    second["mechanism_bundle_reference"]["id"] = "alternate-route"
    assert semi_open_problem_fingerprint(first) == semi_open_problem_fingerprint(
        second
    )

    decision = PortfolioSemanticDeduplicator().deduplicate(
        [first, second],
        new_task_ids=["task-a", "task-b"],
        wave=1,
        artifact_files={},
        dry_run=True,
        source_pack_file=tmp_path / "source.json",
    )

    assert decision["duplicate_clusters"] == [
        {
            "representative_id": "task-a",
            "duplicate_ids": ["task-b"],
            "relation": "equivalent",
            "mathematical_comparison": (
                "The deterministic normalized problem fingerprints agree."
            ),
        }
    ]


def test_completed_global_dedup_attempt_is_reused_before_checkpoint(
    tmp_path: pathlib.Path,
) -> None:
    task = _strict_task(tmp_path)
    task["id"] = "pending-dedup-task"
    task["status"] = "accepted"
    artifacts = runner._empty_artifacts()
    artifacts["semi_open_problem_tasks"] = [task]
    args = _args(tmp_path)
    output = tmp_path / "output"
    paths = runner._artifact_paths(output, output / "work")
    first = PortfolioSemanticDeduplicator()
    runner._apply_global_portfolio_dedup(
        [task["id"]],
        wave=1,
        args=args,
        paths=paths,
        source_pack={},
        deduplicator=first,
        artifacts=artifacts,
    )
    artifacts["portfolio_dedup_decisions"] = []

    class UnexpectedDeduplicator:
        def deduplicate(self, *args: object, **kwargs: object) -> dict:
            del args, kwargs
            raise AssertionError("completed dedup attempt was rerun")

    runner._apply_global_portfolio_dedup(
        [task["id"]],
        wave=1,
        args=args,
        paths=paths,
        source_pack={},
        deduplicator=UnexpectedDeduplicator(),
        artifacts=artifacts,
    )

    assert len(artifacts["portfolio_dedup_decisions"]) == 1


def test_continuation_claim_gets_independent_dry_run_review(
    tmp_path: pathlib.Path,
) -> None:
    seed, anchor, candidate, _, _ = _accepted_chain(1)
    portfolio = normalize_seed_portfolio(
        {
            "generation": 2,
            "accepted_sop_ids": ["sop-1"],
            "mechanism_core_ids": ["mechanism-core::one"],
        },
        seed=seed,
        anchor=anchor,
    )

    decision = SeedContinuationCritic().review(
        seed,
        anchor,
        portfolio,
        candidate,
        artifact_files={},
        dry_run=True,
        source_pack_file=tmp_path / "source.json",
    )

    assert decision["decision"] == "exhausted"
    assert decision["reviewed_sop_ids"] == ["sop-1"]
    assert decision["reviewed_mechanism_core_ids"] == ["mechanism-core::one"]


def test_continuation_ids_bind_candidate_revision_within_one_generation() -> None:
    seed, anchor, candidate, _, _ = _accepted_chain(1)
    portfolio = normalize_seed_portfolio({"generation": 2}, seed=seed, anchor=anchor)
    alternate = copy.deepcopy(candidate)
    alternate["id"] = "candidate-2"
    alternate["candidate_revision_hash"] = "alternate-revision"

    first = normalize_continuation_decision(
        {"decision": "exhausted"},
        seed=seed,
        portfolio=portfolio,
        candidate=candidate,
    )
    second = normalize_continuation_decision(
        {"decision": "exhausted"},
        seed=seed,
        portfolio=portfolio,
        candidate=alternate,
    )

    assert first["id"] != second["id"]


def test_dedup_rejects_overlapping_clusters_and_nonaccepted_representative() -> None:
    tasks = [
        {"id": "task-a", "status": "accepted"},
        {"id": "task-b", "status": "invalidated"},
        {"id": "task-c", "status": "accepted"},
    ]
    decision = normalize_dedup_decision(
        {
            "duplicate_clusters": [
                {"representative_id": "task-a", "duplicate_ids": ["task-b"]},
                {"representative_id": "task-b", "duplicate_ids": ["task-c"]},
            ]
        },
        wave=1,
        new_task_ids=["task-b", "task-c"],
    )

    errors = runner._portfolio_dedup_decision_errors(
        decision,
        wave=1,
        new_task_ids=["task-b", "task-c"],
        tasks=tasks,
    )

    assert "duplicate representative must be a current accepted task" in errors
    assert "duplicate clusters must be disjoint and cannot form chains or cycles" in errors


def test_dedup_requires_explicit_equivalence_evidence_and_objection() -> None:
    tasks = [
        {"id": "task-a", "status": "accepted"},
        {"id": "task-b", "status": "accepted"},
    ]
    decision = normalize_dedup_decision(
        {
            "duplicate_clusters": [
                {"representative_id": "task-a", "duplicate_ids": ["task-b"]}
            ]
        },
        wave=1,
        new_task_ids=["task-b"],
    )

    errors = runner._portfolio_dedup_decision_errors(
        decision,
        wave=1,
        new_task_ids=["task-b"],
        tasks=tasks,
    )
    assert "strongest_objection is required" in errors
    assert "duplicate cluster relation must be equivalent" in errors
    assert "duplicate cluster mathematical comparison is required" in errors


def test_continuation_review_must_cover_every_current_task_and_core() -> None:
    seed, anchor, candidate, _, _ = _accepted_chain(1)
    portfolio = normalize_seed_portfolio(
        {
            "generation": 2,
            "accepted_sop_ids": ["sop-1", "sop-2"],
            "mechanism_core_ids": ["mechanism-core::one", "mechanism-core::two"],
        },
        seed=seed,
        anchor=anchor,
    )
    decision = normalize_continuation_decision(
        {
            "decision": "exhausted",
            "reviewed_sop_ids": ["sop-1"],
            "reviewed_mechanism_core_ids": ["mechanism-core::one"],
            "strongest_objection": "The unreviewed records may contain a residual route.",
        },
        seed=seed,
        portfolio=portfolio,
        candidate=candidate,
    )

    errors = runner._seed_continuation_decision_errors(
        decision,
        seed=seed,
        portfolio=portfolio,
        candidate=candidate,
    )
    assert "reviewed SOP IDs must exactly cover the current portfolio" in errors
    assert (
        "reviewed mechanism core IDs must exactly cover the current portfolio"
        in errors
    )


def test_scheduler_rejects_explorer_seed_exhaustion_claim(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = joint_agents.MechanismFrontierExplorer

    class ExhaustingExplorer(original):
        def explore(self, seed: dict, anchor: dict, **kwargs: object) -> dict:
            raw = _candidate_payload(action="exhaust_seed")
            candidate = normalize_research_candidate(
                raw,
                seed=seed,
                anchor=anchor,
                candidate_id=str(kwargs["candidate_id"]),
                round_number=int(kwargs["round_number"]),
                previous=kwargs.get("previous"),
                parent_candidate_ids=list(kwargs.get("parent_candidate_ids", [])),
                split_count=int(kwargs["split_count"]),
                final_repairs=int(kwargs["final_repairs"]),
            )
            return {
                "candidate": candidate,
                "joint_mechanism": None,
                "split_candidates": [],
            }

    monkeypatch.setattr(runner, "MechanismFrontierExplorer", ExhaustingExplorer)
    result = runner.run(_args(tmp_path))

    assert result["semi_open_problem_task_count"] == 0
    failure_files = list(
        (tmp_path / "output" / "work" / "joint_attempts").rglob("failure.json")
    )
    assert failure_files
    failures = [runner.read_json_file(path) for path in failure_files]
    assert all(
        failure["schema_version"] == "joint_agent_failure/v1"
        and failure["stage"] == "joint_frontier_mechanism"
        and "action is invalid" in " ".join(failure["validation_errors"])
        for failure in failures
    )


def test_normal_run_does_not_call_legacy_seed_continuation(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unexpected_review(*args: object, **kwargs: object) -> dict:
        del args, kwargs
        raise AssertionError("legacy continuation review was called")

    monkeypatch.setattr(joint_agents.SeedContinuationCritic, "review", unexpected_review)
    result = runner.run(_args(tmp_path, "--max-sops-per-seed", "1"))
    assert result["semi_open_problem_task_count"] == 1
    assert result["paper_level_conjecture_count"] == 1
    assert _read(
        tmp_path / "output" / "work" / "seed_continuation_decisions.jsonl"
    ) == []


def test_parallel_ten_creates_ten_valid_seed_slots_and_ten_sops(
    tmp_path: pathlib.Path,
) -> None:
    result = runner.run(
        _args(
            tmp_path,
            "--parallel",
            "10",
            "--max-sops-per-seed",
            "1",
            "--max-sops-total",
            "10",
        )
    )
    output = tmp_path / "output"
    seeds = _read(output / "repaired_raw_seeds.jsonl")
    tasks = [
        item
        for item in _read(output / "semi_open_problem_tasks.jsonl")
        if item.get("status") == "accepted"
    ]
    portfolios = _read(output / "work" / "seed_portfolios.jsonl")

    assert result["raw_seed_count"] >= 10
    assert len(seeds) == 10
    assert len({raw_seed_fingerprint(item) for item in seeds}) == 10
    assert sorted((item.get("metadata") or {}).get("seed_slot") for item in seeds) == list(
        range(1, 11)
    )
    assert len(tasks) == 10
    assert len(portfolios) == 10
    assert all(item["status"] == "cap_reached" for item in portfolios)


def test_parallel_seed_worker_runs_to_per_seed_cap_in_one_deep_attempt(
    tmp_path: pathlib.Path,
) -> None:
    result = runner.run(
        _args(
            tmp_path,
            "--parallel",
            "2",
            "--num-seeds",
            "2",
            "--max-sops-per-seed",
            "3",
            "--max-sops-total",
            "6",
        )
    )
    output = tmp_path / "output"
    portfolios = _read(output / "work" / "seed_portfolios.jsonl")
    ready_files = sorted(
        (output / "work" / "parallel").glob("*/attempt-*/ready.json")
    )
    ready_records = [runner.read_json_file(path) for path in ready_files]
    deep_attempts = [
        item
        for item in ready_records
        if not item.get("seed_review_only", False)
    ]

    assert result["semi_open_problem_task_count"] == 6
    assert sorted(item["generation"] for item in portfolios) == [3, 3]
    assert all(item["status"] == "cap_reached" for item in portfolios)
    assert len(deep_attempts) == 2
    assert all(item["run_to_completion"] is True for item in deep_attempts)


def test_parallel_tail_seed_uses_run_to_completion_worker(
    tmp_path: pathlib.Path,
) -> None:
    result = runner.run(
        _args(
            tmp_path,
            "--parallel",
            "2",
            "--num-seeds",
            "3",
            "--max-sops-per-seed",
            "1",
            "--max-sops-total",
            "3",
        )
    )
    output = tmp_path / "output"
    ready_files = sorted(
        (output / "work" / "parallel").glob("*/attempt-*/ready.json")
    )
    ready_records = [runner.read_json_file(path) for path in ready_files]
    deep_attempts = [
        item for item in ready_records if not item.get("seed_review_only", False)
    ]

    assert result["semi_open_problem_task_count"] == 3
    assert len(deep_attempts) == 3
    assert sorted(item["portfolio_wave"] for item in deep_attempts) == [1, 1, 2]
    assert all(item["run_to_completion"] is True for item in deep_attempts)


def test_one_seed_iterates_until_three_sop_cap_and_resumes_without_growth(
    tmp_path: pathlib.Path,
) -> None:
    first = runner.run(_args(tmp_path))
    output = tmp_path / "output"
    portfolios = _read(output / "work" / "seed_portfolios.jsonl")
    tasks_before = _read(output / "semi_open_problem_tasks.jsonl")

    assert first["semi_open_problem_task_count"] == 3
    assert portfolios[0]["generation"] == 3
    assert portfolios[0]["status"] == "cap_reached"
    assert len(portfolios[0]["accepted_sop_ids"]) == 3

    resumed = runner.run(_args(tmp_path, "--resume"))
    assert resumed["semi_open_problem_task_count"] == 3
    assert _read(output / "semi_open_problem_tasks.jsonl") == tasks_before


@pytest.mark.parametrize(
    "schema_version",
    ["joint_research_pipeline/v3", "joint_research_pipeline/v0-garbage"],
)
def test_legacy_joint_state_is_rejected_without_migration(
    schema_version: str,
) -> None:
    seed, anchor, _, _, _ = _accepted_chain(1)
    portfolio = normalize_seed_portfolio({}, seed=seed, anchor=anchor)
    state = normalize_joint_pipeline_state(
        {
            "generation": portfolio["generation"],
            "frontier_attempts": portfolio["frontier_attempts"],
            "portfolio_state_hash": portfolio["state_hash"],
        },
        seed=seed,
        anchor=anchor,
    )
    state["schema_version"] = schema_version
    artifacts = runner._empty_artifacts()
    artifacts["raw_seeds"] = [seed]
    artifacts["target_anchors"] = [anchor]
    artifacts["seed_portfolios"] = [portfolio]
    artifacts["joint_search_states"] = [state]

    with pytest.raises(RuntimeError, match="intentionally incompatible"):
        runner._validate_resume_artifact_versions(artifacts)


def test_v7_joint_state_remains_resumable_under_its_original_policy() -> None:
    seed, anchor, _, _, _ = _accepted_chain(1)
    portfolio = normalize_seed_portfolio({}, seed=seed, anchor=anchor)
    state = normalize_joint_pipeline_state(
        {
            "generation": portfolio["generation"],
            "frontier_attempts": portfolio["frontier_attempts"],
            "portfolio_state_hash": portfolio["state_hash"],
        },
        seed=seed,
        anchor=anchor,
    )
    state["schema_version"] = "joint_research_pipeline/v7"
    artifacts = runner._empty_artifacts()
    artifacts["raw_seeds"] = [seed]
    artifacts["target_anchors"] = [anchor]
    artifacts["seed_portfolios"] = [portfolio]
    artifacts["joint_search_states"] = [state]

    runner._validate_resume_artifact_versions(
        artifacts,
        expected_pipeline_schema="joint_research_pipeline/v7",
    )


def test_runtime_state_hashes_bind_status_and_revision() -> None:
    seed, anchor, _, _, _ = _accepted_chain(1)
    portfolio = normalize_seed_portfolio({}, seed=seed, anchor=anchor)
    portfolio["status"] = "exhausted"
    portfolio["revision"] = 999
    assert "seed portfolio state_hash is stale" in runner.seed_portfolio_errors(
        portfolio, seed=seed, anchor=anchor
    )

    state = normalize_joint_pipeline_state(
        {"portfolio_state_hash": "initial"}, seed=seed, anchor=anchor
    )
    state["status"] = "exhausted"
    state["revision"] = 999
    assert "joint_pipeline.state_hash is stale" in runner.joint_pipeline_state_errors(
        state, seed=seed, anchor=anchor
    )


def test_parallel_delta_keeps_operational_only_changes() -> None:
    baseline = runner._empty_artifacts()
    current = copy.deepcopy(baseline)
    baseline["research_candidates"] = [
        {"id": "candidate", "status": "active", "revision": 1, "metadata": {}}
    ]
    current["research_candidates"] = [
        {
            "id": "candidate",
            "status": "rejected",
            "revision": 2,
            "metadata": {"terminal_reason": "duplicate"},
        }
    ]

    delta = runner._artifact_delta(baseline, current)

    assert delta["research_candidates"] == current["research_candidates"]


def test_global_duplicate_reactivates_seed_that_only_hit_per_seed_cap() -> None:
    seed, anchor, candidate, _, _ = _accepted_chain(1)
    candidate["status"] = "accepted"
    task = {
        "id": "duplicate-task",
        "status": "accepted",
        "raw_seed_reference": {"id": seed["id"]},
        "metadata": {
            "joint_candidate_reference": {
                "id": candidate["id"],
                "revision_hash": candidate["candidate_revision_hash"],
            }
        },
    }
    portfolio = normalize_seed_portfolio(
        {
            "accepted_sop_ids": [task["id"]],
            "status": "cap_reached",
            "stop_reason": "per-seed SOP cap reached",
        },
        seed=seed,
        anchor=anchor,
    )
    state = normalize_joint_pipeline_state(
        {
            "candidate_ids": [candidate["id"]],
            "accepted_candidate_ids": [candidate["id"]],
            "emitted_task_ids": [task["id"]],
            "portfolio_state_hash": portfolio["state_hash"],
            "status": "cap_reached",
        },
        seed=seed,
        anchor=anchor,
    )
    artifacts = runner._empty_artifacts()
    artifacts["research_candidates"] = [candidate]
    artifacts["semi_open_problem_tasks"] = [task]
    projection_metadata = copy.deepcopy(task["metadata"])
    artifacts["target_capability_contracts"] = [
        {"id": "duplicate-target", "metadata": projection_metadata}
    ]
    artifacts["frontier_items"] = [
        {"id": "duplicate-frontier", "metadata": projection_metadata}
    ]
    artifacts["mechanisms"] = [
        {"id": "duplicate-mechanism", "metadata": projection_metadata}
    ]
    artifacts["mechanism_bundles"] = [
        {"id": "duplicate-bundle", "metadata": projection_metadata}
    ]
    artifacts["mechanism_support_requests"] = [
        {"id": "duplicate-bundle::support-1"}
    ]
    artifacts["mechanism_relations"] = [
        {
            "id": "duplicate-relation",
            "source_mechanism_id": "duplicate-mechanism",
            "target_mechanism_id": "duplicate-mechanism",
        }
    ]
    artifacts["seed_portfolios"] = [portfolio]
    artifacts["joint_search_states"] = [state]

    runner._invalidate_duplicate_sop(
        task["id"],
        representative_id="representative-task",
        decision_id="dedup-decision",
        artifacts=artifacts,
    )

    assert artifacts["semi_open_problem_tasks"] == []
    for kind in (
        "target_capability_contracts",
        "frontier_items",
        "mechanisms",
        "mechanism_support_requests",
        "mechanism_relations",
        "mechanism_bundles",
    ):
        assert artifacts[kind] == []
    assert artifacts["seed_portfolios"][0]["status"] == "active"
    assert artifacts["seed_portfolios"][0]["accepted_sop_ids"] == []
    assert artifacts["joint_search_states"][0]["status"] == "generation_complete"
    assert artifacts["joint_search_states"][0]["portfolio_state_hash"] == (
        artifacts["seed_portfolios"][0]["state_hash"]
    )


def test_resume_reopens_cap_reached_seed_after_budget_increase(
    tmp_path: pathlib.Path,
) -> None:
    seed, anchor, _, _, _ = _accepted_chain(1)
    task = {
        "id": "accepted-task",
        "status": "accepted",
        "raw_seed_reference": {"id": seed["id"]},
    }
    portfolio = normalize_seed_portfolio(
        {
            "accepted_sop_ids": [task["id"]],
            "status": "cap_reached",
            "stop_reason": "per-seed SOP cap reached",
            "stop_budget": {"kind": "per_seed_sop", "limit": 1, "observed": 1},
        },
        seed=seed,
        anchor=anchor,
    )
    artifacts = runner._empty_artifacts()
    artifacts["semi_open_problem_tasks"] = [task]
    artifacts["seed_portfolios"] = [portfolio]
    args = _args(
        tmp_path,
        "--max-sops-per-seed",
        "2",
        "--max-sops-total",
        "2",
    )

    runner._reopen_budget_limited_portfolios(args=args, artifacts=artifacts)

    assert artifacts["seed_portfolios"][0]["status"] == "active"


def test_checkpoint_v3_repairs_public_scheduler_downgrade_without_role_calls(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner.run(
        _args(
            tmp_path,
            "--max-sops-per-seed",
            "1",
            "--max-sops-total",
            "1",
        )
    )
    output = tmp_path / "output"
    work = output / "work"
    tasks_before = (output / "semi_open_problem_tasks.jsonl").read_text(
        encoding="utf-8"
    )
    states_before = _read(work / "joint_search_states.jsonl")
    plans_before = _read(work / "seed_generation_plans.jsonl")
    portfolios_before = _read(work / "seed_portfolios.jsonl")
    dedup_before = _read(work / "portfolio_dedup_decisions.jsonl")
    catalog_before = _read(output / "mechanism_catalog.jsonl")
    states = copy.deepcopy(states_before)
    assert states_before
    for state in states:
        state["schema_version"] = "joint_research_pipeline/v3"
        state["status"] = "complete"
        state["state_hash"] = canonical_hash(
            {key: item for key, item in state.items() if key != "state_hash"}
        )
    runner.write_jsonl(work / "joint_search_states.jsonl", states)
    for path in (
        work / "seed_generation_plans.jsonl",
        work / "seed_portfolios.jsonl",
        work / "portfolio_dedup_decisions.jsonl",
        output / "mechanism_catalog.jsonl",
    ):
        runner.write_jsonl(path, [])

    def unexpected_role_call(*args: object, **kwargs: object) -> dict:
        del args, kwargs
        raise AssertionError("v3 resume migration must not call a mathematical role")

    monkeypatch.setattr(joint_agents.SeedPortfolioPlanner, "plan", unexpected_role_call)
    monkeypatch.setattr(
        joint_agents.PortfolioSemanticDeduplicator,
        "deduplicate",
        unexpected_role_call,
    )
    monkeypatch.setattr(
        joint_agents.MechanismFrontierExplorer,
        "explore",
        unexpected_role_call,
    )
    resumed = runner.run(
        _args(
            tmp_path,
            "--max-sops-per-seed",
            "1",
            "--max-sops-total",
            "1",
            "--resume",
        )
    )

    assert resumed["semi_open_problem_task_count"] == 1
    assert (output / "semi_open_problem_tasks.jsonl").read_text(
        encoding="utf-8"
    ) == tasks_before
    assert _read(work / "joint_search_states.jsonl") == states_before
    assert _read(work / "seed_generation_plans.jsonl") == plans_before
    assert _read(work / "seed_portfolios.jsonl") == portfolios_before
    assert _read(work / "portfolio_dedup_decisions.jsonl") == dedup_before
    assert _read(output / "mechanism_catalog.jsonl") == catalog_before
