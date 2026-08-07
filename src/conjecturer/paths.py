"""Resolve checkout, configuration, and installed-data locations."""

from __future__ import annotations

import os
import pathlib

PROJECT_ROOT_ENV = "CONJECTURER_PROJECT_ROOT"
CONFIG_PATH_ENV = "CONJECTURER_CONFIG_PATH"


def source_checkout_root() -> pathlib.Path | None:
    """Return the source checkout containing this package, when available."""
    candidate = pathlib.Path(__file__).resolve().parents[2]
    if (candidate / "conjecturer").is_file() and (candidate / "end_to_end").is_dir():
        return candidate
    return None


def project_root() -> pathlib.Path:
    """Resolve the project root for inputs and default outputs."""
    configured = os.environ.get(PROJECT_ROOT_ENV, "").strip()
    if configured:
        return pathlib.Path(configured).expanduser().resolve()
    checkout = source_checkout_root()
    return checkout if checkout is not None else pathlib.Path.cwd().resolve()


def default_config_path() -> pathlib.Path:
    """Resolve runtime configuration without reading or creating it."""
    configured = os.environ.get(CONFIG_PATH_ENV, "").strip()
    if configured:
        return pathlib.Path(configured).expanduser().resolve()
    checkout_config = project_root() / "end_to_end" / "config" / "config.json"
    if checkout_config.is_file():
        return checkout_config.resolve()
    xdg_root = os.environ.get("XDG_CONFIG_HOME", "").strip()
    config_root = (
        pathlib.Path(xdg_root).expanduser()
        if xdg_root
        else pathlib.Path.home() / ".config"
    )
    return (config_root / "conjecturer" / "config.json").resolve()
