# Chung Mechanism-Lineage Benchmark v2

This package evaluates whether an agent can recover a research graph rather
than emit one isolated conjecture. The target graph has three levels:

```text
raw seed -> reusable proof mechanism -> theoremized semi-open problem
```

The graph contains 6 raw seeds, 9 reusable mechanisms, and 19 semi-open
problem targets distilled from the hidden oracle paper. Some mechanisms are
shared by several raw seeds, so the expected structure is a DAG rather than a
collection of independent chains.

The package also contains a conditioned three-track benchmark. It separately
tests source-card-to-seed discovery, frozen-seed-to-mechanism discovery, and
frozen-bundle-to-semi-open theoremization. See
`evaluation/STAGED_TEST_METHOD.md`; these stage scores should not be replaced
by the end-to-end graph score.

## Layout

- `public/source_card.md`: article-blind source context.
- `public/test_cases.jsonl`: 16 public benchmark prompts.
- `public/stage_cases.jsonl`: article-specific conditioned stage cases.
- `public/prompts/`: one article-specific task prompt for each stage.
- `public/submission_schema.json`: normalized graph submission contract.
- `public/submission_template.json`: empty starter artifact.
- `oracle/lineage_graph.json`: hidden semantic and structural gold graph.
- `oracle/case_scopes.json`: hidden scoring scope for each public case.
- `oracle/scoring_rubric.json`: shared Codex and deterministic scoring configuration.
- `oracle/codex_judge_output_schema.json`: structured Codex judge response.
- `evaluation/prepare_case.py`: creates an isolated, non-leaking run bundle.
- `evaluation/evaluate_submission.py`: scores a graph submission; Codex CLI is
  the default backend.
- `evaluation/TEST_METHOD.md`: complete run and reporting protocol.
- `evaluation/STAGED_TEST_METHOD.md`: isolated three-track protocol.
- `mechanism_graph.html`: standalone interactive oracle visualization.

## Quick Start

List cases and prepare the full discovery case:

```bash
python3 evaluation/prepare_case.py --list
python3 evaluation/prepare_case.py \
  --case full_graph_discovery \
  --output /tmp/chung_graph_case
```

Only give the agent `/tmp/chung_graph_case`. Do not run the evaluated agent
from this repository checkout: the hidden PDF, oracle JSON, and visualization
all contain target information.

Score a submission:

```bash
python3 evaluation/evaluate_submission.py \
  --case-id full_graph_discovery \
  --submission /tmp/chung_graph_case/submission.json \
  --report /tmp/chung_graph_report.json
```

By default this launches one ephemeral, read-only Codex CLI judge. The judge
reads the submission, hidden oracle, case scope, and rubric from absolute file
paths and returns a schema-constrained mathematical assessment. It uses the
model and reasoning effort from the project Codex configuration unless
`--model` or `--reasoning-effort` is supplied.

Use the deterministic scorer only for fast diagnostics:

```bash
python3 evaluation/evaluate_submission.py \
  --mode deterministic \
  --case-id full_graph_discovery \
  --submission /tmp/chung_graph_case/submission.json
```

Codex failures are reported as failures and never silently fall back to the
deterministic scorer.

## Visualization

Open `mechanism_graph.html` directly in a browser. It has no network or build
dependency. The page supports raw-seed filtering, oracle-status filtering,
search, zoom, lineage highlighting, and node-level details.
