"""Veredito dos gates: nada executado não é aprovação."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def gates(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-B", str(root / ".harness/scripts/gates.py"), "--root", str(root), *args],
                          cwd=root, capture_output=True, text=True, timeout=120)


def hook(root: Path, name: str, payload: dict) -> str:
    return subprocess.run([sys.executable, str(root / ".claude/hooks" / name)], input=json.dumps(payload),
                          capture_output=True, text=True, env={**os.environ, "CLAUDE_PROJECT_DIR": str(root)}).stdout


def test_sem_stack_o_resultado_e_inconclusivo(installed: Path) -> None:
    out = gates(installed, "--level", "full")
    assert out.returncode == 3 and "INCONCLUSIVO" in out.stdout and "APROVADO" not in out.stdout
    latest = json.loads((installed / ".harness/cache/reports/latest.json").read_text())
    assert latest["verdict"] == "inconclusive" and latest["passed"] is False


def test_so_skips_e_inconclusivo(installed: Path) -> None:
    (installed / "package.json").write_text("{}")  # node sem ferramentas
    assert gates(installed, "--only", "mutation,complexity").returncode == 3


def test_aprovado_lista_gates_nao_verificados(installed: Path) -> None:
    (installed / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "0.1.0"\n')
    (installed / "app.py").write_text("def f():\n    return 1\n")
    out = gates(installed, "--only", "complexity,mutation")
    assert out.returncode == 0 and "APROVADO" in out.stdout and "(1 não verificado(s))" in out.stdout


def test_stop_gate_nao_trava_nem_faz_ruido_quando_inconclusivo(installed: Path) -> None:
    script = installed / "solto.py"
    script.write_text("x = 1\n")
    touched = installed / ".harness/cache/touched.txt"
    touched.write_text(str(script) + "\n")
    assert hook(installed, "stop_gate.py", {"stop_hook_active": False}).strip() == ""
    assert touched.read_text() == ""


def test_contexto_da_sessao_mostra_inconclusivo(installed: Path) -> None:
    gates(installed, "--level", "full")
    assert "INCONCLUSIVO" in hook(installed, "session_context.py", {})


# ---------------------------------------------------------------- revisão v0.1.0: falso APROVADO
PYPROJECT = '[project]\nname = "x"\nversion = "0.1.0"\n'
COMPLEXA = "def f(x):\n" + "".join(f"    if x == {i}:\n        return {i}\n" for i in range(15)) + "    return -1\n"


def python_project(root: Path, code: str | None = "def f():\n    return 1\n", commands: str = "") -> None:
    (root / "pyproject.toml").write_text(PYPROJECT)
    if code is not None:
        (root / "app.py").write_text(code)
    if commands:
        toml = root / ".harness/harness.toml"
        toml.write_text(toml.read_text() + f"\n[commands.python]\n{commands}\n")


def test_complexidade_sem_funcoes_nao_aprova(installed: Path) -> None:
    python_project(installed, code=None)
    assert gates(installed, "--only", "complexity").returncode == 3


def test_complexidade_com_erro_de_sintaxe_nao_aprova(installed: Path) -> None:
    python_project(installed, code="def f(:\n")
    out = gates(installed, "--only", "complexity")
    assert out.returncode == 1 and "app.py" in out.stdout


def test_complexidade_independe_do_caminho_do_projeto(installed: Path, tmp_path: Path) -> None:
    for pasta in ("test", "build"):
        destino = tmp_path / pasta / "proj"
        destino.parent.mkdir()
        import shutil
        shutil.copytree(installed, destino)
        python_project(destino, code=COMPLEXA)
        assert gates(destino, "--only", "complexity").returncode == 1, pasta


def old(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    os.utime(path, (1_000_000_000, 1_000_000_000))


MUTMUT_OK = json.dumps({"killed": 10, "total": 10})


def test_mutacao_que_falha_nao_aprova_com_relatorio_antigo(installed: Path) -> None:
    python_project(installed, commands='mutation = "echo BOOM; exit 1"')
    old(installed / "mutants/mutmut-cicd-stats.json", MUTMUT_OK)
    assert gates(installed, "--only", "mutation").returncode == 1


def test_mutacao_que_falha_nao_aprova_nem_com_relatorio_novo(installed: Path) -> None:
    python_project(installed, commands="mutation = '''mkdir -p mutants; echo '" + MUTMUT_OK + "' > mutants/mutmut-cicd-stats.json; exit 1'''")
    assert gates(installed, "--only", "mutation").returncode == 1


def test_mutacao_nao_le_relatorio_antigo(installed: Path) -> None:
    python_project(installed, commands='mutation = "true"')
    old(installed / "mutants/mutmut-cicd-stats.json", MUTMUT_OK)
    assert gates(installed, "--only", "mutation").returncode == 1


def test_mutacao_com_relatorio_novo_aprova(installed: Path) -> None:
    python_project(installed, commands="mutation = '''mkdir -p mutants; echo '" + MUTMUT_OK + "' > mutants/mutmut-cicd-stats.json'''")
    assert gates(installed, "--only", "mutation").returncode == 0


def test_comando_padrao_de_mutacao_propaga_o_exit_code() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import gates as mod
    stack = {"id": "python", "root": ".", "runner": "uv run"}
    ctx = mod.Ctx(Path("."), stack, {}, None, Path("."), None)
    assert mod.py_cmds(ctx)["mutation"] == "uv run mutmut run && uv run mutmut export-cicd-stats"


def test_cobertura_nao_le_relatorio_antigo(installed: Path) -> None:
    python_project(installed, commands='coverage = "true"')
    old(installed / ".harness/cache/coverage-python.json", json.dumps({"totals": {"percent_covered": 99}}))
    assert gates(installed, "--only", "coverage").returncode == 1


def test_cobertura_node_sem_threshold_nao_aprova(installed: Path) -> None:
    (installed / "package.json").write_text("{}")
    toml = installed / ".harness/harness.toml"
    toml.write_text(toml.read_text() + '\n[commands.node]\ncoverage = "echo All files 3%"\nmutation = "true"\n')
    assert gates(installed, "--only", "coverage,mutation").returncode == 3


def test_contexto_da_sessao_mostra_nao_verificados(installed: Path) -> None:
    python_project(installed)
    gates(installed, "--only", "complexity,mutation")
    assert "não verificado" in hook(installed, "session_context.py", {})


def test_stop_gate_avisa_quando_o_gate_quebra(installed: Path) -> None:
    (installed / ".harness/harness.toml").write_text("[quebrado\n")
    (installed / ".harness/cache/touched.txt").write_text(str(installed / "a.py") + "\n")
    assert "systemMessage" in hook(installed, "stop_gate.py", {"stop_hook_active": False})


def test_stop_gate_avisa_quando_falta_ferramenta(installed: Path) -> None:
    (installed / "package.json").write_text("{}")
    js = installed / "a.js"
    js.write_text("x = 1\n")
    (installed / ".harness/cache/touched.txt").write_text(str(js) + "\n")
    assert "systemMessage" in hook(installed, "stop_gate.py", {"stop_hook_active": False})


# ---------------------------------------------------------------- re-revisão v0.1.0
def test_stop_gate_avisa_ferramenta_ausente_mesmo_com_veredito_aprovado(installed: Path, tmp_path: Path) -> None:
    python_project(installed)  # sem pytest: unit fica em SKIP, complexidade passa → veredito aprovado
    (installed / ".harness/cache/touched.txt").write_text(str(installed / "app.py") + "\n")
    vazio = tmp_path / "path-vazio"  # PATH sem pytest, independente do ambiente que roda a suíte
    vazio.mkdir()
    out = subprocess.run([sys.executable, str(installed / ".claude/hooks/stop_gate.py")],
                         input=json.dumps({"stop_hook_active": False}), capture_output=True, text=True,
                         env={**os.environ, "CLAUDE_PROJECT_DIR": str(installed), "PATH": str(vazio)}).stdout
    assert "systemMessage" in out and "ausente" in out


def test_feature_json_sem_diretorio_cai_no_spec_mais_recente(installed: Path) -> None:
    toml = installed / ".harness/harness.toml"
    toml.write_text(toml.read_text().replace("enabled = false", "enabled = true", 1))
    (installed / ".specify").mkdir()
    (installed / ".specify/feature.json").write_text("{}")
    (installed / "specs/001-login").mkdir(parents=True)
    (installed / "specs/001-login/spec.md").write_text("# spec\n")
    assert "Feature ativa: `specs/001-login`" in hook(installed, "session_context.py", {})
