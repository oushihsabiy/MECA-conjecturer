# Joint Frontier-Mechanism Pipeline v8 Specification

This worktree implements one production policy: mechanisms ground a difficult
candidate with substantive partial support while deliberately preserving a
small explicit mathematical core for external provers.

## Pipeline

```text
reviewed raw seed
  -> immutable target_anchor/v1
  -> research_candidate/v6 with 1..3 unresolved_cores
  -> Explorer classifies counterexample risk
       high risk -> one isolated refute probe -> Explorer disposition or repair
       low risk / survived probe -> continue without repeating the same probe
  -> Explorer proposes joint_mechanism/v4 support
  -> Mechanism Critic + mechanism_acceptance_receipt/v3
  -> joint_coverage_assessment/v3
       insufficient_support -> add at most one useful mechanism
       substantive_partial  -> Final Challenger
       full_coverage         -> harden frontier once, quarantine recurrence
       split/revise/resolution/reject
  -> candidate_challenge/v7, candidate-only
  -> direct semi_open_problem/v9 from the accepted candidate
       authoritative target-anchor assumptions
       canonical core IDs plus exact source_core_id mapping
       selected joint mechanisms available only to assisted views
  -> one blind + one refute prover probe, no assisted probe
       first blind solution -> harden frontier once
       second blind solution -> resolution quarantine
       valid counterexample -> immediate resolution quarantine
       no first step / partial progress -> acceptable difficulty outcome
  -> bounded statement normalization only for actual presentation defects
  -> semantic dedupe and SOP portfolio processing
```

## Core Invariants

1. The target anchor is immutable and is the only authority for assumptions.
2. Every candidate names one to three bounded `unresolved_cores`. Each core
   needs new mathematics, not definition expansion, notation, typing, domain
   bookkeeping, or a signature adapter.
3. Independent cores split into two child candidates. Coupled cores may remain
   together only with an explicit coupling rationale.
4. A mechanism establishes a candidate-relevant intermediate. It may not output
   the candidate target or restate an unresolved core under another ID.
5. Mechanism novelty, standalone value, and difficulty are nonblocking.
   Correctness, noncircularity, interface honesty, and candidate usefulness are
   blocking.
6. Mechanisms stop once support is `substantive_partial`. The search does not
   generate mechanisms until full target closure.
7. Selected mechanisms may be independent. A representative packaging lead is
   required, but it need not be terminal and every support need not feed it.
8. A proof or counterexample is quarantined as a resolution candidate and is
   never published as open.
9. Every transition and prover-gate receipt is revision-bound and checkpointed.
10. SOPs contain no paper receipts, source-reference ledgers, evidence ledgers,
    or field-level provenance. Toy, counterexample, and failed-attempt checks
    remain under `validation_checks`.

## Explorer Actions

| Action | Effect |
| --- | --- |
| `propose_mechanism` | Propose the first candidate support mechanism. |
| `add_mechanism` | Respond to `insufficient_support` with one useful intermediate. |
| `request_refutation_probe` | Request one isolated refute-only probe for a high-risk frontier. |
| `revise_frontier` | Repair a false, vague, trivial, or incoherent candidate. |
| `harden_frontier` | Strengthen a fully covered or first-time blind-solved candidate. |
| `split` | Produce exactly two independent child frontiers. |
| `emit` | Request challenge after `substantive_partial` support. |
| `reject` | Terminate an invalid route. |
| `claim_resolved` | Quarantine a credible proof or counterexample. |

`harden_frontier` is available once for mechanism full coverage and once for a
first blind complete solution. It must materially change frontier semantics and
retain one to three explicit difficult cores. A semantic frontier change
invalidates all mechanism and coverage receipts and triggers dependency-ordered
revalidation.

