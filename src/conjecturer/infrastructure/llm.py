"""Progress-reporting wrapper around the Codex CLI client."""

from __future__ import annotations

import json
import pathlib
import threading
import time
from typing import Any
from urllib.parse import quote, urlparse

from conjecturer.infrastructure.codex_client import (
    call_codex_json,
    invalidate_config_cache,
    resolve_codex_role_profile,
)
from conjecturer.infrastructure.io_utils import append_jsonl
from conjecturer.infrastructure.progress import log

_call_count = 0
_call_count_lock = threading.Lock()
_RETRIEVAL_REFERENCE_KEYS = (
    "retrieval_index_file",
    "retrieval_policy_file",
    "retrieval_trace_file",
)
_RETRIEVAL_MODES = {"pack_only", "frozen_corpus", "scholar_only", "open_web"}
_RETRIEVAL_RELATIONS = {
    "covers",
    "partial",
    "analogous",
    "contradicts",
    "background",
}
_RETRIEVAL_EVIDENCE_LEVELS = {
    "theorem_or_proof",
    "full_text",
    "abstract_only",
}
_SCHOLAR_PAPER_PATH_PREFIX = "/api/search/papers/"
_SCHOLAR_SOURCE_REQUIRED_ROLES = {
    "raw_seed_generate",
    "raw_seed_distill",
    "raw_seed_replacement",
    "critic_raw_research",
}
_ROLE_ARTIFACT_FILE_KEYS: dict[str, frozenset[str]] = {
    "seed_portfolio_plan": frozenset(
        {
            "raw_seeds",
            "seed_portfolios",
            "semi_open_problem_tasks",
            "sop_capabilities",
            "sop_coverage_assessments",
            "mechanism_catalog",
            "critic_decisions",
        }
    ),
    "mechanism_frontier_explorer": frozenset(
        {
            "raw_seeds",
            "target_anchors",
            "research_candidates",
            "joint_mechanisms",
            "joint_coverage_assessments",
            "mechanism_acceptance_receipts",
            "candidate_challenges",
            "resolution_candidates",
            "joint_search_states",
            "seed_portfolios",
            "mechanism_catalog",
            "semi_open_problem_tasks",
            "sop_capabilities",
            "sop_coverage_assessments",
            "critic_decisions",
        }
    ),
    "joint_mechanism_coverage_judge": frozenset(
        {
            "raw_seeds",
            "target_anchors",
            "research_candidates",
            "joint_mechanisms",
            "joint_coverage_assessments",
            "mechanism_acceptance_receipts",
            "critic_decisions",
        }
    ),
    "final_challenger": frozenset(
        {
            "raw_seeds",
            "target_anchors",
            "research_candidates",
            "joint_mechanisms",
            "joint_coverage_assessments",
            "mechanism_acceptance_receipts",
            "candidate_challenges",
            "critic_decisions",
        }
    ),
    "portfolio_semantic_dedup": frozenset(
        {
            "semi_open_problem_tasks",
            "portfolio_dedup_decisions",
            "sop_capabilities",
            "critic_decisions",
        }
    ),
    "seed_continuation_critic": frozenset(
        {
            "raw_seeds",
            "target_anchors",
            "research_candidates",
            "joint_search_states",
            "semi_open_problem_tasks",
            "sop_capabilities",
            "sop_coverage_assessments",
            "critic_decisions",
        }
    ),
    "problem_statement_normalizer": frozenset(
        {"research_candidates", "candidate_challenges", "semi_open_problem_tasks"}
    ),
    "critic_mechanism": frozenset(
        {
            "raw_seeds",
            "target_anchors",
            "research_candidates",
            "joint_mechanisms",
            "joint_coverage_assessments",
            "mechanism_acceptance_receipts",
            "target_capability_contracts",
            "frontier_items",
            "mechanisms",
            "mechanism_bundles",
            "critic_decisions",
        }
    ),
    "critic_coverage": frozenset(
        {
            "target_capability_contracts",
            "frontier_items",
            "mechanisms",
            "mechanism_bundles",
            "program_coverage",
            "critic_decisions",
        }
    ),
    "critic_semi_open": frozenset(
        {
            "raw_seeds",
            "research_candidates",
            "joint_mechanisms",
            "joint_coverage_assessments",
            "target_capability_contracts",
            "frontier_items",
            "mechanisms",
            "mechanism_bundles",
            "semi_open_problem_tasks",
            "critic_decisions",
        }
    ),
    "semi_open_compose": frozenset(
        {
            "target_capability_contracts",
            "frontier_items",
            "mechanisms",
            "mechanism_bundles",
            "semi_open_problem_tasks",
        }
    ),
    "semi_open_repair": frozenset(
        {
            "target_capability_contracts",
            "frontier_items",
            "mechanisms",
            "mechanism_bundles",
            "semi_open_problem_tasks",
        }
    ),
    "sop_portfolio_coverage": frozenset(
        {
            "semi_open_problem_tasks",
            "sop_capabilities",
            "sop_coverage_assessments",
            "sop_bundles",
            "critic_decisions",
        }
    ),
    "prover_probe_assisted": frozenset({"prover_view"}),
}
_ALWAYS_VISIBLE_ARTIFACT_FILE_KEYS = frozenset(
    {"repair_contract", "prover_view", "presentation_candidate"}
)


