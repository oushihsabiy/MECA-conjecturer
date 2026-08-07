"""Runtime integration tests for retrieval policy, tracing, and evidence safety."""

from __future__ import annotations

import json
import pathlib

import pytest

_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
from conjecturer.infrastructure import llm


def _policy(
    tmp_path: pathlib.Path,
    *,
    mode: str,
) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path, pathlib.Path]:
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    source = corpus / "theorem.md"
    source.write_text("# Theorem\nVerified statement.\n", encoding="utf-8")
    policy = tmp_path / "retrieval_policy.json"
    policy.write_text(
        json.dumps(
            {
                "schema_version": "retrieval_policy/v1",
                "mode": mode,
                "corpus_root": str(corpus.resolve()),
                "corpus_hash": "corpus-hash",
                "policy_hash": "policy-hash",
            }
        ),
        encoding="utf-8",
    )
    return policy, tmp_path / "retrieval.sqlite", tmp_path / "events.jsonl", source


@pytest.mark.parametrize(
    ("mode", "expected_search"),
    [("pack_only", False), ("frozen_corpus", False), ("open_web", True)],
)
def test_policy_controls_search_and_retrieval_report_is_stripped(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    expected_search: bool,
) -> None:
    policy, index, trace, source = _policy(tmp_path, mode=mode)
    captured: dict = {}

    def fake_call(prompt, payload, system_prompt, *, search=None):
        captured.update({"payload": payload, "search": search})
        return {
            "evidence_ledger": [
                {
                    "claim": "verified statement",
                    "status": "source_proven",
                    "source_refs": [f"{source.resolve()}#L2"],
                    "limits": "",
                }
            ],
            "_retrieval": {
                "searched": True,
                "goal": "verify the theorem",
                "queries": ["verified statement"],
                "sources": [
                    {
                        "locator": f"{source.resolve()}#L2",
                        "relation": "covers",
                        "evidence_level": "full_text",
                        "supported_claim": "verified statement",
                    }
                ],
                "remaining_uncertainty": [],
            },
        }

    monkeypatch.setattr(llm, "call_codex_json", fake_call)
    result = llm.call_llm(
        "Task",
        {
            "stage": "mechanism",
            "record_id": "M1",
            "memory_files": {
                "run_memory": str(tmp_path / "memory.jsonl"),
                "retrieval_policy_file": str(policy),
                "retrieval_index_file": str(index),
                "retrieval_trace_file": str(trace),
            },
        },
        "You are a test role.",
    )

    assert captured["search"] is expected_search
    assert captured["payload"]["retrieval_policy_file"] == str(policy.resolve())
    assert "retrieval_policy_file" not in captured["payload"]["memory_files"]
    assert "_retrieval" not in result
    assert result["evidence_ledger"][0]["status"] == "source_proven"
    event = json.loads(trace.read_text(encoding="utf-8"))
    assert event["reported"] is True
    assert event["mode"] == mode
    assert event["queries"] == ["verified statement"]
    assert event["downgraded_source_proven"] == []


