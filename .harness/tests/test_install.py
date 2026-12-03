"""Instalador: update seguro, versões, limpeza do template e Spec Kit opcional."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from conftest import git, run_install

HOOK = ".claude/hooks/guard_bash.py"
STATE = ".harness/installed.json"


def set_version(root: Path, version: str) -> None:
    (root / ".harness/VERSION").write_text(version + "\n")


def append(path: Path, text: str) -> None:
    path.write_text(path.read_text() + text)


# ---------------------------------------------------------------- update × edição local
def test_update_mantem_e_lista_arquivo_editado_localmente(template: Path, installed: Path) -> None:
    append(installed / HOOK, "\n# ajuste local\n")
    append(template / HOOK, "\n# novidade do harness\n")
    out = run_install(template, str(installed), "--update").stdout
    assert "ajuste local" in (installed / HOOK).read_text()
    assert "mantido" in out and HOOK in out


def test_update_atualiza_arquivo_sem_edicao_local(template: Path, installed: Path) -> None:
    append(template / HOOK, "\n# novidade do harness\n")
    run_install(template, str(installed), "--update")
    assert "novidade do harness" in (installed / HOOK).read_text()


def test_update_seguinte_ainda_reconhece_edicao_local_mantida(template: Path, installed: Path) -> None:
    append(installed / HOOK, "\n# ajuste local\n")
    append(template / HOOK, "\n# novidade\n")
    run_install(template, str(installed), "--update")
    run_install(template, str(installed), "--update")
    assert "ajuste local" in (installed / HOOK).read_text()


def test_force_sobrescreve_com_backup(template: Path, installed: Path) -> None:
    append(installed / HOOK, "\n# ajuste local\n")
    append(template / HOOK, "\n# novidade do harness\n")
    run_install(template, str(installed), "--update", "--force")
    assert "ajuste local" not in (installed / HOOK).read_text()
    backups = list((installed / ".harness/cache/backup").rglob("guard_bash.py"))
    assert len(backups) == 1 and "ajuste local" in backups[0].read_text()


def test_instalacao_sem_registro_sobrescreve_com_backup(template: Path, installed: Path) -> None:
    (installed / STATE).unlink()  # sem registro nem manifesto: não dá para saber o que é edição local
    (installed / ".harness/manifest.json").unlink()
    append(installed / HOOK, "\n# origem desconhecida\n")
    run_install(template, str(installed), "--update")
    assert "origem desconhecida" not in (installed / HOOK).read_text()
    assert list((installed / ".harness/cache/backup").rglob("guard_bash.py"))


def test_update_remove_arquivo_que_saiu_do_harness_se_intacto(template: Path, installed: Path) -> None:
    saiu, editado = ".claude/rules/java.md", ".claude/rules/python.md"
    append(installed / editado, "\nregra local\n")
    installer = template / ".harness/install.py"
    installer.write_text(installer.read_text().replace(f'"{saiu}", ', "").replace(f'"{editado}", ', ""))
    out = run_install(template, str(installed), "--update").stdout
    assert not (installed / saiu).exists()
    assert (installed / editado).exists() and editado in out


def test_registro_adulterado_nao_remove_fora_do_projeto(template: Path, installed: Path, tmp_path: Path) -> None:
    alvo = tmp_path / "fora.txt"
    alvo.write_text("x")
    import hashlib
    state = json.loads((installed / STATE).read_text())
    state["files"]["../fora.txt"] = hashlib.sha256(b"x").hexdigest()
    state["files"]["CLAUDE.md"] = hashlib.sha256((installed / "CLAUDE.md").read_bytes()).hexdigest()
    (installed / STATE).write_text(json.dumps(state))
    run_install(template, str(installed), "--update")
    assert alvo.exists() and (installed / "CLAUDE.md").exists()


# ---------------------------------------------------------------- versões
def test_recusa_downgrade(template: Path, installed: Path) -> None:
    set_version(installed, "9.9.9")
    out = run_install(template, str(installed), "--update")
    assert out.returncode == 1 and "downgrade" in out.stdout
    assert (installed / ".harness/VERSION").read_text().strip() == "9.9.9"


def test_downgrade_explicito_e_permitido(template: Path, installed: Path) -> None:
    set_version(installed, "9.9.9")
    assert run_install(template, str(installed), "--update", "--allow-downgrade").returncode == 0


@pytest.mark.parametrize("de,para,avisa", [
    ("0.1.0", "0.1.1", False), ("0.1.0", "0.2.0", True), ("0.9.0", "1.0.0", True),
    ("1.0.0", "1.1.0", False), ("1.4.2", "2.0.0", True),
])
def test_avisa_quando_o_salto_pode_quebrar(template: Path, installed: Path, de: str, para: str, avisa: bool) -> None:
    set_version(installed, de)
    set_version(template, para)
    out = run_install(template, str(installed), "--update").stdout
    assert ("pode quebrar" in out) is avisa
    assert json.loads((installed / STATE).read_text())["version"] == para


def test_instalacao_sem_update_nao_declara_versao_nova(template: Path, installed: Path) -> None:
    antes = (installed / ".harness/VERSION").read_text().strip()
    set_version(template, "8.0.0")
    run_install(template, str(installed))
    assert json.loads((installed / STATE).read_text())["version"] == antes


def test_dry_run_nao_escreve(template: Path, installed: Path) -> None:
    append(template / HOOK, "\n# novidade\n")
    antes = {p: p.read_bytes() for p in installed.rglob("*") if p.is_file()}
    run_install(template, str(installed), "--update", "--force", "--dry-run")
    assert {p: p.read_bytes() for p in installed.rglob("*") if p.is_file()} == antes


# ---------------------------------------------------------------- "Use this template"
def test_bootstrap_derivado_remove_arquivos_exclusivos_do_template(template: Path) -> None:
    git(template, "remote", "set-url", "origin", "git@github.com:alguem/meu-app.git")
    out = run_install(template, "--here", "--no-speckit", cwd=template)
    assert out.returncode == 0, out.stdout + out.stderr
    for rel in (".harness/tests", ".harness/decisions", ".harness/release.py", ".github/workflows/harness-ci.yml"):
        assert not (template / rel).exists(), rel
    assert (template / ".harness/VERSION").exists() and (template / STATE).exists()


def test_bootstrap_derivado_preserva_arquivos_do_projeto(template: Path) -> None:
    git(template, "remote", "set-url", "origin", "git@github.com:alguem/meu-app.git")
    (template / "CHANGELOG.md").write_text("do projeto")
    (template / ".github/workflows/ci.yml").write_text("on: push")
    run_install(template, "--here", "--no-speckit", cwd=template)
    assert (template / "CHANGELOG.md").read_text() == "do projeto"
    assert (template / ".github/workflows/ci.yml").exists() and (template / "README.md").exists()


@pytest.mark.parametrize("origin", ["git@github.com:GabrielHenriqueHE/claude-harness-template.git",
                                    "https://github.com/um-fork/claude-harness-template", None])
def test_bootstrap_no_proprio_template_nao_remove_nada(template: Path, origin: str | None) -> None:
    git(template, *(("remote", "set-url", "origin", origin) if origin else ("remote", "remove", "origin")))
    run_install(template, "--here", "--no-speckit", cwd=template)
    assert (template / ".harness/tests/test_install.py").exists() and (template / ".harness/release.py").exists()


def test_update_de_si_mesmo_explica_como_atualizar(template: Path) -> None:
    out = run_install(template, "--here", "--update", "--no-speckit", cwd=template)
    assert out.returncode == 1 and "clone" in out.stdout


# ---------------------------------------------------------------- Spec Kit opcional
def speckit_enabled(root: Path) -> bool:
    return tomllib.loads((root / ".harness/harness.toml").read_text())["speckit"]["enabled"]


def test_spec_kit_vem_habilitado_por_padrao(template: Path) -> None:
    assert speckit_enabled(template) is True


def test_escolha_sem_spec_kit_persiste_no_update(template: Path, installed: Path) -> None:
    assert speckit_enabled(installed) is False
    out = run_install(template, str(installed), "--update")  # sem repetir --no-speckit
    assert out.returncode == 0 and not (installed / ".specify").exists()
    assert speckit_enabled(installed) is False


def test_no_speckit_em_toml_antigo_sem_a_secao(template: Path, installed: Path) -> None:
    (installed / ".harness/harness.toml").write_text("[thresholds]\ncoverage_line = 55.0\n")
    run_install(template, str(installed), "--no-speckit")
    cfg = tomllib.loads((installed / ".harness/harness.toml").read_text())
    assert cfg["speckit"]["enabled"] is False and cfg["thresholds"]["coverage_line"] == 55.0


def test_contexto_da_sessao_nao_cobra_spec_kit_desativado(installed: Path) -> None:
    proc = subprocess.run([sys.executable, str(installed / ".claude/hooks/session_context.py")], input="{}",
                          capture_output=True, text=True, env={**os.environ, "CLAUDE_PROJECT_DIR": str(installed)})
    text = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
    assert "Spec Kit desativado" in text and "não inicializado" not in text


# ---------------------------------------------------------------- revisão v0.1.0: perda de dados
def backups(root: Path, name: str) -> list[Path]:
    return list((root / ".harness/cache/backup").rglob(name))


def derive(template: Path) -> None:
    git(template, "remote", "set-url", "origin", "git@github.com:alguem/meu-app.git")


OWN_FILES = (".github/workflows/harness-gates.yml", ".harness/decisions/ADR-0009-x.md", ".harness/tests/t.py")


def write_own(root: Path) -> None:
    for rel in OWN_FILES:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text("do projeto")


def test_here_nao_apaga_arquivos_do_projeto_com_nome_parecido(template: Path) -> None:
    derive(template)
    write_own(template)
    run_install(template, "--here", "--no-speckit", cwd=template)
    assert all((template / rel).exists() for rel in OWN_FILES)


def test_here_mantem_e_lista_arquivo_do_template_editado(template: Path) -> None:
    derive(template)
    append(template / ".github/workflows/harness-ci.yml", "\n# adaptado\n")
    out = run_install(template, "--here", "--no-speckit", cwd=template).stdout
    assert (template / ".github/workflows/harness-ci.yml").exists() and "harness-ci.yml" in out


def test_here_em_projeto_instalado_nao_remove_nada(installed: Path) -> None:
    git(installed, "init", "-q", "-b", "main", ".")
    git(installed, "remote", "add", "origin", "git@github.com:alguem/meu-app.git")
    write_own(installed)
    run_install(installed, "--here", "--no-speckit", cwd=installed)
    assert all((installed / rel).exists() for rel in OWN_FILES)


def test_keep_template_files_preserva_fork_renomeado(template: Path) -> None:
    derive(template)
    run_install(template, "--here", "--no-speckit", "--keep-template-files", cwd=template)
    assert (template / ".harness/release.py").exists()


def test_edicao_anterior_ao_bootstrap_sobrevive_ao_update(template: Path, tmp_path: Path) -> None:
    import shutil
    derivado = tmp_path / "derivado"
    shutil.copytree(template, derivado)
    derive(derivado)
    append(derivado / HOOK, "\n# ajuste local\n")
    run_install(derivado, "--here", "--no-speckit", cwd=derivado)
    append(template / HOOK, "\n# novidade\n")
    run_install(template, str(derivado), "--update")
    assert "ajuste local" in (derivado / HOOK).read_text()


def test_registro_recriado_pelo_here_nao_adota_edicao_como_base(template: Path, installed: Path) -> None:
    append(installed / HOOK, "\n# ajuste local\n")
    (installed / STATE).unlink()
    run_install(installed, "--here", "--no-speckit", cwd=installed)
    run_install(template, str(installed), "--update")
    assert "ajuste local" in (installed / HOOK).read_text()


def test_todo_overwrite_tem_backup(template: Path, installed: Path) -> None:
    append(template / HOOK, "\n# novidade\n")
    run_install(template, str(installed), "--update")
    assert backups(installed, "guard_bash.py")


def test_arquivo_que_ja_era_do_projeto_nao_e_substituido(template: Path, tmp_path: Path) -> None:
    proj, rel = tmp_path / "p", ".claude/agents/reviewer.md"
    (proj / ".claude/agents").mkdir(parents=True)
    (proj / rel).write_text("meu reviewer")
    run_install(template, str(proj), "--no-speckit")
    out = run_install(template, str(proj), "--update").stdout
    assert (proj / rel).read_text() == "meu reviewer" and rel in out


@pytest.mark.parametrize("flags", [(), ("--update",)])
def test_registro_ilegivel_aborta_sem_escrever(template: Path, installed: Path, flags: tuple[str, ...]) -> None:
    (installed / STATE).write_text("<<<<<<< HEAD\n")
    append(installed / HOOK, "\n# ajuste local\n")
    out = run_install(template, str(installed), *flags)
    assert out.returncode == 1 and "installed.json" in out.stdout and "Traceback" not in out.stderr
    assert (installed / STATE).read_text() == "<<<<<<< HEAD\n" and "ajuste local" in (installed / HOOK).read_text()


@pytest.mark.parametrize("rel", [".harness/./harness.toml", ".claude/settings.json", ".harness/../CLAUDE.md"])
def test_prune_ignora_caminho_disfarcado(template: Path, installed: Path, rel: str) -> None:
    import hashlib
    state = json.loads((installed / STATE).read_text())
    state["files"][rel] = hashlib.sha256((installed / rel).read_bytes()).hexdigest()
    (installed / STATE).write_text(json.dumps(state))
    run_install(template, str(installed), "--update")
    assert (installed / rel).exists()


@pytest.mark.parametrize("link", [".claude", ".claude/rules/python.md"])
def test_nao_escreve_atraves_de_symlink_para_fora(template: Path, tmp_path: Path, link: str) -> None:
    proj, fora = tmp_path / "p", tmp_path / "compartilhado"
    (proj / link).parent.mkdir(parents=True)
    if link == ".claude":
        fora.mkdir()
    else:
        fora.write_text("de outro lugar")
    (proj / link).symlink_to(fora)
    out = run_install(template, str(proj), "--no-speckit", "--update")
    assert out.returncode == 1 and "fora do projeto" in out.stdout
    assert list(fora.iterdir()) == [] if fora.is_dir() else fora.read_text() == "de outro lugar"


# ---------------------------------------------------------------- revisão v0.1.0: settings.json, toml e Spec Kit
def settings(root: Path) -> dict:
    return json.loads((root / ".claude/settings.json").read_text())


def commands(root: Path, event: str) -> list[str]:
    return [h["command"] for g in settings(root)["hooks"].get(event, []) for h in g["hooks"]]


def test_hook_do_usuario_com_nome_parecido_e_preservado(template: Path, installed: Path) -> None:
    s = settings(installed)
    meu = 'python3 "${CLAUDE_PROJECT_DIR}/.claude/hooks/my_stop_gate.py"'
    s["hooks"]["Stop"].append({"hooks": [{"type": "command", "command": meu}]})
    (installed / ".claude/settings.json").write_text(json.dumps(s))
    run_install(template, str(installed), "--update")
    assert meu in commands(installed, "Stop")


def test_merge_do_settings_guarda_um_backup_por_execucao(template: Path, installed: Path) -> None:
    (installed / ".claude/settings.json").write_text(json.dumps({"model": "a"}))
    run_install(template, str(installed), "--update")
    assert json.loads(backups(installed, "settings.json")[0].read_text()) == {"model": "a"}
    assert not (installed / ".claude/settings.json.bak").exists()


def test_hook_que_saiu_do_harness_perde_o_handler(template: Path, installed: Path) -> None:
    installer = template / ".harness/install.py"
    installer.write_text(installer.read_text().replace('".claude/hooks/guard_files.py",', ""))
    s = settings(template)
    s["hooks"]["PreToolUse"] = [g for g in s["hooks"]["PreToolUse"] if "guard_files" not in json.dumps(g)]
    (template / ".claude/settings.json").write_text(json.dumps(s))
    run_install(template, str(installed), "--update")
    assert not (installed / ".claude/hooks/guard_files.py").exists()
    assert not any("guard_files.py" in c for c in commands(installed, "PreToolUse"))


def test_settings_invalido_aborta_antes_de_escrever(template: Path, tmp_path: Path) -> None:
    proj = tmp_path / "p"
    (proj / ".claude").mkdir(parents=True)
    (proj / ".claude/settings.json").write_text("{ // comentario\n}")
    out = run_install(template, str(proj), "--no-speckit")
    assert out.returncode == 1 and "settings.json" in out.stdout and "Traceback" not in out.stderr
    assert not (proj / ".harness").exists()


@pytest.mark.parametrize("toml", ["[speckit]\n# vazio\n\n[thresholds]\ncoverage_line = 1.0\n", "[speckit]\n",
                                  "[speckit] # nota\nenabled=true # sim\n"])
def test_no_speckit_mantem_o_toml_valido(template: Path, installed: Path, toml: str) -> None:
    (installed / ".harness/harness.toml").write_text(toml)
    run_install(template, str(installed), "--no-speckit")
    assert speckit_enabled(installed) is False


def test_toml_invalido_aborta(template: Path, installed: Path) -> None:
    (installed / ".harness/harness.toml").write_text("[speckit\n")
    out = run_install(template, str(installed), "--update")
    assert out.returncode == 1 and "harness.toml" in out.stdout


def test_falha_do_spec_kit_avisa_e_instala_o_resto(template: Path, tmp_path: Path) -> None:
    proj, bindir = tmp_path / "p", tmp_path / "bin"
    proj.mkdir()
    bindir.mkdir()
    (bindir / "specify").write_text("#!/bin/sh\nexit 7\n")
    (bindir / "specify").chmod(0o755)
    out = subprocess.run([sys.executable, "-B", str(template / ".harness/install.py"), str(proj)], capture_output=True,
                         text=True, env={**os.environ, "PATH": f"{bindir}:/usr/bin:/bin"})
    assert "Traceback" not in out.stderr and "Spec Kit" in out.stdout
    assert (proj / HOOK).exists()


# ---------------------------------------------------------------- re-revisão v0.1.0
# um arquivo antes e outro depois de .harness/VERSION na ordem de cópia: a decisão vale para a execução inteira
@pytest.mark.parametrize("rel", [".claude/agents/reviewer.md", ".harness/constitution.md"])
def test_primeiro_update_em_projeto_sem_harness_preserva_arquivo_do_projeto(template: Path, tmp_path: Path, rel: str) -> None:
    proj = tmp_path / "p"
    (proj / rel).parent.mkdir(parents=True)
    (proj / rel).write_text("do projeto")
    out = run_install(template, str(proj), "--update", "--no-speckit")
    assert (proj / rel).read_text() == "do projeto" and rel in out.stdout


def test_chmod_dos_hooks_nao_segue_symlink_para_fora(template: Path, installed: Path, tmp_path: Path) -> None:
    fora = tmp_path / "meu_hook_compartilhado.py"
    fora.write_text("print(1)\n")
    fora.chmod(0o600)
    (installed / ".claude/hooks/meu_hook.py").symlink_to(fora)
    run_install(template, str(installed), "--update")
    assert fora.stat().st_mode & 0o777 == 0o600
