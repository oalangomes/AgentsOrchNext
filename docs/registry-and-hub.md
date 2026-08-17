# Registry e Hub

> **Documento historico/transicional.** O registry implementado e fonte de mecanismos reutilizaveis. No lifecycle alvo, a selecao executavel e formalizada por `ExecutionPolicy` e `CapabilityBinding`.

## Decisao

O Hub faz parte da direcao do AgentsOrch, mas nao do primeiro caminho critico.
O produto comeca com registries locais e contratos compativeis com federacao.

O motivo e pratico: UX Agent, planner, context packs, runtime e um coder adapter
precisam provar valor em uma execucao real antes que catalogo remoto,
sincronizacao, lifecycle e governanca distribuida sejam adicionados.

## O que foi reaproveitado das issues anteriores

A issue
[#275](https://github.com/oalangomes/agentsorch/issues/275) definiu a ideia de
um registry canonico e federado. O novo repositorio preserva:

- identidade canonica independente de classe Python;
- source type e source ref;
- versao e checksum/fingerprint;
- capabilities e contratos de entrada/saida;
- tools, permissions e coder compatibility;
- trust level, lifecycle e visibility;
- separacao entre `AgentDefinition` e binding executavel.

A issue
[#446](https://github.com/oalangomes/agentsorch/issues/446) definiu a execucao
governada de agentes repo-owned/adopted. O novo repositorio preserva o fluxo:

```text
repo/workspace
  -> discover/adopt
  -> AgentDefinition
  -> AgentBinding
  -> ExecutionPlan
  -> ContextPack + Invocation
  -> Runtime
  -> Result + gates + audit
```

Tambem preserva drift detection, handoff, retry governado e composicao entre
agentes builtin e do repositorio.

## Registry local do MVP

O registry local le definicoes builtin e `.agentsorch/*.yaml`. Ele deve:

- validar schema e unicidade;
- resolver precedencia sem perder a origem;
- congelar versao/checksum no plano;
- rejeitar drift antes da execucao;
- listar e inspecionar agentes, flows e coders via CLI;
- permitir adoption explicita de agentes encontrados no repositorio.

Essas responsabilidades estao implementadas. `repositories.yaml` autoriza
roots externos e fontes `repo://<repo>/<path>` permanecem confinadas ao root
declarado. Catalogos com versao/checksum podem ser exportados e validados sem
alterar configuracao:

```bash
agentsorch agents export-catalog agents-catalog.json
agentsorch agents inspect-catalog ../hub/agents-catalog.json
```

## Evolucao para o Hub

O Hub entra quando o nucleo local estiver estavel:

1. registry local com identidade e checksums;
2. registry de repositorios no workspace;
3. import/export de definicoes;
4. fontes federadas read-only;
5. policies e trust centralizados;
6. publicacao, lifecycle e descoberta remota.

O Hub nao deve exigir que agentes repo-owned sejam copiados para um repositorio
central. Ele cataloga e governa referencias; o source of truth pode continuar
no repositorio de origem.

## Compatibilidade desde o inicio

Mesmo antes do Hub, os contratos devem reservar:

- `schema_version`;
- `id` globalizavel e `version`;
- `source_type`, `source_ref` e `checksum`;
- `visibility` e `trust_level`;
- `compatibility`;
- metadata de binding;
- timestamps e proveniencia.

Isso evita uma reescrita estrutural, sem obrigar o MVP a implementar a
infraestrutura completa.
