"""Regression tests for strict semi-open v9 to prover-handoff v6 projection."""

from __future__ import annotations

import copy
import json
import pathlib

import pytest

_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
import conjecturer.handoff.final_handoff as final_handoff_module
from conjecturer.pipeline.agents import MechanismCoveragePlanner, SemiOpenComposer
from conjecturer.pipeline.critic import run_prover_probe
from conjecturer.pipeline.contracts import (
    PROMOTION_RECEIPT_SCHEMA_VERSION,
    SEMI_OPEN_SCHEMA_VERSION,
    artifact_trust_hash,
    canonical_hash,
    canonical_runtime_hash,
    frontier_items_from_target_contract,
    normalize_mechanism,
    normalize_target_capability_contract,
)
from conjecturer.pipeline.fixtures import (
    mock_refined_mechanism,
    mock_target_capability_payload,
)
from conjecturer.pipeline.joint_projection import JOINT_PROJECTION_VERSION
from conjecturer.handoff.cli import parse_args, run as run_distillation
from conjecturer.handoff.final_cli import parse_args as parse_final_args
from conjecturer.handoff.final_cli import run as run_final_distillation
from conjecturer.handoff.final_handoff import (
    FINAL_SCHEMA_VERSION,
    gate_final_handoff_pair,
    generate_final_handoff_pair,
)
from conjecturer.handoff.distiller import (
    distill_audit_record,
    gate_resolved_views,
    resolve_handoff_views,
    safe_dir_name,
)
from conjecturer.handoff.gates import (
    SCHEMA_VERSION,
    VIEW_SCHEMA_VERSION,
    gate_handoff,
    gate_handoff_view,
)
from conjecturer.handoff.renderers import render_handoff_latex, render_handoff_markdown


def _write_jsonl(path: pathlib.Path, records: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(record) + "\n" for record in records), encoding="utf-8"
    )


def _strict_task(tmp_path: pathlib.Path) -> dict:
    seed = {
        "id": "seed_test",
        "title": "Test seed",
        "raw_conjecture": "Determine whether the endpoint estimate holds.",
        "evidence_ledger": [
            {
                "id": "E1",
                "claim": "Fixture seed.",
                "status": "conjectural",
                "source_refs": [],
                "basis": ["fixture"],
                "supports_fields": ["raw_conjecture"],
                "limits": "Test fixture only.",
            }
        ],
    }
    raw_mechanism = {
        **mock_refined_mechanism(seed),
        "id": "mechanism_test",
        "parent_seed_id": seed["id"],
        "title": "Endpoint certificate",
        "mechanism_type": "proof_mechanism",
        "mechanism": {
            "statement": "A local certificate controls the endpoint term.",
            "bottleneck": "endpoint term",
            "proof_object": "local endpoint certificate",
            "key_move": "localize before the singular endpoint",
            "nonroutine_delta": "propagate the localized estimate through the final step",
        },
        "source_boundary": {
            "closest_results": [],
            "minimal_delta": "Fixture endpoint certificate not supplied by the primitive recurrence.",
            "risks": ["Test fixture only."],
        },
        "handoff": {
            "semi_open_seed": "Determine whether the certificate yields the endpoint estimate.",
            "must_test": ["the final two steps"],
        },
        "checks": {
            "positive_cell": "a two-step nonsingular tail",
            "obstruction_cell": "a singular final coefficient",
            "falsification_test": "evaluate the final two-step recurrence",
            "scope_limits": ["scalar recurrences only"],
        },
        "interface": {
            "requires": [
                {
                    "id": "raw_recurrence",
                    "statement": "the raw scalar recurrence",
                    "kind": "primitive",
                }
            ],
            "provides": [
                {
                    "id": "endpoint_certificate",
                    "statement": "an endpoint-safe comparison certificate",
                    "kind": "mechanism_output",
                }
            ],
            "assumptions": [],
            "outputs": ["endpoint-safe comparison certificate"],
        },
        "compatibility": {
            "supports_mechanism_ids": [],
            "alternative_to": [],
            "incompatible_with": [],
        },
        "evidence_ledger": [
            {
                "id": "E1",
                "claim": "Fixture mechanism.",
                "status": "conjectural",
                "source_refs": [],
                "basis": [seed["id"]],
                "supports_fields": ["mechanism", "interface"],
                "limits": "Test fixture only.",
            }
        ],
    }
    target_contract = normalize_target_capability_contract(
        mock_target_capability_payload(
            seed,
            proof_object="an endpoint-safe comparison certificate",
            primitive_capabilities=raw_mechanism["interface"]["requires"],
            required_capabilities=raw_mechanism["interface"]["provides"],
        ),
        seed=seed,
    )
    target_contract["status"] = "frozen"
    frontier_item = frontier_items_from_target_contract(seed, target_contract)[0]
    frontier_item["status"] = "frozen"
    mechanism = normalize_mechanism(
        raw_mechanism,
        seed,
        role="primary",
        target_capability_contract=target_contract,
        frontier_item=frontier_item,
    )
    mechanism["status"] = "accepted"
    bundle = MechanismCoveragePlanner().plan(
        seed,
        mechanism,
        [mechanism],
        target_capability_contract=target_contract,
        frontier_item=frontier_item,
        previous=None,
        artifact_files={},
        dry_run=True,
        source_pack_file=tmp_path / "source_pack.json",
    )
    bundle["status"] = "frozen"

    raw_file = (tmp_path / "raw_seeds.jsonl").resolve()
    mechanism_file = (tmp_path / "mechanisms.jsonl").resolve()
    target_contract_file = (tmp_path / "target_capability_contracts.jsonl").resolve()
    frontier_item_file = (tmp_path / "frontier_items.jsonl").resolve()
    bundle_file = (tmp_path / "mechanism_bundles.jsonl").resolve()
    source_pack_file = (tmp_path / "source_pack.json").resolve()
    _write_jsonl(raw_file, [seed])
    _write_jsonl(mechanism_file, [mechanism])
    _write_jsonl(target_contract_file, [target_contract])
    _write_jsonl(frontier_item_file, [frontier_item])
    _write_jsonl(bundle_file, [bundle])
    source_pack_file.write_text("{}\n", encoding="utf-8")

    task = SemiOpenComposer().generate(
        seed,
        bundle,
        [mechanism],
        artifact_files={
            "raw_seeds": raw_file,
            "mechanisms": mechanism_file,
            "mechanism_bundles": bundle_file,
            "target_capability_contracts": target_contract_file,
            "frontier_items": frontier_item_file,
        },
        dry_run=True,
        source_pack_file=source_pack_file,
        target_capability_contract=target_contract,
        frontier_item=frontier_item,
    )
    task["status"] = "accepted"
    task["validation_mode"] = "live"
    task["acceptance_state"] = "accepted"
    probe = run_prover_probe(
        task,
        dry_run=True,
        source_pack_file=source_pack_file,
        artifact_files={"semi_open_problem_tasks": tmp_path / "tasks.jsonl"},
    )
    probe["validation_mode"] = "live"
    for attempt in probe["attempts"]:
        attempt["validation_mode"] = "live"
    task["prover_probe"] = probe
    task["semi_open_revision_hash"] = canonical_hash(task)
    _write_sop_trust_receipt(tmp_path, task)
    return task


