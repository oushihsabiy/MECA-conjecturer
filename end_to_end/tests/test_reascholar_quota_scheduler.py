"""Focused tests for ReaScholar-only retrieval and quota scheduling."""

from __future__ import annotations

import json
import os
import pathlib
import signal
import sys
import threading
import time
from types import SimpleNamespace

import pytest

_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
from reascholar_optimization_50 import run as quota_runner
from reascholar_optimization_50 import migrate_direct_sop_run
from conjecturer.infrastructure import llm, retrieval
from conjecturer.pipeline.checkpoint_store import commit_checkpoint
from conjecturer.pipeline import runner


class _FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._body = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        del exc_type, exc, traceback

    def read(self) -> bytes:
        return self._body


def _sop(record_id: str, statement: str) -> dict:
    return {
        "id": record_id,
        "schema_version": "semi_open_problem/v9",
        "status": "accepted",
        "title": record_id,
        "positive_target": {"statement": statement},
        "refutation_target": {"statement": f"refute {statement}"},
        "scope_and_assumptions": {"scope_limits": []},
        "validation_mode": "live",
        "acceptance_state": "accepted",
    }


def _write_sop_checkpoint(output: pathlib.Path, records: list[dict]) -> None:
    work = output / "work" / "checkpoints"
    commit_checkpoint(
        artifacts={"semi_open_problem_tasks": records},
        public_paths={
            "semi_open_problem_tasks": output / "semi_open_problem_tasks.jsonl"
        },
        generations_dir=work / "generations",
        current_path=work / "CURRENT",
    )


def _running_seed_job(
    tmp_path: pathlib.Path,
) -> tuple[dict, dict, dict, str, pathlib.Path]:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)
    state = quota_runner._initial_state(
        config, run_id="test", config_hash=quota_runner._config_hash(config)
    )
    domain_id = str(config["domains"][0]["id"])
    job = quota_runner._new_seed_job(state, tmp_path, domain_id=domain_id)
    job["status"] = "running"
    pipeline = quota_runner._seed_job_output(tmp_path, job)
    lease = quota_runner._prepare_launch_lease(
        state,
        kind="seed_job",
        key=str(job["job_id"]),
        domain_id=domain_id,
        run_id="test",
        pipeline_dir=pipeline,
    )
    return config, state, job, domain_id, pipeline


def test_default_config_has_exact_final_quota() -> None:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)

    quota_runner._validate_config(config)

    assert quota_runner._quota_total(config) == 50


def test_hard_frontier_config_has_exact_hundred_problem_quota() -> None:
    config = quota_runner._read_json(
        quota_runner.PROJECT_ROOT / "config_hard_frontier_100.json"
    )

    quota_runner._validate_config(config)

    assert quota_runner._quota_total(config) == 100
    assert config["run_id"] == "hard_frontier_100"
    assert all(
        int(domain["max_seed_slots"]) >= int(domain["quota"])
        for domain in config["domains"]
    )


def test_explorer_refutation_command_uses_local_config_and_eight_fresh_seats() -> None:
    config_file = (
        quota_runner.PROJECT_ROOT / "config_explorer_refutation_100.json"
    )
    config = quota_runner._read_json(config_file)
    quota_runner._validate_config(config)

    command_file = (
        _PROJECT_ROOT
        / "commands"
        / "run_reascholar_explorer_refutation_100_from_scratch.txt"
    )
    commands = [
        line.strip()
        for line in command_file.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    expected_runtime_config = (
        "export CONJECTURER_CONFIG_PATH=/root/workspace/benchmark/"
        "conjecturer-explorer-refutation/end_to_end/config/config.json"
    )

    assert quota_runner._quota_total(config) == 100
    assert config["run_id"] == "explorer_refutation_100_v2"
    assert "export PARALLEL=8" in commands
    assert expected_runtime_config in commands
    assert any(command.startswith("test ! -e \"$RUN_ROOT\"") for command in commands)
    assert not any("CHUNG_BENCHMARK" in command for command in commands)
    assert commands[-1] == (
        "exec ./reascholar_optimization_50/run.sh --config "
        "/root/workspace/benchmark/conjecturer-explorer-refutation/"
        "reascholar_optimization_50/config_explorer_refutation_100.json"
    )


def test_status_uses_configured_quota_total(
    capsys: pytest.CaptureFixture[str], tmp_path: pathlib.Path
) -> None:
    config = quota_runner._read_json(
        quota_runner.PROJECT_ROOT / "config_hard_frontier_100.json"
    )
    state = quota_runner._initial_state(config, run_id="test", config_hash="hash")

    quota_runner._print_status(config, state, run_root=tmp_path)

    assert "total\t0/100" in capsys.readouterr().out


def test_selection_deduplicates_cross_domain_sops_and_writes_shared_memory(
    tmp_path: pathlib.Path,
) -> None:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)
    state = quota_runner._initial_state(config, run_id="test", config_hash="hash")
    first = config["domains"][0]["id"]
    second = config["domains"][1]["id"]
    for domain_id, record in (
        (first, _sop("sop-a", "same conjecture")),
        (second, _sop("sop-b", "same conjecture")),
    ):
        output = tmp_path / "domains" / domain_id / "pipeline"
        _write_sop_checkpoint(output, [record])

    selected = quota_runner._synchronize_selection(config, tmp_path, state)

    assert len(selected[first]) == 1
    assert selected[second] == []
    assert len(quota_runner._read_jsonl(tmp_path / "selected_final_sops.jsonl")) == 1
    memory = quota_runner._read_jsonl(tmp_path / "shared_portfolio_memory.jsonl")
    assert memory[0]["kind"] == "accepted_cross_domain_sop"
    duplicates = quota_runner._read_jsonl(tmp_path / "selection_duplicates.jsonl")
    assert duplicates == [
        {
            "duplicate_domain_id": second,
            "duplicate_record_id": "sop-b",
            "fingerprint": duplicates[0]["fingerprint"],
            "kept_domain_id": first,
            "kept_record_id": "sop-a",
            "reason": "same canonical mathematical problem",
            "schema_version": "selection_duplicate/v1",
        }
    ]


def test_selection_reads_checkpoint_instead_of_tampered_public_jsonl(
    tmp_path: pathlib.Path,
) -> None:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)
    state = quota_runner._initial_state(config, run_id="test", config_hash="hash")
    domain_id = config["domains"][0]["id"]
    output = tmp_path / "domains" / domain_id / "pipeline"
    _write_sop_checkpoint(output, [_sop("checkpoint-sop", "trusted")])
    (output / "semi_open_problem_tasks.jsonl").write_text(
        json.dumps({"id": "tampered", "status": "accepted"}) + "\n",
        encoding="utf-8",
    )

    selected = quota_runner._synchronize_selection(config, tmp_path, state)

    assert [item["id"] for item in selected[domain_id]] == ["checkpoint-sop"]


def test_selection_fingerprint_preserves_direct_scope_constraints(
    tmp_path: pathlib.Path,
) -> None:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)
    state = quota_runner._initial_state(config, run_id="test", config_hash="hash")
    first = config["domains"][0]["id"]
    second = config["domains"][1]["id"]
    records = []
    for record_id, constraint in (("sop-a", "x is bounded"), ("sop-b", "x is coercive")):
        record = _sop(record_id, "same conjecture")
        record["scope_and_assumptions"] = {
            "scope": "finite dimensions",
            "scope_constraints": [{"id": "SC1", "statement": constraint}],
        }
        records.append(record)
    _write_sop_checkpoint(tmp_path / "domains" / first / "pipeline", [records[0]])
    _write_sop_checkpoint(tmp_path / "domains" / second / "pipeline", [records[1]])

    selected = quota_runner._synchronize_selection(config, tmp_path, state)

    assert len(selected[first]) == 1
    assert len(selected[second]) == 1
    assert quota_runner._read_jsonl(tmp_path / "selection_duplicates.jsonl") == []


def test_uncommitted_public_sop_does_not_count_or_block_retry(
    tmp_path: pathlib.Path,
) -> None:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)
    state = quota_runner._initial_state(config, run_id="test", config_hash="hash")
    domain_id = config["domains"][0]["id"]
    output = tmp_path / "domains" / domain_id / "pipeline"
    output.mkdir(parents=True)
    (output / "semi_open_problem_tasks.jsonl").write_text(
        json.dumps(_sop("uncommitted", "must not count")) + "\n",
        encoding="utf-8",
    )
    (output / "work" / "checkpoints" / "generations").mkdir(parents=True)

    selected = quota_runner._synchronize_selection(config, tmp_path, state)

    assert selected[domain_id] == []


def test_pipeline_command_enforces_scholar_only_and_global_parallel(
    tmp_path: pathlib.Path,
) -> None:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)
    command = quota_runner._pipeline_command(
        config,
        config["domains"][0],
        run_root=tmp_path,
        seed_target=4,
        parallel=3,
    )

    assert command[command.index("--retrieval-mode") + 1] == "scholar_only"
    assert command[command.index("--parallel") + 1] == "3"
    assert command[command.index("--num-seeds") + 1] == "4"
    assert "--shared-memory-file" in command
    assert "--skip-paper-level" in command
    assert command.count("--scholar-domain-id") == 2
    assert command[command.index("--scholar-max-retries") + 1] == "2"


def test_scheduler_lock_rejects_second_writer(tmp_path: pathlib.Path) -> None:
    lock = tmp_path / "scheduler.lock"

    with quota_runner._exclusive_scheduler_lock(lock):
        with pytest.raises(RuntimeError, match="already active"):
            with quota_runner._exclusive_scheduler_lock(lock):
                pytest.fail("second scheduler must not acquire the run lock")


