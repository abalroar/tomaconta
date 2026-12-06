#!/usr/bin/env python3
"""Valida o dispatcher de menu do app1.py.

Uma tela pode ter mais de um ramo quando cada um trata uma visão (por exemplo
`menu == "Carteira 4.966" and carteira_4966_visao == "Estágios (4060)"`). O que
não pode haver é:
- dois ramos com a mesma condição;
- um ramo que nunca roda porque um ramo anterior só com `menu == "X"` já captura a tela;
- rótulo crítico sem nenhum ramo.
"""

from __future__ import annotations

import ast
import sys
from collections import Counter
from pathlib import Path

APP_FILE = Path("app1.py")
CRITICAL_LABELS = [
    "DRE (Ind. e Congl.)",
    "Carteira 4.966",
]


def _is_menu_compare(node: ast.AST) -> str | None:
    if (
        isinstance(node, ast.Compare)
        and isinstance(node.left, ast.Name)
        and node.left.id == "menu"
        and len(node.ops) == 1
        and isinstance(node.ops[0], ast.Eq)
        and isinstance(node.comparators[0], ast.Constant)
        and isinstance(node.comparators[0].value, str)
    ):
        return node.comparators[0].value
    return None


def _labels(test: ast.AST) -> set[str]:
    return {label for node in ast.walk(test) if (label := _is_menu_compare(node))}


def _dispatch_chain(tree: ast.Module) -> list[ast.If] | None:
    for node in tree.body:
        if isinstance(node, ast.If) and _is_menu_compare(node.test) == "Sobre":
            chain = [node]
            while len(chain[-1].orelse) == 1 and isinstance(chain[-1].orelse[0], ast.If):
                chain.append(chain[-1].orelse[0])
            return chain
    return None


def main() -> int:
    if not APP_FILE.exists():
        print(f"ERRO: arquivo não encontrado: {APP_FILE}")
        return 2

    chain = _dispatch_chain(ast.parse(APP_FILE.read_text(encoding="utf-8")))
    if chain is None:
        print('ERRO: início do dispatcher não encontrado: if menu == "Sobre":')
        return 2

    conditions = Counter(ast.unparse(branch.test) for branch in chain)
    duplicates = {cond: count for cond, count in conditions.items() if count > 1}

    unreachable = []
    captured: dict[str, int] = {}
    for branch in chain:
        for label in _labels(branch.test):
            if label in captured:
                unreachable.append((branch.lineno, label, captured[label]))
        exact = _is_menu_compare(branch.test)
        if exact is not None:
            captured.setdefault(exact, branch.lineno)

    seen = set().union(*(_labels(branch.test) for branch in chain))
    missing = [label for label in CRITICAL_LABELS if label not in seen]

    if duplicates or unreachable or missing:
        print("Falha no dispatcher de menu.")
        for cond, count in sorted(duplicates.items()):
            print(f"- condição repetida {count} vezes: {cond}")
        for line, label, first in unreachable:
            print(f"- linha {line}: ramo de {label!r} nunca roda (capturado na linha {first})")
        for label in missing:
            print(f"- rótulo crítico sem ramo: {label!r}")
        return 1

    print(f"OK: {len(chain)} ramos no dispatcher, sem condição repetida nem ramo inalcançável.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
