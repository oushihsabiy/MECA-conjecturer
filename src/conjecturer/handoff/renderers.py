"""Render resolved handoff views deterministically."""

from __future__ import annotations

from typing import Any


def render_handoff_markdown(record: dict[str, Any]) -> str:
    """Render a resolved view as compact Markdown for inspection."""
    direct = _is_direct_view(record)
    lines = [f"# {record.get('title', '')}", "", f"View: `{record.get('view', '')}`", ""]
    lines.extend(["## Definitions", ""])
    lines.extend(_definition_markdown(record.get("definitions")))
    lines.extend(["", "## Assumptions", ""])
    lines.extend(f"- {item}" for item in _strings(record.get("assumptions")))
    if record.get("view") != "refute":
        lines.extend(["", "## Target Question", "", str(record.get("target_question", ""))])
        lines.extend(["", "## Positive Target", ""])
        lines.append(str(record.get("positive_target", {}).get("statement", "")))
        lines.extend(["", "### Verification Conditions", ""])
        lines.extend(
            f"- {item}"
            for item in _strings(record.get("positive_target", {}).get("verification_conditions"))
        )
    lines.extend(["", "## Refutation Target", ""])
    lines.append(str(record.get("refutation_target", {}).get("statement", "")))
    witness_requirements = _strings(
        record.get("refutation_target", {}).get("witness_requirements")
    )
    if witness_requirements:
        lines.extend(["", "### Witness Requirements", ""])
        lines.extend(f"- {item}" for item in witness_requirements)
    lines.extend(
        [
            "",
            (
                "### Refutation Verification Conditions"
                if direct
                else "### Validation Conditions"
            ),
            "",
        ]
    )
    lines.extend(
        f"- {item}"
        for item in _strings(_refutation_conditions(record.get("refutation_target", {})))
    )
    lines.extend(["", "## Open Obligations", ""])
    lines.extend(f"- {item}" for item in _strings(record.get("open_obligations")))
    if record.get("view") == "assisted":
        if direct:
            _render_direct_assisted_markdown(lines, record)
        else:
            _render_legacy_assisted_markdown(lines, record)
    lines.extend(["", "## Scope Limits", ""])
    lines.extend(f"- {item}" for item in _strings(record.get("scope_limits")))
    lines.extend(["", "## Scope Constraints", ""])
    lines.extend(f"- {item}" for item in _strings(record.get("scope_constraints")))
    lines.extend(["", "## Forbidden Shortcuts", ""])
    lines.extend(f"- {item}" for item in _strings(record.get("forbidden_shortcuts")))
    return "\n".join(lines).rstrip() + "\n"


def _render_legacy_assisted_markdown(
    lines: list[str], record: dict[str, Any]
) -> None:
    target_contract = record.get("target_capability_contract", {})
    frontier_ref = record.get("frontier_item_reference", {})
    impact = record.get("global_impact_path", {})
    effects = record.get("outcome_effects", {})
    lines.extend(["", "## Research Frontier", ""])
    lines.append(
        f"- `{frontier_ref.get('id', '')}` revision {frontier_ref.get('revision', '')}"
    )
    lines.append(f"- {impact.get('explanation', '')}")
    lines.extend(["", "### Outcome Effects", ""])
    for outcome in ("proved", "refuted"):
        effect = effects.get(outcome, {}) if isinstance(effects, dict) else {}
        lines.append(
            f"- **{outcome}:** establishes [{', '.join(_strings(effect.get('establishes')))}]; "
            f"refutes [{', '.join(_strings(effect.get('refutes')))}]; "
            f"unlocks [{', '.join(_strings(effect.get('unlocks')))}]"
        )
    lines.extend(["", "## Target Capability Contract", ""])
    lines.append(str(target_contract.get("target_claim_shape", "")))
    for heading, field in (
        ("Primitive capabilities", "primitive_capabilities"),
        ("Required nonroutine capabilities", "required_nonroutine_capabilities"),
    ):
        lines.extend(["", f"### {heading}", ""])
        lines.extend(
            f"- {item}"
            for item in _capability_statements(target_contract.get(field))
        )
    lines.extend(["", "## Mechanism Interfaces", ""])
    for item in record.get("mechanism_interfaces", []):
        if isinstance(item, dict):
            lines.append(f"- `{item.get('mechanism_id', '')}`")
    lines.extend(["", "## Composition Chain", ""])
    for item in record.get("composition_chain", []):
        if isinstance(item, dict):
            lines.append(f"- {item.get('composition_claim', '')}")


