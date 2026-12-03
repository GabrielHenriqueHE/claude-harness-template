#!/usr/bin/env python3
"""Complexidade ciclomática embutida (sem dependências externas).

- Python: cálculo via `ast`, compatível com o critério do radon (sem contar `assert`).
- Java/Kotlin: ESTIMATIVA heurística por contagem de pontos de decisão por método.
  Para números oficiais em Java, use PMD (CyclomaticComplexity) via `mvn pmd:check`.

Uso:
    python3 complexity.py [--max N] [--json] <arquivos ou diretórios...>
Saída: lista de funções/métodos acima do limite; exit 1 se houver violações.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "target", "build", "dist",
             "__pycache__", ".mypy_cache", ".pytest_cache", "mutants", ".harness", ".specify", ".claude"}


@dataclass
class Block:
    file: str
    name: str
    line: int
    complexity: int
    method: str  # "ast" (exato) ou "heuristic" (estimativa)


# ----------------------------------------------------------------------------- Python
class _PyVisitor(ast.NodeVisitor):
    def __init__(self, file: str) -> None:
        self.file = file
        self.blocks: list[Block] = []
        self._stack: list[str] = []

    def _function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        qual = ".".join([*self._stack, node.name])
        cc = 1 + _py_decisions(node)
        self.blocks.append(Block(self.file, qual, node.lineno, cc, "ast"))
        self._stack.append(node.name)
        self.generic_visit(node)
        self._stack.pop()

    visit_FunctionDef = _function
    visit_AsyncFunctionDef = _function

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._stack.append(node.name)
        self.generic_visit(node)
        self._stack.pop()


def _py_decisions(func: ast.AST) -> int:
    """Conta pontos de decisão no corpo da função, sem descer em funções/classes aninhadas."""
    total = 0
    todo = list(ast.iter_child_nodes(func))
    while todo:
        node = todo.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        if isinstance(node, (ast.If, ast.IfExp, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler)):
            total += 1
        elif isinstance(node, ast.BoolOp):
            total += len(node.values) - 1
        elif isinstance(node, ast.comprehension):
            total += 1 + len(node.ifs)
        elif isinstance(node, ast.match_case):
            wildcard = isinstance(node.pattern, ast.MatchAs) and node.pattern.pattern is None and node.guard is None
            total += 0 if wildcard else 1  # `case _:` é o default, não um ponto de decisão
        todo.extend(ast.iter_child_nodes(node))
    return total


def analyze_python(path: Path) -> list[Block]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"), filename=str(path))
    except SyntaxError:
        return []
    visitor = _PyVisitor(str(path))
    visitor.visit(tree)
    return visitor.blocks


# ----------------------------------------------------------------------------- Java / Kotlin (heurística)
_COMMENTS = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
_STRINGS = re.compile(r'"""(?:.|\n)*?"""|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'')
_GENERIC_WILDCARD = re.compile(r"<\s*\?|\?\s*(?:extends|super)\b")
_DECISIONS = re.compile(r"\b(?:if|for|while|case|catch)\b|&&|\|\||\?(?![.:])")
_NOT_METHOD = {"if", "for", "while", "switch", "catch", "synchronized", "try", "else", "do",
               "return", "new", "when", "fun", "class", "interface", "enum", "record"}
_SIG_TAIL = re.compile(r"(\w+)\s*\([^()]*(?:\([^()]*\)[^()]*)*\)\s*(?:throws\s+[\w.,\s<>]+)?\s*(?::\s*[\w.<>?,\s]+)?\s*$")


def _blank(match: re.Match[str]) -> str:
    return re.sub(r"[^\n]", " ", match.group(0))


def analyze_jvm(path: Path) -> list[Block]:
    src = path.read_text(encoding="utf-8", errors="replace")
    clean = _COMMENTS.sub(_blank, src)
    clean = _STRINGS.sub(_blank, clean)
    blocks: list[Block] = []
    i, n = 0, len(clean)
    while i < n:
        if clean[i] != "{":
            i += 1
            continue
        head = clean[max(0, i - 400):i]
        sig = _SIG_TAIL.search(head)
        end = _match_brace(clean, i)
        if sig and sig.group(1) not in _NOT_METHOD:
            body = _GENERIC_WILDCARD.sub(" ", clean[i:end])
            cc = 1 + len(_DECISIONS.findall(body))
            line = clean.count("\n", 0, i - (len(head) - sig.start())) + 1
            blocks.append(Block(str(path), sig.group(1), line, cc, "heuristic"))
            i = end  # não analisa métodos dentro do método (classes anônimas contam no externo)
        else:
            i += 1
    return blocks


def _match_brace(text: str, start: int) -> int:
    depth = 0
    for j in range(start, len(text)):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return j + 1
    return len(text)


# ----------------------------------------------------------------------------- API
ANALYZERS = {".py": analyze_python, ".java": analyze_jvm, ".kt": analyze_jvm}


def iter_files(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.suffix in ANALYZERS:
            out.append(p)
        elif p.is_dir():
            for f in p.rglob("*"):
                if f.suffix in ANALYZERS and f.is_file() and not (set(f.relative_to(p).parts) & SKIP_DIRS):
                    out.append(f)
    return out


def unparsable(paths: list[str]) -> list[str]:
    """Arquivos Python com erro de sintaxe: não analisados, portanto não aprovados."""
    out = []
    for f in iter_files(paths):
        if f.suffix == ".py":
            try:
                ast.parse(f.read_text(encoding="utf-8", errors="replace"))
            except (SyntaxError, ValueError):
                out.append(str(f))
    return out


def analyze(paths: list[str]) -> list[Block]:
    blocks: list[Block] = []
    for f in iter_files(paths):
        blocks.extend(ANALYZERS[f.suffix](f))
    return blocks


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--max", type=int, default=10, help="limite de complexidade por função/método (default 10)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    blocks = analyze(args.paths)
    over = sorted((b for b in blocks if b.complexity > args.max), key=lambda b: -b.complexity)
    if args.json:
        print(json.dumps({"max": args.max, "analyzed": len(blocks), "violations": [asdict(b) for b in over]},
                         ensure_ascii=False, indent=2))
    else:
        for b in over:
            tag = "" if b.method == "ast" else " (estimativa)"
            print(f"{b.file}:{b.line} {b.name} CC={b.complexity} > {args.max}{tag}")
        print(f"{len(blocks)} funções/métodos analisados, {len(over)} acima do limite {args.max}.")
    return 1 if over else 0


if __name__ == "__main__":
    sys.exit(main())
