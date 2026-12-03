#!/usr/bin/env python3
"""PreToolUse(Edit|Write|MultiEdit|NotebookEdit): protege caminhos, segredos e a integridade dos testes."""
from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _hooklib import fail_closed, pretool, project_dir, read_input, rel  # noqa: E402

# Padrões de alta confiança → deny
SECRETS_HIGH = [
    (re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----"), "chave privada"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "AWS access key"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}\b"), "token do GitHub"),
    (re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}"), "chave da Anthropic"),
    (re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9]{32,}\b"), "chave da OpenAI"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"), "chave do Google"),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"), "token do Slack"),
    (re.compile(r"\b(?:sk|rk)_live_[A-Za-z0-9]{20,}"), "chave live do Stripe"),
    (re.compile(r"\bgsk_[A-Za-z0-9]{40,}\b"), "chave da Groq"),
]
# Padrão genérico → ask (pode ser fixture de teste)
SECRET_GENERIC = re.compile(
    r"""(?i)\b(api[_-]?key|secret|token|passw(or)?d|private[_-]?key)\b\s*[:=]\s*["'][^"'\s${}]{16,}["']""")
# Marcadores que desativam/focam testes → ask
TEST_WEAKENERS = re.compile(
    r"@pytest\.mark\.(skip|xfail)\b|\bpytest\.skip\(|@unittest\.skip|@Disabled\b|@Ignore\b|"
    r"\b(it|test|describe)\.(skip|only)\(|\bx(it|describe)\(|\bf(it|describe)\(|@Tag\(\"slow\"\)")
LOCKFILES = {"uv.lock", "poetry.lock", "Pipfile.lock", "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "gradle.lockfile"}


def new_text(tool_input: dict) -> tuple[str, str]:
    """(texto novo, texto antigo) da operação."""
    if "content" in tool_input:
        return tool_input.get("content") or "", ""
    if "edits" in tool_input:  # MultiEdit (legado)
        return ("\n".join(e.get("new_string", "") for e in tool_input["edits"]),
                "\n".join(e.get("old_string", "") for e in tool_input["edits"]))
    if "new_source" in tool_input:  # NotebookEdit
        return tool_input.get("new_source") or "", ""
    return tool_input.get("new_string") or "", tool_input.get("old_string") or ""


def main() -> None:
    payload = read_input()
    ti = payload.get("tool_input") or {}
    path = ti.get("file_path") or ti.get("notebook_path") or ""
    if not path:
        sys.exit(0)
    root = project_dir(payload)
    r = rel(path, root)
    name = Path(path).name
    new, old = new_text(ti)

    if r.startswith(".git/") or "/.git/" in r:
        pretool("deny", "não edite o diretório .git diretamente; use comandos git.")
    if re.fullmatch(r"\.env(\.[\w.-]+)?", name) and not re.search(r"\.(example|sample|template|dist)$", name):
        pretool("deny", f"{name} guarda segredos reais. Edite o .env.example e peça ao usuário para preencher o .env.")
    if name in LOCKFILES:
        pretool("ask", f"{name} deve ser gerado pela ferramenta (uv/poetry/npm), não editado à mão.")

    for pattern, label in SECRETS_HIGH:
        if pattern.search(new) and not pattern.search(old):
            pretool("deny", f"conteúdo parece conter {label}. Use variável de ambiente/secret manager e referencie pelo nome.")
    if SECRET_GENERIC.search(new) and not SECRET_GENERIC.search(old):
        pretool("ask", "possível segredo hardcoded (api_key/token/password literal). Confirme se é fixture de teste.")

    added = Counter(m.group(0) for m in TEST_WEAKENERS.finditer(new)) - Counter(m.group(0) for m in TEST_WEAKENERS.finditer(old))
    if added:
        pretool("ask", "a alteração desativa/foca testes (skip/xfail/@Disabled/.only). Isso exige aprovação explícita "
                       "— justifique (ex.: teste flaky com issue aberta) em vez de silenciar falhas.")

    if re.match(r"\.harness/memory/decisions/ADR-\d+", r) and Path(path).exists():
        current = Path(path).read_text(encoding="utf-8", errors="replace")
        accepted = re.search(r"(?im)^\W*status\W*:\W*aceito", current)
        if accepted and not re.search(r"(?i)substitu[ií]do por|superseded", new):
            pretool("ask", "ADR aceito é imutável. Crie um novo ADR que o substitua (só é permitido marcar 'Substituído por').")
    sys.exit(0)


if __name__ == "__main__":
    fail_closed(main)
