"""Tests for the project-local Codex CLI integration."""

from __future__ import annotations

import importlib.util
import json
import os
import pathlib
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

_HERE = pathlib.Path(__file__).parent
_CONJ_ROOT = _HERE.parent.parent
_CODEX_CLIENT = (
    _CONJ_ROOT / "src" / "conjecturer" / "infrastructure" / "codex_client.py"
)


def _load_module(name: str, path: pathlib.Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    assert spec.loader is not None
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


_HELPERS = _load_module("common_codex_client_helpers_test", _CODEX_CLIENT)
_extract_codex_agent_message = _HELPERS._extract_codex_agent_message
_build_codex_prompt = _HELPERS._build_codex_prompt
_effective_literature_policy = _HELPERS._effective_literature_policy
_literature_policy_violations = _HELPERS._literature_policy_violations
_render_literature_search_policy = _HELPERS._render_literature_search_policy
_write_codex_home_agents = _HELPERS._write_codex_home_agents
_project_root = _HELPERS._project_root


def test_config_path_precedence_is_explicit_then_environment_then_default(
    tmp_path: pathlib.Path,
    monkeypatch,
) -> None:
    explicit = tmp_path / "explicit.json"
    environment = tmp_path / "environment.json"
    default = tmp_path / "default.json"
    explicit.write_text('{"source": "explicit"}', encoding="utf-8")
    environment.write_text('{"source": "environment"}', encoding="utf-8")
    default.write_text('{"source": "default"}', encoding="utf-8")
    monkeypatch.setattr(_HELPERS, "_CONFIG_PATH", default)
    monkeypatch.setenv("CONJECTURER_CONFIG_PATH", str(environment))
    _HELPERS.invalidate_config_cache()

    assert _HELPERS._load_config(explicit)["source"] == "explicit"
    assert _HELPERS._load_config()["source"] == "environment"
    monkeypatch.delenv("CONJECTURER_CONFIG_PATH")
    assert _HELPERS._load_config()["source"] == "default"


def test_role_profile_resolution_supports_global_fallback_and_override(
    tmp_path: pathlib.Path,
) -> None:
    config = tmp_path / "profiles.json"
    config.write_text(
        json.dumps(
            {
                "codex": {
                    "model": "global-model",
                    "reasoning_effort": "high",
                    "profiles": {
                        "strong": {
                            "model": "strong-model",
                            "reasoning_effort": "xhigh",
                        },
                        "contract": {
                            "model": "contract-model",
                            "reasoning_effort": "xhigh",
                        },
                    },
                    "role_profiles": {"architect": "strong"},
                }
            }
        ),
        encoding="utf-8",
    )
    _HELPERS.invalidate_config_cache()

    assert _HELPERS.resolve_codex_role_profile(
        "architect", config_path=config
    ) == {
        "profile": "strong",
        "model": "strong-model",
        "reasoning_effort": "xhigh",
    }
    assert _HELPERS.resolve_codex_role_profile(
        "unmapped", config_path=config
    ) == {
        "profile": "global",
        "model": "global-model",
        "reasoning_effort": "high",
    }
    assert _HELPERS.resolve_codex_role_profile(
        "architect", profile_name="contract", config_path=config
    )["profile"] == "contract"
    with pytest.raises(_HELPERS.LLMCallError, match="unknown profile"):
        _HELPERS.resolve_codex_role_profile(
            "architect", profile_name="missing", config_path=config
        )

    invalid = tmp_path / "invalid-global.json"
    invalid.write_text(
        json.dumps(
            {
                "codex": {
                    "model": "global-model",
                    "reasoning_effort": "impossible",
                }
            }
        ),
        encoding="utf-8",
    )
    _HELPERS.invalidate_config_cache()
    with pytest.raises(_HELPERS.LLMCallError, match="Global Codex config"):
        _HELPERS.resolve_codex_role_profile("unmapped", config_path=invalid)


def test_multi_mechanism_role_profiles_use_the_approved_model_tiers() -> None:
    config = _CONJ_ROOT / "end_to_end" / "config" / "config.example.json"
    _HELPERS.invalidate_config_cache()
    profile_contract = {
        "strong_xhigh": ("gpt-5.6-sol", "xhigh"),
        "strong_high": ("gpt-5.6-sol", "high"),
        "contract_xhigh": ("gpt-5.5", "xhigh"),
        "format_high": ("gpt-5.5", "high"),
    }
    roles_by_profile = {
        "strong_xhigh": {
            "critic_raw_seed",
            "critic_triage",
            "critic_deep_attack",
            "critic_repair_contract_check",
            "critic_raw_math",
            "critic_raw_research",
            "frontier_architect",
            "mechanism_frontier_explorer",
            "mechanism_primary_generate",
            "mechanism_support_generate",
            "critic_mechanism",
            "coverage_plan",
            "coverage_repair",
            "critic_target_capability",
            "critic_frontier_item",
            "critic_coverage",
            "critic_semi_open",
            "coverage_architect",
            "joint_mechanism_coverage_judge",
            "paper_level_challenger",
            "final_challenger",
            "prover_probe_refute",
            "prover_probe_blind",
            "prover_probe_assisted",
            "critic_frontier_result",
        },
        "strong_high": {
            "raw_seed_generate",
            "raw_seed_distill",
            "seed_portfolio_plan",
            "raw_seed_replacement",
            "raw_seed_repair",
            "sop_portfolio_coverage",
            "paper_level_compose",
            "portfolio_semantic_dedup",
            "seed_continuation_critic",
            "mechanism_repair",
            "target_capability_plan",
            "target_capability_repair",
        },
        "contract_xhigh": {
            "problem_statement_normalizer",
            "semi_open_compose",
            "semi_open_repair",
            "final_handoff",
            "final_handoff_fidelity",
        },
        "format_high": {"format_repair"},
    }

    for profile, roles in roles_by_profile.items():
        model, effort = profile_contract[profile]
        for role in roles:
            assert _HELPERS.resolve_codex_role_profile(
                role, config_path=config
            ) == {
                "profile": profile,
                "model": model,
                "reasoning_effort": effort,
            }

    expected_roles = set().union(*roles_by_profile.values())
    # The ignored config.json is user-owned runtime state and may legitimately
    # contain local role extensions. Only the tracked example is a repository
    # contract.
    for config_name in ["config.example.json"]:
        payload = json.loads(
            (_CONJ_ROOT / "end_to_end" / "config" / config_name).read_text(
                encoding="utf-8"
            )
        )
        assert set(payload["codex"]["role_profiles"]) == expected_roles


def test_shared_client_has_no_api_or_mock_provider_branch() -> None:
    assert not hasattr(_HELPERS, "_openai_call")
    assert not hasattr(_HELPERS, "_mock_llm_call")
    assert hasattr(_HELPERS, "call_codex_json")


def test_parse_json_text_accepts_fences_and_bare_latex_slashes() -> None:
    mod = _load_module("common_codex_client_parse_test", _CODEX_CLIENT)
    parsed = mod._parse_json_text(
        r'''```json
{"latex": "\alpha", "ok": true}
```'''
    )
    assert parsed["latex"] == "\\alpha"
    assert parsed["ok"] is True


def test_parse_json_text_extracts_json_before_extra_text() -> None:
    mod = _load_module("common_codex_client_parse_extra_test", _CODEX_CLIENT)
    parsed = mod._parse_json_text('{"raw_seeds": []}\nI checked the files above.')

    assert parsed == {"raw_seeds": []}


def test_parse_json_text_accepts_first_embedded_json_object() -> None:
    mod = _load_module("common_codex_client_parse_jsonl_test", _CODEX_CLIENT)
    parsed = mod._parse_json_text('not json\n{"first": true}\n{"raw_seeds": []}')

    assert parsed == {"first": True}


def test_parse_json_text_repairs_missing_comma_between_fields() -> None:
    mod = _load_module("common_codex_client_parse_missing_comma_test", _CODEX_CLIENT)
    parsed = mod._parse_json_text(
        '{"title": "Boundary certificate" "novelty_risks": ["global collapse"]}'
    )

    assert parsed == {
        "title": "Boundary certificate",
        "novelty_risks": ["global collapse"],
    }


def test_codex_prompt_demands_json_only() -> None:
    mod = _load_module("common_codex_client_prompt_contract_test", _CODEX_CLIENT)
    prompt = mod._build_codex_prompt("Task.", {"x": 1}, "System.")

    assert "Return exactly one valid JSON object and nothing else" in prompt
    assert "Do not include markdown fences" in prompt
    assert "first character must be `{`" in prompt
    assert "Use only the retrieval route allowed" in prompt
    assert "## Task Context" in prompt
    assert "## Input Data" not in prompt


def test_codex_prompt_renders_reference_file_sections() -> None:
    mod = _load_module("common_codex_client_prompt_reference_sections_test", _CODEX_CLIENT)
    prompt = mod._build_codex_prompt(
        "Task.",
        {
            "stage": "raw_seed",
            "record": {"id": "seed_1"},
            "source_pack_file": "/tmp/source_pack.json",
            "retrieval_policy_file": "/tmp/work/retrieval_policy.json",
            "retrieval_index_file": "/tmp/work/retrieval.sqlite",
            "retrieval_trace_file": "/tmp/work/retrieval_events.jsonl",
            "memory_files": {
                "run_memory": "/tmp/work/memory.jsonl",
                "branch_blackboard": "/tmp/work/branch_blackboard/seed_1.jsonl",
            },
            "skill_reference_files": [
                "/tmp/src/prompts/common/skills/raw_seed/claim_shape_contract.md",
                "/tmp/src/prompts/common/skills/raw_seed/contribution_boundary.md",
            ],
            "memory_prompt_files": {
                "reading_policy": "/tmp/src/prompts/single_mechanism/multi_mechanism/memory/reading_policy.md"
            },
        },
        "System.",
    )

    assert (
        "Before producing JSON, inspect the relevant memory files and task skill files listed below."
        in prompt
    )
    assert "## Source Pack File" in prompt
    assert "## Retrieval Files" in prompt
    assert "`retrieval_index_file`: `/tmp/work/retrieval.sqlite`" in prompt
    assert "## Memory Files" in prompt
    assert "## Task Skills" in prompt
    assert "## Memory Prompt Contracts" in prompt
    assert "`run_memory`: `/tmp/work/memory.jsonl`" in prompt
    assert (
        "`/tmp/src/prompts/common/skills/raw_seed/claim_shape_contract.md`"
        in prompt
    )
    assert '"stage": "raw_seed"' in prompt
    assert '"source_pack_file"' not in prompt
    assert '"retrieval_policy_file"' not in prompt
    assert '"retrieval_index_file"' not in prompt
    assert '"retrieval_trace_file"' not in prompt
    assert '"memory_files"' not in prompt
    assert '"skill_reference_files"' not in prompt


def test_codex_cli_search_enabled_by_default() -> None:
    mod = _load_module("common_codex_client_search_test", _CODEX_CLIENT)
    command = mod._build_codex_cli_command({}, {"model": "fake-model"}, pathlib.Path("/tmp"), pathlib.Path("/tmp"))

    assert "--search" in command
    assert "--dangerously-bypass-approvals-and-sandbox" not in command


@pytest.mark.parametrize("effort", ["max", "ultra"])
def test_codex_cli_accepts_current_frontier_reasoning_efforts(effort: str) -> None:
    command = _HELPERS._build_codex_cli_command(
        {"reasoning_effort": effort},
        {"model": "fake-model"},
        pathlib.Path("/tmp"),
        pathlib.Path("/tmp"),
    )

    assert f'model_reasoning_effort="{effort}"' in command


def test_timeout_precedence_uses_codex_override_then_retry_default() -> None:
    assert _HELPERS._resolve_codex_timeout_seconds(
        {"timeout_seconds": 9},
        {"timeout_seconds": 3},
    ) == 9
    assert _HELPERS._resolve_codex_timeout_seconds(
        {},
        {"timeout_seconds": 3},
    ) == 3


def test_codex_cli_provider_reads_jsonl_agent_message(
    tmp_path: pathlib.Path,
    monkeypatch,
) -> None:
    fake_codex = tmp_path / "codex"
    fake_codex.write_text(
        """#!/usr/bin/env python3
import json
import os
import sys

stdin_text = sys.stdin.read()
message = {
    "ok": True,
    "source": "fake-codex",
    "stdin_contains_prompt": "Return JSON." in stdin_text,
    "stdin_contains_json_skill_invocation": "$json-output" in stdin_text,
    "argv_prompt_is_stdin_marker": sys.argv[-1] == "-",
    "argv_has_search": "--search" in sys.argv,
    "argv_skips_git_check": "--skip-git-repo-check" in sys.argv,
    "argv_is_ephemeral": "--ephemeral" in sys.argv,
    "argv_has_output_schema": "--output-schema" in sys.argv,
    "cwd_name": os.path.basename(os.getcwd()),
}
event = {
    "type": "item.completed",
    "item": {"type": "agent_message", "text": json.dumps(message)},
}
print(json.dumps(event))
""",
        encoding="utf-8",
    )
    fake_codex.chmod(0o755)

    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "provider": "codex_cli",
                "model": "fake-model",
                "retry": {"timeout_seconds": 5},
                "codex": {
                    "cli_path": str(fake_codex),
                    "model": "fake-model",
                    "reasoning_effort": "low",
                    "bypass_sandbox": False,
                    "isolate_working_dir": True,
                    "ephemeral": True,
                    "skip_git_repo_check": True,
                    "timeout_seconds": 5,
                },
            }
        ),
        encoding="utf-8",
    )

    mod = _load_module("common_codex_client_call_test", _CODEX_CLIENT)
    monkeypatch.delenv("CONJECTURER_DRY_RUN", raising=False)
    monkeypatch.delenv("CONJECTURER_CONFIG_PATH", raising=False)
    monkeypatch.setattr(mod, "_CONFIG_PATH", config_path)
    mod.invalidate_config_cache()

    schema = tmp_path / "output-schema.json"
    schema.write_text(
        json.dumps(
            {
                "type": "object",
                "properties": {"ok": {"type": "boolean"}},
                "required": ["ok"],
                "additionalProperties": True,
            }
        ),
        encoding="utf-8",
    )
    result = mod.call_codex_json(
        "Return JSON.",
        {"topic": "codex", "output_schema_file": str(schema)},
        "System prompt.",
    )
    assert result["ok"] is True
    assert result["source"] == "fake-codex"
    assert result["stdin_contains_prompt"] is True
    assert result["stdin_contains_json_skill_invocation"] is False
    assert result["argv_prompt_is_stdin_marker"] is True
    assert result["argv_is_ephemeral"] is True
    assert result["argv_has_search"] is True
    assert result["argv_skips_git_check"] is True
    assert result["argv_has_output_schema"] is True
    assert result["cwd_name"].startswith("conjecturer-codex-workspace-")

    monkeypatch.setenv("CONJECTURER_CODEX_SEARCH", "1")
    disabled = mod.call_codex_json(
        "Return JSON.", {"topic": "codex"}, "System prompt.", search=False
    )
    assert disabled["argv_has_search"] is False

    monkeypatch.setenv("CONJECTURER_CODEX_SEARCH", "0")
    enabled = mod.call_codex_json(
        "Return JSON.", {"topic": "codex"}, "System prompt.", search=True
    )
    assert enabled["argv_has_search"] is True


