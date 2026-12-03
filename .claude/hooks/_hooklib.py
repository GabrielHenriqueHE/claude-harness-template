"""Utilitários compartilhados pelos hooks do harness (stdlib only, Python >= 3.11)."""
from __future__ import annotations

import json
import os
import re
import sys
import tomllib
from functools import lru_cache
from pathlib import Path
from typing import Any, NoReturn

CODE_SUFFIXES = {".py", ".java", ".kt", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs"}


def read_input() -> dict[str, Any]:
    raw = sys.stdin.read()
    try:
        return json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        return {}


def project_dir(payload: dict[str, Any] | None = None) -> Path:
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env:
        return Path(env).resolve()
    here = Path(__file__).resolve().parents[2]  # .claude/hooks/_hooklib.py -> raiz
    if (here / ".claude").is_dir():
        return here
    return Path((payload or {}).get("cwd") or os.getcwd()).resolve()


def cache_dir(root: Path) -> Path:
    d = root / ".harness" / "cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


@lru_cache(maxsize=1)
def _config(root_str: str) -> dict[str, Any]:
    path = Path(root_str) / ".harness" / "harness.toml"
    if not path.exists():
        return {}
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError:
        return {}


def config(root: Path, section: str, key: str, default: Any) -> Any:
    return _config(str(root)).get(section, {}).get(key, default)


def rel(path: str | Path, root: Path) -> str:
    p = Path(path)
    try:
        return p.resolve().relative_to(root).as_posix()
    except (ValueError, OSError):
        return p.as_posix()


def glob_to_regex(pattern: str) -> re.Pattern[str]:
    """Glob estilo gitignore: `**` cruza diretórios, `*` não cruza `/`."""
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif pattern.startswith("**", i):
            out += ".*"
            i += 2
        elif pattern[i] == "*":
            out += "[^/]*"
            i += 1
        elif pattern[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(pattern[i])
            i += 1
    return re.compile(f"^{out}$")


def matches_any(path: str, patterns: list[str]) -> bool:
    return any(glob_to_regex(p.strip()).match(path) for p in patterns if p.strip())


def pretool(decision: str, reason: str) -> NoReturn:
    """Decisão de PreToolUse: allow | deny | ask. `reason` é mostrado ao Claude (deny) ou ao usuário (ask)."""
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                             "permissionDecision": decision,
                                             "permissionDecisionReason": f"[harness] {reason}"}}, ensure_ascii=False))
    sys.exit(0)


def context(event: str, text: str) -> NoReturn:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text[:9500]}},
                     ensure_ascii=False))
    sys.exit(0)


def fail_closed(main_fn) -> None:
    """Hooks de guarda: erro inesperado não pode virar "liberado". Crash → pede confirmação ao usuário."""
    try:
        main_fn()
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        pretool("ask", f"o guardrail falhou ({exc.__class__.__name__}: {exc}); confirme manualmente esta ação.")
