"""Runtime dependency container for one pipeline invocation."""

from __future__ import annotations

import pathlib
from dataclasses import dataclass
from typing import Any

from .artifacts import ArtifactStore
from .config import RunConfig
from .gateways import AgentGateway


@dataclass(slots=True)
class PipelineContext:
    """Group application state that previously travelled as loose parameters."""

    config: RunConfig
    paths: dict[str, pathlib.Path]
    artifact_store: ArtifactStore
    source_pack: dict[str, Any]
    memory: Any
    blackboard: Any
    agent_gateway: AgentGateway | None = None

    @property
    def artifacts(self) -> dict[str, list[dict[str, Any]]]:
        return self.artifact_store.records

    def checkpoint(self, *, include_fixtures: bool = False) -> None:
        self.artifact_store.checkpoint(include_fixtures=include_fixtures)
