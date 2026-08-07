from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from reascholar_optimization_50.sync_selected_sops import SyncError, latex_escape, sync_selected_sops
from reascholar_optimization_50.sync_accepted_snapshot import _accepted_records


def _record(record_id: str = "sop::fixture::1", revision_hash: str = "revision-1") -> dict:
    return {
        "schema_version": "semi_open_problem/v9",
        "id": record_id,
        "title": "A sharp test problem",
        "projection_version": "direct_joint_candidate/v1",
        "status": "accepted",
        "acceptance_state": "accepted",
        "validation_mode": "live",
        "semi_open_revision_hash": revision_hash,
        "quota_domain": "test_domain",
        "candidate_reference": {"revision": 2, "revision_hash": "candidate-revision"},
        "coverage_assessment_reference": {
            "id": "coverage::1",
            "assessment_hash": "coverage-hash",
            "decision": "substantive_partial",
        },
        "final_challenge_reference": {
            "id": "challenge::1",
            "challenge_hash": "challenge-hash",
            "decision": "accept",
        },
        "theoremization": {
            "defined_objects": [
                {
                    "id": "def_energy",
                    "definition": "E(x)=x² and η̂_k→0.",
                    "domain": "x∈ℝ",
                }
            ],
            "assumptions": [
                {"id": "A1", "statement": "Let x̄∈ℝ and λ>0.", "source": "fixture"}
            ],
            "target_question": "Determine whether E(x)≥0.",
        },
        "scope_and_assumptions": {
            "scope": "All x in the stated domain.",
            "scope_constraints": [
                {"id": "SC_FIXED", "statement": "Use the fixed scalar setting."}
            ],
            "forbidden_shortcuts": ["Do not assume the conclusion."],
        },
        "positive_target": {
            "id": "PT",
            "statement": "Prove E(x)≥0.",
            "verification_conditions": ["Check every real x."],
        },
        "refutation_target": {
            "id": "RT",
            "statement": "Give x with E(x)<0.",
            "verification_conditions": ["Evaluate the witness exactly."],
        },
        "supporting_joint_mechanisms": [
            {
                "id": "mechanism::1",
                "revision_hash": "mechanism-hash",
                "title": "Square nonnegativity",
                "proof_object": "Use the order axioms for ℝ.",
                "key_move": "Factor the expression.",
                "first_nonroutine_step": "Control the endpoint.",
                "derived_steps": [
                    {
                        "id": "DS1",
                        "statement": "Squares are nonnegative.",
                        "status": "established",
                        "basis": "Ordered-field axioms.",
                    }
                ],
                "support_boundary": {
                    "supported_claim": "The scalar claim.",
                    "noncoverage_statement": "No vector extension.",
                    "correctness_scope": "Real scalars.",
                },
            }
        ],
        "prover_probe": {
            "schema_version": "prover_probe/v2",
            "gate_decision": "pass",
            "attempts": [
                {
                    "mode": "blind",
                    "outcome": "first_step_identified",
                    "first_step": "Expand the square.",
                    "progress_certificate": "The expression is explicit.",
                    "named_bottleneck": "None in the fixture.",
                },
                {"mode": "refute", "outcome": "no_counterexample"},
            ],
        },
    }


def _write_jsonl(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records), encoding="utf-8")


def _run(tmp_path: Path, records: list[dict], *, output: Path | None = None, dry_run: bool = False):
    run_root = tmp_path / "runs" / "test_run"
    source = run_root / "domains" / "test_domain" / "seed_jobs" / "seed-1" / "pipeline" / "semi_open_problem_tasks.jsonl"
    _write_jsonl(run_root / "selected_final_sops.jsonl", records)
    _write_jsonl(source, records)
    output_root = output or tmp_path / "Final_conjecture"
    result = sync_selected_sops(
        run_root=run_root,
        output_root=output_root,
        dry_run=dry_run,
        date_prefix="20260719",
    )
    return result, run_root, source, output_root


