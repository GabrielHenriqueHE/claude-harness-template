#!/usr/bin/env python3
"""Instala/atualiza o harness em um projeto (novo ou existente).

Uso:
    # projeto criado a partir do repo template (bootstrap no próprio diretório):
    python3 .harness/install.py --here
    # projeto existente:
    git clone --depth 1 --branch vX.Y.Z https://github.com/GabrielHenriqueHE/claude-harness-template /tmp/claude-harness
    python3 /tmp/claude-harness/.harness/install.py /caminho/do/projeto
    # atualizar arquivos do harness (não toca em CLAUDE.md, memória nem harness.toml):
    python3 /tmp/claude-harness/.harness/install.py /caminho/do/projeto --update
    # sem Spec Kit (a escolha fica em harness.toml → [speckit] enabled; `--speckit` reativa):
    python3 .harness/install.py --here --no-speckit

Propriedade dos arquivos:
    harness  → copiados; com --update são atualizados (rules, agents, skills harness-*, hooks, scripts, extensão Spec Kit).
               Editados localmente (ou que já eram do projeto) são mantidos e listados; `--force` os sobrescreve.
               Todo arquivo sobrescrito ganha cópia em .harness/cache/backup/.
               O estado instalado (versão + hash de cada arquivo) fica em .harness/installed.json — versione-o.
    projeto  → criados só se não existirem (CLAUDE.md, .harness/harness.toml, .harness/memory/**)
    merge    → .claude/settings.json (listas de permissão unidas; hooks do harness substituídos)
"""
from __future__ import annotations

import argparse
import datetime as dt
import filecmp
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

SPECKIT_VERSION = "v1.4.5"
SPECKIT_REPO = "git+https://github.com/github/spec-kit.git"
SOURCE = Path(__file__).resolve().parents[1]

HARNESS_OWNED = [
    ".claude/rules/harness.md", ".claude/rules/python.md", ".claude/rules/java.md", ".claude/rules/tests.md",
    ".claude/agents/architect.md", ".claude/agents/implementer.md", ".claude/agents/test-engineer.md",
    ".claude/agents/reviewer.md",
    ".claude/skills/harness-detect/SKILL.md", ".claude/skills/harness-gates/SKILL.md",
    ".claude/skills/harness-checkpoint/SKILL.md", ".claude/skills/harness-adr/SKILL.md",
    ".claude/skills/harness-review/SKILL.md",
    ".claude/hooks/_hooklib.py", ".claude/hooks/guard_bash.py", ".claude/hooks/guard_files.py",
    ".claude/hooks/guard_scope.py", ".claude/hooks/post_edit.py", ".claude/hooks/session_context.py",
    ".claude/hooks/pre_compact.py", ".claude/hooks/stop_gate.py",
    ".harness/scripts/complexity.py", ".harness/scripts/detect_stack.py", ".harness/scripts/gates.py",
    ".harness/install.py", ".harness/VERSION", ".harness/manifest.json", ".harness/CHANGELOG.md", ".harness/constitution.md",
    ".harness/speckit-extension/extension.yml", ".harness/speckit-extension/README.md",
    ".harness/speckit-extension/commands/speckit.harness.detect.md",
    ".harness/speckit-extension/commands/speckit.harness.gates.md",
    ".harness/speckit-extension/commands/speckit.harness.checkpoint.md",
]
PROJECT_OWNED = [
    "CLAUDE.md", ".harness/harness.toml", ".harness/memory/progress.md", ".harness/memory/lessons.md",
    ".harness/memory/decisions/ADR-0000-template.md",
]
TEMPLATE_REPO_NAME = "claude-harness-template"
STATE_FILE = ".harness/installed.json"
VERSION_FILE = ".harness/VERSION"
MANIFEST_FILE = ".harness/manifest.json"  # hashes pristinos desta versão (gerado por release.py)
SETTINGS_FILE = ".claude/settings.json"
TOML_FILE = ".harness/harness.toml"
IDENTITY_FILES = {VERSION_FILE, MANIFEST_FILE}  # descrevem a versão instalada: acompanham sempre o --update
GITIGNORE_BLOCK = [
    "# claude-harness",
    ".harness/cache/",
    "mutants/",
    ".claude/settings.local.json",
    ".claude/agent-memory-local/",
    "CLAUDE.local.md",
]
HOOK_MARKER = "/.claude/hooks/"


