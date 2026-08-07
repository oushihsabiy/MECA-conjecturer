"""Focused tests for the deterministic local retrieval index."""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys

import pytest

_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
from conjecturer.infrastructure import retrieval


def test_markdown_body_is_retrievable_with_source_location(
    tmp_path: pathlib.Path,
) -> None:
    corpus = tmp_path / "corpus"
    paper = corpus / "paper_alpha"
    paper.mkdir(parents=True)
    (paper / "generic.md").write_text(
        "# Geometric Dynamics\n\n"
        "## Main theorem\n"
        "The ultrarare transfinite cocycle rigidity principle holds.\n",
        encoding="utf-8",
    )
    index = tmp_path / "retrieval.sqlite"

    manifest = retrieval.build_index(corpus, index)
    hits = retrieval.search(index, ["transfinite cocycle rigidity"])

    assert manifest.schema_version == retrieval.INDEX_SCHEMA_VERSION
    assert manifest.file_count == 1
    assert manifest.chunk_count == 1
    assert hits[0].paper_id == "paper_alpha"
    assert hits[0].path == "paper_alpha/generic.md"
    assert hits[0].title == "Geometric Dynamics"
    assert hits[0].heading == "Main theorem"
    assert (hits[0].line_start, hits[0].line_end) == (4, 4)
    assert "transfinite cocycle rigidity" in hits[0].text
    receipt = hits[0].to_dict()["evidence_receipt"]
    assert receipt["locator"] == "paper_alpha/generic.md#L4"
    assert retrieval.verify_indexed_evidence_receipt(index, receipt)
    tampered = {**receipt, "excerpt": "different theorem"}
    assert not retrieval.verify_indexed_evidence_receipt(index, tampered)


def test_local_evidence_receipt_binds_exact_source_lines(
    tmp_path: pathlib.Path,
) -> None:
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    source = corpus / "result.md"
    source.write_text("# Result\nFirst line.\nSecond line.\n", encoding="utf-8")

    receipt = retrieval.build_local_evidence_receipt(
        "result.md#L2-L3",
        corpus,
    )

    assert receipt is not None
    assert receipt["line_start"] == 2
    assert receipt["line_end"] == 3
    assert receipt["excerpt"] == "First line.\nSecond line."
    assert retrieval.verify_local_evidence_receipt(receipt, corpus)

    source.write_text("# Result\nChanged.\nSecond line.\n", encoding="utf-8")
    assert not retrieval.verify_local_evidence_receipt(receipt, corpus)


def test_json_chunk_locations_never_reverse_for_pretty_printed_records(
    tmp_path: pathlib.Path,
) -> None:
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    source = corpus / "records.jsonl"
    source.write_text(
        json.dumps({"id": "large", "statement": "marker " * 800}) + "\n",
        encoding="utf-8",
    )
    index = tmp_path / "retrieval.sqlite"
    retrieval.build_index(corpus, index)

    hits = retrieval.search(index, "marker", top_k=8, max_per_paper=8)

    assert hits
    assert all(hit.line_start <= hit.line_end for hit in hits)
    assert all((hit.line_start, hit.line_end) == (1, 1) for hit in hits)


def test_jsonl_records_keep_metadata_and_exact_line_number(
    tmp_path: pathlib.Path,
) -> None:
    corpus = tmp_path / "corpus"
    cards = corpus / "paper_json" / "cards"
    cards.mkdir(parents=True)
    rows = [
        {
            "paper_id": "P-17",
            "card_type": "assumption",
            "title": "Baseline",
            "statement": "ordinary boundedness",
        },
        {
            "paper_id": "P-17",
            "card_type": "theorem",
            "title": "Endpoint certificate",
            "statement": "quasiperiodic fenchel calibration is sufficient",
        },
    ]
    (cards / "records.jsonl").write_text(
        "\n".join(json.dumps(row) for row in rows) + "\n",
        encoding="utf-8",
    )
    index = tmp_path / "retrieval.sqlite"

    retrieval.build_index(corpus, index)
    hits = retrieval.search(index, "quasiperiodic fenchel calibration")

    assert len(hits) == 1
    assert hits[0].paper_id == "P-17"
    assert hits[0].kind == "theorem"
    assert hits[0].title == "Endpoint certificate"
    assert hits[0].line_start == hits[0].line_end == 2


def test_index_excludes_private_artifacts_and_outside_symlinks(
    tmp_path: pathlib.Path,
) -> None:
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "public.md").write_text(
        "# Public\nverified_public_marker\n", encoding="utf-8"
    )
    (corpus / "oracle").mkdir()
    (corpus / "oracle" / "answer.md").write_text(
        "forbidden_oracle_marker", encoding="utf-8"
    )
    (corpus / "expected_outputs").mkdir()
    (corpus / "expected_outputs" / "answer.json").write_text(
        '{"answer": "forbidden_expected_marker"}', encoding="utf-8"
    )
    (corpus / "hidden_oracle.json").write_text(
        '{"answer": "forbidden_root_oracle_marker"}', encoding="utf-8"
    )
    outside = tmp_path / "outside.md"
    outside.write_text("forbidden_symlink_marker", encoding="utf-8")
    try:
        (corpus / "leak.md").symlink_to(outside)
    except OSError:
        pytest.skip("filesystem does not support symlinks")

    index = tmp_path / "retrieval.sqlite"
    manifest = retrieval.build_index(corpus, index)

    assert manifest.file_count == 1
    assert retrieval.search(index, "verified_public_marker")
    assert retrieval.search(index, "forbidden_oracle_marker") == []
    assert retrieval.search(index, "forbidden_expected_marker") == []
    assert retrieval.search(index, "forbidden_root_oracle_marker") == []
    assert retrieval.search(index, "forbidden_symlink_marker") == []
    with pytest.raises(ValueError, match="excluded corpus root"):
        retrieval.build_index(corpus / "oracle", tmp_path / "unsafe.sqlite")