def _render_direct_assisted_markdown(
    lines: list[str], record: dict[str, Any]
) -> None:
    lines.extend(["", "## Supporting Mathematical Mechanisms", ""])
    for mechanism in record.get("supporting_joint_mechanisms", []):
        if not isinstance(mechanism, dict):
            continue
        title = str(mechanism.get("title", "")).strip() or "Candidate mechanism"
        lines.extend(
            [
                f"### {title}",
                "",
                f"- Proof object: {mechanism.get('proof_object', '')}",
                f"- Key move: {mechanism.get('key_move', '')}",
                f"- First nonroutine step: {mechanism.get('first_nonroutine_step', '')}",
            ]
        )
        derived = _strings(mechanism.get("derived_steps"))
        if derived:
            lines.extend(["", "Derived steps:", ""])
            lines.extend(f"- {item}" for item in derived)
        boundary = mechanism.get("support_boundary")
        boundary = boundary if isinstance(boundary, dict) else {}
        lines.extend(
            [
                "",
                f"Support: {boundary.get('supported_claim', '')}",
                "",
                f"Remaining boundary: {boundary.get('noncoverage_statement', '')}",
            ]
        )
    lines.extend(["", "## Mechanism Interfaces", ""])
    for interface in record.get("mechanism_interfaces", []):
        if not isinstance(interface, dict):
            continue
        requires = ", ".join(_capability_statements(interface.get("requires")))
        provides = ", ".join(_capability_statements(interface.get("provides")))
        lines.append(f"- Requires [{requires}]; provides [{provides}].")
    checks = record.get("validation_checks")
    checks = checks if isinstance(checks, dict) else {}
    lines.extend(["", "## Mathematical Checks", ""])
    for heading, field in (
        ("Toy checks", "toy_checks"),
        ("Counterexample checks", "counterexample_checks"),
        ("Failed attempts", "failed_attempts"),
    ):
        items = _check_texts(checks.get(field))
        if not items:
            continue
        lines.extend(["", f"### {heading}", ""])
        lines.extend(f"- {item}" for item in items)


def render_handoff_latex(record: dict[str, Any]) -> str:
    """Render one JSON view as QED-compatible deterministic LaTeX."""
    mode = str(record.get("view", "blind"))
    direct = _is_direct_view(record)
    lines = [
        "\\begin{problem}[" + _latex_escape(str(record.get("title", ""))) + "]",
        "\\textbf{Definitions.}",
        "\\begin{itemize}",
    ]
    for term, meaning, raw_latex in _definition_latex_items(record.get("definitions")):
        if raw_latex:
            lines.append("\\item " + _latex_escape(term) + ": " + meaning)
        else:
            lines.append("\\item " + _latex_text(f"{term}: {meaning}"))
    lines.extend(["\\end{itemize}", "", "\\textbf{Assumptions.}", "\\begin{enumerate}"])
    for item in _latex_items(record.get("assumptions")):
        lines.append("\\item " + item)
    lines.extend(["\\end{enumerate}", ""])
    if mode != "refute":
        lines.extend(
            [
                "\\textbf{Task.} " + _latex_text(str(record.get("target_question", ""))),
                "",
                "\\textbf{Positive target.} "
                + _latex_value(record.get("positive_target", {}), "statement"),
                "",
                "\\textbf{Verification conditions.}",
                "\\begin{itemize}",
            ]
        )
        for item in _latex_items(record.get("positive_target", {}).get("verification_conditions")):
            lines.append("\\item " + item)
        lines.extend(["\\end{itemize}", ""])
    refutation = record.get("refutation_target", {})
    refutation = refutation if isinstance(refutation, dict) else {}
    lines.extend(
        [
            "\\textbf{Refutation target.} "
            + _latex_value(refutation, "statement"),
        ]
    )
    witness_requirements = _latex_items(refutation.get("witness_requirements"))
    if witness_requirements:
        lines.extend(["\\textbf{Witness requirements.}", "\\begin{itemize}"])
        lines.extend("\\item " + item for item in witness_requirements)
        lines.extend(["\\end{itemize}", ""])
    lines.extend(
        [
            (
                "\\textbf{Refutation verification conditions.}"
                if direct
                else "\\textbf{Validation conditions.}"
            ),
            "\\begin{itemize}",
        ]
    )
    for item in _latex_items(_refutation_conditions(refutation)):
        lines.append("\\item " + item)
    lines.extend(["\\end{itemize}", ""])
    lines.extend(["\\textbf{Open obligations.}", "\\begin{enumerate}"])
    for item in _latex_items(record.get("open_obligations")):
        lines.append("\\item " + item)
    lines.extend(["\\end{enumerate}", ""])
    if mode == "assisted":
        if direct:
            _render_direct_assisted_latex(lines, record)
        else:
            _render_legacy_assisted_latex(lines, record)
    lines.extend(["\\textbf{Scope limits.}", "\\begin{itemize}"])
    for item in _latex_items(record.get("scope_limits")):
        lines.append("\\item " + item)
    lines.extend(["\\end{itemize}", "", "\\textbf{Scope constraints.}", "\\begin{itemize}"])
    for item in _latex_items(record.get("scope_constraints")):
        lines.append("\\item " + item)
    lines.extend(["\\end{itemize}", "", "\\textbf{Forbidden shortcuts.}", "\\begin{itemize}"])
    for item in _latex_items(record.get("forbidden_shortcuts")):
        lines.append("\\item " + item)
    lines.extend(["\\end{itemize}", "\\end{problem}", ""])
    return "\n".join(lines)


