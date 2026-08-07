"""Terminal progress helpers for long-running conjecture pipelines."""

from __future__ import annotations

import datetime


def log(message: str, *, stage: str = "pipeline") -> None:
    """Print one timestamped progress line immediately."""
    timestamp = datetime.datetime.now().strftime("%H:%M:%S")
    print(f"[{timestamp}] [{stage}] {message}", flush=True)
