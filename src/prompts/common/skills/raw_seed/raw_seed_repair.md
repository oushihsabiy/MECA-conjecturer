# Raw Seed Skill: Critic-Guided Repair

Use this skill when Seed Scout repairs a raw seed after Pipeline Critic review.

## Goal

Convert critic diagnostics into a stronger raw seed. The critic is not the
author of the repaired seed; it supplies objections and constraints.

## Method

1. Read `repair_instructions` as failure diagnoses, not replacement text.
2. Preserve the closest valid research direction when it remains source-grounded.
3. Tighten `source_boundary.minimal_delta` around the failed source boundary.
4. Strengthen `source_boundary.closest_results` and
   `source_boundary.unsolved_reason` rather than adding long audit fields.
5. Make the seed attackable by repairing `readiness.attack_surface` without
   supplying a proof mechanism.
6. If the critic says the seed collapses to a small lemma, either expose the
   route from that lemma to a mechanism-level question or mark the seed as
   downgraded/unresolved for the next critic round.
7. If the critic reports only provisional novelty, preserve the route, add or
   sharpen `source_boundary.risks`, and state the contribution value that
   remains even if the proof tool is routine.

## Must Not Do

- Do not paste critic language as the repaired seed.
- Do not broaden the novelty delta to escape the objection.
- Do not replace a source-grounded idea just to manufacture proof novelty.
- Do not reject the seed yourself; preserve unresolved blockers for the next
  critic round when no valid repair is visible.
- Do not turn the raw seed into a theorem statement, proof plan, or final
  semi-open problem.
- Do not add `mechanism_handle`, `proof_role`, bridge-lemma recipes, or a named
  proof mechanism to repair a raw seed.
- Do not claim the source gap is solved.
- Do not add extra source-audit fields to make the repair look stronger.

## Compact Example

Before:

```text
Seed: Prove a well-posedness lemma assuming compact interior minimizers.
Critic diagnosis: the assumption restates the desired conclusion.
```

Repair shape:

```text
raw_conjecture: Investigate primitive recession or boundary-gap conditions that
could imply compact interior minimizers for the local BPG subproblem.
source_boundary.minimal_delta: Replace conclusion-level compactness assumptions
with checkable kernel/domain/tilt conditions.
source_boundary.unsolved_reason: Closest results assume well-posedness or range
conditions rather than deriving them from these primitives.
```
