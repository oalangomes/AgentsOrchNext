# SAP Commerce S5 calibration

This experiment measures the behavior of the canonical S5 exact-resolution capability introduced by the stacked SAP Commerce knowledge-pack branch.

It is a **calibration**, not a product benchmark and not a retrieval benchmark. It does not compare Solr/OpenSearch/Qdrant, does not tune ranking, and does not treat the SAP corpus as normative architecture.

## Hypothesis

Given the same S5 implementation and the same frozen repository revision, increasing source authority from project custom code to the full available checkout should convert some `absent` relationships into `exact` relationships without creating resolver false positives.

The primary safety hypothesis is stronger:

> S5 emits `exact-unique` if and only if the canonical corpus contains exactly one distinct declaration identity for the observed target.

## Frozen corpus

Default calibration corpus:

- repository: `oalangomes/sapcomm`
- revision: `e16c79ad3179a7286b014d8dde8fe53a134caffa`

The CLI fails closed when `HEAD` differs from the expected revision unless the caller explicitly overrides the revision argument.

No corpus content or source snippets are written to result artifacts.

## Arms

### `custom-only`

Admits only structural S5 source kinds below:

```text
hybris/bin/custom/**
```

### `full-checkout`

Admits the same source kinds across the full available checkout.

### Controlled source kinds

Both arms admit only:

- `*.java`
- `*.xml`
- `*.impex`

This keeps the experiment about S5 cross-source resolution rather than general repository-indexing coverage.

## Outcome model

The harness builds an **independent declaration-count oracle** from canonical typed evidence and classifies every deduplicated source observation as:

- `exact`: exactly one distinct canonical declaration identity exists;
- `ambiguous`: more than one distinct declaration identity exists;
- `absent`: no declaration identity exists in the arm corpus.

It then checks the real S5 output. An oracle `exact` must have an emitted `SemanticRelationEvidence(resolution="exact-unique")` with target provenance. `ambiguous` and `absent` must not.

`resolver_mismatches > 0` makes the artifact non-publishable and the CLI exits with status 2.

Chunk overlap is neutralized by declaration identities based on source provenance rather than document count.

## Families

The report separates:

- `type-system`
- `spring-bean`
- `spring-java`
- `impex-type`
- `impex-java`
- `extension`

and then breaks each family down by relation kind.

## Run

From the AgentsOrchNext checkout containing this branch:

```bash
python -m benchmarks.sap_commerce_s5.calibrate \
  /path/to/sapcomm \
  --scope both \
  --expected-revision e16c79ad3179a7286b014d8dde8fe53a134caffa \
  --output /tmp/sap-commerce-s5-calibration.json
```

For an individual arm:

```bash
python -m benchmarks.sap_commerce_s5.calibrate /path/to/sapcomm --scope custom-only
python -m benchmarks.sap_commerce_s5.calibrate /path/to/sapcomm --scope full-checkout
```

The default scan limits are intentionally generous for the three controlled source kinds. If the canonical safe scanner reports truncation, the harness fails instead of publishing partial counts. Increase limits explicitly and record them as experiment variables.

## Artifact contract

The JSON artifact records:

- schema version;
- corpus repository + exact Git revision;
- controlled source kinds and limits;
- one result per scope;
- scan completeness evidence;
- aggregate `exact / ambiguous / absent` counts;
- counts by semantic family and relation kind;
- resolver mismatch count;
- `publishable` boolean.

It intentionally does **not** persist raw source, document content, property values, ImpEx data rows, target names, or source paths.

## Interpretation rules

This experiment can demonstrate:

1. how much exact-link coverage is available from custom-only authority;
2. how much additional exact-link coverage appears when the available product/module checkout is admitted;
3. which semantic families remain absent or ambiguous;
4. whether the S5 resolver agrees with an independently constructed canonical declaration oracle.

It cannot prove that a missing target belongs to SAP Product Baseline, another repository, or a specific extension pack. `absent` remains only `absent from the controlled corpus`.

It also cannot justify fuzzy matching. Ambiguity remains unresolved by design.

## Product-decision boundary

Calibration results are evidence for S5 and for later Product Baseline / multi-source authority design. They do not automatically promote Product Baseline into the runtime and do not change Projection v3 or backend contracts.
