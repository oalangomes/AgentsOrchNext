# Exec plan — Issue 12 A2d effective tool-plan and skill-source attestation

status: completed
issue: #12
owner: Codex

## Goal

Produce reproducible, version-pinned research evidence for the exact A2c
Developer-specific Codex execution environment. The evidence must distinguish
mechanically derived model-visible sources from merely unobserved activity, and
must classify every remaining certification property honestly.

## Authority and required reading

- `docs/document-authority.md`
- `docs/adr/0001-product-thesis.md`
- `docs/adr/0008-governed-state-and-context.md`
- `docs/execution-context-envelope.md`
- `docs/runtime-and-coder-adapters.md`
- `docs/research/issue-12/A2c/report.md`
- `skills/agentsorch-architecture-guardian/references/architecture-invariants.md`

## Boundary

### Starts with

A2c's `COMPATIBLE_WITH_GAPS` result: provider-only egress, bounded auth,
Foundation B staging observation, and the closed result wire are established,
but complete tool-plan and packaged/system-skill influence are unknown.

### Ends with

Research-only `docs/research/issue-12/A2d/report.md` and `attestation.json`
for the exact executable/environment, with one requested final classification.

## Non-goals / forbidden expansion

- production lifecycle-core, adapter, schema, reference-pack, or Product Gate changes;
- production Codex enablement or a generic sandbox/attestation framework;
- a claim that client-side evidence proves provider-side prompts or hidden tools;
- certification of another role, version, model, endpoint, or environment.

## Frozen decisions

- Foundation B remains executor-neutral and owns mutation observation and
  promotion; the experiment stops before promotion.
- Debug/introspection artifacts are acceptable research evidence only when
  paired with positive/negative controls.
- A CLI feature disable or an empty JSONL event class alone cannot prove
  complete tool absence.

## Affected contracts / files

- Research-only evidence under `docs/research/issue-12/A2d/`.
- This plan. No production contract is affected.

## Risks and failure modes

- confusing model-visible prompt inputs with the complete registered tool plan;
- treating a missing source in one trace as proof of absence;
- leaking auth material or raw provider payloads into committed evidence;
- allowing provider-specific research details to become lifecycle policy;
- losing the A2c executable/environment boundary while reproducing probes.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | Freeze executable/runtime/environment inputs | manifest and version probe | `attestation.json` | complete |
| AC-02 | Detect/remove AGENTS, project config, skills, and MCP controls | deterministic fixture | fixture result and report matrix | complete |
| AC-03 | Classify tool, source, state, and provider-side limits | introspection + runtime analysis | report and `attestation.json` | complete |
| AC-04 | Preserve authority and fail closed | Architecture Guardian audit | report | complete |

## Negative assertions

- no production Python file, lifecycle contract, binding, Product Gate, or
  canonical state is changed;
- no raw credentials, auth file, provider payload, or reusable session state is
  committed;
- no `PROVEN_COMPATIBLE` classification while a required property is UNKNOWN.

## Open questions

Whether this exact executable has any unexported complete tool-plan endpoint,
and whether client-side evidence can enumerate provider-side instructions or
tools. Both must remain UNKNOWN if the experiment cannot establish them.

## Implementation notes

The probe creates disposable paths and prints only source-classification
results, not source contents. It uses `debug prompt-input` and `mcp list --json`
as exact-version introspection, then compares mounted and removed controls.

## Validation

```bash
git diff --check
python docs/research/issue-12/A2d/fixtures/effective_surface_probe.py --codex "$(command -v codex)"
python scripts/verify_repository_guidance.py
```

## Completion record

- final status: complete — `COMPATIBLE_WITH_GAPS`
- merged PR: pending
- residual risks: complete tool plan, provider-side surface, and full state
  provenance remain UNKNOWN; no production certification is justified.