def test_codex_cli_hides_event_level_progress_and_response_content(
    tmp_path: pathlib.Path,
    monkeypatch,
    capsys,
) -> None:
    fake_codex = tmp_path / "codex"
    fake_codex.write_text(
        """#!/usr/bin/env python3
import json
import sys

sys.stdin.read()
events = [
    {"type": "thread.started", "thread_id": "thread-visible"},
    {"type": "turn.started"},
    {
        "type": "item.completed",
        "item": {"type": "reasoning", "text": "PRIVATE_REASONING_TEXT"},
    },
    {
        "type": "item.started",
        "item": {"type": "command_execution", "command": "printf hidden"},
    },
    {
        "type": "item.completed",
        "item": {
            "type": "command_execution",
            "command": "printf hidden",
            "aggregated_output": "HIDDEN_COMMAND_OUTPUT",
            "exit_code": 0,
        },
    },
    {
        "type": "item.completed",
        "item": {
            "type": "agent_message",
            "text": json.dumps({"ok": True, "secret_payload": "FINAL_RESPONSE_TEXT"}),
        },
    },
    {
        "type": "turn.completed",
        "usage": {"input_tokens": 12, "cached_input_tokens": 3, "output_tokens": 4},
    },
]
for event in events:
    print(json.dumps(event), flush=True)
""",
        encoding="utf-8",
    )
    fake_codex.chmod(0o755)

    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "provider": "codex_cli",
                "model": "fake-model",
                "retry": {"max_retries": 1, "timeout_seconds": 5},
                "codex": {
                    "cli_path": str(fake_codex),
                    "model": "fake-model",
                    "reasoning_effort": "low",
                    "bypass_sandbox": False,
                    "timeout_seconds": 5,
                },
            }
        ),
        encoding="utf-8",
    )

    mod = _load_module("common_codex_client_stream_test", _CODEX_CLIENT)
    usage_file = tmp_path / "token_usage.jsonl"
    monkeypatch.delenv("CONJECTURER_DRY_RUN", raising=False)
    monkeypatch.setenv("CONJECTURER_CODEX_HOME", str(tmp_path / "codex-home"))
    monkeypatch.setenv("CONJECTURER_TOKEN_USAGE_FILE", str(usage_file))
    monkeypatch.setenv("CONJECTURER_TOKEN_USAGE_STAGE", "pipeline")
    monkeypatch.setattr(mod, "_CONFIG_PATH", config_path)
    mod.invalidate_config_cache()

    result = mod.call_codex_json(
        "Return JSON.",
        {"stage": "mechanism_bundle", "raw_seed_id": "seed_1"},
        "You are Mechanism Bundle Composer. Return valid JSON only.",
    )
    terminal = capsys.readouterr().out

    assert result == {"ok": True, "secret_payload": "FINAL_RESPONSE_TEXT"}
    assert terminal == ""
    assert "thread-visible" not in terminal
    assert "reasoning" not in terminal
    assert "printf hidden" not in terminal
    assert "input_tokens" not in terminal
    assert "PRIVATE_REASONING_TEXT" not in terminal
    assert "HIDDEN_COMMAND_OUTPUT" not in terminal
    assert "FINAL_RESPONSE_TEXT" not in terminal
    usage_record = json.loads(usage_file.read_text(encoding="utf-8"))
    assert usage_record["transport"] == "codex_cli"
    assert usage_record["stage"] == "pipeline"
    assert usage_record["model"] == "fake-model"
    assert usage_record["reasoning_effort"] == "low"
    assert usage_record["input_tokens"] == 12
    assert usage_record["cached_input_tokens"] == 3
    assert usage_record["output_tokens"] == 4
    assert usage_record["total_tokens"] == 16


