#!/usr/bin/env python3
"""Materialize the 21 multi-problem paper-level bundles as a sibling tree."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from typing import Any


REPOSITORY = Path(__file__).resolve().parents[1]
WORKSPACE = REPOSITORY.parent
SOURCE_CATALOG = REPOSITORY / "Final_conjecture" / "sufficient_raw_seeds.json"
OUTPUT_ROOT = WORKSPACE / "conjecturer-explorer-refutation-paper-level-bundles"

BUNDLE_STATUS_LABELS = {
    "all_selected_proved": "全部入选问题均经人工审计为 proved",
    "contains_refuted_problem": "至少一个入选问题经人工审计为 refuted",
    "audited_unresolved": "全部入选问题已审计，但至少一个仍 unresolved",
    "not_fully_audited": "至少一个入选问题尚未进入人工 outcome audit",
}

OUTCOME_LABELS = {
    "proved": "人工整理结果为 proved；proof.md 可作为证明文本阅读。",
    "refuted": "人工整理结果为 refuted；proof.md 给出的是反驳方向的解决。",
    "unresolved": "人工整理结果为 unresolved；proof.md 是未完成的证明尝试。",
    "not_audited": (
        "存在 QED proof.md，但未进入人工整理的 100 题 outcome audit，"
        "不能据文件存在推断证明成功。"
    ),
}


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def _source_path(value: str) -> Path:
    path = WORKSPACE / value
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


def _quote(value: str) -> str:
    normalized = " ".join(value.split())
    return f"> {normalized}" if normalized else "> _(原始陈述未记录)_"


def _bundle_directory(index: int, seed: dict[str, Any]) -> str:
    return f"{index:02d}__{seed['domain']}__{seed['seed_job']}"


def _problem_directory(index: int) -> str:
    return f"open_problem_{index:02d}"


def _bundle_readme(index: int, seed: dict[str, Any]) -> str:
    status = seed["bundle_proof_status"]
    lines = [
        f"# {index}. {seed['raw_seed_title']}",
        "",
        "## 导航",
        "",
        "- [Raw seed 原文](RAW_SEED.md)",
    ]
    for problem_index, problem in enumerate(seed["open_problems"], start=1):
        directory = _problem_directory(problem_index)
        lines.append(
            f"- [Open problem {problem_index}：{problem['title']}]({directory}/README.md)"
        )
    lines.extend(
        [
            "",
            "## 组合概览",
            "",
            f"- Run：`{seed['run']}`",
            f"- Domain / seed：`{seed['domain']} / {seed['seed_job']}`",
            f"- Raw-seed ID：`{seed['raw_seed_id']}`",
            f"- 整体证明状态：`{status}`",
            f"- 状态解释：{BUNDLE_STATUS_LABELS[status]}",
            "",
            "## Raw seed → Open problems → Paper-level thesis",
            "",
            f"**Raw seed：** {seed['raw_seed_title']}",
            "",
        ]
    )
    for problem_index, problem in enumerate(seed["open_problems"], start=1):
        lines.extend(
            [
                f"{problem_index}. **{problem['title']}**",
                f"   - 组合角色：`{problem['role']}`",
                f"   - QED 状态：`{problem['qed']['audited_outcome']}`",
                f"   - 目标：{' '.join(problem['positive_target'].split())}",
                "",
            ]
        )
    lines.extend(
        [
            "**联合覆盖判定：**",
            "",
            seed["coverage_reason"],
            "",
            "## 已覆盖的 raw-seed 方面",
            "",
        ]
    )
    lines.extend(
        f"- {aspect}" for aspect in seed.get("covered_raw_seed_aspects", [])
    )
    if seed.get("remaining_gaps"):
        lines.extend(["", "## 剩余缺口", ""])
        lines.extend(f"- {gap}" for gap in seed["remaining_gaps"])
    if seed.get("strongest_objection"):
        lines.extend(
            [
                "",
                "## 最强保留意见",
                "",
                seed["strongest_objection"],
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def _raw_seed_markdown(seed: dict[str, Any]) -> str:
    return (
        f"# Raw seed：{seed['raw_seed_title']}\n\n"
        f"- ID：`{seed['raw_seed_id']}`\n"
        f"- Run：`{seed['run']}`\n"
        f"- Domain / seed：`{seed['domain']} / {seed['seed_job']}`\n"
        f"- 原始数据文件：`{seed['raw_seed_file']}`\n"
        f"- Coverage assessment：`{seed['coverage_assessment_file']}`\n\n"
        "## 原始陈述\n\n"
        f"{_quote(seed['raw_conjecture'])}\n\n"
        "## 使用说明\n\n"
        "该 raw seed 是两道入选 open problems 的共同研究来源。组合是否充分采用"
        "原始 `sop_coverage_assessment/v1` 的判定；本目录没有重新改写数学陈述。\n"
    )


def _problem_readme(
    problem_index: int, problem: dict[str, Any], seed: dict[str, Any]
) -> str:
    qed = problem["qed"]
    outcome = qed["audited_outcome"]
    lines = [
        f"# Open problem {problem_index}：{problem['title']}",
        "",
        f"- 所属 raw seed：[{seed['raw_seed_title']}](../README.md)",
        f"- 组合角色：`{problem['role']}`",
        f"- Capability ID：`{problem['capability_id']}`",
        f"- Manifest proof status：`{problem['manifest_proof_status']}`",
        f"- QED outcome：`{outcome}`",
        "",
        "## 目标",
        "",
        " ".join(problem["positive_target"].split()),
        "",
        "## 文件",
        "",
        "- [Blind problem](problem.md)",
        "- [Blind problem LaTeX](problem.tex)",
        "- [Assisted problem](assisted_problem.md)",
        "- [Assisted problem LaTeX](assisted_problem.tex)",
        "- [Source manifest](source_manifest.json)",
        "- [QED proof / proof attempt](proof.md)",
    ]
    if qed["proof_effort_summary_file"]:
        lines.append("- [Proof effort summary](proof_effort_summary.md)")
    if qed["error_proof_effort_summary_file"]:
        lines.append("- [Error proof effort summary](error_proof_effort_summary.md)")
    lines.extend(
        [
            "",
            "## 证明状态说明",
            "",
            OUTCOME_LABELS[outcome],
            "",
            "`manifest_proof_status=open` 是原始 open-problem 投影状态；QED outcome "
            "来自后续 proof run 的人工整理，两者属于不同阶段。",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def _top_readme(catalog: dict[str, Any]) -> str:
    bundles = catalog["multi_problem_bundles"]
    counts = catalog["summary"]["multi_problem_bundle_proof_status_counts"]
    lines = [
        "# Paper-level open-problem bundles",
        "",
        "这里逐组整理了 21 个由两道同源 open problems 组成的 paper-level raw-seed bundle。",
        "每个编号目录都是自包含的阅读单元，包含 raw seed、两道题、QED proof/attempt 与证明状态。",
        "",
        "## 统计",
        "",
        f"- Bundle 数量：**{len(bundles)}**",
        f"- Open problems：**{sum(len(seed['open_problems']) for seed in bundles)}**",
        f"- 全部组件已证明：**{counts['all_selected_proved']}**",
        f"- 含被反驳组件：**{counts['contains_refuted_problem']}**",
        f"- 全部已审计但仍未解决：**{counts['audited_unresolved']}**",
        f"- 尚未完成全组件审计：**{counts['not_fully_audited']}**",
        "",
        "## 状态口径",
        "",
        "- `all_selected_proved`：两道入选题均在人工 outcome audit 中标为 proved。",
        "- `contains_refuted_problem`：至少一道入选题被 refuted，原正向组合不能按原样成立。",
        "- `audited_unresolved`：两道题均进入人工审计，但至少一道 unresolved。",
        "- `not_fully_audited`：至少一道题虽有 proof.md，却未进入人工 outcome audit。",
        "",
        "## 目录",
        "",
        "| # | Domain / seed | Raw seed | 整体证明状态 | 组件状态 |",
        "|---:|---|---|---|---|",
    ]
    for index, seed in enumerate(bundles, start=1):
        directory = _bundle_directory(index, seed)
        outcomes = ", ".join(
            problem["qed"]["audited_outcome"]
            for problem in seed["open_problems"]
        )
        title = seed["raw_seed_title"].replace("|", "\\|")
        lines.append(
            f"| {index} | `{seed['domain']}/{seed['seed_job']}` | "
            f"[{title}]({directory}/README.md) | "
            f"`{seed['bundle_proof_status']}` | {outcomes} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def build_plan() -> tuple[dict[Path, str], dict[Path, Path]]:
    catalog = _read_json(SOURCE_CATALOG)
    if catalog.get("schema_version") != "sufficient_raw_seed_catalog/v2":
        raise ValueError("regenerate sufficient_raw_seeds.json with schema v2 first")
    bundles = catalog.get("multi_problem_bundles")
    if not isinstance(bundles, list) or len(bundles) != 21:
        raise ValueError(f"expected 21 multi-problem bundles, found {len(bundles or [])}")

    text_outputs: dict[Path, str] = {
        OUTPUT_ROOT / "README.md": _top_readme(catalog),
        OUTPUT_ROOT / "catalog.json": json.dumps(
            {
                "schema_version": "paper_level_open_problem_bundles/v1",
                "source_catalog": str(SOURCE_CATALOG.relative_to(WORKSPACE)),
                "summary": catalog["summary"],
                "bundles": bundles,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
    }
    copy_outputs: dict[Path, Path] = {}
    for bundle_index, seed in enumerate(bundles, start=1):
        bundle_root = OUTPUT_ROOT / _bundle_directory(bundle_index, seed)
        text_outputs[bundle_root / "README.md"] = _bundle_readme(
            bundle_index, seed
        )
        text_outputs[bundle_root / "RAW_SEED.md"] = _raw_seed_markdown(seed)
        for problem_index, problem in enumerate(seed["open_problems"], start=1):
            problem_root = bundle_root / _problem_directory(problem_index)
            text_outputs[problem_root / "README.md"] = _problem_readme(
                problem_index, problem, seed
            )
            blind = _source_path(problem["blind_problem_file"])
            assisted = _source_path(problem["assisted_problem_file"])
            copy_outputs[problem_root / "problem.md"] = blind
            copy_outputs[problem_root / "problem.tex"] = blind.with_suffix(".tex")
            copy_outputs[problem_root / "assisted_problem.md"] = assisted
            copy_outputs[problem_root / "assisted_problem.tex"] = assisted.with_suffix(
                ".tex"
            )
            copy_outputs[problem_root / "source_manifest.json"] = _source_path(
                problem["manifest_file"]
            )
            qed = problem["qed"]
            copy_outputs[problem_root / "proof.md"] = _source_path(qed["proof_file"])
            if qed["proof_effort_summary_file"]:
                copy_outputs[problem_root / "proof_effort_summary.md"] = _source_path(
                    qed["proof_effort_summary_file"]
                )
            if qed["error_proof_effort_summary_file"]:
                copy_outputs[
                    problem_root / "error_proof_effort_summary.md"
                ] = _source_path(qed["error_proof_effort_summary_file"])
    for source in copy_outputs.values():
        if not source.is_file():
            raise FileNotFoundError(source)
    return text_outputs, copy_outputs


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check that the sibling directory exactly matches the source catalog.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    text_outputs, copy_outputs = build_plan()
    if args.check:
        stale: list[Path] = []
        for target, content in text_outputs.items():
            if not target.is_file() or target.read_text(encoding="utf-8") != content:
                stale.append(target)
        for target, source in copy_outputs.items():
            if not target.is_file() or target.read_bytes() != source.read_bytes():
                stale.append(target)
        if stale:
            for path in stale:
                print(f"stale: {path}")
            return 1
        print(
            f"bundle directory is current: {len(text_outputs)} rendered files, "
            f"{len(copy_outputs)} copied source artifacts"
        )
        return 0

    for target, content in text_outputs.items():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    for target, source in copy_outputs.items():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    print(
        f"wrote {OUTPUT_ROOT}: {len(text_outputs)} rendered files, "
        f"{len(copy_outputs)} copied source artifacts"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
