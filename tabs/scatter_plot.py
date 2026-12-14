"""Tela Scatter Plot.

Código da tela movido do app1.py sem mudança de lógica. `render` recebe os
globais do app1 (`globals()`); os nomes que a tela usa de lá vêm listados no início.
"""
from typing import Optional
import html as _html_mod
import math
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
import time


def render(api):
    DERIVED_METRICS = api["DERIVED_METRICS"]
    PERIOD_HELP = api["PERIOD_HELP"]
    _ajustar_colunas_core_funding = api["_ajustar_colunas_core_funding"]
    _alias_signature_cache_key = api["_alias_signature_cache_key"]
    _build_scatter_var_options = api["_build_scatter_var_options"]
    _cache_version_token = api["_cache_version_token"]
    _cache_version_token_principal_preparado = api["_cache_version_token_principal_preparado"]
    _calcular_valores_display = api["_calcular_valores_display"]
    _df_mem_mb = api["_df_mem_mb"]
    _format_scatter_label_value = api["_format_scatter_label_value"]
    _garantir_dados_principais = api["_garantir_dados_principais"]
    _get_scatter_filters_context = api["_get_scatter_filters_context"]
    _indice_periodo_mais_recente = api["_indice_periodo_mais_recente"]
    _log_diagnostico_basileia_scatter = api["_log_diagnostico_basileia_scatter"]
    _log_roe_trace = api["_log_roe_trace"]
    _modo_diagnostico = api["_modo_diagnostico"]
    _obter_top_instituicoes_por_ativo = api["_obter_top_instituicoes_por_ativo"]
    _periodos_mais_recentes = api["_periodos_mais_recentes"]
    _scatter_compor_texto_label = api["_scatter_compor_texto_label"]
    _scatter_metric_criteria = api["_scatter_metric_criteria"]
    _scatter_usa_metricas_derivadas = api["_scatter_usa_metricas_derivadas"]
    _scatter_variable_health = api["_scatter_variable_health"]
    get_axis_format = api["get_axis_format"]
    get_help_text = api["get_help_text"]
    get_scatter_periodo_df = api["get_scatter_periodo_df"]
    normalizar_nome_instituicao = api["normalizar_nome_instituicao"]
    obter_cor_banco = api["obter_cor_banco"]
    ordenar_bancos_com_alias = api["ordenar_bancos_com_alias"]
    periodo_para_exibicao = api["periodo_para_exibicao"]
    render_module_help = api["render_module_help"]

    st.markdown("### Scatter Plot")
    render_module_help("Scatter Plot")
    if _garantir_dados_principais("Scatter Plot"):
        t0_scatter_total = time.perf_counter()
        scatter_diag_tempos = {}
        scatter_principal_token = _cache_version_token_principal_preparado()
        scatter_alias_sig = _alias_signature_cache_key()
        _t_scatter_base = time.perf_counter()
        scatter_context = _get_scatter_filters_context(scatter_principal_token, scatter_alias_sig)
        scatter_diag_tempos["contexto_filtros_s"] = time.perf_counter() - _t_scatter_base

        colunas_base = list(scatter_context.get("colunas_numericas", tuple()))
        colunas_numericas = colunas_base + [m for m in DERIVED_METRICS if m not in colunas_base]
        colunas_numericas = _ajustar_colunas_core_funding(colunas_numericas)
        colunas_scatter, scatter_display_to_internal = _build_scatter_var_options(colunas_numericas)
        scatter_internal_to_display = {v: k for k, v in scatter_display_to_internal.items()}
        periodos = list(scatter_context.get("periodos", tuple()))
        if not periodos:
            st.warning("Nenhum período disponível para montar o Scatter.")
            st.stop()

        # Lista de todos os bancos disponíveis com ordenação por alias
        bancos_todos = list(scatter_context.get("bancos", tuple()))
        dict_aliases = st.session_state.get('dict_aliases', {})
        todos_bancos = ordenar_bancos_com_alias(bancos_todos, dict_aliases)
        # Primeira linha: variáveis dos eixos e tamanho
        col1, col2, col3, col4, col5, col6 = st.columns([1.25, 1.25, 1.25, 1.25, 1.0, 0.3])

        with col1:
            idx_x = colunas_scatter.index('Índice de Basileia') if 'Índice de Basileia' in colunas_scatter else 0
            var_x_ui = st.selectbox("Eixo X", colunas_scatter, index=idx_x)
        with col2:
            idx_y = colunas_scatter.index('ROE YTD Ac. Anualizado (%)') if 'ROE YTD Ac. Anualizado (%)' in colunas_scatter else min(1, len(colunas_scatter) - 1)
            var_y_ui = st.selectbox("Eixo Y", colunas_scatter, index=idx_y)
        with col3:
            opcoes_tamanho = ['Tamanho Fixo'] + colunas_scatter
            var_size_ui = st.selectbox("Tamanho", opcoes_tamanho, index=0)
        with col4:
            periodo_scatter = st.selectbox(
                "Período",
                periodos,
                index=_indice_periodo_mais_recente(periodos),
                format_func=periodo_para_exibicao,
                help=PERIOD_HELP,
            )
        with col5:
            mostrar_labels_scatter = st.toggle("Rótulos", value=False, key="scatter_labels_t1")
        with col6:
            st.markdown("<div style='margin-top:1.65rem'></div>", unsafe_allow_html=True)
            with st.popover("ℹ️", use_container_width=True):
                st.markdown("**Critérios das variáveis selecionadas**")
                selecionadas_info = [
                    ("Eixo X", var_x_ui),
                    ("Eixo Y", var_y_ui),
                    ("Tamanho", var_size_ui),
                ]
                for posicao, var_ui in selecionadas_info:
                    if var_ui == "Tamanho Fixo":
                        st.markdown(f"- **{posicao}**: Tamanho Fixo (sem série associada).")
                        continue
                    st.markdown(f"- **{posicao} · {var_ui}**")
                    st.caption(_scatter_metric_criteria(var_ui))

        var_x = scatter_display_to_internal.get(var_x_ui, var_x_ui)
        var_y = scatter_display_to_internal.get(var_y_ui, var_y_ui)
        var_size = scatter_display_to_internal.get(var_size_ui, var_size_ui) if var_size_ui != 'Tamanho Fixo' else 'Tamanho Fixo'
        scatter_t1_usa_derivadas = _scatter_usa_metricas_derivadas(var_x, var_y, var_size)

        # Segunda linha: Pool Top N único (Ativo Total)
        col_t1, col_t2 = st.columns([1, 2])
        with col_t1:
            pool_scatter = st.selectbox(
                "Grupo",
                ["Top 5", "Top 10", "Top 15", "Top 20"],
                index=1,
                key="pool_scatter_top_n",
            )
            top_map_scatter = {"Top 5": 5, "Top 10": 10, "Top 15": 15, "Top 20": 20}
            top_n_scatter = top_map_scatter[pool_scatter]

        # Terceira linha: Seleção de bancos
        col_f = st.columns(1)[0]
        with col_f:
            bancos_selecionados = st.multiselect(
                "Selecionar bancos",
                todos_bancos,
                default=[],
                key="bancos_multiselect",
                help="Se vazio, o scatter usa o pool Top N selecionado ao lado.",
            )

        # Aplica filtros ao dataframe (já com métricas derivadas cacheadas por período)
        _t_scatter_t1 = time.perf_counter()
        df_periodo, diag_scatter_derived = get_scatter_periodo_df(
            periodo_scatter,
            scatter_principal_token,
            _cache_version_token("derived_metrics"),
            scatter_alias_sig,
            bool(st.session_state.get('_dados_capital_mesclados', False)),
            scatter_t1_usa_derivadas,
            (var_x, var_y, var_size),
        )
        scatter_diag_tempos["periodo_t1_s"] = time.perf_counter() - _t_scatter_t1
        _log_roe_trace(df_periodo, "scatter_df_periodo", periodo_hint=periodo_scatter)

        df_scatter_health = _scatter_variable_health(df_periodo, colunas_scatter, scatter_display_to_internal)
        # Diagnóstico de cobertura: só no modo de diagnóstico, para não poluir a tela.
        if _modo_diagnostico():
            with st.expander("Diagnóstico de variáveis", expanded=False):
                st.caption("Status e cobertura de cada variável no período selecionado.")
                st.dataframe(df_scatter_health, width='stretch', hide_index=True)

        if bancos_selecionados:
            # Usa os bancos selecionados no multiselect
            bancos_referencia_scatter = list(bancos_selecionados)
            df_scatter = df_periodo[df_periodo['Instituição'].isin(bancos_selecionados)]
        else:
            # Usa Top N por Ativo Total no período selecionado
            top_bancos_t1 = _obter_top_instituicoes_por_ativo(df_periodo, top_n_scatter)
            bancos_referencia_scatter = list(top_bancos_t1)
            df_scatter = df_periodo[df_periodo['Instituição'].isin(top_bancos_t1)]

        format_x = get_axis_format(var_x, df_scatter[var_x] if var_x in df_scatter.columns else None)
        format_y = get_axis_format(var_y, df_scatter[var_y] if var_y in df_scatter.columns else None)

        df_scatter_plot = df_scatter.copy()
        df_scatter_plot['x_display'] = _calcular_valores_display(df_scatter_plot[var_x], var_x, format_x)
        df_scatter_plot['y_display'] = _calcular_valores_display(df_scatter_plot[var_y], var_y, format_y)

        _log_diagnostico_basileia_scatter(df_scatter_plot, var_x, 'x_display', periodo_scatter, 't=1/x')
        _log_diagnostico_basileia_scatter(df_scatter_plot, var_y, 'y_display', periodo_scatter, 't=1/y')

        if var_size == 'Tamanho Fixo':
            tamanho_constante = 25
        else:
            format_size = get_axis_format(var_size, df_scatter[var_size] if var_size in df_scatter.columns else None)
            df_scatter_plot['size_display'] = _calcular_valores_display(df_scatter_plot[var_size], var_size, format_size)

        colunas_validacao_scatter = ['x_display', 'y_display']
        if var_size != 'Tamanho Fixo' and 'size_display' in df_scatter_plot.columns:
            colunas_validacao_scatter.append('size_display')
        df_scatter_plot = df_scatter_plot.dropna(subset=colunas_validacao_scatter).copy()
        bancos_plotados_scatter = set(df_scatter_plot['Instituição'].dropna().astype(str).tolist())
        bancos_omitidos_scatter = [b for b in bancos_referencia_scatter if str(b) not in bancos_plotados_scatter]
        if bancos_omitidos_scatter:
            bancos_omitidos_txt = ", ".join(bancos_omitidos_scatter[:8])
            if len(bancos_omitidos_scatter) > 8:
                bancos_omitidos_txt += f" e mais {len(bancos_omitidos_scatter) - 8}"
            st.caption(
                "Sem ponto no scatter para algumas instituições no período selecionado, "
                f"por falta de dado nas variáveis escolhidas: {bancos_omitidos_txt}."
            )

        # [CHANGE] Data: 2026-04-05 | Aba: Scatter Plot | Prioridade: P3
        # Motivo: permitir customização compacta de cores sem vazar estado para outras abas.
        # Solução: mapa de cores local da aba + color picker em expander.
        # Impacto: apenas na apresentação dos gráficos scatter t=1/t=2.
        # Testado em: py_compile do app e inspeção estática do fluxo da aba.
        fig_scatter = go.Figure()
        cores_plotly = px.colors.qualitative.Plotly
        scatter_color_state_key = "scatter_color_map"
        if scatter_color_state_key not in st.session_state:
            st.session_state[scatter_color_state_key] = {}
        scatter_color_map = st.session_state[scatter_color_state_key]
        scatter_bancos_visiveis = df_scatter_plot['Instituição'].dropna().astype(str).unique().tolist()
        if scatter_bancos_visiveis:
            with st.expander("Personalizar cores", expanded=False, icon=":material/palette:"):
                linhas_cores_scatter = 1 if len(scatter_bancos_visiveis) <= 8 else 2
                colunas_por_linha_scatter = max(1, math.ceil(len(scatter_bancos_visiveis) / linhas_cores_scatter))
                bancos_scatter_enumerados = list(enumerate(scatter_bancos_visiveis))
                for inicio_linha_scatter in range(0, len(bancos_scatter_enumerados), colunas_por_linha_scatter):
                    bancos_linha_scatter = bancos_scatter_enumerados[
                        inicio_linha_scatter:inicio_linha_scatter + colunas_por_linha_scatter
                    ]
                    cols_cores_scatter = st.columns(colunas_por_linha_scatter, gap="small")
                    for col_cor_scatter, (idx_cor_picker, banco_picker) in zip(cols_cores_scatter, bancos_linha_scatter):
                        with col_cor_scatter:
                            banco_norm = normalizar_nome_instituicao(banco_picker)
                            cor_inicial = (
                                scatter_color_map.get(banco_norm)
                                or obter_cor_banco(banco_picker)
                                or cores_plotly[idx_cor_picker % len(cores_plotly)]
                            )
                            banco_label = str(banco_picker).strip()
                            banco_label_curto = banco_label if len(banco_label) <= 18 else f"{banco_label[:17]}…"
                            st.markdown(
                                (
                                    "<div "
                                    f"title=\"{_html_mod.escape(banco_label)}\" "
                                    "style=\"font-size:0.70rem; color:#6B6B6B; line-height:1.05; "
                                    "white-space:nowrap; overflow:hidden; text-overflow:ellipsis; "
                                    "margin-bottom:0.15rem;\">"
                                    f"{_html_mod.escape(banco_label_curto)}"
                                    "</div>"
                                ),
                                unsafe_allow_html=True,
                            )
                            scatter_color_map[banco_norm] = st.color_picker(
                                f"Cor de {banco_picker}",
                                value=cor_inicial,
                                key=f"scatter_color_picker_{banco_norm}",
                                label_visibility="collapsed",
                            )

        def _obter_cor_scatter_local(instituicao_nome: str) -> Optional[str]:
            banco_norm = normalizar_nome_instituicao(instituicao_nome)
            return scatter_color_map.get(banco_norm) or obter_cor_banco(instituicao_nome)

        idx_cor = 0

        for instituicao in df_scatter_plot['Instituição'].unique():
            df_inst = df_scatter_plot[df_scatter_plot['Instituição'] == instituicao]
            cor = _obter_cor_scatter_local(instituicao)
            if not cor:
                cor = cores_plotly[idx_cor % len(cores_plotly)]
                idx_cor += 1

            if var_size == 'Tamanho Fixo':
                marker_size = tamanho_constante
            else:
                max_size_t1 = pd.to_numeric(df_scatter_plot['size_display'], errors='coerce').max()
                marker_size = (df_inst['size_display'] / max_size_t1 * 100) if pd.notna(max_size_t1) and max_size_t1 > 0 else 25

            x_label = scatter_internal_to_display.get(var_x, var_x)
            y_label = scatter_internal_to_display.get(var_y, var_y)
            x_val = df_inst['x_display'].iloc[0]
            y_val = df_inst['y_display'].iloc[0]

            size_line = ""
            texto = _scatter_compor_texto_label(
                instituicao,
                x_label,
                x_val,
                format_x,
                y_label,
                y_val,
                format_y,
            )
            if var_size != 'Tamanho Fixo' and 'size_display' in df_inst.columns:
                size_fmt = get_axis_format(var_size, df_scatter[var_size] if var_size in df_scatter.columns else None)
                size_label = scatter_internal_to_display.get(var_size, var_size)
                size_val = df_inst['size_display'].iloc[0]
                size_txt = _format_scatter_label_value(size_val, size_fmt, usar_mm_numeral=True)
                size_line = f"<br>{size_label}: {size_txt}"
                texto = _scatter_compor_texto_label(
                    instituicao,
                    x_label,
                    x_val,
                    format_x,
                    y_label,
                    y_val,
                    format_y,
                    size_label=size_label,
                    size_valor=size_val,
                    format_size=size_fmt,
                )

            fig_scatter.add_trace(go.Scatter(
                x=df_inst['x_display'],
                y=df_inst['y_display'],
                mode='markers+text' if mostrar_labels_scatter else 'markers',
                text=[texto],
                textposition='top center',
                texttemplate='%{text}',
                cliponaxis=False,
                textfont=dict(size=12, color='#1f2937'),
                name=instituicao,
                marker=dict(size=marker_size, color=cor, opacity=1.0, line=dict(width=1, color='white')),
                hovertemplate=f'<b>{instituicao}</b><br>{scatter_internal_to_display.get(var_x, var_x)}: %{{x:{format_x["tickformat"]}}}{format_x["ticksuffix"]}<br>{scatter_internal_to_display.get(var_y, var_y)}: %{{y:{format_y["tickformat"]}}}{format_y["ticksuffix"]}{size_line}<extra></extra>'
            ))

        # Título dinâmico - Scatter Plot t=1
        if bancos_selecionados:
            titulo_scatter = f'{scatter_internal_to_display.get(var_y, var_y)} vs {scatter_internal_to_display.get(var_x, var_x)} - {periodo_scatter} ({len(df_scatter)} bancos)'
        else:
            titulo_scatter = f'{scatter_internal_to_display.get(var_y, var_y)} vs {scatter_internal_to_display.get(var_x, var_x)} - {periodo_scatter} ({pool_scatter})'

        fig_scatter.update_layout(
            title=titulo_scatter,
            xaxis_title=scatter_internal_to_display.get(var_x, var_x),
            yaxis_title=scatter_internal_to_display.get(var_y, var_y),
            height=650,
            plot_bgcolor='#f8f9fa',
            paper_bgcolor='white',
            showlegend=True,
            legend=dict(orientation="v", yanchor="top", y=1, xanchor="left", x=1.02),
            xaxis=dict(
                tickformat=format_x['tickformat'],
                tickprefix=format_x.get('tickprefix', ''),
                ticksuffix=format_x['ticksuffix'],
            ),
            yaxis=dict(
                tickformat=format_y['tickformat'],
                tickprefix=format_y.get('tickprefix', ''),
                ticksuffix=format_y['ticksuffix'],
            ),
            font=dict(family='IBM Plex Sans')
        )

        st.plotly_chart(fig_scatter, width='stretch')
        _scatter_footers = [
            get_help_text(label)
            for label in (var_x_ui, var_y_ui, var_size_ui)
            if label != "Tamanho Fixo"
        ]
        _scatter_footers = [footer for footer in _scatter_footers if footer]
        if _scatter_footers:
            with st.expander("Definições", expanded=False, icon=":material/menu_book:"):
                st.markdown("\n\n".join(_scatter_footers))
        scatter_diag_tempos["total_ate_t1_s"] = time.perf_counter() - t0_scatter_total

        if st.session_state.get("modo_diagnostico"):
            with st.expander("diagnóstico scatter n=1"):
                st.caption(f"Memória df_periodo: {_df_mem_mb(df_periodo):.2f} MB")
                st.caption(f"Memória df_scatter: {_df_mem_mb(df_scatter):.2f} MB")
                st.caption(f"Recorte derivado: {diag_scatter_derived.get('linhas', 0)} linhas")
                st.caption(f"Memória recorte derivado: {diag_scatter_derived.get('mem_mb', 0):.2f} MB")
                st.caption(f"Tempo recorte derivado: {diag_scatter_derived.get('tempo_s', 0):.3f}s")
                st.caption(f"Métricas derivadas t=1: {'carregadas' if scatter_t1_usa_derivadas else 'puladas'}")
                st.caption(f"Tempo contexto filtros: {scatter_diag_tempos.get('contexto_filtros_s', 0):.3f}s")
                st.caption(f"Tempo período t=1: {scatter_diag_tempos.get('periodo_t1_s', 0):.3f}s")
                st.caption(f"Tempo total até t=1: {scatter_diag_tempos.get('total_ate_t1_s', 0):.3f}s")

        # ============================================================
        # SCATTER PLOT t=2 - Comparação entre dois períodos
        # ============================================================
        st.divider()
        st.markdown("#### Movimento entre dois períodos")
        st.caption("Para onde cada instituição se deslocou no plano.")
        mostrar_labels_scatter_n2 = st.toggle("Rótulos", value=False, key="scatter_labels_t2")

        # Seletores para os dois períodos
        col_p1, col_p2, col_p3, col_p4 = st.columns(4)

        with col_p1:
            var_x_n2 = st.selectbox(
                "Eixo X",
                colunas_scatter,
                index=colunas_scatter.index('Índice de Basileia') if 'Índice de Basileia' in colunas_scatter else 0,
                key="var_x_n2"
            )
        with col_p2:
            var_y_n2 = st.selectbox(
                "Eixo Y",
                colunas_scatter,
                index=colunas_scatter.index('ROE YTD Ac. Anualizado (%)') if 'ROE YTD Ac. Anualizado (%)' in colunas_scatter else min(1, len(colunas_scatter) - 1),
                key="var_y_n2"
            )
        with col_p3:
            _periodos_scatter_recentes = _periodos_mais_recentes(periodos, 2)
            _periodo_inicial_n2_default = (
                _periodos_scatter_recentes[1]
                if len(_periodos_scatter_recentes) > 1
                else (_periodos_scatter_recentes[0] if _periodos_scatter_recentes else None)
            )
            _idx_ini_n2 = periodos.index(_periodo_inicial_n2_default) if _periodo_inicial_n2_default in periodos else 0
            periodo_inicial = st.selectbox(
                "Período inicial",
                periodos,
                index=_idx_ini_n2,
                key="periodo_inicial_n2",
                format_func=periodo_para_exibicao,
                help=PERIOD_HELP,
            )
        with col_p4:
            _idx_sub_n2 = _indice_periodo_mais_recente(periodos)
            periodo_subseq = st.selectbox(
                "Período subsequente",
                periodos,
                index=_idx_sub_n2,
                key="periodo_subseq_n2",
                format_func=periodo_para_exibicao,
                help=PERIOD_HELP,
            )

        var_x_n2 = scatter_display_to_internal.get(var_x_n2, var_x_n2)
        var_y_n2 = scatter_display_to_internal.get(var_y_n2, var_y_n2)

        # Segunda linha: tamanho
        col_n2_t1 = st.columns(1)[0]
        with col_n2_t1:
            opcoes_tamanho_n2 = ['Tamanho Fixo'] + colunas_scatter
            var_size_n2_ui = st.selectbox("Tamanho", opcoes_tamanho_n2, index=0, key="var_size_n2")
            var_size_n2 = scatter_display_to_internal.get(var_size_n2_ui, var_size_n2_ui) if var_size_n2_ui != "Tamanho Fixo" else "Tamanho Fixo"

        # Terceira linha: Seleção de bancos
        col_n2_f = st.columns(1)[0]
        with col_n2_f:
            bancos_selecionados_n2 = st.multiselect(
                "Selecionar bancos",
                todos_bancos,
                default=[],
                key="bancos_multiselect_n2",
                help="Se vazio, o scatter usa o mesmo pool Top N do gráfico t=1.",
            )

        carregar_scatter_t2 = st.toggle(
            "Carregar comparação t=2",
            value=False,
            key="scatter_load_t2",
            help="Carrega os dois períodos e desenha a trajetória. Mantido sob demanda para reduzir o tempo inicial da aba.",
        )
        scatter_t2_usa_derivadas = _scatter_usa_metricas_derivadas(var_x_n2, var_y_n2, var_size_n2)

        # Validação: períodos devem ser diferentes
        if not carregar_scatter_t2:
            st.caption("A comparação t=2 fica sob demanda para manter o carregamento inicial do Scatter mais rápido.")
        elif periodo_inicial == periodo_subseq:
            st.warning("Selecione dois períodos diferentes para visualizar a movimentação.")
        else:
            # Filtra dados para os dois períodos (com métricas derivadas cacheadas)
            _t_scatter_t2 = time.perf_counter()
            df_p1, diag_scatter_derived_p1 = get_scatter_periodo_df(
                periodo_inicial,
                scatter_principal_token,
                _cache_version_token("derived_metrics"),
                scatter_alias_sig,
                bool(st.session_state.get('_dados_capital_mesclados', False)),
                scatter_t2_usa_derivadas,
                (var_x_n2, var_y_n2, var_size_n2),
            )
            df_p2, diag_scatter_derived_p2 = get_scatter_periodo_df(
                periodo_subseq,
                scatter_principal_token,
                _cache_version_token("derived_metrics"),
                scatter_alias_sig,
                bool(st.session_state.get('_dados_capital_mesclados', False)),
                scatter_t2_usa_derivadas,
                (var_x_n2, var_y_n2, var_size_n2),
            )
            scatter_diag_tempos["periodos_t2_s"] = time.perf_counter() - _t_scatter_t2

            # Aplica seleção de bancos ou top N
            if bancos_selecionados_n2:
                bancos_referencia_n2 = list(bancos_selecionados_n2)
                df_p1 = df_p1[df_p1['Instituição'].isin(bancos_selecionados_n2)]
                df_p2 = df_p2[df_p2['Instituição'].isin(bancos_selecionados_n2)]
            else:
                # Usa Top N por Ativo Total no período mais recente entre inicial e subsequente
                periodo_ref_top_n2 = periodo_subseq
                if periodo_inicial in periodos and periodo_subseq in periodos:
                    periodo_ref_top_n2 = (
                        periodo_inicial
                        if periodos.index(periodo_inicial) < periodos.index(periodo_subseq)
                        else periodo_subseq
                    )
                df_ref_top_n2 = df_p1 if periodo_ref_top_n2 == periodo_inicial else df_p2
                top_bancos = _obter_top_instituicoes_por_ativo(df_ref_top_n2, top_n_scatter)
                bancos_referencia_n2 = list(top_bancos)
                df_p1 = df_p1[df_p1['Instituição'].isin(top_bancos)]
                df_p2 = df_p2[df_p2['Instituição'].isin(top_bancos)]

            # Encontra bancos presentes em ambos os períodos
            bancos_comuns = set(df_p1['Instituição'].unique()) & set(df_p2['Instituição'].unique())

            if len(bancos_comuns) == 0:
                st.warning("Nenhum banco encontrado em ambos os períodos selecionados.")
            else:
                # Formatos dos eixos
                format_x_n2 = get_axis_format(var_x_n2, df_p1[var_x_n2] if var_x_n2 in df_p1.columns else None)
                format_y_n2 = get_axis_format(var_y_n2, df_p1[var_y_n2] if var_y_n2 in df_p1.columns else None)

                # Prepara dados com valores de exibição
                df_p1['x_display'] = _calcular_valores_display(df_p1[var_x_n2], var_x_n2, format_x_n2)
                df_p1['y_display'] = _calcular_valores_display(df_p1[var_y_n2], var_y_n2, format_y_n2)
                df_p2['x_display'] = _calcular_valores_display(df_p2[var_x_n2], var_x_n2, format_x_n2)
                df_p2['y_display'] = _calcular_valores_display(df_p2[var_y_n2], var_y_n2, format_y_n2)

                _log_diagnostico_basileia_scatter(df_p1, var_x_n2, 'x_display', periodo_inicial, 't=2/p1/x')
                _log_diagnostico_basileia_scatter(df_p1, var_y_n2, 'y_display', periodo_inicial, 't=2/p1/y')
                _log_diagnostico_basileia_scatter(df_p2, var_x_n2, 'x_display', periodo_subseq, 't=2/p2/x')
                _log_diagnostico_basileia_scatter(df_p2, var_y_n2, 'y_display', periodo_subseq, 't=2/p2/y')

                # Tamanho dos pontos
                if var_size_n2 != 'Tamanho Fixo':
                    format_size_n2 = get_axis_format(var_size_n2, df_p1[var_size_n2] if var_size_n2 in df_p1.columns else None)
                    df_p1['size_display'] = _calcular_valores_display(df_p1[var_size_n2], var_size_n2, format_size_n2)
                    df_p2['size_display'] = _calcular_valores_display(df_p2[var_size_n2], var_size_n2, format_size_n2)
                    max_size = max(df_p1['size_display'].max(), df_p2['size_display'].max())

                colunas_validacao_n2 = ['x_display', 'y_display']
                if var_size_n2 != 'Tamanho Fixo' and 'size_display' in df_p1.columns and 'size_display' in df_p2.columns:
                    colunas_validacao_n2.append('size_display')
                bancos_validos_p1 = set(df_p1.dropna(subset=colunas_validacao_n2)['Instituição'].dropna().astype(str).tolist())
                bancos_validos_p2 = set(df_p2.dropna(subset=colunas_validacao_n2)['Instituição'].dropna().astype(str).tolist())
                bancos_comuns = bancos_validos_p1 & bancos_validos_p2
                bancos_omitidos_n2 = [b for b in bancos_referencia_n2 if str(b) not in bancos_comuns]
                if bancos_omitidos_n2:
                    bancos_omitidos_n2_txt = ", ".join(bancos_omitidos_n2[:8])
                    if len(bancos_omitidos_n2) > 8:
                        bancos_omitidos_n2_txt += f" e mais {len(bancos_omitidos_n2) - 8}"
                    st.caption(
                        "Sem trajetória t=2 para algumas instituições por falta de dado em pelo menos "
                        f"um dos períodos/variáveis selecionados: {bancos_omitidos_n2_txt}."
                    )

                fig_scatter_n2 = go.Figure()
                cores_plotly = px.colors.qualitative.Plotly
                idx_cor_n2 = 0

                for instituicao in sorted(bancos_comuns):
                    # Dados do período inicial
                    row_p1 = df_p1[df_p1['Instituição'] == instituicao]
                    # Dados do período subsequente
                    row_p2 = df_p2[df_p2['Instituição'] == instituicao]

                    if row_p1.empty or row_p2.empty:
                        continue

                    x1 = row_p1['x_display'].values[0]
                    y1 = row_p1['y_display'].values[0]
                    x2 = row_p2['x_display'].values[0]
                    y2 = row_p2['y_display'].values[0]

                    # Cor do banco
                    cor = _obter_cor_scatter_local(instituicao)
                    if not cor:
                        cor = cores_plotly[idx_cor_n2 % len(cores_plotly)]
                        idx_cor_n2 += 1

                    # Tamanho dos marcadores
                    if var_size_n2 == 'Tamanho Fixo':
                        marker_size_p1 = 20
                        marker_size_p2 = 20
                    else:
                        marker_size_p1 = row_p1['size_display'].values[0] / max_size * 80 if max_size > 0 else 20
                        marker_size_p2 = row_p2['size_display'].values[0] / max_size * 80 if max_size > 0 else 20

                    # Adiciona linha conectando os dois pontos (seta)
                    fig_scatter_n2.add_trace(go.Scatter(
                        x=[x1, x2],
                        y=[y1, y2],
                        mode='lines',
                        line=dict(color=cor, width=2),
                        showlegend=False,
                        hoverinfo='skip'
                    ))

                    x_label_n2 = scatter_internal_to_display.get(var_x_n2, var_x_n2)
                    y_label_n2 = scatter_internal_to_display.get(var_y_n2, var_y_n2)
                    size_label_n2 = scatter_internal_to_display.get(var_size_n2, var_size_n2) if var_size_n2 != 'Tamanho Fixo' else None
                    size_fmt_n2 = get_axis_format(var_size_n2, df_p1[var_size_n2] if var_size_n2 in df_p1.columns else None) if var_size_n2 != 'Tamanho Fixo' else None
                    size_val_p1 = row_p1['size_display'].values[0] if var_size_n2 != 'Tamanho Fixo' and 'size_display' in row_p1.columns else None
                    size_val_p2 = row_p2['size_display'].values[0] if var_size_n2 != 'Tamanho Fixo' and 'size_display' in row_p2.columns else None

                    texto_p1 = _scatter_compor_texto_label(
                        instituicao,
                        x_label_n2,
                        x1,
                        format_x_n2,
                        y_label_n2,
                        y1,
                        format_y_n2,
                        size_label=size_label_n2,
                        size_valor=size_val_p1,
                        format_size=size_fmt_n2,
                    )
                    texto_p2 = _scatter_compor_texto_label(
                        None,
                        x_label_n2,
                        x2,
                        format_x_n2,
                        y_label_n2,
                        y2,
                        format_y_n2,
                        size_label=size_label_n2,
                        size_valor=size_val_p2,
                        format_size=size_fmt_n2,
                    )

                    # Ponto do período inicial (círculo vazio/anel)
                    fig_scatter_n2.add_trace(go.Scatter(
                        x=[x1],
                        y=[y1],
                        mode='markers+text' if mostrar_labels_scatter_n2 else 'markers',
                        text=[texto_p1],
                        textposition='top center',
                        texttemplate='%{text}',
                        cliponaxis=False,
                        textfont=dict(size=11, color='#1f2937'),
                        name=f'{instituicao} ({periodo_inicial})',
                        marker=dict(
                            size=marker_size_p1,
                            color='white',
                            opacity=1.0,
                            line=dict(width=3, color=cor)
                        ),
                        hovertemplate=f'<b>{instituicao}</b> ({periodo_inicial})<br>{x_label_n2}: %{{x:{format_x_n2["tickformat"]}}}{format_x_n2["ticksuffix"]}<br>{y_label_n2}: %{{y:{format_y_n2["tickformat"]}}}{format_y_n2["ticksuffix"]}<extra></extra>',
                        legendgroup=instituicao,
                        showlegend=False
                    ))

                    # Ponto do período subsequente (círculo cheio com seta)
                    fig_scatter_n2.add_trace(go.Scatter(
                        x=[x2],
                        y=[y2],
                        mode='markers+text' if mostrar_labels_scatter_n2 else 'markers',
                        text=[texto_p2],
                        textposition='top center',
                        texttemplate='%{text}',
                        cliponaxis=False,
                        textfont=dict(size=11, color='#1f2937'),
                        name=instituicao,
                        marker=dict(
                            size=marker_size_p2,
                            color=cor,
                            opacity=1.0,
                            line=dict(width=1, color='white'),
                            symbol='circle'
                        ),
                        hovertemplate=f'<b>{instituicao}</b> ({periodo_subseq})<br>{x_label_n2}: %{{x:{format_x_n2["tickformat"]}}}{format_x_n2["ticksuffix"]}<br>{y_label_n2}: %{{y:{format_y_n2["tickformat"]}}}{format_y_n2["ticksuffix"]}<extra></extra>',
                        legendgroup=instituicao,
                        showlegend=True
                    ))

                    # Adiciona seta (annotation) para indicar direção
                    fig_scatter_n2.add_annotation(
                        x=x2,
                        y=y2,
                        ax=x1,
                        ay=y1,
                        xref='x',
                        yref='y',
                        axref='x',
                        ayref='y',
                        showarrow=True,
                        arrowhead=2,
                        arrowsize=1.5,
                        arrowwidth=2,
                        arrowcolor=cor,
                        opacity=0.7
                    )

                # Título do gráfico n=2
                if bancos_selecionados_n2:
                    titulo_scatter_n2 = f'{scatter_internal_to_display.get(var_y_n2, var_y_n2)} vs {scatter_internal_to_display.get(var_x_n2, var_x_n2)} - {periodo_inicial} → {periodo_subseq} ({len(bancos_comuns)} bancos)'
                else:
                    titulo_scatter_n2 = f'{scatter_internal_to_display.get(var_y_n2, var_y_n2)} vs {scatter_internal_to_display.get(var_x_n2, var_x_n2)} - {periodo_inicial} → {periodo_subseq} ({pool_scatter})'

                fig_scatter_n2.update_layout(
                    title=titulo_scatter_n2,
                    xaxis_title=scatter_internal_to_display.get(var_x_n2, var_x_n2),
                    yaxis_title=scatter_internal_to_display.get(var_y_n2, var_y_n2),
                    height=650,
                    plot_bgcolor='#f8f9fa',
                    paper_bgcolor='white',
                    showlegend=True,
                    legend=dict(orientation="v", yanchor="top", y=1, xanchor="left", x=1.02),
                    xaxis=dict(
                        tickformat=format_x_n2['tickformat'],
                        tickprefix=format_x_n2.get('tickprefix', ''),
                        ticksuffix=format_x_n2['ticksuffix'],
                    ),
                    yaxis=dict(
                        tickformat=format_y_n2['tickformat'],
                        tickprefix=format_y_n2.get('tickprefix', ''),
                        ticksuffix=format_y_n2['ticksuffix'],
                    ),
                    font=dict(family='IBM Plex Sans')
                )

                st.plotly_chart(fig_scatter_n2, width='stretch')

                _scatter_n2_footers = [
                    get_help_text(label)
                    for label in (
                        scatter_internal_to_display.get(var_x_n2, var_x_n2),
                        scatter_internal_to_display.get(var_y_n2, var_y_n2),
                    )
                ]
                _scatter_n2_footers = [footer for footer in _scatter_n2_footers if footer]
                if _scatter_n2_footers:
                    with st.expander("Definições", expanded=False, icon=":material/menu_book:"):
                        st.markdown("\n\n".join(_scatter_n2_footers))

                # Legenda explicativa
                st.caption("○ Círculo vazio = período inicial | ● Círculo cheio = período subsequente | → Seta indica direção da movimentação")

                if st.session_state.get("modo_diagnostico"):
                    with st.expander("diagnóstico scatter n=2"):
                        st.caption(f"Memória df_p1: {_df_mem_mb(df_p1):.2f} MB")
                        st.caption(f"Memória df_p2: {_df_mem_mb(df_p2):.2f} MB")
                        st.caption(f"Recorte derivado p1: {diag_scatter_derived_p1.get('linhas', 0)} linhas")
                        st.caption(f"Recorte derivado p2: {diag_scatter_derived_p2.get('linhas', 0)} linhas")
                        st.caption(f"Memória recorte derivado p1: {diag_scatter_derived_p1.get('mem_mb', 0):.2f} MB")
                        st.caption(f"Memória recorte derivado p2: {diag_scatter_derived_p2.get('mem_mb', 0):.2f} MB")
                        st.caption(f"Tempo recorte derivado p1: {diag_scatter_derived_p1.get('tempo_s', 0):.3f}s")
                        st.caption(f"Tempo recorte derivado p2: {diag_scatter_derived_p2.get('tempo_s', 0):.3f}s")
                        st.caption(f"Métricas derivadas t=2: {'carregadas' if scatter_t2_usa_derivadas else 'puladas'}")
                        st.caption(f"Tempo períodos t=2: {scatter_diag_tempos.get('periodos_t2_s', 0):.3f}s")

    else:
        st.caption("Use o botão de carregamento acima para abrir o Scatter imediatamente.")