def test_codex_cli_retries_exit_one_using_stdout_error_event(
    tmp_path: pathlib.Path,
    monkeypatch,
    capsys,
) -> None:
    attempt_file = tmp_path / "attempt.txt"
    fake_codex = tmp_path / "codex"
    fake_codex.write_text(
        f"""#!/usr/bin/env python3
import json
import pathlib
import sys

sys.stdin.read()
attempt_file = pathlib.Path({str(attempt_file)!r})
attempt = int(attempt_file.read_text() or "0") if attempt_file.exists() else 0
attempt_file.write_text(str(attempt + 1))
if attempt == 0:
    print(json.dumps({{"type": "error", "message": "relay stream disconnected"}}), flush=True)
    raise SystemExit(1)
message = {{"ok": True, "attempt": attempt + 1}}
print(json.dumps({{
    "type": "item.completed",
    "item": {{"type": "agent_message", "text": json.dumps(message)}},
}}), flush=True)
""",
        encoding="utf-8",
    )
    fake_codex.chmod(0o755)

    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "provider": "codex_cli",
                "model": "fake-model",
                "retry": {
                    "max_retries": 2,
                    "timeout_seconds": 5,
                    "backoff_base_seconds": 0,
                    "backoff_max_seconds": 0,
                },
                "codex": {
                    "cli_path": str(fake_codex),
                    "model": "fake-model",
                    "reasoning_effort": "low",
                    "bypass_sandbox": False,
                    "timeout_seconds": 5,
                },
            }
        ),
        encoding="utf-8",
    )

    mod = _load_module("common_codex_client_retry_test", _CODEX_CLIENT)
    monkeypatch.delenv("CONJECTURER_DRY_RUN", raising=False)
    monkeypatch.setenv("CONJECTURER_CODEX_HOME", str(tmp_path / "codex-home"))
    monkeypatch.setattr(mod, "_CONFIG_PATH", config_path)
    mod.invalidate_config_cache()

    result = mod.call_codex_json("Return JSON.", {"stage": "retry_test"}, "Retry Role.")
    terminal = capsys.readouterr().out

    assert result == {"ok": True, "attempt": 2}
    assert attempt_file.read_text() == "2"
    assert "Retry Role | stage=retry_test: call failed (exit 1)" in terminal
    assert "retrying in 0.0s" in terminal
    assert "retry attempt 2/2 started" in terminal
    assert "relay stream disconnected" not in terminal


