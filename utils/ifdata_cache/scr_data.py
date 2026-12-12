"""Cache do SCR.data (Sistema de Informações de Créditos) do BCB.

O SCR.data não possui API: o BCB publica ZIPs anuais contendo um CSV por
data-base em ``https://www.bcb.gov.br/pda/desig/scrdata_{ANO}.zip``. Este módulo
faz a ingestão offline desses arquivos, agrega no grão de interesse da aba de
inadimplência e materializa artefatos parquet publicáveis no release do GitHub.

Grão do fato anual (``staging/annual/{ano}.parquet``)::

    data_base x uf x segmento x cliente x porte x modalidade x submodalidade

Descartados na agregação, por decisão de escopo: ``cnae_ocupacao`` (CNAE PJ /
natureza da ocupação PF), ``origem`` e ``indexador``. ``origem`` é lida antes
do descarte para classificar cada linha nas modalidades agregadas do painel
SCR.data. Também são descartados os seis baldes ``a_vencer_*`` e as duas
colunas derivadas (``carteira_a_vencer`` e ``carteira_vencida``), reconstruíveis
a partir de ``carteira_ativa`` e dos dois baldes de vencidos.

O artefato principal (``dados.parquet``) é um resumo por região, sem UF e sem
segmento, que cobre a série completa desde jul/2012 num arquivo leve. O grão
completo fica nos slices anuais, carregados sob demanda pela UI.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import pandas as pd
import requests

from .base import BaseCache, CacheConfig, CacheResult
from .update_state import locked_cache_update, mutation_lock
from .release_config import build_release_base_url, get_release_config

logger = logging.getLogger("ifdata_cache")


# =============================================================================
# FONTE
# =============================================================================

SCR_ZIP_URL_TEMPLATE = "https://www.bcb.gov.br/pda/desig/scrdata_{ano}.zip"
SCR_METODOLOGIA_URL = (
    "https://www.bcb.gov.br/content/estabilidadefinanceira/"
    "scr/scr.data/scr_data_metodologia.pdf"
)
SCR_PAGINA_URL = "https://www.bcb.gov.br/estabilidadefinanceira/scrdata"
SCR_DOC3040_URL = "https://www.bcb.gov.br/estabilidadefinanceira/scrdoc3040"
SCR_EQUIVALENCIA_MODALIDADES_URL = (
    "https://www.bcb.gov.br/content/estabilidadefinanceira/"
    "Leiaute_de_documentos/scrdoc3040/Equivalencia_Modalidades.xlsx"
)

# Os assets do SCR.data têm ciclo próprio. A v1.2 acrescenta a modalidade
# agregada oficial e evita misturar slices antigos com o schema novo.
# O release global do app pode avançar sem republicar os 22 arquivos anuais.
SCR_RELEASE_TAG = "v1.2-scr-cache"

# A série do SCR.data v2 começa em jul/2012.
PRIMEIRO_ANO = 2012
PRIMEIRA_DATA_BASE = "2012-07"

# O WAF do BCB rejeita o User-Agent padrão do requests em alguns caminhos.
REQUEST_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; TomaConta/1.0)"}
REQUEST_TIMEOUT = 180
DOWNLOAD_CHUNK = 1 << 20


# =============================================================================
# SCHEMA
# =============================================================================

# Colunas lidas do CSV bruto. `origem` é necessária para reproduzir o de-para
# oficial das modalidades PJ; ela sai do grão depois da classificação.
CSV_USECOLS = [
    "data_base",
    "uf",
    "segmento",
    "cliente",
    "porte",
    "modalidade",
    "submodalidade",
    "origem",
    "numero_de_operacoes",
    "vencido_de_15_ate_90_dias",
    "vencido_acima_de_90_dias",
    "carteira_ativa",
    "carteira_inadimplencia",
    "ativo_problematico",
]

# `modalidade` fica no grão, e não numa dimensão de lookup, porque a
# submodalidade NÃO é filha estrita da modalidade: em jun/2026, cinco
# submodalidades aparecem sob mais de uma modalidade (`Financiamento de projeto`
# sob seis delas; `Microcrédito` dividido entre Empréstimos e Financiamentos).
# Um rollup por lookup atribuiria errado ~R$ 430 bi de carteira.
FACT_DIM_COLUMNS = [
    "data_base",
    "uf",
    "segmento",
    "cliente",
    "porte",
    "modalidade",
    "submodalidade",
    "modalidade_bcb",
]

RESUMO_DIM_COLUMNS = [
    "data_base",
    "regiao",
    "cliente",
    "porte",
    "modalidade",
    "submodalidade",
    "modalidade_bcb",
]

# Somatórias monetárias, gravadas em R$ mil (float32).
# `carteira_suprimida` é a fatia de `carteira_ativa` que vinha em linhas com
# contagem de operações sigilosa. Sem ela não dá para dizer honestamente quanto
# da carteira do recorte tem contagem subestimada: depois da agregação uma linha
# do fato reúne várias linhas-fonte, e a maioria delas acaba tocando alguma
# supressão.
METRIC_MONETARIAS = [
    "carteira_ativa",
    "vencido_de_15_ate_90_dias",
    "vencido_acima_de_90_dias",
    "carteira_inadimplencia",
    "ativo_problematico",
    "carteira_suprimida",
]

# Contagens inteiras.
METRIC_CONTAGENS = ["numero_de_operacoes", "ops_suprimidas"]

METRIC_COLUMNS = METRIC_CONTAGENS + METRIC_MONETARIAS

FACT_COLUMNS = FACT_DIM_COLUMNS + METRIC_COLUMNS
RESUMO_COLUMNS = RESUMO_DIM_COLUMNS + METRIC_COLUMNS

FACT_REQUIRED_COLUMNS = list(FACT_COLUMNS)
RESUMO_REQUIRED_COLUMNS = list(RESUMO_COLUMNS)

# Fator aplicado às colunas monetárias: o CSV vem em R$, gravamos em R$ mil.
ESCALA_MONETARIA = 1000.0


# =============================================================================
# DIMENSÕES ESTÁVEIS
# =============================================================================

REGIAO_POR_UF: Dict[str, str] = {
    "AC": "Norte", "AP": "Norte", "AM": "Norte", "PA": "Norte",
    "RO": "Norte", "RR": "Norte", "TO": "Norte",
    "AL": "Nordeste", "BA": "Nordeste", "CE": "Nordeste", "MA": "Nordeste",
    "PB": "Nordeste", "PE": "Nordeste", "PI": "Nordeste", "RN": "Nordeste",
    "SE": "Nordeste",
    "DF": "Centro-Oeste", "GO": "Centro-Oeste", "MT": "Centro-Oeste",
    "MS": "Centro-Oeste",
    "ES": "Sudeste", "MG": "Sudeste", "RJ": "Sudeste", "SP": "Sudeste",
    "PR": "Sul", "RS": "Sul", "SC": "Sul",
}

ORDEM_REGIOES = ["Norte", "Nordeste", "Centro-Oeste", "Sudeste", "Sul"]

UF_NOME: Dict[str, str] = {
    "AC": "Acre", "AL": "Alagoas", "AM": "Amazonas", "AP": "Amapá",
    "BA": "Bahia", "CE": "Ceará", "DF": "Distrito Federal",
    "ES": "Espírito Santo", "GO": "Goiás", "MA": "Maranhão",
    "MG": "Minas Gerais", "MS": "Mato Grosso do Sul", "MT": "Mato Grosso",
    "PA": "Pará", "PB": "Paraíba", "PE": "Pernambuco", "PI": "Piauí",
    "PR": "Paraná", "RJ": "Rio de Janeiro", "RN": "Rio Grande do Norte",
    "RO": "Rondônia", "RR": "Roraima", "RS": "Rio Grande do Sul",
    "SC": "Santa Catarina", "SE": "Sergipe", "SP": "São Paulo",
    "TO": "Tocantins",
}

UF_IBGE: Dict[str, int] = {
    "RO": 11, "AC": 12, "AM": 13, "RR": 14, "PA": 15, "AP": 16, "TO": 17,
    "MA": 21, "PI": 22, "CE": 23, "RN": 24, "PB": 25, "PE": 26, "AL": 27,
    "SE": 28, "BA": 29, "MG": 31, "ES": 32, "RJ": 33, "SP": 35,
    "PR": 41, "SC": 42, "RS": 43,
    "MS": 50, "MT": 51, "GO": 52, "DF": 53,
}

# Faixas de renda PF, na ordem natural da renda (não do valor da métrica).
PORTE_PF_ORDEM = [
    "Sem rendimento",
    "Até 1 salário mínimo",
    "Mais de 1 a 2 salários mínimos",
    "Mais de 2 a 3 salários mínimos",
    "Mais de 3 a 5 salários mínimos",
    "Mais de 5 a 10 salários mínimos",
    "Mais de 10 a 20 salários mínimos",
    "Acima de 20 salários mínimos",
]

# Portes PJ, na ordem natural do faturamento.
PORTE_PJ_ORDEM = ["Micro", "Pequeno", "Médio", "Grande"]

PORTE_INDISPONIVEL = "Indisponível"

# Limites em salários mínimos de cada faixa PF, para converter em R$ usando o
# salário mínimo vigente na data-base (SGS 1619).
PORTE_PF_LIMITES: Dict[str, Tuple[Optional[float], Optional[float]]] = {
    "Sem rendimento": (0.0, 0.0),
    "Até 1 salário mínimo": (0.0, 1.0),
    "Mais de 1 a 2 salários mínimos": (1.0, 2.0),
    "Mais de 2 a 3 salários mínimos": (2.0, 3.0),
    "Mais de 3 a 5 salários mínimos": (3.0, 5.0),
    "Mais de 5 a 10 salários mínimos": (5.0, 10.0),
    "Mais de 10 a 20 salários mínimos": (10.0, 20.0),
    "Acima de 20 salários mínimos": (20.0, None),
}

PORTE_PF_ROTULO_CURTO: Dict[str, str] = {
    "Sem rendimento": "sem renda",
    "Até 1 salário mínimo": "até 1 SM",
    "Mais de 1 a 2 salários mínimos": "1–2 SM",
    "Mais de 2 a 3 salários mínimos": "2–3 SM",
    "Mais de 3 a 5 salários mínimos": "3–5 SM",
    "Mais de 5 a 10 salários mínimos": "5–10 SM",
    "Mais de 10 a 20 salários mínimos": "10–20 SM",
    "Acima de 20 salários mínimos": "> 20 SM",
}

# Critérios de porte PJ conforme Anexos 24/25 do leiaute do doc 3040. Os limites
# são nominais e nunca foram corrigidos por inflação — ver nota na aba.
PORTE_PJ_CRITERIO: Dict[str, str] = {
    "Micro": "receita bruta anual ≤ R$ 360 mil (LC 123/2006, art. 3º, I)",
    "Pequeno": (
        "receita bruta anual > R$ 360 mil e ≤ R$ 4,8 mi "
        "(LC 123/2006, art. 3º, II, redação da LC 155/2016)"
    ),
    "Médio": (
        "receita bruta anual > R$ 4,8 mi e ≤ R$ 300 mi, "
        "desde que o ativo total não seja superior a R$ 240 mi"
    ),
    "Grande": (
        "receita bruta anual > R$ 300 mi OU ativo total > R$ 240 mi "
        "(Lei 11.638/2007, art. 3º, parágrafo único)"
    ),
}

PORTE_PJ_FATURAMENTO_LIMITES: Dict[str, Tuple[Optional[float], Optional[float]]] = {
    "Micro": (0.0, 360_000.0),
    "Pequeno": (360_000.0, 4_800_000.0),
    "Médio": (4_800_000.0, 300_000_000.0),
    "Grande": (300_000_000.0, None),
}

# Agrupamento de segmentos declarado na metodologia v2.
SEGMENTO_TIPOS: Dict[str, List[str]] = {
    "Arrendamento": ["Sociedade de Arrendamento Mercantil"],
    "Banco": [
        "Banco Múltiplo",
        "Caixa Econômica Federal",
        "Banco do Brasil",
        "Banco Comercial",
        "Banco Múltiplo Cooperativo",
        "Banco de Investimento",
        "Banco Comercial Estrangeiro",
        "Banco de Câmbio",
    ],
    "Cooperativa": ["Cooperativa de Crédito"],
    "Desenvolvimento/Fomento": [
        "BNDES",
        "Banco de Desenvolvimento",
        "Agência de Fomento",
    ],
    "Financeira": ["Sociedade de Crédito, Financiamento e Investimento"],
    "Fintech": [
        "Sociedade de Empréstimo entre Pessoas (SEP)",
        "Sociedade de Crédito Direto (SCD)",
    ],
    "Instituição de pagamento": ["Instituição de Pagamento"],
    "Outros": [
        "Associação de Poupança e Empréstimo",
        "Companhia Hipotecária",
        "Sociedade de Crédito ao Microempreendedor",
        "Sociedade Corretora de TVM",
        "Sociedade Distribuidora de TVM",
    ],
}

ORDEM_SEGMENTOS = [
    "Banco",
    "Cooperativa",
    "Financeira",
    "Fintech",
    "Instituição de pagamento",
    "Desenvolvimento/Fomento",
    "Arrendamento",
    "Outros",
]

# Submodalidades residuais de migração de leiaute. Não são produto comercial:
# `Cartão de crédito - não migrado` tinha 77% de inadimplência sobre R$ 69 bi em
# jun/2026. Ficam visíveis (o total continua batendo com o SCR), mas são
# excluídas por padrão dos rankings de "produto mais inadimplente".
SUBMODALIDADES_LEGADO = frozenset({"Cartão de crédito - não migrado"})

# Modalidades agregadas exibidas no filtro do painel SCR.data. Os rótulos e a
# ordem seguem a página do BCB e a planilha oficial de equivalência. Em 2022,
# "PJ - Capital de giro rotativo" foi renomeada para a opção abaixo.
MODALIDADES_BCB_PF = (
    "PF - Cartão de crédito",
    "PF - Empréstimo com consignação em folha",
    "PF - Empréstimo sem consignação em folha",
    "PF - Habitacional",
    "PF - Outros créditos",
    "PF - Rural e agroindustrial",
    "PF - Veículos",
)

MODALIDADES_BCB_PJ = (
    "PJ - Capital de giro",
    "PJ - Cheque especial e conta garantida",
    "PJ - Comércio exterior",
    "PJ - Financiamento de infraestrutura/desenvolvimento/projeto e outros créditos",
    "PJ - Habitacional",
    "PJ - Investimento",
    "PJ - Operações com recebíveis",
    "PJ - Outros créditos",
    "PJ - Rural e agroindustrial",
)

MODALIDADES_BCB = (*MODALIDADES_BCB_PF, *MODALIDADES_BCB_PJ)

ORIGEM_LIVRE = "Sem destinação específica"
ORIGEM_DIRECIONADA = "Com destinação específica"

_PF_CARTAO = frozenset({
    "Crédito rotativo vinculado a cartão de crédito",
    "Cartão de crédito - compra, fatura parcelada ou saque financiado pela instituição financeira emitente do cartão",
    "Cartão de crédito - não migrado",
    "Cartão de crédito - compra ou fatura parcelada pela instituição financeira emitente do cartão",
    "Cartão de crédito - compra à vista e parcelado lojista",
})
_PF_CREDITO_PESSOAL = {
    "Crédito pessoal - com consignação em folha de pagam.": (
        "PF - Empréstimo com consignação em folha"
    ),
    "Crédito pessoal - sem consignação em folha de pagam.": (
        "PF - Empréstimo sem consignação em folha"
    ),
}
_PF_VEICULOS = frozenset({
    "Aquisição de bens - veículos automotores",
    "Aquisição de bens - veículos automotores acima de 2 toneladas",
    "Aquisição de bens com interveniência - veículos autom.",
    "Arrendamento financeiro exceto veículos automotores e imóveis",
    "Arrendamento financeiro de veículos automotores",
    "Arrendamento financeiro de veículos automotores acima de 2 toneladas",
})
_PJ_CAPITAL_GIRO = frozenset({
    "Capital de giro com prazo de vencimento inferior a 30 d",
    "Capital de giro com prazo vencim. igual ou superior 30 d",
    "Capital de giro com prazo de vencimento até 365 dias",
    "Capital de giro com prazo de vencimento superior a 365 dias",
    "Capital de giro com teto rotativo",
})
_PJ_CHEQUE_CONTA = frozenset({
    "Cheque especial e conta garantida",
    "Cheque especial",
    "Conta Garantida",
})
_PJ_RECEBIVEIS = frozenset({"Vendor", "Compror", "Recebíveis adquiridos"})
_MODALIDADES_DIREITOS_DESCONTADOS = frozenset({
    "Títulos descontados",
    "Direitos creditórios descontados",
})
_MODALIDADES_COMERCIO_EXTERIOR = frozenset({
    "Financiamentos à exportação",
    "Financiamentos à importação",
})
_MODALIDADES_INVESTIMENTO = frozenset({
    "Financiamentos",
    "Financiamentos com interveniência",
    "Financiamentos imobiliários",
    "Financiamentos de infraestrutura e desenvolvimento",
    "Operações de arrendamento",
})
_SUBMODALIDADES_HABITACIONAIS = frozenset({
    "Financiamento habitacional - SFH",
    "Financiamento habitacional - carteira hipotecária",
    "Financiamento habitacional - exceto SFH",
})

# Quebras metodológicas que precisam de marcador nos gráficos.
QUEBRAS_DE_SERIE: List[Dict[str, str]] = [
    {
        "data_base": "2016-06",
        "titulo": "limiar de registro cai para R$ 200",
        "descricao": (
            "Até mai/2016 o SCR registrava operações acima de R$ 1.000; "
            "a partir de jun/2016, acima de R$ 200. Afeta principalmente a "
            "contagem de operações e as faixas de renda mais baixas."
        ),
        "metricas": "numero_de_operacoes",
    },
    {
        "data_base": "2025-01",
        "titulo": "novo critério de ativo problemático",
        "descricao": (
            "Até dez/2024 entravam as operações classificadas nos níveis de "
            "risco E a H. A partir de jan/2025 entram apenas as marcadas pelas "
            "instituições como ativo problemático (característica especial 19)."
        ),
        "metricas": "ativo_problematico",
    },
]


# =============================================================================
# NORMALIZAÇÃO
# =============================================================================

# Bytes CP1252 que sobraram na origem e foram gravados como controles C1.
_SUBSTITUICOES_CP1252 = {
    "\x91": "'",
    "\x92": "'",
    "\x93": '"',
    "\x94": '"',
    "\x96": "-",
    "\x97": "-",
    "\x85": "...",
}


def normalizar_rotulo(valor: Any) -> Any:
    """Limpa rótulos textuais do CSV do SCR.

    O arquivo traz resíduos de CP1252 (por exemplo ``"Financiamento
    habitacional \\x96 exceto SFH"``) e espaços à direita em algumas
    submodalidades (``"Comercialização "``). Sem essa limpeza as categorias se
    duplicam entre data-bases.
    """
    if not isinstance(valor, str):
        return valor
    texto = valor
    for origem, destino in _SUBSTITUICOES_CP1252.items():
        if origem in texto:
            texto = texto.replace(origem, destino)
    return " ".join(texto.split())


def data_base_para_periodo(valor: Any) -> Any:
    """Converte ``2026-06-30`` (último dia do mês) em ``2026-06``."""
    if not isinstance(valor, str):
        return valor
    return valor.strip()[:7]


def adicionar_modalidade_bcb(df: pd.DataFrame) -> pd.DataFrame:
    """Classifica o fato nas modalidades agregadas publicadas pelo SCR.data.

    A equivalência oficial depende de ``cliente``, ``origem``, ``modalidade`` e
    ``submodalidade``. A origem distingue, em especial, os produtos PJ livres
    dos direcionados. O resultado é calculado antes de ``origem`` sair do grão.

    Fonte: ``SCR_EQUIVALENCIA_MODALIDADES_URL``.
    """
    obrigatorias = {"cliente", "origem", "modalidade", "submodalidade"}
    faltantes = sorted(obrigatorias - set(df.columns))
    if faltantes:
        raise SCRQualityError(
            "Colunas ausentes para classificar modalidade SCR.data: "
            + ", ".join(faltantes)
        )

    out = df.copy()
    cliente = out["cliente"].astype(str)
    origem = out["origem"].astype(str)
    modalidade = out["modalidade"].astype(str)
    submodalidade = out["submodalidade"].astype(str)
    rural = modalidade.str.startswith("Financiamentos rurais")
    habitacional = submodalidade.isin(_SUBMODALIDADES_HABITACIONAIS)

    destino = pd.Series(pd.NA, index=out.index, dtype="string")

    pf = cliente.eq("PF")
    destino.loc[pf] = "PF - Outros créditos"
    destino.loc[pf & submodalidade.isin(_PF_CARTAO)] = "PF - Cartão de crédito"
    for submodalidade_pf, modalidade_pf in _PF_CREDITO_PESSOAL.items():
        destino.loc[pf & submodalidade.eq(submodalidade_pf)] = modalidade_pf
    destino.loc[pf & habitacional] = "PF - Habitacional"
    destino.loc[pf & rural] = "PF - Rural e agroindustrial"
    destino.loc[pf & submodalidade.isin(_PF_VEICULOS)] = "PF - Veículos"

    pj = cliente.eq("PJ")
    pj_livre = pj & origem.eq(ORIGEM_LIVRE)
    pj_direcionado = pj & origem.eq(ORIGEM_DIRECIONADA)

    destino.loc[pj_livre] = "PJ - Outros créditos"
    destino.loc[pj_livre & submodalidade.isin(_PJ_CAPITAL_GIRO)] = (
        "PJ - Capital de giro"
    )
    destino.loc[pj_livre & submodalidade.isin(_PJ_CHEQUE_CONTA)] = (
        "PJ - Cheque especial e conta garantida"
    )
    destino.loc[pj_livre & modalidade.isin(_MODALIDADES_COMERCIO_EXTERIOR)] = (
        "PJ - Comércio exterior"
    )
    destino.loc[
        pj_livre
        & (
            modalidade.isin(_MODALIDADES_DIREITOS_DESCONTADOS)
            | submodalidade.isin(_PJ_RECEBIVEIS)
        )
    ] = "PJ - Operações com recebíveis"
    destino.loc[
        pj_livre
        & modalidade.isin(_MODALIDADES_INVESTIMENTO)
        & ~submodalidade.isin(_PF_CARTAO)
        & ~submodalidade.isin(_PJ_RECEBIVEIS)
    ] = "PJ - Investimento"

    destino.loc[pj_direcionado] = (
        "PJ - Financiamento de infraestrutura/desenvolvimento/projeto e outros créditos"
    )
    destino.loc[pj_direcionado & habitacional] = "PJ - Habitacional"
    destino.loc[pj_direcionado & rural] = "PJ - Rural e agroindustrial"

    # Nota 1 do de-para oficial: os subdomínios 0202/0203 pertencem às
    # modalidades PF mesmo quando o CSV agregado informa cliente PJ.
    for submodalidade_pf, modalidade_pf in _PF_CREDITO_PESSOAL.items():
        destino.loc[submodalidade.eq(submodalidade_pf)] = modalidade_pf

    desconhecidas = destino.isna()
    if desconhecidas.any():
        exemplos = (
            out.loc[desconhecidas, ["cliente", "origem", "modalidade", "submodalidade"]]
            .drop_duplicates()
            .head(8)
            .to_dict("records")
        )
        raise SCRQualityError(
            "Combinações sem modalidade agregada do SCR.data: " + repr(exemplos)
        )

    fora_dominio = sorted(set(destino.astype(str)) - set(MODALIDADES_BCB))
    if fora_dominio:
        raise SCRQualityError(
            "Modalidades agregadas fora do domínio oficial: " + ", ".join(fora_dominio)
        )

    out["modalidade_bcb"] = destino
    return out


def ler_csv_scr(fonte: Any) -> pd.DataFrame:
    """Lê um CSV mensal do SCR.data já com os tipos corretos.

    O arquivo é ``;``-separado, decimal com vírgula e UTF-8 **com BOM**.
    """
    return pd.read_csv(
        fonte,
        sep=";",
        decimal=",",
        encoding="utf-8-sig",
        usecols=CSV_USECOLS,
    )


def normalizar_csv_scr(df: pd.DataFrame) -> pd.DataFrame:
    """Normaliza um CSV mensal bruto antes da agregação.

    Trata a supressão de ``numero_de_operacoes``: o BCB grava ``-1`` quando o
    número de operações do recorte é sigiloso. Em jun/2026 isso atingia 26% das
    linhas, cobrindo 6,7% da carteira. Somar ``-1`` produziria lixo, então o
    valor vira zero e a contagem de linhas suprimidas vai para
    ``ops_suprimidas``, que a UI usa para avisar que o total está subestimado.
    """
    out = df.copy()

    for coluna in (
        "uf", "segmento", "cliente", "porte", "modalidade", "submodalidade", "origem"
    ):
        if coluna in out.columns:
            out[coluna] = out[coluna].map(normalizar_rotulo)

    out["data_base"] = out["data_base"].map(data_base_para_periodo)
    out = adicionar_modalidade_bcb(out)

    for coluna in METRIC_MONETARIAS:
        if coluna in out.columns:
            valores = out[coluna]
            # Uma célula ilegível pode fazer o leitor devolver a coluna toda em texto.
            if not pd.api.types.is_numeric_dtype(valores):
                valores = valores.astype("string").str.replace(",", ".", regex=False)
            out[coluna] = pd.to_numeric(valores, errors="coerce").astype("float64")

    suprimidas = out["numero_de_operacoes"] == -1
    out["ops_suprimidas"] = suprimidas.astype("int32")
    out["carteira_suprimida"] = out["carteira_ativa"].where(suprimidas, 0.0)
    out.loc[suprimidas, "numero_de_operacoes"] = 0
    out["numero_de_operacoes"] = out["numero_de_operacoes"].astype("int64")

    return out


def _tipar_saida(df: pd.DataFrame, dimensoes: Sequence[str]) -> pd.DataFrame:
    """Aplica os tipos finais: dimensões como categoria, valores em R$ mil."""
    out = df.copy()
    for coluna in dimensoes:
        out[coluna] = out[coluna].astype("category")
    for coluna in METRIC_MONETARIAS:
        out[coluna] = (out[coluna] / ESCALA_MONETARIA).astype("float32")
    for coluna in METRIC_CONTAGENS:
        out[coluna] = out[coluna].astype("int32")
    return out


def somar_com_cobertura(df: pd.DataFrame, chaves: Sequence[str], colunas: Sequence[str]) -> pd.DataFrame:
    """O total exige todos os saldos do recorte para aquela coluna."""
    if not chaves:
        return df[list(colunas)].sum(skipna=False).to_frame().T
    grupos = df.groupby(list(chaves), observed=True)[list(colunas)]
    totais = grupos.sum()
    if any(df[coluna].hasnans for coluna in colunas):
        totais = totais.where(grupos.count().eq(grupos.size(), axis="index"))
    return totais.reset_index()


def agregar_fato(df: pd.DataFrame) -> pd.DataFrame:
    """Agrega um CSV normalizado no grão do fato anual.

    Descarta CNAE/ocupação, origem de recursos e indexador. ``origem`` já
    cumpriu sua função no de-para de ``modalidade_bcb``.
    """
    agregado = somar_com_cobertura(df, FACT_DIM_COLUMNS, METRIC_COLUMNS)
    agregado = agregado.sort_values(FACT_DIM_COLUMNS, kind="stable").reset_index(drop=True)
    return _tipar_saida(agregado, FACT_DIM_COLUMNS)


def agregar_resumo(df_fato: pd.DataFrame) -> pd.DataFrame:
    """Colapsa o fato no resumo por região (sem UF e sem segmento)."""
    out = df_fato.copy()
    for coluna in FACT_DIM_COLUMNS:
        if isinstance(out[coluna].dtype, pd.CategoricalDtype):
            out[coluna] = out[coluna].astype(str)
    out["regiao"] = out["uf"].map(REGIAO_POR_UF)

    # Reverte a escala para somar em R$ e reaplicar `_tipar_saida` uma só vez.
    for coluna in METRIC_MONETARIAS:
        out[coluna] = out[coluna].astype("float64") * ESCALA_MONETARIA

    agregado = somar_com_cobertura(out, RESUMO_DIM_COLUMNS, METRIC_COLUMNS)
    agregado = agregado.sort_values(RESUMO_DIM_COLUMNS, kind="stable").reset_index(drop=True)
    return _tipar_saida(agregado, RESUMO_DIM_COLUMNS)


def concatenar_fatos(frames: Sequence[pd.DataFrame]) -> pd.DataFrame:
    """Concatena slices anuais reconciliando as categorias de cada arquivo.

    Slices de anos diferentes têm conjuntos de categorias distintos (Fintech e
    Instituição de pagamento não existem em 2012, as submodalidades passam de 48
    para 55). Concatenar categóricos divergentes degrada para ``object``, então
    a reconciliação é explícita.
    """
    uteis = [frame for frame in frames if frame is not None and not frame.empty]
    if not uteis:
        return pd.DataFrame(columns=FACT_COLUMNS)

    dimensoes = [col for col in FACT_DIM_COLUMNS if col in uteis[0].columns]
    normalizados = []
    for frame in uteis:
        copia = frame.copy()
        for coluna in dimensoes:
            if isinstance(copia[coluna].dtype, pd.CategoricalDtype):
                copia[coluna] = copia[coluna].astype(str)
        normalizados.append(copia)

    juntos = pd.concat(normalizados, ignore_index=True)
    for coluna in dimensoes:
        juntos[coluna] = juntos[coluna].astype("category")
    return juntos


# =============================================================================
# DIMENSÕES DERIVADAS
# =============================================================================

def construir_dim_geo() -> pd.DataFrame:
    """UF -> região, nome e código IBGE."""
    linhas = [
        {
            "uf": uf,
            "uf_nome": UF_NOME[uf],
            "regiao": REGIAO_POR_UF[uf],
            "codigo_ibge": UF_IBGE[uf],
            "ordem_regiao": ORDEM_REGIOES.index(REGIAO_POR_UF[uf]),
        }
        for uf in sorted(UF_NOME)
    ]
    return pd.DataFrame(linhas)


def construir_dim_porte() -> pd.DataFrame:
    """Porte -> cliente, tipo de critério, ordem e descrição do critério.

    PF e PJ compartilham a mesma coluna ``porte`` no CSV, então o consumidor
    precisa desta dimensão para nunca colocar faixa de renda e porte de empresa
    no mesmo eixo.
    """
    linhas: List[Dict[str, Any]] = []

    for ordem, porte in enumerate(PORTE_PF_ORDEM):
        minimo, maximo = PORTE_PF_LIMITES[porte]
        linhas.append({
            "porte": porte,
            "cliente": "PF",
            "tipo_criterio": "renda_salarios_minimos",
            "ordem": ordem,
            "rotulo_curto": PORTE_PF_ROTULO_CURTO[porte],
            "limite_inferior_sm": minimo,
            "limite_superior_sm": maximo,
            "limite_inferior_faturamento": None,
            "limite_superior_faturamento": None,
            "criterio": (
                "renda mensal bruta individual em salários mínimos vigentes na "
                "data-base; admite-se renda presumida ou estimada"
            ),
        })

    for ordem, porte in enumerate(PORTE_PJ_ORDEM):
        minimo, maximo = PORTE_PJ_FATURAMENTO_LIMITES[porte]
        linhas.append({
            "porte": porte,
            "cliente": "PJ",
            "tipo_criterio": "faturamento_anual",
            "ordem": ordem,
            "rotulo_curto": porte.lower(),
            "limite_inferior_sm": None,
            "limite_superior_sm": None,
            "limite_inferior_faturamento": minimo,
            "limite_superior_faturamento": maximo,
            "criterio": PORTE_PJ_CRITERIO[porte],
        })

    # "Indisponível" existe para os dois tipos de cliente.
    for cliente in ("PF", "PJ"):
        linhas.append({
            "porte": PORTE_INDISPONIVEL,
            "cliente": cliente,
            "tipo_criterio": "indisponivel",
            "ordem": 99,
            "rotulo_curto": "indisponível",
            "limite_inferior_sm": None,
            "limite_superior_sm": None,
            "limite_inferior_faturamento": None,
            "limite_superior_faturamento": None,
            "criterio": (
                "porte/renda não informado; só permitido quando o campo "
                "FatAnual do doc 3040 é menor ou igual a R$ 1,00"
            ),
        })

    return pd.DataFrame(linhas)


def construir_dim_produto(pares: pd.DataFrame) -> pd.DataFrame:
    """De-para observado de produto bruto para modalidade agregada do painel.

    Não é um mapa de rollup: a mesma submodalidade aparece sob modalidades
    diferentes (ver nota em ``FACT_DIM_COLUMNS``), por isso ambas ficam no grão
    do fato e o rollup é um ``groupby`` comum. Esta dimensão serve para rótulos,
    ordenação e para saber em que data-base cada categoria surgiu.

    ``pares`` deve conter as colunas ``modalidade``, ``submodalidade`` e
    ``data_base`` observadas em toda a série.
    """
    if pares.empty:
        return pd.DataFrame(
            columns=[
                "submodalidade",
                "modalidade",
                "modalidade_bcb",
                "primeira_data_base",
                "ultima_data_base",
                "legado",
            ]
        )

    agrupado = (
        pares.groupby(
            ["submodalidade", "modalidade", "modalidade_bcb"],
            as_index=False,
            observed=True,
        )
        .agg(
            primeira_data_base=("data_base", "min"),
            ultima_data_base=("data_base", "max"),
        )
    )
    agrupado["legado"] = agrupado["submodalidade"].isin(SUBMODALIDADES_LEGADO)
    agrupado = agrupado.sort_values(
        ["modalidade_bcb", "modalidade", "submodalidade"], kind="stable"
    )
    return agrupado.reset_index(drop=True)


def construir_dim_segmento(observados: pd.DataFrame) -> pd.DataFrame:
    """Segmento -> tipos cadastrados no BCB, ordem e primeira data-base.

    Fintech (SCD/SEP) e Instituição de pagamento não existem no início da série;
    a primeira data-base observada evita zero-fill enganoso nos gráficos.
    """
    if observados.empty:
        primeiras: Dict[str, Optional[str]] = {}
        ultimas: Dict[str, Optional[str]] = {}
    else:
        agrupado = observados.groupby("segmento", observed=True)["data_base"]
        primeiras = agrupado.min().to_dict()
        ultimas = agrupado.max().to_dict()

    linhas = []
    for segmento, tipos in SEGMENTO_TIPOS.items():
        linhas.append({
            "segmento": segmento,
            "ordem": ORDEM_SEGMENTOS.index(segmento) if segmento in ORDEM_SEGMENTOS else 99,
            "tipos_cadastrados": "; ".join(tipos),
            "primeira_data_base": primeiras.get(segmento),
            "ultima_data_base": ultimas.get(segmento),
        })
    return pd.DataFrame(linhas).sort_values("ordem").reset_index(drop=True)


# =============================================================================
# VALIDAÇÃO
# =============================================================================

class SCRQualityError(RuntimeError):
    """Falha de qualidade que impede a materialização de um slice anual."""


def validar_fato_anual(
    df: pd.DataFrame,
    *,
    ano: str,
    variacao_maxima_mensal: float = 0.10,
) -> Dict[str, Any]:
    """Checa sanidade de um slice anual antes de gravá-lo.

    Levanta ``SCRQualityError`` quando o arquivo claramente não presta; devolve
    avisos quando algo é apenas suspeito.
    """
    if df.empty:
        raise SCRQualityError(f"{ano}: slice vazio")

    faltantes = [col for col in FACT_COLUMNS if col not in df.columns]
    if faltantes:
        raise SCRQualityError(f"{ano}: colunas ausentes: {', '.join(faltantes)}")

    if (df["carteira_ativa"] < 0).any():
        raise SCRQualityError(f"{ano}: carteira_ativa negativa")

    if (df["numero_de_operacoes"] < 0).any():
        raise SCRQualityError(f"{ano}: numero_de_operacoes negativo após normalização")

    ufs = set(df["uf"].astype(str).unique())
    desconhecidas = ufs - set(REGIAO_POR_UF)
    if desconhecidas:
        raise SCRQualityError(f"{ano}: UF fora do domínio: {sorted(desconhecidas)}")

    portes_validos = set(PORTE_PF_ORDEM) | set(PORTE_PJ_ORDEM) | {PORTE_INDISPONIVEL}
    portes_desconhecidos = set(df["porte"].astype(str).unique()) - portes_validos
    if portes_desconhecidos:
        raise SCRQualityError(f"{ano}: porte fora do domínio: {sorted(portes_desconhecidos)}")

    clientes = set(df["cliente"].astype(str).unique()) - {"PF", "PJ"}
    if clientes:
        raise SCRQualityError(f"{ano}: cliente fora do domínio: {sorted(clientes)}")

    avisos: List[str] = []

    por_data = (
        somar_com_cobertura(df, ["data_base"], ["carteira_ativa"])
        .set_index("data_base")["carteira_ativa"].sort_index()
    )
    variacao = por_data.pct_change(fill_method=None).abs()
    suspeitas = variacao[variacao > variacao_maxima_mensal]
    for data_base, valor in suspeitas.items():
        avisos.append(
            f"{data_base}: carteira ativa variou {valor:.1%} contra o mês anterior"
        )

    ufs_faltantes = set(REGIAO_POR_UF) - ufs
    if ufs_faltantes:
        avisos.append(f"UFs sem dados no ano: {sorted(ufs_faltantes)}")

    return {
        "ano": ano,
        "linhas": int(len(df)),
        "data_bases": [str(item) for item in por_data.index.tolist()],
        "carteira_ativa_por_data_base_rs_mil": {
            str(k): float(v) for k, v in por_data.items()
        },
        "avisos": avisos,
    }


# =============================================================================
# CACHE
# =============================================================================

SCR_DATA_CONFIG = CacheConfig(
    nome="scr_data",
    descricao="SCR.data — carteira, inadimplência e ativo problemático (BCB)",
    subdir="scr_data",
    arquivo_dados="dados.parquet",
    arquivo_metadata="metadata.json",
    github_url_base=None,
    max_idade_horas=24.0 * 7,
    colunas_obrigatorias=RESUMO_REQUIRED_COLUMNS,
    api_url=None,
)


class SCRDataCache(BaseCache):
    """Cache do SCR.data com ingestão anual resumível.

    O artefato principal (``dados.parquet``) é o resumo por região com a série
    completa. Os slices anuais em ``staging/annual/`` guardam o grão completo e
    são publicados como assets independentes no release, para que a UI baixe só
    o intervalo que o usuário pediu.
    """

    def __init__(self, base_dir: Path):
        super().__init__(SCR_DATA_CONFIG, base_dir)
        release_config = get_release_config()
        self.release_repo = release_config.repo
        self.release_tag = (
            str(os.getenv("TOMACONTA_SCR_RELEASE_TAG") or "").strip()
            or SCR_RELEASE_TAG
        )
        self.release_base_url = build_release_base_url(
            self.release_repo,
            self.release_tag,
        )
        self.github_release_parquet_url = (
            f"{self.release_base_url}/{self.config.nome}_dados.parquet"
        )
        self.github_release_metadata_url = (
            f"{self.release_base_url}/{self.config.nome}_metadata.json"
        )
        self.github_release_manifest_url = (
            f"{self.release_base_url}/{self.config.nome}_manifest.json"
        )

    # -- caminhos ----------------------------------------------------------

    @property
    def staging_dir(self) -> Path:
        return self.cache_dir / "staging"

    @property
    def annual_dir(self) -> Path:
        return self.staging_dir / "annual"

    @property
    def checkpoint_path(self) -> Path:
        return self.staging_dir / "checkpoint.json"

    @property
    def manifest_path(self) -> Path:
        return self._official_path(self.cache_dir / "historico_manifest.json")

    def dimension_paths(self) -> Dict[str, Path]:
        paths = {
            "produto": self.cache_dir / "dim_produto.parquet",
            "porte": self.cache_dir / "dim_porte.parquet",
            "geo": self.cache_dir / "dim_geo.parquet",
            "segmento": self.cache_dir / "dim_segmento.parquet",
        }
        return {key: self._official_path(path) for key, path in paths.items()}

    def annual_path(self, ano: Any) -> Path:
        return self._official_path(self.annual_dir / f"{ano}.parquet")

    @property
    def pending_dir(self) -> Path:
        return self.staging_dir / "pending"

    def _candidate_years(self) -> List[int]:
        return sorted({int(path.stem) for path in self.pending_dir.glob("[0-9][0-9][0-9][0-9].parquet")})

    def _seed_current_annuals(self) -> None:
        """Preserva anos do resumo publicado quando o runtime ainda não tem seus detalhes."""
        if not self.arquivo_dados.exists():
            return
        metadata = self._load_json(self.arquivo_metadata)
        years = metadata.get("anos_materializados")
        if years is None:
            bases = pd.read_parquet(self.arquivo_dados, columns=["data_base"])["data_base"]
            years = sorted(set(bases.astype(str).str[:4]))
        registros = self._load_json(self.manifest_path).get("anos", {})
        for item in years:
            year = int(item)
            candidate = self.pending_dir / f"{year}.parquet"
            if not candidate.exists():
                atual = self.annual_path(year)
                esperado = registros.get(str(year), {}).get("sha256_parquet")
                if atual.exists() and (not esperado or self._sha256(atual) == esperado):
                    continue
                if not self._baixar_asset(self.annual_release_url(year), candidate, sha256_esperado=esperado):
                    raise RuntimeError(f"Histórico {year} não pôde ser preservado; resumo vigente mantido")
            data = pd.read_parquet(candidate)
            validar_fato_anual(data, ano=str(year))
            pairs = data[["modalidade", "submodalidade", "modalidade_bcb", "data_base"]].drop_duplicates()
            pairs.to_parquet(self.pending_dir / f"pares_produto_{year}.parquet", index=False)

    def _runtime_paths(self) -> List[Path]:
        years = sorted(set(self.anos_locais()) | set(self._candidate_years()))
        return [*super()._runtime_paths(), *self.dimension_paths().values(), self.manifest_path,
                *[self.annual_path(year) for year in years],
                *[self.staging_dir / f"pares_produto_{year}.parquet" for year in years]]

    def annual_asset_name(self, ano: Any) -> str:
        return f"{self.config.nome}_ano_{ano}.parquet"

    def annual_release_url(self, ano: Any) -> str:
        return f"{self.release_base_url}/{self.annual_asset_name(ano)}"

    def anos_locais(self) -> List[int]:
        if not self.annual_dir.exists():
            return []
        anos = []
        for path in self.annual_dir.glob("*.parquet"):
            try:
                anos.append(int(path.stem))
            except ValueError:
                continue
        return sorted(anos)

    def extra_release_assets(self) -> List[Tuple[Path, str]]:
        extras: List[Tuple[Path, str]] = []
        asset_names = {
            "produto": f"{self.config.nome}_dim_produto.parquet",
            "porte": f"{self.config.nome}_dim_porte.parquet",
            "geo": f"{self.config.nome}_dim_geo.parquet",
            "segmento": f"{self.config.nome}_dim_segmento.parquet",
        }
        for chave, path in self.dimension_paths().items():
            if path.exists():
                extras.append((path, asset_names[chave]))
        if self.manifest_path.exists():
            extras.append((self.manifest_path, f"{self.config.nome}_manifest.json"))
        for ano in self.anos_locais():
            extras.append((self.annual_path(ano), self.annual_asset_name(ano)))
        return extras

    @staticmethod
    def _parquet_tem_colunas(path: Path, colunas: Sequence[str]) -> bool:
        """Valida o schema sem carregar o parquet inteiro em memória."""
        if not path.exists():
            return False
        try:
            import pyarrow.parquet as pq

            nomes = set(pq.ParquetFile(path).schema.names)
        except Exception:  # noqa: BLE001 - arquivo ausente/corrompido é cache inválido
            return False
        return set(colunas).issubset(nomes)

    # -- utilidades --------------------------------------------------------

    def _garantir_estrutura(self) -> None:
        self._garantir_diretorio()
        self.staging_dir.mkdir(parents=True, exist_ok=True)
        self.annual_dir.mkdir(parents=True, exist_ok=True)
        self.pending_dir.mkdir(parents=True, exist_ok=True)

    def _log_local(
        self,
        nivel: str,
        mensagem: str,
        callback: Optional[Callable[[str], None]] = None,
    ) -> None:
        if callback:
            callback(mensagem)
        self._log(nivel, mensagem)

    def _save_json(self, path: Path, payload: Dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._write_json_atomic(path, payload)

    @staticmethod
    def _load_json(path: Path) -> Dict[str, Any]:
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    # -- ingestão ----------------------------------------------------------

    def anos_disponiveis(self, ano_final: Optional[int] = None) -> List[int]:
        """Anos que o BCB publica, de 2012 até o ano corrente."""
        limite = ano_final or datetime.now().year
        return list(range(PRIMEIRO_ANO, limite + 1))

    def inspecionar_ano(self, ano: int, *, session: Optional[requests.Session] = None) -> Dict[str, Any]:
        """HEAD no ZIP anual, para decidir se vale rebaixar.

        O BCB reescreve o ZIP inteiro a cada publicação — inclusive de anos
        passados. Comparar ``Last-Modified``/``Content-Length`` com o manifesto
        evita rebaixar 2 GB todo mês.
        """
        url = SCR_ZIP_URL_TEMPLATE.format(ano=ano)
        http = session or requests
        resposta = http.head(
            url, headers=REQUEST_HEADERS, timeout=REQUEST_TIMEOUT, allow_redirects=True
        )
        return {
            "ano": ano,
            "url": url,
            "status_code": resposta.status_code,
            "disponivel": resposta.status_code == 200,
            "last_modified": resposta.headers.get("Last-Modified"),
            "content_length": resposta.headers.get("Content-Length"),
            "etag": resposta.headers.get("ETag"),
        }

    def _baixar_zip_ano(
        self,
        ano: int,
        destino: Path,
        *,
        session: Optional[requests.Session] = None,
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> str:
        """Baixa o ZIP anual em streaming e devolve o sha256."""
        url = SCR_ZIP_URL_TEMPLATE.format(ano=ano)
        http = session or requests
        digest = hashlib.sha256()
        destino.parent.mkdir(parents=True, exist_ok=True)

        with http.get(
            url, headers=REQUEST_HEADERS, timeout=REQUEST_TIMEOUT, stream=True
        ) as resposta:
            resposta.raise_for_status()
            baixado = 0
            with open(destino, "wb") as arquivo:
                for bloco in resposta.iter_content(chunk_size=DOWNLOAD_CHUNK):
                    if not bloco:
                        continue
                    arquivo.write(bloco)
                    digest.update(bloco)
                    baixado += len(bloco)

        self._log_local(
            "info", f"{ano}: ZIP baixado ({baixado / 1e6:.0f} MB)", log_callback
        )
        return digest.hexdigest()

    def _processar_zip_ano(
        self,
        zip_path: Path,
        *,
        ano: int,
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> Tuple[pd.DataFrame, pd.DataFrame]:
        """Agrega todos os CSVs mensais de um ZIP anual.

        Devolve ``(fato, pares_produto)``, onde ``pares_produto`` alimenta a
        dimensão de produto (o par modalidade/submodalidade não entra no fato).
        """
        fatos: List[pd.DataFrame] = []
        pares: List[pd.DataFrame] = []

        with zipfile.ZipFile(zip_path) as arquivo_zip:
            nomes = sorted(
                nome for nome in arquivo_zip.namelist() if nome.lower().endswith(".csv")
            )
            if not nomes:
                raise SCRQualityError(f"{ano}: ZIP sem CSVs")

            for nome in nomes:
                with arquivo_zip.open(nome) as fluxo:
                    bruto = ler_csv_scr(io.BytesIO(fluxo.read()))
                normalizado = normalizar_csv_scr(bruto)
                fatos.append(agregar_fato(normalizado))
                pares.append(
                    normalizado[
                        ["modalidade", "submodalidade", "modalidade_bcb", "data_base"]
                    ]
                    .drop_duplicates()
                )
                self._log_local(
                    "info",
                    f"{ano}: {nome} agregado ({len(normalizado)} -> {len(fatos[-1])} linhas)",
                    log_callback,
                )

        fato = concatenar_fatos(fatos)
        fato = fato.sort_values(FACT_DIM_COLUMNS, kind="stable").reset_index(drop=True)
        pares_produto = pd.concat(pares, ignore_index=True).drop_duplicates()
        return fato, pares_produto

    @locked_cache_update
    def materializar_ano(
        self,
        ano: int,
        *,
        session: Optional[requests.Session] = None,
        manter_zip: bool = False,
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> Dict[str, Any]:
        """Baixa, agrega, valida e grava o slice anual de um ano."""
        self._garantir_estrutura()
        zip_path = self.staging_dir / f"scrdata_{ano}.zip"

        cabecalho = self.inspecionar_ano(ano, session=session)
        if not cabecalho["disponivel"]:
            raise SCRQualityError(
                f"{ano}: ZIP indisponível (HTTP {cabecalho['status_code']})"
            )

        sha256 = self._baixar_zip_ano(
            ano, zip_path, session=session, log_callback=log_callback
        )
        try:
            fato, pares_produto = self._processar_zip_ano(
                zip_path, ano=ano, log_callback=log_callback
            )
            relatorio = validar_fato_anual(fato, ano=str(ano))

            destino = self.pending_dir / f"{ano}.parquet"
            temporario = destino.with_suffix(".parquet.tmp")
            fato.to_parquet(temporario, compression="zstd", index=False)
            temporario.replace(destino)

            pares_path = self.pending_dir / f"pares_produto_{ano}.parquet"
            pares_produto.to_parquet(pares_path, index=False)
        finally:
            if not manter_zip and zip_path.exists():
                zip_path.unlink()

        registro = {
            **relatorio,
            "sha256_zip": sha256,
            "last_modified": cabecalho["last_modified"],
            "content_length": cabecalho["content_length"],
            "bytes_parquet": destino.stat().st_size,
            "materializado_em": datetime.now(timezone.utc).isoformat(),
        }
        for aviso in relatorio["avisos"]:
            self._log_local("warning", f"{ano}: {aviso}", log_callback)
        self._log_local(
            "info",
            f"{ano}: slice gravado ({registro['linhas']} linhas, "
            f"{registro['bytes_parquet'] / 1e6:.1f} MB)",
            log_callback,
        )
        return registro

    @locked_cache_update
    def materialize_history(
        self,
        *,
        ano_inicial: int = PRIMEIRO_ANO,
        ano_final: Optional[int] = None,
        overwrite: bool = False,
        manter_zip: bool = False,
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> CacheResult:
        """Reconstrói a série do SCR.data, ano a ano, de forma resumível.

        Sem ``overwrite``, anos já materializados cujo ZIP não mudou no servidor
        são pulados — o rebuild mensal baixa só o ano corrente.
        """
        self._garantir_estrutura()
        self._seed_current_annuals()
        ano_final = ano_final or datetime.now().year
        anos = list(range(max(ano_inicial, PRIMEIRO_ANO), ano_final + 1))

        checkpoint = self._load_json(self.checkpoint_path)
        published = self._load_json(self.manifest_path)
        registros: Dict[str, Any] = {**published.get("anos", {}), **checkpoint.get("anos", {})}
        falhas: Dict[str, str] = {}

        with requests.Session() as session:
            for ano in anos:
                chave = str(ano)
                anterior = registros.get(chave)
                if anterior and not overwrite and self.annual_path(ano).exists():
                    cabecalho = self.inspecionar_ano(ano, session=session)
                    inalterado = (
                        cabecalho.get("last_modified") == anterior.get("last_modified")
                        and cabecalho.get("content_length") == anterior.get("content_length")
                    )
                    if inalterado:
                        self._log_local(
                            "info", f"{ano}: inalterado no servidor, pulando", log_callback
                        )
                        continue

                try:
                    registros[chave] = self.materializar_ano(
                        ano,
                        session=session,
                        manter_zip=manter_zip,
                        log_callback=log_callback,
                    )
                except Exception as exc:  # noqa: BLE001 - o ano falho não derruba os demais
                    falhas[chave] = str(exc)
                    self._log_local("error", f"{ano}: falha — {exc}", log_callback)

                self._save_json(
                    self.checkpoint_path,
                    {
                        "atualizado_em": datetime.now(timezone.utc).isoformat(),
                        "anos": registros,
                        "falhas": falhas,
                    },
                )

        if falhas:
            return CacheResult(False, f"Anos com falha: {sorted(falhas)}; versão anterior preservada",
                               metadata={"falhas": falhas, "finalized": False}, fonte="nenhum")
        if not (self.anos_locais() or self._candidate_years()):
            return CacheResult(
                sucesso=False,
                mensagem=f"Nenhum slice anual materializado. Falhas: {falhas}",
                fonte="nenhum",
            )

        metadata = self._materializar_artefatos(
            registros=registros, falhas=falhas, log_callback=log_callback
        )
        mensagem = (
            f"SCR.data materializado: {metadata['total_registros']} linhas no resumo, "
            f"{len(self.anos_locais())} anos"
        )
        if falhas:
            mensagem += f"; anos com falha: {sorted(falhas)}"
        return CacheResult(
            sucesso=True, mensagem=mensagem, metadata=metadata, fonte="api"
        )

    # -- materialização dos artefatos --------------------------------------

    def _materializar_artefatos(
        self,
        *,
        registros: Dict[str, Any],
        falhas: Dict[str, str],
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> Dict[str, Any]:
        """Constrói ``dados.parquet``, as dimensões e os manifestos."""
        anos = sorted(set(self.anos_locais()) | set(self._candidate_years()))
        self._log_local("info", "Consolidando resumo por região...", log_callback)

        resumos: List[pd.DataFrame] = []
        segmentos_observados: List[pd.DataFrame] = []
        for ano in anos:
            candidate = self.pending_dir / f"{ano}.parquet"
            arquivo = candidate if candidate.exists() else self.annual_path(ano)
            registros.setdefault(str(ano), {})["sha256_parquet"] = self._sha256(arquivo)
            fato = pd.read_parquet(arquivo)
            resumos.append(agregar_resumo(fato))
            segmentos_observados.append(
                fato[["segmento", "data_base"]].astype(str).drop_duplicates()
            )

        resumo = pd.concat(
            [frame.astype({col: str for col in RESUMO_DIM_COLUMNS}) for frame in resumos],
            ignore_index=True,
        )
        resumo = resumo.sort_values(RESUMO_DIM_COLUMNS, kind="stable").reset_index(drop=True)
        for coluna in RESUMO_DIM_COLUMNS:
            resumo[coluna] = resumo[coluna].astype("category")

        temporario = self.cache_dir / "dados.parquet.tmp"
        resumo.to_parquet(temporario, compression="zstd", index=False)

        self._log_local("info", "Construindo dimensões...", log_callback)
        pair_paths = {path.name: path for path in self.staging_dir.glob("pares_produto_*.parquet")}
        pair_paths.update({path.name: path for path in self.pending_dir.glob("pares_produto_*.parquet")})
        pares = [pd.read_parquet(path) for path in pair_paths.values()]
        dim_produto = construir_dim_produto(
            pd.concat(pares, ignore_index=True).drop_duplicates()
            if pares
            else pd.DataFrame(
                columns=["modalidade", "submodalidade", "modalidade_bcb", "data_base"]
            )
        )
        dim_segmento = construir_dim_segmento(
            pd.concat(segmentos_observados, ignore_index=True).drop_duplicates()
            if segmentos_observados
            else pd.DataFrame(columns=["segmento", "data_base"])
        )

        caminhos = self.dimension_paths()
        candidates = {}
        for key, data in (("produto", dim_produto), ("porte", construir_dim_porte()),
                          ("geo", construir_dim_geo()), ("segmento", dim_segmento)):
            candidate = caminhos[key].with_suffix(".parquet.tmp")
            data.to_parquet(candidate, index=False)
            candidates[caminhos[key]] = candidate
        for year in self._candidate_years():
            candidates[self.annual_path(year)] = self.pending_dir / f"{year}.parquet"
            candidates[self.staging_dir / f"pares_produto_{year}.parquet"] = self.pending_dir / f"pares_produto_{year}.parquet"

        data_bases = sorted(resumo["data_base"].astype(str).unique().tolist())
        finalizado_em = datetime.now().isoformat()

        metadata = {
            "timestamp_salvamento": finalizado_em,
            "fonte": "bcb_pda_scrdata_zip",
            "total_registros": int(len(resumo)),
            "total_periodos": len(data_bases),
            "periodos": data_bases,
            "periodo_inicial": data_bases[0] if data_bases else None,
            "periodo_final": data_bases[-1] if data_bases else None,
            "anos_materializados": [str(ano) for ano in anos],
            "grao_resumo": RESUMO_DIM_COLUMNS,
            "grao_detalhe": FACT_DIM_COLUMNS,
            "unidade_monetaria": "R$ mil",
            "schema_version": 2,
        }
        manifest_candidate = self.manifest_path.with_suffix(".json.tmp")
        self._save_json(
            manifest_candidate,
            {
                "finalizado_em": finalizado_em,
                "fonte": SCR_PAGINA_URL,
                "metodologia": SCR_METODOLOGIA_URL,
                "linhas_resumo": int(len(resumo)),
                "bytes_resumo": temporario.stat().st_size,
                "anos": registros,
                "falhas": falhas,
                "quebras_de_serie": QUEBRAS_DE_SERIE,
            },
        )
        candidates[self.manifest_path] = manifest_candidate
        saved = self.salvar_arquivo_local(temporario, metadata, candidates)
        if not saved.sucesso:
            raise RuntimeError(saved.mensagem)
        for candidate in [temporario, *candidates.values()]:
            candidate.unlink(missing_ok=True)
        return saved.metadata

    # -- consumo -----------------------------------------------------------

    def _baixar_asset(self, url: str, destino: Path, *, sha256_esperado: str | None = None) -> bool:
        try:
            resposta = requests.get(url, headers=REQUEST_HEADERS, timeout=REQUEST_TIMEOUT)
        except requests.RequestException as exc:
            self._log("warning", f"Falha de rede ao baixar {url}: {exc}")
            return False
        if resposta.status_code != 200:
            self._log("warning", f"Asset indisponível ({resposta.status_code}): {url}")
            return False
        if sha256_esperado and hashlib.sha256(resposta.content).hexdigest() != sha256_esperado:
            self._log("warning", f"Conteúdo recebido diverge do manifesto SCR: {destino.name}")
            return False
        try:
            with mutation_lock(self.base_dir):
                destino.parent.mkdir(parents=True, exist_ok=True)
                temporario = destino.with_name(f".{destino.name}.download.tmp")
                temporario.write_bytes(resposta.content)
                if destino.suffix == ".json":
                    json.loads(temporario.read_text(encoding="utf-8"))
                elif destino.suffix == ".parquet":
                    import pyarrow.parquet as pq
                    for _ in pq.ParquetFile(temporario).iter_batches(batch_size=50_000):
                        pass
                self._sync_file(temporario)
                temporario.replace(destino)
                self._sync_directory(destino.parent)
        except Exception as exc:
            self._log("warning", f"Asset não ativado: {exc}")
            return False
        return True

    def _validar_competencia_publicada(self, metadata: dict) -> None:
        manifesto = self._load_json(self.base_dir / "data/cache/manifest.json")
        publicada = manifesto.get("caches", {}).get("scr_data", {}).get("max_period") or ""
        competencia = metadata.get("periodo_final") or max(metadata.get("periodos") or [""])
        if competencia < publicada:
            raise ValueError(f"O resumo do SCR termina em {competencia}. A competência publicada é {publicada}.")

    def _local_assets_result(self) -> Optional[CacheResult]:
        """Lê uma geração completa sem exigir a trava de outra atualização."""
        try:
            data_path, metadata_path = self.coherent_read_paths()
            parent = data_path.parent
            dimensions = {key: parent / path.name for key, path in self.dimension_paths().items()}
            manifest_path = parent / self.manifest_path.name
            if not (data_path.exists() and metadata_path.exists() and manifest_path.exists()
                    and all(path.exists() for path in dimensions.values())):
                return None
            data_before = data_path.stat()
            metadata_before = metadata_path.read_bytes()
            metadata = json.loads(metadata_before)
            if not isinstance(metadata, dict) or not isinstance(json.loads(manifest_path.read_bytes()), dict):
                return None
            self._validar_competencia_publicada(metadata)
            if not (self._parquet_tem_colunas(data_path, RESUMO_REQUIRED_COLUMNS)
                    and self._parquet_tem_colunas(dimensions["produto"],
                                                 ["modalidade", "submodalidade", "modalidade_bcb"])):
                return None
            import pyarrow.parquet as pq
            rows = pq.ParquetFile(data_path).metadata.num_rows
            if not rows or metadata.get("total_registros", rows) != rows:
                return None
            for path in dimensions.values():
                if not pq.ParquetFile(path).metadata.num_rows:
                    return None
            self._validate_file_identity(data_path, metadata_path)
            data_after = data_path.stat()
            if (metadata_path.read_bytes() != metadata_before
                    or (data_before.st_ino, data_before.st_size, data_before.st_mtime_ns)
                    != (data_after.st_ino, data_after.st_size, data_after.st_mtime_ns)):
                return None
            return CacheResult(True, "Assets do SCR.data já disponíveis localmente.",
                               metadata=metadata, fonte="cache_local")
        except (OSError, ValueError, TypeError, KeyError):
            # Snapshot removido ou promoção concorrente: a próxima leitura
            # resolve novamente a geração, sem afirmar disponibilidade vazia.
            return None

    def bootstrap_local_assets(self, *, force: bool = False) -> CacheResult:
        """Garante resumo, metadata, manifesto e dimensões localmente."""
        if not force:
            local = self._local_assets_result()
            if local is not None:
                return local
        caminhos = self.dimension_paths()
        urls = {
            self.arquivo_dados_runtime: self.github_release_parquet_url,
            self.arquivo_metadata_runtime: self.github_release_metadata_url,
            self.manifest_path: self.github_release_manifest_url,
            **{path: f"{self.release_base_url}/{self.config.nome}_dim_{key}.parquet"
               for key, path in caminhos.items()},
        }
        return self.baixar_arquivos_local(
            urls, timeout=REQUEST_TIMEOUT, headers=REQUEST_HEADERS, validar_metadata=self._validar_competencia_publicada,
        )

    def carregar_detalhe(
        self,
        *,
        anos: Optional[Iterable[int]] = None,
        baixar_ausentes: bool = True,
    ) -> pd.DataFrame:
        """Carrega o grão completo dos anos pedidos.

        Slices ausentes localmente são baixados do release. Anos indisponíveis
        são ignorados — cabe ao chamador comparar o intervalo pedido com as
        data-bases devolvidas.
        """
        alvo = sorted(set(anos)) if anos is not None else self.anos_locais()
        if not alvo:
            return pd.DataFrame(columns=FACT_COLUMNS)

        frames: List[pd.DataFrame] = []
        registros = self._load_json(self.manifest_path).get("anos", {})
        for ano in alvo:
            caminho = self.annual_path(ano)
            schema_atual = self._parquet_tem_colunas(caminho, FACT_REQUIRED_COLUMNS)
            esperado = registros.get(str(ano), {}).get("sha256_parquet")
            if schema_atual and esperado:
                schema_atual = self._sha256(caminho) == esperado
            if self._official_snapshot is not None and not schema_atual:
                raise SCRQualityError(f"{ano}: arquivo anual incompatível com a revisão oficial do SCR")
            if not schema_atual and baixar_ausentes:
                self.annual_dir.mkdir(parents=True, exist_ok=True)
                baixado = self._baixar_asset(self.annual_release_url(ano), caminho, sha256_esperado=esperado)
                schema_atual = baixado and self._parquet_tem_colunas(caminho, FACT_REQUIRED_COLUMNS)
            if schema_atual:
                frames.append(pd.read_parquet(caminho))
            elif esperado:
                raise SCRQualityError(f"{ano}: a versão do arquivo anual prevista no manifesto SCR está indisponível")
            elif caminho.exists():
                raise SCRQualityError(
                    f"{ano}: slice local usa schema antigo e o asset atualizado não foi obtido"
                )

        return concatenar_fatos(frames)

    def carregar_dimensoes(self) -> Dict[str, pd.DataFrame]:
        """Devolve as quatro dimensões, reconstruindo as estáticas se faltarem."""
        caminhos = self.dimension_paths()
        dimensoes: Dict[str, pd.DataFrame] = {}
        for chave, path in caminhos.items():
            if path.exists():
                dimensoes[chave] = pd.read_parquet(path)
            elif chave == "porte":
                dimensoes[chave] = construir_dim_porte()
            elif chave == "geo":
                dimensoes[chave] = construir_dim_geo()
            else:
                dimensoes[chave] = pd.DataFrame()
        return dimensoes

    # -- contrato BaseCache ------------------------------------------------

    def baixar_remoto(self) -> CacheResult:
        bootstrap = self.bootstrap_local_assets(force=True)
        if not bootstrap.sucesso:
            return bootstrap
        try:
            import pyarrow.parquet as pq

            total = int(pq.ParquetFile(self.arquivo_dados).metadata.num_rows)
        except Exception as exc:  # noqa: BLE001
            return CacheResult(
                sucesso=False,
                mensagem=f"Resumo baixado, mas o parquet é inválido: {exc}",
                fonte="nenhum",
            )
        return CacheResult(
            sucesso=True,
            mensagem=f"Baixado resumo do SCR.data: {total} registros",
            metadata={"total_registros": total},
            fonte="github_releases",
        )

    def carregar(self, forcar_remoto: bool = False) -> CacheResult:
        if not forcar_remoto:
            valido, _ = self.cache_valido()
            if valido:
                resultado = self.carregar_local()
                if resultado.sucesso:
                    return resultado

        resultado = self.baixar_remoto()
        if not resultado.sucesso:
            # O resumo local, mesmo expirado, é melhor que nada.
            if self.existe():
                return self.carregar_local()
            return resultado
        return self.carregar_local()

    @locked_cache_update
    def extrair_periodo(self, periodo: str, **kwargs) -> CacheResult:
        """Materializa o ano de uma data-base ``YYYY-MM`` ou ``YYYY``.

        O SCR.data só é publicado em pacotes anuais, então não existe extração
        de um mês isolado.
        """
        texto = str(periodo).strip()
        try:
            ano = int(texto[:4])
        except ValueError:
            return CacheResult(
                sucesso=False,
                mensagem=f"Período inválido para o SCR.data: {periodo!r}",
                fonte="nenhum",
            )
        try:
            registro = self.materializar_ano(
                ano,
                manter_zip=bool(kwargs.get("manter_zip", False)),
                log_callback=kwargs.get("log_callback"),
            )
        except Exception as exc:  # noqa: BLE001
            return CacheResult(sucesso=False, mensagem=str(exc), fonte="nenhum")
        return CacheResult(
            sucesso=True,
            mensagem=f"Ano {ano} materializado ({registro['linhas']} linhas)",
            metadata=registro,
            fonte="api",
        )

    def _validar_dados(self, dados: Any) -> Tuple[bool, str]:
        if dados is None:
            return False, "Dados são None"
        if not isinstance(dados, pd.DataFrame):
            return False, f"Esperado DataFrame, recebido {type(dados)}"
        if dados.empty:
            return False, "DataFrame vazio"
        for coluna in RESUMO_REQUIRED_COLUMNS:
            if coluna not in dados.columns:
                return False, f"Coluna obrigatória ausente: {coluna}"
        return True, "OK"

    def limpar_local(self) -> CacheResult:
        resultado = super().limpar_local()
        removidos: List[str] = []
        for path in [*self.dimension_paths().values(), self.manifest_path]:
            if path.exists():
                path.unlink()
                removidos.append(path.name)
        if self.staging_dir.exists():
            shutil.rmtree(self.staging_dir, ignore_errors=True)
            removidos.append("staging/")
        if removidos:
            return CacheResult(
                sucesso=True,
                mensagem=f"{resultado.mensagem}; extras removidos: {', '.join(removidos)}",
                fonte="nenhum",
            )
        return resultado
