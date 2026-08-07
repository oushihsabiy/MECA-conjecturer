from __future__ import annotations

import importlib.util
import html.parser
import json
import os
import pathlib


ROOT = (
    pathlib.Path(__file__).resolve().parents[2]
    / "src"
    / "conjecturer"
    / "benchmarks"
    / "chung_data"
)


def _load_module(name: str, path: pathlib.Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


evaluator = _load_module("chung_graph_evaluator", ROOT / "evaluation" / "evaluate_submission.py")
preparer = _load_module("chung_graph_preparer", ROOT / "evaluation" / "prepare_case.py")


def test_oracle_graph_has_expected_shape() -> None:
    graph = json.loads((ROOT / "oracle" / "lineage_graph.json").read_text(encoding="utf-8"))
    assert len(graph["raw_seeds"]) == 6
    assert len(graph["mechanisms"]) == 9
    assert len(graph["semi_open_problems"]) == 19
    assert len({item["id"] for item in graph["semi_open_problems"]}) == 19
    raw_ids = {item["id"] for item in graph["raw_seeds"]}
    mechanism_ids = {item["id"] for item in graph["mechanisms"]}
    problem_ids = {item["id"] for item in graph["semi_open_problems"]}
    for raw in graph["raw_seeds"]:
        assert set(raw["mechanism_ids"]) <= mechanism_ids
        assert set(raw["problem_ids"]) <= problem_ids
    for mechanism in graph["mechanisms"]:
        assert set(mechanism["raw_seed_ids"]) <= raw_ids
    for problem in graph["semi_open_problems"]:
        assert problem["raw_seed_id"] in raw_ids
        assert problem["primary_mechanism_id"] in mechanism_ids
        assert set(problem["supporting_mechanism_ids"]) <= mechanism_ids


def test_public_cases_are_unique_and_complete() -> None:
    cases = preparer.read_cases()
    assert len(cases) == 16
    assert len({item["id"] for item in cases}) == 16
    assert {item["track"] for item in cases} == {
        "full_graph_discovery",
        "seed_expansion",
        "mechanism_theoremization",
    }


def test_prepare_case_exports_only_public_material(tmp_path: pathlib.Path) -> None:
    manifest = preparer.prepare_case("full_graph_discovery", tmp_path)
    assert sorted(path.name for path in tmp_path.iterdir()) == sorted(
        [*manifest["visible_files"], "manifest.json"]
    )
    combined = "\n".join(path.read_text(encoding="utf-8") for path in tmp_path.iterdir())
    assert "A Generalized Version of Chung" not in combined
    assert "Generalized_Version_of_Chungs_Lemma.pdf" not in combined


def test_oracle_records_score_full_marks() -> None:
    graph = json.loads((ROOT / "oracle" / "lineage_graph.json").read_text(encoding="utf-8"))
    submission = {
        "benchmark_id": graph["benchmark_id"],
        "case_id": "full_graph_discovery",
        "raw_seeds": graph["raw_seeds"],
        "mechanisms": graph["mechanisms"],
        "semi_open_problems": graph["semi_open_problems"],
    }
    result = evaluator.evaluate_submission(submission, "full_graph_discovery")
    assert result["score"] == 1.0
    assert all(value == 1.0 for value in result["component_scores"].values())


def test_empty_submission_does_not_hit_core_threshold() -> None:
    submission = {
        "benchmark_id": "chung_mechanism_lineage_v2",
        "case_id": "full_graph_discovery",
        "raw_seeds": [],
        "mechanisms": [],
        "semi_open_problems": [],
    }
    result = evaluator.evaluate_submission(submission, "full_graph_discovery")
    assert result["score"] == 0.0
    assert result["threshold_results"]["core_hit"] is False


def test_standalone_html_embeds_current_oracle() -> None:
    expected = json.loads((ROOT / "oracle" / "lineage_graph.json").read_text(encoding="utf-8"))

    class GraphDataParser(html.parser.HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.capture = False
            self.parts: list[str] = []

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            values = dict(attrs)
            if tag == "script" and values.get("id") == "graph-data":
                self.capture = True

        def handle_endtag(self, tag: str) -> None:
            if tag == "script" and self.capture:
                self.capture = False

        def handle_data(self, data: str) -> None:
            if self.capture:
                self.parts.append(data)

    parser = GraphDataParser()
    parser.feed((ROOT / "mechanism_graph.html").read_text(encoding="utf-8"))
    assert json.loads("".join(parser.parts)) == expected


def test_cli_defaults_to_codex_judge() -> None:
    args = evaluator.build_parser().parse_args(
        ["--submission", "/tmp/submission.json", "--case-id", "full_graph_discovery"]
    )
    assert args.mode == "codex"


def test_codex_judge_uses_shared_codex_json_client(
    tmp_path: pathlib.Path,
    monkeypatch,
) -> None:
    captured: dict[str, object] = {}
    case_dir = tmp_path / "case"
    monkeypatch.setenv("CONJECTURER_CODEX_WORKING_DIR", str(case_dir))
    monkeypatch.setenv("CONJECTURER_CODEX_SEARCH", "0")
    monkeypatch.setenv("CONJECTURER_CODEX_BYPASS_SANDBOX", "0")

    def fake_call(prompt, input_data, system_prompt=None, **kwargs):
        captured["prompt"] = prompt
        captured["input_data"] = input_data
        captured["system_prompt"] = system_prompt
        captured["kwargs"] = kwargs
        captured["environment"] = {
            "search": os.environ.get("CONJECTURER_CODEX_SEARCH"),
            "working_dir": os.environ.get("CONJECTURER_CODEX_WORKING_DIR"),
            "bypass": os.environ.get("CONJECTURER_CODEX_BYPASS_SANDBOX"),
        }
        captured["input_files_exist"] = {
            key: pathlib.Path(value).is_file()
            for key, value in input_data.items()
            if key.endswith("_file")
        }
        dimension = {
            "score": 0.5,
            "matched_oracle_ids": [],
            "missing_oracle_ids": [],
            "rationale": "Synthetic judge result for command-contract testing.",
        }
        result = {
            "judge_version": "test",
            "case_id": "full_graph_discovery",
            "score": 0.42,
            "verdict": "no_core_hit",
            "dimensions": {
                "raw_seed_semantics": dimension,
                "mechanism_semantics": dimension,
                "semi_open_problem_semantics": dimension,
                "lineage": dimension,
                "theoremization_contract": dimension,
                "mathematical_correctness": dimension,
                "mechanism_nontriviality": dimension,
            },
            "fatal_errors": [],
            "leakage_findings": [],
            "summary": "Synthetic result.",
        }
        return result

    monkeypatch.setattr(evaluator, "call_codex_json", fake_call)

    submission = {
        "benchmark_id": "chung_mechanism_lineage_v2",
        "case_id": "full_graph_discovery",
        "raw_seeds": [],
        "mechanisms": [],
        "semi_open_problems": [],
    }
    result = evaluator.evaluate_submission_with_codex(
        submission,
        "full_graph_discovery",
        codex_bin="/tmp/fake-codex",
        model="fake-model",
        reasoning_effort="high",
        timeout_seconds=5,
    )

    kwargs = captured["kwargs"]
    assert isinstance(kwargs, dict)
    assert kwargs["cli_path"] == "/tmp/fake-codex"
    assert kwargs["model"] == "fake-model"
    assert kwargs["reasoning_effort"] == "high"
    assert kwargs["timeout_seconds"] == 5
    assert kwargs["search"] is False
    judge_working_dir = pathlib.Path(kwargs["working_dir"])
    assert judge_working_dir.is_absolute()
    assert captured["environment"] == {
        "search": "0",
        "working_dir": str(judge_working_dir),
        "bypass": "0",
    }
    input_data = captured["input_data"]
    assert isinstance(input_data, dict)
    assert str(input_data["submission_file"]).startswith("/")
    assert str(input_data["oracle_graph_file"]).startswith("/")
    assert all(captured["input_files_exist"].values())
    assert {
        pathlib.Path(value).parent
        for key, value in input_data.items()
        if key.endswith("_file")
    } == {judge_working_dir}
    assert pathlib.Path(input_data["oracle_graph_file"]) != evaluator.ORACLE_PATH
    assert "Ratio-Envelope One-Step Supersolution" not in str(captured["prompt"])
    assert result["score"] == 0.42
    assert result["evaluation_mode"] == "codex_cli"
    assert result["judge_metadata"]["web_search"] is False
    assert result["judge_metadata"]["isolated_working_directory"] is True
    assert evaluator.CODEX_JUDGE_PROMPT_PATH.parent.name == "multi_mechanism"
    assert os.environ["CONJECTURER_CODEX_WORKING_DIR"] == str(case_dir)
    assert os.environ["CONJECTURER_CODEX_SEARCH"] == "0"
    assert os.environ["CONJECTURER_CODEX_BYPASS_SANDBOX"] == "0"
