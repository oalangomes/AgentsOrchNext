# Exec plan — SAP Commerce Knowledge Pack

status: active
issue: none
pr: none
owner: implementation

## Goal

Establish backend-neutral canonical SAP Commerce evidence from explicit project sources without treating Git layout, generated/indexed representations, or unresolved extension dependencies as authority.

The first slice must normalize project/product manifest facts, runtime extension-set declarations, and custom `extensioninfo.xml` topology into canonical `KnowledgeEvidence`, using the supplied real SAP Commerce corpus only for local calibration and never committing corporate source material.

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
- SAP-specific semantics must remain backend-neutral and executor-independent.
- The real calibration ZIP stays outside the repository.

## Affected contracts / files

- `src/agentsorch/knowledge/repository/sap_commerce.py`
- `src/agentsorch/knowledge/repository/evidence.py`
- `src/agentsorch/knowledge/repository/index_contract.py`
- `tests/test_repository_sap_commerce.py`
- `tests/test_repository_sap_commerce_solr_projection.py`
- `tests/test_repository_index_contract.py`

## Risks and failure modes

- treating every `manifest.json` as SAP Commerce;
- inferring extension provenance from its name instead of source evidence;
- collapsing local/cloud extension sets into one source of truth;
- losing SAP-specific evidence during `KnowledgeDocument` mapping/Solr round trip;
- creating Graph-specific semantics in the canonical source contract;
- silently changing the Solr projection when canonical payload storage is sufficient.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | SAP project manifest is detected only by explicit SAP Commerce signature and preserves product/runtime selector facts | `test_extract_sap_commerce_project_manifest` / negative manifest test | `tests/test_repository_sap_commerce.py` | pending |
| AC-02 | local/cloud extension configs remain distinct and preserve declared extension order without dedupe-by-guess | extension-set tests | `tests/test_repository_sap_commerce.py` | pending |
| AC-03 | `extensioninfo.xml` preserves extension identity, module declarations, and declared dependencies without classifying dependency origin | extensioninfo tests | `tests/test_repository_sap_commerce.py` | pending |
| AC-04 | canonical `KnowledgeEvidence` mapping round trip preserves SAP Commerce evidence | evidence round-trip test | `tests/test_repository_sap_commerce.py` | pending |
| AC-05 | Solr v2 canonical payload round trip preserves SAP Commerce evidence without projection-version bump | Solr round-trip test | `tests/test_repository_sap_commerce_solr_projection.py` | pending |
| AC-06 | canonical semantics bump indexing contract while Solr projection remains v2 | contract test | `tests/test_repository_index_contract.py` | pending |

## Negative assertions

- no supplied corporate source/fixture is committed;
- no network/product-baseline fetch is performed;
- no dependency target is labeled SAP/custom merely because it is absent/present by name;
- no local/cloud extension-set merge is performed during extraction;
- no Graph-specific node/edge contract is introduced;
- no executor/provider behavior changes.

## Open questions

- Product overlay semantics under `config/customize/**` belong to a later slice after topology is stable.
- SAP product baseline acquisition/revision identity will require an explicit source-provider contract after the custom/runtime pack is proven.

## Implementation notes

Calibration corpus observations that informed the slice, without copying corpus content into the repository:

- SAP Commerce project manifest declares product version, Solr version, extension packs, and an extension-config location;
- both local and cloud extension-set files may coexist and differ;
- custom `extensioninfo.xml` files declare dependencies on both repository-local and unavailable external extensions.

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

- final status: pending
- merged PR: none
- residual risks: pending
