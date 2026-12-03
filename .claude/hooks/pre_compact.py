#!/usr/bin/env python3
"""PreCompact: salva um snapshot mínimo (arquivos tocados, feature ativa) antes da compactação.

O SessionStart(source=compact) reinjeta esse snapshot, evitando que a compactação "esqueça"
em quais arquivos a sessão estava trabalhando. A memória durável continua sendo o progress.md
(atualizado via /harness-checkpoint).
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _hooklib import cache_dir, project_dir, read_input, rel  # noqa: E402


def main() -> None:
    payload = read_input()
    root = project_dir(payload)
    cache = cache_dir(root)
    touched = cache / "touched.txt"
    files = [rel(p, root) for p in touched.read_text().splitlines()] if touched.exists() else []
    feature = ""
    fj = root / ".specify" / "feature.json"
    if fj.exists():
        try:
            feature = json.loads(fj.read_text()).get("feature_directory", "")
        except json.JSONDecodeError:
            pass
    lines = [f"- Compactação ({payload.get('trigger', '?')}) em {dt.datetime.now().isoformat(timespec='minutes')}",
             f"- Feature ativa: {feature or '—'}",
             "- Arquivos de código alterados e ainda não validados pelo quality gate:" if files else "- Nenhum arquivo pendente de validação.",
             *[f"  - {f}" for f in files[-40:]],
             "- Se houve decisões ou progresso relevante antes da compactação e o progress.md não foi atualizado, rode /harness-checkpoint."]
    (cache / "compact-snapshot.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    sys.exit(0)


if __name__ == "__main__":
    main()
