#!/usr/bin/env python3
"""Build the multi-problem raw-seed -> open-problem -> QED-result catalog.

Only current ``sop_coverage_assessment/v1`` records whose decision is
``sufficient`` are considered.  The primary catalog includes only assessments
that selected at least two same-seed SOP capabilities.  Single-SOP sufficient
decisions are retained in a separate appendix and are not described as
multi-problem coverage.  QED outcomes come exclusively from the curated
100-problem handoff audit; the presence of a proof.md file alone is never
treated as proof success.
"""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from typing import Any


REPOSITORY = Path(__file__).resolve().parents[1]
WORKSPACE = REPOSITORY.parent
FINAL_ROOT = REPOSITORY / "Final_conjecture"
HANDOFF_OUTCOMES = (
    REPOSITORY
    / "Final-Conjectures-Handoff"
    / "mathematical_domain_assignments.json"
)
MARKDOWN_OUTPUT = FINAL_ROOT / "SUFFICIENT_RAW_SEEDS.md"
JSON_OUTPUT = FINAL_ROOT / "sufficient_raw_seeds.json"


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        value = json.loads(line)
        if not isinstance(value, dict):
            raise ValueError(f"expected object at {path}:{line_number}")
        records.append(value)
    return records


def _workspace_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(WORKSPACE.resolve()))
    except ValueError:
        return str(path.resolve())


def _markdown_link(from_file: Path, target: Path, label: str) -> str:
    relative = os.path.relpath(target, start=from_file.parent)
    return f"[{label}]({relative})"


def _current_coverage(path: Path) -> dict[str, Any] | None:
    records = _read_jsonl(path)
    current = [record for record in records if record.get("status") == "current"]
    if len(current) > 1:
        raise ValueError(f"multiple current coverage records: {path}")
    if current:
        return current[0]
    return records[-1] if records else None


def _seed_identity(source_record_file: Path) -> tuple[str, str, str]:
    parts = source_record_file.parts
    try:
        run = parts[parts.index("runs") + 1]
        domain = parts[parts.index("domains") + 1]
        seed_job = parts[parts.index("seed_jobs") + 1]
    except (ValueError, IndexError) as exc:
        raise ValueError(f"unrecognized source path: {source_record_file}") from exc
    return run, domain, seed_job


def _raw_seed(pipeline: Path, raw_seed_id: str) -> tuple[dict[str, Any], Path]:
    candidates = [
        pipeline / "repaired_raw_seeds.jsonl",
        pipeline / "raw_seeds.jsonl",
    ]
    for path in candidates:
        records = _read_jsonl(path)
        for record in records:
            if record.get("id") == raw_seed_id:
                return record, path
    raise ValueError(f"raw seed {raw_seed_id!r} not found below {pipeline}")


def _outcomes() -> tuple[dict[str, str], str]:
    payload = _read_json(HANDOFF_OUTCOMES)
    assignments = payload.get("assignments")
    if not isinstance(assignments, list):
        raise ValueError(f"missing assignments array: {HANDOFF_OUTCOMES}")
    outcomes: dict[str, str] = {}
    for item in assignments:
        if not isinstance(item, dict):
            continue
        item_id = str(item.get("id") or "")
        outcome = str(item.get("outcome") or "")
        if item_id and outcome in {"proved", "refuted", "unresolved"}:
            outcomes[item_id] = outcome
    return outcomes, _workspace_path(HANDOFF_OUTCOMES)


def _bundle_proof_status(open_problems: list[dict[str, Any]]) -> str:
    outcomes = [problem["qed"]["audited_outcome"] for problem in open_problems]
    if "refuted" in outcomes:
        return "contains_refuted_problem"
    if all(outcome == "proved" for outcome in outcomes):
        return "all_selected_proved"
    if "not_audited" in outcomes:
        return "not_fully_audited"
    return "audited_unresolved"


