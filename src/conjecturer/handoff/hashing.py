"""Stable identities for semantic handoff projections.

The source artifacts already carry revision hashes.  Handoff bundles and
visibility views additionally need a hash of the exact task content that is
presented to a prover.  These helpers deliberately exclude operational
metadata so that changing validation mode does not change the mathematical
identity of a task.
"""

from __future__ import annotations

import copy
from typing import Any

from conjecturer.pipeline.contracts import canonical_hash

_PROJECTION_METADATA_FIELDS = {
    "handoff_projection_hash",
    "canonical_projection_hash",
    "view_projection_hash",
    "final_projection_hash",
    "validation_mode",
    "acceptance_state",
}


def projection_payload(value: Any) -> Any:
    """Return a deep-copied value without projection/operational metadata."""
    if isinstance(value, dict):
        return {
            str(key): projection_payload(item)
            for key, item in value.items()
            if key not in _PROJECTION_METADATA_FIELDS
        }
    if isinstance(value, list):
        return [projection_payload(item) for item in value]
    return copy.deepcopy(value)


def projection_hash(value: Any) -> str:
    """Hash the semantic content of a canonical handoff or one view."""
    return canonical_hash(projection_payload(value))


__all__ = ["projection_hash", "projection_payload"]
