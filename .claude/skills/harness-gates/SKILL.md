---
name: harness-gates
description: Roda os quality gates do harness (unit, integração, e2e, cobertura, complexidade ciclomática, arquitetura e mutação) contra os thresholds do projeto e faz a triagem das falhas. Use ao fim de cada phase do /speckit-implement, antes de commit/PR, ou quando pedirem para validar testes, cobertura, mutação ou complexidade.
argument-hint: "[quick|full|mutation] [--changed]"
---

# Quality gates

Nível pedido: `$ARGUMENTS` (padrão: `full`).

## 1. Rodar
```bash
python3 .harness/scripts/gates.py --level <nível> [--changed]
```
- `quick`: unit + complexidade (o mesmo do Stop hook).
- `full`: unit, integration, e2e, coverage, complexity, architecture.
- `mutation`: mutation testing — pode levar minutos; avise antes e rode em background se o usuário preferir.
Relatórios e logs: `.harness/cache/reports/<timestamp>/` e `latest.json`. Thresholds: `.harness/harness.toml`.

## 2. Reportar
Tabela curta por stack/gate com status e métrica vs. threshold. Diferencie claramente:
- ✅ passou · ❌ falhou · 💥 erro de execução (timeout, relatório não gerado) · ⏭️ skip.
- `INCONCLUSIVO` (exit 3): nenhum gate executou. Não reporte como aprovado.
- **SKIP por ferramenta ausente não é aprovação**: liste e sugira `/harness-detect`.

## 3. Triagem das falhas
Leia o log citado no relatório antes de concluir qualquer coisa.
| Falha | Ação |
|---|---|
| unit/integration/e2e | Falha de lógica pequena e óbvia: corrija direto (TDD). Maior ou em área de outra task: delegue ao `implementer` com o log. Teste quebrado por mudança legítima de requisito: confirme com a spec antes de alterar o teste. |
| coverage | Delegue ao `test-engineer` apontando os arquivos/linhas de comportamento sem teste. |
| mutation | Delegue ao `test-engineer` com a lista de sobreviventes. |
| complexity | Refatore (extrair função, guard clauses, tabela de decisão). Exceção só justificada no `plan.md` → Complexity Tracking, com aval do usuário. |
| architecture | Violação de fronteira é bug de design: corrija o código, não a regra. Se a regra estiver errada, isso é decisão do usuário (ADR). |
| erro/timeout | Investigue infraestrutura (Docker parado, porta ocupada, timeout curto em `[timeouts]`). Não marque como falha de código. |

Proibido para "passar": desativar testes, baixar thresholds, ampliar exclusões de cobertura/mutação, capturar exceção genérica. Se achar que o threshold está errado, proponha a mudança ao usuário com dados.

## 4. Fechar
Gates verdes no fim de phase → siga com `/harness-review` e `/harness-checkpoint`.
