"""Raw-seed generation, replacement, repair, and normalization."""

from __future__ import annotations

import copy
import pathlib
from typing import Any

from conjecturer.infrastructure.llm import call_llm
from conjecturer.pipeline.assets import (
    load_role_prompt,
    memory_prompt_paths,
    skill_paths_for,
)
from conjecturer.pipeline.direct_sop import strip_evidence_provenance
from conjecturer.pipeline.fixtures import mock_raw_seeds, mock_replacement_seed


class RawSeedScout:
    """Generate and repair source-grounded raw research directions."""

    name = "Seed Scout"

    def generate(
        self,
        source_pack: dict[str, Any],
        *,
        num_seeds: int,
        memory_context: list[dict[str, Any]],
        dry_run: bool,
        memory_files: dict[str, Any] | None = None,
        source_pack_path: str | pathlib.Path | None = None,
    ) -> list[dict[str, Any]]:
        del source_pack, memory_context
        requested = max(0, int(num_seeds))
        if dry_run:
            return [
                _stamp_agent(normalize_seed(seed, index), self.name)
                for index, seed in enumerate(mock_raw_seeds()[:requested])
            ]
        return [
            self.generate_one(
                seed_index=index,
                source_pack={},
                dry_run=False,
                memory_files=memory_files,
                source_pack_path=source_pack_path,
            )
            for index in range(requested)
        ]

    def generate_one(
        self,
        *,
        seed_index: int,
        source_pack: dict[str, Any],
        dry_run: bool,
        memory_files: dict[str, Any] | None = None,
        source_pack_path: str | pathlib.Path | None = None,
        seed_slot: int | None = None,
        seed_plan_file: str | pathlib.Path | None = None,
    ) -> dict[str, Any]:
        """Generate one seed so the runner can checkpoint each candidate."""
        del source_pack
        if dry_run:
            candidates = mock_raw_seeds()
            raw = candidates[seed_index % len(candidates)] if candidates else {}
            normalized = normalize_seed(raw, seed_index)
            slot = max(1, int(seed_slot or seed_index + 1))
            if slot > len(candidates):
                normalized = _diversify_dry_seed(normalized, slot)
            metadata = dict(normalized.get("metadata", {}))
            metadata.update({"seed_slot": slot, "seed_slot_attempt": 1})
            normalized["metadata"] = metadata
            return _stamp_agent(normalized, self.name)

        role = "raw_seed_generate"
        result = call_llm(
            load_role_prompt(role),
            {
                "seed_index": seed_index + 1,
                "seed_slot": max(1, int(seed_slot or seed_index + 1)),
                "seed_generation_plan_file": (
                    _absolute_path(seed_plan_file) if seed_plan_file else ""
                ),
                **_reference_payload(
                    role,
                    source_pack_path=source_pack_path,
                    memory_files=memory_files,
                ),
            },
            system_prompt="You are Seed Scout. Return valid JSON only.",
            role_key=role,
        )
        seed = normalize_seed(_extract_single_raw_seed(result), seed_index)
        metadata = dict(seed.get("metadata", {}))
        metadata.update(
            {
                "seed_slot": max(1, int(seed_slot or seed_index + 1)),
                "seed_slot_attempt": 1,
            }
        )
        seed["metadata"] = metadata
        return _stamp_agent(seed, self.name)

    def generate_replacement(
        self,
        source_pack: dict[str, Any],
        *,
        memory_context: list[dict[str, Any]],
        dry_run: bool,
        attempt: int,
        memory_files: dict[str, Any] | None = None,
        source_pack_path: str | pathlib.Path | None = None,
        seed_slot: int | None = None,
        seed_slot_attempt: int | None = None,
        seed_plan_file: str | pathlib.Path | None = None,
    ) -> dict[str, Any]:
        del source_pack, memory_context
        if dry_run:
            normalized = normalize_seed(mock_replacement_seed(attempt), attempt)
            slot = max(1, int(seed_slot or attempt))
            if seed_slot is not None:
                normalized = _diversify_dry_seed(normalized, slot)
            metadata = dict(normalized.get("metadata", {}))
            if seed_slot is not None:
                metadata.update(
                    {
                        "seed_slot": slot,
                        "seed_slot_attempt": max(
                            2, int(seed_slot_attempt or attempt + 1)
                        ),
                    }
                )
            normalized["metadata"] = metadata
            return _stamp_agent(normalized, self.name)

        role = "raw_seed_replacement"
        result = call_llm(
            load_role_prompt(role),
            {
                "attempt": attempt,
                "seed_slot": max(1, int(seed_slot or attempt)),
                "seed_slot_attempt": max(2, int(seed_slot_attempt or attempt + 1)),
                "seed_generation_plan_file": (
                    _absolute_path(seed_plan_file) if seed_plan_file else ""
                ),
                **_reference_payload(
                    role,
                    source_pack_path=source_pack_path,
                    memory_files=memory_files,
                ),
            },
            system_prompt="You are Seed Scout. Return valid JSON only.",
            role_key=role,
        )
        seed = normalize_seed(_extract_single_raw_seed(result), attempt)
        metadata = dict(seed.get("metadata", {}))
        if seed_slot is not None:
            metadata.update(
                {
                    "seed_slot": max(1, int(seed_slot)),
                    "seed_slot_attempt": max(
                        2, int(seed_slot_attempt or attempt + 1)
                    ),
                }
            )
        seed["metadata"] = metadata
        return _stamp_agent(seed, self.name)

    def repair(
        self,
        seed: dict[str, Any],
        *,
        repair_contract: dict[str, Any] | list[str],
        source_pack: dict[str, Any],
        memory_context: list[dict[str, Any]],
        dry_run: bool,
        memory_files: dict[str, Any] | None = None,
        source_pack_path: str | pathlib.Path | None = None,
        record_file: str | pathlib.Path | None = None,
        repair_contract_file: str | pathlib.Path | None = None,
    ) -> dict[str, Any]:
        del source_pack, memory_context
        contract = normalize_repair_contract(repair_contract)
        if dry_run:
            repaired = copy.deepcopy(seed)
            boundary = (
                dict(repaired.get("source_boundary"))
                if isinstance(repaired.get("source_boundary"), dict)
                else {}
            )
            risks = _list_value(boundary.get("risks"))
            provisional_risk = (
                "Early novelty is provisional: the mechanism stage must check whether the "
                "local certificate collapses to the closest existing result."
            )
            if provisional_risk not in risks:
                risks.append(provisional_risk)
            boundary["risks"] = risks
            boundary["minimal_delta"] = (
                str(boundary.get("minimal_delta") or "").rstrip()
                + " The operational delta is the local adaptive boundary question checked "
                "along the trajectory."
            ).strip()
            repaired["source_boundary"] = boundary
            normalized = normalize_seed(repaired, 0)
            return _mark_repaired(
                _stamp_agent(normalized, self.name),
                contract,
            )

        if record_file is None or repair_contract_file is None:
            raise ValueError(
                "live raw-seed repair requires record_file and repair_contract_file"
            )

        role = "raw_seed_repair"
        result = call_llm(
            load_role_prompt(role),
            {
                "stage": "raw_seed",
                "record_id": str(seed.get("id") or ""),
                "artifact_files": {
                    "raw_seeds": _absolute_path(record_file),
                    "repair_contract": _absolute_path(repair_contract_file),
                },
                **_reference_payload(
                    role,
                    source_pack_path=source_pack_path,
                    memory_files=memory_files,
                ),
            },
            system_prompt=f"You are {self.name}. Return valid JSON only.",
            role_key=role,
        )
        normalized = normalize_seed(_extract_single_raw_seed(result), 0)
        return _mark_repaired(
            _stamp_agent(normalized, self.name),
            contract,
        )


