"""Write resolved handoff views as deterministic LaTeX."""

from __future__ import annotations

from typing import Any

from .gates import gate_handoff_tex
from .renderers import render_handoff_latex


def write_handoff_latex(view: dict[str, Any]) -> tuple[str, list[str]]:
    """Render a view without model rewriting and validate information isolation."""
    tex = render_handoff_latex(view)
    return tex, gate_handoff_tex(
        tex,
        mode=str(view.get("view", "")),
        projection_version=str(view.get("projection_version", "")),
    )
