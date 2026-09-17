# Intent-profile signal coverage against Repository Knowledge and Projection v3

Issue: #187
Epic: #183
Architecture baseline: ADR 0033 / #186
Audit baseline: `main@9ebb90ee3ca3c11d3da615a17dcaae389c2dd50c`

## Purpose

This document is the representation-readiness audit required before
intent-conditioned retrieval profiles are compiled or translated to search
backends.

It answers one question:

> Given the current canonical Repository Knowledge and Projection v3, exactly
> which intent-conditioned retrieval preferences can AgentsOrch express
> truthfully today, which can only be used as query hints or repository policy,
> and which are genuinely unavailable?

The evidence direction is fixed:

```text
canonical Repository Knowledge
        -> Projection v3
        -> available typed/structural signals
        -> representation-readiness classification
        -> what #188/#189 may truthfully consume
```

This audit does **not** implement intent resolution, profile compilation,
backend translation, ranking changes, benchmark treatments, or a new projection.
Benchmark Ground Truth and benchmark outcomes are not representation evidence and
were not used to classify any signal below.

## Audit result

**Issue assessment: NEEDS_REFINEMENT, not BLOCKED and not STALE.**

The #187 objective and architectural gate remain valid, but current `main`
requires several factual refinements:

| Issue/epic wording or expectation | `main` / authoritative ADR actually provides | Audit consequence |
|---|---|---|
| Broad source/code fallback | `_classify()` falls back to `knowledge_type="code"` | Use `code` as the exact zero-config value; do not invent `source` as a knowledge type. |
| `technical_role=test` appears in the expected taxonomy | `_technical_role()` emits `test` specifically when `knowledge_type == "tests"`; it is not a normal suffix/path role rule | Test support is real and typed, but its extraction mechanism and precedence must be preserved. |
| Epic #183 still mentions a `scope` ContextDimension | ADR 0033 deliberately names it `context_granularity` because `ContextNeedScope` owns governed access coordinates | Audit the ADR name and do not create a second `scope` concept. |
| Repository indexing can be read as the text-only `RepositoryIndexer` | The operational repository runtime composes `DocumentRepositoryIndexer` over the text path and can add PDF/XLSX document sources | Document ingestion must be audited separately from text zero-config support. It is opt-in, not a default capability. |
| Rich semantic families can look close to existing generic metadata | Current defaults type broad code/tests/documentation/configuration and generic technical roles, not `architecture_doc`, `requirement`, `pipeline`, `iac`, `runbook`, etc. | Do not promote broad classifier outputs into a richer semantic ontology. |

There is one documentation-authority hygiene concern outside this audit's scope:
`docs/adr/0033-intent-conditioned-retrieval.md` still renders `Status: Proposed`
while architecture issue #186 is closed. This audit does not change that status
or reinterpret the ADR; it uses the exact target vocabulary #187 is explicitly
required to audit.

## Fidelity vocabulary

The classifications are intentionally about **representation fidelity**, not
about ranking quality or authority:

- `EXACT_TYPED`: a current canonical fact is materialized by Projection v3 in a
  directly consumable typed/structural field.
- `DERIVABLE_STRUCTURAL`: current projected canonical facts can be combined
  deterministically without inventing a new semantic fact.
- `QUERY_HINT_ONLY`: the concept may be useful as bounded request-side semantic
  text, but current projected metadata does not type the concept and repository
  pattern/role policy would not itself prove the requested semantic behavior.
- `REPOSITORY_POLICY_DEPENDENT`: an explicit repository-owned selection or
  classification rule can legitimately create the relevant canonical corpus
  fact, but the platform does not provide that fact zero-config.
- `UNAVAILABLE`: the required representation cannot be truthfully obtained from
  current canonical/indexed evidence and Projection v3 for the stated purpose.

Two important rules follow:

1. an exact classifier output is exact **as the classifier output**; it does not
   prove every domain interpretation someone might attach to its label; and
2. query text matching is not typed metadata and never becomes a canonical fact
   merely because it retrieves a useful result.

## Current canonical and projected signal inventory

Projection v3 materializes the following useful neutral channels from canonical
`KnowledgeDocument` / `KnowledgeEvidence`:

```text
identity/provenance:
  source_type, source_ref, chunk_ref, repository, branch, document_revision,
  path, filename, language, checksums

canonical broad classification:
  knowledge_type, technical_role

symbols:
  symbols, symbol_types, symbol_tokens

lexical/path:
  identifiers_exact, content_identifiers_exact, filename_exact,
  path_text, path_segments, content

behavior:
  route_methods, route_paths, route_mechanisms

relations:
  import_targets, dependency_targets,
  relation_types, relation_targets, relation_tokens

documentation/config/manifest structure:
  documentation_text, structural_tokens
```

`documentation_text` is extracted code-documentation evidence; ordinary
repository documentation remains searchable through canonical `content` plus
its broad classification/path signals. It must not be treated as a typed
architecture/requirement/runbook channel.

`structural_tokens` currently include canonical values for `source_type`,
`knowledge_type`, `language`, `symbol_kind`, section strategy/kind, config keys,
coarse manifest metadata (`ecosystem`, `packaging`, `module_type`,
`package_manager`) and code-documentation kind.

`canonical_payload` stores the complete serialized canonical document so current
records can be reconstructed. It is **not** a license for a backend translator to
parse arbitrary hidden semantics out of that JSON. If a fact must participate
in structural preference and Projection v3 does not expose it through the
neutral projection contract, that is a representation question, not a backend
adapter feature.

