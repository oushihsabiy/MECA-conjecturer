"""Canonical hashes shared by artifact contracts and persistence code."""

from __future__ import annotations

import copy
import hashlib
import json
from typing import Any

_SEMANTIC_HASH_IGNORED_KEYS = {
    "mechanism_revision_hash",
    "bundle_revision_hash",
    "target_capability_contract_revision_hash",
    "frontier_item_revision_hash",
    "frontier_result_hash",
    "semi_open_revision_hash",
    "revision",
    "status",
    "critic_decision",
    "last_agent",
    "metadata",
    # These operational labels are owned by the runner, not the mathematical
    # artifact represented by the semantic hash.
    "validation_mode",
    "acceptance_state",
}


def canonical_hash(value: Any) -> str:
    """Return a stable SHA-256 hash for an artifact's semantic content."""
    clean = _without_hash_noise(value)
    encoded = json.dumps(clean, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def canonical_runtime_hash(value: Any) -> str:
    """Hash an exact JSON runtime record without semantic-field elision."""
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def artifact_trust_hash(record: Any) -> str:
    """Hash an exact artifact while excluding its circular receipt pointer."""
    if not isinstance(record, dict):
        return ""
    candidate = copy.deepcopy(record)
    metadata = candidate.get("metadata")
    if isinstance(metadata, dict):
        metadata.pop("trust_receipt_reference", None)
    return canonical_runtime_hash(candidate)


def prover_probe_input_revision_hash(record: Any) -> str:
    """Hash the exact pre-receipt projection presented to a prover probe."""
    if not isinstance(record, dict):
        return ""
    candidate = copy.deepcopy(record)
    candidate.pop("prover_probe", None)
    candidate.pop("semi_open_revision_hash", None)
    candidate.pop("status", None)
    candidate.pop("metadata", None)
    return canonical_runtime_hash(candidate)


def _without_hash_noise(value: Any) -> Any:
    """Remove mutable bookkeeping from the artifact root only."""
    if isinstance(value, dict):
        return {
            str(key): copy.deepcopy(item)
            for key, item in value.items()
            if key not in _SEMANTIC_HASH_IGNORED_KEYS
        }
    return copy.deepcopy(value)


__all__ = [
    "artifact_trust_hash",
    "canonical_hash",
    "canonical_runtime_hash",
    "prover_probe_input_revision_hash",
]
