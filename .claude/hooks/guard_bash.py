#!/usr/bin/env python3
"""PreToolUse(Bash): bloqueia comandos destrutivos/perigosos e pede confirmação para os arriscados.

Complementa as regras de `permissions` (que casam texto): aqui analisamos cada sub-comando
(&&, ||, ;, |, subshells, `bash -c '...'`) com regras semânticas.
"""
from __future__ import annotations

import re
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _hooklib import fail_closed, pretool, read_input  # noqa: E402

SECRET_FILE = re.compile(
    r"(^|/)(\.env(\.(?!example\b|sample\b|template\b|dist\b)[\w.-]+)?|id_(rsa|ed25519|ecdsa)(\.pub)?|"
    r"[\w.-]+\.(pem|key|p12|pfx|jks|keystore)|credentials(\.json)?|\.npmrc|\.pypirc|\.netrc|\.git-credentials|"
    r"secrets?\.(ya?ml|json|properties))$")
READERS = {"cat", "less", "more", "head", "tail", "bat", "grep", "rg", "strings", "xxd", "od", "base64",
           "cp", "scp", "rsync", "curl", "wget", "nc", "tee", "awk", "sed", "diff", "vim", "nano", "code"}
DANGEROUS_RM_TARGETS = {"/", "/*", "~", "~/", "~/*", "$HOME", "${HOME}", "$HOME/", ".", "./", "..", "../", "*", ".*",
                        ".git", ".git/", "/home", "/usr", "/etc", "/var", "/opt", "/root"}
SQL_DESTRUCTIVE = re.compile(r"\b(drop\s+(table|database|schema)|truncate\s+table|truncate\s+\w+|delete\s+from\s+\w+\s*(;|$|\"|'))",
                             re.I)


def split_segments(cmd: str) -> list[str]:
    """Divide em sub-comandos respeitando aspas; inclui conteúdo de $(...) e `...`."""
    segments, buf, quote, i = [], "", None, 0
    while i < len(cmd):
        ch = cmd[i]
        if quote:
            buf += ch
            if ch == quote:
                quote = None
            elif ch == "\\" and quote == '"' and i + 1 < len(cmd):
                buf += cmd[i + 1]
                i += 1
        elif ch in "'\"":
            quote = ch
            buf += ch
        elif cmd.startswith(("&&", "||"), i):
            segments.append(buf)
            buf = ""
            i += 1
        elif ch in ";|&\n":
            segments.append(buf)
            buf = ""
        else:
            buf += ch
        i += 1
    segments.append(buf)
    inner = re.findall(r"\$\(([^()]*)\)|`([^`]*)`", cmd)
    for a, b in inner:
        segments.extend(split_segments(a or b))
    return [s.strip().lstrip("({ ").rstrip(")} ") for s in segments if s.strip()]


def tokens(segment: str) -> list[str]:
    try:
        toks = shlex.split(segment, comments=True)
    except ValueError:
        toks = segment.split()
    while toks and (re.match(r"^\w+=", toks[0]) or toks[0] in {"time", "nice", "nohup", "timeout", "command", "builtin", "exec"}):
        toks = toks[1:] if not (toks[0] == "timeout" and len(toks) > 1) else toks[2:]
    return toks


