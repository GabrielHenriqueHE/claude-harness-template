# [NOME DO PROJETO]

<!-- Arquivo do PROJETO (o harness não sobrescreve). Mantenha < 200 linhas: o que vale para todo projeto
     já está em .claude/rules/harness.md; princípios em .specify/memory/constitution.md. -->

@.specify/memory/constitution.md

## Visão geral
- **O que é**: ⚠️ A definir (1–2 frases: problema, usuário, valor)
- **Status**: ⚠️ A definir (POC / MVP / produção)
- **Stack**: veja `.harness/cache/stack.json` (gerado por `/harness-detect`) — resuma aqui só o que não é óbvio.

## Comandos
<!-- Atualizado por /harness-detect com os comandos efetivos do projeto. -->
| Ação | Comando |
|---|---|
| Quality gate rápido | `python3 .harness/scripts/gates.py --level quick` |
| Quality gate completo | `python3 .harness/scripts/gates.py --level full` |
| Mutation testing | `python3 .harness/scripts/gates.py --level mutation` |
| Rodar a aplicação | ⚠️ A definir |

## Arquitetura
<!-- Módulos/camadas, fronteiras e onde cada coisa mora. Detalhe por área em .claude/rules/<area>.md com `paths:`. -->
⚠️ A definir

## Convenções específicas deste projeto
<!-- Só o que difere do padrão do harness (.claude/rules/). Ex.: pacote raiz, padrões de nomes, contratos de API. -->
- ⚠️ A definir
