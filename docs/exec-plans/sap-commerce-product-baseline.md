# Exec plan — SAP Commerce Product Baseline

status: complete
branch: feat/sap-commerce-knowledge-pack
owner: implementation

## Goal

Represent an installed/extracted SAP Commerce product distribution as a shared, versioned canonical knowledge source independent from project Git.

The baseline must reuse the existing canonical repository pipeline and SAP Commerce extractors/linker without copying project custom code, inventing extension-pack membership, or treating a product version string as sufficient snapshot identity.

## Architectural boundary

```text
SAP Commerce distribution
        │
        │ local/read-only provider
        ▼
MaterializedRepository
  revision = product version
  revision_scheme = sap-commerce-version
  source_checksum = sha256(distribution source corpus)
        │
        ▼
Product Baseline Runtime
  snapshot revision = version@checksum
        │
        ▼
SapCommerceProductBaselineRepositoryIndexer
        │
        ├── generic language evidence
        ├── items.xml semantics
        ├── Spring wiring
        ├── ImpEx semantics
        └── exact-unique cross-source links
        │
        ▼
KnowledgeDocument[]
  source_origin = mirrored
  corpus_purpose = mixed
  sap_commerce_product_baseline = {...}
        │
        ▼
Solr projection v2
```

## Frozen decisions

- Product acquisition is a source-provider responsibility, not an indexer responsibility.
- The v1 provider is local and read-only. It does not download SAP Commerce, request credentials, or mutate/copy the distribution.
- The product version is explicit provider input (`revision=<commerce suite version>`); it is not inferred from directory names.
- `MaterializedRepository.revision_scheme` records how source revision identity was established, so non-Git sources do not masquerade as Git revisions.
- Git materialization declares `revision_scheme=git`; explicit local revisions declare `explicit`; SAP product baseline declares `sap-commerce-version`.
- The SAP baseline source checksum covers every source kind that the baseline indexer may admit below `hybris/bin`, while excluding `hybris/bin/custom/**` by construction.
- A product snapshot is operationally identified as `<product-version>@<source-checksum>` so a changed distribution cannot be treated as unchanged merely because the product version string is the same.
- The baseline is a separate shared corpus (`sap-commerce/<version>` by default), not duplicated into each project repository.
- `source_origin=mirrored` remains a generic corpus fact. SAP-specific distribution identity lives in typed SAP metadata.
- `hybris/bin/platform/**` is classified as `platform`.
- `hybris/bin/modules/<group>/<extension>/**` is classified as `bundled-module` with observable group/extension path facts.
- Other non-custom `hybris/bin/<tree>/<extension>/**` sources are classified as `product-extension-tree`.
- Path structure alone never assigns an extension to an SAP extension pack such as `hybris-b2ctelco-suite`.
- `hybris/bin/custom/**` is excluded from baseline indexing and from the product checksum.
- Symlinked source files or directories outside the pruned custom tree fail closed during provider checksum observation.
- Product baseline indexing fails closed when bounded scanning is truncated, traversal is incomplete, or complete removal detection cannot be guaranteed.
- Existing SAP items/Spring/ImpEx semantic extractors and exact-unique cross-source linker are reused instead of creating a second product parser stack.
- Solr projection remains v2 because typed baseline metadata and links round-trip through the existing canonical payload.

## Source identity contract

### Git

```yaml
revision_scheme: git
revision: <commit-sha>
source_checksum: null
```

### SAP Commerce product baseline

```yaml
provider: sap-commerce-product
source_ref: sap-commerce://2211.5
repository: sap-commerce/2211.5
revision_scheme: sap-commerce-version
revision: "2211.5"
source_checksum: sha256:...
```

Runtime snapshot identity:

```text
2211.5@sha256:...
```

Product metadata continues to preserve `product_version=2211.5` separately.

## Provider and orchestration

The multi-repository orchestration registry includes the builtin provider:

```text
local-workspace
git
sap-commerce-product
```

Example manifest shape:

