"""Crash-safe JSON response journals for model-backed roles."""

from __future__ import annotations

import copy
import pathlib
from typing import Any

from conjecturer.infrastructure.io_utils import read_json_file, write_json_file


def recorded_response(
    response_file: str | pathlib.Path | None,
) -> dict[str, Any] | None:
    if response_file is None:
        return None
    path = pathlib.Path(response_file)
    if not path.is_file():
        return None
    try:
        value = read_json_file(path)
    except (OSError, TypeError, ValueError):
        return None
    if not isinstance(value, dict):
        return None
    return copy.deepcopy(value)


def record_response(
    response_file: str | pathlib.Path | None,
    response: Any,
) -> None:
    if response_file is None:
        return
    path = pathlib.Path(response_file)
    if path.is_file():
        try:
            existing = read_json_file(path)
        except (OSError, TypeError, ValueError):
            path.unlink(missing_ok=True)
        else:
            if existing == response:
                return
            raise RuntimeError(
                f"response journal conflict at {path}: existing raw response differs"
            )
    write_json_file(path, response)


def format_attempt_response_file(
    response_file: str | pathlib.Path | None,
    attempt: int,
) -> pathlib.Path | None:
    if response_file is None:
        return None
    path = pathlib.Path(response_file)
    if int(attempt) <= 1:
        return path
    return path.with_name(
        f"{path.stem}.format-{int(attempt):02d}{path.suffix or '.json'}"
    )
