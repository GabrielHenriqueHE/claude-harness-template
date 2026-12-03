#!/usr/bin/env python3
"""Stop / SubagentStop: impede encerrar o turno com código alterado e quality gate rápido vermelho.

- Só age se houver arquivos de código tocados desde a última validação (.harness/cache/touched.txt).
- Roda `gates.py --level quick --changed` (unit + complexidade dos arquivos alterados).
- Falhou → {"decision": "block"} com o motivo (Claude continua e corrige).
- Passou → limpa a lista de tocados.
- Respeita `stop_hook_active` (bloqueia no máximo uma vez por ciclo) e harness.toml → [stop_gate].
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _hooklib import cache_dir, config, project_dir, read_input  # noqa: E402


def notify(text: str) -> None:
    """Aviso ao usuário sem bloquear o turno; encerra o hook."""
    print(json.dumps({"systemMessage": f"[harness] {text}"}, ensure_ascii=False))
    sys.exit(0)


def pending_files(payload: dict) -> tuple[Path, Path] | None:
    """(raiz, touched.txt) quando há código alterado a validar; None quando o gate não se aplica."""
    if payload.get("stop_hook_active"):
        return None
    root = project_dir(payload)
    touched = cache_dir(root) / "touched.txt"
    if not config(root, "stop_gate", "enabled", True) or not touched.exists() or not touched.read_text().strip():
        return None
    return root, touched


def run_quick_gate(root: Path, script: Path) -> dict:
    timeout = int(config(root, "stop_gate", "timeout_seconds", 180))
    try:
        proc = subprocess.run([sys.executable, str(script), "--root", str(root), "--level", "quick", "--changed", "--json"],
                              capture_output=True, text=True, timeout=timeout + 30)
        return json.loads(proc.stdout)
    except subprocess.TimeoutExpired:
        notify(f"quality gate rápido excedeu {timeout}s — rode /harness-gates manualmente.")
    except (json.JSONDecodeError, OSError):  # falha do próprio gate não trava a sessão, mas não passa em silêncio
        notify("o quality gate rápido não executou (harness.toml inválido ou gates.py com erro) — rode /harness-gates quick.")
    raise AssertionError("inalcançável")


def accept(summary: dict, touched: Path) -> None:
    touched.write_text("")
    missing = sorted({f"{r['stack']}/{r['gate']}" for r in summary["results"] if "ausente" in r["detail"]})
    if missing:  # SKIP por ferramenta ausente não é sucesso, mesmo com veredito aprovado
        notify(f"código alterado sem verificação (ferramenta ausente: {', '.join(missing)}) — veja /harness-detect.")
    sys.exit(0)


def main() -> None:
    pending = pending_files(read_input())
    if pending is None:
        sys.exit(0)
    root, touched = pending
    script = root / ".harness" / "scripts" / "gates.py"
    if not script.exists():
        sys.exit(0)
    summary = run_quick_gate(root, script)
    if summary.get("verdict") in ("approved", "inconclusive"):
        accept(summary, touched)
    failed = [r for r in summary["results"] if r["status"] in ("fail", "error")]
    if all(r["status"] == "error" for r in failed):
        notify("quality gate rápido com erro de execução: "
               + "; ".join(f"{r['stack']}/{r['gate']}: {r['detail']}" for r in failed))
    print(json.dumps({"decision": "block", "reason": block_reason(failed)}, ensure_ascii=False))
    sys.exit(0)


def block_reason(failed: list[dict]) -> str:
    details = []
    for r in failed:
        details.append(f"- {r['stack']}/{r['gate']}: {r['detail']}" + (f" (log: {r['log']})" if r.get("log") else ""))
        details += [f"    {ln}" for ln in r.get("tail", [])[-8:]]
    return ("[harness] Quality gate rápido REPROVADO para o código alterado nesta sessão:\n" + "\n".join(details) +
            "\nCorrija antes de encerrar. Se a falha for intencional (fase RED do TDD) ou você precisa de decisão do "
            "usuário, diga isso explicitamente na resposta final.")


if __name__ == "__main__":
    main()