def test_failed_scholar_preflight_does_not_advance_scheduler_state(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)
    args = quota_runner._parser().parse_args(["--run-id", "test"])
    monkeypatch.setattr(quota_runner, "_preflight_runtime_config", lambda: tmp_path)
    monkeypatch.setattr(
        quota_runner,
        "_preflight_scholar",
        lambda value: (_ for _ in ()).throw(RuntimeError("scholar unavailable")),
    )

    with pytest.raises(RuntimeError, match="scholar unavailable"):
        quota_runner._run_scheduler_locked(
            args,
            config,
            run_root=tmp_path,
            run_id="test",
            config_hash=quota_runner._config_hash(config),
        )

    state = quota_runner._read_json(tmp_path / "scheduler_state.json")
    assert state["status"] == "failed"
    assert state["scheduler_error"]["stage"] == "scholar_preflight"
    assert all(
        domain["consecutive_failures"] == 0
        for domain in state["domains"].values()
    )


def test_runtime_config_preflight_uses_environment_path(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "codex-home"
    home.mkdir()
    (home / "auth.json").write_text(
        json.dumps({"OPENAI_API_KEY": "test-key"}),
        encoding="utf-8",
    )
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "provider": "codex_cli",
                "codex": {
                    "enabled": True,
                    "base_url": "https://relay.example/v1",
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("CONJECTURER_CONFIG_PATH", str(config))
    monkeypatch.setenv("CONJECTURER_CODEX_HOME", str(home))

    assert quota_runner._preflight_runtime_config() == config.resolve()


def test_retry_blocked_requeues_abandoned_jobs_and_resets_domain_budget(
    tmp_path: pathlib.Path,
) -> None:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)
    state = quota_runner._initial_state(config, run_id="test", config_hash="hash")
    domain_id = str(config["domains"][0]["id"])
    job = quota_runner._new_seed_job(state, tmp_path, domain_id=domain_id)
    job.update({"status": "abandoned", "failure_attempts": 3})
    state["domains"][domain_id].update(
        {"status": "blocked_failures", "consecutive_failures": 3}
    )

    retried = quota_runner._retry_blocked_work(config, state)

    assert retried == [job["job_id"]]
    assert job["status"] == "queued"
    assert job["failure_attempts"] == 0
    assert job["prior_failure_attempts"] == 3
    assert job["retry_cycles"] == 1
    assert state["domains"][domain_id]["status"] == "pending"
    assert state["domains"][domain_id]["consecutive_failures"] == 0


def test_pipeline_cleanup_runs_for_scheduler_sigterm(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class InterruptingOutput:
        def __iter__(self):
            raise quota_runner.SchedulerTermination(signal.SIGTERM)

    class FakeProcess:
        stdout = InterruptingOutput()

        def __init__(self) -> None:
            self.terminated = False

        def poll(self):
            return None

        def terminate(self) -> None:
            self.terminated = True

        def wait(self, timeout=None):
            del timeout
            return 143

    process = FakeProcess()
    monkeypatch.setattr(quota_runner.subprocess, "Popen", lambda *a, **k: process)

    with pytest.raises(quota_runner.SchedulerTermination):
        quota_runner._run_pipeline(
            ["fake"], log_file=tmp_path / "pipeline.log", domain_id="test"
        )

    assert process.terminated


def test_child_result_classification_uses_durable_run_status(
    tmp_path: pathlib.Path,
) -> None:
    pipeline = tmp_path / "pipeline"
    status_file = pipeline / "work" / "run_status.json"

    quota_runner._atomic_json(
        status_file,
        {"schema_version": "joint_run_status/v1", "status": "completed"},
    )
    assert quota_runner._pipeline_result(
        returncode=0, pipeline_dir=pipeline
    )["outcome"] == "completed"

    quota_runner._atomic_json(
        status_file,
        {
            "schema_version": "joint_run_status/v1",
            "status": "interrupted",
            "error_summary": {"exit_code": 143, "retryable": False},
        },
    )
    assert quota_runner._pipeline_result(
        returncode=143, pipeline_dir=pipeline
    )["outcome"] == "interrupted"

    quota_runner._atomic_json(
        status_file,
        {
            "schema_version": "joint_run_status/v1",
            "status": "failed",
            "error_summary": {"retryable": False, "message": "bad lineage"},
        },
    )
    assert quota_runner._pipeline_result(
        returncode=1, pipeline_dir=pipeline
    )["outcome"] == "non_retryable_failure"

    status_file.unlink()
    assert quota_runner._pipeline_result(
        returncode=0, pipeline_dir=pipeline
    )["outcome"] == "retryable_failure"


@pytest.mark.parametrize(
    "returncode",
    [
        -signal.SIGINT,
        128 + signal.SIGINT,
        -signal.SIGTERM,
        128 + signal.SIGTERM,
        -signal.SIGHUP,
        128 + signal.SIGHUP,
        -signal.SIGKILL,
        128 + signal.SIGKILL,
    ],
)
def test_signal_exit_with_unfinished_status_is_interrupted(
    tmp_path: pathlib.Path,
    returncode: int,
) -> None:
    pipeline = tmp_path / "pipeline"
    quota_runner._atomic_json(
        pipeline / "work" / "run_status.json",
        {
            "schema_version": "joint_run_status/v1",
            "status": "running",
            "scheduler_launch_id": "launch-current",
            "scheduler_job_id": "seed-000001",
            "scheduler_run_id": "run-current",
        },
    )

    result = quota_runner._pipeline_result(
        returncode=returncode,
        pipeline_dir=pipeline,
        expected_launch_id="launch-current",
        expected_job_id="seed-000001",
        expected_run_id="run-current",
    )

    assert result["outcome"] == "interrupted"


def test_watchdog_intent_still_charges_a_signal_exit(
    tmp_path: pathlib.Path,
) -> None:
    pipeline = tmp_path / "pipeline"
    quota_runner._atomic_json(
        pipeline / "work" / "run_status.json",
        {"schema_version": "joint_run_status/v1", "status": "running"},
    )

    result = quota_runner._pipeline_result(
        returncode=-signal.SIGKILL,
        pipeline_dir=pipeline,
        watchdog_reason="watchdog total runtime exceeded 10 seconds",
    )

    assert result["outcome"] == "retryable_failure"


def test_matching_completed_status_is_authoritative_over_killed_exit(
    tmp_path: pathlib.Path,
) -> None:
    pipeline = tmp_path / "pipeline"
    quota_runner._atomic_json(
        pipeline / "work" / "run_status.json",
        {
            "schema_version": "joint_run_status/v1",
            "status": "completed",
            "scheduler_launch_id": "launch-current",
            "scheduler_job_id": "seed-000001",
            "scheduler_run_id": "run-current",
        },
    )

    result = quota_runner._pipeline_result(
        returncode=137,
        pipeline_dir=pipeline,
        expected_launch_id="launch-current",
        expected_job_id="seed-000001",
        expected_run_id="run-current",
    )
    stale = quota_runner._pipeline_result(
        returncode=137,
        pipeline_dir=pipeline,
        expected_launch_id="launch-next",
        expected_job_id="seed-000001",
        expected_run_id="run-current",
    )
    wrong_job = quota_runner._pipeline_result(
        returncode=0,
        pipeline_dir=pipeline,
        expected_launch_id="launch-current",
        expected_job_id="seed-000002",
        expected_run_id="run-current",
    )
    wrong_run = quota_runner._pipeline_result(
        returncode=0,
        pipeline_dir=pipeline,
        expected_launch_id="launch-current",
        expected_job_id="seed-000001",
        expected_run_id="run-next",
    )

    assert result["outcome"] == "completed"
    assert stale["outcome"] == "interrupted"
    assert stale["run_status_condition"] == "launch_mismatch"
    assert wrong_job["outcome"] == "interrupted"
    assert wrong_job["run_status_condition"] == "job_mismatch"
    assert wrong_run["outcome"] == "interrupted"
    assert wrong_run["run_status_condition"] == "run_mismatch"


@pytest.mark.parametrize("pipeline_status", ["running", "completed", "failed"])
@pytest.mark.parametrize(
    "missing_field",
    ["scheduler_launch_id", "scheduler_job_id", "scheduler_run_id"],
)
def test_reconcile_requires_complete_scheduler_identity(
    tmp_path: pathlib.Path,
    pipeline_status: str,
    missing_field: str,
) -> None:
    config, state, job, domain_id, pipeline = _running_seed_job(tmp_path)
    lease = job["launch_lease"]
    status = {
        "schema_version": "joint_run_status/v1",
        "status": pipeline_status,
        "pid": 321,
        "scheduler_launch_id": lease["launch_id"],
        "scheduler_job_id": job["job_id"],
        "scheduler_run_id": lease["run_id"],
        "error_summary": {"retryable": True, "message": "child failure"},
    }
    status.pop(missing_field)
    quota_runner._atomic_json(pipeline / "work" / "run_status.json", status)

    quota_runner._reconcile_seed_jobs(
        config, tmp_path, state, reject_live_orphans=True
    )

    assert job["status"] == "queued"
    assert job["failure_attempts"] == 0
    assert state["domains"][domain_id]["consecutive_failures"] == 0
    assert job["launch_lease"]["outcome"] == "interrupted"


def test_live_status_pid_requires_complete_scheduler_identity(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _config, _state, job, _domain_id, pipeline = _running_seed_job(tmp_path)
    lease = job["launch_lease"]
    status = {
        "pid": 321,
        "scheduler_launch_id": lease["launch_id"],
        "scheduler_job_id": job["job_id"],
        "scheduler_run_id": lease["run_id"],
    }
    monkeypatch.setattr(quota_runner, "_pid_is_alive", lambda pid: pid == 321)
    monkeypatch.setattr(
        quota_runner, "_process_command_matches", lambda pid, path: pid == 321
    )
    monkeypatch.setattr(quota_runner.os, "getpgid", lambda pid: pid)

    assert quota_runner._launch_identity_is_live(
        lease, status, pipeline_dir=pipeline
    ) == (True, 321, 321)
    for field in (
        "scheduler_launch_id",
        "scheduler_job_id",
        "scheduler_run_id",
    ):
        incomplete = dict(status)
        incomplete.pop(field)
        assert quota_runner._launch_identity_is_live(
            lease, incomplete, pipeline_dir=pipeline
        ) == (False, 0, 0)


def test_reconcile_accepts_completed_status_with_full_scheduler_identity(
    tmp_path: pathlib.Path,
) -> None:
    config, state, job, domain_id, pipeline = _running_seed_job(tmp_path)
    lease = job["launch_lease"]
    quota_runner._atomic_json(
        pipeline / "work" / "run_status.json",
        {
            "schema_version": "joint_run_status/v1",
            "status": "completed",
            "scheduler_launch_id": lease["launch_id"],
            "scheduler_job_id": job["job_id"],
            "scheduler_run_id": lease["run_id"],
        },
    )

    quota_runner._reconcile_seed_jobs(
        config, tmp_path, state, reject_live_orphans=True
    )

    assert job["status"] == "completed"
    assert job["failure_attempts"] == 0
    assert state["domains"][domain_id]["consecutive_failures"] == 0


def test_prelease_compatibility_rejects_partial_scheduler_identity(
    tmp_path: pathlib.Path,
) -> None:
    config, state, job, domain_id, pipeline = _running_seed_job(tmp_path)
    job.pop("launch_lease")
    quota_runner._atomic_json(
        pipeline / "work" / "run_status.json",
        {
            "schema_version": "joint_run_status/v1",
            "status": "completed",
            "scheduler_job_id": job["job_id"],
            "scheduler_run_id": "test",
        },
    )

    quota_runner._reconcile_seed_jobs(
        config, tmp_path, state, reject_live_orphans=True
    )

    assert job["status"] == "queued"
    assert job["failure_attempts"] == 0
    assert state["domains"][domain_id]["consecutive_failures"] == 0


def test_prepared_launch_ignores_stale_failed_status_without_charging_budget(
    tmp_path: pathlib.Path,
) -> None:
    config, state, job, domain_id, pipeline = _running_seed_job(tmp_path)
    quota_runner._atomic_json(
        pipeline / "work" / "run_status.json",
        {
            "schema_version": "joint_run_status/v1",
            "status": "failed",
            "scheduler_launch_id": "previous-launch",
            "error_summary": {"retryable": True, "message": "old failure"},
        },
    )

    quota_runner._reconcile_seed_jobs(
        config, tmp_path, state, reject_live_orphans=True
    )

    assert job["status"] == "queued"
    assert job["failure_attempts"] == 0
    assert state["domains"][domain_id]["consecutive_failures"] == 0
    assert job["accounted_launch_id"] == job["launch_lease"]["launch_id"]
    assert job["launch_lease"]["outcome"] == "interrupted"


def test_matching_terminal_failure_is_accounted_exactly_once(
    tmp_path: pathlib.Path,
) -> None:
    config, state, job, domain_id, pipeline = _running_seed_job(tmp_path)
    lease = job["launch_lease"]
    lease["phase"] = "spawned"
    quota_runner._atomic_json(
        pipeline / "work" / "run_status.json",
        {
            "schema_version": "joint_run_status/v1",
            "status": "failed",
            "scheduler_launch_id": lease["launch_id"],
            "scheduler_job_id": job["job_id"],
            "scheduler_run_id": lease["run_id"],
            "error_summary": {"retryable": True, "message": "child failure"},
        },
    )

    quota_runner._reconcile_seed_jobs(
        config, tmp_path, state, reject_live_orphans=True
    )
    quota_runner._reconcile_seed_jobs(
        config, tmp_path, state, reject_live_orphans=True
    )

    assert job["failure_attempts"] == 1
    assert state["domains"][domain_id]["consecutive_failures"] == 1
    assert job["accounted_launch_id"] == lease["launch_id"]


def test_durable_watchdog_intent_is_recovered_and_accounted_once(
    tmp_path: pathlib.Path,
) -> None:
    config, state, job, domain_id, pipeline = _running_seed_job(tmp_path)
    lease = job["launch_lease"]
    lease["phase"] = "terminating"
    lease["termination_kind"] = "watchdog"
    lease["termination_reason"] = "watchdog total runtime exceeded 10 seconds"
    quota_runner._atomic_json(
        pipeline / "work" / "run_status.json",
        {
            "schema_version": "joint_run_status/v1",
            "status": "interrupted",
            "scheduler_launch_id": lease["launch_id"],
            "scheduler_job_id": job["job_id"],
            "scheduler_run_id": lease["run_id"],
            "error_summary": {"exit_code": 143, "retryable": False},
        },
    )

    quota_runner._reconcile_seed_jobs(
        config, tmp_path, state, reject_live_orphans=True
    )
    quota_runner._reconcile_seed_jobs(
        config, tmp_path, state, reject_live_orphans=True
    )

    assert job["failure_attempts"] == 1
    assert state["domains"][domain_id]["consecutive_failures"] == 1
    assert "watchdog" in job["last_failure_reason"]


@pytest.mark.parametrize(
    "mismatched_field",
    ["scheduler_launch_id", "scheduler_job_id", "scheduler_run_id"],
)
def test_durable_watchdog_intent_ignores_stale_status_identity(
    tmp_path: pathlib.Path,
    mismatched_field: str,
) -> None:
    config, state, job, domain_id, pipeline = _running_seed_job(tmp_path)
    lease = job["launch_lease"]
    lease.update(
        {
            "phase": "terminating",
            "termination_kind": "watchdog",
            "termination_reason": "watchdog total runtime exceeded 10 seconds",
        }
    )
    status = {
        "schema_version": "joint_run_status/v1",
        "status": "interrupted",
        "scheduler_launch_id": lease["launch_id"],
        "scheduler_job_id": job["job_id"],
        "scheduler_run_id": lease["run_id"],
        "error_summary": {"exit_code": 143, "retryable": False},
    }
    status[mismatched_field] = "stale-identity"
    quota_runner._atomic_json(pipeline / "work" / "run_status.json", status)

    quota_runner._reconcile_seed_jobs(
        config, tmp_path, state, reject_live_orphans=True
    )
    quota_runner._reconcile_seed_jobs(
        config, tmp_path, state, reject_live_orphans=True
    )

    assert job["failure_attempts"] == 1
    assert state["domains"][domain_id]["consecutive_failures"] == 1
    assert "watchdog" in job["last_failure_reason"]


def test_live_matching_orphan_is_terminated_and_requeued_without_failure(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config, state, job, domain_id, pipeline = _running_seed_job(tmp_path)
    lease = job["launch_lease"]
    lease.update({"phase": "spawned", "pid": 321, "pgid": 321})
    quota_runner._atomic_json(
        pipeline / "work" / "run_status.json",
        {
            "schema_version": "joint_run_status/v1",
            "status": "running",
            "pid": 321,
            "scheduler_launch_id": lease["launch_id"],
            "scheduler_job_id": job["job_id"],
            "scheduler_run_id": lease["run_id"],
        },
    )
    terminated: list[tuple[int, int]] = []
    monkeypatch.setattr(
        quota_runner,
        "_launch_identity_is_live",
        lambda *args, **kwargs: (True, 321, 321),
    )
    monkeypatch.setattr(
        quota_runner,
        "_terminate_orphaned_launch",
        lambda pid, pgid: terminated.append((pid, pgid)),
    )

    quota_runner._reconcile_seed_jobs(
        config, tmp_path, state, reject_live_orphans=True
    )

    assert terminated == [(321, 321)]
    assert job["status"] == "queued"
    assert job["failure_attempts"] == 0
    assert state["domains"][domain_id]["consecutive_failures"] == 0


def test_prepared_lease_recovers_child_from_exec_handshake_before_spawn_commit(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config, state, job, domain_id, pipeline = _running_seed_job(tmp_path)
    command = [
        sys.executable,
        "-c",
        "import time; time.sleep(60)",
        str(pipeline.resolve()),
    ]
    handshake_file = quota_runner._launch_handshake_file(pipeline)
    lease = quota_runner._prepare_launch_lease(
        state,
        kind="seed_job",
        key=job["job_id"],
        domain_id=domain_id,
        run_id="test",
        pipeline_dir=pipeline,
        command=command,
        handshake_file=handshake_file,
    )
    state_file = tmp_path / "scheduler_state.json"
    quota_runner._atomic_json(state_file, state)
    running = quota_runner._start_pipeline_process(
        command,
        log_file=tmp_path / "pipeline.log",
        key=job["job_id"],
        kind="seed_job",
        domain_id=domain_id,
        launch_environment={
            quota_runner.SCHEDULER_LAUNCH_ID_ENV: lease["launch_id"],
            quota_runner.SCHEDULER_JOB_ID_ENV: job["job_id"],
            quota_runner.SCHEDULER_RUN_ID_ENV: "test",
            quota_runner.SCHEDULER_HANDSHAKE_FILE_ENV: str(
                handshake_file.resolve()
            ),
            quota_runner.SCHEDULER_PIPELINE_DIR_ENV: str(pipeline.resolve()),
        },
    )
    terminated: list[tuple[int, int]] = []

    try:
        deadline = time.monotonic() + 5.0
        while not handshake_file.is_file() and time.monotonic() < deadline:
            assert running.process.poll() is None
            time.sleep(0.01)
        assert handshake_file.is_file()
        persisted = quota_runner._read_json(state_file)
        persisted_job = persisted["jobs"][job["job_id"]]
        assert persisted_job["launch_lease"]["phase"] == "prepared"
        assert persisted_job["launch_lease"]["pid"] == 0

        def terminate(pid: int, pgid: int) -> None:
            terminated.append((pid, pgid))
            os.killpg(pgid, signal.SIGTERM)
            running.process.wait(timeout=5)

        monkeypatch.setattr(quota_runner, "_terminate_orphaned_launch", terminate)
        quota_runner._reconcile_seed_jobs(
            config, tmp_path, persisted, reject_live_orphans=True
        )

        recovered = persisted["jobs"][job["job_id"]]
        assert terminated == [(running.process.pid, running.process.pid)]
        assert running.process.poll() is not None
        assert recovered["status"] == "queued"
        assert recovered["failure_attempts"] == 0
        assert persisted["domains"][domain_id]["consecutive_failures"] == 0
        assert recovered["accounted_launch_id"] == lease["launch_id"]
    finally:
        if running.process.poll() is None:
            os.killpg(running.process.pid, signal.SIGKILL)
        quota_runner._finish_pipeline_process(running)


def test_prepared_lease_waits_for_late_handshake_within_grace(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config, state, job, domain_id, pipeline = _running_seed_job(tmp_path)
    command = ["fake-child", "--output-dir", str(pipeline.resolve())]
    handshake_file = quota_runner._launch_handshake_file(pipeline)
    lease = quota_runner._prepare_launch_lease(
        state,
        kind="seed_job",
        key=job["job_id"],
        domain_id=domain_id,
        run_id="test",
        pipeline_dir=pipeline,
        command=command,
        handshake_file=handshake_file,
    )
    lease["handshake_grace_seconds"] = 0.5
    handshake = {
        "schema_version": quota_runner.LAUNCH_HANDSHAKE_SCHEMA,
        "scheduler_launch_id": lease["launch_id"],
        "scheduler_job_id": job["job_id"],
        "scheduler_run_id": "test",
        "pid": 321,
        "pgid": 321,
        "session_id": 321,
        "hostname": quota_runner.socket.gethostname(),
        "boot_id": lease["boot_id"],
        "process_start_ticks": "123",
        "output_dir": str(pipeline.resolve()),
        "command": command,
        "command_sha256": quota_runner._command_hash(command),
    }
    terminated: list[tuple[int, int]] = []
    monkeypatch.setattr(
        quota_runner, "_discover_prepared_launch_process", lambda *a, **k: {}
    )
    monkeypatch.setattr(
        quota_runner,
        "_launch_identity_is_live",
        lambda active_lease, record, **kwargs: (
            (True, 321, 321)
            if record.get("schema_version") == quota_runner.LAUNCH_HANDSHAKE_SCHEMA
            else (False, 0, 0)
        ),
    )
    monkeypatch.setattr(
        quota_runner,
        "_terminate_orphaned_launch",
        lambda pid, pgid: terminated.append((pid, pgid)),
    )

    writer = threading.Thread(
        target=lambda: (
            time.sleep(0.05),
            quota_runner._atomic_json(handshake_file, handshake),
        )
    )
    writer.start()
    try:
        quota_runner._reconcile_seed_jobs(
            config, tmp_path, state, reject_live_orphans=True
        )
    finally:
        writer.join(timeout=2)

    assert not writer.is_alive()
    assert terminated == [(321, 321)]
    assert job["status"] == "queued"
    assert job["failure_attempts"] == 0
    assert state["domains"][domain_id]["consecutive_failures"] == 0


def test_status_preserves_prepared_launch_without_waiting_for_handshake(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config, state, job, domain_id, pipeline = _running_seed_job(tmp_path)
    command = ["fake-child", "--output-dir", str(pipeline.resolve())]
    quota_runner._prepare_launch_lease(
        state,
        kind="seed_job",
        key=job["job_id"],
        domain_id=domain_id,
        run_id="test",
        pipeline_dir=pipeline,
        command=command,
        handshake_file=quota_runner._launch_handshake_file(pipeline),
    )
    monkeypatch.setattr(
        quota_runner, "_discover_prepared_launch_process", lambda *a, **k: {}
    )
    monkeypatch.setattr(
        quota_runner.time,
        "sleep",
        lambda seconds: pytest.fail("read-only status must not wait for handshake"),
    )

    quota_runner._reconcile_seed_jobs(
        config, tmp_path, state, reject_live_orphans=False
    )

    assert job["status"] == "running"
    assert job["failure_attempts"] == 0


def test_launch_handshake_is_strictly_bound_to_lease_and_command(
    tmp_path: pathlib.Path,
) -> None:
    _config, state, job, domain_id, pipeline = _running_seed_job(tmp_path)
    command = ["fake-child", "--output-dir", str(pipeline.resolve())]
    lease = quota_runner._prepare_launch_lease(
        state,
        kind="seed_job",
        key=job["job_id"],
        domain_id=domain_id,
        run_id="test",
        pipeline_dir=pipeline,
        command=command,
        handshake_file=quota_runner._launch_handshake_file(pipeline),
    )
    handshake = {
        "schema_version": quota_runner.LAUNCH_HANDSHAKE_SCHEMA,
        "scheduler_launch_id": lease["launch_id"],
        "scheduler_job_id": job["job_id"],
        "scheduler_run_id": "test",
        "pid": 321,
        "pgid": 321,
        "session_id": 321,
        "hostname": quota_runner.socket.gethostname(),
        "boot_id": lease["boot_id"],
        "process_start_ticks": "123",
        "output_dir": str(pipeline.resolve()),
        "command": command,
        "command_sha256": quota_runner._command_hash(command),
    }
    assert quota_runner._launch_handshake_matches_lease(
        handshake, lease, pipeline_dir=pipeline
    )

    mutations = {
        "scheduler_launch_id": "wrong-launch",
        "scheduler_job_id": "wrong-job",
        "scheduler_run_id": "wrong-run",
        "hostname": "wrong-host",
        "boot_id": "wrong-boot",
        "process_start_ticks": "",
        "output_dir": str((tmp_path / "wrong-output").resolve()),
        "command_sha256": "0" * 64,
        "pgid": 999,
        "session_id": 999,
    }
    for field, value in mutations.items():
        invalid = dict(handshake)
        invalid[field] = value
        assert not quota_runner._launch_handshake_matches_lease(
            invalid, lease, pipeline_dir=pipeline
        )
    wrong_command = ["fake-child", "--output-dir", str(tmp_path / "wrong")]
    invalid_command = dict(handshake)
    invalid_command["command"] = wrong_command
    invalid_command["command_sha256"] = quota_runner._command_hash(wrong_command)
    assert not quota_runner._launch_handshake_matches_lease(
        invalid_command, lease, pipeline_dir=pipeline
    )


def test_prepared_lease_proc_discovery_requires_exact_launch_environment(
    tmp_path: pathlib.Path,
) -> None:
    _config, state, job, domain_id, pipeline = _running_seed_job(tmp_path)
    command = [
        sys.executable,
        "-c",
        "import time; time.sleep(60)",
        str(pipeline.resolve()),
    ]
    handshake_file = quota_runner._launch_handshake_file(pipeline)
    lease = quota_runner._prepare_launch_lease(
        state,
        kind="seed_job",
        key=job["job_id"],
        domain_id=domain_id,
        run_id="test",
        pipeline_dir=pipeline,
        command=command,
        handshake_file=handshake_file,
    )
    environment = os.environ.copy()
    environment.update(
        {
            quota_runner.SCHEDULER_LAUNCH_ID_ENV: lease["launch_id"],
            quota_runner.SCHEDULER_JOB_ID_ENV: job["job_id"],
            quota_runner.SCHEDULER_RUN_ID_ENV: "test",
            quota_runner.SCHEDULER_HANDSHAKE_FILE_ENV: str(
                handshake_file.resolve()
            ),
            quota_runner.SCHEDULER_PIPELINE_DIR_ENV: str(pipeline.resolve()),
        }
    )
    process = quota_runner.subprocess.Popen(
        command,
        env=environment,
        stdout=quota_runner.subprocess.DEVNULL,
        stderr=quota_runner.subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        deadline = time.monotonic() + 2.0
        discovered = {}
        while not discovered and time.monotonic() < deadline:
            discovered = quota_runner._discover_prepared_launch_process(
                lease, pipeline_dir=pipeline
            )
            if not discovered:
                time.sleep(0.01)
        assert discovered["pid"] == process.pid
        assert discovered["scheduler_launch_id"] == lease["launch_id"]

        wrong_lease = dict(lease)
        wrong_lease["job_id"] = "seed-wrong"
        assert not quota_runner._discover_prepared_launch_process(
            wrong_lease, pipeline_dir=pipeline
        )
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=5)


def test_matching_stale_run_lock_is_cleared_before_relaunch(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pipeline = tmp_path / "pipeline"
    owner = {
        "pid": 777,
        "hostname": quota_runner.socket.gethostname(),
        "output_dir": str(pipeline.resolve()),
        "scheduler_launch_id": "orphan-launch",
        "scheduler_job_id": "seed-000001",
        "scheduler_run_id": "test",
    }
    lock_reads = iter((owner, {}))
    terminated: list[tuple[int, int]] = []
    monkeypatch.setattr(
        quota_runner, "_held_run_lock_owner", lambda path: next(lock_reads)
    )
    monkeypatch.setattr(quota_runner.os, "getpgid", lambda pid: pid)
    monkeypatch.setattr(quota_runner, "_pid_is_alive", lambda pid: True)
    monkeypatch.setattr(
        quota_runner, "_process_command_matches", lambda pid, path: True
    )
    monkeypatch.setattr(
        quota_runner,
        "_terminate_orphaned_launch",
        lambda pid, pgid: terminated.append((pid, pgid)),
    )

    launch_id = quota_runner._clear_matching_stale_pipeline_lock(
        pipeline, key="seed-000001", run_id="test"
    )

    assert launch_id == "orphan-launch"
    assert terminated == [(777, 777)]


@pytest.mark.parametrize(
    ("mismatched_field", "mismatched_value"),
    [
        ("scheduler_launch_id", ""),
        ("scheduler_job_id", "wrong-identity"),
        ("scheduler_run_id", "wrong-identity"),
    ],
)
def test_stale_run_lock_cleanup_requires_complete_scheduler_identity(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    mismatched_field: str,
    mismatched_value: str,
) -> None:
    pipeline = tmp_path / "pipeline"
    owner = {
        "pid": 777,
        "hostname": quota_runner.socket.gethostname(),
        "output_dir": str(pipeline.resolve()),
        "scheduler_launch_id": "orphan-launch",
        "scheduler_job_id": "seed-000001",
        "scheduler_run_id": "test",
    }
    owner[mismatched_field] = mismatched_value
    monkeypatch.setattr(
        quota_runner, "_held_run_lock_owner", lambda path: owner
    )
    monkeypatch.setattr(
        quota_runner,
        "_terminate_orphaned_launch",
        lambda pid, pgid: pytest.fail("unverified lock owner must not be killed"),
    )

    with pytest.raises(RuntimeError, match="unverified process"):
        quota_runner._clear_matching_stale_pipeline_lock(
            pipeline, key="seed-000001", run_id="test"
        )


def test_missing_handshake_detects_a_stale_lock_collision(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pipeline = tmp_path / "pipeline"
    monkeypatch.setattr(
        quota_runner,
        "_held_run_lock_owner",
        lambda path: {
            "pid": 888,
            "hostname": quota_runner.socket.gethostname(),
            "output_dir": str(path.resolve()),
            "scheduler_launch_id": "older-launch",
            "scheduler_job_id": "seed-000001",
            "scheduler_run_id": "test",
        },
    )

    assert quota_runner._stale_lock_collision_launch_id(
        pipeline,
        expected_launch_id="newer-launch",
        key="seed-000001",
        run_id="test",
    ) == "older-launch"


def test_watchdog_expiration_and_io_cleanup_are_idempotent(tmp_path: pathlib.Path) -> None:
    class Stream:
        def __init__(self) -> None:
            self.closed = False
            self.close_count = 0

        def close(self) -> None:
            self.closed = True
            self.close_count += 1

    class Process:
        def __init__(self, stdout: Stream) -> None:
            self.stdout = stdout

        def wait(self):
            return 143

    class Reader:
        def join(self, timeout=None):
            del timeout

    stdout = Stream()
    log = Stream()
    running = SimpleNamespace(
        process=Process(stdout),
        reader=Reader(),
        log_handle=log,
        progress={"started_monotonic": 10.0, "last_output_monotonic": 20.0},
    )

    assert "no output" in quota_runner._watchdog_expiration(
        running,
        now=30.0,
        idle_seconds=5.0,
        total_seconds=100.0,
    )
    quota_runner._close_running_pipeline_io(running)
    assert quota_runner._finish_pipeline_process(running) == 143
    assert stdout.close_count == 1
    assert log.close_count == 1


def test_pipeline_output_uses_durable_log_instead_of_parent_pipe(
    tmp_path: pathlib.Path,
) -> None:
    log_file = tmp_path / "pipeline.log"
    running = quota_runner._start_pipeline_process(
        [
            sys.executable,
            "-c",
            (
                "import os; "
                "print(os.environ['CONJECTURER_SCHEDULER_LAUNCH_ID'], flush=True)"
            ),
        ],
        log_file=log_file,
        key="seed-000001",
        kind="seed_job",
        domain_id="test-domain",
        launch_environment={
            quota_runner.SCHEDULER_LAUNCH_ID_ENV: "launch-from-environment"
        },
    )

    assert quota_runner._finish_pipeline_process(running) == 0
    assert running.process.stdout is None
    assert "launch-from-environment" in log_file.read_text(encoding="utf-8")


def test_pipeline_termination_targets_the_whole_process_group(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    signals: list[tuple[int, int]] = []

    class Process:
        pid = 1234

        def __init__(self) -> None:
            self.waits = 0

        def poll(self):
            return None

        def wait(self, timeout=None):
            self.waits += 1
            if self.waits == 1:
                raise quota_runner.subprocess.TimeoutExpired("child", timeout)
            return 137

    monkeypatch.setattr(
        quota_runner.os,
        "killpg",
        lambda pid, signum: signals.append((pid, signum)),
    )

    quota_runner._terminate_pipeline(Process())

    assert signals == [(1234, signal.SIGTERM), (1234, signal.SIGKILL)]


def test_process_launch_failure_rolls_back_without_consuming_budget(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)
    config_hash = quota_runner._config_hash(config)
    args = quota_runner._parser().parse_args(
        ["--run-id", "test", "--parallel", "1", "--once"]
    )
    quota_runner._atomic_json(
        tmp_path / "scheduler_state.json",
        quota_runner._initial_state(config, run_id="test", config_hash=config_hash),
    )
    monkeypatch.setattr(quota_runner, "_preflight_runtime_config", lambda: tmp_path)
    monkeypatch.setattr(quota_runner, "_preflight_scholar", lambda value: None)
    monkeypatch.setattr(
        quota_runner,
        "_start_pipeline_process",
        lambda *args, **kwargs: (_ for _ in ()).throw(OSError("cannot spawn")),
    )

    with pytest.raises(OSError, match="cannot spawn"):
        quota_runner._run_scheduler_locked(
            args,
            config,
            run_root=tmp_path,
            run_id="test",
            config_hash=config_hash,
        )

    state = quota_runner._read_json(tmp_path / "scheduler_state.json")
    job = next(iter(state["jobs"].values()))
    assert state["status"] == "failed"
    assert job["status"] == "queued"
    assert job["launch_count"] == 1
    assert job["failure_attempts"] == 0
    assert state["domains"][job["domain_id"]]["consecutive_failures"] == 0


def test_repeated_scheduler_interruptions_do_not_consume_failure_budget(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)
    config_hash = quota_runner._config_hash(config)
    args = quota_runner._parser().parse_args(
        ["--run-id", "test", "--parallel", "1", "--once"]
    )

    class InterruptingProcess:
        def poll(self):
            raise quota_runner.SchedulerTermination(signal.SIGTERM)

    def fake_start(
        command, *, log_file, key, kind, domain_id, launch_environment=None
    ):
        del command, log_file
        persisted = quota_runner._read_json(tmp_path / "scheduler_state.json")
        lease = persisted["jobs"][key]["launch_lease"]
        assert lease["phase"] == "prepared"
        assert launch_environment == {
            quota_runner.SCHEDULER_LAUNCH_ID_ENV: lease["launch_id"],
            quota_runner.SCHEDULER_JOB_ID_ENV: key,
            quota_runner.SCHEDULER_RUN_ID_ENV: "test",
            quota_runner.SCHEDULER_HANDSHAKE_FILE_ENV: lease["handshake_file"],
            quota_runner.SCHEDULER_PIPELINE_DIR_ENV: lease["pipeline_dir"],
        }
        return SimpleNamespace(
            key=key,
            kind=kind,
            domain_id=domain_id,
            process=InterruptingProcess(),
            launch_environment=launch_environment or {},
        )

    quota_runner._atomic_json(
        tmp_path / "scheduler_state.json",
        quota_runner._initial_state(config, run_id="test", config_hash=config_hash),
    )
    monkeypatch.setattr(quota_runner, "_preflight_runtime_config", lambda: tmp_path)
    monkeypatch.setattr(quota_runner, "_preflight_scholar", lambda value: None)
    monkeypatch.setattr(quota_runner, "_start_pipeline_process", fake_start)
    monkeypatch.setattr(quota_runner, "_terminate_running_pipeline", lambda item: None)

    for _ in range(10):
        assert quota_runner._run_scheduler_locked(
            args,
            config,
            run_root=tmp_path,
            run_id="test",
            config_hash=config_hash,
        ) == 128 + signal.SIGTERM

    state = quota_runner._read_json(tmp_path / "scheduler_state.json")
    job = next(iter(state["jobs"].values()))
    assert job["launch_count"] == 10
    assert job["failure_attempts"] == 0
    assert job["status"] == "queued"
    assert all(
        domain["consecutive_failures"] == 0
        for domain in state["domains"].values()
    )


def test_scheduler_terminates_active_launches_concurrently(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    items = [SimpleNamespace(key=f"seed-{index}") for index in range(3)]
    barrier = threading.Barrier(len(items))
    started: list[str] = []
    lock = threading.Lock()

    def terminate(item: SimpleNamespace) -> None:
        with lock:
            started.append(item.key)
        barrier.wait(timeout=2)

    monkeypatch.setattr(quota_runner, "_terminate_running_pipeline", terminate)

    assert quota_runner._terminate_running_pipelines(items) == []
    assert set(started) == {"seed-0", "seed-1", "seed-2"}


def test_retryable_child_failure_alone_consumes_failure_budget(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)
    config_hash = quota_runner._config_hash(config)
    args = quota_runner._parser().parse_args(
        ["--run-id", "test", "--parallel", "1", "--once"]
    )

    class FinishedProcess:
        def poll(self):
            return 1

    def fake_start(
        command, *, log_file, key, kind, domain_id, launch_environment=None
    ):
        del command, log_file
        return SimpleNamespace(
            key=key,
            kind=kind,
            domain_id=domain_id,
            process=FinishedProcess(),
            launch_environment=launch_environment or {},
        )

    def fake_finish(item):
        pipeline = (
            tmp_path
            / "domains"
            / item.domain_id
            / "seed_jobs"
            / item.key
            / "pipeline"
        )
        quota_runner._atomic_json(
            pipeline / "work" / "run_status.json",
            {
                "schema_version": "joint_run_status/v1",
                "status": "failed",
                "scheduler_launch_id": item.launch_environment[
                    quota_runner.SCHEDULER_LAUNCH_ID_ENV
                ],
                "scheduler_job_id": item.key,
                "scheduler_run_id": item.launch_environment[
                    quota_runner.SCHEDULER_RUN_ID_ENV
                ],
                "error_summary": {"retryable": True, "message": "temporary"},
            },
        )
        return 1

    quota_runner._atomic_json(
        tmp_path / "scheduler_state.json",
        quota_runner._initial_state(config, run_id="test", config_hash=config_hash),
    )
    monkeypatch.setattr(quota_runner, "_preflight_runtime_config", lambda: tmp_path)
    monkeypatch.setattr(quota_runner, "_preflight_scholar", lambda value: None)
    monkeypatch.setattr(quota_runner, "_start_pipeline_process", fake_start)
    monkeypatch.setattr(quota_runner, "_finish_pipeline_process", fake_finish)

    for _ in range(3):
        assert quota_runner._run_scheduler_locked(
            args,
            config,
            run_root=tmp_path,
            run_id="test",
            config_hash=config_hash,
        ) == 0

    state = quota_runner._read_json(tmp_path / "scheduler_state.json")
    job = next(iter(state["jobs"].values()))
    assert job["launch_count"] == 3
    assert job["failure_attempts"] == 3
    assert job["status"] == "abandoned"
    assert state["domains"][job["domain_id"]]["consecutive_failures"] == 3


def test_interrupted_legacy_domain_at_seed_limit_remains_plannable(
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)
    config_hash = quota_runner._config_hash(config)
    state = quota_runner._initial_state(config, run_id="test", config_hash=config_hash)
    domain = config["domains"][0]
    state["domains"][domain["id"]].update(
        {
            "requested_seed_slots": domain["max_seed_slots"],
            "legacy_seed_slots": domain["max_seed_slots"],
            "legacy_recovery_status": "queued",
            "status": "interrupted",
        }
    )
    work = tmp_path / "domains" / domain["id"] / "pipeline" / "work"
    work.mkdir(parents=True)
    quota_runner._atomic_json(
        work / "run_status.json",
        {"schema_version": "joint_run_status/v1", "status": "interrupted"},
    )
    quota_runner._atomic_json(tmp_path / "scheduler_state.json", state)
    args = quota_runner._parser().parse_args(["--plan", "--parallel", "2"])

    quota_runner._show_status_or_plan(
        args,
        config,
        run_root=tmp_path,
        run_id="test",
        config_hash=config_hash,
    )

    output = capsys.readouterr().out
    first_command = next(
        line
        for line in output.splitlines()
        if "multi-mechanism" in line and "bregman_relative_geometry" in line
    )
    assert "--num-seeds 30" in first_command
    assert "--parallel 1" in first_command


def test_v2_state_migrates_existing_seed_slots_to_legacy_recovery(
    tmp_path: pathlib.Path,
) -> None:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)
    config_hash = quota_runner._config_hash(config)
    state = quota_runner._initial_state(config, run_id="test", config_hash=config_hash)
    domain_id = config["domains"][0]["id"]
    state["schema_version"] = quota_runner.LEGACY_STATE_SCHEMA
    state.pop("jobs")
    state.pop("next_job_sequence")
    state.pop("scheduling_mode")
    state["domains"][domain_id]["requested_seed_slots"] = 8
    for item in state["domains"].values():
        item.pop("legacy_seed_slots")
        item.pop("legacy_recovery_status")
        item.pop("legacy_launch_count")
        item.pop("legacy_failure_attempts")
    state_file = tmp_path / "scheduler_state.json"
    quota_runner._atomic_json(state_file, state)

    migrated = quota_runner._load_state(
        state_file,
        config,
        run_id="test",
        config_hash=config_hash,
    )

    assert migrated["schema_version"] == quota_runner.STATE_SCHEMA
    assert migrated["domains"][domain_id]["legacy_seed_slots"] == 8
    assert migrated["domains"][domain_id]["legacy_recovery_status"] == "pending"
    assert migrated["jobs"] == {}

    quota_runner._backup_legacy_state(state_file, tmp_path, migrated)

    backup = quota_runner._read_json(tmp_path / "scheduler_state.v2.backup.json")
    assert backup["schema_version"] == quota_runner.LEGACY_STATE_SCHEMA
    assert quota_runner._read_json(state_file)["schema_version"] == (
        quota_runner.LEGACY_STATE_SCHEMA
    )


def test_v3_state_migration_reconstructs_failures_from_finish_events(
    tmp_path: pathlib.Path,
) -> None:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)
    config_hash = quota_runner._config_hash(config)
    state = quota_runner._initial_state(config, run_id="test", config_hash=config_hash)
    domain_id = config["domains"][0]["id"]
    job = quota_runner._new_seed_job(state, tmp_path, domain_id=domain_id)
    state["schema_version"] = quota_runner.V3_STATE_SCHEMA
    job.pop("launch_count")
    job.pop("failure_attempts")
    job["attempts"] = 3
    for domain_state in state["domains"].values():
        domain_state["legacy_recovery_attempts"] = domain_state.pop(
            "legacy_launch_count"
        )
        domain_state.pop("legacy_failure_attempts")
    quota_runner._atomic_json(tmp_path / "scheduler_state.json", state)
    quota_runner._atomic_jsonl(
        tmp_path / "scheduler_events.jsonl",
        [
            {"event": "seed_seat_started", "key": job["job_id"], "kind": "seed_job"},
            {
                "event": "seed_seat_finished",
                "key": job["job_id"],
                "kind": "seed_job",
                "returncode": 1,
            },
            {"event": "seed_seat_started", "key": job["job_id"], "kind": "seed_job"},
            {
                "event": "seed_seat_interrupted",
                "key": job["job_id"],
                "kind": "seed_job",
            },
            {"event": "seed_seat_started", "key": job["job_id"], "kind": "seed_job"},
        ],
    )

    migrated = quota_runner._load_state(
        tmp_path / "scheduler_state.json",
        config,
        run_id="test",
        config_hash=config_hash,
    )

    assert migrated["schema_version"] == quota_runner.STATE_SCHEMA
    assert migrated["jobs"][job["job_id"]]["launch_count"] == 3
    assert migrated["jobs"][job["job_id"]]["failure_attempts"] == 1


def test_migration_apply_backs_up_and_atomically_writes_v4_state(
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)
    state = quota_runner._initial_state(config, run_id="test", config_hash="hash")
    domain_id = config["domains"][0]["id"]
    job = quota_runner._new_seed_job(state, tmp_path, domain_id=domain_id)
    state["schema_version"] = quota_runner.V3_STATE_SCHEMA
    job["attempts"] = 2
    job.pop("launch_count")
    job.pop("failure_attempts")
    for domain_state in state["domains"].values():
        domain_state["legacy_recovery_attempts"] = 0
        domain_state.pop("legacy_launch_count")
        domain_state.pop("legacy_failure_attempts")
    quota_runner._atomic_json(tmp_path / "scheduler_state.json", state)
    quota_runner._atomic_jsonl(
        tmp_path / "scheduler_events.jsonl",
        [
            {"event": "seed_seat_started", "key": job["job_id"], "kind": "seed_job"},
            {
                "event": "seed_seat_finished",
                "key": job["job_id"],
                "kind": "seed_job",
                "returncode": 1,
            },
            {"event": "seed_seat_started", "key": job["job_id"], "kind": "seed_job"},
        ],
    )

    result = migrate_direct_sop_run.main(
        ["--run-root", str(tmp_path), "--apply"]
    )
    report = json.loads(capsys.readouterr().out)

    assert result == 0
    assert report["scheduler"]["applied"] is True
    assert report["scheduler"]["schema_version"] == quota_runner.STATE_SCHEMA
    assert report["scheduler"]["status"] == "already_migrated"
    assert quota_runner._read_json(tmp_path / "scheduler_state.v3.backup.json") == state
    migrated = quota_runner._read_json(tmp_path / "scheduler_state.json")
    assert migrated["schema_version"] == quota_runner.STATE_SCHEMA
    assert migrated["jobs"][job["job_id"]]["launch_count"] == 2
    assert migrated["jobs"][job["job_id"]]["failure_attempts"] == 1
    assert migrate_direct_sop_run.main(
        ["--run-root", str(tmp_path), "--apply"]
    ) == 0
    repeated_report = json.loads(capsys.readouterr().out)
    assert repeated_report["scheduler"]["applied"] is False
    assert repeated_report["scheduler"]["status"] == "already_migrated"
    assert quota_runner._read_json(tmp_path / "scheduler_state.json") == migrated


def test_migration_refuses_legacy_checkpoint_before_scheduler_write(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)
    state = quota_runner._initial_state(config, run_id="test", config_hash="hash")
    state["schema_version"] = quota_runner.V3_STATE_SCHEMA
    for domain_state in state["domains"].values():
        domain_state["legacy_recovery_attempts"] = 0
        domain_state.pop("legacy_launch_count")
        domain_state.pop("legacy_failure_attempts")
    state_file = tmp_path / "scheduler_state.json"
    quota_runner._atomic_json(state_file, state)
    before = state_file.read_bytes()
    fake_pipeline = tmp_path / "pipeline"
    monkeypatch.setattr(
        migrate_direct_sop_run,
        "_pipeline_dirs",
        lambda run_root: [fake_pipeline],
    )
    monkeypatch.setattr(
        migrate_direct_sop_run,
        "_inspect_pipeline",
        lambda pipeline: {
            "pipeline": str(pipeline),
            "status": "requires_legacy_migration",
            "accepted": 0,
            "pending_probe": 0,
            "legacy_artifacts": 1,
            "candidate_failures": ["legacy artifact"],
            "requeue": False,
        },
    )

    assert migrate_direct_sop_run.main(
        ["--run-root", str(tmp_path), "--apply"]
    ) == 2

    assert state_file.read_bytes() == before
    assert not (tmp_path / "scheduler_state.v3.backup.json").exists()


def test_initial_eight_seats_are_apportioned_by_remaining_sop_quota() -> None:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)
    state = quota_runner._initial_state(config, run_id="test", config_hash="hash")

    allocation = quota_runner._initial_seat_domains(config, state, seats=8)
    counts = {domain["id"]: allocation.count(domain["id"]) for domain in config["domains"]}

    assert counts == {
        "bregman_relative_geometry": 2,
        "decentralized_gradient_tracking": 2,
        "stochastic_variance_reduction": 1,
        "variational_error_bounds": 1,
        "monotone_operator_splitting": 1,
        "adaptive_inexact_proximal": 1,
    }


def test_released_seat_goes_to_largest_remaining_sop_gap() -> None:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)
    state = quota_runner._initial_state(config, run_id="test", config_hash="hash")
    state["domains"]["bregman_relative_geometry"]["selected_count"] = 4

    domain_id = quota_runner._largest_remaining_domain(config, state)

    assert domain_id == "decentralized_gradient_tracking"


def test_released_seat_accounts_for_active_domain_work(
    tmp_path: pathlib.Path,
) -> None:
    config = quota_runner._read_json(
        quota_runner.PROJECT_ROOT / "config_hard_frontier_100.json"
    )
    state = quota_runner._initial_state(config, run_id="test", config_hash="hash")
    selected = {
        "bregman_relative_geometry": 4,
        "decentralized_gradient_tracking": 3,
        "stochastic_variance_reduction": 3,
        "variational_error_bounds": 2,
        "monotone_operator_splitting": 2,
        "adaptive_inexact_proximal": 1,
    }
    for domain_id, count in selected.items():
        state["domains"][domain_id]["selected_count"] = count
    for _ in range(7):
        job = quota_runner._new_seed_job(
            state,
            tmp_path,
            domain_id="bregman_relative_geometry",
        )
        job["status"] = "running"

    domain_id = quota_runner._largest_remaining_domain(config, state)

    assert domain_id == "decentralized_gradient_tracking"


def test_selection_aggregates_legacy_and_independent_seed_jobs(
    tmp_path: pathlib.Path,
) -> None:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)
    state = quota_runner._initial_state(config, run_id="test", config_hash="hash")
    domain_id = config["domains"][0]["id"]
    _write_sop_checkpoint(
        tmp_path / "domains" / domain_id / "pipeline",
        [_sop("legacy-sop", "legacy")],
    )
    job = quota_runner._new_seed_job(state, tmp_path, domain_id=domain_id)
    _write_sop_checkpoint(
        quota_runner._seed_job_output(tmp_path, job),
        [_sop("job-sop", "job")],
    )

    selected = quota_runner._synchronize_selection(config, tmp_path, state)

    assert [item["id"] for item in selected[domain_id]] == ["legacy-sop"]
    job["status"] = "completed"

    selected = quota_runner._synchronize_selection(config, tmp_path, state)

    assert [item["id"] for item in selected[domain_id]] == [
        "legacy-sop",
        "job-sop",
    ]
    assert state["domains"][domain_id]["requested_seed_slots"] == 1


def test_seed_job_command_uses_one_seed_and_one_parallel_worker(
    tmp_path: pathlib.Path,
) -> None:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)
    state = quota_runner._initial_state(config, run_id="test", config_hash="hash")
    domain = config["domains"][0]
    job = quota_runner._new_seed_job(state, tmp_path, domain_id=domain["id"])

    command = quota_runner._seed_job_command(
        config, domain, run_root=tmp_path, job=job
    )

    assert command[command.index("--num-seeds") + 1] == "1"
    assert command[command.index("--parallel") + 1] == "1"
    assert command[command.index("--max-sops-total") + 1] == "3"


def test_scheduler_reassigns_completed_seats_with_active_work_balancing(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)
    config_hash = quota_runner._config_hash(config)
    args = quota_runner._parser().parse_args(
        ["--run-id", "test", "--parallel", "2", "--max-waves", "4"]
    )
    started: list[tuple[str, str]] = []

    class FinishedProcess:
        def poll(self):
            return 0

    def fake_start(
        command, *, log_file, key, kind, domain_id, launch_environment=None
    ):
        del command, log_file
        started.append((key, domain_id))
        return SimpleNamespace(
            key=key,
            kind=kind,
            domain_id=domain_id,
            process=FinishedProcess(),
            launch_environment=launch_environment or {},
        )

    def fake_finish(item):
        sequence = int(item.key.removeprefix("seed-"))
        if sequence <= 2:
            records = [
                _sop(
                    f"{item.key}-sop-{index}",
                    f"{item.domain_id}-statement-{index}",
                )
                for index in range(3)
            ]
            _write_sop_checkpoint(
                tmp_path
                / "domains"
                / item.domain_id
                / "seed_jobs"
                / item.key
                / "pipeline",
                records,
            )
        work = (
            tmp_path
            / "domains"
            / item.domain_id
            / "seed_jobs"
            / item.key
            / "pipeline"
            / "work"
        )
        quota_runner._atomic_json(
            work / "run_status.json",
            {
                "schema_version": "joint_run_status/v1",
                "status": "completed",
                "scheduler_launch_id": item.launch_environment[
                    quota_runner.SCHEDULER_LAUNCH_ID_ENV
                ],
                "scheduler_job_id": item.key,
                "scheduler_run_id": item.launch_environment[
                    quota_runner.SCHEDULER_RUN_ID_ENV
                ],
            },
        )
        return 0

    state = quota_runner._initial_state(config, run_id="test", config_hash=config_hash)
    quota_runner._atomic_json(tmp_path / "scheduler_state.json", state)
    monkeypatch.setattr(quota_runner, "_preflight_runtime_config", lambda: tmp_path)
    monkeypatch.setattr(quota_runner, "_preflight_scholar", lambda value: None)
    monkeypatch.setattr(quota_runner, "_start_pipeline_process", fake_start)
    monkeypatch.setattr(quota_runner, "_finish_pipeline_process", fake_finish)
    monkeypatch.setattr(quota_runner, "_terminate_running_pipeline", lambda item: None)

    result = quota_runner._run_scheduler_locked(
        args,
        config,
        run_root=tmp_path,
        run_id="test",
        config_hash=config_hash,
    )

    assert result == 0
    assert [domain_id for _key, domain_id in started] == [
        "bregman_relative_geometry",
        "decentralized_gradient_tracking",
        "stochastic_variance_reduction",
        "variational_error_bounds",
    ]


def test_scheduler_pauses_globally_on_non_retryable_exit(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)
    config_hash = quota_runner._config_hash(config)
    args = quota_runner._parser().parse_args(
        ["--run-id", "test", "--parallel", "2", "--max-waves", "2"]
    )
    terminated: list[str] = []

    class FinishedProcess:
        def poll(self):
            return 0

    def fake_start(
        command, *, log_file, key, kind, domain_id, launch_environment=None
    ):
        del command, log_file
        return SimpleNamespace(
            key=key,
            kind=kind,
            domain_id=domain_id,
            process=FinishedProcess(),
            launch_environment=launch_environment or {},
        )

    state = quota_runner._initial_state(
        config, run_id="test", config_hash=config_hash
    )
    quota_runner._atomic_json(tmp_path / "scheduler_state.json", state)
    monkeypatch.setattr(quota_runner, "_preflight_runtime_config", lambda: tmp_path)
    monkeypatch.setattr(quota_runner, "_preflight_scholar", lambda value: None)
    monkeypatch.setattr(quota_runner, "_start_pipeline_process", fake_start)
    monkeypatch.setattr(
        quota_runner,
        "_finish_pipeline_process",
        lambda item: quota_runner.NON_RETRYABLE_EXIT_CODE,
    )
    monkeypatch.setattr(
        quota_runner,
        "_terminate_running_pipeline",
        lambda item: terminated.append(item.key),
    )

    result = quota_runner._run_scheduler_locked(
        args,
        config,
        run_root=tmp_path,
        run_id="test",
        config_hash=config_hash,
    )
    persisted = quota_runner._read_json(tmp_path / "scheduler_state.json")

    assert result == quota_runner.NON_RETRYABLE_EXIT_CODE
    assert persisted["status"] == "paused_non_retryable"
    assert all(
        domain["consecutive_failures"] == 0
        for domain in persisted["domains"].values()
    )
    assert sum(
        job["status"] == "blocked_non_retryable"
        for job in persisted["jobs"].values()
    ) == 1
    assert sum(job["status"] == "queued" for job in persisted["jobs"].values()) == 1
    assert all(job["failure_attempts"] == 0 for job in persisted["jobs"].values())
    assert len(terminated) == 1


def test_status_is_read_only(tmp_path: pathlib.Path) -> None:
    config = quota_runner._read_json(quota_runner.DEFAULT_CONFIG)
    config_hash = quota_runner._config_hash(config)
    state = quota_runner._initial_state(config, run_id="test", config_hash=config_hash)
    state_file = tmp_path / "scheduler_state.json"
    quota_runner._atomic_json(state_file, state)
    before = state_file.read_bytes()
    args = quota_runner._parser().parse_args(["--status"])

    quota_runner._show_status_or_plan(
        args,
        config,
        run_root=tmp_path,
        run_id="test",
        config_hash=config_hash,
    )

    assert state_file.read_bytes() == before
    assert not (tmp_path / "selected_final_sops.jsonl").exists()


def test_plan_preserves_live_matching_launch_and_does_not_duplicate_it(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config, state, job, _domain_id, pipeline = _running_seed_job(tmp_path)
    lease = job["launch_lease"]
    lease.update({"phase": "spawned", "pid": 654, "pgid": 654})
    quota_runner._atomic_json(
        pipeline / "work" / "run_status.json",
        {
            "schema_version": "joint_run_status/v1",
            "status": "running",
            "pid": 654,
            "scheduler_launch_id": lease["launch_id"],
            "scheduler_job_id": job["job_id"],
            "scheduler_run_id": lease["run_id"],
        },
    )
    state_file = tmp_path / "scheduler_state.json"
    quota_runner._atomic_json(state_file, state)
    before = state_file.read_bytes()
    monkeypatch.setattr(
        quota_runner,
        "_launch_identity_is_live",
        lambda *args, **kwargs: (True, 654, 654),
    )
    args = quota_runner._parser().parse_args(["--plan", "--parallel", "1"])

    quota_runner._show_status_or_plan(
        args,
        config,
        run_root=tmp_path,
        run_id="test",
        config_hash=quota_runner._config_hash(config),
    )

    output = capsys.readouterr().out
    assert "\t1\trunning" in output
    assert "[plan] initial seat allocation: {}" in output
    assert "/conjecturer multi-mechanism" not in output
    assert state_file.read_bytes() == before


def test_scheduler_events_tolerate_one_truncated_final_append(
    tmp_path: pathlib.Path,
) -> None:
    state_file = tmp_path / "scheduler_state.json"
    events_file = tmp_path / "scheduler_events.jsonl"
    first = {"event": "seed_seat_started", "key": "seed-000001"}
    events_file.write_text(
        json.dumps(first) + "\n" + '{"event":"seed_seat_finished"',
        encoding="utf-8",
    )

    assert quota_runner._scheduler_events(state_file) == [first]

    second = {"event": "scheduler_resumed", "key": "seed-000001"}
    quota_runner._append_event(events_file, second)

    assert quota_runner._scheduler_events(state_file) == [first, second]


def test_scholar_client_compacts_structured_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_urlopen(request, timeout):
        assert request.full_url == "https://scholar.example/api/search"
        assert timeout == 7.0
        return _FakeResponse(
            {
                "api_version": "search-v1",
                "results": [
                    {
                        "paper_key": "paper-1",
                        "summary_markdown": "summary",
                        "raw": {"large": True},
                    }
                ],
            }
        )

    monkeypatch.setattr(retrieval, "urlopen", fake_urlopen)
    result = retrieval.scholar_search(
        "proximal mechanism",
        base_url="https://scholar.example",
        timeout_seconds=7,
    )

    assert result["results"][0]["paper_key"] == "paper-1"
    assert "raw" not in result["results"][0]


def test_scholar_client_retries_transient_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempts = 0

    def flaky_urlopen(request, timeout):
        nonlocal attempts
        del request, timeout
        attempts += 1
        if attempts < 3:
            raise TimeoutError("temporary timeout")
        return _FakeResponse({"api_version": "search-v1", "results": []})

    monkeypatch.setattr(retrieval, "urlopen", flaky_urlopen)
    monkeypatch.setattr(retrieval.time, "sleep", lambda value: None)

    result = retrieval.scholar_search(
        "proximal mechanism",
        base_url="https://scholar.example",
        max_retries=2,
        retry_backoff_seconds=0,
    )

    assert result["results"] == []
    assert attempts == 3


def test_scholar_search_sends_year_filter_and_rejects_unusable_years(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_urlopen(request, timeout):
        del timeout
        payload = json.loads(request.data.decode("utf-8"))
        assert payload["filters"]["year_to"] == 2023
        return _FakeResponse(
            {
                "api_version": "search-v1",
                "result_count": 3,
                "results": [
                    {"paper_key": "pre-cutoff", "year": 2023},
                    {"paper_key": "missing-year"},
                    {"paper_key": "post-cutoff", "year": 2024},
                ],
            }
        )

    monkeypatch.delenv("CONJECTURER_SCHOLAR_CACHE_DIR", raising=False)
    monkeypatch.setattr(retrieval, "urlopen", fake_urlopen)

    result = retrieval.scholar_search(
        "proximal mechanism",
        base_url="https://scholar.example",
        year_to=2023,
    )

    assert [item["paper_key"] for item in result["results"]] == ["pre-cutoff"]
    assert result["result_count"] == 1
    assert result["year_to"] == 2023


def test_scholar_environment_cutoff_cannot_be_weakened(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_urlopen(request, timeout):
        del timeout
        payload = json.loads(request.data.decode("utf-8"))
        assert payload["filters"]["year_to"] == 2023
        return _FakeResponse({"api_version": "search-v1", "results": []})

    monkeypatch.setenv("CONJECTURER_SCHOLAR_MAX_YEAR", "2023")
    monkeypatch.delenv("CONJECTURER_SCHOLAR_CACHE_DIR", raising=False)
    monkeypatch.setattr(retrieval, "urlopen", fake_urlopen)

    retrieval.scholar_search("proximal mechanism", year_to=2025)


@pytest.mark.parametrize("year", [None, 2024])
def test_scholar_paper_rejects_missing_or_post_cutoff_year(
    monkeypatch: pytest.MonkeyPatch, year: int | None
) -> None:
    publication = {} if year is None else {"year": year}
    monkeypatch.delenv("CONJECTURER_SCHOLAR_CACHE_DIR", raising=False)
    monkeypatch.setattr(
        retrieval,
        "urlopen",
        lambda request, timeout: _FakeResponse(
            {
                "api_version": "search-v1",
                "paper_key": "paper-1",
                "display": {"overview": {"publication": publication}},
            }
        ),
    )

    with pytest.raises(RuntimeError, match="publication year"):
        retrieval.scholar_paper(
            "paper-1",
            base_url="https://scholar.example",
            year_to=2023,
        )


def test_scholar_request_cache_replays_identical_request(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = 0

    def fake_urlopen(request, timeout):
        nonlocal calls
        del request, timeout
        calls += 1
        return _FakeResponse(
            {
                "api_version": "search-v1",
                "results": [{"paper_key": "paper-1", "year": 2023}],
            }
        )

    cache = tmp_path / "scholar-cache"
    monkeypatch.setenv("CONJECTURER_SCHOLAR_CACHE_DIR", str(cache))
    monkeypatch.setattr(retrieval, "urlopen", fake_urlopen)

    first = retrieval.scholar_search("same query", year_to=2023)
    second = retrieval.scholar_search("same query", year_to=2023)
    retrieval.scholar_search("new query", year_to=2023)

    assert second == first
    assert calls == 2
    assert len(list(cache.glob("*.json"))) == 2


def test_scholar_cli_exposes_year_cutoff() -> None:
    search_args = retrieval._parser().parse_args(
        ["scholar-search", "--query", "test", "--year-to", "2023"]
    )
    paper_args = retrieval._parser().parse_args(
        ["scholar-paper", "--paper-key", "paper-1", "--year-to", "2023"]
    )

    assert search_args.year_to == 2023
    assert paper_args.year_to == 2023


def test_scholar_retrieval_trace_generates_locator_without_evidence_receipt() -> None:
    paper_key = "paper-1"
    locator = "https://scholar.example/api/search/papers/paper-1"
    policy = {
        "mode": "scholar_only",
        "scholar_api": {
            "base_url": "https://scholar.example",
            "timeout_seconds": 7,
        },
    }
    trace = llm._normalize_retrieval_trace(
        {
            "searched": True,
            "queries": ["proximal mechanism"],
            "sources": [
                {
                    "paper_key": paper_key,
                    "locator": "https://wrong.example/api/papers/not-used",
                    "relation": "covers",
                    "evidence_level": "theorem_or_proof",
                    "supported_claim": "retrieval context only",
                    "evidence_receipt": {"forged": True},
                }
            ],
        },
        payload={"stage": "raw_seed"},
        policy=policy,
        call_id=1,
        role="seed",
        role_key="raw_seed_generate",
        profile="default",
        model="test",
        reasoning_effort="low",
        elapsed_seconds=0,
    )

    assert trace["sources"][0]["paper_key"] == paper_key
    assert trace["sources"][0]["locator"] == locator
    assert "evidence_receipt" not in trace["sources"][0]
    assert trace["validation_errors"] == []


def test_scholar_policy_keeps_l2_domain_filter_without_receipt_gate() -> None:
    policy = {
        "mode": "scholar_only",
        "scholar_api": {
            "base_url": "https://scholar.example",
            "timeout_seconds": 7,
            "allowed_l2_domain_ids": [40, 63],
        },
    }
    assert policy["scholar_api"]["allowed_l2_domain_ids"] == [40, 63]
    assert llm._permitted_locator(
        "https://scholar.example/api/search/papers/paper-1", policy
    )


def test_runner_exposes_shared_memory_and_scholar_policy(
    tmp_path: pathlib.Path,
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    shared = tmp_path / "shared.jsonl"
    shared.touch()
    args = runner.parse_args(
        [
            "--source",
            str(source),
            "--output-dir",
            str(tmp_path / "output"),
            "--retrieval-mode",
            "scholar_only",
            "--scholar-api-base-url",
            "http://127.0.0.1:8000",
            "--scholar-domain-id",
            "40",
            "--scholar-domain-id",
            "63",
            "--scholar-max-year",
            "2023",
            "--shared-memory-file",
            str(shared),
        ]
    )
    _, policy = runner._prepare_retrieval(
        args,
        {"retrieval_index": tmp_path / "retrieval.sqlite"},
        source_pack={"focus": "", "documents": []},
    )
    files = runner._run_level_reference_files(
        {"retrieval_policy": tmp_path / "policy.json", "retrieval_trace": tmp_path / "trace.jsonl", "memory": tmp_path / "memory.jsonl"},
        args,
    )

    assert policy["mode"] == "scholar_only"
    assert policy["web_search_enabled"] is False
    assert policy["scholar_api"]["local_corpus_enabled"] is False
    assert policy["scholar_api"]["allowed_l2_domain_ids"] == [40, 63]
    assert policy["scholar_api"]["max_publication_year"] == 2023
    assert files["shared_portfolio_memory"] == shared.resolve()


def test_terminal_portfolio_wins_over_resume_reprobe_request() -> None:
    seed = {"id": "seed-1"}
    artifacts = {
        "seed_portfolios": [
            {
                "raw_seed_reference": {"id": "seed-1"},
                "status": "covered",
            }
        ],
        "branch_states": [],
        "semi_open_problem_tasks": [],
    }
    args = SimpleNamespace(
        max_frontier_attempts_per_seed=3,
        max_output_tasks_per_seed=3,
        max_sops_total=3,
    )

    assert not runner._seed_needs_portfolio_generation(
        seed,
        args=args,
        artifacts=artifacts,
        reprobe_seed_ids={"seed-1"},
    )


def test_resume_reprobe_token_is_persisted_once_per_task_revision() -> None:
    task = {
        "id": "sop-1",
        "schema_version": "semi_open_problem/v9",
        "status": "candidate",
        "raw_seed_reference": {"id": "seed-1"},
        "candidate_reference": {"id": "candidate-1", "revision_hash": "a" * 64},
        "metadata": {},
    }
    artifacts = {"semi_open_problem_tasks": [task]}
    token = runner._resume_reprobe_token(task)

    runner._mark_resume_reprobes_consumed(artifacts, seed_ids={"seed-1"})
    updated = artifacts["semi_open_problem_tasks"][0]

    assert updated["metadata"]["last_resume_reprobe_token"] == token
    assert runner._resume_reprobe_token(updated) == token
    assert updated["metadata"]["resume_reprobe_terminal_reason"]
