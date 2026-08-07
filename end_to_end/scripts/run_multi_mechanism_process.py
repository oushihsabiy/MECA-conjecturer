#!/usr/bin/env python3
"""CLI for the joint frontier-mechanism research process."""

from __future__ import annotations

import pathlib
import sys

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from conjecturer.pipeline.runner import main  # noqa: E402


if __name__ == "__main__":
    main()
