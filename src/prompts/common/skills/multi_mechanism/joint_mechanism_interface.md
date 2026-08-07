# Joint Mechanism Mathematical Interface

Audit a joint mechanism by replaying its mathematics at the provisional
frontier. Determine dependencies only from typed inputs and explicit bindings,
never proposal order or the provisional role.

For each dependency, identify the exact producer output and first inference
that consumes it. Reject circular use of the proposed output, candidate target,
or any named unresolved core. An acceptance receipt authorizes composition as a
reviewed hypothesis; it is not a proof.

Replay the proof object, key move, equations, and derived steps. Verify domains,
quantifiers, signs, constants, limiting regimes, and equality cases. The output
must follow from declared inputs within `support_boundary.correctness_scope`.
The boundary must state the intermediate actually supported, name at least one
excluded core, and state clearly what the mechanism does not prove.

Promotion depends on correctness, noncircularity, honest interface/provenance,
and actual usefulness to the candidate. Mechanism novelty, standalone research
value, and difficulty are advisory. A routine but correct lemma may be useful;
it must not be rejected merely for being known or easy.