class Log:
    def __init__(self, dry: bool) -> None:
        self.dry = dry
        self.items: dict[str, list[str]] = {"criado": [], "atualizado": [], "removido": [], "mantido (difere do harness)": [],
                                            "preservado (do projeto)": [], "inalterado": [], "mesclado": []}

    def add(self, kind: str, path: str) -> None:
        self.items[kind].append(path)

    def summary(self) -> str:
        lines = []
        for kind, paths in self.items.items():
            if paths and kind != "inalterado":
                lines.append(f"  {kind}: {len(paths)}")
                lines += [f"    - {p}" for p in paths[:40]]
        lines.append(f"  inalterado: {len(self.items['inalterado'])}")
        return "\n".join(lines)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_version(text: str) -> tuple[int, int, int] | None:
    m = re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", text.strip())
    return (int(m[1]), int(m[2]), int(m[3])) if m else None


def read_version(root: Path) -> str:
    path = root / VERSION_FILE
    return path.read_text(encoding="utf-8").strip() if path.exists() else ""


def may_break(old: tuple[int, int, int], new: tuple[int, int, int]) -> bool:
    """SemVer: salto de MAJOR; antes da 1.0.0, salto de MINOR também pode quebrar."""
    return new[0] > old[0] or (old[0] == 0 and new[:2] > old[:2])


def manifest_hashes(root: Path, key: str) -> dict[str, str]:
    path = root / MANIFEST_FILE
    if not path.exists():
        return {}
    try:
        return dict(json.loads(path.read_text(encoding="utf-8"))[key])
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        return {}


def recorded_hashes(target: Path) -> dict[str, str]:
    """Base para detectar edição local: o registro do projeto ou, na falta dele, o manifesto da versão instalada."""
    path = target / STATE_FILE
    if path.exists():
        return dict(json.loads(path.read_text(encoding="utf-8"))["files"])
    return manifest_hashes(target, "files")


class Backup:
    """Cópia do que for sobrescrito, uma pasta por execução."""

    def __init__(self, target: Path, dry: bool) -> None:
        self.target, self.dry = target, dry
        self.folder = target / ".harness/cache/backup" / dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")

    def save(self, rel: str) -> None:
        if not self.dry:
            copy = self.folder / rel
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.target / rel, copy)


class Installer:
    """Copia os arquivos do harness distinguindo edição local de versão antiga (hashes em installed.json)."""

    def __init__(self, target: Path, update: bool, force: bool, log: Log) -> None:
        self.target, self.update, self.force, self.log = target, update, force, log
        self.recorded: dict[str, str] = recorded_hashes(target)
        # harness já instalado (há VERSION) sem registro nem manifesto; sem VERSION, o que existe é do projeto.
        # Avaliado antes de copiar qualquer arquivo, porque a própria execução grava o VERSION.
        self.unknown_install = not self.recorded and (target / VERSION_FILE).exists()
        self.hashes: dict[str, str] = {}
        self.backup = Backup(target, log.dry)

    def _write(self, rel: str, kind: str) -> None:
        dst = self.target / rel
        if not self.log.dry:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(SOURCE / rel, dst)
        self.log.add(kind, rel)

    def _keep(self, rel: str) -> None:
        self.log.add("mantido (difere do harness)", rel)
        if rel in self.recorded:  # a base continua sendo a última versão instalada, não a edição local
            self.hashes[rel] = self.recorded[rel]

    def _overwrite(self, rel: str) -> bool:
        """Só sobrescreve o que comprovadamente está como o harness instalou; o resto exige --force."""
        if not self.update:
            return False
        pristine = self.recorded.get(rel) == sha256(self.target / rel)
        return rel in IDENTITY_FILES or pristine or self.unknown_install or self.force

    def harness_file(self, rel: str) -> None:
        src, dst = SOURCE / rel, self.target / rel
        if not src.exists():
            raise SystemExit(f"[harness] arquivo do harness ausente na origem: {rel}")
        if not dst.exists():
            self._write(rel, "criado")
        elif filecmp.cmp(src, dst, shallow=False):
            self.log.add("inalterado", rel)
        elif self._overwrite(rel):
            self.backup.save(rel)
            self._write(rel, "atualizado")
        else:
            self._keep(rel)
            return
        self.hashes[rel] = sha256(src)

    def project_file(self, rel: str) -> None:
        if (self.target / rel).exists():
            self.log.add("preservado (do projeto)", rel)
        else:
            self._write(rel, "criado")

    def _prunable(self, rel: str) -> bool:
        """installed.json é editável: só aceita caminhos canônicos do harness dentro do projeto."""
        path = (self.target / rel).resolve()
        if not path.is_file() or not path.is_relative_to(self.target) or path.relative_to(self.target).as_posix() != rel:
            return False
        return rel.startswith((".claude/", ".harness/")) and rel not in {*PROJECT_OWNED, SETTINGS_FILE}

    def prune(self) -> None:
        """Remove o que saiu do harness; se foi editado localmente, mantém e lista."""
        for rel in sorted(set(self.recorded) - set(HARNESS_OWNED)):
            if not self._prunable(rel):
                continue
            if sha256(self.target / rel) != self.recorded[rel]:
                self._keep(rel)
                continue
            if not self.log.dry:
                (self.target / rel).unlink()
            self.log.add("removido", rel)

    def save(self) -> None:
        if self.log.dry:
            return
        state = {"version": read_version(self.target), "files": dict(sorted(self.hashes.items()))}
        (self.target / STATE_FILE).write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")

    def run(self) -> None:
        for rel in HARNESS_OWNED:
            self.harness_file(rel)
        for rel in PROJECT_OWNED:
            self.project_file(rel)
        if self.update:
            self.prune()
        else:
            self.hashes = {**self.recorded, **self.hashes}
        self.save()