def test_hash_is_deterministic_reuses_match_and_rebuilds_on_change(
    tmp_path: pathlib.Path,
) -> None:
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    source = corpus / "paper.md"
    source.write_text("# Result\nstableonlymarker corpus\n", encoding="utf-8")
    index = tmp_path / "retrieval.sqlite"

    first = retrieval.build_index(corpus, index)
    first_stat = index.stat()
    second = retrieval.build_index(corpus, index)
    second_stat = index.stat()

    assert second == first
    assert second_stat.st_ino == first_stat.st_ino
    assert second_stat.st_mtime_ns == first_stat.st_mtime_ns

    source.write_text("# Result\nchangedonlymarker corpus\n", encoding="utf-8")
    rebuilt = retrieval.build_index(corpus, index)

    assert rebuilt.corpus_hash != first.corpus_hash
    assert retrieval.load_manifest(index) == rebuilt
    assert retrieval.search(index, "changedonlymarker")
    assert retrieval.search(index, "stableonlymarker") == []


def test_explicit_output_subtree_is_excluded_from_corpus_identity(
    tmp_path: pathlib.Path,
) -> None:
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "paper.md").write_text(
        "# Result\nsource corpus marker\n", encoding="utf-8"
    )
    generated = corpus / "pipeline-output"
    generated.mkdir()
    artifact = generated / "raw_seeds.jsonl"
    artifact.write_text('{"generated": "first"}\n', encoding="utf-8")
    index = generated / "work" / "retrieval.sqlite"

    first = retrieval.build_index(corpus, index, excluded_paths=(generated,))
    artifact.write_text('{"generated": "changed"}\n', encoding="utf-8")
    second = retrieval.build_index(corpus, index, excluded_paths=(generated,))

    assert second == first
    assert retrieval.search(index, "source corpus marker")
    assert retrieval.search(index, "generated changed") == []


def test_multi_query_rrf_respects_top_k_and_paper_diversity(
    tmp_path: pathlib.Path,
) -> None:
    corpus = tmp_path / "corpus"
    for paper_id, suffix in (("paper_a", "one"), ("paper_b", "two")):
        paper = corpus / paper_id
        paper.mkdir(parents=True)
        for ordinal in range(2):
            (paper / f"result_{ordinal}.md").write_text(
                f"# {paper_id}\nalpha bridge beta certificate {suffix} {ordinal}\n",
                encoding="utf-8",
            )
    index = tmp_path / "retrieval.sqlite"
    retrieval.build_index(corpus, index)

    hits = retrieval.search(
        index,
        ["alpha bridge", "beta certificate"],
        top_k=2,
        max_per_paper=1,
    )

    assert len(hits) == 2
    assert {hit.paper_id for hit in hits} == {"paper_a", "paper_b"}
    assert all(hit.score > 0 for hit in hits)


def test_query_syntax_is_sanitized_and_cli_emits_json(
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "paper.md").write_text(
        "# Safe search\nalpha operator theorem\n", encoding="utf-8"
    )
    index = tmp_path / "retrieval.sqlite"

    assert retrieval.main(
        [
            "build",
            "--corpus-root",
            str(corpus),
            "--index-file",
            str(index),
        ]
    ) == 0
    build_payload = json.loads(capsys.readouterr().out)
    assert build_payload["schema_version"] == retrieval.INDEX_SCHEMA_VERSION

    assert retrieval.main(
        [
            "search",
            "--index-file",
            str(index),
            "--query",
            'alpha OR "unterminated',
            "--top-k",
            "1",
        ]
    ) == 0
    search_payload = json.loads(capsys.readouterr().out)
    assert search_payload["schema_version"] == retrieval.RESULT_SCHEMA_VERSION
    assert search_payload["hits"][0]["path"] == "paper.md"


def test_search_validates_limits(tmp_path: pathlib.Path) -> None:
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "paper.md").write_text("# Result\nquery marker\n", encoding="utf-8")
    index = tmp_path / "retrieval.sqlite"
    retrieval.build_index(corpus, index)

    with pytest.raises(ValueError, match="top_k"):
        retrieval.search(index, "query", top_k=0)
    with pytest.raises(ValueError, match="max_per_paper"):
        retrieval.search(index, "query", max_per_paper=0)
    assert retrieval.search(index, "!!!") == []


def test_cli_runs_by_absolute_script_path_from_isolated_cwd(
    tmp_path: pathlib.Path,
) -> None:
    corpus = tmp_path / "corpus"
    isolated = tmp_path / "isolated"
    corpus.mkdir()
    isolated.mkdir()
    (corpus / "paper.md").write_text(
        "# Absolute entrypoint\nisolatedcwdmarker theorem\n", encoding="utf-8"
    )
    index = tmp_path / "retrieval.sqlite"
    script = pathlib.Path(retrieval.__file__).resolve()

    build = subprocess.run(
        [
            sys.executable,
            str(script),
            "build",
            "--corpus-root",
            str(corpus),
            "--index-file",
            str(index),
        ],
        cwd=isolated,
        check=True,
        capture_output=True,
        text=True,
    )
    assert json.loads(build.stdout)["chunk_count"] == 1

    query = subprocess.run(
        [
            sys.executable,
            str(script),
            "search",
            "--index-file",
            str(index),
            "--query",
            "isolatedcwdmarker",
        ],
        cwd=isolated,
        check=True,
        capture_output=True,
        text=True,
    )
    assert json.loads(query.stdout)["hits"][0]["path"] == "paper.md"
