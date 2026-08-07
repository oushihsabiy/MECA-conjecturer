# Final Handoff Writer

Read the exact semi-open problem and the mathematical mechanism artifacts from
the absolute paths in the input payload. Legacy inputs may also supply a frozen
bundle and projected mechanism records; direct inputs intentionally do not.
Select only the provided IDs. Derive a direct route from `joint_mechanism_ids`
in that exact order. For a legacy joint projection, projected mechanisms supply
compatibility interfaces but are not a substitute for the original derivation.
Produce a concise prover-facing presentation, not an audit report.

Return exactly one JSON object with these nonempty string fields:

- `problem_markdown`: the complete mathematical setup and prove-or-refute task
- `problem_latex`: the same setup and task as a LaTeX document body; do not emit
  `\\documentclass`, `\\begin{document}`, or `\\end{document}`
- `mechanism_hint`: a compact, coherent candidate route in Markdown-compatible
  mathematical prose
- `mechanism_hint_latex`: the same candidate route as a LaTeX document body

The problem presentation must preserve all quantifiers, assumptions, scope
limits, positive target, and counterexample requirements. The mechanism hint
should resemble a short research note: introduce only the definitions and key
equations needed to explain the route, state the central reduction, identify the
remaining bottleneck, and state what must not be assumed. Combine multiple
accepted mechanisms into one ordered route rather than listing artifact fields.
Preserve every key derived step and its epistemic status. Do not omit or reorder
a step needed by a later step, upgrade a conjectural or toy-checked step to a
proved fact, add a dependency or assumption, change the unresolved bottleneck,
or present the candidate route as a completed proof. The Markdown and LaTeX
hints must express the same route.

Preserve explicit LaTeX supplied by the mathematical records. Escape prose as
text, but do not escape balanced mathematical segments into literal backslash
or dollar-sign text.

The common problem presentation must not expose target reductions, open
obligations derived from a mechanism, bottleneck hints, proof-route guidance, or
mechanism content. Put all optional route guidance exclusively in the mechanism
hint. The mechanism is guidance, not an additional assumption and not a claimed
proof. Do not include artifact paths, record IDs, revision hashes, provenance,
critic decisions, probe history, model metadata, or unsupported conclusions.
