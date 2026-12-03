"""Fixtures dos testes do harness. Só existem no repo template (não são distribuídas)."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
TEMPLATE_URL = "git@github.com:GabrielHenriqueHE/claude-harness-template.git"


def git(cwd: Path, *args: str) -> str:
    cmd = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
           "-c", "tag.gpgsign=false", *args]
    return subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True).stdout


def run_install(source: Path, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-B", str(source / ".harness/install.py"), *args],
                          cwd=cwd, capture_output=True, text=True, timeout=120)


@pytest.fixture()
def template(tmp_path: Path) -> Path:
    """Cópia commitada do repo template, com origin apontando para o próprio template."""
    dst = tmp_path / "claude-harness-template"
    ignore = shutil.ignore_patterns(".git", "cache", "__pycache__", ".pytest_cache", ".specify", "settings.local.json")
    shutil.copytree(REPO, dst, ignore=ignore)
    git(dst, "init", "-q", "-b", "main", ".")
    git(dst, "remote", "add", "origin", TEMPLATE_URL)
    git(dst, "add", "-A")
    git(dst, "commit", "-q", "-m", "chore: base")
    return dst


@pytest.fixture()
def installed(template: Path, tmp_path: Path) -> Path:
    """Projeto vazio com o harness instalado, sem Spec Kit."""
    proj = tmp_path / "proj"
    proj.mkdir()
    out = run_install(template, str(proj), "--no-speckit")
    assert out.returncode == 0, out.stdout + out.stderr
    return proj
