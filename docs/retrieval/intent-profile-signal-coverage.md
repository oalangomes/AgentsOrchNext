# Intent-profile signal coverage against Repository Knowledge and Projection v3

Issue: #187  
Epic: #183  
Architecture baseline: ADR 0033 / #186  
Audit baseline: `main@9ebb90ee3ca3c11d3da615a17dcaae389c2dd50c`

## Purpose

This is the representation-readiness audit required before intent-conditioned
retrieval profiles are compiled or translated to search backends.

It answers:

> Given the current canonical Repository Knowledge and Projection v3, exactly
> which intent-conditioned retrieval preferences can AgentsOrch express
> truthfully today, which can only be used as query hints or repository policy,
> and which are genuinely unavailable?

The evidence direction is fixed:

```text
canonical Repository Knowledge
        -> Projection v3
        -> available typed/structural signals
        -> #187 representation-readiness audit
        -> what #188/#189 may truthfully consume
```

This audit does not implement intent resolution, profile compilation, backend
translation, ranking, benchmark treatment, indexing changes or a new projection.
Benchmark Ground Truth and benchmark outcomes are not representation evidence.

## Issue assessment

**NEEDS_REFINEMENT, not BLOCKED and not STALE.**

The objective and architecture remain valid, but current `main` is more specific
than the issue text in several places:

| Issue / earlier wording | `main` actually provides | Audit consequence |
|---|---|---|
| broad source/code fallback | `_classify()` falls back to `knowledge_type="code"` | use `code`; do not invent `source` as a knowledge type |
| `technical_role=test` looks like an ordinary role rule | `_technical_role()` emits `test` specially when `knowledge_type == "tests"` | test support is real, but preserve its extraction/precedence semantics |
| epic text mentions a `scope` dimension | ADR 0033 deliberately uses `context_granularity`; `ContextNeedScope` owns governed access | do not create a second `scope` concept |
| repository indexing can be read as text-only | operational indexing composes `DocumentRepositoryIndexer` and can opt into PDF/XLSX | document ingestion is repository-policy support, not zero-config support |
| broad metadata looks close to rich intent vocabulary | defaults type broad code/tests/documentation/configuration and generic roles | do not promote broad facts into `architecture_doc`, `requirement`, `pipeline`, `iac`, `runbook`, etc. |

ADR 0033 currently still renders `Status: Proposed` while #186 is closed. That is
an authority-hygiene concern outside #187; this audit does not alter ADR status.

## Fidelity vocabulary

The required fidelity classes are about representation, not ranking quality,
authority or satisfaction:

- `EXACT_TYPED`: a canonical fact is directly exposed through Projection v3.
- `DERIVABLE_STRUCTURAL`: projected canonical facts may be combined
  deterministically without claiming a richer semantic fact than they prove.
- `QUERY_HINT_ONLY`: the semantic concept is useful request-side text, but is not
  typed by current canonical/projected metadata.
- `REPOSITORY_POLICY_DEPENDENT`: repository-owned policy can legitimately create
  the relevant canonical classification/admission, but support is not generic.
- `UNAVAILABLE`: the stated representation cannot truthfully be produced today.

Two rules govern the table:

1. an exact classifier output is exact **as that classifier output**, not as every
   domain interpretation attached to its name; and
2. a profile may prefer a proven supporting surface without claiming that the
   richer intent/dimension itself became a canonical fact.

## Current signal inventory

Projection v3 exposes neutral channels including:

```text
identity/provenance:
  source_type, source_ref, chunk_ref, repository, branch, document_revision,
  path, filename, language, checksums

broad classification:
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

`documentation_text` is typed code-documentation evidence. Ordinary repository
documentation is still searchable through `content` plus broad path/classification
signals; neither channel types a document as architecture, requirement or runbook.

`structural_tokens` include canonical values for source/knowledge type, language,
symbol kind, section strategy/kind, config keys, coarse manifest metadata and
code-documentation kind.

`canonical_payload` exists so a current projected record can reconstruct the
canonical `KnowledgeDocument`. It is not a translator extension point. A backend
must not parse hidden fields from that JSON to manufacture neutral preference
metadata that Projection v3 does not expose.

### Zero-config indexing baseline

Current text indexing provides:

- `knowledge_type=tests` for common test conventions;
- `knowledge_type=documentation` for common docs/readme/changelog and text docs;
- `knowledge_type=configuration` for common config/build filenames and formats;
- otherwise `knowledge_type=code` for admitted text sources;
- deterministic generic `technical_role` classification;
- structural extraction in the operational runtime for Python, JavaScript,
  TypeScript, Java, Groovy, Dart, shell and HTML;
- bounded fail-closed route/event extraction where explicitly implemented;
- typed `package.json` and `pom.xml` manifest evidence.

Default text selection does not admit important formats such as `.tf`, `.tfvars`,
`.graphql` or `.proto`.

PDF/XLSX extraction is a separate repository-document channel and is disabled by
default (`RepositoryDocumentIndexPolicy.enabled=False`). Enabling it creates
broad document/section evidence; it does not type the document as requirement,
architecture decision or runbook.

The current repository `.agentsorch/indexing.yaml` only excludes
`docs/validation/**`; it adds no specialized semantic classification.

## Representation-readiness matrix

`V1 usable?` means:

- `STRUCTURAL`: safe soft preference over the stated projected fact;
- `HINT`: bounded query hint only for the richer semantic concept;
- `POLICY`: structural use only when matching repository policy/fingerprint is
  explicit and frozen;
- `PLANNER`: valid profile/planning control, not a corpus fact;
- `NO`: unsupported as a truthful V1 representation.

| Intent | Preference / Dimension | Canonical source fact | Extraction source | Projection v3 signal | Zero-config | Repository-policy | Fidelity | V1 usable? | Limitations | Evidence/code refs |
|---|---|---|---|---|---|---|---|---|---|---|
| api | controller surface | `technical_role=controller` | role classifier | `technical_role` | yes | custom role rules | `EXACT_TYPED` | STRUCTURAL | controller role does not prove externally reachable API | `repository/indexing.py`; `projection.py` |
| api | handler surface | `technical_role=handler` | role classifier | `technical_role` | yes | custom role rules | `EXACT_TYPED` | STRUCTURAL | includes event/command/non-API handlers | same |
| api | HTTP route | `BehaviorEvidence.routes[]` | bounded framework extraction | route fields | partial by supported framework | policy does not add framework semantics | `EXACT_TYPED` | STRUCTURAL | only explicitly supported route mechanisms | `repository/framework.py`; `projection.py` |
| api | DTO/model/entity surface | corresponding `technical_role` | role classifier | `technical_role` | yes | custom role rules | `EXACT_TYPED` | STRUCTURAL | no request/response direction or domain meaning | `repository/indexing.py` |
| api | interface declaration | `SymbolEvidence.kind=interface` where observed | structural extractor | `symbol_types`, `symbol_tokens` | partial by language | extractor selection only | `EXACT_TYPED` | STRUCTURAL | no generic Python protocol/public-interface fact | `repository/structure.py`; `projection.py` |
| api | public/exported interface | canonical visibility/export may exist | structural extractor | no visibility/export channel | no | policy cannot manufacture visibility | `UNAVAILABLE` | NO | demonstrated Projection v3 gap | `repository/evidence.py`; `projection.py` |
| api | OpenAPI/Swagger/AsyncAPI | broad config/document content only | generic indexing | content/path/filename | no typed format | may classify owned files | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | JSON/YAML admission is not API-contract parsing | `repository/indexing.py`; `index_policy.py` |
| api | GraphQL schema | none by default | format not admitted | none zero-config | no | include + classify | `REPOSITORY_POLICY_DEPENDENT` | POLICY | no GraphQL parser | `DEFAULT_INCLUDE_PATTERNS`; policy tests |
| api | protobuf/RPC contract | none by default | format not admitted | none zero-config | no | include + classify | `REPOSITORY_POLICY_DEPENDENT` | POLICY | no protobuf/RPC parser | `repository/indexing.py`; `index_policy.py` |
| api | event contract | canonical produced/consumed event evidence in bounded cases | framework extractor | no event channel | canonical fact may exist | policy does not fix projection | `UNAVAILABLE` | HINT; NO structural | demonstrated Projection v3 gap | `repository/framework.py`; `projection.py` |
| architecture | generic documentation | `knowledge_type=documentation` | classifier | `knowledge_type` | yes | may specialize | `EXACT_TYPED` | STRUCTURAL | not architecture, ADR, currentness or authority | `repository/indexing.py`; `projection.py` |
| architecture | architecture/design document | broad doc/content/path only | generic indexing | content/path/broad doc signals | no typed semantic | explicit owned classification | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | path words alone are not architecture truth | `index_policy.py` |
| architecture | ADR-like artifact | broad doc/content/path only | generic indexing | content/path | no typed ADR fact | explicit owned classification | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | filename does not grant authority/currentness | `docs/document-authority.md`; `index_policy.py` |
| architecture | module/package neighborhood | path/import/relation facts | structural extraction | path/import/relation fields | partial by language | not required for projected facts | `DERIVABLE_STRUCTURAL` | STRUCTURAL | neighborhood only; no universal module-boundary ontology | `repository/structure.py`; `projection.py` |
| architecture | manifest/dependency surface | typed manifest/dependency evidence | manifest extraction | dependency targets + coarse manifest tokens | supported manifests | may alter admission/classification | `EXACT_TYPED` | STRUCTURAL | only supported manifest ecosystems/projected fields | `repository/manifest.py`; `projection.py` |
| architecture | package/build entrypoint | `ManifestEntryPointEvidence` | manifest extractor | no entrypoint channel | canonical fact may exist | policy does not fix projection | `UNAVAILABLE` | HINT; NO structural | demonstrated Projection v3 gap | `repository/manifest.py`; `projection.py` |
| architecture | subsystem interface-shaped evidence | symbol kinds + explicit relations | structural extraction | symbol/relation fields | partial | may classify owned boundaries | `DERIVABLE_STRUCTURAL` | STRUCTURAL | does not prove subsystem/public boundary | `repository/structure.py`; `projection.py` |
| architecture | integration contract semantic | route/interface/config/document facts may support it | multiple extractors | constituent fields only | no generic typed contract | may classify owned contracts | `QUERY_HINT_ONLY` | HINT or POLICY | constituent structural facts remain independently usable; they do not derive `integration_contract` | `repository/evidence.py`; `index_policy.py` |
| architecture | runtime topology/C4 | content/config/document facts | generic indexing | content/path | no typed semantic | may classify owned artifacts | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | no topology/C4 extractor | `index_policy.py` |
| implementation | source code | `knowledge_type=code` | fallback classifier | `knowledge_type` | yes for admitted text | policy may alter classification | `EXACT_TYPED` | STRUCTURAL | broad code evidence only | `repository/indexing.py`; `projection.py` |
| implementation | concrete symbols | canonical symbol names/kinds | structural extraction | symbol fields | supported languages | extractor selection affects coverage | `EXACT_TYPED` | STRUCTURAL | unsupported text uses non-symbol chunks | `repository/structure.py`; `projection.py` |
| implementation | service/repository/adapter/client/etc. | canonical `technical_role` | role classifier | `technical_role` | yes | custom rules | `EXACT_TYPED` | STRUCTURAL | classifier output is not runtime responsibility proof | `repository/indexing.py` |
| implementation | imports/dependencies | canonical structure/relation/manifest facts | extractors | import/dependency/relation fields | supported evidence | not required | `EXACT_TYPED` | STRUCTURAL | observed declaration/reference, not runtime reachability | `repository/evidence.py`; `projection.py` |
| implementation | calls/references | canonical call/reference evidence | relation extractors | relation fields | partial by language | policy does not create relation truth | `EXACT_TYPED` | STRUCTURAL | no dynamic/runtime inference | `repository/calls.py`; `repository/references.py` |
| implementation | implemented interface/protocol semantic | declarations/references may exist | structural extraction | constituent fields only | no universal `implements` relation | policy cannot prove semantics | `QUERY_HINT_ONLY` | HINT | do not infer implementation relation from proximity | `repository/evidence.py`; `projection.py` |
| implementation | nearby tests | test classification + path/explicit relations | classifier + relations | knowledge/role/path/relation fields | yes, relation coverage partial | may refine test layout | `DERIVABLE_STRUCTURAL` | STRUCTURAL | neighborhood does not prove adequacy or satisfaction | `repository/indexing.py`; `projection.py` |
| qa | generic test evidence | `knowledge_type=tests`, `technical_role=test` | test classification + special role precedence | knowledge/role fields | yes | test rules may be replaced | `EXACT_TYPED` | STRUCTURAL | no QA subtype | `repository/indexing.py`; `projection.py` |
| qa | `qa_kind=unit` | no default canonical subtype | content/path only | content/path | no | explicit owned classification | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | generic test naming does not prove unit scope | ADR 0033; `index_policy.py` |
| qa | `qa_kind=integration` | no default canonical subtype | content/path only | content/path | no | explicit owned classification | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | no generic subtype ontology | same |
| qa | `qa_kind=contract` | no default canonical subtype | content/path plus possible API facts | constituent fields | no | explicit owned classification | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | route/interface evidence does not type a contract test | same |
| qa | `qa_kind=e2e` | no default canonical subtype | content/path only | content/path | no | explicit owned classification | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | no generic subtype ontology | same |
| qa | `qa_kind=regression` | no default canonical subtype | content/path only | content/path | no | explicit owned classification | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | no generic subtype ontology | same |
| qa | `qa_kind=acceptance` | no default canonical subtype | content/path only | content/path | no | explicit owned classification | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | no generic subtype ontology | same |
| qa | fixture surface | `technical_role=fixture` when role rule wins | role classifier | `technical_role` | partial | custom rules | `EXACT_TYPED` | STRUCTURAL | paths already typed as tests receive role `test` by precedence | `repository/indexing.py` |
| qa | mock/stub/fake/test utility semantic | identifiers/content/path only | generic indexing | lexical/path/content | no typed role | repository may define owned role | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | arbitrary library imports do not prove mock/fake semantics | `index_policy.py` |
| qa | code-under-test neighborhood | explicit relations from test evidence | relation extraction | relation + test fields | partial by language | policy may refine test identity only | `DERIVABLE_STRUCTURAL` | STRUCTURAL | relation neighborhood is not a canonical `code_under_test` edge | `repository/evidence.py`; `projection.py` |
| functional | requirement / acceptance criterion | broad docs/content only | generic indexing | content/path | no typed support | explicit owned classification | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | `requirements*.txt` is dependency/config convention, not business requirement | `repository/indexing.py`; `index_policy.py` |
| functional | business/domain rule semantic | content/code structure only | generic indexing | content/symbol/path | no typed support | role/path policy cannot prove arbitrary rule semantics | `QUERY_HINT_ONLY` | HINT | no business-rule semantic extractor | ADR 0033 |
| functional | domain model/entity surface | `technical_role=model/entity/dto` | role classifier | `technical_role` | yes | custom role rules | `EXACT_TYPED` | STRUCTURAL | useful support, not proof of business-domain meaning | `repository/indexing.py` |
| functional | functional/business flow semantic | code relations + docs content may support it | generic relation/docs indexing | constituent fields only | no typed flow | may classify owned flow docs | `QUERY_HINT_ONLY` | HINT or POLICY | technical relations do not derive business-flow semantics | `repository/evidence.py`; `index_policy.py` |
| functional | feature/config surface | configuration + config-key facts when observed | config/section extraction | knowledge type + config-key token | broad support | may specialize | `DERIVABLE_STRUCTURAL` | STRUCTURAL | config-key existence does not prove feature-flag or expected business behavior | `repository/evidence.py`; `projection.py` |
| functional | PDF/XLSX requirement source | document unit/section only when enabled | document policy + extractor | repository-document source/content/section | disabled by default | explicit document policy | `REPOSITORY_POLICY_DEPENDENT` | POLICY | ingestion alone does not type requirement meaning | `document_policy.py`; `document_indexing.py` |
| devops | generic configuration | `knowledge_type=configuration` | classifier | `knowledge_type` | yes | may specialize | `EXACT_TYPED` | STRUCTURAL | configuration is broader than DevOps | `repository/indexing.py` |
| devops | `ops_kind=build` | Dockerfile/Makefile exact path/filename + config type; supported manifest facts | classifier + manifest extraction | filename/path/knowledge/manifest fields | partial but useful zero-config | may specialize | `DERIVABLE_STRUCTURAL` | STRUCTURAL | this prefers concrete build surfaces; it does not create a generic build ontology | `repository/indexing.py`; `projection.py` |
| devops | `ops_kind=ci` | exact workflow path/config facts where present | generic indexing | path/content/config fields | partial, e.g. GitHub workflow path | may classify owned CI paths | `DERIVABLE_STRUCTURAL` | STRUCTURAL or POLICY | generic CI is untyped; vendor convention remains a constituent path fact | `repository/indexing.py`; `projection.py` |
| devops | `ops_kind=delivery` | config/docs/content may support delivery | generic indexing | constituent fields only | no typed delivery semantic | explicit owned classification | `QUERY_HINT_ONLY` | HINT or POLICY | no delivery/release-pipeline semantic extractor | ADR 0033; `index_policy.py` |
| devops | `ops_kind=deployment` | exact compose/deployment filenames/paths and broad config | generic indexing | path/content/config fields | partial | may classify owned deployment conventions | `DERIVABLE_STRUCTURAL` | STRUCTURAL or POLICY | no deployment/topology parser; prefer concrete observed paths only | `repository/indexing.py`; `projection.py` |
| devops | `ops_kind=infrastructure` | YAML/config may exist; Terraform not admitted by default | generic indexing | constituent fields only | no generic typed infra | include/classify missing formats such as `.tf` | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | Kubernetes/Helm/Terraform semantics are not parsed zero-config | `repository/indexing.py`; `index_policy.py` |
| devops | `ops_kind=observability` | content/config/docs only | generic indexing | content/path/config | no typed semantic | may classify owned observability artifacts | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | no SLO/alert/monitoring ontology | `index_policy.py` |
| devops | `ops_kind=rollback` | docs/config/content only | generic indexing | content/path/config | no typed semantic | may classify owned rollback/runbook artifacts | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | documentation is not automatically a rollback procedure | `index_policy.py` |
| devops | Terraform / `.tf` IaC | none zero-config | format not admitted | none | no | include + classify | `REPOSITORY_POLICY_DEPENDENT` | POLICY | query hints cannot retrieve a file absent from corpus | `DEFAULT_INCLUDE_PATTERNS`; `index_policy.py` |
| devops | package/build script | canonical manifest script may exist | manifest extractor | no dedicated script field | canonical fact may exist | policy does not fix projection | `QUERY_HINT_ONLY` | HINT | non-gating projection omission for current V1 | `repository/manifest.py`; `projection.py` |
| security | dependency surface | manifest/import/dependency facts | manifest + structural extraction | dependency/import/relation fields | supported evidence | not required | `EXACT_TYPED` | STRUCTURAL | dependency presence is not vulnerability/risk | `repository/manifest.py`; `projection.py` |
| security | `security_concern=dependency` | same dependency evidence | manifest + structural extraction | dependency/relation fields | yes where supported | not required | `EXACT_TYPED` | STRUCTURAL | safe candidate preference only | same |
| security | validator surface | `technical_role=validator` when classifier emits it | role classifier | `technical_role` | yes where convention matches | custom role rules | `EXACT_TYPED` | STRUCTURAL | validator is generic and not equivalent to security input validation | `repository/indexing.py` |
| security | `security_concern=input_validation` | no canonical security concern; validator/content may support search | generic facts only | constituent fields | no typed concern | policy may identify owned components but does not prove behavior | `QUERY_HINT_ONLY` | HINT | use `validator` only as an independently proven supporting preference, never as proof of this concern | ADR 0033; `repository/indexing.py` |
| security | `security_concern=authn` | content/symbol/config only | generic indexing | constituent fields | no typed concern | may classify owned auth components | `QUERY_HINT_ONLY` | HINT | no authn behavioral ontology | ADR 0033 |
| security | `security_concern=authz` | content/symbol/config only | generic indexing | constituent fields | no typed concern | may classify owned auth components | `QUERY_HINT_ONLY` | HINT | no authz behavioral ontology | ADR 0033 |
| security | `security_concern=crypto` | content/dependency/config only | generic indexing | constituent fields | no typed concern | policy cannot prove crypto safety | `QUERY_HINT_ONLY` | HINT | library names are evidence, not crypto behavior/safety proof | ADR 0033 |
| security | `security_concern=supply_chain` | manifest/dependency evidence provides a relevant surface | manifest extraction | dependency/manifest fields | partial structural surface | may classify SBOM/provenance artifacts | `DERIVABLE_STRUCTURAL` | STRUCTURAL + HINT | structural preference is to dependency/manifest facts; no attestation/CVE/policy verdict is implied | `repository/manifest.py`; `projection.py` |
| security | vulnerability/secret/credential verdict | no canonical evidence boundary here | none | none | no | indexing policy must not invent it | `UNAVAILABLE` | NO | ADR 0033 is not a secret scanner/vulnerability engine | ADR 0033 |
| all | `context_granularity=symbol` | symbol/chunk identity | structural chunking | symbol/chunk fields | supported languages | extractor selection affects coverage | `EXACT_TYPED` | PLANNER + STRUCTURAL | unsupported languages may use line chunks | `repository/structure.py` |
| all | `context_granularity=file` | canonical source path | indexer | path/source fields | yes | none needed | `EXACT_TYPED` | PLANNER + STRUCTURAL | projected records are chunk-level | `KnowledgeDocument`; `projection.py` |
| all | `context_granularity=module` | path/import/relation structure | structural extraction | path/import/relation fields | partial | may help owned boundaries | `DERIVABLE_STRUCTURAL` | PLANNER + STRUCTURAL | no universal projected module boundary | `repository/structure.py`; `projection.py` |
| all | `context_granularity=repository` | repository identity | indexer | `repository` | yes | governed scope remains separate | `EXACT_TYPED` | PLANNER + STRUCTURAL | preference never widens `ContextNeedScope` | ADR 0033; `projection.py` |
| all | `context_granularity=multi_repository` | not a per-record semantic classification | orchestration/governed scope | repository identity only | no direct semantic | policy cannot grant cross-repo access | `UNAVAILABLE` | PLANNER | composition control only | ADR 0033 |
| all | `context_granularity=system` | no canonical per-record system membership | orchestration/governed scope | none | no | policy cannot grant/widen access | `UNAVAILABLE` | PLANNER | do not invent system membership in backend metadata | ADR 0033 |
| all | `depth=overview` | planning control, not repository fact | profile/planner | none | n/a | n/a | `UNAVAILABLE` | PLANNER | must remain bounded by hard budgets | ADR 0033 |
| all | `depth=focused` | planning control, not repository fact | profile/planner | none | n/a | n/a | `UNAVAILABLE` | PLANNER | same | ADR 0033 |
| all | `depth=neighborhood` | planning control, not repository fact | profile/planner | none | n/a | n/a | `UNAVAILABLE` | PLANNER | same | ADR 0033 |
| all | `depth=exhaustive_bounded` | planning control, not repository fact | profile/planner | none | n/a | n/a | `UNAVAILABLE` | PLANNER | cannot increase hard budgets in V1 | ADR 0033 |
| all | `evidence_kind=source_code` | `knowledge_type=code` | classifier | `knowledge_type` | yes | may alter classification | `EXACT_TYPED` | STRUCTURAL | broad code only | `repository/indexing.py`; `projection.py` |
| all | `evidence_kind=test` | test knowledge/role | classifier | knowledge/role fields | yes | may alter test rules | `EXACT_TYPED` | STRUCTURAL | no QA subtype | same |
| all | `evidence_kind=api_contract` | no generic canonical type | generic routes/interfaces/content | no contract field | no | explicit owned classification | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | constituent route/interface facts remain independently structural | `index_policy.py` |
| all | `evidence_kind=architecture_doc` | broad documentation only | generic indexing | broad doc/path/content | no | explicit owned classification | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | authority/currentness remain outside indexing | `docs/document-authority.md`; `index_policy.py` |
| all | `evidence_kind=requirement` | broad documentation only | generic indexing | broad doc/path/content | no | explicit owned classification | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | no requirement parser | `index_policy.py` |
| all | `evidence_kind=config` | `knowledge_type=configuration` | classifier | knowledge/structural fields | yes | may specialize | `EXACT_TYPED` | STRUCTURAL | broad config | `repository/indexing.py`; `projection.py` |
| all | `evidence_kind=pipeline` | config/path/content only | generic indexing | constituent fields | no | explicit owned classification | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | workflow/config labels must not be promoted to pipeline truth | `index_policy.py` |
| all | `evidence_kind=iac` | no generic IaC type; Terraform excluded by default | selection/classification | none for excluded formats | no | include + explicit classification | `REPOSITORY_POLICY_DEPENDENT` | POLICY | YAML infrastructure may be indexed but remains broad config | `repository/indexing.py`; `index_policy.py` |
| all | `evidence_kind=schema` | no generic schema semantic type | generic config/code indexing | constituent fields | no | explicit owned classification | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | DTO/interface-looking evidence is not a schema fact | `index_policy.py` |
| all | `evidence_kind=runbook` | broad documentation only | generic indexing | broad doc/path/content | no | explicit owned classification | `REPOSITORY_POLICY_DEPENDENT` | HINT or POLICY | documentation is not automatically operationally authoritative/current | `index_policy.py` |

## V1-safe structural preferences

#188 may safely use structural preferences over:

1. exact emitted `knowledge_type` values;
2. exact emitted `technical_role` values;
3. observed symbol kinds/tokens;
4. supported route method/path/mechanism facts;
5. canonical imports, dependencies and explicit relation pairs;
6. exact repository/path/filename/language facts;
7. observed config-key section tokens;
8. coarse projected manifest facts;
9. deterministic combinations of those facts that do not claim a richer semantic
   label than the constituents prove.

Examples:

```text
security/dependency
  -> prefer records with proven dependency targets

implementation
  -> prefer code + symbol/role/relation evidence

qa
  -> prefer knowledge_type=tests / technical_role=test

security/input_validation
  -> query hint "input validation"
  -> may additionally prefer technical_role=validator as a supporting surface
  -> must not call validator evidence canonical input-validation proof
```

Forbidden semantic promotion includes:

```text
technical_role=handler        -> api_contract             # false
knowledge_type=documentation  -> architecture_doc         # false
technical_role=validator      -> secure_input_validation  # false
path=.github/workflows/...    -> canonical pipeline fact  # false
```

## Query-hint-only semantics

Bounded query hints are the truthful route for richer concepts that lack typed
metadata, for example:

- QA subtype words when no explicit repository classification exists;
- architecture decision, ADR, design, runtime topology;
- OpenAPI/Swagger/AsyncAPI and RPC words when relevant material is already in the
  corpus;
- requirement, acceptance criteria, business rule, functional flow;
- delivery pipeline, observability, alert, SLO, rollback;
- authentication, authorization, input validation, cryptography.

A profile-derived hint remains an ungrounded semantic `QuerySignal` unless an
existing governed/observed source grounds it. Retrieval success does not upgrade
that hint to canonical typed metadata.

## Repository-policy-dependent semantics

Repository policy is a legitimate source of repository-owned canonical
classification/admission, but it is not a zero-config platform ontology.

Examples:

- admitting `.graphql`, `.proto`, `.tf` or another missing text format;
- classifying owned API-contract, architecture/ADR, QA-subtype, requirement,
  pipeline, IaC, schema or runbook locations;
- adding repository-specific technical roles for owned naming conventions;
- enabling PDF/XLSX document ingestion through the separate document policy.

For #188/#192, policy-dependent structural use is valid only when the repository
policy and indexing fingerprint are explicit, frozen and auditable. A catalog
must not advertise that preference as generic support where the policy is absent.

## Unavailable semantics

Current Repository Knowledge + Projection v3 does not provide truthful generic
typed representation for:

- QA subtype as a zero-config fact;
- a universal `code_under_test` edge;
- requirement or acceptance satisfaction;
- authority/currentness/trust of architecture, requirement or runbook content;
- vulnerability/CVE verdicts, secret findings, credential validity or crypto
  safety;
- generic authn/authz/input-validation behavior;
- system membership or cross-repository access as a per-document fact;
- `depth` as document metadata;
- public/export visibility as a projected structural preference;
- event-contract evidence as a projected structural preference;
- manifest entrypoints as a projected structural preference.

Some remain usable as hints, policy facts or planner controls. That does not
change their representation fidelity.

## Demonstrated representation gaps

A gap is recorded only when canonical evidence exists, Projection v3 does not
expose it as a neutral structural channel, and a legitimate V1 scenario may
materially need it.

### Gap 1 — event evidence

`BehaviorEvidence.events_produced/events_consumed` can contain bounded,
fail-closed observations such as supported Spring Kafka events. Projection v3
has route channels but no event channel.

A backend must not parse `canonical_payload` to create its own event metadata.

### Gap 2 — manifest entrypoints

`ManifestEvidence` can contain typed `ManifestEntryPointEvidence`; Projection v3
exposes dependencies and coarse manifest tokens but not entrypoints.

### Gap 3 — symbol visibility/export

`SymbolEvidence.visibility` and `StructureEvidence.exports` can contain observed
visibility/export facts; Projection v3 exposes symbol names/kinds but no
visibility/export channel.

Other canonical data is also richer than the projection, including manifest
scripts/modules/plugins/runtime constraints, rich symbol signatures/parameters
and exact module/package/namespace values. They are **not** promoted to V1 gaps
without a concrete scenario that they materially block.

## Projection v3 decision

**KEEP Projection v3 for the #183 V1 representation gate.**

The safe subset is sufficient to build useful V1 structural preferences plus
bounded query hints. The three gaps restrict specialized treatments; they do not
justify changing Projection inside #187.

Any projection evolution must be a separate issue starting from canonical
evidence and defining a backend-neutral representation contract, persistence /
fingerprint consequences and regression proof. It must not start from one
backend's DSL/field needs.

## Valid #192 scenarios

A G1 scenario is representation-valid only when every PRIMARY structural
semantic is actually applicable under the frozen corpus/indexing policy.

Valid examples today:

- **QA generic-test concentration:** PRIMARY generic test facts; QA subtype may be
  a bounded hint.
- **Implementation neighborhood:** PRIMARY code/symbol/role evidence plus explicit
  import/call/reference/dependency relations.
- **API route concentration:** PRIMARY proven route/controller/interface-shaped
  facts on a supported corpus/framework; do not claim generic API-contract type.
- **Architecture manifest/dependency concentration:** PRIMARY generic docs,
  supported manifest/dependency and module-neighborhood facts without claiming
  `architecture_doc` or projected entrypoint support.
- **Security dependency concentration:** PRIMARY dependency/manifest facts plus
  bounded security hints; no vulnerability semantics.
- **DevOps concrete build concentration:** exact Dockerfile/Makefile/path/config
  and supported manifest facts without claiming a generic pipeline/IaC ontology.
- **Repository-policy treatment:** specialized contract/architecture/QA/pipeline
  classification only when the exact policy and indexing fingerprint are frozen
  for both G0 and G1.

## Invalid / unsupported #192 scenarios

Invalid if claimed as structural support today:

- PRIMARY QA subtype metadata without explicit frozen repository classification;
- PRIMARY `architecture_doc`, `requirement`, `pipeline`, `iac`, `schema` or
  `runbook` without the policy that created that local fact;
- Terraform treatment that assumes `.tf` is indexed zero-config;
- OpenAPI/GraphQL/protobuf as a generic typed API-contract fact;
- event-contract structural preference using the unprojected event fact;
- entrypoint structural preference using unprojected manifest entrypoints;
- public-interface preference using unprojected visibility/export;
- authn/authz/input-validation/crypto/vulnerability/secret verdicts as typed
  security metadata;
- any treatment that parses `canonical_payload` in a backend to manufacture a
  missing neutral projection field;
- any treatment that uses Ground Truth to decide representation support.

## Gate for #188

```text
EXACT_TYPED / DERIVABLE_STRUCTURAL
    -> eligible structural preference over the exact proven facts

QUERY_HINT_ONLY
    -> bounded query hint only for the richer semantic concept

REPOSITORY_POLICY_DEPENDENT
    -> structural only with explicit policy dependency/provenance and matching
       indexing policy/fingerprint

UNAVAILABLE
    -> must not enter the profile as if structurally supported
```

#188 must additionally preserve:

1. structural preference != query hint;
2. supporting surface != richer canonical semantic fact;
3. policy-dependent support remains visibly policy-dependent;
4. missing PRIMARY representation can make a specialized profile/scenario
   unsupported;
5. no backend recovers missing semantics from `canonical_payload`;
6. no backend-native field/DSL leaks into the neutral catalog.

## Follow-up recommendations

1. Track the three demonstrated projection gaps in a separate representation
   issue only if a planned V1 treatment materially requires them.
2. Keep #188's first catalog conservative: generic test/code/role/symbol/route/
   relation/dependency/path facts first; richer semantics stay hints or explicit
   policy dependencies.
3. Require #189/#190/#191 translators to expose unsupported neutral preferences,
   never synthesize metadata.
4. Keep PDF/XLSX explicitly repository-policy-dependent.
5. Resolve ADR 0033 `Proposed` status hygiene separately if needed.
6. Validate each #192 scenario against this matrix before benchmark execution.

## Architecture Guardian review criteria

The completed diff must preserve all of the following:

- canonical Repository Knowledge remains source of truth;
- Projection remains derived/rebuildable;
- no backend-specific semantic truth;
- no framework ontology promoted into core intent identifiers;
- no ranking/fusion/budget behavior change;
- no Ground Truth or benchmark tuning leakage;
- no Projection v4 by convenience;
- no second indexing/classification engine;
- repository policy remains distinguishable from zero-config capability.

## Evidence map

Primary evidence inspected:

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

Benchmark 006/006A/006B/006C evidence was not used to infer representation
support; it may be used later only as an observable corpus/example after the
capability is independently established by contract and implementation.
