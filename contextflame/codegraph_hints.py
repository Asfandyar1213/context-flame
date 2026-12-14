"""Surgical symbol extraction & @colbymchenry/codegraph integration hints."""

from __future__ import annotations

import ast
import re
import shutil
from pathlib import Path
from typing import Any


JS_SYMBOL_RE = re.compile(r"^(?:export\s+)?(?:async\s+)?(?:function|class|const)\s+([A-Za-z0-9_]+)", re.M)


def is_codegraph_installed() -> bool:
    return shutil.which("codegraph") is not None


def extract_symbols_from_file(file_path: str | Path) -> list[dict[str, Any]]:
    """Extract Python (AST) or JS/TS symbols so agents can query symbols instead of full files."""
    p = Path(file_path)
    if not p.exists() or not p.is_file():
        return []
    text = p.read_text(encoding="utf-8", errors="replace")
    symbols: list[dict[str, Any]] = []

    if p.suffix == ".py":
        try:
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    symbols.append({"name": node.name, "kind": type(node).__name__, "line": node.lineno})
        except SyntaxError:
            pass
    elif p.suffix in (".js", ".ts", ".jsx", ".tsx"):
        for m in JS_SYMBOL_RE.finditer(text):
            line = text[: m.start()].count("\n") + 1
            symbols.append({"name": m.group(1), "kind": "symbol", "line": line})

    return sorted(symbols, key=lambda s: s["line"])


def build_codegraph_hints(file_reads: dict[str, int], workspace_root: str | Path = ".") -> list[dict[str, Any]]:
    hints: list[dict[str, Any]] = []
    root = Path(workspace_root)
    has_cli = is_codegraph_installed()

    for rel_file, count in file_reads.items():
        if count < 2:
            continue
        syms = extract_symbols_from_file(root / rel_file)
        hints.append(
            {
                "file": rel_file,
                "read_count": count,
                "codegraph_installed": has_cli,
                "command": f"npx @colbymchenry/codegraph query {rel_file}",
                "symbols_preview": [s["name"] for s in syms[:8]],
            }
        )
    return hints
