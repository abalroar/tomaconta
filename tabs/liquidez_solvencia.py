"""Posição, histórico e exportação dos indicadores de estabilidade financeira."""
from io import BytesIO

import pandas as pd
import streamlit as st

from utils.sgs_credit_analytics import formatar_competencia, line_figure
from utils.sgs_credit_registry import SGS_SERIES


PERIMETROS = {
    "il_bancario": "Sistema bancário",
    "lcr_s1": "Segmento S1",
    "nsfr_s1": "Segmento S1",
    "basileia_sfn": "SFN",
}


def dados_da_consulta(janela):
    historia = janela.attrs.get("full_history", janela)
    posicao, observacoes = [], []
    for alias, perimetro in PERIMETROS.items():
        spec = SGS_SERIES[alias]
        trimestral = spec.frequency == "quarterly"
        passo = 3 if trimestral else 1
        unidade = "x" if spec.unit == "multiple" else "%"
        base = {"Indicador": spec.label, "Perímetro": perimetro, "Unidade": unidade,
                "Frequência": "Trimestral" if trimestral else "Mensal", "SGS": spec.code}
        serie = janela.get(alias, pd.Series(dtype=float)).dropna()
        anterior = historia.get(alias, pd.Series(dtype=float))
        ultima = {"Competência": "N/D", "Valor": None, "Variação": None}
        for mes, valor in serie.items():
            referencia = f"{mes.quarter}T{mes:%y}" if trimestral else formatar_competencia(mes)
            anterior_mes = mes - pd.DateOffset(months=passo)
            variacao = valor - anterior.get(anterior_mes, float("nan"))
            ultima = {"Competência": referencia, "Valor": float(valor), "Variação": variacao}
            observacoes.append({**base, **ultima, "Fim do período": mes + pd.offsets.MonthEnd(0)})
        posicao.append({**base, **ultima})
    return pd.DataFrame(posicao), pd.DataFrame(observacoes)


def excel(posicao, historico):
    buffer = BytesIO()
    fontes = pd.DataFrame([
        {"Indicador": SGS_SERIES[a].label, "SGS": SGS_SERIES[a].code,
         "Perímetro": p, "Definição": SGS_SERIES[a].note, "Metadados BCB": SGS_SERIES[a].metadata_url}
        for a, p in PERIMETROS.items()
    ])
    with pd.ExcelWriter(buffer, engine="xlsxwriter", datetime_format="dd/mm/yyyy") as writer:
        for aba, tabela in (("Posição", posicao), ("Histórico", historico), ("Fontes", fontes)):
            tabela = tabela.rename(columns={"Variação": "Variação vs. período anterior (x ou p.p.)"})
            tabela.to_excel(writer, sheet_name=aba, index=False)
            folha = writer.sheets[aba]
            folha.freeze_panes(1, 1)
            folha.autofilter(0, 0, len(tabela), len(tabela.columns)-1)
            for coluna, chave in enumerate(tabela.columns):
                largura = max(len(chave), tabela[chave].astype(str).str.len().max())
                folha.set_column(coluna, coluna, min(90, largura + 3))
    return buffer.getvalue()


def render(janela, *, silencioso, cards_em_grade):
    posicao, historico = dados_da_consulta(janela)
    if historico.empty:
        if not silencioso:
            st.info("O BCB não tem observações desses indicadores no período selecionado.")
        return
    if not silencioso:
        st.markdown("#### Posição no período")
        tabela = posicao[["Indicador", "Perímetro", "Competência", "Valor", "Variação"]].copy()
        for i, row in posicao.iterrows():
            unidade = row["Unidade"]
            casas = 1 if row["Indicador"] in {"LCR", "NSFR"} else 2
            valor, delta = row["Valor"], row["Variação"]
            tabela.loc[i, "Leitura"] = (
                f"{valor:.{casas}f}{unidade}".replace(".", ",") if pd.notna(valor) else "N/D"
            )
            tabela.loc[i, "Δ anterior"] = (
                f"{delta:+.{casas}f} {'x' if unidade == 'x' else 'p.p.'}".replace(".", ",", 1)
                if pd.notna(delta) else "N/D"
            )
        st.dataframe(tabela.drop(columns=["Valor", "Variação"]), hide_index=True, width="stretch")
        st.caption("Variação contra o trimestre anterior na liquidez e contra o mês anterior em Basileia.")
        st.download_button("Baixar posição e histórico em Excel", excel(posicao, historico),
                           file_name="liquidez_solvencia_bcb.xlsx", key="liquidez_excel",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           on_click="ignore")
    cards = []
    for alias, perimetro in PERIMETROS.items():
        if alias not in janela or janela[alias].dropna().empty:
            continue
        spec = SGS_SERIES[alias]
        trimestral = spec.frequency == "quarterly"
        dados = janela.loc[janela.index.month.isin((3, 6, 9, 12))] if trimestral else janela
        unidade = "x" if spec.unit == "multiple" else "%"
        figura = line_figure(dados, [alias], title=f"{spec.label} · {perimetro}", y_title=unidade,
                             decimals=2 if alias in ("il_bancario", "basileia_sfn") else 1,
                             suffix=unidade, compacto=True)
        figura.update_traces(mode="lines+markers", marker_size=5)
        if trimestral:
            figura.update_layout(meta={**figura.layout.meta, "formato_data": "trimestral"})
        cards.append((figura, f"sgs_liquidez_{alias}"))
    cards_em_grade(cards)
