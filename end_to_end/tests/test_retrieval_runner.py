"""Runner-level retrieval mode and resume identity tests."""

from __future__ import annotations

import json
import pathlib

import pytest

_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
from conjecturer.pipeline import runner


def _args(
    corpus: pathlib.Path,
    output: pathlib.Path,
    *,
    mode: str,
    resume: bool = False,
    top_k: int = 8,
):
    argv = [
        "--source",
        str(corpus),
        "--output-dir",
        str(output),
        "--retrieval-mode",
        mode,
        "--retrieval-top-k",
        str(top_k),
        "--num-seeds",
        "0",
        "--dry-run",
        "--disable-memory",
        "--quiet",
    ]
    if resume:
        argv.append("--resume")
    return runner.parse_args(argv)


def _corpus(tmp_path: pathlib.Path) -> pathlib.Path:
    corpus = tmp_path / "corpus"
    paper = corpus / "paper_a"
    paper.mkdir(parents=True)
    (paper / "paper_full.md").write_text(
        "# Main theorem\nretrieval runner marker\n",
        encoding="utf-8",
    )
    return corpus


def test_runner_writes_frozen_index_policy_and_manifest(tmp_path: pathlib.Path) -> None:
    corpus = _corpus(tmp_path)
    output = tmp_path / "output"

    result = runner.run(_args(corpus, output, mode="frozen_corpus"))

    work = output / "work"
    policy = json.loads((work / "retrieval_policy.json").read_text(encoding="utf-8"))
    manifest = json.loads((work / "run_manifest.json").read_text(encoding="utf-8"))
    assert (work / "retrieval.sqlite").is_file()
    assert policy["mode"] == "frozen_corpus"
    assert policy["web_search_enabled"] is False
    assert pathlib.Path(policy["tool_file"]).is_absolute()
    assert manifest["retrieval"]["corpus_hash"] == policy["corpus_hash"]
    assert result["retrieval"]["mode"] == "frozen_corpus"


def test_pack_only_keeps_existing_source_pack_baseline_without_index(
    tmp_path: pathlib.Path,
) -> None:
    corpus = _corpus(tmp_path)
    output = tmp_path / "output"

    runner.run(_args(corpus, output, mode="pack_only"))

    work = output / "work"
    policy = json.loads((work / "retrieval_policy.json").read_text(encoding="utf-8"))
    assert policy["mode"] == "pack_only"
    assert policy["index_file"] == ""
    assert not (work / "retrieval.sqlite").exists()


def test_resume_rejects_corpus_or_policy_identity_change(tmp_path: pathlib.Path) -> None:
    corpus = _corpus(tmp_path)
    output = tmp_path / "output"
    runner.run(_args(corpus, output, mode="frozen_corpus"))

    with pytest.raises(RuntimeError, match="retrieval identity mismatch"):
        runner.run(
            _args(
                corpus,
                output,
                mode="frozen_corpus",
                resume=True,
                top_k=9,
            )
        )

    (corpus / "paper_a" / "paper_full.md").write_text(
        "# Main theorem\nchanged retrieval runner marker\n",
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError, match="retrieval identity mismatch"):
        runner.run(_args(corpus, output, mode="frozen_corpus", resume=True))


def test_identity_manifest_exists_before_first_role_failure(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    corpus = _corpus(tmp_path)
    output = tmp_path / "output"
    args = _args(corpus, output, mode="frozen_corpus")
    args.num_seeds = 1

    def fail_generate(*args, **kwargs):
        raise RuntimeError("planned role failure")

    monkeypatch.setattr(runner.RawSeedScout, "generate", fail_generate)
    with pytest.raises(RuntimeError, match="planned role failure"):
        runner.run(args)

    manifest = json.loads(
        (output / "work" / "run_manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["retrieval"]["mode"] == "frozen_corpus"
    assert manifest["retrieval"]["corpus_hash"]
