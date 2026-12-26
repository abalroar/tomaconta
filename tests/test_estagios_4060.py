import pandas as pd
import pytest

from utils import estagios_4060 as E


def _linha(conglomerado, mes, **contas):
    base = {"conglomerado": conglomerado, "mes": mes, "e1": 0.0, "e2": 0.0, "e3": 0.0,
            "simpl_nao_problematicos": 0.0, "simpl_problematicos": 0.0}
    base.update(contas)
    base["total"] = sum(base[c] for c in ("e1", "e2", "e3", "simpl_nao_problematicos", "simpl_problematicos"))
    return base


def test_metodologia_e_indice_consistente():
    quadro = E.derivar(pd.DataFrame([
        _linha("A", "202609", e1=90, e2=6, e3=4),
        _linha("B", "202609", simpl_nao_problematicos=95, simpl_problematicos=5),
        _linha("C", "202609", e1=40, e2=5, e3=5, simpl_nao_problematicos=45, simpl_problematicos=5),
    ])).set_index("conglomerado")
    assert quadro.metodologia.to_dict() == {"A": "Completa", "B": "Simplificada", "C": "Mista"}
    # Problemáticos = E3 + problemáticos da simplificada, sobre o total em estágios.
    assert quadro.indice_problematicos.to_dict() == pytest.approx({"A": .04, "B": .05, "C": .10})
    # Estágio 2 só tem base na parcela completa.
    assert quadro.loc["A", "indice_e2"] == pytest.approx(.06)
    assert pd.isna(quadro.loc["B", "indice_e2"])
    assert quadro.loc["C", "indice_e2"] == pytest.approx(.10)


def test_posicao_traz_variacao_em_12_meses():
    quadro = E.derivar(pd.DataFrame([
        _linha("A", "202509", e1=97, e3=3), _linha("A", "202609", e1=95, e3=5), _linha("B", "202609", e1=10),
    ]))
    posicao = E.posicao(quadro, "202609")
    assert posicao.loc["A", "var_12m"] == pytest.approx(.02)
    assert pd.isna(posicao.loc["B", "var_12m"])
    assert list(posicao.index) == ["A", "B"]


def test_dados_publicados_fecham_e_cobrem_simplificada():
    quadro = E.carregar()
    soma = quadro[["e1", "e2", "e3", "simpl_nao_problematicos", "simpl_problematicos"]].sum(axis=1)
    assert (soma - quadro.total).abs().max() < 1.0
    ultimo = E.posicao(quadro, quadro.mes.max())
    resumo = E.resumo(ultimo)
    assert resumo["simplificada"] > 0 and resumo["mista"] > 0
    assert 0 < resumo["indice"] < .2
    # Conferência com a CR1 do Pilar 3 em jun/26: Estágio 3 do 4060 bate com a tabela registrada.
    jun = quadro[quadro.mes == "202606"].set_index("conglomerado")
    assert jun.loc["BB - PRUDENCIAL", "e3"] / 1e6 == pytest.approx(117_264, rel=.001)


def test_tela_formata_sem_erro():
    from tabs import estagios_4060 as T
    quadro = E.carregar()
    mes = quadro.mes.max()
    posicao = E.posicao(quadro, mes)
    assert "conglomerados prudenciais" in T._frase(posicao, mes)
    assert T._tabela(posicao, mes).count("<tr>") == T.LINHAS_RANKING + 1
    serie = quadro[quadro.conglomerado == "ITAU - PRUDENCIAL"].sort_values("mes")
    historico = T._historico(serie.tail(12))
    assert list(historico.columns)[-1] == T.rotulo_mes(mes)
    assert "Simplificada: problemáticos" not in historico.index
    assert T._planilha(quadro, mes)[:2] == b"PK"