def check_update(target: Path, allow_downgrade: bool) -> bool:
    """Compara versões antes do --update. False = não prosseguir."""
    old_text, new_text = read_version(target), read_version(SOURCE)
    old, new = parse_version(old_text), parse_version(new_text)
    if old is None or new is None:
        return True
    if new < old and not allow_downgrade:
        print(f"[harness] downgrade recusado: o projeto está na v{old_text} e a origem é v{new_text}. "
              "Use uma origem mais nova ou --allow-downgrade.")
        return False
    if may_break(old, new):
        print(f"[harness] ⚠️  v{old_text} → v{new_text} pode quebrar este projeto; leia .harness/CHANGELOG.md antes de seguir.")
    return True


def origin_repo_name(root: Path) -> str | None:
    if not (root / ".git").exists():
        return None
    proc = subprocess.run(["git", "config", "--get", "remote.origin.url"], cwd=root, capture_output=True, text=True)
    name = re.split(r"[/:]", proc.stdout.strip().rstrip("/"))[-1].removesuffix(".git")
    return name or None


def remove_template_only(target: Path, log: Log) -> None:
    """Remove apenas arquivos idênticos aos do template; nome igual com outro conteúdo é do projeto."""
    for rel, digest in manifest_hashes(target, "template_only").items():
        path = target / rel
        if not path.is_file() or not path.resolve().is_relative_to(target):
            continue
        if sha256(path) != digest:
            log.add("mantido (difere do harness)", rel)
            continue
        log.add("removido", rel)
        if not log.dry:
            path.unlink()
    if not log.dry:
        remove_empty_dirs(target)


def remove_empty_dirs(target: Path) -> None:
    for folder in (".harness/tests", ".harness/decisions", ".github/workflows", ".github"):
        path = target / folder
        if path.is_dir():
            shutil.rmtree(path / "__pycache__", ignore_errors=True)
            if not any(path.iterdir()):
                path.rmdir()


def bootstrap_template(target: Path, log: Log, keep_template_files: bool) -> None:
    """Primeiro `--here` num repo criado por "Use this template": descarta o que é só do template e registra o estado."""
    name = origin_repo_name(target)
    if name == TEMPLATE_REPO_NAME or (target / STATE_FILE).exists():
        return
    if name is not None and not keep_template_files:  # sem origin não dá para saber se é o próprio template
        remove_template_only(target, log)
    state = Installer(target, update=False, force=False, log=log)
    state.hashes = dict(state.recorded)
    state.save()


def speckit_enabled(target: Path) -> bool:
    path = target / TOML_FILE
    if not path.exists():
        return True
    return bool(tomllib.loads(path.read_text(encoding="utf-8")).get("speckit", {}).get("enabled", True))


