# SAP Commerce S7 Solr facet-search calibration

This harness validates **source conformance**, not universal SAP Commerce Solr
ground truth and not retrieval quality.

It compares the product S7 canonical evidence against an independently implemented
raw-ImpEx oracle for the v1 contract:

- `SolrIndexedType`;
- `SolrIndexedProperty`;
- `SolrFacetSearchConfig`;
- `INSERT` / `INSERT_UPDATE` only;
- exact safe literals, exact literal macros and explicit safe header defaults.

The artifact is aggregate-only: it does not publish source paths, property names,
provider names, data rows, queries, credentials or arbitrary ImpEx values.

## Scopes

`project-owned` admits project/custom SAP ImpEx locations:

- `hybris/bin/custom/**/*.impex`
- `core-customize/hybris/bin/custom/**/*.impex`
- `hybris/config/impex/**/*.impex`
- `core-customize/hybris/config/impex/**/*.impex`

`full-checkout` admits every eligible `*.impex` file.

## Frozen corpus

Default corpus revision:

`e16c79ad3179a7286b014d8dde8fe53a134caffa`

## Run

```bash
python -m benchmarks.sap_commerce_s7.calibrate \
  "$HOME/projetos/hybris25" \
  --scope both \
  --expected-revision e16c79ad3179a7286b014d8dde8fe53a134caffa \
  --output /tmp/sap-commerce-s7-calibration.json
```

A publishable result requires complete scans and zero missing/unexpected canonical
S7 units relative to the independent oracle.

A green result says only that the declared S7 v1 structural contract is implemented
consistently on the frozen corpus. Exact cross-source resolution, retrieval ranking,
runtime Solr behavior and complete SAP Commerce Solr modeling remain separate
questions.
