"""A apresentação da Res. 5.114 usa objetos nativos do Office, Calibri e uma mensagem por slide."""
from io import BytesIO

import pytest
from pptx import Presentation

from utils import fgc_5114 as F
from utils.fgc_5114_pptx import gerar_apresentacao


@pytest.fixture(scope="module")
def quadro():
    return F.apurar(F.carregar_insumos())


@pytest.mark.parametrize("cenario", ["5114", "5295"])
@pytest.mark.parametrize("data_base", ["2026-06-30", "2025-12-31", "2024-06-30"])
def test_tres_slides_nativos_em_calibri(quadro, cenario, data_base):
    prs = Presentation(BytesIO(gerar_apresentacao(quadro, cenario, data_base)))
    assert len(prs.slides) == 3
    tipos = [{forma.shape_type for forma in slide.shapes} for slide in prs.slides]
    assert any(forma.has_table for forma in prs.slides[0].shapes)
    assert any(forma.has_chart for forma in prs.slides[1].shapes)
    assert any(forma.has_chart for forma in prs.slides[2].shapes)
    assert all(13 not in t for t in tipos)  # nenhuma imagem (MSO_SHAPE_TYPE.PICTURE)
    fontes = {run.font.name for slide in prs.slides for forma in slide.shapes if forma.has_text_frame
              for p in forma.text_frame.paragraphs for run in p.runs}
    assert fontes == {"Calibri"}


def test_titulo_do_primeiro_slide_nomeia_as_desenquadradas(quadro):
    prs = Presentation(BytesIO(gerar_apresentacao(quadro, "5295", "2026-06-30")))
    textos = " ".join(forma.text_frame.text for forma in prs.slides[0].shapes if forma.has_text_frame)
    posicao = quadro[quadro.data_base == "2026-06-30"]
    for nome in posicao[posicao.status_5295.str.startswith("Desenquadrado")].nome:
        assert nome in textos