@pytest.mark.parametrize(
    "transient_event",
    [
        {"type": "error", "message": "relay stream disconnected"},
        {
            "type": "item.failed",
            "item": {
                "type": "command_execution",
                "status": "failed",
                "error": "temporary tool failure",
            },
        },
    ],
)
def test_codex_cli_accepts_success_after_transient_failure_event(
    tmp_path: pathlib.Path,
    monkeypatch,
    capsys,
    transient_event: dict,
) -> None:
    attempt_file = tmp_path / "attempt.txt"
    fake_codex = tmp_path / "codex"
    fake_codex.write_text(
        f"""#!/usr/bin/env python3
import json
import pathlib
import sys

sys.stdin.read()
attempt_file = pathlib.Path({str(attempt_file)!r})
attempt = int(attempt_file.read_text() or "0") + 1 if attempt_file.exists() else 1
attempt_file.write_text(str(attempt))
print(json.dumps({transient_event!r}), flush=True)
print(json.dumps({{"type": "item.completed", "item": {{"type": "agent_message", "text": "{{\\\"ok\\\": true}}"}}}}), flush=True)
print(json.dumps({{"type": "turn.completed"}}), flush=True)
""",
        encoding="utf-8",
    )
    fake_codex.chmod(0o755)
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "retry": {
                    "max_retries": 2,
                    "timeout_seconds": 2,
                    "backoff_base_seconds": 0,
                    "backoff_max_seconds": 0,
                },
                "codex": {
                    "cli_path": str(fake_codex),
                    "search": False,
                    "bypass_sandbox": False,
                },
            }
        ),
        encoding="utf-8",
    )
    mod = _load_module(
        f"codex_transient_then_success_{transient_event['type']}",
        _CODEX_CLIENT,
    )
    monkeypatch.setattr(mod, "_CONFIG_PATH", config_path)
    mod.invalidate_config_cache()

    result = mod.call_codex_json("Return JSON.", {"stage": "transient_recovery"})

    assert result == {"ok": True}
    assert attempt_file.read_text(encoding="utf-8") == "1"
    assert "retrying" not in capsys.readouterr().out


