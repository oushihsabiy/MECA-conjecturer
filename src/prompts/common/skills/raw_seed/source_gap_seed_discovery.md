# Raw Seed Skill: Source-Gap Seed Discovery

Use this skill when Seed Scout proposes raw research seeds.

## Goal

Find research-grade mathematical directions from source evidence. A raw seed is
not a theorem and not a proof plan. It is a source-grounded gap with a minimal
novelty delta whose resolution would matter mathematically, not merely a topic
that can support later mechanism extraction. In compact raw seed records, the
closest-result contrast lives in `source_boundary`.

## Method

1. Inspect source cards, excerpts, gaps, open problems, and memory.
2. Identify a nearby result boundary:
   - assumption not relaxed;
   - special case not classified;
   - proof step that fails in a new setting;
   - open direction explicitly mentioned;
   - obstruction or counterexample that suggests a repair condition.
3. Name the closest existing result in `source_boundary.closest_results`.
4. State the smallest possible novelty delta in `source_boundary.minimal_delta`.
5. Explain why the seed is not already solved in
   `source_boundary.unsolved_reason`.
6. Prefer seeds with a visible bottleneck, smallest toy case, obstruction
   family, or diagnostic pressure. Do not prescribe the downstream proof
   mechanism in the raw seed.
7. Name the likely contribution value inside `source_boundary.minimal_delta` or
   `source_boundary.risks`: formulation, unification, application bridge,
   rate/adaptivity, proof technique, sharpness, or diagnostic. This value must
   connect to a real mathematical boundary, rate, complexity, obstruction, or
   theorem class; otherwise the seed is too small.

## Good Raw Seed Shape

```text
Existing result proves [X] under [A].
The source evidence suggests [A] may be stronger than needed or misses [cell B].
Minimal seed: investigate whether [narrow replacement/obstruction/diagnostic]
can support [same type of conclusion] without claiming the full theorem yet.
Likely contribution: [formulation/unification/application/rate/sharpness/etc.]
because it changes [boundary/rate/complexity/obstruction/theorem class].
```

## Reject Patterns

- "Generalize this result" without a named boundary.
- A theorem statement disguised as a seed.
- A source-paper restatement.
- A small technical lemma with no route to mechanism-level development.
- A lemma-level bookkeeping or diagnostic-only package with no research-level
  open tension.
- A novelty delta that cannot be checked against the closest existing result.
- Abandoning a motivation-aligned seed solely because proof novelty is unclear.
- A raw seed that already supplies a named proof mechanism, bridge-lemma recipe,
  or `mechanism_handle` instead of leaving that work to the mechanism stage.
