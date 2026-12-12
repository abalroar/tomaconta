import pandas as pd
import pytest

from utils.concessoes_ajustadas_bc import MODALIDADES_SGS, concessoes_das_tabelas


def test_outubro_usa_total_proprio_do_anexo_e_preserva_a_janela():
    datas = pd.to_datetime(["2026-09-01", "2026-10-01", "2026-11-01"])
    sgs = pd.DataFrame({"concessoes_sa_total": [720000, None, 740100]}, index=datas)
    dados, fonte = concessoes_das_tabelas(sgs)
    assert dados["concessoes_sa_total"].tolist() == [721.1, 727.5, 740.1]
    cruzamentos = ["concessoes_sa_livre_pf", "concessoes_sa_livre_pj",
                   "concessoes_sa_direcionado_pf", "concessoes_sa_direcionado_pj"]
    assert dados.loc[datas[1], cruzamentos].sum() == pytest.approx(726.2)
    assert dados.loc[datas[2], cruzamentos].isna().all()
    assert len(dados.columns) == 9 and not set(MODALIDADES_SGS).intersection(dados)
    assert "tabelas 2 a 5" in fonte["source"] and "SGS nos meses fora do anexo" in fonte["source"]
    recorte, ficha = concessoes_das_tabelas(sgs.loc[datas[1]:datas[1]])
    assert list(recorte.index) == [datas[1]] and "SGS nos meses" not in ficha["source"]


def test_periodo_fora_do_anexo_indica_exclusivamente_sgs():
    sgs = pd.DataFrame({"concessoes_sa_total": [740100]}, index=pd.to_datetime(["2026-11-01"]))
    dados, fonte = concessoes_das_tabelas(sgs)
    assert dados.iloc[0]["concessoes_sa_total"] == 740.1
    assert fonte["source"] == "BC · SGS"


@pytest.mark.parametrize("com_anexo", [True, False])
def test_registro_incompleto_preserva_a_modalidade_e_a_origem(monkeypatch, tmp_path, com_anexo):
    from utils import concessoes_ajustadas_bc as bc
    registros = tuple(s for s in bc.bcb_series() if s.code != 24447)
    monkeypatch.setattr(bc, "bcb_series", lambda: registros)
    wide = pd.DataFrame({"concessoes_sa_total": [720_000.]}, index=pd.to_datetime(["2026-10-01"]))
    if not com_anexo:
        wide.attrs["arquivo_concessoes_bc"] = tmp_path / "ausente.json"
    dados, fonte = bc.concessoes_das_tabelas(wide)
    assert len(dados.columns) == 9
    valor = dados["concessoes_sa_direcionado_pf"].iloc[0]
    if com_anexo:
        assert valor == 43.9 and "tabelas 2 a 5" in fonte["source"]
    else:
        assert pd.isna(valor) and "24447" in fonte["source_footer"]
    assert "24447" in fonte["source_note"]


def test_anexo_com_codigo_inesperado_nao_reclassifica_valores(tmp_path):
    import json
    from utils.concessoes_ajustadas_bc import ARQUIVO
    ficha = json.loads(ARQUIVO.read_text())
    ficha["codigos_sgs"][-1] = 99999
    arquivo = tmp_path / "anexo.json"
    arquivo.write_text(json.dumps(ficha))
    wide = pd.DataFrame({"concessoes_sa_total": [720_000.]}, index=pd.to_datetime(["2026-10-01"]))
    wide.attrs["arquivo_concessoes_bc"] = arquivo
    dados, fonte = concessoes_das_tabelas(wide)
    assert dados["concessoes_sa_total"].iloc[0] == 727.5
    assert pd.isna(dados["concessoes_sa_direcionado_pf"].iloc[0])
    assert "24447" in fonte["source_note"] and "99999" in fonte["source_note"]
