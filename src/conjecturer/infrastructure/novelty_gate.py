"""Deterministic novelty-delta gate for raw research seeds."""

from __future__ import annotations

import json
import re
from typing import Any

from conjecturer.infrastructure.source_pack import tokens

_REPACKAGING_PATTERNS = (
    "mostly a terminology",
    "mostly terminology",
    "repackaging",
    "re-package",
    "rename",
    "renaming",
    "same as",
    "already covered",
    "directly covered",
    "no clear novelty",
    "unclear novelty",
    "not clear",
)

_DIRECT_DUPLICATE_RELATIONS = {
    "duplicate",
    "directly_covers",
    "same_result",
    "same theorem",
    "repackaging",
    "renaming",
}


def gate_seed(
    seed: dict[str, Any],
    chunks: list[dict[str, Any]],
    overlap_threshold: float,
) -> dict[str, Any]:
    reasons: list[str] = []
    warnings: list[str] = []
    text = seed_text(seed)
    source_boundary = seed.get("source_boundary") if isinstance(seed.get("source_boundary"), dict) else {}
    delta = str(source_boundary.get("minimal_delta", "") or "")
    contrast = " ".join([
        delta,
        str(source_boundary.get("unsolved_reason", "") or ""),
        " ".join(map(str, source_boundary.get("risks", []) if isinstance(source_boundary.get("risks"), list) else [])),
    ]).lower()
    closest = source_boundary.get("closest_results", [])
    if not isinstance(closest, list):
        closest = []

    if not str(seed.get("raw_conjecture", "")).strip():
        reasons.append("missing_raw_conjecture")
    if not closest:
        reasons.append("missing_source_boundary_closest_results")
    if not has_clear_delta(delta):
        reasons.append("missing_clear_source_boundary_delta")
    if any(pattern in contrast for pattern in _REPACKAGING_PATTERNS):
        reasons.append("self_identified_repackaging_or_unclear_novelty")

    for item in closest:
        if not isinstance(item, dict):
            continue
        relation = str(item.get("relation", "") or "").strip().lower()
        if relation in _DIRECT_DUPLICATE_RELATIONS:
            reasons.append(f"closest_result_relation_{relation}")

    top_overlap = top_overlap_for_text(text, chunks)
    if top_overlap["score"] >= overlap_threshold:
        warnings.append(
            "high_local_overlap:"
            f"{top_overlap['score']:.2f}:{top_overlap['path']}"
        )
        if not has_strong_delta(delta):
            reasons.append("high_local_overlap_without_strong_delta")

    status = "reject" if reasons else "pass"
    return {
        "seed_id": seed.get("id"),
        "status": status,
        "rejection_reasons": sorted(set(reasons)),
        "warnings": sorted(set(warnings)),
        "top_local_overlap": top_overlap,
    }


def seed_text(seed: dict[str, Any]) -> str:
    parts = [
        seed.get("title", ""),
        seed.get("raw_conjecture", ""),
    ]
    source_boundary = seed.get("source_boundary") if isinstance(seed.get("source_boundary"), dict) else {}
    parts.extend(
        [
            source_boundary.get("minimal_delta", ""),
            source_boundary.get("unsolved_reason", ""),
            json.dumps(source_boundary.get("closest_results", []), ensure_ascii=False),
            json.dumps(source_boundary.get("risks", []), ensure_ascii=False),
        ]
    )
    return " ".join(str(part) for part in parts)


def top_overlap_for_text(text: str, chunks: list[dict[str, Any]]) -> dict[str, Any]:
    query_tokens = set(tokens(text))
    if not query_tokens:
        return {"score": 0.0, "path": "", "excerpt": ""}
    best = {"score": 0.0, "path": "", "excerpt": ""}
    for chunk in chunks:
        chunk_tokens = chunk.get("tokens") or set()
        if not chunk_tokens:
            continue
        intersection = len(query_tokens & chunk_tokens)
        denominator = max(1, min(len(query_tokens), len(chunk_tokens)))
        score = intersection / denominator
        if score > best["score"]:
            best = {
                "score": round(score, 4),
                "path": chunk.get("path", ""),
                "excerpt": str(chunk.get("text", ""))[:500],
            }
    return best


def has_clear_delta(delta: str) -> bool:
    text = delta.strip().lower()
    if len(tokens(text)) < 10:
        return False
    if any(pattern in text for pattern in _REPACKAGING_PATTERNS):
        return False
    return bool(re.search(
        r"\b(unlike|whereas|not covered|not prove|new|adds|extends|weakens|"
        r"local|nonuniform|adaptive|boundary|stochastic|a priori|fixed|dual)\b",
        text,
    ))


def has_strong_delta(delta: str) -> bool:
    text = delta.strip().lower()
    if not has_clear_delta(text):
        return False
    return len(tokens(text)) >= 16
