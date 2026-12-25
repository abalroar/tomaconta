"""O que pesa na primeira abertura fica fora dela, sem mudar o que aparece na tela."""
import ast
import subprocess
import sys
import tomllib
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
FONTE_APP = (RAIZ / "app1.py").read_text(encoding="utf-8")


def _modulos(nos):
    for no in nos:
        if isinstance(no, ast.Import):
            yield from (item.name for item in no.names)
        elif isinstance(no, ast.ImportFrom):
            yield no.module or ""


def test_app_nao_depende_da_magia_do_streamlit():
    config = tomllib.loads((RAIZ / ".streamlit/config.toml").read_text(encoding="utf-8"))
    assert config["runner"]["magicEnabled"] is False
    from streamlit.runtime.scriptrunner import magic

    # Com a magia desligada, uma expressão solta deixaria de aparecer na tela sem erro nenhum.
    arvore = magic.add_magic(FONTE_APP, "app1.py")
    escritas = [no for no in ast.walk(arvore) if isinstance(no, ast.Attribute) and no.attr == "transparent_write"]
    assert not escritas


def test_topo_do_app_nao_importa_bibliotecas_de_exportacao():
    topo = {nome.split(".")[0] for nome in _modulos(ast.parse(FONTE_APP).body) if nome != "plotly.graph_objects"}
    assert not topo & {"matplotlib", "pptx", "plotly"}


def test_cdsfn_live_carrega_pptx_so_ao_gerar_o_arquivo():
    codigo = "import sys, utils.cdsfn_live as c; print('pptx' in sys.modules); c._carregar_pptx(); print('pptx' in sys.modules)"
    saida = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, capture_output=True, text=True, check=True)
    assert saida.stdout.split() == ["False", "True"]
