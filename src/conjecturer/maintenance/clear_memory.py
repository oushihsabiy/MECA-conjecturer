"""Clear multi-mechanism pipeline run memory.

This script truncates the target ``memory.jsonl`` file so future runs start
with empty run memory. It does not delete the output directory or other
artifacts.
"""

from __future__ import annotations

import argparse
import pathlib
from collections.abc import Sequence

from conjecturer.paths import project_root

_REPO_ROOT = project_root()
_DEFAULT_OUTPUT_DIR = (
    _REPO_ROOT / "end_to_end" / "output" / "multi_mechanism_process"
)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Clear multi-mechanism pipeline Run Memory."
    )
    target = parser.add_mutually_exclusive_group()
    target.add_argument(
        "--memory-file",
        type=pathlib.Path,
        help="Path to the memory JSONL file to clear.",
    )
    target.add_argument(
        "--output-dir",
        type=pathlib.Path,
        default=_DEFAULT_OUTPUT_DIR,
        help=(
            "Pipeline output directory whose work/memory.jsonl should be cleared "
            f"(default: {_DEFAULT_OUTPUT_DIR})."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the target path but do not modify the file.",
    )
    return parser.parse_args(argv)


def memory_path(args: argparse.Namespace) -> pathlib.Path:
    if args.memory_file is not None:
        return args.memory_file
    return args.output_dir / "work" / "memory.jsonl"


def clear_memory(path: pathlib.Path, *, dry_run: bool = False) -> dict[str, object]:
    path = path.expanduser()
    existed = path.exists()
    previous_bytes = path.stat().st_size if existed else 0
    if not dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
    return {
        "path": str(path),
        "existed": existed,
        "previous_bytes": previous_bytes,
        "cleared": not dry_run,
    }


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(argv)
    result = clear_memory(memory_path(args), dry_run=bool(args.dry_run))
    action = "Would clear" if args.dry_run else "Cleared"
    print(
        f"[clear-memory] {action} {result['path']} "
        f"(existed={result['existed']}, previous_bytes={result['previous_bytes']})"
    )


if __name__ == "__main__":
    main()
