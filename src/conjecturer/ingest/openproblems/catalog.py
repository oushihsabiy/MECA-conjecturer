"""Inventory explicit questions in an OpenProblems tree deterministically."""

from __future__ import annotations

import dataclasses
import hashlib
import pathlib
import re

_PROBLEM_HEADING = re.compile(r"^##\s+(?P<number>\d+)\.\s+(?P<title>.+?)\s*$")
_QUESTION_HEADING = re.compile(
    r"^\*\*(?P<kind>Question|Conjecture|Problem)\s+"
    r"(?P<label>\d+(?:\.\d+)*)(?P<descriptor>.*?)\.\*\*\s*(?P<body>.*)$"
)
_KNOWN_RESULTS_HEADING = re.compile(r"^###\s+\d+\.\s+Known Results?\s*$")


@dataclasses.dataclass(frozen=True)
class OpenProblemQuestion:
    """One explicit source question and its containing problem section."""

    id: str
    source_file: pathlib.Path
    relative_file: str
    source_sha256: str
    problem_number: str
    problem_title: str
    kind: str
    label: str
    question_title: str
    question_text: str
    question_line: int
    question_end_line: int
    section_start_line: int
    section_end_line: int

    @property
    def source_ref(self) -> str:
        return f"{self.source_file}#L{self.question_line}-L{self.question_end_line}"

    def to_dict(self) -> dict[str, object]:
        payload = dataclasses.asdict(self)
        payload["source_file"] = str(self.source_file)
        payload["source_ref"] = self.source_ref
        return payload


def discover_questions(source_dir: str | pathlib.Path) -> list[OpenProblemQuestion]:
    """Return every explicit Question/Conjecture/Problem in source order."""

    root = pathlib.Path(source_dir).expanduser().resolve()
    problem_root = root / "open_problems"
    if not problem_root.is_dir():
        raise FileNotFoundError(
            f"OpenProblems source must contain an open_problems directory: {root}"
        )

    questions: list[OpenProblemQuestion] = []
    for source_file in sorted(problem_root.rglob("*.md")):
        questions.extend(_questions_from_file(root, source_file.resolve()))

    if not questions:
        raise ValueError(f"no explicit OpenProblems questions found under {problem_root}")
    ids = [item.id for item in questions]
    if len(ids) != len(set(ids)):
        duplicates = sorted({item for item in ids if ids.count(item) > 1})
        raise ValueError(f"duplicate OpenProblems question ids: {duplicates}")
    return questions


def select_questions(
    questions: list[OpenProblemQuestion],
    *,
    only: str = "",
    match: str = "",
    limit: int = 0,
) -> list[OpenProblemQuestion]:
    """Apply exact-id and case-insensitive text filters in source order."""

    selected = list(questions)
    only_ids = {item.strip() for item in only.split(",") if item.strip()}
    if only_ids:
        available = {item.id for item in questions}
        unknown = sorted(only_ids - available)
        if unknown:
            raise ValueError(f"unknown OpenProblems question ids: {unknown}")
        selected = [item for item in selected if item.id in only_ids]

    needle = match.strip().casefold()
    if needle:
        selected = [
            item
            for item in selected
            if needle
            in "\n".join(
                (
                    item.id,
                    item.problem_title,
                    item.question_title,
                    item.question_text,
                )
            ).casefold()
        ]

    if limit < 0:
        raise ValueError("limit must be nonnegative")
    if limit:
        selected = selected[:limit]
    if not selected:
        raise ValueError("question filters selected no OpenProblems entries")
    return selected


def _questions_from_file(
    source_root: pathlib.Path,
    source_file: pathlib.Path,
) -> list[OpenProblemQuestion]:
    text = source_file.read_text(encoding="utf-8")
    lines = text.splitlines()
    relative_file = source_file.relative_to(source_root).as_posix()
    source_sha256 = hashlib.sha256(text.encode("utf-8")).hexdigest()

    sections: list[tuple[int, str, str]] = []
    for line_index, line in enumerate(lines):
        match = _PROBLEM_HEADING.match(line)
        if match:
            sections.append(
                (line_index, match.group("number"), match.group("title").strip())
            )

    records: list[OpenProblemQuestion] = []
    for section_index, (start, problem_number, problem_title) in enumerate(sections):
        end = sections[section_index + 1][0] - 1 if section_index + 1 < len(sections) else len(lines) - 1
        question_lines: list[tuple[int, re.Match[str]]] = []
        for line_index in range(start, end + 1):
            question_match = _QUESTION_HEADING.match(lines[line_index])
            if question_match:
                question_lines.append((line_index, question_match))

        for question_index, (line_index, question_match) in enumerate(question_lines):
            question_end = _question_end_line(
                lines,
                line_index=line_index,
                section_end=end,
                next_question_line=(
                    question_lines[question_index + 1][0]
                    if question_index + 1 < len(question_lines)
                    else None
                ),
            )
            kind = question_match.group("kind")
            label = question_match.group("label")
            descriptor = _clean_descriptor(question_match.group("descriptor"))
            body_lines = [question_match.group("body").strip()]
            body_lines.extend(line.strip() for line in lines[line_index + 1 : question_end + 1])
            question_text = "\n".join(line for line in body_lines if line).strip()
            question_title = descriptor or _short_title(question_text)
            record_id = f"{relative_file}#{kind.lower()}-{label}"
            records.append(
                OpenProblemQuestion(
                    id=record_id,
                    source_file=source_file,
                    relative_file=relative_file,
                    source_sha256=source_sha256,
                    problem_number=problem_number,
                    problem_title=problem_title,
                    kind=kind,
                    label=label,
                    question_title=question_title,
                    question_text=question_text,
                    question_line=line_index + 1,
                    question_end_line=question_end + 1,
                    section_start_line=start + 1,
                    section_end_line=end + 1,
                )
            )
    return records


def _question_end_line(
    lines: list[str],
    *,
    line_index: int,
    section_end: int,
    next_question_line: int | None,
) -> int:
    upper_bound = (
        next_question_line - 1 if next_question_line is not None else section_end
    )
    for index in range(line_index + 1, upper_bound + 1):
        if _KNOWN_RESULTS_HEADING.match(lines[index]):
            return _previous_nonempty_line(lines, line_index, index - 1)
    return _previous_nonempty_line(lines, line_index, upper_bound)


def _previous_nonempty_line(lines: list[str], minimum: int, index: int) -> int:
    while index > minimum and not lines[index].strip():
        index -= 1
    return index


def _clean_descriptor(value: str) -> str:
    descriptor = value.strip()
    if descriptor.startswith("."):
        descriptor = descriptor[1:].strip()
    if descriptor.startswith("(") and descriptor.endswith(")"):
        descriptor = descriptor[1:-1].strip()
    return descriptor


def _short_title(text: str, *, limit: int = 100) -> str:
    compact = " ".join(text.split())
    sentence = compact.split("?", 1)[0].split(".", 1)[0].strip()
    if len(sentence) <= limit:
        return sentence
    return sentence[: limit - 3].rstrip() + "..."


__all__ = ["OpenProblemQuestion", "discover_questions", "select_questions"]
