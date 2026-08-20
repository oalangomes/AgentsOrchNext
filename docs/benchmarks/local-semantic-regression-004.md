# Local semantic regression fixture (Benchmark 004)

## Purpose

`tests/test_local_semantic.py` contains an offline synthetic corpus modeled on
the failure shape observed in Benchmark 004. It includes lexicographically
early governance noise, a repetitive README, relevant documentation, tests,
and a late source file defining the exact requested symbol. It invokes only the
portable Python provider and never invokes an executor or external service.

Run the fixture with:

```bash
pytest -q tests/test_local_semantic.py
```

The regression assertions prove that every source read by the safe scanner is
evaluated, late files can enter a small Top-K, enumeration order does not affect
the result, overlapping README matches consolidate, exact symbols outrank
generic repetition, typed query inputs remain distinct, and telemetry reports
raw/consolidated/returned counts.

## Offline quality measures

For a larger labeled corpus, the offline evaluator computes these measures from
the ordered `ContextProviderResult.candidates`:

- `Recall@K = relevant sources in the first K / all labeled relevant sources`;
- `Precision@K = relevant sources in the first K / K`;
- `First Relevant Rank = one-based rank of the first labeled relevant source`.

The calculation is source-level: repeated candidates from one canonical source
occupy only its first rank. `Precision@20` keeps `20` as its denominator even
when the provider returns fewer candidates, making benchmark runs comparable.

Save `ContextProviderResult.to_mapping()` as JSON and provide a ground-truth
file such as:

```json
{
  "relevant_sources": [
    "src/important.py",
    "tests/test_important.py"
  ]
}
```

Then run:

```bash
python -m benchmarks.tools.local_semantic_benchmark \
  provider-result.json \
  --ground-truth ground-truth.json \
  --output benchmark-metrics.json
```

The result contains `recall_at_10`, `recall_at_20`, `recall_at_40`,
`precision_at_20`, `first_relevant_rank`, `raw_matches`,
`consolidated_candidates`, and `files_evaluated`, plus supporting counts. The
runtime deliberately does not calculate recall or precision because it does
not know the labels. The evaluator never invokes a provider or executor.
