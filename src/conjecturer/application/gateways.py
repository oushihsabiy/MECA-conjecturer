"""Injectable model-call boundary used by application services."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol


class AgentGateway(Protocol):
    """Minimal role-call interface independent of Codex transport details."""

    def call(
        self,
        role: str,
        payload: dict[str, Any],
        *,
        prompt: str,
        reference_files: Sequence[str] = (),
    ) -> dict[str, Any]: ...


@dataclass(frozen=True, slots=True)
class FunctionAgentGateway:
    """Adapter for production or deterministic function-based model calls."""

    invoke: Callable[..., dict[str, Any]]

    def call(
        self,
        role: str,
        payload: dict[str, Any],
        *,
        prompt: str,
        reference_files: Sequence[str] = (),
    ) -> dict[str, Any]:
        return self.invoke(
            role=role,
            payload=payload,
            prompt=prompt,
            reference_files=list(reference_files),
        )
