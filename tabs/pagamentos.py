"""Tela Pagamentos.

Código da tela movido do app1.py sem mudança de lógica. `render` recebe os
globais do app1 (`globals()`); os nomes que a tela usa de lá vêm listados no início.
"""
import pandas as pd
import plotly.express as px
import streamlit as st


def render(api):
    PAYMENT_FREQUENCY_HELP = api["PAYMENT_FREQUENCY_HELP"]
    SPB_CONSOLIDADO_MAPA = api["SPB_CONSOLIDADO_MAPA"]
    SPB_ITAU_BBA_PALETTE = api["SPB_ITAU_BBA_PALETTE"]
    SPB_MONTHLY_DEFAULT_INSTRUMENTS = api["SPB_MONTHLY_DEFAULT_INSTRUMENTS"]
    SPB_QUARTERLY_DEFAULT_INSTRUMENTS = api["SPB_QUARTERLY_DEFAULT_INSTRUMENTS"]
    _cache_version_token = api["_cache_version_token"]
    build_spb_native_pptx = api["build_spb_native_pptx"]
    get_cache_manager = api["get_cache_manager"]
    melt_nucleo_spb = api["melt_nucleo_spb"]
    render_module_help = api["render_module_help"]
    revision_cache_data = api["revision_cache_data"]
    spb_available_instruments = api["spb_available_instruments"]
    spb_build_line_figure = api["spb_build_line_figure"]
    spb_build_share_figure = api["spb_build_share_figure"]
    spb_default_start_index = api["spb_default_start_index"]
    spb_filter_period_range = api["spb_filter_period_range"]
    spb_format_trimestre_label = api["spb_format_trimestre_label"]
    spb_latest_summary = api["spb_latest_summary"]
    spb_media_ponderada_por_valor = api["spb_media_ponderada_por_valor"]
    spb_period_label_map = api["spb_period_label_map"]
    spb_period_options = api["spb_period_options"]

    from utils.spb_meios_pagamento_viz import style_spb_figure

    spb_plot_config = {
        "displaylogo": False,
        "toImageButtonOptions": {"format": "png", "scale": 2},
    }
    spb_saved_selections = st.session_state.setdefault("spb_saved_selections", {})
    # =========================================================================
    # ABA MEIOS DE PAGAMENTO (SPB) - Estatísticas do Adendo Estatístico (Olinda/BCB)
    # Fonte: serviço Olinda MPV_DadosAbertos (12 entidades). Cada dataset é
    # baixado em uma única chamada (filtro de período cumulativo) pelo cache
    # `spb_meios_pagamento`. Esta aba apenas lê os parquets já materializados.
    # =========================================================================
    from utils.header_navigation import rotulo_menu as _rotulo_menu
    st.markdown(f"### {_rotulo_menu('Pagamentos')}")
    render_module_help("Pagamentos")

    def _spb_trimestre_label(value) -> str:
        return spb_format_trimestre_label(value)


    @revision_cache_data(ttl=1800, show_spinner="Carregando dados de Meios de Pagamento (Olinda/BCB)...")
    def _spb_carregar_dataset_cache(key: str, cache_token: str) -> pd.DataFrame:
        mgr = get_cache_manager()
        cache_spb = mgr.get_cache("spb_meios_pagamento") if mgr else None
        if cache_spb is None:
            return pd.DataFrame()
        try:
            resultado = cache_spb.carregar() if key == "nucleo_trimestral" else cache_spb.carregar_dataset(key)
        except Exception:
            return pd.DataFrame()
        if not resultado.sucesso or resultado.dados is None:
            return pd.DataFrame()
        return resultado.dados

    def _spb_carregar_dataset(key: str) -> pd.DataFrame:
        return _spb_carregar_dataset_cache(key, _cache_version_token("spb_meios_pagamento"))

    def _spb_melt_nucleo(df: pd.DataFrame, periodo_col: str) -> pd.DataFrame:
        periodicidade = "mensal" if periodo_col == "ano_mes" else "trimestral"
        return melt_nucleo_spb(df, periodo_col, periodicidade)

    def _spb_chart_controls(df: pd.DataFrame, *, key: str, series_column: str, series_label: str) -> pd.DataFrame:
        """Filter already prepared display rows; source data and aggregations are unchanged."""
        periods = sorted(df["trimestre"].dropna().unique().tolist())
        series = sorted(df[series_column].dropna().unique().tolist())
        if not periods or not series:
            return df.iloc[0:0]
        first, last, instruments = st.columns([1, 1, 2])
        with first:
            start = st.selectbox("Trimestre inicial", periods, format_func=_spb_trimestre_label, key=f"{key}_ini")
        with last:
            end = st.selectbox("Trimestre final", periods, index=len(periods) - 1, format_func=_spb_trimestre_label, key=f"{key}_fim")
        with instruments:
            selected = st.multiselect(series_label, series, default=series, key=f"{key}_series")
        if start > end:
            st.warning("Escolha um trimestre final igual ou posterior ao inicial.")
            return df.iloc[0:0]
        if not selected:
            st.info(f"Selecione ao menos uma opção em {series_label.lower()}.")
            return df.iloc[0:0]
        return df[df["trimestre"].between(start, end) & df[series_column].isin(selected)].copy()

    cache_manager = get_cache_manager()
    spb_cache_obj = cache_manager.get_cache("spb_meios_pagamento") if cache_manager else None

    if spb_cache_obj is None:
        st.error("Cache 'spb_meios_pagamento' não está registrado. Atualize a base na aba 'Atualizar Base'.")
    else:
        tab_nucleo, tab_participacao, tab_tarifas, tab_canais, tab_outros, tab_exportar = st.tabs(
            [
                "Núcleo (Pix, TED, Cartões...)",
                "Participação % e Consolidado",
                "Intercâmbio e Desconto (MDR)",
                "Canais de Acesso",
                "Cartões, ATM, Terminais e Outros",
                "Exportar PPT",
            ]
        )

        with tab_nucleo:
            periodicidade_spb = st.segmented_control(
                "Periodicidade",
                options=["Trimestral", "Mensal"],
                default="Trimestral",
                key="spb_nucleo_periodicidade",
                help=PAYMENT_FREQUENCY_HELP,
            ) or "Trimestral"

            if periodicidade_spb == "Mensal":
                df_nucleo_raw = _spb_carregar_dataset("nucleo_mensal")
                long_nucleo = _spb_melt_nucleo(df_nucleo_raw, "ano_mes")
                st.caption("Base mensal: Pix, boleto, DOC, TEC, cheque e TED. A participação considera apenas os instrumentos selecionados; cartões entram na base trimestral.")
            else:
                df_nucleo_raw = _spb_carregar_dataset("nucleo_trimestral")
                long_nucleo = _spb_melt_nucleo(df_nucleo_raw, "trimestre")

            if long_nucleo.empty:
                st.warning("Dados de núcleo (Meios de Pagamento) ainda não materializados localmente.")
            else:
                periodicidade_key = "mensal" if periodicidade_spb == "Mensal" else "trimestral"
                periodos_nucleo = spb_period_options(long_nucleo)
                labels_nucleo = spb_period_label_map(long_nucleo)
                instrumentos_nucleo = spb_available_instruments(long_nucleo)
                default_instrumentos = (
                    [i for i in SPB_MONTHLY_DEFAULT_INSTRUMENTS if i in instrumentos_nucleo]
                    if periodicidade_key == "mensal"
                    else [i for i in SPB_QUARTERLY_DEFAULT_INSTRUMENTS if i in instrumentos_nucleo]
                )
                default_ini_idx = spb_default_start_index(periodos_nucleo, periodicidade_key)
                saved_nucleo = spb_saved_selections.get(f"spb_nucleo_{periodicidade_key}", {})
                if saved_nucleo.get("ini") in periodos_nucleo:
                    default_ini_idx = periodos_nucleo.index(saved_nucleo["ini"])
                default_fim_idx = periodos_nucleo.index(saved_nucleo["fim"]) if saved_nucleo.get("fim") in periodos_nucleo else len(periodos_nucleo) - 1
                if "instrumentos" in saved_nucleo:
                    default_instrumentos = [i for i in saved_nucleo["instrumentos"] if i in instrumentos_nucleo]

                col_ini, col_fim, col_inst = st.columns([1, 1, 2])
                with col_ini:
                    periodo_ini_spb = st.selectbox(
                        "Período inicial",
                        options=periodos_nucleo,
                        index=default_ini_idx,
                        format_func=lambda p: labels_nucleo.get(p, str(p)),
                        key=f"spb_nucleo_{periodicidade_key}_ini",
                    )
                with col_fim:
                    periodo_fim_spb = st.selectbox(
                        "Período final",
                        options=periodos_nucleo,
                        index=default_fim_idx,
                        format_func=lambda p: labels_nucleo.get(p, str(p)),
                        key=f"spb_nucleo_{periodicidade_key}_fim",
                    )
                with col_inst:
                    instrumentos_sel_spb = st.multiselect(
                        "Modalidades",
                        options=instrumentos_nucleo,
                        default=default_instrumentos or instrumentos_nucleo,
                        key=f"spb_nucleo_{periodicidade_key}_instrumentos",
                    )

                if periodo_ini_spb > periodo_fim_spb:
                    st.error("O período inicial deve ser menor ou igual ao período final.")
                    st.stop()
                if not instrumentos_sel_spb:
                    st.warning("Selecione ao menos uma modalidade.")
                    st.stop()

                long_nucleo_filtrado = spb_filter_period_range(long_nucleo, periodo_ini_spb, periodo_fim_spb)
                spb_saved_selections[f"spb_nucleo_{periodicidade_key}"] = {
                    "ini": periodo_ini_spb, "fim": periodo_fim_spb, "instrumentos": list(instrumentos_sel_spb),
                }
                st.caption(f"{labels_nucleo[periodo_ini_spb]} a {labels_nucleo[periodo_fim_spb]}, "
                           f"{len(instrumentos_sel_spb)} instrumentos.")

                col_qtd, col_val = st.columns(2)
                with col_qtd:
                    fig_qtd_spb = spb_build_line_figure(
                        long_nucleo_filtrado,
                        tipo="Quantidade (mil)",
                        instruments=instrumentos_sel_spb,
                        title="Quantidade (mil)",
                        yaxis_title="mil transações",
                        palette=SPB_ITAU_BBA_PALETTE,
                    )
                    st.plotly_chart(fig_qtd_spb, width="stretch", config=spb_plot_config)
                with col_val:
                    fig_val_spb = spb_build_line_figure(
                        long_nucleo_filtrado,
                        tipo="Valor (R$ milhão)",
                        instruments=instrumentos_sel_spb,
                        title="Valor (R$ milhão)",
                        yaxis_title="R$ milhão",
                        palette=SPB_ITAU_BBA_PALETTE,
                    )
                    st.plotly_chart(fig_val_spb, width="stretch", config=spb_plot_config)

                with st.expander("Última leitura da janela selecionada", expanded=False):
                    col_last_q, col_last_v = st.columns(2)
                    with col_last_q:
                        st.dataframe(
                            spb_latest_summary(long_nucleo_filtrado, "Quantidade (mil)", instrumentos_sel_spb),
                            width="stretch",
                            hide_index=True,
                        )
                    with col_last_v:
                        st.dataframe(
                            spb_latest_summary(long_nucleo_filtrado, "Valor (R$ milhão)", instrumentos_sel_spb),
                            width="stretch",
                            hide_index=True,
                        )

        with tab_participacao:
            df_nucleo_part = _spb_carregar_dataset("nucleo_trimestral")
            long_part = _spb_melt_nucleo(df_nucleo_part, "trimestre")
            if long_part.empty:
                st.warning("Dados trimestrais de núcleo ainda não materializados localmente.")
            else:
                st.markdown("#### Participação percentual por instrumento")
                periodos_part = spb_period_options(long_part)
                labels_part = spb_period_label_map(long_part)
                instrumentos_part = spb_available_instruments(long_part)
                default_part_idx = max(0, len(periodos_part) - 24)
                default_part_instrumentos = [i for i in SPB_QUARTERLY_DEFAULT_INSTRUMENTS if i in instrumentos_part]

                col_ini_part, col_fim_part, col_inst_part = st.columns([1, 1, 2])
                with col_ini_part:
                    periodo_ini_part = st.selectbox(
                        "Trimestre inicial",
                        options=periodos_part,
                        index=default_part_idx,
                        format_func=lambda p: labels_part.get(p, str(p)),
                        key="spb_participacao_ini",
                    )
                with col_fim_part:
                    periodo_fim_part = st.selectbox(
                        "Trimestre final",
                        options=periodos_part,
                        index=len(periodos_part) - 1,
                        format_func=lambda p: labels_part.get(p, str(p)),
                        key="spb_participacao_fim",
                    )
                with col_inst_part:
                    instrumentos_part_sel = st.multiselect(
                        "Modalidades na participação",
                        options=instrumentos_part,
                        default=default_part_instrumentos or instrumentos_part,
                        key="spb_participacao_instrumentos",
                    )

                if periodo_ini_part > periodo_fim_part:
                    st.error("O trimestre inicial deve ser menor ou igual ao trimestre final.")
                    st.stop()
                if not instrumentos_part_sel:
                    st.warning("Selecione ao menos uma modalidade para calcular participação.")
                    st.stop()

                long_part_filtrado = spb_filter_period_range(long_part, periodo_ini_part, periodo_fim_part)
                spb_saved_selections["spb_participacao"] = {
                    "ini": periodo_ini_part, "fim": periodo_fim_part, "instrumentos": list(instrumentos_part_sel),
                }
                st.caption("Participação calculada sobre o total dos instrumentos selecionados em cada trimestre.")
                col_pq, col_pv = st.columns(2)
                for col_part, tipo_part, titulo_part in (
                    (col_pq, "Quantidade (mil)", "Quantidade de Transações (%)"),
                    (col_pv, "Valor (R$ milhão)", "Volume Financeiro (%)"),
                ):
                    with col_part:
                        fig_part = spb_build_share_figure(
                            long_part_filtrado,
                            tipo=tipo_part,
                            instruments=instrumentos_part_sel,
                            title=titulo_part,
                            palette=SPB_ITAU_BBA_PALETTE,
                        )
                        st.plotly_chart(fig_part, width="stretch", config=spb_plot_config)

                with st.expander("Última composição percentual", expanded=True):
                    col_comp_q, col_comp_v = st.columns(2)
                    with col_comp_q:
                        st.markdown("**Quantidade**")
                        st.dataframe(
                            spb_latest_summary(long_part_filtrado, "Quantidade (mil)", instrumentos_part_sel),
                            width="stretch",
                            hide_index=True,
                        )
                    with col_comp_v:
                        st.markdown("**Valor**")
                        st.dataframe(
                            spb_latest_summary(long_part_filtrado, "Valor (R$ milhão)", instrumentos_part_sel),
                            width="stretch",
                            hide_index=True,
                        )

                st.markdown("#### Meios de Pagamentos (Consolidado por macro-categoria)")
                df_consolidado = long_part_filtrado.copy()
                df_consolidado["macro_categoria"] = df_consolidado["instrumento"].map(SPB_CONSOLIDADO_MAPA).fillna(df_consolidado["instrumento"])
                df_consolidado = (
                    df_consolidado.groupby(["periodo_label", "periodo", "tipo", "macro_categoria"], as_index=False)["valor"].sum()
                    .sort_values("periodo")
                )
                df_consolidado["instrumento"] = df_consolidado["macro_categoria"]
                df_consolidado["periodo_ordem"] = df_consolidado["periodo"].map(lambda value: pd.Timestamp(value) if "-" in str(value) else pd.Timestamp(year=int(str(value)[:4]), month=int(str(value)[4]) * 3, day=1))
                macros_disponiveis = spb_available_instruments(df_consolidado)
                col_cq, col_cv = st.columns(2)
                for col_cons, tipo_cons, titulo_cons in (
                    (col_cq, "Quantidade (mil)", "Quantidade (mil) - Consolidado"),
                    (col_cv, "Valor (R$ milhão)", "Valor (R$ milhão) - Consolidado"),
                ):
                    with col_cons:
                        fig_cons = spb_build_line_figure(
                            df_consolidado,
                            tipo=tipo_cons,
                            instruments=macros_disponiveis,
                            title=titulo_cons,
                            yaxis_title="mil transações" if tipo_cons == "Quantidade (mil)" else "R$ milhão",
                            palette=SPB_ITAU_BBA_PALETTE,
                        )
                        st.plotly_chart(fig_cons, width="stretch", config=spb_plot_config)

        with tab_tarifas:
            df_intercambio = _spb_carregar_dataset("intercambio")
            df_desconto = _spb_carregar_dataset("desconto")
            tarifas_options = pd.concat(
                [df_intercambio.reindex(columns=["trimestre", "funcao_cartao"]), df_desconto.reindex(columns=["trimestre", "funcao_cartao"])],
                ignore_index=True,
            ).dropna().drop_duplicates()
            tarifas_selected = _spb_chart_controls(
                tarifas_options, key="spb_tarifas", series_column="funcao_cartao", series_label="Funções do cartão",
            )
            tarifas_order = sorted(tarifas_options["funcao_cartao"].unique().tolist())
            col_int, col_desc = st.columns(2)
            with col_int:
                if df_intercambio.empty:
                    st.warning("Dataset 'intercambio' (INTERCAMDA) ainda não materializado localmente.")
                else:
                    agg_int = spb_media_ponderada_por_valor(
                        df_intercambio, "tarifa_intercambio_ponderada", "valor_transacoes"
                    )
                    agg_int = agg_int.merge(tarifas_selected, on=["trimestre", "funcao_cartao"], how="inner")
                    agg_int["periodo_label"] = agg_int["trimestre"].map(_spb_trimestre_label)
                    fig_int = px.line(
                        agg_int.sort_values("trimestre"), x="periodo_label", y="tarifa_intercambio_ponderada",
                        color="funcao_cartao", title="Tarifa de Intercâmbio por Função (% ponderada pelo valor)", markers=True,
                    )
                    style_spb_figure(fig_int, title="Tarifa de Intercâmbio por Função", yaxis_title="%", series_order=tarifas_order, period_order=agg_int.sort_values("trimestre")["periodo_label"].drop_duplicates().tolist())
                    st.plotly_chart(fig_int, width="stretch", config=spb_plot_config)
                    st.caption("Intercâmbio é a tarifa paga pelo credenciador ao emissor do cartão. A média de cada função pondera a tarifa de cada combinação de produto, bandeira, captura e parcelas pelo valor das transações.")
            with col_desc:
                if df_desconto.empty:
                    st.warning("Dataset 'desconto' (DESCONTODA) ainda não materializado localmente.")
                else:
                    agg_desc = spb_media_ponderada_por_valor(df_desconto, "tx_media_desconto", "valor_desconto")
                    agg_desc = agg_desc.merge(tarifas_selected, on=["trimestre", "funcao_cartao"], how="inner")
                    agg_desc["periodo_label"] = agg_desc["trimestre"].map(_spb_trimestre_label)
                    fig_desc = px.line(
                        agg_desc.sort_values("trimestre"), x="periodo_label", y="tx_media_desconto",
                        color="funcao_cartao", title="Taxa de Desconto por Função (% ponderada pelo valor)", markers=True,
                    )
                    style_spb_figure(fig_desc, title="Taxa de Desconto (MDR) por Função", yaxis_title="%", series_order=tarifas_order, period_order=agg_desc.sort_values("trimestre")["periodo_label"].drop_duplicates().tolist())
                    st.plotly_chart(fig_desc, width="stretch", config=spb_plot_config)
                    st.caption("MDR é a taxa de desconto cobrada do estabelecimento. A média de cada função pondera a taxa de cada combinação de bandeira, captura e parcelas pelo valor das transações, como nas estatísticas do BC.")

        with tab_canais:
            df_canais_serv = _spb_carregar_dataset("canais_servicos")
            if df_canais_serv.empty:
                st.warning("Dataset 'canais_servicos' (OPEINTRADA) ainda não materializado localmente.")
            else:
                df_cs = df_canais_serv.dropna(subset=["operacao"]).copy()
                df_cs["qtd_milhoes"] = pd.to_numeric(df_cs["qtd_transacoes"], errors="coerce") / 1e6
                df_cs["periodo_label"] = df_cs["trimestre"].map(_spb_trimestre_label)
                canais_serv_order = sorted(df_cs["operacao"].dropna().unique().tolist())
                df_cs = _spb_chart_controls(df_cs, key="spb_canais_servicos", series_column="operacao", series_label="Canais de acesso")
                fig_cs = px.line(
                    df_cs.sort_values("trimestre"), x="periodo_label", y="qtd_milhoes", color="operacao",
                    title="Serviços por Canal de Acesso - Quantidade de Transações (milhão)", markers=True,
                )
                style_spb_figure(fig_cs, title="Serviços por Canal de Acesso", yaxis_title="milhão de transações", series_order=canais_serv_order, period_order=df_cs.sort_values("trimestre")["periodo_label"].drop_duplicates().tolist())
                st.plotly_chart(fig_cs, width="stretch", config=spb_plot_config)

            df_canais_trans = _spb_carregar_dataset("canais_transacoes")
            if df_canais_trans.empty:
                st.warning("Dataset 'canais_transacoes' (TRANSOPADA) ainda não materializado localmente.")
            else:
                df_ct = df_canais_trans.dropna(subset=["canal_acesso"]).copy()
                produtos_ct = sorted(df_ct["produto"].dropna().unique().tolist())
                produto_sel_ct = st.selectbox("Produto", options=produtos_ct, key="spb_canais_produto") if produtos_ct else None
                if produto_sel_ct:
                    df_ct = df_ct[df_ct["produto"] == produto_sel_ct]
                df_ct["qtd_milhoes"] = pd.to_numeric(df_ct["qtd_transacoes"], errors="coerce") / 1e6
                df_ct["periodo_label"] = df_ct["trimestre"].map(_spb_trimestre_label)
                canais_trans_order = sorted(df_canais_trans["canal_acesso"].dropna().unique().tolist())
                df_ct = _spb_chart_controls(df_ct, key="spb_canais_transacoes", series_column="canal_acesso", series_label="Canais de acesso")
                fig_ct = px.line(
                    df_ct.sort_values("trimestre"), x="periodo_label", y="qtd_milhoes", color="canal_acesso",
                    title=f"Pagamento de Conta/Transferência/Pix por Canal de Acesso ({produto_sel_ct or 'todos'}) - Milhão",
                    markers=True,
                )
                style_spb_figure(fig_ct, title=f"{produto_sel_ct or 'Transações'} por Canal de Acesso", yaxis_title="milhão de transações", series_order=canais_trans_order, period_order=df_ct.sort_values("trimestre")["periodo_label"].drop_duplicates().tolist())
                st.plotly_chart(fig_ct, width="stretch", config=spb_plot_config)

        with tab_outros:
            st.caption(
                "Estes conjuntos de dados ainda não foram conferidos visualmente contra a página oficial do BCB. "
                "A tabela preserva os campos publicados; títulos e unidades aguardam essa conferência."
            )
            opcoes_outros_spb = {
                "cartoes": "Quantidade e valor de transações de cartões",
                "atm": "Estatísticas de ATMs por função/localização",
                "terminais": "Infraestrutura de terminais POS/PDV por UF",
                "portador": "Portador / programas de recompensa de cartões",
                "estabelecimentos_credenciados": "Estabelecimentos credenciados e ativos",
                "infra_estabelecimentos": "Infraestrutura de captura por UF do estabelecimento",
            }
            dataset_outro_sel = st.selectbox(
                "Conjunto de dados", options=list(opcoes_outros_spb.keys()),
                format_func=lambda k: opcoes_outros_spb[k], key="spb_outros_dataset",
            )
            df_outro = _spb_carregar_dataset(dataset_outro_sel)
            if df_outro.empty:
                st.warning(f"Dataset '{dataset_outro_sel}' ainda não materializado localmente.")
            else:
                col_periodo_outro, col_pagina_outro = st.columns(2)
                with col_periodo_outro:
                    if "trimestre" in df_outro.columns:
                        periodos_outro = sorted(df_outro["trimestre"].dropna().unique().tolist())
                        periodo_outro = st.selectbox(
                            "Trimestre", [None] + periodos_outro,
                            format_func=lambda p: "Todos os trimestres" if p is None else _spb_trimestre_label(p),
                            key=f"spb_outros_{dataset_outro_sel}_periodo",
                        )
                        if periodo_outro is not None:
                            df_outro = df_outro[df_outro["trimestre"] == periodo_outro]
                paginas_outro = max(1, (len(df_outro) + 499) // 500)
                with col_pagina_outro:
                    pagina_outro = st.selectbox("Página da tabela", range(1, paginas_outro + 1), key=f"spb_outros_{dataset_outro_sel}_pagina")
                inicio_outro = (pagina_outro - 1) * 500
                st.caption(f"{len(df_outro):,} linhas · {len(df_outro.columns)} colunas · página {pagina_outro} de {paginas_outro}")
                st.dataframe(df_outro.iloc[inicio_outro:inicio_outro + 500], width="stretch", hide_index=True)

        with tab_exportar:
            st.markdown("#### Exportar gráficos do núcleo e participação")
            st.caption(
                "PPTX com gráficos editáveis do núcleo mensal/trimestral, participação percentual "
                "e tabelas da última composição. Seleções extensas continuam em slides adicionais."
            )

            df_mensal_ppt = _spb_carregar_dataset("nucleo_mensal")
            df_trimestral_ppt = _spb_carregar_dataset("nucleo_trimestral")
            long_mensal_ppt = _spb_melt_nucleo(df_mensal_ppt, "ano_mes")
            long_trimestral_ppt = _spb_melt_nucleo(df_trimestral_ppt, "trimestre")

            if long_mensal_ppt.empty or long_trimestral_ppt.empty:
                st.warning("Materialize os datasets mensal e trimestral de Meios de Pagamento antes de exportar o PPT.")
            else:
                def _spb_window_for_export(long_df: pd.DataFrame, periodicidade: str, session_prefix: str, default_instruments: list[str]):
                    periods = spb_period_options(long_df)
                    start_default = periods[spb_default_start_index(periods, periodicidade)]
                    end_default = periods[-1]
                    instruments = spb_available_instruments(long_df)
                    selected_default = [i for i in default_instruments if i in instruments] or instruments
                    saved = spb_saved_selections.get(session_prefix, {})
                    start = st.session_state.get(f"{session_prefix}_ini", saved.get("ini", start_default))
                    end = st.session_state.get(f"{session_prefix}_fim", saved.get("fim", end_default))
                    selected = st.session_state.get(f"{session_prefix}_instrumentos", saved.get("instrumentos", selected_default))
                    selected = [i for i in selected if i in instruments]
                    return spb_filter_period_range(long_df, start, end), selected

                long_mensal_export, instrumentos_mensal_export = _spb_window_for_export(
                    long_mensal_ppt,
                    "mensal",
                    "spb_nucleo_mensal",
                    SPB_MONTHLY_DEFAULT_INSTRUMENTS,
                )
                long_tri_export, instrumentos_tri_export = _spb_window_for_export(
                    long_trimestral_ppt,
                    "trimestral",
                    "spb_nucleo_trimestral",
                    SPB_QUARTERLY_DEFAULT_INSTRUMENTS,
                )
                long_part_export, instrumentos_part_export = _spb_window_for_export(
                    long_trimestral_ppt,
                    "trimestral",
                    "spb_participacao",
                    SPB_QUARTERLY_DEFAULT_INSTRUMENTS,
                )

                spb_export_windows = [
                    ("Núcleo mensal", long_mensal_export, instrumentos_mensal_export),
                    ("Núcleo trimestral", long_tri_export, instrumentos_tri_export),
                    ("Participação e resumo", long_part_export, instrumentos_part_export),
                ]
                export_rows_spb = []
                for section, window, selected in spb_export_windows:
                    period_labels = list(spb_period_label_map(window).values())
                    export_rows_spb.append({
                        "Seção": section,
                        "Período": f"{period_labels[0]} a {period_labels[-1]}" if period_labels else "Sem dados na janela",
                        "Instrumentos": ", ".join(selected) or "Nenhum selecionado",
                    })
                st.dataframe(pd.DataFrame(export_rows_spb), width="stretch", hide_index=True)
                st.caption("Cada seção usa seus próprios filtros. As seleções mensal e trimestral ficam preservadas ao alternar a periodicidade no Núcleo.")

                import hashlib as spb_hashlib
                spb_signature = spb_hashlib.sha256()
                for section, window, selected in spb_export_windows:
                    spb_signature.update((section + repr(selected)).encode("utf-8"))
                    spb_signature.update(pd.util.hash_pandas_object(window, index=True).values.tobytes())
                spb_signature = spb_signature.hexdigest()
                spb_export_valid = all(not window.empty and selected for _, window, selected in spb_export_windows)
                spb_export_stored = st.session_state.get("spb_prepared_ppt", {})
                if spb_export_stored and spb_export_stored.get("signature") != spb_signature:
                    st.info("Os filtros ou os dados mudaram. Prepare o PPTX novamente para baixar a seleção atual.")

                if st.button("Preparar PPTX", key="spb_prepare_ppt", disabled=not spb_export_valid):
                    try:
                        with st.spinner("Preparando gráficos e tabelas editáveis..."):
                            ppt_bytes = build_spb_native_pptx(
                                title="Dados de Meios de Pagamento - BCB",
                                charts=[
                                    {
                                        "title": "Núcleo mensal - quantidade",
                                        "long_df": long_mensal_export,
                                        "tipo": "Quantidade (mil)",
                                        "instruments": instrumentos_mensal_export,
                                        "yaxis_title": "mil transações",
                                        "palette": SPB_ITAU_BBA_PALETTE,
                                    },
                                    {
                                        "title": "Núcleo mensal - valor",
                                        "long_df": long_mensal_export,
                                        "tipo": "Valor (R$ milhão)",
                                        "instruments": instrumentos_mensal_export,
                                        "yaxis_title": "R$ milhão",
                                        "palette": SPB_ITAU_BBA_PALETTE,
                                    },
                                    {
                                        "title": "Núcleo trimestral - quantidade",
                                        "long_df": long_tri_export,
                                        "tipo": "Quantidade (mil)",
                                        "instruments": instrumentos_tri_export,
                                        "yaxis_title": "mil transações",
                                        "palette": SPB_ITAU_BBA_PALETTE,
                                    },
                                    {
                                        "title": "Núcleo trimestral - valor",
                                        "long_df": long_tri_export,
                                        "tipo": "Valor (R$ milhão)",
                                        "instruments": instrumentos_tri_export,
                                        "yaxis_title": "R$ milhão",
                                        "palette": SPB_ITAU_BBA_PALETTE,
                                    },
                                    {
                                        "title": "Participação percentual - quantidade",
                                        "long_df": long_part_export,
                                        "tipo": "Quantidade (mil)",
                                        "instruments": instrumentos_part_export,
                                        "yaxis_title": "% do total selecionado",
                                        "share": True,
                                        "palette": SPB_ITAU_BBA_PALETTE,
                                    },
                                    {
                                        "title": "Participação percentual - valor",
                                        "long_df": long_part_export,
                                        "tipo": "Valor (R$ milhão)",
                                        "instruments": instrumentos_part_export,
                                        "yaxis_title": "% do total selecionado",
                                        "share": True,
                                        "palette": SPB_ITAU_BBA_PALETTE,
                                    },
                                ],
                                summaries={
                                    "Quantidade": spb_latest_summary(long_part_export, "Quantidade (mil)", instrumentos_part_export),
                                    "Valor": spb_latest_summary(long_part_export, "Valor (R$ milhão)", instrumentos_part_export),
                                },
                                source_note="Fonte: Banco Central do Brasil, Olinda/MPV_DadosAbertos. Valores em R$ milhão; quantidades em mil transações.",
                            )
                        st.session_state["spb_prepared_ppt"] = {"signature": spb_signature, "data": ppt_bytes}
                    except Exception as exc:
                        st.error(f"Não foi possível preparar o PPTX: {exc}")
                spb_export_stored = st.session_state.get("spb_prepared_ppt", {})
                if spb_export_stored.get("signature") == spb_signature:
                    st.success("PPTX pronto para a seleção exibida acima.")
                    st.download_button(
                        "Baixar PPTX",
                        data=spb_export_stored["data"],
                        file_name="Dados de Meios de Pagamento - BCB.pptx",
                        mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                        key="spb_download_ppt",
                        on_click="ignore",
                        width="stretch",
                    )