def _render_legacy_assisted_latex(
    lines: list[str], record: dict[str, Any]
) -> None:
    target_contract = record.get("target_capability_contract", {})
    frontier_ref = record.get("frontier_item_reference", {})
    impact = record.get("global_impact_path", {})
    effects = record.get("outcome_effects", {})
    lines.extend(
        [
            "\\textbf{Research frontier.} "
            + _latex_text(
                f"{frontier_ref.get('id', '')}, revision {frontier_ref.get('revision', '')}. "
                f"{impact.get('explanation', '')}"
            ),
            "\\textbf{Outcome effects.}",
            "\\begin{itemize}",
        ]
    )
    for outcome in ("proved", "refuted"):
        effect = effects.get(outcome, {}) if isinstance(effects, dict) else {}
        text = (
            f"{outcome}: establishes [{', '.join(_strings(effect.get('establishes')))}]; "
            f"refutes [{', '.join(_strings(effect.get('refutes')))}]; "
            f"unlocks [{', '.join(_strings(effect.get('unlocks')))}]."
        )
        lines.append("\\item " + _latex_text(text))
    lines.extend(["\\end{itemize}", ""])
    lines.extend(
        [
            "\\textbf{Target capability contract.} "
            + _latex_text(str(target_contract.get("target_claim_shape", ""))),
            "\\begin{itemize}",
        ]
    )
    for label, field in (
        ("primitive", "primitive_capabilities"),
        ("required nonroutine", "required_nonroutine_capabilities"),
    ):
        for capability in _capability_statements(target_contract.get(field)):
            lines.append("\\item " + _latex_text(f"{label}: {capability}"))
    lines.extend(["\\end{itemize}", ""])
    _render_mechanism_interfaces_latex(lines, record, include_ids=True)
    lines.extend(["\\textbf{Composition chain.}", "\\begin{enumerate}"])
    for step in record.get("composition_chain", []):
        if isinstance(step, dict):
            lines.append("\\item " + _latex_text(str(step.get("composition_claim", ""))))
    lines.extend(["\\end{enumerate}", ""])
    for heading, field in (
        ("Entry obligations", "entry_obligations"),
        ("Projection obligations", "projection_obligations"),
        ("Compatibility obligations", "compatibility_obligations"),
    ):
        lines.extend([f"\\textbf{{{heading}.}}", "\\begin{itemize}"])
        for item in _latex_items(record.get(field)):
            lines.append("\\item " + item)
        lines.extend(["\\end{itemize}", ""])
    lines.extend(["\\textbf{Mechanism records.}", "\\begin{itemize}"])
    for item in record.get("mechanism_references", []):
        if isinstance(item, dict):
            lines.append(
                "\\item "
                + _latex_escape(f"{item.get('id', '')}: {item.get('record_file', '')}")
            )
    lines.extend(["\\end{itemize}", ""])


