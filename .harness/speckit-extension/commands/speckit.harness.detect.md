---
description: "Diagnóstico de stack e ferramentas de teste para embasar o plan (modo report, sem instalar nada)"
---

# Harness — detecção antes do plan

Execute a skill `/harness-detect report`.

Use o resultado para preencher, no `plan.md`, a seção **Technical Context → Testing** com as ferramentas **realmente disponíveis** por nível (unit, integration, e2e, coverage, mutation, complexity, architecture). Para cada lacuna relevante à feature, registre no plan como `⚠️ A definir: adotar <ferramenta>?` — a adoção é decidida pelo usuário via `/harness-detect`, não durante o plan.
