---
paths:
  - "**/*.java"
  - "**/*.kt"
  - "**/pom.xml"
  - "**/build.gradle*"
---

# Java / Spring

- Java 21. Use o wrapper (`./mvnw`) quando existir; build tool detectado em `.harness/cache/stack.json`.
- Pacote raiz: `dev.gabrielevaristo.<plataforma>.<contexto>` (salvo definição diferente no CLAUDE.md do projeto).
- Fronteiras (monólito modular): o **Use Case nunca** gerencia transação nem publica evento — isso é responsabilidade exclusiva da **Facade**. Controllers usam DTOs explícitos, nunca Views/Commands crus. Verifique com ArchUnit e/ou `ApplicationModules.of(App.class).verify()` (Spring Modulith).
- Testes: JUnit 5 + AssertJ + Mockito para unit (`*Test`); `*IT` via failsafe com Testcontainers (`@ServiceConnection` no Spring Boot) para integração; profile `e2e` para ponta a ponta. Slices (`@WebMvcTest`, `@DataJpaTest`) antes de `@SpringBootTest` completo.
- Mock apenas de portas/colaboradores do próprio domínio — nunca de JPA/Kafka/HTTP client em teste de integração.
- Migrations Flyway são imutáveis depois de aplicadas: mudança = nova migration (`V<n>__descricao.sql`). Criar migration pede confirmação.
- Dependências e plugins novos só com aprovação (editar `pom.xml` pede confirmação); prefira gerenciar versões via BOM/`dependencyManagement`.
- Mutation: PIT (`pitest-maven` + `pitest-junit5-plugin`), com `outputFormats` XML para o gate ler. Complexidade oficial: PMD `CyclomaticComplexity`.
