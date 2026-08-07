# Raw Seed Skill: Attack Surface And Failure Tests

Use this skill when Seed Scout exposes how a raw seed can be attacked. In
compact raw seed records, this lives at `readiness.attack_surface`.

## Goal

Make the seed falsifiable enough for Pipeline Critic to give useful repair
instructions before downstream mechanism work begins.

## Required Attack Surface

`readiness.attack_surface` should contain:

- `bottleneck`: the local unresolved step that decides whether the
  seed is worth continuing.
- `toy_case`: the smallest dimension, width, order, graph, parameter
  regime, or model where the bottleneck can be inspected.
- `failure_tests`: at least two concrete checks, counterexample
  knobs, degenerate cases, rank/sign/metric tests, or sanity tests.

## Constraints

- A bottleneck like "prove convergence", "show injectivity", or "build a
  theory" is too broad.
- Failure tests should be specific enough that a later agent could try them.
- Failure tests are not proof plans; they are pressure tests for the raw seed.

## Reject Patterns

- No smallest toy case.
- Only generic tests such as "check examples" or "look for counterexamples".
- The bottleneck is identical to the full desired result.