### Zero-config indexing baseline

Text indexing defaults currently provide:

- `knowledge_type=tests` for common test directory/file conventions;
- `knowledge_type=documentation` for common docs/readme/changelog and
  Markdown/RST/text patterns;
- `knowledge_type=configuration` for common requirements/config/build filenames
  and JSON/YAML/TOML/XML/properties/INI/CFG, Dockerfile and Makefile;
- otherwise `knowledge_type=code` for included text sources;
- deterministic generic `technical_role` classification, with tests and
  configuration taking precedence over normal suffix/path role rules;
- structural extraction in the operational runtime for Python, JavaScript,
  TypeScript, Java, Groovy, Dart, shell and HTML;
- fail-closed framework evidence for a bounded set of routes/events;
- typed `package.json` and `pom.xml` manifest evidence.

Default text selection does **not** include important formats such as `.tf`,
`.tfvars`, `.graphql` or `.proto`.

PDF/XLSX extraction is a separate repository-document channel and is disabled by
default (`RepositoryDocumentIndexPolicy.enabled=False`). When enabled it emits
`source_type=repository_document`, document section evidence and broad
classification; it does not magically classify a PDF as a requirement,
architecture decision or runbook.

The current AgentsOrchNext repository policy adds only an exclusion for
`docs/validation/**`; it does not add specialized semantic classifications.
There is no repository-local document-indexing policy on this baseline, so
PDF/XLSX are not part of this repository's current indexed zero-config corpus.

## Central representation-readiness matrix

`V1 usable?` uses these values:

- **STRUCTURAL**: safe for an `EXACT_TYPED`/`DERIVABLE_STRUCTURAL` soft
  preference;
- **HINT**: safe only as a bounded semantic query hint;
- **POLICY**: structural use is valid only when the repository policy that
  created the fact is explicit/frozen/provenanced;
- **PLANNER**: valid profile/planning control but not a corpus representation;
- **NO**: do not compile it as supported V1 representation.

