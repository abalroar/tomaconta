"""Seguros (SES/Susep): contas do setorial, sem Streamlit.

Os parquets de ``data/bundled/susep`` saem de ``scripts/build_susep.py``. Definições:

- prêmio emitido (PE) = prêmio emitido de risco + prêmio em regime de capitalização, sem VGBL;
- receitas do mercado = PE de seguros + contribuições de previdência (VGBL, PGBL e tradicional) + capitalização;
- índices por ramo sobre o prêmio ganho (PG); a margem é PG − sinistros + resseguro − comissões;
- "seguradoras" nos agregados de balanço são as companhias de código iniciado em 0 (seguros e previdência aberta);
- a DRE da Susep é acumulada no ano. Índices de um período são sempre soma ÷ soma, nunca média de índices;
- grupos econômicos: a composição mais recente publicada pela Susep, aplicada a todos os períodos;
- ausência é NaN até a borda (N/D na tela, vazio no arquivo).
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
import re

import numpy as np
import pandas as pd

PASTA = Path(__file__).resolve().parents[1] / "data" / "bundled" / "susep"
TABELAS = ("seguros_cia", "seguros_ramo", "balanco_cia", "previdencia_cia", "capitalizacao_cia", "cessoes_cia",
           "companhias", "ramos")
MESES = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")
VGBL = "VG"

# Grupos oficiais de ramos (dois primeiros dígitos do código), na ordem do setorial.
RAMOS = {"05": "Automóvel", "09": "Pessoas Coletivo", "01": "Patrimonial", "13": "Pessoas Individual",
         "11": "Rural", "10": "Habitacional", "07": "Riscos Financeiros", "06": "Transportes",
         "03": "Responsabilidades"}
PRINCIPAIS = ("Automóvel", "Pessoas Coletivo", "Patrimonial", "Pessoas Individual")
OUTROS_RAMOS = ("Rural", "Habitacional", "Riscos Financeiros", "Transportes", "Responsabilidades")
DEMAIS = "Demais 2"
DESCRICAO = {
    "Automóvel": "Casco, Responsabilidade Civil e Assistência",
    "Pessoas Coletivo": "Prestamista (ex Habitacional e Rural), Vida em Grupo, Acidentes Pessoais, Funeral e "
                        "Doenças Graves (Contratação pelas Empresas)",
    "Patrimonial": "Riscos Operacionais, Residencial, Garantia Estendida, Empresarial e Riscos Diversos",
    "Pessoas Individual": "Vida, Acidentes Pessoais, Prestamista (ex Habitacional e Rural), Funeral",
    "Rural": "Seguro Agrícola (c/ e s/ cob. do FESR), Penhor Rural e Seguro de Vida do Produtor Rural",
    "Habitacional": "Prestamista e Demais Coberturas",
    "Riscos Financeiros": "Seguro Garantia (Setor Público e Privado), Crédito e Fiança Locatícia",
    "Transportes": "Transporte Rodoviário Carga, Desvio Carga, Transporte Nacional e Internacional",
    "Responsabilidades": "Responsabilidades de Administradores, Profissionais e Geral",
}
NOTA_ROE = ("* ROE = lucro líquido do período ÷ média do PL no início (dezembro do ano anterior) e no fim do período. "
            "No acumulado do ano, o lucro é anualizado.")
FLUXOS = ["premios_emitidos", "contribuicoes_risco", "variacao_provisoes", "premios_ganhos", "sinistros", "resseguro",
          "aquisicao", "administrativas", "tributos", "outras_operacionais", "previdencia", "capitalizacao",
          "financeiro", "patrimonial", "operacional", "ativos_nao_correntes", "antes_impostos", "imposto_renda",
          "contribuicao_social", "participacoes", "lucro_liquido"]


# =============================================================================
# DADOS E PERÍODOS
# =============================================================================


def carregar(pasta: Path | None = None) -> dict:
    pasta = pasta or PASTA
    dados = {nome: pd.read_parquet(pasta / f"{nome}.parquet") for nome in TABELAS}
    dados["meta"] = json.loads((pasta / "meta.json").read_text(encoding="utf-8"))
    seguros = dados["seguros_cia"]
    seguros["pe"] = seguros.premio_emitido + seguros.premio_capitalizado
    seguros["resseguro"] = seguros.receita_resseguro - seguros.despesa_resseguro
    seguros["ramo"] = seguros.grupo_ramo.map(RAMOS).fillna(DEMAIS)
    # O VGBL entra como previdência; aqui fica fora de prêmio, sinistro e comissão.
    dados["seguros"] = seguros[seguros.grupo_ramo != VGBL]
    dados["fim"] = int(dados["meta"]["competencia_final"])
    return dados


@dataclass(frozen=True)
class Periodo:
    rotulo: str
    ini: int
    fim: int

    @property
    def meses(self) -> int:
        return (self.fim // 100 - self.ini // 100) * 12 + self.fim % 100 - self.ini % 100 + 1

    @property
    def fechado(self) -> bool:
        return self.meses == 12

    @property
    def ano_antes(self) -> "Periodo":
        rotulo = str(int(self.rotulo) - 1) if self.rotulo.isdigit() else \
            re.sub(r"\d\d$", lambda m: f"{int(m.group()) - 1:02d}", self.rotulo)
        return Periodo(rotulo, self.ini - 100, self.fim - 100)


def mes_curto(aaaamm: int, separador: str = "/") -> str:
    return f"{MESES[aaaamm % 100 - 1]}{separador}{str(aaaamm // 100)[2:]}"


def soma_meses(aaaamm: int, n: int) -> int:
    total = aaaamm // 100 * 12 + aaaamm % 100 - 1 + n
    return total // 12 * 100 + total % 12 + 1


def ano(a: int) -> Periodo:
    return Periodo(str(a), a * 100 + 1, a * 100 + 12)


def acumulado(fim: int) -> Periodo:
    """Janeiro até ``fim``: '10M26'. Em dezembro é o próprio ano."""
    a, m = divmod(fim, 100)
    return ano(a) if m == 12 else Periodo(f"{m}M{a % 100:02d}", a * 100 + 1, fim)


def ultimo_ano(fim: int) -> int:
    return fim // 100 if fim % 100 == 12 else fim // 100 - 1


def periodos_anuais(fim: int, desde: int = 2016) -> list[Periodo]:
    """Anos fechados e, fora de dezembro, o acumulado do ano corrente na última posição."""
    anos = [ano(a) for a in range(desde, ultimo_ano(fim) + 1)]
    return anos if fim % 100 == 12 else [*anos, acumulado(fim)]


def trimestres(fim: int, n: int = 9) -> list[Periodo]:
    """Últimos ``n`` trimestres completos, rotulados pelo mês final como no setorial (jun/25)."""
    ultimo = soma_meses(fim, -(fim % 100 % 3))
    fins = [soma_meses(ultimo, -3 * i) for i in range(n)][::-1]
    return [Periodo(mes_curto(f), soma_meses(f, -2), f) for f in fins]


def nome_trimestre(p: Periodo) -> str:
    return f"{p.fim % 100 // 3}T{p.fim // 100 % 100:02d}"


def _divide(a, b):
    """Razão que vira ausência quando o denominador falta ou não é positivo."""
    if isinstance(b, (pd.Series, pd.DataFrame)):
        return a / b.where(b > 0)
    return a / b if b is not None and pd.notna(b) and b > 0 else np.nan


def variacao(atual, anterior):
    r = _divide(atual, anterior)
    return r - 1


# =============================================================================
# PRÊMIOS, RAMOS E RECEITAS
# =============================================================================


def _somar(quadro: pd.DataFrame, periodo: Periodo, chaves, colunas):
    recorte = quadro[quadro.damesano.between(periodo.ini, periodo.fim)]
    return recorte[colunas].sum() if chaves is None else recorte.groupby(chaves)[colunas].sum()


def premios_por_ramo(dados: dict, periodos: list[Periodo]) -> pd.DataFrame:
    """PE por ramo (linhas) e período (colunas), em R$."""
    ordem = [*RAMOS.values(), DEMAIS]
    return pd.DataFrame({p.rotulo: _somar(dados["seguros"], p, "ramo", "pe") for p in periodos}).reindex(ordem)


def indices_por_ramo(dados: dict, periodos: list[Periodo]) -> dict[str, pd.DataFrame]:
    """Por ramo: PG (R$), sinistralidade, comissionamento, resseguro e margem sobre o PG. Inclui 'Total'."""
    campos = ["pe", "premio_ganho", "sinistro", "comissao", "resseguro"]
    saida = {}
    somas = {p.rotulo: _somar(dados["seguros"], p, "ramo", campos) for p in periodos}
    for ramo in [*RAMOS.values(), DEMAIS, "Total"]:
        linhas = {r: (s.sum() if ramo == "Total" else s.loc[ramo] if ramo in s.index else pd.Series(np.nan, campos))
                  for r, s in somas.items()}
        q = pd.DataFrame(linhas).T
        saida[ramo] = pd.DataFrame({
            "pe": q.pe, "pg": q.premio_ganho, "sinistralidade": _divide(q.sinistro, q.premio_ganho),
            "comissionamento": _divide(q.comissao, q.premio_ganho), "resseguro": _divide(q.resseguro, q.premio_ganho),
            "margem": _divide(q.premio_ganho - q.sinistro - q.comissao + q.resseguro, q.premio_ganho)})
    return saida


def previdencia(dados: dict, periodos: list[Periodo]) -> pd.DataFrame:
    """Contribuições por produto (VGBL, PGBL, PrevTrad) e período, em R$."""
    return pd.DataFrame({p.rotulo: _somar(dados["previdencia_cia"], p, "produto", "contribuicao")
                         for p in periodos}).reindex(["VGBL", "PGBL", "PrevTrad"])


def receitas_totais(dados: dict, periodos: list[Periodo]) -> pd.DataFrame:
    """Seguros, previdência e capitalização por período, em R$."""
    return pd.DataFrame({p.rotulo: pd.Series({
        "Seguros": _somar(dados["seguros"], p, None, "pe"),
        "Previdência": _somar(dados["previdencia_cia"], p, None, "contribuicao"),
        "Capitalização": _somar(dados["capitalizacao_cia"], p, None, "receita"),
    }) for p in periodos})


def crescimento(funcao, dados: dict, periodos: list[Periodo]) -> pd.Series:
    """Variação do total contra o mesmo período do ano anterior. O acumulado do ano também compara iguais."""
    atual = funcao(dados, periodos).sum()
    antes = funcao(dados, [p.ano_antes for p in periodos]).sum()
    return pd.Series(variacao(atual.to_numpy(), pd.Series(antes.to_numpy())).to_numpy(), index=atual.index)


# =============================================================================
# BALANÇO E DRE
# =============================================================================


def indicadores_dre(q: pd.DataFrame) -> pd.DataFrame:
    """Margens e índices de uma tabela com os fluxos nas colunas. Funciona para uma companhia ou para a soma."""
    pg = q.premios_ganhos
    despesas = q.sinistros + q.resseguro + q.aquisicao + q.administrativas + q.tributos + q.outras_operacionais
    return pd.DataFrame({
        "resultado_seguros": pg + despesas,
        "margem_seguros": _divide(pg + q.sinistros + q.resseguro + q.aquisicao, pg),
        "sinistralidade": _divide(-q.sinistros, pg), "resseguro_pg": _divide(-q.resseguro, pg),
        "comissionamento": _divide(-q.aquisicao, pg), "margem_operacional": _divide(pg + despesas, pg),
        "combinado": _divide(-despesas, pg),
        "combinado_ampliado": _divide(-despesas, (pg + q.financeiro).where(pg > 0)),
    })


def roe(lucro, pl_inicial, pl_final, meses: int):
    """Lucro anualizado sobre a média do PL no início e no fim do período. Exige PL médio positivo."""
    return _divide(lucro * 12 / meses, (pl_inicial + pl_final) / 2)


def balanco_mercado(dados: dict, periodos: list[Periodo]) -> pd.DataFrame:
    """Seguradoras (código 0): saldos no fim e fluxos acumulados de cada período, com os índices e o ROE."""
    contas = dados["balanco_cia"]
    base = contas[contas.coenti.str.startswith("0")].set_index("damesano")
    campos = ["ativo_total", "pl", *FLUXOS]
    linhas = {}
    for p in periodos:
        if p.ini % 100 != 1:
            raise ValueError("A DRE da Susep é acumulada desde janeiro")
        soma = base.loc[[p.fim], campos].sum(min_count=1) if p.fim in base.index else pd.Series(np.nan, campos)
        dez = p.ini // 100 * 100 - 100 + 12
        soma["pl_inicial"] = base.loc[[dez], "pl"].sum(min_count=1) if dez in base.index else np.nan
        soma["roe"] = roe(soma.lucro_liquido, soma.pl_inicial, soma.pl, p.meses)
        linhas[p.rotulo] = soma
    q = pd.DataFrame(linhas).T
    q["fin_patrimonial"] = q.financeiro + q.patrimonial
    q["alavancagem"] = _divide(q.ativo_total, q.pl)
    q = q.join(indicadores_dre(q))
    # Diferença entre o resultado operacional publicado e as três parcelas do gráfico (basicamente capitalização).
    q["outros_operacionais"] = q.operacional - q.resultado_seguros - q.previdencia - q.fin_patrimonial
    return q


def pla_cmr(dados: dict, desde: int = 201612, mensal: bool = False) -> pd.Series:
    """PLA ÷ CMR do mercado supervisionado no fim de cada trimestre e no último mês (ou em todos os meses)."""
    q = dados["balanco_cia"]
    q = q[(q.damesano >= desde) & q.coenti.str[0].isin(list("0123")) & (q.cmr > 0) & q.pla.notna()]
    soma = q.groupby("damesano")[["pla", "cmr"]].sum()
    razao = soma.pla / soma.cmr
    return razao if mensal else razao[(razao.index % 100 % 3 == 0) | (razao.index == razao.index.max())]


# =============================================================================
# PARTICIPAÇÃO POR GRUPO ECONÔMICO
# =============================================================================


def _grupos(dados: dict) -> pd.Series:
    return dados["companhias"].set_index("coenti")["grupo"]


def _com_grupo(dados: dict, quadro: pd.DataFrame) -> pd.DataFrame:
    return quadro.assign(grupo=quadro.coenti.map(_grupos(dados)).fillna(quadro.coenti))


BALDES = {"Automóvel": "Auto", "Pessoas Coletivo": "Pessoas Coletivo", "Patrimonial": "Patrimonial",
          "Pessoas Individual": "Pessoas Individual"}


def _pe_grupo(dados: dict, p: Periodo) -> pd.DataFrame:
    base = _com_grupo(dados, dados["seguros"][dados["seguros"].damesano.between(p.ini, p.fim)])
    q = base.assign(balde=base.ramo.map(BALDES).fillna("Outros")).pivot_table(
        index="grupo", columns="balde", values="pe", aggfunc="sum", fill_value=0.0)
    return q.reindex(columns=[*BALDES.values(), "Outros"], fill_value=0.0)


def participacao(dados: dict, p: Periodo, n: int = 25) -> pd.DataFrame:
    """Ranking por PE: prêmio, participação total, variação contra o mesmo período do ano anterior e por ramo."""
    atual, antes = _pe_grupo(dados, p), _pe_grupo(dados, p.ano_antes)
    ordem = atual.sum(axis=1).sort_values(ascending=False).index
    topo = ordem[:n]

    def fechar(q):
        corpo = q.reindex(topo).fillna(0.0)
        corpo.loc["Demais"] = q.drop(index=[g for g in topo if g in q.index]).sum()
        corpo.loc["Total"] = q.sum()
        return corpo

    a, b = fechar(atual), fechar(antes)
    saida = pd.DataFrame({"pe": a.sum(axis=1), "variacao": variacao(a.sum(axis=1), b.sum(axis=1))})
    saida["share"] = saida.pe / saida.pe["Total"]
    saida["delta_share"] = saida.share - b.sum(axis=1) / b.sum(axis=1)["Total"]
    for coluna in a:
        saida[f"share_{coluna}"] = _divide(a[coluna], a.loc["Total", coluna])
        saida[f"mix_{coluna}"] = _divide(a[coluna], saida.pe)
    saida["mix_Pessoas"] = saida["mix_Pessoas Coletivo"] + saida["mix_Pessoas Individual"]
    saida["mix_Danos"] = 1 - saida.mix_Pessoas
    return saida


def concentracao(dados: dict, periodos: list[Periodo]) -> dict[str, pd.DataFrame]:
    """Por ramo e no total: share dos 5 e dos 10 maiores grupos em PE e HHI (0 a 10.000) em cada período."""
    base = _com_grupo(dados, dados["seguros"])
    saida = {}
    for ramo in ["Total", *RAMOS.values()]:
        q = base if ramo == "Total" else base[base.ramo == ramo]
        linhas = {}
        for p in periodos:
            pe = _somar(q, p, "grupo", "pe").sort_values(ascending=False)
            share = pe / pe.sum() if pe.sum() > 0 else pe * np.nan
            linhas[p.rotulo] = {"top5": share.head(5).sum(min_count=1), "top10": share.head(10).sum(min_count=1),
                                "hhi": (share ** 2).sum(min_count=1) * 1e4, "grupos": int((pe > 0).sum())}
        saida[ramo] = pd.DataFrame(linhas).T
    return saida


# Régua dos modelos de negócio: o bloco de ramos que passa deste corte dá nome ao modelo.
CORTE_MODELO = .5
MODELOS = ("Automóvel", "Pessoas", "Danos exceto auto", "Diversificado")


def modelos_negocio(dados: dict, p: Periodo, corte: float = CORTE_MODELO) -> pd.DataFrame:
    """Por grupo econômico: modelo pela composição do PE no período, PE, variação em um ano e índices sobre o PG."""
    pe = _pe_grupo(dados, p)
    total = pe.sum(axis=1)
    pe, total = pe[total > 0], total[total > 0]
    blocos = pd.DataFrame({"Automóvel": pe["Auto"], "Pessoas": pe["Pessoas Coletivo"] + pe["Pessoas Individual"],
                           "Danos exceto auto": pe["Patrimonial"] + pe["Outros"]}).div(total, axis=0)
    campos = ["pe", "premio_capitalizado", "premio_ganho", "sinistro", "comissao", "resseguro"]
    q = _somar(_com_grupo(dados, dados["seguros"]), p, "grupo", campos).reindex(total.index)
    q["pe_antes"] = _pe_grupo(dados, p.ano_antes).sum(axis=1).reindex(total.index).fillna(0.0)
    q["modelo"] = blocos.idxmax(axis=1).where(blocos.max(axis=1) > corte, "Diversificado")
    q["peso"] = blocos.max(axis=1)
    return q.sort_values("pe", ascending=False)


def indices_modelo(q: pd.DataFrame) -> pd.DataFrame:
    """Índices de cada linha sobre o PG, com a mesma conta dos ramos."""
    pg = q.premio_ganho
    return pd.DataFrame({
        "pe": q.pe, "variacao": variacao(q.pe, q.pe_antes), "capitalizado": _divide(q.premio_capitalizado, q.pe),
        "comissao_pe": _divide(q.comissao, q.pe), "sinistralidade": _divide(q.sinistro, pg),
        "comissionamento": _divide(q.comissao, pg), "resseguro": _divide(q.resseguro, pg),
        "margem": _divide(pg - q.sinistro - q.comissao + q.resseguro, pg)})


def participacao_ramo(dados: dict, ramo: str, p: Periodo) -> pd.DataFrame:
    """Participação de cada grupo num ramo e a mudança em um ano."""
    def soma(x):
        base = dados["seguros"][(dados["seguros"].ramo == ramo) & dados["seguros"].damesano.between(x.ini, x.fim)]
        return _com_grupo(dados, base).groupby("grupo").pe.sum()

    a, b = soma(p), soma(p.ano_antes)
    share, antes = a / a.sum(), b / b.sum()
    return pd.DataFrame({"pe": a, "share": share, "delta": share - antes.reindex(share.index).fillna(0.0)}
                        ).sort_values("pe", ascending=False)


def participacao_previdencia(dados: dict, p: Periodo, n: int = 10) -> pd.DataFrame:
    """Contribuições de VGBL e PGBL e provisões (VGBL + previdência complementar) por grupo econômico."""
    q = dados["previdencia_cia"]
    q = q[q.damesano.between(p.ini, p.fim) & q.produto.isin(["VGBL", "PGBL"])]
    contrib = _com_grupo(dados, q).pivot_table(index="grupo", columns="produto", values="contribuicao",
                                                aggfunc="sum", fill_value=0.0)
    saldo = dados["balanco_cia"][dados["balanco_cia"].damesano == p.fim]
    saldo = _com_grupo(dados, saldo[saldo.coenti.str[0].isin(["0", "1"])])
    provisoes = (saldo.prov_vgbl.fillna(0) + saldo.prov_previdencia.fillna(0)).groupby(saldo.grupo).sum()
    q = contrib.join(provisoes.rename("provisoes"), how="outer").fillna(0.0)
    q["contribuicao"] = q.VGBL + q.PGBL
    topo = q.sort_values("contribuicao", ascending=False).index[:n]
    corpo = q.loc[topo]
    corpo = pd.concat([corpo, q.drop(index=topo).sum().rename("Demais").to_frame().T,
                       q.sum().rename("Total").to_frame().T])
    for coluna in ("contribuicao", "VGBL", "PGBL", "provisoes"):
        corpo[f"share_{coluna}"] = corpo[coluna] / corpo.loc["Total", coluna]
    return corpo


def composicao_grupo(dados: dict, grupo: str) -> list[str]:
    """Companhias com movimento nos últimos 12 meses que formam o grupo econômico."""
    recentes = set(dados["balanco_cia"].query("damesano > @dados['fim'] - 100").coenti)
    q = dados["companhias"]
    return sorted(nome_companhia(n) for n in q[(q.grupo == grupo) & q.coenti.isin(recentes)].noenti)


# =============================================================================
# COMPANHIA
# =============================================================================


def companhias_ativas(dados: dict) -> pd.DataFrame:
    """Companhias com balanço nos últimos seis meses, das maiores para as menores em ativo."""
    q = dados["balanco_cia"].dropna(subset=["ativo_total"])
    q = q[q.damesano > soma_meses(dados["fim"], -6)].sort_values("damesano").drop_duplicates("coenti", keep="last")
    q = q[["coenti", "damesano", "ativo_total", "premios_ganhos"]].merge(dados["companhias"][["coenti", "noenti", "grupo"]], on="coenti")
    return q.sort_values("ativo_total", ascending=False).reset_index(drop=True)


BALANCO_LINHAS = (  # (rótulo, conta ou soma, estilo)
    ("Caixa & Aplicações", ("disponivel", "aplicacoes"), "negrito"),
    ("Disponível", ("disponivel",), "sub"), ("Aplicações", ("aplicacoes",), "sub"),
    ("Prêmios a Receber", ("creditos_operacoes",), "negrito"),
    ("Ativos de Resseguro", ("ativos_resseguro",), "negrito"),
    ("Títulos e Créditos a Receber", ("titulos_creditos",), "negrito"),
    ("Custos de Aquisição Diferidos", ("custos_aquisicao_diferidos",), "negrito"),
    ("Despesas Antecipadas", ("despesas_antecipadas",), "negrito"),
    ("Outros Valores e Bens", ("outros_valores_bens",), "negrito"),
    ("Emp. e Depósitos Compulsórios", ("emprestimos_compulsorios",), "negrito"),
    ("Permanente", ("investimentos", "imobilizado", "intangivel"), "negrito"),
    ("Investimento", ("investimentos",), "sub"), ("Imobilizado", ("imobilizado",), "sub"),
    ("Intangível", ("intangivel",), "sub"),
    ("Total do Ativo", ("ativo_total",), "faixa"),
    ("Contas a Pagar", ("contas_pagar",), "negrito"),
    ("Provisões Técnicas", ("prov_seguros", "prov_previdencia", "prov_capitalizacao", "prov_resseguro", "prov_sspe"), "negrito"),
    ("Débitos Operacionais", ("debitos_operacionais",), "negrito"),
    ("Depósitos de Terceiros", ("depositos_terceiros",), "negrito"),
    ("Outros Débitos", ("outros_debitos",), "negrito"),
    ("Patrimônio Líquido", ("pl",), "faixa"),
)
DRE_LINHAS = (
    ("Prêmios Emitidos de Seguros", ("premios_emitidos",), ""),
    ("Contribuições para Cobertura de Riscos", ("contribuicoes_risco",), ""),
    ("Variação de Provisões Técnicas", ("variacao_provisoes",), ""),
    ("Prêmios Ganhos", ("premios_ganhos",), "negrito"),
    ("Sinistros Ocorridos", ("sinistros",), "negrito"),
    ("Resultado Líquido de Seguridade", ("premios_ganhos", "sinistros"), "faixa"),
    ("Resultado de Resseguro", ("resseguro",), ""),
    ("Resultado de Seguros Líquido de Resseguro", ("premios_ganhos", "sinistros", "resseguro"), "faixa"),
    ("Desp. Operacionais", ("aquisicao", "administrativas", "tributos", "outras_operacionais"), "negrito"),
    ("Custos de Aquisição", ("aquisicao",), ""), ("Despesas Administrativas", ("administrativas",), ""),
    ("Despesas com Tributos", ("tributos",), ""),
    ("Outras Receitas e Despesas Operacionais", ("outras_operacionais",), ""),
    ("Resultado Operacional de Seguros", ("premios_ganhos", "sinistros", "resseguro", "aquisicao", "administrativas",
                                          "tributos", "outras_operacionais"), "faixa"),
    ("Resultado Financeiro", ("financeiro",), ""), ("Resultado Patrimonial", ("patrimonial",), ""),
    ("Resultado de Seguros", ("premios_ganhos", "sinistros", "resseguro", "aquisicao", "administrativas", "tributos",
                              "outras_operacionais", "financeiro", "patrimonial"), "faixa"),
    ("Resultado de Previdência", ("previdencia",), "negrito"),
    ("Resultado de Capitalização", ("capitalizacao",), "negrito"),
    ("Ganhos ou Perdas com Ativos não Correntes", ("ativos_nao_correntes",), ""),
    ("Resultado Antes de IR / CS / Participações", ("antes_impostos",), "faixa"),
    ("Imposto de Renda", ("imposto_renda",), ""), ("Contribuição Social", ("contribuicao_social",), ""),
    ("Participações Sobre o Lucro", ("participacoes",), ""),
    ("Resultado Líquido", ("lucro_liquido",), "faixa"),
)


@dataclass
class Ficha:
    codigo: str
    nome: str
    grupo: str
    periodos: list[Periodo]
    balanco: pd.DataFrame  # linhas do balanço × período, R$
    dre: pd.DataFrame
    indicadores: pd.DataFrame  # indicador × período

    @property
    def rotulos(self) -> list[str]:
        return [mes_extenso(p.fim) for p in self.periodos]


def mes_extenso(aaaamm: int) -> str:
    """'Dez-2024', como na ficha do setorial."""
    return f"{MESES[aaaamm % 100 - 1].capitalize()}-{aaaamm // 100}"


def ficha(dados: dict, coenti: str, anos: int = 4) -> Ficha:
    """Balanço, DRE e indicadores de uma companhia nos últimos anos fechados e no acumulado do ano."""
    q = dados["balanco_cia"]
    q = q[(q.coenti == coenti) & q.ativo_total.notna()].set_index("damesano")
    if q.empty:
        raise KeyError(coenti)
    fim = int(q.index.max())
    periodos = [p for p in periodos_anuais(fim, ultimo_ano(fim) - anos + 1) if p.fim in q.index]
    base = q.loc[[p.fim for p in periodos]].drop(columns="coenti")
    base.index = [p.rotulo for p in periodos]

    def linhas(definicao):
        return pd.DataFrame({rotulo: base[list(contas)].sum(axis=1, min_count=1) for rotulo, contas, _ in definicao}).T

    ind = indicadores_dre(base)
    inicial = pd.Series([q.pl.get(p.ini // 100 * 100 - 100 + 12, np.nan) for p in periodos], index=base.index)
    meses = pd.Series([p.meses for p in periodos], index=base.index)
    ind["roe"] = _divide(base.lucro_liquido * 12 / meses, (inicial + base.pl) / 2)
    provisoes = base[list(BALANCO_LINHAS[16][1])].sum(axis=1, min_count=1)
    ind["liquidez"] = _divide(base.disponivel + base.aplicacoes, provisoes - base.ativos_resseguro)
    ind["pla"], ind["cmr"] = base.pla, base.cmr
    ind["pla_cmr"], ind["suficiencia"] = _divide(base.pla, base.cmr), base.pla - base.cmr
    ind["pl"], ind["premios_ganhos"], ind["lucro_liquido"], ind["ativo_total"] = (
        base.pl, base.premios_ganhos, base.lucro_liquido, base.ativo_total)
    cadastro = dados["companhias"].set_index("coenti").loc[coenti]
    return Ficha(coenti, limpar_razao(cadastro.noenti), nome_grupo(cadastro.grupo), periodos,
                 linhas(BALANCO_LINHAS), linhas(DRE_LINHAS), ind.T)


# =============================================================================
# RESSEGURADORAS
# =============================================================================


def fim_resseguradoras(dados: dict) -> int:
    """Último mês em que pelo menos 90% das resseguradoras locais entregaram o balanço."""
    q = dados["balanco_cia"]
    q = q[q.coenti.str.startswith("3") & q.ativo_total.notna() & (q.damesano > soma_meses(dados["fim"], -12))]
    por_mes = q.groupby("damesano").size()
    return int(por_mes[por_mes >= .9 * por_mes.max()].index.max())


def resseguradoras_locais(dados: dict, p: Periodo) -> pd.DataFrame:
    """Resseguradoras locais: prêmio, índices, lucro, PL, ROE e PLA/CMR no período, por companhia e no total."""
    q = dados["balanco_cia"]
    q = q[q.coenti.str.startswith("3") & q.ativo_total.notna()]
    base = q[q.damesano == p.fim].set_index("coenti")
    antes = q[q.damesano == p.fim - 100].set_index("coenti").reindex(base.index)
    inicial = q[q.damesano == p.ini // 100 * 100 - 100 + 12].set_index("coenti").pl.reindex(base.index)
    campos = [*FLUXOS, "pl", "ativo_total", "pla", "cmr"]
    base = base[campos].assign(pl_inicial=inicial, premios_antes=antes.premios_emitidos)
    base = base[base.premios_emitidos.abs() > 0].sort_values("premios_emitidos", ascending=False)
    base.loc["Total"] = base.sum(min_count=1)
    saida = pd.DataFrame({
        "premios_emitidos": base.premios_emitidos, "share": base.premios_emitidos / base.premios_emitidos["Total"],
        "variacao": variacao(base.premios_emitidos, base.premios_antes), "premios_ganhos": base.premios_ganhos})
    ind = indicadores_dre(base)
    saida = saida.join(ind[["sinistralidade", "combinado"]])
    saida["lucro_liquido"], saida["pl"] = base.lucro_liquido, base.pl
    saida["roe"] = roe(base.lucro_liquido, base.pl_inicial, base.pl, p.meses)
    saida["pla_cmr"] = _divide(base.pla, base.cmr)
    return saida


TIPOS_RESSEGURADORA = {"3": "Local", "4": "Admitida", "5": "Eventual"}
# A retrocessão também pode ir para uma seguradora. O código 99999 da Susep não identifica quem recebeu.
TIPOS_RETROCESSAO = {**TIPOS_RESSEGURADORA, "0": "Seguradora"}


def cessoes(dados: dict, periodos: list[Periodo], n: int = 15, tipo: str = "Resseguro") -> pd.DataFrame:
    """Prêmio cedido a cada companhia: resseguro (das seguradoras) ou retrocessão (das resseguradoras)."""
    tipos = TIPOS_RESSEGURADORA if tipo == "Resseguro" else TIPOS_RETROCESSAO
    q = dados["cessoes_cia"]
    q = q[(q.tipo == tipo) & q.coenti.str[0].isin(list(tipos))]
    tabela = pd.DataFrame({p.rotulo: _somar(q, p, "coenti", "cessao") for p in periodos}).fillna(0.0)
    tabela = tabela.sort_values(periodos[-1].rotulo, ascending=False)
    topo, resto = tabela.iloc[:n], tabela.iloc[n:]
    saida = pd.concat([topo, resto.sum().rename("Demais").to_frame().T, tabela.sum().rename("Total").to_frame().T])
    saida.insert(0, "tipo", [tipos.get(str(i)[0], "") if i not in ("Demais", "Total") else "" for i in saida.index])
    return saida


def retrocessao(dados: dict, periodos: list[Periodo]) -> pd.DataFrame:
    """Do prêmio das resseguradoras locais à parte repassada: retrocessão total, por destino e recuperação de sinistros."""
    q = dados["cessoes_cia"]
    q = q[(q.tipo == "Retrocessao") & q.coenti.str[0].isin(list(TIPOS_RETROCESSAO))]
    contas = dados["balanco_cia"]
    locais = contas[contas.coenti.str.startswith("3")].groupby("damesano").premios_emitidos.sum(min_count=1)
    linhas = {}
    for p in periodos:
        x = q[q.damesano.between(p.ini, p.fim)]
        destino = x.groupby(x.coenti.str[0].map(TIPOS_RETROCESSAO)).cessao.sum().reindex(list(TIPOS_RETROCESSAO.values()))
        linhas[p.rotulo] = {"premios": locais.get(p.fim, np.nan), "retrocessao": x.cessao.sum(min_count=1),
                            "recuperacao": x.recuperacao.sum(min_count=1), **destino.to_dict()}
    s = pd.DataFrame(linhas).T
    s["indice"] = _divide(s.retrocessao, s.premios)
    s["exterior"] = _divide(s[["Admitida", "Eventual"]].sum(axis=1, min_count=1), s.retrocessao)
    s["recuperado"] = _divide(s.recuperacao, s.retrocessao)
    return s


# =============================================================================
# NOMES
# =============================================================================

_GRAFIAS = {"BBMAPFRE": "BB Mapfre", "AXA": "AXA", "MAG": "MAG", "ITAÚ": "Itaú", "ITAU": "Itaú"}


def limpar_razao(nome: str) -> str:
    return re.sub(r"\s*\(.*?\)", "", str(nome)).strip()


@lru_cache(maxsize=None)
def nome_companhia(nome: str) -> str:
    """'BRASILPREV SEGUROS E PREVIDÊNCIA S/A(dados a partir de Junho/2002)' → 'Brasilprev Seguros e Previdência'."""
    texto = limpar_razao(nome)
    texto = re.sub(r"[\s,-]*\b(S\.?\s?/?A\.?|SA)\s*$", "", texto, flags=re.IGNORECASE).strip()
    palavras = []
    for palavra in texto.split():
        if palavra.upper() in {"DE", "DO", "DA", "E", "DOS", "DAS"} and palavras:
            palavras.append(palavra.lower())
        elif palavra.isupper() and len(palavra) <= 3 and palavra not in {"VIDA", "CIA", "SUL"}:
            palavras.append(palavra)  # siglas como BTG, XP, BB
        else:
            palavras.append(palavra.capitalize())
    return " ".join(palavras)


@lru_cache(maxsize=None)
def nome_grupo(nome: str) -> str:
    """Nome curto para tabelas: 'ALLIANZ SEGUROS S.A.' → 'Allianz'; 'PORTO SEGURO' e 'TALANX AG' → 'Porto Seguro', 'Talanx'."""
    texto = re.sub(r"\b(S\.?\s?/?\s?A\.?|AG)\s*$", "", limpar_razao(nome), flags=re.IGNORECASE).strip()
    curto = re.sub(r"[\s,-]+((companhia|cia\.?)\s+de\s+)?(seguros|seguradora|(companhia de )?resseguros|resseguradora|"
                   r"vida e previd[êe]ncia)\b.*$", "", texto, flags=re.IGNORECASE).strip() or texto
    return _GRAFIAS.get(curto.upper(), nome_companhia(curto))
