# Mechanism Skill: Critic-Guided Repair

Use this skill when repairing a mechanism after critic review.

## Goal

Turn mathematical critic diagnoses into a sharper compact mechanism record. The
critic identifies what failed; the mechanism agent decides the repair.

## Method

1. Treat `repair_contract` as the source of truth.
2. Preserve the existing `mechanism_type` unless the critic identifies a
   mathematical misclassification. Valid types are `core_inequality`,
   `descent_principle`, `domination_principle`, `decomposition_rule`,
   `localization_certificate`, `comparison_certificate`, and
   `proof_mechanism`.
3. Repair `mechanism` before adding prose:
   - `statement`
   - `bottleneck`
   - `proof_object` as the mechanism object
   - `key_move`
   - `nonroutine_delta`
4. Repair `checks` so the next math critic can attack the record.
5. Keep `handoff.semi_open_seed` short and limited to semi-open packaging.
6. Preserve unresolved blockers honestly if no valid repair is visible.

## Common Repairs

- Correctness failure: narrow the mechanism move or replace the failed proof
  object with a locally checkable one.
- Counterexample failure: add the failing family to `checks.obstruction_cell`
  and repair or narrow the mechanism.
- Duplicate finding: narrow `source_boundary.minimal_delta` and name the
  mismatch, or downgrade the mechanism.
- Bookkeeping-only value: identify the nonroutine source principle or admit the
  record is only routine.
- Type mismatch: if a descent lemma, domination rule, or decomposition is being
  forced into bridge-lemma form, repair the `mechanism_type` and make the
  mechanism object explicit.
- Assumption subsumption: replace conclusion-restating assumptions with
  primitive/checkable local conditions, or mark the upstream question in
  `handoff.semi_open_seed`.

## Must Not Do

- Do not paste critic repair text as the mechanism.
- Do not add stronger assumptions merely to make the proof easy.
- Do not delete blockers by relabeling them as solved.
- Do not reject, promote, or rollback the record yourself.
- Do not switch to lower-bound, algorithm-design, classification, or empirical
  mode. Use obstruction only as a check unless the critic explicitly asks for a
  diagnostic mechanism-object repair.
