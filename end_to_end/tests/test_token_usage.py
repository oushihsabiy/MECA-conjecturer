"""Tests for concurrent, transport-neutral token usage accounting."""

from __future__ import annotations

import json
import pathlib
from concurrent.futures import ThreadPoolExecutor

_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
from conjecturer.infrastructure.token_usage import (
    normalize_usage,
    record_token_usage,
    summarize_token_usage,
)


def test_normalize_usage_accepts_api_and_codex_shapes() -> None:
    assert normalize_usage(
        {
            "prompt_tokens": 11,
            "completion_tokens": 6,
            "prompt_tokens_details": {"cached_tokens": 4},
            "completion_tokens_details": {"reasoning_tokens": 2},
        }
    ) == {
        "input_tokens": 11,
        "cached_input_tokens": 4,
        "output_tokens": 6,
        "reasoning_output_tokens": 2,
        "total_tokens": 17,
    }
    assert normalize_usage(
        {"input_tokens": 12, "cached_input_tokens": 3, "output_tokens": 4}
    ) == {
        "input_tokens": 12,
        "cached_input_tokens": 3,
        "output_tokens": 4,
        "reasoning_output_tokens": None,
        "total_tokens": 16,
    }


def test_concurrent_jsonl_records_remain_parseable(tmp_path: pathlib.Path) -> None:
    usage_file = tmp_path / "token_usage.jsonl"

    def write(index: int) -> None:
        record_token_usage(
            {
                "transport": "codex_cli" if index % 2 else "openai_compatible_api",
                "stage": "pipeline",
                "role": f"role-{index}",
                "model": "test-model",
                "attempt": 1,
                "status": "succeeded",
                "raw_usage": {"input_tokens": index, "output_tokens": 1},
            },
            path=usage_file,
        )

    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(write, range(24)))

    records = [
        json.loads(line)
        for line in usage_file.read_text(encoding="utf-8").splitlines()
    ]
    assert len(records) == 24
    assert len({record["record_id"] for record in records}) == 24
    assert sum(record["input_tokens"] for record in records) == sum(range(24))


def test_summary_counts_known_tokens_and_missing_usage(tmp_path: pathlib.Path) -> None:
    usage_file = tmp_path / "token_usage.jsonl"
    summary_file = tmp_path / "token_usage_summary.json"
    record_token_usage(
        {
            "transport": "openai_compatible_api",
            "stage": "generation",
            "model": "model-a",
            "status": "succeeded",
            "raw_usage": {
                "input_tokens": 10,
                "output_tokens": 4,
                "cached_input_tokens": 2,
            },
        },
        path=usage_file,
    )
    record_token_usage(
        {
            "transport": "openai_compatible_api",
            "stage": "generation",
            "model": "model-a",
            "status": "failed",
            "raw_usage": None,
            "error_type": "HTTPError",
            "http_status": 524,
        },
        path=usage_file,
    )

    summary = summarize_token_usage(usage_file, output_path=summary_file)

    assert summary["record_count"] == 2
    assert summary["successful_record_count"] == 1
    assert summary["failed_record_count"] == 1
    assert summary["missing_usage_record_count"] == 1
    assert summary["totals"]["input_tokens"] == 10
    assert summary["totals"]["output_tokens"] == 4
    assert summary["totals"]["total_tokens"] == 14
    assert summary["by_stage"]["generation"]["record_count"] == 2
    assert json.loads(summary_file.read_text(encoding="utf-8")) == summary
