---
name: harness-checkpoint
description: Salva o estado do trabalho na memória versionada do projeto (.harness/memory/progress.md e lessons.md) para a próxima sessão retomar sem perda de contexto. Use ao fim de cada phase, antes de /clear ou de encerrar, ao trocar de assunto, quando o contexto estiver alto, ou quando pedirem para "salvar o progresso".
argument-hint: "[nota opcional]"
---

# Checkpoint de memória

## Estado bruto
- Branch e mudanças: !`git branch --show-current 2>/dev/null; git status --short 2>/dev/null | head -30 || true`
- Feature ativa: !`cat .specify/feature.json 2>/dev/null || echo "(sem feature.json)"`
- Último gate: !`python3 -c "import json;d=json.load(open('.harness/cache/reports/latest.json'));print(d['level'],d['timestamp'],d.get('label','INCONCLUSIVO'))" 2>/dev/null || echo "(nenhum gate rodado)"`

Nota do usuário: $ARGUMENTS

## O que fazer
1. Leia `.harness/memory/progress.md` e, se houver feature ativa, o `tasks.md` dela (contagem `[X]` vs `[ ]`, phase atual).
2. Reescreva **apenas** a seção `## Estado atual` e as seções abaixo dela no `progress.md`, mantendo o arquivo com **≤ 60 linhas**:
   - **Feature / phase**: `specs/NNN-x` — Phase N (tasks X/Y).
   - **Último gate**: nível, resultado, falhas abertas.
   - **Próximo passo**: 1–3 ações concretas e verificáveis (ex.: "implementar T014 — validação de CPF/CNPJ no cadastro de organizador").
   - **Bloqueios / ⚠️ A definir**: o que depende do Gabriel.
   - **Decisões recentes**: links para ADRs (não repita o conteúdo).
   O progress.md descreve **estado**, não diário. Histórico fica no git; remova o que ficou obsoleto.
3. Lições novas desta sessão (armadilha de ambiente, comportamento inesperado de lib, teste flaky e causa) → acrescente em `.harness/memory/lessons.md`, 1–2 linhas cada, com data. Não registre o que já está no código, nos commits ou no CLAUDE.md.
4. Decisão tomada nesta sessão sem ADR? Crie com `/harness-adr`.
5. Se a phase terminou com gates verdes e review aprovado, sugira o commit (mensagem no padrão Conventional Commits citando a feature/phase). Não faça push.
6. Responda com um resumo de 3–5 linhas do checkpoint.
