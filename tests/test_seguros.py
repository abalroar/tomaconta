"""Seguros (Susep): números do setorial, conferência da carga, arquivos exportados e tela."""
from io import BytesIO
import json
import re
from zipfile import ZipFile

import openpyxl
import pandas as pd
import pytest
from pptx import Presentation

from scripts import build_susep as B
from utils import seguros_pptx
from utils import seguros_setorial as Q
from utils import susep_seguros as S

ICATU = "05142"


@pytest.fixture(scope="module")
def dados():
    return S.carregar()


def perto(valor, folga=.02):
    """A Susep revisa meses antigos; a carga aceita até 2% em ano encerrado, e o teste também."""
    return pytest.approx(valor, rel=folga)


# ---------------------------------------------------------------- números do setorial


def test_premios_e_receitas_batem_com_os_slides(dados):
    anos = [S.ano(a) for a in range(2016, 2025)]
    premios = S.premios_por_ramo(dados, anos).sum() / 1e9
    assert premios.tolist() == perto([97.3, 103.7, 110.4, 118.4, 124.0, 141.9, 172.1, 188.4, 207.6])
    receitas = S.receitas_totais(dados, [S.ano(2016), S.ano(2024)]).sum() / 1e9
    assert receitas.tolist() == perto([236.3, 436.0])
    assert S.premios_por_ramo(dados, [S.Periodo("6M25", 202501, 202506)]).sum().item() / 1e9 == perto(107.4)


def test_indices_das_seguradoras_e_roe_com_pl_medio(dados):
    b = S.balanco_mercado(dados, [S.ano(a) for a in range(2017, 2025)])
    assert (b.combinado * 100).tolist() == pytest.approx([94.9, 92.9, 92.8, 94.0, 98.0, 94.2, 89.6, 89.0], abs=1)
    assert (b.roe * 100).tolist() == pytest.approx([20.5, 22.6, 26.0, 17.9, 11.7, 21.9, 30.9, 27.4], abs=1)


def test_ficha_da_icatu_bate_com_os_slides(dados):
    anos = dados["fim"] // 100 - 2022
    f = S.ficha(dados, ICATU, anos=max(anos, 4))
    i = f.indicadores
    coluna = next(c for c, p in zip(i.columns, f.periodos) if p.fim == 202412)
    assert i.loc["premios_ganhos", coluna] / 1e6 == perto(3775)
    assert i.loc["lucro_liquido", coluna] / 1e6 == perto(439)
    assert i.loc["pla_cmr", coluna] == pytest.approx(1.21, abs=.02)


def test_roe_usa_pl_medio_e_so_ele_e_anualizado():
    assert S.roe(10.0, 90.0, 110.0, 12) == pytest.approx(.10)
    assert S.roe(10.0, 90.0, 110.0, 6) == pytest.approx(.20)
    assert "média" in S.NOTA_ROE and S.NOTA_ROE.startswith("*")


# ---------------------------------------------------------------- regras de cálculo


def test_acumulado_compara_com_o_mesmo_periodo_e_ano_fechado_nao_vira_parcial():
    p = S.acumulado(202610)
    assert (p.rotulo, p.ini, p.fim, p.fechado) == ("10M26", 202601, 202610, False)
    assert (p.ano_antes.rotulo, p.ano_antes.ini, p.ano_antes.fim) == ("10M25", 202501, 202510)
    assert S.periodos_anuais(202612)[-1].fechado and S.periodos_anuais(202610)[-1].rotulo == "10M26"
    assert [t.fim for t in S.trimestres(202610, 2)] == [202606, 202609]


@pytest.mark.parametrize("fim, ultimo, nome", [
    (202609, 202609, "3T26"), (202610, 202609, "3T26"), (202611, 202609, "3T26"), (202612, 202612, "4T26"),
    (202701, 202612, "4T26"), (202702, 202612, "4T26"), (202703, 202703, "1T27"), (202704, 202703, "1T27")])
def test_trimestre_so_conta_quando_fecha(fim, ultimo, nome):
    t = S.trimestres(fim, 1)[0]
    assert (t.ini, t.fim, S.nome_trimestre(t)) == (S.soma_meses(ultimo, -2), ultimo, nome)


