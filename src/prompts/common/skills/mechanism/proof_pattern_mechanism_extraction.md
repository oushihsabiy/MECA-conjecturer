# Mechanism Skill: Proof-Pattern Mechanism Extraction

Use this as an internal anchoring checklist. The final record should still use
compact `mechanism`, not a proof-pattern worksheet.

Method:

1. Compare the raw seed with 2-5 closest source proof patterns.
2. Identify the mechanism object each source uses: inequality, Lyapunov,
   telescope, geometry comparison, domination relation, decomposition,
   recurrence, certificate, or bridge.
3. Locate the source step that fails or becomes nonuniform in the seed setting.
4. Separate routine bookkeeping from the nonroutine mechanism action.
5. Keep only the resulting mechanism action in `mechanism`.

Map the source comparison into compact fields:

- source failure -> `mechanism.bottleneck`;
- repaired/localized proof step -> `mechanism.key_move`;
- mechanism object -> `mechanism.proof_object`;
- routine versus nonroutine distinction -> `mechanism.nonroutine_delta`;
- smallest positive and failing checks -> `checks.positive_cell` and
  `checks.obstruction_cell`.

Reject a mechanism inferred only from seed wording, a bridge lemma that assumes
the desired conclusion, or an algebraic cancellation advertised as the main
mechanism while a later inequality, domination relation, or decomposition is
the real bottleneck.
