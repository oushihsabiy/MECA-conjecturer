"""Conjecturer: lineage-checked semi-open mathematical research pipelines."""

from __future__ import annotations

from typing import Any

__version__ = "0.2.0"
__all__ = ["__version__", "main", "run"]


def run(*args: Any, **kwargs: Any) -> Any:
    """Run the production multi-mechanism pipeline."""
    from conjecturer.pipeline import run as run_pipeline

    return run_pipeline(*args, **kwargs)


def main(*args: Any, **kwargs: Any) -> Any:
    """Run the unified command-line interface."""
    from conjecturer.cli import main as run_cli

    return run_cli(*args, **kwargs)
