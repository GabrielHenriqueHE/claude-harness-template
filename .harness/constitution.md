# [PROJECT_NAME] Constitution
<!-- Base do harness. Rode /speckit-constitution para preencher [PROJECT_NAME], datas e ajustar princípios ao projeto. -->

## Core Principles

### I. Spec antes de código
Toda feature ou mudança de comportamento nasce de uma spec (`/speckit-specify`), passa por plan e tasks antes de implementação. Specs descrevem o **quê** e o **porquê**; o plan descreve o **como**. Código nunca diverge da spec em silêncio: divergência = atualizar a spec primeiro (com aprovação do dono do projeto). Exceções sem spec: typo, rename mecânico, bump aprovado de dependência e bug fix pequeno — sempre com teste.

### II. Test-First (NÃO NEGOCIÁVEL)
TDD obrigatório: teste escrito e falhando pelo motivo certo → implementação mínima → refactor com testes verdes. Testes são **sempre** solicitados: toda user story em `tasks.md` inclui suas tarefas de teste antes das de implementação. Pirâmide: maioria unit; integration com infraestrutura real (Testcontainers), sem mock de banco/fila/HTTP de terceiros; poucos e2e cobrindo os fluxos críticos da spec. É proibido desativar ou enfraquecer testes para fazer um gate passar.

### III. YAGNI e simplicidade
Cada phase entrega estritamente o que a spec e a phase seguinte precisam. Nada de abstração "para o futuro", configuração sem uso ou camada sem responsabilidade. Complexidade extra só com justificativa registrada no `plan.md` (Complexity Tracking).

### IV. Decisões explícitas, não suposições
Ponto não decidido é marcado (`[NEEDS CLARIFICATION: ...]` nas specs, `⚠️ A definir` nos demais artefatos) e levado ao dono do projeto. O agente não resolve ambiguidades de produto ou arquitetura unilateralmente. Decisões relevantes viram ADR em `.harness/memory/decisions/`; ADR aceito é imutável.

### V. Fronteiras arquiteturais
As fronteiras definidas no plan (camadas, módulos, contextos) são não negociáveis e verificadas por teste sempre que a stack permitir (ArchUnit, Spring Modulith `verify()`, import-linter). Dependências apontam para o domínio; integração entre módulos apenas por contratos/eventos declarados.

### VI. Qualidade mensurável
Quality gates do harness com thresholds em `.harness/harness.toml` (padrão: cobertura de linhas ≥ 80%, mutation score ≥ 70%, complexidade ciclomática ≤ 10 por função/método). Fim de phase exige gate `full` verde e review independente; fim de feature exige gate `mutation` nos módulos alterados. Gate em SKIP por ferramenta ausente deve ser resolvido ou justificado.

### VII. Higiene de contexto e memória
Cada projeto mantém seu próprio escopo: nada de backlog, decisões ou código de outro projeto. O estado do trabalho vive em `.harness/memory/progress.md` (atualizado a cada phase) e o aprendizado em `lessons.md`, para que qualquer sessão retome sem depender de memória implícita.

## Restrições adicionais
- Segredos nunca em código ou no repositório; apenas variáveis de ambiente/secret manager, documentadas em `.env.example`.
- Dependências novas, migrations, `git push` e alterações de governança (constitution, CLAUDE.md, configs do harness) exigem aprovação explícita do dono do projeto.
- Idioma dos artefatos (specs, plans, tasks, ADRs): PT-BR, com termos técnicos em inglês.
- [STACK_CONSTRAINTS]
<!-- Ex.: Java 21 + Spring Boot; deploy em EC2 com o .jar buildado na pipeline (sem registry). Preencha via /speckit-constitution. -->

## Fluxo de desenvolvimento e quality gates
1. specify → clarify (se houver lacunas) → plan (com revisão do architect) → tasks → analyze → implement **uma phase por vez**.
2. Ao fim de cada phase: gate `full` → review independente (`/harness-review`) → checkpoint (`/harness-checkpoint`) → commit.
3. Ao fim da feature: `/speckit-converge` até "Converged" e gate `mutation`.
4. Commits pequenos, Conventional Commits, referenciando feature/task.

## Governance
Esta constitution prevalece sobre qualquer outra prática do projeto. Emendas exigem aprovação do dono do projeto, versão semântica (MAJOR: remoção/redefinição de princípio; MINOR: princípio/seção nova; PATCH: redação) e registro em ADR quando mudarem a forma de trabalhar. Todo plan passa pelo Constitution Check; toda revisão verifica conformidade. Orientação operacional do dia a dia: `CLAUDE.md` e `.claude/rules/`.

**Version**: 1.0.0 | **Ratified**: [RATIFICATION_DATE] | **Last Amended**: [LAST_AMENDED_DATE]
