---
paths:
  - "tests/**"
  - "test/**"
  - "**/src/test/**"
  - "**/test_*.py"
  - "**/*_test.py"
  - "**/*.test.*"
  - "**/*.spec.*"
---

# Escrevendo testes

- Nome descreve comportamento: `test_rejeita_pedido_sem_itens` / `deveRejeitarPedidoSemItens()`. Um comportamento por teste; Arrange-Act-Assert visível.
- Cada teste rastreia um requisito: cite o ID da spec (`FR-003`, `US1`) no nome, docstring ou `@DisplayName` quando houver.
- Teste o comportamento público, não detalhes de implementação. Asserções específicas (valor exato, exceção exata) — asserções fracas deixam mutantes vivos.
- Determinismo: sem `sleep`, sem relógio/aleatoriedade reais (injete clock/seed), sem ordem implícita entre testes, sem rede externa.
- Dados de teste mínimos e locais ao teste (builders/factories), nada de fixture gigante compartilhada.
- Mutante sobrevivente = asserção faltando ou caso de borda não coberto. Corrija o teste, não o código, a menos que o código esteja errado.
- Nunca desative ou enfraqueça teste para o gate passar (o hook pede aprovação do usuário).
