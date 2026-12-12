"""FGC · Res. 5.114: o cálculo nativo reproduz o painel público de referência."""
import json
from collections import Counter
from pathlib import Path

import pandas as pd
import pytest

from utils import fgc_5114 as F

REFERENCIA = json.loads((Path(__file__).parent / "fixtures" / "fgc_5114_referencia.json").read_text())["linhas"]
# Trimestres em que o IF.data de hoje difere do usado pelo painel (reenvio posterior à coleta dele).
REVISOES_IFDATA = {
    ("10664513", "2025-06-30"), ("11285104", "2025-03-31"), ("11285104", "2026-03-31"),
    ("58616418", "2025-06-30"), ("62144175", "2025-03-31"), ("62144175", "2025-09-30"),
}


@pytest.fixture(scope="module")
def apuracao():
    presenca: dict[str, list[str]] = {}
    for linha in REFERENCIA:
        presenca.setdefault(linha["id_if"], []).append(linha["data_base"])
    quadro = F.apurar(F.carregar_insumos(), presenca=presenca)
    return {(r["id_if"], r["data_base"]): r for r in quadro.to_dict("records")}


def test_fatores_indexados_pela_data_base():
    assert [F.f_n(t) for t in ("2024-06-30", "2025-03-31", "2025-09-30", "2026-06-30", "2026-09-30", "2029-03-31")] == \
        [1.0, .875, .75, .625, .5, 0.0]
    assert [F.f_linha_n(t) for t in ("2026-06-30", "2026-09-30", "2027-03-31", "2028-09-30")] == [0, .05, .15, 1]


def test_reproduz_vr_excedente_ma_gatilhos_e_status(apuracao):
    placar = Counter()
    for ref in REFERENCIA:
        meu = apuracao[(ref["id_if"], ref["data_base"])]
        for campo in ("vr", "excedente", "ma_5114", "ma_5295"):
            placar[campo] += abs(meu[campo] - (ref[campo] or 0)) < 1
        for campo in ("gatilho_i", "gatilho_ii", "gatilho_iii", "status_5114", "status_5295"):
            esperado = ref[campo]
            if campo.startswith("status_"):
                esperado = esperado.replace("Desenquadrado", "A alocar").replace("Enquadrado", "MA zero")
            placar[campo] += meu[campo] == esperado
        placar["origem"] += meu["vr_origem"] == {"calculado": "estimado"}.get(ref["vr_origem"], ref["vr_origem"])
    assert set(placar.values()) == {len(REFERENCIA)}, placar


def test_cr_e_pla_efetivos_so_divergem_onde_o_ifdata_foi_revisado(apuracao):
    divergentes = {
        (ref["id_if"], ref["data_base"])
        for ref in REFERENCIA
        for campo in ("cr_efetivo", "pla_efetivo")
        if abs(apuracao[(ref["id_if"], ref["data_base"])][campo] - ref[campo]) >= 1
    }
    assert divergentes <= REVISOES_IFDATA


def test_serie_nativa_preenche_lacunas_e_mantem_jun26():
    quadro = F.apurar(F.carregar_insumos())
    jun = quadro[quadro.data_base == "2026-06-30"]
    assert len(jun) == 35
    desenq = jun[jun.status_5295.str.startswith("A alocar")].sort_values("ma_5295", ascending=False)
    assert desenq.nome.tolist() == ["Sofisa", "Original", "Digimais"]
    assert desenq.ma_5295.sum() == pytest.approx(8.07e9, rel=.01)
    # O painel de referência não gravou o Pine em jun/25; a série nativa tem o trimestre.
    assert ((quadro.nome == "Pine") & (quadro.data_base == "2025-06-30")).any()


def test_status_prioriza_montante_mesmo_sem_gatilho_i():
    assert F.status(False, 10.0, "reportado") == "A alocar"
    assert F.status(True, 0.0, "reportado") == "Monitorar"
    assert F.status(True, 1.0, "estimado") == "A alocar (VR estim.)"


def exemplo(periodo="202609", *, cr=200, pl=30, ar=20):
    chave = f"EX|{periodo}"
    return {
        "instituicoes": [{"id_if": "EX", "nome": "Exemplo", "inicio": F.data_base_de(periodo)}],
        "passivo": {chave: {"e": cr * 1e6, "pl": pl * 1e6, "a3": 0, "a4": 100e6, "c1": 0, "c2": 0}},
        "r4010": {chave: {"vr": 100e6, "ar": None if ar is None else ar * 1e6}},
    }


def test_base_historica_independe_do_recorte_e_ausencia_nao_e_zero():
    dados = exemplo(cr=100, pl=10)
    parcial = F.apurar(dados).iloc[0]
    assert pd.isna(parcial.base) and pd.isna(parcial.ma_i) and pd.isna(parcial.ma_5295)
    dados["passivo"]["EX|202312"] = dict(dados["passivo"]["EX|202609"])
    completo = F.apurar(dados).iloc[0]
    assert completo.base == 40e6 and completo.ma_i == 20e6
    assert "dez/23" in completo.base_origem and "PL" in completo.pla_origem
    assert completo.vr_origem == "reportado" and "4010" in completo.ar_origem