def _tree_state(root: Path) -> dict[str, tuple[str, int]]:
    return {
        str(path.relative_to(root)): (hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def test_latex_escape_supports_product_and_empty_set_symbols() -> None:
    assert latex_escape("Π=∅") == r"\ensuremath{\Pi}=\ensuremath{\varnothing}"


def test_latex_escape_supports_new_domain_math_symbols() -> None:
    assert latex_escape("ȳ, Δ, Λ, Ω, ν, Aᵀ, p∧q") == (
        r"\ensuremath{\bar{y}}, \ensuremath{\Delta}, \ensuremath{\Lambda}, "
        r"\ensuremath{\Omega}, \ensuremath{\nu}, A\ensuremath{^{T}}, "
        r"p\ensuremath{\wedge}q"
    )


def test_latex_escape_supports_x_with_combining_circumflex() -> None:
    assert latex_escape("x̂_A") == r"\ensuremath{\hat{x}}\_A"


def test_first_sync_creates_complete_projection_and_second_is_noop(tmp_path: Path) -> None:
    result, run_root, _, output = _run(tmp_path, [_record()])

    assert result["added"] == 1
    entry = output / result["entries"][0]
    assert (entry / "blind" / "problem.md").is_file()
    assert (entry / "blind" / "problem.tex").read_text(encoding="ascii").endswith("\\end{document}\n")
    assert (entry / "assisted" / "problem.md").is_file()
    assert (entry / "assisted" / "problem.tex").is_file()
    assert (entry / "NORMALIZATION.md").is_file()
    assert (entry / "manifest.json").is_file()
    assert (entry / "run_qed.txt").is_file()
    before = _tree_state(output)

    second = sync_selected_sops(
        run_root=run_root,
        output_root=output,
        date_prefix="20260719",
    )

    assert second["added"] == 0
    assert second["skipped_existing_id"] == 1
    assert _tree_state(output) == before


def test_later_selected_record_adds_only_one_projection(tmp_path: Path) -> None:
    first, run_root, source, output = _run(tmp_path, [_record()])
    first_entry = output / first["entries"][0]
    first_state = _tree_state(first_entry)
    second_record = _record("sop::fixture::2", "revision-2")
    second_record["title"] = "A second sharp test problem"
    records = [_record(), second_record]
    _write_jsonl(run_root / "selected_final_sops.jsonl", records)
    _write_jsonl(source, records)

    result = sync_selected_sops(run_root=run_root, output_root=output, date_prefix="20260719")

    assert result["added"] == 1
    assert result["skipped_existing_id"] == 1
    assert _tree_state(first_entry) == first_state
    assert len(list(output.glob("*/manifest.json"))) == 2


def test_sync_accepts_explicit_frozen_input_file(tmp_path: Path) -> None:
    record = _record()
    _, run_root, _, output = _run(tmp_path, [record], dry_run=True)
    frozen = run_root / "accepted_sops_snapshot_1.jsonl"
    _write_jsonl(frozen, [record])

    result = sync_selected_sops(
        run_root=run_root,
        output_root=output,
        input_path=frozen,
        date_prefix="20260719",
    )

    assert result["selected"] == 1
    assert result["added"] == 1


def test_all_accepted_snapshot_excludes_unfinished_jobs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_root = tmp_path / "run"
    completed_output = "domains/test_domain/seed_jobs/seed-1/pipeline"
    queued_output = "domains/test_domain/seed_jobs/seed-2/pipeline"
    state = {
        "domains": {"test_domain": {}},
        "jobs": {
            "seed-1": {
                "job_id": "seed-1",
                "domain_id": "test_domain",
                "status": "completed",
                "sequence": 1,
                "output_dir": completed_output,
            },
            "seed-2": {
                "job_id": "seed-2",
                "domain_id": "test_domain",
                "status": "queued",
                "sequence": 2,
                "output_dir": queued_output,
            },
        },
    }
    run_root.mkdir()
    (run_root / "scheduler_state.json").write_text(json.dumps(state), encoding="utf-8")
    calls: list[Path] = []

    def accepted(pipeline: Path) -> list[dict]:
        calls.append(pipeline)
        return [_record()]

    monkeypatch.setattr(
        "reascholar_optimization_50.sync_accepted_snapshot.quota_runner._accepted_sops_from_pipeline",
        accepted,
    )

    records = _accepted_records(run_root)

    assert len(records) == 1
    assert records[0]["quota_domain"] == "test_domain"
    assert calls == [(run_root / completed_output).resolve()]


def test_same_id_changed_revision_fails_without_overwrite(tmp_path: Path) -> None:
    first, run_root, source, output = _run(tmp_path, [_record()])
    entry = output / first["entries"][0]
    before = _tree_state(output)
    changed = _record(revision_hash="revision-2")
    _write_jsonl(run_root / "selected_final_sops.jsonl", [changed])
    _write_jsonl(source, [_record(), changed])

    with pytest.raises(SyncError, match="refusing to overwrite"):
        sync_selected_sops(run_root=run_root, output_root=output, date_prefix="20260719")

    assert entry.is_dir()
    assert _tree_state(output) == before


def test_different_id_with_identical_problem_core_is_skipped(tmp_path: Path) -> None:
    duplicate = _record("sop::fixture::duplicate", "revision-duplicate")
    result, _, _, output = _run(tmp_path, [_record(), duplicate])

    assert result["added"] == 1
    assert result["skipped_duplicate_core"] == 1
    assert len(list(output.glob("*/manifest.json"))) == 1


def test_existing_unrelated_collection_entry_is_preserved(tmp_path: Path) -> None:
    output = tmp_path / "Final_conjecture"
    unrelated = output / "historical_entry"
    (unrelated / "blind").mkdir(parents=True)
    blind = "# Historical\n"
    (unrelated / "blind" / "problem.md").write_text(blind, encoding="utf-8")
    (unrelated / "manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "manual_candidate_handoff/v1",
                "source_record_id": "historical::1",
                "source_revision_hash": "historical-revision",
                "problem_core_hash": hashlib.sha256(blind.encode()).hexdigest(),
                "curation_status": "source_candidate_rejected",
            }
        ),
        encoding="utf-8",
    )
    (output / "manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "manual_candidate_handoff_collection/v1",
                "source_runs": ["/historical/run"],
                "entries": ["historical_entry"],
            }
        ),
        encoding="utf-8",
    )

    result, _, _, _ = _run(tmp_path, [_record()], output=output)
    collection = json.loads((output / "manifest.json").read_text(encoding="utf-8"))

    assert result["added"] == 1
    assert unrelated.is_dir()
    assert "historical_entry" in collection["entries"]
    assert "/historical/run" in collection["source_runs"]
    assert collection["projected_count"] == 2


def test_dry_run_and_malformed_jsonl_do_not_write(tmp_path: Path) -> None:
    result, run_root, _, output = _run(tmp_path, [_record()], dry_run=True)
    assert result["added"] == 1
    assert not output.exists()

    (run_root / "selected_final_sops.jsonl").write_text('{"broken":\n', encoding="utf-8")
    with pytest.raises(SyncError, match=r"selected_final_sops\.jsonl:1"):
        sync_selected_sops(run_root=run_root, output_root=output, date_prefix="20260719")
    assert not output.exists()
