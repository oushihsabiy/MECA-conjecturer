"""Tests for the small application boundaries around the legacy pipeline core."""

from __future__ import annotations

import argparse
import pathlib

from conjecturer import cli
from conjecturer.application import (
    ArtifactStore,
    FunctionAgentGateway,
    PipelineContext,
    RunConfig,
)
from conjecturer.domain import PUBLIC_SCHEMA_VERSIONS, RESUMABLE_PIPELINE_SCHEMAS
from conjecturer.pipeline import joint_contracts


def _namespace(tmp_path: pathlib.Path) -> argparse.Namespace:
    return argparse.Namespace(
        source=str(tmp_path / "source"),
        output_dir=str(tmp_path / "output"),
        dry_run=True,
        resume=False,
        parallel=0,
        num_seeds=3,
        _pipeline_schema_version="multi_mechanism_pipeline/v8",
        labels=["original"],
    )


def test_run_config_detaches_resolved_options_from_argparse_namespace(
    tmp_path: pathlib.Path,
) -> None:
    args = _namespace(tmp_path)

    config = RunConfig.from_namespace(args)
    args.labels.append("mutated")
    args._run_config = config
    args._pipeline_context = object()
    repeated = RunConfig.from_namespace(args)

    assert config.source == (tmp_path / "source").resolve()
    assert config.output_dir == (tmp_path / "output").resolve()
    assert config.parallel == 1
    assert config.validation_mode == "dry_run"
    assert config.option("labels") == ["original"]
    assert "_run_config" not in repeated.options
    assert "_pipeline_context" not in repeated.options


def test_artifact_store_owns_lookup_and_checkpoint(tmp_path: pathlib.Path) -> None:
    checkpoint_calls: list[tuple[dict, dict, bool]] = []

    def checkpoint_writer(paths: dict, records: dict, *, include_fixtures: bool) -> None:
        checkpoint_calls.append((paths, records, include_fixtures))

    paths = {"checkpoint": tmp_path / "checkpoint.json"}
    records = {"raw_seeds": [{"id": "seed-1"}]}
    store = ArtifactStore(records, paths, checkpoint_writer)

    assert store.find("raw_seeds", "seed-1") == {"id": "seed-1"}
    assert store.find("raw_seeds", "missing") is None
    store.checkpoint(include_fixtures=True)

    assert checkpoint_calls == [(paths, records, True)]


def test_pipeline_context_exposes_artifacts_and_agent_boundary(
    tmp_path: pathlib.Path,
) -> None:
    calls: list[dict] = []
    gateway = FunctionAgentGateway(lambda **kwargs: calls.append(kwargs) or {"ok": True})
    store = ArtifactStore({"raw_seeds": []}, {}, lambda *args, **kwargs: None)
    context = PipelineContext(
        config=RunConfig.from_namespace(_namespace(tmp_path)),
        paths={},
        artifact_store=store,
        source_pack={},
        memory=object(),
        blackboard=object(),
        agent_gateway=gateway,
    )

    result = context.agent_gateway.call(
        "Seed Scout",
        {"source_pack_file": "/tmp/source.json"},
        prompt="Read the referenced source pack.",
        reference_files=["/tmp/source.json"],
    )

    assert context.artifacts is store.records
    assert result == {"ok": True}
    assert calls[0]["reference_files"] == ["/tmp/source.json"]


def test_codex_smoke_never_enables_dangerous_bypass(monkeypatch) -> None:
    captured: list[list[str]] = []

    class Completed:
        returncode = 0

    monkeypatch.setattr(cli, "_codex_executable", lambda: "/usr/bin/codex")
    monkeypatch.delenv(cli.CONFIG_PATH_ENV, raising=False)
    monkeypatch.setattr(
        cli.subprocess,
        "run",
        lambda command, **kwargs: captured.append(command) or Completed(),
    )

    assert cli.main(["codex-smoke"]) == 0
    command = captured[0]
    assert cli.CONFIG_PATH_ENV not in cli.os.environ
    assert "--dangerously-bypass-approvals-and-sandbox" not in command
    assert command[:4] == ["/usr/bin/codex", "--search", "exec", "--json"]


def test_public_schema_registry_matches_runtime_contracts() -> None:
    assert PUBLIC_SCHEMA_VERSIONS["joint_pipeline"] == joint_contracts.JOINT_PIPELINE_SCHEMA_VERSION
    assert (
        joint_contracts.SUPPORTED_JOINT_PIPELINE_SCHEMA_VERSIONS
        == RESUMABLE_PIPELINE_SCHEMAS
    )