class RetrievalPolicyError(RuntimeError):
    """Raised when a source-restricted runtime role fails its retrieval contract."""


def call_llm(
    prompt: str,
    input_data: dict[str, Any],
    system_prompt: str | None = None,
    *,
    role_key: str = "",
    profile: str = "",
) -> dict[str, Any]:
    """Call the shared LLM client with visible terminal progress."""
    global _call_count
    with _call_count_lock:
        _call_count += 1
        call_id = _call_count
    started = time.monotonic()
    payload = _minimize_artifact_files(
        _promote_retrieval_references(input_data),
        role_key=role_key,
    )
    retrieval_retry_count = int(payload.pop("_retrieval_retry_count", 0) or 0)
    label = _call_label(payload, system_prompt)
    effective_profile = resolve_codex_role_profile(
        role_key,
        profile_name=profile,
    )
    log(f"START call #{call_id} [{label}]: waiting for model response", stage="llm")
    policy: dict[str, Any] | None = None
    try:
        policy = _load_retrieval_policy(payload)
        search = None if policy is None else policy["mode"] == "open_web"
        call_options: dict[str, Any] = {"search": search}
        if role_key or profile:
            call_options.update(
                {
                    "model": effective_profile["model"],
                    "reasoning_effort": effective_profile["reasoning_effort"],
                }
            )
        result = call_codex_json(
            prompt,
            payload,
            system_prompt,
            **call_options,
        )
    except Exception as exc:
        elapsed = time.monotonic() - started
        trace = _normalize_retrieval_trace(
            None,
            payload=payload,
            policy=policy,
            call_id=call_id,
            role=label,
            role_key=role_key,
            profile=effective_profile["profile"],
            model=effective_profile["model"],
            reasoning_effort=effective_profile["reasoning_effort"],
            elapsed_seconds=elapsed,
        )
        trace["call_status"] = "failed"
        trace["error_type"] = type(exc).__name__
        try:
            _append_retrieval_trace(payload.get("retrieval_trace_file"), trace)
        except OSError as trace_exc:
            log(
                f"WARN  call #{call_id} [{label}]: could not append failed-call trace: {trace_exc}",
                stage="llm",
            )
        log(
            f"FAIL  call #{call_id} [{label}] ({elapsed:.1f}s): {type(exc).__name__}: {exc}",
            stage="llm",
        )
        raise
    elapsed = time.monotonic() - started
    result = dict(result)
    raw_retrieval = result.pop("_retrieval", None)
    trace = _normalize_retrieval_trace(
        raw_retrieval,
        payload=payload,
        policy=policy,
        call_id=call_id,
        role=label,
        role_key=role_key,
        profile=effective_profile["profile"],
        model=effective_profile["model"],
        reasoning_effort=effective_profile["reasoning_effort"],
        elapsed_seconds=elapsed,
    )
    trace["call_status"] = "succeeded"
    trace["downgraded_source_proven"] = []
    policy_errors = _scholar_fail_closed_errors(
        payload=payload,
        trace=trace,
        policy=policy,
        role_key=role_key,
    )
    if policy_errors:
        trace["call_status"] = "rejected"
        trace["validation_errors"] = list(
            dict.fromkeys([*trace.get("validation_errors", []), *policy_errors])
        )
    try:
        _append_retrieval_trace(payload.get("retrieval_trace_file"), trace)
    except OSError as exc:
        log(
            f"WARN  call #{call_id} [{label}]: could not append retrieval trace: {exc}",
            stage="llm",
        )
    if policy_errors:
        message = "; ".join(policy_errors)
        log(
            f"FAIL  call #{call_id} [{label}] ({elapsed:.1f}s): "
            f"scholar-only retrieval contract: {message}",
            stage="llm",
        )
        if retrieval_retry_count < 1:
            log(
                f"RETRY call #{call_id} [{label}]: correcting retrieval sidecar once",
                stage="llm",
            )
            retry_input = dict(input_data)
            retry_input["_retrieval_retry_count"] = retrieval_retry_count + 1
            retry_input["retrieval_contract_retry"] = {
                "schema_errors": policy_errors,
                "instruction": (
                    "Repeat the same mathematical task, execute the required retrieval, "
                    "and include one corrected _retrieval sidecar. Preserve the mathematical "
                    "judgment unless the retrieved evidence changes it."
                ),
            }
            return call_llm(
                prompt,
                retry_input,
                system_prompt,
                role_key=role_key,
                profile=profile,
            )
        raise RetrievalPolicyError(message)
    log(f"DONE  call #{call_id} [{label}]: received JSON object ({elapsed:.1f}s)", stage="llm")
    return result


