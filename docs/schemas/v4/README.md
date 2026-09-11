# Slice 01 v4 contracts

## CanonicalDemandState v4

Version 4 is the Slice 01 successor of the lossless Slice 0 v3 projection. It
adds operational references for ContextNeed, PendingAction, HumanInput,
ContextView and correction count without embedding source contents, human
payloads, context payloads, transcripts, retrieval dumps or executor logs.

Versions 1–3 remain frozen and readable through their existing compatibility
paths. Version 4 does not manufacture omitted legacy meanings.

## ExecutionContextEnvelope v4

ExecutionContextEnvelope v4 is the lossless successor of the Slice 01 v3
envelope. v3 introduced exact RoleProfile identity, ContextView references,
effective policy facts and multiple expected output contracts. v4 preserves
those semantics and additionally distinguishes the configured required input
contract references from the concrete governed source/artifact instance
references supplied to one Execution.

The v4 schema retains the strict expected ArtifactContract shape from v3 and
requires every `required_input_contract_refs` entry to use the canonical
`id@positive-version` form. It does not weaken predecessor fields to arbitrary
objects or strings.

## TransitionDefinition v4

`transition-definition.schema.json` v4 adds the explicit `affected_scopes`
strategy. It resolves a deterministic, nonempty subset of canonical target
ImplementationUnits from the outcome gate's governed Gap refs. It does not
infer scope from an unscoped origin, and each multi-target route consumes one
configured transition use. v1/v2/v3 remain frozen and losslessly readable.
