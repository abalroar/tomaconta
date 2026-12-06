"""Tela Atualizar Base.

Código da tela movido do app1.py sem mudança de lógica. `render` recebe os
globais do app1 (`globals()`); os nomes que a tela usa de lá vêm listados no início.
"""
from datetime import datetime
from datetime import timedelta
from pathlib import Path
import hmac
import pandas as pd
import streamlit as st
import threading


def render(api):
    APP_DIR = api["APP_DIR"]
    CacheManager = api["CacheManager"]
    _carregar_bloprud_conta_por_periodos = api["_carregar_bloprud_conta_por_periodos"]
    _carregar_checkpoint_atualizacao = api["_carregar_checkpoint_atualizacao"]
    _carregar_status_atualizacao = api["_carregar_status_atualizacao"]
    _catalogo_contas_bloprudencial = api["_catalogo_contas_bloprudencial"]
    _cosif_4010_fgc_referencias = api["_cosif_4010_fgc_referencias"]
    _diagnostico_mapeamento_instituicoes = api["_diagnostico_mapeamento_instituicoes"]
    _expected_periods_publicacao = api["_expected_periods_publicacao"]
    _get_cosif_4010_cache = api["_get_cosif_4010_cache"]
    _get_sgs_credit_cache = api["_get_sgs_credit_cache"]
    _intervalo_periodos_cache = api["_intervalo_periodos_cache"]
    _limpar_checkpoint_atualizacao = api["_limpar_checkpoint_atualizacao"]
    _limpar_status_atualizacao = api["_limpar_status_atualizacao"]
    _materializar_dependencias_publicacao = api["_materializar_dependencias_publicacao"]
    _normalizar_periodo_cache = api["_normalizar_periodo_cache"]
    _obter_token_github = api["_obter_token_github"]
    _official_read_snapshot = api["_official_read_snapshot"]
    _ordenar_opcoes_cache_atualizacao = api["_ordenar_opcoes_cache_atualizacao"]
    _prox_periodo_api = api["_prox_periodo_api"]
    _publicar_bundle_release = api["_publicar_bundle_release"]
    _release_config_app = api["_release_config_app"]
    _render_materialization_details = api["_render_materialization_details"]
    _render_runbook_atualizar_base = api["_render_runbook_atualizar_base"]
    _resolver_release_repo = api["_resolver_release_repo"]
    _resolver_release_tag = api["_resolver_release_tag"]
    _resumo_publicacao_consistente = api["_resumo_publicacao_consistente"]
    _salvar_checkpoint_atualizacao = api["_salvar_checkpoint_atualizacao"]
    _salvar_status_atualizacao = api["_salvar_status_atualizacao"]
    _senha_admin_configurada = api["_senha_admin_configurada"]
    _status_cache_atualizacao = api["_status_cache_atualizacao"]
    _validar_token_release_github = api["_validar_token_release_github"]
    _versao_local_cache = api["_versao_local_cache"]
    adapter_update_session = api["adapter_update_session"]
    build_runtime_manifest = api["build_runtime_manifest"]
    checkpoint_view = api["checkpoint_view"]
    describe_support_window = api["describe_support_window"]
    extract_taxas_window = api["extract_taxas_window"]
    filter_supported_periods = api["filter_supported_periods"]
    get_cache_manager = api["get_cache_manager"]
    is_update_running = api["is_update_running"]
    mutation_lock = api["mutation_lock"]
    periodo_para_exibicao = api["periodo_para_exibicao"]
    prepare_run = api["prepare_run"]
    render_module_help = api["render_module_help"]
    run_quarterly_update = api["run_quarterly_update"]
    save_period_window = api["save_period_window"]
    upload_cache_github = api["upload_cache_github"]
    verificar_caches_github = api["verificar_caches_github"]

    st.markdown("## Atualização Base")
    render_module_help("Atualizar Base")
    st.markdown("---")

    # Importar o gerenciador de cache unificado
    from utils.ifdata_cache import CACHES_INFO, gerar_periodos_trimestrais as gerar_periodos_cache
    from utils.ifdata_cache.update_app_bridge import bridge_from_env

    try:
        update_bridge = bridge_from_env()
        if update_bridge is not None and _official_read_snapshot is None:
            raise ValueError("Configure o armazenamento oficial compartilhado antes de ativar o serviço de atualização")
    except Exception as exc:
        st.error(f"Serviço de atualização indisponível: {exc}")
        st.stop()

    # Inicializar gerenciador
    if 'cache_manager' not in st.session_state:
        st.session_state['cache_manager'] = CacheManager()
    cache_manager = st.session_state['cache_manager']
    if _official_read_snapshot is not None:
        cache_manager = get_cache_manager()
    _get_sgs_credit_cache(cache_manager)
    if cache_manager.get_cache("cosif_4010") is None:
        cache_manager.registrar(_get_cosif_4010_cache())
    release_cfg = _release_config_app()
    runtime_manifest = build_runtime_manifest(cache_manager, release_config=release_cfg)
    runtime_caches = runtime_manifest.get("caches", {})
    runtime_gates = runtime_manifest.get("gates", {})

    cache_curado = cache_manager.get_cache("critical_screens")
    if cache_curado is not None and (cache_curado.arquivo_dados.exists() or cache_curado.arquivo_dados_pickle.exists()):
        st.success("critical_screens disponível")
    else:
        st.warning("critical_screens ainda não materializado")

    st.markdown("### Extração de Dados (Admin)")

    senha_input = st.text_input("senha de administrador", type="password", key="senha_admin_atualizacao_nova")

    st.markdown("---")
    st.markdown("### Status dos Caches")

    # Verificar status no GitHub Releases
    github_status = (verificar_caches_github() if update_bridge is None else
                     {"caches": {}, "release_existe": True, "repo": "armazenamento oficial", "tag": _official_read_snapshot.revision_id})
    gh_caches = github_status.get('caches', {})
    publication_column = "Base oficial" if update_bridge is not None else "GitHub"
    caches_info = CACHES_INFO
    caches_disponiveis = _ordenar_opcoes_cache_atualizacao(cache_manager.listar_caches(), caches_info)

    status_data = []
    for tipo_cache in caches_disponiveis:
        info = cache_manager.info(tipo_cache)
        cache_info = caches_info.get(tipo_cache, {})
        gh_info = gh_caches.get(tipo_cache, {})
        runtime_info = runtime_caches.get(tipo_cache, {})
        existe_local = info.get("existe", False)
        if update_bridge is not None:
            gh_info = {"existe": existe_local}
        existe_github = gh_info.get("existe", False)
        periodo_inicial, periodo_final = _intervalo_periodos_cache(info) if existe_local else ("-", "-")

        status_data.append({
            "Cache": cache_info.get("nome_exibicao", tipo_cache),
            "Status": _status_cache_atualizacao(info, gh_info),
            "Local": "Sim" if existe_local else "Não",
            publication_column: "Sim" if existe_github else "Não",
            "Versão local": _versao_local_cache(info) if existe_local else "-",
            "Período inicial": periodo_inicial,
            "Período final": periodo_final,
            "Período máximo": runtime_info.get("max_period") or periodo_final,
            "Fonte local": runtime_info.get("source") or info.get("fonte") or "-",
            "Atualizado em": runtime_info.get("timestamp") or info.get("timestamp_salvamento") or "-",
            "Períodos": str(info.get("total_periodos", 0)) if existe_local else "-",
            "Registros": str(info.get("total_registros", 0)) if existe_local else "-",
            ("Tamanho publicado" if update_bridge is not None else "Tamanho GH"): gh_info.get("tamanho_fmt", "-") if existe_github else "-",
        })

    total_local = sum(1 for s in status_data if s["Local"] == "Sim")
    total_github = sum(1 for s in status_data if s[publication_column] == "Sim")
    total_efemero = sum(1 for s in status_data if s["Status"] == "Somente local")

    col_r1, col_r2, col_r3 = st.columns(3)
    with col_r1:
        st.metric("Caches locais", f"{total_local}/{len(status_data)}")
    with col_r2:
        st.metric("Caches publicados", f"{total_github}/{len(status_data)}")
    with col_r3:
        st.metric("Somente local", total_efemero)

    if update_bridge is not None:
        st.caption(f"Revisão oficial em uso: `{_official_read_snapshot.revision_id}`")
    else:
        st.caption(
            f"Release ativo em runtime: `{release_cfg.repo}@{release_cfg.tag}` "
            f"(repo={release_cfg.repo_source} | tag={release_cfg.tag_source})"
        )

    if total_efemero > 0 and update_bridge is None:
        caches_efemeros = [s["Cache"] for s in status_data if s["Status"] == "Somente local"]
        st.warning(
            "Caches salvos apenas localmente serão perdidos em restart do Streamlit Cloud. "
            f"Pendentes de publicação: {', '.join(caches_efemeros)}."
        )

    with st.expander("ver detalhes dos caches", expanded=False):
        df_status = pd.DataFrame(status_data)
        st.dataframe(df_status, width='stretch', hide_index=True)
        st.caption("Status publicado = persistido na base oficial compartilhada." if update_bridge is not None else
                   "Status publicado = persistido em GitHub Releases. Status somente local = efêmero no Streamlit Cloud.")
        if not github_status.get('release_existe'):
            st.error(f"Release não acessível: {github_status.get('erro', 'erro desconhecido')}")
        elif update_bridge is None:
            st.caption(
                f"Repositório: `{github_status.get('repo')}` | Tag: `{github_status.get('tag')}` | "
                f"Manifesto global: {'Sim' if github_status.get('manifesto', {}).get('existe') else 'Não'}"
            )

    with st.expander("diagnóstico operacional de release", expanded=False):
        runtime_rows = []
        for cache_name, record in runtime_caches.items():
            runtime_rows.append(
                {
                    "Cache": cache_name,
                    "Fonte local": record.get("source"),
                    "Período máximo": record.get("max_period") or "-",
                    "Timestamp": record.get("timestamp") or "-",
                    "Registros": record.get("record_count") or 0,
                    "Períodos": record.get("period_count") or 0,
                    "SHA256": (record.get("sha256") or "")[:12],
                }
            )
        if runtime_rows:
            st.dataframe(pd.DataFrame(runtime_rows), width="stretch", hide_index=True)
        for gate_key, gate in runtime_gates.items():
            status_txt = "OK" if gate.get("success") else "ERRO"
            st.caption(f"{status_txt} | {gate.get('label')}: {gate.get('message')}")

    if update_bridge is None:
        _render_runbook_atualizar_base(
            runtime_gates=runtime_gates,
            total_efemero=total_efemero,
            release_cfg=release_cfg,
        )

    st.markdown("### Canonização de Instituições")
    diagnostico_map = _diagnostico_mapeamento_instituicoes(cache_manager, st.session_state.get("df_aliases"))
    c1, c2, c3 = st.columns(3)
    with c1:
        st.metric("Cobertura canônica", f"{diagnostico_map['cobertura_pct']:.1f}%")
    with c2:
        st.metric("Códigos nos caches", f"{diagnostico_map['total_codigos_cache']:,}".replace(",", "."))
    with c3:
        st.metric("Códigos resolvidos", f"{diagnostico_map['total_codigos_alias']:,}".replace(",", "."))

    status_diag = diagnostico_map.get("status")
    if status_diag == "sem_coluna_codigo":
        st.warning(
            "Não foi possível calcular cobertura canônica por código com os dados atuais: "
            "nenhum cache carregado contém simultaneamente coluna de código e coluna de instituição."
        )
    elif status_diag == "sem_cache_manager":
        st.error("Gerenciador de cache indisponível para executar a auditoria de mapeamento.")

    with st.expander("auditoria de canonização", expanded=False):
        detalhes_cache = diagnostico_map.get("detalhes_cache", pd.DataFrame())
        if not detalhes_cache.empty:
            st.caption("Diagnóstico de colunas por cache (rastreabilidade da auditoria).")
            st.dataframe(detalhes_cache, width='stretch', hide_index=True)

        conflitos_alias = diagnostico_map["conflitos_alias"]
        sem_alias = diagnostico_map["sem_alias"]
        divergencias_nome = diagnostico_map["divergencias_nome"]
        placeholder_if = diagnostico_map["placeholder_if"]

        st.caption("Conflitos canônicos (mesmo nome canônico ligado a múltiplos códigos).")
        if conflitos_alias.empty:
            st.info("Nenhum conflito canônico detectado para os códigos carregados.")
        else:
            st.dataframe(conflitos_alias, width='stretch', hide_index=True)

        st.caption("Instituições ainda não resolvidas por código nos caches auditáveis.")
        if sem_alias.empty:
            st.info("Nenhuma pendência de resolução por código entre os caches auditáveis.")
        else:
            st.dataframe(sem_alias.head(500), width='stretch', hide_index=True)
            csv_sem_alias = sem_alias.to_csv(index=False).encode("utf-8")
            st.download_button(
                "Exportar pendências (CSV)",
                data=csv_sem_alias,
                file_name="pendencias_mapeamento_instituicoes.csv",
                mime="text/csv",
                key="download_pendencias_mapeamento",
            )

        st.caption("Divergência de nomes para o mesmo código entre caches.")
        if divergencias_nome.empty:
            st.info("Nenhuma divergência de nomenclatura por código nos caches auditáveis.")
        else:
            st.dataframe(divergencias_nome, width='stretch', hide_index=True)

        st.caption("Placeholders [IF xxxx] ainda persistidos nos caches.")
        if placeholder_if.empty:
            st.info("Nenhum placeholder detectado.")
        else:
            st.dataframe(placeholder_if.head(500), width='stretch', hide_index=True)

    senha_admin = _senha_admin_configurada()
    if not senha_admin:
        st.warning("Área administrativa desativada: defina TOMACONTA_ADMIN_PASSWORD nos Secrets ou no ambiente.")
    if senha_admin and hmac.compare_digest(senha_input.encode("utf-8"), senha_admin.encode("utf-8")):
        from tabs.financial_update_panel import render as render_financial_update
        render_financial_update(Path(cache_manager.base_dir), _obter_token_github()[0])
        st.markdown("---")
        st.markdown("### Fontes individuais (avançado)")
        st.caption("Para atualizar a análise financeira, use os botões acima: a extração avulsa de COSIF não passa pelas conferências de contas.")

        # =============================================================
        # SELEÇÃO DO CACHE A ATUALIZAR
        # =============================================================
        st.markdown("#### 1. Selecione o cache a atualizar")

        # Opções de cache com descrição em ordem racional
        opcoes_cache = {
            "principal": "Resumo (Rel. 1) - variáveis selecionadas",
            "capital": "Capital Regulatório (Rel. 5) - variáveis selecionadas",
            "ativo": "Ativo (Rel. 2) - TODAS as variáveis",
            "passivo": "Passivo (Rel. 3) - TODAS as variáveis",
            "dre": "DRE (Rel. 4) - TODAS as variáveis",
            "principal_individual": "Resumo Individual (Rel. 1) - variáveis selecionadas",
            "dre_individual": "DRE Individual (Rel. 4) - TODAS as variáveis",
            "carteira_pf": "Carteira PF (Rel. 11) - TODAS as variáveis",
            "carteira_pj": "Carteira PJ (Rel. 13) - TODAS as variáveis",
            "carteira_instrumentos": "Carteira Instrumentos 4.966 (Rel. 16) - TODAS as variáveis",
            "taxas_juros": "Taxas de Juros (API BCB) - TODOS produtos/instituições",
            "taxas_juros_historico": "Taxas de Juros Histórico (Batch) - ConsultaUnificada + cache publicado",
            "bloprudencial": "Conglomerados Prudenciais (BLOPRUDENCIAL) - CSV mensal",
            "cosif_4010": "COSIF 4010 - todos os nomes (CSV mensal BCB)",
            "spb_meios_pagamento": "Meios de Pagamento (SPB/Olinda BCB) - 12 datasets",
            "mercado_credito_sgs": "Estatísticas Crédito BC (BCData/SGS) - séries mensais agregadas",
            "mercado_imobiliario": "Mercado Imobiliário (Olinda/BCB) - contratação, estoque e imóveis",
        }
        caches_dropdown = [cache for cache in caches_disponiveis if cache in opcoes_cache]

        cache_selecionado = st.selectbox(
            "cache para atualizar",
            options=caches_dropdown,
            format_func=lambda x: opcoes_cache[x],
            key="cache_selecionado"
        )

        # Flag para identificar tipo de extração
        is_taxas_juros = (cache_selecionado == "taxas_juros")
        is_taxas_juros_historico = (cache_selecionado == "taxas_juros_historico")
        is_bloprudencial = (cache_selecionado == "bloprudencial")
        is_cosif_4010 = (cache_selecionado == "cosif_4010")
        is_spb_meios_pagamento = (cache_selecionado == "spb_meios_pagamento")
        is_series_mensais = cache_selecionado in {"mercado_credito_sgs", "mercado_imobiliario"}

        # Mostrar status do cache selecionado
        if is_spb_meios_pagamento:
            cache_spb_status = cache_manager.get_cache("spb_meios_pagamento")
            if cache_spb_status is not None:
                paths_spb = cache_spb_status.dataset_paths()
                existentes_spb = [k for k, p in paths_spb.items() if p.exists()]
                st.info(f"Cache atual SPB: {len(existentes_spb)}/{len(paths_spb)} dataset(s) materializado(s) localmente")
            else:
                st.warning("Cache 'spb_meios_pagamento' não está registrado no CacheManager")
        elif is_bloprudencial:
            from utils.ifdata_cache.official_store import get_official_read_snapshot
            if get_official_read_snapshot() is not None:
                info_bloprud = cache_manager.info("bloprudencial")
                if info_bloprud.get("existe"):
                    st.info(f"Cache oficial BLOPRUDENCIAL: {info_bloprud.get('total_periodos', 0)} períodos, {info_bloprud.get('total_registros', 0):,} registros")
                else:
                    st.warning("BLOPRUDENCIAL não incluído na revisão oficial")
            else:
                cache_bloprud_status = cache_manager.get_cache("bloprudencial")
                base_bloprud = (cache_bloprud_status.base_dir if cache_bloprud_status else APP_DIR) / "data/cache/bcb_bloprudencial"
                zips_dir = base_bloprud / "zips"
                csv_dir = base_bloprud / "csv"
                total_zips = len(list(zips_dir.glob("*.zip"))) if zips_dir.exists() else 0
                total_csv = len(list(csv_dir.glob("*.csv"))) if csv_dir.exists() else 0
                if total_zips > 0 or total_csv > 0:
                    st.info(f"Cache atual BLOPRUDENCIAL: {total_zips} ZIP(s), {total_csv} CSV(s)")
                else:
                    st.warning("Cache BLOPRUDENCIAL ainda não existe")
        else:
            info_selecionado = cache_manager.info(cache_selecionado)
            if info_selecionado.get("existe"):
                st.info(f"Cache atual: {info_selecionado.get('total_periodos', 0)} períodos, {info_selecionado.get('total_registros', 0):,} registros")
            else:
                st.warning(f"Cache '{cache_selecionado}' não existe ainda")

        # =============================================================
        # MODO DE ATUALIZAÇÃO
        # =============================================================
        st.markdown("#### 2. Modo de atualização")

        rotulo_overwrite = (
            "Reprocessar janela (preserva demais meses)" if cache_selecionado == "mercado_imobiliario"
            else "Overwrite (substitui todo o cache)"
        )
        modo_atualizacao = st.radio(
            "modo",
            options=["incremental", "overwrite"],
            format_func=lambda x: "Incremental (adiciona/atualiza períodos)" if x == "incremental" else rotulo_overwrite,
            horizontal=True,
            key="modo_atualizacao"
        )

        if modo_atualizacao == "overwrite":
            if cache_selecionado == "mercado_imobiliario":
                st.caption("Reconsulta os meses selecionados e preserva o histórico fora da janela. Para revisar tudo, escolha início em abril/2014.")
            else:
                st.warning("Modo OVERWRITE: todos os dados existentes serão substituídos!")

        # =============================================================
        # SELEÇÃO DE PERÍODOS
        # =============================================================
        st.markdown("#### 3. Selecione o período de extração")

        # Taxas de Juros usa seleção de data (diário), demais usam trimestral
        if is_spb_meios_pagamento:
            st.caption(
                "Pagamentos: cada um dos 12 datasets exige apenas UMA chamada à API Olinda "
                "(filtro de período é cumulativo) — a materialização busca o histórico completo por dataset."
            )
            cache_spb_sel = cache_manager.get_cache("spb_meios_pagamento")
            datasets_spb_disponiveis = list(cache_spb_sel.dataset_paths().keys()) if cache_spb_sel is not None else []
            datasets_spb_selecionados = st.multiselect(
                "datasets a atualizar (vazio = todos os 12)",
                options=datasets_spb_disponiveis,
                default=[],
                key="spb_datasets_selecionados",
            )
            st.caption(
                f"Serão processados {len(datasets_spb_selecionados) or len(datasets_spb_disponiveis)} dataset(s)."
            )
            periodos_extrair = None

        elif is_series_mensais:
            if cache_selecionado == "mercado_imobiliario":
                st.caption("Mercado Imobiliário: séries mensais Olinda/BCB. O modo incremental revisa os últimos 12 meses; selecione início anterior para revisar o histórico. BNDU excluído. Risco da Operação: histórico até dez/2024.")
                inicio_padrao_series = cache_manager.get_cache(cache_selecionado).default_start()
            else:
                st.caption("Estatísticas Crédito BC: séries mensais via BCData/SGS, materializadas em formato longo.")
                inicio_padrao_series = datetime(2011, 1, 1).date()
            col_data1, col_data2 = st.columns(2)
            hoje_sgs = datetime.now().date()
            with col_data1:
                data_inicio_sgs = st.date_input(
                    "Data inicial",
                    value=inicio_padrao_series,
                    min_value=datetime(1990, 1, 1).date(),
                    max_value=hoje_sgs,
                    key="imob_data_inicio_extracao" if cache_selecionado == "mercado_imobiliario" else "sgs_credit_data_inicio_extracao",
                    format="DD/MM/YYYY",
                )
            with col_data2:
                data_fim_sgs = st.date_input(
                    "Data final",
                    value=hoje_sgs,
                    min_value=datetime(1990, 1, 1).date(),
                    max_value=hoje_sgs,
                    key="imob_data_fim_extracao" if cache_selecionado == "mercado_imobiliario" else "sgs_credit_data_fim_extracao",
                    format="DD/MM/YYYY",
                )
            if data_inicio_sgs > data_fim_sgs:
                st.error("Data inicial deve ser menor ou igual à data final.")
            periodos_extrair = None

        elif is_taxas_juros_historico:
            st.caption("Taxas de Juros Histórico: ingestão batch por janelas diárias oficiais (`ConsultaDatas` + `ConsultaUnificada`).")
            st.info(
                "Fluxo recomendado para reconstrução robusta do histórico. "
                "O processamento é resumível e pode ser executado em chunks para evitar travamentos."
            )

            col_data1, col_data2 = st.columns(2)
            hoje = datetime.now()
            data_minima_tj_hist = datetime(2012, 1, 2)

            with col_data1:
                data_inicio_tj_hist = st.date_input(
                    "Data inicial",
                    value=max(data_minima_tj_hist.date(), (hoje - timedelta(days=365 * 4)).date()),
                    min_value=data_minima_tj_hist.date(),
                    max_value=hoje.date(),
                    key="taxas_juros_hist_data_inicio_extracao",
                    format="DD/MM/YYYY",
                )

            with col_data2:
                data_fim_tj_hist = st.date_input(
                    "Data final",
                    value=hoje.date(),
                    min_value=data_minima_tj_hist.date(),
                    max_value=hoje.date(),
                    key="taxas_juros_hist_data_fim_extracao",
                    format="DD/MM/YYYY",
                )

            col_hist_1, col_hist_2 = st.columns(2)
            with col_hist_1:
                max_janelas_tj_hist = st.number_input(
                    "Máx. de janelas por execução",
                    min_value=10,
                    max_value=500,
                    value=180,
                    step=10,
                    key="taxas_juros_hist_max_janelas",
                    help="Chunk seguro por execução. O progresso fica salvo em staging.",
                )
            with col_hist_2:
                reprocessar_cauda_tj_hist = st.number_input(
                    "Reprocessar últimas janelas",
                    min_value=0,
                    max_value=120,
                    value=20,
                    step=5,
                    key="taxas_juros_hist_cauda",
                    help="Reconsulta uma cauda móvel para capturar revisões retroativas do BCB.",
                )

            st.caption(
                f"Janela selecionada: {data_inicio_tj_hist.strftime('%d/%m/%Y')} até {data_fim_tj_hist.strftime('%d/%m/%Y')} | "
                f"chunk atual de até {int(max_janelas_tj_hist)} janela(s) por execução."
            )
            periodos_extrair = None

        elif is_taxas_juros:
            st.caption("⚠️ Taxas de Juros: extração completa de TODOS os produtos e TODAS as instituições")
            st.warning(
                "Este fluxo de atualização é pesado e voltado a reconstrução de cache completo. "
                "Para análise ao vivo no app, use a aba `Taxas de Juros por Produto`."
            )

            col_data1, col_data2 = st.columns(2)

            hoje = datetime.now()
            data_minima_tj = hoje - timedelta(days=365*3)  # 3 anos de histórico

            with col_data1:
                data_inicio_tj = st.date_input(
                    "Data inicial",
                    value=hoje - timedelta(days=365),  # 1 ano atrás por padrão
                    min_value=data_minima_tj.date(),
                    max_value=hoje.date(),
                    key="taxas_juros_data_inicio_extracao",
                    format="DD/MM/YYYY"
                )

            with col_data2:
                data_fim_tj = st.date_input(
                    "Data final",
                    value=hoje.date(),
                    min_value=data_minima_tj.date(),
                    max_value=hoje.date(),
                    key="taxas_juros_data_fim_extracao",
                    format="DD/MM/YYYY"
                )

            st.caption(f"Período selecionado: {data_inicio_tj.strftime('%d/%m/%Y')} até {data_fim_tj.strftime('%d/%m/%Y')}")
            st.info("A extração inclui paginação completa ($skip/$top) para garantir que todos os dados sejam capturados sem truncamento.")

            # Não precisa de periodos_extrair para taxas_juros
            periodos_extrair = None

        elif is_bloprudencial or is_cosif_4010:
            st.caption("COSIF: extração mensal dos arquivos estáticos no site do BCB")
            anos_mensais = list(range(2015, 2031))
            meses_mensais = [f"{m:02d}" for m in range(1, 13)]
            info_bloprudencial_local = cache_manager.info(cache_selecionado)
            periodos_bloprudencial = sorted(
                {p for p in (_normalizar_periodo_cache(x) for x in info_bloprudencial_local.get("periodos", [])) if p}
            )
            periodo_bloprudencial_default = periodos_bloprudencial[-1] if periodos_bloprudencial else ("202606" if is_cosif_4010 else "202512")
            ano_bloprudencial_default = int(periodo_bloprudencial_default[:4])
            mes_bloprudencial_default = periodo_bloprudencial_default[4:6]
            if ano_bloprudencial_default not in anos_mensais:
                ano_bloprudencial_default = 2025
            if mes_bloprudencial_default not in meses_mensais:
                mes_bloprudencial_default = "12"
            col1, col2 = st.columns(2)
            with col1:
                ano_i = st.selectbox(
                    "ano inicial",
                    anos_mensais,
                    index=anos_mensais.index(ano_bloprudencial_default),
                    key="ano_i_bloprudencial",
                )
                mes_i = st.selectbox(
                    "mês inicial",
                    meses_mensais,
                    index=meses_mensais.index(mes_bloprudencial_default),
                    key="mes_i_bloprudencial",
                )
            with col2:
                ano_f = st.selectbox(
                    "ano final",
                    anos_mensais,
                    index=anos_mensais.index(ano_bloprudencial_default),
                    key="ano_f_bloprudencial",
                )
                mes_f = st.selectbox(
                    "mês final",
                    meses_mensais,
                    index=meses_mensais.index(mes_bloprudencial_default),
                    key="mes_f_bloprudencial",
                )

            inicio = int(f"{ano_i}{mes_i}")
            fim = int(f"{ano_f}{mes_f}")
            if inicio > fim:
                st.error("Período inicial deve ser menor ou igual ao período final")
                periodos_extrair = []
            else:
                periodos_extrair = []
                ano_mes = inicio
                while ano_mes <= fim:
                    ym_str = str(ano_mes)
                    periodos_extrair.append(ym_str)
                    ano = int(ym_str[:4])
                    mes = int(ym_str[4:6])
                    if mes == 12:
                        ano += 1
                        mes = 1
                    else:
                        mes += 1
                    ano_mes = int(f"{ano}{mes:02d}")

            if periodos_extrair:
                st.caption(
                    f"Serão processadas {len(periodos_extrair)} competências: "
                    f"{periodos_extrair[0][4:6]}/{periodos_extrair[0][:4]} até {periodos_extrair[-1][4:6]}/{periodos_extrair[-1][:4]}"
                )

        else:
            info_cache_local = cache_manager.info(cache_selecionado)
            ultimo_periodo_local = None
            if info_cache_local.get("periodos"):
                try:
                    ultimo_periodo_local = sorted(
                        info_cache_local["periodos"],
                        key=lambda p: (int(p.split("/")[1]), int(p.split("/")[0])),
                    )[-1]
                except Exception:
                    ultimo_periodo_local = None

            prox_periodo_sugerido = _prox_periodo_api(ultimo_periodo_local) if ultimo_periodo_local else ""
            anos_trimestrais = list(range(2015, 2029))
            trimestres = ['03', '06', '09', '12']

            periodo_api_default = _normalizar_periodo_cache(ultimo_periodo_local) if ultimo_periodo_local else "202512"
            try:
                ano_default = int(periodo_api_default[:4])
                mes_default = periodo_api_default[4:6]
            except Exception:
                ano_default = 2025
                mes_default = "12"
            if ano_default not in anos_trimestrais:
                ano_default = 2025
            if mes_default not in trimestres:
                mes_default = "12"
            ano_i_default = ano_f_default = ano_default
            mes_i_default = mes_f_default = mes_default

            col1, col2 = st.columns(2)
            with col1:
                ano_i = st.selectbox("ano inicial", anos_trimestrais, index=anos_trimestrais.index(ano_i_default), key="ano_i_unificado")
                mes_i = st.selectbox("trimestre inicial", trimestres, index=trimestres.index(mes_i_default), key="mes_i_unificado")
            with col2:
                ano_f = st.selectbox("ano final", anos_trimestrais, index=anos_trimestrais.index(ano_f_default), key="ano_f_unificado")
                mes_f = st.selectbox("trimestre final", trimestres, index=trimestres.index(mes_f_default), key="mes_f_unificado")

            if prox_periodo_sugerido:
                st.caption(
                    f"Sugestão com base no cache local: próximo período após {periodo_para_exibicao(ultimo_periodo_local)} = "
                    f"{prox_periodo_sugerido[4:6]}/{prox_periodo_sugerido[:4]}."
                )

            periodos_extrair = gerar_periodos_cache(ano_i, mes_i, ano_f, mes_f)
            if periodos_extrair:
                st.caption(f"Serão extraídos {len(periodos_extrair)} períodos: {periodos_extrair[0][4:6]}/{periodos_extrair[0][:4]} até {periodos_extrair[-1][4:6]}/{periodos_extrair[-1][:4]}")
                periodos_suportados, periodos_ignorados = filter_supported_periods(cache_selecionado, periodos_extrair)
                if periodos_ignorados:
                    periodo_min = periodos_ignorados[0]
                    periodo_max = periodos_ignorados[-1]
                    st.warning(
                        f"`{cache_selecionado}` {describe_support_window(cache_selecionado)}. "
                        f"{len(periodos_ignorados)} período(s) fora da janela serão ignorados "
                        f"({periodo_min} até {periodo_max})."
                    )
                    periodos_extrair = periodos_suportados
                    if periodos_extrair:
                        st.caption(
                            f"Janela efetiva após filtro: {periodos_extrair[0][4:6]}/{periodos_extrair[0][:4]} "
                            f"até {periodos_extrair[-1][4:6]}/{periodos_extrair[-1][:4]}."
                        )
                    else:
                        st.error("Nenhum período suportado restou para este cache na janela escolhida.")

        # =============================================================
        # CONFIGURAÇÕES AVANÇADAS
        # =============================================================
        if not is_taxas_juros and not is_taxas_juros_historico and not is_spb_meios_pagamento and not is_series_mensais:
            with st.expander("configurações avançadas"):
                intervalo_save = st.slider(
                    "salvar a cada N períodos",
                    min_value=1,
                    max_value=10,
                    value=4,
                    help="O cache será salvo parcialmente a cada N períodos extraídos para evitar perda de dados",
                    key="intervalo_save"
                )

                if is_bloprudencial:
                    st.caption("Nota: BLOPRUDENCIAL usa endpoint estático por competência YYYYMM")
                else:
                    st.caption("Nota: a extração usa Tipo de Instituição 1 (Conglomerados Prudenciais e Instituições Independentes)")
        else:
            intervalo_save = 1  # Não usado para taxas de juros

        if update_bridge is not None:
            from utils.ifdata_cache.update_external_ui import render_external_update_controls
            external_options = {"intervalo_save": int(intervalo_save), "batch_size": max(int(intervalo_save), 1)}
            if is_cosif_4010:
                external_options = {}
            elif is_taxas_juros:
                external_options = {"start": data_inicio_tj, "end": data_fim_tj}
            elif is_taxas_juros_historico:
                external_options = {"start": data_inicio_tj_hist, "end": data_fim_tj_hist,
                                    "max_windows": int(max_janelas_tj_hist), "reprocess_tail": int(reprocessar_cauda_tj_hist)}
            elif is_series_mensais:
                external_options = {"start": data_inicio_sgs, "end": data_fim_sgs}
            elif is_spb_meios_pagamento:
                external_options = {"datasets": datasets_spb_selecionados or datasets_spb_disponiveis}
            render_external_update_controls(st, update_bridge, cache_selecionado,
                opcoes_cache[cache_selecionado], periodos_extrair or [], modo_atualizacao, external_options)
            st.stop()

        # =============================================================
        # CONFIGURAÇÃO DO TOKEN GITHUB (para publicação)
        # =============================================================
        st.markdown("#### Publicação no GitHub")

        token_auto, token_origem = _obter_token_github()
        release_repo = _resolver_release_repo()
        release_tag = _resolver_release_tag()
        token_validado = False
        st.caption(f"Destino de publicação: repositório `{release_repo}` | tag `{release_tag}`")
        st.caption(f"Ordem de detecção de token: `GITHUB_PAT` → `GH_TOKEN` → `GITHUB_TOKEN` (secrets/env)")

        if token_auto:
            st.success(f"Token GitHub configurado automaticamente ({token_origem})")
            ok_token, msg_token = _validar_token_release_github(release_repo, token_auto, tag=release_tag)
            token_validado = ok_token
            if ok_token:
                st.success(f"Pré-validação de upload: {msg_token}")
            else:
                st.error(f"Pré-validação de upload: {msg_token}")
            gh_token_final = token_auto
        else:
            st.info("Configure `GITHUB_PAT`, `GH_TOKEN` ou `GITHUB_TOKEN` nos Secrets do Streamlit Cloud para upload automático.")
            gh_token_manual = st.text_input(
                "ou insira token manualmente (Contents: Read and write)",
                type="password",
                key="gh_token_unificado",
                help="Fine-grained PAT com Contents: Read and write no repo alvo, ou PAT clássico com escopo repo."
            )
            if gh_token_manual:
                ok_token, msg_token = _validar_token_release_github(release_repo, gh_token_manual, tag=release_tag)
                token_validado = ok_token
                if ok_token:
                    st.success(f"Pré-validação de upload: {msg_token}")
                else:
                    st.error(f"Pré-validação de upload: {msg_token}")
            gh_token_final = gh_token_manual if gh_token_manual else None

        # Armazenar no session_state para usar em outras partes
        st.session_state['_gh_token_unificado'] = gh_token_final
        st.session_state['_gh_token_unificado_validado'] = token_validado

        # =============================================================
        # BOTÃO DE EXTRAÇÃO
        # =============================================================
        st.markdown("#### 4. Executar extração")

        publicar_auto = st.checkbox(
            "publicar automaticamente pacote consistente no GitHub ao concluir",
            value=True if (gh_token_final and token_validado) else False,
            key="publicar_auto",
            help="publica o cache selecionado, tenta recalcular dependentes e envia também `manifest.json`.",
        )
        st.caption(_resumo_publicacao_consistente(cache_selecionado))

        if st.button("recalcular dependentes agora", width='stretch', key="btn_materializar_dependentes"):
            with st.spinner("recalculando caches derivados/curados dependentes..."):
                detalhes_materializacao = _materializar_dependencias_publicacao(
                    cache_manager,
                    tipo_cache=cache_selecionado,
                )
            _render_materialization_details(detalhes_materializacao)

        # A extração não depende mais de alias local.
        pode_extrair = True
        if not is_taxas_juros and not is_taxas_juros_historico and not is_bloprudencial and not is_cosif_4010 and not is_spb_meios_pagamento and not is_series_mensais and not periodos_extrair:
            st.error("nenhum período válido selecionado para extração.")
            pode_extrair = False

        if pode_extrair:
            checkpoint = _carregar_checkpoint_atualizacao(cache_selecionado)
            checkpoint_pendentes = checkpoint.get("pendentes") if checkpoint else None
            checkpoint_cache = checkpoint.get("cache_tipo")
            checkpoint_mesmo_cache = checkpoint_cache == cache_selecionado and bool(checkpoint_pendentes)
            retomar_checkpoint_inline = st.session_state.pop("_retomar_checkpoint_inline", None) == cache_selecionado

            status_job = _carregar_status_atualizacao()
            job_running = is_update_running(cache_manager.base_dir)

            if checkpoint_mesmo_cache:
                st.info(f"Extração interrompida detectada para este cache: {len(checkpoint_pendentes)} período(s) pendente(s).")
                col_chk1, col_chk2 = st.columns(2)
                with col_chk1:
                    retomar = st.button("retomar extração", width='stretch', key="retomar_unificado", disabled=job_running)
                with col_chk2:
                    reiniciar = st.button("reiniciar extração", width='stretch', key="reiniciar_unificado", disabled=job_running)
                if reiniciar:
                    _limpar_checkpoint_atualizacao(cache_selecionado, supersede=True)
                    checkpoint = {}
                    checkpoint_pendentes = None
                    st.info("checkpoint limpo. pronto para nova extração.")
            else:
                retomar = False

            if retomar_checkpoint_inline and checkpoint_mesmo_cache:
                retomar = True

            status_encerrado_mesmo_cache = bool(status_job) and not job_running and status_job.get("cache_tipo") == cache_selecionado
            if status_encerrado_mesmo_cache:
                current_status = status_job.get("current", "-")
                if current_status == "concluído":
                    st.success("Última execução em background concluída.")
                elif current_status == "parcial":
                    st.warning("Última execução em background concluiu apenas o lote atual. Use retomar para continuar.")
                    if st.button("retomar agora", width='stretch', key="retomar_bg_inline"):
                        st.session_state["_retomar_checkpoint_inline"] = cache_selecionado
                        st.rerun()
                elif str(current_status).startswith("erro:"):
                    st.error(f"Última execução em background falhou: {current_status}")
                else:
                    st.info(f"Último status em background: {current_status}")
                st.caption(f"Última atualização registrada: {status_job.get('last_update', '-')}")
                if status_job.get("publish_message"):
                    st.caption(f"Publicação GitHub: {status_job.get('publish_message')}")

            if job_running:
                st.info("Extração em background em andamento.")
                if status_job:
                    st.caption(
                        f"progresso: {status_job.get('progress', 0):.1%} | "
                        f"atualizando: {status_job.get('current', '-')}"
                    )
                    st.caption(f"última atualização: {status_job.get('last_update', '-')}")
                if st.button("limpar status travado", width='stretch', key="limpar_status_unificado", disabled=job_running):
                    _limpar_status_atualizacao()
                    st.success("status limpo. você pode iniciar novamente.")
                st.stop()

            modo_lotes = False
            if not is_taxas_juros and not is_taxas_juros_historico and not is_bloprudencial and not is_cosif_4010 and periodos_extrair and len(periodos_extrair) > 12:
                modo_lotes = st.checkbox(
                    "executar em lotes menores (recomendado para intervalos longos)",
                    value=True,
                    help="reduz risco de travamento na sessão. cada lote usa o mesmo N configurado em 'salvar a cada N períodos'.",
                    key="modo_lotes_unificado",
                )

            modo_bg = st.checkbox(
                "executar em background (melhor esforço)",
                value=True if (periodos_extrair and len(periodos_extrair) > 12) else False,
                help="pode sobreviver a recarregamentos simples da página, mas não substitui um job persistente do servidor.",
                key="modo_bg_unificado",
            )

            if modo_bg:
                st.caption(
                    "Diagnóstico: este modo usa thread local do Streamlit. É útil para recarregamentos simples da página, "
                    "mas não garante continuidade após restart, deploy ou queda do processo."
                )

            if st.button(f"Extrair dados de {opcoes_cache[cache_selecionado]}", type="primary", width='stretch', key="btn_extrair_unificado") or retomar:

                # Containers para UI
                progress_bar = st.progress(0)
                status_text = st.empty()
                save_status = st.empty()
                log_container = st.container()
                error_container = st.container()
                erros_encontrados = []
                logs_extracao = []

                if not is_taxas_juros and not is_taxas_juros_historico and not is_bloprudencial and not is_cosif_4010 and not is_spb_meios_pagamento and not is_series_mensais:
                    try:
                        update_store, update_record = prepare_run(
                            cache_manager, cache_selecionado, periodos_extrair, modo_atualizacao,
                            {"intervalo_save": int(intervalo_save),
                             "batch_size": max(int(intervalo_save), 1) if modo_lotes else len(periodos_extrair)},
                            resume_id=checkpoint.get("run_id") if retomar else None,
                        )
                    except Exception as exc:
                        st.error(f"Não foi possível iniciar a atualização: {exc}")
                        st.stop()
                    frozen = checkpoint_view(update_record)
                    periodos_totais = frozen["periodos"]
                    modo_atualizacao = frozen["modo"]
                    intervalo_save = frozen["options"]["intervalo_save"]
                    concluidos = set(frozen["concluidos"])
                    periodos_exec = frozen["pendentes"]
                    tamanho_lote = max(int(frozen["options"].get("batch_size") or len(periodos_exec)), 1)
                    periodos_lote = periodos_exec[:tamanho_lote]
                    periodos_restantes = periodos_exec[tamanho_lote:]

                else:
                    periodos_totais = periodos_extrair
                    periodos_lote = periodos_extrair
                    periodos_restantes = []

                # =============================================================
                # EXTRAÇÃO ESPECIAL PARA TAXAS DE JUROS
                # =============================================================
                if is_cosif_4010:
                    from scripts.ingest_cosif_4010 import ingest
                    try:
                        with adapter_update_session(cache_manager, cache_selecionado, mode=modo_atualizacao, options={"periodos": list(periodos_extrair)}) as confirm_adapter:
                            cache_4010 = cache_manager.get_cache("cosif_4010")
                            if not periodos_extrair:
                                raise ValueError("Selecione ao menos uma competência válida")
                            status_text.text("Ingerindo todos os grupos do caderno 4010...")
                            resultado = ingest(cache_4010, periodos_extrair,
                                               refresh=(modo_atualizacao == "overwrite"))
                            confirm_adapter(resultado)
                            progress_bar.progress(1.0)
                            status_text.empty()
                            st.success(resultado.mensagem)
                            st.json(resultado.metadata["cobertura"])
                            _carregar_bloprud_conta_por_periodos.clear()
                            _catalogo_contas_bloprudencial.clear()
                            _cosif_4010_fgc_referencias.clear()
                            if publicar_auto and gh_token_final and token_validado:
                                ok_pub, msg_pub = upload_cache_github(cache_manager, "cosif_4010", gh_token_final)
                                (st.success if ok_pub else st.error)(msg_pub)
                    except Exception as exc:
                        st.error(f"Falha na ingestão 4010: {exc}")

                elif is_bloprudencial:
                    from utils.ifdata_cache import load_bloprudencial_df_cached, preload_bloprudencial

                    try:
                        with adapter_update_session(cache_manager, cache_selecionado, mode=modo_atualizacao, options={"periodos": list(periodos_extrair)}) as confirm_adapter:
                            force_refresh_bloprud = (modo_atualizacao == "overwrite")
                            base_cache_bloprud = "data/cache/bcb_bloprudencial"
                            logs_bloprud = []
                            total = max(len(periodos_extrair), 1)

                            if not periodos_extrair:
                                st.error("Nenhuma competência válida selecionada para BLOPRUDENCIAL")
                            elif len(periodos_extrair) == 1:
                                ym = periodos_extrair[0]
                                status_text.text(f"Carregando BLOPRUDENCIAL {ym}...")
                                progress_bar.progress(0.5)
                                df_bloprud = load_bloprudencial_df_cached(
                                    yyyymm=ym,
                                    cache_dir=base_cache_bloprud,
                                    force_refresh=force_refresh_bloprud,
                                )
                                progress_bar.progress(1.0)
                                inspect = (df_bloprud.attrs.get("bloprudencial") or {}).get("inspect", {})
                                logs_bloprud.append(
                                    f"{ym}: linhas={len(df_bloprud):,} colunas={len(df_bloprud.columns)} sep={inspect.get('delimiter_guess')} enc={inspect.get('encoding_used')}"
                                )
                                st.session_state["bloprudencial_df"] = df_bloprud
                                st.session_state["bloprudencial_yyyymm"] = ym
                            else:
                                status_text.text("Pré-carregando múltiplas competências BLOPRUDENCIAL...")
                                preload_bloprudencial(periodos_extrair, cache_dir=base_cache_bloprud, force_refresh=force_refresh_bloprud)
                                dfs = {}
                                for idx, ym in enumerate(periodos_extrair, start=1):
                                    status_text.text(f"[{idx}/{len(periodos_extrair)}] Carregando {ym}...")
                                    progress_bar.progress(idx / total)
                                    dfs[ym] = load_bloprudencial_df_cached(
                                        yyyymm=ym,
                                        cache_dir=base_cache_bloprud,
                                        force_refresh=force_refresh_bloprud,
                                    )
                                    inspect = (dfs[ym].attrs.get("bloprudencial") or {}).get("inspect", {})
                                    logs_bloprud.append(
                                        f"{ym}: linhas={len(dfs[ym]):,} colunas={len(dfs[ym].columns)} sep={inspect.get('delimiter_guess')} enc={inspect.get('encoding_used')}"
                                    )
                                st.session_state["bloprudencial_dfs"] = dfs
                                st.session_state["bloprudencial_yyyymm_list"] = periodos_extrair

                            progress_bar.empty()
                            status_text.empty()
                            save_status.empty()

                            st.success(f"Extração BLOPRUDENCIAL concluída para {len(periodos_extrair)} competência(s)")
                            with st.expander("📋 Log BLOPRUDENCIAL", expanded=False):
                                for line in logs_bloprud:
                                    st.text(line)

                            # Persistir também no cache manager para permitir publicação/download pelo fluxo padrão
                            if len(periodos_extrair) == 1 and "bloprudencial_df" in st.session_state:
                                df_preview = st.session_state["bloprudencial_df"].copy()
                                ym_preview = st.session_state.get("bloprudencial_yyyymm", "")
                                if ym_preview and "Período" not in df_preview.columns:
                                    df_preview["Período"] = ym_preview
                                save_result = save_period_window(
                                    cache_manager, "bloprudencial",
                                    df_preview, [ym_preview],
                                    fonte="bcb_bloprudencial",
                                    info_extra={"competencias": [ym_preview]},
                                )
                                c1, c2, c3 = st.columns(3)
                                with c1:
                                    st.metric("Competência", ym_preview or "-")
                                with c2:
                                    st.metric("Linhas", f"{len(df_preview):,}")
                                with c3:
                                    st.metric("Colunas", len(df_preview.columns))
                                st.dataframe(df_preview.head(20), width="stretch")
                            elif len(periodos_extrair) > 1 and "bloprudencial_dfs" in st.session_state:
                                df_merge = []
                                for ym, df_ym in st.session_state["bloprudencial_dfs"].items():
                                    tmp = df_ym.copy()
                                    if "Período" not in tmp.columns:
                                        tmp["Período"] = ym
                                    df_merge.append(tmp)
                                if df_merge:
                                    df_bloprud_all = pd.concat(df_merge, ignore_index=True)
                                    save_result = save_period_window(
                                        cache_manager, "bloprudencial",
                                        df_bloprud_all, periodos_extrair,
                                        fonte="bcb_bloprudencial",
                                        info_extra={"competencias": periodos_extrair},
                                    )

                            if not save_result.sucesso:
                                raise RuntimeError(save_result.mensagem)
                            confirm_adapter(save_result)

                            if publicar_auto and gh_token_final and token_validado:
                                detalhes_materializacao = _materializar_dependencias_publicacao(
                                    cache_manager,
                                    tipo_cache=cache_selecionado,
                                )
                                with st.expander("dependências recalculadas", expanded=False):
                                    _render_materialization_details(detalhes_materializacao)
                                with st.spinner("publicando pacote consistente no GitHub Releases..."):
                                    sucesso_pub, msg_pub, ctx_pub = _publicar_bundle_release(
                                        cache_manager,
                                        caches_selecionados=[cache_selecionado],
                                        gh_token=gh_token_final,
                                        expected_periods=_expected_periods_publicacao(
                                            cache_manager,
                                            cache_selecionado,
                                            periodos_extrair,
                                        ),
                                        materialization_details=detalhes_materializacao,
                                    )
                                    if sucesso_pub:
                                        st.success(f"✅ {msg_pub}")
                                        skipped_targets = ctx_pub.get("skipped_targets") or []
                                        if skipped_targets:
                                            st.warning(f"Dependências não publicadas neste ciclo: {'; '.join(skipped_targets)}")
                                    else:
                                        st.warning(f"⚠️ falha ao publicar: {msg_pub}")

                    except Exception as e:
                        progress_bar.empty()
                        status_text.empty()
                        save_status.empty()
                        st.error(f"Erro na extração BLOPRUDENCIAL: {e}")

                elif is_series_mensais:
                    def callback_progresso_sgs(progress, message):
                        progress_bar.progress(min(progress, 1.0))
                        status_text.text(message)

                    try:
                        with adapter_update_session(cache_manager, cache_selecionado, mode=modo_atualizacao, options={"start": data_inicio_sgs, "end": data_fim_sgs}) as confirm_adapter:
                            cache_sgs_update = cache_manager.get_cache(cache_selecionado)
                            if cache_sgs_update is None:
                                raise RuntimeError(f"Cache {cache_selecionado} não registrado")
                            resultado = cache_sgs_update.materialize_history(
                                start=data_inicio_sgs,
                                end=data_fim_sgs,
                                overwrite=(modo_atualizacao == "overwrite"),
                                progress_callback=callback_progresso_sgs,
                                **({"rebuild": modo_atualizacao == "rebuild"} if cache_selecionado == "mercado_imobiliario" else {}),
                            )
                            confirm_adapter(resultado)
                            progress_bar.empty()
                            status_text.empty()
                            save_status.empty()
                            if resultado.sucesso:
                                st.success(f"Extração de séries mensais concluída: {resultado.mensagem}")
                                meta_sgs = resultado.metadata or {}
                                c1, c2, c3 = st.columns(3)
                                with c1:
                                    st.metric("Séries", meta_sgs.get("series", 0))
                                with c2:
                                    st.metric("Períodos", meta_sgs.get("total_periodos", 0))
                                with c3:
                                    st.metric("Observações", meta_sgs.get("total_registros", 0))

                                if publicar_auto and gh_token_final and token_validado:
                                    with st.spinner("Publicando séries mensais no GitHub Releases..."):
                                        sucesso_pub, msg_pub, _ = _publicar_bundle_release(
                                            cache_manager,
                                            caches_selecionados=[cache_selecionado],
                                            gh_token=gh_token_final,
                                            expected_periods=_expected_periods_publicacao(
                                                cache_manager, cache_selecionado
                                            ),
                                        )
                                    if sucesso_pub:
                                        st.success(msg_pub)
                                    else:
                                        st.warning(f"Falha ao publicar: {msg_pub}")
                            else:
                                st.error(f"Erro na extração de séries mensais: {resultado.mensagem}")
                    except Exception as exc:
                        progress_bar.empty()
                        status_text.empty()
                        save_status.empty()
                        st.error(f"Erro na extração de séries mensais: {exc}")

                elif is_taxas_juros_historico:
                    from utils.ifdata_cache import TaxasJurosHistoricoCache

                    def callback_progresso_tj_hist(progress, message):
                        progress_bar.progress(min(progress, 1.0))
                        status_text.text(message)

                    def callback_log_tj_hist(message):
                        logs_extracao.append(message)
                        with log_container:
                            st.caption(f"📝 {message}")

                    st.info(
                        f"Iniciando chunk histórico de Taxas de Juros de "
                        f"{data_inicio_tj_hist.strftime('%d/%m/%Y')} até {data_fim_tj_hist.strftime('%d/%m/%Y')} "
                        f"(máx. {int(max_janelas_tj_hist)} janelas nesta execução)."
                    )

                    try:
                        with adapter_update_session(cache_manager, cache_selecionado, mode=modo_atualizacao, options={"start": data_inicio_tj_hist, "end": data_fim_tj_hist, "max_windows": int(max_janelas_tj_hist), "reprocess_tail": int(reprocessar_cauda_tj_hist)}) as confirm_adapter:
                            cache_taxas_hist = cache_manager.get_cache("taxas_juros_historico")
                            if cache_taxas_hist is None:
                                cache_taxas_hist = TaxasJurosHistoricoCache(Path.cwd())

                            resultado = cache_taxas_hist.materialize_history(
                                data_inicio=data_inicio_tj_hist.strftime('%Y-%m-%d'),
                                data_fim=data_fim_tj_hist.strftime('%Y-%m-%d'),
                                overwrite=(modo_atualizacao == "overwrite"),
                                max_windows_per_run=int(max_janelas_tj_hist),
                                reprocess_tail_windows=int(reprocessar_cauda_tj_hist),
                                progress_callback=callback_progresso_tj_hist,
                                log_callback=callback_log_tj_hist,
                            )

                            confirm_adapter(resultado)
                            progress_bar.empty()
                            status_text.empty()
                            save_status.empty()

                            if resultado.sucesso:
                                meta_hist = resultado.metadata or {}
                                if meta_hist.get("finalized"):
                                    st.success(f"✅ {resultado.mensagem}")
                                else:
                                    st.warning(f"⏸️ {resultado.mensagem}")

                                col_hist_stat1, col_hist_stat2, col_hist_stat3, col_hist_stat4 = st.columns(4)
                                with col_hist_stat1:
                                    st.metric("Janelas restantes", int(meta_hist.get("remaining_windows", 0) or 0))
                                with col_hist_stat2:
                                    st.metric("Processadas nesta execução", int(meta_hist.get("processed_this_run", 0) or 0))
                                with col_hist_stat3:
                                    st.metric("Total de linhas", f"{int(meta_hist.get('total_registros', 0) or 0):,}")
                                with col_hist_stat4:
                                    st.metric("Janelas totais", int(meta_hist.get("total_periodos", meta_hist.get("total_periodos_alvo", 0)) or 0))

                                if meta_hist.get("finalized") and publicar_auto and gh_token_final and token_validado:
                                    with st.spinner("publicando cache histórico no GitHub Releases..."):
                                        sucesso_pub, msg_pub = upload_cache_github(
                                            cache_manager,
                                            cache_selecionado,
                                            gh_token_final,
                                        )
                                        if sucesso_pub:
                                            st.success(f"✅ {msg_pub}")
                                        else:
                                            st.warning(f"⚠️ falha ao publicar: {msg_pub}")

                                failures_hist = meta_hist.get("failures") or []
                                if failures_hist:
                                    with st.expander("Falhas detectadas neste chunk", expanded=False):
                                        st.json(failures_hist)
                            else:
                                st.error(f"Erro na materialização histórica: {resultado.mensagem}")
                                failures_hist = (resultado.metadata or {}).get("failures") or []
                                if failures_hist:
                                    with st.expander("Falhas detectadas neste chunk", expanded=True):
                                        st.json(failures_hist)

                            if logs_extracao:
                                with st.expander("📋 Log de materialização", expanded=False):
                                    for log_line in logs_extracao:
                                        st.text(log_line)

                    except Exception as e:
                        progress_bar.empty()
                        status_text.empty()
                        save_status.empty()
                        st.error(f"Erro durante materialização histórica: {e}")
                        import traceback
                        st.code(traceback.format_exc())

                elif is_spb_meios_pagamento:
                    def callback_progresso_spb(progress, message):
                        progress_bar.progress(min(progress, 1.0))
                        status_text.text(message)

                    def callback_log_spb(message):
                        logs_extracao.append(message)
                        with log_container:
                            st.caption(f"📝 {message}")

                    datasets_spb_exec = datasets_spb_selecionados or None
                    st.info(
                        f"Iniciando materialização SPB para "
                        f"{len(datasets_spb_exec) if datasets_spb_exec else len(datasets_spb_disponiveis)} dataset(s)."
                    )

                    try:
                        with adapter_update_session(cache_manager, cache_selecionado, mode=modo_atualizacao, options={"datasets": datasets_spb_exec}) as confirm_adapter:
                            cache_spb_exec = cache_manager.get_cache("spb_meios_pagamento")
                            resultado_spb = cache_spb_exec.materialize_history(
                                datasets=datasets_spb_exec,
                                overwrite=(modo_atualizacao == "overwrite"),
                                progress_callback=callback_progresso_spb,
                                log_callback=callback_log_spb,
                            )

                            confirm_adapter(resultado_spb)
                            progress_bar.empty()
                            status_text.empty()
                            save_status.empty()

                            if resultado_spb.sucesso:
                                st.success(f"✅ {resultado_spb.mensagem}")
                                meta_spb = resultado_spb.metadata or {}
                                failures_spb = meta_spb.get("failures") or []
                                if failures_spb:
                                    with st.expander("Falhas detectadas", expanded=True):
                                        st.json(failures_spb)

                                if publicar_auto and gh_token_final and token_validado:
                                    with st.spinner("publicando cache SPB no GitHub Releases..."):
                                        sucesso_pub, msg_pub = upload_cache_github(
                                            cache_manager,
                                            cache_selecionado,
                                            gh_token_final,
                                        )
                                        if sucesso_pub:
                                            st.success(f"✅ {msg_pub}")
                                        else:
                                            st.warning(f"⚠️ falha ao publicar: {msg_pub}")
                            else:
                                st.error(f"Erro na materialização SPB: {resultado_spb.mensagem}")
                                failures_spb = (resultado_spb.metadata or {}).get("failures") or []
                                if failures_spb:
                                    with st.expander("Falhas detectadas", expanded=True):
                                        st.json(failures_spb)

                            if logs_extracao:
                                with st.expander("📋 Log de materialização", expanded=False):
                                    for log_line in logs_extracao:
                                        st.text(log_line)

                    except Exception as e:
                        progress_bar.empty()
                        status_text.empty()
                        save_status.empty()
                        st.error(f"Erro durante materialização SPB: {e}")
                        import traceback
                        st.code(traceback.format_exc())

                elif is_taxas_juros:

                    def callback_progresso_tj(progress, message):
                        progress_bar.progress(min(progress, 1.0))
                        status_text.text(message)

                    def callback_log_tj(message):
                        logs_extracao.append(message)
                        with log_container:
                            st.caption(f"📝 {message}")

                    st.info(f"Iniciando extração de Taxas de Juros de {data_inicio_tj.strftime('%d/%m/%Y')} até {data_fim_tj.strftime('%d/%m/%Y')}")

                    try:
                        # Obter o cache de taxas de juros
                        with adapter_update_session(cache_manager, cache_selecionado, mode=modo_atualizacao, options={"start": data_inicio_tj, "end": data_fim_tj}) as confirm_adapter:
                            cache_taxas = cache_manager.get_cache("taxas_juros")

                            if cache_taxas is None:
                                st.error("Cache de Taxas de Juros não configurado corretamente")
                            else:
                                # Executar extração completa com paginação
                                resultado = extract_taxas_window(
                                    cache_taxas,
                                    start=data_inicio_tj.strftime('%Y-%m-%d'),
                                    end=data_fim_tj.strftime('%Y-%m-%d'),
                                    progress_callback=callback_progresso_tj,
                                    log_callback=callback_log_tj
                                )

                                # Limpar UI de progresso
                                progress_bar.empty()
                                status_text.empty()

                                if resultado.sucesso:
                                    # Salvar cache
                                    save_status.text("Salvando cache...")

                                    # O helper confirma o merge/gravação antes de retornar sucesso.
                                    save_result = resultado
                                    confirm_adapter(save_result)

                                    save_status.empty()

                                    if save_result.sucesso:
                                        st.success(f"✅ Extração e salvamento concluídos: {resultado.mensagem}")

                                        # Mostrar estatísticas
                                        meta = resultado.metadata or {}
                                        col_stat1, col_stat2, col_stat3, col_stat4 = st.columns(4)
                                        with col_stat1:
                                            st.metric("Total de linhas", f"{meta.get('total_registros', 0):,}")
                                        with col_stat2:
                                            st.metric("Produtos", meta.get('produtos_unicos', 0))
                                        with col_stat3:
                                            st.metric("Instituições", meta.get('instituicoes_unicas', 0))
                                        with col_stat4:
                                            st.metric("Períodos (datas)", meta.get('periodos_unicos', 0))

                                        # Verificar truncamento
                                        if meta.get('truncado'):
                                            st.warning("⚠️ AVISO: Possível truncamento detectado! Verifique se todos os dados foram extraídos.")
                                        else:
                                            st.success("✅ Extração completa sem truncamento")

                                        # Mostrar logs em expander
                                        with st.expander("📋 Log de extração", expanded=False):
                                            for log_line in logs_extracao:
                                                st.text(log_line)

                                        if publicar_auto and gh_token_final and token_validado:
                                            with st.spinner("publicando cache no GitHub Releases..."):
                                                sucesso_pub, msg_pub = upload_cache_github(
                                                    cache_manager,
                                                    cache_selecionado,
                                                    gh_token_final,
                                                )
                                                if sucesso_pub:
                                                    st.success(f"✅ {msg_pub}")
                                                else:
                                                    st.warning(f"⚠️ falha ao publicar: {msg_pub}")
                                    else:
                                        st.error(f"Erro ao salvar cache: {save_result.mensagem}")
                                else:
                                    st.error(f"Erro na extração: {resultado.mensagem}")

                    except Exception as e:
                        progress_bar.empty()
                        status_text.empty()
                        st.error(f"Erro durante extração: {e}")
                        import traceback
                        st.code(traceback.format_exc())

                # =============================================================
                # EXTRAÇÃO PADRÃO PARA OUTROS CACHES
                # =============================================================
                else:
                    def callback_progresso(i, total, periodo):
                        progress_bar.progress((i + 1) / total)
                        status_text.text(f"extraindo {periodo[4:6]}/{periodo[:4]} ({i + 1}/{total})")

                    def callback_salvamento(info):
                        save_status.text(f"salvando... {info}")

                    def callback_erro(periodo, mensagem):
                        erros_encontrados.append(f"{periodo[4:6]}/{periodo[:4]}: {mensagem}")
                        with error_container:
                            st.warning(f"Erro em {periodo[4:6]}/{periodo[:4]}: {mensagem[:100]}...")

                    st.info(
                        f"iniciando extração de {len(periodos_lote)} períodos para '{cache_selecionado}'. "
                        f"Salvamento a cada {intervalo_save} períodos."
                    )

                    try:
                        if modo_bg:
                            def _run_bg_unificado(record_bg, publicar_auto_bg, gh_token_bg):
                                total_bg = len(record_bg["periods"])
                                cache_tipo_bg = record_bg["cache_type"]
                                def status_bg(current, progress=0.0, **extra):
                                    _salvar_status_atualizacao({
                                        "run_id": record_bg["run_id"], "running": True,
                                        "progress": progress, "current": current, "total": total_bg,
                                        "cache_tipo": cache_tipo_bg, "last_update": datetime.now().isoformat(), **extra,
                                    })
                                def callback_progresso_bg(i, total, periodo):
                                    status_bg(f"{periodo[4:6]}/{periodo[:4]}", (i + 1) / max(total, 1))
                                def materialize_bg(kind):
                                    status_bg("dados salvos; recalculando dependências", 1.0)
                                    return _materializar_dependencias_publicacao(cache_manager, tipo_cache=kind)
                                def publish_bg(record, details):
                                    status_bg("publicando pacote consistente", 1.0)
                                    return _publicar_bundle_release(
                                        cache_manager, caches_selecionados=[cache_tipo_bg], gh_token=gh_token_bg,
                                        expected_periods=_expected_periods_publicacao(cache_manager, cache_tipo_bg, record["periods"]),
                                        materialization_details=details,
                                    )
                                try:
                                    with mutation_lock(cache_manager.base_dir, owner={"run_id": record_bg["run_id"], "cache_type": cache_tipo_bg}):
                                        status_bg("iniciando")
                                        _, completed = run_quarterly_update(
                                            cache_manager, update_store, record_bg,
                                            progress_callback=callback_progresso_bg,
                                            save_callback=lambda info: status_bg("salvando"),
                                            checkpoint_callback=_salvar_checkpoint_atualizacao,
                                            materialize=materialize_bg,
                                            publish=publish_bg if publicar_auto_bg and gh_token_bg else None,
                                        )
                                        publication = completed.get("publication") or {}
                                        if completed["status"] in {"saved", "published"}:
                                            _limpar_checkpoint_atualizacao(cache_tipo_bg)
                                            status_bg("concluído", 1.0, running=False, publish_message=publication.get("message"))
                                        elif completed["status"] == "partial":
                                            status_bg("parcial", running=False)
                                        elif completed["status"] == "publish_failed":
                                            status_bg("publicação com falha", 1.0, running=False, publish_message=publication.get("message") or completed.get("error"))
                                        else:
                                            status_bg(f"erro: {completed.get('error') or completed.get('message')}", running=False)
                                except Exception as exc:
                                    # Nunca sobrescrever o status de quem detém outra trava.
                                    if not is_update_running(cache_manager.base_dir):
                                        status_bg(f"erro: {exc}", running=False)

                            st.info("Extração iniciada em background. Você pode recarregar a página para acompanhar o status.")
                            th = threading.Thread(
                                target=_run_bg_unificado,
                                args=(update_record, publicar_auto and token_validado, gh_token_final),
                                daemon=True,
                            )
                            th.start()
                            st.stop()

                        # Usar o gerenciador unificado para extração
                        cycle_details = []
                        cycle_publication = []
                        def materialize_cycle(kind):
                            status_text.text("dados salvos; recalculando dependências...")
                            details = _materializar_dependencias_publicacao(cache_manager, tipo_cache=kind)
                            cycle_details.extend(details)
                            return details
                        def publish_cycle(record, details):
                            status_text.text("publicando pacote consistente no GitHub...")
                            publication = _publicar_bundle_release(
                                cache_manager, caches_selecionados=[cache_selecionado], gh_token=gh_token_final,
                                expected_periods=_expected_periods_publicacao(cache_manager, cache_selecionado, record["periods"]),
                                materialization_details=details,
                            )
                            cycle_publication.append(publication)
                            return publication
                        resultado, completed_record = run_quarterly_update(
                            cache_manager, update_store, update_record,
                            progress_callback=callback_progresso, save_callback=callback_salvamento,
                            error_callback=callback_erro, checkpoint_callback=_salvar_checkpoint_atualizacao,
                            materialize=materialize_cycle,
                            publish=publish_cycle if publicar_auto and gh_token_final and token_validado else None,
                        )


                        # Limpar UI de progresso
                        progress_bar.empty()
                        status_text.empty()
                        save_status.empty()

                        if resultado.sucesso:
                            st.success(f"Extração concluída: {resultado.mensagem}")

                            # Mostrar estatísticas
                            metadata = resultado.metadata or {}
                            col_stat1, col_stat2, col_stat3 = st.columns(3)
                            with col_stat1:
                                st.metric("Períodos extraídos", f"{metadata.get('periodos_extraidos', 0)}/{metadata.get('periodos_total', 0)}")
                            with col_stat2:
                                st.metric("Registros totais", f"{metadata.get('total_registros', 0):,}")
                            with col_stat3:
                                st.metric("Modo", metadata.get('modo', 'N/A'))

                            # Mostrar erros se houver
                            if metadata.get('erros'):
                                with st.expander(f"erros encontrados ({len(metadata['erros'])})", expanded=False):
                                    for erro in metadata['erros']:
                                        st.caption(f"- {erro}")

                            # =============================================================
                            # DOWNLOAD IMEDIATO DO CACHE
                            # =============================================================
                            st.markdown("---")
                            st.markdown("#### Download do cache")
                            st.caption("Faça download imediato do cache para backup caso a publicação no GitHub falhe")

                            col_dl1, col_dl2 = st.columns(2)

                            with col_dl1:
                                # Download com fallback (parquet/csv/pickle)
                                download_payload = cache_manager.get_dados_para_download(cache_selecionado)
                                if download_payload:
                                    st.download_button(
                                        label=f"Download ({download_payload['label']})",
                                        data=download_payload["data"],
                                        file_name=f"{cache_selecionado}_cache{download_payload['ext']}",
                                        mime=download_payload["mime"],
                                        key="download_parquet"
                                    )
                                    if download_payload["label"].lower() != "parquet":
                                        st.caption("fallback usado por indisponibilidade do parquet")

                            with col_dl2:
                                # Download CSV
                                dados_csv = cache_manager.get_dados_para_download_csv(cache_selecionado)
                                if dados_csv:
                                    st.download_button(
                                        label="Download (CSV)",
                                        data=dados_csv,
                                        file_name=f"{cache_selecionado}_cache.csv",
                                        mime="text/csv",
                                        key="download_csv"
                                    )

                            # Atualizar session_state para caches principais
                            if cache_selecionado == "principal" and resultado.dados is not None:
                                # Converter para formato antigo se necessário
                                from utils.ifdata_cache import PrincipalCache
                                pc = PrincipalCache(cache_manager.base_dir)
                                dados_dict = pc.carregar_formato_antigo()
                                if dados_dict:
                                    if 'dados_periodos' in st.session_state and st.session_state['dados_periodos'] and modo_atualizacao == "incremental":
                                        st.session_state['dados_periodos'].update(dados_dict)
                                    else:
                                        st.session_state['dados_periodos'] = dados_dict
                                    st.session_state['cache_fonte'] = 'extração local'

                            elif cache_selecionado == "capital" and resultado.dados is not None:
                                from utils.ifdata_cache import CapitalCache
                                cc = CapitalCache(cache_manager.base_dir)
                                dados_dict = cc.carregar_formato_antigo()
                                if dados_dict:
                                    st.session_state['dados_capital'] = dados_dict

                            pendentes_final = completed_record["pending_periods"]
                            extracao_completa = not pendentes_final and completed_record["status"] in {"saved", "published", "publish_failed"}
                            if extracao_completa:
                                _limpar_checkpoint_atualizacao(cache_selecionado)
                            elif pendentes_final:
                                st.warning(f"extração parcial concluída. pendentes: {len(pendentes_final)}. clique em retomar para continuar.")
                                if st.button("retomar agora", type="primary", width='stretch', key="retomar_inline_pos_parcial"):
                                    st.session_state["_retomar_checkpoint_inline"] = cache_selecionado
                                    st.rerun()

                            detalhes_materializacao = []
                            if extracao_completa:
                                detalhes_materializacao = cycle_details
                                if detalhes_materializacao:
                                    with st.expander("dependências recalculadas", expanded=False):
                                        _render_materialization_details(detalhes_materializacao)

                            if publicar_auto and gh_token_final and token_validado and extracao_completa:
                                with st.spinner("publicando pacote consistente no GitHub Releases..."):
                                    sucesso_pub, msg_pub, ctx_pub = cycle_publication[0]
                                    if sucesso_pub:
                                        st.success(f"✅ {msg_pub}")
                                        skipped_targets = ctx_pub.get("skipped_targets") or []
                                        if skipped_targets:
                                            st.warning(f"Dependências não publicadas neste ciclo: {'; '.join(skipped_targets)}")
                                    else:
                                        st.warning(f"⚠️ falha ao publicar: {msg_pub}")
                            elif publicar_auto and gh_token_final and token_validado and not extracao_completa:
                                st.info("Publicação automática adiada: ainda existem períodos pendentes neste cache.")
                            elif publicar_auto and gh_token_final and not token_validado:
                                st.warning("Publicação automática ignorada: pré-validação do token falhou. Corrija o erro exibido acima.")

                        else:
                            st.error(f"Extração falhou: {resultado.mensagem}")
                            if resultado.metadata and resultado.metadata.get('erros'):
                                with st.expander("detalhes dos erros"):
                                    for erro in resultado.metadata['erros']:
                                        st.caption(f"- {erro}")

                    except Exception as e:
                        progress_bar.empty()
                        status_text.empty()
                        save_status.empty()
                        st.error(f"Erro durante extração: {str(e)}")

                        import traceback
                        with st.expander("traceback completo"):
                            st.code(traceback.format_exc())

        else:
                        st.warning("nenhum período válido selecionado para extração.")

        # =============================================================
        # SEÇÃO: PUBLICAR NO GITHUB
        # =============================================================
        with st.expander("publicação manual no GitHub", expanded=False):
            st.caption("Use esta ação para publicar o cache selecionado com o melhor pacote consistente disponível.")
            st.caption(_resumo_publicacao_consistente(cache_selecionado))
            checkpoint_pub = _carregar_checkpoint_atualizacao(cache_selecionado) or {}
            checkpoint_pub_pendente = (
                checkpoint_pub.get("cache_tipo") == cache_selecionado
                and bool(checkpoint_pub.get("pendentes"))
            )
            if checkpoint_pub_pendente:
                st.warning(
                    f"Há extração parcial pendente para `{cache_selecionado}` "
                    f"({len(checkpoint_pub.get('pendentes') or [])} período(s)). "
                    "Finalize ou reinicie a extração antes de publicar."
                )

            # Recuperar token do session_state
            token_para_upload = st.session_state.get('_gh_token_unificado')
            token_para_upload_validado = bool(st.session_state.get('_gh_token_unificado_validado'))

            if not token_para_upload:
                st.warning("Nenhum token GitHub disponível. Configure nos Secrets ou insira manualmente acima.")
            elif not token_para_upload_validado:
                st.warning("Token disponível, mas com pré-validação falha. Corrija antes do envio manual.")

            col_pub1, col_pub2 = st.columns([3, 1])
            with col_pub1:
                if st.button(
                    f"Publicar pacote de '{cache_selecionado}'",
                    width='stretch',
                    key="btn_enviar_github_unificado",
                    disabled=(not token_para_upload or not token_para_upload_validado or checkpoint_pub_pendente)
                ):
                    with st.spinner(f"recalculando dependências e publicando '{cache_selecionado}' no github releases..."):
                        try:
                            with mutation_lock(cache_manager.base_dir, owner={"label": "publicação manual"}):
                                detalhes_materializacao = _materializar_dependencias_publicacao(
                                    cache_manager,
                                    tipo_cache=cache_selecionado,
                                )
                                sucesso, mensagem, ctx_pub = _publicar_bundle_release(
                                    cache_manager,
                                    caches_selecionados=[cache_selecionado],
                                    gh_token=token_para_upload,
                                    expected_periods=_expected_periods_publicacao(cache_manager, cache_selecionado),
                                    materialization_details=detalhes_materializacao,
                                )
                        except Exception as exc:
                            detalhes_materializacao = []
                            sucesso, mensagem, ctx_pub = False, str(exc), {}
                        with st.expander("detalhes da materialização", expanded=False):
                            _render_materialization_details(detalhes_materializacao)
                        if sucesso:
                            st.toast(mensagem, icon="🚀")
                            st.balloons()
                            skipped_targets = ctx_pub.get("skipped_targets") or []
                            if skipped_targets:
                                st.warning(f"Dependências não publicadas neste ciclo: {'; '.join(skipped_targets)}")
                        else:
                            st.toast(mensagem, icon="⚠️")
            with col_pub2:
                st.caption(f"Token: {'OK' if token_para_upload else 'Não'} | Pré-validação: {'OK' if token_para_upload_validado else 'Falhou'}")

    elif senha_input:
        st.error("senha incorreta")
