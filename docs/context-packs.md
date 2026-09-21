# Context packs

> **Documento historico/transicional.** `CanonicalContextState` e `ProfileContextPack` sao mecanismos implementados e reaproveitaveis. A semantica alvo e `CanonicalDemandState` + `ContextNeed` + `ContextView` + `ExecutionContextEnvelope`; veja [Document authority](document-authority.md).

## Objetivo

Context pack e o pacote de informacao fornecido a um passo do plano. Ele evita
enviar o repositorio inteiro e permite saber exatamente o que influenciou uma
execucao.

Uma run possui um `CanonicalContextState` compartilhado. Cada passo recebe um
`ProfileContextPack` especializado, que funciona como `AgentContextView`.

```text
CanonicalContextState
  +-- functional-pack
  +-- architecture-pack
  +-- developer-pack
  +-- qa-pack
  +-- review-pack
```

O estado nao substitui os perfis. Ele representa a realidade governada da run;
o perfil define a projecao minima dessa realidade para cada papel.

## Conteudo comum

Todo pack deve registrar:

- `profile` e tipos de agente aceitos;
- run, repositorio, branch, commit e alvo;
- demanda original e objetivo normalizado;
- flow/step que solicitou o pack;
- fontes e coletores executados;
- arquivos, simbolos e trechos incluidos;
- comandos e ferramentas permitidos;
- paths de leitura e escrita;
- restricoes e quality gates;
- resultados permitidos de passos anteriores;
- formato de saida esperado;
- limites de tokens, bytes, tempo e custo;
- checksum e timestamp de geracao.

## Perfis

### Functional pack

- comportamento esperado e regras de negocio;
- criterios de aceite;
- casos de uso e excecoes;
- terminologia do dominio;
- interfaces externas relevantes;
- decisoes funcionais produzidas em passos anteriores.

### Architecture pack

- mapa de modulos e dependencias;
- ADRs e restricoes arquiteturais relevantes;
- contratos entre componentes;
- requisitos nao funcionais;
- riscos, boundaries e padroes adotados;
- arquivos de configuracao estrutural.

### Developer pack

- arquivos e simbolos alvo;
- implementacoes vizinhas e convencoes locais;
- testes relacionados;
- comandos de build, teste, lint e typecheck;
- paths permitidos para escrita;
- criterios de aceite e decisoes anteriores;
- diff atual e estado do working tree quando permitido.

### QA pack

- criterios de aceite e riscos;
- comportamento alterado e resumo do diff;
- testes existentes e lacunas conhecidas;
- fixtures e comandos de validacao;
- ambientes/variantes relevantes;
- gates obrigatorios e evidencias esperadas.

### Review pack

- objetivo e escopo aprovado;
- diff e arquivos modificados;
- contratos e policies aplicaveis;
- resultados de testes e gates;
- riscos residuais declarados;
- checklist de seguranca, regressao e manutencao.

## Geracao por scripts

Os packs podem e devem ser gerados por scripts. O modelo recomendado e um
pipeline de coletores pequenos:

```text
request target
  -> repo metadata
  -> file/symbol discovery
  -> dependency/test discovery
  -> command inventory
  -> policy filter
  -> size/ranking filter
  -> typed pack + checksum
```

Coletores podem vir do AgentsOrch ou do repositorio. Cada coletor declara
entrada, saida, timeout, permissao, versao e se pode alterar o workspace.
Coletores de contexto devem ser read-only por padrao.

LLM pode ser usado para:

- interpretar o alvo descrito pelo usuario;
- ranquear fontes quando o limite e excedido;
- resumir conteudo grande;
- identificar contexto faltante.

LLM nao deve inventar arquivos, comandos, contratos ou resultados. O pack deve
distinguir dados coletados, resumos derivados e inferencias.

## Providers por perfil

Cada profile configura providers logicos. Um provider pode usar filesystem,
script, API, MCP, Solr ou outro mecanismo:

```yaml
context_profiles:
  developer:
    providers:
      - local
      - knowledge-search
    knowledge_types:
      - code
      - tests
      - work_items
      - decisions
    graph_retrieval:
      max_depth: 3
```

O provider `local` executa collectors no working tree. O provider Solr consulta
collections por knowledge type e pode expandir relacoes `related_ids` ate
`max_depth`, sempre respeitando `max_items` e o budget do pack.

Para grafos pequenos mantidos pelo proprio repositorio, `local-graph` oferece
travessia deterministica e limitada sem infraestrutura externa:

```yaml
providers:
  architecture-graph:
    adapter: local-graph
    max_depth: 3
    max_items: 20
    nodes:
      api:
        content: API publica
        knowledge_type: architecture
      billing:
        content: Servico de cobranca
        knowledge_type: architecture
    edges:
      - source: api
        target: billing
        type: calls
```

As intencoes de grafo aceitam direcao (`outgoing`, `incoming` ou `both`),
profundidade, limite e tipos de relacao. Os mesmos contratos continuam aptos a
providers remotos; o adapter local nao torna o runtime dependente de graph DB.

Filtros de `retrieval_filters` e filtros fixos do provider geram `fq` para
tags, ACL, repositorio, revision, trust e demais campos Solr validos.
Placeholders como `${repository}` sao resolvidos pelo escopo da run.

```yaml
providers:
  knowledge-search:
    adapter: solr
    endpoint: ${SOLR_URL}
    collections:
      code: agentsorch_code
      work_items: agentsorch_work_items
      decisions: agentsorch_docs
    embedding:
      endpoint: ${EMBEDDING_URL}
      model: text-embedding-model
      api_key_env: EMBEDDING_API_KEY
```

O pipeline de conhecimento e separado do runtime de packs:

```bash
agentsorch knowledge bootstrap --provider knowledge-search --confirmed
agentsorch knowledge ingest --provider knowledge-search --delete-stale --confirmed
```

A ingestao classifica arquivos textuais, faz chunking com overlap, gera
embeddings quando configurado e preserva source, revision, checksum, ACL,
trust, tags e relacoes entre chunks.

Providers recebem intencoes canonicas como `SemanticSearchIntent` e
`GraphQueryIntent`. Solr, grafo local ou outro backend traduzem a intencao para
sua consulta fisica sem contaminar o contrato do runtime.

## Projecao do estado

```yaml
context_profiles:
  developer:
    state_projection:
      include:
        - relevant_files
        - symbols
        - business_rules
        - decisions
        - handoff
        - relevant_tests
    priorities:
      code: 100
      tests: 90
      decisions: 80
    budget:
      instructions: 1500
      demand: 1000
      code: 12000
      tests: 4000
      decisions: 2000
      handoffs: 2000
      reserve: 1000
```

Cada pack registra a versao/checksum do estado usado, IDs das evidencias
selecionadas e consumo por categoria. Isso permite comparar qualidade e custo
de diferentes projections partindo do mesmo estado.

## Composicao P1

`ContextComposer`/`ContextProjector` trata budgets de categoria como targets. O
primeiro pass respeita esses targets; um segundo pass pode usar budget global
livre para evidência governada relevante, sem ultrapassar `max_input_tokens`.
Requirements obrigatórios são considerados antes do preenchimento geral.