def set_speckit(text: str, enabled: bool) -> str:
    """Devolve o TOML com [speckit] enabled = <valor>, preservando o resto do arquivo."""
    line = f"enabled = {str(enabled).lower()}"
    lines = text.splitlines()
    header = next((i for i, ln in enumerate(lines) if re.match(r"\[speckit\]\s*(#.*)?$", ln)), None)
    if header is None:
        return "\n".join([*lines, "", "[speckit]", line]) + "\n"
    end = next((i for i in range(header + 1, len(lines)) if lines[i].startswith("[")), len(lines))
    current = next((i for i in range(header + 1, end) if re.match(r"\s*enabled\s*=", lines[i])), None)
    if current is None:
        lines.insert(header + 1, line)
    else:
        lines[current] = re.sub(r"(enabled\s*=\s*)\w+", rf"\g<1>{str(enabled).lower()}", lines[current], count=1)
    return "\n".join(lines) + "\n"


def save_speckit_choice(target: Path, enabled: bool, log: Log) -> None:
    path = target / TOML_FILE
    if log.dry or not path.exists() or speckit_enabled(target) is enabled:
        return
    new = set_speckit(path.read_text(encoding="utf-8"), enabled)
    try:
        saved = tomllib.loads(new).get("speckit", {}).get("enabled")
    except tomllib.TOMLDecodeError:
        saved = None
    if saved is not enabled:
        print(f"[harness] ⚠️  não consegui gravar a escolha em {TOML_FILE}; ajuste [speckit] enabled = {str(enabled).lower()}.")
        return
    path.write_text(new, encoding="utf-8")
    log.add("atualizado", f"{TOML_FILE} ([speckit] enabled = {str(enabled).lower()})")


def _union(a: list, b: list) -> list:
    out = list(a)
    out += [x for x in b if x not in out]
    return out


def _merged_permissions(dst: dict, src: dict) -> dict:
    perms = dict(dst)
    for key in ("allow", "ask", "deny"):
        perms[key] = _union(perms.get(key, []), src.get(key, []))
    for key in ("defaultMode", "disableBypassPermissionsMode"):
        perms.setdefault(key, src[key])
    return perms


def _is_harness_handler(handler: dict, names: set[str]) -> bool:
    return any(name in names for name in re.findall(rf"{HOOK_MARKER}([\w.-]+)", handler.get("command", "")))


def _without_harness_hooks(hooks: dict, names: set[str]) -> dict:
    out: dict[str, list] = {}
    for event, groups in hooks.items():
        kept = [{**g, "hooks": [h for h in g.get("hooks", []) if not _is_harness_handler(h, names)]} for g in groups]
        if kept := [g for g in kept if g["hooks"]]:
            out[event] = kept
    return out


def merge_settings(target: Path, recorded: dict[str, str], backup: Backup, log: Log) -> None:
    src = json.loads((SOURCE / SETTINGS_FILE).read_text(encoding="utf-8"))
    path = target / SETTINGS_FILE
    exists = path.exists()
    dst = json.loads(path.read_text(encoding="utf-8")) if exists else {}
    merged = dict(dst)
    merged.setdefault("$schema", src["$schema"])
    merged["permissions"] = _merged_permissions(dst.get("permissions", {}), src["permissions"])
    names = {Path(p).name for p in {*HARNESS_OWNED, *recorded} if p.startswith(".claude/hooks/")}  # inclui os que saíram
    hooks = _without_harness_hooks(dst.get("hooks", {}), names)
    for event, groups in src["hooks"].items():
        hooks[event] = hooks.get(event, []) + groups
    merged["hooks"] = hooks
    if merged == dst:
        log.add("inalterado", SETTINGS_FILE)
        return
    if exists:
        backup.save(SETTINGS_FILE)
    if not log.dry:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    log.add("mesclado" if exists else "criado", SETTINGS_FILE)


def update_gitignore(target: Path, log: Log) -> None:
    path = target / ".gitignore"
    current = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    missing = [line for line in GITIGNORE_BLOCK if line not in current]
    if not missing or missing == ["# claude-harness"]:
        log.add("inalterado", ".gitignore")
        return
    if not log.dry:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(("\n" if current and current[-1].strip() else "") + "\n".join(missing) + "\n")
    log.add("atualizado" if current else "criado", ".gitignore")


