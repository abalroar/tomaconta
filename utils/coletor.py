"""Tira os módulos importados da varredura do coletor de lixo.

O Streamlit roda gc.collect(2) ao fim de cada execução do script, com o GIL preso para todos os
usuários. Quase tudo o que ele percorre são módulos importados, que nunca viram lixo. gc.freeze()
os põe numa geração que o coletor não visita.

O congelamento pega tudo o que existe naquele instante. Por isso só ocorre em processo novo e antes
de qualquer tela rodar, e as execuções que já tinham começado recomeçam: o espaço de nomes que fica
congelado é o de uma execução que não carregou dado nenhum.
"""
import gc
import sys
import threading
import weakref

import streamlit as st
from streamlit.runtime.scriptrunner import get_script_run_ctx

# Depois de um deploy sem reinício o processo já guarda sessões com dados: não congelar.
_resolvido = "utils.ifdata_cache" in sys.modules
_trava = threading.Lock()


def congelamento_resolvido() -> bool:
    return _resolvido or not st.runtime.exists()


def _esvaziar_sessao_ao_fechar() -> None:
    """A sessão que abre o processo fica num ciclo congelado; ao fechar, solta os dados dela."""
    ctx = get_script_run_ctx()
    sessao = st.runtime.get_instance()._session_mgr.get_session_info(ctx.session_id).session
    weakref.finalize(sessao, ctx.session_state._state.clear).atexit = False
    weakref.finalize(sessao, ctx.fragment_storage.clear).atexit = False


def congelar_modulos_importados() -> bool:
    """Congela uma vez por processo. Devolve True quando a execução deve recomeçar."""
    global _resolvido
    with _trava:
        try:
            _esvaziar_sessao_ao_fechar()
        except Exception:
            # Sem a garantia de soltar os dados, vale o comportamento padrão do Streamlit.
            _resolvido = True
            return False
        if not _resolvido:
            gc.collect()
            gc.freeze()
            _resolvido = True
        return True
