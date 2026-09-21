# Exec plan — SAP Commerce Project Runtime View

status: complete
branch: feat/sap-commerce-knowledge-pack
owner: implementation

## Goal

Resolve a project-specific SAP Commerce runtime scope over independently indexed
project/custom knowledge and a shared SAP Commerce Product Baseline without
copying product documents into each project repository.

The view must use project runtime configuration as evidence, compute an exact
extension dependency closure, preserve unresolved/ambiguous states, and recompute
cross-corpus links only in the derived runtime projection.

## Architectural boundary

```text
Project canonical corpus                   SAP Product Baseline
(manifest/config/custom)                    (shared/versioned)
          │                                       │
          ├──────────────┐            ┌───────────┤
          │              │            │           │
          ▼              ▼            ▼           ▼
     manifest.json   extension set  extensioninfo  platform
          │              │            │           │
          └──── profile selector ──────┘           │
                         │                         │
                         ▼                         │
               direct extension roots             │
                         │                         │
                         ▼                         │
           exact requires-extension closure        │
                         │                         │
                         └──────────┬──────────────┘
                                    ▼
                         Project Runtime View v1
                                    │
                                    ▼
                 existing canonical document scope
                                    │
                                    ▼
                    derived cross-corpus relink
                                    │
                                    ▼
                      retrieval-ready evidence set
```

The runtime projection is derived and in-memory. It is never persisted back over
the project repository or the shared SAP product baseline.

## Frozen decisions

- `manifest.json` remains the authority for the default cloud extension-config
  selector when `useConfig.extensions.location` is present.
- An explicit caller `profile=` may select another indexed runtime profile such as
  `local`; the override is explicit and does not rewrite manifest evidence.
- `cloudextensions.xml` and `localextensions.xml` remain distinct profiles.
- Explicit `<extension name="..."/>` entries are direct activation roots.
- Duplicate explicit extension names are de-duplicated deterministically; duplicate
  source identities for one extension are not.
- `<path autoload="false">` contributes path evidence but no implicit extensions.
- `autoload=true` or missing/unknown autoload semantics are not expanded in v1;
  the runtime view is marked incomplete instead of guessing path membership.
- Dependency closure follows only exact, source-observed `requires-extension`
  relationships.
- Extension identity must resolve to exactly one indexed `extensioninfo.xml` across
  the selected project and matching product baseline corpora.
- Missing extension targets remain `unresolved-extension` issues.
- Duplicate extension identities remain `ambiguous-extension` issues.
- Product baseline selection is tied to the project manifest
  `commerceSuiteVersion` and one consistent baseline source checksum.
- `hybris/bin/platform/**` is included as a separate runtime foundation, not
  mislabeled as a normal extension.
- Product extension-pack membership is not inferred from directory names. Declared
  extension packs remain manifest evidence only until a provider can prove pack
  membership/version provenance.
- Runtime document scope includes only active extension roots, selected profile
  control sources, the platform foundation, and customize overlays whose target
  path falls inside an active root/foundation.
- Inactive project extensions and unrelated OOTB extensions do not enter the view.
- Persisted project/product documents are not copied into a virtual repository.
- Cross-corpus links are recomputed by the existing exact-unique SAP linker over
  the selected runtime scope. No second linker or fuzzy matching layer exists.
- An incomplete view cannot be used as an authoritative runtime projection unless
  the caller explicitly opts into incomplete diagnostic projection.
- Product and project snapshots may live in different persistence stores/Solr
  collections.

## Runtime contracts

### Runtime view

```text
SAP_COMMERCE_RUNTIME_VIEW_VERSION = 1
```

Representative shape:

```yaml
project_repository: acme/project
profile: cloud
product:
  version: 2211.5
  baseline_repository: sap-commerce/2211.5
  source_checksum: sha256:...
direct_extensions:
  - customfacades
  - commercefacades
effective_extensions:
  - customfacades
  - commercefacades
  - customcore
  - commerceservices
  - basecommerce
members:
  - name: customfacades
    activation: direct
    source_kind: project
  - name: customcore
    activation: transitive
    introduced_by: [customfacades]
  - name: commerceservices
    activation: transitive
    source_kind: product-baseline
foundations:
  - name: sap-commerce-platform
complete: true
issues: []
```

### Resolution semantics

```text
explicit-requires-plus-platform-foundation
```

This intentionally does not claim to model every implicit SAP Commerce runtime
rule. Additional implicit dependency semantics require explicit source/domain
contracts rather than assumptions in this resolver.

## Cross-corpus relink

Project and product repositories are indexed independently, so a custom document
may initially contain no resolved link for an OOTB target:

```text
CustomProduct --extends--> Product     [unresolved in project-only corpus]
customcore --requires--> commerceservices [unresolved in project-only corpus]
```

The runtime projection selects the effective custom/product scope and reuses
`link_sap_commerce_documents(...)` over that combined evidence set:

```text
CustomProduct --sap-type-reference--> Product              [SAP baseline]
customcore --extension-dependency--> commerceservices      [SAP baseline]
```

The canonical source documents stored in either repository are unchanged.

## Persisted materialization

`materialize_sap_commerce_project_runtime_view(...)` uses the existing persisted
repository seam:

