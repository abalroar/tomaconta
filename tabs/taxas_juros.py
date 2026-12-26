"""Tela Taxas de Juros por Produto.

Código da tela movido do app1.py sem mudança de lógica. `render` recebe os
globais do app1 (`globals()`); os nomes que a tela usa de lá vêm listados no início.
"""
from datetime import datetime
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from typing import Dict
from typing import List
from typing import Optional
import html as _html_mod
import math
import pandas as pd
import plotly.express as px
import re
import streamlit as st

from utils.consulta_externa import PRAZO_TELA, consultar
from utils.tc_design import css_datas_grafico


def render(api):
    RATE_HELP = api["RATE_HELP"]
    TaxasJurosHistoricoCache = api["TaxasJurosHistoricoCache"]
    build_taxas_juros_display_frame = api["build_taxas_juros_display_frame"]
    eixo_datas_semestral = api["eixo_datas_semestral"]
    fetch_taxas_juros_scoped = api["fetch_taxas_juros_scoped"]
    formatar_nome_modalidade = api["formatar_nome_modalidade"]
    get_cache_manager = api["get_cache_manager"]
    get_taxas_juros_historico_anchor_date = api["get_taxas_juros_historico_anchor_date"]
    load_taxas_juros_historico_dimension = api["load_taxas_juros_historico_dimension"]
    load_taxas_juros_historico_monthly_slice = api["load_taxas_juros_historico_monthly_slice"]
    load_taxas_juros_historico_recent_daily_display = api["load_taxas_juros_historico_recent_daily_display"]
    normalizar_nome_instituicao = api["normalizar_nome_instituicao"]
    ordenar_bancos_com_alias = api["ordenar_bancos_com_alias"]
    reduce_taxas_juros_to_monthly_snapshot = api["reduce_taxas_juros_to_monthly_snapshot"]
    render_module_help = api["render_module_help"]
    revision_cache_data = api["revision_cache_data"]
    taxas_juros_historico_module = api["taxas_juros_historico_module"]

    import textwrap as _taxas_textwrap
    from utils.taxas_juros_periodos import selecionar_periodo_taxas
    from utils.taxas_juros_presentation import (
        assinatura_figuras_taxas,
        figura_taxas_para_exportar,
        formatar_planilhas_taxas,
    )
    # =========================================================================
    # ABA TAXAS DE JUROS (BETA LEVE)
    # Estratégia: consultas progressivas com filtro no servidor do BCB.
    # Evita baixar o universo inteiro antes da escolha de segmento/produto.
    # =========================================================================
    SEGMENTOS_TAXAS_BETA = ["PESSOA FÍSICA", "PESSOA JURÍDICA"]
    TIPOS_TAXA_BETA = ["Taxa Mensal (%)", "Taxa Anual (%)"]
    VISUALIZACOES_TAXAS_BETA = ["Linha comparativa", "Painéis por banco", "Ranking atual"]
    # Equivalente hexadecimal da paleta qualitativa Safe do Plotly.
    # O formato hex também é aceito pelo color picker do Streamlit.
    TAXAS_BETA_PALETTE = [
        "#88CCEE", "#CC6677", "#DDCC77", "#117733", "#332288", "#AA4499",
        "#44AA99", "#999933", "#882255", "#661100", "#888888", "#1F77B4",
    ]
    TAXAS_BETA_PLOTLY_CONFIG = {
        "displayModeBar": "hover",
        "displaylogo": False,
        "responsive": True,
    }

    st.markdown(
        """
        <style>
            /* Shell compacto somente nesta aba. A marca completa permanece na sidebar. */
            .header-logo { display: none !important; }
            .header-brand-copy { margin-top: 0 !important; }
            .header-brand-title {
                margin: 0 0 0.35rem !important;
                font-size: 1.65rem !important;
                font-weight: 600 !important;
                line-height: 1.1 !important;
            }
            .header-brand-subtitle,
            .header-brand-author { display: none !important; }

            .tj-page-header { margin: 0.15rem 0 0.95rem; }
            .tj-page-title {
                margin: 0 0 0.25rem !important;
                color: #1f2937 !important;
                font-size: 1.7rem !important;
                font-weight: 600 !important;
                line-height: 1.2 !important;
            }
            .tj-page-subtitle {
                margin: 0 !important;
                color: #526071 !important;
                font-size: 0.95rem !important;
                font-weight: 400 !important;
            }

            .st-key-tj_product_rates_filters {
                margin-bottom: 0.85rem;
                border-color: #e2e8f0 !important;
                border-radius: 12px !important;
                background: #f8fafc;
            }
            .st-key-tj_product_rates_filters [data-testid="stVerticalBlock"] {
                gap: 0.7rem !important;
            }
            .st-key-tj_product_rates_controls [data-testid="stVerticalBlock"] {
                gap: 0.7rem !important;
            }

            .tj-base-row {
                display: flex;
                align-items: center;
                flex-wrap: wrap;
                gap: 0.35rem 1.1rem;
                padding: 0.7rem 0;
                border-top: 1px solid #e2e8f0;
                border-bottom: 1px solid #e2e8f0;
                color: #526071;
                font-size: 0.84rem;
            }
            /* Botão de atualização discreto, na mesma escala da legenda "Dados até…". */
            .st-key-tj_atualizar_bc button {min-height: 0; padding: 0.1rem 0.25rem;}
            .st-key-tj_atualizar_bc button p {font-size: 13.12px !important; font-weight: 400 !important; color: #1f77b4;}
            .st-key-tj_atualizar_bc button [data-testid="stIconMaterial"] {font-size: 1rem; color: #1f77b4;}

            .tj-base-row,
            .tj-base-row span,
            .tj-base-row strong { font-weight: 400 !important; }
            .tj-base-row strong {
                color: #253142;
                font-weight: 600 !important;
            }

            .tj-kpi-strip {
                display: grid;
                grid-template-columns: repeat(2, minmax(0, 1fr));
                margin: 0.8rem 0 1rem;
                border-top: 1px solid #dbe3ec;
                border-bottom: 1px solid #dbe3ec;
            }
            .tj-kpi-cell { padding: 0.8rem 0.9rem 0.85rem; }
            .tj-kpi-cell + .tj-kpi-cell { border-left: 1px solid #dbe3ec; }
            .tj-kpi-label {
                margin-bottom: 0.15rem;
                color: #64748b !important;
                font-size: 0.76rem !important;
                font-weight: 500 !important;
            }
            .tj-kpi-value {
                color: #1f2937 !important;
                font-size: 1.7rem !important;
                font-variant-numeric: tabular-nums;
                font-weight: 600 !important;
                line-height: 1.1 !important;
            }
            .tj-kpi-value--low { color: #147d64 !important; }
            .tj-kpi-value--high { color: #a63d40 !important; }
            .tj-kpi-bank {
                margin-top: 0.28rem;
                overflow: hidden;
                color: #334155 !important;
                font-size: 0.86rem !important;
                font-weight: 500 !important;
                line-height: 1.25 !important;
                text-overflow: ellipsis;
                white-space: nowrap;
            }

            .tj-chart-header { margin: 1rem 0 0.25rem; }
            .tj-chart-title {
                margin: 0 !important;
                color: #1f2937 !important;
                font-size: 1.08rem !important;
                font-weight: 600 !important;
                line-height: 1.3 !important;
            }
            .tj-chart-meta {
                margin: 0.18rem 0 0 !important;
                color: #64748b !important;
                font-size: 0.82rem !important;
                font-weight: 400 !important;
            }

            @media (max-width: 767px) {
                .tj-page-title { font-size: 1.45rem !important; }
                .tj-base-row { align-items: flex-start; flex-direction: column; }
                .tj-kpi-strip { grid-template-columns: 1fr; }
                .tj-kpi-cell + .tj-kpi-cell {
                    border-top: 1px solid #dbe3ec;
                    border-left: 0;
                }
                .tj-kpi-bank { white-space: normal; }
            }
        </style>
        """,
        unsafe_allow_html=True,
    )

    def _formatar_modalidade_beta(nome: str) -> str:
        if not nome:
            return nome
        return formatar_nome_modalidade(nome)

    def _normalizar_escolha_taxas_beta(key: str, options: List[str]) -> None:
        if st.session_state.get(key) not in options:
            st.session_state[key] = options[0]

    def _formatar_data_taxas_beta(valor) -> str:
        data = pd.to_datetime(valor, errors="coerce")
        return data.strftime("%d/%m/%Y") if pd.notna(data) else "-"


    def _color_map_taxas_beta(
        bancos: List[str],
        *,
        custom_colors: Optional[Dict[str, str]] = None,
    ) -> Dict[str, str]:
        color_map: Dict[str, str] = {}
        custom_colors = custom_colors or {}
        for idx, banco in enumerate(bancos):
            banco_norm = normalizar_nome_instituicao(banco)
            color_map[banco] = custom_colors.get(banco_norm) or TAXAS_BETA_PALETTE[idx % len(TAXAS_BETA_PALETTE)]
        return color_map

    def _configurar_cores_taxas_beta(bancos: List[str]) -> Dict[str, str]:
        taxas_beta_color_state_key = "taxas_beta_color_map_v1"
        if taxas_beta_color_state_key not in st.session_state:
            st.session_state[taxas_beta_color_state_key] = {}
        taxas_beta_color_map = st.session_state[taxas_beta_color_state_key]

        with st.container(key="tj_product_rates_colors", gap="small"):
            colunas_por_linha_beta = 4
            bancos_beta_enumerados = list(enumerate(bancos))
            for inicio_linha in range(0, len(bancos_beta_enumerados), colunas_por_linha_beta):
                bancos_linha = bancos_beta_enumerados[inicio_linha:inicio_linha + colunas_por_linha_beta]
                cols_cores_beta = st.columns(colunas_por_linha_beta)
                for col_cor_beta, (idx_cor_beta, banco_beta) in zip(cols_cores_beta, bancos_linha):
                    with col_cor_beta:
                        banco_norm = normalizar_nome_instituicao(banco_beta)
                        cor_inicial = (
                            taxas_beta_color_map.get(banco_norm)
                            or TAXAS_BETA_PALETTE[idx_cor_beta % len(TAXAS_BETA_PALETTE)]
                        )
                        taxas_beta_color_map[banco_norm] = st.color_picker(
                            banco_beta,
                            value=cor_inicial,
                            key=f"taxas_beta_color_picker_{banco_norm}",
                        )

        return taxas_beta_color_map

    def _render_taxas_beta_kpi_strip(
        *,
        menor_banco: str,
        menor_valor: str,
        maior_banco: str,
        maior_valor: str,
    ) -> None:
        st.markdown(
            f"""
            <div class="tj-kpi-strip">
                <div class="tj-kpi-cell">
                    <div class="tj-kpi-label">Menor taxa entre as selecionadas</div>
                    <div class="tj-kpi-value tj-kpi-value--low">{_html_mod.escape(menor_valor)}</div>
                    <div class="tj-kpi-bank" title="{_html_mod.escape(menor_banco)}">{_html_mod.escape(menor_banco)}</div>
                </div>
                <div class="tj-kpi-cell">
                    <div class="tj-kpi-label">Maior taxa entre as selecionadas</div>
                    <div class="tj-kpi-value tj-kpi-value--high">{_html_mod.escape(maior_valor)}</div>
                    <div class="tj-kpi-bank" title="{_html_mod.escape(maior_banco)}">{_html_mod.escape(maior_banco)}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    def _render_taxas_beta_chart_header(title: str, meta: str = "") -> None:
        meta_html = (
            f'<p class="tj-chart-meta">{_html_mod.escape(meta)}</p>'
            if meta
            else ""
        )
        st.markdown(
            f"""
            <div class="tj-chart-header">
                <h2 class="tj-chart-title">{_html_mod.escape(title)}</h2>
                {meta_html}
            </div>
            """,
            unsafe_allow_html=True,
        )

    def _estilizar_grafico_taxas_beta(
        fig,
        *,
        height: int,
        xaxis_title: str = "",
        yaxis_title: str = "",
        showlegend: bool = True,
        margin: Optional[dict] = None,
        grid_axis: str = "y",
    ):
        margin = dict(margin or {"b": 92, "r": 68, "t": 18, "l": 58})
        legend = {
            "orientation": "h",
            "yref": "container",
            "yanchor": "bottom",
            "y": 0,
            "xanchor": "left",
            "x": 0,
            "maxheight": 96,
            "font": {"size": 11, "family": "IBM Plex Sans, sans-serif"},
            "title": {"text": ""},
        }
        fig.update_layout(
            height=height,
            title_text="",
            xaxis_title=xaxis_title,
            yaxis_title=yaxis_title,
            showlegend=showlegend,
            legend=legend if showlegend else None,
            margin=margin,
            hovermode="x unified" if grid_axis == "y" else "closest",
            paper_bgcolor="#FFFFFF",
            plot_bgcolor="#FFFFFF",
            separators=",.",
            font={
                "family": "IBM Plex Sans, sans-serif",
                "size": 12,
                "color": "#334155",
            },
            hoverlabel={
                "bgcolor": "#f8fafc",
                "bordercolor": "#cbd5e1",
                "font": {
                    "family": "IBM Plex Sans, sans-serif",
                    "size": 12,
                    "color": "#1f2937",
                },
            },
        )
        fig.update_xaxes(
            showgrid=grid_axis == "x",
            gridcolor="#E8EBEE",
            gridwidth=0.6,
            showline=False,
            zeroline=False,
            tickfont={"size": 11, "color": "#64748b"},
            title_font={"size": 12, "color": "#475569"},
        )
        fig.update_yaxes(
            showgrid=grid_axis == "y",
            gridcolor="#E8EBEE",
            gridwidth=0.6,
            showline=False,
            zeroline=False,
            tickfont={"size": 11, "color": "#64748b"},
            title_font={"size": 12, "color": "#475569"},
        )
        if grid_axis == "y":
            fig.update_yaxes(ticksuffix="%", tickformat=".2f", automargin=True)
            fig.update_traces(
                hovertemplate="%{x|%d/%m/%Y}<br><b>%{y:.2f}%</b><extra>%{fullData.name}</extra>",
                selector={"type": "scatter"},
            )
        else:
            fig.update_xaxes(ticksuffix="%", tickformat=".2f", rangemode="tozero", automargin=True)
            fig.update_yaxes(automargin=True)
        fig.update_layout(uirevision=str((
            st.session_state.get("tj_beta_bancos_contexto"),
            st.session_state.get("tj_beta_tipo_taxa"),
            st.session_state.get("tj_beta_mensal_inicio"),
            st.session_state.get("tj_beta_mensal_fim"),
            st.session_state.get("tj_beta_diario_inicio"),
            st.session_state.get("tj_beta_diario_fim"),
        )))
        return fig

    def _sanitizar_nome_aba_excel_taxas_beta(nome: str, fallback: str = "dados") -> str:
        nome_limpo = re.sub(r"[\[\]:*?/\\]", "", str(nome or "").strip())
        nome_limpo = nome_limpo[:31].strip()
        return nome_limpo or fallback

    def _build_taxas_beta_ranking_excel(
        *,
        segmento: str,
        produto: str,
        data_referencia: pd.Timestamp,
        df_rank: pd.DataFrame,
    ) -> bytes:
        df_export = df_rank.copy()
        for col in ("Posição", "Taxa Mensal (%)", "Taxa Anual (%)"):
            if col in df_export.columns:
                df_export[col] = pd.to_numeric(df_export[col], errors="coerce")

        contexto = pd.DataFrame(
            {
                "Campo": ["Segmento", "Produto", "Data de referência", "Linhas exportadas"],
                "Valor": [
                    str(segmento),
                    str(_formatar_modalidade_beta(produto)),
                    pd.Timestamp(data_referencia).strftime("%d/%m/%Y") if pd.notna(data_referencia) else "",
                    int(len(df_export)),
                ],
            }
        )

        buffer = BytesIO()
        with pd.ExcelWriter(buffer, engine="xlsxwriter") as writer:
            contexto.to_excel(writer, sheet_name="contexto", index=False)
            df_export.to_excel(writer, sheet_name="ranking_atual", index=False)

            workbook = writer.book
            header_fmt = workbook.add_format({"bold": True, "bg_color": "#20252B", "font_color": "#FFFFFF", "text_wrap": True, "valign": "vcenter"})
            int_fmt = workbook.add_format({"num_format": "0"})
            num_fmt = workbook.add_format({"num_format": "0.00"})

            ws_contexto = writer.sheets["contexto"]
            ws_contexto.set_column(0, 0, 22)
            ws_contexto.set_column(1, 1, 34)

            ws_rank = writer.sheets["ranking_atual"]
            for col_idx, col_name in enumerate(df_export.columns):
                ws_rank.write(0, col_idx, col_name, header_fmt)
            ws_rank.freeze_panes(1, 0)
            ws_rank.autofilter(0, 0, len(df_export), max(len(df_export.columns) - 1, 0))
            if "Posição" in df_export.columns:
                pos_idx = df_export.columns.get_loc("Posição")
                ws_rank.set_column(pos_idx, pos_idx, 10, int_fmt)
            if "Instituição Financeira" in df_export.columns:
                inst_idx = df_export.columns.get_loc("Instituição Financeira")
                ws_rank.set_column(inst_idx, inst_idx, 34)
            for taxa_col in ("Taxa Mensal (%)", "Taxa Anual (%)"):
                if taxa_col in df_export.columns:
                    taxa_idx = df_export.columns.get_loc(taxa_col)
                    ws_rank.set_column(taxa_idx, taxa_idx, 16, num_fmt)

            formatar_planilhas_taxas(writer)

        buffer.seek(0)
        return buffer.getvalue()

    def _build_taxas_beta_daily_matrix(
        *,
        df_daily: pd.DataFrame,
        tipo_taxa: str,
        bancos_ordem: List[str],
    ) -> pd.DataFrame:
        if df_daily.empty or tipo_taxa not in df_daily.columns:
            return pd.DataFrame()

        df_export = df_daily[["Instituição Financeira", "Fim Período", tipo_taxa]].copy()
        df_export["Fim Período"] = pd.to_datetime(df_export["Fim Período"], errors="coerce")
        df_export[tipo_taxa] = pd.to_numeric(df_export[tipo_taxa], errors="coerce")
        df_export = df_export.dropna(subset=["Fim Período"])
        if df_export.empty:
            return pd.DataFrame()

        periodos = sorted(pd.to_datetime(df_export["Fim Período"].dropna().unique()).tolist())
        matriz = df_export.pivot_table(
            index="Instituição Financeira",
            columns="Fim Período",
            values=tipo_taxa,
            aggfunc="last",
            observed=False,
        )
        matriz = matriz.reindex(index=list(bancos_ordem))
        matriz = matriz.reindex(columns=periodos)
        matriz.columns = [pd.Timestamp(col).strftime("%d/%m/%Y") for col in matriz.columns]
        matriz.index.name = "Instituição Financeira"
        return matriz.reset_index()

    def _build_taxas_beta_monthly_matrix(
        *,
        df_mensal: pd.DataFrame,
        tipo_taxa: str,
        bancos_ordem: List[str],
    ) -> pd.DataFrame:
        if df_mensal.empty or tipo_taxa not in df_mensal.columns:
            return pd.DataFrame()

        df_export = df_mensal[["Instituição Financeira", "Fim Período", tipo_taxa]].copy()
        df_export["Fim Período"] = pd.to_datetime(df_export["Fim Período"], errors="coerce")
        df_export[tipo_taxa] = pd.to_numeric(df_export[tipo_taxa], errors="coerce")
        df_export = df_export.dropna(subset=["Fim Período"])
        if df_export.empty:
            return pd.DataFrame()

        df_export["AnoMes"] = df_export["Fim Período"].dt.to_period("M")
        idx = df_export.groupby(
            ["Instituição Financeira", "AnoMes"],
            observed=False,
        )["Fim Período"].idxmax()
        df_export = df_export.loc[idx].sort_values("Fim Período").copy()

        periodos = sorted(df_export["AnoMes"].dropna().unique().tolist())
        matriz = df_export.pivot_table(
            index="Instituição Financeira",
            columns="AnoMes",
            values=tipo_taxa,
            aggfunc="last",
            observed=False,
        )
        matriz = matriz.reindex(index=list(bancos_ordem))
        matriz = matriz.reindex(columns=periodos)
        matriz.columns = [periodo.strftime("%m/%Y") for periodo in matriz.columns]
        matriz.index.name = "Instituição Financeira"
        return matriz.reset_index()

    def _build_taxas_beta_daily_excel(
        *,
        segmento: str,
        produto: str,
        tipo_taxa: str,
        anchor_date: str,
        window_start: str,
        bancos_ordem: List[str],
        df_daily: pd.DataFrame,
    ) -> bytes:
        matriz = _build_taxas_beta_daily_matrix(
            df_daily=df_daily,
            tipo_taxa=tipo_taxa,
            bancos_ordem=bancos_ordem,
        )

        contexto = pd.DataFrame(
            {
                "Campo": [
                    "Segmento",
                    "Produto",
                    "Série exportada",
                    "Data âncora",
                    "Início da janela",
                    "Bancos selecionados",
                    "Períodos exportados",
                ],
                "Valor": [
                    str(segmento),
                    str(_formatar_modalidade_beta(produto)),
                    str(tipo_taxa),
                    str(anchor_date or ""),
                    str(window_start or ""),
                    int(len(bancos_ordem)),
                    int(max(len(matriz.columns) - 1, 0)),
                ],
            }
        )

        buffer = BytesIO()
        with pd.ExcelWriter(buffer, engine="xlsxwriter") as writer:
            contexto.to_excel(writer, sheet_name="contexto", index=False)
            sheet_name = _sanitizar_nome_aba_excel_taxas_beta(
                _formatar_modalidade_beta(produto),
                fallback="serie_diaria",
            )
            matriz.to_excel(writer, sheet_name=sheet_name, index=False)

            workbook = writer.book
            header_fmt = workbook.add_format({"bold": True, "bg_color": "#20252B", "font_color": "#FFFFFF", "text_wrap": True, "valign": "vcenter"})
            num_fmt = workbook.add_format({"num_format": "0.00"})

            ws_contexto = writer.sheets["contexto"]
            ws_contexto.set_column(0, 0, 22)
            ws_contexto.set_column(1, 1, 36)

            ws_daily = writer.sheets[sheet_name]
            for col_idx, col_name in enumerate(matriz.columns):
                ws_daily.write(0, col_idx, col_name, header_fmt)
            ws_daily.freeze_panes(1, 1)
            ws_daily.autofilter(0, 0, len(matriz), max(len(matriz.columns) - 1, 0))
            ws_daily.set_column(0, 0, 34)
            if len(matriz.columns) > 1:
                ws_daily.set_column(1, len(matriz.columns) - 1, 12, num_fmt)

            formatar_planilhas_taxas(writer)

        buffer.seek(0)
        return buffer.getvalue()

    def _build_taxas_beta_monthly_excel(
        *,
        segmento: str,
        produto: str,
        tipo_taxa: str,
        janela_meses: int,
        bancos_ordem: List[str],
        df_mensal: pd.DataFrame,
    ) -> bytes:
        matriz = _build_taxas_beta_monthly_matrix(
            df_mensal=df_mensal,
            tipo_taxa=tipo_taxa,
            bancos_ordem=bancos_ordem,
        )

        datas = (
            pd.to_datetime(df_mensal["Fim Período"], errors="coerce")
            if not df_mensal.empty and "Fim Período" in df_mensal.columns
            else pd.Series(dtype="datetime64[ns]")
        )
        data_inicial = datas.min()
        data_final = datas.max()
        contexto = pd.DataFrame(
            {
                "Campo": [
                    "Segmento",
                    "Produto",
                    "Série exportada",
                    "Janela mensal",
                    "Data inicial",
                    "Data final",
                    "Bancos selecionados",
                    "Períodos exportados",
                ],
                "Valor": [
                    str(segmento),
                    str(_formatar_modalidade_beta(produto)),
                    str(tipo_taxa),
                    f"{int(janela_meses)} mês(es)",
                    data_inicial.strftime("%d/%m/%Y") if pd.notna(data_inicial) else "",
                    data_final.strftime("%d/%m/%Y") if pd.notna(data_final) else "",
                    int(len(bancos_ordem)),
                    int(max(len(matriz.columns) - 1, 0)),
                ],
            }
        )

        buffer = BytesIO()
        with pd.ExcelWriter(buffer, engine="xlsxwriter") as writer:
            contexto.to_excel(writer, sheet_name="contexto", index=False)
            sheet_name = _sanitizar_nome_aba_excel_taxas_beta(
                _formatar_modalidade_beta(produto),
                fallback="visao_mensal",
            )
            matriz.to_excel(writer, sheet_name=sheet_name, index=False)

            workbook = writer.book
            header_fmt = workbook.add_format({"bold": True, "bg_color": "#20252B", "font_color": "#FFFFFF", "text_wrap": True, "valign": "vcenter"})
            num_fmt = workbook.add_format({"num_format": "0.00"})

            ws_contexto = writer.sheets["contexto"]
            ws_contexto.set_column(0, 0, 22)
            ws_contexto.set_column(1, 1, 36)

            ws_monthly = writer.sheets[sheet_name]
            for col_idx, col_name in enumerate(matriz.columns):
                ws_monthly.write(0, col_idx, col_name, header_fmt)
            ws_monthly.freeze_panes(1, 1)
            ws_monthly.autofilter(0, 0, len(matriz), max(len(matriz.columns) - 1, 0))
            ws_monthly.set_column(0, 0, 34)
            if len(matriz.columns) > 1:
                ws_monthly.set_column(1, len(matriz.columns) - 1, 12, num_fmt)

            formatar_planilhas_taxas(writer)

        buffer.seek(0)
        return buffer.getvalue()

    def _adicionar_rotulos_finais_taxas_beta(fig, df: pd.DataFrame, y_col: str, color_map: Dict[str, str]) -> None:
        if df.empty or y_col not in df.columns:
            return
        latest_base = df.copy()
        latest_base["_y_num"] = pd.to_numeric(latest_base[y_col], errors='coerce')
        latest_base = latest_base.dropna(subset=['_y_num'])
        if latest_base.empty:
            return
        latest = (
            latest_base.sort_values('Fim Período')
            .groupby('Instituição Financeira', observed=False)
            .tail(1)
            .copy()
        )
        latest = latest.sort_values('_y_num', ascending=False).reset_index(drop=True)
        if latest.empty:
            return

        if len(latest) > 6:
            latest = pd.concat([latest.head(1), latest.tail(1)], ignore_index=True)
            latest = latest.sort_values('_y_num', ascending=False).reset_index(drop=True)

        y_range = latest['_y_num'].max() - latest['_y_num'].min() if len(latest) > 1 else 1.0
        min_gap = max(y_range * 0.05, 0.04)
        target_y = []
        for pos, (_, row) in enumerate(latest.iterrows()):
            actual = row['_y_num']
            if pos == 0:
                target_y.append(actual)
            else:
                target_y.append(min(actual, target_y[-1] - min_gap))

        for idx, row in latest.iterrows():
            banco = row['Instituição Financeira']
            color = color_map.get(banco, '#1f2937')
            fig.add_annotation(
                x=row['Fim Período'],
                y=row['_y_num'],
                text=f"<b>{float(row['_y_num']):.2f}%</b>".replace(".", ","),
                xanchor='left',
                yanchor='middle',
                showarrow=True,
                arrowhead=0,
                ax=46,
                ay=target_y[idx],
                axref='pixel',
                ayref='y',
                arrowcolor=color,
                arrowwidth=1,
                bgcolor="rgba(248,250,252,0.92)",
                borderpad=2,
                font=dict(size=10, color=color, family="IBM Plex Sans, sans-serif"),
            )

    @revision_cache_data(ttl=1800, show_spinner="Consultando catálogo recente no BCB...")
    def _buscar_taxas_beta_catalogo_produtos(segmento: str, dias_catalogo: int = 45):
        data_inicio = (datetime.now() - timedelta(days=int(dias_catalogo))).strftime('%Y-%m-%d')
        return fetch_taxas_juros_scoped(
            data_inicio=data_inicio,
            segmento=segmento,
            select_fields=[
                "FimPeriodo",
                "Segmento",
                "Modalidade",
            ],
            page_size=15000,
            max_pages=4,
            timeout=45,
        )

    @revision_cache_data(ttl=1800, show_spinner="Carregando histórico enxuto do produto...")
    def _buscar_taxas_beta_historico_produto(segmento: str, produto: str, dias_historico: int = 400):
        data_inicio = (datetime.now() - timedelta(days=int(dias_historico))).strftime('%Y-%m-%d')
        return fetch_taxas_juros_scoped(
            data_inicio=data_inicio,
            data_fim=datetime.now().strftime('%Y-%m-%d'),
            segmento=segmento,
            modalidade=produto,
            select_fields=[
                "InicioPeriodo",
                "FimPeriodo",
                "Segmento",
                "Modalidade",
                "Posicao",
                "InstituicaoFinanceira",
                "TaxaJurosAoMes",
                "TaxaJurosAoAno",
                "cnpj8",
            ],
            page_size=5000,
            max_pages=6,
            timeout=60,
        )

    def _obter_cache_taxas_historico_beta():
        try:
            cache = get_cache_manager().get_cache("taxas_juros_historico")
            if cache is not None:
                return cache
        except Exception:
            pass
        if TaxasJurosHistoricoCache is None:
            return None
        try:
            return TaxasJurosHistoricoCache(Path(api["__file__"]).resolve().parent)
        except Exception:
            return None

    def _filtrar_segmento_historico_beta(df: pd.DataFrame, segmento: str) -> pd.DataFrame:
        if df.empty or "segmento" not in df.columns:
            return pd.DataFrame()
        mask = df["segmento"].astype(str).str.upper() == str(segmento).upper()
        return df[mask].copy()

    @revision_cache_data(ttl=1800, max_entries=2, show_spinner="Verificando cache histórico de taxas...")
    def _carregar_taxas_beta_catalogo_historico(versao_recentes: str = ""):
        cache = _obter_cache_taxas_historico_beta()
        if cache is None or load_taxas_juros_historico_dimension is None:
            return pd.DataFrame(), pd.DataFrame(), {"available": False, "source": "indisponivel", "error": "helper ausente"}

        bootstrap_fn = getattr(cache, "bootstrap_local_assets", None)
        if callable(bootstrap_fn):
            bootstrap_result = bootstrap_fn(force=False)
            if not bootstrap_result.sucesso and not cache.existe():
                return pd.DataFrame(), pd.DataFrame(), {
                    "available": False,
                    "source": "release_inacessivel",
                    "error": bootstrap_result.mensagem,
                }
        elif not cache.existe():
            return pd.DataFrame(), pd.DataFrame(), {"available": False, "source": "sem_cache_local", "error": "cache ausente"}

        try:
            df_param = load_taxas_juros_historico_dimension(cache, name="parametros")
            df_datas = load_taxas_juros_historico_dimension(cache, name="datas")
        except Exception as exc:
            return pd.DataFrame(), pd.DataFrame(), {"available": False, "source": "erro_dimensoes", "error": str(exc)}

        if df_param.empty or df_datas.empty:
            return pd.DataFrame(), pd.DataFrame(), {
                "available": False,
                "source": "dimensoes_vazias",
                "error": "dimensões do cache histórico não encontradas",
            }

        return df_param, df_datas, {
            "available": True,
            "source": "historico_cache",
            "rows_parametros": int(len(df_param)),
            "rows_datas": int(len(df_datas)),
            "cache_path": str(cache.arquivo_dados),
        }

    @revision_cache_data(ttl=1800, max_entries=2, show_spinner="Carregando histórico do produto a partir do cache...")
    def _buscar_taxas_beta_historico_produto_cache(codigo_segmento: str, codigo_modalidade: str,
                                                   versao_recentes: str = ""):
        cache = _obter_cache_taxas_historico_beta()
        if cache is None or load_taxas_juros_historico_monthly_slice is None:
            return pd.DataFrame(), {"rows_returned": 0, "source": "indisponivel", "error": "helper ausente"}
        anchor_date = get_taxas_juros_historico_anchor_date(cache, tipo_modalidade="D")
        if pd.isna(anchor_date):
            anchor_date = pd.Timestamp.now().normalize()
        history_start = anchor_date - pd.DateOffset(months=61)
        df_fact = load_taxas_juros_historico_monthly_slice(
            cache,
            codigo_segmento=str(codigo_segmento),
            codigo_modalidade=str(codigo_modalidade),
            fim_periodo_min=str(history_start.date()),
            columns=(
                "tipo_modalidade", "inicio_periodo", "fim_periodo", "codigo_segmento",
                "segmento", "codigo_modalidade", "modalidade", "institution_key",
                "instituicao_nome_observado", "posicao", "taxa_juros_ao_mes",
                "taxa_juros_ao_ano",
            ),
        )

        df_display = build_taxas_juros_display_frame(df_fact)
        if {'Fim Período', 'Produto'}.issubset(df_display.columns):
            sort_cols = ['Fim Período', 'Produto']
            asc = [True, True]
            if 'Posição' in df_display.columns:
                sort_cols.append('Posição')
                asc.append(True)
            df_display = df_display.sort_values(sort_cols, ascending=asc, na_position='last').reset_index(drop=True)

        return df_display, {
            "rows_returned": int(len(df_display)),
            "source": "historico_cache",
            "error": "",
        }

    def _resolver_bancos_beta_por_chave(df_base: pd.DataFrame, bancos_selecionados: List[str]) -> tuple[list[str], dict[str, str]]:
        if df_base.empty or "Chave Instituição" not in df_base.columns:
            return [], {}
        base = (
            df_base[["Instituição Financeira", "Chave Instituição"]]
            .dropna()
            .drop_duplicates(subset=["Instituição Financeira"], keep="first")
            .copy()
        )
        name_to_key = (
            base.set_index("Instituição Financeira")["Chave Instituição"]
            .astype(str)
            .to_dict()
        )
        selected_keys = []
        label_by_key = {}
        for banco in bancos_selecionados:
            key = name_to_key.get(str(banco))
            if not key:
                continue
            selected_keys.append(str(key))
            label_by_key[str(key)] = str(banco)
        return selected_keys, label_by_key

    @revision_cache_data(ttl=900, max_entries=4, show_spinner="Carregando série diária no período selecionado...")
    def _buscar_taxas_beta_diario_3m_cache(
        codigo_segmento: str,
        codigo_modalidade: str,
        institution_keys: tuple[str, ...],
        institution_labels: tuple[tuple[str, str], ...],
        meses_referencia: int = 3,
        window_start: Optional[str] = None,
        window_end: Optional[str] = None,
        versao_recentes: str = "",
    ):
        cache = _obter_cache_taxas_historico_beta()
        if cache is None or load_taxas_juros_historico_recent_daily_display is None:
            return pd.DataFrame(), {"rows_returned": 0, "source": "indisponivel", "error": "helper ausente"}
        df_display, meta = load_taxas_juros_historico_recent_daily_display(
            cache,
            codigo_segmento=str(codigo_segmento),
            codigo_modalidade=str(codigo_modalidade),
            institution_keys=list(institution_keys),
            institution_label_by_key=dict(institution_labels),
            lookback_months=int(meses_referencia),
            window_start=window_start,
            window_end=window_end,
        )

        meta = dict(meta or {})
        meta["source"] = "historico_cache"
        return df_display, meta

    def _montar_taxas_beta_diario_3m_live(
        df_hist: pd.DataFrame,
        *,
        bancos_selecionados: List[str],
        anchor_date: pd.Timestamp,
        meses_referencia: int = 3,
        window_start: Optional[str] = None,
        window_end: Optional[str] = None,
    ) -> tuple[pd.DataFrame, dict[str, object]]:
        if df_hist.empty or pd.isna(anchor_date):
            return pd.DataFrame(), {
                "rows_returned": 0,
                "anchor_date": None,
                "window_start": None,
                "calendar_points": 0,
                "source": "live_slice",
            }

        if window_end is not None:
            anchor_date = min(anchor_date, pd.Timestamp(window_end))
        window_start = (
            pd.Timestamp(window_start) if window_start is not None
            else anchor_date - pd.DateOffset(months=int(meses_referencia))
        )
        df_window = df_hist[
            (df_hist["Fim Período"] >= window_start)
            & (df_hist["Fim Período"] <= anchor_date)
        ].copy()
        if df_window.empty:
            return pd.DataFrame(), {
                "rows_returned": 0,
                "anchor_date": str(anchor_date.date()),
                "window_start": str(window_start.date()),
                "calendar_points": 0,
                "source": "live_slice",
            }

        calendar = (
            df_window[["Início Período", "Fim Período"]]
            .dropna()
            .drop_duplicates()
            .sort_values(["Fim Período", "Início Período"])
            .reset_index(drop=True)
        )
        base_grid = (
            pd.DataFrame({"Instituição Financeira": list(bancos_selecionados)})
            .assign(_join_key=1)
            .merge(calendar.assign(_join_key=1), on="_join_key", how="inner")
            .drop(columns=["_join_key"])
        )
        cols_merge = [col for col in df_window.columns if col not in {"Início Período", "Fim Período", "Instituição Financeira"}]
        df_daily = base_grid.merge(
            df_window[
                ["Instituição Financeira", "Início Período", "Fim Período", *cols_merge]
            ],
            on=["Instituição Financeira", "Início Período", "Fim Período"],
            how="left",
        )
        df_daily = df_daily.sort_values(["Instituição Financeira", "Fim Período"], kind="stable").reset_index(drop=True)
        return df_daily, {
            "rows_returned": int(len(df_daily)),
            "anchor_date": str(anchor_date.date()),
            "window_start": str(window_start.date()),
            "calendar_points": int(len(calendar)),
            "source": "live_slice",
        }

    @st.cache_data(ttl=1800, show_spinner=False)
    def _ultima_janela_taxas_bc() -> Optional[pd.Timestamp]:
        """Fim da janela mais recente no BC. Levanta exceção se o BC não responder: a falha não fica guardada."""
        consulta = getattr(taxas_juros_historico_module, "ultima_janela_taxas_juros_bc", None)
        if not callable(consulta):
            return None
        ultima = consulta(timeout=PRAZO_TELA)
        return None if pd.isna(ultima) else pd.Timestamp(ultima)

    def _render_atualizar_taxas_bc() -> None:
        """Um botão só quando o BC tem janelas que o app ainda não tem."""
        from utils.ifdata_cache.public_reader import public_mode
        if public_mode() and getattr(_cache_taxas_tela, "_official_snapshot", None) is not None:
            return
        aviso = st.session_state.pop("tj_atualizacao_aviso", None)
        if aviso:
            st.toast(aviso, icon=":material/check_circle:")
        atualizar = getattr(taxas_juros_historico_module, "atualizar_taxas_juros_recentes", None)
        if not usa_cache_historico_beta or _cache_taxas_tela is None or not callable(atualizar):
            return
        ultima_bc = consultar("taxas_ultima_janela", _ultima_janela_taxas_bc)  # None sem resposta: o botão some
        ultima_app = pd.to_datetime(df_datas_hist_beta.get("fim_periodo"), errors="coerce").max()
        if ultima_bc is None or pd.isna(ultima_app) or ultima_bc <= ultima_app:
            return
        rotulo = f"Atualizar até {_formatar_data_taxas_beta(ultima_bc)}"
        if not st.button(rotulo, key="tj_atualizar_bc", icon=":material/sync:", type="tertiary",
                         help="Busca no BC só as janelas que faltam, para todos os produtos."):
            return
        try:
            with st.spinner("Buscando as janelas novas no BC…"):
                resultado = atualizar(_cache_taxas_tela)
        except Exception as exc:
            st.toast(f"Não foi possível atualizar: {exc}", icon=":material/error:")
            return
        _ultima_janela_taxas_bc.clear()
        if resultado.get("ate") is not None:
            # O toast vai para a próxima execução: o rerun apagaria um toast emitido aqui.
            st.session_state["tj_atualizacao_aviso"] = (
                f"Taxas atualizadas até {_formatar_data_taxas_beta(resultado['ate'])}."
            )
        st.rerun()

    # Mesmo cabeçalho das demais telas: título, frase de contexto e o (i) de fontes.
    st.markdown("### Taxas de juros por produto")
    render_module_help("Taxas de Juros por Produto")

    filtros_taxas_beta = st.container(
        key="tj_product_rates_filters",
        border=True,
        gap="small",
    )
    with filtros_taxas_beta:
        col_cfg1, col_cfg2 = st.columns([1.0, 1.7], gap="medium")
        with col_cfg1:
            segmento_beta = st.selectbox(
                "Segmento",
                options=SEGMENTOS_TAXAS_BETA,
                key="tj_beta_segmento",
            )
        with col_cfg2:
            _normalizar_escolha_taxas_beta("tj_beta_tipo_taxa", TIPOS_TAXA_BETA)
            tipo_taxa_beta = st.selectbox(
                "Taxa",
                TIPOS_TAXA_BETA,
                key="tj_beta_tipo_taxa",
                help=RATE_HELP,
                on_change=_normalizar_escolha_taxas_beta,
                args=("tj_beta_tipo_taxa", TIPOS_TAXA_BETA),
                width="stretch",
            )

    # As janelas que o BC publicou depois do histórico consolidado entram pelo botão "Atualizar até…".
    _cache_taxas_tela = _obter_cache_taxas_historico_beta()
    _versao_recentes_fn = getattr(taxas_juros_historico_module, "versao_taxas_juros_recentes", None)
    versao_recentes_taxas = (
        _versao_recentes_fn(_cache_taxas_tela) if callable(_versao_recentes_fn) and _cache_taxas_tela is not None else ""
    )
    df_param_hist_beta, df_datas_hist_beta, meta_catalogo_hist_beta = _carregar_taxas_beta_catalogo_historico(
        versao_recentes_taxas
    )
    usa_cache_historico_beta = bool(meta_catalogo_hist_beta.get("available"))
    codigo_segmento_beta = ""
    produto_lookup_beta: Dict[str, str] = {}

    if usa_cache_historico_beta:
        df_param_segmento_beta = _filtrar_segmento_historico_beta(df_param_hist_beta, segmento_beta)
        if not df_param_segmento_beta.empty:
            codigo_segmento_beta = str(df_param_segmento_beta["codigo_segmento"].astype(str).iloc[0])
            df_produtos_beta = (
                df_param_segmento_beta[
                    df_param_segmento_beta["tipo_modalidade"].astype(str) == "D"
                ][["codigo_modalidade", "modalidade"]]
                .drop_duplicates()
                .sort_values("modalidade")
                .reset_index(drop=True)
            )
            produto_lookup_beta = {
                str(row["codigo_modalidade"]): str(row["modalidade"])
                for _, row in df_produtos_beta.iterrows()
            }
            produtos_beta = list(produto_lookup_beta.keys())
            data_catalogo_beta = pd.to_datetime(df_datas_hist_beta["fim_periodo"], errors="coerce").max()
        else:
            produtos_beta = []
            data_catalogo_beta = pd.NaT
    else:
        df_catalogo_beta, meta_catalogo_beta = _buscar_taxas_beta_catalogo_produtos(segmento_beta)
        if df_catalogo_beta.empty:
            produtos_beta = []
            data_catalogo_beta = pd.NaT
        else:
            data_catalogo_beta = df_catalogo_beta['Fim Período'].max()
            df_catalogo_recente_beta = df_catalogo_beta[df_catalogo_beta['Fim Período'] == data_catalogo_beta].copy()
            produtos_beta = sorted(df_catalogo_recente_beta['Produto'].dropna().unique().tolist())
        produto_lookup_beta = {str(produto): str(produto) for produto in produtos_beta}

    if not produtos_beta:
        if usa_cache_historico_beta:
            st.warning("O cache histórico existe, mas não retornou produtos para este segmento.")
            if meta_catalogo_hist_beta.get("error"):
                st.caption(f"Erro retornado: {meta_catalogo_hist_beta['error']}")
        else:
            st.warning("Não foi possível montar o catálogo recente de produtos do BCB para este segmento.")
            if meta_catalogo_hist_beta.get("error"):
                st.caption(f"Falha do cache histórico: {meta_catalogo_hist_beta['error']}")
            if 'meta_catalogo_beta' in locals() and meta_catalogo_beta.get("error"):
                st.caption(f"Erro retornado: {meta_catalogo_beta['error']}")
    else:
        if (
            not usa_cache_historico_beta
            and meta_catalogo_beta.get("hit_page_limit")
        ):
            st.warning(
                "A consulta atingiu o limite de paginação. Alguns produtos podem não estar disponíveis."
            )

        if st.session_state.get("tj_beta_produto") not in produtos_beta:
            st.session_state["tj_beta_produto"] = produtos_beta[0]
        with filtros_taxas_beta:
            produto_beta_valor = st.selectbox(
                "Produto",
                options=produtos_beta,
                format_func=lambda codigo: _formatar_modalidade_beta(produto_lookup_beta.get(str(codigo), str(codigo))),
                key="tj_beta_produto",
            )
        produto_beta = produto_lookup_beta.get(str(produto_beta_valor), str(produto_beta_valor))

        if produto_beta_valor:
            if usa_cache_historico_beta:
                try:
                    df_hist_beta_raw, meta_hist_beta = _buscar_taxas_beta_historico_produto_cache(
                        codigo_segmento_beta,
                        str(produto_beta_valor),
                        versao_recentes_taxas,
                    )
                except Exception as exc:
                    df_hist_beta_raw = pd.DataFrame()
                    meta_hist_beta = {"rows_returned": 0, "source": "historico_cache", "error": str(exc)}
            else:
                df_hist_beta_raw, meta_hist_beta = _buscar_taxas_beta_historico_produto(
                    segmento_beta,
                    produto_beta,
                )

            if df_hist_beta_raw.empty:
                st.warning("Nenhum histórico retornado para o produto selecionado.")
                if meta_hist_beta.get("error"):
                    st.caption(f"Erro retornado: {meta_hist_beta['error']}")
            else:
                df_hist_beta_mensal = reduce_taxas_juros_to_monthly_snapshot(df_hist_beta_raw)
                data_mais_recente_beta = df_hist_beta_raw['Fim Período'].max()
                df_rank_beta = df_hist_beta_raw[df_hist_beta_raw['Fim Período'] == data_mais_recente_beta].copy()

                if 'Posição' in df_rank_beta.columns and not df_rank_beta.empty:
                    df_rank_beta = df_rank_beta.sort_values('Posição', ascending=True, na_position='last')
                else:
                    df_rank_beta = df_rank_beta.sort_values('Instituição Financeira')

                bancos_disponiveis_beta = (
                    df_hist_beta_raw['Instituição Financeira']
                    .dropna()
                    .astype(str)
                    .drop_duplicates()
                    .tolist()
                )
                bancos_rank_beta = (
                    df_rank_beta['Instituição Financeira']
                    .dropna()
                    .astype(str)
                    .drop_duplicates()
                    .tolist()
                )
                dict_aliases = st.session_state.get('dict_aliases', {})
                bancos_ordenados_beta = ordenar_bancos_com_alias(bancos_disponiveis_beta, dict_aliases)
                top_bancos_beta = [b for b in bancos_rank_beta if b in bancos_ordenados_beta][:8]
                if not top_bancos_beta:
                    top_bancos_beta = bancos_ordenados_beta[:8]

                cobertura_beta = int(df_hist_beta_raw['Instituição Financeira'].nunique())
                col_base_beta, col_sobre_base_beta = st.columns([4.2, 1.0], gap="medium")
                with col_base_beta:
                    with st.container(horizontal=True, vertical_alignment="center", gap="small",
                                      key="tj_base_linha"):
                        st.caption(f"Dados até {_formatar_data_taxas_beta(data_mais_recente_beta)}, "
                                   f"{cobertura_beta} instituições com taxa neste produto.", width="content")
                        _render_atualizar_taxas_bc()
                with col_sobre_base_beta:
                    with st.popover(
                        "Sobre a base",
                        icon=":material/info:",
                        type="tertiary",
                        width="stretch",
                    ):
                        st.markdown(
                            "Fonte: BCB, taxas médias das operações por instituição e produto, ponderadas pelos valores contratados. "
                            "A visão mensal usa a última observação disponível de cada mês, sem calcular uma média mensal adicional. Confira a janela oficial de cada ponto. "
                            "Mensal (%) e anual (%) são unidades da taxa. As condições oferecidas ao cliente dependem de cadastro, garantias e encargos. Escolha início e fim em cada série. Os padrões são os últimos 12 meses na mensal "
                            "e os últimos 60 dias na diária, até a última data disponível. Lacunas oficiais são preservadas."
                        )
                        st.markdown(
                            "Quando o BC já publicou dias que o app ainda não tem, aparece ao lado da data o botão "
                            "**Atualizar até…**. Ele busca só esses dias, para todos os produtos, e os soma ao histórico."
                        )
                        st.caption(f"Produtos disponíveis neste segmento: {len(produtos_beta)}.")

                if st.session_state.get("modo_diagnostico"):
                    meio_carregamento_beta = (
                        "cache histórico consolidado"
                        if usa_cache_historico_beta
                        else "consulta direta ao BCB"
                    )
                    st.caption(
                        f"Diagnóstico: {meio_carregamento_beta} | "
                        f"{len(df_hist_beta_raw):,} linhas | "
                        f"{len(df_hist_beta_mensal):,} pontos mensais."
                    )

                if meta_hist_beta.get("hit_page_limit"):
                    st.warning(
                        "O histórico pode estar incompleto porque a consulta atingiu o limite de paginação."
                    )

                bancos_default_beta = [
                    banco
                    for banco in top_bancos_beta
                    if banco in bancos_ordenados_beta
                ]
                contexto_bancos_beta = (segmento_beta, str(produto_beta_valor))
                contexto_bancos_anterior_beta = st.session_state.get("tj_beta_bancos_contexto")
                bancos_estado_original_beta = st.session_state.get("tj_beta_bancos")
                if contexto_bancos_anterior_beta != contexto_bancos_beta:
                    bancos_estado_beta = bancos_default_beta
                    st.session_state["tj_beta_bancos_contexto"] = contexto_bancos_beta
                elif isinstance(bancos_estado_original_beta, list):
                    bancos_estado_beta = bancos_estado_original_beta
                else:
                    bancos_estado_beta = bancos_default_beta
                bancos_estado_beta = [
                    banco
                    for banco in bancos_estado_beta
                    if banco in bancos_ordenados_beta
                ][:12]
                if (
                    not bancos_estado_beta
                    and isinstance(bancos_estado_original_beta, list)
                    and bancos_estado_original_beta
                ):
                    bancos_estado_beta = bancos_default_beta
                st.session_state["tj_beta_bancos"] = bancos_estado_beta

                controles_taxas_beta = st.container(
                    key="tj_product_rates_controls",
                    gap="small",
                )
                with controles_taxas_beta:
                    col_bancos_beta, col_cores_beta = st.columns([4.2, 1.0], gap="medium")
                    with col_bancos_beta:
                        with st.popover(
                            f"Instituições ({len(bancos_estado_beta)}/12)",
                            icon=":material/account_balance:",
                            width="stretch",
                        ):
                            bancos_sel_beta = st.multiselect(
                                "Instituições exibidas",
                                options=bancos_ordenados_beta,
                                max_selections=12,
                                key="tj_beta_bancos",
                                help="A seleção inicial reúne as menores taxas publicadas na data mais recente. Bancos sem informação na modalidade ou janela ficam fora dessa comparação.",
                            )
                    with col_cores_beta:
                        if bancos_sel_beta:
                            with st.popover(
                                "Cores",
                                icon=":material/palette:",
                                width="stretch",
                            ):
                                taxas_beta_custom_colors = _configurar_cores_taxas_beta(bancos_sel_beta)
                        else:
                            taxas_beta_custom_colors = {}

                if not bancos_sel_beta:
                    st.warning("Selecione ao menos uma instituição para visualizar o histórico.")
                else:
                    meses_disponiveis_beta = sorted(df_hist_beta_mensal['AnoMes'].dropna().unique().tolist())
                    limite_meses_beta = 60 if usa_cache_historico_beta else 12
                    meses_disponiveis_beta = meses_disponiveis_beta[-limite_meses_beta:]
                    with controles_taxas_beta:
                        col_view1, col_view2 = st.columns([1.0, 2.0], gap="large")
                        with col_view1:
                            _normalizar_escolha_taxas_beta("tj_beta_modo_visual", VISUALIZACOES_TAXAS_BETA)
                            modo_visual_beta = st.selectbox(
                                "Visualização", VISUALIZACOES_TAXAS_BETA,
                                key="tj_beta_modo_visual",
                            )
                        with col_view2:
                            inicio_mensal_beta, fim_mensal_beta = selecionar_periodo_taxas(
                                chave="tj_beta_mensal", frequencia="M",
                                data_min=pd.Period(meses_disponiveis_beta[0], freq="M").start_time,
                                data_max=pd.Period(meses_disponiveis_beta[-1], freq="M").start_time,
                                contexto=contexto_bancos_beta,
                            )
                    janela_meses_beta = (
                        fim_mensal_beta.to_period("M").ordinal - inicio_mensal_beta.to_period("M").ordinal + 1
                    )
                    periodo_mensal_label_beta = (
                        f"{inicio_mensal_beta.strftime('%m/%Y')} a {fim_mensal_beta.strftime('%m/%Y')}"
                    )

                    df_chart_beta = (
                        df_hist_beta_mensal[
                            df_hist_beta_mensal['Instituição Financeira'].isin(bancos_sel_beta)
                        ]
                        .sort_values('Fim Período')
                        .copy()
                    )
                    df_chart_beta = df_chart_beta[
                        df_chart_beta["AnoMes"].between(
                            inicio_mensal_beta.to_period("M"), fim_mensal_beta.to_period("M")
                        )
                    ].copy()
                    ticks_taxas_beta, labels_ticks_taxas_beta = eixo_datas_semestral(
                        df_chart_beta["Fim Período"].dropna().tolist()
                    )
                    angulo_ticks_taxas_beta = (
                        -35
                        if any(
                            (direita - esquerda).days <= 45
                            for esquerda, direita in zip(
                                ticks_taxas_beta, ticks_taxas_beta[1:]
                            )
                        )
                        else 0
                    )
                    color_map_beta = _color_map_taxas_beta(
                        bancos_sel_beta,
                        custom_colors=taxas_beta_custom_colors,
                    )

                    df_rank_beta_display = (
                        df_rank_beta[df_rank_beta['Instituição Financeira'].isin(bancos_sel_beta)][
                            [col for col in ['Posição', 'Instituição Financeira', 'Taxa Mensal (%)', 'Taxa Anual (%)'] if col in df_rank_beta.columns]
                        ]
                        .copy()
                    )
                    selected_keys_beta, label_by_key_beta = _resolver_bancos_beta_por_chave(df_hist_beta_raw, bancos_sel_beta)
                    df_daily_beta = pd.DataFrame()
                    meta_daily_beta: dict[str, object] = {}
                    monthly_excel_beta = None
                    ranking_excel_beta = None
                    daily_excel_beta = None
                    daily_has_values_beta = False

                    valor_rank = pd.to_numeric(df_rank_beta_display[tipo_taxa_beta], errors='coerce') if tipo_taxa_beta in df_rank_beta_display.columns else pd.Series(dtype='float64')
                    if not df_rank_beta_display.empty and not valor_rank.dropna().empty:
                        idx_min = valor_rank.idxmin()
                        idx_max = valor_rank.idxmax()
                        menor_banco = str(df_rank_beta_display.loc[idx_min, 'Instituição Financeira'])
                        maior_banco = str(df_rank_beta_display.loc[idx_max, 'Instituição Financeira'])
                        menor_valor = float(valor_rank.loc[idx_min])
                        maior_valor = float(valor_rank.loc[idx_max])
                        _render_taxas_beta_kpi_strip(
                            menor_banco=menor_banco,
                            menor_valor=f"{menor_valor:.2f}%".replace(".", ","),
                            maior_banco=maior_banco,
                            maior_valor=f"{maior_valor:.2f}%".replace(".", ","),
                        )

                    titulo_mensal_beta = {
                        "Linha comparativa": "Evolução mensal",
                        "Painéis por banco": "Painéis por instituição",
                        "Ranking atual": "Ranking atual",
                    }[modo_visual_beta]
                    figuras_exportaveis_taxas_beta = {}
                    contexto_export_taxas_beta = (
                        f"{segmento_beta.title()} · {tipo_taxa_beta} · "
                        f"{len(bancos_sel_beta)} instituições"
                    )
                    pptx_slot_taxas_beta = st.container()
                    _render_taxas_beta_chart_header(
                        titulo_mensal_beta,
                        (
                            f"{_formatar_modalidade_beta(produto_beta)} · {len(bancos_sel_beta)} instituições · "
                            + (f"Referência: {_formatar_data_taxas_beta(data_mais_recente_beta)}"
                               if modo_visual_beta == "Ranking atual"
                               else f"{periodo_mensal_label_beta} · {tipo_taxa_beta}")
                        ),
                    )

                    df_chart_beta_valid = df_chart_beta.dropna(subset=[tipo_taxa_beta]).copy()
                    fig_beta = None
                    if modo_visual_beta != "Ranking atual" and df_chart_beta_valid.empty:
                        st.info("Sem série mensal disponível para os bancos selecionados nesse período.")
                    elif modo_visual_beta == "Linha comparativa":
                        fig_beta = px.line(
                            df_chart_beta,
                            x='Fim Período',
                            y=tipo_taxa_beta,
                            color='Instituição Financeira',
                            markers=True,
                            template='plotly_white',
                            color_discrete_map=color_map_beta,
                            labels={
                                'Fim Período': 'Data',
                                tipo_taxa_beta: tipo_taxa_beta,
                                'Instituição Financeira': 'Instituição',
                            },
                        )
                        _estilizar_grafico_taxas_beta(
                            fig_beta,
                            height=520,
                            yaxis_title=tipo_taxa_beta,
                            margin={"b": 8, "r": 70, "t": 14, "l": 58},
                        )
                        fig_beta.update_xaxes(
                            tickmode="array",
                            tickvals=ticks_taxas_beta,
                            ticktext=labels_ticks_taxas_beta,
                            tickangle=angulo_ticks_taxas_beta,
                            automargin=True,
                        )
                        fig_beta.update_traces(
                            line={"width": 2.1},
                            marker={"size": 4 if janela_meses_beta <= 18 else 3, "opacity": 0.75},
                        )
                        _adicionar_rotulos_finais_taxas_beta(fig_beta, df_chart_beta, tipo_taxa_beta, color_map_beta)
                        if len(bancos_sel_beta) > 6:
                            st.caption("Os rótulos destacam a maior e a menor taxa.")
                        # O Plotly reserva espaço adicional para as setas e os valores à direita.
                        if css := css_datas_grafico(fig_beta, "tj_beta_chart_monthly_line", margem_extra=90):
                            st.html(css)
                        st.plotly_chart(
                            fig_beta,
                            width="stretch",
                            theme=None,
                            config=TAXAS_BETA_PLOTLY_CONFIG,
                            key="tj_beta_chart_monthly_line",
                        )
                    elif modo_visual_beta == "Painéis por banco":
                        facet_wrap_beta = 2 if len(bancos_sel_beta) <= 4 else 3
                        indices_ticks_paineis_beta = sorted({
                            round(i * (len(ticks_taxas_beta) - 1) / 3)
                            for i in range(4)
                        }) if ticks_taxas_beta else []
                        fig_beta = px.line(
                            df_chart_beta,
                            x='Fim Período',
                            y=tipo_taxa_beta,
                            facet_col='Instituição Financeira',
                            facet_col_wrap=facet_wrap_beta,
                            color='Instituição Financeira',
                            markers=True,
                            template='plotly_white',
                            color_discrete_map=color_map_beta,
                            labels={
                                'Fim Período': 'Data',
                                tipo_taxa_beta: tipo_taxa_beta,
                                'Instituição Financeira': 'Instituição',
                            },
                        )
                        _estilizar_grafico_taxas_beta(
                            fig_beta,
                            height=max(460, 270 * math.ceil(len(bancos_sel_beta) / facet_wrap_beta)),
                            yaxis_title=tipo_taxa_beta,
                            showlegend=False,
                            margin={"b": 58, "r": 24, "t": 40, "l": 60},
                        )
                        fig_beta.update_xaxes(
                            tickmode="array",
                            tickvals=[ticks_taxas_beta[i] for i in indices_ticks_paineis_beta],
                            ticktext=[labels_ticks_taxas_beta[i] for i in indices_ticks_paineis_beta],
                            tickangle=0,
                            automargin=True,
                        )
                        fig_beta.update_traces(
                            line={"width": 2.0},
                            marker={"size": 4, "opacity": 0.75},
                        )
                        fig_beta.for_each_annotation(
                            lambda ann: ann.update(
                                text="<br>".join(
                                    _taxas_textwrap.wrap(_html_mod.escape(ann.text.split("=")[-1]), width=30)
                                ),
                                font={"family": "IBM Plex Sans, sans-serif", "size": 12, "color": "#334155"},
                            )
                        )
                        # Quatro datas e até 30 caracteres de título por coluna.
                        colunas = min(facet_wrap_beta, len(bancos_sel_beta))
                        st.html(f"""<style>
                            .st-key-tj_paineis {{ overflow-x: auto; }}
                            .st-key-tj_beta_chart_monthly_facets {{ min-width: {84 + 210 * colunas}px; }}
                        </style>""")
                        with st.container(key="tj_paineis"):
                            st.plotly_chart(
                                fig_beta,
                                width="stretch",
                                theme=None,
                                config=TAXAS_BETA_PLOTLY_CONFIG,
                                key="tj_beta_chart_monthly_facets",
                            )
                    else:
                        df_rank_chart = df_rank_beta_display.copy()
                        df_rank_chart['_valor_plot'] = pd.to_numeric(df_rank_chart[tipo_taxa_beta], errors='coerce')
                        bancos_omitidos_rank_beta = [
                            banco
                            for banco in bancos_sel_beta
                            if str(banco) not in set(df_rank_chart.loc[df_rank_chart['_valor_plot'].notna(), 'Instituição Financeira'].astype(str).tolist())
                        ]
                        df_rank_chart = df_rank_chart.dropna(subset=['_valor_plot']).sort_values('_valor_plot', ascending=True)
                        if bancos_omitidos_rank_beta:
                            bancos_omitidos_rank_beta_txt = ", ".join(bancos_omitidos_rank_beta[:8])
                            if len(bancos_omitidos_rank_beta) > 8:
                                bancos_omitidos_rank_beta_txt += f" e mais {len(bancos_omitidos_rank_beta) - 8}"
                            st.caption(
                                "Instituições omitidas do ranking atual por ausência de taxa válida no último ponto disponível: "
                                f"{bancos_omitidos_rank_beta_txt}."
                            )
                        fig_beta = px.bar(
                            df_rank_chart,
                            x='_valor_plot',
                            y='Instituição Financeira',
                            color='Instituição Financeira',
                            orientation='h',
                            text='_valor_plot',
                            template='plotly_white',
                            color_discrete_map=color_map_beta,
                            labels={'_valor_plot': tipo_taxa_beta, 'Instituição Financeira': 'Instituição'},
                        )
                        fig_beta.update_traces(
                            texttemplate='%{text:.2f}%',
                            textposition='outside',
                            cliponaxis=False,
                            marker_line_width=0,
                            hovertemplate="%{y}<br><b>%{x:.2f}%</b><extra></extra>",
                        )
                        _estilizar_grafico_taxas_beta(
                            fig_beta,
                            height=max(360, 40 * len(df_rank_chart) + 120),
                            xaxis_title=tipo_taxa_beta,
                            showlegend=False,
                            margin={"b": 48, "r": 80, "t": 18, "l": 42},
                            grid_axis="x",
                        )
                        fig_beta.update_layout(bargap=0.32)
                        st.plotly_chart(
                            fig_beta,
                            width="stretch",
                            theme=None,
                            config=TAXAS_BETA_PLOTLY_CONFIG,
                            key="tj_beta_chart_monthly_ranking",
                        )

                    if fig_beta is not None:
                        figuras_exportaveis_taxas_beta["Visão atual"] = figura_taxas_para_exportar(
                            fig_beta,
                            titulo=f"{titulo_mensal_beta} · {_formatar_modalidade_beta(produto_beta)}",
                            subtitulo=(
                                f"{contexto_export_taxas_beta} · "
                                + (f"Referência: {_formatar_data_taxas_beta(data_mais_recente_beta)}"
                                   if modo_visual_beta == "Ranking atual"
                                   else periodo_mensal_label_beta)
                            ),
                            paineis=modo_visual_beta == "Painéis por banco",
                        )

                    if not df_chart_beta_valid.empty:
                        monthly_excel_beta = _build_taxas_beta_monthly_excel(
                            segmento=segmento_beta,
                            produto=produto_beta,
                            tipo_taxa=tipo_taxa_beta,
                            janela_meses=janela_meses_beta,
                            bancos_ordem=bancos_sel_beta,
                            df_mensal=df_chart_beta,
                        )

                    ranking_excel_beta = _build_taxas_beta_ranking_excel(
                        segmento=segmento_beta,
                        produto=produto_beta,
                        data_referencia=data_mais_recente_beta,
                        df_rank=df_rank_beta_display,
                    )

                    _render_taxas_beta_chart_header("Série diária")
                    if usa_cache_historico_beta:
                        calendario_diario_beta = df_datas_hist_beta
                        if "tipo_modalidade" in calendario_diario_beta.columns:
                            calendario_diario_beta = calendario_diario_beta[
                                calendario_diario_beta["tipo_modalidade"].astype(str) == "D"
                            ]
                        datas_diarias_beta = pd.to_datetime(calendario_diario_beta["fim_periodo"], errors="coerce").dropna()
                    else:
                        datas_diarias_beta = pd.to_datetime(df_hist_beta_raw["Fim Período"], errors="coerce").dropna()
                    inicio_diario_beta, fim_diario_beta = selecionar_periodo_taxas(
                        chave="tj_beta_diario", frequencia="D",
                        data_min=datas_diarias_beta.min(), data_max=datas_diarias_beta.max(),
                        contexto=contexto_bancos_beta,
                    )
                    if usa_cache_historico_beta and selected_keys_beta:
                        try:
                            df_daily_beta, meta_daily_beta = _buscar_taxas_beta_diario_3m_cache(
                                codigo_segmento_beta,
                                str(produto_beta_valor),
                                tuple(selected_keys_beta),
                                tuple(sorted(label_by_key_beta.items())),
                                window_start=str(inicio_diario_beta.date()),
                                window_end=str(fim_diario_beta.date()),
                                versao_recentes=versao_recentes_taxas,
                            )
                        except Exception as exc:
                            df_daily_beta = pd.DataFrame()
                            meta_daily_beta = {"rows_returned": 0, "source": "historico_cache", "error": str(exc)}
                    else:
                        df_daily_beta, meta_daily_beta = _montar_taxas_beta_diario_3m_live(
                            df_hist_beta_raw,
                            bancos_selecionados=bancos_sel_beta,
                            anchor_date=data_mais_recente_beta,
                            window_start=str(inicio_diario_beta.date()),
                            window_end=str(fim_diario_beta.date()),
                        )

                    df_daily_beta_valid = pd.DataFrame()
                    if not df_daily_beta.empty and tipo_taxa_beta in df_daily_beta.columns:
                        df_daily_beta_valid = df_daily_beta.dropna(subset=[tipo_taxa_beta]).copy()
                    daily_has_values_beta = not df_daily_beta_valid.empty
                    if not daily_has_values_beta:
                        st.info("Sem série diária disponível para os bancos selecionados nesse período.")
                        if meta_daily_beta.get("error"):
                            st.caption(f"Erro retornado: {meta_daily_beta['error']}")
                    else:
                        anchor_daily_label = meta_daily_beta.get("anchor_date") or data_mais_recente_beta.strftime('%Y-%m-%d')
                        window_daily_label = meta_daily_beta.get("window_start") or "-"
                        st.caption(
                            f"{_formatar_data_taxas_beta(window_daily_label)} a "
                            f"{_formatar_data_taxas_beta(anchor_daily_label)} · "
                            f"{meta_daily_beta.get('calendar_points', 0):,} datas oficiais"
                        )
                        fig_daily_beta = px.line(
                            df_daily_beta,
                            x='Fim Período',
                            y=tipo_taxa_beta,
                            color='Instituição Financeira',
                            markers=True,
                            template='plotly_white',
                            color_discrete_map=color_map_beta,
                            labels={
                                'Fim Período': 'Data',
                                tipo_taxa_beta: tipo_taxa_beta,
                                'Instituição Financeira': 'Instituição',
                            },
                        )
                        _estilizar_grafico_taxas_beta(
                            fig_daily_beta,
                            height=460,
                            yaxis_title=tipo_taxa_beta,
                            margin={"b": 8, "r": 70, "t": 14, "l": 58},
                        )
                        fig_daily_beta.update_xaxes(
                            tickformat="%d/%m/%y",
                            nticks=5,
                            tickangle=-25,
                            automargin=True,
                        )
                        fig_daily_beta.update_traces(
                            line={"width": 1.9},
                            marker={"size": 2.5, "opacity": 0.45},
                        )
                        _adicionar_rotulos_finais_taxas_beta(fig_daily_beta, df_daily_beta, tipo_taxa_beta, color_map_beta)
                        figuras_exportaveis_taxas_beta["Série diária"] = figura_taxas_para_exportar(
                            fig_daily_beta,
                            titulo=f"Série diária · {_formatar_modalidade_beta(produto_beta)}",
                            subtitulo=(
                                f"{contexto_export_taxas_beta} · "
                                f"{_formatar_data_taxas_beta(window_daily_label)} a "
                                f"{_formatar_data_taxas_beta(anchor_daily_label)}"
                            ),
                            diaria=True,
                        )
                        st.plotly_chart(
                            fig_daily_beta,
                            width="stretch",
                            theme=None,
                            config=TAXAS_BETA_PLOTLY_CONFIG,
                            key="tj_beta_chart_daily",
                        )
                        daily_excel_beta = _build_taxas_beta_daily_excel(
                            segmento=segmento_beta,
                            produto=produto_beta,
                            tipo_taxa=tipo_taxa_beta,
                            anchor_date=str(anchor_daily_label),
                            window_start=str(window_daily_label),
                            bancos_ordem=bancos_sel_beta,
                            df_daily=df_daily_beta,
                        )
                        if st.session_state.get("modo_diagnostico"):
                            st.caption(
                                f"Fonte técnica: {meta_daily_beta.get('source', '-')} | "
                                f"{len(df_daily_beta):,} linhas no gráfico."
                            )

                    with pptx_slot_taxas_beta:
                        with st.popover("Exportar PowerPoint", icon=":material/download:", width="stretch"):
                            opcoes_pptx_taxas_beta = ["Todos os gráficos exibidos", *figuras_exportaveis_taxas_beta]
                            if st.session_state.get("tj_beta_pptx_escopo") not in opcoes_pptx_taxas_beta:
                                st.session_state["tj_beta_pptx_escopo"] = opcoes_pptx_taxas_beta[0]
                            escopo_pptx_taxas_beta = st.selectbox(
                                "Conteúdo do PPTX", opcoes_pptx_taxas_beta, key="tj_beta_pptx_escopo",
                            )
                            figuras_pptx_taxas_beta = (
                                list(figuras_exportaveis_taxas_beta.values())
                                if escopo_pptx_taxas_beta == "Todos os gráficos exibidos"
                                else [figuras_exportaveis_taxas_beta[escopo_pptx_taxas_beta]]
                            )
                            st.caption(
                                f"{modo_visual_beta} · {tipo_taxa_beta} · {len(bancos_sel_beta)} instituições. "
                                "O arquivo usa os períodos selecionados em cada série, os filtros e as cores atuais."
                            )
                            assinatura_pptx_taxas_beta = assinatura_figuras_taxas(figuras_pptx_taxas_beta)
                            pronto_pptx_taxas_beta = st.session_state.get("tj_beta_pptx_pronto")
                            if pronto_pptx_taxas_beta and pronto_pptx_taxas_beta[0] != assinatura_pptx_taxas_beta:
                                st.session_state.pop("tj_beta_pptx_pronto", None)
                                pronto_pptx_taxas_beta = None
                            if st.button("Gerar PPTX", key="tj_beta_gerar_pptx", type="primary", width="stretch", disabled=not figuras_pptx_taxas_beta):
                                st.session_state.pop("tj_beta_pptx_pronto", None)
                                pronto_pptx_taxas_beta = None
                                try:
                                    from utils.sgs_credit_pptx_export import exportar_figuras_pptx

                                    with st.spinner("Preparando os gráficos editáveis..."):
                                        pptx_taxas_beta, meta_pptx_taxas_beta = exportar_figuras_pptx(
                                            figuras_pptx_taxas_beta,
                                            titulo_deck="Taxas de juros por produto · Banco Central",
                                            perfil="taxas",
                                        )
                                    pronto_pptx_taxas_beta = (
                                        assinatura_pptx_taxas_beta, pptx_taxas_beta, meta_pptx_taxas_beta,
                                    )
                                    st.session_state["tj_beta_pptx_pronto"] = pronto_pptx_taxas_beta
                                except Exception as exc:
                                    st.error("Não foi possível preparar o PPTX. Seus filtros foram mantidos; tente gerar novamente.")
                                    if st.session_state.get("modo_diagnostico"):
                                        st.caption(str(exc))
                            if pronto_pptx_taxas_beta:
                                _, pptx_taxas_beta, meta_pptx_taxas_beta = pronto_pptx_taxas_beta
                                st.caption(f"Pronto: {meta_pptx_taxas_beta['paineis']} gráficos editáveis em {meta_pptx_taxas_beta['slides']} slides.")
                                st.download_button(
                                    "Baixar PPTX desta página", data=pptx_taxas_beta,
                                    file_name="taxas_juros_por_produto.pptx",
                                    mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                                    key="tj_beta_download_pptx", on_click="ignore", width="stretch",
                                )

                    ranking_column_config_beta = {
                        "Posição": st.column_config.NumberColumn("Posição", format="%d"),
                        "Instituição Financeira": st.column_config.TextColumn("Instituição Financeira"),
                        "Taxa Mensal (%)": st.column_config.NumberColumn("Taxa Mensal (%)", format="%.2f"),
                        "Taxa Anual (%)": st.column_config.NumberColumn("Taxa Anual (%)", format="%.2f"),
                    }
                    with st.expander("Dados e exportações", expanded=False):
                        col_export_mensal, col_export_rank, col_export_daily = st.columns(3)
                        with col_export_mensal:
                            if monthly_excel_beta is not None:
                                st.download_button(
                                    label="Série mensal (Excel)",
                                    data=monthly_excel_beta,
                                    file_name=f"taxas_beta_mensal_{segmento_beta}_{produto_beta[:20]}.xlsx",
                                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                    key="tj_beta_download_mensal_excel",
                                    width="stretch",
                                    on_click="ignore",
                                )
                        with col_export_rank:
                            if ranking_excel_beta is not None:
                                st.download_button(
                                    label="Ranking atual (Excel)",
                                    data=ranking_excel_beta,
                                    file_name=f"taxas_beta_ranking_{segmento_beta}_{produto_beta[:20]}.xlsx",
                                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                    key="tj_beta_download_ranking_excel",
                                    width="stretch",
                                    on_click="ignore",
                                )
                        with col_export_daily:
                            if daily_excel_beta is not None:
                                st.download_button(
                                    label="Série diária (Excel)",
                                    data=daily_excel_beta,
                                    file_name=f"taxas_beta_diario_{segmento_beta}_{produto_beta[:20]}.xlsx",
                                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                    key="tj_beta_download_diario_excel",
                                    width="stretch",
                                    on_click="ignore",
                                )

                        if daily_has_values_beta:
                            tab_rank_beta, tab_daily_beta = st.tabs(["Ranking atual", "Série diária"])
                            with tab_rank_beta:
                                st.dataframe(
                                    df_rank_beta_display,
                                    width="stretch",
                                    hide_index=True,
                                    column_config=ranking_column_config_beta,
                                )
                            with tab_daily_beta:
                                st.dataframe(
                                    df_daily_beta[
                                        [
                                            col
                                            for col in [
                                                'Fim Período',
                                                'Instituição Financeira',
                                                'Taxa Mensal (%)',
                                                'Taxa Anual (%)',
                                            ]
                                            if col in df_daily_beta.columns
                                        ]
                                    ],
                                    width="stretch",
                                    hide_index=True,
                                )
                        else:
                            st.markdown("##### Ranking atual")
                            st.dataframe(
                                df_rank_beta_display,
                                width="stretch",
                                hide_index=True,
                                column_config=ranking_column_config_beta,
                            )
