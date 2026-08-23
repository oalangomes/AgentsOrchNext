# Exec plan — Repository indexing evolution 10.2.3 class-field arrow members

status: implemented-validation-pending

## Goal

Promote directly observable JavaScript/TypeScript class-field arrow functions to canonical
nested method evidence without creating new structural chunks or relaxing the existing
partial-overlap safety invariant.

## Confirmed corpus case

The connected `oalangomes/cotacao-frete-internacional` repository contains the legacy
React class `src/views/lancamentos/cadastro-lancamentos.js` with all of these constructs in
one real file:

- scalar/object class field `state = {...}`;
- traditional `constructor()`;
- traditional `componentDidMount()`;
- class-field arrow `submit = () => {...}`;
- class-field arrow `atualizar = () => {...}`;
- parameterized class-field arrow `handleChange = (event) => {...}`;
- traditional `render()`;
- nested callback arrows inside ordinary methods.

This is the golden corpus shape for the delivery.

## Canonical behavior

A class-field arrow is promoted only when the declaration starts at the class body's direct
brace depth and has a deterministic arrow-function shape. The resulting
`StructuralSymbolSpan` records:

- `symbol_type = method`;
- class-qualified `qualified_name`;
- `container` equal to the class name;
- directly observed parameters;
- visibility/modifiers when explicitly present;
- `async` when it appears between `=` and the arrow parameters;
- decorators already supported by the structural extractor.

The nested method is added to `SourceStructure.symbols` only. It is deliberately not added
to `chunk_symbols`, so the enclosing class remains the structural chunk owner and chunk
cardinality/discriminators remain stable.

## Fail-closed boundary

The class-field matcher is restricted to direct class-body depth, preventing arrows nested
inside methods/callbacks from becoming class methods. Scalar/object fields do not match.

The body boundary helper accepts only a proven block-body closing brace or a bounded
expression-body terminator. Unbalanced delimiters and boundaries that would cross the
class body return no observation instead of widening the method span.

## Integration with canonical evidence

Existing `build_knowledge_evidence` already projects nested method symbols belonging to the
primary class into `behavior.methods`, so no backend-specific path was added.

Because the new method symbol is also present in `SourceStructure.symbols`, the
JavaDoc/JSDoc documentation evidence introduced in 10.2.1 can associate a directly
preceding JSDoc block with a class-field arrow method without duplicating source text.

## Versioning

This changes canonical semantic evidence for JavaScript/TypeScript source that was already
eligible for indexing, so it is a semantic implementation change rather than a selection
policy change.

- `INDEXING_CONTRACT_VERSION`: `10` -> `11`
- fingerprint shape remains `sha256:<digest>`
- `SOLR_PROJECTION_VERSION`: remains `2`
- no new Solr fields
- no ranking/retrieval change

## Regression coverage

`tests/test_repository_class_field_arrows.py` covers:

- block-body class-field arrows;
- expression-body class-field arrows;
- scalar field rejection;
- nested callback arrow rejection;
- TypeScript visibility, async modifier and parameter extraction;
- RepositoryIndexer integration into `behavior.methods`;
- no additional KnowledgeDocument chunks for nested members;
- JSDoc association with a class-field arrow method;
- contract 11 / Solr projection 2.

Contract tests also prove 11 produces a different fingerprint from 10 while projection stays
at 2. Prior 10.2.1/10.2.2 tests were made contract-forward so later canonical contract bumps
do not invalidate their historical invariants.

## Real-source proof

The connected real `CadastroLancamentos` source was checked with the same direct-depth
class-field matcher and fail-closed boundary algorithm. It observes:

- `submit`: lines 47-69;
- `atualizar`: lines 71-84;
- `handleChange`: lines 86-91.

`state` is not promoted, and nested callback arrows inside `componentDidMount`, `submit`,
and `atualizar` are not direct class-depth matches.

## Validation status

Implementation, regression coverage and direct real-source proof are committed. The
connected environment does not expose the user's materialized workspace/Solr runtime, and
this branch is not currently attached to a persistent PR CI run. Full pytest/Ruff/mypy/build
and persisted Solr corpus rebuild therefore remain external integration gates and are not
reported as passing here.

## Explicit non-goals

This slice does not implement Groovy, Dart, source-coverage diagnostics, Next.js route
semantics, package/pom semantic extraction, CommonJS export inference, Solr Projection v3,
ranking changes, Graph, or SAP semantic packs.
