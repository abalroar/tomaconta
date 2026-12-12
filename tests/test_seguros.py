"""Seguros (SES/Susep): recortes do mercado e nomes exibidos."""
import pytest

from tabs.seguros import nome_companhia, nome_grupo_economico
from utils import susep_seguros as S


@pytest.fixture(scope="module")
def dados():
    return S.carregar()


def test_janela_de_12_meses_atravessa_o_ano():
    assert S.janela_12m(202609) == (202510, 202609)
    assert S.janela_12m(202512) == (202501, 202512)


def test_totais_batem_com_a_soma_dos_grupos(dados):
    fim = dados["meta"]["competencia_final"]
    totais = S.totais_12m(dados["seg_mercado_ramo_mensal"], fim)
    grupos = S.mercado_por_grupo(dados["seg_mercado_ramo_mensal"], dados["dim_ramos"], fim)
    assert grupos["premio"].sum() == pytest.approx(totais["premio"], rel=1e-6)
    assert grupos["participacao"].sum() == pytest.approx(1.0)
    assert 0.2 < totais["sinistralidade"] < 0.8


def test_anual_tem_anos_nas_colunas_e_total(dados):
    fim = dados["meta"]["competencia_final"]
    anual = S.anual_por_grupo(dados["seg_mercado_ramo_mensal"], dados["dim_ramos"], fim)
    assert anual.index[-1] == "Total"
    assert list(anual.columns[:-1]) == sorted(anual.columns[:-1])
    assert anual.loc["Total"].iloc[:-1].min() > 100e9


def test_lucro_12m_desacumula_a_dre():
    import pandas as pd

    balanco = pd.DataFrame({"coenti": ["1"] * 3, "damesano": [202509, 202512, 202609],
                            "lucro_liquido": [90.0, 120.0, 100.0]})
    assert S.lucro_12m(balanco, 202609).loc["1"] == pytest.approx(100 + 120 - 90)


def test_nomes_legiveis():
    assert nome_companhia("BRASILPREV SEGUROS E PREVIDÊNCIA S/A(dados a partir de Junho/2002)") == \
        "Brasilprev Seguros e Previdência"
    assert nome_companhia("BTG PACTUAL VIDA E PREVIDÊNCIA S.A.") == "BTG Pactual Vida e Previdência"
    assert nome_grupo_economico("BBMAPFRE") == "BB Mapfre"


def test_margens_conflitantes_nao_duplicam_o_balanco():
    from io import BytesIO
    from zipfile import ZipFile
    import pandas as pd
    from scripts.build_susep import balanco

    with ZipFile(BytesIO(), "w") as z:
        z.writestr("SES_Balanco.csv", "coenti;damesano;cmpid;valor;quadro\n05991;201406;518;14894767;23\n")
        z.writestr("Ses_pl_margem.csv", "coenti;damesano;plajustado;cmr\n05991;201406;0;50\n05991;201406;118224496;50\n")
        mes = balanco(z, 201401)
    assert mes.lucro_liquido.tolist() == [14894767]
    assert pd.isna(mes.pl_ajustado.item())
    assert mes.cmr.item() == 50


def test_lucro_exige_tres_posicoes_validas_e_preserva_zero():
    import pandas as pd
    from tabs.seguros import _bi

    meses = [202509, 202512, 202609]
    balanco = pd.DataFrame({"coenti": ["A"] * 3 + ["B"] * 3, "damesano": meses * 2,
                            "lucro_liquido": [None, 120, 100, 0, 120, 100]})
    lucro = S.lucro_12m(balanco, 202609)
    assert pd.isna(lucro["A"])
    assert lucro["B"] == 220
    assert _bi(lucro["A"]) == "N/D"
    assert _bi(0) == "0,0"


def test_excel_exporta_os_dez_grupos_exibidos_e_o_total_com_mascaras(dados, monkeypatch):
    from io import BytesIO
    import openpyxl
    from tabs import seguros

    fim = dados["meta"]["competencia_final"]
    monkeypatch.setattr(seguros, "_mostrar", lambda *args: None)
    abas = seguros._mercado(dados, fim)
    planilha = openpyxl.load_workbook(BytesIO(seguros._planilha(abas, fim)))
    grupos = planilha["Grupos de ramos 12M"]
    assert grupos.max_row == planilha["Prêmio anual"].max_row == 12
    assert grupos["A12"].value == "Total"
    assert grupos["B12"].value == pytest.approx(S.totais_12m(dados["seg_mercado_ramo_mensal"], fim)["premio"])
    assert grupos["C12"].value == 1
    assert grupos["C2"].number_format == "0.0%"
    assert grupos["F1"].value == "Variação sinistralidade (p.p.)"
    assert planilha["Prêmio 12M mensal"].max_column == 4
    assert planilha["Sinistralidade 12M"]["B2"].number_format == "0.0%"
