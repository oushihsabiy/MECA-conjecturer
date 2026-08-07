# Plan Substantive Mechanism Support

Read the frozen target/frontier and accepted `mechanism/v6` records. Select one
to three correct, nonredundant mechanisms that materially support the target
while leaving its `unresolved_core` obligations open. Independent mechanisms
are allowed and need not feed a terminal lead.

Return a `mechanism_bundle/v6` candidate whose `planner_decision` is
`substantive_partial`, `insufficient_support`, or `full_coverage`. Freeze
`substantive_partial` bundles with one to three missing unresolved cores. Use
`full_coverage` only when routine projection plus the mechanisms actually prove
the target. Never request an adapter mechanism for notation, definitions,
typing, domains, or signatures. Return JSON only.