def specify_cmd(version: str) -> list[str] | None:
    if shutil.which("specify"):
        return ["specify"]
    if shutil.which("uvx"):
        return ["uvx", "--from", f"{SPECKIT_REPO}@{version}", "specify"]
    return None


def setup_speckit(target: Path, version: str, log: Log) -> None:
    cmd = specify_cmd(version)
    if cmd is None:
        print("[harness] ⚠️  Spec Kit não instalado e `uvx` indisponível. Instale o uv (https://docs.astral.sh/uv/) e rode:\n"
              f"           uv tool install specify-cli --from {SPECKIT_REPO}@{version}\n"
              "           e depois execute este instalador de novo.")
        return
    if not (target / ".specify").exists():
        print(f"[harness] inicializando Spec Kit ({' '.join(cmd[:1])} {version}) ...")
        proc = subprocess.run([*cmd, "init", "--here", "--force", "--non-interactive", "--integration", "claude",
                               "--ignore-agent-tools"], cwd=target)
        if proc.returncode != 0:
            print(f"[harness] ⚠️  falha ao inicializar o Spec Kit (exit {proc.returncode}). O resto do harness será instalado; "
                  "rode o instalador de novo depois ou use --no-speckit.")
            return
        log.add("criado", ".specify/ + .claude/skills/speckit-*")
    constitution = target / ".specify/memory/constitution.md"
    if constitution.exists() and "[PRINCIPLE_1_NAME]" in constitution.read_text(encoding="utf-8"):
        shutil.copy2(SOURCE / ".harness/constitution.md", constitution)
        log.add("atualizado", ".specify/memory/constitution.md (base do harness)")


def register_extension(target: Path, version: str, log: Log) -> None:
    """Depois da cópia: a extensão instalada é a do próprio projeto (.harness/speckit-extension)."""
    cmd = specify_cmd(version)
    if cmd is None or not (target / ".specify").exists():
        return
    print("[harness] registrando extensão do harness no Spec Kit ...")
    proc = subprocess.run([*cmd, "extension", "add", "--dev", str(target / ".harness/speckit-extension"), "--force"],
                          cwd=target, capture_output=True, text=True)
    if proc.returncode != 0:
        print(f"[harness] ⚠️  falha ao registrar a extensão no Spec Kit:\n{proc.stdout[-1500:]}{proc.stderr[-1500:]}")
        return
    log.add("atualizado", ".specify/extensions.yml (hooks do harness)")


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", nargs="?", default=None, help="diretório do projeto (padrão: diretório atual)")
    ap.add_argument("--here", action="store_true", help="instalar no diretório atual")
    ap.add_argument("--update", action="store_true", help="atualizar arquivos do harness para a versão da origem")
    ap.add_argument("--force", action="store_true", help="com --update: sobrescreve também os editados localmente (com backup)")
    ap.add_argument("--allow-downgrade", action="store_true", help="com --update: permite origem mais antiga que o projeto")
    speckit = ap.add_mutually_exclusive_group()
    speckit.add_argument("--speckit", dest="speckit", action="store_true", default=None, help="usar o Spec Kit (persiste em harness.toml)")
    speckit.add_argument("--no-speckit", dest="speckit", action="store_false", help="não usar o Spec Kit (persiste em harness.toml)")
    ap.add_argument("--speckit-version", default=SPECKIT_VERSION)
    ap.add_argument("--keep-template-files", action="store_true",
                    help="no primeiro --here: não remove testes, ADRs e CI do template (ex.: fork renomeado)")
    ap.add_argument("--dry-run", action="store_true")
    return ap.parse_args(argv)


def outside_target(target: Path) -> str | None:
    """Primeiro caminho gravável que, por symlink, cairia fora do projeto."""
    written = [*HARNESS_OWNED, SETTINGS_FILE, STATE_FILE, TOML_FILE, ".gitignore", ".harness/cache"]
    written += [rel for rel in PROJECT_OWNED if not (target / rel).exists()]
    return next((rel for rel in written if not (target / rel).resolve().is_relative_to(target)), None)


