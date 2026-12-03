---
name: harness-detect
description: Detecta a stack do projeto e avalia as ferramentas de teste/qualidade do ambiente (unit, integração, e2e, cobertura, mutação, complexidade, arquitetura), propondo as que faltam para aprovação. Use ao iniciar ou adotar um projeto, antes do /speckit-plan, quando um quality gate ficar em SKIP por ferramenta ausente, ou quando perguntarem que testes o projeto suporta.
argument-hint: "[report]  (report = só diagnóstico, sem propor instalação)"
---

# Detectar stack e ferramentas de teste

## 1. Diagnóstico
Rode:
```bash
python3 .harness/scripts/detect_stack.py --markdown
```
O script lê manifests (pyproject/requirements, pom.xml, build.gradle, package.json — raiz e subdiretórios de 1 nível), dependências declaradas, plugins, markers/profiles e o ambiente (Docker, JDK, uv...). Grava `.harness/cache/stack.json`. Ele **não instala nada**.

Apresente ao usuário, de forma enxuta: stack(s) e frameworks, tabela de capacidades por categoria (✅ ready, 🟦 builtin, 🟡 partial, ❌ missing) e o ambiente relevante (ex.: Docker parado impede Testcontainers).

Se o argumento for `report` (ex.: chamado pelo hook `before_plan` do Spec Kit): pare aqui e resuma em 3–6 linhas o que o `plan.md` deve assumir na seção *Technical Context → Testing* (ferramentas reais por nível e lacunas). Não proponha instalação nesse modo.

## 2. Propor (nunca instalar sem aprovação)
Para cada recomendação do relatório:
- Explique em 1 linha o ganho concreto para **este** projeto (ex.: "o Stop hook fica rápido porque ITs saem do `mvn test`").
- Descarte o que não faz sentido agora (YAGNI): ex.: e2e de UI num serviço sem UI, mutação num protótipo descartável. Diga por que descartou.
- Pergunte com `AskUserQuestion` (multiSelect) quais adotar. Ofereça "nenhuma agora" como opção.

## 3. Aplicar o que foi aprovado
- **Versões**: não use versão de memória. Consulte a versão estável atual (PyPI / Maven Central / npm) via WebSearch/WebFetch e diga qual escolheu e a fonte.
- Python: use o gerenciador detectado (`uv add --dev ...`, `poetry add --group dev ...`). Configure o que a ferramenta precisa (ex.: `[tool.pytest.ini_options].markers`, `[tool.mutmut] source_paths`).
- Maven/Gradle: edite o build (pede confirmação) — plugins com configuração mínima para o gate ler os relatórios (PIT com `outputFormats` XML + `timestampedReports=false`; JaCoCo com `report` no `verify`; PMD com regra `CyclomaticComplexity`).
- Ferramenta que depende de Docker com Docker indisponível: aplique, mas avise que os testes de integração vão falhar até o Docker subir.
- Depois de aplicar: rode de novo o diagnóstico e `python3 .harness/scripts/gates.py --level full` para provar que as novas capacidades funcionam. Reporte o resultado real.
- Atualize a seção **Comandos** do `CLAUDE.md` do projeto com os comandos efetivos (pede confirmação).
- Se alguma decisão relevante saiu disso (ex.: "Testcontainers em vez de H2"), registre com `/harness-adr`.
