#!/usr/bin/env python3
"""Detecta stack(s), ferramentas de teste/qualidade declaradas e disponíveis, e gera recomendações.

Não instala nada. Escreve `.harness/cache/stack.json` e imprime um resumo.

Uso:
    python3 .harness/scripts/detect_stack.py [--root DIR] [--json | --markdown] [--quiet]

Categorias avaliadas por stack: unit, integration, e2e, coverage, mutation, complexity, architecture.
Status: ready (pronto p/ rodar), partial (existe mas falta configuração), missing (ausente), builtin (analisador do harness).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

HARNESS_DIR = Path(__file__).resolve().parents[1]
CATEGORIES = ["unit", "integration", "e2e", "coverage", "mutation", "complexity", "architecture"]
IGNORED_DIRS = {".git", ".venv", "venv", "node_modules", "target", "build", "dist", ".harness", ".specify",
                ".claude", "mutants", "__pycache__", ".idea", ".vscode"}
VERIFY_NOTE = "(confira a versão estável atual no registry)"


# ============================================================================= helpers
def _version(cmd: list[str]) -> str | None:
    exe = shutil.which(cmd[0])
    if not exe:
        return None
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        text = "\n".join(line for line in ((out.stdout or "") + "\n" + (out.stderr or "")).splitlines()
                          if not line.startswith(("Picked up", "NOTE: Picked up")))  # ruído de JAVA_TOOL_OPTIONS
        version = re.search(r"(?<![\d.])v?(\d+(?:\.\d+)+)", text)
        return version.group(1) if version else "available"
    except (OSError, subprocess.SubprocessError):
        return "available"


def environment() -> dict[str, Any]:
    docker = None
    if shutil.which("docker"):
        try:
            ok = subprocess.run(["docker", "info"], capture_output=True, timeout=10).returncode == 0
            docker = "running" if ok else "installed (daemon indisponível)"
        except (OSError, subprocess.SubprocessError):
            docker = "installed (daemon indisponível)"
    return {
        "python": sys.version.split()[0],
        "uv": _version(["uv", "--version"]),
        "poetry": _version(["poetry", "--version"]),
        "java": _version(["java", "-version"]),
        "mvn": _version(["mvn", "-v"]),
        "gradle": _version(["gradle", "--version"]),
        "node": _version(["node", "--version"]),
        "docker": docker,
        "git": _version(["git", "--version"]),
    }


def _norm(name: str) -> str:
    return re.split(r"[\s\[<>=!~;@(]", name.strip(), maxsplit=1)[0].lower().replace("_", "-")


def candidate_roots(root: Path) -> list[Path]:
    """Raiz + subdiretórios de 1 nível (monorepo simples: backend/, frontend/, services/x)."""
    roots = [root]
    for child in sorted(root.iterdir()):
        if child.is_dir() and child.name not in IGNORED_DIRS and not child.name.startswith("."):
            roots.append(child)
    return roots


def rel(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root)) or "."
    except ValueError:
        return str(path)


def cap(status: str, tool: str | None = None, note: str = "") -> dict[str, Any]:
    return {"status": status, "tool": tool, "note": note}


def rec(category: str, tool: str, why: str, how: str, requires: list[str] | None = None) -> dict[str, Any]:
    return {"category": category, "tool": tool, "why": why, "how": how, "requires": requires or []}


# ============================================================================= Python
def detect_python(root: Path) -> dict[str, Any] | None:
    pyproject = root / "pyproject.toml"
    reqs = sorted(root.glob("requirements*.txt")) + sorted((root / "requirements").glob("*.txt"))
    manifests = [p for p in [pyproject, root / "setup.cfg", root / "setup.py", root / "Pipfile"] if p.exists()] + reqs
    if not manifests:
        return None

    data: dict[str, Any] = {}
    if pyproject.exists():
        try:
            data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError:
            data = {}

    deps: set[str] = set()
    project = data.get("project", {})
    deps |= {_norm(d) for d in project.get("dependencies", [])}
    for group in project.get("optional-dependencies", {}).values():
        deps |= {_norm(d) for d in group}
    for group in data.get("dependency-groups", {}).values():  # PEP 735 (uv add --dev)
        deps |= {_norm(d) for d in group if isinstance(d, str)}
    poetry = data.get("tool", {}).get("poetry", {})
    deps |= {_norm(d) for d in poetry.get("dependencies", {})}
    deps |= {_norm(d) for d in poetry.get("dev-dependencies", {})}
    for grp in poetry.get("group", {}).values():
        deps |= {_norm(d) for d in grp.get("dependencies", {})}
    for req in reqs:
        for line in req.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line and not line.startswith(("#", "-")):
                deps.add(_norm(line))

    if (root / "uv.lock").exists() or "uv" in data.get("tool", {}):
        pm, runner = "uv", "uv run"
    elif (root / "poetry.lock").exists() or poetry:
        pm, runner = "poetry", "poetry run"
    elif (root / "Pipfile").exists():
        pm, runner = "pipenv", "pipenv run"
    else:
        pm, runner = "pip", ("python3 -m" if shutil.which("python3") else "python -m")

    venv_bins = [root / ".venv" / "bin", root / "venv" / "bin", root / ".venv" / "Scripts"]

    def available(binary: str) -> bool:
        return any((b / binary).exists() for b in venv_bins) or shutil.which(binary) is not None

    def has(pkg: str, binary: str | None = None) -> bool:
        return pkg in deps or (binary is not None and available(binary))

    tools = {
        "pytest": has("pytest", "pytest"), "pytest-cov": "pytest-cov" in deps, "coverage": has("coverage", "coverage"),
        "hypothesis": "hypothesis" in deps, "mutmut": has("mutmut", "mutmut"), "cosmic-ray": "cosmic-ray" in deps,
        "radon": has("radon", "radon"), "xenon": has("xenon", "xenon"), "ruff": has("ruff", "ruff"),
        "testcontainers": any(d.startswith("testcontainers") for d in deps),
        "playwright": "playwright" in deps or "pytest-playwright" in deps, "httpx": "httpx" in deps,
        "pytest-django": "pytest-django" in deps, "pytest-asyncio": "pytest-asyncio" in deps,
        "import-linter": has("import-linter", "lint-imports"), "pytest-bdd": "pytest-bdd" in deps,
    }
    frameworks = [f for f in ["fastapi", "django", "flask", "streamlit", "textual", "torch", "sqlalchemy",
                              "psycopg", "psycopg2", "asyncpg", "pydantic", "celery", "kafka-python", "aiokafka"]
                  if f in deps or f"{f}-binary" in deps]

    # markers do pytest
    ini = data.get("tool", {}).get("pytest", {}).get("ini_options", {})
    marker_text = " ".join(ini.get("markers", []))
    for f in ["pytest.ini", "setup.cfg", "tox.ini"]:
        if (root / f).exists():
            marker_text += (root / f).read_text(encoding="utf-8", errors="replace")
    conftests = list(root.glob("conftest.py")) + list(root.glob("tests/conftest.py"))
    marker_text += " ".join(c.read_text(encoding="utf-8", errors="replace") for c in conftests)
    markers = {m for m in ["integration", "e2e"] if re.search(rf"\b{m}\b", marker_text)}

    mutmut_cfg = "mutmut" in data.get("tool", {}) or (
        (root / "setup.cfg").exists() and "[mutmut]" in (root / "setup.cfg").read_text(encoding="utf-8", errors="replace"))
    src_dirs = [d for d in ["src", "app", root.name.replace("-", "_")] if (root / d).is_dir()]
    test_dirs = [d for d in ["tests", "test"] if (root / d).is_dir()]

    caps: dict[str, Any] = {}
    recs: list[dict[str, Any]] = []
    has_db = any(f in frameworks for f in ["sqlalchemy", "psycopg", "psycopg2", "asyncpg", "django"])

    # unit
    if tools["pytest"]:
        caps["unit"] = cap("ready", "pytest")
    else:
        caps["unit"] = cap("missing")
        recs.append(rec("unit", "pytest", "Runner padrão de testes em Python; base de todos os outros gates.",
                        _py_add(pm, "pytest", dev=True)))
    # integration
    if tools["pytest"] and "integration" in markers:
        caps["integration"] = cap("ready", "pytest -m integration")
    else:
        caps["integration"] = cap("partial" if tools["pytest"] else "missing", "pytest",
                                  "registre o marker `integration` e marque os testes com @pytest.mark.integration")
        recs.append(rec("integration", "pytest markers", "Separar testes de integração permite rodar unit rápido no Stop hook.",
                        '[tool.pytest.ini_options]\nmarkers = ["integration: testes com I/O real", "e2e: fluxo ponta a ponta"]'))
    if has_db and not tools["testcontainers"]:
        recs.append(rec("integration", "testcontainers", "Banco real e descartável nos testes de integração (sem mocks de DB).",
                        _py_add(pm, "testcontainers[postgres]", dev=True), ["docker"]))
    # e2e
    if tools["pytest"] and "e2e" in markers:
        caps["e2e"] = cap("ready", "pytest -m e2e")
    else:
        caps["e2e"] = cap("missing", None, "nenhum marker/suite e2e detectado")
        if "fastapi" in frameworks:
            recs.append(rec("e2e", "httpx + TestClient/ASGITransport", "E2E de API sem subir servidor; combine com testcontainers para o banco.",
                            _py_add(pm, "httpx", dev=True)))
        if "streamlit" in frameworks:
            recs.append(rec("e2e", "streamlit.testing.v1.AppTest", "Testa o app Streamlit headless (sem browser). Confirme a API na doc da sua versão do Streamlit.",
                            "from streamlit.testing.v1 import AppTest  # já vem com streamlit"))
        if "textual" in frameworks:
            recs.append(rec("e2e", "Textual Pilot (App.run_test)", "Simula teclas/cliques na TUI de forma headless.",
                            _py_add(pm, "pytest-asyncio", dev=True) + "  # async with app.run_test() as pilot: ..."))
        if "django" in frameworks:
            recs.append(rec("e2e", "pytest-django + pytest-playwright", "Fluxos de UI reais contra live_server.",
                            _py_add(pm, "pytest-django pytest-playwright", dev=True)))
        if not any(f in frameworks for f in ["fastapi", "streamlit", "textual", "django"]):
            recs.append(rec("e2e", "pytest (marker e2e)", "Teste o fluxo completo pela interface pública (CLI/API) com @pytest.mark.e2e.",
                            "registrar marker `e2e` (ver recomendação de markers)"))
    # coverage
    if tools["pytest-cov"]:
        caps["coverage"] = cap("ready", "pytest-cov")
    else:
        caps["coverage"] = cap("missing")
        recs.append(rec("coverage", "pytest-cov", "Mede cobertura de linhas para o gate de cobertura.", _py_add(pm, "pytest-cov", dev=True)))
    # mutation
    if tools["mutmut"]:
        caps["mutation"] = cap("ready" if mutmut_cfg else "partial", "mutmut",
                               "" if mutmut_cfg else "adicione [tool.mutmut] source_paths no pyproject.toml")
    elif tools["cosmic-ray"]:
        caps["mutation"] = cap("partial", "cosmic-ray", "gate automático do harness suporta mutmut; cosmic-ray roda manualmente")
    else:
        caps["mutation"] = cap("missing")
        recs.append(rec("mutation", "mutmut", "Mede se os testes realmente detectam bugs (mutation score).",
                        _py_add(pm, "mutmut", dev=True) + f'\n[tool.mutmut]\nsource_paths = ["{src_dirs[0] if src_dirs else "src"}"]'))
    # complexity
    caps["complexity"] = cap("builtin", "radon" if tools["radon"] else "harness-ast",
                             "analisador AST embutido (critério do radon)")
    # architecture
    if tools["import-linter"]:
        caps["architecture"] = cap("ready", "import-linter")
    else:
        caps["architecture"] = cap("missing")
        recs.append(rec("architecture", "import-linter", "Trava fronteiras entre camadas/módulos (equivalente ao ArchUnit).",
                        _py_add(pm, "import-linter", dev=True) + "  # contratos em [tool.importlinter]"))

    return {
        "id": "python", "root": ".", "manifests": [m.name for m in manifests], "package_manager": pm,
        "runner": runner, "frameworks": frameworks, "source_dirs": src_dirs, "test_dirs": test_dirs,
        "pytest_markers": sorted(markers), "tools": tools, "capabilities": caps, "recommendations": recs,
    }


def _py_add(pm: str, pkgs: str, dev: bool) -> str:
    if pm == "uv":
        return f"uv add {'--dev ' if dev else ''}{pkgs}"
    if pm == "poetry":
        return f"poetry add {'--group dev ' if dev else ''}{pkgs}"
    return f"pip install {pkgs}  # e registre em requirements-dev.txt"


# ============================================================================= Java (Maven)
def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1]


def _pom_info(pom: Path) -> dict[str, Any]:
    info: dict[str, Any] = {"deps": set(), "plugins": {}, "profiles": set(), "modules": [], "parent": None}
    try:
        tree = ET.parse(pom)
    except ET.ParseError:
        return info
    root = tree.getroot()
    for el in root.iter():
        el.tag = _strip_ns(el.tag)

    def coords(node: ET.Element) -> str:
        return f"{node.findtext('groupId', '').strip()}:{node.findtext('artifactId', '').strip()}"

    parent = root.find("parent")
    if parent is not None:
        info["parent"] = coords(parent)
    for dep in root.iter("dependency"):
        info["deps"].add(coords(dep))
    for plugin in root.iter("plugin"):
        plugin_deps = {coords(d) for d in plugin.iter("dependency")}
        info["plugins"][plugin.findtext("artifactId", "").strip()] = {
            "deps": plugin_deps, "text": ET.tostring(plugin, encoding="unicode")}
    for profile in root.iter("profile"):
        pid = profile.findtext("id", "").strip()
        if pid:
            info["profiles"].add(pid)
    info["modules"] = [m.text.strip() for m in root.iter("module") if m.text]
    return info


def detect_maven(root: Path) -> dict[str, Any] | None:
    pom = root / "pom.xml"
    if not pom.exists():
        return None
    info = _pom_info(pom)
    deps, plugins, profiles = set(info["deps"]), dict(info["plugins"]), set(info["profiles"])
    for module in info["modules"]:  # agrega módulos (monólito modular / multi-módulo)
        child = root / module / "pom.xml"
        if child.exists():
            ci = _pom_info(child)
            deps |= ci["deps"]
            plugins.update(ci["plugins"])
            profiles |= ci["profiles"]
    artifacts = {d.split(":", 1)[1] for d in deps}
    parent = info["parent"] or ""
    spring_boot = "spring-boot-starter-parent" in parent or any(a.startswith("spring-boot-starter") for a in artifacts)
    boot_test = "spring-boot-starter-test" in artifacts  # inclui JUnit 5, Mockito, AssertJ

    def art(prefix: str) -> bool:
        return any(a.startswith(prefix) for a in artifacts)

    tools = {
        "junit5": art("junit-jupiter") or boot_test, "mockito": art("mockito") or boot_test,
        "assertj": art("assertj") or boot_test, "testcontainers": any(d.startswith("org.testcontainers:") for d in deps),
        "archunit": art("archunit"), "rest-assured": art("rest-assured"), "playwright": any("playwright" in d for d in deps),
        "selenium": art("selenium"), "cucumber": art("cucumber"), "spring-modulith-test": art("spring-modulith-starter-test"),
        "surefire": "maven-surefire-plugin" in plugins or True,  # surefire é implícito no lifecycle
        "failsafe": "maven-failsafe-plugin" in plugins, "jacoco": "jacoco-maven-plugin" in plugins,
        "pitest": "pitest-maven" in plugins,
        "pitest-junit5": any("pitest-junit5-plugin" in d for p in plugins.values() for d in p["deps"]),
        "pmd": "maven-pmd-plugin" in plugins,
        "pmd-cyclomatic": "CyclomaticComplexity" in plugins.get("maven-pmd-plugin", {}).get("text", "")
        or any("CyclomaticComplexity" in p.read_text(errors="replace") for p in root.glob("**/pmd*.xml")
               if not set(p.parts) & IGNORED_DIRS),
        "checkstyle": "maven-checkstyle-plugin" in plugins, "spotbugs": "spotbugs-maven-plugin" in plugins,
    }
    frameworks = [f for f, ok in [("spring-boot", spring_boot), ("spring-modulith", art("spring-modulith")),
                                  ("spring-kafka", art("spring-kafka")), ("flyway", art("flyway")),
                                  ("postgresql", art("postgresql")), ("spring-data-jpa", art("spring-boot-starter-data-jpa"))] if ok]
    mvn = "./mvnw" if (root / "mvnw").exists() else "mvn"
    caps: dict[str, Any] = {}
    recs: list[dict[str, Any]] = []

    caps["unit"] = cap("ready" if tools["junit5"] else "missing", "JUnit 5 (surefire)" if tools["junit5"] else None)
    if not tools["junit5"]:
        recs.append(rec("unit", "junit-jupiter (+ mockito, assertj)", "Base de testes unitários.",
                        "<dependency> org.junit.jupiter:junit-jupiter (scope test) — " + VERIFY_NOTE))
    if tools["failsafe"]:
        caps["integration"] = cap("ready", "failsafe (*IT)")
    else:
        caps["integration"] = cap("partial" if tools["testcontainers"] else "missing", "surefire",
                                  "sem failsafe: ITs rodam junto com unit (Stop hook fica lento)")
        recs.append(rec("integration", "maven-failsafe-plugin", "Separa *IT (integração) dos unitários; `mvn verify` roda ambos.",
                        "plugin org.apache.maven.plugins:maven-failsafe-plugin com goals integration-test/verify — " + VERIFY_NOTE))
    if not tools["testcontainers"] and any(f in frameworks for f in ["postgresql", "spring-data-jpa", "spring-kafka", "flyway"]):
        recs.append(rec("integration", "Testcontainers", "Postgres/Kafka reais e descartáveis nos ITs (com @ServiceConnection no Spring Boot).",
                        "org.testcontainers:junit-jupiter + módulos (postgresql, kafka) — " + VERIFY_NOTE, ["docker"]))
    if "e2e" in profiles:
        caps["e2e"] = cap("ready", "profile e2e")
    else:
        caps["e2e"] = cap("missing", None, "nenhum profile `e2e` no pom")
        recs.append(rec("e2e", "profile Maven `e2e` + REST Assured" + (" / Playwright Java" if not tools["playwright"] else ""),
                        "Fluxos ponta a ponta contra a aplicação rodando (@SpringBootTest(webEnvironment=RANDOM_PORT)).",
                        "<profile><id>e2e</id> com failsafe incluindo **/*E2E.java — " + VERIFY_NOTE))
    caps["coverage"] = cap("ready" if tools["jacoco"] else "missing", "JaCoCo" if tools["jacoco"] else None,
                           "" if tools["jacoco"] else "")
    if not tools["jacoco"]:
        recs.append(rec("coverage", "jacoco-maven-plugin", "Cobertura de linhas; o gate lê target/site/jacoco/jacoco.xml.",
                        "goals prepare-agent + report (phase verify) — " + VERIFY_NOTE))
    if tools["pitest"]:
        ok = tools["pitest-junit5"] or not tools["junit5"]
        caps["mutation"] = cap("ready" if ok else "partial", "PIT",
                               "" if ok else "falta org.pitest:pitest-junit5-plugin como dependência do plugin (JUnit 5)")
    else:
        caps["mutation"] = cap("missing")
        recs.append(rec("mutation", "pitest-maven + pitest-junit5-plugin", "Mutation testing; o gate lê target/pit-reports/**/mutations.xml.",
                        "plugin org.pitest:pitest-maven com <outputFormats>XML,HTML</outputFormats> e <timestampedReports>false</timestampedReports>; "
                        "dependência do plugin org.pitest:pitest-junit5-plugin — " + VERIFY_NOTE))
    if tools["pmd"] and tools["pmd-cyclomatic"]:
        caps["complexity"] = cap("ready", "PMD CyclomaticComplexity")
    else:
        caps["complexity"] = cap("builtin", "harness-heuristic", "estimativa embutida; PMD dá o número oficial")
        recs.append(rec("complexity", "maven-pmd-plugin (CyclomaticComplexity)", "Complexidade ciclomática oficial por método.",
                        "ruleset com category/java/design.xml/CyclomaticComplexity (methodReportLevel=10) — " + VERIFY_NOTE))
    if tools["archunit"] or tools["spring-modulith-test"]:
        caps["architecture"] = cap("ready", "ArchUnit" if tools["archunit"] else "Spring Modulith verify()",
                                   "roda junto com os testes unitários")
    else:
        caps["architecture"] = cap("missing")
        recs.append(rec("architecture", "ArchUnit" + (" / ApplicationModules.verify()" if "spring-modulith" in frameworks else ""),
                        "Trava fronteiras (Facade x Use Case, módulos, camadas) como teste.",
                        "com.tngtech.archunit:archunit-junit5 (scope test) — " + VERIFY_NOTE))

    return {
        "id": "java-maven", "root": ".", "manifests": ["pom.xml"], "build_tool": mvn, "frameworks": frameworks,
        "modules": info["modules"], "profiles": sorted(profiles), "tools": tools, "capabilities": caps,
        "recommendations": recs,
    }


# ============================================================================= Java/Kotlin (Gradle)
def detect_gradle(root: Path) -> dict[str, Any] | None:
    files = [p for p in [root / "build.gradle", root / "build.gradle.kts"] if p.exists()]
    if not files:
        return None
    text = "\n".join(f.read_text(encoding="utf-8", errors="replace") for f in files)
    for sub in root.glob("*/build.gradle*"):
        text += "\n" + sub.read_text(encoding="utf-8", errors="replace")
    g = "./gradlew" if (root / "gradlew").exists() else "gradle"
    tools = {
        "junit5": "junit-jupiter" in text or "useJUnitPlatform" in text or "spring-boot-starter-test" in text,
        "testcontainers": "testcontainers" in text, "archunit": "archunit" in text, "jacoco": "jacoco" in text,
        "pitest": "info.solidsoft.pitest" in text, "pmd": re.search(r"\bpmd\b", text) is not None,
        "integrationTest": "integrationTest" in text, "e2e": "e2eTest" in text,
    }
    caps = {
        "unit": cap("ready" if tools["junit5"] else "missing", "gradle test"),
        "integration": cap("ready" if tools["integrationTest"] else "missing", "integrationTest"),
        "e2e": cap("ready" if tools["e2e"] else "missing", "e2eTest"),
        "coverage": cap("ready" if tools["jacoco"] else "missing", "JaCoCo"),
        "mutation": cap("ready" if tools["pitest"] else "missing", "gradle-pitest-plugin"),
        "complexity": cap("builtin", "harness-heuristic"),
        "architecture": cap("ready" if tools["archunit"] else "missing", "ArchUnit"),
    }
    recs = [rec(c, t, w, h) for c, t, w, h in [
        ("integration", "JVM Test Suites (integrationTest)", "Separa integração dos unitários.", "testing { suites { integrationTest(JvmTestSuite) } } — " + VERIFY_NOTE),
        ("mutation", "info.solidsoft.pitest", "Mutation testing com PIT no Gradle.", "plugins { id 'info.solidsoft.pitest' } — " + VERIFY_NOTE),
        ("coverage", "jacoco", "Cobertura de linhas.", "plugins { id 'jacoco' }"),
        ("architecture", "ArchUnit", "Fronteiras como teste.", "testImplementation 'com.tngtech.archunit:archunit-junit5' — " + VERIFY_NOTE),
    ] if caps[c]["status"] == "missing"]
    return {"id": "java-gradle", "root": ".", "manifests": [f.name for f in files], "build_tool": g, "frameworks": [],
            "tools": tools, "capabilities": caps, "recommendations": recs}


# ============================================================================= Node
def detect_node(root: Path) -> dict[str, Any] | None:
    pkg = root / "package.json"
    if not pkg.exists():
        return None
    try:
        data = json.loads(pkg.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        data = {}
    deps = set(data.get("dependencies", {})) | set(data.get("devDependencies", {}))
    scripts = data.get("scripts", {})
    pm = "pnpm" if (root / "pnpm-lock.yaml").exists() else "yarn" if (root / "yarn.lock").exists() else "npm"
    tools = {"vitest": "vitest" in deps, "jest": "jest" in deps, "playwright": "@playwright/test" in deps,
             "cypress": "cypress" in deps, "stryker": "@stryker-mutator/core" in deps, "eslint": "eslint" in deps,
             "test-script": "test" in scripts}
    unit_tool = "vitest" if tools["vitest"] else "jest" if tools["jest"] else ("npm test" if tools["test-script"] else None)
    caps = {
        "unit": cap("ready" if unit_tool else "missing", unit_tool),
        "integration": cap("missing", None, "convencione um diretório/arquivo *.int.test.*"),
        "e2e": cap("ready" if tools["playwright"] or tools["cypress"] else "missing",
                   "playwright" if tools["playwright"] else "cypress" if tools["cypress"] else None),
        "coverage": cap("ready" if unit_tool in ("vitest", "jest") else "missing", unit_tool),
        "mutation": cap("ready" if tools["stryker"] else "missing", "stryker" if tools["stryker"] else None),
        "complexity": cap("partial" if tools["eslint"] else "missing", "eslint", "habilite a regra `complexity`"),
        "architecture": cap("missing"),
    }
    recs = []
    if not unit_tool:
        recs.append(rec("unit", "vitest", "Runner rápido de testes.", f"{pm} add -D vitest"))
    if caps["e2e"]["status"] == "missing":
        recs.append(rec("e2e", "@playwright/test", "E2E de UI real.", f"{pm} add -D @playwright/test"))
    if not tools["stryker"]:
        recs.append(rec("mutation", "StrykerJS", "Mutation testing.", f"{pm} add -D @stryker-mutator/core"))
    return {"id": "node", "root": ".", "manifests": ["package.json"], "package_manager": pm, "frameworks": [],
            "tools": tools, "capabilities": caps, "recommendations": recs}


DETECTORS = [detect_python, detect_maven, detect_gradle, detect_node]


# ============================================================================= main
def detect(root: Path, with_env: bool = True) -> dict[str, Any]:
    root = root.resolve()
    stacks = []
    for candidate in candidate_roots(root):
        for detector in DETECTORS:
            found = detector(candidate)
            if found:
                found["root"] = rel(candidate, root)
                stacks.append(found)
    # sub-módulos Maven já agregados no pom raiz: evita duplicar
    maven_modules = {f"{s['root']}/{m}".lstrip("./") for s in stacks if s["id"] == "java-maven" for m in s.get("modules", [])}
    stacks = [s for s in stacks if not (s["id"] == "java-maven" and s["root"] in maven_modules)]
    env = environment() if with_env else {}
    for s in stacks:  # avisos de ambiente
        for r in s["recommendations"]:
            if with_env and "docker" in r["requires"] and env["docker"] != "running":
                r["warning"] = f"requer Docker (atual: {env['docker'] or 'não encontrado'})"
    version = (HARNESS_DIR / "VERSION").read_text().strip() if (HARNESS_DIR / "VERSION").exists() else "dev"
    return {"generated_at": dt.datetime.now().isoformat(timespec="seconds"), "harness_version": version,
            "project_root": str(root), "environment": env, "stacks": stacks}


def to_markdown(report: dict[str, Any]) -> str:
    lines = ["# Stack detectada", ""]
    env = report["environment"]
    lines.append("**Ambiente:** " + ", ".join(f"{k}={v or '✗'}" for k, v in env.items()))
    if not report["stacks"]:
        lines += ["", "Nenhuma stack reconhecida (pyproject/requirements, pom.xml, build.gradle, package.json)."]
    icon = {"ready": "✅", "builtin": "🟦", "partial": "🟡", "missing": "❌"}
    for s in report["stacks"]:
        fw = ", ".join(s.get("frameworks", [])) or "—"
        lines += ["", f"## {s['id']} (`{s['root']}`) — frameworks: {fw}", "",
                  "| Categoria | Status | Ferramenta | Nota |", "|---|---|---|---|"]
        for c in CATEGORIES:
            cp = s["capabilities"].get(c, cap("missing"))
            lines.append(f"| {c} | {icon.get(cp['status'], '?')} {cp['status']} | {cp.get('tool') or '—'} | {cp.get('note') or ''} |")
        if s["recommendations"]:
            lines += ["", "**Recomendações (não aplicadas — exigem sua aprovação):**"]
            for i, r in enumerate(s["recommendations"], 1):
                warn = f" ⚠️ {r['warning']}" if r.get("warning") else ""
                lines.append(f"{i}. [{r['category']}] **{r['tool']}** — {r['why']}{warn}\n   `{r['how'].splitlines()[0]}`")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=".")
    fmt = ap.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true")
    fmt.add_argument("--markdown", action="store_true")
    ap.add_argument("--quiet", action="store_true", help="só grava o cache")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    report = detect(root)
    cache = root / ".harness" / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    (cache / "stack.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=list), encoding="utf-8")
    if args.quiet:
        return 0
    print(json.dumps(report, ensure_ascii=False, indent=2, default=list) if args.json else to_markdown(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