Every fresh Explorer response classifies counterexample risk as `low` or
`high` and explains the classification. A high-risk frontier without a current
receipt must request the one-shot probe as its only action unless a nonempty
runtime `required_action` is pending. The probe receipt
is bound to the frontier signature and returned through candidate metadata. A
counterexample or invalid probe forces disposition by the next Explorer
response; a no-counterexample result permits normal search but is not evidence
that the target is true. A semantic frontier revision invalidates the receipt,
while an unchanged frontier cannot request it twice.
The request is administrative: when it lands on the final configured search
round, the scheduler grants exactly one follow-up Explorer call to consume the
receipt. A nonempty runtime `required_action` takes priority over requesting a
new probe; the resulting frontier is assessed again on the next round.
On resume, an older `emit_ready` checkpoint without this assessment is reopened
for exactly one Explorer refresh before Final Challenger review.

## Coverage Judge

The Coverage Judge replays typed dependencies and checks simultaneous scope,
quantifiers, domains, constants, and regimes. It may select independent
mechanisms and designate any selected mechanism as the representative lead.

- `insufficient_support`: no correct nonredundant intermediate materially helps
  the candidate. A lightweight `next_support_brief` may request one more move.
- `substantive_partial`: the selected set materially supports the route while
  exactly the candidate's named cores remain open. This is the emit condition.
- `full_coverage`: mechanisms plus routine projection complete the target. The
  task is hardened or quarantined, not emitted.

Routine projection includes definition expansion, notation aliases, type/domain
normalization, and signature adaptation. It consumes no mechanism quota.

## Final Challenger

`candidate_challenge/v7` receives only the candidate, target anchor, reviewed
raw seed, and source pack. It neither receives nor audits mechanisms,
interfaces, coverage, receipts, adapters, or mechanism repairs. It audits:

- definition, domain, quantifier, assumption, and target-duality closure;
- a concrete direct candidate counterexample attempt;
- source-subtracted candidate value;
- bounded difficult unresolved cores and checkable partial progress.

Failure of a proof route is not a target counterexample. Inability to identify a
first proof step is allowed and is not a reason to reject a hard candidate.

## Direct SOP

Projection version `direct_joint_candidate/v1` constructs the SOP directly from
the accepted candidate, frozen anchor, current `substantive_partial` coverage,
selected accepted joint mechanisms, and current Final Challenger accept. Each
candidate core becomes one open obligation with a stable canonical ID and its
exact `source_core_id`; no compatibility target/frontier/mechanism/bundle chain
is constructed.

## Prover Gate

Each task gets exactly one blind and one refute probe under
`difficult_open_problem/v2`. Blind/refute views contain only the prover-facing
statement, formal context, scope, assumptions, and targets. They contain no
mechanism, validation checks, source, memory, provenance, reduction, core IDs,
difficulty hints, or lineage. Assisted views may expose the selected joint
mechanisms and mathematical validation checks.

A valid counterexample is quarantined immediately. A first blind complete
solution returns the candidate to Explorer with mandatory `harden_frontier`; a
second complete solution is quarantined. `no_first_step` and partial progress
pass the difficulty policy. Only real definition, assumption, quantifier,
notation, or target-duality defects may trigger the one-pass statement
normalizer.

## Persistence And Resume

Public artifacts include raw seeds, anchors, candidates, joint mechanisms,
coverage assessments, mechanism receipts, challenges, resolution candidates,
and direct semi-open tasks. Scheduler state, attempt results, blackboards, and
checkpoint generations live under `work/`.

Only `joint_research_pipeline/v8` and its current component versions are
supported. Resume may read frozen v7 candidate/mechanism history after the
idempotent direct-SOP migration, while every new record uses current schemas.
Checkpoint recovery uses the committed `CURRENT` generation and never
fabricates a prover receipt.

Runtime prompts come only from
`src/prompts/single_mechanism/multi_mechanism/`. Source packs, skills, artifacts,
memory, and repair records remain on disk and are passed by absolute path.

## Model-Free Validation

```bash
./conjecturer multi-mechanism --dry-run
./conjecturer multi-mechanism-benchmark --dry-run --eval-mode deterministic
```

Do not use live model calls for routine regression testing.