def _render_direct_assisted_latex(
    lines: list[str], record: dict[str, Any]
) -> None:
    lines.extend(["\\textbf{Supporting mathematical mechanisms.}", "\\begin{enumerate}"])
    for mechanism in record.get("supporting_joint_mechanisms", []):
        if not isinstance(mechanism, dict):
            continue
        title = str(mechanism.get("title", "")).strip() or "Candidate mechanism"
        lines.append("\\item \\textbf{" + _latex_escape(title) + ".}")
        for label, field in (
            ("Proof object", "proof_object"),
            ("Key move", "key_move"),
            ("First nonroutine step", "first_nonroutine_step"),
        ):
            value = str(mechanism.get(field, "")).strip()
            if value:
                lines.append(f"\\textit{{{label}.}} " + _latex_text(value))
        derived = _latex_items(mechanism.get("derived_steps"))
        if derived:
            lines.append("\\begin{itemize}")
            lines.extend("\\item " + item for item in derived)
            lines.append("\\end{itemize}")
        boundary = mechanism.get("support_boundary")
        boundary = boundary if isinstance(boundary, dict) else {}
        supported = str(boundary.get("supported_claim", "")).strip()
        remaining = str(boundary.get("noncoverage_statement", "")).strip()
        if supported:
            lines.append("\\textit{Support.} " + _latex_text(supported))
        if remaining:
            lines.append("\\textit{Remaining boundary.} " + _latex_text(remaining))
    lines.extend(["\\end{enumerate}", ""])
    _render_mechanism_interfaces_latex(lines, record, include_ids=False)
    checks = record.get("validation_checks")
    checks = checks if isinstance(checks, dict) else {}
    lines.extend(["\\textbf{Mathematical checks.}", "\\begin{itemize}"])
    for label, field in (
        ("Toy check", "toy_checks"),
        ("Counterexample check", "counterexample_checks"),
        ("Failed attempt", "failed_attempts"),
    ):
        for item in _check_texts(checks.get(field)):
            lines.append("\\item \\textit{" + label + ".} " + _latex_text(item))
    lines.extend(["\\end{itemize}", ""])


def _render_mechanism_interfaces_latex(
    lines: list[str],
    record: dict[str, Any],
    *,
    include_ids: bool,
) -> None:
    lines.extend(["\\textbf{Mechanism interfaces.}", "\\begin{itemize}"])
    for interface in record.get("mechanism_interfaces", []):
        if not isinstance(interface, dict):
            continue
        requires = ", ".join(_capability_statements(interface.get("requires")))
        provides = ", ".join(_capability_statements(interface.get("provides")))
        prefix = f"{interface.get('mechanism_id', '')}: " if include_ids else ""
        lines.append(
            "\\item "
            + _latex_text(f"{prefix}requires [{requires}]; provides [{provides}].")
        )
    lines.extend(["\\end{itemize}", ""])


def _definition_markdown(value: Any) -> list[str]:
    return [f"- **{term}:** {meaning}" for term, meaning in _definition_items(value)]


def _definition_items(value: Any) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if isinstance(value, list):
        for item in value:
            if not isinstance(item, dict):
                continue
            out.append(
                (
                    str(item.get("id", "")),
                    str(
                        item.get("definition")
                        or item.get("meaning")
                        or item.get("statement")
                        or ""
                    ),
                )
            )
        return out
    if isinstance(value, dict):
        for term, definition in value.items():
            if isinstance(definition, dict):
                meaning = str(
                    definition.get("meaning")
                    or definition.get("definition")
                    or definition.get("statement")
                    or ""
                )
            else:
                meaning = str(definition)
            out.append((str(term), meaning))
    return out


def _definition_latex_items(value: Any) -> list[tuple[str, str, bool]]:
    """Preserve explicit LaTeX definitions while escaping plain text."""
    out: list[tuple[str, str, bool]] = []
    if isinstance(value, list):
        for item in value:
            if not isinstance(item, dict):
                continue
            term = str(item.get("id", ""))
            raw = item.get("latex")
            meaning = raw if isinstance(raw, str) and raw.strip() else (
                item.get("definition") or item.get("meaning") or item.get("statement") or ""
            )
            out.append((term, str(meaning), isinstance(raw, str) and bool(raw.strip())))
        return out
    for term, definition in _definition_items(value):
        out.append((term, definition, False))
    return out


