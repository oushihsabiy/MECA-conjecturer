"""Derived typed index over pipeline artifacts and memory."""

from __future__ import annotations

import hashlib
import json
import pathlib
import re
from typing import Any

from conjecturer.infrastructure.io_utils import read_jsonl, write_jsonl

_ROLLBACK_SUFFIX_RE = re.compile(r"-rollback-r\d+$")
_ARTIFACT_CHANNELS = (
    ("raw_seeds", "raw_seed", "raw_seed_artifact"),
    ("repaired_raw", "raw_seed", "repaired_raw_seed_artifact"),
    (
        "target_capability_contracts",
        "target_capability_contract",
        "target_capability_contract_artifact",
    ),
    ("mechanisms", "mechanism", "mechanism_artifact"),
    (
        "mechanism_support_requests",
        "mechanism_support_request",
        "mechanism_support_request_artifact",
    ),
    ("mechanism_relations", "mechanism_relation", "mechanism_relation_artifact"),
    ("mechanism_bundles", "mechanism_bundle", "mechanism_bundle_artifact"),
    (
        "semi_open_problem_tasks",
        "semi_open_problem",
        "semi_open_problem_artifact",
    ),
)


def write_memory_index(paths: dict[str, pathlib.Path]) -> list[dict[str, Any]]:
    """Rebuild and persist the derived memory index."""
    records = build_memory_index(paths)
    if paths.get("memory_index") is not None:
        write_jsonl(paths["memory_index"], records)
    return records


def build_memory_index(paths: dict[str, pathlib.Path]) -> list[dict[str, Any]]:
    """Build index records without modifying source artifacts or memory."""
    root_by_record = _record_root_map(paths)
    index: list[dict[str, Any]] = []

    for path_key, stage, channel in _ARTIFACT_CHANNELS:
        path = paths.get(path_key)
        if path is None:
            continue
        for record in read_jsonl(path):
            record_id = str(record.get("id") or "")
            index.append(
                _index_record(
                    channel=channel,
                    stage=stage,
                    record_id=record_id,
                    root_seed_id=_root_for_record(record, stage, root_by_record),
                    title=str(record.get("title") or record.get("name") or ""),
                    summary=_artifact_summary(record, stage),
                    source_path=path,
                    payload=record,
                )
            )

    memory_path = paths.get("memory")
    if memory_path is not None:
        for record in read_jsonl(memory_path):
            record_id = str(record.get("source_record_id") or "")
            content = record.get("content")
            branch_id = (
                str(content.get("branch_id") or "")
                if isinstance(content, dict)
                else ""
            )
            index.append(
                _index_record(
                    channel=_memory_channel(record),
                    stage=str(record.get("stage") or ""),
                    branch_id=branch_id,
                    root_seed_id=_root_from_context(
                        record_id, branch_id, root_by_record
                    ),
                    record_id=record_id,
                    title=str(record.get("kind") or "run_memory"),
                    summary=str(record.get("reason") or "") or _short_text(content),
                    source_path=memory_path,
                    source_event_id=str(record.get("id") or ""),
                    created_at=str(record.get("created_at") or ""),
                    payload=record,
                )
            )

    decisions_path = paths.get("critic_decisions")
    if decisions_path is not None:
        for decision in read_jsonl(decisions_path):
            record_id = str(decision.get("record_id") or "")
            branch_id = str(decision.get("branch_id") or "")
            index.append(
                _index_record(
                    channel="critic_decision",
                    stage=str(decision.get("stage") or ""),
                    branch_id=branch_id,
                    root_seed_id=_root_from_context(
                        record_id, branch_id, root_by_record
                    ),
                    record_id=record_id,
                    title=f"critic {decision.get('decision', '')}".strip(),
                    summary=str(
                        decision.get("decision_reason")
                        or decision.get("strongest_objection")
                        or ""
                    ),
                    source_path=decisions_path,
                    source_event_id=str(decision.get("id") or record_id),
                    payload=decision,
                )
            )

    blackboard_dir = paths.get("branch_blackboard")
    if blackboard_dir is not None and blackboard_dir.exists():
        for path in sorted(blackboard_dir.glob("*.jsonl")):
            for event in read_jsonl(path):
                branch_id = str(event.get("branch_id") or "")
                record_id = str(event.get("record_id") or "")
                index.append(
                    _index_record(
                        channel=str(event.get("event_type") or "branch_event"),
                        stage=str(event.get("stage") or ""),
                        branch_id=branch_id,
                        root_seed_id=_root_from_context(
                            record_id, branch_id, root_by_record
                        ),
                        record_id=record_id,
                        title=(
                            f"{event.get('actor', '')} {event.get('event_type', '')}"
                        ).strip(),
                        summary=str(event.get("summary") or ""),
                        source_path=path,
                        source_event_id=str(event.get("id") or ""),
                        created_at=str(event.get("created_at") or ""),
                        payload=event,
                    )
                )

    index.sort(
        key=lambda item: (
            str(item.get("created_at") or ""),
            str(item.get("source_path") or ""),
            str(item.get("id") or ""),
        )
    )
    return index


