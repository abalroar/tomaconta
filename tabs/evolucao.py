"""Tela Evolução.

Código da tela movido do app1.py sem mudança de lógica. `render` recebe os
globais do app1 (`globals()`); os nomes que a tela usa de lá vêm listados no início.
"""
from datetime import datetime
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
import re
import streamlit as st
import time


def render(api):
    AVISO_CARTEIRA_REFERENCIA = api["AVISO_CARTEIRA_REFERENCIA"]
    PERIOD_HELP = api["PERIOD_HELP"]
    _alias_signature_cache_key = api["_alias_signature_cache_key"]
    _build_evolucao_export_status_rows = api["_build_evolucao_export_status_rows"]
    _cache_version_token = api["_cache_version_token"]
    _cache_version_token_principal_preparado = api["_cache_version_token_principal_preparado"]
    _construir_componentes_capital_instituicao_slice = api["_construir_componentes_capital_instituicao_slice"]
    _decorate_evolucao_visual_table = api["_decorate_evolucao_visual_table"]
    _evolucao_enriquecer = api["_evolucao_enriquecer"]
    _evolucao_tabela = api["_evolucao_tabela"]
    _expandir_periodos_evolucao_calculo = api["_expandir_periodos_evolucao_calculo"]
    _fmt_pct = api["_fmt_pct"]
    _garantir_dados_principais = api["_garantir_dados_principais"]
    _gerar_excel_evolucao_dados_puros = api["_gerar_excel_evolucao_dados_puros"]
    _gerar_excel_evolucao_tabela_visual = api["_gerar_excel_evolucao_tabela_visual"]
    _gerar_png_tabela_evolucao = api["_gerar_png_tabela_evolucao"]
    _get_evolucao_filters_context = api["_get_evolucao_filters_context"]
    _get_evolucao_instituicao_base_df = api["_get_evolucao_instituicao_base_df"]
    _indice_default_itau_unibanco = api["_indice_default_itau_unibanco"]
    _mapear_colunas_capital = api["_mapear_colunas_capital"]
    _parse_periodo = api["_parse_periodo"]
    _parte_periodo_para_trimestre_idx = api["_parte_periodo_para_trimestre_idx"]
    _timer_render_caption = api["_timer_render_caption"]
    _timer_reset_if_selection_changed = api["_timer_reset_if_selection_changed"]
    _timer_store_elapsed = api["_timer_store_elapsed"]
    axis_scale = api["axis_scale"]
    build_evolucao_chart = api["build_evolucao_chart"]
    carregar_dados_capital = api["carregar_dados_capital"]
    get_help_text = api["get_help_text"]
    ordenar_bancos_com_alias = api["ordenar_bancos_com_alias"]
    periodo_para_exibicao = api["periodo_para_exibicao"]
    render_evolucao_table = api["render_evolucao_table"]
    render_module_help = api["render_module_help"]

    if _garantir_dados_principais("Evolução"):
        st.markdown("### Evolução")
        render_module_help("Evolução", note=AVISO_CARTEIRA_REFERENCIA)

        # Diagnóstico raiz: CET1 na Evolução vinha vazio quando `dados_capital`
        # ainda não estava carregado nesta aba.
        # Peers lê Capital explicitamente na própria aba; aqui garantimos o mesmo
        # pré-requisito antes de buscar CET1 por período.
        if not st.session_state.get("dados_capital"):
            carregar_dados_capital()

        principal_token = _cache_version_token_principal_preparado()
        alias_sig = _alias_signature_cache_key()
        contexto_evolucao = _get_evolucao_filters_context(principal_token, alias_sig)
        instituicoes_contexto = list(contexto_evolucao.get("instituicoes", ()))
        periodos_validos_ctx = list(contexto_evolucao.get("periodos_validos", ()))
        if not instituicoes_contexto or not periodos_validos_ctx:
            st.warning("dados indisponíveis para a aba Evolução.")
            st.stop()

        periodos_validos = pd.DataFrame(periodos_validos_ctx, columns=["Período", "Ano", "Tri"])
        anos_disp = sorted(periodos_validos["Ano"].unique().tolist())
        if not anos_disp:
            st.warning("não há anos válidos para montar a evolução.")
            st.stop()

        periodos_validos = (
            periodos_validos
            .drop_duplicates()
            .sort_values(["Ano", "Tri"])
            .reset_index(drop=True)
        )
        periodos_dez = periodos_validos[periodos_validos["Tri"] == 4]["Período"].tolist()
        if not periodos_dez:
            st.warning("não há períodos de dezembro para definir o início da janela histórica.")
            st.stop()

        insts = ordenar_bancos_com_alias(instituicoes_contexto, st.session_state.get("dict_aliases", {}))
        idx_inst_padrao = _indice_default_itau_unibanco(insts)

        instituicao = st.selectbox("Instituição", insts, index=idx_inst_padrao)
        periodo_final_padrao = periodos_validos.iloc[-1]["Período"]
        idx_inicio_padrao = max(0, len(periodos_dez) - 5)

        col_inicio, col_fim = st.columns(2)
        with col_inicio:
            periodo_inicio = st.selectbox(
                "Período inicial (dezembro)",
                periodos_dez,
                index=idx_inicio_padrao,
                format_func=periodo_para_exibicao,
                help=PERIOD_HELP,
            )

        idx_inicio_ordenado = periodos_validos.index[periodos_validos["Período"] == periodo_inicio][0]
        periodos_finais_validos = periodos_validos.loc[idx_inicio_ordenado:, "Período"].tolist()
        idx_fim_padrao = periodos_finais_validos.index(periodo_final_padrao) if periodo_final_padrao in periodos_finais_validos else len(periodos_finais_validos) - 1

        with col_fim:
            periodo_final = st.selectbox(
                "Período final",
                periodos_finais_validos,
                index=idx_fim_padrao,
                format_func=periodo_para_exibicao,
                help=PERIOD_HELP,
            )

        info_inicio = periodos_validos[periodos_validos["Período"] == periodo_inicio].iloc[0]
        info_final = periodos_validos[periodos_validos["Período"] == periodo_final].iloc[0]
        ano_inicio, ano_final = int(info_inicio["Ano"]), int(info_final["Ano"])
        tri_final = int(info_final["Tri"])

        periodos_janela = [(ano, 4) for ano in range(ano_inicio, ano_final)]
        periodos_janela.append((ano_final, tri_final))
        periodos_janela = list(dict.fromkeys(periodos_janela))

        periodos_evolucao = (
            periodos_validos[
                periodos_validos[["Ano", "Tri"]].apply(tuple, axis=1).isin(periodos_janela)
            ]["Período"]
            .astype(str)
            .tolist()
        )
        periodos_calculo_evolucao = _expandir_periodos_evolucao_calculo(periodos_evolucao)

        timer_box_evolucao = st.empty()
        evolucao_signature = (instituicao, periodo_inicio, periodo_final)
        _timer_reset_if_selection_changed("evolucao_timer_state", evolucao_signature)
        _timer_render_caption("evolucao_timer_state", timer_box_evolucao, "Tempo de carregamento da aba Evolução")
        t0_evolucao = time.perf_counter()

        df_ev = _get_evolucao_instituicao_base_df(
            principal_token,
            alias_sig,
            instituicao,
            tuple(periodos_calculo_evolucao),
        )
        if df_ev is None or df_ev.empty:
            tempo_total_evolucao = time.perf_counter() - t0_evolucao
            _timer_store_elapsed("evolucao_timer_state", evolucao_signature, tempo_total_evolucao)
            _timer_render_caption("evolucao_timer_state", timer_box_evolucao, "Tempo de carregamento da aba Evolução")
            st.info("sem dados para a instituição na janela selecionada.")
            st.stop()

        df_ev = df_ev.copy()
        parsed = df_ev["Período"].astype(str).apply(_parse_periodo)
        df_ev["Ano"] = parsed.apply(lambda x: x[1] if x else None)
        df_ev["Tri"] = parsed.apply(lambda x: _parte_periodo_para_trimestre_idx(x[0]) if x else None)
        df_ev = df_ev.dropna(subset=["Ano", "Tri"]).copy()
        df_ev["Ano"] = df_ev["Ano"].astype(int)
        df_ev["Tri"] = df_ev["Tri"].astype(int)

        df_inst = df_ev[
            (df_ev["Instituição"] == instituicao)
            & (df_ev[["Ano", "Tri"]].apply(tuple, axis=1).isin(periodos_janela))
        ].copy()
        if df_inst.empty:
            tempo_total_evolucao = time.perf_counter() - t0_evolucao
            _timer_store_elapsed("evolucao_timer_state", evolucao_signature, tempo_total_evolucao)
            _timer_render_caption("evolucao_timer_state", timer_box_evolucao, "Tempo de carregamento da aba Evolução")
            st.info("sem dados para a instituição na janela selecionada.")
            st.stop()

        idx_tri = df_inst.groupby(["Ano", "Tri"], observed=False).tail(1).index
        df_ano = df_inst.loc[idx_tri].sort_values(["Ano", "Tri"]).copy()
        map_mes = {1: "mar", 2: "jun", 3: "set", 4: "dez"}
        df_ano["LabelPeriodo"] = df_ano.apply(lambda r: f"{map_mes.get(int(r['Tri']), str(r['Tri']))}-{str(int(r['Ano']))[-2:]}", axis=1)

        def _numeric_series(dataframe, coluna):
            if coluna in dataframe.columns:
                return pd.to_numeric(dataframe[coluna], errors="coerce")
            return pd.Series(np.nan, index=dataframe.index, dtype="float64")

        df_ano, core_funding_trace_map, core_funding_memoria_map, carteira_trace_map, carteira_memoria_map, _avisos_evolucao = (
            _evolucao_enriquecer(df_ano, df_ev, instituicao)
        )
        for _aviso in _avisos_evolucao:
            st.caption(_aviso)
        periodos_capital_evolucao = tuple(
            df_ano.get("Período", pd.Series(dtype="object")).dropna().astype(str).unique().tolist()
        )

        periodos_sem_capital = df_ano.loc[
            df_ano["Índice de Capital Principal (CET1)"].isna()
            & df_ano["Índice de Capital T1 (%)"].isna()
            & df_ano["Índice de Basileia Total (%)"].isna(),
            "LabelPeriodo",
        ].dropna().tolist()
        if periodos_sem_capital:
            st.caption(
                "Capital indisponível para: "
                + ", ".join(periodos_sem_capital)
                + ". Quando não há registro no Rel. 5 para a instituição/período, exibimos N/D."
            )

        df_graph, df_metric, df_show = _evolucao_tabela(df_ano)

        ano_labels = df_ano["LabelPeriodo"].tolist()

        def _fmt_mm_plot(v):
            if pd.isna(v):
                return ""
            try:
                valor_mm = float(v) / 1e6
                return f"R$ {valor_mm:,.0f} MM".replace(",", ".")
            except Exception:
                return ""

        fig_ev = build_evolucao_chart(
            df_graph, ano_labels,
            revision=f"evolucao:{instituicao}:{periodo_inicio}:{periodo_final}",
        )
        st.plotly_chart(fig_ev, key="evolucao_chart", width="stretch", config={"displaylogo": False})
        label_note = " Rótulos só nos últimos pontos; os demais aparecem ao passar o cursor." if len(ano_labels) > 8 else ""
        _escala_y, _escala_y2 = axis_scale(df_graph, "y")[1], axis_scale(df_graph, "y2")[1]
        _escala = _escala_y if _escala_y == _escala_y2 else f"{_escala_y} (lucro e PL) e {_escala_y2} (carteira e core funding)"
        st.caption(f"Valores em {_escala}; lucro acumulado no ano.{label_note}")

        evolucao_glossario = {label: get_help_text(label) for label in (
            "ROE Ac. Anualizado (%)",
            "Carteira de Crédito* / PL",
            "Índice de Capital Principal (CET1)",
            "Índice de Capital T1 (%)",
            "Índice de Basileia Total (%)",
        )}
        periodos_cols = list(df_show.columns[1:])
        df_show_visual, evol_cell_tooltips, evol_marker_presence = _decorate_evolucao_visual_table(
            df_show,
            periodos_cols,
            instituicao=instituicao,
            df_ano=df_ano,
            core_funding_trace_map=core_funding_trace_map,
            carteira_trace_map=carteira_trace_map,
        )

        tabela_html = render_evolucao_table(
            df_show_visual, periodos_cols, evol_cell_tooltips, evolucao_glossario,
        )
        st.markdown(tabela_html, unsafe_allow_html=True)
        if evol_marker_presence.get("fallback") or evol_marker_presence.get("unavailable"):
            notas_status = []
            if evol_marker_presence.get("fallback"):
                notas_status.append("* valor por regra alternativa")
            if evol_marker_presence.get("unavailable"):
                notas_status.append("† indisponível, com causa identificada")
            st.caption("; ".join(notas_status) + ". A origem aparece ao passar o cursor sobre a célula.")

        # Exportação sob demanda: cada arquivo é gerado só no clique, com os mesmos valores da tela.
        from utils.evolucao_pptx_export import export_evolucao_powerpoint

        _arq_ev = re.sub(r"[^\w\-.]+", "_", str(instituicao), flags=re.UNICODE).strip("_") or "instituicao"
        _sufixo_ev = f"{_arq_ev}_{periodo_inicio.replace('/', '-')}_{periodo_final.replace('/', '-')}"
        _xlsx = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

        def _download_evolucao_powerpoint():
            return export_evolucao_powerpoint(
                df_graph=df_graph,
                df_show=df_show_visual,
                periods=periodos_cols,
                institution=instituicao,
                queried_at=datetime.now(ZoneInfo("America/Sao_Paulo")).strftime("%d/%m/%Y %H:%M %Z"),
                status_rows=_build_evolucao_export_status_rows(
                    instituicao=instituicao,
                    df_ano=df_ano,
                    core_funding_trace_map=core_funding_trace_map,
                    carteira_trace_map=carteira_trace_map,
                ),
            )

        def _download_evolucao_excel_tabela():
            return _gerar_excel_evolucao_tabela_visual(
                df_show=df_show_visual,
                periodos_cols=periodos_cols,
                instituicao=instituicao,
                periodo_inicio=periodo_inicio,
                periodo_final=periodo_final,
                df_ano=df_ano,
                core_funding_trace_map=core_funding_trace_map,
                carteira_trace_map=carteira_trace_map,
                marker_presence=evol_marker_presence,
            ).getvalue()

        def _download_evolucao_excel_dados():
            return _gerar_excel_evolucao_dados_puros(
                instituicao=instituicao,
                df_graph=df_graph,
                df_metric=df_metric,
                df_ano=df_ano,
                core_funding_trace_map=core_funding_trace_map,
                carteira_trace_map=carteira_trace_map,
            ).getvalue()

        def _download_evolucao_tabela_png():
            return _gerar_png_tabela_evolucao(df_show_visual, periodos_cols, marker_presence=evol_marker_presence) or b""

        with st.container(horizontal=True, key="evolucao_exportar"):
            st.space("stretch")
            with st.popover("Exportar", icon=":material/download:", type="tertiary"):
                st.download_button(
                    "PowerPoint, gráfico e tabela", data=_download_evolucao_powerpoint,
                    file_name=f"evolucao_{_sufixo_ev}.pptx",
                    mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                    key="evolucao_powerpoint", on_click="ignore", width="stretch",
                )
                st.download_button(
                    "Excel, tabela formatada", data=_download_evolucao_excel_tabela,
                    file_name=f"evolucao_tabela_{_sufixo_ev}.xlsx", mime=_xlsx,
                    key="evolucao_excel_visual", on_click="ignore", width="stretch",
                )
                st.download_button(
                    "Excel, dados", data=_download_evolucao_excel_dados,
                    file_name=f"evolucao_dados_{_sufixo_ev}.xlsx", mime=_xlsx,
                    key="evolucao_excel", on_click="ignore", width="stretch",
                )
                st.download_button(
                    "Imagem da tabela", data=_download_evolucao_tabela_png,
                    file_name=f"evolucao_tabela_{_sufixo_ev}.png", mime="image/png",
                    key="evolucao_tabela_png", on_click="ignore", width="stretch",
                )
                st.caption("O gráfico pode ser salvo como imagem pelo ícone de câmera ao passar o cursor sobre ele.")

        # Memória de cálculo e glossário num só lugar, fechado por padrão.
        with st.expander("Metodologia", expanded=False, icon=":material/menu_book:"):
            _aba_memoria_ev, _aba_glossario_ev = st.tabs(["Memória de cálculo", "Glossário"])
            with _aba_memoria_ev:
                memoria_rows = []
                capital_base = _construir_componentes_capital_instituicao_slice(
                    _cache_version_token("capital"),
                    _alias_signature_cache_key(),
                    tuple(periodos_capital_evolucao),
                    instituicao,
                )
                if not capital_base.empty and "Instituição" in capital_base.columns:
                    capital_base = capital_base[capital_base["Instituição"] == instituicao].copy()
                for _, row in df_ano.iterrows():
                    periodo_ref = row.get("Período")
                    label_periodo = row.get("LabelPeriodo", periodo_ref)
                    tri_key_ref = None
                    _parsed_ref = _parse_periodo(periodo_ref) if periodo_ref else None
                    if _parsed_ref:
                        _parte_ref, _ano_ref, _ = _parsed_ref
                        _tri_ref = _parte_periodo_para_trimestre_idx(_parte_ref)
                        if _tri_ref is not None:
                            tri_key_ref = f"{_tri_ref}/{_ano_ref}"
                    ll = pd.to_numeric(pd.Series([row.get("Lucro Líquido Acumulado YTD")]), errors="coerce").iloc[0]
                    pl = pd.to_numeric(pd.Series([row.get("Patrimônio Líquido")]), errors="coerce").iloc[0]
                    cart = pd.to_numeric(pd.Series([row.get("Carteira de Crédito Bruta")]), errors="coerce").iloc[0]
                    core = pd.to_numeric(pd.Series([row.get("Core Funding")]), errors="coerce").iloc[0]
                    roe = pd.to_numeric(pd.Series([row.get("ROE Ac. Anualizado (%)")]), errors="coerce").iloc[0]
                    cart_pl = pd.to_numeric(pd.Series([row.get("Carteira de Crédito Bruta / PL")]), errors="coerce").iloc[0]
                    comp_cart = carteira_memoria_map.get(str(tri_key_ref), {}) if tri_key_ref else {}
                    comp_core = core_funding_memoria_map.get(periodo_ref, {})
                    cart_memoria = _fmt_mm_plot(cart)
                    cart_status = str(comp_cart.get("status") or "").strip()
                    cart_source = str(comp_cart.get("source") or "").strip()
                    if cart_status == "fallback_net_components":
                        cart_memoria = (
                            f"{_fmt_mm_plot(comp_cart.get('net_e'))} + {_fmt_mm_plot(comp_cart.get('net_f'))} + "
                            f"{_fmt_mm_plot(comp_cart.get('net_g'))} + {_fmt_mm_plot(comp_cart.get('net_h'))} = {_fmt_mm_plot(cart)}"
                        )
                        if cart_source:
                            cart_memoria += f" (fallback explícito: {cart_source})"
                    elif cart_status == "missing_required_component":
                        cart_memoria = "N/D (faltou ao menos um componente obrigatório do Rel. 2 para a regra canônica do período)"
                    elif comp_cart and row.get("Ano", 0) >= 2025:
                        cart_memoria = (
                            f"{_fmt_mm_plot(comp_cart.get('e1'))} + {_fmt_mm_plot(comp_cart.get('f1'))} + "
                            f"{_fmt_mm_plot(comp_cart.get('g1'))} + {_fmt_mm_plot(comp_cart.get('h1'))} = {_fmt_mm_plot(cart)}"
                        )
                    elif comp_cart:
                        cart_memoria = (
                            f"{_fmt_mm_plot(comp_cart.get('d1'))} + {_fmt_mm_plot(comp_cart.get('e1_alt'))} + "
                            f"{_fmt_mm_plot(comp_cart.get('f_outros'))} = {_fmt_mm_plot(cart)}"
                        )
                    core_trace = core_funding_trace_map.get(str(periodo_ref), {}) or {}
                    core_status = str(core_trace.get("status") or "").strip()
                    core_note = str(core_trace.get("note") or "").strip()
                    core_memoria = _fmt_mm_plot(core)
                    if core_status == "official_components" and comp_core:
                        core_memoria = (
                            f"{_fmt_mm_plot(comp_core.get('captacoes'))} + {_fmt_mm_plot(comp_core.get('instr_capital'))} = {_fmt_mm_plot(core)}"
                        )
                    elif core_status == "official_captacoes" and comp_core:
                        core_memoria = f"{_fmt_mm_plot(comp_core.get('captacoes'))} = {_fmt_mm_plot(core)}"
                    elif core_status == "fallback_capitacoes_view":
                        core_memoria = f"{_fmt_mm_plot(core)} (fallback explícito para Captações)"
                        if core_note:
                            core_memoria += f" — {core_note}"
                    elif core_status == "missing_required_component":
                        core_memoria = "N/D (em 2025+, faltou um dos componentes obrigatórios do Rel. 3)"
                    elif core_status == "missing":
                        core_memoria = "N/D (sem insumo suficiente no Rel. 3)"
                    elif core_note:
                        base_memoria = core_memoria or "N/D"
                        core_memoria = f"{base_memoria} ({core_note})"

                    memoria_rows.extend([
                        {"Período": label_periodo, "Métrica": "Lucro Líquido Acumulado", "Memória de cálculo": _fmt_mm_plot(ll)},
                        {"Período": label_periodo, "Métrica": "Patrimônio Líquido", "Memória de cálculo": _fmt_mm_plot(pl)},
                        {"Período": label_periodo, "Métrica": "Carteira de Crédito*", "Memória de cálculo": cart_memoria},
                        {"Período": label_periodo, "Métrica": "Core Funding*", "Memória de cálculo": core_memoria},
                        {
                            "Período": label_periodo,
                            "Métrica": "Carteira de Crédito* / PL",
                            "Memória de cálculo": (
                                f"{_fmt_mm_plot(cart)} ÷ {_fmt_mm_plot(pl)} = {f'{cart_pl:.2f}x'.replace('.', ',') if pd.notna(cart_pl) else 'N/D'}"
                            ),
                        },
                        {
                            "Período": label_periodo,
                            "Métrica": "ROE Ac. Anualizado (%)",
                            "Memória de cálculo": _fmt_pct(roe) if pd.notna(roe) else "N/D",
                        },
                    ])

                    if capital_base.empty or periodo_ref not in capital_base.get("Período", pd.Series(dtype="object")).astype(str).values:
                        memoria_rows.extend([
                            {"Período": label_periodo, "Métrica": "Índice de Capital Principal (CET1)", "Memória de cálculo": "N/D (sem Rel. 5 no período/IF)"},
                            {"Período": label_periodo, "Métrica": "Índice de Capital T1 (%)", "Memória de cálculo": "N/D (sem Rel. 5 no período/IF)"},
                            {"Período": label_periodo, "Métrica": "Índice de Basileia Total (%)", "Memória de cálculo": "N/D (sem Rel. 5 no período/IF)"},
                        ])
                        continue

                    cap_per = capital_base[capital_base["Período"].astype(str) == str(periodo_ref)].copy().tail(1)
                    cols_cap, _, _, _ = _mapear_colunas_capital(cap_per)
                    c_princ = pd.to_numeric(cap_per.get(cols_cap.get("Capital Principal")), errors="coerce").iloc[0] if cols_cap.get("Capital Principal") else np.nan
                    c_comp = pd.to_numeric(cap_per.get(cols_cap.get("Capital Complementar")), errors="coerce").iloc[0] if cols_cap.get("Capital Complementar") else np.nan
                    c_n2 = pd.to_numeric(cap_per.get(cols_cap.get("Capital Nível II")), errors="coerce").iloc[0] if cols_cap.get("Capital Nível II") else np.nan
                    rwa = pd.to_numeric(cap_per.get(cols_cap.get("RWA Total")), errors="coerce").iloc[0] if cols_cap.get("RWA Total") else np.nan
                    cet1 = pd.to_numeric(pd.Series([row.get("Índice de Capital Principal (CET1)")]), errors="coerce").iloc[0]
                    t1 = pd.to_numeric(pd.Series([row.get("Índice de Capital T1 (%)")]), errors="coerce").iloc[0]
                    bas = pd.to_numeric(pd.Series([row.get("Índice de Basileia Total (%)")]), errors="coerce").iloc[0]
                    memoria_rows.extend([
                        {"Período": label_periodo, "Métrica": "Índice de Capital Principal (CET1)", "Memória de cálculo": f"{_fmt_mm_plot(c_princ)} ÷ {_fmt_mm_plot(rwa)} = {_fmt_pct(cet1) if pd.notna(cet1) else 'N/D'}"},
                        {"Período": label_periodo, "Métrica": "Índice de Capital T1 (%)", "Memória de cálculo": f"({_fmt_mm_plot(c_princ)} + {_fmt_mm_plot(c_comp)}) ÷ {_fmt_mm_plot(rwa)} = {_fmt_pct(t1) if pd.notna(t1) else 'N/D'}"},
                        {"Período": label_periodo, "Métrica": "Índice de Basileia Total (%)", "Memória de cálculo": f"({_fmt_mm_plot(c_princ)} + {_fmt_mm_plot(c_comp)} + {_fmt_mm_plot(c_n2)}) ÷ {_fmt_mm_plot(rwa)} = {_fmt_pct(bas) if pd.notna(bas) else 'N/D'}"},
                    ])

                if memoria_rows:
                    st.dataframe(pd.DataFrame(memoria_rows), width="stretch", hide_index=True)
                else:
                    st.info("memória de cálculo indisponível para os filtros atuais.")

            with _aba_glossario_ev:
                for label in ("Core Funding*", "Carteira de Crédito*", "ROE Ac. Anualizado (%)",
                              "Carteira de Crédito* / PL", "Índice de Basileia Total (%)",
                              "Índice de Capital Principal (CET1)"):
                    st.markdown(f"**{label}**")
                    st.write(get_help_text(label))
        tempo_total_evolucao = time.perf_counter() - t0_evolucao
        _timer_store_elapsed("evolucao_timer_state", evolucao_signature, tempo_total_evolucao)
        _timer_render_caption("evolucao_timer_state", timer_box_evolucao, "Tempo de carregamento da aba Evolução")
    else:
        st.info("carregando dados automaticamente do github...")
        st.markdown("por favor, aguarde alguns segundos e recarregue a página")
