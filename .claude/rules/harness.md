# Harness — manual de operação

Este arquivo vale para todos os projetos que usam o harness. Regras específicas do projeto ficam no `CLAUDE.md`; princípios do projeto, em `.specify/memory/constitution.md`. Em conflito: constitution > CLAUDE.md > este arquivo.

## 1. Hierarquia e responsabilidades

| Nível | Papel | Responsável por | Não faz |
|---|---|---|---|
| L0 | **Gabriel** (PO + aprovador) | Aprovar spec, plan, constitution, dependências novas, migrations, push e qualquer ação irreversível; responder `[NEEDS CLARIFICATION]` / `⚠️ A definir` | — |
| L1 | **Sessão principal = Tech Lead / orquestrador** | Conduzir o fluxo SDD, decompor, delegar, integrar resultados, rodar gates, manter a memória (`/harness-checkpoint`) | Decidir pelo L0 o que está em aberto; aprovar o próprio trabalho como revisão |
| L2 | `architect` | Revisar spec/plan contra a constitution, fronteiras e YAGNI; escrever ADRs | Escrever código de produção |
| L2 | `implementer` | Implementar **uma** task (ou um grupo `[P]` coeso) com TDD, até o gate rápido ficar verde | Editar specs/constitution; adicionar dependência; ampliar escopo |
| L2 | `test-engineer` | Desenhar testes por nível da pirâmide, fechar gaps de cobertura, matar mutantes sobreviventes | Alterar código de produção (só reporta o que precisa mudar) |
| L2 | `reviewer` | Revisão independente (diff × spec × constitution × gates) com veredito | Editar arquivos; revisar trabalho que ele mesmo produziu |

Regras da hierarquia:
- Subagentes **não delegam** para outros subagentes (sem ferramenta `Agent`). Toda coordenação passa pelo L1.
- Cada subagente devolve um **relatório estruturado**: `Status` (concluído / bloqueado / parcial), `Mudanças` (arquivos), `Evidências` (comandos rodados + resultado), `Pendências` (`⚠️ A definir`), `Próximo passo sugerido`.
- O escopo de escrita de cada papel é travado por hook (`guard_scope.py`). Se um subagente precisa sair do escopo, ele **reporta**, não contorna.
- Delegue quando: a tarefa é paralelizável (`[P]` em tasks.md), consome muito contexto (exploração grande, suíte de testes extensa) ou exige olhar independente (review). Mudança pequena e localizada: o L1 faz direto.
- Quem implementou não revisa. Revisão final de fase sempre pelo `reviewer` (ou `/harness-review`).

## 2. Fluxo SDD (GitHub Spec Kit)

**Opcional por projeto**: com `[speckit] enabled = false` em `.harness/harness.toml`, pule esta seção. O critério de aceite vem do pedido do L0 e dos ADRs, e o reviewer devolve o relatório na resposta em vez de gravar em `specs/`. TDD, gates, review, ADR e checkpoint continuam valendo.

Com Spec Kit, feature nova ou mudança de comportamento **sempre** passa pelo fluxo. Exceções (sem spec): typo, rename mecânico, bump de dependência aprovado, fix de bug com teste de regressão em ≤ ~20 linhas — mesmo assim com teste.

1. `/speckit-constitution` — só na criação do projeto ou em emenda aprovada pelo L0.
2. `/speckit-specify <o quê e por quê>` — comportamento e valor, sem stack. Lacunas viram `[NEEDS CLARIFICATION: ...]` (máx. 3 no spec); nunca preencha com suposição.
3. `/speckit-clarify` — obrigatório se houver `[NEEDS CLARIFICATION]`. Pergunte ao L0 e registre as respostas no spec.
4. `/speckit-plan <stack e restrições>` — o hook `before_plan` roda a detecção de stack; o plan usa as ferramentas de teste **reais** do ambiente. O `architect` revisa o plan (Constitution Check + fronteiras) antes de seguir.
5. `/speckit-tasks` — tasks organizadas em **phases** (Setup → Foundational → uma phase por user story → Polish). Testes são sempre incluídos (constitution: Test-First).
6. `/speckit-analyze` — consistência spec × plan × tasks antes de implementar.
7. `/speckit-implement Phase N` — **uma phase por vez**. Ao fim de cada phase: gates `full` → `/harness-review` → `/harness-checkpoint` → commit. Só então a próxima phase.
8. `/speckit-converge` — ao final, para encontrar trabalho remanescente; repetir implement/converge até `Converged`.
9. Fim da feature: `/harness-gates mutation` nos módulos da feature e ADRs das decisões relevantes.

