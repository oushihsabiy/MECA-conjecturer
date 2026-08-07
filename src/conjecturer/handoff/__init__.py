"""Project semi-open records into auditable prover handoffs."""

from .distiller import distill_audit_record, resolve_handoff_views
from .final_handoff import generate_final_handoff_pair
from .gates import gate_handoff, gate_handoff_view
from .renderers import render_handoff_latex, render_handoff_markdown
from .tex_writer import write_handoff_latex

__all__ = [
    "distill_audit_record",
    "resolve_handoff_views",
    "gate_handoff",
    "gate_handoff_view",
    "render_handoff_latex",
    "render_handoff_markdown",
    "write_handoff_latex",
    "generate_final_handoff_pair",
]