@pytest.mark.parametrize(
    ("terminal_event", "exit_code"),
    [
        ({"type": "turn.failed", "error": {"message": "upstream stalled"}}, 0),
        ({"type": "turn.completed"}, 1),
    ],
)
def test_codex_cli_rejects_failure_after_agent_message(
    tmp_path: pathlib.Path,
    monkeypatch,
    terminal_event: dict,
    exit_code: int,
) -> None:
    fake_codex = tmp_path / "codex"
    fake_codex.write_text(
        """#!/usr/bin/env python3
import json
import sys

sys.stdin.read()
print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "{\\\"ok\\\": true}"}}))
print(json.dumps(TERMINAL_EVENT))
raise SystemExit(EXIT_CODE)
""".replace("TERMINAL_EVENT", repr(terminal_event)).replace("EXIT_CODE", str(exit_code)),
        encoding="utf-8",
    )
    fake_codex.chmod(0o755)
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "retry": {"max_retries": 1, "timeout_seconds": 2},
                "codex": {
                    "cli_path": str(fake_codex),
                    "search": False,
                    "bypass_sandbox": False,
                },
            }
        ),
        encoding="utf-8",
    )
    mod = _load_module(f"codex_terminal_failure_{exit_code}", _CODEX_CLIENT)
    monkeypatch.setattr(mod, "_CONFIG_PATH", config_path)
    mod.invalidate_config_cache()

    with pytest.raises(mod.LLMCallError, match="Codex CLI failed"):
        mod.call_codex_json("Return JSON.", {"stage": "failure"})


def test_streaming_timeout_covers_blocked_stdin_and_bounds_output(
    tmp_path: pathlib.Path,
) -> None:
    blocked = tmp_path / "blocked"
    blocked.write_text(
        """#!/usr/bin/env python3
import time
time.sleep(60)
""",
        encoding="utf-8",
    )
    blocked.chmod(0o755)
    mod = _load_module("codex_blocked_stdin_test", _CODEX_CLIENT)
    started = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        mod._run_codex_streaming(
            [str(blocked), "-"],
            cwd=tmp_path,
            env=dict(os.environ),
            input_text="x" * (8 * 1024 * 1024),
            timeout_seconds=0.2,
            label="blocked stdin",
        )
    assert time.monotonic() - started < 3

    noisy = tmp_path / "noisy"
    noisy.write_text(
        """#!/usr/bin/env python3
import json
import sys
sys.stdin.read()
for _ in range(200):
    print("x" * 100)
print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "{\\\"ok\\\": true}"}}))
""",
        encoding="utf-8",
    )
    noisy.chmod(0o755)
    mod._MAX_CODEX_STDOUT_CHARS = 2048
    completed = mod._run_codex_streaming(
        [str(noisy), "-"],
        cwd=tmp_path,
        env=dict(os.environ),
        input_text="prompt",
        timeout_seconds=2,
        label="bounded output",
    )
    assert len(completed.stdout) <= 2048
    assert mod._extract_codex_agent_message(completed.stdout) == '{"ok": true}'