def normalize_seed(seed: Any, index: int) -> dict[str, Any]:
    """Normalize raw-seed container types without supplying mathematical claims."""
    raw = seed if isinstance(seed, dict) else {"raw_conjecture": str(seed or "")}
    out = dict(raw)
    out["id"] = str(out.get("id") or f"seed-{index + 1:03d}")
    out["title"] = str(out.get("title") or "")
    out["raw_conjecture"] = str(out.get("raw_conjecture") or "")

    boundary = (
        out.get("source_boundary")
        if isinstance(out.get("source_boundary"), dict)
        else {}
    )
    out["source_boundary"] = {
        "closest_results": _list_value(boundary.get("closest_results")),
        "minimal_delta": str(boundary.get("minimal_delta") or ""),
        "unsolved_reason": str(boundary.get("unsolved_reason") or ""),
        "risks": _list_value(boundary.get("risks")),
    }

    readiness = out.get("readiness") if isinstance(out.get("readiness"), dict) else {}
    claim_shape = (
        readiness.get("claim_shape")
        if isinstance(readiness.get("claim_shape"), dict)
        else {}
    )
    attack_surface = (
        readiness.get("attack_surface")
        if isinstance(readiness.get("attack_surface"), dict)
        else {}
    )
    out["readiness"] = {
        "route_type": str(readiness.get("route_type") or ""),
        "claim_shape": {
            "central_object": str(claim_shape.get("central_object") or ""),
            "controlled_quantity": str(claim_shape.get("controlled_quantity") or ""),
            "assumption_to_conclusion": str(
                claim_shape.get("assumption_to_conclusion") or ""
            ),
            "assumptions": [
                {
                    "id": str(
                        item.get("id") or f"assumption_{item_index}"
                    ).strip(),
                    "statement": str(item.get("statement") or "").strip(),
                }
                if isinstance(item, dict)
                else {
                    "id": f"assumption_{item_index}",
                    "statement": str(item).strip(),
                }
                for item_index, item in enumerate(
                    _list_value(claim_shape.get("assumptions")), start=1
                )
            ],
        },
        "attack_surface": {
            "bottleneck": str(attack_surface.get("bottleneck") or ""),
            "toy_case": str(attack_surface.get("toy_case") or ""),
            "failure_tests": _list_value(attack_surface.get("failure_tests")),
        },
    }
    return strip_evidence_provenance(out)