def _latex_items(value: Any) -> list[str]:
    """Render condition records, preserving explicit ``latex`` values."""
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        if isinstance(item, dict):
            raw = item.get("latex")
            if isinstance(raw, str) and raw.strip():
                out.append(raw.strip())
                continue
        text = str(item.get("statement") if isinstance(item, dict) else item).strip()
        if text:
            out.append(_latex_text(text))
    return out


def _latex_value(value: Any, field: str) -> str:
    if isinstance(value, dict):
        raw = value.get("latex")
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
        return _latex_text(str(value.get(field, "")))
    return _latex_text(str(value or ""))


def _capability_statements(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [
        str(item.get("statement") or item.get("id") or "")
        for item in value
        if isinstance(item, dict) and (item.get("statement") or item.get("id"))
    ]


def _strings(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        if isinstance(item, dict):
            text = str(
                item.get("statement")
                or item.get("latex")
                or item.get("definition")
                or item.get("composition_claim")
                or ""
            ).strip()
        else:
            text = str(item).strip()
        if text:
            out.append(text)
    return out


def _check_texts(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        if not isinstance(item, dict):
            text = str(item).strip()
        else:
            parts = [
                str(item.get(field, "")).strip()
                for field in (
                    "setup",
                    "calculation",
                    "assumption_check",
                    "outcome",
                    "approach",
                    "failure",
                    "lesson",
                    "statement",
                )
                if str(item.get(field, "")).strip()
            ]
            text = " ".join(parts)
        if text:
            out.append(text)
    return out


def _refutation_conditions(value: Any) -> list[Any]:
    target = value if isinstance(value, dict) else {}
    conditions = target.get("validation_conditions")
    if not isinstance(conditions, list) or not conditions:
        conditions = target.get("verification_conditions")
    return conditions if isinstance(conditions, list) else []


def _is_direct_view(record: dict[str, Any]) -> bool:
    return record.get("projection_version") == "direct_prover_handoff/v1"


def render_latex_text(text: str) -> str:
    """Render plain text while retaining balanced explicit math segments."""
    return _latex_text(text)


def _latex_text(text: str) -> str:
    """Escape prose while preserving complete, explicitly delimited math."""
    value = str(text)
    pieces: list[str] = []
    plain_start = 0
    index = 0
    while index < len(value):
        opener = closer = ""
        if value.startswith("$$", index) and not _is_escaped(value, index):
            opener = closer = "$$"
        elif value.startswith("\\(", index):
            opener, closer = "\\(", "\\)"
        elif value.startswith("\\[", index):
            opener, closer = "\\[", "\\]"
        elif value[index] == "$" and not _is_escaped(value, index):
            opener = closer = "$"
        if not opener:
            index += 1
            continue
        end = _math_segment_end(value, index + len(opener), closer)
        if end < 0:
            index += len(opener)
            continue
        pieces.append(_latex_escape(value[plain_start:index]))
        pieces.append(value[index:end])
        index = end
        plain_start = end
    pieces.append(_latex_escape(value[plain_start:]))
    return "".join(pieces)


def _math_segment_end(value: str, start: int, closer: str) -> int:
    index = start
    while True:
        index = value.find(closer, index)
        if index < 0:
            return -1
        if closer.startswith("\\"):
            return index + len(closer)
        slash_count = 0
        cursor = index - 1
        while cursor >= 0 and value[cursor] == "\\":
            slash_count += 1
            cursor -= 1
        if slash_count % 2 == 0:
            return index + len(closer)
        index += len(closer)


def _is_escaped(value: str, index: int) -> bool:
    slash_count = 0
    cursor = index - 1
    while cursor >= 0 and value[cursor] == "\\":
        slash_count += 1
        cursor -= 1
    return slash_count % 2 == 1


def _latex_escape(text: str) -> str:
    replacements = {
        "\\": "\\textbackslash{}",
        "&": "\\&",
        "%": "\\%",
        "$": "\\$",
        "#": "\\#",
        "_": "\\_",
        "{": "\\{",
        "}": "\\}",
        "~": "\\textasciitilde{}",
        "^": "\\textasciicircum{}",
    }
    return "".join(replacements.get(char, char) for char in str(text))
