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
- Context Precision acceptance floor: `>= 5/7`;
- every labeled source must be present in the selected sources.

The historical snapshot for this fixture is five relevant sources among seven
selected sources (`5/7`). That snapshot is diagnostic, not an upper bound: a
future retrieval improvement may select fewer irrelevant sources without
failing the regression, provided recall remains `1.0` and precision does not
fall below the historical baseline.

Context Escape Rate is not measured in this offline fixture. The regression
has no executor and therefore cannot observe sources used outside the
`ContextView`; an end-to-end CER measurement requires a real executor plus
labeled ground truth for the sources it actually used.