def _write_sop_trust_receipt(tmp_path: pathlib.Path, task: dict) -> None:
    revision_hash = str(task.get("semi_open_revision_hash", ""))
    decision = {
        "id": f"critic-decision::semi_open_problem::{task['id']}::{revision_hash}",
        "decision": "promote",
        "stage": "semi_open_problem",
        "record_id": str(task.get("id", "")),
        "input_revision_hash": revision_hash,
        "attempt": 1,
        "decision_reason": "Test fixture SOP contract passed.",
    }
    receipt = {
        "schema_version": PROMOTION_RECEIPT_SCHEMA_VERSION,
        "id": f"semi_open_problem:{task['id']}:{revision_hash}:1",
        "stage": "semi_open_problem",
        "record_id": str(task.get("id", "")),
        "record_revision_hash": revision_hash,
        "record_trust_hash": artifact_trust_hash(task),
        "decision_hash": canonical_hash(decision),
        "decision": "promote",
        "attempt": 1,
        "validation_mode": str(task.get("validation_mode", "")),
        "acceptance_state": str(task.get("acceptance_state", "")),
    }
    receipt["receipt_hash"] = canonical_runtime_hash(receipt)
    work_dir = tmp_path / "work"
    work_dir.mkdir(parents=True, exist_ok=True)
    for path, record in (
        (work_dir / "critic_decisions.jsonl", decision),
        (work_dir / "promotion_receipts.jsonl", receipt),
    ):
        existing = (
            [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            if path.exists()
            else []
        )
        _write_jsonl(
            path,
            [item for item in existing if item.get("id") != record["id"]]
            + [record],
        )


def _distill_persisted_task(
    tmp_path: pathlib.Path,
    *,
    filename: str = "semi_open_problem_tasks.jsonl",
) -> tuple[dict, dict, list[str], pathlib.Path]:
    task = _strict_task(tmp_path)
    source_file = (tmp_path / filename).resolve()
    _write_jsonl(source_file, [task])
    canonical, failures = distill_audit_record(
        task,
        source_file=str(source_file),
    )
    return task, canonical, failures, source_file


def _dry_run_task(tmp_path: pathlib.Path) -> dict:
    task = _strict_task(tmp_path)
    for filename in ("critic_decisions.jsonl", "promotion_receipts.jsonl"):
        (tmp_path / "work" / filename).unlink(missing_ok=True)
    task.pop("prover_probe", None)
    task["validation_mode"] = "dry_run"
    task["acceptance_state"] = "fixture"
    task["prover_probe"] = run_prover_probe(
        task,
        dry_run=True,
        source_pack_file=tmp_path / "source_pack.json",
        artifact_files={"semi_open_problem_tasks": tmp_path / "tasks.jsonl"},
    )
    task["semi_open_revision_hash"] = canonical_hash(task)
    _write_sop_trust_receipt(tmp_path, task)
    return task


def _final_presentation(prompt_file: str, payload: dict) -> dict:
    assert pathlib.Path(prompt_file).name == "final_handoff.md"
    assert pathlib.Path(payload["artifact_files"]["semi_open_problem_tasks"]).is_absolute()
    return {
        "title": "Endpoint certificate problem",
        "problem_markdown": "## Problem\n\nProve or refute the endpoint certificate.",
        "problem_latex": "\\paragraph{Problem.} Prove or refute the endpoint certificate.",
        "mechanism_hint": (
            "Localize before the endpoint, derive the comparison identity, and "
            "control the remaining singular term. The support boundary leaves "
            "the final uniform estimate."
        ),
        "mechanism_hint_latex": (
            "Localize before the endpoint, derive the comparison identity, and "
            "control the remaining singular term. The support boundary leaves "
            "the final uniform estimate."
        ),
    }


def _fidelity_pass(prompt_file: str, payload: dict) -> dict:
    assert pathlib.Path(prompt_file).is_absolute()
    candidate_path = pathlib.Path(
        payload["artifact_files"]["presentation_candidate"]
    )
    assert candidate_path.is_absolute()
    candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
    assert candidate["schema_version"] == "final_handoff_presentation_candidate/v3"
    assert candidate["mechanism_contract"]["ordered_mechanisms"]
    assert set(candidate["mechanism_hint"]) == {"markdown", "latex"}
    return {
        "decision": "pass",
        "checked_fields": [
            "definitions",
            "assumptions",
            "quantifiers",
            "scope",
            "target_question",
            "positive_target",
            "refutation_target",
            "mechanism_hint",
        ],
        "omissions": [],
        "alterations": [],
        "unsupported_additions": [],
        "mechanism_leakage": [],
        "strongest_objection": "No material mathematical divergence was found.",
    }


def test_distillation_resolves_three_isolated_views(tmp_path: pathlib.Path) -> None:
    _, canonical, failures, _ = _distill_persisted_task(tmp_path)
    views = resolve_handoff_views(canonical)

    assert failures == []
    assert canonical["schema_version"] == SCHEMA_VERSION == "prover_handoff_bundle/v6"
    assert gate_handoff(canonical) == []
    assert gate_resolved_views(views) == []
    assert {view["schema_version"] for view in views.values()} == {
        VIEW_SCHEMA_VERSION
    }
    assert "mechanism_interfaces" not in views["blind"]
    assert views["assisted"]["mechanism_interfaces"]
    assert "positive_target" not in views["refute"]
    assert "mechanism_references" not in views["refute"]
    assert canonical["canonical_projection_hash"]
    assert all(view["canonical_projection_hash"] == canonical["canonical_projection_hash"] for view in views.values())
    assert all(view["view_projection_hash"] for view in views.values())


def test_final_handoff_pair_shares_problem_core_and_isolates_hint(
    tmp_path: pathlib.Path,
) -> None:
    task = _strict_task(tmp_path)
    source_file = (tmp_path / "semi_open_problem_tasks.jsonl").resolve()
    _write_jsonl(source_file, [task])

    views, failures = generate_final_handoff_pair(
        task,
        source_file=str(source_file),
        generator=_final_presentation,
        fidelity_auditor=_fidelity_pass,
    )

    assert failures == []
    assert gate_final_handoff_pair(views) == []
    assert views["blind"]["schema_version"] == FINAL_SCHEMA_VERSION
    assert views["blind"]["problem_contract"] == views["assisted"]["problem_contract"]
    assert views["blind"]["problem_presentation"] == views["assisted"]["problem_presentation"]
    assert views["blind"]["problem_core_hash"] == views["assisted"]["problem_core_hash"]
    assert "mechanism_hint" not in views["blind"]
    assert "support boundary" in views["assisted"]["mechanism_hint"]
    assert "open_obligations" not in views["blind"]["problem_contract"]
    assert "provenance_refs" not in json.dumps(views, ensure_ascii=False)


def test_joint_handoff_uses_exact_ordered_derivation_records(
    tmp_path: pathlib.Path,
) -> None:
    task = _strict_task(tmp_path)
    mechanism_ref = task["mechanism_bundle_reference"][
        "mechanism_record_references"
    ][0]
    mechanism_file = pathlib.Path(mechanism_ref["record_file"])
    projected = json.loads(mechanism_file.read_text(encoding="utf-8").strip())
    projected_mechanism = projected["mechanism"]
    joint_file = (tmp_path / "joint_mechanisms.jsonl").resolve()
    derived_steps = [
        {
            "id": "derive_identity",
            "statement": "Derive the localized comparison identity.",
            "status": "established",
            "basis": "direct expansion",
        },
        {
            "id": "control_endpoint",
            "statement": "Control the final endpoint term uniformly.",
            "status": "conjectural",
            "basis": "positive toy cells only",
        },
    ]
    joint = {
        "id": "joint-endpoint-route",
        "depends_on_mechanism_ids": [],
        "proof_object": projected_mechanism["proof_object"],
        "key_move": projected_mechanism["key_move"],
        "first_nonroutine_step": projected_mechanism["nonroutine_delta"],
        "derived_steps": derived_steps,
        "support_boundary": {
            "supported_claim": "The localized comparison identity is established.",
            "excluded_core_ids": ["uniform_endpoint"],
            "noncoverage_statement": projected_mechanism["bottleneck"],
            "correctness_scope": "The declared scalar endpoint regime.",
        },
        "equations": ["C_{k+1}-C_k = B_k-R_k"],
        "interface": {
            "provides": [
                {
                    "id": "endpoint_certificate",
                    "statement": "an endpoint-safe comparison certificate",
                }
            ]
        },
    }
    joint["joint_mechanism_revision_hash"] = canonical_hash(joint)
    _write_jsonl(joint_file, [joint])
    projected["metadata"].update(
        {
            "compatibility_projection": JOINT_PROJECTION_VERSION,
            "joint_mechanism_reference": {
                "id": joint["id"],
                "revision_hash": joint["joint_mechanism_revision_hash"],
                "record_file": str(joint_file),
            },
            "joint_derivation_outline": copy.deepcopy(derived_steps),
        }
    )
    _write_jsonl(mechanism_file, [projected])
    task.setdefault("metadata", {})["compatibility_projection"] = (
        JOINT_PROJECTION_VERSION
    )
    _write_sop_trust_receipt(tmp_path, task)
    source_file = (tmp_path / "semi_open_problem_tasks.jsonl").resolve()
    _write_jsonl(source_file, [task])

    def writer(prompt_file: str, payload: dict) -> dict:
        assert payload["joint_mechanism_ids"] == [joint["id"]]
        assert payload["artifact_files"]["joint_mechanisms"] == [str(joint_file)]
        return _final_presentation(prompt_file, payload)

    def audit(prompt_file: str, payload: dict) -> dict:
        candidate_path = pathlib.Path(
            payload["artifact_files"]["presentation_candidate"]
        )
        candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
        mechanism = candidate["mechanism_contract"]["ordered_mechanisms"][0]
        assert candidate["mechanism_contract"]["source"] == (
            "exact_joint_mechanisms"
        )
        assert mechanism["derived_steps"] == derived_steps
        assert mechanism["support_boundary"] == joint["support_boundary"]
        assert mechanism["key_move"] == joint["key_move"]
        return _fidelity_pass(prompt_file, payload)

    views, failures = generate_final_handoff_pair(
        task,
        source_file=str(source_file),
        generator=writer,
        fidelity_auditor=audit,
    )

    assert failures == []
    assert not final_handoff_module._contains_key(views, "mechanism_contract")
    assert "mechanism_hint" not in views["blind"]


def test_joint_handoff_rejects_stale_derivation_reference(
    tmp_path: pathlib.Path,
) -> None:
    task = _strict_task(tmp_path)
    mechanism_ref = task["mechanism_bundle_reference"][
        "mechanism_record_references"
    ][0]
    mechanism_file = pathlib.Path(mechanism_ref["record_file"])
    projected = json.loads(mechanism_file.read_text(encoding="utf-8").strip())
    projected["metadata"].update(
        {
            "compatibility_projection": JOINT_PROJECTION_VERSION,
            "joint_mechanism_reference": {
                "id": "missing-joint-mechanism",
                "revision_hash": "stale",
                "record_file": str((tmp_path / "joint_mechanisms.jsonl").resolve()),
            },
            "joint_derivation_outline": [],
        }
    )
    _write_jsonl(mechanism_file, [projected])
    _write_jsonl(tmp_path / "joint_mechanisms.jsonl", [])
    task.setdefault("metadata", {})["compatibility_projection"] = (
        JOINT_PROJECTION_VERSION
    )
    _write_sop_trust_receipt(tmp_path, task)
    source_file = (tmp_path / "semi_open_problem_tasks.jsonl").resolve()
    _write_jsonl(source_file, [task])

    views, failures = generate_final_handoff_pair(
        task,
        source_file=str(source_file),
        generator=_final_presentation,
        fidelity_auditor=_fidelity_pass,
    )

    assert views == {}
    assert any("stale joint mechanism reference" in item for item in failures)


def test_final_handoff_cli_writes_json_markdown_and_latex(
    tmp_path: pathlib.Path,
) -> None:
    task = _strict_task(tmp_path)
    source_file = (tmp_path / "semi_open_problem_tasks.jsonl").resolve()
    output_dir = tmp_path / "final"
    _write_jsonl(source_file, [task])

    result = run_final_distillation(
        parse_final_args(
            [
                "--input",
                str(source_file),
                "--output-dir",
                str(output_dir),
                "--force",
                "--quiet",
            ]
        ),
        generator=_final_presentation,
        fidelity_auditor=_fidelity_pass,
    )

    assert result["written"] == 1
    task_dir = next(path for path in output_dir.iterdir() if path.name != "_rejected" and path.is_dir())
    for variant in ("blind", "assisted"):
        assert (task_dir / variant / "problem.json").exists()
        assert (task_dir / variant / "problem.md").exists()
        assert (task_dir / variant / "problem.tex").exists()
    assert "Mechanism hint" not in (task_dir / "blind/problem.md").read_text(encoding="utf-8")
    assert "Mechanism hint" in (task_dir / "assisted/problem.tex").read_text(encoding="utf-8")


def test_final_handoff_cli_dry_run_is_model_free(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    task = _dry_run_task(tmp_path)
    source_file = (tmp_path / "semi_open_problem_tasks.jsonl").resolve()
    output_dir = tmp_path / "final-dry-run"
    _write_jsonl(source_file, [task])

    def unexpected_model_call(*_args, **_kwargs):
        raise AssertionError("final-handoff --dry-run must not call a model")

    monkeypatch.setattr(final_handoff_module, "call_llm", unexpected_model_call)
    result = run_final_distillation(
        parse_final_args(
            [
                "--dry-run",
                "--input",
                str(source_file),
                "--output-dir",
                str(output_dir),
                "--quiet",
            ]
        )
    )

    assert result["processed"] == 1
    assert result["written"] == 1
    assert result["rejected"] == 0
    task_dir = next(
        path
        for path in output_dir.iterdir()
        if path.name != "_rejected" and path.is_dir()
    )
    manifest = json.loads((task_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["model_profile"] == "deterministic_fixture"
    assert manifest["fidelity_model_profile"] == "deterministic_fixture"
    assert gate_final_handoff_pair(
        {
            variant: json.loads(
                (task_dir / variant / "problem.json").read_text(encoding="utf-8")
            )
            for variant in ("blind", "assisted")
        }
    ) == []


def test_dry_run_task_cannot_be_relabelled_as_live(
    tmp_path: pathlib.Path,
) -> None:
    task = _dry_run_task(tmp_path)
    task.pop("prover_probe", None)
    task["validation_mode"] = "live"
    task["acceptance_state"] = "accepted"
    forged_probe = run_prover_probe(
        task,
        dry_run=True,
        source_pack_file=tmp_path / "source_pack.json",
        artifact_files={"semi_open_problem_tasks": tmp_path / "tasks.jsonl"},
    )
    forged_probe["validation_mode"] = "live"
    for attempt in forged_probe["attempts"]:
        attempt["validation_mode"] = "live"
    task["prover_probe"] = forged_probe
    task["semi_open_revision_hash"] = canonical_hash(task)
    source_file = (tmp_path / "semi_open_problem_tasks.jsonl").resolve()
    _write_jsonl(source_file, [task])

    canonical, failures = distill_audit_record(
        task,
        source_file=str(source_file),
    )

    assert canonical == {}
    assert any("promotion receipt" in failure for failure in failures)


def test_final_handoff_rejects_semantic_presentation_drift(
    tmp_path: pathlib.Path,
) -> None:
    task = _strict_task(tmp_path)
    source_file = (tmp_path / "semi_open_problem_tasks.jsonl").resolve()
    _write_jsonl(source_file, [task])

    def reject_fidelity(prompt_file: str, payload: dict) -> dict:
        del prompt_file, payload
        return {
            "decision": "fail",
            "checked_fields": [
                "definitions",
                "assumptions",
                "quantifiers",
                "scope",
                "target_question",
                "positive_target",
                "refutation_target",
                "mechanism_hint",
            ],
            "omissions": ["The Markdown presentation omits one frozen assumption."],
            "alterations": [],
            "unsupported_additions": [],
            "mechanism_leakage": [],
            "strongest_objection": "A frozen assumption is missing.",
        }

    views, failures = generate_final_handoff_pair(
        task,
        source_file=str(source_file),
        generator=_final_presentation,
        fidelity_auditor=reject_fidelity,
    )

    assert views == {}
    assert any("omissions" in failure for failure in failures)


@pytest.mark.parametrize(
    ("field", "objection"),
    [
        ("omissions", "A dependency-bearing derived step was omitted."),
        ("alterations", "A conjectural step was upgraded to established."),
        ("unsupported_additions", "The hint added a new assumption."),
        ("alterations", "The support boundary was changed."),
        ("unsupported_additions", "The candidate route was presented as a proof."),
        ("alterations", "The Markdown and LaTeX hints disagree."),
    ],
)
def test_final_handoff_fidelity_rejects_mechanism_hint_drift(
    tmp_path: pathlib.Path, field: str, objection: str
) -> None:
    task = _strict_task(tmp_path)
    source_file = (tmp_path / "semi_open_problem_tasks.jsonl").resolve()
    _write_jsonl(source_file, [task])

    def reject_hint(prompt_file: str, payload: dict) -> dict:
        passed = _fidelity_pass(prompt_file, payload)
        passed["decision"] = "fail"
        passed[field] = [objection]
        passed["strongest_objection"] = objection
        return passed

    views, failures = generate_final_handoff_pair(
        task,
        source_file=str(source_file),
        generator=_final_presentation,
        fidelity_auditor=reject_hint,
    )

    assert views == {}
    assert any(objection in item for item in failures)


def test_final_handoff_cli_rejects_generator_failure(
    tmp_path: pathlib.Path,
) -> None:
    task = _strict_task(tmp_path)
    source_file = (tmp_path / "semi_open_problem_tasks.jsonl").resolve()
    output_dir = tmp_path / "final"
    _write_jsonl(source_file, [task])

    def fail_generator(prompt_file: str, payload: dict) -> dict:
        raise RuntimeError("fixture generation failure")

    result = run_final_distillation(
        parse_final_args(
            ["--input", str(source_file), "--output-dir", str(output_dir), "--quiet"]
        ),
        generator=fail_generator,
    )

    assert result["written"] == 0
    assert result["rejected"] == 1
    failure_files = list((output_dir / "_rejected").glob("*/handoff_failed.json"))
    assert len(failure_files) == 1
    failure = json.loads(failure_files[0].read_text(encoding="utf-8"))
    assert "fixture generation failure" in failure["gate_failures"][0]


def test_renderers_preserve_view_information_boundaries(tmp_path: pathlib.Path) -> None:
    _, canonical, failures, _ = _distill_persisted_task(
        tmp_path, filename="tasks.jsonl"
    )
    assert failures == []
    views = resolve_handoff_views(canonical)

    blind_markdown = render_handoff_markdown(views["blind"])
    assisted_tex = render_handoff_latex(views["assisted"])
    refute_tex = render_handoff_latex(views["refute"])

    assert "## Positive Target" in blind_markdown
    assert "Composition Chain" not in blind_markdown
    assert "Mechanism interfaces" in assisted_tex
    assert "Research frontier" in assisted_tex
    assert "Outcome effects" in assisted_tex
    assert "Positive target" not in refute_tex
    assert "Mechanism interfaces" not in refute_tex
    assert "Verification conditions" in assisted_tex
    assert "Witness requirements" in assisted_tex
    assert "Validation conditions" in assisted_tex


def test_distiller_rejects_legacy_schema_without_fallback(tmp_path: pathlib.Path) -> None:
    task = _strict_task(tmp_path)
    task["schema_version"] = "semi_open_problem/v0.4"

    canonical, failures = distill_audit_record(
        task, source_file=str(tmp_path / "tasks.jsonl")
    )

    assert canonical == {}
    assert failures == [
        f"source schema_version must be {SEMI_OPEN_SCHEMA_VERSION}; legacy distillation is unsupported"
    ]


def test_distiller_rejects_missing_explicit_trust_labels(
    tmp_path: pathlib.Path,
) -> None:
    task = _strict_task(tmp_path)
    task.pop("validation_mode")
    task.pop("acceptance_state")
    task["semi_open_revision_hash"] = canonical_hash(task)

    canonical, failures = distill_audit_record(
        task, source_file=str(tmp_path / "tasks.jsonl")
    )

    assert canonical == {}
    assert any("trust labels" in failure for failure in failures)


def test_final_handoff_rejects_tampered_fidelity_receipt(
    tmp_path: pathlib.Path,
) -> None:
    task = _strict_task(tmp_path)
    source_file = (tmp_path / "semi_open_problem_tasks.jsonl").resolve()
    _write_jsonl(source_file, [task])
    views, failures = generate_final_handoff_pair(
        task,
        source_file=str(source_file),
        generator=_final_presentation,
        fidelity_auditor=_fidelity_pass,
    )
    assert failures == []

    views["blind"]["fidelity_receipt"]["decision"] = "fail"
    failures = gate_final_handoff_pair(views)

    assert any("fidelity receipt" in failure for failure in failures)


def test_final_handoff_receipt_binds_current_presentation(
    tmp_path: pathlib.Path,
) -> None:
    task = _strict_task(tmp_path)
    source_file = (tmp_path / "semi_open_problem_tasks.jsonl").resolve()
    _write_jsonl(source_file, [task])
    views, failures = generate_final_handoff_pair(
        task,
        source_file=str(source_file),
        generator=_final_presentation,
        fidelity_auditor=_fidelity_pass,
    )
    assert failures == []

    for view in views.values():
        view["problem_presentation"]["markdown"] += "\n\nUnsupported alteration."
    core_hash = final_handoff_module.projection_hash(
        final_handoff_module._pair_core(views["blind"])
    )
    for view in views.values():
        view["problem_core_hash"] = core_hash
        view["final_projection_hash"] = final_handoff_module.projection_hash(view)

    failures = gate_final_handoff_pair(views)

    assert "final handoff fidelity receipt presentation is stale" in failures


def test_dry_run_handoff_is_schema_validated_not_accepted(tmp_path: pathlib.Path) -> None:
    task = _strict_task(tmp_path)
    source_file = (tmp_path / "tasks.jsonl").resolve()
    _write_jsonl(source_file, [task])

    canonical, failures = distill_audit_record(
        task,
        source_file=str(source_file),
        dry_run=True,
    )

    assert failures == []
    assert canonical["validation_mode"] == "dry_run"
    assert canonical["acceptance_state"] == "schema_validated"
    assert gate_handoff(canonical) == []


def test_handoff_cli_dry_run_selects_fixture_validation_mode() -> None:
    args = parse_args(["--dry-run"])

    assert args.dry_run is True


def test_handoff_and_view_projection_hashes_reject_content_tampering(
    tmp_path: pathlib.Path,
) -> None:
    _, canonical, failures, _ = _distill_persisted_task(tmp_path)
    assert failures == []
    views = resolve_handoff_views(canonical)

    canonical["title"] = "tampered canonical title"
    assert "handoff.canonical_projection_hash is stale" in gate_handoff(canonical)

    view = views["blind"]
    view["title"] = "tampered blind title"
    assert "view.view_projection_hash is stale" in gate_handoff_view(view)


def test_distiller_revalidates_refutation_and_bundle_hash(tmp_path: pathlib.Path) -> None:
    task = _strict_task(tmp_path)
    task["refutation_target"]["refutes_positive_target_id"] = "wrong-target"
    task["mechanism_bundle_reference"]["revision_hash"] = "stale"

    canonical, failures = distill_audit_record(
        task, source_file=str(tmp_path / "tasks.jsonl")
    )

    assert canonical == {}
    assert any("bundle hash is stale" in failure for failure in failures)
    assert any("must explicitly reference the positive target" in failure for failure in failures)


def test_handoff_gate_forbids_legacy_fields(tmp_path: pathlib.Path) -> None:
    _, canonical, failures, _ = _distill_persisted_task(
        tmp_path, filename="tasks.jsonl"
    )
    assert failures == []
    canonical["formal_target"] = {"statement": "legacy"}

    assert "legacy handoff field 'formal_target' is forbidden" in gate_handoff(canonical)


def test_distillation_cli_writes_canonical_and_three_handoffs(
    tmp_path: pathlib.Path,
) -> None:
    input_path = tmp_path / "semi_open_problem_tasks.jsonl"
    task = _strict_task(tmp_path)
    _write_jsonl(input_path, [task])
    output_dir = tmp_path / "handoffs"

    result = run_distillation(
        parse_args(
            [
                "--input",
                str(input_path),
                "--output-dir",
                str(output_dir),
                "--quiet",
            ]
        )
    )

    task_dir = output_dir / safe_dir_name(task["id"])
    assert result["written"] == 1
    assert result["rejected"] == 0
    assert (task_dir / "canonical.json").exists()
    for mode in ("blind", "assisted", "refute"):
        assert (task_dir / mode / "handoff.json").exists()
        assert (task_dir / mode / "handoff.tex").exists()


def test_distillation_cli_writes_multiple_frontier_tasks(
    tmp_path: pathlib.Path,
) -> None:
    input_path = tmp_path / "semi_open_problem_tasks.jsonl"
    first = _strict_task(tmp_path)
    second = copy.deepcopy(first)
    second["id"] = f"{first['id']}::sibling"
    second["title"] = f"{first['title']} sibling"
    second.pop("prover_probe")
    second_probe = run_prover_probe(
        second,
        dry_run=True,
        source_pack_file=tmp_path / "source_pack.json",
        artifact_files={"semi_open_problem_tasks": input_path},
    )
    second_probe["validation_mode"] = "live"
    for attempt in second_probe["attempts"]:
        attempt["validation_mode"] = "live"
    second["prover_probe"] = second_probe
    second["semi_open_revision_hash"] = canonical_hash(second)
    _write_sop_trust_receipt(tmp_path, second)
    _write_jsonl(input_path, [first, second])
    output_dir = tmp_path / "handoffs"

    result = run_distillation(
        parse_args(
            [
                "--input",
                str(input_path),
                "--output-dir",
                str(output_dir),
                "--quiet",
            ]
        )
    )

    assert result["written"] == 2
    assert result["rejected"] == 0
    for task in (first, second):
        task_dir = output_dir / safe_dir_name(task["id"])
        assert (task_dir / "canonical.json").exists()
        assert (task_dir / "assisted" / "handoff.json").exists()


def test_distillation_cli_rejects_missing_lineage_artifact(tmp_path: pathlib.Path) -> None:
    input_path = tmp_path / "semi_open_problem_tasks.jsonl"
    task = _strict_task(tmp_path)
    task["mechanism_bundle_reference"]["record_file"] = str(
        (tmp_path / "missing_bundles.jsonl").resolve()
    )
    _write_jsonl(input_path, [task])

    result = run_distillation(
        parse_args(
            [
                "--input",
                str(input_path),
                "--output-dir",
                str(tmp_path / "handoffs"),
                "--quiet",
            ]
        )
    )

    assert result["written"] == 0
    assert result["rejected"] == 1
    assert result["rejected_ids"] == [task["id"]]
    assert any("record_file does not exist" in key for key in result["gate_failure_counts"])


def test_distiller_recomputes_mechanism_hash_from_referenced_artifact(
    tmp_path: pathlib.Path,
) -> None:
    task = _strict_task(tmp_path)
    mechanism_ref = task["mechanism_bundle_reference"]["mechanism_record_references"][0]
    mechanism_file = pathlib.Path(mechanism_ref["record_file"])
    mechanism = json.loads(mechanism_file.read_text(encoding="utf-8").splitlines()[0])
    mechanism["mechanism"]["key_move"] = "tampered while retaining the old hash"
    _write_jsonl(mechanism_file, [mechanism])

    canonical, failures = distill_audit_record(
        task,
        source_file=str((tmp_path / "semi_open_problem_tasks.jsonl").resolve()),
    )

    assert canonical == {}
    assert any("mechanism semantic hash is stale" in failure for failure in failures)


def test_handoff_gate_rejects_deleted_source_semi_open_task(
    tmp_path: pathlib.Path,
) -> None:
    _, canonical, failures, source_file = _distill_persisted_task(tmp_path)
    assert failures == []
    source_file.unlink()

    gate_failures = gate_handoff(canonical)

    assert any(
        "handoff source semi-open problem record_file does not exist" in failure
        for failure in gate_failures
    )


def test_handoff_gate_rejects_tampered_source_semi_open_task(
    tmp_path: pathlib.Path,
) -> None:
    task, canonical, failures, source_file = _distill_persisted_task(tmp_path)
    assert failures == []
    task["positive_target"]["statement"] = "tampered while retaining the old hash"
    _write_jsonl(source_file, [task])

    gate_failures = gate_handoff(canonical)

    assert "handoff source semi-open semantic hash is stale" in gate_failures
    assert any(
        "positive target changes the frozen target claim" in failure
        for failure in gate_failures
    )


def test_handoff_gate_rejects_duplicate_source_semi_open_task_id(
    tmp_path: pathlib.Path,
) -> None:
    task, canonical, failures, source_file = _distill_persisted_task(tmp_path)
    assert failures == []
    _write_jsonl(source_file, [task, task])

    gate_failures = gate_handoff(canonical)

    assert any(
        "handoff source semi-open problem" in failure and "is ambiguous" in failure
        for failure in gate_failures
    )