def test_eixo_responsivo_conserva_trimestres_e_serie_mensal():
    from tabs import estagios_4060 as T
    from utils.tc_design import css_datas_grafico

    meses = pd.date_range("2025-01", periods=12, freq="MS").strftime("%Y%m")
    serie = pd.DataFrame({"mes": meses, "indice_problematicos": .04})
    fig = T._grafico(serie, pd.Series(.03, index=meses), "Banco")
    original = fig.to_json()
    css = css_datas_grafico(fig, "est_grafico")
    assert ".st-key-est_grafico" in css and "@container" in css
    assert ":nth-child(2)" in css and ":nth-child(4)" not in css
    assert len(fig.layout.xaxis.tickvals) == 4 and len(fig.data[0].x) == 12
    assert fig.to_json() == original


def test_variacao_em_pp_nao_mostra_menos_zero():
    from tabs import estagios_4060 as T
    assert T._pp(-0.00001) == "0,0"
    assert T._pp(0.0123) == "+1,2"
    assert T._pp(-0.0123) == "-1,2"


def test_documento_unico_por_competencia_preserva_ausencia_e_fechamento(tmp_path):
    arquivo = tmp_path / "balanco.parquet"
    contas = list(E.CONTAS)
    linhas = [("A", "4060", 0, 100), ("A", "4060", 1, 90), ("A", "4066", 3, 10),
              ("B", "4060", 0, 100), ("B", "4060", 1, 100), ("B", "4060", 3, 0),
              ("C", "4066", 0, 100), ("C", "4066", 4, 95), ("C", "4066", 5, 5)]
    pd.DataFrame([dict(DATA_BASE="202506", NOME_CONGL=nome, COD_CONGL=nome, DOCUMENTO=doc,
                       CONTA=contas[i], SALDO=valor) for nome, doc, i, valor in linhas]).to_parquet(arquivo)
    q = E.carregar(arquivo).set_index("conglomerado")
    assert pd.isna(q.loc["A", "e3"])
    assert pd.isna(q.loc["A", "indice_problematicos"])
    assert q.loc["B", "e3"] == q.loc["B", "indice_problematicos"] == 0
    assert pd.isna(q.loc["B", "e2"])
    assert q.loc["C", "documento"] == "4066"
    assert q.loc["C", "indice_problematicos"] == pytest.approx(.05)
    assert pd.isna(E.resumo(q)["indice"])


def test_excel_reflete_a_instituicao_a_janela_e_as_unidades():
    import openpyxl
    from io import BytesIO
    from tabs import estagios_4060 as T

    quadro = E.carregar()
    for mes in ["202506", "202606"]:
        banco = "ITAU - PRUDENCIAL"
        posicao = E.posicao(quadro, mes)
        serie = quadro[(quadro.codigo == posicao.loc[banco, "codigo"]) & (quadro.mes <= mes)].sort_values("mes")
        planilha = openpyxl.load_workbook(BytesIO(T._planilha(quadro, mes, banco)))
        mensal = planilha["Série mensal"]
        linhas = list(mensal.values)
        assert {l[0] for l in linhas[1:]} == {banco}
        assert [l[1] for l in linhas[1:]] == serie.mes.tail(12).tolist()
        assert mensal.cell(2, linhas[0].index("% problemáticos") + 1).number_format == "0.0%"
        ranking = planilha[f"Posição {mes}"]
        assert ranking.max_row == T.LINHAS_RANKING + 1
        if mes == "202606":
            assert ranking.cell(2, ranking.max_column).value == pytest.approx(100 * posicao.var_12m.iloc[0])


def test_fechamento_em_centavos_aceita_um_e_rejeita_dois():
    # Travelex em ago/26. A representação binária de 1 centavo excede 0,01.
    linha = _linha("Travelex", "202608", e1=228_986_672.45, simpl_nao_problematicos=16_289_407.08,
                   simpl_problematicos=9_569_489.87)
    quadro = E.derivar(pd.DataFrame([{**linha, "total": total} for total in (254_845_569.41, 254_845_569.42)]))
    assert quadro.loc[0, "problematicos"] == 9_569_489.87
    assert pd.isna(quadro.loc[1, "problematicos"])
    assert E.carregar().indice_problematicos.notna().all()
