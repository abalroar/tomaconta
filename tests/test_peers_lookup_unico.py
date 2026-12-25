"""A tabela de Peers indexa o quadro uma vez, e o índice não sobrevive à montagem."""
import pandas as pd

import app1

BANCOS, PERIODOS = ["Banco A", "Banco B"], ["1/2025", "1/2026"]
LUCRO = "Lucro Líquido Acumulado YTD"


def _quadro():
    return pd.DataFrame({
        "Instituição": ["Banco A", "Banco A", "Banco A", "Banco B - Nome antigo", "BANCO B"],
        "Período": ["1/2025", "1/2026", "1/2026", "1/2025", "1/2026"],
        "CodInst": ["C1", "C1", "C1", "C2", "C2"],
        "Ativo Total": [100., 110., 999., 50., 60.],
        "Patrimônio Líquido": [10., 11., 99., 5., 6.],
        LUCRO: [1., 2., 99., 3., None],
    })


def _montar(df):
    return app1._montar_tabela_peers(df, BANCOS, PERIODOS, extra_values_precomputed={
        "Índice de Capital Principal (CET1)": {}, "Índice de Basileia Total (%)": {},
    }, allow_capital_fallback=False)


def test_indice_montado_uma_vez_com_o_mesmo_resultado(monkeypatch):
    esperado = _montar_sem_reaproveitar(monkeypatch)
    chamadas = []
    original = app1._build_peers_lookup
    monkeypatch.setattr(app1, "_build_peers_lookup", lambda df: chamadas.append(1) or original(df))
    assert repr(_montar(_quadro())) == repr(esperado)
    assert len(chamadas) == 1


def _montar_sem_reaproveitar(monkeypatch):
    with monkeypatch.context() as contexto:
        contexto.setattr(app1, "_ajustar_lucro_acumulado_peers",
                         lambda df, banco, periodo, coluna, _indice: app1._obter_valor_peers(df, banco, periodo, coluna))
        return _montar(_quadro())


def test_nova_montagem_enxerga_quadro_alterado():
    df = _quadro()
    chave = ("Lucro Líquido Acumulado", "Banco A", "1/2026")
    assert _montar(df)[0][chave] == 2.
    df.loc[1, LUCRO] = 7.
    assert _montar(df)[0][chave] == 7.


def test_nome_diferente_continua_achado_pelo_codigo():
    df = _quadro()
    indice = app1._build_peers_lookup(df)
    for banco in ("Banco B", "BANCO B", "Banco B - Nome antigo", "Inexistente"):
        for periodo in (*PERIODOS, "4/2099"):
            com = app1._obter_valor_peers(df, banco, periodo, "Ativo Total", indice)
            assert com == app1._obter_valor_peers(df, banco, periodo, "Ativo Total")
    assert app1._obter_valor_peers(df, "BANCO B", "1/2025", "Ativo Total", indice) == 50.