def build_catalog() -> dict[str, Any]:
    outcome_by_folder, outcome_source = _outcomes()
    candidates_by_capability: dict[str, dict[str, Any]] = {}
    source_record_files: set[Path] = set()

    for manifest_file in sorted(FINAL_ROOT.glob("*/manifest.json")):
        manifest = _read_json(manifest_file)
        source_record_id = str(manifest.get("source_record_id") or "")
        source_record_file = str(manifest.get("source_record_file") or "")
        if not source_record_id or not source_record_file:
            continue
        capability_id = f"sop-capability::{source_record_id}"
        if capability_id in candidates_by_capability:
            raise ValueError(f"duplicate capability mapping: {capability_id}")
        candidates_by_capability[capability_id] = {
            "folder": manifest_file.parent.name,
            "manifest": manifest,
            "manifest_file": manifest_file,
            "source_record_file": Path(source_record_file),
        }
        source_record_files.add(Path(source_record_file))

    raw_seed_entries: list[dict[str, Any]] = []
    for source_record_file in sorted(source_record_files):
        pipeline = source_record_file.parent
        coverage_file = pipeline / "sop_coverage_assessments.jsonl"
        coverage = _current_coverage(coverage_file)
        if coverage is None or coverage.get("decision") != "sufficient":
            continue

        raw_seed_id = str(coverage.get("raw_seed_reference", {}).get("id") or "")
        raw_seed, raw_seed_file = _raw_seed(pipeline, raw_seed_id)
        run, domain, seed_job = _seed_identity(source_record_file)
        tasks = {
            str(task.get("id") or ""): task
            for task in _read_jsonl(source_record_file)
        }

        open_problems: list[dict[str, Any]] = []
        selected_ids = coverage.get("selected_sop_capability_ids") or []
        for capability_id_value in selected_ids:
            capability_id = str(capability_id_value)
            candidate = candidates_by_capability.get(capability_id)
            if candidate is None:
                raise ValueError(
                    f"selected capability has no Final_conjecture projection: "
                    f"{capability_id}"
                )
            manifest = candidate["manifest"]
            source_record_id = str(manifest.get("source_record_id") or "")
            task = tasks.get(source_record_id)
            if task is None:
                raise ValueError(
                    f"selected task {source_record_id!r} missing from "
                    f"{source_record_file}"
                )
            folder = str(candidate["folder"])
            projection = FINAL_ROOT / folder
            proof_dir = FINAL_ROOT / "QED_output" / "blind" / folder
            proof_file = proof_dir / "proof.md"
            proof_summary = proof_dir / "proof_effort_summary.md"
            error_summary = proof_dir / "error_proof_effort_summary.md"
            audited_outcome = outcome_by_folder.get(folder, "not_audited")
            open_problems.append(
                {
                    "capability_id": capability_id,
                    "source_record_id": source_record_id,
                    "title": str(task.get("title") or manifest.get("title") or folder),
                    "role": str(coverage.get("sop_roles", {}).get(capability_id) or ""),
                    "positive_target": str(
                        task.get("positive_target", {}).get("statement") or ""
                    ),
                    "projection_folder": _workspace_path(projection),
                    "blind_problem_file": _workspace_path(
                        projection / "blind" / "problem.md"
                    ),
                    "assisted_problem_file": _workspace_path(
                        projection / "assisted" / "problem.md"
                    ),
                    "manifest_file": _workspace_path(candidate["manifest_file"]),
                    "manifest_proof_status": str(manifest.get("proof_status") or ""),
                    "qed": {
                        "audited_outcome": audited_outcome,
                        "outcome_source": (
                            outcome_source if audited_outcome != "not_audited" else ""
                        ),
                        "proof_file": _workspace_path(proof_file),
                        "proof_file_exists": proof_file.is_file(),
                        "proof_effort_summary_file": (
                            _workspace_path(proof_summary)
                            if proof_summary.is_file()
                            else ""
                        ),
                        "error_proof_effort_summary_file": (
                            _workspace_path(error_summary)
                            if error_summary.is_file()
                            else ""
                        ),
                    },
                }
            )

        if not open_problems:
            raise ValueError(f"sufficient assessment selected no SOPs: {coverage_file}")
        raw_seed_entries.append(
            {
                "raw_seed_id": raw_seed_id,
                "raw_seed_title": str(raw_seed.get("title") or raw_seed_id),
                "raw_conjecture": str(raw_seed.get("raw_conjecture") or ""),
                "run": run,
                "domain": domain,
                "seed_job": seed_job,
                "raw_seed_file": _workspace_path(raw_seed_file),
                "source_record_file": _workspace_path(source_record_file),
                "coverage_assessment_file": _workspace_path(coverage_file),
                "coverage_assessment_id": str(coverage.get("id") or ""),
                "coverage_decision": "sufficient",
                "coverage_reason": str(coverage.get("decision_reason") or ""),
                "covered_raw_seed_aspects": [
                    str(item) for item in coverage.get("covered_raw_seed_aspects") or []
                ],
                "remaining_gaps": [
                    str(item) for item in coverage.get("remaining_gaps") or []
                ],
                "strongest_objection": str(coverage.get("strongest_objection") or ""),
                "open_problems": open_problems,
                "bundle_proof_status": _bundle_proof_status(open_problems),
            }
        )

    raw_seed_entries.sort(
        key=lambda item: (
            item["run"],
            item["domain"],
            item["seed_job"],
            item["raw_seed_id"],
        )
    )
    multi_problem_bundles = [
        seed for seed in raw_seed_entries if len(seed["open_problems"]) >= 2
    ]
    single_problem_assessments = [
        seed for seed in raw_seed_entries if len(seed["open_problems"]) == 1
    ]
    outcomes = Counter(
        problem["qed"]["audited_outcome"]
        for seed in multi_problem_bundles
        for problem in seed["open_problems"]
    )
    bundle_status_counts = Counter(
        seed["bundle_proof_status"] for seed in multi_problem_bundles
    )
    return {
        "schema_version": "sufficient_raw_seed_catalog/v2",
        "selection_policy": (
            "The primary multi_problem_bundles collection includes current "
            "sop_coverage_assessment/v1 records with decision=sufficient and at "
            "least two selected same-seed SOP capabilities. Single-SOP decisions "
            "are retained separately and are not counted as multi-problem coverage."
        ),
        "proof_policy": (
            "Use proved/refuted/unresolved only when recorded in the curated "
            "100-problem Final-Conjectures-Handoff audit. Otherwise report "
            "not_audited even when proof.md exists."
        ),
        "summary": {
            "official_sufficient_assessment_count": len(raw_seed_entries),
            "multi_problem_raw_seed_count": len(multi_problem_bundles),
            "single_problem_assessment_count": len(single_problem_assessments),
            "multi_problem_selected_open_problem_count": sum(
                len(seed["open_problems"]) for seed in multi_problem_bundles
            ),
            "multi_problem_qed_outcome_counts": {
                key: outcomes[key]
                for key in ("proved", "refuted", "unresolved", "not_audited")
            },
            "multi_problem_bundle_proof_status_counts": {
                key: bundle_status_counts[key]
                for key in (
                    "all_selected_proved",
                    "contains_refuted_problem",
                    "audited_unresolved",
                    "not_fully_audited",
                )
            },
        },
        "multi_problem_bundles": multi_problem_bundles,
        "single_problem_assessments": single_problem_assessments,
    }


