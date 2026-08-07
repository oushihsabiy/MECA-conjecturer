# Literature Policy Validation Skill

Use this skill when judging whether a completed JSON response violates a
runtime literature search policy.

## Field Classes

- Evidence fields are fields that cite, summarize, or rely on sources. Examples
  include `source_boundary.closest_results`, `source_refs`, `source_path`,
  `title`, `url`, `paper`, `papers`, `citation`, and `bibliograph`.
- Planning fields are fields that describe future or remaining searches.
  Examples include `remaining_literature_queries` and
  `next_literature_queries`.

## Blocking Violations

Return a blocking violation when:

- An evidence field cites, lists, summarizes, or relies on a source from an
  excluded publication year.
- An evidence field cites, lists, summarizes, or relies on a source published or
  substantively revised after the latest allowed publication year.
- A query or source field uses an excluded query/source term.
- A planning field asks the next agent to search for excluded-year or
  target-leaking literature.

## Advisory Findings

Return an advisory finding, not a blocking violation, when:

- A planning field merely records the policy boundary, such as saying that
  excluded-year sources should be skipped.
- A non-source field mentions the current calendar year or benchmark runtime
  context without citing or requesting literature from that year.

## Constraints

- Do not browse the web. Judge only the provided policy and checked strings.
- Do not infer novelty or source coverage from memory. This is only a policy
  compliance check.
- If uncertain whether an evidence field relies on an excluded source, mark it
  as blocking with medium or low confidence and explain the uncertainty.
