"""Runtime agents for discovery, bundling, and theoremization."""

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
from conjecturer.pipeline.contracts import (
    frontier_items_from_target_contract,
    normalize_bundle,
    normalize_frontier_item,
    normalize_mechanism,
    normalize_semi_open_problem,
    normalize_target_capability_contract,
    support_request_capability_id,
)
from conjecturer.pipeline.fixtures import (
    mock_refined_mechanism,
    mock_target_capability_payload,
)
from conjecturer.pipeline.response_journal import (
    record_response,
    recorded_response,
)


class TargetCapabilityPlanner:
    name = "Target Capability Planner"

    def plan(
        self,
        seed: dict[str, Any],
        *,
        previous: dict[str, Any] | None,
        artifact_files: dict[str, Any],
        dry_run: bool,
        source_pack_file: str | pathlib.Path,
        memory_files: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if dry_run:
            mock = mock_refined_mechanism(seed)
            proof_object = str(
                mock.get("mechanism", {}).get("proof_object", "primary proof object")
            )
            revision = int((previous or {}).get("revision", 0) or 0) + 1
            raw = mock_target_capability_payload(
                seed,
                proof_object=proof_object,
                revision=revision,
            )
            return _stamp(
                normalize_target_capability_contract(raw, seed=seed, previous=previous),
                self.name,
            )
        prompt_file = "target_capability_plan.md"
        result = call_llm(
            _load_prompt(prompt_file),
            {
                "stage": "target_capability_contract",
                "raw_seed_id": str(seed.get("id", "")),
                "previous_target_capability_contract_id": str((previous or {}).get("id", "")),
                **_reference_payload(
                    prompt_file,
                    source_pack_file=source_pack_file,
                    artifact_files=artifact_files,
                    memory_files=memory_files,
                ),
            },
            system_prompt="You are Target Capability Planner. Return valid JSON only.",
            role_key="target_capability_plan",
        )
        return _stamp(
            normalize_target_capability_contract(result, seed=seed, previous=previous),
            self.name,
        )

    def repair(
        self,
        contract: dict[str, Any],
        seed: dict[str, Any],
        *,
        artifact_files: dict[str, Any],
        dry_run: bool,
        source_pack_file: str | pathlib.Path,
        memory_files: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if dry_run:
            proof_object = str(
                (
                    contract.get("required_nonroutine_capabilities", [{}])[0]
                    if contract.get("required_nonroutine_capabilities")
                    else {}
                ).get("statement", "primary proof object")
            )
            raw = mock_target_capability_payload(
                seed,
                proof_object=proof_object,
                revision=int(contract.get("revision", 0) or 0) + 1,
            )
            return _stamp(
                normalize_target_capability_contract(raw, seed=seed, previous=contract),
                self.name,
            )
        prompt_file = "target_capability_repair.md"
        result = call_llm(
            _load_prompt(prompt_file),
            {
                "stage": "target_capability_contract",
                "raw_seed_id": str(seed.get("id", "")),
                "target_capability_contract_id": str(contract.get("id", "")),
                **_reference_payload(
                    prompt_file,
                    source_pack_file=source_pack_file,
                    artifact_files=artifact_files,
                    memory_files=memory_files,
                ),
            },
            system_prompt="You are Target Capability Contract Repair Agent. Return valid JSON only.",
            role_key="target_capability_repair",
        )
        return _stamp(
            normalize_target_capability_contract(result, seed=seed, previous=contract),
            self.name,
        )


class FrontierArchitect:
    name = "Frontier Architect"

    def plan(
        self,
        seed: dict[str, Any],
        target_capability_contract: dict[str, Any],
        *,
        previous_items: list[dict[str, Any]],
        limit: int,
        artifact_files: dict[str, Any],
        dry_run: bool,
        source_pack_file: str | pathlib.Path,
        memory_files: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if dry_run:
            items = frontier_items_from_target_contract(
                seed,
                target_capability_contract,
                limit=limit,
            )
            return {
                "frontier_items": items,
                "selected_frontier_id": str((items[0] if items else {}).get("id", "")),
                "architect_audit": {
                    "primitive_registry": "valid",
                    "partition": "bounded",
                    "priority_rationale": "Deterministic dry-run obligation order.",
                },
            }
        prompt_file = "frontier_architect.md"
        result = call_llm(
            _load_prompt(prompt_file),
            {
                "stage": "research_frontier_item",
                "raw_seed_id": str(seed.get("id", "")),
                "target_capability_contract_id": str(
                    target_capability_contract.get("id", "")
                ),
                "frontier_item_limit": max(0, int(limit)),
                **_reference_payload(
                    prompt_file,
                    source_pack_file=source_pack_file,
                    artifact_files=artifact_files,
                    memory_files=memory_files,
                ),
            },
            system_prompt="You are Frontier Architect. Return valid JSON only.",
            role_key="frontier_architect",
        )
        previous_by_id = {
            str(item.get("id", "")): item
            for item in previous_items
            if isinstance(item, dict) and item.get("id")
        }
        items = [
            normalize_frontier_item(
                item,
                seed=seed,
                target_capability_contract=target_capability_contract,
                previous=previous_by_id.get(str(item.get("id", ""))),
            )
            for item in result.get("frontier_items", [])[: max(0, int(limit))]
            if isinstance(item, dict)
        ]
        selected = str(result.get("selected_frontier_id", ""))
        for item in items:
            metadata = (
                dict(item.get("metadata", {}))
                if isinstance(item.get("metadata"), dict)
                else {}
            )
            metadata["frontier_architect_selected"] = str(item.get("id", "")) == selected
            metadata["frontier_architect_audit"] = (
                dict(result.get("architect_audit", {}))
                if isinstance(result.get("architect_audit"), dict)
                else {}
            )
            item["metadata"] = metadata
        return {
            "frontier_items": items,
            "selected_frontier_id": selected,
            "architect_audit": result.get("architect_audit", {}),
        }


class MechanismExplorer:
    name = "Mechanism Explorer"

    def generate_primary(
        self,
        seed: dict[str, Any],
        *,
        candidate_id: str | None = None,
        candidate_index: int = 1,
        target_capability_contract: dict[str, Any],
        frontier_item: dict[str, Any] | None = None,
        artifact_files: dict[str, Any],
        dry_run: bool,
        source_pack_file: str | pathlib.Path,
        memory_files: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        candidate_index = max(1, int(candidate_index or 1))
        if dry_run:
            raw = mock_refined_mechanism(seed)
            if candidate_id:
                raw["id"] = str(candidate_id)
            elif candidate_index > 1:
                fallback_id = f"mech-{seed.get('id', 'seed')}"
                raw["id"] = (
                    f"{raw.get('id', fallback_id)}"
                    f"::primary::{candidate_index}"
                )
            raw["interface"] = {
                "requires": [
                    {
                        "id": "raw_seed_primitives",
                        "statement": "the primitive assumptions declared by the raw seed",
                        "kind": "primitive",
                    }
                ],
                "provides": [
                    {
                        "id": "primary_core",
                        "statement": raw.get("mechanism", {}).get("proof_object", "primary proof object"),
                        "kind": "mechanism_output",
                    }
                ],
                "assumptions": [],
                "outputs": [raw.get("mechanism", {}).get("statement", "")],
            }
            raw["evidence_ledger"] = [
                {
                    "id": "E1",
                    "claim": "The dry-run primary mechanism is derived from the raw-seed fixture.",
                    "status": "conjectural",
                    "source_refs": [],
                    "basis": [str(seed.get("id", "")), "dry_run_fixture"],
                    "supports_fields": ["mechanism", "interface"],
                    "limits": "This validates pipeline contracts, not the mathematical claim.",
                }
            ]
            normalized = _stamp(
                normalize_mechanism(
                    raw,
                    seed,
                    role="primary",
                    target_capability_contract=target_capability_contract,
                    frontier_item=frontier_item,
                ),
                self.name,
            )
            normalized.setdefault("metadata", {})["primary_candidate_index"] = candidate_index
            return normalized
        prompt_file = "mechanism_primary_generate.md"
        result = call_llm(
            _load_prompt(prompt_file),
            {
                "stage": "mechanism",
                "role": "primary",
                "raw_seed_id": str(seed.get("id", "")),
                "primary_candidate_index": candidate_index,
                "primary_candidate_id": str(candidate_id or ""),
                "frontier_item_id": str((frontier_item or {}).get("id", "")),
                **_reference_payload(
                    prompt_file,
                    source_pack_file=source_pack_file,
                    artifact_files=artifact_files,
                    memory_files=memory_files,
                ),
            },
            system_prompt="You are Primary Mechanism Explorer. Return valid JSON only.",
            role_key="mechanism_primary_generate",
        )
        normalized = _stamp(
            normalize_mechanism(
                result,
                seed,
                role="primary",
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
            ),
            self.name,
        )
        if candidate_id:
            # Candidate identity is runner-owned so repeated model IDs cannot
            # overwrite an earlier independent candidate in the registry.
            normalized["id"] = str(candidate_id)
            interface = normalized.get("interface")
            if isinstance(interface, dict):
                for field in ("provides", "requires"):
                    for capability in interface.get(field, []):
                        if not isinstance(capability, dict):
                            continue
                        refs = [str(ref) for ref in capability.get("provenance_refs", [])]
                        old_prefix = f"mechanism:{result.get('id', '')}@revision:"
                        capability["provenance_refs"] = [
                            (
                                f"mechanism:{candidate_id}@revision:"
                                + ref.split(old_prefix, 1)[1]
                            )
                            if ref.startswith(old_prefix)
                            else ref
                            for ref in refs
                        ]
            # Re-normalize to recompute interface signatures, provenance, and
            # the semantic hash after taking ownership of the ID.
            normalized = _stamp(
                normalize_mechanism(
                    normalized,
                    seed,
                    role="primary",
                    target_capability_contract=target_capability_contract,
                    frontier_item=frontier_item,
                ),
                self.name,
            )
        normalized.setdefault("metadata", {})["primary_candidate_index"] = candidate_index
        return normalized

    def generate_support(
        self,
        seed: dict[str, Any],
        request: dict[str, Any],
        *,
        target_capability_contract: dict[str, Any],
        frontier_item: dict[str, Any] | None = None,
        artifact_files: dict[str, Any],
        dry_run: bool,
        source_pack_file: str | pathlib.Path,
        memory_files: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if dry_run:
            capability_id = support_request_capability_id(request)
            compatible = list(request.get("compatibility_with_mechanism_ids", []))
            raw = {
                **mock_refined_mechanism(seed),
                "id": f"mech-{seed.get('id', 'seed')}::support::{request.get('id', 'request')}",
                "parent_seed_id": str(seed.get("id", "")),
                "title": f"Support for {request.get('missing_capability', capability_id)}",
                "mechanism_type": "comparison_certificate",
                "mechanism": {
                    "statement": f"Supply the missing capability: {request.get('missing_capability', '')}",
                    "bottleneck": str(request.get("missing_capability", "")),
                    "proof_object": f"support certificate for {capability_id}",
                    "key_move": (
                        "Construct the requested support certificate from the declared inputs and connect it "
                        "to the accepted primary mechanism without changing the raw-seed target."
                    ),
                    "nonroutine_delta": "The certificate closes the named bundle interface rather than restating the primary move.",
                },
                "source_boundary": seed.get("source_boundary", {}),
                "handoff": {
                    "semi_open_seed": "Compose this support certificate with the accepted primary mechanism.",
                    "must_test": ["interface compatibility", "non-redundancy"],
                },
                "checks": {
                    "positive_cell": "the requested capability is produced from every declared input",
                    "obstruction_cell": "the support silently assumes the requested output",
                    "falsification_test": "Find declared inputs for which the support output fails.",
                    "scope_limits": ["Only the requested bundle gap is addressed."],
                },
                "interface": {
                    "requires": request.get("required_inputs", []),
                    "assumptions": [],
                    "provides": request.get("expected_outputs", []),
                    "outputs": [
                        str(item.get("statement", ""))
                        for item in request.get("expected_outputs", [])
                        if isinstance(item, dict) and str(item.get("statement", "")).strip()
                    ],
                },
                "compatibility": {"supports_mechanism_ids": compatible},
                "evidence_ledger": [
                    {
                        "id": "E1",
                        "claim": f"Dry-run support addresses request {request.get('id', '')}.",
                        "status": "conjectural",
                        "source_refs": [],
                        "basis": [str(request.get("id", "")), "dry_run_fixture"],
                        "supports_fields": ["mechanism", "interface"],
                        "limits": "This validates support routing only.",
                    }
                ],
            }
            return _stamp(
                normalize_mechanism(
                    raw,
                    seed,
                    role="support",
                    support_request=request,
                    target_capability_contract=target_capability_contract,
                    frontier_item=frontier_item,
                ),
                self.name,
            )
        prompt_file = "mechanism_support_generate.md"
        result = call_llm(
            _load_prompt(prompt_file),
            {
                "stage": "mechanism",
                "role": "support",
                "raw_seed_id": str(seed.get("id", "")),
                "support_request_id": str(request.get("id", "")),
                "frontier_item_id": str((frontier_item or {}).get("id", "")),
                **_reference_payload(
                    prompt_file,
                    source_pack_file=source_pack_file,
                    artifact_files=artifact_files,
                    memory_files=memory_files,
                ),
            },
            system_prompt="You are Supporting Mechanism Explorer. Return valid JSON only.",
            role_key="mechanism_support_generate",
        )
        return _stamp(
            normalize_mechanism(
                result,
                seed,
                role="support",
                support_request=request,
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
            ),
            self.name,
        )

    def repair(
        self,
        mechanism: dict[str, Any],
        seed: dict[str, Any],
        *,
        support_request: dict[str, Any] | None,
        target_capability_contract: dict[str, Any],
        frontier_item: dict[str, Any] | None = None,
        artifact_files: dict[str, Any],
        dry_run: bool,
        source_pack_file: str | pathlib.Path,
        memory_files: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        role = str(mechanism.get("role") or "primary")
        if dry_run:
            raw = copy.deepcopy(mechanism)
            body = dict(raw.get("mechanism", {}))
            body["key_move"] = (str(body.get("key_move", "")).rstrip() + " Verify every declared interface before composition.").strip()
            raw["mechanism"] = body
            raw["status"] = "candidate"
            return _stamp(
                normalize_mechanism(
                    raw,
                    seed,
                    role=role,
                    support_request=support_request,
                    previous=mechanism,
                    target_capability_contract=target_capability_contract,
                    frontier_item=frontier_item,
                ),
                self.name,
            )
        prompt_file = "mechanism_repair.md"
        result = call_llm(
            _load_prompt(prompt_file),
            {
                "stage": "mechanism",
                "role": role,
                "raw_seed_id": str(seed.get("id", "")),
                "mechanism_id": str(mechanism.get("id", "")),
                "support_request_id": str((support_request or {}).get("id", "")),
                "frontier_item_id": str((frontier_item or {}).get("id", "")),
                **_reference_payload(
                    prompt_file,
                    source_pack_file=source_pack_file,
                    artifact_files=artifact_files,
                    memory_files=memory_files,
                ),
            },
            system_prompt="You are Mechanism Repair Agent. Return valid JSON only.",
            role_key="mechanism_repair",
        )
        return _stamp(
            normalize_mechanism(
                result,
                seed,
                role=role,
                support_request=support_request,
                previous=mechanism,
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
            ),
            self.name,
        )


class MechanismCoveragePlanner:
    name = "Mechanism Coverage Planner"

    def plan(
        self,
        seed: dict[str, Any],
        primary: dict[str, Any],
        mechanisms: list[dict[str, Any]],
        *,
        target_capability_contract: dict[str, Any],
        frontier_item: dict[str, Any] | None = None,
        previous: dict[str, Any] | None,
        artifact_files: dict[str, Any],
        dry_run: bool,
        source_pack_file: str | pathlib.Path,
        memory_files: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if dry_run:
            support = [
                item
                for item in mechanisms
                if item.get("role") == "support" and item.get("status") == "accepted"
            ][:2]
            selected = [primary, *support]
            composition_order = _topological_mechanism_order(
                selected,
                target_capability_contract=target_capability_contract,
            )
            provided = [
                capability
                for item in selected
                for capability in item.get("interface", {}).get("provides", [])
                if isinstance(capability, dict)
            ]
            required = copy.deepcopy(
                (frontier_item or {}).get("local_target_capabilities")
                or target_capability_contract.get("required_nonroutine_capabilities", [])
                if target_capability_contract
                else provided
            )
            available_signatures = {
                str(item.get("signature_hash", ""))
                for item in (
                    target_capability_contract.get("primitive_capabilities", [])
                    if target_capability_contract
                    else []
                )
                if isinstance(item, dict) and item.get("signature_hash")
            }
            required_signatures = {
                str(item.get("signature_hash", ""))
                for item in required
                if isinstance(item, dict) and item.get("signature_hash")
            }
            for mechanism in composition_order:
                interface = (
                    mechanism.get("interface")
                    if isinstance(mechanism.get("interface"), dict)
                    else {}
                )
                for capability in interface.get("requires", []):
                    if not isinstance(capability, dict) or capability.get("kind") == "primitive":
                        continue
                    signature = str(capability.get("signature_hash", ""))
                    if signature and signature not in available_signatures and signature not in required_signatures:
                        required.append(copy.deepcopy(capability))
                        required_signatures.add(signature)
                available_signatures.update(
                    str(item.get("signature_hash", ""))
                    for item in interface.get("provides", [])
                    if isinstance(item, dict) and item.get("signature_hash")
                )
            provided_signatures = {
                str(item.get("signature_hash", "")) for item in provided
            }
            missing = [
                item
                for item in required
                if str(item.get("signature_hash", "")) not in provided_signatures
            ]
            support_gaps = [
                item for item in missing if item.get("kind") != "unresolved_core"
            ]
            planner_decision = (
                "insufficient_support"
                if support_gaps
                else "substantive_partial"
                if missing
                else "full_coverage"
            )
            raw = {
                "supporting_mechanism_ids": [str(item.get("id", "")) for item in support],
                "composition_steps": [
                    {
                        "mechanism_id": str(item.get("id", "")),
                        "composition_claim": (
                            "Apply the accepted mechanism at this interface and expose its declared output."
                        ),
                    }
                    for item in composition_order
                ],
                "coverage_assessment": {
                    "target_bottleneck": primary.get("mechanism", {}).get("bottleneck", ""),
                    "target_claim_shape": (
                        (frontier_item or {}).get("local_target_claim_shape")
                        or target_capability_contract.get("target_claim_shape", "")
                        if target_capability_contract
                        else (
                            primary.get("handoff", {}).get("semi_open_seed", "")
                            or primary.get("mechanism", {}).get("statement", "")
                        )
                    ),
                    "required_capabilities": required,
                    "routine_theoremization_obligations": [
                        "Instantiate the primitive inputs declared by the selected mechanisms.",
                        "Use the selected outputs only as support and keep every missing core explicit.",
                    ],
                    "sufficiency_rationale": (
                        "A required mechanism input is still unavailable."
                        if support_gaps
                        else (
                            "The selected mechanisms give substantive support while "
                            "the frozen core remains open."
                            if missing
                            else (
                                "Every required nonroutine capability is already provided; "
                                "the candidate is fully covered and must be hardened or quarantined."
                            )
                        )
                    ),
                    "planner_decision": planner_decision,
                },
                "compatibility_obligations": [
                    "Every consumed mechanism output must be produced by an earlier selected mechanism."
                ],
                "evidence_ledger": [
                    {
                        "id": "E1",
                        "claim": "Coverage is computed from the accepted mechanism interfaces.",
                        "status": "directly_derived",
                        "source_refs": [],
                        "basis": [str(item.get("id", "")) for item in selected],
                        "supports_fields": ["coverage_assessment", "composition_steps"],
                        "limits": "Coverage does not constitute a proof of the target.",
                    }
                ],
            }
            return _stamp(
                normalize_bundle(
                    raw,
                    seed=seed,
                    primary=primary,
                    mechanisms=mechanisms,
                    previous=previous,
                    target_capability_contract=target_capability_contract,
                    frontier_item=frontier_item,
                ),
                self.name,
            )
        prompt_file = "coverage_plan.md"
        result = call_llm(
            _load_prompt(prompt_file),
            {
                "stage": "mechanism_coverage",
                "raw_seed_id": str(seed.get("id", "")),
                "primary_mechanism_id": str(primary.get("id", "")),
                "previous_bundle_id": str((previous or {}).get("id", "")),
                "frontier_item_id": str((frontier_item or {}).get("id", "")),
                **_reference_payload(
                    prompt_file,
                    source_pack_file=source_pack_file,
                    artifact_files=artifact_files,
                    memory_files=memory_files,
                ),
            },
            system_prompt="You are Mechanism Coverage Planner. Return valid JSON only.",
            role_key="coverage_plan",
        )
        return _stamp(
            normalize_bundle(
                result,
                seed=seed,
                primary=primary,
                mechanisms=mechanisms,
                previous=previous,
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
            ),
            self.name,
        )

    def repair(
        self,
        bundle: dict[str, Any],
        seed: dict[str, Any],
        primary: dict[str, Any],
        mechanisms: list[dict[str, Any]],
        *,
        target_capability_contract: dict[str, Any],
        frontier_item: dict[str, Any] | None = None,
        artifact_files: dict[str, Any],
        dry_run: bool,
        source_pack_file: str | pathlib.Path,
        memory_files: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if dry_run:
            raw = copy.deepcopy(bundle)
            raw["compatibility_obligations"] = list(
                raw.get("compatibility_obligations", [])
            ) + [
                "the repaired composition must expose every consumed and produced capability"
            ]
            raw["status"] = "candidate"
            return _stamp(
                normalize_bundle(
                    raw,
                    seed=seed,
                    primary=primary,
                    mechanisms=mechanisms,
                    previous=bundle,
                    target_capability_contract=target_capability_contract,
                    frontier_item=frontier_item,
                ),
                self.name,
            )
        prompt_file = "coverage_repair.md"
        result = call_llm(
            _load_prompt(prompt_file),
            {
                "stage": "mechanism_coverage",
                "raw_seed_id": str(seed.get("id", "")),
                "bundle_id": str(bundle.get("id", "")),
                "frontier_item_id": str((frontier_item or {}).get("id", "")),
                **_reference_payload(
                    prompt_file,
                    source_pack_file=source_pack_file,
                    artifact_files=artifact_files,
                    memory_files=memory_files,
                ),
            },
            system_prompt="You are Mechanism Coverage Repair Agent. Return valid JSON only.",
            role_key="coverage_repair",
        )
        return _stamp(
            normalize_bundle(
                result,
                seed=seed,
                primary=primary,
                mechanisms=mechanisms,
                previous=bundle,
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
            ),
            self.name,
        )


class CoverageArchitect:
    name = "Coverage Architect"

    def plan(
        self,
        seed: dict[str, Any],
        primary: dict[str, Any],
        mechanisms: list[dict[str, Any]],
        *,
        target_capability_contract: dict[str, Any],
        frontier_item: dict[str, Any] | None,
        previous: dict[str, Any] | None,
        artifact_files: dict[str, Any],
        dry_run: bool,
        source_pack_file: str | pathlib.Path,
        memory_files: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if dry_run:
            bundle = MechanismCoveragePlanner().plan(
                seed,
                primary,
                mechanisms,
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
                previous=previous,
                artifact_files=artifact_files,
                dry_run=True,
                source_pack_file=source_pack_file,
                memory_files=memory_files,
            )
            decision = str(
                (bundle.get("coverage_assessment") or {}).get(
                    "planner_decision", "coverage_failed"
                )
            )
            return {
                "bundle": bundle,
                "architect_result": {
                    "decision": decision,
                    "decision_reason": str(
                        (bundle.get("coverage_assessment") or {}).get(
                            "sufficiency_rationale", ""
                        )
                    ),
                    "strongest_objection": "",
                    "frontier_splits": [],
                },
            }

        prompt_file = "coverage_architect.md"
        result = call_llm(
            _load_prompt(prompt_file),
            {
                "stage": "mechanism_coverage",
                "raw_seed_id": str(seed.get("id", "")),
                "primary_mechanism_id": str(primary.get("id", "")),
                "previous_bundle_id": str((previous or {}).get("id", "")),
                "frontier_item_id": str((frontier_item or {}).get("id", "")),
                **_reference_payload(
                    prompt_file,
                    source_pack_file=source_pack_file,
                    artifact_files=artifact_files,
                    memory_files=memory_files,
                ),
            },
            system_prompt="You are Coverage Architect. Return valid JSON only.",
            role_key="coverage_architect",
        )
        coverage = (
            dict(result.get("coverage_assessment", {}))
            if isinstance(result.get("coverage_assessment"), dict)
            else {}
        )
        coverage["planner_decision"] = str(result.get("decision", ""))
        raw_bundle = {**result, "coverage_assessment": coverage}
        bundle = _stamp(
            normalize_bundle(
                raw_bundle,
                seed=seed,
                primary=primary,
                mechanisms=mechanisms,
                previous=previous,
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
            ),
            self.name,
        )
        return {"bundle": bundle, "architect_result": result}

class SemiOpenComposer:
    name = "Semi-Open Composer"

    def generate(
        self,
        seed: dict[str, Any],
        bundle: dict[str, Any],
        mechanisms: list[dict[str, Any]],
        *,
        target_capability_contract: dict[str, Any],
        frontier_item: dict[str, Any] | None = None,
        artifact_files: dict[str, Any],
        dry_run: bool,
        source_pack_file: str | pathlib.Path,
        memory_files: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if dry_run:
            return _stamp(
                normalize_semi_open_problem(
                    deterministic_semi_open_payload(
                        seed,
                        bundle,
                        mechanisms,
                        target_capability_contract=target_capability_contract,
                    ),
                    seed=seed,
                    bundle=bundle,
                    mechanisms=mechanisms,
                    artifact_files=artifact_files,
                    target_capability_contract=target_capability_contract,
                    frontier_item=frontier_item,
                ),
                self.name,
            )
        prompt_file = "semi_open_compose.md"
        result = call_llm(
            _load_prompt(prompt_file),
            {
                "stage": "semi_open_problem",
                "raw_seed_id": str(seed.get("id", "")),
                "mechanism_bundle_id": str(bundle.get("id", "")),
                "frontier_item_id": str((frontier_item or {}).get("id", "")),
                **_reference_payload(
                    prompt_file,
                    source_pack_file=source_pack_file,
                    artifact_files=artifact_files,
                    memory_files=memory_files,
                ),
            },
            system_prompt="You compose accepted mechanisms into a semi-open problem. Return valid JSON only.",
            role_key="semi_open_compose",
        )
        return _stamp(
            normalize_semi_open_problem(
                result,
                seed=seed,
                bundle=bundle,
                mechanisms=mechanisms,
                artifact_files=artifact_files,
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
            ),
            self.name,
        )

    def repair(
        self,
        record: dict[str, Any],
        seed: dict[str, Any],
        bundle: dict[str, Any],
        mechanisms: list[dict[str, Any]],
        *,
        target_capability_contract: dict[str, Any],
        frontier_item: dict[str, Any] | None = None,
        artifact_files: dict[str, Any],
        dry_run: bool,
        source_pack_file: str | pathlib.Path,
        memory_files: dict[str, Any] | None = None,
        response_file: str | pathlib.Path | None = None,
    ) -> dict[str, Any]:
        if dry_run:
            return _stamp(
                normalize_semi_open_problem(
                    record,
                    seed=seed,
                    bundle=bundle,
                    mechanisms=mechanisms,
                    artifact_files=artifact_files,
                    target_capability_contract=target_capability_contract,
                    frontier_item=frontier_item,
                    previous=record,
                ),
                self.name,
            )
        prompt_file = "semi_open_repair.md"
        result = recorded_response(response_file)
        if result is None:
            result = call_llm(
                _load_prompt(prompt_file),
                {
                    "stage": "semi_open_problem",
                    "raw_seed_id": str(seed.get("id", "")),
                    "mechanism_bundle_id": str(bundle.get("id", "")),
                    "semi_open_problem_id": str(record.get("id", "")),
                    "frontier_item_id": str((frontier_item or {}).get("id", "")),
                    **_reference_payload(
                        prompt_file,
                        source_pack_file=source_pack_file,
                        artifact_files=artifact_files,
                        memory_files=memory_files,
                    ),
                },
                system_prompt="You repair a semi-open mechanism composition. Return valid JSON only.",
                role_key="semi_open_repair",
            )
            record_response(response_file, result)
        return _stamp(
            normalize_semi_open_problem(
                result,
                seed=seed,
                bundle=bundle,
                mechanisms=mechanisms,
                artifact_files=artifact_files,
                target_capability_contract=target_capability_contract,
                frontier_item=frontier_item,
                previous=record,
            ),
            self.name,
        )


def deterministic_semi_open_payload(
    seed: dict[str, Any],
    bundle: dict[str, Any],
    mechanisms: list[dict[str, Any]],
    *,
    target_capability_contract: dict[str, Any] | None,
) -> dict[str, Any]:
    by_id = {str(item.get("id", "")): item for item in mechanisms}
    source_ids = [str(item) for item in bundle.get("source_mechanism_ids", [])]
    selected = [by_id[item_id] for item_id in source_ids if item_id in by_id]
    coverage = bundle.get("coverage_assessment", {})
    assumptions: list[dict[str, Any]] = []
    scope_limits = []
    for mechanism in selected:
        interface = mechanism.get("interface", {})
        mechanism_ref = (
            f"mechanism:{mechanism.get('id', '')}@revision:"
            f"{int(mechanism.get('revision', 0) or 0)}"
        )
        assumptions.extend(
            {
                "id": f"assumption_{mechanism.get('id', 'mechanism')}_{index}",
                "statement": str(item),
                "provenance_refs": [mechanism_ref],
            }
            for index, item in enumerate(interface.get("assumptions", []), start=1)
            if str(item).strip()
        )
        assumptions.extend(
            {
                "id": str(item.get("id") or f"primitive_{index}"),
                "statement": str(item.get("statement", "")),
                "provenance_refs": list(item.get("provenance_refs", [])),
            }
            for index, item in enumerate(interface.get("requires", []), start=1)
            if isinstance(item, dict)
            and item.get("kind") == "primitive"
            and str(item.get("statement", "")).strip()
        )
        scope_limits.extend(
            str(item)
            for item in mechanism.get("checks", {}).get("scope_limits", [])
            if str(item).strip()
        )
    assumptions = list(
        {
            (item["statement"], tuple(item["provenance_refs"])): item
            for item in assumptions
        }.values()
    )
    scope_limits = list(dict.fromkeys(scope_limits))
    target_statement = str(coverage.get("target_claim_shape", ""))
    positive_id = f"{bundle.get('id', 'bundle')}::positive"
    bundle_ref = f"bundle:{bundle.get('id', '')}@revision:{int(bundle.get('revision', 0) or 0)}"
    target_ref = (
        f"target_capability_contract:{target_capability_contract.get('id', '')}@revision:"
        f"{int(target_capability_contract.get('revision', 0) or 0)}"
        if target_capability_contract
        else bundle_ref
    )
    formal_context = (
        target_capability_contract.get("formal_context", {})
        if isinstance(target_capability_contract, dict)
        else {}
    )
    definitions = [
        {
            "id": str(item.get("id") or f"formal_object_{index}"),
            "definition": str(
                item.get("definition") or item.get("statement") or ""
            ),
            "provenance_refs": list(item.get("provenance_refs") or [target_ref]),
        }
        for index, item in enumerate(formal_context.get("definitions", []), start=1)
        if isinstance(item, dict)
        and str(item.get("definition") or item.get("statement") or "").strip()
    ]
    if not definitions:
        definitions = [
            {
                "id": "formal_target_predicate",
                "definition": (
                    "The target predicate is the assertion stated verbatim in "
                    "positive_target."
                ),
                "provenance_refs": [target_ref],
            }
        ]
    return {
        "title": f"Prove or refute the composed target for {seed.get('title', seed.get('id', 'seed'))}",
        "problem_type": "prove_or_refute",
        "composition": {
            "steps": copy.deepcopy(bundle.get("composition_steps", [])),
            "entry_obligations": [
                {
                    "id": "entry_primitive_inputs",
                    "statement": "Verify that the stated assumptions instantiate every primitive mechanism input.",
                    "provenance_refs": [bundle_ref],
                }
            ],
            "projection_obligations": [
                {
                    "id": "projection_target",
                    "statement": "Derive the positive target from the final declared mechanism output.",
                    "provenance_refs": [target_ref, bundle_ref],
                }
            ],
            "compatibility_obligations": [
                {
                    "id": f"compatibility_{index}",
                    "statement": str(item),
                    "provenance_refs": [bundle_ref],
                }
                for index, item in enumerate(
                    bundle.get("compatibility_obligations", []), start=1
                )
            ],
        },
        "theoremization": {
            "defined_objects": definitions,
            "assumptions": assumptions,
            "target_question": (
                "Prove the positive target from the stated assumptions, or satisfy the explicit "
                "refutation target with a valid witness."
            ),
        },
        "positive_target": {
            "id": positive_id,
            "statement": target_statement,
            "provenance_refs": [target_ref],
            "verification_conditions": [
                {
                    "id": "positive_verification_1",
                    "statement": "Every composition, entry, compatibility, and projection obligation is discharged.",
                    "provenance_refs": [bundle_ref],
                }
            ],
        },
        "refutation_target": {
            "id": f"{bundle.get('id', 'bundle')}::refutation",
            "statement": (
                "Exhibit explicit data satisfying every stated assumption and every object definition "
                f"for which the asserted target fails: {target_statement}"
            ),
            "provenance_refs": [target_ref],
            "refutes_positive_target_id": positive_id,
            "witness_requirements": [
                {
                    "id": "refutation_witness_1",
                    "statement": "Give concrete values or mathematical objects for every quantified input.",
                    "provenance_refs": [target_ref],
                }
            ],
            "validation_conditions": [
                {
                    "id": "refutation_validation_1",
                    "statement": "Check all assumptions and show the positive target's verification conditions fail.",
                    "provenance_refs": [bundle_ref, target_ref],
                }
            ],
            "duality_explanation": (
                "A valid witness lies inside the positive target's stated domain while violating its assertion."
            ),
        },
        "scope_and_assumptions": {
            "scope_limits": scope_limits,
            "forbidden_shortcuts": [
                "Do not assume a mechanism output, certificate, or the positive target.",
                "Do not introduce a proof move that is absent from the frozen mechanism bundle.",
            ],
        },
        "evidence_ledger": [
            {
                "id": "E1",
                "claim": "The semi-open task composes exactly the frozen accepted mechanisms.",
                "status": "directly_derived",
                "source_refs": [],
                "basis": [str(bundle.get("id", "")), *source_ids],
                "supports_fields": [
                    "composition",
                    "theoremization",
                    "positive_target",
                    "refutation_target",
                ],
                "limits": "The resulting target remains unproved.",
            }
        ],
        "audit_trace": {
            "introduced_capabilities": [],
        },
    }


def _dry_run_semi_open(
    seed: dict[str, Any],
    bundle: dict[str, Any],
    mechanisms: list[dict[str, Any]],
    *,
    target_capability_contract: dict[str, Any] | None,
) -> dict[str, Any]:
    """Compatibility alias for older fixture callers."""
    return deterministic_semi_open_payload(
        seed,
        bundle,
        mechanisms,
        target_capability_contract=target_capability_contract,
    )


def _topological_mechanism_order(
    mechanisms: list[dict[str, Any]],
    *,
    target_capability_contract: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Return a stable dependency order while leaving external gaps visible."""
    remaining = list(mechanisms)
    ordered: list[dict[str, Any]] = []
    available = {
        str(item.get("signature_hash", ""))
        for item in (
            target_capability_contract.get("primitive_capabilities", [])
            if target_capability_contract
            else []
        )
        if isinstance(item, dict) and item.get("signature_hash")
    }
    selected_outputs = {
        str(item.get("signature_hash", ""))
        for mechanism in mechanisms
        for item in (
            mechanism.get("interface", {}).get("provides", [])
            if isinstance(mechanism.get("interface"), dict)
            else []
        )
        if isinstance(item, dict) and item.get("signature_hash")
    }
    while remaining:
        ready_index = next(
            (
                index
                for index, mechanism in enumerate(remaining)
                if all(
                    str(capability.get("signature_hash", "")) in available
                    or str(capability.get("signature_hash", "")) not in selected_outputs
                    for capability in (
                        mechanism.get("interface", {}).get("requires", [])
                        if isinstance(mechanism.get("interface"), dict)
                        else []
                    )
                    if isinstance(capability, dict)
                    and capability.get("kind") != "primitive"
                )
            ),
            None,
        )
        if ready_index is None:
            ordered.extend(remaining)
            break
        mechanism = remaining.pop(ready_index)
        ordered.append(mechanism)
        available.update(
            str(item.get("signature_hash", ""))
            for item in (
                mechanism.get("interface", {}).get("provides", [])
                if isinstance(mechanism.get("interface"), dict)
                else []
            )
            if isinstance(item, dict) and item.get("signature_hash")
        )
    return ordered


def _load_prompt(filename: str) -> str:
    return load_role_prompt(pathlib.Path(filename).stem)


def _reference_payload(
    prompt_file: str,
    *,
    source_pack_file: str | pathlib.Path,
    artifact_files: dict[str, Any],
    memory_files: dict[str, Any] | None,
) -> dict[str, Any]:
    role = pathlib.Path(prompt_file).stem
    normalized_memory = {
        str(key): _absolute(value)
        for key, value in (memory_files or {}).items()
        if value
    }
    return {
        "source_pack_file": _absolute(source_pack_file),
        "artifact_files": {str(key): _absolute(value) for key, value in artifact_files.items() if value},
        "skill_reference_files": skill_paths_for(role),
        "memory_files": normalized_memory,
        "memory_prompt_files": memory_prompt_paths() if normalized_memory else {},
    }


def _absolute(value: Any) -> str:
    return str(pathlib.Path(str(value)).resolve())


def _stamp(record: dict[str, Any], agent_name: str) -> dict[str, Any]:
    out = dict(record)
    metadata = dict(out.get("metadata", {})) if isinstance(out.get("metadata"), dict) else {}
    history = [str(item) for item in metadata.get("_agent_history", [])]
    history.append(agent_name)
    metadata["_agent_history"] = history
    metadata["last_agent"] = agent_name
    out["metadata"] = metadata
    return out