@pytest.mark.parametrize("fim", [202501, 202502, 202511, 202512])
def test_setorial_sai_com_a_base_terminando_em_qualquer_mes(dados, fim):
    recorte = {k: v[v.damesano <= fim] if isinstance(v, pd.DataFrame) and "damesano" in v else v for k, v in dados.items()}
    recorte = {**recorte, "fim": fim, "meta": {**dados["meta"], "competencia_final": fim}}
    resumo = Q.tabela_resumo_trimestral(recorte)
    assert S.nome_trimestre(S.trimestres(fim, 1)[0]) in resumo.titulo
    destaques = " ".join(i.texto for q in (Q.destaques_setor(recorte), Q.destaques_ramos(recorte)) for i in q.itens)
    assert not re.search(r"\bno 20\d\d|\bnan\b|N/D", destaques)
    assert len(Presentation(BytesIO(seguros_pptx.gerar(recorte))).slides) >= 15
    assert openpyxl.load_workbook(BytesIO(Q.planilha(Q.conteudo(recorte), Q.fonte(recorte)))).sheetnames


def test_participacoes_fecham_em_100_e_no_total_do_mercado(dados):
    p = Q.periodos_participacao(dados)[0]
    tabela = Q.tabela_participacao(dados, p)
    total = next(l for l in tabela.linhas if l.estilo == "total")
    linhas = [l for l in tabela.linhas if l.estilo != "total"]
    for j, coluna in enumerate(tabela.colunas):
        if coluna.fmt == "0%":
            assert sum(l.valores[j] for l in linhas) == pytest.approx(1)
    assert total.valores[2] == pytest.approx(S.premios_por_ramo(dados, [p]).sum().item() / 1e9)


def test_ausencia_continua_ausente_e_zero_continua_zero():
    assert Q.texto(None, "1") == "N/D" and Q.texto(float("nan"), "0%") == "N/D"
    assert Q.texto(0.0, "1") == "0,0" and Q.texto(1234.5, "0") in ("1.234", "1.235")
    assert Q.texto(-.0123, "pp").endswith("p.p.")
    assert pd.isna(S.variacao(10.0, 0.0))


def test_nomes_legiveis():
    assert S.nome_companhia("BRASILPREV SEGUROS E PREVIDÊNCIA S/A(dados a partir de Junho/2002)") == "Brasilprev Seguros e Previdência"
    assert S.nome_companhia("BTG PACTUAL VIDA E PREVIDÊNCIA S.A.") == "BTG Pactual Vida e Previdência"
    assert S.nome_grupo("BBMAPFRE") == "BB Mapfre" and S.nome_grupo("ALLIANZ SEGUROS S.A.") == "Allianz"


def test_destaques_saem_dos_mesmos_numeros_das_tabelas(dados):
    setor = " ".join(i.texto for i in Q.destaques_setor(dados).itens)
    anual = S.acumulado(dados["fim"])
    receita = S.receitas_totais(dados, [anual]).sum().item() / 1e9
    assert f"R$ {Q.texto(receita, '0')} bi" in setor and anual.rotulo in setor
    assert not re.search(r"\bnan\b|N/D", setor)
    ramos = " ".join(i.texto for i in Q.destaques_ramos(dados).itens)
    assert not re.search(r"\bnan\b", ramos) and "Auto" in ramos


def test_concentracao_e_a_soma_das_participacoes(dados):
    p = S.acumulado(dados["fim"])
    q, ranking = S.concentracao(dados, [p]), S.participacao(dados, p, 10)
    assert q["Total"].top5.item() == pytest.approx(ranking.share.iloc[:5].sum())
    assert q["Total"].top10.item() == pytest.approx(ranking.share.iloc[:10].sum())
    for t in q.values():
        assert 0 < t.top5.item() <= t.top10.item() <= 1.0001 and 0 < t.hhi.item() <= 10_000


def test_modelos_somam_o_mercado_e_seguem_o_corte(dados):
    p = S.acumulado(dados["fim"])
    q = S.modelos_negocio(dados, p)
    assert set(q.modelo) <= set(S.MODELOS)
    assert ((q.peso > S.CORTE_MODELO) == (q.modelo != "Diversificado")).all()
    ramos = S.indices_por_ramo(dados, [p])["Total"].iloc[0]
    total = Q.tabela_modelos(dados).linhas[-1].valores
    assert total[2] == pytest.approx(ramos.pe / 1e9, rel=1e-3)
    assert total[6:] == pytest.approx([ramos[c] for c in ("sinistralidade", "comissionamento", "resseguro", "margem")], abs=1e-3)


