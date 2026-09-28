# SAP Commerce Knowledge & Retrieval Benchmark v1

Tracking: #283. Implementation fronts: #284, #285, #287.

## Product question

> Does the SAP Commerce Knowledge Pack S0-S8 produce materially better bounded
> context for realistic SAP Commerce engineering work than generic repository
> indexing when retrieval, Resolver, budgets and Projection v3 remain fixed?

This study is separate from S0-S8 extraction/calibration. Parser conformance is
already established evidence; this benchmark measures downstream contextual
value.

## Arms

```text
G0 = generic
     explicit active KnowledgePack set = []

G1 = sap-commerce-s0-s8
     explicit active KnowledgePack set = [sap.commerce@8]
```

The same product indexing composition root is used for both arms. The expected
treatment differences are pack identity and the resulting real indexing
fingerprint.

## V1 frozen acquisition envelope

The contract currently guards the established project baseline:

```text
retrieval        = hybrid
lexical          = enabled
dense            = enabled
fusion           = RRF
RRF k            = 60
candidate budget = 80
reranking        = disabled
inference        = disabled
executor         = disabled
Projection       = v3 + exact run fingerprint
```

Embedding provider/model/serializer, backend, source-corpus checksum/revision,
Projection fingerprint and runtime config fingerprint are captured from run
evidence and must match between paired G0/G1 executions.

The canonical indexed-corpus checksum is recorded separately and is allowed to
differ between G0/G1 because changing the KnowledgePack can legitimately change
canonical documents/evidence. Treating that output checksum as a fixed control
would reject the treatment effect by construction.

ContextView stress budgets are:

```text
2048 / 4096 / 8192 tokens
```

Each budget is a separate paired comparison. These are benchmark stress budgets,
not product-default claims.

## Ground Truth

Primary Ground Truth is arm-neutral. It describes required engineering facts and
freezes acceptable evidence alternatives; it must not require a
`sap.commerce/*` representation to count as success.

The evaluator-only compiler preserves each frozen EvidenceRequirement as
candidate-level selectors: an acceptable source plus non-empty all-of fact
anchors. It deliberately does **not** collapse a requirement to a pathname.

A benchmark-specific post-run adapter is still required by #285 to resolve these
selectors against observed EvidenceCandidates and then feed candidate-level
evidence into ADR 0034 evaluation. Until that adapter exists, the generic
source-path evaluator must not be used to make the SAP product decision.

Requirement ids are intended to remain evaluator-safe identities associated
with benchmark ContextNeeds. SAP semantic-unit/relation recovery is mechanism
diagnosis, not primary product success.

## Fail-closed comparability

`compare_arm_controls()` marks a pair not comparable when any controlled
dimension differs, including backend, source corpus, embedding identity, RRF,
candidate/context budget, Projection fingerprint or runtime configuration.
Canonical indexed-corpus checksum is an allowed treatment outcome.

The pair is also rejected if the active pack sets do not prove explicit OFF/ON,
or if enabling the pack does not actually change the indexing contract
fingerprint.

## Still intentionally pending

This package does **not** yet register a governed #184 driver or freeze the
development/holdout corpus checksums. Those steps follow after #284 is green and
the development scenario/GT set from #287 is reviewed. No placeholder checksum
or post-hoc holdout value is invented here.

## Operational investigation status — closed 2026-09-28

The provider/runtime investigation triggered by the governed development smoke is
closed. The benchmark itself has **not** produced a paired G0/G1 scientific result.

Final classification:

```text
BLOCKED_BY_PROVIDER_RUNTIME
```

What was established:

- Ollama Windows reproduced the original sustained `/tokenize -> connectex`
  failure outside the downstream retrieval path;
- Ollama Linux in WSL CPU passed the complete stress protocol with zero retries;
- the WSL RX 7800 XT ROCm/ROCDXG path failed under large inputs with an independent
  `GpuMemory: Failed to evict allocation before destroy` condition;
- Solr/RRF/Resolver/ContextView and the SAP KnowledgePack treatment were not reached
  at a boundary that supports attributing the blocker to them;
- G0/G1 retrieval, comparability and the ADR-0034 product-value decision remain
  unobserved.

Do not interpret this closure as `PROMISING`, `NEUTRAL` or `REGRESSION` for
`sap.commerce@8`. The scientific question remains open.

The detailed versioned closure record, environment matrix, frozen controls and
future resumption requirements are in:

- [SAP Commerce retrieval provider/runtime investigation closure](../../docs/validation/sap-commerce-retrieval-provider-runtime-investigation/README.md)

Heavy retrieval-engine evolution in AgentsOrch is frozen pending the planned
retrieval-product separation. This benchmark/harness is preserved for later
resumption/acceptance; no provider-specific workaround should be introduced here
merely to force a green run.
