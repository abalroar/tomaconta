"""Tela Conselho e Diretoria.

Código da tela movido do app1.py sem mudança de lógica. `render` recebe os
globais do app1 (`globals()`); os nomes que a tela usa de lá vêm listados no início.
"""
import pandas as pd
import streamlit as st


def render(api):
    ITAU_UNIBANCO_CONGLOMERADO_DEFAULT = api["ITAU_UNIBANCO_CONGLOMERADO_DEFAULT"]
    _agora_brasilia = api["_agora_brasilia"]
    _indice_default_itau_unibanco = api["_indice_default_itau_unibanco"]
    _normalizar_texto_sem_acento = api["_normalizar_texto_sem_acento"]
    _ordenar_cargos_estatutarios = api["_ordenar_cargos_estatutarios"]
    _render_orgaos_tabela_html = api["_render_orgaos_tabela_html"]
    carregar_conglomerados = api["carregar_conglomerados"]
    consultar_orgaos_estatutarios_result = api["consultar_orgaos_estatutarios_result"]
    gerar_excel_orgaos_estatutarios = api["gerar_excel_orgaos_estatutarios"]
    normalizar_codigo_cor = api["normalizar_codigo_cor"]
    obter_aliases_orgaos = api["obter_aliases_orgaos"]
    raiz_cnpj = api["raiz_cnpj"]
    render_module_help = api["render_module_help"]

    st.markdown("### Conselho e Diretoria")
    render_module_help("Conselho e Diretoria")

    try:
        dados_conglomerados = carregar_conglomerados()
    except Exception as exc:
        st.error(f"Erro ao carregar conglomerados: {exc}")
        dados_conglomerados = []

    if not dados_conglomerados:
        st.warning("Nenhum conglomerado disponível para seleção.")
    else:
        opcoes_conglomerado = []
        mapa_conglomerado = {}
        for item in dados_conglomerados:
            codigo = item.get("codigo")
            nome = str(item.get("nome") or "SEM NOME").replace(" - PRUDENCIAL", "").strip()
            if not codigo:
                continue
            chave = f"{int(codigo)} - {nome}"
            if chave in mapa_conglomerado:
                continue
            mapa_conglomerado[chave] = item
            opcoes_conglomerado.append(chave)

        default_conglomerado = ITAU_UNIBANCO_CONGLOMERADO_DEFAULT
        idx_conglomerado = opcoes_conglomerado.index(default_conglomerado) if default_conglomerado in opcoes_conglomerado else 0
        conglomerado_sel = st.selectbox(
            "Selecione o conglomerado",
            options=opcoes_conglomerado,
            index=idx_conglomerado,
            key="orgaos_conglomerado",
        )

        selecionado = mapa_conglomerado.get(conglomerado_sel, {})
        participacoes = selecionado.get("participacoes", []) or []
        instituicoes = []
        vistos = set()
        for part in participacoes:
            cnpj_raw = part.get("cnpj")
            if cnpj_raw is None:
                continue
            cnpj = raiz_cnpj(cnpj_raw)
            cond = _normalizar_texto_sem_acento(part.get("condicao", ""))
            if cond not in {"LIDER", "PARTICIPANTE"}:
                continue
            nome_inst = str(part.get("nome") or "NOME NÃO INFORMADO").strip()
            chave_inst = f"{cnpj} - {nome_inst}"
            if chave_inst in vistos:
                continue
            vistos.add(chave_inst)
            instituicoes.append({"label": chave_inst, "cnpj": cnpj, "nome": nome_inst, "id_bacen": str(part.get("idBacen") or "").strip()})

        if not instituicoes:
            st.warning("Não há instituições LIDER/PARTICIPANTE para este conglomerado.")
        else:
            opcoes_instituicao = [x["label"] for x in instituicoes]
            idx_instituicao = _indice_default_itau_unibanco(
                opcoes_instituicao,
                labels=[f"{x['label']} {x.get('nome', '')}" for x in instituicoes],
                codigos=[x.get("id_bacen") for x in instituicoes],
            )
            inst_sel = st.selectbox(
                "Selecione a instituição",
                options=opcoes_instituicao,
                index=idx_instituicao,
                key="orgaos_instituicao",
            )
            inst_obj = next((x for x in instituicoes if x["label"] == inst_sel), None)

            if inst_obj:
                st.markdown(f"#### {inst_obj['nome']}")

                aliases_df = obter_aliases_orgaos()
                cor_linha = "#F4F1EA"
                if not aliases_df.empty and "Instituição" in aliases_df.columns:
                    col_cor = "Código Cor" if "Código Cor" in aliases_df.columns else ("Cor" if "Cor" in aliases_df.columns else None)
                    if col_cor:
                        match = aliases_df[
                            aliases_df["Instituição"].astype(str).str.upper().str.strip() == inst_obj["nome"].upper().strip()
                        ]
                        if match.empty and "Alias Banco" in aliases_df.columns:
                            match = aliases_df[
                                aliases_df["Alias Banco"].astype(str).str.upper().str.strip() == inst_obj["nome"].upper().strip()
                            ]
                        if not match.empty:
                            cor_tmp = normalizar_codigo_cor(match.iloc[0].get(col_cor))
                            if cor_tmp:
                                cor_linha = cor_tmp

                st.markdown(
                    f"""
                    <style>
                    div[data-testid="stDataFrame"] tbody tr:nth-child(odd) td {{
                        background-color: {cor_linha}20;
                    }}
                    </style>
                    """,
                    unsafe_allow_html=True,
                )

                try:
                    resultado_orgaos = consultar_orgaos_estatutarios_result(
                        inst_obj["cnpj"],
                        inst_obj.get("id_bacen", ""),
                    )
                    if not resultado_orgaos.get("sucesso"):
                        st.error(str(resultado_orgaos.get("mensagem") or "API de pessoas jurídicas indisponível."))
                        st.caption("Estado técnico: fonte indisponível/contrato alterado. Não interpretar como ausência de membros.")
                    else:
                        df_orgaos = resultado_orgaos.get("df_orgaos", pd.DataFrame())
                        if df_orgaos.empty:
                            st.warning("A fonte respondeu, mas não retornou membros estatutários para esta instituição.")
                        else:
                            orgaos_disponiveis = (
                                df_orgaos[["OrgaoId", "OrgaoNome"]]
                                .drop_duplicates()
                                .sort_values(["OrgaoNome", "OrgaoId"], na_position="last")
                                .reset_index(drop=True)
                            )
                            mapa_opcoes = {
                                f"{str(row['OrgaoId']) if pd.notna(row['OrgaoId']) else 'sem-id'} - {row['OrgaoNome']}": row
                                for _, row in orgaos_disponiveis.iterrows()
                            }
                            opcoes_orgao = ["Todos"] + list(mapa_opcoes.keys())
                            orgao_sel = st.selectbox(
                                "Selecione o órgão estatutário",
                                options=opcoes_orgao,
                                index=0,
                                key="orgaos_tipo_orgao",
                            )

                            if orgao_sel == "Todos":
                                df_filtrado = df_orgaos.copy()
                            else:
                                orgao_ref = mapa_opcoes.get(orgao_sel)
                                if orgao_ref is None:
                                    df_filtrado = df_orgaos.copy()
                                else:
                                    mask_nome = df_orgaos["OrgaoNome"] == orgao_ref["OrgaoNome"]
                                    if pd.notna(orgao_ref["OrgaoId"]):
                                        mask = mask_nome & (df_orgaos["OrgaoId"] == orgao_ref["OrgaoId"])
                                    else:
                                        mask = mask_nome
                                    df_filtrado = df_orgaos[mask].copy()

                            df_filtrado = _ordenar_cargos_estatutarios(df_filtrado)

                            if df_filtrado.empty:
                                st.info(f"Sem registros para '{orgao_sel}' nesta instituição.")
                            else:
                                st.markdown(
                                    _render_orgaos_tabela_html(df_filtrado[["Nome", "Cargo"]], cor_linha=cor_linha),
                                    unsafe_allow_html=True,
                                )

                                data_extracao = _agora_brasilia().strftime('%d/%m/%Y')
                                excel_bytes = gerar_excel_orgaos_estatutarios(
                                    df_filtrado,
                                    titulo=f"Órgãos Estatutários - {inst_obj['nome']} ({orgao_sel})",
                                    cor_fundo=cor_linha,
                                    data_extracao=data_extracao,
                                )
                                st.download_button(
                                    "Download Excel",
                                    data=excel_bytes,
                                    file_name=f"orgaos_estatutarios_{inst_obj['cnpj']}_{_agora_brasilia().strftime('%Y%m%d_%H%M%S')}.xlsx",
                                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                    key="download_orgaos_estatutarios",
                                )
                except Exception as exc:
                    st.error(f"Erro ao consultar API de pessoas jurídicas: {exc}")

                st.caption(f"Consulta ao cadastro do BC em {_agora_brasilia().strftime('%d/%m/%Y, %H:%M')}.")
