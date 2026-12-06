"""Tela Carteira 4.966, visão Carteiras C1 a C5.

Código da tela movido do app1.py sem mudança de lógica. `render` recebe os
globais do app1 (`globals()`); os nomes que a tela usa de lá vêm listados no início.
"""
import json
import pandas as pd
import re
import streamlit as st


def render(api):
    APP_DIR = api["APP_DIR"]
    CARTEIRA_4966_COLOR_NOTE = api["CARTEIRA_4966_COLOR_NOTE"]
    CARTEIRA_4966_GLOSSARY_ROWS = api["CARTEIRA_4966_GLOSSARY_ROWS"]
    CARTEIRA_4966_VARIATION_NOTE = api["CARTEIRA_4966_VARIATION_NOTE"]
    _CARTEIRA_4966_RELEASE_MANIFEST_URL = api["_CARTEIRA_4966_RELEASE_MANIFEST_URL"]
    _EXPECTED_CACHE_RELEASE_TAG = api["_EXPECTED_CACHE_RELEASE_TAG"]
    _carregar_manifest_release_cache = api["_carregar_manifest_release_cache"]
    _carteira_4966_release_token = api["_carteira_4966_release_token"]
    _carteira_4966_rotulo_periodo = api["_carteira_4966_rotulo_periodo"]
    _indice_default_itau_unibanco = api["_indice_default_itau_unibanco"]
    _nav_para_menu = api["_nav_para_menu"]
    _popover_exportar = api["_popover_exportar"]
    _resolver_coluna_peers = api["_resolver_coluna_peers"]
    build_carteira_4966_excel = api["build_carteira_4966_excel"]
    build_carteira_4966_model = api["build_carteira_4966_model"]
    build_carteira_4966_raw_excel = api["build_carteira_4966_raw_excel"]
    canonicalize_institution_history = api["canonicalize_institution_history"]
    carteira_4966_audit_dataframe = api["carteira_4966_audit_dataframe"]
    carteira_4966_quality_dataframe = api["carteira_4966_quality_dataframe"]
    carteira_4966_quality_issue_message = api["carteira_4966_quality_issue_message"]
    carteira_4966_source_periods = api["carteira_4966_source_periods"]
    carteira_4966_variation_dataframe = api["carteira_4966_variation_dataframe"]
    load_carteira_4966_ativo_periods = api["load_carteira_4966_ativo_periods"]
    load_carteira_4966_data = api["load_carteira_4966_data"]
    normalize_institution_code = api["normalize_institution_code"]
    ordenar_periodos = api["ordenar_periodos"]
    periodo_para_exibicao = api["periodo_para_exibicao"]
    render_carteira_4966_html = api["render_carteira_4966_html"]

    # =========================================================================
    # ABA CARTEIRA 4.966 - Classificação da Carteira de Crédito Modelo 4966
    # =========================================================================
    carteira_4966_manifest = _carregar_manifest_release_cache(
        _CARTEIRA_4966_RELEASE_MANIFEST_URL,
        _EXPECTED_CACHE_RELEASE_TAG,
    )
    carteira_4966_release_token = _carteira_4966_release_token(carteira_4966_manifest)
    carteira_4966_manifest_payload = json.dumps(
        carteira_4966_manifest,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )

    with st.spinner("Carregando carteira de crédito e provisão..."):
        df_carteira, carteira_4966_cache_status = load_carteira_4966_data(
            carteira_4966_release_token,
            carteira_4966_manifest_payload,
        )

    if df_carteira is not None and not df_carteira.empty:
        if carteira_4966_cache_status.get("warning"):
            st.warning(carteira_4966_cache_status["warning"])
        if carteira_4966_cache_status.get("identity_collision_count"):
            st.warning(
                "Foram encontradas sobreposições de identidade no mesmo período. "
                "A linha oficial mais completa foi priorizada e o nome original permanece nos dados de auditoria."
            )

        col_periodo = "Período" if "Período" in df_carteira.columns else "Periodo"
        instituicoes = (
            sorted(
                {
                    str(instituicao).strip()
                    for instituicao in df_carteira.get("Instituição", pd.Series(dtype="object")).dropna()
                    if str(instituicao).strip()
                },
                key=lambda nome: (nome[0].isdigit(), nome.casefold()),
            )
            if "Instituição" in df_carteira.columns
            else []
        )
        periodos_disponiveis = (
            ordenar_periodos(df_carteira[col_periodo].dropna().unique(), reverso=True)
            if col_periodo in df_carteira.columns
            else []
        )

        if instituicoes and periodos_disponiveis:
            periodo_mais_antigo = ordenar_periodos(periodos_disponiveis, reverso=False)[0]
            periodo_mais_recente = ordenar_periodos(periodos_disponiveis, reverso=True)[0]
            st.caption(
                "C1 a C5 classificam a carteira por tipo de instrumento e garantia; não são os estágios contábeis. "
                f"Dados de {periodo_para_exibicao(periodo_mais_antigo)} a {periodo_para_exibicao(periodo_mais_recente)}."
            )

            col_inst, col_periodos = st.columns([1, 2])
            with col_inst:
                instituicao_selecionada = st.selectbox(
                    "Instituição",
                    instituicoes,
                    index=_indice_default_itau_unibanco(instituicoes),
                    key="carteira_4966_instituicao_v3",
                )

            df_inst = df_carteira[
                df_carteira["Instituição"].astype(str).str.strip().eq(str(instituicao_selecionada).strip())
            ].copy()
            periodos_inst = ordenar_periodos(df_inst[col_periodo].dropna().unique(), reverso=True)
            periodos_contexto = (str(instituicao_selecionada), tuple(str(periodo) for periodo in periodos_inst))
            if st.session_state.get("carteira_4966_periodos_context_v3") != periodos_contexto:
                st.session_state["carteira_4966_periodos_v3"] = list(periodos_inst[:5])
                st.session_state["carteira_4966_periodos_context_v3"] = periodos_contexto

            with col_periodos:
                periodos_selecionados = st.multiselect(
                    "Períodos",
                    periodos_inst,
                    key="carteira_4966_periodos_v3",
                    # Mesmo rótulo do cabeçalho da tabela: Jun/26, não 2/2026.
                    format_func=_carteira_4966_rotulo_periodo,
                    help=(
                        "Os cinco períodos mais recentes são selecionados inicialmente. "
                        "A tabela ordena a leitura do período mais antigo para o mais recente."
                    ),
                )

            if periodos_selecionados:
                periodos_ordenados = ordenar_periodos(periodos_selecionados, reverso=False)
                periodos_fontes = carteira_4966_source_periods(periodos_ordenados)
                df_ativo_inst = pd.DataFrame()
                ativo_load_error = ""
                ativo_load_warning = ""

                with st.spinner("Compondo o modelo 4966..."):
                    try:
                        # O Rel. 2 é fixado ao digest do mesmo manifesto da Carteira 4.966.
                        # A canonicalização vem antes do filtro institucional para preservar
                        # aliases históricos sem CodInst.
                        df_ativo_periodos, ativo_cache_status = load_carteira_4966_ativo_periods(
                            carteira_4966_release_token,
                            carteira_4966_manifest_payload,
                            periodos_fontes,
                        )
                        if not ativo_cache_status.get("valid"):
                            ativo_load_error = str(
                                ativo_cache_status.get("error")
                                or "fonte de provisão indisponível"
                            )
                        ativo_load_warning = str(ativo_cache_status.get("warning") or "")
                        if df_ativo_periodos is not None and not df_ativo_periodos.empty:
                            df_ativo_canonico = canonicalize_institution_history(
                                df_ativo_periodos,
                                base_dir=APP_DIR,
                            )
                            selected_codes = set()
                            if "CodInst" in df_inst.columns:
                                selected_codes = {
                                    normalized
                                    for value in df_inst["CodInst"].dropna().tolist()
                                    if (normalized := normalize_institution_code(value))
                                }

                            mask_nome = df_ativo_canonico["Instituição"].astype(str).str.strip().eq(
                                str(instituicao_selecionada).strip()
                            )
                            mask_codigo = pd.Series(False, index=df_ativo_canonico.index)
                            if selected_codes and "CodInst" in df_ativo_canonico.columns:
                                mask_codigo = (
                                    df_ativo_canonico["CodInst"]
                                    .map(normalize_institution_code)
                                    .isin(selected_codes)
                                )
                            df_ativo_inst = df_ativo_canonico[mask_nome | mask_codigo].copy()
                    except Exception as exc:
                        ativo_load_error = str(exc)
                        df_ativo_inst = pd.DataFrame()

                    modelo_4966 = build_carteira_4966_model(
                        df_inst,
                        df_ativo_inst,
                        periodos_ordenados,
                    )

                base_label = (
                    modelo_4966.period_labels.get(modelo_4966.base_period, "N/D")
                    if modelo_4966.base_period
                    else "N/D"
                )
                # Uma linha de unidade; as regras de leitura ficam no (i) "Como ler".
                with st.container(horizontal=True, vertical_alignment="center", key="carteira_4966_leitura"):
                    st.caption(f"R$ milhões. Percentuais sobre a carteira total de {base_label}.", width="content")
                    with st.popover("Como ler", icon=":material/info:", type="tertiary"):
                        st.markdown(
                            f"**Base.** Carteira total de {base_label} = 100%. Classificação: % dessa base; "
                            "vencidos: % da carteira do mesmo período.\n\n"
                            f"**Variações.** {CARTEIRA_4966_VARIATION_NOTE}\n\n"
                            f"**Cores.** {CARTEIRA_4966_COLOR_NOTE}\n\n"
                            "**Marcadores.** Células com * exigem validação; o diagnóstico está na própria célula e nos "
                            "alertas. N/D preserva informações ou cálculos indisponíveis. Os limites de atenção são "
                            "verificações de consistência do app, descritas no mini-glossário.\n\n"
                            "**Carteira de referência.** Total Geral do Rel. 16. A Evolução e o Peers usam a "
                            "Carteira de Crédito Bruta do Rel. 2 (Ativo), que tem outro total; compare sempre pela mesma."
                        )

                critical_quality_issues = [
                    issue
                    for issue in modelo_4966.quality_issues
                    if issue.severity == "critical"
                ]
                warning_quality_issues = [
                    issue
                    for issue in modelo_4966.quality_issues
                    if issue.severity == "warning"
                ]
                if critical_quality_issues:
                    st.error(
                        "**Alertas de confiabilidade do modelo 4966 (*)**\n\n"
                        + "\n".join(
                            "- "
                            + carteira_4966_quality_issue_message(issue).replace("$", r"\$")
                            for issue in critical_quality_issues
                        )
                        + "\n\nOs valores permanecem visíveis para auditoria, mas não devem ser usados "
                        "sem validação no IFData."
                    )
                if warning_quality_issues:
                    st.warning(
                        "**Dados sinalizados para validação (*)**\n\n"
                        + "\n".join(
                            "- "
                            + carteira_4966_quality_issue_message(issue).replace("$", r"\$")
                            for issue in warning_quality_issues
                        )
                    )

                st.markdown(
                    render_carteira_4966_html(modelo_4966),
                    unsafe_allow_html=True,
                )

                missing_delinquency = [
                    period
                    for period in modelo_4966.periods
                    if modelo_4966.cells["delinquency"][period].primary is None
                ]
                if missing_delinquency:
                    missing_labels = ", ".join(modelo_4966.period_labels[period] for period in missing_delinquency)
                    st.caption(
                        f"N/D em vencidos acima de 90 dias para {missing_labels}: "
                        "a coluna Inadimplência não possui valor publicado na base do Relatório 16 "
                        "para a instituição nesses períodos."
                    )

                if modelo_4966.missing_provision_periods:
                    missing_labels = ", ".join(
                        modelo_4966.period_labels[period]
                        for period in modelo_4966.missing_provision_periods
                    )
                    st.caption(
                        f"N/D em provisão para {missing_labels}: não houve correspondência segura "
                        "com a tabela Ativo ou a Perda Esperada não foi publicada."
                    )
                if ativo_load_error:
                    st.warning(
                        "A carteira foi carregada, mas a fonte de provisão está temporariamente indisponível. "
                        "As linhas correspondentes permanecem como N/D."
                    )
                elif ativo_load_warning:
                    st.warning(
                        "A Perda Esperada foi carregada sem confirmação de integridade pelo manifesto do "
                        "release. Os valores permanecem visíveis, mas devem ser validados na fonte."
                    )

                exterior_col = _resolver_coluna_peers(df_inst, ["Total Exterior"])
                if exterior_col:
                    exterior_visivel = pd.to_numeric(
                        df_inst[df_inst[col_periodo].isin(periodos_ordenados)][exterior_col],
                        errors="coerce",
                    ).abs().fillna(0).gt(0.005).any()
                    if exterior_visivel:
                        st.caption(
                            "A carteira total inclui o exterior, que não tem linha própria nesta visão; "
                            "o valor está no Excel de dados."
                        )

                with st.expander("Dados para auditoria"):
                    quality_dataframe = carteira_4966_quality_dataframe(modelo_4966)
                    if not quality_dataframe.empty:
                        st.markdown("**Alertas de qualidade do modelo 4966**")
                        st.dataframe(
                            quality_dataframe,
                            hide_index=True,
                            width="stretch",
                        )
                    st.dataframe(
                        carteira_4966_audit_dataframe(modelo_4966),
                        hide_index=True,
                        width="stretch",
                    )
                    st.markdown("**Variações e referências**")
                    st.dataframe(carteira_4966_variation_dataframe(modelo_4966), hide_index=True, width="stretch")

                periodo_nome = "_".join(
                    modelo_4966.period_labels[period].replace("/", "-")
                    for period in modelo_4966.periods
                )
                instituicao_nome = re.sub(
                    r"[^A-Za-z0-9_\-]+",
                    "_",
                    str(instituicao_selecionada),
                )[:45]
                _df_inst_fontes = df_inst[df_inst[col_periodo].isin(periodos_fontes)]
                _popover_exportar("carteira_4966", [
                    (
                        "Excel, classificação da carteira",
                        lambda: build_carteira_4966_excel(modelo_4966),
                        f"Classificacao_Carteira_4966_{instituicao_nome}_{periodo_nome}.xlsx",
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    ),
                    (
                        "Excel, dados",
                        lambda: build_carteira_4966_raw_excel(modelo_4966, _df_inst_fontes, df_ativo_inst),
                        f"Carteira_4966_Dados_{instituicao_nome}_{periodo_nome}.xlsx",
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    ),
                ])

                with st.expander("Metodologia", expanded=False, icon=":material/menu_book:"):
                    st.dataframe(
                        pd.DataFrame(CARTEIRA_4966_GLOSSARY_ROWS),
                        hide_index=True,
                        width="stretch",
                    )
                    st.caption(
                        "Fontes: BCB IFData, Relatório 16 para carteira e inadimplência; "
                        "Relatório 2 Ativo, visão Conglomerado Prudencial, para Perda Esperada."
                    )
            else:
                st.info("Selecione ao menos um período para visualizar os dados.")
        else:
            st.warning("Os dados de Carteira 4.966 não contêm instituições ou períodos válidos.")
            st.caption(f"Colunas disponíveis: {df_carteira.columns.tolist()[:10]}.")
    else:
        st.warning("Dados da Carteira 4.966 (Relatório 16) não disponíveis.")
        if carteira_4966_cache_status.get("error"):
            st.error(carteira_4966_cache_status["error"])
        st.info(
            "O app não encontrou uma base completa e validada no release curado. "
            "Atualize os Relatórios 16 e 2 antes de tentar novamente."
        )
        st.button(
            "Ir para Atualizar Base",
            width="stretch",
            key="carteira_4966_ir_atualizar_base",
            on_click=_nav_para_menu,
            args=("Atualizar Base",),
        )
