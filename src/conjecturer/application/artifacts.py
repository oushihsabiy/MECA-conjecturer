"""Typed ownership boundary for mutable runtime artifacts."""

from __future__ import annotations

import pathlib
from collections.abc import Callable, Iterator, MutableMapping
from dataclasses import dataclass
from typing import Any

ArtifactRecord = dict[str, Any]
ArtifactSet = dict[str, list[ArtifactRecord]]
CheckpointWriter = Callable[..., None]


@dataclass(slots=True)
class ArtifactStore(MutableMapping[str, list[ArtifactRecord]]):
    """Own artifact collections and route durable checkpoint commits."""

    records: ArtifactSet
    paths: dict[str, pathlib.Path]
    checkpoint_writer: CheckpointWriter

    def __getitem__(self, key: str) -> list[ArtifactRecord]:
        return self.records[key]

    def __setitem__(self, key: str, value: list[ArtifactRecord]) -> None:
        self.records[key] = value

    def __delitem__(self, key: str) -> None:
        del self.records[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self.records)

    def __len__(self) -> int:
        return len(self.records)

    def checkpoint(self, *, include_fixtures: bool = False) -> None:
        """Commit the current artifact state through the configured writer."""
        self.checkpoint_writer(
            self.paths,
            self.records,
            include_fixtures=include_fixtures,
        )

    def find(self, kind: str, record_id: str) -> ArtifactRecord | None:
        """Return the first record with a matching stable ID."""
        return next(
            (
                record
                for record in self.records.get(kind, [])
                if str(record.get("id", "")) == record_id
            ),
            None,
        )
