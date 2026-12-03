#!/usr/bin/env python3
"""PreToolUse(Edit|Write) no frontmatter de subagentes: restringe onde cada papel pode escrever.

Uso (no frontmatter do agente):
    python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/guard_scope.py" --role architect --allow "specs/**,.harness/memory/**"
    python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/guard_scope.py" --role implementer --deny "specs/**,.specify/**"
Globs relativos à raiz do projeto (`**` cruza diretórios).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _hooklib import fail_closed, matches_any, pretool, project_dir, read_input, rel  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", default="subagente")
    ap.add_argument("--allow", default="")
    ap.add_argument("--deny", default="")
    args = ap.parse_args()
    payload = read_input()
    ti = payload.get("tool_input") or {}
    path = ti.get("file_path") or ti.get("notebook_path")
    if not path:
        sys.exit(0)
    r = rel(path, project_dir(payload))
    allow = [p for p in args.allow.split(",") if p.strip()]
    deny = [p for p in args.deny.split(",") if p.strip()]
    if deny and matches_any(r, deny):
        pretool("deny", f"o papel `{args.role}` não pode alterar `{r}` (fora do escopo: {', '.join(deny)}). "
                        "Devolva a necessidade ao orquestrador no seu relatório.")
    if allow and not matches_any(r, allow):
        pretool("deny", f"o papel `{args.role}` só escreve em {', '.join(allow)}; `{r}` está fora. "
                        "Reporte a mudança necessária ao orquestrador.")
    sys.exit(0)


if __name__ == "__main__":
    fail_closed(main)