def test_retrieval_trace_does_not_mutate_model_owned_claim_status(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    policy, _, trace, source = _policy(tmp_path, mode="open_web")
    responses = iter(
        [
            {
                "evidence_ledger": [
                    {
                        "claim": "abstract claim",
                        "status": "source_proven",
                        "source_refs": [str(source.resolve())],
                    }
                ],
                "_retrieval": {
                    "searched": True,
                    "queries": ["abstract claim"],
                    "sources": [
                        {
                            "locator": str(source.resolve()),
                            "relation": "partial",
                            "evidence_level": "abstract_only",
                            "supported_claim": "abstract claim",
                        }
                    ],
                },
            },
            {
                "evidence_ledger": [
                    {
                        "claim": "unreported claim",
                        "status": "source_proven",
                        "source_refs": [str(source.resolve())],
                    }
                ]
            },
        ]
    )

    monkeypatch.setattr(
        llm,
        "call_codex_json",
        lambda *args, **kwargs: next(responses),
    )
    payload = {
        "stage": "raw_seed",
        "retrieval_policy_file": str(policy),
        "retrieval_trace_file": str(trace),
    }

    abstract_result = llm.call_llm("Task", payload)
    missing_result = llm.call_llm("Task", payload)

    assert abstract_result["evidence_ledger"][0]["status"] == "source_proven"
    assert missing_result["evidence_ledger"][0]["status"] == "source_proven"
    events = [
        json.loads(line)
        for line in trace.read_text(encoding="utf-8").splitlines()
    ]
    assert events[0]["sources"] == [
        {
            "locator": str(source.resolve()),
            "relation": "partial",
            "evidence_level": "abstract_only",
            "supported_claim": "abstract claim",
        }
    ]
    assert "evidence_receipt" not in events[0]["sources"][0]
    assert events[0]["downgraded_source_proven"] == []
    assert events[1]["reported"] is False
    assert "retrieval report was not provided" in events[1]["validation_errors"]


def test_runtime_role_receives_only_relevant_artifact_paths() -> None:
    payload = {
        "artifact_files": {
            "raw_seeds": "/tmp/raw.jsonl",
            "target_anchors": "/tmp/anchors.jsonl",
            "research_candidates": "/tmp/candidates.jsonl",
            "joint_mechanisms": "/tmp/joint.jsonl",
            "joint_coverage_assessments": "/tmp/coverage.jsonl",
            "candidate_challenges": "/tmp/challenges.jsonl",
            "mechanism_bundles": "/tmp/legacy-bundles.jsonl",
            "paper_level_conjectures": "/tmp/papers.jsonl",
            "repair_contract": "/tmp/repair.json",
        }
    }

    minimized = llm._minimize_artifact_files(
        payload,
        role_key="mechanism_frontier_explorer",
    )

    assert set(minimized["artifact_files"]) == {
        "raw_seeds",
        "target_anchors",
        "research_candidates",
        "joint_mechanisms",
        "joint_coverage_assessments",
        "candidate_challenges",
        "repair_contract",
    }
    assert payload["artifact_files"]["paper_level_conjectures"] == "/tmp/papers.jsonl"


def test_scholar_only_role_fails_closed_without_retrieval_report(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    policy = tmp_path / "retrieval_policy.json"
    trace = tmp_path / "events.jsonl"
    policy.write_text(
        json.dumps(
            {
                "schema_version": "retrieval_policy/v1",
                "mode": "scholar_only",
                "corpus_hash": "corpus-hash",
                "policy_hash": "policy-hash",
                "scholar_api": {"base_url": "https://scholar.example"},
            }
        ),
        encoding="utf-8",
    )
    calls = 0

    def missing_report(*args, **kwargs):
        nonlocal calls
        calls += 1
        return {"ok": True}

    monkeypatch.setattr(llm, "call_codex_json", missing_report)

    with pytest.raises(llm.RetrievalPolicyError, match="retrieval report"):
        llm.call_llm(
            "Task",
            {
                "stage": "raw_seed",
                "retrieval_policy_file": str(policy),
                "retrieval_trace_file": str(trace),
                "skill_reference_files": ["/skills/literature_web_search.md"],
            },
            role_key="raw_seed_generate",
        )

    events = [json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines()]
    assert calls == 2
    assert len(events) == 2
    assert all(event["call_status"] == "rejected" for event in events)


def test_scholar_only_role_repairs_missing_retrieval_report_once(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    policy = tmp_path / "retrieval_policy.json"
    trace = tmp_path / "events.jsonl"
    policy.write_text(
        json.dumps(
            {
                "schema_version": "retrieval_policy/v1",
                "mode": "scholar_only",
                "corpus_hash": "corpus-hash",
                "policy_hash": "policy-hash",
                "scholar_api": {"base_url": "https://scholar.example"},
            }
        ),
        encoding="utf-8",
    )
    responses = iter(
        [
            {"ok": True},
            {
                "ok": True,
                "_retrieval": {
                    "searched": True,
                    "queries": ["proximal theorem boundary"],
                    "sources": [
                        {
                            "paper_key": "paper-1",
                            "relation": "partial",
                            "evidence_level": "theorem_or_proof",
                            "supported_claim": "A nearby theorem uses stronger assumptions.",
                        }
                    ],
                    "remaining_uncertainty": [],
                },
            },
        ]
    )
    monkeypatch.setattr(llm, "call_codex_json", lambda *args, **kwargs: next(responses))

    result = llm.call_llm(
        "Task",
        {
            "stage": "raw_seed",
            "retrieval_policy_file": str(policy),
            "retrieval_trace_file": str(trace),
            "skill_reference_files": ["/skills/literature_web_search.md"],
        },
        role_key="raw_seed_generate",
    )

    assert result == {"ok": True}
    events = [json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines()]
    assert [event["call_status"] for event in events] == ["rejected", "succeeded"]


def test_scholar_only_source_role_builds_locator_from_reported_paper_key(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    policy = tmp_path / "retrieval_policy.json"
    trace = tmp_path / "events.jsonl"
    policy.write_text(
        json.dumps(
            {
                "schema_version": "retrieval_policy/v1",
                "mode": "scholar_only",
                "corpus_hash": "corpus-hash",
                "policy_hash": "policy-hash",
                "scholar_api": {
                    "base_url": "https://scholar.example",
                    "allowed_l2_domain_ids": [40],
                },
            }
        ),
        encoding="utf-8",
    )
    paper_key = "837_813261212266528769_10.1137%2F120864660"
    locator = (
        "https://scholar.example/api/search/papers/"
        "837_813261212266528769_10.1137%252F120864660"
    )
    monkeypatch.setattr(
        llm,
        "call_codex_json",
        lambda *args, **kwargs: {
            "ok": True,
            "_retrieval": {
                "searched": True,
                "queries": ["proximal theorem"],
                "sources": [
                    {
                        "paper_key": paper_key,
                        "locator": "https://wrong.example/api/papers/not-used",
                        "relation": "covers",
                        "evidence_level": "theorem_or_proof",
                        "supported_claim": "the source claim",
                    }
                ],
            },
        },
    )
    result = llm.call_llm(
        "Task",
        {
            "stage": "raw_seed",
            "retrieval_policy_file": str(policy),
            "retrieval_trace_file": str(trace),
            "skill_reference_files": ["/skills/literature_web_search.md"],
        },
        role_key="raw_seed_generate",
    )

    assert result["ok"] is True
    event = json.loads(trace.read_text(encoding="utf-8"))
    assert event["sources"][0]["paper_key"] == paper_key
    assert event["sources"][0]["locator"] == locator
    assert "evidence_receipt" not in event["sources"][0]
    assert event["call_status"] == "succeeded"


def test_scholar_only_source_role_rejects_locator_without_paper_key(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    policy = tmp_path / "retrieval_policy.json"
    trace = tmp_path / "events.jsonl"
    policy.write_text(
        json.dumps(
            {
                "schema_version": "retrieval_policy/v1",
                "mode": "scholar_only",
                "corpus_hash": "corpus-hash",
                "policy_hash": "policy-hash",
                "scholar_api": {"base_url": "https://scholar.example"},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        llm,
        "call_codex_json",
        lambda *args, **kwargs: {
            "ok": True,
            "_retrieval": {
                "searched": True,
                "queries": ["proximal theorem"],
                "sources": [
                    {
                        "locator": "https://scholar.example/api/search/papers/paper-1",
                        "relation": "covers",
                        "evidence_level": "theorem_or_proof",
                        "supported_claim": "the source claim",
                    }
                ],
            },
        },
    )

    with pytest.raises(llm.RetrievalPolicyError, match="paper_key"):
        llm.call_llm(
            "Task",
            {
                "stage": "raw_seed",
                "retrieval_policy_file": str(policy),
                "retrieval_trace_file": str(trace),
                "skill_reference_files": ["/skills/literature_web_search.md"],
            },
            role_key="raw_seed_generate",
        )

    events = [
        json.loads(line)
        for line in trace.read_text(encoding="utf-8").splitlines()
    ]
    assert len(events) == 2
    assert all(event["sources"][0]["paper_key"] == "" for event in events)
    assert all(event["sources"][0]["locator"] == "" for event in events)
    assert all(
        "sources[0].paper_key is required" in event["validation_errors"]
        for event in events
    )


def test_full_text_trace_is_recorded_without_receipt_gating(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    policy, _, trace, source = _policy(tmp_path, mode="frozen_corpus")
    monkeypatch.setattr(
        llm,
        "call_codex_json",
        lambda *args, **kwargs: {
            "evidence_ledger": [
                {
                    "claim": "imprecise source claim",
                    "status": "source_proven",
                    "source_refs": [str(source.resolve())],
                }
            ],
            "_retrieval": {
                "searched": True,
                "sources": [
                    {
                        "locator": str(source.resolve()),
                        "relation": "covers",
                        "evidence_level": "full_text",
                        "supported_claim": "imprecise source claim",
                    }
                ],
            },
        },
    )

    result = llm.call_llm(
        "Task",
        {
            "stage": "mechanism",
            "retrieval_policy_file": str(policy),
            "retrieval_trace_file": str(trace),
        },
    )

    assert result["evidence_ledger"][0]["status"] == "source_proven"
    event = json.loads(trace.read_text(encoding="utf-8"))
    assert event["sources"][0]["locator"] == str(source.resolve())
    assert event["sources"][0]["evidence_level"] == "full_text"
    assert "evidence_receipt" not in event["sources"][0]
    assert event["validation_errors"] == []


def test_role_profile_is_forwarded_and_recorded_in_trace(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    policy, _, trace, _ = _policy(tmp_path, mode="pack_only")
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "codex": {
                    "model": "global-model",
                    "reasoning_effort": "high",
                    "profiles": {
                        "architect": {
                            "model": "gpt-5.6-sol",
                            "reasoning_effort": "xhigh",
                        }
                    },
                    "role_profiles": {"frontier_architect": "architect"},
                }
            }
        ),
        encoding="utf-8",
    )
    captured: dict = {}

    def fake_call(prompt, payload, system_prompt, **options):
        del prompt, payload, system_prompt
        captured.update(options)
        return {"ok": True, "_retrieval": {"searched": False}}

    monkeypatch.setenv("CONJECTURER_CONFIG_PATH", str(config))
    llm.invalidate_config_cache()
    monkeypatch.setattr(llm, "call_codex_json", fake_call)
    llm.call_llm(
        "Task",
        {
            "stage": "research_frontier_item",
            "retrieval_policy_file": str(policy),
            "retrieval_trace_file": str(trace),
        },
        role_key="frontier_architect",
    )

    assert captured["model"] == "gpt-5.6-sol"
    assert captured["reasoning_effort"] == "xhigh"
    event = json.loads(trace.read_text(encoding="utf-8"))
    assert event["role_key"] == "frontier_architect"
    assert event["profile"] == "architect"
    assert event["model"] == "gpt-5.6-sol"
    assert event["reasoning_effort"] == "xhigh"


def test_failed_model_call_is_still_counted_in_trace(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    policy, _, trace, _ = _policy(tmp_path, mode="pack_only")
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "codex": {
                    "model": "gpt-5.5",
                    "reasoning_effort": "xhigh",
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("CONJECTURER_CONFIG_PATH", str(config))
    llm.invalidate_config_cache()

    def fail_call(*args, **kwargs):
        del args, kwargs
        raise TimeoutError("fixture timeout")

    monkeypatch.setattr(llm, "call_codex_json", fail_call)
    with pytest.raises(TimeoutError, match="fixture timeout"):
        llm.call_llm(
            "Task",
            {
                "stage": "semi_open_problem",
                "retrieval_policy_file": str(policy),
                "retrieval_trace_file": str(trace),
            },
            role_key="semi_open_compose",
        )

    event = json.loads(trace.read_text(encoding="utf-8"))
    assert event["call_status"] == "failed"
    assert event["error_type"] == "TimeoutError"
    assert event["role_key"] == "semi_open_compose"
    assert event["model"] == "gpt-5.5"
    assert event["reasoning_effort"] == "xhigh"
