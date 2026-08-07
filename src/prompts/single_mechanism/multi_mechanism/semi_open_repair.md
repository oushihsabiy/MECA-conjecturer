# Repair Semi-Open Composition v6

Read the candidate task, frozen target contract, frozen bundle, exact mechanism
revisions, and `artifact_files.repair_contract` from their absolute paths.

Repair only definitions, primitive assumption instantiation, explicit
obligations, target scope, refutation witnesses, composition fidelity, or
provenance records in theoremization. Preserve the frozen bundle revision and
every full capability signature; do not invent a proof move or hide an upstream
gap in an assumption, definition, projection, or target.

Return the complete legacy composer payload with composition,
theoremization, both targets, scope, nonempty evidence, and audit trace. If
faithful repair needs a new nonroutine capability, leave the gap visible for
Critic rollback rather than inventing it. Runtime normalization stamps a new
candidate revision and recomputes hashes.

Preserve typed context, reduction DAG, epistemic states, open obligations,
value/difficulty contracts, and the structured logical refutation target.
