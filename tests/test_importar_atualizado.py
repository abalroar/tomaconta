"""O app recarrega um módulo em memória que ficou para trás de um deploy (Streamlit Cloud)."""
import ast
import importlib
import subprocess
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


def test_app_recupera_leitor_anterior_ao_snapshot_publico():
    # Isola o reload para preservar as classes e os contextos dos demais testes.
    script = """
import os
from streamlit.testing.v1 import AppTest
from utils.ifdata_cache import official_store, revision_cache

os.environ.pop("TOMACONTA_OFFICIAL_STORE_DIR", None)
os.environ["TOMACONTA_PUBLIC_UPDATES"] = "0"
official_store.begin_official_read = lambda base_dir=None: None
revision_cache.get_official_read_snapshot = lambda: None

app = AppTest.from_file("app1.py", default_timeout=30)
app.query_params["menu"] = "Sobre"
app.run()
assert not app.exception, [e.message for e in app.exception]
assert revision_cache.get_official_read_snapshot is official_store.get_official_read_snapshot
leitor = official_store.begin_official_read
app.run()
assert not app.exception, [e.message for e in app.exception]
assert official_store.begin_official_read is leitor
"""
    subprocess.run([sys.executable, "-c", script], cwd=APP.parent, check=True, timeout=90)
