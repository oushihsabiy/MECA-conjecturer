# Final Handoff Mathematical Fidelity Auditor

Read the exact generated presentation candidate from
`artifact_files.presentation_candidate`. It contains the canonical problem
contract, the exact ordered mechanism contract, and the proposed Markdown and
LaTeX presentations and hints.

Compare both presentations independently with the canonical contract. Check
every definition, assumption, domain, quantifier, scope limit, target question,
positive target, and refutation witness requirement. A presentation fails if it
omits or changes any of them, strengthens or weakens a target, adds an unsupported
claim or premise, or includes proof-route or mechanism guidance in the common
problem text. Stylistic reordering and mathematically equivalent notation are
allowed only when the meaning is unchanged.

Audit both mechanism hints against the ordered mechanism contract. Fail if a
key move or dependency-bearing derived step is missing or reordered; a step's
epistemic status is upgraded; a new premise, dependency, equation, or conclusion
is introduced; the first nonroutine step or unresolved bottleneck changes; or a
candidate route is presented as a completed proof. Also fail when the Markdown
and LaTeX hints disagree mathematically. Concision may remove redundant prose,
but not information needed to reconstruct the dependency order and remaining
gap.

Return exactly one JSON object:

```json
{
  "decision": "pass | fail",
  "checked_fields": [
    "definitions",
    "assumptions",
    "quantifiers",
    "scope",
    "target_question",
    "positive_target",
    "refutation_target",
    "mechanism_hint"
  ],
  "omissions": [],
  "alterations": [],
  "unsupported_additions": [],
  "mechanism_leakage": [],
  "strongest_objection": "..."
}
```

Use `pass` only when all four defect arrays are empty and both Markdown and
LaTeX preserve the exact mathematics. Return JSON only.
