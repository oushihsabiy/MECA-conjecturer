"""Unified command-line interface for supported Conjecturer workflows."""

from __future__ import annotations

import getpass
import os
import pathlib
import shutil
import subprocess
import sys
from collections.abc import Sequence

from conjecturer.paths import CONFIG_PATH_ENV, default_config_path, project_root

_USAGE = """Conjecturer command runner

Usage:
  conjecturer multi-mechanism [args...]
  conjecturer multi-mechanism-benchmark [args...]
  conjecturer handoff [args...]
  conjecturer final-handoff [args...]
  conjecturer codex-smoke [config.json]
  conjecturer codex-login
  conjecturer codex-status
  conjecturer codex-logout
  conjecturer help

Environment:
  CONJECTURER_PROJECT_ROOT=/path        Override inputs and default outputs.
  CONJECTURER_CODEX_HOME=/path/to/dir   Override project-local Codex home.
  CONJECTURER_CONFIG_PATH=/path/config  Select runtime configuration.
  CODEX_REAL_BIN=/path/to/codex         Select the real Codex CLI binary.
"""


def main(argv: Sequence[str] | None = None) -> int:
    """Dispatch one supported workflow and return its process exit code."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    command = arguments.pop(0) if arguments else "help"

    if command == "multi-mechanism":
        from conjecturer.pipeline.runner import main as pipeline_main

        pipeline_main(arguments)
        return 0
    if command == "multi-mechanism-benchmark":
        from conjecturer.benchmarks.chung import main as benchmark_main

        benchmark_main(arguments)
        return 0
    if command == "handoff":
        from conjecturer.handoff.cli import main as handoff_main

        handoff_main(arguments)
        return 0
    if command == "final-handoff":
        from conjecturer.handoff.final_cli import main as final_handoff_main

        final_handoff_main(arguments)
        return 0
    if command == "codex-smoke":
        return _codex_smoke(arguments)
    if command == "codex-login":
        return _codex_login(arguments)
    if command == "codex-status":
        return _codex_passthrough("login", "status", extra=arguments)
    if command == "codex-logout":
        return _codex_passthrough("logout", extra=arguments)
    if command in {"help", "-h", "--help"}:
        print(_USAGE, end="")
        return 0
    print(f"Conjecturer: unknown command {command!r}", file=sys.stderr)
    print(_USAGE, file=sys.stderr, end="")
    return 2


def _codex_smoke(arguments: list[str]) -> int:
    if len(arguments) > 1:
        print("codex-smoke accepts at most one config path", file=sys.stderr)
        return 2
    config = (
        pathlib.Path(arguments[0]).expanduser().resolve()
        if arguments
        else default_config_path()
    )
    return _codex_passthrough(
        "--search",
        "exec",
        "--json",
        "-C",
        str(project_root()),
        "Reply with exactly: CONJECTURER_CODEX_OK",
        environment={**os.environ, CONFIG_PATH_ENV: str(config)},
    )


def _codex_login(arguments: list[str]) -> int:
    if arguments:
        print("codex-login does not accept arguments", file=sys.stderr)
        return 2
    executable = _codex_executable()
    if executable is None:
        return 127
    api_key = getpass.getpass("OpenAI API key for Conjecturer only: ")
    if not api_key:
        print("Conjecturer: empty API key; aborting.", file=sys.stderr)
        return 1
    completed = subprocess.run(
        [executable, "login", "--with-api-key"],
        input=api_key + "\n",
        text=True,
        check=False,
    )
    api_key = ""
    if completed.returncode:
        return int(completed.returncode)
    return int(subprocess.run([executable, "login", "status"], check=False).returncode)


def _codex_passthrough(
    *arguments: str,
    extra: list[str] | None = None,
    environment: dict[str, str] | None = None,
) -> int:
    executable = _codex_executable()
    if executable is None:
        return 127
    command = [executable, *arguments, *(extra or [])]
    return int(
        subprocess.run(command, check=False, env=environment).returncode
    )


def _codex_executable() -> str | None:
    explicit = os.environ.get("CODEX_REAL_BIN", "").strip()
    executable = explicit or shutil.which("codex")
    if not executable:
        print(
            "Conjecturer: Codex CLI was not found; install it or set CODEX_REAL_BIN.",
            file=sys.stderr,
        )
        return None
    return executable


__all__ = ["main"]