def test_coleta_e_apuracao_distinguem_nulo_de_zero(monkeypatch):
    from scripts import atualizar_fgc_5114 as coleta
    from unittest.mock import Mock
    dados = exemplo()
    resposta = Mock()
    resposta.json.return_value = {"value": [
        {"CodInst": "1", "Conta": F.CONTAS_IFDATA[k][1], "Saldo": v} for k, v in [("pl", None), ("c1", 0)]
    ]}
    monkeypatch.setattr(coleta.requests, "get", lambda *args, **kwargs: resposta)
    linha = coleta._passivo_trimestre("202609", {"00000001"})["00000001"]
    assert linha.get("pl") is None and linha["c1"] == 0
    del dados["passivo"]["EX|202609"]["pl"]
    del dados["passivo"]["EX|202609"]["a4"]
    row = F.apurar(dados).iloc[0]
    assert pd.isna(row.pla) and pd.isna(row.vr_estimado) and row.vr == 100e6
    assert pd.isna(row.gatilho_i) and pd.isna(row.ma_5295)


def test_ar_ausente_so_impede_o_maximo_com_fator_ativo():
    assert F.apurar(exemplo("202606", ar=None)).iloc[0].ma_5295 == 0
    linha = F.apurar(exemplo(ar=None)).iloc[0]
    assert pd.isna(linha.ma_iii) and pd.isna(linha.ma_5295) and linha.ma_5114 == 0
    assert linha.status_5295 == "N/D"


def test_vigencia_e_maior_dos_tres_montantes():
    assert F.f_linha_n("2026-06-30") == 0 and F.f_linha_n("2026-07-01") == .05
    assert F.apurar(exemplo("202606")).iloc[0].status_5295 == "MA zero"
    ii = F.apurar(exemplo(pl=5, ar=200)).iloc[0]
    assert not ii.gatilho_i and ii.gatilho_ii and ii.ma_5295 == 2.5e6 and ii.status_5295 == "A alocar"
    dados = exemplo(cr=124.5, pl=8)
    dados["passivo"]["EX|202312"] = dict(dados["passivo"]["EX|202609"], a4=0)
    linha = F.apurar(dados).iloc[0]
    assert (linha.ma_i, linha.ma_ii, linha.ma_iii) == (2e6, 1e6, 4e6)
    assert linha.ma_5295 == 4e6 and linha.ma_5114 == 2e6


@pytest.mark.parametrize("ar", [20, None])
def test_gatilho_iii_coerente_no_ranking_e_nos_arquivos(ar):
    from io import BytesIO
    from openpyxl import load_workbook
    from pptx import Presentation
    from tabs.fgc_5114 import _conclusao, _planilha, _resumo_instituicao, _tabela
    from utils.fgc_5114_pptx import gerar_apresentacao
    quadro = F.apurar(exemplo(ar=ar))
    data = quadro.data_base.iloc[0]
    esperado = "0,004" if ar else "N/D"
    assert not quadro.gatilho_i.iloc[0]
    assert quadro.status_5295.iloc[0] == ("A alocar" if ar else "N/D")
    for texto in (_conclusao(quadro, data, "5295"), _resumo_instituicao(quadro, "5295"), _tabela(quadro, "5295", data)):
        assert esperado in texto and "enquadrad" not in texto.lower()
    wb = load_workbook(BytesIO(_planilha(quadro, "5295", data)), data_only=True)
    linha = {k.value: v for k, v in zip(wb.worksheets[0][1], wb.worksheets[0][2])}
    assert linha["MA TPF estimado 5.114+5.295"].value == (4e6 if ar else None)
    assert linha["VR/CR"].value == .5 and "%" in linha["VR/CR"].number_format
    assert "proxy" in linha["Origem do PLA"].value
    prs = Presentation(BytesIO(gerar_apresentacao(quadro, "5295", data)))
    textos = " ".join(f.text for f in prs.slides[0].shapes if f.has_text_frame)
    assert esperado in textos and "enquadrad" not in textos.lower()
    serie = next(f.chart for f in prs.slides[2].shapes if f.has_chart).series[0]
    assert serie.values[0] == (.004 if ar else None)


def test_excel_fgc_respeita_data_e_mantem_status_indeterminado_vazio():
    from io import BytesIO
    from openpyxl import load_workbook
    from tabs.fgc_5114 import _planilha
    quadro = pd.concat([F.apurar(exemplo(ar=None)), F.apurar(exemplo("202612", ar=None))])
    wb = load_workbook(BytesIO(_planilha(quadro, "5295", "2026-09-30")), data_only=True)
    assert wb["Apuração completa"].max_row == 2
    for ws in wb.worksheets[:2]:
        assert "N/D" not in [c.value for c in ws[2]]