def normalize_repair_contract(value: dict[str, Any] | list[str]) -> dict[str, Any]:
    """Normalize the critic-owned raw-seed repair contract."""
    if not isinstance(value, dict):
        return {
            "repair_instructions": _string_list(value),
            "blocking_dimensions": [],
            "blocking_findings": [],
            "dimension_reviews": [],
            "evidence_failures": [],
            "strongest_objection": "",
        }
    return {
        "repair_instructions": _string_list(value.get("repair_instructions")),
        "blocking_dimensions": _string_list(value.get("blocking_dimensions")),
        "blocking_findings": _dict_list(value.get("blocking_findings")),
        "dimension_reviews": _dict_list(value.get("dimension_reviews")),
        "evidence_failures": _dict_list(value.get("evidence_failures")),
        "strongest_objection": str(value.get("strongest_objection") or ""),
    }


def _reference_payload(
    role: str,
    *,
    source_pack_path: str | pathlib.Path | None,
    memory_files: dict[str, Any] | None,
) -> dict[str, Any]:
    if source_pack_path is None:
        raise ValueError(f"live {role} requires source_pack_path")
    normalized_memory = {
        str(name): _absolute_path(path)
        for name, path in (memory_files or {}).items()
        if path not in (None, "")
    }
    return {
        "source_pack_file": _absolute_path(source_pack_path),
        "skill_reference_files": skill_paths_for(role),
        "memory_files": normalized_memory,
        "memory_prompt_files": memory_prompt_paths() if normalized_memory else {},
    }


def _extract_single_raw_seed(result: Any) -> Any:
    if not isinstance(result, dict):
        return result
    if isinstance(result.get("raw_seed"), dict):
        return result["raw_seed"]
    raw_seeds = result.get("raw_seeds")
    if isinstance(raw_seeds, list):
        return raw_seeds[0] if raw_seeds else {}
    if isinstance(raw_seeds, dict):
        return raw_seeds
    return result


def _diversify_dry_seed(seed: dict[str, Any], slot: int) -> dict[str, Any]:
    out = copy.deepcopy(seed)
    suffix = f" portfolio slot {slot}"
    out["id"] = f"{out.get('id', 'seed')}-slot-{slot}"
    out["title"] = f"{out.get('title', 'Dry seed')} - slot {slot}"
    out["raw_conjecture"] = f"{out.get('raw_conjecture', '')}{suffix}."
    readiness = (
        dict(out.get("readiness", {}))
        if isinstance(out.get("readiness"), dict)
        else {}
    )
    claim = (
        dict(readiness.get("claim_shape", {}))
        if isinstance(readiness.get("claim_shape"), dict)
        else {}
    )
    claim["central_object"] = f"{claim.get('central_object', 'object')} [{slot}]"
    claim["controlled_quantity"] = (
        f"{claim.get('controlled_quantity', 'quantity')} [{slot}]"
    )
    claim["assumption_to_conclusion"] = (
        f"{claim.get('assumption_to_conclusion', '')}{suffix}."
    )
    readiness["claim_shape"] = claim
    out["readiness"] = readiness
    source = (
        dict(out.get("source_boundary", {}))
        if isinstance(out.get("source_boundary"), dict)
        else {}
    )
    source["minimal_delta"] = f"{source.get('minimal_delta', '')}{suffix}."
    out["source_boundary"] = source
    return out


def _stamp_agent(record: dict[str, Any], agent_name: str) -> dict[str, Any]:
    out = dict(record)
    metadata = dict(out.get("metadata")) if isinstance(out.get("metadata"), dict) else {}
    metadata["last_agent"] = agent_name
    history = _string_list(metadata.get("_agent_history"))
    history.append(agent_name)
    metadata["_agent_history"] = history
    out["metadata"] = metadata
    return out


def _mark_repaired(
    record: dict[str, Any],
    contract: dict[str, Any],
) -> dict[str, Any]:
    out = dict(record)
    metadata = dict(out.get("metadata")) if isinstance(out.get("metadata"), dict) else {}
    stages = _string_list(metadata.get("_multi_agent_repaired_stages"))
    if "raw_seed" not in stages:
        stages.append("raw_seed")
    metadata["_multi_agent_repaired_stages"] = stages
    notes = list(metadata.get("multi_agent_repair_notes", []))
    notes.append(
        {
            "stage": "raw_seed",
            "instructions": contract["repair_instructions"],
            "repair_contract_summary": {
                "blocking_dimensions": contract["blocking_dimensions"],
                "strongest_objection": contract["strongest_objection"],
            },
            "blocking_findings": contract["blocking_findings"],
        }
    )
    metadata["multi_agent_repair_notes"] = notes
    out["metadata"] = metadata
    return out


def _absolute_path(value: str | pathlib.Path | Any) -> str:
    return str(pathlib.Path(value).expanduser().resolve())


def _list_value(value: Any) -> list[Any]:
    if isinstance(value, list):
        return list(value)
    if value in (None, ""):
        return []
    return [value]


def _string_list(value: Any) -> list[str]:
    return [str(item) for item in _list_value(value) if str(item).strip()]


def _dict_list(value: Any) -> list[dict[str, Any]]:
    return [dict(item) for item in _list_value(value) if isinstance(item, dict)]