def check_segment(seg: str, depth: int = 0) -> tuple[str, str] | None:
    toks = tokens(seg)
    if not toks:
        return None
    prog = Path(toks[0]).name
    args = toks[1:]
    flags = {a for a in args if a.startswith("-")}
    positional = [a for a in args if not a.startswith("-")]

    # shells aninhados: analisa o script interno
    if prog in {"bash", "sh", "zsh", "dash"} and "-c" in args and depth < 3:
        idx = args.index("-c")
        if idx + 1 < len(args):
            for inner in split_segments(args[idx + 1]):
                verdict = check_segment(inner, depth + 1)
                if verdict:
                    return verdict

    if prog in {"sudo", "su", "doas"}:
        return "deny", "privilégios elevados (sudo/su) não são permitidos ao agente. Peça ao usuário para rodar manualmente."
    if prog == "rm" and (flags & {"-r", "-R", "-rf", "-fr", "-Rf", "-fR", "--recursive"} or any(re.match(r"^-[a-zA-Z]*[rR]", f) for f in flags)):
        targets = [a for a in args if not a.startswith("-")]
        bad = [t for t in targets if t in DANGEROUS_RM_TARGETS or t.rstrip("/") in DANGEROUS_RM_TARGETS]
        if bad:
            return "deny", f"`rm -r` em alvo crítico ({', '.join(bad)}). Remova apenas caminhos específicos do projeto."
    if prog in {"mkfs", "fdisk", "parted", "wipefs"} or prog.startswith("mkfs."):
        return "deny", "comando de disco/partição bloqueado."
    if prog == "dd" and any(a.startswith("of=/dev/") for a in args):
        return "deny", "`dd` para dispositivo bloqueado."
    if prog == "chmod" and ("-R" in flags or "--recursive" in flags) and "777" in args:
        return "deny", "`chmod -R 777` bloqueado — use permissões mínimas."

    if prog == "git" and args:
        sub = next((a for a in args if not a.startswith("-")), "")
        if sub == "push":
            if flags & {"-f", "--force"} or any(a.startswith("+") for a in args if not a.startswith("-")):
                return "deny", "`git push --force` bloqueado. Se for realmente necessário, o usuário deve rodar manualmente."
            if any(f.startswith("--force-with-lease") for f in flags):
                return "ask", "push com --force-with-lease reescreve histórico remoto."
            if flags & {"-d", "--delete"} or any(a.startswith(":") for a in positional):
                return "ask", "push que remove branch/tag remota."
        if "--no-verify" in flags:
            return "deny", "`--no-verify` pula os git hooks de qualidade. Corrija o problema em vez de contorná-lo."
        if sub == "reset" and "--hard" in flags:
            return "ask", "`git reset --hard` descarta alterações locais."
        if sub == "clean" and any(re.match(r"^-[a-zA-Z]*f", f) for f in flags):
            return "ask", "`git clean -f` apaga arquivos não versionados."
        if sub in {"checkout", "restore"} and ("." in args or "--" in args) and "--staged" not in flags and "-b" not in flags:
            return "ask", f"`git {sub}` pode descartar alterações não commitadas."
        if sub == "branch" and "-D" in flags:
            return "ask", "`git branch -D` remove branch sem checar merge."
        if sub == "stash" and any(a in {"drop", "clear"} for a in args):
            return "ask", "descartar stash é irreversível."
        if sub in {"filter-branch", "filter-repo"}:
            return "ask", "reescrita de histórico."
        if sub == "config" and "--global" in flags:
            return "ask", "alteração de configuração global do git."

    if prog in READERS:
        files = positional[1:] if prog in {"grep", "rg", "awk", "sed"} else positional[:-1] if prog in {"cp", "scp", "rsync"} else positional
        for a in files:
            if SECRET_FILE.search(a.strip("'\"")):
                return "deny", f"acesso a arquivo de segredo ({a}). Use .env.example / variáveis documentadas; nunca leia segredos reais."
    if prog == "printenv" or (prog == "env" and not args) or (prog == "export" and (not args or "-p" in flags)):
        return "ask", "listar variáveis de ambiente pode expor segredos."

    if prog == "docker":
        if args[:2] == ["system", "prune"] or (args[:1] == ["volume"] and args[1:2] in (["rm"], ["prune"])):
            return "ask", "remoção de recursos Docker (pode apagar dados de volumes)."
        if args[:1] == ["compose"] and "down" in args and ("-v" in flags or "--volumes" in flags):
            return "ask", "`docker compose down -v` apaga volumes (dados de banco)."
    if (prog, tuple(args[:1])) in {("npm", ("publish",)), ("pnpm", ("publish",)), ("yarn", ("publish",)),
                                   ("uv", ("publish",)), ("poetry", ("publish",)), ("twine", ("upload",)),
                                   ("gh", ("release",))} or (
            prog in {"mvn", "./mvnw", "mvnw"} and "deploy" in args) or (prog in {"gradle", "./gradlew"} and any("publish" in a for a in args)):
        return "ask", "publicação de artefato/release."
    if (prog in {"mvn", "./mvnw", "mvnw"} and any("flyway:clean" in a for a in args)) or (prog == "flyway" and "clean" in args):
        return "deny", "`flyway clean` apaga o schema inteiro."
    if prog == "alembic" and "downgrade" in args:
        return "ask", "downgrade de migration."
    if prog in {"psql", "mysql", "sqlite3", "mongosh"} or "psql" in seg:
        if SQL_DESTRUCTIVE.search(seg):
            return "ask", "SQL destrutivo (DROP/TRUNCATE/DELETE sem WHERE)."
    return None


def check(cmd: str) -> tuple[str, str] | None:
    if re.search(r"(curl|wget)\b[^|;&]*\|\s*(sudo\s+)?(ba|z|da)?sh\b|(curl|wget)\b[^|;&]*\|\s*python3?\b", cmd):
        return "deny", "pipe de download direto para shell/interpretador (curl | sh). Baixe, revise e execute explicitamente."
    if re.search(r":\(\)\s*\{\s*:\|:&\s*\};:", cmd):
        return "deny", "fork bomb."
    verdicts = [v for seg in split_segments(cmd) if (v := check_segment(seg))]
    deny = next((v for v in verdicts if v[0] == "deny"), None)
    return deny or (verdicts[0] if verdicts else None)


def main() -> None:
    payload = read_input()
    cmd = (payload.get("tool_input") or {}).get("command", "")
    verdict = check(cmd) if cmd else None
    if verdict:
        pretool(*verdict)
    sys.exit(0)


if __name__ == "__main__":
    fail_closed(main)
