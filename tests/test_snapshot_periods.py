"""Seleção de períodos do Snapshot: sugestão automática, escolha livre e reflexo nos exports."""
import pytest

import app1
from utils.periodos import referencia
from utils.prudential_presentation import default_periods
from utils.snapshot_periods import (mesma_janela, nome_comparacao, periodos_cosif, registrar_escolha,
                                    resolver_periodos, rotulos_comparacao)

BASE = [f"{q}/{y}" for y in (2024, 2025, 2026) for q in (1, 2, 3, 4) if (y, q) <= (2026, 3)]
COSIF = [f"{y}{m}" for y in (2024, 2025, 2026) for m in ("03", "06", "09", "12") if f"{y}{m}" <= "202609"]


def cosif(periodos, trimestres=COSIF):
    from datetime import date
    return periodos_cosif(periodos, trimestres, referencia, lambda t: default_periods(t, date(2026, 12, 23)))


def test_sem_escolha_vale_o_ultimo_trimestre_contra_o_anterior_e_o_mesmo_do_ano_passado():
    p = resolver_periodos(BASE)
    assert (p.atual, p.ref1, p.ref2) == ("3/2026", "2/2026", "3/2025")
    assert not p.atual_escolhido and not p.comparacoes_escolhidas
    assert rotulos_comparacao(p, app1.periodo_para_exibicao) == ("QoQ", "YoY")
    assert rotulos_comparacao(p, app1.periodo_para_exibicao, acumulado=True) == ("QoQ YTD", "YoY YTD")


def test_mudar_o_periodo_atual_refaz_as_duas_sugestoes():
    escolha = registrar_escolha({"ref2": "1/2024"}, "atual", "1/2026", "3/2026")
    p = resolver_periodos(BASE, escolha)
    assert (p.atual, p.ref1, p.ref2) == ("1/2026", "4/2025", "1/2025")
    assert p.atual_escolhido and not p.comparacoes_escolhidas
    assert "2/2026" not in p.opcoes("ref1") and "1/2026" not in p.opcoes("ref1")
    assert p.opcoes("atual")[0] == "3/2026"


def test_voltar_a_sugestao_apaga_a_escolha():
    escolha = registrar_escolha({}, "ref2", "4/2024", "3/2025")
    assert escolha == {"ref2": "4/2024"}
    assert registrar_escolha(escolha, "ref2", "3/2025", "3/2025") == {}
    assert registrar_escolha({"atual": "1/2026"}, "atual", "3/2026", "3/2026") == {}


def test_instituicao_sem_o_periodo_escolhido_volta_a_sugestao_sem_perder_a_escolha():
    escolha = {"atual": "1/2026", "ref2": "4/2024"}
    curta = resolver_periodos(["2/2025", "3/2025"], escolha)
    assert (curta.atual, curta.ref1, curta.ref2) == ("3/2025", "2/2025", None)
    assert curta.opcoes("ref2") == [None, "2/2025"]
    assert resolver_periodos(BASE, escolha).ref2 == "4/2024"
    unica = resolver_periodos(["3/2026"])
    assert (unica.ref1, unica.ref2, unica.opcoes("ref1")) == (None, None, [None])


def test_comparacao_livre_traz_o_periodo_no_rotulo():
    p = resolver_periodos(BASE, {"ref1": "3/2025", "ref2": "4/2024"})
    assert rotulos_comparacao(p, app1.periodo_para_exibicao) == ("YoY", "vs Dez/24")
    assert nome_comparacao("1/2026", "4/2025") == "QoQ" and nome_comparacao("1/2026", None, "YoY") == "YoY"
    assert p.selecionados == ["4/2024", "3/2025", "3/2026"]
    assert mesma_janela("3/2026", "3/2024") and not mesma_janela("3/2026", "2/2026") and not mesma_janela("3/2026", None)


def test_periodos_cosif_seguem_a_tela():
    # Sem escolha, o COSIF pode estar à frente do IF.data.
    assert cosif(resolver_periodos(BASE[:-1])) == ["202512", "202603", "202606", "202609"]
    assert cosif(resolver_periodos(BASE, {"atual": "1/2026"})) == ["202506", "202509", "202512", "202603"]
    assert cosif(resolver_periodos(BASE, {"ref2": "4/2024"})) == ["202412", "202606", "202609"]
    assert cosif(resolver_periodos(BASE, {"ref2": "4/2024"}), ["202606", "202609"]) == ["202606", "202609"]
    assert cosif(resolver_periodos(BASE, {"atual": "1/2025"}), ["202606"]) == []


def _cfg(**extra):
    return {"label": "Ativo Total", "format_key": "Ativo Total", "higher_is_better": True, "favorable_direction": "up",
            "comparison_basis": "trimestral", "serie": {"3/2026": 100.0, "2/2026": 120.0, "4/2024": 80.0, "3/2024": 50.0}, **extra}


def test_cor_do_historico_usa_o_trimestre_anterior_e_nao_a_comparacao_livre():
    p = resolver_periodos(BASE, {"ref1": "4/2024"})
    cfg = app1._snapshot_aplicar_periodos(_cfg(), p)
    assert cfg["history_tone"] == "attention"
    html = app1._render_snap_card(cfg, p.atual, p.ref1, p.ref2, sparkline_values=[120.0, 100.0])
    assert "vs Dez/24" in html and "#B32624" in html


@pytest.mark.parametrize("escolha,textos,ausentes", [
    ({}, ["YoY YTD"], ["QoQ"]),
    ({"ref1": "3/2025", "ref2": "3/2024"}, ["YoY YTD", "vs Set/24 YTD"], ["Janelas"]),
    ({"ref2": "4/2024"}, ["vs Dez/24 YTD", "Janelas YTD diferentes"], ["QoQ"]),
])
def test_acumulado_no_ano_so_compara_os_mesmos_meses(escolha, textos, ausentes):
    p = resolver_periodos(BASE, escolha)
    cfg = app1._snapshot_aplicar_periodos(_cfg(label="Lucro Líquido Acum. YTD", comparison="yoy", comparison_basis="ytd"), p)
    html = app1._render_snap_card(cfg, p.atual, p.ref1, p.ref2)
    assert all(t in html for t in textos) and not any(t in html for t in ausentes)
    assert cfg["history_tone"] == "neutral"