def _quote(text: str) -> list[str]:
    normalized = " ".join(text.split())
    return [f"> {normalized}" if normalized else "> _(not recorded)_"]


def render_markdown(catalog: dict[str, Any]) -> str:
    summary = catalog["summary"]
    outcome_counts = summary["multi_problem_qed_outcome_counts"]
    bundle_counts = summary["multi_problem_bundle_proof_status_counts"]
    lines = [
        "# Multi-problem sufficient raw seeds：Raw seed → Open problems → 证明结果",
        "",
        (
            "本目录的主体只收录当前 `sop_coverage_assessment/v1` 判定为 "
            "`sufficient`、且实际选择了至少两个同源 SOP capabilities 的 raw "
            "seed。它对应“多个 open problems 联合形成一个 paper-level thesis”的口径。"
        ),
        "",
        "流水线另外产生了 45 个只选择一个 SOP 的 `sufficient` 判定。它们说明 "
        "Coverage Architect 认为该单条结果覆盖了 anchor 下的 minimal novelty "
        "delta，不等同于已经独立确认“一道题完整覆盖原始 raw seed”。这些条目只放在文末附录，"
        "不计入多问题组合。",
        "",
        "覆盖充分性与证明成功也是两个不同判据。只有进入 100 题人工整理 handoff "
        "audit 的结果才标记为 `proved`、`refuted` 或 `unresolved`；仅存在 "
        "`proof.md` 而未进入该审计集合的条目标记为 `not_audited`。",
        "",
        "## 汇总",
        "",
        (
            "- Pipeline 标为 sufficient 的 assessment："
            f"**{summary['official_sufficient_assessment_count']}**"
        ),
        f"- 多问题 sufficient raw seeds：**{summary['multi_problem_raw_seed_count']}**",
        (
            "- 多问题 bundle 中的 open problems："
            f"**{summary['multi_problem_selected_open_problem_count']}**"
        ),
        (
            "- 单 SOP sufficient 判定（附录，不计为组合）："
            f"**{summary['single_problem_assessment_count']}**"
        ),
        (
            "- 入选问题的 QED 状态："
            f"**{outcome_counts['proved']} proved**, "
            f"**{outcome_counts['refuted']} refuted**, "
            f"**{outcome_counts['unresolved']} unresolved**, "
            f"**{outcome_counts['not_audited']} not audited**"
        ),
        (
            "- Raw-seed bundle 证明状态："
            f"**{bundle_counts['all_selected_proved']}** 组全部已证明，"
            f"**{bundle_counts['contains_refuted_problem']}** 组含被反驳组件，"
            f"**{bundle_counts['audited_unresolved']}** 组经审计但未解决，"
            f"**{bundle_counts['not_fully_audited']}** 组未完成全组件审计"
        ),
        "",
        "## 索引",
        "",
        "| # | Run | Domain / seed | Raw seed | Open problems | 整体证明状态 | 组件状态 |",
        "|---:|---|---|---|---:|---|---|",
    ]
    for index, seed in enumerate(catalog["multi_problem_bundles"], start=1):
        outcomes = ", ".join(
            problem["qed"]["audited_outcome"]
            for problem in seed["open_problems"]
        )
        title = seed["raw_seed_title"].replace("|", "\\|")
        lines.append(
            f"| {index} | `{seed['run']}` | `{seed['domain']}/{seed['seed_job']}` "
            f"| [{title}](#seed-{index}) | {len(seed['open_problems'])} | "
            f"`{seed['bundle_proof_status']}` | {outcomes} |"
        )

    lines.extend(["", "## 详细映射", ""])
    for index, seed in enumerate(catalog["multi_problem_bundles"], start=1):
        coverage_path = WORKSPACE / seed["coverage_assessment_file"]
        raw_seed_path = WORKSPACE / seed["raw_seed_file"]
        lines.extend(
            [
                f'<a id="seed-{index}"></a>',
                f"### {index}. {seed['raw_seed_title']}",
                "",
                f"- 血缘：`{seed['run']} / {seed['domain']} / {seed['seed_job']}`",
                f"- Raw-seed ID：`{seed['raw_seed_id']}`",
                f"- 整体证明状态：`{seed['bundle_proof_status']}`",
                "- 来源："
                + _markdown_link(MARKDOWN_OUTPUT, raw_seed_path, "raw seed")
                + " · "
                + _markdown_link(MARKDOWN_OUTPUT, coverage_path, "coverage assessment"),
                "",
                "**Raw seed 原文**",
                "",
                *_quote(seed["raw_conjecture"]),
                "",
                "**入选 open problems 与证明**",
                "",
            ]
        )
        for problem_index, problem in enumerate(seed["open_problems"], start=1):
            blind_path = WORKSPACE / problem["blind_problem_file"]
            assisted_path = WORKSPACE / problem["assisted_problem_file"]
            manifest_path = WORKSPACE / problem["manifest_file"]
            qed = problem["qed"]
            proof_path = WORKSPACE / qed["proof_file"]
            lines.extend(
                [
                    f"{problem_index}. **{problem['title']}** — `{problem['role']}`",
                    "",
                    "   目标：" + " ".join(problem["positive_target"].split()),
                    "",
                    "   问题："
                    + _markdown_link(MARKDOWN_OUTPUT, blind_path, "blind")
                    + " · "
                    + _markdown_link(MARKDOWN_OUTPUT, assisted_path, "assisted")
                    + " · "
                    + _markdown_link(MARKDOWN_OUTPUT, manifest_path, "manifest"),
                    "",
                ]
            )
            if qed["proof_file_exists"]:
                proof_text = _markdown_link(MARKDOWN_OUTPUT, proof_path, "proof.md")
            else:
                proof_text = "proof.md missing"
            outcome = qed["audited_outcome"]
            if outcome == "not_audited":
                outcome_note = "未进入人工整理的 outcome audit"
            else:
                outcome_note = f"人工整理结论：**{outcome}**"
            proof_links = [proof_text]
            if qed["proof_effort_summary_file"]:
                proof_links.append(
                    _markdown_link(
                        MARKDOWN_OUTPUT,
                        WORKSPACE / qed["proof_effort_summary_file"],
                        "proof effort summary",
                    )
                )
            if qed["error_proof_effort_summary_file"]:
                proof_links.append(
                    _markdown_link(
                        MARKDOWN_OUTPUT,
                        WORKSPACE / qed["error_proof_effort_summary_file"],
                        "error summary",
                    )
                )
            lines.extend(
                [
                    f"   证明：{' · '.join(proof_links)} — {outcome_note}。",
                    "",
                ]
            )
        lines.extend(
            [
                "**覆盖判定**",
                "",
                seed["coverage_reason"],
                "",
            ]
        )
        if seed["remaining_gaps"]:
            lines.extend(["剩余缺口：", ""])
            lines.extend(f"- {gap}" for gap in seed["remaining_gaps"])
            lines.append("")

    lines.extend(
        [
            "## 附录：单 SOP 的 sufficient 判定",
            "",
            (
                "下列 45 条来自流水线的 current coverage assessment，但每个 raw "
                "seed 只产生并选择了一条 Final SOP。它们不是本文主体所说的多问题组合。"
            ),
            "",
            "| Run | Domain / seed | Raw seed | Open problem | QED 状态 |",
            "|---|---|---|---|---|",
        ]
    )
    for seed in catalog["single_problem_assessments"]:
        problem = seed["open_problems"][0]
        title = seed["raw_seed_title"].replace("|", "\\|")
        problem_title = problem["title"].replace("|", "\\|")
        lines.append(
            f"| `{seed['run']}` | `{seed['domain']}/{seed['seed_job']}` | "
            f"{title} | {problem_title} | {problem['qed']['audited_outcome']} |"
        )

    return "\n".join(lines).rstrip() + "\n"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Fail if the checked-in Markdown or JSON differs from regenerated output.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    catalog = build_catalog()
    json_text = json.dumps(catalog, ensure_ascii=False, indent=2) + "\n"
    markdown_text = render_markdown(catalog)
    expected = {JSON_OUTPUT: json_text, MARKDOWN_OUTPUT: markdown_text}
    if args.check:
        stale = [
            path
            for path, content in expected.items()
            if not path.is_file() or path.read_text(encoding="utf-8") != content
        ]
        if stale:
            for path in stale:
                print(f"stale: {path}")
            return 1
        print(
            "catalog is current: "
            f"{catalog['summary']['multi_problem_raw_seed_count']} multi-problem "
            "raw seeds, "
            f"{catalog['summary']['multi_problem_selected_open_problem_count']} "
            "selected open problems"
        )
        return 0
    for path, content in expected.items():
        path.write_text(content, encoding="utf-8")
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
