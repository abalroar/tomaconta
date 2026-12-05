"""Tabela mensal de crédito no padrão do flash do IBBA: produtos nas linhas, meses nas colunas.

Uma tabela por métrica (saldo, crescimento, concessões, inadimplência, atraso de 15 a 90 dias e taxa),
todas lidas da base SGS já publicada. A última coluna compara o último mês com o mesmo mês do ano
anterior: variação percentual para saldo e concessões, pontos percentuais para as razões.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from io import BytesIO
from typing import Mapping, Sequence

import pandas as pd

from utils.financial_statement_style import (
    ACCENT, EXCEL_STYLES, FONT, GRID, MISSING, MUTED, NEGATIVE, SECTION,
)
from utils.sgs_credit_analytics import formatar_competencia, formatar_numero


@dataclass(frozen=True)
class Metrica:
    chave: str
    rotulo: str
    unidade: str
    casas: int
    variacao: str            # "pct" (variação %) ou "pp" (pontos percentuais) na última coluna
    nota: str


METRICAS: tuple[Metrica, ...] = (
    Metrica("saldo", "Saldo", "R$ bi", 1, "pct",
            "Saldo no fim do mês. Última coluna: variação nominal em 12 meses."),
    Metrica("crescimento", "Crescimento em 12 meses", "% a/a", 1, "pp",
            "Variação nominal do saldo contra o mesmo mês do ano anterior. Última coluna: diferença em p.p."),
    Metrica("concessoes", "Concessões", "R$ bi", 1, "pct",
            "Fluxo do mês, sem ajuste sazonal; por isso a comparação é com o mesmo mês do ano anterior."),
    Metrica("inad", "Inadimplência acima de 90 dias", "% da carteira", 2, "pp",
            "Saldo com atraso acima de 90 dias sobre a carteira. Última coluna: diferença em p.p. em 12 meses. "
            "Quebra em jan/25: com a Res. 4.966, cada banco define quando baixa a prejuízo, e quem alongou a baixa "
            "mantém mais atraso na carteira; compare 2025 em diante com cautela."),
    Metrica("atraso", "Atraso de 15 a 90 dias", "% da carteira", 2, "pp",
            "Pré-inadimplência: saldo com atraso de 15 a 90 dias sobre a carteira. "
            "Última coluna: diferença em p.p. em 12 meses."),
    Metrica("taxa", "Taxa média de juros", "% a.a.", 1, "pp",
            "Taxa média das novas operações no mês. Última coluna: diferença em p.p. em 12 meses."),
)
POR_CHAVE = {m.chave: m for m in METRICAS}


@dataclass(frozen=True)
class Linha:
    rotulo: str
    estilo: str                                   # "total", "grupo", "item" ou "sub"
    series: Mapping[str, str | tuple[str, ...]] = field(default_factory=dict)


def _produto(rotulo: str, estilo: str, saldo: str, concessoes=None, inad=None, atraso=None, taxa=None) -> Linha:
    series = {"saldo": saldo, "crescimento": saldo}
    for chave, alias in (("concessoes", concessoes), ("inad", inad), ("atraso", atraso), ("taxa", taxa)):
        if alias:
            series[chave] = alias
    return Linha(rotulo, estilo, series)


LINHAS: tuple[Linha, ...] = (
    _produto("Total SFN", "total", "saldo_sfn_total_derivado", "concessoes_total", "inad_total", "pre_inad_total"),
    Linha("Pessoa física", "secao"),
    _produto("Total PF", "total", "saldo_pf_total",
             ("concessoes_livre_pf", "concessoes_direcionado_pf"), "inad_pf"),
    _produto("Recursos livres", "grupo", "saldo_livre_pf", "concessoes_livre_pf", "inad_livre_pf",
             "pre_inad_livre_pf", "taxa_pf_livre"),
    _produto("Consignado", "item", "saldo_livre_pf_consignado", "concessoes_livre_pf_consignado",
             "inad_livre_pf_consignado", "pre_inad_livre_pf_consignado", "taxa_pf_consignado"),
    _produto("INSS", "sub", "saldo_livre_pf_consignado_inss", "concessoes_livre_pf_consignado_inss",
             "inad_livre_pf_consignado_inss", "pre_inad_livre_pf_consignado_inss", "taxa_pf_consignado_inss"),
    _produto("Público", "sub", "saldo_livre_pf_consignado_publico", "concessoes_livre_pf_consignado_publico",
             "inad_livre_pf_consignado_publico", "pre_inad_livre_pf_consignado_publico", "taxa_pf_consignado_publico"),
    _produto("Privado", "sub", "saldo_livre_pf_consignado_privado", "concessoes_livre_pf_consignado_privado",
             "inad_livre_pf_consignado_privado", "pre_inad_livre_pf_consignado_privado", "taxa_pf_consignado_privado"),
    _produto("Pessoal não consignado", "item", "saldo_livre_pf_pessoal_nao_consignado",
             "concessoes_livre_pf_nao_consignado", "inad_livre_pf_nao_consignado",
             "pre_inad_livre_pf_nao_consignado", "taxa_pf_nao_consignado"),
    _produto("Veículos", "item", "saldo_livre_pf_veiculos", "concessoes_livre_pf_veiculos",
             "inad_livre_pf_veiculos", "pre_inad_livre_pf_veiculos", "taxa_pf_veiculos"),
    _produto("Cartão de crédito", "item", "saldo_livre_pf_cartao_total", "concessoes_livre_pf_cartao",
             "inad_livre_pf_cartao_total", "pre_inad_livre_pf_cartao_total", "taxa_pf_cartao_total"),
    _produto("Rotativo", "sub", "saldo_livre_pf_cartao_rotativo", None, "inad_livre_pf_cartao_rotativo",
             "pre_inad_livre_pf_cartao_rotativo", "taxa_pf_cartao_rotativo"),
    _produto("Parcelado", "sub", "saldo_livre_pf_cartao_parcelado", None, "inad_livre_pf_cartao_parcelado",
             "pre_inad_livre_pf_cartao_parcelado", "taxa_pf_cartao_parcelado"),
    _produto("À vista", "sub", "saldo_livre_pf_cartao_vista"),
    _produto("Cheque especial", "item", "saldo_livre_pf_cheque", None, "inad_livre_pf_cheque",
             "pre_inad_livre_pf_cheque", "taxa_pf_cheque"),
    _produto("Recursos direcionados", "grupo", "saldo_direcionado_pf", "concessoes_direcionado_pf",
             "inad_direcionado_pf"),
    _produto("Imobiliário", "item", "saldo_direcionado_pf_imobiliario", "concessoes_direcionado_pf_imobiliario",
             "inad_direcionado_pf_imobiliario", "pre_inad_direcionado_pf_imobiliario", "taxa_pf_imobiliario"),
    _produto("Rural", "item", "saldo_direcionado_pf_rural"),
    _produto("BNDES", "item", "saldo_direcionado_pf_bndes"),
    _produto("Microcrédito", "item", "saldo_direcionado_pf_microcredito"),
    Linha("Pessoa jurídica", "secao"),
    _produto("Total PJ", "total", "saldo_pj_total",
             ("concessoes_livre_pj", "concessoes_direcionado_pj"), "inad_pj"),
    _produto("Recursos livres", "grupo", "saldo_livre_pj", "concessoes_livre_pj", "inad_livre_pj",
             "pre_inad_livre_pj", "taxa_pj_livre"),
    _produto("Capital de giro", "item", "saldo_livre_pj_capital_giro", "concessoes_livre_pj_capital_giro",
             "inad_livre_pj_capital_giro", "pre_inad_livre_pj_capital_giro", "taxa_pj_capital_giro"),
    _produto("Desconto de duplicatas e recebíveis", "item", "saldo_livre_pj_duplicatas", None,
             "inad_livre_pj_duplicatas", "pre_inad_livre_pj_duplicatas", "taxa_pj_duplicatas"),
    _produto("Conta garantida", "item", "saldo_livre_pj_conta_garantida", None,
             "inad_livre_pj_conta_garantida", "pre_inad_livre_pj_conta_garantida", "taxa_pj_conta_garantida"),
    _produto("ACC", "item", "saldo_livre_pj_acc"),
    _produto("Financiamento à exportação", "item", "saldo_livre_pj_exportacao"),
    _produto("Aquisição de bens", "item", "saldo_livre_pj_aquisicao_bens"),
    _produto("Recursos direcionados", "grupo", "saldo_direcionado_pj", "concessoes_direcionado_pj",
             "inad_direcionado_pj"),
    _produto("BNDES", "item", "saldo_direcionado_pj_bndes"),
    _produto("Rural", "item", "saldo_direcionado_pj_rural"),
    _produto("Imobiliário", "item", "saldo_direcionado_pj_imobiliario"),
)

FONTE = "BC, séries SGS (estatísticas monetárias e de crédito)"
COLUNA_VARIACAO = "Var. 12 meses"


@dataclass
class Tabela:
    metrica: Metrica
    meses: list[pd.Timestamp]
    linhas: list[tuple[Linha, list[float | None], float | None]]   # (linha, valores por mês, variação em 12 meses)

    @property
    def colunas(self) -> list[str]:
        return [formatar_competencia(m) for m in self.meses]

    @property
    def rotulo_variacao(self) -> str:
        return COLUNA_VARIACAO + (" (p.p.)" if self.metrica.variacao == "pp" else " (%)")


def _serie(historia: pd.DataFrame, alias: str | tuple[str, ...] | None) -> pd.Series | None:
    if alias is None:
        return None
    nomes = (alias,) if isinstance(alias, str) else alias
    if any(nome not in historia.columns for nome in nomes):
        return None
    colunas = historia[list(nomes)].apply(pd.to_numeric, errors="coerce")
    # Soma só quando todas as parcelas existem: meio total seria pior que lacuna.
    return colunas.sum(axis=1, min_count=len(nomes)).where(colunas.notna().all(axis=1))


def _valores(historia: pd.DataFrame, linha: Linha, metrica: Metrica) -> pd.Series | None:
    serie = _serie(historia, linha.series.get(metrica.chave))
    if serie is None:
        return None
    if metrica.chave in {"saldo", "concessoes"}:
        return serie / 1000.0
    if metrica.chave == "crescimento":
        anterior = serie.shift(12, freq="MS").reindex(serie.index)
        return (serie / anterior - 1.0) * 100.0
    return serie


def ultimo_mes(historia: pd.DataFrame) -> pd.Timestamp | None:
    """Último mês com saldo de crédito: Selic e CDI do mês corrente não abrem uma coluna vazia."""
    if "saldo_pf_total" not in historia.columns:
        return None
    validos = pd.to_numeric(historia["saldo_pf_total"], errors="coerce").dropna()
    return pd.Timestamp(validos.index[-1]) if not validos.empty else None


def escolher_meses(janela: Sequence[pd.Timestamp], ultimo: pd.Timestamp, maximo: int = 13) -> list[pd.Timestamp]:
    """Os meses da janela até o último com dados. Janela longa vira os dezembros anteriores mais os
    últimos `maximo` meses, para a tabela caber na tela sem perder a referência de fim de ano."""
    meses = sorted({pd.Timestamp(m) for m in janela if pd.Timestamp(m) <= ultimo})
    if len(meses) <= maximo:
        return meses
    recentes = meses[-maximo:]
    dezembros = [m for m in meses[:-maximo] if m.month == 12]
    return dezembros + recentes


def montar(historia: pd.DataFrame, metrica: str | Metrica, meses: Sequence[pd.Timestamp]) -> Tabela:
    m = POR_CHAVE[metrica] if isinstance(metrica, str) else metrica
    historia = historia.sort_index()
    linhas = []
    for linha in LINHAS:
        if linha.estilo == "secao":
            linhas.append((linha, [], None))
            continue
        valores = _valores(historia, linha, m)
        if valores is None:
            continue
        por_mes = [None if pd.isna(valores.get(mes)) else float(valores.get(mes)) for mes in meses]
        variacao = None
        if meses:
            atual = valores.get(meses[-1])
            antes = valores.get(meses[-1] - pd.DateOffset(years=1))
            if pd.notna(atual) and pd.notna(antes):
                if m.variacao == "pct":
                    variacao = (float(atual) / float(antes) - 1.0) * 100.0 if float(antes) else None
                else:
                    variacao = float(atual) - float(antes)
        linhas.append((linha, por_mes, variacao))
    # Seção sem nenhuma linha (por exemplo, taxa total PF) some junto com o cabeçalho.
    limpas = []
    for i, item in enumerate(linhas):
        if item[0].estilo == "secao" and (i + 1 >= len(linhas) or linhas[i + 1][0].estilo == "secao"):
            continue
        limpas.append(item)
    return Tabela(m, list(meses), limpas)


def formatar(valor: float | None, casas: int, sinal: bool = False) -> str:
    if valor is None or pd.isna(valor):
        return MISSING
    texto = formatar_numero(abs(valor) if sinal else valor, casas)
    if sinal:
        return ("+" if valor > 0 else "−" if valor < 0 else "") + texto
    return texto


# ---------------------------------------------------------------- tela
CSS = f"""
<style>
.tc-tabmensal-wrap {{ overflow-x: auto; margin: .25rem 0 .5rem; }}
.tc-tabmensal {{ border-collapse: collapse; font-family: {FONT}, Arial, sans-serif; font-size: .82rem;
  font-variant-numeric: tabular-nums; min-width: 100%; }}