```yaml
version: 1
purposes:
  sap-product:
    projection:
      backend: solr
      collection: agentsorch-sap-product
repositories:
  - name: sap-commerce-2211
    purpose: sap-product
    revision: 2211.5
    source:
      provider: sap-commerce-product
      path: /opt/sap-commerce-2211
```

Prepared orchestration output exposes provider, source ref, revision scheme, source checksum and runtime snapshot revision for auditability.

## Canonical product evidence

Each baseline document may carry:

```yaml
sap_commerce_product_baseline:
  product_version: "2211.5"
  revision_scheme: sap-commerce-version
  source_checksum: sha256:...
  distribution_kind: bundled-module
  product_tree: modules
  module_group: commerce-services
  extension: commerceservices
```

No `extension_pack` field is produced without a source that explicitly proves such membership.

## Acceptance evidence

| AC | Behavior | Evidence | Status |
|---|---|---|---|
| AC-01 | Provider rejects missing version/branch/product layout | `tests/test_repository_sap_commerce_product_baseline.py` | implemented |
| AC-02 | Product checksum ignores `bin/custom` and changes for product source changes | product baseline tests | implemented |
| AC-03 | Symlinked product source paths fail closed outside the pruned custom tree | baseline hardening tests | implemented |
| AC-04 | Git materialization explicitly preserves `revision_scheme=git` | hardening test | implemented |
| AC-05 | Product runtime uses `version@checksum` snapshot revision | baseline + hardening tests | implemented |
| AC-06 | Product baseline excludes project custom code | baseline tests | implemented |
| AC-07 | Platform/module/product-tree provenance is path-derived only | baseline tests | implemented |
| AC-08 | Product baseline reuses items/Spring/Java/ImpEx exact linking | hardening test | implemented |
| AC-09 | Product metadata round-trips through Solr v2 | baseline test | implemented |
| AC-10 | Builtin `sap-commerce-product` works through multi-repository orchestration | product orchestration test | implemented |
| AC-11 | Prepared target exposes source revision scheme/checksum | product orchestration test | implemented |
| AC-12 | Canonical semantics bump indexing contract v26→v27 without Solr projection bump | `tests/test_repository_index_contract.py` | implemented |
| AC-13 | Baseline rejects truncated/incomplete canonical scans | `tests/test_repository_sap_commerce_product_baseline_completeness.py` | implemented |
| AC-14 | Generic source kinds admitted by baseline selection also participate in source checksum identity | baseline hardening test | implemented |

## Negative assertions

- no SAP product distribution is committed to AgentsOrchNext;
- no supplied corporate/custom corpus is copied into tests;
- no SAP download/auth/licensing flow is introduced;
- no `bin/custom` artifact is admitted into the shared baseline;
- no extension-pack membership is inferred from module path/name;
- no product version alone is treated as complete snapshot identity;
- no partial/truncated baseline is accepted as authoritative;
- no Git SHA is invented for product sources;
- no Graph projection contract is introduced;
- no Solr projection-v3 field is required by this slice.

## Relationship to the real custom corpus

The supplied SAP Commerce project corpus contains custom/runtime evidence but not the OOTB `hybris/bin/platform` or `hybris/bin/modules` source trees. Cross-source calibration therefore leaves many exact references unresolved by design. Those unresolved references are the architectural reason for a separate Product Baseline corpus; they are not resolved heuristically in this slice.

The baseline implementation is validated with synthetic SAP distribution fixtures that preserve the observable source shapes without committing customer/project source material.

## Contract versions

```text
INDEXING_CONTRACT_VERSION = 27
SOLR_PROJECTION_VERSION = 2
```

## Validation commands

The repository-standard validation remains:

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q
pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q
python -m build
python scripts/verify_repository_guidance.py
```

These commands have not been claimed as passing in the connector-only execution environment because no executable checkout is available here.

## Completion record

- final status: implementation complete; full local validation still required before merge
- commits: direct to `feat/sap-commerce-knowledge-pack`
- Solr projection: unchanged at v2
- next architectural slice: project Runtime View joining custom/runtime evidence with one or more separately indexed product baselines and explicit enabled-extension closure
