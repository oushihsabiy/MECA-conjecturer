# Generate Candidate Support Mechanism

Read the named candidate, anchor, accepted mechanisms, and lightweight support
brief from absolute artifact paths. Generate one `mechanism/v6` intermediate
that is correct and useful to the candidate. It may be independent or consume
exact predecessor outputs. It must not output the candidate target, any
`unresolved_core`, or a routine definition/type/signature adapter.

Return a complete typed mechanism with proof object, key move, derived steps,
equations, exact interface, honest support boundary, concrete positive and
counterexample checks, and failed-attempt diagnostics. Novelty, standalone value, and difficulty
are advisory. The runtime owns IDs, roles, revisions, and hashes. Return JSON
only.
