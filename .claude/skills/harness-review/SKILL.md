---
name: harness-review
description: Dispara a revisão independente do subagente reviewer sobre uma phase ou feature (diff × spec × plan × constitution × quality gates) e devolve veredito com achados. Use ao fim de cada phase do /speckit-implement, antes de commit/PR, ou quando pedirem code review.
argument-hint: "[feature/phase ou base do diff, ex.: 'Phase 3' ou 'main']"
context: fork
agent: reviewer
background: false
---

Revise o trabalho indicado: **$ARGUMENTS** (se vazio: a phase mais recente da feature ativa em `.specify/feature.json`, diff contra o último commit da phase anterior ou `main`).

Contexto atual:
- Branch: !`git branch --show-current 2>/dev/null || echo "(sem git)"`
- Arquivos alterados: !`git status --short 2>/dev/null | head -50 || true`
- Feature ativa: !`cat .specify/feature.json 2>/dev/null || echo "(sem feature.json)"`

Siga integralmente suas instruções de reviewer: rode os gates `full` (ou use `.harness/cache/reports/latest.json` se for posterior ao diff), compare com spec/plan/tasks/constitution, grave o relatório em `specs/<feature>/reviews/phase-<N>.md` (projeto sem Spec Kit: não grave, só devolva na resposta) e devolva veredito + achados com evidência.
