# Repair Target Capability Contract v2

Read the candidate contract from
`artifact_files.target_capability_contracts`, its raw seed, the exact repair
contract from `artifact_files.repair_contract`, and referenced skills from the
absolute payload paths.

Repair only target scope, primitive classification, nonroutine requirement
completeness, capability identity, provenance, or evidence grounding. Preserve
the record ID and raw-seed direction. Do not choose a mechanism or weaken the
target merely to fit known mechanisms.

Return the complete candidate `target_capability_contract/v4` payload with the
repaired `target_claim_shape`, full `primitive_capabilities`, full
`required_nonroutine_capabilities`, and nonempty `evidence_ledger`. Every
retained capability must keep one semantic identity. Split overloaded
capabilities rather than reusing one ID for different statements. Remove any
desired output laundered as a primitive and place it in
`required_nonroutine_capabilities` when genuinely required.

Runtime normalization stamps a new candidate revision and recomputes all
capability signatures and the contract hash.

Preserve and repair the typed formal context, reduction DAG, epistemic states,
one-to-three open obligations, value contract, and difficulty contract.
