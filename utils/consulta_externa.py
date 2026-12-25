"""Consultas a sites externos feitas enquanto a tela abre.

O dado consultado aqui é acessório (há versão nova? saiu mês novo?): a tela funciona sem ele. Por isso
o prazo é curto, sem repetição, e a falha vale por alguns minutos em vez de ser refeita a cada clique
ou guardada pelo mesmo prazo de uma resposta boa.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable, Hashable

PRAZO_TELA = (3, 6)      # segundos para conectar e para responder
PRAZO_FALHA = 300        # segundos até tentar de novo depois de uma falha

_TRAVA = threading.Lock()
_TRAVAS: dict[Hashable, threading.Lock] = {}
_FALHAS: dict[Hashable, tuple[float, Any]] = {}


class RespostaParcial(RuntimeError):
    """Parte das fontes falhou; `valor` traz o que as outras responderam."""

    def __init__(self, valor: Any, motivo: str):
        super().__init__(motivo)
        self.valor = valor


def consultar(chave: Hashable, consulta: Callable[[], Any], *, padrao: Any = None, prazo_falha: float = PRAZO_FALHA) -> Any:
    """`consulta` guarda a própria resposta boa (cache_data) e levanta exceção na falha.

    A trava por chave faz sessões simultâneas esperarem uma tentativa só.
    """
    with _TRAVA:
        trava = _TRAVAS.setdefault(chave, threading.Lock())
    with trava:
        ate, valor = _FALHAS.get(chave, (0.0, None))
        if time.monotonic() < ate:
            return valor
        try:
            valor = consulta()
        except Exception as exc:  # fonte fora do ar não derruba a tela
            logging.getLogger(__name__).warning("Consulta externa %s sem resposta: %s", chave, exc)
            valor = getattr(exc, "valor", padrao)
            _FALHAS[chave] = (time.monotonic() + prazo_falha, valor)
            return valor
        _FALHAS.pop(chave, None)
        return valor


def esquecer_falhas(nome: str) -> None:
    """Refaz na próxima vez as consultas cuja chave é `nome` ou começa por ele."""
    for chave in list(_FALHAS):
        if chave == nome or isinstance(chave, tuple) and chave[0] == nome:
            _FALHAS.pop(chave, None)
