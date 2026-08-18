# Documentation engineering instructions

These instructions apply under `docs/` and complement the repository root `AGENTS.md`.

## Authority

Read `document-authority.md` before changing architecture documentation.

The repository authority order is:

1. ADRs;
2. canonical contract documents;
3. normative reference lifecycle (`new-project-v1`);
4. reference pack schemas/configuration;
5. slice/Engineering Harness guidance;
6. historical/superseded material.

A lower-authority document must not silently redefine a higher-authority contract.

When same-level sources conflict, surface and resolve the conflict explicitly. Recency or implementation convenience does not create authority.

## Normative versus descriptive

Do not promote implementation detail into normative architecture merely because code already exists.

`current-status.md` describes what is proven/implemented today. Target contracts may describe approved future semantics. Keep that distinction explicit.

## Contract evolution

When documentation changes persisted/public semantics:

- identify the authoritative contract;
- update schema/reference configuration as required;
- version incompatible persisted contracts explicitly;
- document compatibility/read/upcast behavior;
- require regression proof.

Never document a lossy adapter as canonical compatibility.

## Slice guidance

Slice documents explain implementation/Harness strategy. They derive from canonical contracts and cannot redefine them.

## Exec plans

Use `docs/exec-plans/` for task-specific implementation plans. Exec plans are development coordination artifacts, not normative product contracts.

An exec plan may cite architecture; it must not become a new source of truth.

After the work is merged, move/update the plan according to `docs/exec-plans/README.md`.

## Development tooling boundary

`AGENTS.md`, `CODEX_RULES.md`, `skills/` and exec plans are engineering tooling for developing AgentsOrch. Do not describe them as AgentsOrch runtime agents/capabilities unless a separate product decision explicitly introduces that concept.
