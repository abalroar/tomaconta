"""Tela Rankings.

Código da tela movido do app1.py sem mudança de lógica. `render` recebe os
globais do app1 (`globals()`); os nomes que a tela usa de lá vêm listados no início.
"""
from io import BytesIO
from typing import Optional
import math
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import re
import streamlit as st
import time


REFERENCIA_BASILEIA = 0.105


def dados_capital_excel(quadro):
    """As coordenadas do gráfico estão em pontos percentuais."""
    saida = quadro.rename(columns={"Diferença vs Média (%)": "Diferença vs Média (p.p.)"})
    for coluna in saida:
        if coluna.endswith("(%)"):
            saida[coluna] = saida[coluna] / 100
    saida["Referência comparativa (%)"] = REFERENCIA_BASILEIA
    return saida


def tabela_indicador(dados, indicador, periodos):
    """O gráfico e a tabela partem da mesma série numérica em unidade de origem."""
    ordem = dados["Instituição"].dropna().unique()
    return (dados.pivot_table(index="Instituição", columns="Período", values=indicador,
                              aggfunc="first", observed=True)
            .reindex(index=ordem, columns=periodos))


def render(api):
    METRIC_ATIVOS_PROBLEMATICOS_CARTEIRA = api["METRIC_ATIVOS_PROBLEMATICOS_CARTEIRA"]
    METRIC_CUSTO_CREDITO = api["METRIC_CUSTO_CREDITO"]
    METRIC_CUSTO_CREDITO_RECEITA = api["METRIC_CUSTO_CREDITO_RECEITA"]
    PERIOD_HELP = api["PERIOD_HELP"]
    RANKINGS_FAMILY_CAPITAL_PREPARED = api["RANKINGS_FAMILY_CAPITAL_PREPARED"]
    VARIAVEIS_PONDERACAO = api["VARIAVEIS_PONDERACAO"]
    VARS_MOEDAS = api["VARS_MOEDAS"]
    _INDICADORES_SOMENTE_ACUM = api["_INDICADORES_SOMENTE_ACUM"]
    _INDICADORES_SOMENTE_TRI = api["_INDICADORES_SOMENTE_TRI"]
    _alias_signature_cache_key = api["_alias_signature_cache_key"]
    _anexar_metricas_derivadas_rankings = api["_anexar_metricas_derivadas_rankings"]
    _build_memoria_calculo_basileia_rankings = api["_build_memoria_calculo_basileia_rankings"]
    _build_memoria_calculo_cet1_rankings = api["_build_memoria_calculo_cet1_rankings"]
    _build_memoria_calculo_roe_ac_rankings = api["_build_memoria_calculo_roe_ac_rankings"]
    _build_memoria_calculo_roe_rankings = api["_build_memoria_calculo_roe_rankings"]
    _cache_version_token = api["_cache_version_token"]
    _calcular_valores_display = api["_calcular_valores_display"]
    _classificar_par_periodos = api["_classificar_par_periodos"]
    _construir_indices_capital_unificados_slice = api["_construir_indices_capital_unificados_slice"]
    _encontrar_bancos_default = api["_encontrar_bancos_default"]
    _formatar_ptbr_memoria_roe = api["_formatar_ptbr_memoria_roe"]
    _garantir_dados_principais = api["_garantir_dados_principais"]
    _gerar_excel_rankings_capital_dados_puros = api["_gerar_excel_rankings_capital_dados_puros"]
    _gerar_excel_rankings_dados_puros = api["_gerar_excel_rankings_dados_puros"]
    _get_rankings_filters_context = api["_get_rankings_filters_context"]
    _get_rankings_pool_period_df = api["_get_rankings_pool_period_df"]
    _get_rankings_source_df = api["_get_rankings_source_df"]
    _indice_periodo_mais_recente = api["_indice_periodo_mais_recente"]
    _is_variavel_percentual = api["_is_variavel_percentual"]
    _obter_top_instituicoes_por_ativo = api["_obter_top_instituicoes_por_ativo"]
    _perf_log = api["_perf_log"]
    _perf_start = api["_perf_start"]
    _periodo_mais_recente = api["_periodo_mais_recente"]
    _popover_exportar = api["_popover_exportar"]
    _rankings_diagnostico_fontes = api["_rankings_diagnostico_fontes"]
    _rankings_principal_cache_disponivel = api["_rankings_principal_cache_disponivel"]
    _resolve_rankings_source_request = api["_resolve_rankings_source_request"]
    _selecionar_valor_delta = api["_selecionar_valor_delta"]
    _timer_render_caption = api["_timer_render_caption"]
    _timer_reset_if_selection_changed = api["_timer_reset_if_selection_changed"]
    _timer_store_elapsed = api["_timer_store_elapsed"]
    calcular_media_ponderada = api["calcular_media_ponderada"]
    carregar_dados_capital = api["carregar_dados_capital"]
    compute_delta = api["compute_delta"]
    formatar_delta_br = api["formatar_delta_br"]
    formatar_monetario_br_auto_reais = api["formatar_monetario_br_auto_reais"]
    formatar_numero_br = api["formatar_numero_br"]
    formatar_percentual_br = api["formatar_percentual_br"]
    formatar_periodo_mm_yyyy = api["formatar_periodo_mm_yyyy"]
    get_axis_format = api["get_axis_format"]
    get_help_text = api["get_help_text"]
    get_label_media = api["get_label_media"]
    obter_cor_banco = api["obter_cor_banco"]
    ordenar_bancos_com_alias = api["ordenar_bancos_com_alias"]
    ordenar_periodos = api["ordenar_periodos"]
    periodo_para_exibicao = api["periodo_para_exibicao"]
    render_module_help = api["render_module_help"]

    timer_box_rankings = st.empty()
    rankings_timer_state_key = "rankings_timer_state"
    rankings_timer_signature = None
    t0_rankings_timer = None

    if _rankings_principal_cache_disponivel() or _garantir_dados_principais("Rankings"):
        # PERF: lightweight context for dropdown population (instant)
        _rankings_ctx = _get_rankings_filters_context(
            _cache_version_token("principal"),
            _alias_signature_cache_key(),
        )
        _rankings_periodos_raw = list(_rankings_ctx.get("periodos_disponiveis", []))

        st.markdown("### Rankings")
        render_module_help("Rankings")
        opcoes_grafico = ["Ranking (barras)", "Deltas (barras)", "Tabela"]
        if st.session_state.get("grafico_rankings_toggle_v2") not in opcoes_grafico:
            st.session_state["grafico_rankings_toggle_v2"] = opcoes_grafico[0]
        grafico_escolhido = st.radio(
            "Gráfico",
            opcoes_grafico,
            key="grafico_rankings_toggle_v2",
            index=0,
            horizontal=True
        )
        if grafico_escolhido.startswith("Ranking"):
            grafico_base = "Ranking"
        elif grafico_escolhido == "Tabela":
            grafico_base = "Tabela"
        else:
            grafico_base = "Deltas (antes e depois)"

        indicadores_config = {
            'Ativo Total': ['Ativo Total'],
            'Carteira de Crédito*': ['Carteira de Crédito*', 'Carteira de Crédito Bruta', 'Carteira de Crédito'],
            METRIC_CUSTO_CREDITO: [METRIC_CUSTO_CREDITO],
            METRIC_CUSTO_CREDITO_RECEITA: [METRIC_CUSTO_CREDITO_RECEITA],
            METRIC_ATIVOS_PROBLEMATICOS_CARTEIRA: [METRIC_ATIVOS_PROBLEMATICOS_CARTEIRA],
            'Core Funding*': ['Core Funding*', 'Core Funding', 'Captações'],
            'Patrimônio Líquido': ['Patrimônio Líquido'],
            'Índice de Capital Principal (CET1)': ['Índice de Capital Principal (CET1)', 'Índice de Capital Principal'],
            'Índice de Capital T1 (%)': ['Índice de Capital T1 (%)', 'Índice de Capital T1', 'Índice de Capital Nível I', 'Índice Capital Nível I', 'Índice de Capital Nivel I', 'Índice Capital T1'],
            'Índice de Basileia Total (%)': ['Índice de Basileia Total (%)', 'Índice de Basileia', 'Índice de Basileia Total'],
            'Lucro Líquido Acumulado YTD': ['Lucro Líquido Acumulado YTD'],
            'Lucro Líquido Trimestral': ['Lucro Líquido Trimestral'],
            'ROE Trim. Anualizado (%)': ['ROE trimestral anualizado (%)', 'ROE Trim. Anualizado (%)', 'ROE Trimestral An. (%)'],
            'ROE Ac. Anualizado (%)': ['ROE Ac. Anualizado (%)', 'ROE Ac. YTD an. (%)'],
        }

        # PERF: all indicators available after enrichment (normalizar_indicadores_rankings)
        indicadores_disponiveis = {label: colunas[0] for label, colunas in indicadores_config.items()}

        if not _rankings_periodos_raw:
            st.warning("nenhum período disponível nos dados atuais.")
        else:
            periodos = ordenar_periodos(_rankings_periodos_raw, reverso=True)
            periodos_disponiveis = periodos
            ordem_prioritaria = [
                'Ativo Total',
                'Carteira de Crédito*',
                METRIC_CUSTO_CREDITO,
                METRIC_CUSTO_CREDITO_RECEITA,
                METRIC_ATIVOS_PROBLEMATICOS_CARTEIRA,
                'Core Funding*',
                'Patrimônio Líquido',
                'Índice de Capital Principal (CET1)',
                'Índice de Capital T1 (%)',
                'Índice de Basileia Total (%)',
                'Lucro Líquido Acumulado YTD',
                'Lucro Líquido Trimestral',
                'ROE Trim. Anualizado (%)',
                'ROE Ac. Anualizado (%)',
            ]
            indicadores_ordenados = [i for i in ordem_prioritaria if i in indicadores_disponiveis]
            indicadores_restantes = [i for i in indicadores_disponiveis.keys() if i not in indicadores_ordenados]
            indicadores_ordenados.extend(indicadores_restantes)

            # Mini-glossário para popovers inline nos Rankings
            _RANKINGS_GLOSSARIO = {label: get_help_text(label) for label in (
                'Ativo Total',
                'Carteira de Crédito*',
                METRIC_CUSTO_CREDITO,
                METRIC_CUSTO_CREDITO_RECEITA,
                METRIC_ATIVOS_PROBLEMATICOS_CARTEIRA,
                'Core Funding*',
                'Patrimônio Líquido',
                'Índice de Capital Principal (CET1)',
                'Índice de Capital T1 (%)',
                'Índice de Basileia Total (%)',
                'Lucro Líquido Acumulado YTD',
                'Lucro Líquido Trimestral',
                'ROE Trim. Anualizado (%)',
                'ROE Ac. Anualizado (%)',
            )}

            col_periodo, col_indicador = st.columns([1.2, 1.9])
            with col_periodo:
                periodo_default_rank = _periodo_mais_recente(periodos)
                periodo_resumo = st.multiselect(
                    "Períodos",
                    periodos,
                    default=[periodo_default_rank] if periodo_default_rank else [],
                    key="periodos_resumo_v2",
                    format_func=periodo_para_exibicao,
                    help=PERIOD_HELP,
                )
                if not periodo_resumo:
                    periodo_resumo = [periodo_default_rank] if periodo_default_rank else []
            with col_indicador:
                _indicador_atual = st.session_state.get("indicador_resumo")
                if _indicador_atual not in indicadores_ordenados and indicadores_ordenados:
                    _indicador_atual = indicadores_ordenados[0]
                indicador_label = st.selectbox(
                    "Indicador",
                    indicadores_ordenados,
                    key="indicador_resumo",
                    # A definição fica no (i) do seletor, e não numa legenda repetida abaixo dele.
                    help=_RANKINGS_GLOSSARIO.get(_indicador_atual) or "Definição no Glossário.",
                )
            coluna_peso_resumo = None
            tipo_media_label = "Média simples"
            modo_ordenacao = "Ordenar por valor"
            periodo_pool_ref = periodo_resumo[0] if periodo_resumo else None

            # PERF: bank list from a per-period parquet slice; fallback preserves legacy session cache.
            _df_periodo_raw = _get_rankings_pool_period_df(
                _cache_version_token("principal"),
                _alias_signature_cache_key(),
                periodo_pool_ref,
            )
            if _df_periodo_raw is None or _df_periodo_raw.empty:
                _dados_periodos_raw = st.session_state.get('dados_periodos', {})
                _df_periodo_raw = _dados_periodos_raw.get(periodo_pool_ref, pd.DataFrame()) if periodo_pool_ref else pd.DataFrame()
            if _df_periodo_raw is not None and not _df_periodo_raw.empty and "Instituição" in _df_periodo_raw.columns:
                bancos_todos = _df_periodo_raw['Instituição'].dropna().unique().tolist()
            else:
                bancos_todos = []
            if indicador_label in RANKINGS_FAMILY_CAPITAL_PREPARED and periodo_pool_ref:
                df_capital_ctx = _construir_indices_capital_unificados_slice(
                    _cache_version_token("capital"),
                    _alias_signature_cache_key(),
                    (str(periodo_pool_ref),),
                )
                if df_capital_ctx is not None and not df_capital_ctx.empty and "Instituição" in df_capital_ctx.columns:
                    bancos_todos = list(dict.fromkeys(
                        list(bancos_todos)
                        + df_capital_ctx["Instituição"].dropna().astype(str).unique().tolist()
                    ))
            dict_aliases = st.session_state.get('dict_aliases', {})
            bancos_todos = ordenar_bancos_com_alias(bancos_todos, dict_aliases)

            indicador_col = indicadores_disponiveis[indicador_label]

            _default_bancos_rank = _encontrar_bancos_default(bancos_todos)
            col_pool, col_bancos, col_ordem = st.columns([1.1, 2.2, 1.2])
            with col_pool:
                pool_base = st.selectbox(
                    "Grupo base",
                    ["Top 5", "Top 10", "Top 20", "Manual"],
                    index=1,
                    key="ranking_pool_base_v2"
                )
                top_map = {"Top 5": 5, "Top 10": 10, "Top 20": 20}
                bancos_pool = _obter_top_instituicoes_por_ativo(_df_periodo_raw, top_map.get(pool_base, 0)) if pool_base != "Manual" else []
            with col_bancos:
                bancos_manualmente_adicionados = st.multiselect(
                    "Adicionar instituições (manual)",
                    bancos_todos,
                    default=[] if pool_base != "Manual" else _default_bancos_rank,
                    key="bancos_resumo_v2",
                    max_selections=40,
                    placeholder="Escolha instituições",
                )
                bancos_selecionados = list(dict.fromkeys((bancos_pool or []) + (bancos_manualmente_adicionados or [])))
                if len(bancos_selecionados) > 5 and len(periodo_resumo) > 4:
                    st.warning("com mais de 5 IFs, limite de 4 períodos aplicado para legibilidade.")
                    periodo_resumo = periodo_resumo[:4]
            with col_ordem:
                direcao_top = st.radio(
                    "Ordem",
                    ["Maior → Menor", "Menor → Maior"],
                    horizontal=True,
                    key="ordem_resumo"
                )
                from utils.ui_polish import render_rankings_data_labels_toggle
                mostrar_data_labels = render_rankings_data_labels_toggle(indicador_label)

            periodo_tabela_resolvido = st.session_state.get("periodo_tabela_v1")
            if periodo_tabela_resolvido not in periodos:
                periodo_tabela_resolvido = _periodo_mais_recente(periodos)
            modo_tabela_resolvido = st.session_state.get("modo_tabela_v1", "Trimestral")
            if modo_tabela_resolvido not in {"Trimestral", "Acumulado"}:
                modo_tabela_resolvido = "Trimestral"
            rankings_source_request = _resolve_rankings_source_request(
                grafico_base,
                indicador_label,
                periodo_resumo,
                periodo_tabela=periodo_tabela_resolvido,
                modo_tabela=modo_tabela_resolvido,
            )
            if rankings_source_request["needs_capital"]:
                carregar_dados_capital()

            rankings_timer_signature = (
                grafico_base,
                indicador_label,
                tuple(periodo_resumo),
                tuple(bancos_selecionados),
                direcao_top,
                bool(mostrar_data_labels),
                pool_base,
                periodo_tabela_resolvido if grafico_base == "Tabela" else None,
                modo_tabela_resolvido if grafico_base == "Tabela" else None,
            )
            _timer_reset_if_selection_changed(rankings_timer_state_key, rankings_timer_signature)
            _timer_render_caption(
                rankings_timer_state_key,
                timer_box_rankings,
                "Tempo de carregamento da aba Rankings",
            )
            t0_rankings_timer = time.perf_counter()

            # PERF: deferred load — enriched DataFrame with period filter
            _perf_start("rankings_base_df")
            _periodos_rankings_filter = rankings_source_request["periodos_filter"]
            _perf_start(rankings_source_request["perf_label"])
            df = _get_rankings_source_df(
                _cache_version_token("principal"),
                _cache_version_token("capital"),
                _alias_signature_cache_key(),
                rankings_source_request["source_kind"],
                periodos_filter=_periodos_rankings_filter,
                curated_token=_cache_version_token("critical_screens"),
            )
            print(_perf_log(rankings_source_request["perf_label"]))
            if rankings_source_request.get("needs_derived"):
                _perf_start("rankings_derived_merge")
                df = _anexar_metricas_derivadas_rankings(
                    df,
                    _periodos_rankings_filter,
                    rankings_source_request.get("metricas_derivadas"),
                )
                print(_perf_log("rankings_derived_merge"))
            print(_perf_log("rankings_base_df"))

            # Contrato de vazio: a fonte pode devolver DataFrame sem schema quando o
            # cache não carrega ou quando o período pedido não existe no dataset. Sem
            # esta guarda a aba quebrava com KeyError: 'Período'.
            if df is None or df.empty or "Período" not in getattr(df, "columns", []):
                _periodos_pedidos = ", ".join(
                    periodo_para_exibicao(p) for p in (_periodos_rankings_filter or ())
                ) or "—"
                st.error(
                    f"não foi possível montar a base de **{indicador_label}** para {_periodos_pedidos}."
                )
                st.caption(
                    "O cache `principal` não retornou dados para esse recorte. "
                    "Verifique em **Atualizar Base** se o cache está íntegro "
                    "(≈62 mil registros e 45 períodos) e reprocesse se necessário."
                )
                _rankings_diag = _rankings_diagnostico_fontes(_periodos_rankings_filter)
                if _rankings_diag:
                    with st.expander("Diagnóstico das fontes", expanded=False):
                        st.dataframe(_rankings_diag, width="stretch", hide_index=True)
                st.stop()

            # Re-resolve indicator column after enrichment (handles column name variants)
            for label, colunas in indicadores_config.items():
                coluna_valida = next((col for col in colunas if col in df.columns), None)
                if coluna_valida:
                    indicadores_disponiveis[label] = coluna_valida
            indicador_col = indicadores_disponiveis.get(indicador_label, indicador_col)

            periodo_resumo_base = periodo_pool_ref
            df_periodo = df[df['Período'] == periodo_pool_ref].copy() if periodo_pool_ref else pd.DataFrame()

            format_info = get_axis_format(indicador_col)
            if indicador_label == "Índice de Capital Principal (CET1)":
                format_info = {**format_info, 'tickformat': '.2f'}

            paleta_itau_bba = ["#1A1A1A", "#EE7203", "#6D6E71", "#B0B0B0", "#D9C8A9"]
            cor_unica_cross_section = "#1A1A1A"


            def _formatar_br(valor: float, casas: int, sufixo: str = "", incluir_sinal: bool = False) -> str:
                if valor is None or pd.isna(valor):
                    return "N/D"
                base = f"{float(valor):+,.{casas}f}" if incluir_sinal else f"{float(valor):,.{casas}f}"
                base = base.replace(",", "X").replace(".", ",").replace("X", ".")
                return f"{base}{sufixo}"

            def _formatar_monetario_escala_individual(valor: float, incluir_sinal: bool = False) -> str:
                if valor is None or pd.isna(valor):
                    return "N/D"
                valor_f = float(valor)
                abs_val = abs(valor_f)
                sinal = ""
                if incluir_sinal:
                    sinal = "+" if valor_f > 0 else ("-" if valor_f < 0 else "")
                elif valor_f < 0:
                    sinal = "-"

                if abs_val >= 1_000_000_000_000:
                    numero = _formatar_br(abs_val / 1_000_000_000_000, 1)
                    return f"{sinal}R$ {numero} tri"
                if abs_val >= 1_000_000_000:
                    numero = _formatar_br(abs_val / 1_000_000_000, 1)
                    return f"{sinal}R$ {numero} bi"
                if abs_val >= 1_000_000:
                    numero = _formatar_br(abs_val / 1_000_000, 0)
                    return f"{sinal}R$ {numero} MM"
                if abs_val >= 1_000:
                    numero = _formatar_br(abs_val / 1_000, 1)
                    return f"{sinal}R$ {numero} mil"
                numero = _formatar_br(abs_val, 0)
                return f"{sinal}R$ {numero}"

            def _formatar_valor_ranking(valor: float, variavel_ref: str, valores_contexto: Optional[list[float]] = None, incluir_sinal: bool = False) -> str:
                if valor is None or pd.isna(valor):
                    return "N/D"
                if _is_variavel_percentual(variavel_ref):
                    valor_display = _calcular_valores_display(
                        pd.Series([valor]),
                        variavel_ref,
                        get_axis_format(variavel_ref),
                    ).iloc[0]
                    return _formatar_br(valor_display, 2, "%", incluir_sinal=incluir_sinal)
                if variavel_ref in VARS_MOEDAS:
                    return _formatar_monetario_escala_individual(float(valor), incluir_sinal=incluir_sinal)
                return _formatar_br(valor, 2, incluir_sinal=incluir_sinal)

            def _usar_escala_dinamica_memoria(indicador_ref: str | None, coluna_ref: str | None = None) -> bool:
                texto = " ".join([str(indicador_ref or ""), str(coluna_ref or "")]).lower()
                if not texto:
                    return False
                alvos = (
                    "ativo total",
                    "carteira de crédito",
                    "crowdfunding",
                    "patrimônio líquido",
                    "lucro líquido acumulado ytd",
                    "lucro líquido trimestral",
                    "roe ac. anualizado",
                    "roe acumulado anualizado",
                    "roi ac anualizado",
                )
                return any(chave in texto for chave in alvos)

            def formatar_numero(valor, fmt_info, incluir_sinal=False, variavel_ref: Optional[str] = None):
                if valor is None or pd.isna(valor):
                    return "N/D"
                try:
                    valor_display = float(valor)
                except Exception:
                    return "N/D"
                if variavel_ref:
                    return _formatar_valor_ranking(valor_display, variavel_ref, [valor_display], incluir_sinal=incluir_sinal)
                valor_formatado = format(valor_display, fmt_info['tickformat'])
                if incluir_sinal and valor_display > 0:
                    valor_formatado = f"+{valor_formatado}"
                valor_formatado = valor_formatado.replace(",", "X").replace(".", ",").replace("X", ".")
                return f"{valor_formatado}{fmt_info['ticksuffix']}"

            def _renderizar_memoria_roe_rankings(
                df_base_rankings: pd.DataFrame,
                bancos_alvo: list[str],
                periodos_alvo: list[str],
                indicador_atual: str,
            ) -> None:
                if indicador_atual != "ROE Trim. Anualizado (%)":
                    return
                if not bancos_alvo or not periodos_alvo:
                    return

                df_memoria = _build_memoria_calculo_roe_rankings(df_base_rankings, bancos_alvo, periodos_alvo)
                if df_memoria.empty:
                    st.info("memória de cálculo indisponível para os filtros atuais.")
                    return

                ordem_componentes = [
                    "LL acumulado YTD (R$)",
                    "LL trimestral (R$)",
                    "LL trimestral × 4 (R$)",
                    "PL data-base (R$)",
                    "PL dez/anterior (R$)",
                    "PL médio (R$)",
                    "= (LL trim × 4) / PL médio",
                ]

                with st.expander("Memória de cálculo — ROE Trim. Anualizado (%)", expanded=False):
                    _mem_tabs = st.tabs(bancos_alvo)
                    for _mem_tab, banco in zip(_mem_tabs, bancos_alvo):
                        with _mem_tab:
                            df_inst = df_memoria[df_memoria["Instituição"] == banco].copy()
                            if df_inst.empty:
                                st.caption("sem dados para esta instituição nos períodos selecionados.")
                                continue

                            pivot = (
                                df_inst.pivot_table(
                                    index="componente",
                                    columns="Período",
                                    values="valor",
                                    aggfunc="first",
                                )
                                .reindex(ordem_componentes)
                                .reset_index()
                            )
                            colunas_periodo = [p for p in periodos_alvo if p in pivot.columns]
                            mapa_periodos = {p: formatar_periodo_mm_yyyy(p) for p in colunas_periodo}
                            pivot = pivot.rename(columns=mapa_periodos)
                            colunas_fmt = [mapa_periodos[p] for p in colunas_periodo]

                            for col_fmt in colunas_fmt:
                                pivot[col_fmt] = pivot.apply(
                                    lambda row: _formatar_ptbr_memoria_roe(
                                        row[col_fmt],
                                        "percentual" if row["componente"] == "= (LL trim × 4) / PL médio" else "monetario",
                                    ),
                                    axis=1,
                                )

                            linhas_negativas = set(
                                df_inst[
                                    (df_inst["componente"] == "LL trimestral (R$)")
                                    & (pd.to_numeric(df_inst["valor"], errors="coerce") < 0)
                                ]["Período"].tolist()
                            )
                            colunas_negativas = {mapa_periodos[p] for p in linhas_negativas if p in mapa_periodos}

                            def _style_memoria_row(row):
                                estilos = [""] * len(row)
                                componente = row.iloc[0]
                                for i, col in enumerate(row.index):
                                    if col == "componente":
                                        if componente == "= (LL trim × 4) / PL médio":
                                            estilos[i] = "font-family: monospace; color: #666666; border-bottom: 2px solid #D9D9D9;"
                                        else:
                                            estilos[i] = "padding-left: 24px; font-style: italic; color: #666666; background-color: #f7f7f7;"
                                        continue
                                    valor_txt = row[col]
                                    style_parts = []
                                    if isinstance(valor_txt, str) and valor_txt.startswith("-"):
                                        style_parts.append("color: #B42318;")
                                    if componente == "LL trimestral (R$)" and col in colunas_negativas:
                                        style_parts.append("background-color: #FFF4CE;")
                                    if componente == "= (LL trim × 4) / PL médio":
                                        style_parts.append("font-weight: 600;")
                                        style_parts.append("border-bottom: 2px solid #D9D9D9;")
                                    elif not style_parts:
                                        style_parts.append("background-color: #f7f7f7;")
                                    estilos[i] = " ".join(style_parts)
                                return estilos

                            st.dataframe(
                                pivot.style.apply(_style_memoria_row, axis=1),
                                width="stretch",
                                hide_index=True,
                            )

                            st.caption("= (LL trim × 4) / PL médio")

            def _renderizar_memoria_detalhada_pivot(
                df_memoria: pd.DataFrame,
                bancos_alvo: list[str],
                periodos_alvo: list[str],
                titulo: str,
                ordem_componentes: list[str],
                componente_formula: str,
                componente_fator: str | None = None,
            ) -> None:
                """Renderiza memória de cálculo detalhada no formato pivot (componente × período).

                Mesmo padrão visual do ROE Trim. Anualizado.
                """
                with st.expander(f"Memória de cálculo — {titulo}", expanded=False):
                    _mem_tabs = st.tabs(bancos_alvo)
                    for _mem_tab, banco in zip(_mem_tabs, bancos_alvo):
                        with _mem_tab:
                            df_inst = df_memoria[df_memoria["Instituição"] == banco].copy()
                            if df_inst.empty:
                                st.caption("sem dados para esta instituição nos períodos selecionados.")
                                continue

                            pivot = (
                                df_inst.pivot_table(
                                    index="componente",
                                    columns="Período",
                                    values="valor",
                                    aggfunc="first",
                                )
                                .reindex(ordem_componentes)
                                .reset_index()
                            )
                            colunas_periodo = [p for p in periodos_alvo if p in pivot.columns]
                            mapa_periodos = {p: formatar_periodo_mm_yyyy(p) for p in colunas_periodo}
                            pivot = pivot.rename(columns=mapa_periodos)
                            colunas_fmt = [mapa_periodos[p] for p in colunas_periodo]

                            _comp_formula = componente_formula
                            _comp_fator = componente_fator

                            for col_fmt in colunas_fmt:
                                pivot[col_fmt] = pivot.apply(
                                    lambda row, _cf=col_fmt: (
                                        _formatar_ptbr_memoria_roe(row[_cf], "percentual")
                                        if row["componente"] == _comp_formula
                                        else (
                                            f"{float(row[_cf]):.2f}×".replace(".", ",")
                                            if _comp_fator and row["componente"] == _comp_fator and pd.notna(row[_cf])
                                            else _formatar_ptbr_memoria_roe(row[_cf], "monetario")
                                        )
                                    ),
                                    axis=1,
                                )

                            def _style_memoria_detail(row):
                                estilos = [""] * len(row)
                                componente = row.iloc[0]
                                for i, col in enumerate(row.index):
                                    if col == "componente":
                                        if componente == _comp_formula:
                                            estilos[i] = "font-family: monospace; color: #666666; border-bottom: 2px solid #D9D9D9;"
                                        else:
                                            estilos[i] = "padding-left: 24px; font-style: italic; color: #666666; background-color: #f7f7f7;"
                                        continue
                                    valor_txt = row[col]
                                    style_parts = []
                                    if isinstance(valor_txt, str) and valor_txt.startswith("-"):
                                        style_parts.append("color: #B42318;")
                                    if componente == _comp_formula:
                                        style_parts.append("font-weight: 600;")
                                        style_parts.append("border-bottom: 2px solid #D9D9D9;")
                                    elif not style_parts:
                                        style_parts.append("background-color: #f7f7f7;")
                                    estilos[i] = " ".join(style_parts)
                                return estilos

                            st.dataframe(
                                pivot.style.apply(_style_memoria_detail, axis=1),
                                width="stretch",
                                hide_index=True,
                            )

                            st.caption(componente_formula)

            def _renderizar_memoria_indicador_rankings(
                df_base_rankings: pd.DataFrame,
                bancos_alvo: list[str],
                periodos_alvo: list[str],
                indicador_atual: str,
                coluna_indicador: str,
                mapa_glossario: dict[str, str],
            ) -> None:
                if not bancos_alvo or not periodos_alvo:
                    return

                # --- Indicadores com memória detalhada (pivot componente × período) ---

                if indicador_atual == "Índice de Capital Principal (CET1)":
                    df_memoria = _build_memoria_calculo_cet1_rankings(df_base_rankings, bancos_alvo, periodos_alvo)
                    if not df_memoria.empty:
                        _renderizar_memoria_detalhada_pivot(
                            df_memoria, bancos_alvo, periodos_alvo,
                            titulo=indicador_atual,
                            ordem_componentes=[
                                "Capital Principal (R$ MM)",
                                "RWA Total (R$ MM)",
                                "= Capital Principal ÷ RWA Total",
                            ],
                            componente_formula="= Capital Principal ÷ RWA Total",
                        )
                        return

                if indicador_atual == "Índice de Basileia Total (%)":
                    df_memoria = _build_memoria_calculo_basileia_rankings(df_base_rankings, bancos_alvo, periodos_alvo)
                    if not df_memoria.empty:
                        _renderizar_memoria_detalhada_pivot(
                            df_memoria, bancos_alvo, periodos_alvo,
                            titulo=indicador_atual,
                            ordem_componentes=[
                                "Capital Principal (R$ MM)",
                                "Capital Complementar (R$ MM)",
                                "Capital Nível II (R$ MM)",
                                "PR informado ou recomposto (R$ MM)",
                                "RWA Total (R$ MM)",
                                "= PR ÷ RWA Total ou índice publicado",
                            ],
                            componente_formula="= PR ÷ RWA Total ou índice publicado",
                        )
                        return

                if indicador_atual == "ROE Ac. Anualizado (%)":
                    df_memoria = _build_memoria_calculo_roe_ac_rankings(df_base_rankings, bancos_alvo, periodos_alvo)
                    if not df_memoria.empty:
                        _renderizar_memoria_detalhada_pivot(
                            df_memoria, bancos_alvo, periodos_alvo,
                            titulo=indicador_atual,
                            ordem_componentes=[
                                "LL acumulado YTD (R$)",
                                "Fator de anualização",
                                "LL YTD × fator (R$)",
                                "PL data-base (R$)",
                                "PL dez/anterior (R$)",
                                "PL médio (R$)",
                                "= (LL YTD × fator) / PL médio",
                            ],
                            componente_formula="= (LL YTD × fator) / PL médio",
                            componente_fator="Fator de anualização",
                        )
                        return

                # --- Fallback: indicadores simples (valor final + regra) ---
                df_mem = df_base_rankings[
                    (df_base_rankings["Instituição"].isin(bancos_alvo))
                    & (df_base_rankings["Período"].isin(periodos_alvo))
                ].copy()
                if df_mem.empty or coluna_indicador not in df_mem.columns:
                    return

                with st.expander(f"Memória de cálculo — {indicador_atual}", expanded=False):
                    tabs_mem = st.tabs(bancos_alvo)
                    for aba_mem, banco_mem in zip(tabs_mem, bancos_alvo):
                        with aba_mem:
                            rec = df_mem[df_mem["Instituição"] == banco_mem][["Período", coluna_indicador]].copy()
                            if rec.empty:
                                st.caption("sem dados para esta instituição nos períodos selecionados.")
                                continue
                            rec["valor_num"] = pd.to_numeric(rec[coluna_indicador], errors="coerce")
                            valores_ctx = rec["valor_num"].dropna().tolist()
                            usar_escala_dinamica = _usar_escala_dinamica_memoria(indicador_atual, coluna_indicador)
                            rec["valor_formatado"] = rec["valor_num"].apply(
                                lambda v: (
                                    _formatar_ptbr_memoria_roe(v, "monetario")
                                    if usar_escala_dinamica
                                    else _formatar_valor_ranking(v, coluna_indicador, valores_ctx)
                                )
                            )
                            rec["Período"] = rec["Período"].map(formatar_periodo_mm_yyyy)
                            rec["Passo"] = "Valor final do indicador"
                            rec["Regra"] = mapa_glossario.get(indicador_atual, "Regra não disponível.")
                            st.dataframe(
                                rec[["Período", "Passo", "valor_formatado", "Regra"]].rename(
                                    columns={"valor_formatado": "Valor"}
                                ),
                                width="stretch",
                                hide_index=True,
                            )

            def _renderizar_memoria_delta_rankings(
                dados_delta: list[dict],
                indicador_atual: str,
                periodo_inicial: str,
                periodo_subsequente: str,
                coluna_variavel_delta: str | None = None,
            ) -> None:
                if not dados_delta:
                    return
                bancos_delta = [d.get("instituicao") for d in dados_delta if d.get("instituicao")]
                if not bancos_delta:
                    return
                _col_ref = coluna_variavel_delta or indicador_col
                with st.expander(f"Memória de cálculo — Deltas ({indicador_atual})", expanded=False):
                    tabs_delta = st.tabs(bancos_delta)
                    for tab_delta, banco_delta in zip(tabs_delta, bancos_delta):
                        with tab_delta:
                            linha = next((d for d in dados_delta if d.get("instituicao") == banco_delta), None)
                            if not linha:
                                st.caption("sem dados para esta instituição.")
                                continue
                            mem_df = pd.DataFrame(
                                [
                                    {"Passo": f"Valor {formatar_periodo_mm_yyyy(periodo_inicial)}", "Valor": linha.get("valor_ini")},
                                    {"Passo": f"Valor {formatar_periodo_mm_yyyy(periodo_subsequente)}", "Valor": linha.get("valor_sub")},
                                    {"Passo": "Δ absoluto", "Valor": linha.get("delta_texto")},
                                    {"Passo": "Δ %", "Valor": linha.get("variacao_texto")},
                                ]
                            )
                            usar_escala_dinamica = _usar_escala_dinamica_memoria(indicador_atual, _col_ref)
                            mem_df["Valor"] = mem_df["Valor"].apply(
                                lambda v: (
                                    _formatar_ptbr_memoria_roe(v, "monetario")
                                    if (usar_escala_dinamica and isinstance(v, (int, float, np.number)))
                                    else (_formatar_valor_ranking(v, _col_ref) if isinstance(v, (int, float, np.number)) else v)
                                )
                            )
                            st.dataframe(mem_df, width="stretch", hide_index=True)

            def _adicionar_labels_basileia_v2(
                fig: go.Figure,
                df_labels: pd.DataFrame,
                periodo_ref: str | None = None,
                mostrar_cet1: bool = True,
                mostrar_total: bool = True,
            ) -> None:
                """Data labels em trilhos fixos para CET1/AT1/T2/Total no gráfico empilhado."""
                if df_labels.empty:
                    return

                label_size = 12

                for _, row in df_labels.iterrows():
                    inst = row.get("Instituição")
                    cet1 = pd.to_numeric(row.get("CET1 (%)"), errors="coerce")
                    at1 = pd.to_numeric(row.get("AT1 (%)"), errors="coerce")
                    t2 = pd.to_numeric(row.get("T2 (%)"), errors="coerce")
                    total = pd.to_numeric(row.get("Índice de Basileia Total (%)"), errors="coerce")
                    if pd.isna(inst) or any(pd.isna(v) for v in (cet1, at1, t2, total)):
                        continue

                    if mostrar_cet1:
                        # CET1 — label no centro do segmento (barra laranja)
                        fig.add_annotation(
                            x=inst,
                            y=float(cet1) / 2,
                            text=_formatar_br(cet1, 1, "%"),
                            showarrow=False,
                            font=dict(size=label_size, color="#FFFFFF"),
                            xanchor="center",
                            yanchor="middle",
                        )

                        # AT1 — label no centro do segmento
                        fig.add_annotation(
                            x=inst,
                            y=float(cet1) + (float(at1) / 2),
                            text=_formatar_br(at1, 1, "%"),
                            showarrow=False,
                            font=dict(size=label_size, color="#FFFFFF"),
                            xanchor="center",
                            yanchor="middle",
                        )

                        # T2 — label acima da barra (topo do segmento T2)
                        fig.add_annotation(
                            x=inst,
                            y=float(cet1) + float(at1) + float(t2),
                            text=_formatar_br(t2, 1, "%"),
                            showarrow=False,
                            font=dict(size=label_size, color="#2C2C2A"),
                            yshift=18,
                            xanchor="center",
                            yanchor="bottom",
                        )

                    if mostrar_total:
                        # Total — label acima do T2, no topo da barra
                        fig.add_annotation(
                            x=inst,
                            y=float(total),
                            text=f"<b>{_formatar_br(total, 1, '%')}</b>",
                            showarrow=False,
                            font=dict(size=label_size, color="#185FA5"),
                            yshift=38,
                            xanchor="center",
                            yanchor="bottom",
                            name=(periodo_ref or ""),
                        )

            def _resolver_componente_topo_basileia(row: pd.Series) -> str:
                for componente in ("T2 (%)", "AT1 (%)", "CET1 (%)"):
                    valor = pd.to_numeric(pd.Series([row.get(componente)]), errors="coerce").iloc[0]
                    if pd.notna(valor) and abs(float(valor)) > 1e-9:
                        return componente
                return "CET1 (%)"

            def _configurar_labels_basileia_comparativo(
                trace: go.Bar,
                df_comp: pd.DataFrame,
                componente: str,
                mostrar_total: bool,
            ) -> None:
                """Usa labels nativos do trace para respeitar o offset dos períodos no comparativo."""
                if df_comp.empty:
                    trace.text = None
                    trace.textposition = "none"
                    return

                if not mostrar_total:
                    trace.text = None
                    trace.textposition = "none"
                    return

                textos = []
                for _, row in df_comp.iterrows():
                    topo = _resolver_componente_topo_basileia(row)
                    total = pd.to_numeric(pd.Series([row.get("Índice de Basileia Total (%)")]), errors="coerce").iloc[0]
                    if topo == componente and pd.notna(total):
                        textos.append(_formatar_br(total, 1, "%"))
                    else:
                        textos.append("")

                trace.text = textos
                trace.texttemplate = "%{text}"
                trace.textposition = "outside"
                trace.textfont = dict(size=12, color="#185FA5")

            if bancos_selecionados:
                df_selecionado = df_periodo[df_periodo['Instituição'].isin(bancos_selecionados)].copy()
            else:
                df_selecionado = pd.DataFrame()

            if indicador_col in df_selecionado.columns:
                df_selecionado = df_selecionado.dropna(subset=[indicador_col])
            else:
                df_selecionado = pd.DataFrame()

            if grafico_base == "Ranking":
                if indicador_label == "Índice de Basileia Total (%)":
                    periodos_capital = periodo_resumo if len(periodo_resumo) > 1 else [periodo_resumo_base]
                    df_periodo_cap = df[
                        df["Período"].isin(periodos_capital)
                    ].copy() if "Período" in df.columns else pd.DataFrame()

                    if df_periodo_cap.empty:
                        st.info("dados de capital não disponíveis para o ranking.")
                    else:
                        componentes = ["CET1 (%)", "AT1 (%)", "T2 (%)"]
                        total_capital = "Índice de Basileia Total (%)"
                        df_periodo_cap[componentes + [total_capital]] *= 100

                        if not df_periodo_cap.empty:
                            colunas_peso_possiveis = [v for v in VARIAVEIS_PONDERACAO.values() if v is not None]
                            colunas_peso = ['Instituição'] + colunas_peso_possiveis
                            colunas_disponiveis = [c for c in colunas_peso if c in df_periodo.columns]
                            if len(colunas_disponiveis) > 1:
                                df_peso = df_periodo[colunas_disponiveis].drop_duplicates(subset=['Instituição'])
                                df_periodo_cap = df_periodo_cap.merge(df_peso, on='Instituição', how='left')

                        ordenar_asc = direcao_top == "Menor → Maior"
                        if bancos_selecionados:
                            df_selecionado_cap = df_periodo_cap[
                                df_periodo_cap['Instituição'].isin(bancos_selecionados)
                            ].copy()
                        else:
                            df_selecionado_cap = pd.DataFrame()

                        bancos_com_dado_capital = set(
                            df_selecionado_cap.loc[
                                pd.to_numeric(df_selecionado_cap.get('Índice de Basileia Total (%)'), errors='coerce').notna(),
                                'Instituição',
                            ].dropna().astype(str).tolist()
                        )
                        bancos_sem_dado_capital = [
                            banco for banco in bancos_selecionados if str(banco) not in bancos_com_dado_capital
                        ]
                        df_selecionado_cap = df_selecionado_cap.dropna(subset=['Índice de Basileia Total (%)'])

                        if df_selecionado_cap.empty:
                            st.info("selecione instituições ou ajuste os filtros para visualizar o ranking.")
                        else:
                            if bancos_sem_dado_capital:
                                bancos_sem_dado_capital_txt = ", ".join(bancos_sem_dado_capital[:8])
                                if len(bancos_sem_dado_capital) > 8:
                                    bancos_sem_dado_capital_txt += f" e mais {len(bancos_sem_dado_capital) - 8}"
                                st.caption(
                                    "Instituições omitidas do ranking de capital por ausência do indicador nos períodos "
                                    f"selecionados: {bancos_sem_dado_capital_txt}."
                                )
                            comparar_periodos_basileia = len(periodo_resumo) > 1
                            if comparar_periodos_basileia:
                                ordem_base = (
                                    df_selecionado_cap[df_selecionado_cap["Período"] == periodo_resumo_base]
                                    .sort_values(
                                        "Índice de Basileia Total (%)",
                                        ascending=ordenar_asc
                                    )["Instituição"]
                                    .tolist()
                                )
                                if not ordem_base and bancos_selecionados:
                                    ordem_base = bancos_selecionados
                                if ordem_base:
                                    df_selecionado_cap["Instituição"] = pd.Categorical(
                                        df_selecionado_cap["Instituição"], categories=ordem_base, ordered=True
                                    )
                                    df_selecionado_cap = df_selecionado_cap.sort_values(["Instituição", "Período"])
                            else:
                                if modo_ordenacao == "Ordenar por valor":
                                    df_selecionado_cap = df_selecionado_cap.sort_values(
                                        'Índice de Basileia Total (%)', ascending=ordenar_asc
                                    )
                                elif bancos_selecionados:
                                    ordem = bancos_selecionados
                                    df_selecionado_cap['ordem'] = pd.Categorical(
                                        df_selecionado_cap['Instituição'], categories=ordem, ordered=True
                                    )
                                    df_selecionado_cap = df_selecionado_cap.sort_values('ordem')

                            media_basileia = calcular_media_ponderada(
                                df_selecionado_cap, 'Índice de Basileia Total (%)', coluna_peso_resumo
                            )
                            media_sfn_basileia = (
                                df_periodo_cap['Índice de Basileia Total (%)']
                                .dropna()
                                .mean()
                                if 'Índice de Basileia Total (%)' in df_periodo_cap.columns
                                else None
                            )
                            media_cet1 = calcular_media_ponderada(
                                df_selecionado_cap, 'CET1 (%)', coluna_peso_resumo
                            )
                            media_at1 = calcular_media_ponderada(
                                df_selecionado_cap, 'AT1 (%)', coluna_peso_resumo
                            )
                            media_t2 = calcular_media_ponderada(
                                df_selecionado_cap, 'T2 (%)', coluna_peso_resumo
                            )
                            label_media = get_label_media(coluna_peso_resumo)
                            medias_capital_periodo: list[dict[str, object]] = []
                            medias_capital_lookup: dict[str, dict[str, object]] = {}
                            if comparar_periodos_basileia:
                                for periodo_media in periodo_resumo:
                                    df_sel_periodo = df_selecionado_cap[df_selecionado_cap["Período"] == periodo_media].copy()
                                    if df_sel_periodo.empty:
                                        continue
                                    df_sfn_periodo = df_periodo_cap[df_periodo_cap["Período"] == periodo_media].copy()
                                    media_sel_periodo = calcular_media_ponderada(
                                        df_sel_periodo,
                                        'Índice de Basileia Total (%)',
                                        coluna_peso_resumo,
                                    )
                                    if 'Índice de Basileia Total (%)' in df_sfn_periodo.columns:
                                        serie_sfn_periodo = pd.to_numeric(
                                            df_sfn_periodo['Índice de Basileia Total (%)'],
                                            errors='coerce',
                                        ).dropna()
                                        media_sfn_periodo = (
                                            float(serie_sfn_periodo.mean()) if not serie_sfn_periodo.empty else None
                                        )
                                    else:
                                        media_sfn_periodo = None
                                    media_cet1_periodo = calcular_media_ponderada(
                                        df_sel_periodo,
                                        'CET1 (%)',
                                        coluna_peso_resumo,
                                    )
                                    media_at1_periodo = calcular_media_ponderada(
                                        df_sel_periodo,
                                        'AT1 (%)',
                                        coluna_peso_resumo,
                                    )
                                    media_t2_periodo = calcular_media_ponderada(
                                        df_sel_periodo,
                                        'T2 (%)',
                                        coluna_peso_resumo,
                                    )
                                    medias_capital_lookup[str(periodo_media)] = {
                                        "media_basileia": media_sel_periodo,
                                        "media_sfn": media_sfn_periodo,
                                        "media_cet1": media_cet1_periodo,
                                        "media_at1": media_at1_periodo,
                                        "media_t2": media_t2_periodo,
                                    }
                                    medias_capital_periodo.append(
                                        {
                                            "Período": periodo_media,
                                            label_media: media_sel_periodo,
                                            "Média CET1": media_cet1_periodo,
                                            "Média AT1": media_at1_periodo,
                                            "Média T2": media_t2_periodo,
                                            "Média SFN": media_sfn_periodo,
                                        }
                                    )

                            if comparar_periodos_basileia:
                                df_selecionado_cap['Ranking'] = (
                                    df_selecionado_cap
                                    .groupby('Período')['Índice de Basileia Total (%)']
                                    .rank(method='first', ascending=ordenar_asc)
                                    .astype(int)
                                )
                            else:
                                df_selecionado_cap['Ranking'] = df_selecionado_cap['Índice de Basileia Total (%)'].rank(
                                    method='first', ascending=ordenar_asc
                                ).astype(int)
                            if comparar_periodos_basileia:
                                df_selecionado_cap['Diferença vs Média (%)'] = (
                                    df_selecionado_cap['Índice de Basileia Total (%)']
                                    - df_selecionado_cap['Período'].astype(str).map(
                                        lambda periodo: medias_capital_lookup.get(periodo, {}).get("media_basileia")
                                    )
                                )
                            else:
                                df_selecionado_cap['Diferença vs Média (%)'] = (
                                    df_selecionado_cap['Índice de Basileia Total (%)'] - media_basileia
                                )

                            n_bancos = df_selecionado_cap['Instituição'].nunique()
                            eixo_instituicoes = df_selecionado_cap['Instituição'].drop_duplicates()
                            comparar_periodos_basileia = len(periodo_resumo) > 1
                            mostrar_total_periodo = set(periodo_resumo)
                            mostrar_cet1_periodo = set()
                            if comparar_periodos_basileia:
                                periodos_ordenados = ordenar_periodos(periodo_resumo)
                                periodo_mais_recente = periodos_ordenados[-1] if periodos_ordenados else None
                                if len(periodo_resumo) >= 3 and periodo_mais_recente:
                                    mostrar_total_periodo = {periodo_mais_recente}
                                    mostrar_cet1_periodo = set()
                                elif len(periodo_resumo) == 2:
                                    mostrar_total_periodo = set(periodo_resumo)
                                    mostrar_cet1_periodo = set(periodo_resumo) if n_bancos <= 8 else set()
                                else:
                                    mostrar_cet1_periodo = set(periodo_resumo)
                            # Paleta institucional: laranja, preto/grafite e cinza.
                            cores_componentes = {
                                'CET1 (%)': '#ff5a00',  # laranja base
                                'AT1 (%)': '#111111',   # preto/grafite
                                'T2 (%)': '#b7b7b7'     # cinza intermediário
                            }

                            soma = df_selecionado_cap[componentes].sum(axis=1, min_count=3)
                            exibir_composicao = np.allclose(soma, df_selecionado_cap[total_capital], atol=0.005)
                            if not exibir_composicao:
                                cores_componentes = {total_capital: "#ff5a00"}
                                st.caption("Basileia total. A composição está incompleta ou diverge do total em parte da seleção.")
                            fig_basileia = go.Figure()
                            cores_label_componentes = {
                                'CET1 (%)': '#ffffff',
                                'AT1 (%)': '#ffffff',
                                'T2 (%)': '#111111',
                            }
                            for componente, cor in cores_componentes.items():
                                nome_display = componente.replace(' (%)', '')
                                if comparar_periodos_basileia:
                                    for idx_p, p in enumerate(periodo_resumo):
                                        df_comp = df_selecionado_cap[df_selecionado_cap["Período"] == p].copy()
                                        if df_comp.empty:
                                            continue
                                        customdata_comp = np.stack(
                                            [
                                                df_comp["Período"].apply(periodo_para_exibicao).values,
                                                df_comp["CET1 (%)"].round(2).values,
                                                df_comp["AT1 (%)"].round(2).values,
                                                df_comp["T2 (%)"].round(2).values,
                                                df_comp["Índice de Basileia Total (%)"].round(2).values,
                                            ],
                                            axis=-1,
                                        )
                                        bar_trace = go.Bar(
                                            x=df_comp['Instituição'],
                                            y=df_comp[componente],
                                            name=nome_display,
                                            legendgroup=componente,
                                            showlegend=(idx_p == 0),
                                            offsetgroup=p,
                                            marker_color=cor,
                                            text=None,
                                            textposition='none',
                                            textfont=dict(size=11, color=cores_label_componentes.get(componente, '#111111')),
                                            customdata=customdata_comp,
                                            meta={"periodo": p, "componente": componente},
                                            hovertemplate=(
                                                "<b>%{x}</b><br>"
                                                "Período: %{customdata[0]}<br>"
                                                "CET1: %{customdata[1]:.2f}%<br>"
                                                "AT1: %{customdata[2]:.2f}%<br>"
                                                "T2: %{customdata[3]:.2f}%<br>"
                                                "Total: %{customdata[4]:.2f}%<extra></extra>"
                                            )
                                        )
                                        if mostrar_data_labels and exibir_composicao:
                                            _configurar_labels_basileia_comparativo(
                                                bar_trace,
                                                df_comp,
                                                componente,
                                                mostrar_total=(p in mostrar_total_periodo),
                                            )
                                        fig_basileia.add_trace(bar_trace)
                                else:
                                    customdata_comp = np.stack(
                                        [
                                            df_selecionado_cap["Período"].fillna(periodo_resumo_base).apply(formatar_periodo_mm_yyyy).values,
                                            df_selecionado_cap["CET1 (%)"].round(2).values,
                                            df_selecionado_cap["AT1 (%)"].round(2).values,
                                            df_selecionado_cap["T2 (%)"].round(2).values,
                                            df_selecionado_cap["Índice de Basileia Total (%)"].round(2).values,
                                        ],
                                        axis=-1,
                                    )
                                    fig_basileia.add_trace(go.Bar(
                                        x=df_selecionado_cap['Instituição'],
                                        y=df_selecionado_cap[componente],
                                        name=nome_display,
                                        marker_color=cor,
                                        text=None,
                                        textposition='none',
                                        textfont=dict(size=11, color=cores_label_componentes.get(componente, '#111111')),
                                        customdata=customdata_comp,
                                        meta={"periodo": periodo_resumo_base, "componente": componente},
                                        hovertemplate=(
                                            "<b>%{x}</b><br>"
                                            "Período: %{customdata[0]}<br>"
                                            "CET1: %{customdata[1]:.2f}%<br>"
                                            "AT1: %{customdata[2]:.2f}%<br>"
                                            "T2: %{customdata[3]:.2f}%<br>"
                                            "Total: %{customdata[4]:.2f}%<extra></extra>"
                                        )
                                    ))

                            referencia_display = REFERENCIA_BASILEIA * 100

                            fig_basileia.update_layout(
                                title=(
                                    f"Índice de Basileia Total (%) - comparação por períodos ({n_bancos} instituições)"
                                    if comparar_periodos_basileia
                                    else f"Índice de Basileia Total (%) - {formatar_periodo_mm_yyyy(periodo_resumo_base)} ({n_bancos} instituições)"
                                ),
                                xaxis_title="instituições",
                                yaxis_title="índice (%)",
                                plot_bgcolor='#f8f9fa',
                                paper_bgcolor='white',
                                height=max(650, n_bancos * 24),
                                barmode='relative' if comparar_periodos_basileia else 'stack',
                                showlegend=True,
                                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
                                xaxis=dict(tickangle=-45),
                                yaxis=dict(tickformat='.0f', ticksuffix='%'),
                                separators=',.',
                                font=dict(family='IBM Plex Sans'),
                                uniformtext_minsize=12,
                                uniformtext_mode='show'
                            )
                            fig_basileia.update_traces(cliponaxis=False, selector=dict(type='bar'))
                            y_max_raw = pd.to_numeric(df_selecionado_cap['Índice de Basileia Total (%)'], errors='coerce').max() * 1.25
                            y_max = int(math.ceil((y_max_raw if pd.notna(y_max_raw) else 0) / 5.0) * 5.0)
                            y_max = max(y_max, 15)
                            y_min = min(0, df_selecionado_cap[total_capital].min() * 1.25)
                            fig_basileia.update_yaxes(range=[y_min, y_max])

                            if mostrar_data_labels and exibir_composicao and not comparar_periodos_basileia:
                                _adicionar_labels_basileia_v2(
                                    fig_basileia,
                                    df_selecionado_cap,
                                    periodo_ref=periodo_resumo_base,
                                    mostrar_cet1=True,
                                    mostrar_total=True,
                                )

                            if not comparar_periodos_basileia:
                                fig_basileia.add_hline(
                                    y=media_basileia,
                                    line_dash='dash',
                                    line_color='#555555',
                                    line_width=1,
                                    annotation_text=f"{label_media}: {_formatar_br(media_basileia, 1, '%')}",
                                    annotation_position='right',
                                )
                            if not comparar_periodos_basileia and media_sfn_basileia is not None and pd.notna(media_sfn_basileia):
                                fig_basileia.add_hline(
                                    y=media_sfn_basileia,
                                    line_dash='dash',
                                    line_color='#1f77b4',
                                    line_width=1,
                                    annotation_text=f"Média SFN: {_formatar_br(media_sfn_basileia, 1, '%')}",
                                    annotation_position='right',
                                )
                            fig_basileia.add_hline(
                                y=referencia_display,
                                line_dash='solid',
                                line_color='#E24B4A',
                                line_width=1,
                                annotation_text=f"Referência comparativa {_formatar_br(referencia_display, 1, '%')}",
                                annotation_position='right',
                            )

                            st.plotly_chart(fig_basileia, width='stretch', config={'displayModeBar': 'hover', 'displaylogo': False})

                            df_export_capital = df_selecionado_cap[[
                                'Período',
                                'Instituição', 'CET1 (%)', 'AT1 (%)', 'T2 (%)',
                                'Índice de Basileia Total (%)', 'Ranking', 'Diferença vs Média (%)'
                            ]].copy()
                            df_export_capital['Período'] = df_export_capital['Período'].fillna(periodo_resumo_base)
                            df_export_capital['Tipo de Média'] = tipo_media_label
                            if comparar_periodos_basileia:
                                periodo_export_map = df_export_capital['Período'].astype(str)
                                df_export_capital['Média CET1 (%)'] = periodo_export_map.map(
                                    lambda periodo: medias_capital_lookup.get(periodo, {}).get("media_cet1")
                                )
                                df_export_capital['Média AT1 (%)'] = periodo_export_map.map(
                                    lambda periodo: medias_capital_lookup.get(periodo, {}).get("media_at1")
                                )
                                df_export_capital['Média T2 (%)'] = periodo_export_map.map(
                                    lambda periodo: medias_capital_lookup.get(periodo, {}).get("media_t2")
                                )
                                df_export_capital['Média Basileia (%)'] = periodo_export_map.map(
                                    lambda periodo: medias_capital_lookup.get(periodo, {}).get("media_basileia")
                                )
                            else:
                                df_export_capital['Média CET1 (%)'] = media_cet1
                                df_export_capital['Média AT1 (%)'] = media_at1
                                df_export_capital['Média T2 (%)'] = media_t2
                                df_export_capital['Média Basileia (%)'] = media_basileia
                            df_export_capital['Referência comparativa (%)'] = referencia_display

                            with st.expander("Tabela dos dados do gráfico", expanded=False):
                                df_tabela_capital = df_export_capital.copy()
                                if "Período" in df_tabela_capital.columns:
                                    df_tabela_capital["Período"] = df_tabela_capital["Período"].apply(formatar_periodo_mm_yyyy)
                                for col_fmt in ['CET1 (%)', 'AT1 (%)', 'T2 (%)', 'Índice de Basileia Total (%)', 'Diferença vs Média (%)', 'Média CET1 (%)', 'Média AT1 (%)', 'Média T2 (%)', 'Média Basileia (%)', 'Referência comparativa (%)']:
                                    if col_fmt in df_tabela_capital.columns:
                                        df_tabela_capital[col_fmt] = df_tabela_capital[col_fmt].apply(
                                            lambda v: _formatar_br(v, 2, "%") if pd.notna(v) else "N/D"
                                        )
                                df_tabela_capital = df_tabela_capital.rename(
                                    columns={"Diferença vs Média (%)": "Diferença vs Média (p.p.)"})
                                df_tabela_capital["Diferença vs Média (p.p.)"] = df_export_capital["Diferença vs Média (%)"].map(
                                    lambda v: _formatar_br(v, 2, " p.p.") if pd.notna(v) else "N/D")
                                st.dataframe(df_tabela_capital, width="stretch", hide_index=True)
                            if medias_capital_periodo:
                                df_medias_capital = pd.DataFrame(medias_capital_periodo)
                                df_medias_capital["Período"] = df_medias_capital["Período"].apply(formatar_periodo_mm_yyyy)
                                for col_media in [label_media, "Média CET1", "Média AT1", "Média T2", "Média SFN"]:
                                    if col_media in df_medias_capital.columns:
                                        df_medias_capital[col_media] = df_medias_capital[col_media].apply(
                                            lambda v: _formatar_br(v, 2, "%") if pd.notna(v) else "N/D"
                                        )
                                with st.expander("Médias por período", expanded=False):
                                    st.dataframe(df_medias_capital, width="stretch", hide_index=True)

                            _popover_exportar("rankings_basileia", [(
                                "Excel, dados",
                                lambda: _gerar_excel_rankings_capital_dados_puros(
                                    df_export=dados_capital_excel(df_export_capital),
                                    periodos_ref=list(periodo_resumo),
                                    bancos_referencia=list(bancos_selecionados),
                                    df_source=df_periodo_cap,
                                ).getvalue(),
                                f"indice_basileia_{periodo_resumo_base.replace('/', '-')}.xlsx",
                                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            )])
                else:
                    if df_selecionado.empty:
                        st.info("selecione instituições ou ajuste os filtros para visualizar o ranking.")
                    else:
                        df_multiperiodo = df[
                            (df["Período"].isin(periodo_resumo))
                            & (df["Instituição"].isin(bancos_selecionados))
                        ].copy()
                        df_multiperiodo_source = df_multiperiodo.copy()
                        if indicador_col in df_multiperiodo.columns:
                            bancos_com_dado_rankings = set(
                                df_multiperiodo.loc[
                                    pd.to_numeric(df_multiperiodo[indicador_col], errors='coerce').notna(),
                                    "Instituição",
                                ].dropna().astype(str).tolist()
                            )
                        else:
                            bancos_com_dado_rankings = set()
                        bancos_sem_dado_rankings = [
                            banco for banco in bancos_selecionados if str(banco) not in bancos_com_dado_rankings
                        ]
                        df_multiperiodo = df_multiperiodo.dropna(subset=[indicador_col])
                        if bancos_sem_dado_rankings:
                            bancos_sem_dado_txt = ", ".join(bancos_sem_dado_rankings[:8])
                            if len(bancos_sem_dado_rankings) > 8:
                                bancos_sem_dado_txt += f" e mais {len(bancos_sem_dado_rankings) - 8}"
                            st.caption(
                                "Instituições omitidas do ranking por ausência do indicador nos períodos "
                                f"selecionados: {bancos_sem_dado_txt}."
                            )
                        df_multiperiodo["valor_display"] = _calcular_valores_display(
                            df_multiperiodo[indicador_col],
                            indicador_col,
                            format_info,
                        )

                        if len(periodo_resumo) > 1:
                            df_plot = df_multiperiodo.copy()
                            ordem_base = (
                                df_plot[df_plot["Período"] == periodo_resumo_base]
                                .sort_values("valor_display", ascending=(direcao_top == "Menor → Maior"))["Instituição"]
                                .tolist()
                            )
                            if ordem_base:
                                df_plot["Instituição"] = pd.Categorical(df_plot["Instituição"], categories=ordem_base, ordered=True)
                                df_plot = df_plot.sort_values(["Instituição", "Período"])

                            fig_resumo = go.Figure()
                            medias_periodo: list[dict[str, object]] = []
                            casas_labels = 2
                            sufixo = format_info.get('ticksuffix', '')
                            for idx_p, p in enumerate(periodo_resumo):
                                dfx = df_plot[df_plot["Período"] == p].copy()
                                if dfx.empty:
                                    continue
                                media_sel_raw_periodo = calcular_media_ponderada(dfx, indicador_col, coluna_peso_resumo)
                                df_sfn_periodo = df[df["Período"] == p].copy()
                                if indicador_col in df_sfn_periodo.columns:
                                    serie_sfn_periodo = pd.to_numeric(df_sfn_periodo[indicador_col], errors='coerce').dropna()
                                    media_sfn_raw_periodo = float(serie_sfn_periodo.mean()) if not serie_sfn_periodo.empty else None
                                else:
                                    media_sfn_raw_periodo = None
                                medias_periodo.append(
                                    {
                                        "Período": p,
                                        "Média seleção": media_sel_raw_periodo,
                                        "Média SFN": media_sfn_raw_periodo,
                                    }
                                )
                                valores_contexto = dfx[indicador_col].dropna().tolist()
                                textos_labels = dfx[indicador_col].apply(
                                    lambda v: _formatar_valor_ranking(v, indicador_col, valores_contexto)
                                )
                                fig_resumo.add_trace(go.Bar(
                                    x=dfx["Instituição"],
                                    y=dfx["valor_display"],
                                    name=periodo_para_exibicao(p),
                                    marker=dict(color=paleta_itau_bba[idx_p % len(paleta_itau_bba)], opacity=0.88),
                                    text=textos_labels if mostrar_data_labels else None,
                                    textposition='auto',
                                    hovertemplate="<b>%{x}</b><br>Período: " + f"{periodo_para_exibicao(p)}" + "<br>Valor: %{y:,.2f}<extra></extra>"
                                ))

                            fig_resumo.update_layout(
                                title=f"{indicador_label} - comparação por períodos",
                                barmode="group",
                                xaxis_title="instituições",
                                yaxis_title=indicador_label,
                                plot_bgcolor="#f8f9fa",
                                paper_bgcolor="white",
                                xaxis=dict(tickangle=-35),
                                font=dict(family="IBM Plex Sans"),
                                separators=',.',
                                yaxis=dict(tickformat=format_info['tickformat'], ticksuffix=format_info['ticksuffix']),
                            )
                            _perf_start("rankings_plot_render_multi")
                            st.plotly_chart(fig_resumo, width='stretch', config={'displayModeBar': 'hover', 'displaylogo': False})
                            print(_perf_log("rankings_plot_render_multi"))
                            tabela_wide = tabela_indicador(df_plot, indicador_col, periodo_resumo).reset_index()
                            colunas_periodo = [c for c in tabela_wide.columns if c != "Instituição"]
                            mapa_colunas = {c: formatar_periodo_mm_yyyy(c) for c in colunas_periodo}
                            tabela_wide = tabela_wide.rename(columns=mapa_colunas)
                            for col_fmt in [c for c in tabela_wide.columns if c != "Instituição"]:
                                tabela_wide[col_fmt] = tabela_wide[col_fmt].apply(
                                    lambda v: _formatar_valor_ranking(v, indicador_col)
                                )
                            with st.expander("Dados do gráfico", expanded=False):
                                st.dataframe(tabela_wide, width="stretch", hide_index=True)
                            if medias_periodo:
                                df_medias_periodo = pd.DataFrame(medias_periodo)
                                df_medias_periodo["Período"] = df_medias_periodo["Período"].apply(formatar_periodo_mm_yyyy)
                                for col_media in ["Média seleção", "Média SFN"]:
                                    df_medias_periodo[col_media] = df_medias_periodo[col_media].apply(
                                        lambda v: _formatar_valor_ranking(v, indicador_col, []) if pd.notna(v) else "N/D"
                                    )
                                with st.expander("Médias por período", expanded=False):
                                    st.dataframe(df_medias_periodo, width="stretch", hide_index=True)
                            _renderizar_memoria_indicador_rankings(
                                df,
                                bancos_selecionados,
                                periodo_resumo,
                                indicador_label,
                                indicador_col,
                                _RANKINGS_GLOSSARIO,
                            )
                            _renderizar_memoria_roe_rankings(df, bancos_selecionados, periodo_resumo, indicador_label)
                            _ranking_footer = get_help_text(indicador_label)
                            with st.expander("Definições", expanded=False):
                                if _ranking_footer:
                                    st.markdown(f"**{indicador_label}.** {_ranking_footer}")
                                st.markdown(
                                    "**Média seleção.** Média simples das instituições selecionadas, no indicador e período exibidos.\n\n"
                                    "**Média SFN.** Média simples de todas as instituições com dado no período, cada uma com o mesmo peso. "
                                    "Pode diferir da razão calculada sobre os saldos somados do sistema."
                                )
                        else:
                            df_selecionado = df_multiperiodo.copy()
                            media_display = calcular_media_ponderada(df_selecionado, 'valor_display', coluna_peso_resumo)
                            media_raw = calcular_media_ponderada(df_selecionado, indicador_col, coluna_peso_resumo)
                            media_sfn_display = (
                                df_periodo.assign(
                                    valor_display=_calcular_valores_display(df_periodo[indicador_col], indicador_col, format_info)
                                )["valor_display"].dropna().mean()
                                if indicador_col in df_periodo.columns else None
                            )
                            media_sfn_raw = (
                                df_periodo[indicador_col].dropna().mean()
                                if indicador_col in df_periodo.columns else None
                            )
                            label_media = get_label_media(coluna_peso_resumo)

                            if modo_ordenacao == "Ordenar por valor":
                                ordenar_asc = direcao_top == "Menor → Maior"
                                df_selecionado = df_selecionado.sort_values('valor_display', ascending=ordenar_asc)
                            elif bancos_selecionados:
                                ordem = bancos_selecionados
                                df_selecionado['ordem'] = pd.Categorical(df_selecionado['Instituição'], categories=ordem, ordered=True)
                                df_selecionado = df_selecionado.sort_values('ordem')

                            df_selecionado['ranking'] = df_selecionado['valor_display'].rank(method='first', ascending=ordenar_asc).astype(int)
                            df_selecionado['diff_media'] = df_selecionado['valor_display'] - media_display
                            df_selecionado['diff_media_raw'] = df_selecionado[indicador_col] - media_raw

                            if media_display and media_display != 0:
                                df_selecionado['diff_pct'] = (df_selecionado['valor_display'] / media_display - 1) * 100
                                df_selecionado['diff_pct_text'] = df_selecionado['diff_pct'].map(lambda v: f"{v:,.1f}%".replace(",", "X").replace(".", ",").replace("X", "."))
                            else:
                                df_selecionado['diff_pct_text'] = "N/D"

                            df_selecionado['valor_text'] = df_selecionado[indicador_col].map(
                                lambda v: formatar_numero(v, format_info, variavel_ref=indicador_col)
                            )
                            df_selecionado['diff_text'] = df_selecionado['diff_media_raw'].map(
                                lambda v: formatar_numero(v, format_info, incluir_sinal=True, variavel_ref=indicador_col)
                            )

                            n_bancos = len(df_selecionado)
                            orientacao_horizontal = True
                            altura_grafico = max(760, n_bancos * 30)
                            df_plot_chart = df_selecionado.iloc[::-1].copy()
                            casas_labels = 2
                            sufixo = format_info.get('ticksuffix', '')
                            cores_barras = (
                                [cor_unica_cross_section] * len(df_plot_chart)
                                if len(periodo_resumo) == 1
                                else [paleta_itau_bba[idx % len(paleta_itau_bba)] for idx, _ in enumerate(df_plot_chart['Instituição'])]
                            )
                            valores_contexto_labels = df_plot_chart[indicador_col].dropna().tolist()
                            textos_labels = df_plot_chart[indicador_col].apply(
                                lambda v: _formatar_valor_ranking(v, indicador_col, valores_contexto_labels)
                            )

                            fig_resumo = go.Figure()
                            banco_hover = "%{y}" if orientacao_horizontal else "%{x}"
                            max_valor_abs = float(df_plot_chart['valor_display'].abs().max()) if not df_plot_chart.empty else 0.0
                            limiar_label_interno = max_valor_abs * 0.15
                            posicoes_labels = [
                                'inside' if abs(v) >= limiar_label_interno else 'outside'
                                for v in df_plot_chart['valor_display']
                            ]
                            fig_resumo.add_trace(go.Bar(
                                x=df_plot_chart['valor_display'] if orientacao_horizontal else df_plot_chart['Instituição'],
                                y=df_plot_chart['Instituição'] if orientacao_horizontal else df_plot_chart['valor_display'],
                                marker=dict(color=cores_barras, opacity=0.85),
                                name=indicador_label,
                                orientation='h' if orientacao_horizontal else 'v',
                                text=textos_labels if mostrar_data_labels else None,
                                textposition=posicoes_labels if mostrar_data_labels else 'none',
                                textfont=dict(size=12),
                                insidetextfont=dict(color='#FFFFFF', size=12),
                                outsidetextfont=dict(color='#1A1A1A', size=12),
                                cliponaxis=False,
                                customdata=np.stack([
                                    df_plot_chart['ranking'],
                                    df_plot_chart['diff_text'],
                                    df_plot_chart['diff_pct_text'],
                                    df_plot_chart['valor_text'],
                                ], axis=-1),
                                hovertemplate=(
                                    f"<b>{banco_hover}</b><br>"
                                    f"{indicador_label}: %{{customdata[3]}}<br>"
                                    "Ranking: %{customdata[0]}<br>"
                                    "Diferença vs média: %{customdata[1]}<br>"
                                    "Diferença vs média (%): %{customdata[2]}"
                                    "<extra></extra>"
                                )
                            ))

                            fig_resumo.add_vline(
                                x=media_display,
                                line_dash='dash',
                                line_color='#555555',
                            )
                            if media_sfn_display is not None and pd.notna(media_sfn_display):
                                fig_resumo.add_vline(
                                    x=media_sfn_display,
                                    line_dash='dash',
                                    line_color='#1f77b4',
                                )

                            media_sel_text = _formatar_valor_ranking(media_raw, indicador_col, valores_contexto_labels)
                            media_sfn_text = (
                                _formatar_valor_ranking(media_sfn_raw, indicador_col, valores_contexto_labels)
                                if media_sfn_raw is not None and pd.notna(media_sfn_raw)
                                else None
                            )
                            valores_media = [float(media_display)]
                            if media_sfn_display is not None and pd.notna(media_sfn_display):
                                valores_media.append(float(media_sfn_display))
                            amplit = max(df_plot_chart["valor_display"]) - min(df_plot_chart["valor_display"]) if not df_plot_chart.empty else 0
                            proximas = len(valores_media) == 2 and abs(valores_media[0] - valores_media[1]) <= max(abs(amplit) * 0.03, 1e-9)
                            # Renderiza labels das médias no canto inferior direito.
                            fig_resumo.add_annotation(
                                x=0.98,
                                y=0.06,
                                xref="paper",
                                yref="paper",
                                text=f"Média seleção: {media_sel_text}",
                                showarrow=False,
                                xanchor="right",
                                yanchor="bottom",
                                align="right",
                                font=dict(color="#1A1A1A", size=14),
                                bgcolor="rgba(255,255,255,0.82)",
                                bordercolor="rgba(26,26,26,0.25)",
                                borderwidth=1,
                            )
                            if media_sfn_text is not None:
                                fig_resumo.add_annotation(
                                    x=0.98,
                                    y=0.14 if not proximas else 0.20,
                                    xref="paper",
                                    yref="paper",
                                    text=f"Média SFN: {media_sfn_text}",
                                    showarrow=False,
                                    xanchor="right",
                                    yanchor="bottom",
                                    align="right",
                                    font=dict(color="#1f77b4", size=14),
                                    bgcolor="rgba(255,255,255,0.82)",
                                    bordercolor="rgba(31,119,180,0.30)",
                                    borderwidth=1,
                                )

                            periodos_header = ", ".join(formatar_periodo_mm_yyyy(p) for p in periodo_resumo)
                            fig_resumo.update_layout(
                                title=f"{indicador_label}, {periodos_header} ({len(df_selecionado)} instituições)",
                                xaxis_title=None,
                                yaxis_title=None,
                                plot_bgcolor='#f8f9fa',
                                paper_bgcolor='white',
                                height=altura_grafico,
                                showlegend=len(fig_resumo.data) > 1,
                                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
                                xaxis=dict(
                                    tickangle=-45 if not orientacao_horizontal else 0,
                                    tickformat=format_info['tickformat'] if orientacao_horizontal else None,
                                    ticksuffix=format_info['ticksuffix'] if orientacao_horizontal else None
                                ),
                                yaxis=dict(
                                    tickformat=format_info['tickformat'] if not orientacao_horizontal else None,
                                    ticksuffix=format_info['ticksuffix'] if not orientacao_horizontal else None
                                ),
                                separators=',.',
                                font=dict(family='IBM Plex Sans'),
                                margin=dict(l=40, r=20, t=90, b=120 if not orientacao_horizontal else 60)
                            )

                            _perf_start("rankings_plot_render_single")
                            st.plotly_chart(fig_resumo, width='stretch', config={'displayModeBar': 'hover', 'displaylogo': False})
                            print(_perf_log("rankings_plot_render_single"))

                            media_grupo_raw = calcular_media_ponderada(df_selecionado, indicador_col, coluna_peso_resumo)
                            df_export = df_selecionado.copy()
                            df_export['Período'] = ", ".join(periodo_resumo)
                            df_export['Indicador'] = indicador_label
                            df_export['Valor'] = df_export[indicador_col]
                            df_export['Média do Grupo'] = media_grupo_raw
                            df_export['Tipo de Média'] = tipo_media_label
                            df_export['Diferença vs Média'] = df_export['Valor'] - media_grupo_raw
                            df_export = df_export[[
                                'Período',
                                'Instituição',
                                'Indicador',
                                'Valor',
                                'ranking',
                                'Média do Grupo',
                                'Tipo de Média',
                                'Diferença vs Média'
                            ]].rename(columns={'ranking': 'Ranking'})

                            df_plotado = df_selecionado[[
                                'Instituição',
                                'ranking',
                                'valor_display',
                                'diff_media',
                                'diff_pct_text',
                            ]].rename(columns={
                                'ranking': 'Ranking',
                                'valor_display': 'Valor Plotado',
                                'diff_media': 'Diferença vs Média',
                                'diff_pct_text': 'Diferença vs Média (%)',
                            })
                            tabela_wide = tabela_indicador(df_selecionado, indicador_col, periodo_resumo).reset_index()
                            colunas_periodo = [c for c in tabela_wide.columns if c != "Instituição"]
                            mapa_colunas = {c: formatar_periodo_mm_yyyy(c) for c in colunas_periodo}
                            tabela_wide = tabela_wide.rename(columns=mapa_colunas)
                            for col_fmt in [c for c in tabela_wide.columns if c != "Instituição"]:
                                contexto_col = pd.to_numeric(tabela_wide[col_fmt], errors="coerce").dropna().tolist()
                                tabela_wide[col_fmt] = tabela_wide[col_fmt].apply(
                                    lambda v: _formatar_valor_ranking(v, indicador_col, contexto_col)
                                )
                            with st.expander("Dados do gráfico", expanded=False):
                                st.dataframe(tabela_wide, width="stretch", hide_index=True)
                            _renderizar_memoria_indicador_rankings(
                                df,
                                bancos_selecionados,
                                periodo_resumo,
                                indicador_label,
                                indicador_col,
                                _RANKINGS_GLOSSARIO,
                            )
                            _renderizar_memoria_roe_rankings(df, bancos_selecionados, periodo_resumo, indicador_label)
                            _ranking_footer = get_help_text(indicador_label)
                            with st.expander("Definições", expanded=False):
                                if _ranking_footer:
                                    st.markdown(f"**{indicador_label}.** {_ranking_footer}")
                                st.markdown(
                                    "**Média seleção.** Média simples das instituições selecionadas, no indicador e período exibidos.\n\n"
                                    "**Média SFN.** Média simples de todas as instituições com dado no período, cada uma com o mesmo peso. "
                                    "Pode diferir da razão calculada sobre os saldos somados do sistema."
                                )

                            _periodo_arq_rk = (periodo_resumo_base or "periodos").replace("/", "-")
                            _indicador_arq_rk = re.sub(r"[^\w\-.]+", "_", str(indicador_label), flags=re.UNICODE).strip("_") or "indicador"
                            _popover_exportar("rankings", [(
                                "Excel, dados",
                                lambda: _gerar_excel_rankings_dados_puros(
                                    df_export=df_export,
                                    periodo_ref=periodo_resumo_base or periodo_resumo[0],
                                    indicador_label=indicador_label,
                                    indicador_col=indicador_col,
                                    bancos_referencia=list(bancos_selecionados),
                                    df_source=df_multiperiodo_source,
                                ).getvalue(),
                                f"ranking_{_indicador_arq_rk}_{_periodo_arq_rk}.xlsx",
                                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            )])

            if grafico_base == "Deltas (antes e depois)":
                st.markdown("---")

                st.markdown("#### Variação entre períodos")
                variaveis_selecionadas_delta = [indicador_label]
                delta_colunas_map = {label: col for label, col in indicadores_disponiveis.items()}

                periodos_delta_ordenados = ordenar_periodos(periodo_resumo, reverso=True)
                periodo_subsequente_delta = periodos_delta_ordenados[0] if periodos_delta_ordenados else None
                periodo_inicial_delta = periodos_delta_ordenados[-1] if periodos_delta_ordenados else None
                periodo_valido = (
                    bool(periodo_inicial_delta)
                    and bool(periodo_subsequente_delta)
                    and periodo_inicial_delta != periodo_subsequente_delta
                )

                # ===== Classificação inteligente do par de períodos =====
                tipo_par = None
                _indicador_incompativel = False
                if periodo_valido:
                    tipo_par = _classificar_par_periodos(periodo_inicial_delta, periodo_subsequente_delta)

                col_tipo_comp, col_tipo_var = st.columns([1.2, 1.0])
                with col_tipo_comp:
                    if tipo_par == 'consecutivo':
                        tipo_comparacao_delta = "Tri vs tri anterior"
                        st.info("períodos consecutivos — comparação trimestral")
                    elif tipo_par == 'nao_consecutivo':
                        tipo_comparacao_delta = "Acumulado vs acumulado anterior"
                        st.info("períodos não-consecutivos — comparação acumulada")
                    else:
                        tipo_comparacao_delta = st.radio(
                            "Comparação",
                            ["Tri vs tri anterior", "Acumulado vs acumulado anterior"],
                            index=0,
                            key="tipo_comparacao_delta_v2",
                            horizontal=False
                        )

                # Verificar compatibilidade indicador × modo de comparação
                _delta_modo_tri = tipo_comparacao_delta == "Tri vs tri anterior"
                _indicador_incompativel = False
                if _delta_modo_tri and indicador_label in _INDICADORES_SOMENTE_ACUM:
                    _indicador_incompativel = True
                    st.warning(
                        f"⚠ O indicador **{indicador_label}** é acumulado e não é compatível com "
                        f"comparação trimestral. Selecione um indicador trimestral ou altere os períodos."
                    )
                elif not _delta_modo_tri and indicador_label in _INDICADORES_SOMENTE_TRI:
                    _indicador_incompativel = True
                    st.warning(
                        f"⚠ O indicador **{indicador_label}** é trimestral e não é compatível com "
                        f"comparação acumulada. Selecione um indicador acumulado ou altere os períodos."
                    )
                if periodo_valido and indicador_label == "Lucro Líquido Acumulado YTD" and periodo_inicial_delta.split('/')[0] != periodo_subsequente_delta.split('/')[0]:
                    _indicador_incompativel = True
                    st.warning("Lucro YTD requer janelas de igual duração: selecione o mesmo trimestre em anos diferentes, ou use lucro trimestral.")

                with col_tipo_var:
                    delta_coluna = delta_colunas_map.get(indicador_label, indicador_label)
                    delta_opcoes = ["Δ (bps)"] if _is_variavel_percentual(delta_coluna) else ["Δ absoluto", "Δ %"]
                    if st.session_state.get("tipo_variacao_delta") not in delta_opcoes:
                        st.session_state.pop("tipo_variacao_delta", None)
                    tipo_variacao = st.radio(
                        "Ordenar por",
                        delta_opcoes,
                        index=len(delta_opcoes)-1,
                        key="tipo_variacao_delta",
                        horizontal=True,
                        format_func=lambda v: "Δ relativo (%)" if v == "Δ %" else v,
                    )
                    if tipo_variacao == "Δ (bps)":
                        tipo_variacao = "Δ %"
                if periodo_subsequente_delta and periodo_inicial_delta:
                    periodo_inicial_delta_fmt = formatar_periodo_mm_yyyy(periodo_inicial_delta)
                    periodo_subsequente_delta_fmt = formatar_periodo_mm_yyyy(periodo_subsequente_delta)
                    st.caption(
                        f"comparação automática: {periodo_inicial_delta_fmt} → "
                        f"{periodo_subsequente_delta_fmt} "
                        "(mais antigo vs mais recente da multisseleção)"
                    )
                bancos_selecionados_delta = bancos_selecionados

                if periodo_valido and variaveis_selecionadas_delta and bancos_selecionados_delta and not _indicador_incompativel:
                    df_inicial = df[df['Período'] == periodo_inicial_delta].copy()
                    df_subsequente = df[df['Período'] == periodo_subsequente_delta].copy()


                    for variavel in variaveis_selecionadas_delta:
                        coluna_variavel = delta_colunas_map.get(variavel, variavel)
                        if tipo_comparacao_delta == "Acumulado vs acumulado anterior":
                            mapa_acumulado = {
                                "Lucro Líquido Trimestral": "Lucro Líquido Acumulado YTD",
                                "ROE Trim. Anualizado (%)": "ROE Ac. Anualizado (%)",
                            }
                            coluna_variavel = mapa_acumulado.get(coluna_variavel, coluna_variavel)
                        if coluna_variavel not in df.columns:
                            st.warning(f"variável '{variavel}' não encontrada nos dados")
                            continue

                        format_info = get_axis_format(coluna_variavel)

                        dados_grafico = []
                        for instituicao in bancos_selecionados_delta:
                            v_ini = _selecionar_valor_delta(df_inicial, instituicao, coluna_variavel)
                            v_sub = _selecionar_valor_delta(df_subsequente, instituicao, coluna_variavel)

                            if pd.isna(v_ini) or pd.isna(v_sub):
                                continue

                            delta_absoluto = compute_delta(v_sub, v_ini, "absolute")
                            if delta_absoluto is None:
                                continue

                            if _is_variavel_percentual(coluna_variavel):
                                delta_texto = formatar_delta_br(delta_absoluto * 10_000, "bps", casas=0)
                            elif coluna_variavel in VARS_MOEDAS:
                                delta_texto = f"R$ {delta_absoluto/1e6:+,.0f}MM".replace(",", ".")
                            else:
                                delta_texto = f"{delta_absoluto:+.2f}"

                            # Taxas: subtração em bps. Montantes: crescimento sobre base positiva.
                            if _is_variavel_percentual(coluna_variavel):
                                variacao_pct = delta_absoluto * 10_000
                                variacao_texto = delta_texto
                            else:
                                variacao_pct = compute_delta(v_sub, v_ini, "pct")
                                variacao_texto = "N/D: base ≤ 0" if variacao_pct is None else formatar_numero_br(variacao_pct, casas=1, sufixo="%", com_sinal=True) + (" (inversão de sinal)" if v_sub < 0 else "")

                            if _is_variavel_percentual(coluna_variavel):
                                memoria_calculo = (
                                    f"{periodo_subsequente_delta}: {v_sub * 100:.2f}%\n"
                                    f"{periodo_inicial_delta}: {v_ini * 100:.2f}%\n"
                                    f"Δ: {delta_texto}\n"
                                ).replace(".", ",")
                            else:
                                memoria_calculo = (
                                    f"{periodo_subsequente_delta}: R$ {v_sub/1e6:,.1f}MM\n"
                                    f"{periodo_inicial_delta}: R$ {v_ini/1e6:,.1f}MM\n"
                                    f"Δ abs: {delta_texto}\n"
                                    f"Δ %: {variacao_texto}"
                                ).replace(',', '.')

                            dados_grafico.append({
                                'instituicao': instituicao,
                                'valor_ini': v_ini,
                                'valor_sub': v_sub,
                                'delta': delta_absoluto,
                                'delta_texto': delta_texto,
                                'variacao_pct': variacao_pct,
                                'variacao_texto': variacao_texto,
                                'memoria_calculo': memoria_calculo
                            })

                        if not dados_grafico:
                            st.info(f"sem dados disponíveis para '{variavel}' nos períodos selecionados")
                            continue

                        if tipo_variacao == "Δ %":
                            sem_base = sum(d['variacao_pct'] is None for d in dados_grafico)
                            if sem_base:
                                st.caption(f"{sem_base} instituições sem crescimento relativo calculável (base ≤ 0). A diferença em valor está disponível em Δ absoluto.")
                            dados_grafico = [d for d in dados_grafico if d['variacao_pct'] is not None]
                            if not dados_grafico:
                                st.info("Variação relativa N/D para toda a seleção. Selecione Δ absoluto para conferir a diferença em valor.")
                                continue
                            dados_grafico = sorted(dados_grafico, key=lambda x: x['variacao_pct'], reverse=True)
                        else:
                            dados_grafico = sorted(dados_grafico, key=lambda x: x['delta'], reverse=True)

                        valores_finitos = []
                        for dado in dados_grafico:
                            if tipo_variacao == "Δ %":
                                if np.isfinite(dado['variacao_pct']):
                                    valores_finitos.append(abs(dado['variacao_pct']))

                        cap_visual = (max(valores_finitos) * 1.2) if valores_finitos else 1

                        for dado in dados_grafico:
                            if tipo_variacao == "Δ %":
                                if np.isfinite(dado['variacao_pct']):
                                    dado['valor_plot'] = dado['variacao_pct']
                                else:
                                    dado['valor_plot'] = cap_visual if dado['variacao_pct'] > 0 else -cap_visual
                            else:
                                # Os insumos já foram normalizados antes da subtração.
                                delta_plot = dado['delta']
                                if _is_variavel_percentual(coluna_variavel):
                                    dado['valor_plot'] = delta_plot * 10_000
                                else:
                                    dado['valor_plot'] = delta_plot * format_info['multiplicador']

                        n_bancos = len(dados_grafico)
                        orientacao_horizontal = n_bancos > 15

                        insts = [d['instituicao'] for d in dados_grafico]
                        valores_plot = [d['valor_plot'] for d in dados_grafico]
                        cores_barras = ['#2E7D32' if d['delta'] > 0 else '#7B1E3A' for d in dados_grafico]

                        if tipo_variacao == "Δ %" and _is_variavel_percentual(coluna_variavel):
                            eixo_tickformat = '.0f'
                            eixo_ticksuffix = ' bps'
                            eixo_titulo = "Δ (bps)"
                        elif tipo_variacao == "Δ %":
                            eixo_tickformat = '.1f'
                            eixo_ticksuffix = '%'
                            eixo_titulo = "Δ %"
                        elif _is_variavel_percentual(coluna_variavel):
                            eixo_tickformat = '.0f'
                            eixo_ticksuffix = ' bps'
                            eixo_titulo = "Δ absoluto (bps)"
                        else:
                            eixo_tickformat = format_info['tickformat']
                            eixo_ticksuffix = format_info['ticksuffix']
                            eixo_titulo = "Δ absoluto"

                        labels_barras_delta = [
                            d['variacao_texto'] if tipo_variacao == "Δ %" else d['delta_texto']
                            for d in dados_grafico
                        ]

                        fig_barras = go.Figure()
                        fig_barras.add_trace(go.Bar(
                            x=valores_plot if orientacao_horizontal else insts,
                            y=insts if orientacao_horizontal else valores_plot,
                            orientation='h' if orientacao_horizontal else 'v',
                            marker=dict(color=cores_barras, opacity=0.9),
                            text=labels_barras_delta if mostrar_data_labels else None,
                            textposition='outside' if mostrar_data_labels else 'none',
                            textfont=dict(size=12, color='#1A1A1A'),
                            cliponaxis=False,
                            customdata=np.stack([
                                [d['delta_texto'] for d in dados_grafico],
                                [d['variacao_texto'] for d in dados_grafico],
                                [d['memoria_calculo'] for d in dados_grafico],
                            ], axis=-1),
                            hovertemplate=(
                                "<b>%{y}</b><br>" if orientacao_horizontal else "<b>%{x}</b><br>"
                            ) + "Δ: %{customdata[0]}<br>Variação: %{customdata[1]}<br>%{customdata[2]}<extra></extra>"
                        ))

                        fig_barras.update_layout(
                            title=dict(
                                text=(
                                    f"{variavel}: "
                                    f"{formatar_periodo_mm_yyyy(periodo_inicial_delta)} → "
                                    f"{formatar_periodo_mm_yyyy(periodo_subsequente_delta)}"
                                ),
                                font=dict(size=16, family='IBM Plex Sans')
                            ),
                            height=max(450, len(dados_grafico) * 25 + 160),
                            plot_bgcolor='#f8f9fa',
                            paper_bgcolor='white',
                            showlegend=False,
                            xaxis=dict(
                                showgrid=True if not orientacao_horizontal else True,
                                zeroline=True,
                                zerolinecolor='#444',
                                tickformat=eixo_tickformat if orientacao_horizontal else None,
                                ticksuffix=eixo_ticksuffix if orientacao_horizontal else None,
                                title=eixo_titulo if orientacao_horizontal else None
                            ),
                            yaxis=dict(
                                showgrid=False if orientacao_horizontal else True,
                                zeroline=True,
                                zerolinecolor='#444',
                                tickformat=eixo_tickformat if not orientacao_horizontal else None,
                                ticksuffix=eixo_ticksuffix if not orientacao_horizontal else None,
                                title=eixo_titulo if not orientacao_horizontal else None
                            ),
                            separators=',.',
                            font=dict(family='IBM Plex Sans'),
                            margin=dict(l=60, r=20, t=80, b=100)
                        )

                        st.markdown(f"#### {variavel}")
                        st.plotly_chart(fig_barras, width='stretch', config={'displayModeBar': 'hover', 'displaylogo': False})
                        _renderizar_memoria_delta_rankings(
                            dados_grafico,
                            variavel,
                            periodo_inicial_delta,
                            periodo_subsequente_delta,
                            coluna_variavel_delta=coluna_variavel,
                        )

                        if bancos_selecionados_delta:
                            idx_ini_hist = periodos_disponiveis.index(periodo_inicial_delta)
                            idx_fin_hist = periodos_disponiveis.index(periodo_subsequente_delta)
                            if idx_ini_hist > idx_fin_hist:
                                idx_ini_hist, idx_fin_hist = idx_fin_hist, idx_ini_hist
                            periodos_hist = periodos_disponiveis[idx_ini_hist:idx_fin_hist + 1]

                            df_hist = df[
                                df['Período'].isin(periodos_hist)
                                & df['Instituição'].isin(bancos_selecionados_delta)
                            ].copy()

                            if not df_hist.empty and coluna_variavel in df_hist.columns:
                                format_hist = get_axis_format(coluna_variavel)
                                fig_hist = go.Figure()
                                for instituicao in bancos_selecionados_delta:
                                    df_banco = df_hist[df_hist['Instituição'] == instituicao].copy()
                                    if df_banco.empty:
                                        continue
                                    df_banco['ano'] = df_banco['Período'].str.split('/').str[1].astype(int)
                                    df_banco['trimestre'] = df_banco['Período'].str.split('/').str[0].astype(int)
                                    df_banco = df_banco.sort_values(['ano', 'trimestre'])
                                    y_values = df_banco[coluna_variavel] * format_hist['multiplicador']
                                    cor_banco = obter_cor_banco(instituicao) or None

                                    if coluna_variavel == 'Lucro Líquido Acumulado YTD':
                                        fig_hist.add_trace(go.Bar(
                                            x=df_banco['Período'],
                                            y=y_values,
                                            name=instituicao,
                                            marker=dict(color=cor_banco),
                                            hovertemplate=(
                                                f'<b>{instituicao}</b><br>%{{x}}<br>'
                                                f'%{{y:{format_hist["tickformat"]}}}{format_hist["ticksuffix"]}<extra></extra>'
                                            )
                                        ))
                                    elif coluna_variavel == 'Lucro Líquido Trimestral':
                                        df_w = df_banco.dropna(subset=[coluna_variavel]).copy()
                                        if not df_w.empty:
                                            y_w = df_w[coluna_variavel] * format_hist['multiplicador']
                                            medida = ['relative'] * len(df_w) + ['total']
                                            x_w = df_w['Período'].tolist() + ['Total Acumulado']
                                            y_total = y_w.sum()
                                            y_vals = y_w.tolist() + [y_total]
                                            fig_hist.add_trace(go.Waterfall(
                                                x=x_w,
                                                y=y_vals,
                                                measure=medida,
                                                name=instituicao,
                                                increasing={'marker': {'color': '#2E7D32'}},
                                                decreasing={'marker': {'color': '#C62828'}},
                                                totals={'marker': {'color': '#1f77b4'}},
                                                customdata=[[instituicao]] * len(x_w),
                                                hovertemplate='<b>%{customdata[0]}</b><br>%{x}<br>%{y:,.0f}MM<extra></extra>'
                                            ))
                                    else:
                                        fig_hist.add_trace(go.Scatter(
                                            x=df_banco['Período'],
                                            y=y_values,
                                            mode='lines',
                                            name=instituicao,
                                            line=dict(width=2, color=cor_banco),
                                            hovertemplate=(
                                                f'<b>{instituicao}</b><br>%{{x}}<br>'
                                                f'%{{y:{format_hist["tickformat"]}}}{format_hist["ticksuffix"]}<extra></extra>'
                                            )
                                        ))

                                st.markdown("#### Evolução histórica")
                                fig_hist.update_layout(
                                    height=320,
                                    margin=dict(l=10, r=10, t=40, b=30),
                                    plot_bgcolor='#f8f9fa',
                                    paper_bgcolor='white',
                                    showlegend=True,
                                    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
                                    xaxis=dict(
                                        showgrid=False,
                                        tickmode='array' if coluna_variavel in ['Lucro Líquido Acumulado YTD', 'Lucro Líquido Trimestral'] else None,
                                        tickvals=(periodos_hist + ['Total Acumulado']) if coluna_variavel == 'Lucro Líquido Trimestral' else (periodos_hist if coluna_variavel == 'Lucro Líquido Acumulado YTD' else None),
                                        ticktext=(periodos_hist + ['Total']) if coluna_variavel == 'Lucro Líquido Trimestral' else (periodos_hist if coluna_variavel == 'Lucro Líquido Acumulado YTD' else None),
                                        categoryorder='array' if coluna_variavel in ['Lucro Líquido Acumulado YTD', 'Lucro Líquido Trimestral'] else None,
                                        categoryarray=(periodos_hist + ['Total Acumulado']) if coluna_variavel == 'Lucro Líquido Trimestral' else (periodos_hist if coluna_variavel == 'Lucro Líquido Acumulado YTD' else None)
                                    ),
                                    yaxis=dict(
                                        showgrid=True,
                                        gridcolor='#e0e0e0',
                                        tickformat=format_hist['tickformat'],
                                        ticksuffix=format_hist['ticksuffix']
                                    ),
                                    font=dict(family='IBM Plex Sans'),
                                    barmode='group' if coluna_variavel == 'Lucro Líquido Acumulado YTD' else ('overlay' if coluna_variavel == 'Lucro Líquido Trimestral' else None)
                                )

                                st.plotly_chart(fig_hist, width='stretch', config={'displayModeBar': 'hover', 'displaylogo': False})

                                st.caption("histórico exibido apenas para conferência visual (sem exportação nesta seção).")

                        st.markdown("#### Dados brutos comparados")
                        df_resumo = pd.DataFrame(dados_grafico)
                        df_resumo = df_resumo.rename(columns={
                            'instituicao': 'Instituição',
                            'valor_ini': periodo_inicial_delta,
                            'valor_sub': periodo_subsequente_delta,
                            'delta_texto': 'Delta',
                            'variacao_texto': 'Variação (bps)' if _is_variavel_percentual(coluna_variavel) else 'Variação relativa (%)'
                        })
                        variacao_coluna = 'Variação (bps)' if _is_variavel_percentual(coluna_variavel) else 'Variação relativa (%)'
                        df_resumo = df_resumo[['Instituição', periodo_inicial_delta, periodo_subsequente_delta, 'Delta', variacao_coluna]]
                        df_resumo_exibicao = df_resumo.copy()
                        for col_periodo in [periodo_inicial_delta, periodo_subsequente_delta]:
                            df_resumo_exibicao[col_periodo] = df_resumo_exibicao[col_periodo].apply(
                                lambda v: _formatar_br(v, 2)
                            )
                        with st.expander("Tabela de dados brutos (delta)", expanded=False):
                            st.dataframe(df_resumo_exibicao, width="stretch")
                        st.caption("exportação disponível apenas na visão tabela.")
                elif _indicador_incompativel:
                    pass  # Warning já exibido acima
                elif not periodo_valido:
                    pass  # Já exibiu warning acima
                elif not variaveis_selecionadas_delta:
                    st.info("selecione ao menos uma variável para análise")
                else:
                    st.info("selecione instituições para comparar")

            # =====================================================================
            # VISÃO TABELA — Posicionamento rápido por pool
            # =====================================================================
            if grafico_base == "Tabela":
                st.markdown("---")
                st.markdown("#### Posição na tabela")

                # --- Controles ---
                col_tab_periodo, col_tab_pool, col_tab_modo = st.columns([1.2, 1.0, 1.0])

                with col_tab_periodo:
                    periodo_tabela = st.selectbox(
                        "Período",
                        periodos,
                        index=_indice_periodo_mais_recente(periodos),
                        key="periodo_tabela_v1",
                        format_func=periodo_para_exibicao,
                        help=PERIOD_HELP,
                    )

                with col_tab_pool:
                    pool_tabela = st.selectbox(
                        "Grupo",
                        ["Top 5", "Top 10", "Top 15", "Top 20"],
                        index=1,
                        key="pool_tabela_v1",
                    )

                with col_tab_modo:
                    modo_tabela = st.radio(
                        "Modo",
                        ["Trimestral", "Acumulado"],
                        index=0,
                        key="modo_tabela_v1",
                        horizontal=True,
                    )

                # Seleção individual de IFs adicionais
                df_tab_periodo = df[df['Período'] == periodo_tabela].copy() if periodo_tabela else pd.DataFrame()
                bancos_tab_todos = df_tab_periodo['Instituição'].dropna().unique().tolist() if not df_tab_periodo.empty else []
                bancos_tab_todos = ordenar_bancos_com_alias(bancos_tab_todos, dict_aliases)

                top_map_tab = {"Top 5": 5, "Top 10": 10, "Top 15": 15, "Top 20": 20}
                bancos_pool_tab = _obter_top_instituicoes_por_ativo(df_tab_periodo, top_map_tab.get(pool_tabela, 10))

                # Filtrar opções do multiselect para excluir IFs já no pool
                bancos_fora_pool = [b for b in bancos_tab_todos if b not in bancos_pool_tab]
                bancos_adicionados = st.multiselect(
                    "Adicionar instituições ao ranking",
                    bancos_fora_pool,
                    default=[],
                    key="bancos_tabela_add_v1",
                    help="Selecione instituições fora do pool para encaixá-las na posição real do ranking.",
                )

                # --- Definir colunas conforme modo ---
                if modo_tabela == "Trimestral":
                    colunas_tabela = {
                        'Ativo Total': 'Ativo Total',
                        'Carteira de Crédito': next((c for c in ['Carteira de Crédito*', 'Carteira de Crédito Bruta', 'Carteira de Crédito'] if c in df.columns), None),
                        'Core Funding': next((c for c in ['Core Funding*', 'Core Funding', 'Captações'] if c in df.columns), None),
                        'Patrimônio Líquido': 'Patrimônio Líquido' if 'Patrimônio Líquido' in df.columns else None,
                        'CET1 (%)': next((c for c in ['Índice de Capital Principal (CET1)', 'Índice de Capital Principal'] if c in df.columns), None),
                        'Basileia (%)': next((c for c in ['Índice de Basileia Total (%)', 'Índice de Basileia', 'Índice de Basileia Total'] if c in df.columns), None),
                        'Lucro Líquido Tri.': 'Lucro Líquido Trimestral' if 'Lucro Líquido Trimestral' in df.columns else None,
                        'ROE Tri. An. (%)': next((c for c in ['ROE Trim. Anualizado (%)', 'ROE trimestral anualizado (%)', 'ROE Trimestral An. (%)'] if c in df.columns), None),
                    }
                else:
                    colunas_tabela = {
                        'Ativo Total': 'Ativo Total',
                        'Carteira de Crédito': next((c for c in ['Carteira de Crédito*', 'Carteira de Crédito Bruta', 'Carteira de Crédito'] if c in df.columns), None),
                        'Core Funding': next((c for c in ['Core Funding*', 'Core Funding', 'Captações'] if c in df.columns), None),
                        'Patrimônio Líquido': 'Patrimônio Líquido' if 'Patrimônio Líquido' in df.columns else None,
                        'CET1 (%)': next((c for c in ['Índice de Capital Principal (CET1)', 'Índice de Capital Principal'] if c in df.columns), None),
                        'Basileia (%)': next((c for c in ['Índice de Basileia Total (%)', 'Índice de Basileia', 'Índice de Basileia Total'] if c in df.columns), None),
                        'Lucro Líquido Ac.': 'Lucro Líquido Acumulado YTD' if 'Lucro Líquido Acumulado YTD' in df.columns else None,
                        'ROE Ac. An. (%)': next((c for c in ['ROE Ac. Anualizado (%)', 'ROE Ac. YTD an. (%)'] if c in df.columns), None),
                    }

                # Filtrar colunas disponíveis
                colunas_tabela = {k: v for k, v in colunas_tabela.items() if v is not None and v in df.columns}

                if not colunas_tabela or df_tab_periodo.empty:
                    st.warning("dados insuficientes para montar a tabela neste período.")
                else:
                    # --- Calcular ranking global por ativo total ---
                    col_ativo = 'Ativo Total'
                    df_ranking_global = df_tab_periodo[['Instituição', col_ativo]].copy()
                    df_ranking_global[col_ativo] = pd.to_numeric(df_ranking_global[col_ativo], errors='coerce')
                    df_ranking_global = df_ranking_global.dropna(subset=[col_ativo])
                    df_ranking_global = df_ranking_global.drop_duplicates(subset=['Instituição'], keep='first')
                    df_ranking_global = df_ranking_global.sort_values(col_ativo, ascending=False).reset_index(drop=True)
                    df_ranking_global['#'] = range(1, len(df_ranking_global) + 1)
                    rank_map = dict(zip(df_ranking_global['Instituição'], df_ranking_global['#']))

                    # --- Montar lista de IFs: pool + adicionados ---
                    bancos_tabela = list(bancos_pool_tab or [])
                    for b in (bancos_adicionados or []):
                        if b not in bancos_tabela:
                            bancos_tabela.append(b)

                    if not bancos_tabela:
                        st.info("nenhuma instituição selecionada.")
                    else:
                        # --- Filtrar dados ---
                        df_tab = df_tab_periodo[df_tab_periodo['Instituição'].isin(bancos_tabela)].copy()
                        df_tab = df_tab.drop_duplicates(subset=['Instituição'], keep='first')

                        # --- Montar tabela de exibição ---
                        linhas = []
                        for inst in bancos_tabela:
                            row_data = df_tab[df_tab['Instituição'] == inst]
                            if row_data.empty:
                                continue
                            row = row_data.iloc[0]
                            linha = {'#': rank_map.get(inst, '—'), 'Instituição': inst}
                            for label_col, col_real in colunas_tabela.items():
                                val_raw = row.get(col_real, None)
                                if val_raw is not None:
                                    val_raw = pd.to_numeric(val_raw, errors='coerce')
                                linha[label_col] = val_raw
                            linhas.append(linha)

                        if not linhas:
                            st.info("sem dados para as instituições selecionadas neste período.")
                        else:
                            df_display = pd.DataFrame(linhas)

                            # Ordenar por Ativo Total desc
                            if 'Ativo Total' in df_display.columns:
                                df_display = df_display.sort_values('Ativo Total', ascending=False, na_position='last')
                                df_display = df_display.reset_index(drop=True)

                            # --- Criar versão formatada ---
                            df_formatado = df_display.copy()
                            for label_col, col_real in colunas_tabela.items():
                                if label_col not in df_formatado.columns:
                                    continue
                                if _is_variavel_percentual(col_real):
                                    df_formatado[label_col] = df_formatado[label_col].apply(
                                        lambda v: formatar_percentual_br(v * 100, casas=2) if pd.notna(v) else "N/D"
                                    )
                                elif col_real in VARS_MOEDAS:
                                    df_formatado[label_col] = df_formatado[label_col].apply(
                                        lambda v: formatar_monetario_br_auto_reais(v) if pd.notna(v) else "N/D"
                                    )
                                else:
                                    df_formatado[label_col] = df_formatado[label_col].apply(
                                        lambda v: formatar_numero_br(v, casas=2) if pd.notna(v) else "N/D"
                                    )

                            # --- Destacar IFs adicionadas individualmente ---
                            bancos_adicionados_set = set(bancos_adicionados or [])

                            def _style_tabela(row):
                                if row['Instituição'] in bancos_adicionados_set:
                                    return ['background-color: #f5f5f0; font-style: italic'] * len(row)
                                return [''] * len(row)

                            st.caption(
                                f"**{pool_tabela}** por Ativo Total — "
                                f"período: {periodo_para_exibicao(periodo_tabela)} — "
                                f"modo: {modo_tabela}"
                            )

                            styled_df = df_formatado.style.apply(_style_tabela, axis=1)
                            st.dataframe(
                                styled_df,
                                width="stretch",
                                hide_index=True,
                            )

                            if bancos_adicionados_set:
                                st.caption("linhas em *itálico* = instituições adicionadas individualmente (fora do pool).")

                            def _excel_tabela_ranking():
                                df_export_tab = df_display.copy()
                                df_export_tab.insert(0, "Período", formatar_periodo_mm_yyyy(periodo_tabela))
                                buffer_tab = BytesIO()
                                with pd.ExcelWriter(buffer_tab, engine="xlsxwriter") as writer:
                                    df_export_tab.to_excel(writer, index=False, sheet_name="ranking_tabela")
                                return buffer_tab.getvalue()

                            _popover_exportar("rankings_tabela", [(
                                "Excel, tabela",
                                _excel_tabela_ranking,
                                f"ranking_tabela_{formatar_periodo_mm_yyyy(periodo_tabela).replace('/', '-')}.xlsx",
                                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            )])

        if rankings_timer_signature and t0_rankings_timer is not None:
            _timer_store_elapsed(
                rankings_timer_state_key,
                rankings_timer_signature,
                time.perf_counter() - t0_rankings_timer,
            )
            _timer_render_caption(
                rankings_timer_state_key,
                timer_box_rankings,
                "Tempo de carregamento da aba Rankings",
            )

    else:
        st.info("carregando dados automaticamente do github...")
        st.markdown("por favor, aguarde alguns segundos e recarregue a página")
