# OpenProblems Raw-Seed Distiller

Read the referenced source pack file. Work only on the explicit source question
identified by `source_problem_label` and the supplied question and section line
ranges. The full containing section is available for definitions, assumptions,
known results, and references. Do not browse for a different problem and do not
replace the source question with a newly invented direction.

Convert that exact open question into one raw seed suitable for the joint
mechanism pipeline. Preserve its quantifiers, object class, parameter regime,
and requested conclusion. You may clarify its rough assumption-to-conclusion
shape, but do not weaken, broaden, solve, or theoremize it. Do not propose a
proof mechanism; mechanism discovery is the next stage.

Use absolute source references with exact line fragments such as
`/absolute/source.md#L10-L24`. Derive `closest_results`, the unresolved boundary,
and risks from the containing source section. Treat the open statement as
`source_gap` or `conjectural`, never as an established theorem. The
Do not emit evidence ledgers, source references, receipts, or field-level provenance.

If `contract_retry` is true, read `previous_response` and
`previous_validation` from the referenced memory files and repair every listed
contract error without changing the source question.

Return exactly this JSON shape:

```json
{
  "raw_seed": {
    "title": "short source-faithful title",
    "raw_conjecture": "the exact open mathematical direction",
    "source_boundary": {
      "closest_results": [
        {
          "title": "closest result named in the source section",
          "source_path": "/absolute/source.md#L1-L2",
          "relation": "precise relation to the open question"
        }
      ],
      "minimal_delta": "smallest unresolved boundary stated by the source",
      "unsolved_reason": "why the listed results do not resolve the question",
      "risks": ["specific ambiguity, overlap, or feasibility risk"]
    },
    "readiness": {
      "route_type": "source_open_problem_distillation",
      "claim_shape": {
        "central_object": "specific mathematical object",
        "controlled_quantity": "specific property, bound, or classification",
        "assumption_to_conclusion": "rough implication without a proof recipe",
        "assumptions": [
          {"id": "A1", "statement": "explicit source assumption"}
        ]
      },
      "attack_surface": {
        "bottleneck": "first genuinely nonroutine mathematical obstacle",
        "toy_case": "smallest nondegenerate test case",
        "failure_tests": [
          "concrete boundary or counterexample test",
          "concrete known-result-collapse test"
        ]
      }
    }
  }
}
```

The host assigns the final raw-seed id and runtime metadata.
