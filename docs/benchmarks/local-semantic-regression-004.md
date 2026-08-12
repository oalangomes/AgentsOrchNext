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

For a larger labeled corpus, compute these measures outside runtime from the
ordered `ContextProviderResult.candidates`:

- `Recall@K = relevant sources in the first K / all labeled relevant sources`;
- `Precision@K = relevant sources in the first K / K`;
- `First Relevant Rank = one-based rank of the first labeled relevant source`.

Use K values `10`, `20`, and `40` for recall and K `20` for precision. Record
`raw_matches`, `consolidated_candidates`, and `files_evaluated` directly from
provider metadata beside those ground-truth metrics. The runtime deliberately
does not calculate recall or precision because it does not know the labels.