def test_retrocessao_fecha_com_quem_recebeu(dados):
    periodos = [S.ano(2024), S.ano(2025)]
    q = S.retrocessao(dados, periodos)
    recebida = S.cessoes(dados, periodos, 10, "Retrocessao").loc["Total"]
    for p in periodos:
        r = q.loc[p.rotulo]
        assert r.retrocessao == pytest.approx(recebida[p.rotulo])
        assert r[list(S.TIPOS_RETROCESSAO.values())].sum() == pytest.approx(r.retrocessao)
        assert 0 < r.indice < 1
    # Antes de 2015 a Susep não publica cessões: ausência, não zero.
    assert pd.isna(S.retrocessao(dados, [S.ano(2014)]).retrocessao.item())


def test_destaques_explicam_as_duas_sinistralidades(dados):
    p = S.acumulado(dados["fim"])
    ramos = S.indices_por_ramo(dados, [p])["Total"].sinistralidade.item()
    dre = S.balanco_mercado(dados, [p]).sinistralidade.item()
    textos = " ".join(i.texto for i in Q.destaques_setor(dados).itens)
    assert f"Pela soma dos ramos: {Q.texto(ramos, '1%')}" in textos and Q.texto(dre, "1%") in textos


# ---------------------------------------------------------------- carga da Susep


def _zip(**arquivos) -> ZipFile:
    z = ZipFile(BytesIO(), "w")
    for nome, texto in arquivos.items():
        z.writestr(f"{nome}.csv", texto.encode("cp1252"))
    return z


def test_margens_conflitantes_nao_duplicam_o_balanco():
    with _zip(SES_Balanco="coenti;damesano;cmpid;valor;quadro\n05991;201406;518;14894767;23\n",
              Ses_pl_margem="coenti;damesano;NovoPla;CMR\n05991;201406;0;50\n05991;201406;118224496;50\n") as z:
        mes = B.balanco(z)
    assert mes.lucro_liquido.tolist() == [14894767]
    assert pd.isna(mes.pla.item()) and mes.cmr.item() == 50


def test_formato_novo_da_susep_para_a_carga_com_mensagem_clara():
    with _zip(SES_Balanco="coenti;damesano;cmpid;quadro\n05991;201406;518;23\n") as z:
        with pytest.raises(B.ErroSusep, match="SES_Balanco.csv veio sem valor"):
            B.balanco(z)
    with _zip(Outro="a\n") as z, pytest.raises(B.ErroSusep, match="base atual foi mantida"):
        B.competencia_final(z)


@pytest.fixture(scope="module")
def base():
    return B.ler()


def _com(base, **trocas):
    return {**base, **trocas}


def test_conferencia_aceita_a_base_publicada(base):
    assert B.conferir(base, base)["revisoes"] == []


def test_conferencia_barra_mes_faltante_e_volta_no_tempo(base):
    cia = base["seguros_cia"]
    with pytest.raises(B.ErroSusep, match="201905"):
        B.conferir(_com(base, seguros_cia=cia[cia.damesano != 201905]), base)
    with pytest.raises(B.ErroSusep, match="voltou"):
        B.conferir(base, _com(base, competencia=base["competencia"] + 1))


