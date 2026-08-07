"""Corpus-scoped deterministic full-text retrieval for runtime roles.

The index is intentionally small and dependency-free: source files are split
into structure-aware chunks and stored in a SQLite FTS5 table.  Runtime roles
can call the module as a CLI and receive JSON without embedding corpus content
in their initial prompt payload.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import os
import pathlib
import re
import sqlite3
import tempfile
import time
from collections.abc import Iterable, Sequence
from contextlib import closing
from typing import Any
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request, urlopen

INDEX_SCHEMA_VERSION = "retrieval_index/v1"
RESULT_SCHEMA_VERSION = "retrieval_results/v1"
EVIDENCE_RECEIPT_SCHEMA_VERSION = "retrieval_evidence_receipt/v1"
DEFAULT_TOP_K = 8
DEFAULT_MAX_PER_PAPER = 2
DEFAULT_CHUNK_CHARS = 1800
DEFAULT_SCHOLAR_API_BASE_URL = "https://scholar.reaslab.io"
DEFAULT_SCHOLAR_TIMEOUT_SECONDS = 120.0
DEFAULT_SCHOLAR_MAX_RETRIES = 2
DEFAULT_SCHOLAR_RETRY_BACKOFF_SECONDS = 2.0
SCHOLAR_USER_AGENT = "Conjecturer-ReaScholar/1.0"
SCHOLAR_CACHE_SCHEMA_VERSION = "scholar_request_cache/v1"
SCHOLAR_SEARCH_MODES = (
    "fast",
    "agent",
    "model",
    "algorithm",
    "theorem",
    "code",
)

_INDEXED_SUFFIXES = frozenset({".json", ".jsonl", ".md", ".markdown"})
_EXCLUDED_DIRS = frozenset(
    {
        ".codex-home",
        ".git",
        "__pycache__",
        "evaluation",
        "evaluations",
        "expected-output",
        "expected-outputs",
        "expected_outputs",
        "logs",
        "oracle",
        "oracles",
        "private",
        "work",
    }
)
EXCLUDED_DIR_NAMES = tuple(sorted(_EXCLUDED_DIRS))
_EXCLUDED_FILE_STEMS = frozenset(
    {"ground_truth", "hidden_oracle", "oracle", "expected_output", "expected_outputs"}
)
EXCLUDED_FILE_STEMS = tuple(sorted(_EXCLUDED_FILE_STEMS))
_HEADING_RE = re.compile(r"^\s*#{1,6}\s+(.+?)\s*$")
_QUERY_TOKEN_RE = re.compile(r"[\w]+", re.UNICODE)
_LINE_FRAGMENT_RE = re.compile(r"^L(?P<start>[1-9]\d*)(?:-L?(?P<end>[1-9]\d*))?$")
_RRF_CONSTANT = 60


@dataclasses.dataclass(frozen=True)
class IndexManifest:
    """Stable metadata describing a built retrieval index."""

    schema_version: str
    corpus_root: str
    corpus_hash: str
    file_count: int
    chunk_count: int

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass(frozen=True)
class RetrievalHit:
    """One ranked source chunk returned by :func:`search`."""

    chunk_id: str
    paper_id: str
    path: str
    kind: str
    title: str
    heading: str
    line_start: int
    line_end: int
    content_hash: str
    score: float
    text: str
    snippet: str

    def to_dict(self) -> dict[str, Any]:
        payload = dataclasses.asdict(self)
        payload["evidence_receipt"] = {
            "schema_version": EVIDENCE_RECEIPT_SCHEMA_VERSION,
            "chunk_id": self.chunk_id,
            "locator": _line_locator(self.path, self.line_start, self.line_end),
            "content_hash": self.content_hash,
            "line_start": self.line_start,
            "line_end": self.line_end,
            "excerpt": self.text,
        }
        return payload


@dataclasses.dataclass(frozen=True)
class _Chunk:
    chunk_id: str
    paper_id: str
    path: str
    kind: str
    title: str
    heading: str
    body: str
    line_start: int
    line_end: int
    content_hash: str


def scholar_search(
    query: str,
    *,
    base_url: str = DEFAULT_SCHOLAR_API_BASE_URL,
    top_k: int = DEFAULT_TOP_K,
    mode: str = "agent",
    include_details: bool = False,
    theorem_source: str = "all",
    algorithm_search: bool = False,
    year_to: int | None = None,
    timeout_seconds: float = DEFAULT_SCHOLAR_TIMEOUT_SECONDS,
    max_retries: int = DEFAULT_SCHOLAR_MAX_RETRIES,
    retry_backoff_seconds: float = DEFAULT_SCHOLAR_RETRY_BACKOFF_SECONDS,
) -> dict[str, Any]:
    """Query the configured ReaScholar structured search endpoint."""

    normalized_query = str(query).strip()
    if not normalized_query:
        raise ValueError("query must not be empty")
    if not 1 <= int(top_k) <= 100:
        raise ValueError("top_k must be between 1 and 100")
    normalized_mode = str(mode).strip().casefold().removesuffix("-mode")
    if normalized_mode not in SCHOLAR_SEARCH_MODES:
        raise ValueError(
            f"unsupported scholar search mode {mode!r}; "
            f"expected one of {SCHOLAR_SEARCH_MODES}"
        )
    if theorem_source not in {"all", "paper", "book"}:
        raise ValueError("theorem_source must be one of: all, paper, book")
    effective_year_to = _effective_scholar_year_to(year_to)
    filters: dict[str, Any] = {}
    if normalized_mode == "theorem":
        filters["theorem_source"] = theorem_source
    if algorithm_search:
        filters["alg_search"] = True
    if effective_year_to is not None:
        filters["year_to"] = effective_year_to
    payload = {
        "query": normalized_query,
        "top_k": int(top_k),
        "mode": normalized_mode,
        "response_format": "structured",
        "filters": filters,
        "include_details": bool(include_details),
    }
    result = _scholar_request_json(
        base_url,
        "/api/search",
        method="POST",
        payload=payload,
        timeout_seconds=timeout_seconds,
        max_retries=max_retries,
        retry_backoff_seconds=retry_backoff_seconds,
    )
    if result.get("api_version") != "search-v1" or not isinstance(
        result.get("results"), list
    ):
        raise RuntimeError("ReaScholar search returned an invalid structured response")
    return _compact_scholar_search_response(result, year_to=effective_year_to)


def scholar_paper(
    paper_key: str,
    *,
    base_url: str = DEFAULT_SCHOLAR_API_BASE_URL,
    include_markdown: bool = False,
    markdown_max_chars: int = 20000,
    include_prover: bool = False,
    statement_limit: int = 24,
    year_to: int | None = None,
    timeout_seconds: float = DEFAULT_SCHOLAR_TIMEOUT_SECONDS,
    max_retries: int = DEFAULT_SCHOLAR_MAX_RETRIES,
    retry_backoff_seconds: float = DEFAULT_SCHOLAR_RETRY_BACKOFF_SECONDS,
) -> dict[str, Any]:
    """Fetch one structured ReaScholar paper detail record."""

    normalized_key = str(paper_key).strip()
    if not normalized_key:
        raise ValueError("paper_key must not be empty")
    if not 1000 <= int(markdown_max_chars) <= 200000:
        raise ValueError("markdown_max_chars must be between 1000 and 200000")
    if int(statement_limit) < 1:
        raise ValueError("statement_limit must be at least 1")
    effective_year_to = _effective_scholar_year_to(year_to)
    query = urlencode(
        {
            "include_markdown": str(bool(include_markdown)).lower(),
            "markdown_max_chars": int(markdown_max_chars),
            "include_prover": str(bool(include_prover)).lower(),
            "statement_limit": int(statement_limit),
        }
    )
    result = _scholar_request_json(
        base_url,
        f"/api/search/papers/{quote(normalized_key, safe='')}?{query}",
        method="GET",
        timeout_seconds=timeout_seconds,
        max_retries=max_retries,
        retry_backoff_seconds=retry_backoff_seconds,
    )
    if result.get("api_version") != "search-v1" or not result.get("paper_key"):
        raise RuntimeError("ReaScholar paper endpoint returned an invalid response")
    return _compact_scholar_paper_response(
        result,
        include_prover=include_prover,
        year_to=effective_year_to,
    )


def _compact_scholar_search_response(
    result: dict[str, Any], *, year_to: int | None = None
) -> dict[str, Any]:
    envelope_keys = (
        "api_version",
        "query",
        "top_k",
        "mode",
        "result_count",
        "query_plan",
        "diagnostics",
    )
    result_keys = (
        "rank",
        "result_type",
        "paper_key",
        "score",
        "title",
        "authors",
        "year",
        "doi",
        "category",
        "domain",
        "flags",
        "schema_match",
        "agent",
        "label",
        "statement_type",
        "statement",
        "source_kind",
        "source",
        "context",
        "links",
        "summary_markdown",
        "detail",
        "details",
    )
    source_results = [
        item
        for item in result.get("results", [])
        if isinstance(item, dict)
        and (year_to is None or _year_is_allowed(item.get("year"), year_to))
    ]
    compact = {key: result[key] for key in envelope_keys if key in result}
    compact["results"] = [
        {key: _drop_raw_fields(item[key]) for key in result_keys if key in item}
        for item in source_results
    ]
    if year_to is not None:
        compact["result_count"] = len(compact["results"])
        compact["year_to"] = year_to
    return compact


def _compact_scholar_paper_response(
    result: dict[str, Any], *, include_prover: bool, year_to: int | None = None
) -> dict[str, Any]:
    keys = (
        "api_version",
        "paper_key",
        "title",
        "links",
        "display",
        "summary_markdown",
        "markdown",
    )
    compact = {key: _drop_raw_fields(result[key]) for key in keys if key in result}
    year = _scholar_paper_year(result)
    if year_to is not None and not _year_is_allowed(year, year_to):
        raise RuntimeError(
            "ReaScholar paper detail is missing a valid pre-cutoff publication year"
        )
    if year is not None:
        compact["year"] = year
    raw = result.get("raw")
    if include_prover and isinstance(raw, dict) and raw.get("prover_v4") is not None:
        compact["prover"] = raw["prover_v4"]
    return compact


def _effective_scholar_year_to(year_to: int | None) -> int | None:
    values: list[int] = []
    if year_to is not None:
        if isinstance(year_to, bool) or not isinstance(year_to, int):
            raise ValueError("year_to must be a positive integer")
        values.append(year_to)
    environment_value = os.environ.get("CONJECTURER_SCHOLAR_MAX_YEAR", "").strip()
    if environment_value:
        try:
            values.append(int(environment_value))
        except ValueError as exc:
            raise ValueError(
                "CONJECTURER_SCHOLAR_MAX_YEAR must be a positive integer"
            ) from exc
    if any(value < 1 for value in values):
        raise ValueError("year_to must be a positive integer")
    return min(values) if values else None


def _year_is_allowed(value: Any, year_to: int) -> bool:
    return not isinstance(value, bool) and isinstance(value, int) and value <= year_to


def _scholar_paper_year(result: dict[str, Any]) -> int | None:
    display = result.get("display")
    if not isinstance(display, dict):
        return None
    overview = display.get("overview")
    if not isinstance(overview, dict):
        return None
    publication = overview.get("publication")
    if not isinstance(publication, dict):
        return None
    year = publication.get("year")
    if isinstance(year, bool) or not isinstance(year, int):
        return None
    return year


def _drop_raw_fields(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _drop_raw_fields(item)
            for key, item in value.items()
            if key != "raw"
        }
    if isinstance(value, list):
        return [_drop_raw_fields(item) for item in value]
    return value


def _scholar_request_json(
    base_url: str,
    path: str,
    *,
    method: str,
    payload: dict[str, Any] | None = None,
    timeout_seconds: float,
    max_retries: int,
    retry_backoff_seconds: float,
) -> dict[str, Any]:
    base = normalize_scholar_base_url(base_url)
    if float(timeout_seconds) <= 0:
        raise ValueError("timeout_seconds must be positive")
    if int(max_retries) < 0:
        raise ValueError("max_retries must be nonnegative")
    if float(retry_backoff_seconds) < 0:
        raise ValueError("retry_backoff_seconds must be nonnegative")
    request_record = {
        "base_url": base,
        "path": path,
        "method": str(method).upper(),
        "payload": payload,
    }
    cache_path = _scholar_cache_path(request_record)
    if cache_path is not None and cache_path.is_file():
        cached = _load_scholar_cache(cache_path, request_record)
        if cached is not None:
            return cached
    body = None
    headers = {
        "Accept": "application/json",
        "User-Agent": SCHOLAR_USER_AGENT,
    }
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = Request(base + path, data=body, headers=headers, method=method)
    raw: bytes | None = None
    last_error: OSError | None = None
    for attempt in range(int(max_retries) + 1):
        try:
            with urlopen(request, timeout=float(timeout_seconds)) as response:
                raw = response.read()
            break
        except HTTPError as exc:
            if exc.code not in {408, 425, 429, 500, 502, 503, 504}:
                raise RuntimeError(f"ReaScholar request failed: {exc}") from exc
            last_error = exc
        except OSError as exc:
            last_error = exc
        if attempt < int(max_retries):
            time.sleep(float(retry_backoff_seconds) * (2**attempt))
    if raw is None:
        raise RuntimeError(f"ReaScholar request failed: {last_error}") from last_error
    try:
        result = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("ReaScholar returned invalid JSON") from exc
    if not isinstance(result, dict):
        raise RuntimeError("ReaScholar response must be a JSON object")
    if cache_path is not None:
        _write_scholar_cache(cache_path, request_record, result)
    return result


def _scholar_cache_path(request_record: dict[str, Any]) -> pathlib.Path | None:
    configured = os.environ.get("CONJECTURER_SCHOLAR_CACHE_DIR", "").strip()
    if not configured:
        return None
    root = pathlib.Path(configured).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(
        json.dumps(
            request_record,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    return root / f"{digest}.json"


def _load_scholar_cache(
    path: pathlib.Path, request_record: dict[str, Any]
) -> dict[str, Any] | None:
    try:
        cached = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if (
        not isinstance(cached, dict)
        or cached.get("schema_version") != SCHOLAR_CACHE_SCHEMA_VERSION
        or cached.get("request") != request_record
        or not isinstance(cached.get("response"), dict)
    ):
        return None
    return cached["response"]


def _write_scholar_cache(
    path: pathlib.Path,
    request_record: dict[str, Any],
    response: dict[str, Any],
) -> None:
    value = {
        "schema_version": SCHOLAR_CACHE_SCHEMA_VERSION,
        "request": request_record,
        "response": response,
    }
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    temporary = pathlib.Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, sort_keys=True)
            handle.write("\n")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def normalize_scholar_base_url(base_url: str) -> str:
    value = str(base_url).strip().rstrip("/")
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("scholar API base URL must be an absolute HTTP(S) URL")
    if parsed.path not in {"", "/"} or parsed.params or parsed.query or parsed.fragment:
        raise ValueError("scholar API base URL must contain only scheme and authority")
    return value


def build_index(
    corpus_root: str | pathlib.Path,
    index_file: str | pathlib.Path,
    *,
    excluded_paths: Sequence[str | pathlib.Path] = (),
) -> IndexManifest:
    """Build an atomic FTS5 index for the explicitly supplied corpus root.

    Only Markdown, JSON, and JSONL files below ``corpus_root`` are considered.
    Private/evaluation artifact directories and symlinks resolving outside the
    root are ignored. Explicit ``excluded_paths`` support output directories
    nested under the corpus root. The corpus hash covers the schema version,
    relative file paths, and source bytes, so it is independent of the
    machine-specific root.
    """

    root = _validated_corpus_root(corpus_root)
    destination = pathlib.Path(index_file).expanduser().resolve()
    if destination.exists() and destination.is_dir():
        raise IsADirectoryError(f"retrieval index path is a directory: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)

    excluded_roots = _normalize_excluded_roots(root, excluded_paths)
    files = list(_iter_source_files(root, excluded_roots=excluded_roots))
    corpus_hash = _corpus_hash(files, root)
    reusable = _reusable_manifest(destination, root, corpus_hash, len(files))
    if reusable is not None:
        return reusable
    chunks = [
        chunk
        for path in files
        for chunk in _chunks_for_file(path, root, DEFAULT_CHUNK_CHARS)
    ]
    manifest = IndexManifest(
        schema_version=INDEX_SCHEMA_VERSION,
        corpus_root=str(root),
        corpus_hash=corpus_hash,
        file_count=len(files),
        chunk_count=len(chunks),
    )

    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent
    )
    os.close(descriptor)
    temporary = pathlib.Path(temporary_name)
    temporary.unlink()
    try:
        _write_index(temporary, manifest, chunks)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return manifest


def _reusable_manifest(
    index_file: pathlib.Path,
    corpus_root: pathlib.Path,
    corpus_hash: str,
    file_count: int,
) -> IndexManifest | None:
    """Return a verified existing manifest, or signal a full rebuild."""

    if not index_file.is_file():
        return None
    try:
        manifest = load_manifest(index_file)
        if (
            manifest.schema_version != INDEX_SCHEMA_VERSION
            or manifest.corpus_hash != corpus_hash
            or manifest.corpus_root != str(corpus_root)
            or manifest.file_count != file_count
        ):
            return None
        with closing(_open_read_only(index_file)) as connection:
            integrity = connection.execute("PRAGMA quick_check").fetchone()[0]
            chunk_count = connection.execute("SELECT count(*) FROM chunks").fetchone()[0]
            fts_count = connection.execute("SELECT count(*) FROM chunks_fts").fetchone()[0]
        if (
            integrity != "ok"
            or chunk_count != manifest.chunk_count
            or fts_count != manifest.chunk_count
        ):
            return None
        return manifest
    except (OSError, sqlite3.DatabaseError, TypeError, ValueError):
        return None


def load_manifest(index_file: str | pathlib.Path) -> IndexManifest:
    """Read and validate the manifest stored in an existing index."""

    with closing(_open_read_only(index_file)) as connection:
        row = connection.execute(
            "SELECT value FROM metadata WHERE key = 'manifest'"
        ).fetchone()
    if row is None:
        raise ValueError("retrieval index has no manifest")
    try:
        payload = json.loads(row[0])
        manifest = IndexManifest(**payload)
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError("retrieval index contains an invalid manifest") from exc
    if manifest.schema_version != INDEX_SCHEMA_VERSION:
        raise ValueError(
            "unsupported retrieval index schema: "
            f"{manifest.schema_version!r}; expected {INDEX_SCHEMA_VERSION!r}"
        )
    return manifest


def search(
    index_file: str | pathlib.Path,
    queries: str | Sequence[str],
    top_k: int = DEFAULT_TOP_K,
    max_per_paper: int = DEFAULT_MAX_PER_PAPER,
) -> list[RetrievalHit]:
    """Search an index and combine multiple query rankings with RRF.

    Query text is tokenized and quoted before it reaches FTS5.  FTS operators
    supplied by a caller are therefore treated as ordinary search terms rather
    than executable MATCH syntax.
    """

    if top_k < 1:
        raise ValueError("top_k must be at least 1")
    if max_per_paper < 1:
        raise ValueError("max_per_paper must be at least 1")
    query_list = _normalize_queries(queries)
    if not query_list:
        return []

    candidate_limit = max(32, top_k * max(4, max_per_paper))
    aggregate: dict[int, dict[str, Any]] = {}
    with closing(_open_read_only(index_file)) as connection:
        _validate_schema(connection)
        for query in query_list:
            ranked = _search_one_query(connection, query, candidate_limit)
            for rank, candidate in enumerate(ranked, start=1):
                row_id = int(candidate["rowid"])
                entry = aggregate.setdefault(
                    row_id,
                    {
                        "candidate": candidate,
                        "score": 0.0,
                        "best_rank": rank,
                    },
                )
                entry["score"] += 1.0 / (_RRF_CONSTANT + rank)
                entry["best_rank"] = min(entry["best_rank"], rank)
                if rank == entry["best_rank"]:
                    entry["candidate"] = candidate

    ordered = sorted(
        aggregate.values(),
        key=lambda item: (
            -item["score"],
            item["best_rank"],
            item["candidate"]["path"],
            item["candidate"]["rowid"],
        ),
    )
    per_paper: dict[str, int] = {}
    hits: list[RetrievalHit] = []
    for item in ordered:
        candidate = item["candidate"]
        group = candidate["paper_id"] or candidate["path"]
        if per_paper.get(group, 0) >= max_per_paper:
            continue
        per_paper[group] = per_paper.get(group, 0) + 1
        hits.append(
            RetrievalHit(
                chunk_id=candidate["chunk_id"],
                paper_id=candidate["paper_id"],
                path=candidate["path"],
                kind=candidate["kind"],
                title=candidate["title"],
                heading=candidate["heading"],
                line_start=int(candidate["line_start"]),
                line_end=int(candidate["line_end"]),
                content_hash=candidate["content_hash"],
                score=round(float(item["score"]), 12),
                text=candidate["body"],
                snippet=candidate["snippet"],
            )
        )
        if len(hits) >= top_k:
            break
    return hits


def build_local_evidence_receipt(
    locator: str,
    corpus_root: str | pathlib.Path,
    *,
    max_lines: int = 200,
) -> dict[str, Any] | None:
    """Build a deterministic receipt for an exact line range in the corpus."""

    if max_lines < 1:
        raise ValueError("max_lines must be at least 1")
    text = str(locator or "").strip()
    if not text or "#" not in text:
        return None
    path_text, fragment = text.rsplit("#", 1)
    match = _LINE_FRAGMENT_RE.fullmatch(fragment)
    if match is None:
        return None
    line_start = int(match.group("start"))
    line_end = int(match.group("end") or line_start)
    if line_end < line_start or line_end - line_start + 1 > max_lines:
        return None

    root = pathlib.Path(corpus_root).expanduser().resolve()
    source = pathlib.Path(path_text).expanduser()
    source = source.resolve() if source.is_absolute() else (root / source).resolve()
    try:
        relative = source.relative_to(root)
    except ValueError:
        return None
    if not source.is_file() or source.is_symlink():
        return None
    lines = source.read_text(encoding="utf-8", errors="replace").splitlines()
    if line_end > len(lines):
        return None
    excerpt = "\n".join(lines[line_start - 1 : line_end]).strip()
    if not excerpt:
        return None
    content_hash = hashlib.sha256(excerpt.encode("utf-8")).hexdigest()
    canonical_locator = _line_locator(str(source), line_start, line_end)
    receipt = {
        "schema_version": EVIDENCE_RECEIPT_SCHEMA_VERSION,
        "locator": canonical_locator,
        "relative_locator": _line_locator(relative.as_posix(), line_start, line_end),
        "content_hash": content_hash,
        "line_start": line_start,
        "line_end": line_end,
        "excerpt": excerpt,
    }
    receipt["receipt_hash"] = _receipt_hash(receipt)
    return receipt


def verify_local_evidence_receipt(
    receipt: Any,
    corpus_root: str | pathlib.Path,
) -> bool:
    """Rebuild a local receipt from source bytes and compare every bound field."""

    if not isinstance(receipt, dict):
        return False
    if receipt.get("schema_version") != EVIDENCE_RECEIPT_SCHEMA_VERSION:
        return False
    expected = build_local_evidence_receipt(
        str(receipt.get("locator", "")),
        corpus_root,
    )
    return bool(expected and expected == receipt)


def verify_indexed_evidence_receipt(
    index_file: str | pathlib.Path,
    receipt: Any,
) -> bool:
    """Verify a search-result receipt against the immutable local index."""

    if not isinstance(receipt, dict):
        return False
    if receipt.get("schema_version") != EVIDENCE_RECEIPT_SCHEMA_VERSION:
        return False
    chunk_id = str(receipt.get("chunk_id", "")).strip()
    if not chunk_id:
        return False
    with closing(_open_read_only(index_file)) as connection:
        _validate_schema(connection)
        row = connection.execute(
            """
            SELECT chunk_id, path, body, line_start, line_end, content_hash
            FROM chunks WHERE chunk_id = ?
            """,
            (chunk_id,),
        ).fetchone()
    if row is None:
        return False
    expected = {
        "schema_version": EVIDENCE_RECEIPT_SCHEMA_VERSION,
        "chunk_id": row["chunk_id"],
        "locator": _line_locator(row["path"], row["line_start"], row["line_end"]),
        "content_hash": row["content_hash"],
        "line_start": row["line_start"],
        "line_end": row["line_end"],
        "excerpt": row["body"],
    }
    return receipt == expected


def _line_locator(path: str, line_start: int, line_end: int) -> str:
    if line_start == line_end:
        return f"{path}#L{line_start}"
    return f"{path}#L{line_start}-L{line_end}"


def _receipt_hash(receipt: dict[str, Any]) -> str:
    payload = {key: value for key, value in receipt.items() if key != "receipt_hash"}
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _validated_corpus_root(corpus_root: str | pathlib.Path) -> pathlib.Path:
    root = pathlib.Path(corpus_root).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError(f"corpus root is not a directory: {root}")
    if root.name.casefold() in _EXCLUDED_DIRS:
        raise ValueError(f"refusing to index excluded corpus root: {root}")
    return root


def _normalize_excluded_roots(
    root: pathlib.Path,
    excluded_paths: Sequence[str | pathlib.Path],
) -> tuple[pathlib.Path, ...]:
    excluded: set[pathlib.Path] = set()
    for value in excluded_paths:
        path = pathlib.Path(value).expanduser().resolve()
        if path == root:
            raise ValueError("excluded path cannot be the corpus root")
        if path.is_relative_to(root):
            excluded.add(path)
    return tuple(sorted(excluded, key=lambda path: path.as_posix()))


def _iter_source_files(
    root: pathlib.Path,
    *,
    excluded_roots: Sequence[pathlib.Path] = (),
) -> Iterable[pathlib.Path]:
    candidates: list[tuple[str, pathlib.Path]] = []
    for directory, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        current = pathlib.Path(directory)
        dirnames[:] = sorted(
            name
            for name in dirnames
            if name.casefold() not in _EXCLUDED_DIRS
            and not (current / name).is_symlink()
            and not any(
                (current / name).resolve() == excluded
                or (current / name).resolve().is_relative_to(excluded)
                for excluded in excluded_roots
            )
        )
        for name in sorted(filenames):
            path = current / name
            if (
                path.is_symlink()
                or path.suffix.casefold() not in _INDEXED_SUFFIXES
                or path.stem.casefold() in _EXCLUDED_FILE_STEMS
                or not path.is_file()
            ):
                continue
            try:
                resolved = path.resolve(strict=True)
            except (OSError, RuntimeError):
                continue
            if not resolved.is_relative_to(root):
                continue
            if any(
                resolved == excluded or resolved.is_relative_to(excluded)
                for excluded in excluded_roots
            ):
                continue
            relative = path.relative_to(root)
            candidates.append((relative.as_posix(), resolved))
    for _, path in sorted(candidates, key=lambda item: item[0]):
        yield path


def _corpus_hash(files: Sequence[pathlib.Path], root: pathlib.Path) -> str:
    digest = hashlib.sha256()
    digest.update(INDEX_SCHEMA_VERSION.encode("utf-8"))
    digest.update(b"\0")
    for path in files:
        relative = path.relative_to(root).as_posix()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def _chunks_for_file(
    path: pathlib.Path,
    root: pathlib.Path,
    max_chars: int,
) -> list[_Chunk]:
    relative = path.relative_to(root).as_posix()
    paper_id = _paper_id(relative)
    text = path.read_text(encoding="utf-8", errors="replace")
    suffix = path.suffix.casefold()
    if suffix in {".md", ".markdown"}:
        records = _markdown_records(text, path.stem, max_chars)
    elif suffix == ".jsonl":
        records = _jsonl_records(text, path.stem, max_chars)
    else:
        records = _json_records(text, path.stem, max_chars)

    chunks: list[_Chunk] = []
    for ordinal, record in enumerate(records):
        body = record["body"].strip()
        if not body:
            continue
        record_paper_id = record.get("paper_id") or paper_id
        content_hash = hashlib.sha256(body.encode("utf-8")).hexdigest()
        identity = (
            f"{relative}\0{ordinal}\0{record['heading']}\0{content_hash}"
        ).encode()
        chunk_id = "chunk-" + hashlib.sha256(identity).hexdigest()[:20]
        chunks.append(
            _Chunk(
                chunk_id=chunk_id,
                paper_id=str(record_paper_id),
                path=relative,
                kind=str(record["kind"]),
                title=str(record["title"]),
                heading=str(record["heading"]),
                body=body,
                line_start=int(record["line_start"]),
                line_end=int(record["line_end"]),
                content_hash=content_hash,
            )
        )
    return chunks


def _paper_id(relative_path: str) -> str:
    parts = pathlib.PurePosixPath(relative_path).parts
    if len(parts) > 1:
        return parts[0]
    return pathlib.PurePosixPath(relative_path).stem


def _markdown_records(
    text: str,
    fallback_title: str,
    max_chars: int,
) -> list[dict[str, Any]]:
    lines = text.splitlines()
    heading_lines = [
        (index, match.group(1).strip())
        for index, line in enumerate(lines)
        if (match := _HEADING_RE.match(line))
    ]
    title = heading_lines[0][1] if heading_lines else fallback_title
    boundaries = list(heading_lines)
    if not boundaries or boundaries[0][0] > 0:
        boundaries.insert(0, (-1, title))
    records: list[dict[str, Any]] = []
    for section_index, (heading_index, heading) in enumerate(boundaries):
        start_index = heading_index + 1
        end_index = (
            boundaries[section_index + 1][0]
            if section_index + 1 < len(boundaries)
            else len(lines)
        )
        section_lines = lines[start_index:end_index]
        for body, line_start, line_end in _split_lines(
            section_lines, start_index + 1, max_chars
        ):
            records.append(
                {
                    "paper_id": "",
                    "kind": "markdown",
                    "title": title,
                    "heading": heading,
                    "body": body,
                    "line_start": line_start,
                    "line_end": line_end,
                }
            )
    if not records and title.strip():
        line_number = heading_lines[0][0] + 1 if heading_lines else 1
        records.append(
            {
                "paper_id": "",
                "kind": "markdown",
                "title": title,
                "heading": title,
                "body": title,
                "line_start": line_number,
                "line_end": line_number,
            }
        )
    return records


def _split_lines(
    lines: Sequence[str],
    first_line_number: int,
    max_chars: int,
) -> list[tuple[str, int, int]]:
    records: list[tuple[str, int, int]] = []
    buffered: list[str] = []
    buffered_start = first_line_number

    def flush(end_line: int) -> None:
        nonlocal buffered, buffered_start
        body = "\n".join(buffered).strip()
        if body:
            records.append((body, buffered_start, end_line))
        buffered = []

    for offset, line in enumerate(lines):
        line_number = first_line_number + offset
        if len(line) > max_chars:
            if buffered:
                flush(line_number - 1)
            for start in range(0, len(line), max_chars):
                segment = line[start : start + max_chars].strip()
                if segment:
                    records.append((segment, line_number, line_number))
            buffered_start = line_number + 1
            continue
        prospective = len(line) + sum(len(item) + 1 for item in buffered)
        if buffered and prospective > max_chars:
            flush(line_number - 1)
            buffered_start = line_number
        elif not buffered:
            buffered_start = line_number
        buffered.append(line)
    if buffered:
        flush(first_line_number + len(lines) - 1)
    return records


def _jsonl_records(
    text: str,
    fallback_title: str,
    max_chars: int,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            value = line.strip()
        records.extend(
            _records_for_json_value(
                value,
                fallback_title=fallback_title,
                default_kind="jsonl",
                line_start=line_number,
                line_end=line_number,
                max_chars=max_chars,
                ordinal=line_number,
            )
        )
    return records


def _json_records(
    text: str,
    fallback_title: str,
    max_chars: int,
) -> list[dict[str, Any]]:
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        value = text
    values = value if isinstance(value, list) else [value]
    line_end = max(1, len(text.splitlines()))
    records: list[dict[str, Any]] = []
    for ordinal, item in enumerate(values, start=1):
        records.extend(
            _records_for_json_value(
                item,
                fallback_title=fallback_title,
                default_kind="json",
                line_start=1,
                line_end=line_end,
                max_chars=max_chars,
                ordinal=ordinal,
            )
        )
    return records


def _records_for_json_value(
    value: Any,
    *,
    fallback_title: str,
    default_kind: str,
    line_start: int,
    line_end: int,
    max_chars: int,
    ordinal: int,
) -> list[dict[str, Any]]:
    if isinstance(value, (dict, list)):
        body = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)
    else:
        body = str(value)
    metadata = value if isinstance(value, dict) else {}
    title = _first_text(
        metadata,
        ("title", "name", "theorem_name", "card_id", "gap_id", "id"),
        fallback_title,
    )
    heading = _first_text(
        metadata,
        ("card_type", "kind", "type", "role"),
        f"record {ordinal}",
    )
    kind = _first_text(metadata, ("card_type", "kind", "type"), default_kind)
    paper_id = _first_text(metadata, ("paper_id", "article_id"), "")
    split = _split_lines(body.splitlines(), line_start, max_chars)
    return [
        {
            "paper_id": paper_id,
            "kind": kind,
            "title": title,
            "heading": heading,
            "body": chunk_body,
            "line_start": line_start,
            "line_end": max(line_start, line_end),
        }
        for chunk_body, chunk_start, chunk_end in split
    ]


def _first_text(mapping: dict[str, Any], keys: Sequence[str], default: str) -> str:
    for key in keys:
        value = mapping.get(key)
        if isinstance(value, (str, int, float)) and str(value).strip():
            return str(value).strip()
    return default


def _write_index(
    path: pathlib.Path,
    manifest: IndexManifest,
    chunks: Sequence[_Chunk],
) -> None:
    connection = sqlite3.connect(path)
    try:
        if not connection.execute(
            "SELECT sqlite_compileoption_used('ENABLE_FTS5')"
        ).fetchone()[0]:
            raise RuntimeError("this Python SQLite build does not include FTS5")
        connection.executescript(
            """
            PRAGMA journal_mode = OFF;
            PRAGMA synchronous = OFF;
            CREATE TABLE metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE chunks (
                rowid INTEGER PRIMARY KEY,
                chunk_id TEXT NOT NULL UNIQUE,
                paper_id TEXT NOT NULL,
                path TEXT NOT NULL,
                kind TEXT NOT NULL,
                title TEXT NOT NULL,
                heading TEXT NOT NULL,
                body TEXT NOT NULL,
                line_start INTEGER NOT NULL,
                line_end INTEGER NOT NULL,
                content_hash TEXT NOT NULL
            );
            CREATE VIRTUAL TABLE chunks_fts USING fts5(
                title,
                heading,
                body,
                content='chunks',
                content_rowid='rowid',
                tokenize='unicode61 remove_diacritics 2'
            );
            """
        )
        connection.execute(
            "INSERT INTO metadata(key, value) VALUES('manifest', ?)",
            (json.dumps(manifest.to_dict(), ensure_ascii=False, sort_keys=True),),
        )
        connection.executemany(
            """
            INSERT INTO chunks(
                chunk_id, paper_id, path, kind, title, heading, body,
                line_start, line_end, content_hash
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    chunk.chunk_id,
                    chunk.paper_id,
                    chunk.path,
                    chunk.kind,
                    chunk.title,
                    chunk.heading,
                    chunk.body,
                    chunk.line_start,
                    chunk.line_end,
                    chunk.content_hash,
                )
                for chunk in chunks
            ],
        )
        connection.execute("INSERT INTO chunks_fts(chunks_fts) VALUES('rebuild')")
        connection.commit()
    finally:
        connection.close()


