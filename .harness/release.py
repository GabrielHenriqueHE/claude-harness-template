#!/usr/bin/env python3
"""Versionamento SemVer do template (ADR-0001). Só existe no repo template; não é distribuído.

Uso:
    python3 .harness/release.py check [--tag vX.Y.Z]      # fontes consistentes + bump obrigatório se algo distribuído mudou
    python3 .harness/release.py bump major|minor|patch    # VERSION, extension.yml e CHANGELOG (não commita nem cria tag)
    python3 .harness/release.py manifest                  # regrava .harness/manifest.json (o bump já faz isso)
    python3 .harness/release.py notes                     # notas da versão atual
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import install  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
VERSION = ROOT / ".harness/VERSION"
CHANGELOG = ROOT / ".harness/CHANGELOG.md"
EXTENSION = ROOT / ".harness/speckit-extension/extension.yml"
README = ROOT / "README.md"
MANIFEST = ROOT / install.MANIFEST_FILE
EXTENSION_VERSION = re.compile(r'(?m)^(  version: ")([^"]*)(")')
UNRELEASED = "## [Unreleased]"
README_VERSION = re.compile(r"(--branch v)\d+\.\d+\.\d+")
CHANGELOG_REL, EXTENSION_REL = ".harness/CHANGELOG.md", ".harness/speckit-extension/extension.yml"
# mudam em todo release: não contam como mudança a versionar
BOOKKEEPING = {install.VERSION_FILE, install.MANIFEST_FILE, CHANGELOG_REL}
# só fazem sentido no repo template; removidos no bootstrap dos projetos derivados
TEMPLATE_ONLY = [".harness/release.py", ".harness/tests/*.py", ".harness/decisions/ADR-*.md", ".github/workflows/harness-*.yml"]


class ReleaseError(Exception):
    """Operação de release recusada; a mensagem é para o usuário."""


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout


def current() -> str:
    text = VERSION.read_text(encoding="utf-8").strip()
    if install.parse_version(text) is None:
        raise ReleaseError(f".harness/VERSION inválido ({text!r}): use MAJOR.MINOR.PATCH.")
    return text


def section(title: str, text: str | None = None) -> str | None:
    """Corpo da seção `## [título]` do CHANGELOG (o atual, ou o `text` dado)."""
    text = CHANGELOG.read_text(encoding="utf-8") if text is None else text
    m = re.search(rf"(?ms)^## \[{re.escape(title)}\][^\n]*\n(.*?)(?=^## \[|\Z)", text)
    return m[1].strip() if m else None


def has_notes(title: str) -> bool:
    return bool(re.search(r"(?m)^\s*[-*] \S", section(title) or ""))


def last_tag() -> str | None:
    if not git("rev-list", "-n", "1", "--all").strip():  # repo ainda sem commits
        return None
    tags = [t for t in git("tag", "--merged", "HEAD").split() if t.startswith("v") and install.parse_version(t[1:])]
    return max(tags, key=lambda t: install.parse_version(t[1:]) or (0, 0, 0), default=None)


def changed_since(ref: str) -> set[str]:
    changed = set(git("-c", "core.quotepath=off", "diff", "--name-only", "--no-renames", ref, "--").splitlines())
    return changed | set(git("-c", "core.quotepath=off", "ls-files", "--others", "--exclude-standard").splitlines())


def extension_unchanged(ref: str) -> bool:
    """A linha `version` muda em todo release; o resto da extensão é contrato."""
    old, new = git("show", f"{ref}:{EXTENSION_REL}"), EXTENSION.read_text(encoding="utf-8")
    return EXTENSION_VERSION.sub("", old) == EXTENSION_VERSION.sub("", new)


def distributed_changes(ref: str) -> list[str]:
    """Arquivos que chegam aos projetos e mudaram desde `ref` (inclui os que saíram do manifesto)."""
    shipped = {*install.HARNESS_OWNED, *install.PROJECT_OWNED, install.SETTINGS_FILE}
    old_manifest = git("show", f"{ref}:.harness/install.py")
    changed = {f for f in changed_since(ref) - BOOKKEEPING if f in shipped or f'"{f}"' in old_manifest}
    if EXTENSION_REL in changed and extension_unchanged(ref):
        changed.remove(EXTENSION_REL)
    return sorted(changed)


def manifest() -> dict[str, object]:
    files = [rel for rel in install.HARNESS_OWNED if rel not in install.IDENTITY_FILES]
    only = [p.relative_to(ROOT).as_posix() for pattern in TEMPLATE_ONLY for p in ROOT.glob(pattern)]
    return {"version": current(), "files": {rel: install.sha256(ROOT / rel) for rel in sorted(files)},
            "template_only": {rel: install.sha256(ROOT / rel) for rel in sorted(only)}}


def write_manifest() -> None:
    MANIFEST.write_text(json.dumps(manifest(), indent=2) + "\n", encoding="utf-8")


def extension_problem(version: str) -> str | None:
    m = EXTENSION_VERSION.search(EXTENSION.read_text(encoding="utf-8"))
    found = m[2] if m else None
    return None if found == version else f"extension.yml está em {found!r}, mas VERSION é {version!r}."


def manifest_problem() -> str | None:
    if MANIFEST.exists() and json.loads(MANIFEST.read_text(encoding="utf-8")) == manifest():
        return None
    return "manifest.json desatualizado — rode `release.py manifest`."


def unreleased_bump_problem(tag: str, version: str) -> str | None:
    """VERSION já subiu: o que mudar depois do bump precisa entrar nas notas DESSA versão (o nível é julgamento humano)."""
    ref = git("log", "-1", "--format=%H", f"{tag}..HEAD", "--", install.VERSION_FILE).strip()
    if not ref or section(version, git("show", f"{ref}:{CHANGELOG_REL}")) != section(version):
        return None
    changes = distributed_changes(ref)
    return (f"arquivos distribuídos mudaram depois do bump sem nota em `## [{version}]` do CHANGELOG:\n    "
            + "\n    ".join(changes)) if changes else None


def bump_problem(version: str) -> str | None:
    tag = last_tag()
    if tag is None:
        return None
    new, old = install.parse_version(version) or (0, 0, 0), install.parse_version(tag[1:]) or (0, 0, 0)
    if new < old:
        return f"VERSION ({version}) é menor que a última tag ({tag})."
    if new > old:
        return unreleased_bump_problem(tag, version)
    changes = distributed_changes(tag)
    return (f"arquivos distribuídos mudaram desde {tag} sem aumento de versão — rode `release.py bump`:\n    "
            + "\n    ".join(changes)) if changes else None


def tag_problem(tag: str | None, version: str) -> str | None:
    if tag is None:
        return None
    if tag != f"v{version}":
        return f"a tag {tag} não corresponde a VERSION (v{version})."
    kind = git("for-each-ref", "--format=%(objecttype)", f"refs/tags/{tag}").strip()
    return f"a tag {tag} não é anotada (`git tag -a`)." if kind == "commit" else None


def check(tag: str | None) -> None:
    version = current()
    problems = [extension_problem(version), manifest_problem(), bump_problem(version), tag_problem(tag, version)]
    if not has_notes(version):
        problems.append(f"CHANGELOG sem notas para a versão {version}.")
    if found := [p for p in problems if p]:
        raise ReleaseError("\n  - ".join(["inconsistências de versão:", *found]))
    print(f"[release] v{version} consistente.")


def bump(level: str) -> None:
    old = current()
    if not has_notes("Unreleased"):
        raise ReleaseError(f"descreva a mudança em {UNRELEASED} no .harness/CHANGELOG.md antes do bump.")
    major, minor, patch = install.parse_version(old) or (0, 0, 0)
    new = {"major": f"{major + 1}.0.0", "minor": f"{major}.{minor + 1}.0", "patch": f"{major}.{minor}.{patch + 1}"}[level]
    log = CHANGELOG.read_text(encoding="utf-8")
    ext = EXTENSION.read_text(encoding="utf-8")
    VERSION.write_text(new + "\n", encoding="utf-8")
    EXTENSION.write_text(EXTENSION_VERSION.sub(rf"\g<1>{new}\g<3>", ext, count=1), encoding="utf-8")
    CHANGELOG.write_text(log.replace(UNRELEASED, f"{UNRELEASED}\n\n## [{new}] - {dt.date.today().isoformat()}", 1), encoding="utf-8")
    README.write_text(README_VERSION.sub(rf"\g<1>{new}", README.read_text(encoding="utf-8")), encoding="utf-8")
    write_manifest()
    print(f"[release] v{old} → v{new}. Revise o diff e, com aprovação do L0, depois do merge na main:\n"
          f'  git commit -am "chore(release): v{new}"\n  git tag -a v{new} -m "v{new}"\n  git push origin main v{new}')


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check").add_argument("--tag")
    sub.add_parser("bump").add_argument("level", choices=["major", "minor", "patch"])
    sub.add_parser("manifest")
    sub.add_parser("notes")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "check":
            check(args.tag)
        elif args.cmd == "bump":
            bump(args.level)
        elif args.cmd == "manifest":
            write_manifest()
        else:
            print(section(current()) or "")
    except ReleaseError as exc:
        print(f"[release] {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
