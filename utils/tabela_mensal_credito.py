"""Tabela mensal de crédito no padrão de acompanhamento mensal: produtos nas linhas, meses nas colunas.

Uma tabela por métrica (saldo, crescimento, concessões, inadimplência, atraso de 15 a 90 dias e taxa),
todas lidas da base SGS já publicada. A última coluna compara o último mês com o mesmo mês do ano
anterior: variação percentual para saldo e concessões, pontos percentuais para as razões.

A foto do mês faz o corte inverso, como as tabelas PF e PJ de acompanhamento: um mês só, produtos nas
linhas e as métricas nas colunas, cada uma com o nível e as variações no mês e em 12 meses.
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
from utils.sgs_credit_registry import SGS_SERIES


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


def _variantes(titulo_saldo: str) -> dict[str, str]:
    """Títulos oficiais das séries do mesmo produto: o SGS repete o recorte depois do prefixo de cada medida."""
    base = "Saldo da carteira de crédito"
    if not titulo_saldo.startswith(base):
        return {}
    resto, recurso = titulo_saldo[len(base):], ""
    for r in (" com recursos livres", " com recursos direcionados"):
        if resto.startswith(r):
            recurso, resto = r, resto[len(r):]
    return {
        "concessoes": "Concessões de crédito" + recurso + resto,
        "taxa": "Taxa média de juros das operações de crédito" + recurso + resto,
        "atraso": "Percentual da carteira de crédito" + recurso + " com atraso entre 15 e 90 dias" + resto,
        "inad": "Inadimplência da carteira de crédito" + recurso + resto,
    }


_POR_TITULO = {spec.official_name: alias for alias, spec in SGS_SERIES.items()}


def _produto(rotulo: str, estilo: str, saldo: str, **explicitas) -> Linha:
    """Linha de produto. As demais métricas saem do registro pelo título oficial do saldo;
    `explicitas` sobrepõe uma métrica (ex.: total de concessões somando livres e direcionados)."""
    series: dict[str, str | tuple[str, ...]] = {"saldo": saldo, "crescimento": saldo}
    spec = SGS_SERIES.get(saldo)
    if spec is not None:
        for chave, titulo in _variantes(spec.official_name).items():
            if titulo in _POR_TITULO:
                series[chave] = _POR_TITULO[titulo]
    series.update({chave: alias for chave, alias in explicitas.items() if alias})
    return Linha(rotulo, estilo, series)


LINHAS: tuple[Linha, ...] = (
    _produto("Total SFN", "total", "saldo_sfn_total_derivado", concessoes="concessoes_total", inad="inad_total",
             atraso="pre_inad_total", taxa="taxa_total"),
    Linha("Pessoa física", "secao"),
    _produto("Total PF", "total", "saldo_pf_total",
             concessoes=("concessoes_livre_pf", "concessoes_direcionado_pf")),
    _produto("Recursos livres", "grupo", "saldo_livre_pf"),
    _produto("Consignado", "item", "saldo_livre_pf_consignado"),
    _produto("INSS", "sub", "saldo_livre_pf_consignado_inss"),
    _produto("Público", "sub", "saldo_livre_pf_consignado_publico"),
    _produto("Privado", "sub", "saldo_livre_pf_consignado_privado"),
    _produto("Pessoal não consignado", "item", "saldo_livre_pf_pessoal_nao_consignado"),
    _produto("Composição de dívidas", "item", "saldo_livre_pf_composicao_dividas"),
    _produto("Veículos", "item", "saldo_livre_pf_veiculos"),
    _produto("Outros bens", "item", "saldo_livre_pf_outros_bens"),
    _produto("Arrendamento mercantil", "item", "saldo_livre_pf_arrendamento"),
    _produto("Cartão de crédito", "item", "saldo_livre_pf_cartao_total"),
    _produto("Rotativo", "sub", "saldo_livre_pf_cartao_rotativo"),
    _produto("Parcelado", "sub", "saldo_livre_pf_cartao_parcelado"),
    _produto("À vista", "sub", "saldo_livre_pf_cartao_vista"),
    _produto("Cheque especial", "item", "saldo_livre_pf_cheque"),
    _produto("Desconto de cheques", "item", "saldo_livre_pf_desconto_cheques"),
    _produto("Outros", "item", "saldo_livre_pf_outros"),
    _produto("Recursos direcionados", "grupo", "saldo_direcionado_pf"),
    _produto("Imobiliário", "item", "saldo_direcionado_pf_imobiliario"),
    _produto("Taxas de mercado", "sub", "saldo_direcionado_pf_imobiliario_mercado"),
    _produto("Taxas reguladas", "sub", "saldo_direcionado_pf_imobiliario_regulado"),
    _produto("Rural", "item", "saldo_direcionado_pf_rural"),
    _produto("Taxas de mercado", "sub", "saldo_direcionado_pf_rural_mercado"),
    _produto("Taxas reguladas", "sub", "saldo_direcionado_pf_rural_regulado"),
    _produto("BNDES", "item", "saldo_direcionado_pf_bndes"),
    _produto("Capital de giro", "sub", "saldo_direcionado_pf_bndes_giro"),
    _produto("Investimento", "sub", "saldo_direcionado_pf_bndes_investimento"),
    _produto("Agroindustrial", "sub", "saldo_direcionado_pf_bndes_agro"),
    _produto("Microcrédito", "item", "saldo_direcionado_pf_microcredito"),
    _produto("Consumo", "sub", "saldo_direcionado_pf_microcredito_consumo"),
    _produto("Microempreendedor", "sub", "saldo_direcionado_pf_microcredito_mei"),
    _produto("Outros", "item", "saldo_direcionado_pf_outros"),
    Linha("Pessoa jurídica", "secao"),
    _produto("Total PJ", "total", "saldo_pj_total",
             concessoes=("concessoes_livre_pj", "concessoes_direcionado_pj")),
    _produto("Recursos livres", "grupo", "saldo_livre_pj"),
    _produto("Capital de giro", "item", "saldo_livre_pj_capital_giro"),
    _produto("Até 365 dias", "sub", "saldo_livre_pj_giro_curto"),
    _produto("Acima de 365 dias", "sub", "saldo_livre_pj_giro_longo"),
    _produto("Rotativo", "sub", "saldo_livre_pj_giro_rotativo"),
    _produto("Desconto de duplicatas e recebíveis", "item", "saldo_livre_pj_duplicatas"),
    _produto("Desconto de cheques", "item", "saldo_livre_pj_desconto_cheques"),
    _produto("Antecipação de faturas de cartão", "item", "saldo_livre_pj_antecipacao_cartao"),
    _produto("Conta garantida", "item", "saldo_livre_pj_conta_garantida"),
    _produto("Cheque especial", "item", "saldo_livre_pj_cheque"),
    _produto("Aquisição de bens", "item", "saldo_livre_pj_aquisicao_bens"),
    _produto("Veículos", "sub", "saldo_livre_pj_veiculos"),
    _produto("Outros bens", "sub", "saldo_livre_pj_outros_bens"),
    _produto("Arrendamento mercantil", "item", "saldo_livre_pj_arrendamento"),
    _produto("Vendor", "item", "saldo_livre_pj_vendor"),
    _produto("Compror", "item", "saldo_livre_pj_compror"),
    _produto("Cartão de crédito", "item", "saldo_livre_pj_cartao_total"),
    _produto("Rotativo", "sub", "saldo_livre_pj_cartao_rotativo"),
    _produto("Parcelado", "sub", "saldo_livre_pj_cartao_parcelado"),
    _produto("À vista", "sub", "saldo_livre_pj_cartao_vista"),
    _produto("ACC", "item", "saldo_livre_pj_acc"),
    _produto("Financiamento à exportação", "item", "saldo_livre_pj_exportacao"),
    _produto("Financiamento à importação", "item", "saldo_livre_pj_importacao"),
    _produto("Repasse externo", "item", "saldo_livre_pj_repasse_externo"),
    _produto("Outros", "item", "saldo_livre_pj_outros"),
    _produto("Recursos direcionados", "grupo", "saldo_direcionado_pj"),
    _produto("BNDES", "item", "saldo_direcionado_pj_bndes"),
    _produto("Capital de giro", "sub", "saldo_direcionado_pj_bndes_giro"),
    _produto("Investimento", "sub", "saldo_direcionado_pj_bndes_investimento"),
    _produto("Agroindustrial", "sub", "saldo_direcionado_pj_bndes_agro"),
    _produto("Rural", "item", "saldo_direcionado_pj_rural"),
    _produto("Taxas de mercado", "sub", "saldo_direcionado_pj_rural_mercado"),
    _produto("Taxas reguladas", "sub", "saldo_direcionado_pj_rural_regulado"),
    _produto("Imobiliário", "item", "saldo_direcionado_pj_imobiliario"),
    _produto("Taxas de mercado", "sub", "saldo_direcionado_pj_imobiliario_mercado"),
    _produto("Taxas reguladas", "sub", "saldo_direcionado_pj_imobiliario_regulado"),
    _produto("Outros", "item", "saldo_direcionado_pj_outros"),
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
    if len(nomes) == 1:
        return pd.to_numeric(historia[nomes[0]], errors="coerce")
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
        # Produto que nasceu zerado (ex.: arrendamento) não tem crescimento definido.
        return ((serie / anterior - 1.0) * 100.0).where(anterior != 0)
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


def _negativo(valor: float | None, casas: int) -> bool:
    """Negativo depois de arredondar: −0,04 com uma casa vira 0,0, sem sinal nem vermelho."""
    return valor is not None and not pd.isna(valor) and round(float(valor), casas) < 0


def formatar(valor: float | None, casas: int, sinal: bool = False) -> str:
    if valor is None or pd.isna(valor):
        return MISSING
    if sinal:
        arredondado = round(float(valor), casas)
        texto = formatar_numero(abs(arredondado), casas)
        return ("+" if arredondado > 0 else "−" if arredondado < 0 else "") + texto
    return formatar_numero(valor, casas)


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
        neg = lambda v: ' class="neg"' if _negativo(v, t.metrica.casas) else ""  # noqa: E731
        celulas = "".join(f"<td{neg(v)}>{formatar(v, t.metrica.casas)}</td>" for v in valores)
        casas_var = 1 if t.metrica.variacao == "pct" else t.metrica.casas
        classe_var = "var neg" if _negativo(variacao, casas_var) else "var"
        celulas += f'<td class="{classe_var}">{formatar(variacao, casas_var, sinal=True)}</td>'
        corpo.append(f'<tr class="{linha.estilo}"><td>{linha.rotulo}</td>{celulas}</tr>')
    return (CSS + '<div class="tc-tabmensal-wrap"><table class="tc-tabmensal" aria-label="Tabela mensal de crédito">'
            f'<thead><tr><th>{t.metrica.rotulo} · {t.metrica.unidade}</th>{cab}</tr></thead>'
            f'<tbody>{"".join(corpo)}</tbody></table></div>')


# ---------------------------------------------------------------- Excel
def excel(historia: pd.DataFrame, meses: Sequence[pd.Timestamp]) -> bytes:
    """A foto do último mês e uma aba por métrica, com os períodos nas colunas e a variação em 12 meses no fim."""
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="xlsxwriter") as escritor:
        livro = escritor.book
        if meses:
            _aba_foto(livro, montar_foto(historia, meses[-1]))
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


# ---------------------------------------------------------------- foto do mês
@dataclass(frozen=True)
class ColunaFoto:
    grupo: str
    rotulo: str
    metrica: str
    calculo: str         # "nivel", "mes" (contra o mês anterior), "ano" (contra 12 meses antes), "acum", "acum_ano"
    casas: int

    @property
    def variacao(self) -> bool:
        return self.calculo in {"mes", "ano", "acum_ano"}


COLUNAS_FOTO: tuple[ColunaFoto, ...] = (
    ColunaFoto("Saldo (R$ bi)", "Mês", "saldo", "nivel", 1),
    ColunaFoto("Saldo (R$ bi)", "Δ mês %", "saldo", "mes", 1),
    ColunaFoto("Saldo (R$ bi)", "Δ 12m %", "saldo", "ano", 1),
    ColunaFoto("Concessões (R$ bi)", "Mês", "concessoes", "nivel", 1),
    ColunaFoto("Concessões (R$ bi)", "Δ 12m %", "concessoes", "ano", 1),
    ColunaFoto("Concessões (R$ bi)", "12 meses", "concessoes", "acum", 1),
    ColunaFoto("Concessões (R$ bi)", "Δ 12m %", "concessoes", "acum_ano", 1),
    ColunaFoto("Inad. > 90 dias (%)", "Mês", "inad", "nivel", 2),
    ColunaFoto("Inad. > 90 dias (%)", "Δ mês p.p.", "inad", "mes", 2),
    ColunaFoto("Inad. > 90 dias (%)", "Δ 12m p.p.", "inad", "ano", 2),
    ColunaFoto("Atraso 15–90 dias (%)", "Mês", "atraso", "nivel", 2),
    ColunaFoto("Atraso 15–90 dias (%)", "Δ mês p.p.", "atraso", "mes", 2),
    ColunaFoto("Atraso 15–90 dias (%)", "Δ 12m p.p.", "atraso", "ano", 2),
    ColunaFoto("Taxa média (% a.a.)", "Mês", "taxa", "nivel", 1),
    ColunaFoto("Taxa média (% a.a.)", "Δ mês p.p.", "taxa", "mes", 1),
    ColunaFoto("Taxa média (% a.a.)", "Δ 12m p.p.", "taxa", "ano", 1),
)
NOTA_FOTO = (
    "Um mês, com produtos nas linhas. Saldo e concessões variam em %; inadimplência, atraso e taxa, em pontos "
    "percentuais. Concessões não têm ajuste sazonal: compare com o mesmo mês do ano anterior ou pelo acumulado "
    "em 12 meses, que exige os 12 meses publicados. Inadimplência tem quebra em jan/25 (Res. 4.966)."
)


@dataclass
class Foto:
    mes: pd.Timestamp
    linhas: list[tuple[Linha, list[float | None]]]

    @property
    def grupos(self) -> list[tuple[str, int]]:
        saida: list[tuple[str, int]] = []
        for coluna in COLUNAS_FOTO:
            if saida and saida[-1][0] == coluna.grupo:
                saida[-1] = (coluna.grupo, saida[-1][1] + 1)
            else:
                saida.append((coluna.grupo, 1))
        return saida


def _calcular(serie: pd.Series, coluna: ColunaFoto, mes: pd.Timestamp) -> float | None:
    atual = serie.get(mes)
    if atual is None or pd.isna(atual):
        return None
    if coluna.calculo in {"nivel", "acum"}:
        return float(atual)
    antes = serie.get(mes - (pd.DateOffset(months=1) if coluna.calculo == "mes" else pd.DateOffset(years=1)))
    if antes is None or pd.isna(antes):
        return None
    if coluna.metrica in {"saldo", "concessoes"}:
        return (float(atual) / float(antes) - 1.0) * 100.0 if float(antes) else None
    return float(atual) - float(antes)


def montar_foto(historia: pd.DataFrame, mes: pd.Timestamp) -> Foto:
    # Só as séries da foto, em float64: cada leitura percorria as 459 colunas do quadro em Float64 com máscara.
    usadas = {nome for linha in LINHAS for alias in linha.series.values() for nome in ((alias,) if isinstance(alias, str) else alias)}
    historia = historia[[c for c in historia.columns if c in usadas]].apply(pd.to_numeric, errors="coerce").astype("float64").sort_index()
    mes = pd.Timestamp(mes)
    historia = historia.reindex(pd.date_range(historia.index.min(), max(historia.index.max(), mes), freq="MS"))
    linhas: list[tuple[Linha, list[float | None]]] = []
    for linha in LINHAS:
        if linha.estilo == "secao":
            linhas.append((linha, []))
            continue
        series = {chave: _valores(historia, linha, POR_CHAVE[chave]) for chave in ("saldo", "concessoes", "inad", "atraso", "taxa")}
        if series["concessoes"] is not None:
            # Acumulado só com os 12 meses publicados: lacuna no meio subestimaria o fluxo.
            series["concessoes_acum"] = series["concessoes"].rolling(12, min_periods=12).sum()
        valores = []
        for c in COLUNAS_FOTO:
            serie = series.get(f"{c.metrica}_acum" if c.calculo.startswith("acum") else c.metrica)
            valores.append(None if serie is None else _calcular(serie, c, mes))
        if all(v is None for v in valores):
            continue
        linhas.append((linha, valores))
    limpas = [item for i, item in enumerate(linhas)
              if not (item[0].estilo == "secao" and (i + 1 >= len(linhas) or linhas[i + 1][0].estilo == "secao"))]
    return Foto(mes, limpas)


def _texto_foto(valor: float | None, coluna: ColunaFoto) -> str:
    return formatar(valor, coluna.casas, sinal=coluna.variacao)


def html_foto(foto: Foto) -> str:
    inicio_grupo = {i for i, c in enumerate(COLUNAS_FOTO) if i == 0 or COLUNAS_FOTO[i - 1].grupo != c.grupo}
    grupos = "".join(f'<th class="var" colspan="{n}" style="text-align:center">{g}</th>' for g, n in foto.grupos)
    marca = ' class="var"'
    subs = "".join(f"<th{marca if i in inicio_grupo else ''}>{c.rotulo}</th>" for i, c in enumerate(COLUNAS_FOTO))
    corpo = []
    for linha, valores in foto.linhas:
        if linha.estilo == "secao":
            corpo.append(f'<tr class="secao"><td colspan="{len(COLUNAS_FOTO) + 1}"><span class="fixo">{linha.rotulo}</span></td></tr>')
            continue
        celulas = []
        for i, (coluna, valor) in enumerate(zip(COLUNAS_FOTO, valores)):
            classes = [c for c in ("var" if i in inicio_grupo else "", "neg" if coluna.variacao and _negativo(valor, coluna.casas) else "") if c]
            atributo = f' class="{" ".join(classes)}"' if classes else ""
            celulas.append(f"<td{atributo}>{_texto_foto(valor, coluna)}</td>")
        corpo.append(f'<tr class="{linha.estilo}"><td>{linha.rotulo}</td>{"".join(celulas)}</tr>')
    return (CSS + "<style>.tc-tabmensal.foto td.var { background: transparent; }</style>"
            + '<div class="tc-tabmensal-wrap"><table class="tc-tabmensal foto" aria-label="Foto do mês do crédito">'
            f'<thead><tr><th rowspan="2">{formatar_competencia(foto.mes)}</th>{grupos}</tr><tr>{subs}</tr></thead>'
            f'<tbody>{"".join(corpo)}</tbody></table></div>')


def _aba_foto(livro, foto: Foto) -> None:
    base = {"font_name": FONT, "font_size": 10}
    fmt = {nome: livro.add_format({**base, **estilo}) for nome, estilo in EXCEL_STYLES.items()}
    cab = livro.add_format({**base, **EXCEL_STYLES["header"], "align": "center", "border": 1, "border_color": "#FFFFFF"})
    estilos_linha = {"total": {"bold": True}, "grupo": {"bold": True, "indent": 1}, "item": {"indent": 2},
                     "sub": {"indent": 3, "italic": True, "font_color": MUTED}}
    cache: dict[tuple, object] = {}

    def formato(estilo: str, num: str):
        if (estilo, num) not in cache:
            cache[(estilo, num)] = livro.add_format({**base, **estilos_linha.get(estilo, {}), "num_format": num})
        return cache[(estilo, num)]

    aba = livro.add_worksheet("Foto do mês")
    aba.hide_gridlines(2)
    aba.write(0, 0, f"Crédito SFN: foto de {formatar_competencia(foto.mes)}", fmt["title"])
    aba.write(1, 0, f"Fonte: {FONTE}.", fmt["note"])
    aba.merge_range(3, 0, 4, 0, "Produto", fmt["header"])
    coluna = 1
    for grupo, n in foto.grupos:
        if n > 1:
            aba.merge_range(3, coluna, 3, coluna + n - 1, grupo, cab)
        else:
            aba.write(3, coluna, grupo, cab)
        coluna += n
    for j, c in enumerate(COLUNAS_FOTO):
        aba.write(4, 1 + j, c.rotulo, cab)
    r = 5
    for linha, valores in foto.linhas:
        if linha.estilo == "secao":
            aba.merge_range(r, 0, r, len(COLUNAS_FOTO), linha.rotulo, fmt["section"])
            r += 1
            continue
        aba.write(r, 0, linha.rotulo, formato(linha.estilo, "@"))
        for j, (c, valor) in enumerate(zip(COLUNAS_FOTO, valores)):
            casas = "0" * c.casas
            num = f"+#,##0.{casas};−#,##0.{casas}" if c.variacao else f"#,##0.{casas}"
            if valor is None:
                aba.write(r, 1 + j, MISSING, formato(linha.estilo, "@"))
            else:
                aba.write_number(r, 1 + j, valor, formato(linha.estilo, num))
        r += 1
    aba.merge_range(r + 1, 0, r + 1, len(COLUNAS_FOTO), NOTA_FOTO, fmt["note"])
    aba.set_row(r + 1, 42)
    aba.set_column(0, 0, 36)
    aba.set_column(1, len(COLUNAS_FOTO), 10)
    aba.freeze_panes(5, 1)


# ---------------------------------------------------------------- PowerPoint
def pptx_foto(foto: Foto, linhas_por_slide: int = 18) -> bytes:
    """Foto do mês em slides nativos (tabela editável), quebrando PF e PJ em páginas que caibam."""
    from pptx import Presentation
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches

    from utils.presentation_tables import _cell, _slide, _table, _text, pin_run_fonts
    from utils.financial_statement_style import SLIDE_MARGIN, SLIDE_CONTENT

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    paginas: list[list[tuple[Linha, list[float | None]]]] = [[]]
    secao_atual = None
    for item in foto.linhas:
        linha = item[0]
        if linha.estilo == "secao":
            secao_atual = linha
            # Seção nova começa em página nova se a atual já passou da metade.
            if len(paginas[-1]) > linhas_por_slide // 2:
                paginas.append([])
        elif len(paginas[-1]) >= linhas_por_slide:
            paginas.append([(Linha(f"{secao_atual.rotulo} (continuação)", "secao"), [])] if secao_atual else [])
        paginas[-1].append(item)
    largura_rotulo = 2.65
    largura = (SLIDE_CONTENT - largura_rotulo) / len(COLUNAS_FOTO)
    estilo_cor = {"sub": "626970"}
    for numero, pagina in enumerate(paginas, start=1):
        slide = _slide(prs, f"Crédito SFN: foto de {formatar_competencia(foto.mes)}",
                       "Produtos nas linhas; saldo e concessões em R$ bi, razões em % e variações em p.p.", numero)
        alturas = [.3, .34] + [.24] * len(pagina)
        tabela = _table(slide, 2 + len(pagina), 1 + len(COLUNAS_FOTO), 1.3, alturas,
                        [largura_rotulo] + [largura] * len(COLUNAS_FOTO))
        tabela.cell(0, 0).merge(tabela.cell(1, 0))
        _cell(tabela.cell(0, 0), "Produto", size=9, header=True)
        coluna = 1
        for grupo, n in foto.grupos:
            if n > 1:
                tabela.cell(0, coluna).merge(tabela.cell(0, coluna + n - 1))
            _cell(tabela.cell(0, coluna), grupo, size=9, header=True, centered=True)
            coluna += n
        for j, c in enumerate(COLUNAS_FOTO):
            _cell(tabela.cell(1, 1 + j), c.rotulo, size=8, header=True, centered=True)
        for i, (linha, valores) in enumerate(pagina, start=2):
            if linha.estilo == "secao":
                tabela.cell(i, 0).merge(tabela.cell(i, len(COLUNAS_FOTO)))
                _cell(tabela.cell(i, 0), linha.rotulo, size=9, bold=True, background=SECTION, color=ACCENT)
                continue
            recuo = {"total": "", "grupo": "  ", "item": "    ", "sub": "      "}.get(linha.estilo, "")
            negrito = linha.estilo in {"total", "grupo"}
            cor = estilo_cor.get(linha.estilo, "24282E")
            _cell(tabela.cell(i, 0), recuo + linha.rotulo, size=8.5, bold=negrito, color=cor)
            for j, (c, valor) in enumerate(zip(COLUNAS_FOTO, valores)):
                negativo = c.variacao and valor is not None and valor < 0
                _cell(tabela.cell(i, 1 + j), _texto_foto(valor, c), size=8, bold=negrito,
                      color=NEGATIVE if negativo else cor)
                tabela.cell(i, 1 + j).text_frame.paragraphs[0].alignment = PP_ALIGN.RIGHT
        # Margens verticais mínimas: com as do padrão, 18 linhas não cabem acima do rodapé.
        for linha_tabela in tabela.rows:
            for celula in linha_tabela.cells:
                celula.margin_top = celula.margin_bottom = Inches(.01)
        _text(slide, SLIDE_MARGIN, 6.85, SLIDE_CONTENT, .4, f"Fonte: {FONTE}. {NOTA_FOTO}", 8, color=MUTED)
    pin_run_fonts(prs)
    buffer = BytesIO()
    prs.save(buffer)
    return buffer.getvalue()
