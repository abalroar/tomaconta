"""O app recarrega um módulo em memória que ficou para trás de um deploy (Streamlit Cloud)."""
import ast
import importlib
import sys
from pathlib import Path
from types import SimpleNamespace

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


def test_leitor_anterior_ao_deploy_e_cache_da_revisao_sao_realinhados():
    arvore = ast.parse(APP.read_text())
    funcao = next(n for n in arvore.body if isinstance(n, ast.FunctionDef) and n.name == "_alinhar_leitura_publica")
    funcao.decorator_list = []
    leitor = SimpleNamespace(begin_official_read=lambda: None, get_official_read_snapshot=lambda: None)
    cache = SimpleNamespace(get_official_read_snapshot=leitor.get_official_read_snapshot)
    modulos = {"utils.ifdata_cache.official_store": leitor, "utils.ifdata_cache.revision_cache": cache}
    recargas = []

    def recarregar(modulo):
        recargas.append(modulo)
        if modulo is leitor:
            leitor.begin_official_read = lambda *, public_snapshot=None: public_snapshot
            leitor.get_official_read_snapshot = lambda: "nova"
        else:
            cache.get_official_read_snapshot = leitor.get_official_read_snapshot
        return modulo

    escopo = {"importlib": SimpleNamespace(import_module=modulos.__getitem__, reload=recarregar)}
    exec(compile(ast.Module(body=[funcao], type_ignores=[]), str(APP), "exec"), escopo)
    escopo["_alinhar_leitura_publica"]()
    assert leitor.begin_official_read() is None
    assert leitor.begin_official_read(public_snapshot="nova") == cache.get_official_read_snapshot() == "nova"
    escopo["_alinhar_leitura_publica"]()
    assert recargas == [leitor, cache]
