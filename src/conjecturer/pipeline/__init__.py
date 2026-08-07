"""Public facade for the multi-mechanism theoremization pipeline."""

from __future__ import annotations

from typing import Any

__all__ = ["main", "run"]


def run(*args: Any, **kwargs: Any) -> Any:
    """Load the orchestration layer only when the package entry point is used."""
    from conjecturer.pipeline.runner import run as run_pipeline

    return run_pipeline(*args, **kwargs)


def main(*args: Any, **kwargs: Any) -> Any:
    """Load the CLI only when explicitly invoked."""
    from conjecturer.pipeline.runner import main as run_cli

    return run_cli(*args, **kwargs)
