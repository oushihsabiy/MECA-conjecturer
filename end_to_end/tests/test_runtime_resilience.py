"""Retry, checkpoint, interruption, and parallel-run regressions."""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import threading
import time

import pytest

_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
from conjecturer.infrastructure import codex_client
from conjecturer.infrastructure.io_utils import append_jsonl, read_jsonl
from conjecturer.pipeline import checkpoint_store, critic_evidence, runner


def _attempt_identity_kwargs() -> dict[str, object]:
    return {
        "role_key": "test_role",
        "validation_mode": "live",
        "committed_checkpoint_id": "checkpoint-1",
        "pipeline_schema_version": "test_pipeline/v1",
        "semantic_inputs": {"input": "stable"},
    }


def _dry_run_args(tmp_path: pathlib.Path, *extra: str) -> object:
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


def test_runner_resolves_live_config_from_environment(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = tmp_path / "config.json"
    config.write_text("{}\n", encoding="utf-8")
    monkeypatch.setenv("CONJECTURER_CONFIG_PATH", str(config))

    assert runner._resolved_master_config() == config.resolve()


def _install_fake_openproblems_launcher(
    tmp_path: pathlib.Path,
) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path, pathlib.Path]:
    root = tmp_path / "launcher"
    scripts_dir = root / "scripts"
    scripts_dir.mkdir(parents=True)
    launcher = scripts_dir / "run_openproblems_frozen.sh"
    shutil.copy2(_PROJECT_ROOT / "scripts" / launcher.name, launcher)
    source = root / "source" / "OpenProblems"
    source.mkdir(parents=True)
    attempts_file = root / "attempts.txt"
    calls_file = root / "calls.jsonl"
    executable = root / "conjecturer"
    executable.write_text(
        f"""#!/usr/bin/env python3
import json
import os
import pathlib
import sys
import time

attempts_file = pathlib.Path({str(attempts_file)!r})
calls_file = pathlib.Path({str(calls_file)!r})
attempt = int(attempts_file.read_text() or "0") + 1 if attempts_file.exists() else 1
attempts_file.write_text(str(attempt))
with calls_file.open("a", encoding="utf-8") as handle:
    handle.write(json.dumps(sys.argv[1:]) + "\\n")
if os.environ.get("FAKE_PID_FILE"):
    pathlib.Path(os.environ["FAKE_PID_FILE"]).write_text(str(os.getpid()))
if os.environ.get("FAKE_SLEEP_SECONDS"):
    time.sleep(float(os.environ["FAKE_SLEEP_SECONDS"]))
if attempt < int(os.environ.get("FAKE_SUCCEED_ON_ATTEMPT", "2")):
    raise SystemExit(int(os.environ.get("FAKE_FAILURE_STATUS", "75")))
""",
        encoding="utf-8",
    )
    executable.chmod(0o755)
    return launcher, source, attempts_file, calls_file


