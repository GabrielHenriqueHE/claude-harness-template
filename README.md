# 🧰 claude-harness

Harness padrão para projetos pessoais com **Claude Code**: skills, hierarquia de agentes, memória/contexto persistente, SDD com **GitHub Spec Kit**, quality gates de testes (unit, integração, e2e, cobertura, mutação, complexidade ciclomática) e guardrails (hooks + permissions).

> Se você criou este repositório a partir do template, substitua este README pelo do seu projeto depois do bootstrap.

## 🚀 Instalação

**Projeto novo** (GitHub → *Use this template*):
```bash
git clone <seu-novo-repo> && cd <seu-novo-repo>
python3 .harness/install.py --here
```
O primeiro `--here` remove testes, ADRs e CI exclusivos do template, desde que estejam idênticos ao original. Fork renomeado: use `--keep-template-files`. O template é reconhecido pelo remote `origin`: sem ele (download em zip, `git init` novo), configure o `origin` antes do primeiro `--here`, senão esses arquivos ficam no projeto.

**Projeto existente:**
```bash
git clone --depth 1 --branch v0.1.0 https://github.com/GabrielHenriqueHE/claude-harness-template /tmp/claude-harness
python3 /tmp/claude-harness/.harness/install.py /caminho/do/projeto
```

**Atualizar o harness num projeto** (a partir de um clone da versão desejada):
```bash
python3 /tmp/claude-harness/.harness/install.py /caminho/do/projeto --update
```
Arquivos editados localmente, ou que já eram do projeto, são mantidos e listados; `--update --force` os sobrescreve. Tudo o que é sobrescrito ganha cópia em `.harness/cache/backup/`. Downgrade é recusado (`--allow-downgrade` libera), e um salto que pode quebrar o projeto gera aviso. Versione o `.harness/installed.json`: ele guarda a versão e o hash de cada arquivo instalado.

**Sem Spec Kit:** acrescente `--no-speckit`. A escolha fica em `.harness/harness.toml` → `[speckit] enabled`; `--speckit` reativa.