def test_truncated_stream_keeps_lifecycle_events_in_original_order(
    tmp_path: pathlib.Path,
) -> None:
    recovered = tmp_path / "recovered"
    recovered.write_text(
        """#!/usr/bin/env python3
import json
import sys

sys.stdin.read()
print(json.dumps({"type": "error", "message": "transient disconnect"}), flush=True)
for _ in range(200):
    print("noise" * 20, flush=True)
print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "{\\\"ok\\\": true}"}}), flush=True)
print(json.dumps({"type": "turn.completed"}), flush=True)
""",
        encoding="utf-8",
    )
    recovered.chmod(0o755)
    mod = _load_module("codex_truncated_lifecycle_test", _CODEX_CLIENT)
    mod._MAX_CODEX_STDOUT_CHARS = 2048

    completed = mod._run_codex_streaming(
        [str(recovered), "-"],
        cwd=tmp_path,
        env=dict(os.environ),
        input_text="prompt",
        timeout_seconds=2,
        label="recovered stream",
    )

    assert len(completed.stdout) <= 2048
    assert not mod._codex_stream_has_failure(completed.stdout)
    assert mod._extract_codex_agent_message(completed.stdout) == '{"ok": true}'


def test_concurrent_calls_use_distinct_ephemeral_codex_homes(
    tmp_path: pathlib.Path,
    monkeypatch,
) -> None:
    fake_codex = tmp_path / "codex"
    fake_codex.write_text(
        """#!/usr/bin/env python3
import json
import os
import sys
sys.stdin.read()
message = {"home": os.environ["CODEX_HOME"]}
print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(message)}}))
""",
        encoding="utf-8",
    )
    fake_codex.chmod(0o755)
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "retry": {"max_retries": 1, "timeout_seconds": 2},
                "codex": {
                    "cli_path": str(fake_codex),
                    "search": False,
                    "bypass_sandbox": False,
                },
            }
        ),
        encoding="utf-8",
    )
    base_home = tmp_path / "base-home"
    base_home.mkdir()
    (base_home / "auth.json").write_text('{"OPENAI_API_KEY": "fixture"}', encoding="utf-8")
    mod = _load_module("codex_concurrent_home_test", _CODEX_CLIENT)
    monkeypatch.setenv("CONJECTURER_CODEX_HOME", str(base_home))
    monkeypatch.setattr(mod, "_CONFIG_PATH", config_path)
    mod.invalidate_config_cache()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                lambda index: mod.call_codex_json("Return JSON.", {"index": index}),
                range(2),
            )
        )

    homes = {result["home"] for result in results}
    assert len(homes) == 2
    assert all(str(base_home / ".conjecturer-runs") in home for home in homes)
    assert all(not pathlib.Path(home).exists() for home in homes)


def test_isolated_working_dir_is_outside_repository_instruction_ancestry(
    tmp_path: pathlib.Path,
    monkeypatch,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    (repository / "AGENTS.md").write_text(
        "Outer coding-agent instructions must not reach runtime roles.\n",
        encoding="utf-8",
    )
    fake_codex = tmp_path / "codex"
    fake_codex.write_text(
        """#!/usr/bin/env python3
import json
import os
import pathlib
import sys
sys.stdin.read()
message = {
    "cwd": str(pathlib.Path.cwd()),
    "home": os.environ["CODEX_HOME"],
}
print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(message)}}))
""",
        encoding="utf-8",
    )
    fake_codex.chmod(0o755)
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "retry": {"max_retries": 1, "timeout_seconds": 2},
                "codex": {
                    "cli_path": str(fake_codex),
                    "working_dir": str(repository),
                    "isolate_working_dir": True,
                    "search": False,
                    "bypass_sandbox": False,
                },
            }
        ),
        encoding="utf-8",
    )
    base_home = repository / ".codex-home"
    base_home.mkdir()
    (base_home / "auth.json").write_text(
        '{"OPENAI_API_KEY": "fixture"}', encoding="utf-8"
    )
    mod = _load_module("codex_isolated_working_dir_test", _CODEX_CLIENT)
    monkeypatch.setenv("CONJECTURER_CODEX_HOME", str(base_home))
    monkeypatch.setattr(mod, "_CONFIG_PATH", config_path)
    mod.invalidate_config_cache()

    result = mod.call_codex_json("Return JSON.", {"stage": "test"})

    working_dir = pathlib.Path(result["cwd"])
    assert repository not in (working_dir, *working_dir.parents)
    assert not working_dir.exists()
    assert not pathlib.Path(result["home"]).exists()


def test_isolated_call_cleans_home_and_workspace_when_command_build_fails(
    tmp_path: pathlib.Path,
    monkeypatch,
) -> None:
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "retry": {"max_retries": 1, "timeout_seconds": 2},
                "codex": {
                    "cli_path": "codex",
                    "model": "fixture-model",
                    "reasoning_effort": "impossible",
                    "isolate_working_dir": True,
                    "search": False,
                },
            }
        ),
        encoding="utf-8",
    )
    base_home = tmp_path / "base-home"
    base_home.mkdir()
    (base_home / "auth.json").write_text(
        '{"OPENAI_API_KEY": "fixture"}', encoding="utf-8"
    )
    mod = _load_module("codex_isolated_cleanup_test", _CODEX_CLIENT)
    monkeypatch.setenv("CONJECTURER_CODEX_HOME", str(base_home))
    monkeypatch.setattr(mod, "_CONFIG_PATH", config_path)
    mod.invalidate_config_cache()
    before = set(
        pathlib.Path(tempfile.gettempdir()).glob("conjecturer-codex-workspace-*")
    )

    with pytest.raises(mod.LLMCallError, match="Invalid Codex reasoning_effort"):
        mod.call_codex_json("Return JSON.", {"stage": "test"})

    after = set(
        pathlib.Path(tempfile.gettempdir()).glob("conjecturer-codex-workspace-*")
    )
    assert after == before
    assert list((base_home / ".conjecturer-runs").iterdir()) == []