def test_codex_retries_dns_failure_with_nonstandard_exit_code(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempt_file = tmp_path / "attempt.txt"
    fake_codex = tmp_path / "codex"
    fake_codex.write_text(
        f"""#!/usr/bin/env python3
import json
import pathlib
import sys

sys.stdin.read()
attempt_file = pathlib.Path({str(attempt_file)!r})
attempt = int(attempt_file.read_text() or "0") if attempt_file.exists() else 0
attempt_file.write_text(str(attempt + 1))
if attempt == 0:
    print("temporary failure in name resolution", file=sys.stderr, flush=True)
    raise SystemExit(65)
print(json.dumps({{
    "type": "item.completed",
    "item": {{"type": "agent_message", "text": "{{\\\"ok\\\": true}}"}},
}}), flush=True)
""",
        encoding="utf-8",
    )
    fake_codex.chmod(0o755)
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "provider": "codex_cli",
                "retry": {
                    "max_retries": 2,
                    "timeout_seconds": 5,
                    "backoff_base_seconds": 0,
                    "backoff_max_seconds": 0,
                },
                "codex": {
                    "cli_path": str(fake_codex),
                    "model": "fake-model",
                    "reasoning_effort": "low",
                    "search": False,
                    "bypass_sandbox": False,
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.delenv("CONJECTURER_CONFIG_PATH", raising=False)
    monkeypatch.setenv("CONJECTURER_CODEX_HOME", str(tmp_path / "codex-home"))
    monkeypatch.setattr(codex_client, "_CONFIG_PATH", config_path)
    codex_client.invalidate_config_cache()
    codex_client.reset_codex_cancellation()

    result = codex_client.call_codex_json(
        "Return JSON.",
        {"stage": "network_retry"},
        "Network Retry Role.",
    )

    assert result == {"ok": True}
    assert attempt_file.read_text(encoding="utf-8") == "2"


def test_cancelling_codex_terminates_the_child_process(tmp_path: pathlib.Path) -> None:
    pid_file = tmp_path / "pid.txt"
    fake_codex = tmp_path / "codex"
    fake_codex.write_text(
        f"""#!/usr/bin/env python3
import os
import pathlib
import sys
import time

sys.stdin.read()
pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()))
time.sleep(60)
""",
        encoding="utf-8",
    )
    fake_codex.chmod(0o755)
    errors: list[BaseException] = []
    codex_client.reset_codex_cancellation()

    def invoke() -> None:
        try:
            codex_client._run_codex_streaming(
                [str(fake_codex), "-"],
                cwd=tmp_path,
                env=dict(os.environ),
                input_text="test",
                timeout_seconds=30,
                label="Cancellation Test",
            )
        except BaseException as exc:
            errors.append(exc)

    thread = threading.Thread(target=invoke)
    thread.start()
    deadline = time.monotonic() + 3
    while not pid_file.exists() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert pid_file.exists()
    pid = int(pid_file.read_text(encoding="utf-8"))

    codex_client.cancel_pending_codex_calls()
    thread.join(timeout=4)
    codex_client.reset_codex_cancellation()

    assert not thread.is_alive()
    assert len(errors) == 1
    assert isinstance(errors[0], codex_client.CodexCallCancelled)
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_timeout_terminates_grandchild_holding_stream_pipes(
    tmp_path: pathlib.Path,
) -> None:
    grandchild_pid = tmp_path / "grandchild.pid"
    fake_codex = tmp_path / "codex"
    child_code = (
        "import os,pathlib,time;"
        f"pathlib.Path({str(grandchild_pid)!r}).write_text(str(os.getpid()));"
        "time.sleep(60)"
    )
    fake_codex.write_text(
        f"""#!/usr/bin/env python3
import pathlib
import subprocess
import sys
import time

sys.stdin.read()
subprocess.Popen([sys.executable, "-c", {child_code!r}])
deadline = time.monotonic() + 1
while not pathlib.Path({str(grandchild_pid)!r}).exists() and time.monotonic() < deadline:
    time.sleep(0.01)
""",
        encoding="utf-8",
    )
    fake_codex.chmod(0o755)
    codex_client.reset_codex_cancellation()

    started = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        codex_client._run_codex_streaming(
            [str(fake_codex), "-"],
            cwd=tmp_path,
            env=dict(os.environ),
            input_text="test",
            timeout_seconds=0.3,
            label="Grandchild Timeout",
        )
    assert time.monotonic() - started < 3
    assert grandchild_pid.exists()
    pid = int(grandchild_pid.read_text(encoding="utf-8"))
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.02)
    else:
        pytest.fail("Codex grandchild remained alive after process-group timeout")


def test_run_lock_rejects_a_concurrent_holder_and_reuses_stale_metadata(
    tmp_path: pathlib.Path,
) -> None:
    lock_path = tmp_path / "output" / "work" / "run.lock"

    with runner._exclusive_run_lock(lock_path):
        metadata = json.loads(lock_path.read_text(encoding="utf-8"))
        assert metadata["pid"] == os.getpid()
        with pytest.raises(RuntimeError, match="already in use"):
            with runner._exclusive_run_lock(lock_path):
                pytest.fail("the second lock holder must not enter")

    with runner._exclusive_run_lock(lock_path):
        assert json.loads(lock_path.read_text(encoding="utf-8"))["pid"] == os.getpid()


def test_pipeline_persists_scheduler_launch_identity_in_lock_and_status(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CONJECTURER_SCHEDULER_LAUNCH_ID", "launch-123")
    monkeypatch.setenv("CONJECTURER_SCHEDULER_JOB_ID", "seed-000123")
    monkeypatch.setenv("CONJECTURER_SCHEDULER_RUN_ID", "hard-frontier-test")
    output = tmp_path / "output"
    paths = runner._artifact_paths(output, output / "work")

    with runner._exclusive_run_lock(paths["run_lock"]):
        metadata = json.loads(paths["run_lock"].read_text(encoding="utf-8"))
        status = runner._new_running_status(paths, {})

    for record in (metadata, status):
        assert record["scheduler_launch_id"] == "launch-123"
        assert record["scheduler_job_id"] == "seed-000123"
        assert record["scheduler_run_id"] == "hard-frontier-test"


def test_existing_output_requires_resume_before_source_or_retrieval_mutation(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output = tmp_path / "output"
    sentinel = output / "work" / "existing-state.json"
    sentinel.parent.mkdir(parents=True)
    sentinel.write_text('{"state": "keep"}\n', encoding="utf-8")

    def unexpected_source_load(*args: object, **kwargs: object) -> dict:
        raise AssertionError("output guard must run before source loading")

    monkeypatch.setattr(runner, "_load_source_pack", unexpected_source_load)
    with pytest.raises(RuntimeError, match="--resume was not supplied"):
        runner.run(_dry_run_args(tmp_path))

    assert sentinel.read_text(encoding="utf-8") == '{"state": "keep"}\n'
    assert not (output / "work" / "source_pack.json").exists()
    assert not (output / "work" / "run_status.json").exists()


def test_resume_on_an_empty_output_starts_a_new_run(tmp_path: pathlib.Path) -> None:
    result = runner.run(_dry_run_args(tmp_path, "--resume"))

    assert result["completed_raw_seed_count"] == 1
    assert (tmp_path / "output" / "work" / "checkpoints" / "CURRENT").is_file()


def test_checkpoint_current_ignores_an_uncommitted_generation(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths = runner._artifact_paths(tmp_path / "output", tmp_path / "output" / "work")
    artifacts = runner._empty_artifacts()
    artifacts["raw_seeds"] = [{"id": "seed-1"}]
    runner._checkpoint(paths, artifacts)
    artifacts["raw_seeds"].append({"id": "seed-2"})
    original_write_jsonl = checkpoint_store.write_jsonl
    calls = 0

    def interrupting_write(path: pathlib.Path, records: list[dict]) -> None:
        nonlocal calls
        calls += 1
        original_write_jsonl(path, records)
        if calls == 1:
            raise KeyboardInterrupt("simulated checkpoint interruption")

    monkeypatch.setattr(checkpoint_store, "write_jsonl", interrupting_write)
    with pytest.raises(KeyboardInterrupt, match="simulated checkpoint interruption"):
        runner._checkpoint(paths, artifacts)

    recovered = runner._load_artifacts(paths)
    assert [record["id"] for record in recovered["raw_seeds"]] == ["seed-1"]
    assert read_jsonl(paths["raw_seeds"]) == recovered["raw_seeds"]


def test_first_orphan_checkpoint_generation_reconstructs_current(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths = runner._artifact_paths(tmp_path / "output", tmp_path / "output" / "work")
    artifacts = runner._empty_artifacts()
    artifacts["raw_seeds"] = [{"id": "recover-first-generation"}]
    original_write_json_file = checkpoint_store.write_json_file
    interrupted = False

    def interrupt_current(path: pathlib.Path, value: object) -> None:
        nonlocal interrupted
        if pathlib.Path(path) == paths["checkpoint_current"] and not interrupted:
            interrupted = True
            raise KeyboardInterrupt("simulated first CURRENT interruption")
        original_write_json_file(path, value)

    monkeypatch.setattr(checkpoint_store, "write_json_file", interrupt_current)
    with pytest.raises(KeyboardInterrupt, match="first CURRENT interruption"):
        runner._checkpoint(paths, artifacts)
    assert not paths["checkpoint_current"].exists()
    assert not paths["checkpoint_snapshot"].exists()

    recovered = runner._load_artifacts(paths)

    assert recovered["raw_seeds"] == artifacts["raw_seeds"]
    assert paths["checkpoint_current"].is_file()
    assert read_jsonl(paths["raw_seeds"]) == artifacts["raw_seeds"]


def test_multiple_orphan_checkpoint_generations_fail_closed(
    tmp_path: pathlib.Path,
) -> None:
    paths = runner._artifact_paths(tmp_path / "output", tmp_path / "output" / "work")
    public_paths = runner._public_artifact_paths(paths)
    artifacts = runner._empty_artifacts()
    for seed_id in ("seed-1", "seed-2"):
        artifacts["raw_seeds"] = [{"id": seed_id}]
        checkpoint_store.commit_checkpoint(
            artifacts=artifacts,
            public_paths=public_paths,
            generations_dir=paths["checkpoint_generations"],
            current_path=paths["checkpoint_current"],
        )
        paths["checkpoint_current"].unlink()

    with pytest.raises(RuntimeError, match="multiple orphan generations"):
        runner._load_artifacts(paths)


def test_checkpoint_snapshot_rejects_tampered_runtime_state(
    tmp_path: pathlib.Path,
) -> None:
    paths = runner._artifact_paths(tmp_path / "output", tmp_path / "output" / "work")
    artifacts = runner._empty_artifacts()
    artifacts["branch_states"] = [
        {"raw_seed_id": "seed-1", "stage": "raw_seed", "status": "active"}
    ]
    runner._checkpoint(paths, artifacts)
    current = runner.read_json_file(paths["checkpoint_current"])
    snapshot_path = paths["checkpoint_current"].parent / current["snapshot_file"]
    snapshot = runner.read_json_file(snapshot_path)
    snapshot["artifacts"]["branch_states"][0]["status"] = "complete"
    runner.write_json_file(snapshot_path, snapshot)

    with pytest.raises(RuntimeError, match="hash check failed"):
        runner._load_artifacts(paths)


def test_checkpoint_snapshot_repairs_tampered_public_artifacts(
    tmp_path: pathlib.Path,
) -> None:
    paths = runner._artifact_paths(tmp_path / "output", tmp_path / "output" / "work")
    artifacts = runner._empty_artifacts()
    artifacts["raw_seeds"] = [{"id": "committed"}]
    runner._checkpoint(paths, artifacts)
    runner.write_jsonl(paths["raw_seeds"], [{"id": "tampered"}])

    recovered = runner._load_artifacts(paths)

    assert [record["id"] for record in recovered["raw_seeds"]] == ["committed"]
    assert runner.read_jsonl(paths["raw_seeds"]) == recovered["raw_seeds"]


def test_checkpoint_restores_authoritative_sidecars_after_interruption(
    tmp_path: pathlib.Path,
) -> None:
    paths = runner._artifact_paths(tmp_path / "output", tmp_path / "output" / "work")
    artifacts = runner._empty_artifacts()
    runner._checkpoint(paths, artifacts)

    runner.write_jsonl(paths["critic_evidence"], [{"id": "orphan-evidence"}])
    runner.write_jsonl(
        paths["problem_statement_repairs"],
        [{"id": "orphan-statement-repair"}],
    )

    recovered = runner._load_artifacts(paths)

    assert recovered["critic_evidence"] == []
    assert recovered["problem_statement_repairs"] == []
    assert read_jsonl(paths["critic_evidence"]) == []
    assert read_jsonl(paths["problem_statement_repairs"]) == []


def test_legacy_checkpoint_hydrates_new_authoritative_sidecars(
    tmp_path: pathlib.Path,
) -> None:
    paths = runner._artifact_paths(tmp_path / "output", tmp_path / "output" / "work")
    artifacts = runner._empty_artifacts()
    artifacts.pop("critic_evidence")
    artifacts.pop("problem_statement_repairs")
    public_paths = runner._public_artifact_paths(paths)
    public_paths.pop("critic_evidence")
    public_paths.pop("problem_statement_repairs")
    checkpoint_store.commit_checkpoint(
        artifacts=artifacts,
        public_paths=public_paths,
        generations_dir=paths["checkpoint_generations"],
        current_path=paths["checkpoint_current"],
    )
    runner.write_jsonl(paths["critic_evidence"], [])
    runner.write_jsonl(paths["problem_statement_repairs"], [])

    recovered = runner._load_artifacts(paths)

    assert recovered["critic_evidence"] == []
    assert recovered["problem_statement_repairs"] == []


def test_legacy_checkpoint_hydrates_only_committed_statement_repairs(
    tmp_path: pathlib.Path,
) -> None:
    paths = runner._artifact_paths(tmp_path / "output", tmp_path / "output" / "work")
    committed_trigger = "committed-trigger"
    source = {
        "id": "candidate-1",
        "revision": 1,
        "candidate_revision_hash": "source-revision",
    }
    repaired = {
        "id": source["id"],
        "revision": 2,
        "candidate_revision_hash": "repaired-revision",
    }
    committed_receipt = runner.build_statement_repair_receipt(
        source_candidate=source,
        trigger_hash=committed_trigger,
        probe_failures=["blind prover found an undefined symbol"],
        response={
            "decision": "repair",
            "defect_classes": ["definition_closure"],
            "repair_summary": "Defined the missing symbol.",
        },
        repaired_candidate=repaired,
        validation_mode="live",
    )
    orphan_receipt = runner.build_statement_repair_receipt(
        source_candidate=source,
        trigger_hash="orphan-repair-trigger",
        probe_failures=["blind prover found another undefined symbol"],
        response={
            "decision": "repair",
            "defect_classes": ["definition_closure"],
            "repair_summary": "This repair never reached CURRENT.",
        },
        repaired_candidate={
            **repaired,
            "candidate_revision_hash": "orphan-revision",
        },
        validation_mode="live",
    )
    reject_receipt = runner.build_statement_repair_receipt(
        source_candidate=source,
        trigger_hash="orphan-reject-trigger",
        probe_failures=["blind prover found an undefined symbol"],
        response={
            "decision": "reject",
            "rejection_reason": "This rejection never reached CURRENT.",
        },
        repaired_candidate=None,
        validation_mode="live",
    )
    artifacts = runner._empty_artifacts()
    artifacts["research_candidates"] = [
        {
            "id": source["id"],
            "revision": 3,
            "candidate_revision_hash": "post-revalidation-revision",
            "metadata": {
                "problem_statement_normalization": {
                    "count": 1,
                    "trigger_hash": committed_trigger,
                    "source_revision_hash": source["candidate_revision_hash"],
                }
            },
        }
    ]
    artifacts.pop("critic_evidence")
    artifacts.pop("problem_statement_repairs")
    public_paths = runner._public_artifact_paths(paths)
    public_paths.pop("critic_evidence")
    public_paths.pop("problem_statement_repairs")
    checkpoint_store.commit_checkpoint(
        artifacts=artifacts,
        public_paths=public_paths,
        generations_dir=paths["checkpoint_generations"],
        current_path=paths["checkpoint_current"],
    )
    runner.write_jsonl(
        paths["problem_statement_repairs"],
        [committed_receipt, orphan_receipt, reject_receipt],
    )

    recovered = runner._load_artifacts(paths)

    assert recovered["problem_statement_repairs"] == [committed_receipt]
    assert read_jsonl(paths["problem_statement_repairs"]) == [committed_receipt]


def test_resume_rebuilds_prompt_memory_from_committed_decisions(
    tmp_path: pathlib.Path,
) -> None:
    paths = runner._artifact_paths(tmp_path / "output", tmp_path / "output" / "work")
    decision = {
        "id": "critic-decision::raw_seed::seed-1::revision::attempt-1",
        "branch_id": "raw_seed__seed-1",
        "stage": "raw_seed",
        "record_id": "seed-1",
        "decision": "repair",
        "decision_reason": "Repair one mathematical defect.",
    }
    artifacts = runner._empty_artifacts()
    artifacts["critic_decisions"] = [decision]
    runner.write_jsonl(
        paths["memory"],
        [
            {
                "id": "stale-memory",
                "kind": "critic_decision",
                "content": {"id": "uncommitted-decision"},
            }
        ],
    )

    runner._rebuild_committed_runtime_context(
        paths,
        artifacts,
        enabled=True,
        max_records=20,
    )
    first = read_jsonl(paths["memory"])
    runner._rebuild_committed_runtime_context(
        paths,
        artifacts,
        enabled=True,
        max_records=20,
    )

    assert len(first) == 1
    assert first[0]["content"] == decision
    assert read_jsonl(paths["memory"]) == first


def test_resume_rebuilds_corrupt_derived_context_from_current(
    tmp_path: pathlib.Path,
) -> None:
    paths = runner._artifact_paths(tmp_path / "output", tmp_path / "output" / "work")
    branch_id = "raw_seed__" + "long-branch-" * 30
    decision = {
        "id": "critic-decision::raw_seed::seed-1::revision::attempt-1",
        "branch_id": branch_id,
        "stage": "raw_seed",
        "record_id": "seed-1",
        "decision": "repair",
        "decision_reason": "Repair one mathematical defect.",
        "created_at": "2026-01-02T03:04:05+00:00",
    }
    artifacts = runner._empty_artifacts()
    artifacts["critic_decisions"] = [decision]
    artifacts["branch_states"] = [
        {
            "raw_seed_id": "seed-1",
            "stage": "raw_seed",
            "last_decision": {"decision": "accepted"},
        }
    ]
    paths["memory"].parent.mkdir(parents=True, exist_ok=True)
    paths["memory"].write_text(
        '{"id": "old-memory"}\nnot-json\n', encoding="utf-8"
    )
    blackboard = runner.BranchBlackboard(paths["branch_blackboard"])
    corrupt_blackboard = blackboard.path(branch_id)
    corrupt_blackboard.parent.mkdir(parents=True, exist_ok=True)
    corrupt_blackboard.write_text(
        '{"id": "old-event"}\nnot-json\n', encoding="utf-8"
    )

    runner._rebuild_committed_runtime_context(
        paths,
        artifacts,
        enabled=True,
        max_records=20,
    )

    memory = read_jsonl(paths["memory"])
    events = read_jsonl(corrupt_blackboard)
    assert [record["content"] for record in memory] == [decision]
    assert len(events) == 1
    assert events[0]["event_type"] == "critic_decision"
    assert events[0]["created_at"] == decision["created_at"]
    assert not any(
        event.get("event_type") == "branch_outcome" for event in events
    )
    assert len(corrupt_blackboard.name) <= 146


def test_contract_call_reuses_normalized_result_after_terminal_write_interrupt(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempt_file = tmp_path / "attempt" / "result.json"
    calls = 0
    original_write = runner.write_json_file
    interrupted = False

    def invoke(response_file: pathlib.Path, contract_retry: object) -> dict:
        nonlocal calls
        del response_file, contract_retry
        calls += 1
        return {"status": "valid"}

    def interrupt_terminal(path: pathlib.Path, value: object) -> None:
        nonlocal interrupted
        if pathlib.Path(path) == attempt_file and not interrupted:
            interrupted = True
            raise KeyboardInterrupt("after normalized result")
        original_write(path, value)

    monkeypatch.setattr(runner, "write_json_file", interrupt_terminal)
    with pytest.raises(KeyboardInterrupt, match="after normalized result"):
        runner._run_contract_validated_call(
            attempt_file=attempt_file,
            stage="test",
            record_id="record-1",
            invoke=invoke,
            validate=lambda value: (
                [] if value == {"status": "valid"} else ["invalid"]
            ),
            **_attempt_identity_kwargs(),
        )
    monkeypatch.setattr(runner, "write_json_file", original_write)

    recovered = runner._run_contract_validated_call(
        attempt_file=attempt_file,
        stage="test",
        record_id="record-1",
        invoke=invoke,
        validate=lambda value: (
            [] if value == {"status": "valid"} else ["invalid"]
        ),
        **_attempt_identity_kwargs(),
    )

    assert recovered == {"status": "valid"}
    assert calls == 1


def test_checkpoint_repairs_an_unterminated_public_tail(
    tmp_path: pathlib.Path,
) -> None:
    paths = runner._artifact_paths(tmp_path / "output", tmp_path / "output" / "work")
    artifacts = runner._empty_artifacts()
    artifacts["raw_seeds"] = [{"id": "committed"}]
    runner._checkpoint(paths, artifacts)
    committed_text = paths["raw_seeds"].read_text(encoding="utf-8")
    committed_records = runner.read_jsonl(paths["raw_seeds"])
    paths["raw_seeds"].write_text(
        committed_text + '{"id":"partial"',
        encoding="utf-8",
    )

    recovered = runner._load_artifacts(paths)

    assert recovered["raw_seeds"] == committed_records
    assert paths["raw_seeds"].read_text(encoding="utf-8") == committed_text


def test_legacy_checkpoint_without_current_fails_closed(
    tmp_path: pathlib.Path,
) -> None:
    paths = runner._artifact_paths(tmp_path / "output", tmp_path / "output" / "work")
    runner.write_json_file(
        paths["checkpoint_snapshot"],
        {
            "schema_version": "multi_mechanism_checkpoint/v2",
            "checkpoint_id": "legacy",
            "artifacts": runner._empty_artifacts(),
        },
    )

    with pytest.raises(RuntimeError, match="CURRENT is missing"):
        runner._load_artifacts(paths)


def test_openproblems_launcher_retries_with_the_same_resume_command(
    tmp_path: pathlib.Path,
) -> None:
    launcher, source, attempts_file, calls_file = _install_fake_openproblems_launcher(
        tmp_path
    )
    env = dict(os.environ)
    env.update(
        {
            "OPENPROBLEMS_SOURCE_DIR": str(source),
            "OPENPROBLEMS_RUN_ID": "fixed-run-id",
            "OPENPROBLEMS_AUTO_RESTARTS": "2",
            "OPENPROBLEMS_RESTART_DELAY_SECONDS": "0",
        }
    )

    completed = subprocess.run(
        [str(launcher), "--parallel", "2"],
        env=env,
        text=True,
        capture_output=True,
        timeout=10,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert attempts_file.read_text(encoding="utf-8") == "2"
    calls = [json.loads(line) for line in calls_file.read_text(encoding="utf-8").splitlines()]
    assert len(calls) == 2
    assert calls[0] == calls[1]
    assert calls[0][0] == "multi-mechanism"
    assert "--resume" in calls[0]
    assert calls[0][calls[0].index("--output-dir") + 1].endswith("/fixed-run-id")
    assert calls[0][calls[0].index("--parallel") + 1] == "2"
    assert "--num-seeds" not in calls[0]
    assert calls[0][calls[0].index("--max-seed-replacements") + 1] == "3"


def test_openproblems_launcher_honors_explicit_seed_slot_budget(
    tmp_path: pathlib.Path,
) -> None:
    launcher, source, _, calls_file = _install_fake_openproblems_launcher(tmp_path)
    env = dict(os.environ)
    env.update(
        {
            "OPENPROBLEMS_SOURCE_DIR": str(source),
            "OPENPROBLEMS_RUN_ID": "explicit-seed-budget",
            "OPENPROBLEMS_NUM_SEEDS": "4",
            "OPENPROBLEMS_MAX_SEED_REPLACEMENTS": "5",
            "OPENPROBLEMS_AUTO_RESTARTS": "0",
            "FAKE_SUCCEED_ON_ATTEMPT": "1",
        }
    )

    completed = subprocess.run(
        [str(launcher), "--parallel", "2"],
        env=env,
        text=True,
        capture_output=True,
        timeout=10,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    call = json.loads(calls_file.read_text(encoding="utf-8").splitlines()[0])
    assert call[call.index("--num-seeds") + 1] == "4"
    assert call[call.index("--max-seed-replacements") + 1] == "5"


def test_openproblems_launcher_does_not_retry_deterministic_failure(
    tmp_path: pathlib.Path,
) -> None:
    launcher, source, attempts_file, _ = _install_fake_openproblems_launcher(tmp_path)
    env = dict(os.environ)
    env.update(
        {
            "OPENPROBLEMS_SOURCE_DIR": str(source),
            "OPENPROBLEMS_RUN_ID": "non-retryable",
            "OPENPROBLEMS_AUTO_RESTARTS": "3",
            "OPENPROBLEMS_RESTART_DELAY_SECONDS": "0",
            "FAKE_FAILURE_STATUS": str(runner.NON_RETRYABLE_EXIT_CODE),
            "FAKE_SUCCEED_ON_ATTEMPT": "99",
        }
    )

    completed = subprocess.run(
        [str(launcher), "--parallel", "2"],
        env=env,
        text=True,
        capture_output=True,
        timeout=10,
        check=False,
    )

    assert completed.returncode == runner.NON_RETRYABLE_EXIT_CODE
    assert attempts_file.read_text(encoding="utf-8") == "1"
    assert "deterministic pipeline failure" in completed.stderr


def test_run_status_tracks_completion_interruption_and_abandoned_resume(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    args = _dry_run_args(tmp_path)
    output = pathlib.Path(args.output_dir)
    paths = runner._artifact_paths(output, output / "work")
    monkeypatch.setattr(runner, "_run_locked", lambda *a, **k: {"ok": True})

    assert runner.run(args) == {"ok": True}
    completed = runner.read_json_file(paths["run_status"])
    assert completed["status"] == "completed"
    assert completed["result_summary"] == {"ok": True}

    abandoned = {
        **completed,
        "status": "running",
        "pid": 999999,
        "resume_count": 0,
        "abandoned_recoveries": 0,
    }
    runner.write_json_file(paths["run_status"], abandoned)

    def interrupt(*args: object, **kwargs: object) -> dict:
        del args, kwargs
        raise KeyboardInterrupt("simulated interruption")

    monkeypatch.setattr(runner, "_run_locked", interrupt)
    with pytest.raises(KeyboardInterrupt, match="simulated interruption"):
        runner.run(args)
    interrupted = runner.read_json_file(paths["run_status"])
    assert interrupted["status"] == "interrupted"
    assert interrupted["resume_count"] == 1
    assert interrupted["abandoned_recoveries"] == 1
    assert interrupted["error_summary"]["retryable"] is False


def test_signal_during_completed_status_write_is_durably_interrupted(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    args = _dry_run_args(tmp_path, "--resume")
    output = pathlib.Path(args.output_dir)
    paths = runner._artifact_paths(output, output / "work")
    original_write = runner._write_run_status
    interrupted = False

    def interrupt_completed(
        status_paths: dict[str, pathlib.Path],
        status: dict[str, object],
        **kwargs: object,
    ) -> None:
        nonlocal interrupted
        if status.get("status") == "completed" and not interrupted:
            interrupted = True
            raise KeyboardInterrupt("signal before completed status commit")
        original_write(status_paths, status, **kwargs)

    monkeypatch.setattr(runner, "_run_locked", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(runner, "_write_run_status", interrupt_completed)
    with pytest.raises(KeyboardInterrupt, match="before completed status commit"):
        runner.run(args)

    status = runner.read_json_file(paths["run_status"])
    assert status["status"] == "interrupted"
    assert status["error_summary"]["retryable"] is False

    monkeypatch.setattr(runner, "_write_run_status", original_write)
    assert runner.run(args) == {"ok": True}
    assert runner.read_json_file(paths["run_status"])["status"] == "completed"


def test_corrupt_run_status_does_not_block_checkpoint_resume(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    args = _dry_run_args(tmp_path, "--resume")
    output = pathlib.Path(args.output_dir)
    paths = runner._artifact_paths(output, output / "work")
    paths["run_status"].parent.mkdir(parents=True, exist_ok=True)
    paths["run_status"].write_text("not-json\n", encoding="utf-8")
    monkeypatch.setattr(runner, "_run_locked", lambda *a, **k: {"ok": True})

    assert runner.run(args) == {"ok": True}
    assert runner.read_json_file(paths["run_status"])["status"] == "completed"


def test_parallel_attempt_copies_referenced_critic_evidence_before_checkpoint(
    tmp_path: pathlib.Path,
) -> None:
    args = _dry_run_args(tmp_path)
    output = tmp_path / "output"
    paths = runner._artifact_paths(output, output / "work")
    artifacts = runner._empty_artifacts()
    seed = {"id": "seed-with-evidence"}
    decision, evidence = critic_evidence.externalize_raw_critic_evidence(
        {
            "id": "critic-decision::raw_seed::seed-with-evidence::hash::attempt-1",
            "decision": "promote",
            "stage": "raw_seed",
            "record_id": seed["id"],
            "input_revision_hash": "hash",
            "attempt": 1,
            "branch_id": "raw_seed__seed-with-evidence",
            "math_review": {"review_groups": []},
        }
    )
    assert evidence is not None
    artifacts["critic_decisions"] = [decision]
    artifacts["critic_evidence"] = [evidence]
    runner.write_jsonl(paths["critic_evidence"], [evidence])

    attempt = runner._prepare_parallel_attempt(
        args=args,
        paths=paths,
        artifacts=artifacts,
        seed=seed,
        retrieval_identity={},
        retrieval_policy={},
    )

    copied = read_jsonl(attempt["paths"]["critic_evidence"])
    assert copied == [evidence]
    loaded = runner._load_artifacts(attempt["paths"])
    runner._validate_critic_evidence_references(
        loaded, attempt["paths"]["critic_evidence"]
    )


@pytest.mark.parametrize("status", [130, 143])
def test_openproblems_launcher_does_not_restart_operator_signals(
    tmp_path: pathlib.Path,
    status: int,
) -> None:
    launcher, source, attempts_file, _ = _install_fake_openproblems_launcher(tmp_path)
    env = dict(os.environ)
    env.update(
        {
            "OPENPROBLEMS_SOURCE_DIR": str(source),
            "OPENPROBLEMS_AUTO_RESTARTS": "3",
            "OPENPROBLEMS_RESTART_DELAY_SECONDS": "0",
            "FAKE_SUCCEED_ON_ATTEMPT": "99",
            "FAKE_FAILURE_STATUS": str(status),
        }
    )

    completed = subprocess.run(
        [str(launcher)],
        env=env,
        text=True,
        capture_output=True,
        timeout=10,
        check=False,
    )

    assert completed.returncode == status
    assert attempts_file.read_text(encoding="utf-8") == "1"
    assert "not restarting" in completed.stderr


@pytest.mark.parametrize(
    ("signum", "expected_status"),
    [(signal.SIGINT, 130), (signal.SIGTERM, 143)],
)
def test_openproblems_launcher_forwards_signals_to_the_pipeline_child(
    tmp_path: pathlib.Path,
    signum: int,
    expected_status: int,
) -> None:
    launcher, source, _, _ = _install_fake_openproblems_launcher(tmp_path)
    child_pid_file = tmp_path / "pipeline-child.pid"
    env = dict(os.environ)
    env.update(
        {
            "OPENPROBLEMS_SOURCE_DIR": str(source),
            "OPENPROBLEMS_AUTO_RESTARTS": "3",
            "OPENPROBLEMS_RESTART_DELAY_SECONDS": "0",
            "FAKE_PID_FILE": str(child_pid_file),
            "FAKE_SLEEP_SECONDS": "60",
        }
    )
    process = subprocess.Popen(
        [str(launcher)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 3
    while not child_pid_file.exists() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert child_pid_file.exists()
    child_pid = int(child_pid_file.read_text(encoding="utf-8"))

    os.kill(process.pid, signum)
    stdout, stderr = process.communicate(timeout=5)

    assert process.returncode == expected_status, (stdout, stderr)
    with pytest.raises(ProcessLookupError):
        os.kill(child_pid, 0)


def test_pipeline_sigterm_handler_requests_codex_cancellation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cancelled = False

    def cancel() -> None:
        nonlocal cancelled
        cancelled = True

    monkeypatch.setattr(runner, "cancel_pending_codex_calls", cancel)
    with pytest.raises(SystemExit) as raised:
        runner._exit_on_termination_signal(signal.SIGTERM, None)

    assert raised.value.code == 143
    assert cancelled


def test_openproblems_launcher_stops_after_the_restart_budget(
    tmp_path: pathlib.Path,
) -> None:
    launcher, source, attempts_file, _ = _install_fake_openproblems_launcher(tmp_path)
    env = dict(os.environ)
    env.update(
        {
            "OPENPROBLEMS_SOURCE_DIR": str(source),
            "OPENPROBLEMS_AUTO_RESTARTS": "2",
            "OPENPROBLEMS_RESTART_DELAY_SECONDS": "0",
            "FAKE_SUCCEED_ON_ATTEMPT": "99",
            "FAKE_FAILURE_STATUS": "75",
        }
    )

    completed = subprocess.run(
        [str(launcher)],
        env=env,
        text=True,
        capture_output=True,
        timeout=10,
        check=False,
    )

    assert completed.returncode == 75
    assert attempts_file.read_text(encoding="utf-8") == "3"
    assert "after 2 automatic restart(s)" in completed.stderr


def test_jsonl_reader_ignores_only_an_unterminated_tail(tmp_path: pathlib.Path) -> None:
    artifact = tmp_path / "events.jsonl"
    artifact.write_text('{"id": "complete"}\n{"id": "partial"', encoding="utf-8")
    assert read_jsonl(artifact) == [{"id": "complete"}]

    append_jsonl(artifact, {"id": "after-resume"})
    assert read_jsonl(artifact) == [
        {"id": "complete"},
        {"id": "after-resume"},
    ]

    artifact.write_text('{"id": "complete"}\nnot-json\n', encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        read_jsonl(artifact)


def test_unmerged_parallel_attempt_is_recovered_once(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CONJECTURER_DRY_RUN", "1")
    output = tmp_path / "run"
    paths = runner._artifact_paths(output, output / "work")
    artifacts = runner._empty_artifacts()
    seed = {"id": "seed-recover", "metadata": {"generation_index": 0}}
    artifacts["raw_seeds"] = [seed]
    runner._checkpoint(paths, artifacts)
    args = runner.parse_args(
        ["--dry-run", "--quiet", "--source", str(tmp_path), "--output-dir", str(output)]
    )
    attempt = runner._prepare_parallel_attempt(
        args=args,
        paths=paths,
        artifacts=artifacts,
        seed=seed,
        retrieval_identity={},
        retrieval_policy={},
    )
    local = runner._load_artifacts(attempt["paths"])
    local["branch_states"] = [
        {"raw_seed_id": "seed-recover", "stage": "mechanism", "status": "active"}
    ]
    runner._checkpoint(attempt["paths"], local)
    attempt["paths"]["checkpoint_snapshot"].unlink()
    attempt["paths"]["checkpoint_commit"].unlink()

    recovered, attempts = runner._recover_parallel_attempts(paths, artifacts)
    assert recovered["branch_states"] == local["branch_states"]
    assert len(attempts) == 1
    runner._checkpoint(paths, recovered)
    runner._mark_parallel_attempt_merged(attempts[0], status="recovered")

    recovered_again, attempts_again = runner._recover_parallel_attempts(paths, recovered)
    assert attempts_again == []
    assert recovered_again == recovered


def test_recovered_parallel_attempt_validates_worker_evidence_in_memory(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CONJECTURER_DRY_RUN", "1")
    output = tmp_path / "run"
    paths = runner._artifact_paths(output, output / "work")
    artifacts = runner._empty_artifacts()
    seed = {"id": "seed-evidence-recovery", "metadata": {"generation_index": 0}}
    artifacts["raw_seeds"] = [seed]
    runner._checkpoint(paths, artifacts)
    args = runner.parse_args(
        ["--dry-run", "--quiet", "--source", str(tmp_path), "--output-dir", str(output)]
    )
    attempt = runner._prepare_parallel_attempt(
        args=args,
        paths=paths,
        artifacts=artifacts,
        seed=seed,
        retrieval_identity={},
        retrieval_policy={},
    )
    decision, evidence = critic_evidence.externalize_raw_critic_evidence(
        {
            "id": (
                "critic-decision::raw_seed::seed-evidence-recovery::hash::"
                "attempt-1"
            ),
            "decision": "promote",
            "stage": "raw_seed",
            "record_id": seed["id"],
            "input_revision_hash": "hash",
            "attempt": 1,
            "branch_id": "raw_seed__seed-evidence-recovery",
            "math_review": {"review_groups": []},
        }
    )
    assert evidence is not None
    local = runner._load_artifacts(attempt["paths"])
    local["critic_decisions"] = [decision]
    local["critic_evidence"] = [evidence]
    runner._checkpoint(attempt["paths"], local)

    recovered, attempts = runner._recover_parallel_attempts(paths, artifacts)

    assert len(attempts) == 1
    assert read_jsonl(paths["critic_evidence"]) == []
    runner._validate_critic_evidence_references(
        recovered, recovered["critic_evidence"]
    )
    runner._checkpoint(paths, recovered)
    assert read_jsonl(paths["critic_evidence"]) == [evidence]


def test_incomplete_parallel_attempt_is_resumed_before_merge(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CONJECTURER_DRY_RUN", "1")
    output = tmp_path / "run"
    paths = runner._artifact_paths(output, output / "work")
    artifacts = runner._empty_artifacts()
    seed = {"id": "seed-resume", "metadata": {"generation_index": 0}}
    artifacts["raw_seeds"] = [seed]
    artifacts["branch_states"] = [
        {"raw_seed_id": seed["id"], "stage": "raw_seed", "status": "active"}
    ]
    runner._checkpoint(paths, artifacts)
    args = runner.parse_args(
        ["--dry-run", "--quiet", "--source", str(tmp_path), "--output-dir", str(output)]
    )
    attempt = runner._prepare_parallel_attempt(
        args=args,
        paths=paths,
        artifacts=artifacts,
        seed=seed,
        retrieval_identity={"mode": "pack_only"},
        retrieval_policy={},
    )
    resumed: list[pathlib.Path] = []

    def finish_attempt(parent_args: object, pending: dict) -> dict:
        del parent_args
        resumed.append(pathlib.Path(pending["root"]))
        local = runner._load_artifacts(pending["paths"])
        local["branch_states"][0]["status"] = "complete"
        runner._checkpoint(pending["paths"], local)
        runner.write_json_file(
            pathlib.Path(pending["root"]) / "completed.json",
            {"schema_version": "parallel_seed_attempt_completion/v1"},
        )
        return pending

    monkeypatch.setattr(runner, "_run_parallel_attempt", finish_attempt)
    recovered, attempts = runner._recover_parallel_attempts(
        paths,
        artifacts,
        args=args,
        retrieval_identity={"mode": "pack_only"},
        retrieval_policy={},
    )

    assert resumed == [pathlib.Path(attempt["root"])]
    assert recovered["branch_states"][0]["status"] == "complete"
    assert len(attempts) == 1


def test_completed_parallel_attempt_with_unfinished_generation_is_resumed(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output = tmp_path / "run"
    paths = runner._artifact_paths(output, output / "work")
    artifacts = runner._empty_artifacts()
    seed = {"id": "seed-unfinished", "metadata": {"generation_index": 0}}
    artifacts["raw_seeds"] = [seed]
    runner._checkpoint(paths, artifacts)
    args = runner.parse_args(
        ["--dry-run", "--quiet", "--source", str(tmp_path), "--output-dir", str(output)]
    )
    attempt = runner._prepare_parallel_attempt(
        args=args,
        paths=paths,
        artifacts=artifacts,
        seed=seed,
        retrieval_identity={"mode": "pack_only"},
        retrieval_policy={},
    )
    local = runner._load_artifacts(attempt["paths"])
    candidate_id = "candidate::seed-unfinished::generation-0001::root-1"
    local["seed_portfolios"] = [
        {
            "raw_seed_reference": {"id": seed["id"]},
            "generation": 1,
            "latest_candidate_ids": [candidate_id],
        }
    ]
    local["joint_search_states"] = [
        {
            "raw_seed_reference": {"id": seed["id"]},
            "candidate_ids": [candidate_id],
            "active_candidate_ids": [],
            "last_transition": "accepted_candidates_finalized",
        }
    ]
    runner._checkpoint(attempt["paths"], local)
    runner.write_json_file(
        pathlib.Path(attempt["root"]) / "completed.json",
        {
            "schema_version": "parallel_seed_attempt_completion/v1",
            "seed_id": seed["id"],
            "checkpoint_id": runner._checkpoint_id_from_current(attempt["paths"]),
        },
    )
    resumed: list[str] = []

    def finish(parent_args: object, pending: dict) -> dict:
        del parent_args
        resumed.append(str(pending["seed_id"]))
        current = runner._load_artifacts(pending["paths"])
        current["joint_search_states"][0]["last_transition"] = (
            "portfolio_generation_finalized"
        )
        runner._checkpoint(pending["paths"], current)
        runner.write_json_file(
            pathlib.Path(pending["root"]) / "completed.json",
            {
                "schema_version": "parallel_seed_attempt_completion/v1",
                "seed_id": pending["seed_id"],
                "checkpoint_id": runner._checkpoint_id_from_current(pending["paths"]),
            },
        )
        return pending

    monkeypatch.setattr(runner, "_run_parallel_attempt", finish)
    _recovered, attempts = runner._recover_parallel_attempts(
        paths,
        artifacts,
        args=args,
        retrieval_identity={"mode": "pack_only"},
        retrieval_policy={},
    )

    assert resumed == [seed["id"]]
    assert len(attempts) == 1


def test_resume_restores_unmaterialized_latest_candidate_placeholder() -> None:
    candidate_id = "candidate::seed-placeholder::generation-0004::root-1"
    state = {
        "raw_seed_reference": {"id": "seed-placeholder"},
        "candidate_ids": [candidate_id],
        "active_candidate_ids": [],
        "status": "active",
        "last_transition": "accepted_candidates_finalized",
        "revision": 3,
        "state_hash": "stale",
    }
    portfolio = {
        "raw_seed_reference": {"id": "seed-placeholder"},
        "latest_candidate_ids": [candidate_id],
    }
    artifacts = runner._empty_artifacts()
    artifacts["joint_search_states"] = [state]
    artifacts["seed_portfolios"] = [portfolio]

    assert runner._restore_resume_placeholders(artifacts) is True
    assert state["active_candidate_ids"] == [candidate_id]
    assert state["last_transition"] == "unmaterialized_candidates_recovered"
    assert state["revision"] == 4
    assert state["state_hash"] != "stale"


def test_parallel_seed_failure_preserves_successful_sibling_and_clears_stale_report(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output = tmp_path / "output"
    paths = runner._artifact_paths(output, output / "work")
    paths["parallel"].mkdir(parents=True, exist_ok=True)
    artifacts = runner._empty_artifacts()
    seeds = [{"id": "seed-good"}, {"id": "seed-bad"}]
    args = type("Args", (), {"parallel": 2})()
    merged: list[str] = []
    cancelled = 0

    def prepare(**kwargs: object) -> dict:
        seed = kwargs["seed"]
        seed_id = str(seed["id"])
        return {
            "seed_id": seed_id,
            "root": tmp_path / seed_id,
            "paths": {},
        }

    fail_bad_seed = True

    def run_attempt(parent_args: object, attempt: dict) -> dict:
        del parent_args
        if fail_bad_seed and attempt["seed_id"] == "seed-bad":
            raise runner.AgentContractError(
                stage="joint_frontier_mechanism",
                record_id="candidate-bad",
                errors=["formal context is invalid"],
                response_file=tmp_path / "response-attempt-02.json",
                validation_file=tmp_path / "validation-attempt-02.json",
            )
        return attempt

    def merge(parent_paths: dict, current: dict, attempt: dict) -> dict:
        del parent_paths
        merged.append(str(attempt["seed_id"]))
        current["raw_seeds"].append({"id": attempt["seed_id"]})
        return current

    def cancel() -> None:
        nonlocal cancelled
        cancelled += 1

    monkeypatch.setattr(runner, "_prepare_parallel_attempt", prepare)
    monkeypatch.setattr(runner, "_run_parallel_attempt", run_attempt)
    monkeypatch.setattr(runner, "_merge_parallel_attempt", merge)
    monkeypatch.setattr(runner, "_checkpoint", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        runner,
        "_mark_parallel_attempt_merged",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(runner, "cancel_pending_codex_calls", cancel)

    with pytest.raises(RuntimeError, match="successful siblings were merged"):
        runner._run_seed_branches_parallel(
            args=args,
            paths=paths,
            artifacts=artifacts,
            seeds=seeds,
            retrieval_identity={},
            retrieval_policy={},
        )

    failure_file = paths["parallel"].parent / "parallel_failures.json"
    failure = runner.read_json_file(failure_file)
    assert merged == ["seed-good"]
    assert cancelled == 0
    assert failure["failures"][0]["seed_id"] == "seed-bad"
    assert failure["failures"][0]["stage"] == "joint_frontier_mechanism"
    assert failure["failures"][0]["validation_errors"] == [
        "formal context is invalid"
    ]
    assert failure["failures"][0]["retryable"] is True

    fail_bad_seed = False
    merged.clear()
    result = runner._run_seed_branches_parallel(
        args=args,
        paths=paths,
        artifacts=artifacts,
        seeds=seeds,
        retrieval_identity={},
        retrieval_policy={},
    )
    assert set(merged) == {"seed-good", "seed-bad"}
    assert result is artifacts
    assert not failure_file.exists()


def test_parallel_projection_failure_is_marked_non_retryable(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output = tmp_path / "output"
    paths = runner._artifact_paths(output, output / "work")
    paths["parallel"].mkdir(parents=True, exist_ok=True)
    artifacts = runner._empty_artifacts()
    candidate_id = "candidate-projection-failure"

    monkeypatch.setattr(
        runner,
        "_prepare_parallel_attempt",
        lambda **kwargs: {
            "seed_id": kwargs["seed"]["id"],
            "root": tmp_path / "attempt",
            "paths": {},
        },
    )

    def fail_projection(*args: object, **kwargs: object) -> dict:
        del args, kwargs
        raise runner.JointProjectionError(
            "projection contract failed", candidate_id=candidate_id
        )

    monkeypatch.setattr(runner, "_run_parallel_attempt", fail_projection)

    with pytest.raises(runner.NonRetryablePipelineError):
        runner._run_seed_branches_parallel(
            args=type("Args", (), {"parallel": 1})(),
            paths=paths,
            artifacts=artifacts,
            seeds=[{"id": "seed-bad-projection"}],
            retrieval_identity={},
            retrieval_policy={},
        )

    failure = runner.read_json_file(paths["parallel"].parent / "parallel_failures.json")
    assert failure["failures"][0]["retryable"] is False
    assert failure["failures"][0]["stage"] == "joint_projection"
    assert failure["failures"][0]["candidate_id"] == candidate_id


def test_parallel_raw_seed_generation_checkpoints_successful_siblings(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CONJECTURER_DRY_RUN", "1")
    args = _dry_run_args(tmp_path)
    args.num_seeds = 2
    paths = runner._artifact_paths(tmp_path / "output", tmp_path / "output" / "work")
    artifacts = runner._empty_artifacts()
    memory = runner.RunMemory(paths["memory"], enabled=False)
    cancelled = 0

    class PartiallyFailingScout:
        fail_second = True

        def generate_one(self, *, seed_index: int, **kwargs: object) -> dict:
            del kwargs
            if seed_index == 1 and self.fail_second:
                raise RuntimeError("simulated scout failure")
            if seed_index == 0:
                time.sleep(0.05)
            return {"id": f"seed-{seed_index + 1}"}

    scout = PartiallyFailingScout()

    def cancel() -> None:
        nonlocal cancelled
        cancelled += 1

    monkeypatch.setattr(runner, "cancel_pending_codex_calls", cancel)
    with pytest.raises(RuntimeError, match="successful siblings were checkpointed"):
        runner._ensure_raw_seeds(
            args=args,
            paths=paths,
            source_pack={},
            memory=memory,
            scout=scout,
            artifacts=artifacts,
            parallel_workers=2,
        )

    failure_file = paths["parallel"].parent / "raw_seed_generation_failures.json"
    assert cancelled == 0
    assert [item["id"] for item in runner._load_artifacts(paths)["raw_seeds"]] == [
        "seed-1"
    ]
    assert runner.read_json_file(failure_file)["failures"][0]["seed_slot"] == 2

    scout.fail_second = False
    resumed = runner._ensure_raw_seeds(
        args=args,
        paths=paths,
        source_pack={},
        memory=memory,
        scout=scout,
        artifacts=runner._load_artifacts(paths),
        parallel_workers=2,
    )
    assert {item["id"] for item in resumed} == {"seed-1", "seed-2"}
    assert not failure_file.exists()


def test_parallel_seed_portfolios_overlap_and_resume_without_duplicates(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    output = tmp_path / "output"
    barrier = threading.Barrier(2)
    thread_names: set[str] = set()
    original_explore = runner.MechanismFrontierExplorer.explore

    def synchronized_explore(self, *args, **kwargs):
        if int(kwargs["round_number"]) == 1:
            thread_names.add(threading.current_thread().name)
            barrier.wait(timeout=3)
        return original_explore(self, *args, **kwargs)

    monkeypatch.setattr(
        runner.MechanismFrontierExplorer,
        "explore",
        synchronized_explore,
    )
    base = [
        "--dry-run",
        "--quiet",
        "--disable-memory",
        "--retrieval-mode",
        "pack_only",
        "--source",
        str(source),
        "--output-dir",
        str(output),
        "--num-seeds",
        "2",
        "--initial-candidates",
        "1",
        "--max-sops-per-seed",
        "1",
        "--max-sops-total",
        "2",
        "--parallel",
        "2",
    ]
    first = runner.run(runner.parse_args(base))
    assert len(thread_names) == 2
    before = {
        kind: [record.get("id") for record in runner.read_jsonl(path)]
        for kind, path in {
            "mechanisms": output / "mechanisms.jsonl",
            "bundles": output / "mechanism_bundles.jsonl",
            "tasks": output / "semi_open_problem_tasks.jsonl",
        }.items()
    }

    monkeypatch.setattr(
        runner.MechanismFrontierExplorer,
        "explore",
        original_explore,
    )
    resumed = runner.run(runner.parse_args([*base, "--resume"]))
    after = {
        kind: [record.get("id") for record in runner.read_jsonl(path)]
        for kind, path in {
            "mechanisms": output / "mechanisms.jsonl",
            "bundles": output / "mechanism_bundles.jsonl",
            "tasks": output / "semi_open_problem_tasks.jsonl",
        }.items()
    }

    assert first["completed_raw_seed_count"] == 2
    assert resumed["completed_raw_seed_count"] == 2
    assert after == before
    assert all(len(ids) == len(set(ids)) for ids in after.values())


def test_parallel_cli_accepts_bare_flag_or_worker_count() -> None:
    assert runner.parse_args(["--parallel"]).parallel == 2
    assert runner.parse_args(["--parallel", "4"]).parallel == 4
    with pytest.raises(SystemExit):
        runner.parse_args(["--parallel", "0"])


def test_joint_search_cli_defaults_and_removed_staged_flags() -> None:
    args = runner.parse_args([])
    assert pathlib.Path(args.source).is_dir()
    assert args.initial_candidates == 1
    assert args.max_search_rounds == 4
    assert args.max_coverage_reviews == 4
    assert args.max_active_candidates == 2
    assert args.max_splits_per_candidate == 1
    assert args.max_output_tasks_per_seed == 3
    assert args.stable_rounds == 2
    assert args.max_final_repairs == 1
    assert args.max_mechanisms_per_candidate == 3
    assert args.max_mechanism_repairs == 3
    assert runner.parse_args(["--max-coverage-reviews", "2"]).max_coverage_reviews == 2

    with pytest.raises(SystemExit):
        runner.parse_args(["--max-support-mechanisms", "1"])


def test_v5_resume_policy_requires_a_fresh_output_directory(
    tmp_path: pathlib.Path,
) -> None:
    output = tmp_path / "run"
    work = output / "work"
    work.mkdir(parents=True)
    (work / "run_manifest.json").write_text(
        json.dumps(
            {
                "pipeline": "joint_frontier_mechanism",
                "schema_version": "joint_research_pipeline/v5",
            }
        ),
        encoding="utf-8",
    )
    args = runner.parse_args(["--resume", "--output-dir", str(output)])
    with pytest.raises(
        ValueError,
        match="only v7 and v8 runs can be resumed",
    ):
        runner._resolve_pipeline_policy_args(args)
    with pytest.raises(SystemExit):
        runner.parse_args(["--max-coverage-rounds", "2"])


def test_v7_resume_policy_is_preserved_in_place(tmp_path: pathlib.Path) -> None:
    output = tmp_path / "run"
    work = output / "work"
    work.mkdir(parents=True)
    (work / "run_manifest.json").write_text(
        json.dumps(
            {
                "pipeline": "joint_frontier_mechanism",
                "schema_version": "joint_research_pipeline/v7",
            }
        ),
        encoding="utf-8",
    )

    args = runner.parse_args(["--resume", "--output-dir", str(output)])
    runner._resolve_pipeline_policy_args(args)

    assert args._pipeline_schema_version == "joint_research_pipeline/v7"