def _record_root_map(paths: dict[str, pathlib.Path]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    raw_path = paths.get("raw_seeds")
    repaired_path = paths.get("repaired_raw")
    for path in (raw_path, repaired_path):
        if path is None:
            continue
        for record in read_jsonl(path):
            record_id = str(record.get("id") or "")
            if record_id:
                mapping[record_id] = _strip_revision(record_id)

    for path_key, stage, _channel in _ARTIFACT_CHANNELS[2:]:
        path = paths.get(path_key)
        if path is None:
            continue
        for record in read_jsonl(path):
            record_id = str(record.get("id") or "")
            root = _root_for_record(record, stage, mapping)
            if record_id and root:
                mapping[record_id] = root
    return mapping


def _root_for_record(
    record: dict[str, Any],
    stage: str,
    root_by_record: dict[str, str],
) -> str:
    record_id = str(record.get("id") or "")
    if stage == "raw_seed":
        return _strip_revision(record_id)

    metadata = record.get("rollback_metadata")
    if isinstance(metadata, dict) and metadata.get("root_raw_seed_id"):
        return _strip_revision(str(metadata["root_raw_seed_id"]))
    for key in ("raw_seed_id", "parent_seed_id"):
        value = str(record.get(key) or "")
        if value:
            return root_by_record.get(value, _strip_revision(value))
    raw_reference = record.get("raw_seed_reference")
    if isinstance(raw_reference, dict) and raw_reference.get("id"):
        value = str(raw_reference["id"])
        return root_by_record.get(value, _strip_revision(value))
    return root_by_record.get(record_id, _strip_revision(record_id))


def _root_from_context(
    record_id: str,
    branch_id: str,
    root_by_record: dict[str, str],
) -> str:
    if record_id in root_by_record:
        return root_by_record[record_id]
    prefix = "raw_seed__"
    if branch_id.startswith(prefix):
        return _strip_revision(branch_id[len(prefix) :])
    return _strip_revision(record_id)


def _artifact_summary(record: dict[str, Any], stage: str) -> str:
    if stage == "raw_seed":
        boundary = record.get("source_boundary")
        delta = boundary.get("minimal_delta") if isinstance(boundary, dict) else ""
        return str(record.get("raw_conjecture") or delta or record.get("title") or "")
    if stage == "target_capability_contract":
        target = record.get("target")
        return _short_text(target or record.get("required_capabilities") or "")
    if stage == "mechanism":
        mechanism = record.get("mechanism")
        if isinstance(mechanism, dict):
            return str(
                mechanism.get("key_move")
                or mechanism.get("proof_object")
                or mechanism.get("statement")
                or ""
            )
    if stage == "mechanism_support_request":
        return str(
            record.get("request")
            or record.get("required_capability")
            or record.get("reason")
            or ""
        )
    if stage == "mechanism_relation":
        return _short_text(record.get("relation") or record)
    if stage == "mechanism_bundle":
        return _short_text(
            record.get("composition")
            or record.get("reduction_dag")
            or record.get("target_reduction")
            or ""
        )
    if stage == "semi_open_problem":
        target = record.get("target")
        if isinstance(target, dict):
            return str(target.get("statement") or target.get("question") or "")
        return str(record.get("problem_type") or record.get("title") or "")
    return str(record.get("title") or "")


def _memory_channel(record: dict[str, Any]) -> str:
    return str(record.get("kind") or "run_memory")


def _index_record(
    *,
    channel: str,
    stage: str,
    source_path: pathlib.Path,
    record_id: str = "",
    title: str = "",
    summary: str = "",
    source_event_id: str = "",
    branch_id: str = "",
    root_seed_id: str = "",
    created_at: str = "",
    payload: Any | None = None,
) -> dict[str, Any]:
    fingerprint = json.dumps(
        {
            "channel": channel,
            "stage": stage,
            "record_id": record_id,
            "source_path": str(source_path),
            "source_event_id": source_event_id,
            "summary": summary,
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    search_text = " ".join(
        part
        for part in (
            channel,
            stage,
            record_id,
            title,
            summary,
            _short_text(payload),
        )
        if part
    )
    return {
        "id": f"memidx-{hashlib.sha256(fingerprint.encode('utf-8')).hexdigest()[:12]}",
        "channel": channel,
        "stage": stage,
        "branch_id": branch_id,
        "root_seed_id": root_seed_id,
        "record_id": record_id,
        "title": title,
        "summary": _short_text(summary, 700),
        "search_text": _short_text(search_text, 2200),
        "source_path": str(source_path),
        "source_event_id": source_event_id,
        "created_at": created_at,
    }


def _strip_revision(value: str) -> str:
    return _ROLLBACK_SUFFIX_RE.sub("", str(value or ""))


def _short_text(value: Any, limit: int = 900) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        text = value
    else:
        try:
            text = json.dumps(value, ensure_ascii=False, sort_keys=True)
        except (TypeError, ValueError):
            text = repr(value)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 3] + "..."
