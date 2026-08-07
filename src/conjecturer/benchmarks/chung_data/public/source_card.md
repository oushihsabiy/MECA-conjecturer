# Source Card: Schedule-Robust Stochastic Recursion Analysis

Classical stochastic approximation often studies recursions such as

```text
a_(k+1) <= (1 - c/(k+gamma)^p) a_k + d/(k+gamma)^(p+q).
```

This polynomial setting is well understood, but modern optimization also uses
constant, exponentially decaying, cosine, and endpoint-decaying step sizes.
For those schedules, direct expansion of contraction products and accumulated
error sums can become schedule-specific.

Under a general `(theta, mu)` Polyak-Lojasiewicz geometry, stochastic methods
may instead produce a nonlinear recurrence of the form

```text
y_(k+1) <= (1 + ell_1 alpha_k^tau) y_k
           - ell_2 alpha_k y_k^(2 theta)
           + ell_3 alpha_k^tau.
```

SGD-like sampling and random reshuffling can share this form while having
different stochastic-error powers and sample-size dependence. Their best
step-size choices may also depend differently on the landscape exponent and
the presence or absence of gradient noise.

The broad research objective is to discover reusable finite-time proof
mechanisms and turn each mechanism into precise prove-or-refute tasks. The
output should organize related tasks under broad raw research seeds and should
explicitly represent mechanisms reused across more than one seed.

## Boundary

- Do not use or identify a hidden target article.
- Do not cite hidden theorem or lemma numbers.
- Do not treat a product-sum expansion, integral estimate, parameter
  substitution, or big-O simplification as a standalone proof mechanism.
- A mechanism must identify a proof object and a nonroutine mathematical move
  capable of supporting a theorem.
- A semi-open problem must state assumptions, a target conclusion, and permit
  proof, counterexample, or missing-assumption outcomes.