Representações source/derived equivalentes não são enviadas integralmente em
duplicidade: a representação bounded retida carrega referências de provenance.
Antes dessa compactação, o lifecycle pode fornecer dependências neutras de
retenção `anchor item -> required item ids`. O Projector não conhece capability,
relationship, grounding ou thresholds: apenas mantém a closure transitiva,
determinística e cycle-safe enquanto ela couber nos mesmos limites. Participantes
da closure não são fundidos em uma única representação; sem uma edge, a
compactação existente permanece inalterada. Dependência truncada ou omitida é
registrada como perda de closure e nunca autoriza ultrapassar item/token budget.
Na escolha da representação retida, authority e origem canônica precedem
freshness/validity, que precedem a semântica source/derived e, por fim, a
conveniência structured/compact. Uma representação derived não substitui uma
source se isso reduzir authority/confiança. Evidência estruturada é projetada como
campos relevantes em vez do JSON bruto.
Quando uma evidência precisa ser reduzida, a extração usa query terms,
authority e relevance disponíveis, sem headings de domínio hardcoded.

O `ContextView` schema version 2 inclui `projection` com:

- budget máximo, usado e livre, inclusive por knowledge type;
- itens incluídos, compactados, truncados e omitidos, com motivo;
- uso de redistribuição dinâmica;
- compactação source/derived;
- truncamento de evidência canônica;
- requirements de coverage perdidos durante a projeção.
- dependências neutras de retenção e closures incompletas por anchor.

Benchmarks podem calcular `evaluate_projection_recall(...)` com os IDs
selecionados pelo Resolver. O runtime normal não inventa ground truth.

## Cache e sumarizacao

Packs ficam em `.agentsorch/cache/context`. A chave inclui request, step,
config, handoffs e fingerprint do working tree. Mudancas materiais invalidam o
cache. Itens grandes usam sumarizacao extrativa orientada pela query e registram
checksum, tamanho original e estrategia.

MCP e um transporte/provider; RAG e uma estrategia de retrieval. Nenhum deles e
tratado como source of truth sem source ref, revision e proveniencia.

## Handoff entre agentes

Um agente nao recebe automaticamente o pack completo do anterior. O runtime
transfere apenas saidas declaradas no contrato:

```yaml
handoff:
  from: functional
  to: implementation
  outputs:
    - acceptance_criteria
    - domain_constraints
```

Isso reduz acoplamento, vazamento de contexto e custo.

O runtime persiste o handoff como evento e o reducer o incorpora ao estado. O
proximo agente recebe apenas a projecao permitida, nunca o prompt completo do
agente anterior.

As chaves listadas no handoff fazem parte do contrato: se o produtor nao as
entregar, ele falha antes de liberar o consumidor. Para QA, os collectors
`changed_file_contents` e `gate_results` acrescentam o conteudo atual dos
arquivos declarados como alterados e o resultado estruturado dos gates, sem
depender apenas do resumo textual do agente de implementacao.

## Controle de custo

Para evitar uma execucao "gastona":

- existe budget por run, flow, passo e profile;
- o context builder mede tamanho antes de chamar o coder;
- arquivos repetidos sao referenciados por checksum;
- cada passo recebe apenas o profile necessario;
- resultados anteriores sao filtrados pelo handoff;
- o UX Agent mostra estimativa e pede confirmacao acima do limite;
- retry nao reutiliza automaticamente um contexto maior;
- logs registram tokens estimados/reais quando o coder fornece a metrica.

O nivel de raciocinio nao corrige contexto ruim. Primeiro reduz-se e melhora-se
o pack; depois escolhe-se modelo e reasoning adequados ao risco.

## Exemplo

```yaml
schema_version: 1
profile: developer
run_id: run_123
step_id: implementation
target_agent_types: [developer]
repository:
  root: .
  revision: 4d6a0c1
request:
  goal: Cobrir os testes da classe PaymentService
sources:
  - collector: target_symbols
    version: 1
    items:
      - src/payments/service.py:PaymentService
  - collector: related_tests
    version: 1
    items:
      - tests/unit/test_payment_service.py
commands:
  focused_test: pytest -q tests/unit/test_payment_service.py
constraints:
  allowed_write_paths: [tests/**]
  max_input_tokens: 24000
expected_outputs:
  - files_changed
  - tests_run
  - coverage_delta
  - residual_risks
checksum: sha256:...
```
