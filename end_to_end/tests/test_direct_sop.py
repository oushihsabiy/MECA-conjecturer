from __future__ import annotations

import copy
import json
import pathlib

_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
import conjecturer.handoff.final_handoff as final_handoff_module
from conjecturer.pipeline.contracts import (
    build_prover_view,
    canonical_hash,
    normalize_formal_context,
)
from conjecturer.pipeline.critic import run_prover_probe
from conjecturer.pipeline.direct_sop import (
    DIRECT_SOP_SCHEMA_VERSION,
    build_direct_sop,
    direct_sop_errors,
    refresh_direct_sop_hash,
)
from conjecturer.handoff.distiller import (
    distill_audit_record,
    resolve_handoff_views,
)
from conjecturer.handoff.final_cli import parse_args as parse_final_args
from conjecturer.handoff.final_cli import run as run_final_distillation
from conjecturer.handoff.final_handoff import (
    FINAL_LINEAGE_SCHEMA_VERSION,
    FINAL_SCHEMA_VERSION,
    generate_final_handoff_pair,
)
from conjecturer.handoff.renderers import render_handoff_latex


def _inputs() -> tuple[dict, dict, dict, dict, list[dict], dict]:
    seed = {"id": "seed-1", "title": "Seed"}
    anchor = {
        "id": "anchor::seed-1",
        "anchor_hash": "a" * 64,
        "assumption_boundary": [
            {"id": "A2", "statement": "second", "provenance_refs": ["legacy"]},
            {"id": "A1", "statement": "first", "provenance_refs": ["legacy"]},
        ],
        "forbidden_trivializations": ["Do not assume the target."],
    }
    candidate = {
        "id": "candidate-1",
        "revision": 3,
        "candidate_revision_hash": "b" * 64,
        "status": "accepted",
        "frontier": {
            "title": "Direct target",
            "statement": "Determine whether P holds.",
            "scope": "A bounded family.",
            "base_assumption_ids": ["A1", "A2"],
            "scope_constraints": [
                {"id": "S1", "statement": "bounded", "rationale": "test"}
            ],
            "formal_context": {
                "variables": [
                    {
                        "id": "x",
                        "role": "object",
                        "provenance_refs": ["legacy"],
                    }
                ],
                "definitions": [
                    {
                        "id": "D1",
                        "definition": "P is the target property.",
                        "provenance_refs": ["legacy"],
                    }
                ],
            },
            "positive_target": {
                "id": "P",
                "statement": "Prove P.",
                "verification_conditions": ["Check the bounded family."],
            },
            "refutation_target": {
                "id": "not-P",
                "statement": "Find a counterexample to P.",
                "verification_conditions": ["Check A1 and A2."],
            },
            "unresolved_cores": [
                {
                    "id": "CORE-Mixed_Case",
                    "statement": "Resolve the nonformal bridge.",
                    "obstruction_class": "structural_bridge",
                    "why_nonformal": "A new estimate is needed.",
                    "boundedness": "One finite-dimensional family.",
                    "smallest_progress_certificate": "Prove one endpoint.",
                    "coupling_rationale": "This is the only core.",
                }
            ],
            "value_if_proved": "A positive classification.",
            "value_if_refuted": "A sharp obstruction.",
        },
        "evidence": {
            "source_refs": [{"locator": "legacy"}],
            "toy_checks": [
                {
                    "id": "T1",
                    "setup": "x=0",
                    "calculation": "P reduces to zero.",
                    "outcome": "The endpoint is consistent.",
                }
            ],
            "counterexample_checks": [
                {
                    "id": "C1",
                    "setup": "x=1",
                    "assumption_check": "A1 and A2 hold.",
                    "outcome": "No counterexample was found.",
                }
            ],
            "failed_attempts": [
                {
                    "id": "F1",
                    "approach": "Naive interpolation.",
                    "failure": "It loses the endpoint.",
                    "lesson": "Control the endpoint separately.",
                }
            ],
        },
    }
    mechanism = {
        "id": "mechanism-1",
        "status": "accepted",
        "joint_mechanism_revision_hash": "c" * 64,
        "role": "primary",
        "title": "Partial certificate",
        "proof_object": "A local certificate.",
        "key_move": "Localize first.",
        "first_nonroutine_step": "Bound the localized term.",
        "derived_steps": [{"id": "M1", "statement": "Local bound."}],
        "support_boundary": {
            "supported_claim": "A local bound holds.",
            "excluded_core_ids": ["CORE-Mixed_Case"],
            "noncoverage_statement": "The bridge remains open.",
            "correctness_scope": "The bounded family.",
        },
        "interface": {"requires": [], "provides": []},
        "evidence": {"source_refs": [{"locator": "legacy"}]},
    }
    mechanism["joint_mechanism_revision_hash"] = canonical_hash(
        {
            key: value
            for key, value in mechanism.items()
            if key not in {"joint_mechanism_revision_hash", "status"}
        }
    )
    coverage = {
        "id": "coverage-1",
        "assessment_hash": "d" * 64,
        "status": "current",
        "decision": "substantive_partial",
        "selected_mechanism_ids": ["mechanism-1"],
    }
    challenge = {
        "id": "challenge-1",
        "challenge_hash": "e" * 64,
        "decision": "accept",
    }
    return seed, anchor, candidate, coverage, [mechanism], challenge


