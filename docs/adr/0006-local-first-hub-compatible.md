# ADR 0006: Nucleo local primeiro, compativel com Hub

## Status

Aceito.

## Implementacao

Completa para o escopo decidido: registry local, repositorios autorizados,
fontes `repo://`, trust, checksums e catalogos read-only. Hub distribuido
permanece explicitamente posterior ao MVP e nao e criterio deste ADR.

## Contexto

O Hub e importante para descoberta, governanca e reutilizacao entre
repositorios. Entretanto, implementa-lo junto com UX, planner, runtime,
contexto e adapters aumentaria o escopo antes da validacao do fluxo principal.

## Decisao

O MVP usa registries locais e executa em um repositorio. Os contratos incluem
identidade, origem, versao, checksum, trust e compatibility para permitir
federacao futura.

O Hub sera introduzido incrementalmente depois que o fluxo local estiver
validado end-to-end. Agentes repo-owned continuam no repositorio de origem e
podem ser catalogados por referencia.

## Consequencias

- o caminho principal pode ser entregue e medido antes;
- ideias das issues #275 e #446 continuam estruturais;
- nao ha marketplace, catalogo remoto ou lifecycle distribuido no MVP;
- adicionar Hub nao deve exigir reescrever planner, runtime ou adapters.
