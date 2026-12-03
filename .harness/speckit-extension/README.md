# Extensão Spec Kit: harness

Instalada automaticamente por `.harness/install.py`. Registra hooks no fluxo do Spec Kit:

| Hook | Comando | Efeito |
|---|---|---|
| before_plan | speckit.harness.detect | plan usa as ferramentas de teste reais do ambiente |
| after_plan (opcional) | speckit.harness.checkpoint | revisão do architect + checkpoint |
| after_tasks | speckit.harness.checkpoint | progress.md com phases e próximo passo |
| after_implement | speckit.harness.gates | gates full → review → (mutation no fim) → checkpoint |

Reinstalar manualmente: `specify extension add --dev .harness/speckit-extension --force`.