def _open_read_only(index_file: str | pathlib.Path) -> sqlite3.Connection:
    path = pathlib.Path(index_file).expanduser().resolve(strict=True)
    if not path.is_file():
        raise FileNotFoundError(f"retrieval index is not a file: {path}")
    uri = "file:" + quote(str(path), safe="/") + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def _validate_schema(connection: sqlite3.Connection) -> None:
    row = connection.execute(
        "SELECT value FROM metadata WHERE key = 'manifest'"
    ).fetchone()
    if row is None:
        raise ValueError("retrieval index has no manifest")
    try:
        schema_version = json.loads(row["value"])["schema_version"]
    except (KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("retrieval index contains an invalid manifest") from exc
    if schema_version != INDEX_SCHEMA_VERSION:
        raise ValueError(
            f"unsupported retrieval index schema: {schema_version!r}"
        )


def _normalize_queries(queries: str | Sequence[str]) -> list[str]:
    values = [queries] if isinstance(queries, str) else list(queries)
    normalized: list[str] = []
    seen: set[str] = set()
    for value in values:
        query = str(value).strip()
        key = query.casefold()
        if query and key not in seen:
            seen.add(key)
            normalized.append(query)
    return normalized


def _query_terms(query: str) -> list[str]:
    terms: list[str] = []
    seen: set[str] = set()
    for match in _QUERY_TOKEN_RE.finditer(query):
        term = match.group(0).strip("_").casefold()
        if not term or term in seen:
            continue
        seen.add(term)
        terms.append(term)
        if len(terms) >= 32:
            break
    return terms


def _search_one_query(
    connection: sqlite3.Connection,
    query: str,
    limit: int,
) -> list[dict[str, Any]]:
    terms = _query_terms(query)
    if not terms:
        return []
    quoted = [f'"{term.replace(chr(34), chr(34) * 2)}"' for term in terms]
    strict_expression = " AND ".join(quoted)
    broad_expression = " OR ".join(quoted)
    strict = _run_match(connection, strict_expression, limit)
    if len(strict) >= min(limit, 3) or strict_expression == broad_expression:
        return strict
    broad = _run_match(connection, broad_expression, limit)
    seen = {int(candidate["rowid"]) for candidate in strict}
    return strict + [
        candidate for candidate in broad if int(candidate["rowid"]) not in seen
    ][: max(0, limit - len(strict))]


def _run_match(
    connection: sqlite3.Connection,
    expression: str,
    limit: int,
) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT
            c.rowid,
            c.chunk_id,
            c.paper_id,
            c.path,
            c.kind,
            c.title,
            c.heading,
            c.body,
            c.line_start,
            c.line_end,
            c.content_hash,
            bm25(chunks_fts, 4.0, 3.0, 1.0) AS bm25_score,
            snippet(chunks_fts, 2, '[', ']', ' ... ', 28) AS snippet
        FROM chunks_fts
        JOIN chunks AS c ON c.rowid = chunks_fts.rowid
        WHERE chunks_fts MATCH ?
        ORDER BY bm25_score ASC, c.path ASC, c.rowid ASC
        LIMIT ?
        """,
        (expression, limit),
    ).fetchall()
    return [dict(row) for row in rows]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Query a local FTS5 corpus or the configured ReaScholar API."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    build = commands.add_parser("build", help="build or replace an index")
    build.add_argument("--corpus-root", required=True)
    build.add_argument("--index-file", required=True)

    query = commands.add_parser("search", help="query an existing index")
    query.add_argument("--index-file", required=True)
    query.add_argument("--query", action="append", required=True)
    query.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    query.add_argument(
        "--max-per-paper", type=int, default=DEFAULT_MAX_PER_PAPER
    )

    scholar_query = commands.add_parser(
        "scholar-search", help="query the ReaScholar structured search API"
    )
    scholar_query.add_argument("--base-url", default=DEFAULT_SCHOLAR_API_BASE_URL)
    scholar_query.add_argument("--query", required=True)
    scholar_query.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    scholar_query.add_argument("--mode", choices=SCHOLAR_SEARCH_MODES, default="agent")
    scholar_query.add_argument("--include-details", action="store_true")
    scholar_query.add_argument(
        "--theorem-source", choices=("all", "paper", "book"), default="all"
    )
    scholar_query.add_argument("--algorithm-search", action="store_true")
    scholar_query.add_argument("--year-to", type=int)
    scholar_query.add_argument(
        "--timeout-seconds", type=float, default=DEFAULT_SCHOLAR_TIMEOUT_SECONDS
    )
    scholar_query.add_argument(
        "--max-retries", type=int, default=DEFAULT_SCHOLAR_MAX_RETRIES
    )
    scholar_query.add_argument(
        "--retry-backoff-seconds",
        type=float,
        default=DEFAULT_SCHOLAR_RETRY_BACKOFF_SECONDS,
    )

    scholar_detail = commands.add_parser(
        "scholar-paper", help="fetch one ReaScholar structured paper record"
    )
    scholar_detail.add_argument("--base-url", default=DEFAULT_SCHOLAR_API_BASE_URL)
    scholar_detail.add_argument("--paper-key", required=True)
    scholar_detail.add_argument("--include-markdown", action="store_true")
    scholar_detail.add_argument("--markdown-max-chars", type=int, default=20000)
    scholar_detail.add_argument("--include-prover", action="store_true")
    scholar_detail.add_argument("--statement-limit", type=int, default=24)
    scholar_detail.add_argument("--year-to", type=int)
    scholar_detail.add_argument(
        "--timeout-seconds", type=float, default=DEFAULT_SCHOLAR_TIMEOUT_SECONDS
    )
    scholar_detail.add_argument(
        "--max-retries", type=int, default=DEFAULT_SCHOLAR_MAX_RETRIES
    )
    scholar_detail.add_argument(
        "--retry-backoff-seconds",
        type=float,
        default=DEFAULT_SCHOLAR_RETRY_BACKOFF_SECONDS,
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "build":
        result: dict[str, Any] = build_index(
            args.corpus_root, args.index_file
        ).to_dict()
    elif args.command == "search":
        hits = search(
            args.index_file,
            args.query,
            top_k=args.top_k,
            max_per_paper=args.max_per_paper,
        )
        result = {
            "schema_version": RESULT_SCHEMA_VERSION,
            "queries": args.query,
            "hits": [hit.to_dict() for hit in hits],
        }
    elif args.command == "scholar-search":
        result = scholar_search(
            args.query,
            base_url=args.base_url,
            top_k=args.top_k,
            mode=args.mode,
            include_details=args.include_details,
            theorem_source=args.theorem_source,
            algorithm_search=args.algorithm_search,
            year_to=args.year_to,
            timeout_seconds=args.timeout_seconds,
            max_retries=args.max_retries,
            retry_backoff_seconds=args.retry_backoff_seconds,
        )
    else:
        result = scholar_paper(
            args.paper_key,
            base_url=args.base_url,
            include_markdown=args.include_markdown,
            markdown_max_chars=args.markdown_max_chars,
            include_prover=args.include_prover,
            statement_limit=args.statement_limit,
            year_to=args.year_to,
            timeout_seconds=args.timeout_seconds,
            max_retries=args.max_retries,
            retry_backoff_seconds=args.retry_backoff_seconds,
        )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