| Intent | Preference / Dimension | Canonical source fact | Extraction source | Projection v3 signal | Zero-config | Repository-policy | Fidelity | V1 usable? | Limitations | Evidence/code refs |
|---|---|---|---|---|---|---|---|---|---|---|
| api | controller surface | `technical_role=controller` | ordered technical-role classifier | `technical_role` | Yes | Rules replace/extend taxonomy | `EXACT_TYPED` | STRUCTURAL | Exact classifier output, not proof that every controller is an externally reachable API. | `repository/indexing.py::_technical_role`; `DEFAULT_TECHNICAL_ROLE_RULES`; `projection.py` |
| api | handler surface | `technical_role=handler` | ordered technical-role classifier | `technical_role` | Yes | Rules replace/extend taxonomy | `EXACT_TYPED` | STRUCTURAL | `handler` also covers non-API/event/command handlers; profile must not rename it to API truth. | same as above |
| api | HTTP route | `BehaviorEvidence.routes[]` | fail-closed framework syntax/convention extraction | `route_methods`, `route_paths`, `route_mechanisms` | Partial | Policy does not add framework semantics | `EXACT_TYPED` | STRUCTURAL | Current extractors cover bounded FastAPI, Next Pages API, Express and Spring MVC cases, not arbitrary frameworks. | `repository/framework.py`; `evidence.py::build_knowledge_evidence`; `projection.py::_route_channel_values` |
| api | DTO/model surface | `technical_role=dto/model/entity` | technical-role classifier | `technical_role` | Yes | Custom role rules available | `EXACT_TYPED` | STRUCTURAL | Naming/path classification is canonical metadata, not proof of request/response direction or domain meaning. | `repository/indexing.py`; `docs/repository-indexing.md` |
| api | interface declaration | `SymbolEvidence.kind=interface` where extractor observes it | language structural extractor | `symbol_types`, `symbol_tokens` | Partial by language | Extractor selection only; no new parser semantics | `EXACT_TYPED` | STRUCTURAL | Current projected field cannot distinguish public/exported interface visibility; Python protocol semantics are not a generic typed fact. | `repository/structure.py`; `evidence.py::SymbolEvidence`; `projection.py::_symbol_tokens` |
| api | public interface/protocol | canonical symbol visibility/export information where observed | structural extractor | no dedicated visibility/export channel | No exact projected support | Policy cannot manufacture visibility | `UNAVAILABLE` | NO | Canonical evidence can be richer than Projection v3; see representation gaps. | `evidence.py::SymbolEvidence/StructureEvidence`; `projection.py` |
| api | OpenAPI / Swagger / AsyncAPI document | broad configuration/document content only | normal path/classification/content indexing | content/path/filename; no contract type | No typed support | May classify matching files as a repository-owned contract type | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | JSON/YAML may be indexed, but format semantics are not parsed or typed zero-config. | `repository/indexing.py::DEFAULT_CLASSIFICATION_RULES`; `index_policy.py`; policy tests |
| api | GraphQL schema | none for `.graphql` by default | not in default text include patterns | none unless repository opts in | No | Can include `.graphql` and classify it | `REPOSITORY_POLICY_DEPENDENT` | POLICY | Existing policy tests deliberately demonstrate this opt-in path; there is no GraphQL parser/ontology. | `repository/indexing.py::DEFAULT_INCLUDE_PATTERNS`; `tests/test_repository_index_policy.py` |
| api | protobuf/RPC contract | none for `.proto` by default | not in default text include patterns | none unless repository opts in | No | Can include/classify as text | `REPOSITORY_POLICY_DEPENDENT` | POLICY | No protobuf/RPC structural extractor. | `repository/indexing.py`; `index_policy.py` |
| api | event contract | canonical `events_produced/events_consumed` for bounded Spring Kafka evidence | fail-closed framework extractor | no event channel | Canonical fact exists, projected structural signal does not | Policy does not fix projection | `UNAVAILABLE` | HINT only; NO structural | Demonstrated representation gap for event-aware API preference. | `repository/framework.py`; `evidence.py::BehaviorEvidence`; `projection.py` |
| architecture | generic documentation | `knowledge_type=documentation` | classification rules | `knowledge_type`, structural token | Yes | Can specialize classification | `EXACT_TYPED` | STRUCTURAL | Does not mean architecture, ADR, current or authoritative documentation. | `repository/indexing.py::_classify`; `projection.py::_structural_tokens` |
| architecture | architecture/design document | broad documentation/content/path facts | classification + content | content/path/documentation broad metadata | No typed semantic | Can explicitly classify repository conventions | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | Directory/name terms are query hints unless the repository owns an explicit classification policy. | `index_policy.py`; policy tests |
| architecture | ADR-like artifact | broad documentation/content/path facts | classification + content | content/path/documentation broad metadata | No typed ADR fact | Can explicitly classify repository conventions | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | Filename such as `ADR` is observable path text but does not grant authority/currentness. | `projection.py`; `docs/document-authority.md` |
| architecture | module/package neighborhood | canonical path, imports, relations; canonical module/package/namespace may also exist | structural extraction | `path_segments`, `import_targets`, relation fields | Yes, partial by language | Policy not required for projected path/import signals | `DERIVABLE_STRUCTURAL` | STRUCTURAL | Safe for structural neighborhood, not an exact universal module-boundary ontology; canonical module/package names are not dedicated projected fields. | `repository/structure.py`; `evidence.py::StructureEvidence`; `projection.py` |
| architecture | manifest/dependencies | typed `ManifestEvidence` + dependency declarations | `package.json` / `pom.xml` manifest extractors | dependency targets + manifest structural tokens | Yes for supported manifests | Normal selection/classification may be customized | `EXACT_TYPED` | STRUCTURAL | Only supported manifest ecosystems and projected coarse fields are structural. | `repository/manifest.py`; `projection.py::_dependency_targets/_structural_tokens` |
| architecture | package/build entrypoint | canonical `ManifestEntryPointEvidence` | manifest extractor | no dedicated entrypoint field/token | Canonical fact exists, projected structural signal does not | Policy does not fix projection | `UNAVAILABLE` | HINT only; NO structural | Demonstrated representation gap; raw manifest content remains searchable. | `repository/manifest.py::ManifestEntryPointEvidence`; `projection.py` |
| architecture | subsystem interface | symbol kind + imports/relations | structural extraction | symbol/relations channels | Partial by language | Policy can classify repository-specific surfaces | `DERIVABLE_STRUCTURAL` | STRUCTURAL | Can prefer interface-shaped evidence but cannot prove subsystem/public boundary generically. | `repository/structure.py`; `projection.py` |
| architecture | integration contract | route/interface/config/document facts | multiple canonical extractors | route/symbol/content/path channels | Partial | Explicit repository contract classification can strengthen it | `DERIVABLE_STRUCTURAL` | STRUCTURAL or POLICY | There is no generic `integration_contract` canonical type. | `evidence.py`; `projection.py`; `index_policy.py` |
| architecture | runtime topology / C4 | document/config content only | generic indexing | content/path metadata | No typed support | Repository may classify known artifacts | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | No topology/C4 semantic extractor exists. | `repository/indexing.py`; `index_policy.py` |
| implementation | source code | `knowledge_type=code` | default fallback classification | `knowledge_type` | Yes for included text formats | Include/classification rules can change it | `EXACT_TYPED` | STRUCTURAL | Only files admitted to the corpus; `code` is broad implementation evidence. | `repository/indexing.py::_classify`; `projection.py` |
| implementation | function/class/etc. | canonical symbols/kinds | structural extractors | `symbols`, `symbol_types`, `symbol_tokens` | Yes for supported languages | Extractor selection may restrict coverage | `EXACT_TYPED` | STRUCTURAL | Coverage varies by language/extractor; unsupported text falls back to line chunks. | `repository/structure.py`; `projection.py` |
| implementation | service/repository/adapter/client/etc. | canonical `technical_role` | role classifier | `technical_role` | Yes | Custom role rules supported | `EXACT_TYPED` | STRUCTURAL | Exact as classifier output; not proof of runtime responsibility or authority. | `repository/indexing.py`; `docs/repository-indexing.md` |
| implementation | direct imports/dependencies | canonical structure/relation/manifest facts | structural/import/manifest extraction | `import_targets`, `dependency_targets`, relation channels | Yes for supported evidence | Policy not required | `EXACT_TYPED` | STRUCTURAL | Dependency target is an observed declaration/reference, not proof of runtime reachability. | `evidence.py::RelationEvidence`; `manifest.py`; `projection.py::_canonical_relations` |
| implementation | calls/references | canonical call/reference evidence | language relation extractors | relation channels | Partial by language/evidence | Policy does not create call semantics | `EXACT_TYPED` | STRUCTURAL | Only directly observed supported syntax; no dynamic/runtime inference. | `repository/calls.py`; `repository/references.py`; `projection.py::_canonical_relations` |
| implementation | implemented interface/protocol | declarations/references may exist | structural/relation extraction | symbol + relation channels | Partial | Policy cannot prove implementation semantics | `QUERY_HINT_ONLY` | HINT | Current neutral projection has no universal `implements` relation contract; do not infer one from proximity alone. | `repository/structure.py`; `evidence.py`; `projection.py` |
| implementation | nearby tests | test classification + path/relation facts | classifier + relation extraction | `knowledge_type`, `technical_role`, path/relation fields | Yes | Policy can refine project-specific test layout | `DERIVABLE_STRUCTURAL` | STRUCTURAL | Neighborhood does not prove test adequacy or requirement satisfaction. | `repository/indexing.py`; `projection.py`; ADR 0033 |
| qa | generic test evidence | `knowledge_type=tests`, `technical_role=test` | test classification then special role precedence | both fields + structural tokens | Yes | Rules can replace test patterns | `EXACT_TYPED` | STRUCTURAL | Does not identify unit/integration/contract/e2e subtype. | `repository/indexing.py::_classify/_technical_role`; `projection.py` |
| qa | `qa_kind=unit` | no default canonical subtype | content/path terms only zero-config | content/path fields | No typed subtype | Repository can explicitly classify an owned unit-test convention | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | `test` or `*.spec.*` alone does not prove unit scope. | ADR 0033; `index_policy.py` |
| qa | `qa_kind=integration` | no default canonical subtype | content/path terms only zero-config | content/path fields | No typed subtype | Repository can explicitly classify an owned integration-test convention | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | Same limitation. | ADR 0033; `index_policy.py` |
| qa | `qa_kind=contract` | no default canonical subtype | content/path + possible API evidence | content/path/routes/symbols | No typed subtype | Repository can classify its own contract-test convention | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | Route/interface evidence beside a test does not turn it into a typed contract test. | `index_policy.py`; ADR 0033 |
| qa | `qa_kind=e2e/regression/acceptance` | no default canonical subtype | content/path terms only zero-config | content/path fields | No typed subtype | Repository can explicitly classify owned subtype conventions | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | No default QA-kind ontology. | ADR 0033; `index_policy.py` |
| qa | fixture | `technical_role=fixture` when role classifier reaches the rule | role classifier | `technical_role` | Partial | Custom role rules available | `EXACT_TYPED` | STRUCTURAL | Common fixtures under a path already classified as `tests` become `technical_role=test` because test precedence wins. | `repository/indexing.py::_technical_role` |
| qa | mock/stub/fake/test utility | no generic typed role | identifiers/content/path | lexical/path fields | No | Repository may define owned role rules/conventions | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | Do not infer from arbitrary library imports. | `index_policy.py`; role policy tests |
| qa | code-under-test neighborhood | explicit imports/calls/references from test evidence | relation extraction | relation channels + test classification | Partial by language | Policy can refine test identification, not relation truth | `DERIVABLE_STRUCTURAL` | STRUCTURAL | This is a relation neighborhood, not a canonical `code_under_test` semantic edge. | `evidence.py::RelationEvidence`; `projection.py` |
| functional | requirement / acceptance criterion | broad docs/content only | generic indexing | content/path/documentation broad fields | No typed support | Repository may classify owned requirement artifacts | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | `requirements*.txt` is a configuration convention for dependency/config files; it must not be reinterpreted as a business requirement. | `repository/indexing.py::DEFAULT_CLASSIFICATION_RULES`; `index_policy.py` |
| functional | business/domain rule | content and code structure | generic indexing | content/symbol/path fields | No typed support | Path/role policy does not itself prove arbitrary rule semantics | `QUERY_HINT_ONLY` | HINT | No business-rule semantic extractor. | `evidence.py`; ADR 0033 |
| functional | domain model/entity | `technical_role=model/entity/dto` | role classifier | `technical_role` | Yes | Custom role rules available | `EXACT_TYPED` | STRUCTURAL | Model/entity role is useful supporting structure but does not prove a business-domain concept. | `repository/indexing.py` |
| functional | functional flow | code relations + docs content | relation/docs indexing | relation/content fields | Partial | Policy can classify known flow docs | `DERIVABLE_STRUCTURAL` | STRUCTURAL or POLICY | Relations express technical structure; business-flow semantics remain untyped. | `evidence.py::RelationEvidence`; `projection.py` |
| functional | feature/config behavior | `knowledge_type=configuration`; config-key section facts when extracted | config classification and JSON/YAML section extraction | knowledge type + `config_key:*` structural tokens | Yes, broad | Policy can specialize | `DERIVABLE_STRUCTURAL` | STRUCTURAL | Config key existence does not prove feature-flag semantics or expected business behavior. | `evidence.py::_section_evidence/build_knowledge_evidence`; `projection.py::_structural_tokens` |
| functional | PDF/XLSX requirement source | document unit/section when document indexing is enabled | opt-in document policy + extractor | `source_type=repository_document`, content, section tokens | No; document channel disabled by default | Explicit document policy enables ingestion; classification may then specialize it | `REPOSITORY_POLICY_DEPENDENT` | POLICY | Enabling extraction only yields broad document evidence; requirement meaning still needs repository-owned classification/hints. | `document_policy.py`; `document_indexing.py`; `document_extractors.py` |
| devops | generic configuration | `knowledge_type=configuration` | default classification | `knowledge_type`, structural token | Yes | Classification rules can specialize | `EXACT_TYPED` | STRUCTURAL | Configuration is much broader than DevOps. | `repository/indexing.py`; `projection.py` |
| devops | Dockerfile / Makefile build surface | exact filename/path + configuration classification | default include/classification | `filename_exact`, path fields, `knowledge_type` | Yes | Policy can specialize | `DERIVABLE_STRUCTURAL` | STRUCTURAL | Safe to prefer those concrete artifacts for build intent; not a generic typed `ops_kind=build` fact. | `repository/indexing.py`; `projection.py` |
| devops | CI workflow | exact path/content/config facts | default YAML/config indexing | path/content/config fields | Partial | Repository may explicitly classify CI paths | `DERIVABLE_STRUCTURAL` | STRUCTURAL or POLICY | `.github/workflows/*.yml` is configuration first; it does not receive `technical_role=workflow` because configuration precedence wins. Generic CI remains untyped. | `repository/indexing.py::_technical_role`; `projection.py` |
| devops | Compose / deployment manifest | exact path/content/config facts | default YAML/config indexing | path/content/config fields | Partial | Repository may classify known conventions | `DERIVABLE_STRUCTURAL` | STRUCTURAL or POLICY | No Compose/Kubernetes semantic parser or topology fact. | `repository/indexing.py`; `projection.py` |
| devops | Kubernetes / Helm | configuration/content/path | generic YAML/text indexing | content/path/config fields | No typed platform semantic | Repository may classify its conventions | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | Vendor/framework names do not become canonical intent identifiers. | ADR 0033; `index_policy.py` |
| devops | Terraform / `.tf` IaC | none by default because format is not admitted | requires include policy | none zero-config | No | Must include `.tf`/`.tfvars`; may classify as IaC | `REPOSITORY_POLICY_DEPENDENT` | POLICY | Query hints cannot recover a file that was never indexed. No Terraform parser exists. | `repository/indexing.py::DEFAULT_INCLUDE_PATTERNS`; `index_policy.py` |
| devops | package/build script | canonical `ManifestScriptEvidence` for supported manifests | manifest extractor | no dedicated script field; raw content remains | Canonical fact exists but not typed in projection | Policy does not fix projection | `QUERY_HINT_ONLY` | HINT | A latent projection omission, but not required to claim current V1 structural support. | `repository/manifest.py`; `projection.py` |
| devops | observability / alert / SLO | content/config/document facts | generic indexing | content/path/config fields | No typed support | Repository may classify owned operational artifacts | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | No observability/SLO semantic extractor. | `index_policy.py`; ADR 0033 |
| devops | runbook / rollback | documentation/content/path facts | generic indexing | content/path/documentation broad fields | No typed support | Repository may classify owned artifacts | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | A documentation file is not automatically a runbook or rollback plan. | `repository/indexing.py`; `index_policy.py` |
| security | dependency surface | canonical manifest/import/dependency facts | manifest + structural extraction | dependency/import/relation channels | Yes for supported evidence | Policy not required | `EXACT_TYPED` | STRUCTURAL | Dependency presence is not a vulnerability, risk score or supply-chain verdict. | `repository/manifest.py`; `projection.py` |
| security | `security_concern=dependency` | same dependency evidence | manifest + structural extraction | dependency targets/relations | Yes | Policy not required | `EXACT_TYPED` | STRUCTURAL | Safe candidate preference only; no vulnerability semantics. | same |
| security | `security_concern=input_validation` | possible `technical_role=validator` plus content/symbol evidence | role classifier + source indexing | `technical_role`, symbols/content | Partial | Repository can define stronger owned roles | `DERIVABLE_STRUCTURAL` | STRUCTURAL + HINT | `validator` is not equivalent to security input validation; it is a supporting surface, not proof. | `repository/indexing.py`; ADR 0033 |
| security | `security_concern=authn/authz` | content/symbol/config facts only | generic indexing | content/path/symbol/config fields | No typed concern | Repository policy may identify owned auth components but cannot prove runtime auth behavior | `QUERY_HINT_ONLY` | HINT | No canonical authn/authz behavioral ontology. | `index_policy.py`; ADR 0033 |
| security | `security_concern=crypto` | content/dependency/config facts only | generic indexing | content/dependency/config fields | No typed concern | Pattern/role policy does not prove crypto behavior or safety | `QUERY_HINT_ONLY` | HINT | Library/dependency names are evidence, not proof of cryptographic behavior or safety. | `projection.py`; ADR 0033 |
| security | `security_concern=supply_chain` | manifest/dependency facts | manifest extractor | dependency + manifest structural channels | Partial structural evidence | Repository may classify SBOM/provenance artifacts if indexed | `DERIVABLE_STRUCTURAL` | STRUCTURAL + HINT | No signature, provenance-attestation, CVE or policy verdict is produced by Repository Knowledge. | `repository/manifest.py`; `projection.py` |
| security | vulnerability / secret / credential evidence | no such canonical evidence boundary in this repository-knowledge path | none | none | No | Indexing policy must not invent it | `UNAVAILABLE` | NO | ADR 0033 explicitly does not turn security intent into a secret scanner/vulnerability engine. | ADR 0033 |
| all | `context_granularity=symbol` | symbol/chunk identity | structural chunking | symbols, symbol types, chunk/path fields | Yes on structurally supported languages | Extractor selection affects coverage | `EXACT_TYPED` | PLANNER + STRUCTURAL | Unsupported languages may have line chunks rather than symbol chunks. | `repository/structure.py`; `repository/indexing.py` |
| all | `context_granularity=file` | canonical path/source identity | indexer | path/source fields | Yes | No special policy required | `EXACT_TYPED` | PLANNER + STRUCTURAL | Projection records are chunk-level, so file composition is a planning/grouping concern. | `KnowledgeDocument`; `projection.py` |
| all | `context_granularity=module` | path/import/relation structure; richer canonical module/package may exist | structural extraction | path/import/relation fields | Partial | Repository policy may help project-specific boundaries | `DERIVABLE_STRUCTURAL` | PLANNER + STRUCTURAL | No universal projected module-boundary field; do not infer organization boundaries from a folder name alone. | `repository/structure.py`; `projection.py` |
| all | `context_granularity=repository` | canonical repository identity | indexer | `repository` | Yes | Governed scope remains separate | `EXACT_TYPED` | PLANNER + STRUCTURAL | Preference never widens `ContextNeedScope`. | ADR 0033; `projection.py` |
| all | `context_granularity=multi_repository/system` | not a per-record semantic classification | orchestration/governed scope outside one record | repository identity only | No direct corpus semantic | Repository policy cannot grant cross-repo access | `UNAVAILABLE` | PLANNER | Valid planning/composition dimension only; backend metadata must not invent system membership or widen access. | ADR 0033; context contracts |
| all | `depth=overview/focused/neighborhood/exhaustive_bounded` | not a repository fact | profile/planning policy | none | N/A | N/A | `UNAVAILABLE` | PLANNER | This is deliberately a bounded planning control, not document metadata and not authority/ranking truth. | ADR 0033 |
| all | `evidence_kind=source_code` | `knowledge_type=code` | default classification | `knowledge_type` | Yes | Policy can alter classification | `EXACT_TYPED` | STRUCTURAL | Broad code only. | `repository/indexing.py`; `projection.py` |
| all | `evidence_kind=test` | `knowledge_type=tests`, role test | default classification | knowledge/role fields | Yes | Policy can alter test rules | `EXACT_TYPED` | STRUCTURAL | No QA subtype. | same |
| all | `evidence_kind=config` | `knowledge_type=configuration` | default classification | knowledge/structural fields | Yes | Policy can specialize | `EXACT_TYPED` | STRUCTURAL | Broad config. | same |
| all | `evidence_kind=api_contract` | no generic canonical type | generic content/routes/interfaces | no contract field | No | Explicit repository classification can provide a canonical local type | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | Supported routes/interfaces may be structural supporting evidence without becoming `api_contract`. | ADR 0033; `index_policy.py` |
| all | `evidence_kind=architecture_doc` | broad documentation only | generic indexing | documentation/path/content fields | No | Explicit repository classification can type owned architecture docs | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | Authority/currentness remains Resolver/governance, not indexing. | ADR 0033; `docs/document-authority.md` |
| all | `evidence_kind=requirement` | broad docs/content only | generic indexing | documentation/path/content fields | No | Explicit repository classification can type owned requirement artifacts | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | No requirement/acceptance semantic parser. | `index_policy.py` |
| all | `evidence_kind=pipeline` | config/path/content only | generic indexing | config/path/content fields | No | Explicit repository classification can type owned pipeline files | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | `workflow` and `configuration` labels must not be silently promoted to pipeline truth. | `repository/indexing.py`; `index_policy.py` |
| all | `evidence_kind=iac` | no generic IaC type; Terraform excluded by default | generic selection/classification | none for excluded formats | No | Include + explicit classification required for missing formats | `REPOSITORY_POLICY_DEPENDENT` | POLICY | YAML infra may already be indexed as config but is not typed IaC. | `repository/indexing.py`; `index_policy.py` |
| all | `evidence_kind=schema` | no generic schema semantic type | generic config/code indexing | config/symbol/content fields | No | Explicit repository classification can type owned schemas | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | DTO/interface/schema-looking content is supporting evidence, not a canonical schema fact. | `index_policy.py`; `projection.py` |
| all | `evidence_kind=runbook` | broad documentation only | generic indexing | documentation/path/content fields | No | Explicit repository classification can type owned runbooks | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | Documentation is not automatically operationally authoritative/current. | `index_policy.py`; ADR 0033 |