def test_codex_cli_suppresses_heartbeat_while_event_stream_is_idle(
    tmp_path: pathlib.Path,
    capsys,
) -> None:
    fake_codex = tmp_path / "codex"
    fake_codex.write_text(
        """#!/usr/bin/env python3
import json
import sys
import time

sys.stdin.read()
print(json.dumps({"type": "thread.started", "thread_id": "heartbeat-thread"}), flush=True)
time.sleep(0.12)
print(json.dumps({
    "type": "item.completed",
    "item": {"type": "agent_message", "text": "{\\\"ok\\\": true}"},
}), flush=True)
""",
        encoding="utf-8",
    )
    fake_codex.chmod(0o755)
    mod = _load_module("common_codex_client_heartbeat_test", _CODEX_CLIENT)

    completed = mod._run_codex_streaming(
        [str(fake_codex), "-"],
        cwd=tmp_path,
        env=dict(os.environ),
        input_text="test",
        timeout_seconds=2,
        label="Heartbeat Role",
    )
    terminal = capsys.readouterr().out

    assert completed.returncode == 0
    assert "Heartbeat Role: still running" not in terminal
    assert "thread started" not in terminal
    assert "heartbeat-thread" not in terminal


def test_literature_policy_validator_uses_codex_cli_for_planning_fields(
    tmp_path: pathlib.Path,
    monkeypatch,
) -> None:
    fake_codex = tmp_path / "codex"
    fake_codex.write_text(
        """#!/usr/bin/env python3
import json
import sys

stdin_text = sys.stdin.read()
message = {
    "policy_violated": False,
    "violations": [],
    "advisory_findings": [
        {
            "path": "$.remaining_literature_queries[0]",
            "reason": "Policy reminder in a planning field.",
            "severity": "advisory",
            "confidence": "high",
        }
    ],
    "saw_validator_prompt": "Literature Policy Validator" in stdin_text,
}
event = {
    "type": "item.completed",
    "item": {"type": "agent_message", "text": json.dumps(message)},
}
print(json.dumps(event))
""",
        encoding="utf-8",
    )
    fake_codex.chmod(0o755)

    mod = _load_module("common_codex_client_literature_validator_test", _CODEX_CLIENT)
    monkeypatch.delenv("CONJECTURER_DRY_RUN", raising=False)

    config = {
        "model": "fake-model",
        "retry": {"timeout_seconds": 5},
        "codex": {
            "cli_path": str(fake_codex),
            "model": "fake-model",
            "reasoning_effort": "low",
            "bypass_sandbox": False,
            "timeout_seconds": 5,
        },
    }
    codex_cfg = {
        **config["codex"],
        "literature_search_policy": {"enabled": True, "exclude_publication_years": [2026]},
        "literature_policy_validator": {
            "enabled": True,
            "search": False,
            "timeout_seconds": 5,
            "max_retries": 1,
        },
    }

    violations = mod._literature_policy_violations(
        {"remaining_literature_queries": ["Do not use 2026 sources as evidence."]},
        codex_cfg,
        config=config,
    )

    assert violations == []
def test_extract_codex_agent_message_ignores_lifecycle_only_stream() -> None:
    stdout = "\n".join(
        [
            json.dumps({"type": "thread.started", "thread_id": "t1"}),
            json.dumps({"type": "turn.started"}),
        ]
    )

    assert _extract_codex_agent_message(stdout) == ""


def test_extract_codex_agent_message_finds_nested_output_text() -> None:
    expected = {"decision": "promote", "stage": "semi_open_problem"}
    stdout = "\n".join(
        [
            json.dumps({"type": "thread.started", "thread_id": "t1"}),
            json.dumps(
                {
                    "type": "response.completed",
                    "response": {
                        "output": [
                            {
                                "content": [
                                    {
                                        "type": "output_text",
                                        "text": json.dumps(expected),
                                    }
                                ]
                            }
                        ]
                    },
                }
            ),
        ]
    )

    assert _extract_codex_agent_message(stdout) == json.dumps(expected)


def test_project_root_points_to_conjecturer_multi_agent() -> None:
    root = _project_root()

    assert (root / "conjecturer").exists()
    assert (root / "end_to_end").is_dir()


def test_literature_policy_renders_excluded_years() -> None:
    policy = _render_literature_search_policy(
        {
            "literature_search_policy": {
                "exclude_publication_years": [2026],
                "excluded_query_terms": ["Generalized Version of Chung"],
            }
        }
    )

    assert "Excluded publication years: 2026" in policy
    assert "Generalized Version of Chung" in policy
    assert "unclear year" in policy


