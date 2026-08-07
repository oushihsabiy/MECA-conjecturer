"""Concurrent token-usage audit logging for model calls."""

from __future__ import annotations

import json
import os
import pathlib
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

TOKEN_USAGE_FILE_ENV = "CONJECTURER_TOKEN_USAGE_FILE"
TOKEN_USAGE_STAGE_ENV = "CONJECTURER_TOKEN_USAGE_STAGE"
_write_lock = threading.Lock()
_TOKEN_FIELDS = (
    "input_tokens",
    "cached_input_tokens",
    "output_tokens",
    "reasoning_output_tokens",
    "total_tokens",
)


def record_token_usage(
    record: dict[str, Any],
    *,
    path: str | pathlib.Path | None = None,
) -> None:
    """Append one private-data-free usage record when a sink is configured."""
    selected = path or os.environ.get(TOKEN_USAGE_FILE_ENV, "")
    if not str(selected).strip():
        return
    target = pathlib.Path(selected).expanduser().resolve()
    raw_usage = record.get("raw_usage")
    normalized = normalize_usage(raw_usage)
    rendered = {
        "schema_version": "token_usage/v1",
        "record_id": str(uuid.uuid4()),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "transport": str(record.get("transport", "")),
        "stage": str(
            record.get("stage")
            or os.environ.get(TOKEN_USAGE_STAGE_ENV, "")
            or "unspecified"
        ),
        "role": str(record.get("role", "")),
        "model": str(record.get("model", "")),
        "reasoning_effort": str(record.get("reasoning_effort", "")),
        "attempt": _optional_int(record.get("attempt")),
        "status": str(record.get("status", "")),
        "usage_available": bool(raw_usage),
        **normalized,
        "error_type": str(record.get("error_type", "")),
        "http_status": _optional_int(record.get("http_status")),
        "raw_usage": raw_usage if isinstance(raw_usage, dict) else None,
    }
    line = json.dumps(rendered, ensure_ascii=False, separators=(",", ":")) + "\n"
    target.parent.mkdir(parents=True, exist_ok=True)
    with _write_lock:
        with target.open("a", encoding="utf-8") as handle:
            _lock_file(handle)
            try:
                handle.write(line)
                handle.flush()
                os.fsync(handle.fileno())
            finally:
                _unlock_file(handle)


def normalize_usage(raw_usage: Any) -> dict[str, int | None]:
    """Normalize Responses, Chat Completions, and Codex usage shapes."""
    usage = raw_usage if isinstance(raw_usage, dict) else {}
    input_tokens = _first_int(usage, "input_tokens", "prompt_tokens")
    output_tokens = _first_int(usage, "output_tokens", "completion_tokens")
    total_tokens = _first_int(usage, "total_tokens")
    input_details = _first_dict(
        usage,
        "input_tokens_details",
        "prompt_tokens_details",
    )
    output_details = _first_dict(
        usage,
        "output_tokens_details",
        "completion_tokens_details",
    )
    cached_tokens = _first_int(
        usage,
        "cached_input_tokens",
        "cached_tokens",
    )
    if cached_tokens is None:
        cached_tokens = _first_int(input_details, "cached_tokens", "cached_input_tokens")
    reasoning_tokens = _first_int(
        usage,
        "reasoning_output_tokens",
        "reasoning_tokens",
    )
    if reasoning_tokens is None:
        reasoning_tokens = _first_int(
            output_details,
            "reasoning_tokens",
            "reasoning_output_tokens",
        )
    if total_tokens is None and input_tokens is not None and output_tokens is not None:
        total_tokens = input_tokens + output_tokens
    return {
        "input_tokens": input_tokens,
        "cached_input_tokens": cached_tokens,
        "output_tokens": output_tokens,
        "reasoning_output_tokens": reasoning_tokens,
        "total_tokens": total_tokens,
    }


def summarize_token_usage(
    usage_path: str | pathlib.Path,
    *,
    output_path: str | pathlib.Path | None = None,
) -> dict[str, Any]:
    """Aggregate known token counts while preserving missing-usage counts."""
    source = pathlib.Path(usage_path).expanduser().resolve()
    records = _read_records(source)
    summary: dict[str, Any] = {
        "schema_version": "token_usage_summary/v1",
        "usage_file": str(source),
        "record_count": len(records),
        "successful_record_count": sum(
            str(record.get("status", "")) == "succeeded" for record in records
        ),
        "failed_record_count": sum(
            str(record.get("status", "")) != "succeeded" for record in records
        ),
        "missing_usage_record_count": sum(
            not bool(record.get("usage_available")) for record in records
        ),
        "totals": _aggregate_records(records),
        "by_stage": _aggregate_group(records, "stage"),
        "by_transport": _aggregate_group(records, "transport"),
        "by_model": _aggregate_group(records, "model"),
    }
    if output_path is not None:
        target = pathlib.Path(output_path).expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return summary


def _read_records(path: pathlib.Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                records.append(value)
    return records


def _aggregate_group(
    records: list[dict[str, Any]],
    key: str,
) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        label = str(record.get(key, "") or "unspecified")
        groups.setdefault(label, []).append(record)
    return {
        label: {
            "record_count": len(group_records),
            "missing_usage_record_count": sum(
                not bool(record.get("usage_available"))
                for record in group_records
            ),
            **_aggregate_records(group_records),
        }
        for label, group_records in sorted(groups.items())
    }


def _aggregate_records(records: list[dict[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for field in _TOKEN_FIELDS:
        values = [
            int(record[field])
            for record in records
            if isinstance(record.get(field), int)
            and not isinstance(record.get(field), bool)
        ]
        result[field] = sum(values)
        result[f"{field}_known_records"] = len(values)
    return result


def _first_dict(value: dict[str, Any], *keys: str) -> dict[str, Any]:
    for key in keys:
        candidate = value.get(key)
        if isinstance(candidate, dict):
            return candidate
    return {}


def _first_int(value: dict[str, Any], *keys: str) -> int | None:
    for key in keys:
        parsed = _optional_int(value.get(key))
        if parsed is not None:
            return parsed
    return None


def _optional_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed >= 0 else None


def _lock_file(handle: Any) -> None:
    try:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
    except (ImportError, OSError):
        return


def _unlock_file(handle: Any) -> None:
    try:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except (ImportError, OSError):
        return
