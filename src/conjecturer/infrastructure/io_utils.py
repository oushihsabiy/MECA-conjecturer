"""Structured and durable file IO for pipeline artifacts."""

from __future__ import annotations

import json
import os
import pathlib
import tempfile
import threading
from typing import Any

_append_lock = threading.Lock()


def read_jsonl(path: str | pathlib.Path) -> list[dict[str, Any]]:
    artifact = pathlib.Path(path)
    if not artifact.exists():
        return []
    records: list[dict[str, Any]] = []
    lines = artifact.read_text(encoding="utf-8").splitlines(keepends=True)
    for index, raw_line in enumerate(lines):
        line = raw_line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            is_truncated_tail = (
                index == len(lines) - 1
                and not raw_line.endswith(("\n", "\r"))
            )
            if is_truncated_tail:
                break
            raise
        if not isinstance(record, dict):
            raise ValueError(f"JSONL record in {artifact} must be an object")
        records.append(record)
    return records


def write_jsonl(path: str | pathlib.Path, records: list[dict[str, Any]]) -> None:
    artifact = pathlib.Path(path)
    content = "".join(
        json.dumps(record, ensure_ascii=False) + "\n" for record in records
    )
    _atomic_write_text(artifact, content)


def repair_unterminated_jsonl_tail(path: str | pathlib.Path) -> bool:
    """Atomically keep the valid prefix of an interrupted JSONL append."""

    artifact = pathlib.Path(path)
    if not artifact.exists():
        return False
    with artifact.open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        size = handle.tell()
        if size == 0:
            return False
        handle.seek(-1, os.SEEK_END)
        if handle.read(1) in {b"\n", b"\r"}:
            return False
        handle.seek(0)
        body = handle.read()

    newline = max(body.rfind(b"\n"), body.rfind(b"\r"))
    prefix = body[: newline + 1]
    tail = body[newline + 1 :]
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(prefix.decode("utf-8").splitlines(), 1):
        if not line.strip():
            continue
        record = json.loads(line)
        if not isinstance(record, dict):
            raise ValueError(
                f"JSONL record in {artifact} at line {line_number} must be an object"
            )
        records.append(record)

    try:
        tail_text = tail.decode("utf-8").strip()
        tail_record = json.loads(tail_text) if tail_text else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        tail_record = None
    if tail_record is not None:
        if not isinstance(tail_record, dict):
            raise ValueError(f"JSONL tail in {artifact} must be an object")
        records.append(tail_record)
    write_jsonl(artifact, records)
    return True


def append_jsonl(path: str | pathlib.Path, record: dict[str, Any]) -> None:
    """Append one complete JSONL record with a single append-mode write."""
    artifact = pathlib.Path(path)
    artifact.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8")
    with _append_lock:
        repair_unterminated_jsonl_tail(artifact)
        descriptor = os.open(
            artifact,
            os.O_APPEND | os.O_CREAT | os.O_WRONLY,
            0o644,
        )
        try:
            written = 0
            while written < len(payload):
                count = os.write(descriptor, payload[written:])
                if count <= 0:
                    raise OSError(f"could not append JSONL record to {artifact}")
                written += count
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def read_json_file(path: str | pathlib.Path) -> Any:
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


def write_json_file(path: str | pathlib.Path, data: Any) -> None:
    artifact = pathlib.Path(path)
    _atomic_write_text(
        artifact,
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
    )


def _atomic_write_text(path: pathlib.Path, content: str) -> None:
    """Durably replace one file without exposing a partially written checkpoint."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    temporary_path = pathlib.Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
        _fsync_directory(path.parent)
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise


def _fsync_directory(path: pathlib.Path) -> None:
    try:
        descriptor = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        pass
    finally:
        os.close(descriptor)