## V1-safe structural preferences

The following families can enter #188 as structural/metadata preferences without
inventing semantics, subject to the limitations in the matrix:

1. exact broad `knowledge_type` values actually emitted by the indexer;
2. exact canonical `technical_role` values actually emitted by the indexer;
3. symbol kinds/tokens for languages whose structural extractor observed them;
4. supported route methods/paths/mechanisms;
5. canonical imports, manifest dependencies and projected relation pairs;
6. exact repository/path/filename/language facts;
7. exact config-key section tokens where canonical section extraction observed
   the key;
8. coarse projected manifest facts and dependency targets;
9. deterministic combinations of the above, such as a test record plus its
   explicit relation neighborhood, or a concrete Dockerfile/Makefile filename
   plus broad configuration classification.

A catalog may map an intent to those facts, but the mapping must preserve the
original fact name/meaning. For example:

```text
security/dependency
  -> prefer records with proven dependency_targets

implementation
  -> prefer code + concrete symbol/role/relation evidence

qa
  -> prefer knowledge_type=tests / technical_role=test
```

It must not do this:

```text
technical_role=handler
  -> canonical fact: api_contract        # false

knowledge_type=documentation
  -> canonical fact: architecture_doc    # false

technical_role=validator
  -> canonical fact: secure_input_validation  # false
```

