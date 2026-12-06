"""As telas que saíram do app1.py para tabs/ continuam ligadas ao app1 pelos mesmos nomes."""
from __future__ import annotations

import ast
import builtins
import importlib.util
import symtable

import pytest

from tests.fonte_telas import RAIZ, TELAS, fonte_tela


def _arvore_app():
    return ast.parse((RAIZ / "app1.py").read_text(encoding="utf-8"))


def _inicio_dispatcher(arvore: ast.Module) -> int:
    for indice, node in enumerate(arvore.body):
        teste = getattr(node, "test", None)
        if (
            isinstance(node, ast.If)
            and isinstance(teste, ast.Compare)
            and isinstance(teste.left, ast.Name)
            and teste.left.id == "menu"
            and isinstance(teste.ops[0], ast.Eq)
            and getattr(teste.comparators[0], "value", None) == "Sobre"
        ):
            return indice
    raise AssertionError('dispatcher "if menu == \\"Sobre\\":" não encontrado')


def _nomes_do_modulo(stmts) -> set[str]:
    """Nomes ligados no nível do módulo (sem entrar em funções, classes e comprehensions)."""
    nomes: set[str] = set()

    class Visitante(ast.NodeVisitor):
        def visit_FunctionDef(self, node):
            nomes.add(node.name)

        visit_AsyncFunctionDef = visit_FunctionDef

        def visit_ClassDef(self, node):
            nomes.add(node.name)

        def visit_Lambda(self, node):
            pass

        def visit_ListComp(self, node):
            pass

        visit_SetComp = visit_DictComp = visit_GeneratorExp = visit_ListComp

        def visit_Name(self, node):
            if isinstance(node.ctx, ast.Store):
                nomes.add(node.id)

        def visit_Import(self, node):
            nomes.update((alias.asname or alias.name).split(".")[0] for alias in node.names)

        visit_ImportFrom = visit_Import

    for stmt in stmts:
        Visitante().visit(stmt)
    return nomes


def _nomes_lidos_de_api(fonte: str) -> set[str]:
    return {
        node.slice.value
        for node in ast.walk(ast.parse(fonte))
        if isinstance(node, ast.Subscript)
        and isinstance(node.value, ast.Name)
        and node.value.id == "api"
        and isinstance(node.slice, ast.Constant)
    }


@pytest.mark.parametrize("tela", sorted(TELAS))
def test_tela_movida_so_le_nomes_que_o_app1_define_antes_do_dispatcher(tela):
    arvore = _arvore_app()
    definidos = _nomes_do_modulo(arvore.body[:_inicio_dispatcher(arvore)]) | {"__file__"}
    faltando = _nomes_lidos_de_api(fonte_tela(tela)) - definidos
    assert not faltando, f"{tela}: nomes ausentes no app1 {sorted(faltando)}"


@pytest.mark.parametrize("tela", sorted(TELAS))
def test_tela_movida_nao_tem_nome_indefinido(tela):
    fonte = fonte_tela(tela)
    modulo = _nomes_do_modulo(ast.parse(fonte).body)
    tabela = symtable.symtable(fonte, f"tabs/{TELAS[tela]}.py", "exec")

    def escopos(t):
        yield t
        for filho in t.get_children():
            yield from escopos(filho)

    indefinidos = {
        simbolo.get_name()
        for escopo in escopos(tabela)
        if escopo.get_type() != "module"
        for simbolo in escopo.get_symbols()
        if simbolo.is_global() and simbolo.is_referenced()
    } - modulo - set(dir(builtins))
    assert not indefinidos, f"{tela}: {sorted(indefinidos)}"


@pytest.mark.parametrize("tela", sorted(TELAS))
def test_dispatcher_chama_a_tela_movida(tela):
    fonte = (RAIZ / "app1.py").read_text(encoding="utf-8")
    modulo = TELAS[tela]
    assert f"from tabs.{modulo} import render as render_{modulo}\n" in fonte
    assert f"render_{modulo}(globals())" in fonte


def test_dispatcher_nao_tem_ramo_repetido_nem_inalcancavel(monkeypatch):
    spec = importlib.util.spec_from_file_location(
        "check_menu_dispatch_uniqueness", RAIZ / "scripts" / "check_menu_dispatch_uniqueness.py"
    )
    verificador = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verificador)
    monkeypatch.chdir(RAIZ)
    assert verificador.main() == 0