Requisitos: Python ≥ 3.11 e, se usar o Spec Kit, [uv](https://docs.astral.sh/uv/) (via `uvx`; ou `specify` já instalado). Opções: `--no-speckit`, `--speckit-version vX.Y.Z` (padrão `v1.4.5`), `--dry-run`.

O instalador é idempotente e respeita o que é do projeto:

| Propriedade | Arquivos | Comportamento |
|---|---|---|
| harness | rules, agents, skills `harness-*`, hooks, scripts, extensão Spec Kit | criados; atualizados só com `--update` (modificados localmente são mantidos e listados) |
| projeto | `CLAUDE.md`, `.harness/harness.toml`, `.harness/memory/**` | criados só se não existirem |
| merge | `.claude/settings.json` | permissões unidas, hooks do harness substituídos, chaves do projeto preservadas (cópia em `.harness/cache/backup/`) |

Depois, no Claude Code: aceite o diálogo de confiança da pasta (hooks e permissões de projeto só valem depois dele) e rode `/harness-detect`.

## 🗺️ Estrutura

```
CLAUDE.md                         # do projeto (importa a constitution)
.claude/
  settings.json                   # permissions (modo equilibrado) + registro dos hooks
  rules/harness.md                # manual de operação — carregado em toda sessão
  rules/{python,java,tests}.md    # regras por caminho (carregam só ao tocar esses arquivos)
  agents/                         # architect · implementer · test-engineer · reviewer
  skills/harness-*/               # detect · gates · checkpoint · adr · review
  skills/speckit-*/               # gerado pelo Spec Kit (não versionar alterações manuais)
  hooks/                          # guardrails e contexto (Python stdlib)
.specify/                         # Spec Kit (constitution, templates, scripts, extensões)
specs/NNN-feature/                # spec.md · plan.md · tasks.md · reviews/
.harness/
  harness.toml                    # thresholds, níveis de gate, overrides de comando
  memory/                         # progress.md · lessons.md · decisions/ADR-*.md  (versionado)
  scripts/                        # detect_stack.py · gates.py · complexity.py
  speckit-extension/              # liga o fluxo SDD aos gates e à memória
  cache/                          # stack.json, relatórios, arquivos tocados (gitignored)
```

## 1️⃣ Skills

| Skill | Quando |
|---|---|
| `/harness-detect [report]` | Detecta stack e ferramentas de teste; propõe as que faltam (você aprova antes de instalar) |
| `/harness-gates [quick\|full\|mutation]` | Roda os quality gates e faz a triagem das falhas |
| `/harness-checkpoint` | Salva estado em `progress.md` / `lessons.md` (fim de phase, antes de `/clear`) |
| `/harness-adr <título>` | Registra decisão como ADR numerado |
| `/harness-review [escopo]` | Revisão independente pelo subagente `reviewer` (contexto isolado) |
| `/speckit-*` | Fluxo SDD do Spec Kit (constitution, specify, clarify, plan, tasks, analyze, implement, converge, checklist) |

## 2️⃣ Hierarquia de agentes

```
L0  Gabriel ─ aprova spec/plan/constitution, dependências, migrations, push; resolve ⚠️ A definir
 │
L1  Sessão principal = Tech Lead / orquestrador ─ conduz o SDD, delega, integra, roda gates, mantém a memória
 │
L2  architect      (opus)   revisa plan × constitution, ADRs          escreve só em specs/ e .harness/memory/
    implementer    (sonnet) 1 task com TDD até gate quick verde       não toca specs/governança; Stop gate próprio
    test-engineer  (sonnet) estratégia, cobertura, mutantes, flaky    escreve só arquivos de teste
    reviewer       (opus)   revisão independente com veredito         escreve só specs/**/reviews/
```
Subagentes não delegam (sem `Agent`); escopo de escrita travado por `guard_scope.py` no frontmatter; cada um tem memória própria em `.claude/agent-memory/<nome>/` e devolve relatório estruturado.

## 3️⃣ Memória e contexto

| Camada | Onde | Muda |
|---|---|---|
| Princípios | `.specify/memory/constitution.md` | raramente, versionada |
| Como trabalhar | `CLAUDE.md`, `.claude/rules/` | por projeto |
| Escopo da feature | `specs/NNN-*/` | por feature |
| Estado + decisões + lições | `.harness/memory/` | a cada phase |
| Aprendizado por papel | `.claude/agent-memory/<agente>/` | contínuo |
| Efêmero | `.harness/cache/` | por sessão |

Automático: **SessionStart** injeta stack, feature ativa (tasks X/Y, próximas tasks, pontos em aberto), progresso e último gate; **PreCompact** salva snapshot que volta após a compactação.

## 4️⃣ SDD — specs, plans & phases

`/speckit-constitution` → `/speckit-specify` → `/speckit-clarify` → `/speckit-plan` → `/speckit-tasks` → `/speckit-analyze` → `/speckit-implement Phase N` (uma por vez) → `/speckit-converge`.

A extensão `harness` adiciona ao fluxo:
- **before_plan** → `/harness-detect report`: o plan usa as ferramentas de teste reais do ambiente.
- **after_plan** (opcional) → revisão do `architect` + checkpoint.
- **after_tasks** → checkpoint com as phases.
- **after_implement** → gates `full` → `/harness-review` → `mutation` na última phase → checkpoint.

## 5️⃣ Testes e quality gates

`python3 .harness/scripts/gates.py --level quick|full|mutation [--changed] [--only a,b] [--strict] [--json]`

| Gate | Python | Java (Maven) | Gradle / Node |
|---|---|---|---|
| unit | pytest (exclui markers integration/e2e) | `mvn test` | `gradle test` / vitest·jest |
| integration | `pytest -m integration` | `mvn verify` (failsafe `*IT`) | `integrationTest` |
| e2e | `pytest -m e2e` | `mvn verify -Pe2e` | `e2eTest` / playwright·cypress |
| coverage | pytest-cov → JSON | JaCoCo XML | JaCoCo / `--coverage` |
| mutation | mutmut 3 (`mutmut-cicd-stats.json`) | PIT (`mutations.xml`) | gradle-pitest / Stryker |
| complexity | AST embutido (critério do radon) | PMD `CyclomaticComplexity` ou heurística embutida | — / ESLint |
| architecture | import-linter | ArchUnit / Modulith (via testes) | ArchUnit |

Thresholds padrão (`.harness/harness.toml`): cobertura ≥ 80%, mutation ≥ 70%, CC ≤ 10. Gate sem ferramenta = SKIP com dica (`--strict` transforma em falha). Resultado: `APROVADO` (exit 0), `REPROVADO` (exit 1) ou `INCONCLUSIVO` (exit 3, nenhum gate executou). Monorepo simples (stacks em subpastas de 1 nível) é suportado.

## 6️⃣ Guardrails

**Permissions (equilibrado):** `acceptEdits` para código; pergunta antes de dependências, migrations, `git push`, Docker e arquivos de governança; nega leitura de segredos; `bypassPermissions` desabilitado.

**Hooks:**
| Evento | Hook | Faz |
|---|---|---|
| PreToolUse Bash | `guard_bash.py` | nega sudo, `rm -r` crítico, `curl\|sh`, push --force, `--no-verify`, leitura de segredos, `flyway clean`; pergunta em reset --hard, clean, SQL destrutivo, publish, volumes Docker |
| PreToolUse Edit/Write | `guard_files.py` | nega `.git/`, `.env`, segredos hardcoded; pergunta em lockfiles, skip/disable de testes, alteração de ADR aceito |
| PostToolUse Edit/Write | `post_edit.py` | registra arquivo tocado; feedback se a complexidade piorou acima do limite |
| Stop / SubagentStop | `stop_gate.py` | não deixa encerrar com gate quick vermelho no código alterado (1 bloqueio por ciclo) |
| SessionStart / PreCompact | `session_context.py` / `pre_compact.py` | contexto do projeto e snapshot pré-compactação |
| Subagentes | `guard_scope.py` | escopo de escrita por papel |

Guards são *fail-closed*: se um hook de guarda falhar inesperadamente, a ação vira "pedir confirmação" em vez de passar.

## 🧪 Testes do próprio harness
```bash
uv run --no-project --with pytest python -m pytest .harness/tests -q
```

## 🏷️ Versionamento
O harness segue [SemVer](https://semver.org/lang/pt-BR/) ([ADR-0001](.harness/decisions/ADR-0001-versionar-o-template-com-semver.md)); as mudanças ficam no [CHANGELOG](.harness/CHANGELOG.md).

| Bump | Quando | Antes da 1.0.0 |
|---|---|---|
| MAJOR | quebra um projeto no `--update` | MINOR |
| MINOR | adição compatível | MINOR |
| PATCH | correção ou texto | PATCH |

Toda mudança em arquivo distribuído exige bump; a CI reprova sem ele. Depois do bump e antes da tag, cada mudança nova precisa entrar na seção da versão que vai sair (`## [X.Y.Z]` do CHANGELOG, não em `[Unreleased]`); o nível do bump continua sendo julgamento humano.
```bash
# 1. descreva a mudança em [Unreleased] no .harness/CHANGELOG.md
python3 .harness/release.py bump patch   # ou minor / major — não commita nem cria tag
python3 .harness/release.py manifest     # só se mexeu em algo depois do bump
python3 .harness/release.py check
# 2. depois do merge na main: a tag dispara o release
git tag -a vX.Y.Z -m vX.Y.Z && git push origin vX.Y.Z
```

## ⚠️ Limitações conhecidas
- A complexidade Java/Kotlin embutida é **estimativa** (contagem de pontos de decisão por método); para o número oficial, configure PMD.
- Comandos Maven de PIT/JaCoCo/PMD seguem a documentação oficial dos plugins; versões não são fixadas — `/harness-detect` consulta a versão estável atual ao aplicar.
- Hooks e permissões de projeto exigem aceitar o diálogo de confiança da pasta no Claude Code. Em *cloud threads* de projeto do Claude Code, settings de repositório não se aplicam.
- `--update` não remove permissões que saíram do `settings.json` do harness nem atualiza o Spec Kit; `--speckit-version` é ignorado se houver `specify` no PATH.
- Cobertura e mutação em Node executam, mas não são comparadas com os thresholds (ficam como não verificadas).
- Dívida: 14 funções do próprio harness passam do limite de complexidade (as maiores: `check_segment`, em `guard_bash.py`, e `detect_python`, em `detect_stack.py`; também `main`, em `gates.py`, e `stack_summary`, em `session_context.py`). `python3 .harness/scripts/complexity.py .harness/scripts .claude/hooks` lista todas. O analisador ignora `.claude/` e `.harness/` ao varrer a raiz do projeto.
- Regras de permissão por texto não são fronteira de segurança completa (ex.: `/usr/bin/curl`); os hooks cobrem as formas comuns. Para isolamento real, use o sandbox do Claude Code.