## Query-hint-only semantics

Bounded query hints are the truthful V1 route for concepts whose words are
semantically useful but lack typed metadata. Important examples include:

- QA subtype terms such as `unit test`, `integration test`, `regression test`,
  `acceptance test` when no explicit repository classification is present;
- `architecture decision`, `ADR`, `design`, `runtime topology` when no explicit
  repository classification is present;
- `OpenAPI`, `Swagger`, `AsyncAPI`, `GraphQL`, `RPC` when the underlying file is
  already in the corpus and no explicit repository classification is present;
- `requirement`, `acceptance criteria`, `business rule`, `feature flag`;
- `deployment pipeline`, `observability`, `alert`, `SLO`, `rollback`;
- `authentication`, `authorization`, `cryptography`.

A profile-derived hint remains an ungrounded semantic `QuerySignal` unless an
existing governed/observed source grounds it. Retrieval success does not upgrade
the hint into a typed canonical fact.

## Repository-policy-dependent semantics

Repository policy is a legitimate source of **repository-owned canonical
classification**, but it is not a zero-config platform ontology.

Examples include:

- adding `.graphql`, `.proto`, `.tf` or another missing text pattern to the
  corpus;
- classifying `api/**` or `openapi/**` as a repository-specific contract type;
- classifying owned architecture/ADR, QA subtype, requirement, pipeline, IaC,
  schema or runbook locations;
