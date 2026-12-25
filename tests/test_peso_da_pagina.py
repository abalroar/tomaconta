"""Peso do que toda carga de página baixa: logo do cabeçalho e fonte de ícones."""
import ast
import base64
import os
import re
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

RAIZ = Path(__file__).resolve().parents[1]
FONTE = (RAIZ / "app1.py").read_text(encoding="utf-8")
LOGO = RAIZ / "data" / "logo.jpg"
ALTURA_EXIBIDA_PX = 36


def _carregar_logo():
    """Extrai a função do app1.py sem executar a página inteira."""
    funcao = next(
        no for no in ast.parse(FONTE).body
        if isinstance(no, ast.FunctionDef) and no.name == "_carregar_logo_base64"
    )
    funcao.decorator_list = []
    escopo = {
        "os": os, "base64": base64, "BytesIO": BytesIO, "PILImage": Image,
        "_perf_start": lambda nome: None, "_perf_log": lambda nome: "",
    }
    exec(compile(ast.Module([funcao], []), "app1.py", "exec"), escopo)
    return escopo["_carregar_logo_base64"]


def _abrir(logo_base64):
    return Image.open(BytesIO(base64.b64decode(logo_base64)))


def _largura_usada_no_cabecalho():
    return int(re.search(r"_carregar_logo_base64\(LOGO_PATH, target_width=(\d+)\)", FONTE).group(1))


def test_logo_do_cabecalho_e_leve_e_nitido_em_tela_3x():
    logo_base64 = _carregar_logo()(str(LOGO), target_width=_largura_usada_no_cabecalho())
    assert len(logo_base64) < 40_000
    assert _abrir(logo_base64).height >= 3 * ALTURA_EXIBIDA_PX
    assert f"background-size: auto {ALTURA_EXIBIDA_PX}px" in (
        RAIZ / "utils" / "header_navigation.py").read_text(encoding="utf-8")


@pytest.mark.parametrize("largura", [48, 132, 890, 1000])
def test_logo_sai_na_largura_pedida_sem_distorcer(largura):
    original = Image.open(LOGO)
    imagem = _abrir(_carregar_logo()(str(LOGO), target_width=largura))
    assert imagem.width == largura
    assert abs(imagem.height - original.height * largura / original.width) <= 0.5
    assert imagem.info.get("icc_profile") == original.info.get("icc_profile")


def test_logo_ausente_nao_derruba_o_cabecalho():
    assert _carregar_logo()(str(RAIZ / "nao_existe.jpg"), target_width=132) == ""


def test_fonte_de_icones_vem_do_streamlit():
    """A importação do Google repetia, com 5,3 MB, a fonte que o Streamlit já serve."""
    import streamlit

    fontes = [FONTE] + [
        arquivo.read_text(encoding="utf-8")
        for pasta in ("tabs", "utils") for arquivo in (RAIZ / pasta).rglob("*.py")
    ]
    assert not any("family=Material+Symbols" in texto for texto in fontes)
    estatico = Path(streamlit.__file__).parent / "static" / "static"
    assert list((estatico / "media").glob("MaterialSymbols-Rounded*.woff2"))
    assert any("font-family:Material Symbols Rounded" in css.read_text(encoding="utf-8")
               for css in (estatico / "css").glob("*.css"))
