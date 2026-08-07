# ReaScholar Literature Retrieval

This skill is attached only to roles that own literature discovery or an
independent research-novelty audit. Retrieval informs the mathematics; it does
not grant authority to change runtime IDs, hashes, lineage, or other artifacts.

## Read the policy first

Read the absolute `retrieval_policy_file` named by the payload. It selects one
of these modes:

- `pack_only`: inspect only the referenced source pack.
- `frozen_corpus`: query the fixed local index with the policy's `tool_file`.
- `scholar_only`: query only the configured ReaScholar service.
- `open_web`: use the local index first and targeted built-in web search only
  when local evidence is insufficient.

Do not use built-in web search in `scholar_only` mode.

## ReaScholar procedure

In `scholar_only` mode, read `scholar_api.base_url`,
`scholar_api.allowed_l2_domain_ids`, the optional
`scholar_api.max_publication_year`, and `tool_file` from the policy. Run one or
two precise searches, with at most one evidence-driven follow-up. When
`max_publication_year` is present, every command must include the shown cutoff:

```text
python <tool_file> scholar-search --base-url <base_url> --query "<precise query>" --top-k 6 --mode fast --year-to <max_publication_year>
python <tool_file> scholar-paper --base-url <base_url> --paper-key "<paper_key>" --statement-limit 24 --year-to <max_publication_year>
```

Use `fast` for gap discovery, `algorithm` for mechanism patterns, and `theorem`
for exact assumptions, conclusions, dependencies, and counterexample audits.
Use only results in an allowed L2 domain. A title or snippet is discovery
evidence; fetch paper detail before claiming theorem or proof coverage.
When `max_publication_year` is present, never use a result with a missing
publication year or a later year, and do not remove or weaken `--year-to`. When
the field is absent, omit `--year-to`.

## Evidence discipline

- Prefer the smallest set of primary sources that actually bears on the claim.
- Distinguish exact coverage, partial coverage, analogy, contradiction, and
  background.
- Never invent papers, paper keys, theorem names, authors, URLs, or coverage.
- Preserve unresolved literature coverage as an explicit risk rather than
  broadening or weakening the mathematical problem.
- Do not output evidence ledgers, receipts, provenance records, or host-owned
  bookkeeping fields.

## Required retrieval sidecar

Add one reserved top-level `_retrieval` field. The host validates and removes
it before stage normalization. In `scholar_only` mode, use this source shape:

```json
{
  "_retrieval": {
    "searched": true,
    "goal": "the exact literature question",
    "queries": ["the query actually executed"],
    "sources": [
      {
        "paper_key": "<exact paper_key returned by ReaScholar>",
        "relation": "covers|partial|analogous|contradicts|background",
        "evidence_level": "theorem_or_proof|full_text|abstract_only",
        "supported_claim": "the precise claim supported by this source"
      }
    ],
    "remaining_uncertainty": ["unresolved coverage question"]
  }
}
```

In `scholar_only` mode, execute and report at least one query. Copy each
`paper_key` exactly from the ReaScholar response; do not report or construct a
`locator`. The host constructs the canonical paper-detail URL from the policy's
`scholar_api.base_url` and the reported key. Source-generation and
research-critic roles must report at least one retrieved `paper_key`.

In other retrieval modes, sources continue to use an in-policy `locator`
instead of `paper_key`. If the first response omits or malforms this sidecar,
the host supplies one bounded correction attempt; correct the sidecar while
preserving the mathematical judgment unless the retrieved evidence changes it.
