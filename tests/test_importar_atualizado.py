"""O app recarrega um módulo em memória que ficou para trás de um deploy (Streamlit Cloud)."""
import ast
import importlib
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app1.py"


def _helper():
    arvore = ast.parse(APP.read_text())
    funcao = next(n for n in arvore.body if isinstance(n, ast.FunctionDef) and n.name == "_importar_atualizado")
    namespace = {"importlib": importlib}
    exec(compile(ast.Module(body=[funcao], type_ignores=[]), str(APP), "exec"), namespace)
    return namespace["_importar_atualizado"]


def test_modulo_antigo_em_memoria_e_recarregado():
    importar = _helper()
    modulo = importlib.import_module("utils.pessoas_juridicas_api")
    original = modulo.raiz_cnpj
    del modulo.raiz_cnpj  # cópia em memória anterior ao deploy
    try:
        consultar, raiz = importar("utils.pessoas_juridicas_api", "consultar_pessoas_juridicas", "raiz_cnpj")
        assert raiz("00000060872504") == "60872504"
        assert sys.modules["utils.pessoas_juridicas_api"].raiz_cnpj is raiz
    finally:
        if not hasattr(modulo, "raiz_cnpj"):
            modulo.raiz_cnpj = original


def test_modulo_em_dia_nao_e_recarregado():
    importar = _helper()
    modulo = importlib.import_module("utils.header_navigation")
    antes = modulo.rotulo_menu
    (rotulo,) = importar("utils.header_navigation", "rotulo_menu")
    assert rotulo is antes
