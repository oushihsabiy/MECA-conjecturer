"""Unit tests for the dependency-free direct API transport."""

from __future__ import annotations

import json
import io
import pathlib
import urllib.error

_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
from conjecturer.infrastructure import openai_compatible_client as client


def test_responses_request_and_output_parsing() -> None:
    body = client._request_body(
        wire_api="responses",
        model="test-model",
        system_prompt="system",
        user_prompt="user",
        reasoning_effort="high",
        temperature=None,
        max_output_tokens=100,
        stream=True,
    )
    payload = {
        "output": [
            {
                "type": "message",
                "content": [
                    {"type": "output_text", "text": "```json\n{\"ok\": true}\n```"}
                ],
            }
        ]
    }

    assert body["reasoning"] == {"effort": "high"}
    assert body["stream"] is True
    assert "temperature" not in body
    assert client._parse_json_object(client._response_text(payload, "responses")) == {
        "ok": True
    }


def test_chat_completion_request_and_output_parsing() -> None:
    body = client._request_body(
        wire_api="chat_completions",
        model="test-model",
        system_prompt="system",
        user_prompt="user",
        reasoning_effort="medium",
        temperature=0.2,
        max_output_tokens=100,
        stream=True,
    )
    payload = {
        "choices": [{"message": {"content": json.dumps({"ok": True})}}]
    }

    assert body["reasoning_effort"] == "medium"
    assert body["stream"] is True
    assert body["stream_options"] == {"include_usage": True}
    assert body["temperature"] == 0.2
    assert client._parse_json_object(
        client._response_text(payload, "chat_completions")
    ) == {"ok": True}


def test_endpoint_accepts_v1_root_or_complete_endpoint() -> None:
    assert client._endpoint("https://relay.invalid/v1", "responses") == (
        "https://relay.invalid/v1/responses"
    )
    assert client._endpoint(
        "https://relay.invalid/v1/chat/completions",
        "chat_completions",
    ) == "https://relay.invalid/v1/chat/completions"


class _FakeResponse:
    def __init__(self, lines: list[bytes]):
        self._lines = lines

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def __iter__(self):
        return iter(self._lines)

    def read(self) -> bytes:
        return b"".join(self._lines)


def _sse_event(value: dict) -> list[bytes]:
    return [f"data: {json.dumps(value)}\n".encode(), b"\n"]


def test_responses_sse_deltas_are_joined_incrementally() -> None:
    lines = [b": keep-alive\n", b"\n"]
    lines += _sse_event(
        {"type": "response.output_text.delta", "delta": '{"ok":'}
    )
    lines += _sse_event(
        {"type": "response.output_text.delta", "delta": " true}"}
    )
    lines += [b"data: [DONE]\n", b"\n"]

    text = client._stream_or_json_response_text(_FakeResponse(lines), "responses")

    assert client._parse_json_object(text) == {"ok": True}


def test_chat_completion_sse_deltas_are_joined_incrementally() -> None:
    lines = _sse_event({"choices": [{"delta": {"content": '{"ok":'}}]})
    lines += _sse_event({"choices": [{"delta": {"content": " true}"}}]})
    lines += [b"data: [DONE]\n", b"\n"]

    text = client._stream_or_json_response_text(
        _FakeResponse(lines),
        "chat_completions",
    )

    assert client._parse_json_object(text) == {"ok": True}


def test_streaming_request_falls_back_to_plain_json(monkeypatch) -> None:
    captured: dict = {}
    payload = {"output_text": json.dumps({"ok": True})}

    def fake_urlopen(request, timeout):
        captured.update(json.loads(request.data.decode("utf-8")))
        return _FakeResponse([json.dumps(payload).encode("utf-8")])

    monkeypatch.setattr(client.urllib.request, "urlopen", fake_urlopen)

    result = client.call_openai_compatible_json(
        base_url="https://relay.invalid/v1",
        api_key="not-real",
        model="test-model",
        system_prompt="system",
        user_prompt="user",
        max_retries=1,
        stream=True,
    )

    assert captured["stream"] is True
    assert result == {"ok": True}


def test_responses_sse_usage_is_written_to_audit_log(
    tmp_path: pathlib.Path,
    monkeypatch,
) -> None:
    usage_file = tmp_path / "token_usage.jsonl"
    lines = _sse_event(
        {"type": "response.output_text.delta", "delta": '{"ok": true}'}
    )
    lines += _sse_event(
        {
            "type": "response.completed",
            "response": {
                "output_text": '{"ok": true}',
                "usage": {
                    "input_tokens": 20,
                    "output_tokens": 7,
                    "total_tokens": 27,
                    "input_tokens_details": {"cached_tokens": 5},
                    "output_tokens_details": {"reasoning_tokens": 3},
                },
            },
        }
    )
    lines += [b"data: [DONE]\n", b"\n"]

    monkeypatch.setattr(
        client.urllib.request,
        "urlopen",
        lambda request, timeout: _FakeResponse(lines),
    )
    result = client.call_openai_compatible_json(
        base_url="https://relay.invalid/v1",
        api_key="not-real",
        model="test-model",
        system_prompt="system",
        user_prompt="user",
        max_retries=1,
        usage_context={
            "usage_file": str(usage_file),
            "stage": "generation",
            "role": "baseline",
        },
    )

    assert result == {"ok": True}
    record = json.loads(usage_file.read_text(encoding="utf-8"))
    assert record["transport"] == "openai_compatible_api"
    assert record["stage"] == "generation"
    assert record["role"] == "baseline"
    assert record["input_tokens"] == 20
    assert record["cached_input_tokens"] == 5
    assert record["output_tokens"] == 7
    assert record["reasoning_output_tokens"] == 3
    assert record["total_tokens"] == 27


def test_cloudflare_524_is_retried_and_reports_actual_attempts(
    tmp_path: pathlib.Path,
    monkeypatch,
) -> None:
    attempts = 0
    usage_file = tmp_path / "token_usage.jsonl"

    def fake_urlopen(request, timeout):
        nonlocal attempts
        attempts += 1
        raise urllib.error.HTTPError(
            request.full_url,
            524,
            "timeout",
            {"Retry-After": "0"},
            io.BytesIO(b'{"retry_after": 0}'),
        )

    monkeypatch.setattr(client.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(client.time, "sleep", lambda value: None)

    try:
        client.call_openai_compatible_json(
            base_url="https://relay.invalid/v1",
            api_key="not-real",
            model="test-model",
            system_prompt="system",
            user_prompt="user",
            max_retries=3,
            usage_context={"usage_file": str(usage_file), "stage": "generation"},
        )
    except client.DirectAPIError as exc:
        assert "after 3 attempt(s)" in str(exc)
    else:
        raise AssertionError("524 retries should end in DirectAPIError")
    assert attempts == 3
    records = [
        json.loads(line)
        for line in usage_file.read_text(encoding="utf-8").splitlines()
    ]
    assert [record["attempt"] for record in records] == [1, 2, 3]
    assert all(record["status"] == "failed" for record in records)
    assert all(record["http_status"] == 524 for record in records)
    assert all(record["usage_available"] is False for record in records)
