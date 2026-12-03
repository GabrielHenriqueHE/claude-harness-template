# ADR-0002: Spec Kit opcional; o template não o usa em si mesmo

- **Status**: Aceito <!-- pelo L0 em 2026-11-30: "Ok. Quem usar o harness pode decidir seguir com Spec Kit ou não." -->
- **Data**: 2026-11-30
- **Decisores**: Gabriel

## Contexto
O manual exigia o fluxo SDD para toda feature. No próprio template, `specs/` e `.specify/` iriam para os projetos derivados.

## Decisão
- O template evolui com ADR (`.harness/decisions/`) + TDD, sem Spec Kit.
- Quem usa o harness escolhe: `--no-speckit`/`--speckit` no instalador, com a escolha em `harness.toml` → `[speckit] enabled` (padrão `true`).
- Sem Spec Kit continuam valendo TDD, gates, review, ADR e checkpoint.

## Alternativas consideradas
| Alternativa | Por que não |
|---|---|
| Usar Spec Kit no template | As specs iriam para os projetos derivados |

## Consequências
- Positivas: o harness serve a projetos que não seguem SDD.
- Negativas / custos aceitos: ADRs do template ficam fora de `.harness/memory/`, que é semente dos projetos e precisa permanecer limpa.
- Como verificar: testes "Spec Kit opcional" e "Use this template" em `.harness/tests/test_install.py`.