def test_revisao_grande_de_ano_fechado_exige_aceite(base):
    cia = base["seguros_cia"].copy()
    linhas = (cia.damesano // 100 == 2020) & (cia.grupo_ramo != "VG")
    cia.loc[linhas, "premio_emitido"] *= 1.05
    with pytest.raises(B.ErroSusep, match="2020 mudou"):
        B.conferir(_com(base, seguros_cia=cia), base)
    assert [r["ano"] for r in B.conferir(_com(base, seguros_cia=cia), base, aceitar_revisao=True)["revisoes"]] == [2020]


def test_carga_repetida_nao_regrava(base, tmp_path, monkeypatch):
    novo = {k: v for k, v in base.items() if k != "meta"}
    monkeypatch.setattr(B, "montar", lambda z, avisar: novo)
    origem = tmp_path / "susep.zip"
    with ZipFile(origem, "w") as z:
        z.writestr("a.csv", "")
    pasta = tmp_path / "susep"
    calado = {"origem": origem, "pasta": pasta, "avisar": lambda *_: None}
    assert B.atualizar(**calado)["status"] == "atualizada"
    antes = (pasta / "meta.json").read_bytes()
    assert B.atualizar(**calado)["status"] == "igual"
    assert (pasta / "meta.json").read_bytes() == antes
    assert S.carregar(pasta)["fim"] == base["competencia"]


def test_verificar_compara_mes_e_arquivo(tmp_path, monkeypatch):
    class Remoto(BytesIO):
        versao = {"etag": "novo", "publicado": "Mon, 21 Dec 2026 03:41:13 GMT"}

    def remoto():
        saida = BytesIO()
        with ZipFile(saida, "w") as z:
            z.writestr("Ses_diversos.csv", "a;b\nx;202611\n")
        return Remoto(saida.getvalue())

    monkeypatch.setattr(B, "ZipRemoto", remoto)
    for mes, etag, novo, arquivo in ((202610, "velho", True, True), (202611, "velho", False, True), (202611, "novo", False, False)):
        (tmp_path / "meta.json").write_text(json.dumps({"competencia_final": mes, "etag": etag}))
        estado = B.verificar(tmp_path)
        assert (estado["mes_novo"], estado["arquivo_novo"]) == (novo, arquivo)


# ---------------------------------------------------------------- arquivos


def test_powerpoint_traz_graficos_nativos_com_os_numeros_da_tela(dados):
    deck = Presentation(BytesIO(seguros_pptx.gerar(dados)))
    slides = list(deck.slides)
    assert len(slides) == 22
    graficos = [f.chart for s in slides for f in s.shapes if f.has_chart]
    assert len(graficos) >= 40
    receitas = Q.grafico_receitas(dados)
    esperado = {s.nome: s.valores for s in receitas.series}
    nativo = next(g for g in graficos if "Capitalização" in [s.name for p in g.plots for s in p.series])
    for serie in (s for p in nativo.plots for s in p.series):
        assert list(serie.values) == pytest.approx(esperado[serie.name], nan_ok=True)
    assert not any(f.shape_type == 13 for s in slides for f in s.shapes)  # nenhuma imagem colada


def test_excel_tem_tudo_o_que_a_tela_mostra_sem_arredondar(dados):
    itens = Q.conteudo(dados)
    livro = openpyxl.load_workbook(BytesIO(Q.planilha(itens, Q.fonte(dados))))
    assert len(livro.sheetnames) == len(itens)
    aba, g = livro["receitas"], itens[0]
    for linha, serie in enumerate(g.series, 4):
        valores = [c.value for c in aba[linha][1:len(g.categorias) + 1]]
        assert valores == [pytest.approx(v) if v is not None else None for v in serie.valores]


def test_companhia_so_de_previdencia_tambem_tem_ficha(dados):
    ativas = S.companhias_ativas(dados)
    codigo = ativas[ativas.premios_ganhos.fillna(0) == 0].coenti.iloc[0]
    assert len(Presentation(BytesIO(seguros_pptx.gerar_companhia(dados, codigo))).slides) == 3


# ---------------------------------------------------------------- tela


# Cada visão abre numa sessão nova: o simulador do Streamlit não refaz a tela depois de um segmented_control.
@pytest.mark.parametrize("estado", [
    {"seg_aba": "Destaques"}, {"seg_aba": "Mercado"}, {"seg_aba": "Participação"}, {"seg_aba": "Resseguradoras"},
    *({"seg_aba": "Participação", "seg_recorte": r} for r in ("Variação em um ano", "Composição da carteira", "Previdência",
                                                                     "Concentração", "Modelos de negócio")),
    *({"seg_aba": "Ramos", "seg_modo_ramos": m} for m in ("Anual", "Trimestral", "Resumo do trimestre")),
    *({"seg_aba": "Companhia", "seg_companhia": ICATU, "seg_quadro": q}
      for q in ("Desempenho", "Balanço", "Demonstração de resultado"))], ids=lambda e: " · ".join(e.values()))
def test_visao_abre(estado):
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_string("from tabs.seguros import render\nrender()", default_timeout=60)
    for chave, valor in estado.items():
        app.session_state[chave] = valor
    app.run()
    assert not app.exception


def test_tabela_da_tela_escapa_texto_e_mantem_o_total():
    from tabs.seguros import html_tabela

    t = Q.Tabela("t", "Título", [Q.Coluna("Nome", esquerda=True), Q.Coluna("Valor", "1")],
                 [Q.Linha(["<b>x</b>", None]), Q.Linha(["Total", -1.0], "total")])
    html = html_tabela(t)
    assert "&lt;b&gt;x" in html and "<b>x</b>" not in html and "seg-total" in html and "-1,0" in html