def _promote_retrieval_references(input_data: dict[str, Any]) -> dict[str, Any]:
    """Lift retrieval paths out of the existing generic file-reference carrier."""
    payload = dict(input_data)
    memory_files = (
        dict(payload.get("memory_files", {}))
        if isinstance(payload.get("memory_files"), dict)
        else {}
    )
    for key in _RETRIEVAL_REFERENCE_KEYS:
        value = memory_files.pop(key, None)
        if value and key not in payload:
            payload[key] = str(pathlib.Path(str(value)).expanduser().resolve())
    if "memory_files" in payload:
        payload["memory_files"] = memory_files
        if not memory_files:
            payload["memory_prompt_files"] = {}
    return payload


def _minimize_artifact_files(
    input_data: dict[str, Any], *, role_key: str
) -> dict[str, Any]:
    """Expose only stage-relevant artifact paths to high-context runtime roles."""
    allowed = _ROLE_ARTIFACT_FILE_KEYS.get(str(role_key))
    files = input_data.get("artifact_files")
    if allowed is None or not isinstance(files, dict):
        return input_data
    payload = dict(input_data)
    visible = allowed | _ALWAYS_VISIBLE_ARTIFACT_FILE_KEYS
    payload["artifact_files"] = {
        str(key): value for key, value in files.items() if str(key) in visible
    }
    return payload


