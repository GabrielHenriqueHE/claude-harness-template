#!/usr/bin/env python3
"""Quality gates do harness: roda os testes e métricas por stack e compara com os thresholds.

Uso:
    python3 .harness/scripts/gates.py [--level quick|full|mutation] [--only unit,coverage] [--changed] [--json] [--strict]

Níveis (configuráveis em .harness/harness.toml → [gates]):
    quick    → unit + complexity (usado pelo Stop hook)
    full     → unit + integration + e2e + coverage + complexity + architecture (fim de fase / after_implement)
    mutation → mutation testing (lento; rode no fim da feature ou em módulos críticos)

Gate sem ferramenta configurada = SKIP com dica (use /harness-detect). Com --strict, SKIP por ausência vira FAIL.
Exit code: 0 aprovado; 1 reprovado (algum gate falhou); 3 inconclusivo (nenhum gate executou — não é aprovação).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shlex
import subprocess
import sys
import time
import tomllib
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import complexity as cx  # noqa: E402
import detect_stack  # noqa: E402

DEFAULTS: dict[str, Any] = {
    "thresholds": {"coverage_line": 80.0, "mutation_score": 70.0, "complexity_max": 10},
    "gates": {"quick": ["unit", "complexity"],
              "full": ["unit", "integration", "e2e", "coverage", "complexity", "architecture"],
              "mutation": ["mutation"]},
    "timeouts": {"quick": 180, "default": 900, "mutation": 3600},
    "commands": {},
}
CODE_SUFFIXES = {".py", ".java", ".kt", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs"}


@dataclass
class Result:
    stack: str
    gate: str
    status: str  # pass | fail | skip | error
    detail: str = ""
    metric: float | None = None
    threshold: float | None = None
    command: str | None = None
    duration_s: float = 0.0
    log: str | None = None
    tail: list[str] = field(default_factory=list)


# ============================================================================= config
def load_config(root: Path) -> dict[str, Any]:
    cfg = json.loads(json.dumps(DEFAULTS))
    path = root / ".harness" / "harness.toml"
    if path.exists():
        user = tomllib.loads(path.read_text(encoding="utf-8"))
        for key, value in user.items():
            if isinstance(value, dict) and isinstance(cfg.get(key), dict):
                cfg[key].update(value)
            else:
                cfg[key] = value
    return cfg


# ============================================================================= execução
class Runner:
    def __init__(self, root: Path, report_dir: Path, timeout: int) -> None:
        self.root, self.report_dir, self.timeout = root, report_dir, timeout
        self._cache: dict[tuple[str, str], tuple[int, str, float]] = {}
        self._started: dict[tuple[str, str], float] = {}
        self.last_start = 0.0  # início (relógio de parede) da execução que produziu o último resultado

    def run(self, cwd: Path, command: str, label: str) -> tuple[int, str, float, Path]:
        key = (str(cwd), command)
        log = self.report_dir / f"{label}.log"
        if key not in self._cache:  # comandos idênticos (ex.: `mvn verify`) rodam uma vez só
            start = time.monotonic()
            self._started[key] = time.time()
            try:
                # sem .pyc: edições rápidas do agente (mesmo segundo, mesmo tamanho) não podem rodar bytecode velho
                env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
                proc = subprocess.run(command, shell=True, cwd=cwd, capture_output=True, text=True,
                                      timeout=self.timeout, env=env)
                rc, out = proc.returncode, (proc.stdout or "") + (proc.stderr or "")
            except subprocess.TimeoutExpired as exc:
                rc = 124
                out = f"{exc.stdout or ''}{exc.stderr or ''}\n[harness] TIMEOUT após {self.timeout}s"
            self._cache[key] = (rc, out if isinstance(out, str) else out.decode(errors="replace"), time.monotonic() - start)
        rc, out, dur = self._cache[key]
        self.last_start = self._started[key]
        log.write_text(f"$ (cd {cwd} && {command})\n\n{out}", encoding="utf-8")
        return rc, out, dur, log


def tail(text: str, n: int = 25) -> list[str]:
    lines = [ln for ln in text.splitlines() if ln.strip() and "JAVA_TOOL_OPTIONS" not in ln and "_JAVA_OPTIONS" not in ln]
    return lines[-n:]


# ============================================================================= parsers de métricas
# `fresh` descarta relatório de execução anterior: métrica velha não aprova código novo.
def parse_cov_python(path: Path, fresh: Callable[[Path], bool]) -> float | None:
    if not path.exists() or not fresh(path):
        return None
    return float(json.loads(path.read_text())["totals"]["percent_covered"])


def parse_jacoco(base: Path, fresh: Callable[[Path], bool]) -> float | None:
    missed = covered = 0
    found = False
    for xml in base.glob("**/jacoco*.xml"):
        if not fresh(xml) or not {"site", "reports"} & set(xml.relative_to(base).parts):
            continue
        root = ET.parse(xml).getroot()
        for counter in root.findall("counter"):  # contadores do nível <report> (totais do módulo)
            if counter.get("type") == "LINE":
                missed += int(counter.get("missed", 0))
                covered += int(counter.get("covered", 0))
                found = True
    return round(100.0 * covered / (missed + covered), 2) if found and (missed + covered) else None


def parse_mutmut(base: Path, fresh: Callable[[Path], bool]) -> tuple[float | None, str]:
    stats = base / "mutants" / "mutmut-cicd-stats.json"
    if not stats.exists() or not fresh(stats):
        return None, "mutants/mutmut-cicd-stats.json não foi gerado por esta execução"
    d = json.loads(stats.read_text())
    detected = d.get("killed", 0) + d.get("timeout", 0)
    considered = d.get("total", 0) - d.get("skipped", 0)
    if not considered:
        return None, "nenhum mutante gerado"
    return round(100.0 * detected / considered, 2), (
        f"killed={d.get('killed', 0)} survived={d.get('survived', 0)} no_tests={d.get('no_tests', 0)} timeout={d.get('timeout', 0)}")


def _pit_reports(base: Path, fresh: Callable[[Path], bool]) -> list[Path]:
    """Um relatório por módulo: o mais recente, se houver pastas com timestamp."""
    found = [*base.glob("**/pit-reports/**/mutations.xml"), *base.glob("**/pitest/**/mutations.xml")]
    newest: dict[Path, Path] = {}
    for p in sorted((p for p in found if fresh(p)), key=lambda p: p.stat().st_mtime):
        newest[next(a for a in p.parents if a.name in ("pit-reports", "pitest"))] = p
    return list(newest.values())


def parse_pit(base: Path, fresh: Callable[[Path], bool]) -> tuple[float | None, str]:
    reports = _pit_reports(base, fresh)
    if not reports:
        return None, "mutations.xml não foi gerado por esta execução (configure <outputFormats>XML</outputFormats>)"
    statuses: dict[str, int] = {}
    for m in (m for report in reports for m in ET.parse(report).getroot().iter("mutation")):
        statuses[m.get("status", "?")] = statuses.get(m.get("status", "?"), 0) + 1
    considered = sum(v for k, v in statuses.items() if k not in ("NON_VIABLE", "RUN_ERROR"))
    detected = statuses.get("KILLED", 0) + statuses.get("TIMED_OUT", 0) + statuses.get("MEMORY_ERROR", 0)
    if not considered:
        return None, "nenhum mutante considerado"
    return round(100.0 * detected / considered, 2), " ".join(f"{k}={v}" for k, v in sorted(statuses.items()))


def parse_pmd_cyclomatic(base: Path) -> list[str]:
    out = []
    for xml in base.glob("**/target/pmd.xml"):
        root = ET.parse(xml).getroot()
        for f in root.iter():
            if f.tag.endswith("file"):
                for v in f:
                    if v.get("rule") == "CyclomaticComplexity":
                        out.append(f"{f.get('name')}:{v.get('beginline')} {(v.text or '').strip()}")
    return out


# ============================================================================= gates por stack
Evaluation = tuple[str, str, float | None, float | None]


@dataclass
class Ctx:
    root: Path
    stack: dict[str, Any]
    cfg: dict[str, Any]
    runner: Runner
    cache: Path
    changed: list[Path] | None

    @property
    def cwd(self) -> Path:
        return (self.root / self.stack["root"]).resolve()

    @property
    def sid(self) -> str:
        return self.stack["id"] + ("" if self.stack["root"] == "." else f"@{self.stack['root']}")

    def fresh(self, report: Path) -> bool:
        """Relatório gerado pela execução atual. Gradle pula tasks UP-TO-DATE: lá o relatório existente é válido."""
        return self.stack["id"] == "java-gradle" or report.stat().st_mtime >= self.runner.last_start - 0.05

    def capability(self, gate: str) -> dict[str, Any]:
        return self.stack["capabilities"].get(gate, {"status": "missing"})

    def override(self, gate: str) -> str | None:
        return self.cfg.get("commands", {}).get(self.stack["id"], {}).get(gate)

    def exec(self, gate: str, command: str, evaluate: Callable[[int, str], tuple[str, str, float | None, float | None]]) -> Result:
        rc, out, dur, log = self.runner.run(self.cwd, command, f"{self.sid.replace('@', '_').replace('/', '_')}-{gate}")
        status, detail, metric, threshold = evaluate(rc, out)
        return Result(self.sid, gate, status, detail, metric, threshold, command, round(dur, 1), str(log),
                      tail(out) if status in ("fail", "error") else [])


INFRA_PATTERNS = [  # falhas de ambiente, não de código: viram "error" (Stop gate avisa em vez de bloquear)
    (re.compile(r"Could not (?:resolve|transfer) (?:artifact|dependencies|plugin)|PluginResolutionException|"
                r"DependencyResolutionException|Non-resolvable (?:parent|import) POM"), "dependências Maven não resolvidas (rede/repositório)"),
    (re.compile(r"Could not resolve all (?:files|dependencies) for configuration"), "dependências Gradle não resolvidas"),
    (re.compile(r"Could not find a valid Docker environment|Cannot connect to the Docker daemon|"
                r"DockerClientProviderStrategy|docker\.errors\.DockerException"), "Docker indisponível (Testcontainers)"),
    (re.compile(r"Failed to (?:fetch|download)|No solution found when resolving|"
                r"Temporary failure in name resolution|Connection refused"), "falha de rede/resolução de dependências"),
    (re.compile(r"(?:command not found|No such file or directory): ?(?:mvn|gradle|uv|poetry|npx|pytest)|"
                r"(?:mvn|gradle|uv|poetry|npx): (?:command )?not found"), "ferramenta de build não encontrada no PATH"),
]


def infra_failure(out: str) -> str | None:
    return next((label for pattern, label in INFRA_PATTERNS if pattern.search(out)), None)


def by_exit_code(rc: int, out: str) -> tuple[str, str, float | None, float | None]:
    if rc == 124:
        return "error", "timeout", None, None
    if rc != 0 and (infra := infra_failure(out)):
        return "error", f"infraestrutura: {infra}", None, None
    if rc == 5:  # pytest: nenhum teste coletado/selecionado
        return "skip", "nenhum teste selecionado", None, None
    return ("pass", "ok", None, None) if rc == 0 else ("fail", f"exit code {rc}", None, None)


def py_cmds(ctx: Ctx) -> dict[str, str]:
    r = ctx.stack["runner"]
    markers = set(ctx.stack.get("pytest_markers", []))
    excl = " and ".join(f"not {m}" for m in sorted(markers))
    unit = f'{r} pytest -q' + (f' -m "{excl}"' if excl else "")
    cov_target = ",".join(ctx.stack.get("source_dirs") or ["."])
    cov_filter = '-m "not e2e" ' if "e2e" in markers else ""
    cov_json = ctx.cache / f"coverage-{ctx.sid.replace('@', '_').replace('/', '_')}.json"
    return {
        "unit": unit,
        "integration": f"{r} pytest -q -m integration",
        "e2e": f"{r} pytest -q -m e2e",
        "coverage": f"{r} pytest -q {cov_filter}--cov={cov_target} "
                    f"--cov-report=term --cov-report=json:{shlex.quote(str(cov_json))}",
        "mutation": f"{r} mutmut run && {r} mutmut export-cicd-stats",
        "architecture": f"{r} lint-imports",
    }


def jvm_cmds(ctx: Ctx) -> dict[str, str]:
    b = ctx.stack["build_tool"]
    if ctx.stack["id"] == "java-maven":
        return {"unit": f"{b} -B -q test", "integration": f"{b} -B -q verify", "e2e": f"{b} -B -q verify -Pe2e",
                "coverage": f"{b} -B -q verify", "mutation": f"{b} -B -q test-compile org.pitest:pitest-maven:mutationCoverage",
                "complexity": f"{b} -B -q pmd:check"}
    return {"unit": f"{b} test", "integration": f"{b} integrationTest", "e2e": f"{b} e2eTest",
            "coverage": f"{b} test jacocoTestReport", "mutation": f"{b} pitest"}


def node_cmds(ctx: Ctx) -> dict[str, str]:
    tool = ctx.capability("unit").get("tool")
    pm = ctx.stack.get("package_manager", "npm")
    unit = {"vitest": "npx vitest run", "jest": "npx jest"}.get(tool or "", f"{pm} test")
    return {"unit": unit, "coverage": unit + " --coverage",
            "e2e": "npx playwright test" if ctx.capability("e2e").get("tool") == "playwright" else "npx cypress run",
            "mutation": "npx stryker run"}


def not_compared(rc: int, out: str) -> Evaluation:
    """Stack cujo relatório o harness não lê: executar sem erro não prova o threshold."""
    if rc != 0:
        return by_exit_code(rc, out)
    return "skip", "executou, mas o harness não compara esta stack com o threshold", None, None


def coverage_eval(ctx: Ctx) -> Callable[[int, str], Evaluation]:
    sid, minimum = ctx.stack["id"], ctx.cfg["thresholds"]["coverage_line"]

    def evaluate(rc: int, out: str) -> Evaluation:
        if rc in (5, 124) or (rc != 0 and infra_failure(out)):
            return by_exit_code(rc, out)
        if sid == "python":
            pct = parse_cov_python(ctx.cache / f"coverage-{ctx.sid.replace('@', '_').replace('/', '_')}.json", ctx.fresh)
        else:
            pct = parse_jacoco(ctx.cwd, ctx.fresh)
        if rc != 0:
            return "fail", f"testes falharam (exit {rc})", pct, minimum
        if pct is None:
            return "error", "relatório de cobertura não foi gerado por esta execução", None, minimum
        return ("pass" if pct >= minimum else "fail"), f"linhas {pct:.1f}% (mín {minimum}%)", pct, minimum

    return evaluate


def mutation_eval(ctx: Ctx) -> Callable[[int, str], Evaluation]:
    sid, minimum = ctx.stack["id"], ctx.cfg["thresholds"]["mutation_score"]

    def evaluate(rc: int, out: str) -> Evaluation:
        if rc == 124 or (rc != 0 and infra_failure(out)):
            return by_exit_code(rc, out)
        score, info = (parse_mutmut if sid == "python" else parse_pit)(ctx.cwd, ctx.fresh)
        if rc != 0:
            return "fail", f"mutation testing falhou (exit {rc})" + (f" — {info}" if score is not None else ""), score, minimum
        if score is None:
            return "error", info, None, minimum
        return ("pass" if score >= minimum else "fail"), f"score {score:.1f}% (mín {minimum}%) — {info}", score, minimum

    return evaluate


def evaluator(ctx: Ctx, name: str) -> Callable[[int, str], Evaluation]:
    if name not in ("coverage", "mutation"):
        return by_exit_code
    if ctx.stack["id"] != "python" and not ctx.stack["id"].startswith("java"):
        return not_compared
    return coverage_eval(ctx) if name == "coverage" else mutation_eval(ctx)


def stack_cmds(ctx: Ctx) -> dict[str, str]:
    if ctx.stack["id"] == "python":
        return py_cmds(ctx)
    return jvm_cmds(ctx) if ctx.stack["id"].startswith("java") else node_cmds(ctx)


def gate(ctx: Ctx, name: str) -> Result:
    cap = ctx.capability(name)
    override = ctx.override(name)
    if override == "":
        return Result(ctx.sid, name, "skip", "desativado em harness.toml")
    if name == "complexity":
        return complexity_gate(ctx, override)
    if cap["status"] == "missing" and not override:
        return Result(ctx.sid, name, "skip", "ferramenta ausente — veja /harness-detect")
    if name == "architecture" and ctx.stack["id"].startswith("java"):
        return Result(ctx.sid, name, "skip", f"{cap.get('tool')} roda junto com os testes unitários")
    command = override or stack_cmds(ctx).get(name)
    if not command:
        return Result(ctx.sid, name, "skip", "sem comando para esta stack — defina em [commands] no harness.toml")
    return ctx.exec(name, command, evaluator(ctx, name))


TEST_DIRS = {"tests", "test"}


def in_tests(ctx: Ctx, path: Path) -> bool:
    return bool(set(path.relative_to(ctx.cwd).parts) & TEST_DIRS)  # relativo: o caminho até o projeto não conta


def is_analyzable(ctx: Ctx, path: Path) -> bool:
    return path.suffix in cx.ANALYZERS and path.is_relative_to(ctx.cwd) and not in_tests(ctx, path)


def complexity_targets(ctx: Ctx) -> list[str]:
    if ctx.changed is not None:
        return [str(p) for p in ctx.changed if is_analyzable(ctx, p)]
    if ctx.stack["id"] == "python":
        return [str(ctx.cwd / d) for d in ctx.stack.get("source_dirs", [])] or [str(ctx.cwd)]
    mains = [str(p) for p in ctx.cwd.glob("**/src/main") if "target" not in p.relative_to(ctx.cwd).parts]
    return mains or [str(ctx.cwd)]


def pmd_gate(ctx: Ctx, limit: int) -> Result:
    def evaluate(rc: int, out: str) -> Evaluation:
        viol = parse_pmd_cyclomatic(ctx.cwd)
        if rc == 0 and not viol:
            return "pass", "PMD sem violações de CyclomaticComplexity", None, limit
        return "fail", "; ".join(viol[:5]) or f"pmd:check exit {rc}", None, limit
    return ctx.exec("complexity", jvm_cmds(ctx)["complexity"], evaluate)


def builtin_complexity(ctx: Ctx, limit: int) -> Result:
    targets = complexity_targets(ctx)
    if not targets:
        return Result(ctx.sid, "complexity", "skip", "nenhum arquivo de código alterado")
    start = time.monotonic()
    files = [str(f) for f in cx.iter_files(targets) if not in_tests(ctx, f)]
    if broken := cx.unparsable(files):
        names = ", ".join(Path(f).name for f in broken[:5])
        return Result(ctx.sid, "complexity", "error", f"erro de sintaxe, não analisado(s): {names}", None, limit)
    blocks = cx.analyze(files)
    if not blocks:
        return Result(ctx.sid, "complexity", "skip", "nenhuma função para analisar")
    return complexity_result(ctx, blocks, limit, round(time.monotonic() - start, 1))


def complexity_result(ctx: Ctx, blocks: list[cx.Block], limit: int, duration: float) -> Result:
    over = sorted((b for b in blocks if b.complexity > limit), key=lambda b: -b.complexity)
    worst = max(b.complexity for b in blocks)
    estimate = " (estimativa heurística)" if any(b.method == "heuristic" for b in blocks) else ""
    if over:
        items = "; ".join(f"{Path(b.file).name}:{b.line} {b.name}={b.complexity}" for b in over[:5])
        return Result(ctx.sid, "complexity", "fail", f"{len(over)} acima de {limit}{estimate}: {items}", worst, limit, duration_s=duration)
    return Result(ctx.sid, "complexity", "pass", f"{len(blocks)} funções, máx CC={worst} (limite {limit}){estimate}",
                  worst, limit, duration_s=duration)


def complexity_gate(ctx: Ctx, override: str | None) -> Result:
    limit = int(ctx.cfg["thresholds"]["complexity_max"])
    sid = ctx.stack["id"]
    if override:
        return ctx.exec("complexity", override, by_exit_code)
    if sid == "java-maven" and ctx.capability("complexity")["status"] == "ready" and ctx.changed is None:
        return pmd_gate(ctx, limit)
    if sid == "node":
        return Result(ctx.sid, "complexity", "skip", "use a regra `complexity` do ESLint")
    return builtin_complexity(ctx, limit)


# ============================================================================= arquivos alterados
def changed_files(root: Path) -> list[Path]:
    files: set[Path] = set()
    touched = root / ".harness" / "cache" / "touched.txt"
    if touched.exists():
        files |= {Path(line.strip()) for line in touched.read_text().splitlines() if line.strip()}
    try:
        out = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=root,
                             capture_output=True, text=True, timeout=15)
        if out.returncode == 0:
            for line in out.stdout.splitlines():
                path = line[3:].split(" -> ")[-1].strip('"')
                files.add((root / path).resolve())
    except (OSError, subprocess.SubprocessError):
        pass
    def relevant(p: Path) -> bool:  # ignora o próprio harness, venvs, builds e gerados
        try:
            parts = set(p.relative_to(root).parts)
        except ValueError:
            return False
        return p.suffix in CODE_SUFFIXES and p.exists() and not parts & cx.SKIP_DIRS
    return sorted(p for p in files if relevant(p))


# ============================================================================= veredito
EXIT_CODES = {"approved": 0, "rejected": 1, "inconclusive": 3}


def verdict_of(results: list[Result]) -> str:
    statuses = {r.status for r in results}
    if statuses & {"fail", "error"}:
        return "rejected"
    return "approved" if "pass" in statuses else "inconclusive"


def verdict_label(verdict: str, results: list[Result]) -> str:
    if verdict == "rejected":
        return f"REPROVADO ({sum(r.status in ('fail', 'error') for r in results)} gate(s))"
    if verdict == "inconclusive":
        return "INCONCLUSIVO (nenhum gate executado)"
    skipped = sum(r.status == "skip" for r in results)
    return "APROVADO" + (f" ({skipped} não verificado(s))" if skipped else "")


# ============================================================================= main
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=".")
    ap.add_argument("--level", default="full", choices=["quick", "full", "mutation"])
    ap.add_argument("--only", help="lista de gates separados por vírgula (sobrepõe o nível)")
    ap.add_argument("--changed", action="store_true", help="só stacks com arquivos alterados; complexidade só nesses arquivos")
    ap.add_argument("--strict", action="store_true", help="gate sem ferramenta conta como falha")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve()
    cfg = load_config(root)
    report = detect_stack.detect(root, with_env=False)
    cache = root / ".harness" / "cache"
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    report_dir = cache / "reports" / stamp
    report_dir.mkdir(parents=True, exist_ok=True)
    timeout = cfg["timeouts"].get(args.level, cfg["timeouts"]["default"])
    runner = Runner(root, report_dir, int(timeout))
    gates = [g.strip() for g in args.only.split(",")] if args.only else cfg["gates"][args.level]
    changed = changed_files(root) if args.changed else None

    results: list[Result] = []
    for stack in report["stacks"]:
        ctx = Ctx(root, stack, cfg, runner, cache, changed)
        if changed is not None and not any(p.is_relative_to(ctx.cwd) for p in changed):
            continue
        for g in gates:
            r = gate(ctx, g)
            if args.strict and r.status == "skip" and "ausente" in r.detail:
                r.status = "fail"
            results.append(r)
    if not report["stacks"]:
        results.append(Result("-", "-", "skip", "nenhuma stack detectada"))

    verdict = verdict_of(results)
    summary = {"level": args.level, "changed_only": args.changed, "timestamp": stamp, "verdict": verdict, "label": verdict_label(verdict, results),
               "passed": verdict == "approved", "results": [asdict(r) for r in results]}
    (report_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (cache / "reports" / "latest.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        icon = {"pass": "✅", "fail": "❌", "skip": "⏭️ ", "error": "💥"}
        print(f"Quality gates — nível {args.level}{' (alterados)' if args.changed else ''}")
        print(f"{'stack':<22} {'gate':<13} status  detalhe")
        for r in results:
            print(f"{r.stack:<22} {r.gate:<13} {icon[r.status]}  {r.detail}" + (f"  [{r.duration_s}s]" if r.duration_s else ""))
            for line in r.tail[-12:]:
                print(f"{'':<38}│ {line}")
        print(f"\nResultado: {verdict_label(verdict, results)} — logs em {report_dir}")
    return EXIT_CODES[verdict]


if __name__ == "__main__":
    sys.exit(main())
