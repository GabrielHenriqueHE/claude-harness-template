"""Versionamento SemVer do template (ADR-0001)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from conftest import git

CHANGELOG = ".harness/CHANGELOG.md"


def release(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-B", str(root / ".harness/release.py"), *args], cwd=root,
                          capture_output=True, text=True, timeout=60)


def version(root: Path) -> str:
    return (root / ".harness/VERSION").read_text().strip()


def note(root: Path, text: str = "- algo novo") -> None:
    p = root / CHANGELOG
    p.write_text(p.read_text().replace("## [Unreleased]\n", f"## [Unreleased]\n\n### Added\n{text}\n", 1))


@pytest.fixture()
def tagged(template: Path) -> Path:
    git(template, "tag", "-a", f"v{version(template)}", "-m", "r")
    return template


def test_repo_atual_esta_consistente(template: Path) -> None:
    out = release(template, "check")
    assert out.returncode == 0, out.stdout


@pytest.mark.parametrize("ruim", ["1.0", "v1.0.0", "01.0.0", "1.0.0-rc1", "abc"])
def test_rejeita_version_fora_do_semver(template: Path, ruim: str) -> None:
    (template / ".harness/VERSION").write_text(ruim + "\n")
    assert release(template, "check").returncode == 1


def test_rejeita_extension_com_versao_diferente(template: Path) -> None:
    p = template / ".harness/speckit-extension/extension.yml"
    p.write_text(p.read_text().replace(f'version: "{version(template)}"', 'version: "7.7.7"'))
    out = release(template, "check")
    assert out.returncode == 1 and "extension.yml" in out.stdout


def test_rejeita_versao_sem_secao_no_changelog(template: Path) -> None:
    p = template / CHANGELOG
    p.write_text(p.read_text().replace(f"## [{version(template)}]", "## [0.0.1]"))
    out = release(template, "check")
    assert out.returncode == 1 and "CHANGELOG" in out.stdout


@pytest.mark.parametrize("rel", [".claude/hooks/guard_bash.py", "CLAUDE.md", ".claude/settings.json"])
def test_mudanca_distribuida_sem_bump_reprova(tagged: Path, rel: str) -> None:
    p = tagged / rel
    p.write_text(p.read_text() + "\n")
    out = release(tagged, "check")
    assert out.returncode == 1 and rel in out.stdout


def test_arquivo_distribuido_novo_ou_removido_sem_bump_reprova(tagged: Path) -> None:
    (tagged / ".claude/rules/java.md").unlink()
    installer = tagged / ".harness/install.py"
    installer.write_text(installer.read_text().replace('".claude/rules/java.md", ', ""))
    out = release(tagged, "check")
    assert out.returncode == 1 and ".claude/rules/java.md" in out.stdout


@pytest.mark.parametrize("rel", ["README.md", ".harness/tests/test_release.py", ".harness/CHANGELOG.md"])
def test_mudanca_nao_distribuida_dispensa_bump(tagged: Path, rel: str) -> None:
    p = tagged / rel
    p.write_text(p.read_text() + "\n")
    release(tagged, "manifest")
    out = release(tagged, "check")
    assert out.returncode == 0, out.stdout


@pytest.mark.parametrize("nivel,esperado", [("major", "1.0.0"), ("minor", "0.2.0"), ("patch", "0.1.1")])
def test_bump_atualiza_todas_as_fontes(tagged: Path, nivel: str, esperado: str) -> None:
    (tagged / ".harness/VERSION").write_text("0.1.0\n")
    note(tagged)
    out = release(tagged, "bump", nivel)
    assert out.returncode == 0, out.stdout + out.stderr
    texto = (tagged / CHANGELOG).read_text()
    assert version(tagged) == esperado and f"## [{esperado}] - " in texto
    assert f'version: "{esperado}"' in (tagged / ".harness/speckit-extension/extension.yml").read_text()
    assert texto.index("## [Unreleased]") < texto.index(f"## [{esperado}]") < texto.index("- algo novo")


def test_bump_depois_de_mudanca_satisfaz_o_check(tagged: Path) -> None:
    p = tagged / ".claude/hooks/guard_bash.py"
    p.write_text(p.read_text() + "\n# fix\n")
    note(tagged, "- fix")
    release(tagged, "bump", "patch")
    out = release(tagged, "check")
    assert out.returncode == 0, out.stdout


def test_bump_sem_notas_e_recusado(tagged: Path) -> None:
    antes = version(tagged)
    assert release(tagged, "bump", "patch").returncode == 1
    assert version(tagged) == antes


def test_bump_nao_cria_commit_nem_tag(tagged: Path) -> None:
    antes = (git(tagged, "rev-parse", "HEAD"), git(tagged, "tag"))
    note(tagged)
    release(tagged, "bump", "minor")
    assert (git(tagged, "rev-parse", "HEAD"), git(tagged, "tag")) == antes


def test_tag_precisa_bater_com_version(template: Path) -> None:
    assert release(template, "check", "--tag", "v9.9.9").returncode == 1
    assert release(template, "check", "--tag", f"v{version(template)}").returncode == 0


def test_notes_devolve_so_a_secao_da_versao(tagged: Path) -> None:
    note(tagged, "- exclusivo da proxima")
    release(tagged, "bump", "minor")
    note(tagged, "- ainda nao lancado")
    out = release(tagged, "notes").stdout
    assert "exclusivo da proxima" in out and "ainda nao lancado" not in out and "## [" not in out


def test_check_funciona_em_repo_sem_commits(template: Path) -> None:
    import shutil
    shutil.rmtree(template / ".git")
    git(template, "init", "-q", "-b", "main", ".")
    out = release(template, "check")
    assert out.returncode == 0, out.stdout + out.stderr


# ---------------------------------------------------------------- revisão v0.1.0
def commit(root: Path, msg: str = "x") -> None:
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", msg)


def test_mudanca_na_extensao_alem_da_versao_exige_bump(tagged: Path) -> None:
    p = tagged / ".harness/speckit-extension/extension.yml"
    p.write_text(p.read_text().replace("optional: true", "optional: false"))
    release(tagged, "manifest")
    out = release(tagged, "check")
    assert out.returncode == 1 and "extension.yml" in out.stdout


def bumped(root: Path) -> None:
    note(root, "- fix")
    release(root, "bump", "patch")
    commit(root, "chore(release)")


def test_mudanca_depois_do_bump_sem_nota_reprova(tagged: Path) -> None:
    bumped(tagged)
    assert release(tagged, "check").returncode == 0
    p = tagged / ".claude/hooks/guard_files.py"
    p.write_text(p.read_text() + "\n# depois\n")
    release(tagged, "manifest")
    assert release(tagged, "check").returncode == 1


def test_mudanca_depois_do_bump_com_nota_passa(tagged: Path) -> None:
    bumped(tagged)
    p = tagged / ".claude/hooks/guard_files.py"
    p.write_text(p.read_text() + "\n# depois\n")
    log = tagged / CHANGELOG
    log.write_text(log.read_text().replace("- fix\n", "- fix\n- depois\n"))
    release(tagged, "manifest")
    out = release(tagged, "check")
    assert out.returncode == 0, out.stdout


def test_version_menor_que_a_ultima_tag_reprova(tagged: Path) -> None:
    for rel in (".harness/VERSION", CHANGELOG, ".harness/speckit-extension/extension.yml", "README.md"):
        p = tagged / rel
        p.write_text(p.read_text().replace("0.1.0", "0.0.9"))
    release(tagged, "manifest")
    out = release(tagged, "check", "--tag", "v0.0.9")
    assert out.returncode == 1 and "menor" in out.stdout


def test_unreleased_so_com_titulo_nao_libera_bump(tagged: Path) -> None:
    p = tagged / CHANGELOG
    p.write_text(p.read_text().replace("## [Unreleased]\n", "## [Unreleased]\n\n### Added\n", 1))
    assert release(tagged, "bump", "patch").returncode == 1


def test_bump_atualiza_a_versao_do_readme(tagged: Path) -> None:
    bumped(tagged)
    assert f"--branch v{version(tagged)} " in (tagged / "README.md").read_text()


@pytest.mark.parametrize("rel", [".claude/hooks/guard_bash.py", ".harness/tests/test_release.py"])
def test_manifesto_desatualizado_reprova(template: Path, rel: str) -> None:
    p = template / rel
    p.write_text(p.read_text() + "\n")
    out = release(template, "check")
    assert out.returncode == 1 and "manifest" in out.stdout


def test_tag_leve_e_recusada(template: Path) -> None:
    git(template, "tag", "v0.1.0")
    out = release(template, "check", "--tag", "v0.1.0")
    assert out.returncode == 1 and "anotada" in out.stdout


# ---------------------------------------------------------------- re-revisão v0.1.0
def test_nota_em_unreleased_depois_do_bump_nao_libera_mudanca(tagged: Path) -> None:
    bumped(tagged)
    p = tagged / ".claude/hooks/guard_files.py"
    p.write_text(p.read_text() + "\n# depois\n")
    note(tagged, "- depois")  # nota em [Unreleased], não na seção da versão que vai sair
    release(tagged, "manifest")
    out = release(tagged, "check")
    assert out.returncode == 1 and "CHANGELOG" in out.stdout