def _load_retrieval_policy(payload: dict[str, Any]) -> dict[str, Any] | None:
    value = payload.get("retrieval_policy_file")
    if not value:
        return None
    path = pathlib.Path(str(value)).expanduser().resolve()
    try:
        policy = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"cannot read retrieval policy {path}: {exc}") from exc
    if not isinstance(policy, dict):
        raise RuntimeError(f"retrieval policy must be a JSON object: {path}")
    mode = str(policy.get("mode", ""))
    if mode not in _RETRIEVAL_MODES:
        raise RuntimeError(
            f"retrieval policy {path} has invalid mode {mode!r}; "
            f"expected one of {sorted(_RETRIEVAL_MODES)}"
        )
    return policy


def _normalize_retrieval_trace(
    raw: Any,
    *,
    payload: dict[str, Any],
    policy: dict[str, Any] | None,
    call_id: int,
    role: str,
    role_key: str,
    profile: str,
    model: str,
    reasoning_effort: str,
    elapsed_seconds: float,
) -> dict[str, Any]:
    reported = isinstance(raw, dict)
    report = raw if isinstance(raw, dict) else {}
    errors: list[str] = []
    queries = _string_list(report.get("queries"))
    remaining = _string_list(report.get("remaining_uncertainty"))
    sources: list[dict[str, Any]] = []
    scholar_only = bool(policy and policy.get("mode") == "scholar_only")
    raw_sources = report.get("sources")
    if raw_sources not in (None, []) and not isinstance(raw_sources, list):
        errors.append("sources must be an array")
    for index, item in enumerate(raw_sources if isinstance(raw_sources, list) else []):
        if not isinstance(item, dict):
            errors.append(f"sources[{index}] must be an object")
            continue
        relation = str(item.get("relation", "")).strip()
        level = str(item.get("evidence_level", "")).strip()
        paper_key = ""
        locator = ""
        if scholar_only:
            paper_key = str(item.get("paper_key", "")).strip()
            if not paper_key:
                errors.append(f"sources[{index}].paper_key is required")
            else:
                try:
                    locator = _scholar_paper_locator(paper_key, policy)
                except ValueError as exc:
                    errors.append(
                        f"sources[{index}].locator could not be generated: {exc}"
                    )
        else:
            locator = str(item.get("locator", "")).strip()
            if not locator:
                errors.append(f"sources[{index}].locator is required")
        if relation not in _RETRIEVAL_RELATIONS:
            errors.append(f"sources[{index}].relation is invalid")
        if level not in _RETRIEVAL_EVIDENCE_LEVELS:
            errors.append(f"sources[{index}].evidence_level is invalid")
        if locator and not _permitted_locator(locator, policy):
            errors.append(f"sources[{index}].locator is outside the retrieval policy")
        if scholar_only:
            source = {
                "paper_key": paper_key,
                "locator": locator,
                "relation": relation,
                "evidence_level": level,
                "supported_claim": str(item.get("supported_claim", "")).strip(),
            }
        else:
            source = {
                "locator": locator,
                "relation": relation,
                "evidence_level": level,
                "supported_claim": str(item.get("supported_claim", "")).strip(),
            }
        sources.append(source)
    if not reported:
        errors.append("retrieval report was not provided")
    elif "searched" not in report:
        errors.append("searched flag was not provided")
    return {
        "schema_version": "retrieval_event/v1",
        "call_id": call_id,
        "role": role,
        "role_key": role_key,
        "profile": profile,
        "model": model,
        "reasoning_effort": reasoning_effort,
        "stage": str(payload.get("stage", "")),
        "record_id": str(payload.get("record_id", payload.get("raw_seed_id", ""))),
        "attempt": int(payload.get("attempt", 1) or 1),
        "input_revision_hash": str(payload.get("input_revision_hash", "")),
        "mode": str((policy or {}).get("mode", "unconfigured")),
        "corpus_hash": str((policy or {}).get("corpus_hash", "")),
        "policy_hash": str((policy or {}).get("policy_hash", "")),
        "reported": reported,
        "searched": bool(report.get("searched", bool(queries or sources))),
        "goal": str(report.get("goal", "")).strip(),
        "queries": queries,
        "sources": sources,
        "remaining_uncertainty": remaining,
        "validation_errors": errors,
        "elapsed_seconds": round(float(elapsed_seconds), 6),
    }


