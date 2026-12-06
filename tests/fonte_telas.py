"""Fonte das telas que saíram do app1.py para tabs/, para os testes que leem o código.

Cada tela virou `render(api)` em tabs/<módulo>.py, com o corpo do antigo ramo
`elif menu == ...` intacto depois das linhas `nome = api["nome"]`.
"""
from __future__ import annotations

import ast
import textwrap
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]

TELAS = {
    "Conselho e Diretoria": "conselho_diretoria",
    "Evolução": "evolucao",
    "Scatter Plot": "scatter_plot",
    "Rankings": "rankings",
    "DRE Conglomerado Prudencial": "dre_conglomerado",
    "DRE Individual": "dre_individual",
    "Carteira 4.966": "carteira_4966_view",
    "Taxas de Juros por Produto": "taxas_juros",
    "Pagamentos": "pagamentos",
    "Atualizar Base": "atualizar_base",
}


def fonte_tela(tela: str) -> str:
    return (RAIZ / "tabs" / f"{TELAS[tela]}.py").read_text(encoding="utf-8")


def corpo_tela(tela: str) -> str:
    """Corpo de render sem as linhas que buscam nomes no app1, sem a indentação da função."""
    fonte = fonte_tela(tela)
    linhas = fonte.splitlines(keepends=True)
    render = next(
        node for node in ast.parse(fonte).body
        if isinstance(node, ast.FunctionDef) and node.name == "render"
    )
    inicio = next(
        stmt.lineno for stmt in render.body
        if not (isinstance(stmt, ast.Assign) and ast.unparse(stmt.value).startswith("api["))
    )
    return textwrap.dedent("".join(linhas[inicio - 1:render.end_lineno]))


def fonte_app_com_telas() -> str:
    """app1.py seguido do código de todas as telas movidas."""
    partes = [(RAIZ / "app1.py").read_text(encoding="utf-8")]
    partes += [fonte_tela(tela) for tela in TELAS]
    return "\n".join(partes)
