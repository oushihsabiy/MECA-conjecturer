"""File-backed memory for the multi-mechanism pipeline."""

from __future__ import annotations

import hashlib
import json
import pathlib
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from conjecturer.infrastructure.io_utils import append_jsonl, read_jsonl, write_jsonl

_SLUG_RE = re.compile(r"[^A-Za-z0-9_.-]+")


def branch_id_for_seed(seed: dict[str, Any]) -> str:
    """Return a stable filesystem-safe branch ID for a raw seed."""
    raw_id = str(seed.get("id") or seed.get("title") or uuid.uuid4().hex[:10])
    return f"raw_seed__{slugify(raw_id)}"


def slugify(value: str, *, fallback: str = "item", max_len: int = 140) -> str:
    """Convert an artifact identifier into a bounded filesystem component."""
    text = _SLUG_RE.sub("_", str(value).strip()).strip("._-")
    return (text or fallback)[:max_len]


class RunMemory:
    """Append-only JSONL decision memory shared by current pipeline roles."""

    def __init__(
        self,
        path: str | pathlib.Path,
        *,
        enabled: bool = True,
        max_records: int = 200,
    ) -> None:
        self.path = pathlib.Path(path)
        self.enabled = bool(enabled)
        self.max_records = max(1, int(max_records))
        self._records = read_jsonl(self.path) if self.enabled else []

    def add(
        self,
        *,
        kind: str,
        stage: str,
        source_record_id: str,
        content: Any,
        reason: str = "",
    ) -> dict[str, Any] | None:
        if not self.enabled:
            return None
        content_id = (
            str(content.get("id", ""))
            if isinstance(content, dict)
            else ""
        )
        identity = {
            "kind": str(kind),
            "stage": str(stage),
            "source_record_id": str(source_record_id),
            "content_id": content_id,
            "content": content if not content_id else None,
        }
        record_id = "mem-" + hashlib.sha256(
            json.dumps(
                identity,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                default=str,
            ).encode("utf-8")
        ).hexdigest()[:16]
        previous = next(
            (item for item in self._records if item.get("id") == record_id),
            None,
        )
        record = {
            "id": record_id,
            "kind": str(kind),
            "stage": str(stage),
            "source_record_id": str(source_record_id),
            "content": content,
            "reason": str(reason),
            "created_at": (
                str(previous.get("created_at", ""))
                if previous is not None
                else datetime.now(timezone.utc).isoformat()
            ),
        }
        if previous is None:
            self._records.append(record)
        else:
            self._records = [
                record if item.get("id") == record_id else item
                for item in self._records
            ]
        write_jsonl(self.path, self._records)
        return record

    def reconcile_critic_decisions(
        self, decisions: list[dict[str, Any]]
    ) -> None:
        """Rebuild decision memory from checkpoint-authoritative records."""

        if not self.enabled:
            return
        created_at_by_decision_id = {
            str((record.get("content") or {}).get("id", "")): str(
                record.get("created_at", "")
            )
            for record in self._records
            if isinstance(record.get("content"), dict)
            and str((record.get("content") or {}).get("id", ""))
        }
        self._records = []
        for decision in decisions:
            if not isinstance(decision, dict):
                continue
            record = self.add(
                kind="critic_decision",
                stage=str(decision.get("stage", "")),
                source_record_id=str(decision.get("record_id", "")),
                content=decision,
                reason=str(decision.get("decision_reason", "")),
            )
            decision_id = str(decision.get("id", ""))
            created_at = created_at_by_decision_id.get(decision_id, "")
            if record is not None and created_at:
                record["created_at"] = created_at
                self._records = [
                    record if item.get("id") == record.get("id") else item
                    for item in self._records
                ]
        write_jsonl(self.path, self._records)

    def compact(self, *, stage: str | None = None) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        records = self._records[-self.max_records :]
        if stage:
            stage_records = [record for record in records if record.get("stage") == stage]
            records = stage_records[-self.max_records :] or records
        return [
            {
                "kind": record.get("kind", ""),
                "stage": record.get("stage", ""),
                "source_record_id": record.get("source_record_id", ""),
                "content": _compact_value(record.get("content"), 900),
                "reason": _compact_value(record.get("reason"), 300),
            }
            for record in records
        ]


class BranchBlackboard:
    """Append-only JSONL event trajectory for each raw-seed branch."""

    def __init__(self, root_dir: str | pathlib.Path, *, enabled: bool = True) -> None:
        self.root_dir = pathlib.Path(root_dir)
        self.enabled = bool(enabled)

    def path(self, branch_id: str) -> pathlib.Path:
        return self.root_dir / f"{slugify(branch_id)}.jsonl"

    def ensure(self, branch_id: str) -> pathlib.Path:
        path = self.path(branch_id)
        if self.enabled:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch(exist_ok=True)
        return path

    def add_event(
        self,
        branch_id: str,
        *,
        stage: str,
        actor: str,
        event_type: str,
        record_id: str = "",
        summary: str = "",
        payload_compact: Any | None = None,
        summary_prompt: str = "",
    ) -> dict[str, Any] | None:
        if not self.enabled:
            return None
        event = {
            "id": f"bb-{uuid.uuid4().hex[:10]}",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "branch_id": str(branch_id),
            "stage": str(stage),
            "actor": str(actor),
            "event_type": str(event_type),
            "record_id": str(record_id),
            "summary": _compact_value(summary, 600),
            "summary_prompt": str(summary_prompt),
            "payload_compact": _compact_value(payload_compact, 1800),
        }
        path = self.ensure(branch_id)
        append_jsonl(path, event)
        return event


def _compact_value(value: Any, limit: int) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        text = value
    else:
        try:
            text = json.dumps(value, ensure_ascii=False, sort_keys=True)
        except (TypeError, ValueError):
            text = repr(value)
    if len(text) <= limit:
        return value
    return text[: limit - 3] + "..."
