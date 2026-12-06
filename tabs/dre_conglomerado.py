"""Tela DRE (Ind. e Congl.), visão Conglomerado Prudencial.

Código da tela movido do app1.py sem mudança de lógica. `render` recebe os
globais do app1 (`globals()`); os nomes que a tela usa de lá vêm listados no início.
"""
from io import BytesIO
from pathlib import Path
from typing import Optional
import html as _html_mod
import json
import numpy as np
import pandas as pd
import streamlit as st
import time


def render(api):
    DERIVED_METRICS = api["DERIVED_METRICS"]
    DERIVED_METRICS_FORMULAS = api["DERIVED_METRICS_FORMULAS"]
    _aplicar_base_trimestral_dre = api["_aplicar_base_trimestral_dre"]
    _build_dre_consolidated_mapping_entries = api["_build_dre_consolidated_mapping_entries"]
    _build_dre_ytd_ifdata_frame = api["_build_dre_ytd_ifdata_frame"]
    _cache_version_token = api["_cache_version_token"]
    _df_mem_mb = api["_df_mem_mb"]
    _find_dre_source_column = api["_find_dre_source_column"]
    _indice_default_itau_unibanco = api["_indice_default_itau_unibanco"]
    _normalize_dre_sources = api["_normalize_dre_sources"]
    _perf_end = api["_perf_end"]
    _perf_start = api["_perf_start"]
    _popover_exportar = api["_popover_exportar"]
    _resolve_dre_entry_values_period_aware = api["_resolve_dre_entry_values_period_aware"]
    _timer_render_caption = api["_timer_render_caption"]
    _timer_reset_if_selection_changed = api["_timer_reset_if_selection_changed"]
    _timer_store_elapsed = api["_timer_store_elapsed"]
    _write_excel_number_or_blank = api["_write_excel_number_or_blank"]
    carregar_metricas_derivadas_slice = api["carregar_metricas_derivadas_slice"]
    extrair_ano_mes_periodo = api["extrair_ano_mes_periodo"]
    get_cache_manager = api["get_cache_manager"]
    get_cosif_description_map_cached = api["get_cosif_description_map_cached"]
    get_cosif_metadata_for_accounts = api["get_cosif_metadata_for_accounts"]
    get_help_text = api["get_help_text"]
    ifdata_to_cosif_code = api["ifdata_to_cosif_code"]
    normalizar_nome_instituicao = api["normalizar_nome_instituicao"]
    normalize_cosif_code_digits = api["normalize_cosif_code_digits"]
    ordenar_bancos_com_alias = api["ordenar_bancos_com_alias"]
    periodo_para_exibicao = api["periodo_para_exibicao"]
    revision_cache_data = api["revision_cache_data"]

    st.markdown("#### Demonstração de resultado")
    st.caption("Desde mar/25. ▲ e ▼ comparam com o mesmo período acumulado do ano anterior.")

    DRE_ANO_EXIBICAO_INICIAL = 2025
    DRE_MES_EXIBICAO_INICIAL = 3

    @revision_cache_data(ttl=3600, show_spinner=False)
    def load_dre_data(cache_token: str):
        manager = get_cache_manager()
        resultado = manager.carregar("dre")
        if resultado.sucesso and resultado.dados is not None:
            return resultado.dados, None
        return None, resultado.mensagem

    @revision_cache_data(ttl=3600, show_spinner=False)
    def load_principal_captacoes_data(cache_token: str):
        manager = get_cache_manager()
        resultado = manager.carregar("principal")
        if not resultado.sucesso or resultado.dados is None:
            return pd.DataFrame(), resultado.mensagem

        df_principal = resultado.dados.copy()
        col_inst = find_column(df_principal, "Instituição") or find_column(df_principal, "Instituicao")
        col_periodo = find_column(df_principal, "Período") or find_column(df_principal, "Periodo")
        col_capt = find_column(df_principal, "Captações") or find_column(df_principal, "Captação")
        if not col_inst or not col_periodo or not col_capt:
            return pd.DataFrame(), "Colunas de Captações não encontradas no cache principal"

        df_principal = df_principal[[col_inst, col_periodo, col_capt]].rename(
            columns={col_inst: "Instituicao", col_periodo: "Periodo", col_capt: "Captacoes"}
        )
        df_principal["Instituicao"] = df_principal["Instituicao"].astype(str).str.strip()
        df_principal["Periodo"] = df_principal["Periodo"].astype(str).str.strip()
        df_principal["Captacoes"] = pd.to_numeric(df_principal["Captacoes"], errors="coerce")
        return df_principal, None

    @revision_cache_data(ttl=3600, show_spinner=False)
    def load_dre_cosif_mapping():
        """Carrega mapeamento COSIF da DRE (etapa 0+) a partir de arquivo versionado."""
        caminho = Path("data/dre_cosif_mapping.json")
        if not caminho.exists():
            return {}
        try:
            payload = json.loads(caminho.read_text(encoding="utf-8"))
        except Exception:
            return {}

        mappings = payload.get("mappings", []) if isinstance(payload, dict) else []
        mapa = {}
        for item in mappings:
            if not isinstance(item, dict):
                continue
            label = str(item.get("label") or "").strip()
            if not label:
                continue
            contas = [
                str(c).strip() for c in item.get("cosif_accounts", [])
                if str(c).strip()
            ]
            depara = []
            for linha in item.get("cosif_depara", []) if isinstance(item.get("cosif_depara", []), list) else []:
                if not isinstance(linha, dict):
                    continue
                conta = str(linha.get("account") or "").strip()
                desc = str(linha.get("description") or "").strip()
                if not conta:
                    continue
                depara.append({"account": conta, "description": desc})

            # Backward compatibility: se vier apenas cosif_accounts, converte para de-para sem descrição.
            if not depara and contas:
                depara = [{"account": c, "description": ""} for c in contas]

            mapa[label] = {
                "ifdata_label": str(item.get("ifdata_label") or "").strip(),
                "contas": contas,
                "depara": depara,
                "formula": str(item.get("cosif_formula") or "").strip(),
                "status": str(item.get("status") or "").strip(),
                "source": str(item.get("source") or "").strip(),
            }
        return mapa

    @revision_cache_data(ttl=3600, show_spinner=False)
    def load_cosif_pdf_description_map():
        """Carrega mapa COSIF (código numérico -> descrição) extraído do PDF oficial em cache."""
        try:
            return get_cosif_description_map_cached()
        except Exception:
            return {}

    @revision_cache_data(ttl=86400, show_spinner=False)
    def load_cosif_metadata_batch_cached(accounts_tuple):
        """Carrega metadados COSIF (título/função/base normativa) com cache persistido em disco."""
        try:
            return get_cosif_metadata_for_accounts(list(accounts_tuple), force_refresh=False)
        except Exception:
            return {}

    def load_dre_mapping():
        return _build_dre_consolidated_mapping_entries()

    def find_column(df, source_name: str):
        if source_name in df.columns:
            return source_name
        target = source_name.strip().lower()
        for col in df.columns:
            if str(col).strip().lower() == target:
                return col
        for col in df.columns:
            if target in str(col).strip().lower():
                return col
        return None

    def coerce_numeric(series: pd.Series) -> pd.Series:
        if series is None:
            return series
        if series.dtype == object:
            cleaned = (
                series.astype(str)
                .str.replace(".", "", regex=False)
                .str.replace(",", ".", regex=False)
            )
            return pd.to_numeric(cleaned, errors="coerce")
        return pd.to_numeric(series, errors="coerce")

    def detectar_colunas_basicas(df: pd.DataFrame):
        col_periodo = None
        for candidato in ["Período", "Periodo", "PERIODO", "PERÍODO"]:
            if candidato in df.columns:
                col_periodo = candidato
                break
        if col_periodo is None:
            for col in df.columns:
                if "period" in str(col).lower():
                    col_periodo = col
                    break
        col_inst = None
        for candidato in ["Instituição", "Instituicao", "INSTITUICAO", "INSTITUIÇÃO"]:
            if candidato in df.columns:
                col_inst = candidato
                break
        if col_inst is None:
            for col in df.columns:
                if "institu" in str(col).lower():
                    col_inst = col
                    break
        return col_periodo, col_inst

    def parse_periodo(periodo_val):
        if periodo_val is None:
            return None, None
        texto = str(periodo_val).strip()
        if "/" in texto:
            partes = texto.split("/")
            if len(partes) >= 2 and partes[0].isdigit() and partes[1].isdigit():
                parte1 = int(partes[0])
                ano = int(partes[1])
                if 1 <= parte1 <= 4:
                    mes = {1: 3, 2: 6, 3: 9, 4: 12}.get(parte1)
                else:
                    mes = parte1
                return ano, mes
        if texto.isdigit():
            if len(texto) == 6:
                ano = int(texto[:4])
                mes = int(texto[4:])
                return ano, mes
            if len(texto) == 8:
                ano = int(texto[:4])
                mes = int(texto[4:6])
                return ano, mes
        return None, None

    def compute_yoy(df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        df["ytd"] = pd.to_numeric(df["ytd"], errors="coerce")

        prev = df[["Instituicao", "Label", "mes", "ano", "ytd"]].copy()
        prev["ano"] = prev["ano"] + 1
        prev = prev.rename(columns={"ytd": "ytd_prev"})

        df = df.merge(prev, on=["Instituicao", "Label", "mes", "ano"], how="left")
        df["yoy"] = (df["ytd"] / df["ytd_prev"]) - 1
        df.loc[df["ytd_prev"].isna() | (df["ytd_prev"] == 0), "yoy"] = np.nan
        return df.drop(columns=["ytd_prev"])

    @revision_cache_data(ttl=3600, show_spinner=False)
    def _build_dre_base(cache_token: str) -> tuple[pd.DataFrame, str, pd.DataFrame, pd.DataFrame]:
        """Pré-processa a base DRE uma vez por versão de cache para acelerar a aba."""
        _ = cache_token
        df_dre, dre_msg = load_dre_data(_cache_version_token("dre"))
        if df_dre is None or df_dre.empty:
            return pd.DataFrame(), dre_msg, pd.DataFrame(), pd.DataFrame()

        col_periodo, col_inst = detectar_colunas_basicas(df_dre)
        if col_periodo is None:
            return pd.DataFrame(), "Coluna de período não encontrada nos dados DRE.", pd.DataFrame(), pd.DataFrame()

        mapping_entries = load_dre_mapping()
        if not mapping_entries:
            return pd.DataFrame(), "Mapeamento DRE não encontrado ou vazio.", pd.DataFrame(), pd.DataFrame()

        colunas_necessarias = {col_periodo}
        if col_inst:
            colunas_necessarias.add(col_inst)

        fonte_para_coluna = {}
        for entry in mapping_entries:
            fontes_candidatas = []
            for key in ("sources_old", "sources_new", "sources_new_q4", "sources"):
                for fonte in _normalize_dre_sources(entry.get(key)):
                    if fonte not in fontes_candidatas:
                        fontes_candidatas.append(fonte)
            for fonte in fontes_candidatas:
                if fonte in fonte_para_coluna:
                    continue
                col_encontrada = _find_dre_source_column(df_dre, fonte)
                if col_encontrada:
                    fonte_para_coluna[fonte] = col_encontrada
                    colunas_necessarias.add(col_encontrada)

        colunas_necessarias = [c for c in df_dre.columns if c in colunas_necessarias]
        df_base = df_dre[colunas_necessarias].copy() if colunas_necessarias else df_dre.copy()
        if col_inst is None:
            df_base["Instituicao"] = df_base.get("CodInst", "Instituição")
        else:
            df_base = df_base.rename(columns={col_inst: "Instituicao"})
        df_base = df_base.rename(columns={col_periodo: "Periodo"})

        df_base[["ano", "mes"]] = extrair_ano_mes_periodo(df_base["Periodo"])
        # Mantém um ano anterior para cálculo YoY (marcadores ▲/▼),
        # mas a exibição ao usuário continua a partir de Mar/25.
        ano_min_calculo = DRE_ANO_EXIBICAO_INICIAL - 1
        df_new = df_base[df_base["ano"].fillna(0) >= ano_min_calculo].copy()

        numericas = {col: coerce_numeric(df_new[col]) for col in set(fonte_para_coluna.values())}
        df_values = []
        for entry in mapping_entries:
            if entry.get("derived_metric"):
                continue
            valores = _resolve_dre_entry_values_period_aware(
                df_new,
                entry,
                numericas,
                fonte_para_coluna,
            )
            if valores.isna().all():
                continue
            df_entry = df_new[["Instituicao", "Periodo"]].copy()
            df_entry["Label"] = entry["label"]
            df_entry["valor"] = valores
            df_values.append(df_entry)

        if not df_values:
            return pd.DataFrame(), "Nenhuma linha DRE foi encontrada com o mapeamento atual.", df_base, pd.DataFrame()

        df_valores = pd.concat(df_values, ignore_index=True)
        df_ytd = _build_dre_ytd_ifdata_frame(df_valores)
        df_ytd = compute_yoy(df_ytd)
        df_ytd["PeriodoExib"] = df_ytd["Periodo"].apply(periodo_para_exibicao)
        return df_ytd, dre_msg, df_base, df_valores


    def formatar_valor_br(valor, decimais=0):
        if pd.isna(valor) or valor is None:
            return "—"
        try:
            if decimais == 0:
                return f"{valor:,.0f}".replace(",", "X").replace(".", ",").replace("X", ".")
            return f"{valor:,.{decimais}f}".replace(",", "X").replace(".", ",").replace("X", ".")
        except Exception:
            return "—"

    def formatar_percentual(valor, decimais=1):
        if pd.isna(valor) or valor is None:
            return "—"
        try:
            return f"{valor * 100:.{decimais}f}%".replace(".", ",")
        except Exception:
            return "—"

    def render_table_like_carteira_4966(
        df_linhas: pd.DataFrame,
        entradas: list,
        periodos: list,
        formato_por_label: dict,
        tooltip_por_label: dict,
        tooltip_celula: Optional[dict] = None,
    ):
        html_tabela = """
        <style>
        .carteira-table {
            width: max-content;
            max-width: 100%;
            margin: 10px auto 0 auto;
            border-collapse: collapse;
            font-size: 14px;
            table-layout: auto;
        }
        .carteira-table th, .carteira-table td {
            border: 1px solid #ddd;
            padding: 6px 10px;
            text-align: right;
            vertical-align: top;
        }
        .carteira-table th {
            background-color: #f5f5f5;
            font-weight: 600;
        }
        .carteira-table td:first-child {
            text-align: left;
            font-weight: 500;
            white-space: nowrap;
            width: 1%;
            padding-right: 8px;
        }
        .carteira-table thead tr:first-child th {
            background-color: #111111;
            color: white;
            text-align: center;
        }
        .carteira-table thead tr:nth-child(2) th {
            background-color: #6E6E6E;
            color: white;
        }
        .dre-info {
            font-size: 12px;
            color: #666;
            margin-left: 6px;
            cursor: help;
        }
        .dre-cell.has-tip {
            position: relative;
            cursor: help;
        }
        .dre-cell .tip-text {
            display: none;
            position: absolute;
            bottom: 100%;
            left: 50%;
            transform: translateX(-50%);
            background: #333;
            color: #fff;
            padding: 8px 10px;
            border-radius: 4px;
            font-size: 11px;
            white-space: normal;
            z-index: 9999;
            min-width: 220px;
            max-width: 360px;
            text-align: left;
            box-shadow: 0 2px 8px rgba(0,0,0,0.25);
            pointer-events: none;
            line-height: 1.5;
        }
        .dre-cell.has-tip:hover .tip-text {
            display: block;
        }
        .dre-subitem {
            font-size: 12px;
        }
        .dre-subitem td:first-child {
            padding-left: 18px;
        }
        .dre-negative {
            color: #7a1e2b;
            font-weight: 600;
        }
        .dre-delta-up {
            color: #28a745;
            margin-left: 4px;
            font-weight: 600;
        }
        .dre-delta-down {
            color: #dc3545;
            margin-left: 4px;
            font-weight: 600;
        }
        </style>
        <div style="width:100%;overflow-x:auto;"><table class="carteira-table">
        <thead>
        <tr>
        <th rowspan="2">Item</th>
        """

        for periodo in periodos:
            html_tabela += f'<th>{periodo}</th>'
        html_tabela += "</tr><tr>"
        for _ in periodos:
            html_tabela += "<th>YTD</th>"
        html_tabela += "</tr></thead><tbody>"

        for entry in entradas:
            label = entry["label"]
            label_exib = entry.get("label_exib", label)
            tooltip = tooltip_por_label.get(label, "")
            if tooltip:
                tip_html = _html_mod.escape(str(tooltip)).replace("\n", "<br>")
                info_html = f'<span class="dre-info">ⓘ</span><span class="tip-text tip-main">{tip_html}</span>'
            else:
                info_html = ""
            row_class = "dre-subitem" if entry.get("is_child") else ""
            label_cell_class = "dre-cell has-tip" if tooltip else "dre-cell"
            html_tabela += f"<tr class=\"{row_class}\"><td class=\"{label_cell_class}\">{label_exib} {info_html}</td>"
            linha = df_linhas[df_linhas["Label"] == label]
            for periodo in periodos:
                cell = linha[linha["PeriodoExib"] == periodo]
                if not cell.empty:
                    ytd_val = cell["ytd"].iloc[0]
                    yoy_val = pd.to_numeric(cell["yoy"].iloc[0], errors="coerce")
                else:
                    ytd_val = pd.NA
                    yoy_val = pd.NA
                formato = formato_por_label.get(label, "num")
                if formato == "pct":
                    ytd_fmt = formatar_percentual(ytd_val, decimais=2)
                    ytd_neg = False
                else:
                    ytd_fmt = formatar_valor_br(ytd_val)
                    ytd_neg = pd.notna(ytd_val) and ytd_val < 0
                ytd_span = f"<span class=\"dre-negative\">{ytd_fmt}</span>" if ytd_neg else ytd_fmt
                marcador = ""
                if pd.notna(yoy_val):
                    if yoy_val > 0:
                        marcador = '<span class="dre-delta-up">▲</span>'
                    elif yoy_val < 0:
                        marcador = '<span class="dre-delta-down">▼</span>'
                tip_celula = (tooltip_celula or {}).get((label, periodo), "") if tooltip_celula else ""
                if tip_celula:
                    tip_celula_html = _html_mod.escape(str(tip_celula)).replace("\n", "<br>")
                    html_tabela += f'<td class="dre-cell has-tip">{ytd_span}{marcador}<span class="tip-text">{tip_celula_html}</span></td>'
                else:
                    html_tabela += f"<td>{ytd_span}{marcador}</td>"
            html_tabela += "</tr>"

        html_tabela += "</tbody></table></div>"
        st.markdown(html_tabela, unsafe_allow_html=True)

    dre_cache_token = _cache_version_token("dre")
    df_ytd_base, dre_msg, df_base, df_valores = _build_dre_base(dre_cache_token)

    if df_ytd_base.empty:
        detalhe = f" ({dre_msg})" if dre_msg else ""
        st.warning(f"Dados DRE não disponíveis no cache. Atualize a base no menu 'Atualizar Base'.{detalhe}")
        with st.expander("Limites de recursos do Streamlit Community Cloud"):
            st.markdown(
                """
                Os limites atuais (fev/2024) são aproximadamente:
                - CPU: 0,078 cores mínimo, 2 cores máximo
                - Memória: 690MB mínimo, 2,7GB máximo
                - Armazenamento: sem mínimo, 50GB máximo

                Sintomas comuns de limite excedido:
                - App lento (throttling)
                - Mensagem "🤯 This app has gone over its resource limits."
                - Mensagem "😦 Oh no."

                Apps educacionais, open-source ou de impacto social podem solicitar aumento de recursos.
                """
            )
    else:
        mapping_entries = load_dre_mapping()
        instit_col = "Instituicao"
        _dict_aliases_dre = st.session_state.get('dict_aliases', {})

        def _alias_instituicao_dre(nome):
            if pd.isna(nome):
                return nome
            nome_str = str(nome).strip()
            if not _dict_aliases_dre:
                return nome_str
            nome_norm = normalizar_nome_instituicao(nome_str)
            return _dict_aliases_dre.get(nome_str, _dict_aliases_dre.get(nome_norm, nome_str))

        def _chave_instituicao_dre(nome):
            if pd.isna(nome):
                return ""
            txt = normalizar_nome_instituicao(str(nome).strip()).upper().strip()
            for sufixo in [" - PRUDENCIAL", " PRUDENCIAL", " S.A.", " SA", " S A"]:
                if txt.endswith(sufixo):
                    txt = txt[: -len(sufixo)].strip()
            return " ".join(txt.split())

        df_base = df_base.copy()
        df_ytd_base = df_ytd_base.copy()
        df_base[instit_col] = df_base[instit_col].astype(str).str.strip()
        df_ytd_base[instit_col] = df_ytd_base[instit_col].astype(str).str.strip()
        df_base["InstituicaoRaw"] = df_base[instit_col]
        df_ytd_base["InstituicaoRaw"] = df_ytd_base[instit_col]
        df_base["InstituicaoExib"] = df_base[instit_col].apply(_alias_instituicao_dre)
        df_ytd_base["InstituicaoExib"] = df_ytd_base[instit_col].apply(_alias_instituicao_dre)
        df_base["InstituicaoKey"] = df_base[instit_col].apply(_chave_instituicao_dre)
        df_ytd_base["InstituicaoKey"] = df_ytd_base[instit_col].apply(_chave_instituicao_dre)

        _instituicoes_dre_raw = set(df_base["InstituicaoRaw"].dropna().unique().tolist())
        _instituicoes_combinadas = {
            str(_inst).strip() for _inst in _instituicoes_dre_raw if str(_inst).strip()
        }
        instituicoes_raw = ordenar_bancos_com_alias(
            list(_instituicoes_combinadas), _dict_aliases_dre
        )
        alias_counts = pd.Series(
            [_alias_instituicao_dre(inst_raw) for inst_raw in instituicoes_raw], dtype="object"
        ).value_counts()

        def _formatar_opcao_instituicao_dre(inst_raw: str) -> str:
            alias = _alias_instituicao_dre(inst_raw)
            if alias != inst_raw and alias_counts.get(alias, 0) > 1:
                return f"{alias} ({inst_raw})"
            return alias

        anos_disponiveis = sorted(
            [
                ano for ano in df_base["ano"].dropna().unique().astype(int).tolist()
                if ano >= DRE_ANO_EXIBICAO_INICIAL
            ]
        )

        if not instituicoes_raw or not anos_disponiveis:
            st.warning("Dados DRE sem instituições ou períodos válidos.")
            st.stop()

        instituicoes_label = [_formatar_opcao_instituicao_dre(inst_raw) for inst_raw in instituicoes_raw]
        _idx_dre = _indice_default_itau_unibanco(instituicoes_raw, labels=instituicoes_label)

        col_inst, col_ano, col_base = st.columns([1, 1, 1])
        with col_inst:
            instituicao_selecionada_raw = st.selectbox(
                "Instituição",
                instituicoes_raw,
                format_func=_formatar_opcao_instituicao_dre,
                index=_idx_dre,
                key="dre_instituicao"
            )
        with col_ano:
            ano_selecionado = st.selectbox(
                "Ano",
                anos_disponiveis[::-1],
                index=0,
                key="dre_ano"
            )
        with col_base:
            base_comparacao = st.selectbox(
                "Base lucro",
                ["Lucro Líquido Acumulado", "Lucro Líquido Trimestral"],
                index=0,
                key="dre_base_comparacao_lucro",
            )

        instituicao_selecionada = _formatar_opcao_instituicao_dre(instituicao_selecionada_raw)
        instituicao_alias_selecionada = _alias_instituicao_dre(instituicao_selecionada_raw)
        timer_box_dre = st.empty()
        dre_signature = (
            "dre_consolidado",
            instituicao_selecionada_raw,
            int(ano_selecionado),
            base_comparacao,
        )
        _timer_reset_if_selection_changed("dre_timer_state", dre_signature)
        _timer_render_caption("dre_timer_state", timer_box_dre, "Tempo de carregamento da aba DRE")
        t0_dre = time.perf_counter()

        # Exibir ratios no final da tabela (sem quebrar a ordem dos demais itens)
        _labels_ratio_dre = {
            "Desp PDD / Resultado Intermediação Fin. Bruto",
            "Desp Captação / Captação",
        }
        mapping_entries_ordenado = [e for e in mapping_entries if e.get("label") not in _labels_ratio_dre] + [
            e for e in mapping_entries if e.get("label") in _labels_ratio_dre
        ]
        for _entry in mapping_entries_ordenado:
            if _entry.get("label") in _labels_ratio_dre:
                _entry["is_ratio_footer"] = True

        formato_por_label = {entry["label"]: entry.get("format", "num") for entry in mapping_entries_ordenado}
        dre_cosif_map = load_dre_cosif_mapping()
        cosif_desc_pdf_map = load_cosif_pdf_description_map()
        tooltip_por_label = {}
        entradas_com_label = []
        for entry in mapping_entries_ordenado:
            fonte_original = entry.get("original_label")
            fontes = [fonte_original] if fonte_original else entry.get("sources", [])
            fontes_fmt = ", ".join([f for f in fontes if f])
            tooltip_parts = []
            shared_help = get_help_text(entry["label"], include_source=False)
            if shared_help:
                tooltip_parts.append(shared_help)
            elif entry.get("concept"):
                tooltip_parts.append(entry["concept"])
            tooltip_parts.append("Fonte: BCB IFData Rel. 4 · trimestral · conglomerado prudencial. Nesta visão, resultados acumulados no ano são recompostos com junho no segundo semestre.")
            if entry.get("derived_metric"):
                formula = DERIVED_METRICS_FORMULAS.get(entry["label"])
                if formula:
                    tooltip_parts.append(f"Fórmula: {formula}")
            if fontes_fmt:
                tooltip_parts.append(f"Denominação IFData: {fontes_fmt}")
                tooltip_parts.append(f"Fontes: {fontes_fmt}")
            if entry.get("ytd_note"):
                tooltip_parts.append("Nota YTD: no BC o DRE é semestral acumulado; aqui exibimos acumulado do ano (YTD).")

            cosif_info = dre_cosif_map.get(entry["label"])
            if cosif_info:
                if cosif_info.get("ifdata_label"):
                    tooltip_parts.append(f"IFData (reconciliação): {cosif_info['ifdata_label']}")

                depara = cosif_info.get("depara") or []
                if depara:
                    tooltip_parts.append("De-para COSIF (conta → descrição):")
                    for item_depara in depara:
                        conta = str(item_depara.get("account") or "").strip()
                        desc = str(item_depara.get("description") or "").strip()
                        desc_pdf = cosif_desc_pdf_map.get(normalize_cosif_code_digits(conta), "") if conta else ""
                        desc_final = desc_pdf or desc
                        if conta and desc_final:
                            tooltip_parts.append(f"[{conta}] {desc_final}")
                        elif conta:
                            tooltip_parts.append(f"[{conta}]")
                elif cosif_info.get("contas"):
                    contas_txt = " + ".join([f"[{c}]" for c in cosif_info["contas"]])
                    tooltip_parts.append(f"Contas COSIF (IFData): {contas_txt}")

                if cosif_info.get("formula"):
                    tooltip_parts.append(cosif_info["formula"])
                if cosif_info.get("status"):
                    tooltip_parts.append(f"Status do mapeamento: {cosif_info['status']}")

            tooltip_por_label[entry["label"]] = "\n".join(tooltip_parts)

            label_exib = entry["label"]
            if (
                entry.get("label") == "Lucro Líquido Período Acumulado"
                and base_comparacao == "Lucro Líquido Trimestral"
            ):
                label_exib = "Lucro Líquido Trimestral"
                tooltip_por_label[entry["label"]] = (
                    (tooltip_por_label.get(entry["label"], "") + "\n").strip()
                    + "Exibição trimestral (Rel. 4): Lucro Líquido (aa) = (x) + (y) + (z)."
                ).strip()
            entrada_copy = entry.copy()
            entrada_copy["label_exib"] = label_exib
            entradas_com_label.append(entrada_copy)

        _ano_sel = int(ano_selecionado)
        _inst_key_sel = _chave_instituicao_dre(instituicao_selecionada_raw)
        _filtro_ano_ytd = df_ytd_base["ano"] == _ano_sel
        df_filtrado = df_ytd_base[
            _filtro_ano_ytd & (df_ytd_base["InstituicaoRaw"] == instituicao_selecionada_raw)
        ].copy()
        if df_filtrado.empty and instituicao_alias_selecionada:
            df_filtrado = df_ytd_base[
                _filtro_ano_ytd & (df_ytd_base["InstituicaoExib"] == instituicao_alias_selecionada)
            ].copy()
        if df_filtrado.empty and _inst_key_sel:
            df_filtrado = df_ytd_base[
                _filtro_ano_ytd & (df_ytd_base["InstituicaoKey"] == _inst_key_sel)
            ].copy()
        df_filtrado_base = df_filtrado.copy()
        usar_lucro_trimestral = base_comparacao == "Lucro Líquido Trimestral"

        diag_info = {}
        if st.session_state.get("modo_diagnostico"):
            diag_info["df_base_mb"] = _df_mem_mb(df_base)
            diag_info["df_valores_mb"] = _df_mem_mb(df_valores)
            diag_info["df_ytd_mb"] = _df_mem_mb(df_ytd_base)

        # [CHANGE] Data: 2026-04-05 | Aba: DRE (Ind. e Congl.) | Prioridade: P1
        # Motivo: o recorte derivado carregava todos os períodos da instituição em todo rerender.
        # Solução: limitar o recorte ao ano selecionado + ano anterior para preservar YoY.
        # Impacto: apenas em performance; fórmulas e valores exibidos permanecem iguais.
        # Testado em: py_compile, pytest e medição direta do slice derivado.
        periodos_derivados_relevantes = tuple(
            f"{tri}/{ano}"
            for ano in sorted({max(DRE_ANO_EXIBICAO_INICIAL - 1, int(ano_selecionado) - 1), int(ano_selecionado)})
            for tri in range(1, 5)
        )
        _perf_start("dre_derived_load")
        df_derived_slice = carregar_metricas_derivadas_slice(
            periodos=periodos_derivados_relevantes,
            instituicoes=[instituicao_selecionada_raw, instituicao_alias_selecionada],
            metricas=DERIVED_METRICS,
        )
        df_principal_capt, _ = load_principal_captacoes_data(_cache_version_token("principal"))
        tempo_derived = _perf_end("dre_derived_load")

        tooltip_celula = {}

        if not df_derived_slice.empty:
            df_derived_slice = df_derived_slice.rename(
                columns={"Métrica": "Label", "Valor": "valor", "Instituição": "Instituicao", "Período": "Periodo"}
            )
            df_derived_slice["Instituicao"] = df_derived_slice["Instituicao"].astype(str).str.strip()
            df_derived_slice["InstituicaoRaw"] = df_derived_slice["Instituicao"]
            df_derived_slice["InstituicaoExib"] = df_derived_slice["Instituicao"].apply(_alias_instituicao_dre)
            df_derived_slice["InstituicaoKey"] = df_derived_slice["Instituicao"].apply(_chave_instituicao_dre)
            df_derived_slice["Periodo"] = df_derived_slice["Periodo"].astype(str)
            # Métricas derivadas já são gravadas no cache em base anualizada/YTD.
            # Reaplicar a regra semestral (somar jun em set/dez) aqui duplica
            # o acumulado e distorce o número exibido na DRE.
            df_derived_slice[["ano", "mes"]] = extrair_ano_mes_periodo(df_derived_slice["Periodo"])
            df_derived_slice["ytd"] = pd.to_numeric(df_derived_slice["valor"], errors="coerce")
            df_derived_slice = compute_yoy(df_derived_slice)
            df_derived_slice["PeriodoExib"] = df_derived_slice["Periodo"].apply(periodo_para_exibicao)

            _colunas_calculo = [
                "Resultado com Perda Esperada (f)",
                "Rendas de Operações de Crédito (c)",
                "Rendas de Arrendamento Financeiro (d)",
                "Rendas de Outras Operações com Características de Concessão de Crédito (e)",
                "Rendas de Aplicações Interfinanceiras de Liquidez (a)",
                "Rendas de Títulos e Valores Mobiliários (b)",
                "Despesas de Captações (g)",
            ]
            _df_calc_base = df_base[
                (df_base["InstituicaoRaw"] == instituicao_selecionada_raw)
                & (df_base["ano"] == int(ano_selecionado))
            ].copy()
            if not _df_calc_base.empty:
                _df_calc_base["Periodo"] = _df_calc_base["Periodo"].astype(str)
                _df_calc_base["PeriodoExib"] = _df_calc_base["Periodo"].apply(periodo_para_exibicao)
                _cols_existentes = [c for c in _colunas_calculo if c in _df_calc_base.columns]
                for _col in _cols_existentes:
                    _df_calc_base[_col] = pd.to_numeric(_df_calc_base[_col], errors="coerce")

                def _fmt_mm_tip(_v):
                    if pd.isna(_v):
                        return "—"
                    return formatar_valor_br(_v)

                for _, _r in _df_calc_base.iterrows():
                    _periodo_exib = _r.get("PeriodoExib")
                    if not _periodo_exib:
                        continue
                    _mes_periodo = _r.get("mes", pd.NA)
                    _mes_periodo = int(_mes_periodo) if pd.notna(_mes_periodo) and _mes_periodo else None
                    _fator_anual = (12 / _mes_periodo) if _mes_periodo else None

                    _desp_pdd = pd.to_numeric(_r.get("Resultado com Perda Esperada (f)"), errors="coerce")
                    _rec_cred = pd.to_numeric(_r.get("Rendas de Operações de Crédito (c)"), errors="coerce")
                    _rec_arr = pd.to_numeric(_r.get("Rendas de Arrendamento Financeiro (d)"), errors="coerce")
                    _rec_out = pd.to_numeric(_r.get("Rendas de Outras Operações com Características de Concessão de Crédito (e)"), errors="coerce")
                    _rec_liq = pd.to_numeric(_r.get("Rendas de Aplicações Interfinanceiras de Liquidez (a)"), errors="coerce")
                    _rec_tvm = pd.to_numeric(_r.get("Rendas de Títulos e Valores Mobiliários (b)"), errors="coerce")
                    _desp_capt_periodo = pd.to_numeric(_r.get("Despesas de Captações (g)"), errors="coerce")
                    _desp_capt = _desp_capt_periodo
                    if _mes_periodo in (9, 12):
                        _jun_mask = _df_calc_base["mes"] == 6
                        _jun_series = pd.to_numeric(
                            _df_calc_base.loc[_jun_mask, "Despesas de Captações (g)"],
                            errors="coerce",
                        )
                        _desp_capt_jun = _jun_series.iloc[-1] if not _jun_series.empty else pd.NA
                        if pd.notna(_desp_capt_jun) and pd.notna(_desp_capt_periodo):
                            _desp_capt = _desp_capt_jun + _desp_capt_periodo

                    _nim = _rec_cred + _rec_arr + _rec_out if pd.notna(_rec_cred) and pd.notna(_rec_arr) and pd.notna(_rec_out) else pd.NA
                    _interm = _rec_liq + _rec_tvm + _rec_cred + _rec_arr + _rec_out if all(pd.notna(v) for v in [_rec_liq, _rec_tvm, _rec_cred, _rec_arr, _rec_out]) else pd.NA
                    _desp_capt_anual = _desp_capt * _fator_anual if pd.notna(_desp_capt) and _fator_anual else pd.NA

                    _cap = pd.NA
                    _per = str(_r.get("Periodo") or "").strip()
                    if _per and not df_principal_capt.empty:
                        _m_cap_raw = df_principal_capt[
                            (df_principal_capt["Instituicao"] == instituicao_selecionada_raw)
                            & (df_principal_capt["Periodo"] == _per)
                        ]
                        _m_cap = _m_cap_raw
                        if _m_cap.empty and instituicao_alias_selecionada:
                            _m_cap = df_principal_capt[
                                (df_principal_capt["Instituicao"] == instituicao_alias_selecionada)
                                & (df_principal_capt["Periodo"] == _per)
                            ]
                        if _m_cap.empty and _inst_key_sel:
                            _chaves_cap = df_principal_capt["Instituicao"].astype(str).apply(_chave_instituicao_dre)
                            _m_cap = df_principal_capt[
                                (_chaves_cap == _inst_key_sel)
                                & (df_principal_capt["Periodo"] == _per)
                            ]
                        if not _m_cap.empty:
                            _cap = _m_cap["Captacoes"].iloc[0]

                    _ratio_pdd_interm = (_desp_pdd / _interm) if pd.notna(_desp_pdd) and pd.notna(_interm) and _interm != 0 else pd.NA
                    _ratio_capt = (_desp_capt_anual / _cap) if pd.notna(_desp_capt_anual) and pd.notna(_cap) and _cap != 0 else pd.NA

                    tooltip_celula[("Desp PDD / Resultado Intermediação Fin. Bruto", _periodo_exib)] = (
                        f"Memória de cálculo\n"
                        f"Desp. PDD: {_fmt_mm_tip(_desp_pdd)}\n"
                        f"Resultado Interm. Fin. Bruto = Rec. AIL ({_fmt_mm_tip(_rec_liq)}) + Rec. TVM ({_fmt_mm_tip(_rec_tvm)}) + Rec. Crédito ({_fmt_mm_tip(_rec_cred)}) + Rec. Arrendamento ({_fmt_mm_tip(_rec_arr)}) + Rec. Outras Op. Crédito ({_fmt_mm_tip(_rec_out)}) = {_fmt_mm_tip(_interm)}\n"
                        f"Desp PDD / Resultado Interm. Fin. Bruto = {_fmt_mm_tip(_desp_pdd)} ÷ {_fmt_mm_tip(_interm)} = {formatar_percentual(_ratio_pdd_interm, decimais=2)}"
                    )
                    _fator_txt = f"12/{_mes_periodo}" if _mes_periodo else "12/mes"
                    _desp_capt_memoria = _fmt_mm_tip(_desp_capt)
                    if _mes_periodo in (9, 12):
                        _desp_capt_memoria = f"{_fmt_mm_tip(_desp_capt_jun)} + {_fmt_mm_tip(_desp_capt_periodo)} = {_fmt_mm_tip(_desp_capt)}"
                    tooltip_celula[("Desp Captação / Captação", _periodo_exib)] = (
                        f"Memória de cálculo\n"
                        f"Desp. Captação (YTD): {_desp_capt_memoria}\n"
                        f"Desp. Captação anualizada = {_fmt_mm_tip(_desp_capt)} × ({_fator_txt}) = {_fmt_mm_tip(_desp_capt_anual)}\n"
                        f"Captações: {_fmt_mm_tip(_cap)}\n"
                        f"Desp Captação / Captação = {_fmt_mm_tip(_desp_capt_anual)} ÷ {_fmt_mm_tip(_cap)} = {formatar_percentual(_ratio_capt, decimais=2)}"
                    )
            _filtro_ano = df_derived_slice["ano"] == int(ano_selecionado)
            df_derived_filtrado_raw = df_derived_slice[
                _filtro_ano & (df_derived_slice["InstituicaoRaw"] == instituicao_selecionada_raw)
            ].copy()
            if not df_derived_filtrado_raw.empty:
                df_derived_filtrado = df_derived_filtrado_raw
            else:
                df_derived_filtrado = df_derived_slice[
                    _filtro_ano & (df_derived_slice["InstituicaoExib"] == instituicao_alias_selecionada)
                ].copy()
                if df_derived_filtrado.empty and _inst_key_sel:
                    df_derived_filtrado = df_derived_slice[
                        _filtro_ano & (df_derived_slice["InstituicaoKey"] == _inst_key_sel)
                    ].copy()
            df_derived_filtrado = (
                df_derived_filtrado
                .sort_values(["Label", "ano", "mes", "Periodo"], na_position="last")
                .drop_duplicates(subset=["Label", "Periodo"], keep="last")
            )
            df_filtrado = pd.concat([df_filtrado, df_derived_filtrado], ignore_index=True)

        if st.session_state.get("modo_diagnostico"):
            diag_info["derived_slice_mb"] = _df_mem_mb(df_derived_slice)
            diag_info["derived_slice_rows"] = len(df_derived_slice)
            diag_info["derived_load_s"] = round(tempo_derived, 3)

        if usar_lucro_trimestral:
            df_filtrado = _aplicar_base_trimestral_dre(df_filtrado, df_valores)

        # Os períodos exibidos/baixados devem refletir apenas publicações da DRE-base,
        # sem ser "forçados" por métricas derivadas que possam existir no trimestre.
        meses_com_publicacao = (
            df_filtrado_base.loc[df_filtrado_base["ytd"].notna(), "mes"]
            .dropna()
            .astype(int)
            .unique()
            .tolist()
        )
        if int(ano_selecionado) == DRE_ANO_EXIBICAO_INICIAL:
            meses_com_publicacao = [m for m in meses_com_publicacao if m >= DRE_MES_EXIBICAO_INICIAL]
        meses_ordenados = sorted([m for m in meses_com_publicacao if m in [3, 6, 9, 12]], reverse=True)
        periodos_disponiveis = [periodo_para_exibicao(f"{int(mes/3)}/{ano_selecionado}") for mes in meses_ordenados]
        if not periodos_disponiveis:
            tempo_total_dre = time.perf_counter() - t0_dre
            _timer_store_elapsed("dre_timer_state", dre_signature, tempo_total_dre)
            _timer_render_caption("dre_timer_state", timer_box_dre, "Tempo de carregamento da aba DRE")
            st.warning("Não há períodos publicados para os filtros selecionados.")
            st.stop()

        render_table_like_carteira_4966(
            df_filtrado,
            entradas_com_label,
            periodos_disponiveis,
            formato_por_label,
            tooltip_por_label,
            tooltip_celula,
        )

        if st.session_state.get("modo_diagnostico"):
            with st.expander("diagnóstico DRE"):
                st.caption(f"Memória df_base: {diag_info.get('df_base_mb', 0):.2f} MB")
                st.caption(f"Memória df_valores: {diag_info.get('df_valores_mb', 0):.2f} MB")
                st.caption(f"Memória df_ytd: {diag_info.get('df_ytd_mb', 0):.2f} MB")
                st.caption(f"Memória recorte derivado: {diag_info.get('derived_slice_mb', 0):.2f} MB")
                st.caption(f"Linhas recorte derivado: {diag_info.get('derived_slice_rows', 0)}")
                st.caption(f"Tempo recorte derivado: {diag_info.get('derived_load_s', 0):.3f}s")

        DRE_GLOSSARIO_EXPORT_ORDER = [
            "Resultado de Intermediação Financeira Bruto",
            "Rec. Aplicações Interfinanceiras Liquidez",
            "Rec. TVMs",
            "Rec. Crédito",
            "Rec. Arrendamento Financeiro",
            "Rec. Outras Operações c/ Características de Crédito",
            "Desp. PDD",
            "Desp. Captação",
            "Desp. Dívida Elegível a Capital",
            "Res. Derivativos",
            "Outros Res. Intermediação Financeira",
            "Resultado Int. Financeira Líquido",
            "Resultado Transações Pgto",
            "Renda Tarifas Bancárias",
            "Outras Prestações de Serviços",
            "Desp. Pessoal",
            "Desp. Adm",
            "Desp. PDD Outras Operações",
            "Desp. JSCP Cooperativas",
            "Desp. Tributárias",
            "Res. Participação Controladas",
            "Outras Receitas",
            "Outras Despesas",
            "IR/CSLL",
            "Res. Participação Lucro",
            "Lucro Líquido Período Acumulado",
            "Desp PDD / Resultado Intermediação Fin. Bruto",
            "Desp Captação / Captação",
        ]

        DRE_GLOSSARIO_LABEL_ALIAS = {
            "Lucro Líquido Período Acumulado": "Lucro Líquido Período",
        }

        def _montar_glossario_export_rows():
            rows = []
            mapa_entries = {e.get("label"): e for e in mapping_entries_ordenado if e.get("label")}

            all_accounts = []
            for label_export in DRE_GLOSSARIO_EXPORT_ORDER:
                label_lookup = DRE_GLOSSARIO_LABEL_ALIAS.get(label_export, label_export)
                cosif_info = dre_cosif_map.get(label_lookup, {})
                for item_depara in (cosif_info.get("depara") or []):
                    conta = str(item_depara.get("account") or "").strip()
                    if conta:
                        all_accounts.append(conta)

            cosif_metadata_map = load_cosif_metadata_batch_cached(tuple(sorted(set(all_accounts))))

            for ordem, label_export in enumerate(DRE_GLOSSARIO_EXPORT_ORDER, start=1):
                label_lookup = DRE_GLOSSARIO_LABEL_ALIAS.get(label_export, label_export)
                entry = mapa_entries.get(label_lookup, {})
                cosif_info = dre_cosif_map.get(label_lookup, {})
                depara = cosif_info.get("depara") or []

                contas = []
                descricoes = []
                for item_depara in depara:
                    conta = str(item_depara.get("account") or "").strip()
                    desc = str(item_depara.get("description") or "").strip()
                    desc_pdf = cosif_desc_pdf_map.get(normalize_cosif_code_digits(conta), "") if conta else ""
                    desc_final = desc_pdf or desc
                    if conta:
                        contas.append(f"[{conta}]")
                    if desc_final:
                        descricoes.append(desc_final)

                ifdata_ref = str(cosif_info.get("ifdata_label") or "").strip()
                if not ifdata_ref:
                    ifdata_ref = str(entry.get("original_label") or "").strip()

                nivel = "Principal"
                if entry.get("is_child"):
                    nivel = "Filho"
                elif entry.get("is_ratio_footer"):
                    nivel = "Rodapé (ratio)"

                status_mapeamento = str(cosif_info.get("status") or "").strip() or ("mapeado" if depara else "não mapeado")

                # linha mãe
                rows.append({
                    "Ordem": ordem,
                    "Nível": nivel,
                    "Linha DRE": label_export,
                    "Referência IFData": ifdata_ref or "N/D",
                    "Contas COSIF": " | ".join(contas) if contas else "N/D",
                    "Descrição COSIF": " | ".join(descricoes) if descricoes else "N/D",
                    "Fórmula COSIF": str(cosif_info.get("formula") or "").strip() or "N/D",
                    "Título": "",
                    "Função": "",
                    "Base normativa": "",
                    "Status Mapeamento": status_mapeamento,
                })

                # sublinhas filhas (uma por conta)
                for item_depara in depara:
                    conta = str(item_depara.get("account") or "").strip()
                    if not conta:
                        continue
                    desc = str(item_depara.get("description") or "").strip()
                    desc_pdf = cosif_desc_pdf_map.get(normalize_cosif_code_digits(conta), "") if conta else ""
                    desc_final = desc_pdf or desc
                    meta = cosif_metadata_map.get(normalize_cosif_code_digits(conta), {}) if cosif_metadata_map else {}

                    conta_cosif_formatada = ""
                    try:
                        conta_cosif_formatada = ifdata_to_cosif_code(conta)
                    except Exception:
                        conta_cosif_formatada = ""

                    rows.append({
                        "Ordem": ordem,
                        "Nível": "Filho COSIF",
                        "Linha DRE": f"↳ [{conta}]",
                        "Referência IFData": ifdata_ref or "N/D",
                        "Contas COSIF": f"[{conta}]" + (f" ({conta_cosif_formatada})" if conta_cosif_formatada else ""),
                        "Descrição COSIF": desc_final or "N/D",
                        "Fórmula COSIF": "N/D",
                        "Título": str(meta.get("titulo") or "").strip() or (desc_final or "N/D"),
                        "Função": str(meta.get("funcao") or "").strip() or "N/D",
                        "Base normativa": str(meta.get("base_normativa") or "").strip(),
                        "Status Mapeamento": "metadata_ok" if str(meta.get("source_status") or "") == "ok" else "metadata_pendente",
                    })

            return rows

        # [CHANGE] Data: 2026-04-05 | Aba: DRE (Ind. e Congl.) | Prioridade: P1
        # Motivo: o workbook e o glossário COSIF eram montados em todo rerender.
        # Solução: geração lazy do Excel sob clique, com invalidação por seleção.
        # Impacto: apenas no fluxo de exportação; tabela e cálculos permanecem iguais.
        # Testado em: py_compile, pytest e inspeção estática do fluxo de export.
        def _gerar_excel_dre_export() -> bytes:
            buffer_excel = BytesIO()
            with pd.ExcelWriter(buffer_excel, engine="xlsxwriter") as writer:
                workbook = writer.book
                worksheet = workbook.add_worksheet("DRE")
                writer.sheets["DRE"] = worksheet

                fmt_head_dark = workbook.add_format({"bold": True, "font_color": "white", "bg_color": "#111111", "align": "center", "valign": "vcenter", "border": 1})
                fmt_head_mid = workbook.add_format({"bold": True, "font_color": "white", "bg_color": "#6E6E6E", "align": "center", "valign": "vcenter", "border": 1})
                fmt_item = workbook.add_format({"align": "left", "valign": "vcenter", "border": 1})
                fmt_item_child = workbook.add_format({"align": "left", "valign": "vcenter", "border": 1, "indent": 1})
                fmt_num = workbook.add_format({"align": "right", "valign": "vcenter", "border": 1, "num_format": "#,##0"})
                fmt_pct = workbook.add_format({"align": "right", "valign": "vcenter", "border": 1, "num_format": "0.00%"})

                worksheet.merge_range(0, 0, 1, 0, "Item", fmt_head_dark)
                for idx, periodo in enumerate(periodos_disponiveis):
                    col_idx = 1 + idx
                    worksheet.write(0, col_idx, periodo, fmt_head_dark)
                    worksheet.write(1, col_idx, "YTD", fmt_head_mid)

                row_idx = 2
                for entry in entradas_com_label:
                    label = entry["label"]
                    worksheet.write(row_idx, 0, entry.get("label_exib", label), fmt_item_child if entry.get("is_child") else fmt_item)
                    for idx, periodo in enumerate(periodos_disponiveis):
                        cell = df_filtrado[
                            (df_filtrado["Label"] == label)
                            & (df_filtrado["PeriodoExib"] == periodo)
                        ]
                        valor = pd.NA
                        if not cell.empty:
                            valor = cell["ytd"].iloc[0]

                        formato = formato_por_label.get(label, "num")
                        base_fmt = fmt_pct if formato == "pct" else fmt_num
                        _write_excel_number_or_blank(worksheet, row_idx, 1 + idx, valor, base_fmt)
                    row_idx += 1

                worksheet.set_column(0, 0, 52)
                worksheet.set_column(1, len(periodos_disponiveis), 16)
                worksheet.freeze_panes(2, 1)

                ws_gloss = workbook.add_worksheet("Glossário COSIF")
                writer.sheets["Glossário COSIF"] = ws_gloss
                gloss_headers = [
                    "Ordem",
                    "Nível",
                    "Linha DRE",
                    "Referência IFData",
                    "Contas COSIF",
                    "Descrição COSIF",
                    "Fórmula COSIF",
                    "Título",
                    "Função",
                    "Base normativa",
                    "Status Mapeamento",
                ]
                for col_idx, head in enumerate(gloss_headers):
                    ws_gloss.write(0, col_idx, head, fmt_head_dark)

                gloss_rows = _montar_glossario_export_rows()
                for row_idx_gl, row_data in enumerate(gloss_rows, start=1):
                    ws_gloss.write_number(row_idx_gl, 0, int(row_data["Ordem"]))
                    ws_gloss.write(row_idx_gl, 1, row_data["Nível"])
                    ws_gloss.write(row_idx_gl, 2, row_data["Linha DRE"])
                    ws_gloss.write(row_idx_gl, 3, row_data["Referência IFData"])
                    ws_gloss.write(row_idx_gl, 4, row_data["Contas COSIF"])
                    ws_gloss.write(row_idx_gl, 5, row_data["Descrição COSIF"])
                    ws_gloss.write(row_idx_gl, 6, row_data["Fórmula COSIF"])
                    ws_gloss.write(row_idx_gl, 7, row_data["Título"])
                    ws_gloss.write(row_idx_gl, 8, row_data["Função"])
                    ws_gloss.write(row_idx_gl, 9, row_data["Base normativa"])
                    ws_gloss.write(row_idx_gl, 10, row_data["Status Mapeamento"])

                ws_gloss.set_column(0, 0, 8)
                ws_gloss.set_column(1, 1, 18)
                ws_gloss.set_column(2, 2, 50)
                ws_gloss.set_column(3, 3, 50)
                ws_gloss.set_column(4, 4, 45)
                ws_gloss.set_column(5, 5, 90)
                ws_gloss.set_column(6, 6, 55)
                ws_gloss.set_column(7, 7, 45)
                ws_gloss.set_column(8, 8, 80)
                ws_gloss.set_column(9, 9, 22)
                ws_gloss.set_column(10, 10, 22)
                ws_gloss.freeze_panes(1, 0)
                ws_gloss.autofilter(0, 0, max(1, len(gloss_rows)), len(gloss_headers) - 1)

            buffer_excel.seek(0)
            return buffer_excel.getvalue()

        _popover_exportar("dre", [(
            "Excel, DRE e glossário",
            _gerar_excel_dre_export,
            f"DRE_{instituicao_selecionada.replace(' ', '_')}_{ano_selecionado}.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )])

        with st.expander("Metodologia", expanded=False, icon=":material/menu_book:"):
            st.markdown(
                f"""
                <div style="font-size: 12px; color: #666; margin-top: 6px;">
                    <strong>Base BC (Rel. 4):</strong> o Banco Central divulga o DRE de forma semestral acumulada; nesta aba exibimos o acumulado no ano (YTD) por período.<br>
                    <strong>Memória de cálculo por conceito:</strong> passe o cursor no ícone ⓘ de cada linha para ver conceito, fórmula e fontes usadas.<br>
                    <strong>Cobertura COSIF atual:</strong> {len(dre_cosif_map)} linha(s) com mapeamento explícito no arquivo versionado.<br>
                    <strong>Contas COSIF:</strong> a ajuda apresenta contas e descrições quando há correspondência documentada com a linha do IFData. Uma linha sem correspondência validada mantém essa lacuna.<br>
                    <strong>Marcadores ▲/▼:</strong> indicam crescimento ou queda em relação ao mesmo período acumulado do ano imediatamente anterior.<br>
                    <strong>Set/Dez:</strong> quando necessário, o acumulado considera a composição semestral publicada pelo BC para manter comparabilidade anual.<br>
                </div>
                """,
                unsafe_allow_html=True,
            )
        tempo_total_dre = time.perf_counter() - t0_dre
        _timer_store_elapsed("dre_timer_state", dre_signature, tempo_total_dre)
        _timer_render_caption("dre_timer_state", timer_box_dre, "Tempo de carregamento da aba DRE")