.tc-tabmensal th {{ background: {ACCENT}; color: #fff; font-weight: 600; padding: .35rem .5rem; text-align: right;
  white-space: nowrap; }}
.tc-tabmensal th:first-child {{ text-align: left; position: sticky; left: 0; z-index: 2; }}
.tc-tabmensal td {{ padding: .28rem .5rem; text-align: right; border-bottom: 1px solid {GRID}; white-space: nowrap; }}
.tc-tabmensal td:first-child {{ text-align: left; position: sticky; left: 0; background: var(--background-color, #fff);
  z-index: 1; }}
.tc-tabmensal td.var, .tc-tabmensal th.var {{ border-left: 2px solid {GRID}; }}
.tc-tabmensal td.var {{ background: #FFF4EA; }}
.tc-tabmensal td.neg {{ color: {NEGATIVE}; }}
.tc-tabmensal tr.secao td {{ background: {SECTION}; font-weight: 700; color: {ACCENT}; }}
.tc-tabmensal tr.secao span.fixo {{ position: sticky; left: .5rem; }}
.tc-tabmensal tr.total td {{ font-weight: 700; }}
.tc-tabmensal tr.grupo td {{ font-weight: 600; }}
.tc-tabmensal tr.grupo td:first-child {{ padding-left: 1rem; }}
.tc-tabmensal tr.item td:first-child {{ padding-left: 1.8rem; }}
.tc-tabmensal tr.sub td {{ color: {MUTED}; }}
.tc-tabmensal tr.sub td:first-child {{ padding-left: 2.6rem; font-style: italic; }}
</style>
"""


def html(t: Tabela) -> str:
    cab = "".join(f"<th>{c}</th>" for c in t.colunas) + f'<th class="var">{t.rotulo_variacao}</th>'
    corpo = []
    for linha, valores, variacao in t.linhas:
        if linha.estilo == "secao":
            corpo.append(f'<tr class="secao"><td colspan="{len(t.colunas) + 2}"><span class="fixo">{linha.rotulo}</span></td></tr>')
            continue
        neg = lambda v: ' class="neg"' if v is not None and v < 0 else ""  # noqa: E731
        celulas = "".join(f"<td{neg(v)}>{formatar(v, t.metrica.casas)}</td>" for v in valores)
        classe_var = "var neg" if variacao is not None and variacao < 0 else "var"
        casas_var = 1 if t.metrica.variacao == "pct" else t.metrica.casas
        celulas += f'<td class="{classe_var}">{formatar(variacao, casas_var, sinal=True)}</td>'
        corpo.append(f'<tr class="{linha.estilo}"><td>{linha.rotulo}</td>{celulas}</tr>')
    return (CSS + '<div class="tc-tabmensal-wrap"><table class="tc-tabmensal" aria-label="Tabela mensal de crédito">'
            f'<thead><tr><th>{t.metrica.rotulo} · {t.metrica.unidade}</th>{cab}</tr></thead>'
            f'<tbody>{"".join(corpo)}</tbody></table></div>')


# ---------------------------------------------------------------- Excel
def excel(historia: pd.DataFrame, meses: Sequence[pd.Timestamp]) -> bytes:
    """Uma aba por métrica, com os períodos nas colunas e a variação em 12 meses no fim."""
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="xlsxwriter") as escritor:
        livro = escritor.book
        base = {"font_name": FONT, "font_size": 10}
        fmt = {nome: livro.add_format({**base, **estilo}) for nome, estilo in EXCEL_STYLES.items()}
        cabecalho_num = livro.add_format({**base, **EXCEL_STYLES["header"], "align": "right"})
        estilos_linha = {
            "total": {"bold": True},
            "grupo": {"bold": True, "indent": 1},
            "item": {"indent": 2},
            "sub": {"indent": 3, "italic": True, "font_color": MUTED},
        }
        for m in METRICAS:
            t = montar(historia, m, meses)
            aba = livro.add_worksheet(m.rotulo[:31])
            aba.hide_gridlines(2)
            aba.write(0, 0, f"{m.rotulo} ({m.unidade})", fmt["title"])
            aba.write(1, 0, f"Fonte: {FONTE}. Dados até {t.colunas[-1] if t.colunas else MISSING}.", fmt["note"])
            linha_cab = 3
            aba.write(linha_cab, 0, "Produto", fmt["header"])
            for j, rotulo in enumerate([*t.colunas, t.rotulo_variacao]):
                aba.write(linha_cab, 1 + j, rotulo, cabecalho_num)
            numero = "#,##0." + "0" * m.casas if m.casas else "#,##0"
            casas_var = 1 if m.variacao == "pct" else m.casas
            numero_var = "+#,##0." + "0" * casas_var + ";−#,##0." + "0" * casas_var
            cache_fmt: dict[tuple, object] = {}

            def formato(estilo: str, num: str, variacao: bool = False):
                chave = (estilo, num, variacao)
                if chave not in cache_fmt:
                    extra = {"bg_color": "#FFF4EA", "left": 1, "left_color": GRID} if variacao else {}
                    cache_fmt[chave] = livro.add_format({**base, **estilos_linha.get(estilo, {}), **extra,
                                                         "num_format": num})
                return cache_fmt[chave]

            r = linha_cab + 1
            for linha, valores, variacao in t.linhas:
                if linha.estilo == "secao":
                    aba.merge_range(r, 0, r, len(t.colunas) + 1, linha.rotulo, fmt["section"])
                    r += 1
                    continue
                aba.write(r, 0, linha.rotulo, formato(linha.estilo, "@"))
                for j, valor in enumerate(valores):
                    if valor is None:
                        aba.write(r, 1 + j, MISSING, formato(linha.estilo, "@"))
                    else:
                        aba.write_number(r, 1 + j, valor, formato(linha.estilo, numero))
                col = 1 + len(valores)
                if variacao is None:
                    aba.write(r, col, MISSING, formato(linha.estilo, "@", True))
                else:
                    aba.write_number(r, col, variacao, formato(linha.estilo, numero_var, True))
                r += 1
            aba.merge_range(r + 1, 0, r + 1, len(t.colunas) + 1,
                            f"{m.nota} Sem dado: “{MISSING}”. Séries não dessazonalizadas.", fmt["note"])
            aba.set_row(r + 1, 30)
            aba.set_column(0, 0, 36)
            aba.set_column(1, len(t.colunas), 9)
            aba.set_column(len(t.colunas) + 1, len(t.colunas) + 1, 13)
            aba.freeze_panes(linha_cab + 1, 1)
    return buffer.getvalue()
