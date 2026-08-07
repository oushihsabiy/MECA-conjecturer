"""Strict prompt and skill path resolution for the pipeline."""

from __future__ import annotations

import pathlib
from collections.abc import Sequence
from importlib.resources import files

_PROMPTS_ROOT = pathlib.Path(str(files("prompts"))).resolve()
_COMMON_SKILLS_DIR = _PROMPTS_ROOT / "common" / "skills"


def load_pipeline_prompt(pipeline: str, prompt_file: str) -> str:
    """Load a pipeline overview followed by one required role prompt."""
    overview = _read_required(prompt_file_path(pipeline, "pipeline_overview.md"))
    stage_prompt = _read_required(prompt_file_path(pipeline, prompt_file))
    return "\n\n---\n\n".join((overview, stage_prompt))


def prompt_file_path(pipeline: str, prompt_file: str) -> pathlib.Path:
    """Resolve one required prompt below ``src/prompts/<pipeline>``."""
    pipeline_dir = _required_child(_PROMPTS_ROOT, pipeline, kind="prompt pipeline")
    if not pipeline_dir.is_dir():
        raise FileNotFoundError(f"prompt pipeline directory does not exist: {pipeline_dir}")
    return _required_file(pipeline_dir, prompt_file, kind="prompt")


def common_skill_file_paths(
    skill_files: Sequence[str],
    *,
    include_literature_skill: bool = True,
) -> list[str]:
    """Return absolute paths for required common skills.

    Missing skills are errors. Runtime callers pass these paths to Codex and
    never embed the skill contents into the prompt payload.
    """
    files = ["literature_web_search.md"] if include_literature_skill else []
    files.extend(str(skill_file) for skill_file in skill_files)
    return [
        str(_required_file(_COMMON_SKILLS_DIR, skill_file, kind="common skill"))
        for skill_file in files
    ]


def common_skills_root() -> pathlib.Path:
    """Return the absolute common-skill root for manifests and diagnostics."""
    return _COMMON_SKILLS_DIR.resolve()


def _required_file(root: pathlib.Path, relative: str, *, kind: str) -> pathlib.Path:
    path = _required_child(root, relative, kind=kind)
    if not path.is_file():
        raise FileNotFoundError(f"{kind} file does not exist: {path}")
    return path


def _required_child(root: pathlib.Path, relative: str, *, kind: str) -> pathlib.Path:
    relative_path = pathlib.Path(str(relative))
    if relative_path.is_absolute() or not relative_path.parts:
        raise ValueError(f"{kind} path must be relative to {root}: {relative!r}")
    root = root.resolve()
    path = (root / relative_path).resolve()
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"{kind} path escapes {root}: {relative!r}") from exc
    return path


def _read_required(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8")
