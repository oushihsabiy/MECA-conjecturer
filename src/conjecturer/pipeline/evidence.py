"""Normalize and validate evidence ledgers for raw-seed artifacts."""

from __future__ import annotations

from typing import Any

EvidenceItem = dict[str, Any]

EVIDENCE_STATUSES = frozenset(
    {
        "source_proven",
        "source_gap",
        "proof_pattern_inferred",
        "directly_derived",
        "conjectural",
        "literature_risk",
        "unsupported",
    }
)
_RAW_SEED_CENTRAL_FIELDS = ("raw_conjecture", "source_boundary")


def normalize_evidence_ledger(value: Any) -> list[EvidenceItem]:
    """Normalize ledger types without inventing evidence entries."""
    if not isinstance(value, list):
        return []

    ledger: list[EvidenceItem] = []
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            continue
        ledger.append(
            {
                "id": str(item.get("id") or f"E{index + 1}"),
                "claim": str(item.get("claim") or ""),
                "status": str(item.get("status") or "conjectural"),
                "source_refs": _string_list(item.get("source_refs")),
                "basis": _string_list(item.get("basis")),
                "supports_fields": _string_list(item.get("supports_fields")),
                "limits": str(item.get("limits") or ""),
            }
        )
    return ledger


def normalize_raw_seed_evidence(record: dict[str, Any]) -> dict[str, Any]:
    """Return a raw seed with a type-normalized, explicit evidence ledger."""
    out = dict(record)
    out["evidence_ledger"] = normalize_evidence_ledger(out.get("evidence_ledger"))
    return out


def validate_evidence(record: dict[str, Any], stage: str = "raw_seed") -> list[dict[str, str]]:
    """Return deterministic evidence failures for a raw seed."""
    if stage != "raw_seed":
        return [
            {
                "claim": "record",
                "problem": "unsupported_evidence_stage",
                "repair": "Use the artifact-specific current-schema validator.",
            }
        ]

    ledger = normalize_evidence_ledger(record.get("evidence_ledger"))
    if not ledger:
        return [
            {
                "claim": "record",
                "problem": "missing_evidence_ledger",
                "repair": "Add evidence_ledger entries for the raw conjecture and source boundary.",
            }
        ]

    failures: list[dict[str, str]] = []
    supported_fields = {
        field
        for item in ledger
        for field in _string_list(item.get("supports_fields"))
    }
    for field in _RAW_SEED_CENTRAL_FIELDS:
        if _has_value(record.get(field)) and field not in supported_fields:
            failures.append(
                {
                    "claim": field,
                    "problem": "unsupported_field",
                    "repair": (
                        "Add an evidence_ledger item whose supports_fields includes "
                        f"{field!r}."
                    ),
                }
            )

    for index, item in enumerate(ledger):
        claim = str(item.get("claim") or f"evidence_ledger[{index}]")
        status = str(item.get("status") or "")
        if status not in EVIDENCE_STATUSES:
            failures.append(
                {
                    "claim": claim,
                    "problem": "invalid_evidence_status",
                    "repair": f"Use one of: {', '.join(sorted(EVIDENCE_STATUSES))}.",
                }
            )
        if status == "source_proven" and not _string_list(item.get("source_refs")):
            failures.append(
                {
                    "claim": claim,
                    "problem": "missing_source_refs",
                    "repair": "A source_proven item must include source_refs.",
                }
            )
        if status == "directly_derived" and not _string_list(item.get("basis")):
            failures.append(
                {
                    "claim": claim,
                    "problem": "missing_basis",
                    "repair": "A directly_derived item must cite its derivation basis.",
                }
            )
        if status == "unsupported":
            failures.append(
                {
                    "claim": claim,
                    "problem": "explicitly_unsupported",
                    "repair": (
                        "Remove the claim, mark it conjectural with explicit limits, "
                        "or provide evidence."
                    ),
                }
            )
    return failures


def _string_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    if value not in (None, ""):
        return [str(value)]
    return []


def _has_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, set, dict)):
        return bool(value)
    return True
