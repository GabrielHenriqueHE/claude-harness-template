---
paths:
  - "**/*.py"
  - "**/pyproject.toml"
---

# Python

- Python ≥ 3.11, type hints em código público; `from __future__ import annotations` quando ajudar.
- Gerenciador do projeto (uv/poetry/pip) é o detectado em `.harness/cache/stack.json` — use o runner dele (`uv run pytest`, não `pytest` solto) e nunca misture gerenciadores.
- Dependências novas só com aprovação (o `uv add` pede confirmação). Dependência de teste vai no grupo dev (`uv add --dev`).
- Estrutura preferida: `src/<pacote>/` + `tests/` espelhando os módulos. `tests/unit`, `tests/integration`, `tests/e2e` quando a suíte crescer.
- pytest: fixtures em `conftest.py` no nível mais baixo que as usa; `@pytest.mark.integration` / `@pytest.mark.e2e` registrados em `[tool.pytest.ini_options].markers`.
- Integração com banco/fila: Testcontainers (sem mock de driver/ORM). FastAPI: `httpx.AsyncClient` + `ASGITransport` ou `TestClient`. Django: `pytest-django`.
- Erros: exceções específicas do domínio; nunca `except Exception: pass`. Logging estruturado em vez de `print` em código de produção.
- Fronteiras entre camadas/módulos: contratos do `import-linter` quando o projeto tiver mais de uma camada.