def preflight(target: Path) -> str | None:
    """Valida tudo o que será lido ou escrito antes da primeira escrita."""
    if rel := outside_target(target):
        return f"{rel} aponta para fora do projeto (symlink); nada foi alterado."
    parsers = {SETTINGS_FILE: json.loads, STATE_FILE: lambda text: dict(json.loads(text)["files"]), TOML_FILE: tomllib.loads}
    for rel, parse in parsers.items():
        path = target / rel
        if not path.exists():
            continue
        try:
            parse(path.read_text(encoding="utf-8"))
        except (ValueError, KeyError, TypeError) as exc:
            return f"{rel} ilegível ({exc}); corrija o arquivo e rode de novo. Nada foi alterado."
    return None


def refusal(args: argparse.Namespace, target: Path, same: bool) -> str | None:
    if not target.is_dir():
        return f"diretório não encontrado: {target}"
    if args.force and not args.update:
        return "--force só vale com --update."
    if same and args.update:
        return ("--update precisa de outra origem: faça um clone da versão desejada do template e rode o install.py "
                "dele apontando para este projeto.")
    return preflight(target)


def finish(target: Path, log: Log) -> None:
    if not log.dry:
        for hook in (target / ".claude/hooks").glob("*.py"):
            if not hook.is_symlink():  # link do usuário pode apontar para fora do projeto
                hook.chmod(0o755)
        subprocess.run([sys.executable, str(target / ".harness/scripts/detect_stack.py"), "--root", str(target), "--quiet"])
    print("\n[harness] resumo:\n" + log.summary())
    if log.items["mantido (difere do harness)"]:
        print("\n[harness] arquivos diferentes do harness foram mantidos. `--update` traz a versão nova; os editados "
              "localmente ou que já eram do projeto só são sobrescritos com `--update --force` (cópia em .harness/cache/backup/).")


def next_steps(target: Path, speckit: bool) -> None:
    claude_md = target / "CLAUDE.md"
    if speckit and claude_md.exists() and "@.specify/memory/constitution.md" not in claude_md.read_text(encoding="utf-8"):
        print("\n[harness] dica: adicione a linha `@.specify/memory/constitution.md` ao seu CLAUDE.md para carregar a constitution em toda sessão.")
    steps = ["/harness-detect            → ver stack e ferramentas de teste; aprovar as que faltam"]
    if speckit:
        steps += ["/speckit-constitution      → ajustar a constitution ao projeto (nome, restrições de stack)",
                  "/speckit-specify <feature> → começar o fluxo SDD"]
    print("\n[harness] próximos passos (no Claude Code, dentro do projeto):")
    for i, step in enumerate(steps, 1):
        print(f"  {i}. {step}")
    print("  Aceite o diálogo de confiança da pasta: hooks e permissões do projeto só valem depois disso.")


def apply(args: argparse.Namespace, target: Path, same: bool, log: Log) -> bool:
    """Executa a instalação; devolve se o projeto usa Spec Kit."""
    speckit = speckit_enabled(target) if args.speckit is None else args.speckit
    if speckit:  # antes de copiar: o init do Spec Kit pode criar arquivos em .claude/
        setup_speckit(target, args.speckit_version, log) if not log.dry else log.add("criado", "(Spec Kit — dry-run)")
    if same:
        bootstrap_template(target, log, args.keep_template_files)
    else:
        installer = Installer(target, args.update, args.force, log)
        installer.run()
        merge_settings(target, installer.recorded, installer.backup, log)
    save_speckit_choice(target, speckit, log)
    if speckit and not log.dry:
        register_extension(target, args.speckit_version, log)
    update_gitignore(target, log)
    return speckit


def main(argv: list[str] | None = None) -> int:
    if sys.version_info < (3, 11):
        print("[harness] requer Python >= 3.11 (tomllib).")
        return 1
    args = parse_args(argv)
    target = Path(args.target if args.target and not args.here else ".").resolve()
    same = target == SOURCE
    if reason := refusal(args, target, same):
        print(f"[harness] {reason}")
        return 1
    print(f"[harness] origem {SOURCE} (v{read_version(SOURCE)}) → destino {target}"
          + (" [modo template]" if same else "") + (" [dry-run]" if args.dry_run else ""))
    if args.update and not check_update(target, args.allow_downgrade):
        return 1
    log = Log(args.dry_run)
    speckit = apply(args, target, same, log)
    finish(target, log)
    next_steps(target, speckit)
    return 0


if __name__ == "__main__":
    sys.exit(main())
