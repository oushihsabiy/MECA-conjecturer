"""Source-library loading for source-grounded research pipelines."""

from __future__ import annotations

import json
import pathlib
import re
from typing import Any

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "for", "from",
    "has", "have", "if", "in", "into", "is", "it", "may", "of", "on",
    "or", "that", "the", "then", "this", "to", "under", "with", "without",
}


def tokens(text: str) -> list[str]:
    raw = re.findall(r"[A-Za-z][A-Za-z0-9_+-]{2,}", text.lower())
    return [tok for tok in raw if tok not in _STOPWORDS]


def load_source_pack(
    source_dir: str | pathlib.Path,
    focus: str,
    max_files: int,
    max_chars: int,
    repo_root: str | pathlib.Path | None = None,
) -> dict[str, Any]:
    source = pathlib.Path(source_dir)
    root = pathlib.Path(repo_root) if repo_root else pathlib.Path.cwd()
    files: list[pathlib.Path] = []
    for pattern in (
        "*/cards/papers.jsonl",
        "*/gaps_openproblems.md",
        "*/gaps/*.json",
        "*/structure.md",
        "*/index_supplement/core_items.json",
        "*/index_supplement/open_directions.json",
        "*/index_supplement/complexity_cells.json",
        "*/intermediate/core_items.json",
    ):
        files.extend(source.glob(pattern))

    focus_tokens = set(tokens(focus))

    def score(path: pathlib.Path) -> tuple[int, int, str]:
        text = str(path).lower().replace("_", " ")
        match = -sum(1 for tok in focus_tokens if tok in text)
        prio, path_str = _priority(path)
        return (match, prio, path_str)

    selected = sorted(set(files), key=score)[:max_files]
    docs: list[dict[str, Any]] = []
    used_chars = 0
    for path in selected:
        if used_chars >= max_chars:
            break
        text = _safe_load_text(path, max_chars=min(12000, max_chars - used_chars))
        used_chars += len(text)
        docs.append({
            "path": _display_path(path, root),
            "paper_id": path.relative_to(source).parts[0] if path.is_relative_to(source) else "",
            "kind": path.name,
            "excerpt": text,
        })
    return {"focus": focus, "source_dir": str(source), "documents": docs}


def source_chunks(source_pack: dict[str, Any]) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    for doc in source_pack.get("documents", []):
        text = str(doc.get("excerpt", ""))
        path = str(doc.get("path", ""))
        parts = re.split(r"\n(?=#{1,4}\s)|\n\s*\n", text)
        for idx, part in enumerate(parts):
            part = part.strip()
            if len(part) < 60:
                continue
            chunks.append({
                "path": path,
                "chunk_id": idx,
                "text": part[:1800],
                "tokens": set(tokens(part)),
            })
    return chunks


def _safe_load_text(path: pathlib.Path, max_chars: int = 12000) -> str:
    try:
        if path.suffix == ".jsonl":
            rows = []
            with path.open(encoding="utf-8") as f:
                for idx, line in enumerate(f):
                    if idx >= 20:
                        break
                    line = line.strip()
                    if line:
                        rows.append(json.loads(line))
            return json.dumps(rows, ensure_ascii=False, indent=2)[:max_chars]
        if path.suffix == ".json":
            data = json.loads(path.read_text(encoding="utf-8"))
            return json.dumps(data, ensure_ascii=False, indent=2)[:max_chars]
        return path.read_text(encoding="utf-8", errors="ignore")[:max_chars]
    except Exception as exc:
        return f"[could not load {path}: {exc}]"


def _priority(path: pathlib.Path) -> tuple[int, str]:
    name = path.name
    if name == "papers.jsonl":
        return (0, str(path))
    if path.parent.name == "gaps" and path.suffix == ".json":
        return (1, str(path))
    if name == "gaps_openproblems.md":
        return (1, str(path))
    if name == "structure.md":
        return (2, str(path))
    if name in {"core_items.json", "open_directions.json", "complexity_cells.json"}:
        return (3, str(path))
    if name in {"source_spans.jsonl", "results.jsonl", "assumptions.jsonl"}:
        return (4, str(path))
    return (9, str(path))


def _display_path(path: pathlib.Path, repo_root: pathlib.Path) -> str:
    try:
        return str(path.relative_to(repo_root))
    except ValueError:
        return str(path)