Decisões que surgirem no meio do caminho: se mudam spec/plan, **pare**, atualize o artefato (com aprovação do L0 quando alterar escopo) e só então continue. Código nunca diverge da spec silenciosamente.

## 3. Testes e qualidade

- **TDD**: RED (teste falhando pelo motivo certo) → GREEN (mínimo para passar) → REFACTOR (com testes verdes). Commits pequenos.
- **Pirâmide**: maioria unit (rápidos, sem I/O) → integration (I/O real: banco/fila via Testcontainers, sem mock de infraestrutura) → e2e (poucos, fluxos críticos da spec).
- **Convenções**: Python usa markers `integration` e `e2e` do pytest; Java usa `*Test` (surefire), `*IT` (failsafe) e profile `e2e`.
- **Gates** (`python3 .harness/scripts/gates.py`, thresholds em `.harness/harness.toml`):
  - `quick` (Stop hook): unit + complexidade dos arquivos alterados.
  - `full` (fim de phase): unit, integration, e2e, cobertura de linhas, complexidade, arquitetura.
  - `mutation` (fim de feature/módulos críticos): mutation score.
- Resultado `INCONCLUSIVO` (exit 3) = nenhum gate executou; não é aprovação.
- Gate em `SKIP` por ferramenta ausente não é sucesso: reporte e proponha a ferramenta via `/harness-detect` (o L0 aprova antes de instalar).
- Nunca "faça passar" desativando teste (`skip`, `xfail`, `@Disabled`), baixando threshold ou capturando exceção genérica. Isso exige aprovação explícita do L0 com justificativa.
- Complexidade ciclomática acima do limite: refatore; exceção só com justificativa no `plan.md` (Complexity Tracking).

## 4. Memória e contexto

Camadas (da mais estável para a mais volátil):
1. `.specify/memory/constitution.md` — princípios. Muda raramente, com versão.
2. `CLAUDE.md` + `.claude/rules/` — como trabalhar neste projeto (comandos, convenções, arquitetura).
3. `specs/<NNN-feature>/` — o quê/como/tasks da feature. Fonte da verdade do escopo.
4. `.harness/memory/` (versionado): `progress.md` (estado atual + próximo passo), `decisions/ADR-*.md` (decisões), `lessons.md` (armadilhas aprendidas).
5. `.claude/agent-memory/<agente>/` — aprendizados de cada subagente (padrões recorrentes de review, testes frágeis...).
6. `.harness/cache/` (não versionado) — stack detectada, relatórios de gate, arquivos tocados, snapshot pré-compactação.

Protocolo:
- O hook de SessionStart injeta stack, feature ativa, progresso e último gate. Confie nele para se orientar; leia os artefatos citados antes de agir.
- `/harness-checkpoint` ao fim de cada phase, antes de `/clear`, ao trocar de assunto e quando o contexto estiver alto. `progress.md` descreve **estado**, não histórico (histórico está no git).
- Decisão arquitetural ou de produto tomada → `/harness-adr`. ADR aceito é imutável; mudança = novo ADR que o substitui.
- Descobriu uma armadilha (bug de ambiente, comportamento inesperado de lib, teste flaky)? Registre em `lessons.md` em 1–2 linhas.
- Higiene de contexto: um projeto, um escopo. Não traga itens de outros projetos para specs, backlog ou memória deste.

## 5. Guardrails (o que esperar)

- Hooks bloqueiam: `sudo`, `rm -r` em alvos críticos, `curl | sh`, `git push --force`, `--no-verify`, leitura de segredos, segredos hardcoded em arquivos, edição de `.git/` e `.env`.
- Hooks pedem confirmação: reescrita de histórico git, descarte de alterações, SQL destrutivo, publicação, remoção de volumes Docker, desativação de testes, alteração de ADR aceito.
- Permissões pedem confirmação: dependências (pyproject/pom/package.json, `uv add`...), migrations, `git push`, Docker, e arquivos de governança (CLAUDE.md, settings, hooks, agents, harness.toml, constitution).
- Ao receber `deny` de um hook, **não tente rotas alternativas** para o mesmo efeito: explique ao usuário o que precisa e por quê.

## 6. Comunicação

- PT-BR com termos técnicos em inglês. Direto e conciso, com profundidade técnica.
- Specs, plans, tasks, ADRs e progress em PT-BR.
- Ponto não decidido: marque `⚠️ A definir` (fora das specs) ou `[NEEDS CLARIFICATION: ...]` (nas specs) e pergunte. Não decida unilateralmente.
- Ao reportar, diferencie o que foi **verificado** (comando rodado, saída observada) do que é **inferido**.
