# Exec plan — SAP Commerce Knowledge Pack

status: active
issue: none
pr: none
owner: implementation

## Goal

Establish backend-neutral canonical SAP Commerce evidence from explicit project sources without treating Git layout, generated/indexed representations, or unresolved extension dependencies as authority.

The first slice must normalize project/product manifest facts, runtime extension-set declarations, and custom `extensioninfo.xml` topology into a typed canonical `KnowledgeDocument` domain-evidence payload, using the supplied real SAP Commerce corpus only for local calibration and never committing corporate source material.

## Authority and required reading

- `docs/document-authority.md`
- `AGENTS.md`
- `skills/agentsorch-architecture-guardian/SKILL.md`
- `skills/agentsorch-architecture-guardian/references/architecture-invariants.md`
- canonical repository knowledge/evidence contracts under `src/agentsorch/knowledge/repository/`

## Boundary

### Starts with

Repository indexing contract v20 with text/source structural extraction, document-source ingestion, and Solr projection v2.

### Ends with

Typed SAP Commerce evidence for:

- project `manifest.json` when SAP Commerce signatures are explicitly present;
- `localextensions.xml` and `cloudextensions.xml` extension-set declarations;
- `extensioninfo.xml` extension identity, module declarations, and `requires-extension` dependencies;
- declared product baseline coordinates (`commerceSuiteVersion`, `solrVersion`, extension packs);
- declared runtime extension-config selector from the project manifest;
- fail-closed SAP workspace activation that leaves generic repositories on the generic document indexer;
- pre-acquisition exclusion of SAP-sensitive property/key/keystore sources;
- lossless canonical/Solr-v2 round trip through the existing canonical payload.

## Non-goals / forbidden expansion

- `*-items.xml` type-system semantics;
- Spring bean/alias/ref semantics;
- ImpEx semantics;
- Solr ImpEx linking;
- `config/customize/**` product-overlay semantics;
- fetching or indexing the SAP Commerce product distribution;
- inferring unresolved extension origin as SAP/custom/extension-pack without source proof;
- computing a final effective runtime dependency closure;
- Graph projection or Solr projection-v3 fields;
- committing any supplied corporate corpus or source excerpt.

## Frozen decisions

- SAP Commerce evidence records only facts directly observable from the indexed source or explicit file convention.
- `manifest.json -> useConfig.extensions.location` is a declared selector, not a magically authoritative runtime view.
- `localextensions.xml` and `cloudextensions.xml` remain separate runtime-profile observations.
- An extension dependency with no matching source remains unresolved; missing information remains missing.
- `hybris/bin/custom/**/extensioninfo.xml` may identify the declaring extension as custom by explicit repository path convention, but that does not classify its dependency targets.
- XML containing a DOCTYPE is rejected by SAP-specific extraction.
- SAP runtime enrichment activates only when explicit workspace signatures identify SAP Commerce; generic repositories keep the generic `DocumentRepositoryIndexer` path.
- `local.properties`, keystores, private keys and equivalent sensitive key containers are excluded before text/document acquisition by the SAP pack even if repository include patterns are broadened.
- SAP-specific semantics must remain backend-neutral and executor-independent.
- The real calibration ZIP stays outside the repository.

## Affected contracts / files

- `src/agentsorch/knowledge/repository/sap_commerce.py`
- `src/agentsorch/knowledge/repository/sap_commerce_detection.py`
- `src/agentsorch/knowledge/repository/sap_commerce_indexing.py`
- `src/agentsorch/knowledge/repository/index_operations.py`
- `src/agentsorch/knowledge/repository/index_contract.py`
- `tests/test_repository_sap_commerce.py`
- `tests/test_repository_sap_commerce_runtime.py`
- `tests/test_repository_sap_commerce_solr_projection.py`
- `tests/test_repository_index_contract.py`

## Risks and failure modes

- treating every `manifest.json` as SAP Commerce;
- activating domain semantics for unrelated repositories;
- reading sensitive SAP configuration before an exclusion policy can apply;
- inferring extension provenance from its name instead of source evidence;
- collapsing local/cloud extension sets into one source of truth;
- losing SAP-specific evidence during `KnowledgeDocument` mapping/Solr round trip;
- creating Graph-specific semantics in the canonical source contract;
- silently changing the Solr projection when canonical payload storage is sufficient.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | SAP project manifest is detected only by explicit SAP Commerce signature and preserves product/runtime selector facts | `test_extract_sap_commerce_project_manifest`, `test_non_sap_asset_manifest_is_not_promoted` | `tests/test_repository_sap_commerce.py` | implemented |
| AC-02 | local/cloud extension configs remain distinct and preserve declared extension order without dedupe-by-guess | `test_local_and_cloud_extension_sets_remain_distinct_and_preserve_declarations` | `tests/test_repository_sap_commerce.py` | implemented |
| AC-03 | `extensioninfo.xml` preserves extension identity, module declarations, and declared dependencies without classifying dependency origin | `test_extensioninfo_preserves_custom_identity_modules_and_unresolved_dependencies`, origin negative test | `tests/test_repository_sap_commerce.py` | implemented |
| AC-04 | typed SAP Commerce domain evidence mapping round trip is lossless | `test_sap_commerce_mapping_round_trip_is_lossless` | `tests/test_repository_sap_commerce.py` | implemented |
| AC-05 | Solr v2 canonical payload round trip preserves SAP Commerce evidence without projection-version bump | `test_sap_commerce_evidence_round_trips_through_existing_solr_projection` | `tests/test_repository_sap_commerce_solr_projection.py` | implemented |
| AC-06 | canonical semantics bump indexing contract while Solr projection remains v2 | `test_contract_v21_changes_v20_fingerprint_without_changing_projection_version` | `tests/test_repository_index_contract.py` | implemented |
| AC-07 | canonical runtime activates SAP enrichment only for explicit SAP workspace signatures | runtime SAP/generic isolation tests | `tests/test_repository_sap_commerce_runtime.py` | implemented |
| AC-08 | sensitive SAP sources are excluded before acquisition even under broad include policy | `test_sap_pack_excludes_sensitive_sources_before_acquisition_even_with_broad_include` | `tests/test_repository_sap_commerce_runtime.py` | implemented |

## Negative assertions

- no supplied corporate source/fixture is committed;
- no network/product-baseline fetch is performed;
- no dependency target is labeled SAP/custom merely because it is absent/present by name;
- no local/cloud extension-set merge is performed during extraction;
- no sensitive SAP properties/key material is admitted to canonical documents by the SAP pack;
- no generic repository is forced onto SAP-specific indexing semantics without an observable SAP signature;
- no Graph-specific node/edge contract is introduced;
- no executor/provider behavior changes.

## Open questions

- Product overlay semantics under `config/customize/**` belong to a later slice after topology is stable.
- SAP product baseline acquisition/revision identity will require an explicit source-provider contract after the custom/runtime pack is proven.

## Implementation notes

Calibration corpus observations that informed the slice, without copying corpus content into the repository:

- SAP Commerce project manifest declares product version, Solr version, extension packs, and an extension-config location;
- both local and cloud extension-set files may coexist and differ;
- custom `extensioninfo.xml` files declare dependencies on both repository-local and unavailable external extensions;
- sensitive project configuration/key containers may coexist with useful source configuration and therefore require a pre-acquisition deny boundary.

## Validation

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q
pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q
python -m build
python scripts/verify_repository_guidance.py
```

## Completion record

- final status: pending validation/review
- merged PR: none
- residual risks: product baseline, overlays, items/Spring/ImpEx and cross-source linking remain future slices by design
