#!/usr/bin/env python3
"""PostToolUse(Edit|Write|MultiEdit): registra arquivos tocados e devolve feedback de complexidade.

- Acrescenta o arquivo em .harness/cache/touched.txt (usado pelo Stop gate e por `gates.py --changed`).
- Se a edição criou/piorou função acima do limite de complexidade, devolve exit 2 (stderr vai para o Claude).
  Violações pré-existentes que não pioraram não geram ruído.
- Opcional: formatação automática (harness.toml → [post_edit] format = true) com ruff para .py.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _hooklib import CODE_SUFFIXES, cache_dir, config, project_dir, read_input, rel  # noqa: E402


def main() -> None:
    payload = read_input()
    ti = payload.get("tool_input") or {}
    path = ti.get("file_path")
    if not path:
        sys.exit(0)
    root = project_dir(payload)
    file = Path(path)
    if file.suffix not in CODE_SUFFIXES or not file.exists():
        sys.exit(0)
    cache = cache_dir(root)

    touched = cache / "touched.txt"
    known = set(touched.read_text().splitlines()) if touched.exists() else set()
    if str(file.resolve()) not in known:
        with touched.open("a", encoding="utf-8") as fh:
            fh.write(str(file.resolve()) + "\n")

    if config(root, "post_edit", "format", False) and file.suffix == ".py" and shutil.which("ruff"):
        subprocess.run(["ruff", "format", "--quiet", str(file)], cwd=root, timeout=30)

    if not config(root, "post_edit", "complexity_feedback", True):
        sys.exit(0)
    sys.path.insert(0, str(root / ".harness" / "scripts"))
    try:
        import complexity as cx
    except ImportError:
        sys.exit(0)
    if file.suffix not in cx.ANALYZERS:
        sys.exit(0)
    limit = int(config(root, "thresholds", "complexity_max", 10))
    blocks = cx.ANALYZERS[file.suffix](file)
    state_file = cache / "complexity-state.json"
    state = json.loads(state_file.read_text()) if state_file.exists() else {}
    key = rel(file, root)
    previous: dict[str, int] = state.get(key, {})
    current = {b.name: b.complexity for b in blocks if b.complexity > limit}
    state[key] = current
    state_file.write_text(json.dumps(state, indent=1))
    worsened = {n: c for n, c in current.items() if c > previous.get(n, 0)}
    if worsened:
        lines = [f"  - {n}: CC={c} (limite {limit}{', antes ' + str(previous[n]) if n in previous else ''})"
                 for n, c in sorted(worsened.items(), key=lambda kv: -kv[1])]
        estimate = " (estimativa heurística)" if file.suffix != ".py" else ""
        print(f"[harness] Complexidade ciclomática acima do limite em {key}{estimate}:\n" + "\n".join(lines) +
              "\nRefatore (extrair função, guard clauses, polimorfismo/tabela de decisão) antes de seguir, "
              "ou registre a exceção justificada no plan.md (Complexity Tracking).", file=sys.stderr)
        sys.exit(2)
    sys.exit(0)


if __name__ == "__main__":
    main()
