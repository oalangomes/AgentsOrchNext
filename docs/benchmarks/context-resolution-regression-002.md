# Context Resolution regression fixture (Benchmark 002)

## Purpose

`tests/test_context_resolution.py` contains an offline synthetic repository
modeled on the context-discovery failure observed in Benchmark 002. The corpus
contains payment retry implementation files, focused tests, authoritative
business rules and an ADR, plus a conflicting legacy implementation and a
generic README.

The regression invokes the local context resolver directly. It does not invoke
an executor, access the network or depend on either historical benchmark
branch.

Run it with:

```bash
pytest -q tests/test_context_resolution.py \
  -k benchmark_002_offline_regression
```

## Ground truth and gates

The five labeled sources are the current implementation, retry policy, focused
test, business rule and ADR. The regression requires all five to reach governed
selected context:

- Context Recall: `1.0`;
- Context Precision: `5/7` for the frozen corpus;
- executor-discovered relevant sources: zero.

Precision is intentionally pinned below `1.0`: the fixture preserves the
generic README and conflicting legacy file so changes in filtering, trust or
authority remain visible instead of silently making the corpus easier.
