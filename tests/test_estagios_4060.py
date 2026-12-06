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


def test_variacao_em_pp_nao_mostra_menos_zero():
    from tabs import estagios_4060 as T
    assert T._pp(-0.00001) == "0,0"
    assert T._pp(0.0123) == "+1,2"
    assert T._pp(-0.0123) == "-1,2"