- adding repository-specific technical roles for owned naming conventions;
- enabling PDF/XLSX document ingestion through the separate document policy.

For #188/#192, a policy-dependent structural preference is valid only when the
indexing policy/configuration and indexing fingerprint used by the corpus are
explicitly fixed and auditable. A catalog must not advertise that preference as
generic support on a repository where the policy is absent.

## Unavailable semantics

The current Repository Knowledge + Projection v3 contract does not provide a
truthful typed representation for:

- QA subtype as a generic zero-config canonical fact;
- a universal `code_under_test` semantic edge;
- requirement satisfaction or acceptance satisfaction;
- authority/currentness/trust of architecture, requirement or runbook content;
- vulnerability/CVE verdicts, secret findings, credential validity or crypto
  safety;
- system membership or cross-repository access as a per-document fact;
- `depth` as document metadata;
- public/export visibility as a projected structural preference;
- event-contract evidence as a projected structural preference;
- manifest entrypoints as a projected structural preference.

Some of those concepts remain usable as query hints, repository-policy facts or
planner controls. That does not change their zero-config representation status.

## Demonstrated representation gaps

A representation gap is recorded only when the canonical evidence already
exists, Projection v3 does not expose it through a neutral structural channel,
and a legitimate #183 V1 preference can materially need it.