def _contains_key(value: object, forbidden: set[str]) -> bool:
    if isinstance(value, dict):
        return any(
            key in forbidden or _contains_key(item, forbidden)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(_contains_key(item, forbidden) for item in value)
    return False


def _persist_accepted_direct_sop(
    tmp_path: pathlib.Path,
    *,
    with_latex: bool = False,
) -> tuple[dict, pathlib.Path]:
    seed, anchor, candidate, coverage, mechanisms, challenge = _inputs()
    if with_latex:
        candidate["frontier"]["statement"] = "Determine whether $P(x)$ holds."
        candidate["frontier"]["formal_context"]["definitions"][0]["latex"] = (
            r"$P(x) \iff x^2 \leq 1$"
        )
        anchor["assumption_boundary"][1]["latex"] = r"$x \in \mathbb{R}$"
        candidate["frontier"]["positive_target"]["latex"] = r"$P(x)$ holds."
        candidate["frontier"]["refutation_target"]["latex"] = (
            r"Find $x$ such that $\neg P(x)$."
        )
        candidate["frontier"]["scope_constraints"][0]["latex"] = (
            r"$\lvert x\rvert \leq 2$"
        )
    task = build_direct_sop(
        candidate,
        seed=seed,
        anchor=anchor,
        coverage_assessment=coverage,
        joint_mechanisms=mechanisms,
        final_challenge=challenge,
    )
    task["validation_mode"] = "dry_run"
    task["acceptance_state"] = "fixture"
    source_file = tmp_path / "semi_open_problem_tasks.jsonl"
    task["prover_probe"] = run_prover_probe(
        task,
        dry_run=True,
        source_pack_file=tmp_path / "source_pack.json",
        artifact_files={"semi_open_problem_tasks": source_file},
        counts={"blind": 1, "refute": 1, "assisted": 0},
        protocol="lean",
        gate_policy="difficult_open_problem/v2",
    )
    task["status"] = "accepted"
    task = refresh_direct_sop_hash(task)
    records = {
        "raw_seeds.jsonl": [seed],
        "target_anchors.jsonl": [anchor],
        "research_candidates.jsonl": [candidate],
        "joint_coverage_assessments.jsonl": [coverage],
        "candidate_challenges.jsonl": [challenge],
        "joint_mechanisms.jsonl": mechanisms,
        "semi_open_problem_tasks.jsonl": [task],
    }
    for filename, values in records.items():
        (tmp_path / filename).write_text(
            "".join(json.dumps(item) + "\n" for item in values),
            encoding="utf-8",
        )
    return task, source_file


def test_direct_sop_preserves_candidate_and_strips_legacy_audit_fields() -> None:
    seed, anchor, candidate, coverage, mechanisms, challenge = _inputs()
    task = build_direct_sop(
        candidate,
        seed=seed,
        anchor=anchor,
        coverage_assessment=coverage,
        joint_mechanisms=mechanisms,
        final_challenge=challenge,
    )

    assert task["schema_version"] == DIRECT_SOP_SCHEMA_VERSION
    assert [item["id"] for item in task["theoremization"]["assumptions"]] == [
        "A1",
        "A2",
    ]
    assert task["open_obligations"][0]["source_core_id"] == "CORE-Mixed_Case"
    assert task["open_obligations"][0]["id"] == "core-01-core-mixed-case"
    assert task["validation_checks"]["toy_checks"][0]["id"] == "T1"
    assert not _contains_key(
        task,
        {"evidence", "evidence_ledger", "source_refs", "provenance_refs"},
    )
    assert direct_sop_errors(
        task,
        candidate=candidate,
        seed=seed,
        anchor=anchor,
        coverage_assessment=coverage,
        joint_mechanisms=mechanisms,
        final_challenge=challenge,
    ) == []


def test_formal_context_normalization_preserves_optional_latex() -> None:
    normalized = normalize_formal_context(
        {
            "definitions": [
                {
                    "id": "D1",
                    "definition": "P is the target property.",
                    "latex": r"$P(x) \iff x^2 \leq 1$",
                }
            ]
        }
    )

    assert normalized["definitions"][0]["latex"] == r"$P(x) \iff x^2 \leq 1$"


def test_direct_sop_prover_views_keep_support_assisted_only() -> None:
    seed, anchor, candidate, coverage, mechanisms, challenge = _inputs()
    task = build_direct_sop(
        candidate,
        seed=seed,
        anchor=anchor,
        coverage_assessment=coverage,
        joint_mechanisms=mechanisms,
        final_challenge=challenge,
    )

    blind = build_prover_view(task, mode="blind")["problem"]
    refute = build_prover_view(task, mode="refute")["problem"]
    assisted = build_prover_view(task, mode="assisted")["problem"]

    assert "supporting_joint_mechanisms" not in blind
    assert "validation_checks" not in blind
    assert "supporting_joint_mechanisms" not in refute
    assert assisted["supporting_joint_mechanisms"][0]["id"] == "mechanism-1"
    assert assisted["validation_checks"]["failed_attempts"][0]["id"] == "F1"


def test_direct_sop_distills_blind_and_assisted_views(tmp_path: pathlib.Path) -> None:
    seed, anchor, candidate, coverage, mechanisms, challenge = _inputs()
    task = build_direct_sop(
        candidate,
        seed=seed,
        anchor=anchor,
        coverage_assessment=coverage,
        joint_mechanisms=mechanisms,
        final_challenge=challenge,
    )
    task["validation_mode"] = "dry_run"
    task["acceptance_state"] = "fixture"
    task = refresh_direct_sop_hash(task)
    source_file = tmp_path / "semi_open_problem_tasks.jsonl"
    probe = run_prover_probe(
        task,
        dry_run=True,
        source_pack_file=tmp_path / "source_pack.json",
        artifact_files={"semi_open_problem_tasks": source_file},
        counts={"blind": 1, "refute": 1, "assisted": 0},
        protocol="lean",
        gate_policy="difficult_open_problem/v2",
    )
    task["prover_probe"] = probe
    task["status"] = "accepted"
    task = refresh_direct_sop_hash(task)

    records = {
        "raw_seeds.jsonl": [seed],
        "target_anchors.jsonl": [anchor],
        "research_candidates.jsonl": [candidate],
        "joint_coverage_assessments.jsonl": [coverage],
        "candidate_challenges.jsonl": [challenge],
        "joint_mechanisms.jsonl": mechanisms,
        "semi_open_problem_tasks.jsonl": [task],
    }
    for filename, values in records.items():
        (tmp_path / filename).write_text(
            "".join(json.dumps(item) + "\n" for item in values),
            encoding="utf-8",
        )

    canonical, failures = distill_audit_record(
        task,
        source_file=str(source_file),
        dry_run=True,
    )
    views = resolve_handoff_views(canonical)

    assert failures == []
    assert "supporting_joint_mechanisms" not in views["blind"]
    assert views["assisted"]["supporting_joint_mechanisms"][0]["id"] == (
        "mechanism-1"
    )


def test_direct_v9_final_handoff_uses_joint_lineage_and_preserves_latex(
    tmp_path: pathlib.Path,
) -> None:
    task, source_file = _persist_accepted_direct_sop(tmp_path, with_latex=True)

    canonical, canonical_failures = distill_audit_record(
        task,
        source_file=str(source_file),
        dry_run=True,
    )
    prover_views = resolve_handoff_views(canonical)
    final_views, failures = generate_final_handoff_pair(
        task,
        source_file=str(source_file),
        dry_run=True,
    )

    assert canonical_failures == []
    assert failures == []
    assert final_views["blind"]["schema_version"] == FINAL_SCHEMA_VERSION == (
        "final_prover_handoff/v5"
    )
    binding = final_views["assisted"]["lineage_binding"]
    assert binding["schema_version"] == FINAL_LINEAGE_SCHEMA_VERSION
    assert binding["projection_kind"] == "direct_joint_candidate"
    assert [item["id"] for item in binding["mechanism_bindings"]] == [
        "mechanism-1"
    ]
    assert all(
        item["kind"] not in {"mechanism_bundle", "target_capability_contract"}
        for item in binding["artifact_bindings"]
    )
    assert final_views["blind"]["problem_contract"]["scope_constraints"][0][
        "latex"
    ] == r"$\lvert x\rvert \leq 2$"
    assert "$P(x)$" in final_views["blind"]["problem_presentation"]["latex"]
    assert r"\$P(x)\$" not in final_views["blind"]["problem_presentation"]["latex"]

    assisted_tex = render_handoff_latex(prover_views["assisted"])
    refute_tex = render_handoff_latex(prover_views["refute"])
    assert "Supporting mathematical mechanisms" in assisted_tex
    assert "Mathematical checks" in assisted_tex
    assert "Target capability contract" not in assisted_tex
    assert "Refutation verification conditions" in refute_tex
    assert "Witness requirements" not in refute_tex
    assert r"$P(x) \iff x^2 \leq 1$" in assisted_tex
    assert r"\textbackslash{}" not in assisted_tex

    output_dir = tmp_path / "final"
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


def test_direct_final_payload_does_not_fabricate_legacy_artifacts(
    tmp_path: pathlib.Path,
) -> None:
    task, source_file = _persist_accepted_direct_sop(tmp_path)

    def inspect_payload(_prompt_file: str, payload: dict) -> dict:
        assert payload["projection_version"] == "direct_prover_handoff/v1"
        assert payload["joint_mechanism_ids"] == ["mechanism-1"]
        assert "mechanism_bundle_id" not in payload
        assert "mechanism_bundles" not in payload["artifact_files"]
        assert "mechanisms" not in payload["artifact_files"]
        assert payload["artifact_files"]["joint_mechanisms"] == [
            str((tmp_path / "joint_mechanisms.jsonl").resolve())
        ]
        return {
            "problem_markdown": "## Problem\n\nDetermine whether P holds.",
            "problem_latex": "\\paragraph{Problem.} Determine whether P holds.",
            "mechanism_hint": "Use the accepted local certificate.",
            "mechanism_hint_latex": "Use the accepted local certificate.",
        }

    _, failures = generate_final_handoff_pair(
        task,
        source_file=str(source_file),
        dry_run=True,
        generator=inspect_payload,
    )

    assert failures == []


def test_final_handoff_pdflatex_gate_rejects_one_bad_record(
    tmp_path: pathlib.Path,
) -> None:
    _, source_file = _persist_accepted_direct_sop(tmp_path)

    def invalid_latex(_prompt_file: str, _payload: dict) -> dict:
        return {
            "problem_markdown": "## Problem\n\nDetermine whether P holds.",
            "problem_latex": r"\undefinedFinalHandoffCommand",
            "mechanism_hint": "Use the accepted local certificate.",
            "mechanism_hint_latex": "Use the accepted local certificate.",
        }

    rejected = run_final_distillation(
        parse_final_args(
            [
                "--dry-run",
                "--input",
                str(source_file),
                "--output-dir",
                str(tmp_path / "compile-gated"),
                "--quiet",
            ]
        ),
        generator=invalid_latex,
    )
    skipped = run_final_distillation(
        parse_final_args(
            [
                "--dry-run",
                "--skip-tex-compile",
                "--input",
                str(source_file),
                "--output-dir",
                str(tmp_path / "compile-skipped"),
                "--quiet",
            ]
        ),
        generator=invalid_latex,
    )

    assert rejected["written"] == 0
    assert rejected["rejected"] == 1
    failure = next((tmp_path / "compile-gated/_rejected").glob("*/handoff_failed.json"))
    assert "pdflatex compilation failed" in failure.read_text(encoding="utf-8")
    assert skipped["written"] == 1
    assert skipped["rejected"] == 0


def test_direct_final_mechanism_context_rejects_missing_or_tampered_records(
    tmp_path: pathlib.Path,
) -> None:
    task, source_file = _persist_accepted_direct_sop(tmp_path)
    context, failures = final_handoff_module._resolve_direct_mechanism_context(
        task,
        source_file=str(source_file),
    )
    assert failures == []
    assert context["joint_mechanism_ids"] == ["mechanism-1"]

    stale_revision = copy.deepcopy(task)
    stale_revision["supporting_joint_mechanisms"][0]["revision_hash"] = "f" * 64
    _, failures = final_handoff_module._resolve_direct_mechanism_context(
        stale_revision,
        source_file=str(source_file),
    )
    assert any("stale revision" in item for item in failures)

    stale_summary = copy.deepcopy(task)
    stale_summary["supporting_joint_mechanisms"][0]["key_move"] = "Altered move."
    _, failures = final_handoff_module._resolve_direct_mechanism_context(
        stale_summary,
        source_file=str(source_file),
    )
    assert any("summary is stale" in item for item in failures)

    (tmp_path / "joint_mechanisms.jsonl").unlink()
    _, failures = final_handoff_module._resolve_direct_mechanism_context(
        task,
        source_file=str(source_file),
    )
    assert any("does not exist" in item for item in failures)


def test_direct_final_mechanism_context_rejects_reordered_dependencies(
    tmp_path: pathlib.Path,
) -> None:
    seed, anchor, candidate, coverage, mechanisms, challenge = _inputs()
    support = copy.deepcopy(mechanisms[0])
    support.update(
        {
            "id": "mechanism-support",
            "role": "support",
            "depends_on_mechanism_ids": [],
        }
    )
    support["joint_mechanism_revision_hash"] = canonical_hash(
        {
            key: value
            for key, value in support.items()
            if key not in {"joint_mechanism_revision_hash", "status"}
        }
    )
    primary = copy.deepcopy(mechanisms[0])
    primary.update(
        {
            "id": "mechanism-primary",
            "role": "primary",
            "depends_on_mechanism_ids": [support["id"]],
        }
    )
    primary["joint_mechanism_revision_hash"] = canonical_hash(
        {
            key: value
            for key, value in primary.items()
            if key not in {"joint_mechanism_revision_hash", "status"}
        }
    )
    coverage["selected_mechanism_ids"] = [support["id"], primary["id"]]
    task = build_direct_sop(
        candidate,
        seed=seed,
        anchor=anchor,
        coverage_assessment=coverage,
        joint_mechanisms=[support, primary],
        final_challenge=challenge,
    )
    source_file = tmp_path / "semi_open_problem_tasks.jsonl"
    (tmp_path / "joint_mechanisms.jsonl").write_text(
        json.dumps(support) + "\n" + json.dumps(primary) + "\n",
        encoding="utf-8",
    )
    reordered = copy.deepcopy(task)
    reordered["supporting_joint_mechanisms"].reverse()

    _, failures = final_handoff_module._resolve_direct_mechanism_context(
        reordered,
        source_file=str(source_file),
    )

    assert any(
        "unresolved or reordered dependencies" in item
        or "terminal primary" in item
        for item in failures
    )
