"""Argument parsing for the public multi-mechanism workflow."""

from __future__ import annotations

import argparse
import os

from conjecturer.infrastructure import retrieval
from conjecturer.paths import project_root
from conjecturer.pipeline.critic import DEFAULT_PROVER_PROBE_COUNTS

_REPO_ROOT = project_root()
_E2E_ROOT = _REPO_ROOT / "end_to_end"


def _positive_parallelism(value: str) -> int:
    try:
        workers = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("parallelism must be an integer") from exc
    if workers < 1:
        raise argparse.ArgumentTypeError("parallelism must be at least 1")
    return workers

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Joint frontier-mechanism semi-open research process"
    )
    parser.add_argument(
        "--source", default=str(_REPO_ROOT / "source" / "cards_from_papers")
    )
    parser.add_argument(
        "--output-dir",
        default=str(_E2E_ROOT / "output" / "multi_mechanism_process"),
    )
    parser.add_argument("--focus", default="")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--raw-seed-input",
        default="",
        help=(
            "JSONL file of unreviewed raw seeds for a new run. This is an input "
            "channel, not a resumable output, and cannot be combined with --resume."
        ),
    )
    parser.add_argument(
        "--critic-rollout",
        choices=("lean", "shadow"),
        default="lean",
        help="Raw-seed review topology; joint search and probes remain unchanged.",
    )
    parser.add_argument(
        "--raw-seed-gate-mode",
        choices=("research_novelty", "benchmark_recovery"),
        default="research_novelty",
        help=(
            "Research mode requires novelty; benchmark recovery treats raw-seed "
            "novelty findings as advisory while retaining mathematical gates."
        ),
    )
    parser.add_argument("--max-source-files", type=int, default=24)
    parser.add_argument("--max-source-chars", type=int, default=90000)
    parser.add_argument(
        "--retrieval-mode",
        choices=("pack_only", "frozen_corpus", "scholar_only", "open_web"),
        default="open_web",
        help="Local/ReaScholar/web retrieval policy for runtime mathematical roles.",
    )
    parser.add_argument("--retrieval-top-k", type=int, default=retrieval.DEFAULT_TOP_K)
    parser.add_argument(
        "--scholar-api-base-url",
        default=os.environ.get(
            "CONJECTURER_SCHOLAR_API_BASE_URL",
            retrieval.DEFAULT_SCHOLAR_API_BASE_URL,
        ),
        help="ReaScholar base URL used by scholar_only retrieval mode.",
    )
    parser.add_argument(
        "--scholar-domain-id",
        action="append",
        type=int,
        default=[],
        help=(
            "Allowed ReaScholar L2 domain ID; repeat for multiple domains. "
            "Host-verified scholar evidence must belong to this set."
        ),
    )
    parser.add_argument(
        "--scholar-max-year",
        type=int,
        default=None,
        help=(
            "Maximum publication year allowed in ReaScholar generation "
            "retrieval. Missing-year records are rejected."
        ),
    )
    parser.add_argument(
        "--scholar-max-retries",
        type=int,
        default=retrieval.DEFAULT_SCHOLAR_MAX_RETRIES,
    )
    parser.add_argument(
        "--scholar-retry-backoff-seconds",
        type=float,
        default=retrieval.DEFAULT_SCHOLAR_RETRY_BACKOFF_SECONDS,
    )
    parser.add_argument(
        "--num-seeds",
        type=int,
        default=None,
        help="Valid raw-seed target; defaults to --parallel.",
    )
    parser.add_argument(
        "--parallel",
        nargs="?",
        const=2,
        default=1,
        type=_positive_parallelism,
        metavar="N",
        help=(
            "Global model-call concurrency and default valid raw-seed count "
            "(bare flag: 2)."
        ),
    )
    parser.add_argument("--request-delay", type=float, default=0.5)
    parser.add_argument(
        "--max-raw-seed-repairs",
        dest="max_repair_iterations",
        type=int,
        default=4,
        metavar="N",
    )
    parser.add_argument(
        "--max-seed-replacements",
        "--max-regeneration-rounds",
        dest="max_regeneration_rounds",
        type=int,
        default=3,
        metavar="N",
        help="Replacement attempts allowed for each rejected raw-seed slot.",
    )
    parser.add_argument(
        "--initial-candidates",
        type=int,
        choices=(1,),
        default=1,
        help="Exactly one root candidate is created before any bounded split.",
    )
    parser.add_argument("--max-search-rounds", type=int, default=4)
    parser.add_argument("--max-coverage-reviews", type=int, default=4)
    parser.add_argument(
        "--max-active-candidates", type=int, choices=(1, 2), default=2
    )
    parser.add_argument(
        "--max-splits-per-candidate", type=int, choices=(0, 1), default=1
    )
    parser.add_argument(
        "--max-sops-per-seed",
        "--max-output-tasks-per-seed",
        dest="max_output_tasks_per_seed",
        type=int,
        default=3,
    )
    parser.add_argument(
        "--max-sops-total",
        type=int,
        default=0,
        help="Global accepted SOP cap; 0 defaults to 3 times the effective seed count.",
    )
    parser.add_argument(
        "--skip-paper-level",
        action="store_true",
        help="Stop after accepted SOPs without composing paper-level portfolio records.",
    )
    parser.add_argument(
        "--max-frontier-attempts-per-seed",
        type=int,
        default=0,
        help="Hard per-seed frontier-generation cap; 0 defaults to 3 times max SOPs.",
    )
    parser.add_argument("--stable-rounds", type=int, default=2)
    parser.add_argument("--max-final-repairs", type=int, default=1)
    parser.add_argument(
        "--max-mechanisms-per-candidate",
        type=int,
        choices=(1, 2, 3),
        default=3,
    )
    parser.add_argument("--max-mechanism-repairs", type=int, default=3)
    parser.add_argument("--max-critic-steps", type=int, default=30)
    parser.add_argument(
        "--blind-probes", type=int, default=DEFAULT_PROVER_PROBE_COUNTS["blind"]
    )
    parser.add_argument(
        "--refute-probes", type=int, default=DEFAULT_PROVER_PROBE_COUNTS["refute"]
    )
    parser.add_argument("--memory-max-records", type=int, default=200)
    parser.add_argument("--overlap-threshold", type=float, default=0.46)
    parser.add_argument("--quiet", action="store_true")
    memory_group = parser.add_mutually_exclusive_group()
    memory_group.add_argument(
        "--enable-memory",
        dest="memory_enabled",
        action="store_true",
        default=True,
    )
    memory_group.add_argument("--disable-memory", dest="memory_enabled", action="store_false")
    parser.add_argument(
        "--shared-memory-file",
        default="",
        help="Optional cross-run JSONL memory exposed to runtime roles by absolute path.",
    )
    # Private staged helpers remain importable during the migration, but their
    # knobs are intentionally no longer exposed by the public CLI.
    parser.set_defaults(
        rerun_semi_open=False,
        max_support_mechanisms=2,
        max_primary_candidates=2,
        max_coverage_rounds=4,
        max_semi_open_tasks_per_seed=3,
        max_frontier_items_per_seed=12,
        max_frontier_depth=3,
        frontier_results="",
        max_rollback_revisions=2,
        assisted_probes=0,
    )
    return parser.parse_args(argv)