### Gap 1 — canonical event evidence is not projected

`BehaviorEvidence` can contain `events_produced` / `events_consumed`, currently
including bounded fail-closed Spring Kafka observations. Projection v3 exposes
route channels but no event channel.

Impact: an API/event-contract treatment cannot truthfully apply a structural
preference to the already-canonical event fact. It may use query hints, but a
backend must not parse `canonical_payload` to create its own event metadata.

### Gap 2 — canonical manifest entrypoints are not projected

`ManifestEvidence` can contain typed `ManifestEntryPointEvidence`, while
Projection v3 exposes dependencies and coarse manifest structural tokens but not
entrypoints.

Impact: an architecture treatment specifically requiring package/build
entrypoint evidence cannot express that requirement as a current structural
preference. Raw manifest content may still participate in lexical/dense
retrieval.

### Gap 3 — canonical symbol visibility/export facts are not projected

`SymbolEvidence.visibility` and `StructureEvidence.exports` can contain observed
public/export structure for supported languages. Projection v3 exposes symbol
name/kind tokens but not visibility/export channels.

Impact: API/architecture profiles may safely prefer `interface` declarations,
but they cannot structurally distinguish a proven public/exported interface from
an internal/module-only interface through the current neutral projection.

### Non-gating canonical omissions

Other canonical values are richer than the current projection — for example
manifest scripts/modules/plugins/runtime constraints, rich symbol signatures and
parameters, and exact canonical module/package/namespace fields. This audit does
not promote every omission to a V1 gap. They should remain outside structural
profiles until a concrete scenario demonstrates that their absence materially
blocks the intended treatment.

## Projection v3 decision

**KEEP Projection v3 for the #183 V1 representation gate.**

The safe V1 subset is large enough to compile useful structural preferences and
query hints without changing the projection. The demonstrated gaps above narrow
which specialized profile/scenario can truthfully claim structural support; they
do not justify changing Projection inside #187.

Any projection evolution must be a separate issue that starts from canonical
evidence and defines the backend-neutral representation contract, persistence /
fingerprint consequences and regression proof. It must not start from one
backend's field/DSL needs.

## Valid #192 scenarios with the current representation

A G1 scenario is representation-valid when all PRIMARY structural semantics are
actually available under the frozen corpus/indexing policy. Examples:

