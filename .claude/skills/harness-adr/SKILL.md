---
name: harness-adr
description: Registra uma decisão arquitetural ou de produto como ADR numerado em .harness/memory/decisions/. Use quando uma decisão relevante for tomada ou proposta (escolha de tecnologia, padrão, fronteira, trade-off, mudança de abordagem) ou quando pedirem para documentar uma decisão.
argument-hint: "<título da decisão>"
---

# Novo ADR

Título: $ARGUMENTS

ADRs existentes: !`ls .harness/memory/decisions/ 2>/dev/null || true`

1. Próximo número = maior `ADR-NNNN` existente + 1 (4 dígitos). Arquivo: `.harness/memory/decisions/ADR-NNNN-<slug-kebab-case>.md`, copiando a estrutura de `ADR-0000-template.md`.
2. Preencha com o que foi **efetivamente discutido** nesta sessão ou nos artefatos (spec/plan/research). Não invente alternativas que ninguém considerou; se faltar informação, marque `⚠️ A definir`.
3. Status inicial: `Proposto`. Só o Gabriel muda para `Aceito` (ou diga explicitamente que ele já aceitou nesta conversa, citando a mensagem).
4. Se substitui um ADR anterior: no novo, `Substitui: ADR-XXXX`; no antigo, altere **apenas** a linha de status para `Substituído por ADR-NNNN` (ADR aceito é imutável — o hook pede confirmação).
5. Referencie o ADR onde ele importa: `plan.md` da feature (se aplicável) e seção "Decisões recentes" do `progress.md`.