def test_literature_policy_can_be_injected_by_test_env(monkeypatch) -> None:
    assert _render_literature_search_policy({}) == ""

    monkeypatch.setenv(
        "CONJECTURER_CODEX_LITERATURE_POLICY_JSON",
        json.dumps({"exclude_publication_years": [2026]}),
    )

    policy = _effective_literature_policy({})
    assert policy["exclude_publication_years"] == [2026]
    assert "Excluded publication years: 2026" in _render_literature_search_policy({})


def test_codex_prompt_includes_remits_before_task_context() -> None:
    prompt = _build_codex_prompt(
        "Stage prompt",
        {"source_pack_file": "/tmp/source_pack.json", "seed_index": 1},
        "Return JSON.",
        codex_remit="# Runtime Literature Search Policy\n- Excluded publication years: 2026.",
    )

    assert "## Codex CLI Remits" in prompt
    assert "Excluded publication years: 2026" in prompt
    assert prompt.index("## Codex CLI Remits") < prompt.index("## Task Context")
    assert "/tmp/source_pack.json" in prompt


def test_write_codex_home_agents_installs_generated_remit(tmp_path: pathlib.Path) -> None:
    _write_codex_home_agents(str(tmp_path), "Do not use 2026 literature.")

    agents = tmp_path / "AGENTS.md"
    assert agents.exists()
    text = agents.read_text(encoding="utf-8")
    assert "Generated by conjecturer multi-mechanism Codex remits" in text
    assert "Do not use 2026 literature." in text


def test_literature_policy_guard_blocks_excluded_source_year() -> None:
    violations = _literature_policy_violations(
        {
            "closest_existing_results": [
                {
                    "title": "A 2026 Generalized Chung Lemma",
                    "source_path": "https://arxiv.org/abs/2601.00001",
                }
            ],
            "unsupported_claims": ["The year 2026 may be excluded."],
        },
        {
            "literature_search_policy": {"exclude_publication_years": [2026]},
            "literature_policy_output_validation": {"enabled": True},
        },
    )

    assert any("excluded publication year 2026" in item for item in violations)


def test_literature_policy_guard_is_disabled_by_default() -> None:
    violations = _literature_policy_violations(
        {
            "closest_existing_results": [
                {
                    "title": "A 2026 Generalized Chung Lemma",
                    "source_path": "https://arxiv.org/abs/2601.00001",
                }
            ]
        },
        {"literature_search_policy": {"exclude_publication_years": [2026]}},
    )

    assert violations == []


def test_literature_policy_guard_ignores_non_source_free_text() -> None:
    violations = _literature_policy_violations(
        {
            "unsupported_claims": ["The benchmark current date is 2026, but this is not a source."],
            "raw_conjecture": "Investigate a schedule-robust recursion.",
        },
        {
            "literature_search_policy": {"exclude_publication_years": [2026]},
            "literature_policy_output_validation": {"enabled": True},
        },
    )

    assert violations == []


def test_literature_policy_guard_keeps_evidence_fields_hard_with_llm_validator(monkeypatch) -> None:
    def fail_if_called(*_args, **_kwargs):
        raise AssertionError("LLM validator should not run for deterministic evidence violations")

    monkeypatch.setattr(_HELPERS, "_run_codex_literature_policy_validator", fail_if_called)

    violations = _literature_policy_violations(
        {
            "closest_existing_results": [
                {
                    "title": "A 2026 Generalized Chung Lemma",
                    "source_path": "https://arxiv.org/abs/2601.00001",
                }
            ]
        },
        {
            "literature_search_policy": {"exclude_publication_years": [2026]},
            "literature_policy_validator": {"enabled": True},
        },
        config={"codex": {}},
    )

    assert any("excluded publication year 2026" in item for item in violations)


def test_literature_policy_guard_delegates_planning_fields_to_llm_validator(monkeypatch) -> None:
    calls = []

    def fake_validator(payload, codex_cfg, config, validator_cfg):
        calls.append((payload, codex_cfg, config, validator_cfg))
        return {
            "policy_violated": False,
            "violations": [],
            "advisory_findings": [
                {
                    "path": "$.remaining_literature_queries[0]",
                    "reason": "Policy reminder in a planning field.",
                    "severity": "advisory",
                    "confidence": "high",
                }
            ],
        }

    monkeypatch.setattr(_HELPERS, "_run_codex_literature_policy_validator", fake_validator)

    violations = _literature_policy_violations(
        {"remaining_literature_queries": ["Do not use 2026 sources as evidence."]},
        {
            "literature_search_policy": {"exclude_publication_years": [2026]},
            "literature_policy_validator": {"enabled": True},
        },
        config={"codex": {}},
    )

    assert violations == []
    assert len(calls) == 1


def test_literature_policy_guard_accepts_llm_validator_blocking_verdict(monkeypatch) -> None:
    def fake_validator(*_args, **_kwargs):
        return {
            "policy_violated": True,
            "violations": [
                {
                    "path": "$.remaining_literature_queries[0]",
                    "reason": "Asks the next agent to search excluded-year literature.",
                    "severity": "blocking",
                    "confidence": "medium",
                }
            ],
            "advisory_findings": [],
        }

    monkeypatch.setattr(_HELPERS, "_run_codex_literature_policy_validator", fake_validator)

    violations = _literature_policy_violations(
        {"remaining_literature_queries": ["Search the excluded-year RR literature next."]},
        {
            "literature_search_policy": {"exclude_publication_years": [2026]},
            "literature_policy_validator": {"enabled": True},
        },
        config={"codex": {}},
    )

    assert any("LLM policy validator" in item for item in violations)