def _scholar_fail_closed_errors(
    *,
    payload: dict[str, Any],
    trace: dict[str, Any],
    policy: dict[str, Any] | None,
    role_key: str,
) -> list[str]:
    if not policy or policy.get("mode") != "scholar_only":
        return []
    skill_files = payload.get("skill_reference_files")
    if not isinstance(skill_files, list) or not any(
        pathlib.Path(str(path)).name == "literature_web_search.md"
        for path in skill_files
    ):
        return []
    errors = list(trace.get("validation_errors", []))
    if not trace.get("reported"):
        errors.append("scholar-only retrieval report is required")
    if not trace.get("searched"):
        errors.append("scholar-only role must execute a ReaScholar search")
    if not trace.get("queries"):
        errors.append("scholar-only role must report its ReaScholar query")
    if role_key in _SCHOLAR_SOURCE_REQUIRED_ROLES and not any(
        isinstance(source, dict) and str(source.get("paper_key", "")).strip()
        for source in trace.get("sources", [])
    ):
        errors.append(
            f"scholar-only source role {role_key!r} must report at least one retrieved "
            "paper_key"
        )
    return list(dict.fromkeys(errors))


def _scholar_paper_locator(
    paper_key: str,
    policy: dict[str, Any] | None,
) -> str:
    """Build a canonical paper-detail URL from host-controlled policy data."""
    normalized_key = str(paper_key).strip()
    if not normalized_key:
        raise ValueError("paper_key must not be empty")
    if not policy or policy.get("mode") != "scholar_only":
        raise ValueError("scholar_only retrieval policy is required")
    scholar = policy.get("scholar_api")
    if not isinstance(scholar, dict):
        raise ValueError("scholar_api policy is required")
    base_url = str(scholar.get("base_url", "")).strip().rstrip("/")
    parsed = urlparse(base_url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or parsed.path not in {"", "/"}
        or parsed.params
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("scholar API base URL must contain only scheme and authority")
    return f"{base_url}{_SCHOLAR_PAPER_PATH_PREFIX}{quote(normalized_key, safe='')}"


def _permitted_locator(locator: str, policy: dict[str, Any] | None) -> bool:
    text = str(locator or "").strip()
    if text.startswith(("https://", "http://")):
        parsed = urlparse(text)
        if not policy or parsed.scheme not in {"http", "https"} or not parsed.netloc:
            return False
        if policy.get("mode") == "open_web":
            return True
        scholar = policy.get("scholar_api")
        if policy.get("mode") != "scholar_only" or not isinstance(scholar, dict):
            return False
        configured = urlparse(str(scholar.get("base_url", "")))
        return bool(
            configured.scheme in {"http", "https"}
            and configured.netloc
            and parsed.scheme.casefold() == configured.scheme.casefold()
            and parsed.netloc.casefold() == configured.netloc.casefold()
            and parsed.path.startswith(_SCHOLAR_PAPER_PATH_PREFIX)
        )
    if not text or policy is None:
        return False
    root_text = str(policy.get("corpus_root", "")).strip()
    if not root_text:
        return False
    root = pathlib.Path(root_text).expanduser().resolve()
    source_text = text.split("#", 1)[0]
    source = pathlib.Path(source_text).expanduser()
    source = source.resolve() if source.is_absolute() else (root / source).resolve()
    try:
        relative = source.relative_to(root)
    except ValueError:
        return False
    excluded = {
        str(item).casefold()
        for item in policy.get("excluded_path_names", [])
        if str(item).strip()
    }
    if any(part.casefold() in excluded for part in relative.parts):
        return False
    excluded_corpus_paths = {
        pathlib.PurePosixPath(str(item))
        for item in policy.get("excluded_corpus_paths", [])
        if str(item).strip()
    }
    relative_posix = pathlib.PurePosixPath(relative.as_posix())
    if any(
        relative_posix == excluded_path
        or relative_posix.is_relative_to(excluded_path)
        for excluded_path in excluded_corpus_paths
    ):
        return False
    excluded_stems = {
        str(item).casefold()
        for item in policy.get("excluded_file_stems", [])
        if str(item).strip()
    }
    if source.stem.casefold() in excluded_stems:
        return False
    return source.is_file()


def _locator_aliases(locator: str, policy: dict[str, Any] | None) -> set[str]:
    text = str(locator or "").strip().rstrip("/")
    if not text:
        return set()
    aliases = {text}
    base = text.split("#", 1)[0].rstrip("/")
    aliases.add(base)
    if not base.startswith(("https://", "http://")) and policy is not None:
        root_text = str(policy.get("corpus_root", "")).strip()
        if root_text:
            root = pathlib.Path(root_text).expanduser().resolve()
            path = pathlib.Path(base).expanduser()
            resolved = path.resolve() if path.is_absolute() else (root / path).resolve()
            aliases.add(str(resolved))
            try:
                aliases.add(resolved.relative_to(root).as_posix())
            except ValueError:
                pass
    return {alias for alias in aliases if alias}


def _exact_locator_aliases(
    locator: str,
    policy: dict[str, Any] | None,
) -> set[str]:
    """Return path aliases while preserving the receipt's exact fragment."""

    text = str(locator or "").strip().rstrip("/")
    if not text:
        return set()
    if "#" in text:
        base, fragment = text.rsplit("#", 1)
        suffix = f"#{fragment}"
    else:
        base, suffix = text, ""
    aliases = {text}
    if not base.startswith(("https://", "http://")) and policy is not None:
        root_text = str(policy.get("corpus_root", "")).strip()
        if root_text:
            root = pathlib.Path(root_text).expanduser().resolve()
            path = pathlib.Path(base).expanduser()
            resolved = path.resolve() if path.is_absolute() else (root / path).resolve()
            aliases.add(f"{resolved}{suffix}")
            try:
                aliases.add(f"{resolved.relative_to(root).as_posix()}{suffix}")
            except ValueError:
                pass
    return {alias for alias in aliases if alias}


def _append_retrieval_trace(path_value: Any, trace: dict[str, Any]) -> None:
    if not path_value:
        return
    path = pathlib.Path(str(path_value)).expanduser().resolve()
    append_jsonl(path, trace)


def _string_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _call_label(input_data: dict[str, Any], system_prompt: str | None) -> str:
    role = str(system_prompt or "LLM").split(". Return", 1)[0].strip()
    if role.lower().startswith("you are "):
        role = role[8:].strip()
    role = role.rstrip(".")
    parts = [role or "LLM"]
    stage = str(input_data.get("stage", "")).strip()
    if stage:
        parts.append(f"stage={stage}")
    return " | ".join(parts)


def require_local_file_capable_provider(config_file: str | pathlib.Path) -> None:
    """Fail before a live path-only pipeline is sent to a remote-only provider."""
    path = pathlib.Path(config_file)
    if not path.exists():
        raise RuntimeError(
            f"Live path-only runtime requires a Codex CLI config; missing {path}."
        )
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Cannot read live provider config at {path}: {exc}") from exc
    codex = config.get("codex") if isinstance(config.get("codex"), dict) else {}
    provider = str(config.get("provider", "")).strip().lower().replace("_", "-")
    if provider not in {"codex", "codex-cli"} and not bool(codex.get("enabled", False)):
        raise RuntimeError(
            "This pipeline sends path-only artifact references. Live runs require the "
            "local-file-capable Codex CLI provider; openai-compatible/API providers "
            "cannot resolve those local paths."
        )


__all__ = [
    "RetrievalPolicyError",
    "call_llm",
    "invalidate_config_cache",
    "require_local_file_capable_provider",
]