- **QA generic-test concentration:** PRIMARY generic test evidence using
  `knowledge_type=tests` / `technical_role=test`, with bounded QA-kind text hints
  if needed and implementation evidence as support.
- **Implementation neighborhood:** PRIMARY code/symbol/technical-role evidence
  plus explicit import/call/reference/dependency relations; nearby tests may be
  supporting structural evidence.
- **API route concentration:** PRIMARY route/controller/interface-shaped evidence
  on a corpus/language/framework where the canonical route/symbol extractors
  actually produce those facts.
- **Architecture manifest/dependency concentration:** PRIMARY documentation,
  supported manifest/dependency and module-neighborhood evidence without
  claiming a typed `architecture_doc` or projected entrypoint.
- **Security dependency concentration:** PRIMARY dependency/manifest evidence,
  with security concepts as bounded hints; no vulnerability semantics claimed.
- **DevOps concrete build artifacts:** exact Dockerfile/Makefile/path/config facts
  plus bounded build terms, without claiming a generic typed pipeline/IaC
  ontology.
- **Repository-policy scenario:** a specialized contract/architecture/pipeline
  classification only when the scenario freezes and proves the repository policy
  and indexing fingerprint that created it.

## Invalid or unsupported #192 scenarios

The following treatments would not be representation-valid today if they claim
structural support:

- PRIMARY `unit`, `integration`, `contract`, `e2e`, `regression` or `acceptance`
  test metadata as though QA subtype were a default typed fact, unless an
  explicit frozen repository policy created that local canonical classification;
- PRIMARY `architecture_doc`, `requirement`, `pipeline`, `iac`, `schema` or
  `runbook` without the explicit repository policy that creates the fact;
- Terraform/IaC retrieval that assumes `.tf` was indexed zero-config;
- OpenAPI/GraphQL/protobuf as a generic typed API contract without repository
  policy/canonical extractor support;
- event-contract structural preference using unprojected event evidence;
- architecture entrypoint structural preference using unprojected manifest
  entrypoint evidence;
- public-interface structural preference using unprojected visibility/export
  evidence;
- authn/authz/crypto/vulnerability/secret verdicts as typed security metadata;
- any treatment that parses `canonical_payload` inside a backend to manufacture
  an otherwise missing neutral projection field;
- any treatment that uses Ground Truth to decide which semantic metadata the
  runtime supposedly supports.

## Gate for #188

#188 may consume this audit as follows:

```text
EXACT_TYPED / DERIVABLE_STRUCTURAL
    -> eligible structural preference

QUERY_HINT_ONLY
    -> eligible only as bounded query hint

REPOSITORY_POLICY_DEPENDENT
    -> eligible only with explicit dependency/provenance and a matching
       repository indexing policy/fingerprint

UNAVAILABLE
    -> must not enter the profile as if structurally supported
```

Additional compiler requirements implied by this audit:

1. structural preference and query hint remain different neutral concepts;
2. the compiler must not rename broad facts into richer ontology labels;
3. policy-dependent support must remain visibly policy-dependent;
4. profile support must be able to fail or mark a scenario unsupported when a
   required PRIMARY representation is absent;
5. no backend translator may recover missing semantics by inspecting raw
   `canonical_payload`;
6. the profile catalog remains backend-neutral and contains no Solr/OpenSearch/
   Qdrant field names or query DSL.

## Follow-up recommendations

1. Track the three demonstrated projection gaps in a **separate representation
   issue**, with one backend-neutral decision about whether each fact merits a
   projected channel. Do not modify Projection v3 inside #187.
2. Keep #188's first catalog conservative: prefer generic test/code/role/symbol/
   route/relation/dependency/path facts first; use richer concepts as bounded
   hints or explicit policy dependencies.
3. Require #189/#190/#191 translators to report unsupported neutral preferences
   rather than synthesizing backend-native metadata.
4. Treat PDF/XLSX as repository-policy support, not generic zero-config support.
5. Resolve the ADR 0033 status hygiene separately if `Proposed` no longer
   reflects #186's completed architecture decision.
6. Before #192, validate each proposed scenario against this matrix and reject
   scenarios whose PRIMARY treatment depends on an unavailable representation.

## Evidence map

Primary implementation evidence inspected for this audit:

- `docs/adr/0033-intent-conditioned-retrieval.md`
- `docs/document-authority.md`
- `docs/repository-indexing.md`
- `.agentsorch/indexing.yaml`
- `src/agentsorch/knowledge/repository/indexing.py`
- `src/agentsorch/knowledge/repository/index_policy.py`
- `src/agentsorch/knowledge/repository/index_operations.py`
- `src/agentsorch/knowledge/repository/structure.py`
- `src/agentsorch/knowledge/repository/evidence.py`
- `src/agentsorch/knowledge/repository/framework.py`
- `src/agentsorch/knowledge/repository/manifest.py`
- `src/agentsorch/knowledge/repository/document_policy.py`
- `src/agentsorch/knowledge/repository/document_indexing.py`
- `src/agentsorch/knowledge/repository/document_extractors.py`
- `src/agentsorch/knowledge/projection.py`
- `tests/test_repository_index_policy.py`
- `tests/test_solr_projection_channels.py`

The benchmark 006 family was not used to infer representation support. It can
serve later as an observable corpus/example only after a capability has been
established independently by the contracts and implementation above.
