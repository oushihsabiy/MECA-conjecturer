# Plan Frozen Target Capabilities v4

Read `raw_seed_id` from `artifact_files.raw_seeds`, then read the referenced
source and skill files from the absolute payload paths. Define the smallest
faithful global capability map needed to turn this raw seed into a sequence of
valuable, attackable local prove-or-refute frontiers.

This stage defines requirements, not solutions. Do not select a mechanism,
write a proof move, assume a desired certificate, or tailor the requirement set
to mechanisms that happen to exist.

Return one payload for runtime normalization as
`target_capability_contract/v4`:

Include a typed `formal_context`, one typed target predicate, a
target-reduction DAG with explicit mathematical edge obligations, one to twelve
`open_obligations`, and explicit `value_contract` and `difficulty_contract`
objects. Mechanism outputs are candidate or open obligations, never established
facts merely because their records are complete.

The contract may describe a research program larger than one semi-open task.
Keep distinct nonroutine bottlenecks as distinct obligations so the runtime can
materialize separate local frontier items. Do not force every regime,
quantifier family, or classification question into one obligation.

```json
{
  "id": "...",
  "target_claim_shape": "precise mathematical target scope, quantifiers, regime, and strength",
  "target_claim": [
    {
      "id": "target_claim",
      "statement": "exactly the same text as target_claim_shape",
      "mathematical_type": "predicate",
      "domain": "...",
      "quantifiers": [],
      "provenance_refs": ["raw_seed:<raw_seed_id>"]
    }
  ],
  "formal_context": {
    "variables": [],
    "domains": [],
    "quantifiers": [],
    "definitions": [],
    "assumptions": []
  },
  "primitive_capabilities": [
    {
      "id": "...",
      "statement": "source-side datum or fixed definition available before proof",
      "kind": "primitive",
      "signature_hash": "runtime recomputes",
      "provenance_refs": ["raw seed or source field"],
      "satisfied_by": []
    }
  ],
  "required_nonroutine_capabilities": [
    {
      "id": "...",
      "statement": "one checkable unresolved mathematical core required by the target",
      "kind": "unresolved_core",
      "signature_hash": "runtime recomputes",
      "provenance_refs": ["target-claim requirement"],
      "satisfied_by": []
    }
  ],
  "required_inputs": [],
  "target_reduction": {
    "nodes": [
      {
        "id": "a declared capability ID",
        "kind": "primitive | unresolved_core",
        "capability_id": "the same declared capability ID",
        "statement": "the exact declared capability statement",
        "epistemic_status": "primitive | open_obligation",
        "provenance_refs": ["the exact capability provenance"]
      },
      {
        "id": "target",
        "kind": "target",
        "capability_id": "",
        "statement": "exactly target_claim_shape",
        "epistemic_status": "open_obligation",
        "provenance_refs": ["raw_seed:<raw_seed_id>"]
      }
    ],
    "edges": [
      {
        "id": "derive_<conclusion>",
        "premises": ["declared earlier node ID"],
        "conclusion": "declared nonprimitive or target node ID",
        "obligation": "declared capability/obligation ID or target_projection",
        "statement": "the exact mathematical implication still required",
        "provenance_refs": ["exact authorizing references"]
      }
    ]
  },
  "open_obligations": [
    {
      "id": "prove_<required_capability>",
      "type": "proof | refutation",
      "statement": "one checkable unresolved mathematical task",
      "inputs": [
        {
          "id": "copied_primitive_id",
          "statement": "exact primitive statement",
          "kind": "primitive",
          "provenance_refs": ["raw_seed:<raw_seed_id>"],
          "satisfied_by": []
        }
      ],
      "outputs": [
        {
          "id": "copied_requirement_id",
          "statement": "exact required output statement",
          "kind": "unresolved_core",
          "epistemic_status": "open_obligation",
          "provenance_refs": ["exact target-contract revision"],
          "satisfied_by": []
        }
      ],
      "status": "open",
      "epistemic_status": "open_obligation",
      "validation_conditions": [
        {"id": "...", "statement": "...", "provenance_refs": ["..."]}
      ],
      "provenance_refs": ["raw seed and exact target-contract revision"]
    }
  ],
  "value_contract": {
    "contribution_type": "...",
    "closest_result_delta": "...",
    "positive_outcome_value": "...",
    "negative_outcome_value": "...",
    "raw_seed_progress_measure": "...",
    "degenerate_outcomes": [],
    "source_evidence_refs": []
  },
  "difficulty_contract": {
    "target_band": "bounded research difficulty band",
    "known_prerequisites": [],
    "routine_step_budget": 0,
    "nonroutine_obligation_count": 1,
    "expected_bottleneck": "...",
    "smallest_progress_certificate": "...",
    "too_easy_signals": [],
    "too_hard_signals": [],
    "allowed_solver_resources": {}
  },
  "evidence_ledger": []
}
```

Every primitive must be explicitly available from the raw seed or cited source
boundary; it cannot be a desired theorem, certificate, witness, invariant, or
output. Every nonroutine requirement must be necessary for the stated target
shape and narrow enough to expose a checkable partial progress certificate.
Do not require a later mechanism to output or close this core.
Do not include routine definition expansion, parameter instantiation, or final
projection unless it itself needs a new mathematical move.

The typed target, reduction DAG, obligations, value contract, and difficulty
contract are mandatory. Do not return a flat capability list and expect the
runtime to synthesize them. Contract-owned provenance must name the exact
candidate ID and next revision, for example
`target_capability_contract:<id>@revision:<next_revision>`; use revision 1 for
an initial contract and increment the persisted revision during repair.

The runtime stamps schema version, raw-seed reference, candidate status,
revision, metadata, and the contract hash. It recomputes every capability
signature from normalized ID, statement, and kind. `evidence_ledger` must be
nonempty and must ground the target shape, primitive registry, and requirement
set.
