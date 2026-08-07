"""Direct OpenAI-compatible JSON client with no Codex CLI dependency."""

from __future__ import annotations

import http.client
import json
import random
import re
import time
import urllib.error
import urllib.request
from typing import Any

from .token_usage import record_token_usage

_MAX_STREAM_CHARS = 16 * 1024 * 1024
_RETRYABLE_HTTP_CODES = {408, 409, 429, 500, 502, 503, 504, 520, 522, 524}


class DirectAPIError(RuntimeError):
    """Raised when a direct OpenAI-compatible request cannot produce JSON."""


def call_openai_compatible_json(
    *,
    base_url: str,
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    wire_api: str = "responses",
    reasoning_effort: str = "high",
    temperature: float | None = None,
    max_output_tokens: int = 12000,
    timeout_seconds: float = 900.0,
    max_retries: int = 3,
    stream: bool = True,
    usage_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Call `/responses` or `/chat/completions` and parse one JSON object.

    Streaming is enabled by default so reverse proxies receive bytes while a
    long reasoning request is still running.
    """
    if wire_api not in {"responses", "chat_completions"}:
        raise ValueError("wire_api must be responses or chat_completions")
    if not base_url.strip():
        raise ValueError("base_url is required")
    if not api_key.strip():
        raise ValueError("api_key is required")
    if not model.strip():
        raise ValueError("model is required")
    if max_output_tokens < 1 or timeout_seconds <= 0 or max_retries < 1:
        raise ValueError("token, timeout, and retry budgets must be positive")

    endpoint = _endpoint(base_url, wire_api)
    body = _request_body(
        wire_api=wire_api,
        model=model,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        reasoning_effort=reasoning_effort,
        temperature=temperature,
        max_output_tokens=max_output_tokens,
        stream=stream,
    )
    encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=encoded,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream" if stream else "application/json",
            "User-Agent": "conjecturer-paper-api-baseline/1",
        },
        method="POST",
    )

    last_error: Exception | None = None
    attempts_made = 0
    for attempt in range(max_retries):
        attempts_made = attempt + 1
        retry_after: float | None = None
        attempt_usage: dict[str, Any] = {}
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
                text = (
                    _stream_or_json_response_text(
                        response,
                        wire_api,
                        usage_holder=attempt_usage,
                    )
                    if stream
                    else _json_response_text(
                        response,
                        wire_api,
                        usage_holder=attempt_usage,
                    )
                )
            result = _parse_json_object(text)
            _record_direct_api_usage(
                model=model,
                reasoning_effort=reasoning_effort,
                attempt=attempts_made,
                status="succeeded",
                raw_usage=attempt_usage,
                usage_context=usage_context,
            )
            return result
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:2000]
            last_error = DirectAPIError(f"HTTP {exc.code}: {detail}")
            _record_direct_api_usage(
                model=model,
                reasoning_effort=reasoning_effort,
                attempt=attempts_made,
                status="failed",
                raw_usage=attempt_usage,
                usage_context=usage_context,
                error_type=type(exc).__name__,
                http_status=exc.code,
            )
            if exc.code not in _RETRYABLE_HTTP_CODES:
                break
            retry_after = _retry_after_seconds(exc.headers, detail)
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException, json.JSONDecodeError, DirectAPIError) as exc:
            last_error = exc
            _record_direct_api_usage(
                model=model,
                reasoning_effort=reasoning_effort,
                attempt=attempts_made,
                status="failed",
                raw_usage=attempt_usage,
                usage_context=usage_context,
                error_type=type(exc).__name__,
            )
        if attempt < max_retries - 1:
            delay = (
                min(60.0, retry_after)
                if retry_after is not None
                else min(30.0, 2.0**attempt) + random.random() * 0.25
            )
            time.sleep(delay)
    raise DirectAPIError(
        f"direct API failed after {attempts_made} attempt(s): {last_error}"
    ) from last_error


def _endpoint(base_url: str, wire_api: str) -> str:
    base = base_url.rstrip("/")
    suffix = "/responses" if wire_api == "responses" else "/chat/completions"
    if base.endswith(suffix):
        return base
    return base + suffix


def _request_body(
    *,
    wire_api: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    reasoning_effort: str,
    temperature: float | None,
    max_output_tokens: int,
    stream: bool,
) -> dict[str, Any]:
    if wire_api == "responses":
        body: dict[str, Any] = {
            "model": model,
            "input": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "max_output_tokens": max_output_tokens,
            "stream": stream,
        }
        if reasoning_effort:
            body["reasoning"] = {"effort": reasoning_effort}
    else:
        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "max_tokens": max_output_tokens,
            "stream": stream,
        }
        if reasoning_effort:
            body["reasoning_effort"] = reasoning_effort
        if stream:
            body["stream_options"] = {"include_usage": True}
    if temperature is not None:
        body["temperature"] = float(temperature)
    return body


def _json_response_text(
    response: Any,
    wire_api: str,
    *,
    usage_holder: dict[str, Any] | None = None,
) -> str:
    payload = json.loads(response.read().decode("utf-8"))
    _capture_usage(payload, usage_holder)
    return _response_text(payload, wire_api)


def _stream_or_json_response_text(
    response: Any,
    wire_api: str,
    *,
    usage_holder: dict[str, Any] | None = None,
) -> str:
    """Consume SSE incrementally, with fallback for relays returning plain JSON."""
    raw_lines: list[bytes] = []
    data_lines: list[str] = []
    text_parts: list[str] = []
    final_text = ""
    sse_seen = False
    total_chars = 0

    def consume_event() -> None:
        nonlocal data_lines, final_text
        if not data_lines:
            return
        data = "\n".join(data_lines).strip()
        data_lines = []
        if not data or data == "[DONE]":
            return
        try:
            event = json.loads(data)
        except json.JSONDecodeError as exc:
            raise DirectAPIError(f"invalid SSE data event: {data[:500]}") from exc
        _capture_usage(event, usage_holder)
        delta, completed = _stream_event_text(event, wire_api)
        if delta:
            text_parts.append(delta)
        if completed:
            final_text = completed

    for raw_line in response:
        if not isinstance(raw_line, bytes):
            raw_line = str(raw_line).encode("utf-8")
        total_chars += len(raw_line)
        if total_chars > _MAX_STREAM_CHARS:
            raise DirectAPIError("streamed API response exceeded the 16 MiB limit")
        line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
        if line.startswith(("data:", "event:", ":")):
            sse_seen = True
        if not sse_seen:
            raw_lines.append(raw_line)
            continue
        if not line:
            consume_event()
        elif line.startswith("data:"):
            data_lines.append(line[5:].lstrip())
        # `event:` labels and `:` heartbeat comments deliberately need no work.

    if sse_seen:
        consume_event()
        streamed = "".join(text_parts)
        if streamed:
            return streamed
        if final_text:
            return final_text
        raise DirectAPIError("stream ended without model output text")

    payload = json.loads(b"".join(raw_lines).decode("utf-8"))
    _capture_usage(payload, usage_holder)
    return _response_text(payload, wire_api)


def _capture_usage(
    payload: Any,
    usage_holder: dict[str, Any] | None,
) -> None:
    if usage_holder is None or not isinstance(payload, dict):
        return
    usage = payload.get("usage")
    response = payload.get("response")
    if not isinstance(usage, dict) and isinstance(response, dict):
        usage = response.get("usage")
    if isinstance(usage, dict):
        usage_holder.clear()
        usage_holder.update(usage)


def _record_direct_api_usage(
    *,
    model: str,
    reasoning_effort: str,
    attempt: int,
    status: str,
    raw_usage: dict[str, Any],
    usage_context: dict[str, Any] | None,
    error_type: str = "",
    http_status: int | None = None,
) -> None:
    context = usage_context or {}
    try:
        record_token_usage(
            {
                "transport": "openai_compatible_api",
                "stage": context.get("stage", ""),
                "role": context.get("role", ""),
                "model": model,
                "reasoning_effort": reasoning_effort,
                "attempt": attempt,
                "status": status,
                "raw_usage": raw_usage or None,
                "error_type": error_type,
                "http_status": http_status,
            },
            path=context.get("usage_file"),
        )
    except Exception:
        # Usage auditing must never turn a completed model call into a failure.
        return


def _stream_event_text(event: Any, wire_api: str) -> tuple[str, str]:
    if not isinstance(event, dict):
        return "", ""
    if event.get("error") or str(event.get("type", "")) in {
        "error",
        "response.failed",
    }:
        raise DirectAPIError(f"streamed API error: {event.get('error') or event}")

    # Chat Completions chunks are also accepted on a nominal Responses stream
    # because several relays normalize both endpoints to this wire shape.
    choices = event.get("choices")
    if isinstance(choices, list) and choices:
        choice = choices[0] if isinstance(choices[0], dict) else {}
        delta = choice.get("delta") if isinstance(choice, dict) else None
        if isinstance(delta, dict):
            text = _content_text(delta.get("content"))
            if text:
                return text, ""
        message = choice.get("message") if isinstance(choice, dict) else None
        if isinstance(message, dict):
            return "", _content_text(message.get("content"))

    event_type = str(event.get("type", ""))
    if "output_text.delta" in event_type and isinstance(event.get("delta"), str):
        return str(event["delta"]), ""
    if "output_text.done" in event_type and isinstance(event.get("text"), str):
        return "", str(event["text"])
    if event_type == "response.completed" and isinstance(event.get("response"), dict):
        return "", _response_text(event["response"], "responses")
    if wire_api == "responses":
        try:
            return "", _response_text(event, "responses")
        except DirectAPIError:
            return "", ""
    return "", ""


def _retry_after_seconds(headers: Any, detail: str) -> float | None:
    raw_header = headers.get("Retry-After") if headers is not None else None
    if raw_header is not None:
        try:
            return max(0.0, float(raw_header))
        except (TypeError, ValueError):
            pass
    try:
        payload = json.loads(detail)
    except json.JSONDecodeError:
        return None
    value = payload.get("retry_after") if isinstance(payload, dict) else None
    try:
        return max(0.0, float(value)) if value is not None else None
    except (TypeError, ValueError):
        return None


def _response_text(payload: Any, wire_api: str) -> str:
    if not isinstance(payload, dict):
        raise DirectAPIError("API response must be a JSON object")
    if payload.get("error"):
        raise DirectAPIError(f"API returned an error: {payload['error']}")
    if wire_api == "chat_completions":
        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices:
            raise DirectAPIError("chat completion response has no choices")
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        text = _content_text(content)
        if text:
            return text
        raise DirectAPIError("chat completion response has no text content")

    direct = payload.get("output_text")
    if isinstance(direct, str) and direct.strip():
        return direct
    parts: list[str] = []
    output = payload.get("output")
    if isinstance(output, list):
        for item in output:
            if not isinstance(item, dict):
                continue
            text = _content_text(item.get("content"))
            if text:
                parts.append(text)
    if parts:
        return "\n".join(parts)
    raise DirectAPIError("responses API result has no output text")


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    parts: list[str] = []
    if isinstance(content, list):
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                value = item.get("text") or item.get("output_text")
                if isinstance(value, str):
                    parts.append(value)
    return "\n".join(parts)


def _parse_json_object(text: str) -> dict[str, Any]:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    candidates = [cleaned]
    extracted = _first_balanced_object(cleaned)
    if extracted and extracted != cleaned:
        candidates.append(extracted)
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed
    try:
        from json_repair import repair_json

        repaired = json.loads(repair_json(cleaned))
        if isinstance(repaired, dict):
            return repaired
    except Exception:
        pass
    raise DirectAPIError("model response does not contain a valid JSON object")


def _first_balanced_object(text: str) -> str:
    start = text.find("{")
    if start < 0:
        return ""
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    return ""
