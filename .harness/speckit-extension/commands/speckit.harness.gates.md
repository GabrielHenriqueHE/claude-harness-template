---
description: "Quality gates completos ao fim de uma phase, seguidos de review independente e checkpoint"
---

# Harness — fechamento de phase

1. Rode `/harness-gates full`. Se reprovar, faça a triagem conforme a skill (corrigir / delegar ao implementer ou test-engineer) e rode de novo até ficar verde ou até precisar de decisão do usuário.
2. Com gates verdes, rode `/harness-review` para a phase recém-implementada. Achados críticos/importantes voltam para correção antes de seguir.
3. Se esta foi a última phase da feature (Polish concluída ou `/speckit-converge` retornou "Converged"), rode também `/harness-gates mutation` e trate sobreviventes com o `test-engineer`.
4. Rode `/harness-checkpoint` e sugira o commit da phase (sem push).
