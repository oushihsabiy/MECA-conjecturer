# Compose A Frozen Local Bundle Into Semi-Open Problem v6

Read the frozen `mechanism_bundle/v6`, its frozen research frontier item and
target capability contract,
the raw seed, and every exact mechanism revision referenced by the bundle. Read
them directly from the absolute payload paths.

Package exactly that composition into one prover-ready prove-or-refute task.
Do not discover, add, repair, paraphrase, or silently strengthen a capability,
mechanism, assumption, or target. The runtime copies the frozen composition
interfaces; you supply faithful mathematical definitions, obligations, and
targets with structured provenance.

Return one payload for the legacy composer compatibility path. Live joint
candidate finalization emits `semi_open_problem/v9` directly and does not call
this role.

```json
{
  "id": "...",
  "title": "...",
  "problem_type": "prove_or_refute",
  "composition": {
    "steps": [
      {
        "mechanism_id": "...",
        "composition_claim": "..."
      }
    ],
    "entry_obligations": [
      {"id": "...", "statement": "...", "provenance_refs": ["..."]}
    ],
    "projection_obligations": [
      {"id": "...", "statement": "...", "provenance_refs": ["..."]}
    ],
    "compatibility_obligations": [
      {"id": "...", "statement": "...", "provenance_refs": ["..."]}
    ]
  },
  "theoremization": {
    "defined_objects": [
      {"id": "...", "definition": "...", "provenance_refs": ["..."]}
    ],
    "assumptions": [
      {"id": "...", "statement": "...", "provenance_refs": ["..."]}
    ],
    "target_question": "..."
  },
  "positive_target": {
    "id": "...",
    "statement": "...",
    "provenance_refs": ["..."],
    "verification_conditions": [
      {"id": "...", "statement": "...", "provenance_refs": ["..."]}
    ]
  },
  "refutation_target": {
    "id": "...",
    "statement": "an explicit witness-producing mathematical task",
    "mode": "negated_predicate_witness | counterexample_witness | boundary_witness",
    "predicate": "the shared positive predicate",
    "negated_predicate": "its logical negation",
    "shared_assumptions": [],
    "provenance_refs": ["..."],
    "refutes_positive_target_id": "...",
    "witness_requirements": [
      {"id": "...", "statement": "...", "provenance_refs": ["..."]}
    ],
    "validation_conditions": [
      {"id": "...", "statement": "...", "provenance_refs": ["..."]}
    ],
    "duality_explanation": "why an in-scope witness falsifies the positive assertion"
  },
  "scope_and_assumptions": {
    "scope_limits": [],
    "forbidden_shortcuts": []
  },
  "evidence_ledger": [],
  "audit_trace": {
    "introduced_capabilities": []
  }
}
```

Do not return formal context, target reduction, open obligations, value or
difficulty contracts, composition consumes/produces, lineage, hashes, or
status. Runtime owns and copies those fields from the frozen artifacts. Every
defined object, assumption, obligation, target, condition, and witness
requirement must cite the artifact fields that authorize it. Assumptions may
instantiate frozen primitives but may not contain a mechanism output, desired
certificate, positive assertion, or refutation witness. Empty assumptions are
valid when the task is genuinely unconditional. The runtime stamps immutable
lineage, status, revision, and hashes. `evidence_ledger` must be nonempty and
ground target scope, composition, and theoremization.
