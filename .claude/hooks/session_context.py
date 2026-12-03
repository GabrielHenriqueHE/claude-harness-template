#!/usr/bin/env python3
"""SessionStart: injeta o estado do projeto (stack, feature ativa, progresso, últimos gates) no contexto.

Roda em startup/resume/clear/compact. Após compactação também inclui o snapshot salvo pelo PreCompact.
Saída limitada (< 10k chars) e factual — é contexto, não instrução.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _hooklib import cache_dir, config, context, project_dir, read_input  # noqa: E402

MANIFESTS = ["pyproject.toml", "requirements.txt", "pom.xml", "build.gradle", "build.gradle.kts", "package.json"]
ICON = {"ready": "✅", "builtin": "🟦", "partial": "🟡", "missing": "❌"}


def stack_summary(root: Path) -> list[str]:
    stack_file = cache_dir(root) / "stack.json"
    manifests = [p for m in MANIFESTS for p in [root / m, *root.glob(f"*/{m}")] if p.exists()]
    stale = not stack_file.exists() or any(m.stat().st_mtime > stack_file.stat().st_mtime for m in manifests)
    script = root / ".harness" / "scripts" / "detect_stack.py"
    if stale and script.exists():
        subprocess.run([sys.executable, str(script), "--root", str(root), "--quiet"], capture_output=True, timeout=60)
    if not stack_file.exists():
        return ["- Stack: não detectada (rode /harness-detect)."]
    data = json.loads(stack_file.read_text(encoding="utf-8"))
    if not data.get("stacks"):
        return ["- Stack: nenhuma reconhecida ainda (projeto vazio?)."]
    out = []
    for s in data["stacks"]:
        caps = " ".join(f"{c}{ICON.get(v['status'], '?')}" for c, v in s["capabilities"].items())
        fw = f" [{', '.join(s.get('frameworks', []))}]" if s.get("frameworks") else ""
        gaps = len(s.get("recommendations", []))
        out.append(f"- Stack `{s['id']}` em `{s['root']}`{fw}: {caps}" + (f" — {gaps} recomendação(ões) pendente(s) em /harness-detect" if gaps else ""))
    return out


def feature_dir_of(root: Path) -> Path | None:
    """Diretório da feature ativa: o de .specify/feature.json ou, na falta, o spec mais recente."""
    fj = root / ".specify" / "feature.json"
    declared = None
    if fj.exists():
        try:
            declared = json.loads(fj.read_text()).get("feature_directory")
        except (json.JSONDecodeError, AttributeError):
            declared = None
    if isinstance(declared, str) and declared.strip() and (root / declared).is_dir():
        return root / declared
    specs = sorted((root / "specs").glob("*/spec.md"), key=lambda p: p.stat().st_mtime) if (root / "specs").exists() else []
    return specs[-1].parent if specs else None


def tasks_summary(tasks: Path) -> list[str]:
    text = tasks.read_text(encoding="utf-8", errors="replace")
    done = len(re.findall(r"^\s*- \[[xX]\]", text, re.M))
    open_tasks = re.findall(r"^\s*- \[ \]\s*(.+)$", text, re.M)
    phase = None
    for line in text.splitlines():
        if line.startswith("## Phase"):
            phase = line[3:].strip()
        if re.match(r"^\s*- \[ \]", line):
            break
    lines = [f"  - Tasks: {done}/{done + len(open_tasks)} concluídas" + (f"; fase atual: {phase}" if phase and open_tasks else "")]
    return lines + [f"  - Próxima: {t[:140]}" for t in open_tasks[:3]]


def active_feature(root: Path) -> list[str]:
    if not config(root, "speckit", "enabled", True):
        return ["- Spec Kit desativado neste projeto (harness.toml → [speckit]): sem specs/; TDD, gates e review continuam valendo."]
    if not (root / ".specify").exists():
        return ["- Spec Kit não inicializado: rode `python3 .harness/install.py --here`."]
    feature_dir = feature_dir_of(root)
    if not feature_dir:
        return ["- Nenhuma feature especificada ainda (comece com /speckit-specify)."]
    rel = feature_dir.relative_to(root).as_posix()
    arts = [f"{n}{'✅' if (feature_dir / f'{n}.md').exists() else '—'}" for n in ["spec", "plan", "tasks"]]
    lines = [f"- Feature ativa: `{rel}` ({' '.join(arts)})"]
    if (feature_dir / "tasks.md").exists():
        lines += tasks_summary(feature_dir / "tasks.md")
    markers = 0
    for f in feature_dir.glob("*.md"):
        t = f.read_text(encoding="utf-8", errors="replace")
        markers += len(re.findall(r"\[NEEDS CLARIFICATION", t)) + t.count("⚠️ A definir")
    if markers:
        lines.append(f"  - {markers} ponto(s) em aberto ([NEEDS CLARIFICATION] / ⚠️ A definir) — resolver com o usuário antes de implementar o que dependem deles.")
    return lines


def progress(root: Path) -> list[str]:
    p = root / ".harness" / "memory" / "progress.md"
    if not p.exists():
        return []
    text = p.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"^## Estado atual\s*$(.*?)(?=^## (?!Estado atual)|\Z)", text, re.M | re.S)
    body = (m.group(1) if m else text).strip()
    lines = [ln for ln in body.splitlines() if ln.strip() and not ln.strip().startswith("<!--")][:30]
    return ["- Progresso (.harness/memory/progress.md):", *[f"  {ln}" for ln in lines]] if lines else []


def last_gates(root: Path) -> list[str]:
    p = root / ".harness" / "cache" / "reports" / "latest.json"
    if not p.exists():
        return []
    d = json.loads(p.read_text(encoding="utf-8"))
    failed = [f"{r['stack']}/{r['gate']}" for r in d["results"] if r["status"] in ("fail", "error")]
    verdict = d.get("label", "INCONCLUSIVO") + (f": {', '.join(failed)}" if failed else "")
    return [f"- Último quality gate: nível {d['level']} em {d['timestamp']} → {verdict}"]


def main() -> None:
    payload = read_input()
    root = project_dir(payload)
    source = payload.get("source", "startup")
    parts = ["## Harness — estado do projeto (gerado automaticamente)"]
    for fn in (stack_summary, active_feature, progress, last_gates):
        try:
            parts += fn(root)
        except Exception as exc:  # contexto é best-effort; nunca quebra a sessão
            parts.append(f"- ({fn.__name__} indisponível: {exc.__class__.__name__})")
    snap = root / ".harness" / "cache" / "compact-snapshot.md"
    if source == "compact" and snap.exists():
        parts += ["", "## Snapshot antes da compactação", snap.read_text(encoding="utf-8")[:3000]]
    lessons = root / ".harness" / "memory" / "lessons.md"
    if lessons.exists() and re.search(r"^\s*- \S", lessons.read_text(encoding="utf-8"), re.M):
        parts.append("- Há lições registradas em .harness/memory/lessons.md — consulte antes de mexer em áreas citadas lá.")
    context("SessionStart", "\n".join(parts))


if __name__ == "__main__":
    main()
