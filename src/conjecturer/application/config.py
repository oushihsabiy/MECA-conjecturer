"""Immutable, resolved configuration for one pipeline invocation."""

from __future__ import annotations

import argparse
import copy
import pathlib
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any


@dataclass(frozen=True, slots=True)
class RunConfig:
    """Stable application configuration built after CLI policy resolution."""

    source: pathlib.Path
    output_dir: pathlib.Path
    dry_run: bool
    resume: bool
    parallel: int
    num_seeds: int
    validation_mode: str
    pipeline_schema_version: str
    options: Mapping[str, Any]

    @classmethod
    def from_namespace(cls, args: argparse.Namespace) -> RunConfig:
        """Capture a fully resolved argparse namespace without retaining it."""
        values = copy.deepcopy(
            {
                name: value
                for name, value in vars(args).items()
                if name not in {"_pipeline_context", "_run_config"}
            }
        )
        source = pathlib.Path(str(values.get("source", ""))).expanduser().resolve()
        output_dir = pathlib.Path(str(values.get("output_dir", ""))).expanduser().resolve()
        return cls(
            source=source,
            output_dir=output_dir,
            dry_run=bool(values.get("dry_run", False)),
            resume=bool(values.get("resume", False)),
            parallel=max(1, int(values.get("parallel", 1) or 1)),
            num_seeds=max(1, int(values.get("num_seeds", 1) or 1)),
            validation_mode="dry_run" if values.get("dry_run") else "live",
            pipeline_schema_version=str(values.get("_pipeline_schema_version", "")),
            options=MappingProxyType(values),
        )

    def option(self, name: str, default: Any = None) -> Any:
        """Read a resolved option not promoted to a named field."""
        return self.options.get(name, default)
