# Mechanism Skill: Expert Mechanism Discovery

Use this as an internal discovery checklist before writing `mechanism`.

Look for the mathematical action an expert would recognize as a mechanism:

- core inequality such as a descent lemma or one-step domination bound;
- domination principle such as a softmax/logit-gap action domination rule;
- decomposition identity that separates relative, absolute, and obstruction
  terms;
- fragile inequality or failed proof step;
- hidden invariant, Lyapunov accounting term, or local certificate;
- boundary, endpoint, restart, or singular regime;
- scaling, normalization, denominator, cone, support, or curvature envelope;
- bias, drift, variance, schedule variation, or residual budget.

Translate the discovery directly into compact fields:

- failed step -> `mechanism.bottleneck`;
- expert move -> `mechanism.key_move`;
- certificate, inequality, domination relation, decomposition, or local rule
  -> `mechanism.proof_object`;
- nonroutine reason -> `mechanism.nonroutine_delta`;
- smallest pass/fail checks -> `checks.positive_cell`,
  `checks.obstruction_cell`, and `checks.falsification_test`.

Do not output a separate discovery worksheet. Do not finalize a mechanism whose
move merely restates the desired theorem.
