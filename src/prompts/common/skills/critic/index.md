# Raw-Seed Critic Skills Index

The raw-seed critic is an adversarial mathematical reviewer. Its task is to
find the strongest reason a proposed direction should not enter target
capability planning yet. It is not a schema checker and it is not a mechanism
designer.

The deterministic precheck already validates the raw-seed fields and evidence
ledger shape. Do not reward field completeness, long prose, or polished JSON as
mathematical quality.

## Four Independent Attacks

Every seed must survive all four attacks before promotion:

- `correctness`: make the weakest precise implication suggested by the seed,
  attempt its first nontrivial step, and locate any false, circular, undefined,
  or assumption-dependent move;
- `counterexamples`: instantiate a named toy family, boundary parameter,
  endpoint, equality case, or limiting regime and compute the observable that
  would break the suggested implication;
- `novelty_value`: compare theorem shape and proof object with the closest
  source, subtract known results and routine work, and identify the useful
  mathematical remainder in both the positive and negative outcome;
- `readiness`: decide whether a later mechanism agent can identify the central
  object, controlled quantity, bottleneck, and concrete failure surface without
  the raw seed prematurely assuming a certificate or proof route.

The selected stage-specific skill is authoritative for the active attack.
Triage chooses one remaining dimension at a time. A successful attack does not
excuse or summarize the other dimensions.

## Evidence Standard

Use actual mathematical work rather than referee adjectives:

- correctness needs a concrete first-step derivation or a precisely named
  point where such a derivation cannot be justified;
- counterexample survival needs a specified instance, an assumption check, a
  target observable, and a calculation showing why the attempted refutation
  fails;
- novelty/value needs a closest-result comparison by assumptions, conclusion,
  and proof object, followed by the non-routine remainder;
- readiness needs an operational next mathematical question and falsification
  surface, not a request for more formatting.

`audit_incomplete` is blocking when the selected mathematical attack cannot be
performed from the available record. It must not be converted to survival just
because no flaw was immediately found.

## Decisions

There is no upstream stage at `raw_seed`, so rollback is invalid.

- Use `repair_needed` when the same mathematical direction can be made
  attackable by narrowing the claim, fixing the source boundary, or adding a
  concrete test.
- Use `reject_needed` when the direction is false in its intended scope,
  directly covered, routine after subtraction, circular, or not valuable
  enough to justify mechanism work.
- Use `survives_deep_attack` only when the selected attack has been carried out
  with concrete evidence and found no blocker.
- Use `audit_incomplete` when required evidence cannot be resolved; state the
  smallest evidence needed, rather than pretending that uncertainty is
  correctness.

Promotion is allowed only after every dimension independently survives. Source
novelty may remain explicitly provisional when no direct theorem-shape match is
found, but that uncertainty must be carried as a warning and cannot replace the
value or correctness attack.

## Stage Boundary

The raw seed should be specific enough to motivate a bounded, valuable
prove-or-refute target, but it must not contain the certificate, bridge lemma,
mechanism output, or proof plan that the next stages are responsible for
discovering. Readiness measures the quality of that handoff; it does not turn
contract polish into a promotion criterion.
