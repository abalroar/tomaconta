"""Períodos do Snapshot: o período atual e as duas comparações.

Sem escolha, vale o trimestre mais recente contra o trimestre anterior e o mesmo
trimestre do ano anterior. A escolha guarda só o que a pessoa mudou; o resto
continua sugerido e acompanha a instituição e o período atual.
"""
from __future__ import annotations

from dataclasses import dataclass

from .peers_table_model import period_sort

CAMPOS_COMPARACAO = {"ref1": 1, "ref2": 4}  # trimestres atrás do período atual


def _recuar(periodo, trimestres):
    ano, trimestre = period_sort(periodo)
    return divmod(ano * 4 + trimestre - 1 - trimestres, 4)


def _chave(periodo):
    ano, trimestre = period_sort(periodo)
    return ano, trimestre - 1


@dataclass(frozen=True)
class PeriodosSnapshot:
    disponiveis: tuple[str, ...]  # do mais recente ao mais antigo
    atual: str
    ref1: str | None
    ref2: str | None
    sugestoes: dict

    @property
    def anteriores(self) -> list[str]:
        """Só períodos anteriores ao atual servem de comparação."""
        return self.disponiveis_ate_atual[1:]

    @property
    def disponiveis_ate_atual(self) -> list[str]:
        return [p for p in self.disponiveis if period_sort(p) <= period_sort(self.atual)]

    @property
    def trimestre_anterior(self) -> str | None:
        return self.sugestoes["ref1"]

    @property
    def atual_escolhido(self) -> bool:
        return self.atual != self.sugestoes["atual"]

    @property
    def comparacoes_escolhidas(self) -> bool:
        return any(getattr(self, campo) != self.sugestoes[campo] for campo in CAMPOS_COMPARACAO)

    @property
    def selecionados(self) -> list[str]:
        """Períodos da tela, em ordem cronológica e sem repetição."""
        return sorted({p for p in (self.atual, self.ref1, self.ref2) if p}, key=period_sort)

    def opcoes(self, campo) -> list[str | None]:
        if campo == "atual":
            return list(self.disponiveis)
        # O vazio só aparece quando a base não tem o período sugerido.
        return ([] if self.sugestoes[campo] else [None]) + self.anteriores


def resolver_periodos(disponiveis, escolha=None) -> PeriodosSnapshot:
    """Combina a escolha com o que a instituição publicou; o que não existe volta à sugestão."""
    escolha = escolha or {}
    ordem = tuple(sorted({str(p) for p in disponiveis}, key=period_sort, reverse=True))
    por_chave = {_chave(p): p for p in ordem}
    atual = escolha.get("atual") if escolha.get("atual") in ordem else ordem[0]
    sugestoes = {"atual": ordem[0], **{campo: por_chave.get(_recuar(atual, n)) for campo, n in CAMPOS_COMPARACAO.items()}}
    anteriores = {p for p in ordem if period_sort(p) < period_sort(atual)}
    referencias = {campo: escolha[campo] if escolha.get(campo) in anteriores else sugestoes[campo] for campo in CAMPOS_COMPARACAO}
    return PeriodosSnapshot(ordem, atual, sugestoes=sugestoes, **referencias)


def registrar_escolha(escolha, campo, valor, sugestao) -> dict:
    """Mudar o período atual refaz as duas sugestões; voltar à sugestão apaga a escolha."""
    nova = {} if campo == "atual" else dict(escolha or {})
    nova.pop(campo, None)
    if valor is not None and valor != sugestao:
        nova[campo] = valor
    return nova


def mesma_janela(atual, referencia) -> bool:
    """Acumulados no ano só se comparam entre os mesmos meses."""
    return bool(atual and referencia) and period_sort(atual)[1] == period_sort(referencia)[1]


def nome_comparacao(atual, referencia, padrao="") -> str:
    """QoQ e YoY valem só para o trimestre anterior e o mesmo trimestre do ano anterior."""
    if not referencia:
        return padrao
    return {_recuar(atual, 1): "QoQ", _recuar(atual, 4): "YoY"}.get(_chave(referencia), "vs")


def rotulos_comparacao(periodos: PeriodosSnapshot, exibir, *, acumulado=False) -> tuple[str, str]:
    """Rótulos dos cards; uma comparação livre traz o período no próprio nome."""
    rotulos = []
    for referencia, padrao in ((periodos.ref1, "QoQ"), (periodos.ref2, "YoY")):
        nome = nome_comparacao(periodos.atual, referencia, padrao)
        rotulos.append((f"vs {exibir(referencia)}" if nome == "vs" else nome) + (" YTD" if acumulado else ""))
    return rotulos[0], rotulos[1]


def periodos_cosif(periodos: PeriodosSnapshot, trimestres, referencia, padrao) -> list[str]:
    """Competências COSIF do Balanço, da DRE e do Excel, em ordem cronológica.

    Sem escolha, vale ``padrao`` sobre tudo o que foi publicado: o COSIF pode estar
    à frente do IF.data. Um período atual escolhido encerra a janela; comparações
    escolhidas trocam a janela pelos períodos da tela.
    """
    if periodos.comparacoes_escolhidas:
        return sorted({referencia(p) for p in periodos.selecionados} & set(trimestres))
    if periodos.atual_escolhido:
        trimestres = [t for t in trimestres if t <= referencia(periodos.atual)]
    return sorted(padrao(trimestres))