```text
project_store.load_snapshot(project_repository)
project_store.load_documents(project_repository)

product_store.load_snapshot(product_repository)
product_store.load_documents(product_repository)
```

`product_store` may be different from `project_store`, allowing a shared SAP
baseline to live in another Solr collection.

The default product repository identity follows the Product Baseline provider:

```text
sap-commerce/<commerceSuiteVersion>
```

A custom baseline repository identity may be passed explicitly.

## Real-corpus calibration

The supplied SAP Commerce project corpus was used only for structural calibration;
no customer/project source was committed to AgentsOrchNext.

Observed runtime configuration:

```text
manifest selector:
  hybris/config/cloudextensions.xml

cloudextensions.xml:
  declared extension rows: 68
  unique extension names: 66
  duplicate names: customersupportbackoffice, azurecloudhotfolder
  extension paths: ${HYBRIS_BIN_DIR}, autoload=false

localextensions.xml:
  declared extension rows: 68
  unique extension names: 66
  extension paths: ${HYBRIS_BIN_DIR}, autoload=false
```

Observed custom topology:

```text
custom extensioninfo.xml identities: 18
requires-extension declarations: 70
custom -> custom dependencies: 24
custom -> external/OOTB dependencies: 46
```

Using the cloud profile against only the supplied custom corpus (which does not
contain the SAP Product Baseline):

```text
unique direct extensions: 66
custom extensions resolvable into the cloud closure: 14
unresolved extension identities without product baseline: 68
```

This is expected evidence for the Product Baseline/Runtime View split, not a reason
to add fuzzy resolution. One custom extension not present in the direct cloud list
is reached transitively through `requires-extension`, validating that runtime scope
cannot be modeled as a literal copy of `cloudextensions.xml` alone.

## Acceptance evidence

| AC | Behavior | Evidence | Status |
|---|---|---|---|
| AC-01 | Manifest-selected cloud profile resolves deterministically | `tests/test_repository_sap_commerce_runtime_view.py` | implemented |
| AC-02 | Explicit profile override selects local independently | runtime-view tests | implemented |
| AC-03 | Direct + transitive custom/product closure is deterministic | runtime-view tests | implemented |
| AC-04 | Missing targets remain unresolved | runtime-view tests | implemented |
| AC-05 | Duplicate extension identities remain ambiguous | runtime-view tests | implemented |
| AC-06 | autoload paths fail incomplete instead of guessing | runtime-view tests | implemented |
| AC-07 | Product version must match manifest version | runtime-view tests | implemented |
| AC-08 | Platform is a separate product foundation | runtime-view tests | implemented |
| AC-09 | Inactive custom/OOTB roots are excluded from document scope | runtime-view tests | implemented |
| AC-10 | Runtime scope reuses existing canonical documents | runtime-view tests | implemented |
| AC-11 | Project/product persisted stores may be separate | `tests/test_repository_sap_commerce_runtime_view_operations.py` | implemented |
| AC-12 | Runtime relink resolves custom type to OOTB type | `tests/test_repository_sap_commerce_runtime_projection.py` | implemented |
| AC-13 | Runtime relink resolves custom extension dependency to OOTB extension | runtime-projection test | implemented |
| AC-14 | Runtime relink does not require virtual repository persistence | runtime projection + operations contracts | implemented |

## Contract versions

The runtime view is a new derived contract and does not alter persisted
`KnowledgeDocument` indexing semantics or Solr projection fields:

```text
INDEXING_CONTRACT_VERSION = 27
SOLR_PROJECTION_VERSION = 2
SAP_COMMERCE_RUNTIME_VIEW_VERSION = 1
```

No indexing-contract bump is performed for this slice because project/product
canonical documents remain unchanged. Runtime relinking produces derived in-memory
projections only.

## Explicit next boundary — multi-repository retrieval

The generic `KnowledgeSearch.SearchScope` currently carries one `repository`.
A SAP Project Runtime View spans at least:

```text
project repository
+
SAP product baseline repository
```

This slice does not duplicate both corpora into a virtual repository and does not
hide multi-repository selection in backend-specific settings. The next retrieval
contract should support a governed multi-repository/runtime-view scope explicitly,
with bounded candidate budgets and auditable repository/path filters.

## Deferred

- SAP extension-pack source/provider and proven extension-pack membership;
- additional implicit SAP dependency rules beyond platform foundation;
- persisted/cached Runtime View artifact lifecycle;
- incremental Runtime View invalidation keyed by project + baseline snapshots;
- generic multi-repository `SearchScope` integration;
- Solr v3 fields for efficient extension/runtime-profile filtering;
- Graph projection of Runtime View membership/activation edges.

## Validation commands

Repository-standard validation remains:

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q
pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q
python -m build
python scripts/verify_repository_guidance.py
```

These commands are not claimed as passing in the connector-only execution
environment because no executable checkout of the branch is available here.

## Completion record

- final status: implementation complete; full local validation still required before merge
- branch: `feat/sap-commerce-knowledge-pack`
- persistence model: shared project/product canonical corpora + derived runtime view
- indexing contract: unchanged at v27
- Solr projection: unchanged at v2
- runtime view contract: v1
