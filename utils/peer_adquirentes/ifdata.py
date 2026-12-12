"""Extração do IF.data (API Olinda do BCB) para as instituições do peer, com base longa e safras.

Determinística: cada número vem de uma linha do IF.data identificada pelo código da conta (`Conta`), que é estável
entre períodos. A base guarda a primeira aparição de cada número e toda reapresentação posterior (uma linha por safra),
o que dá duas visões: *revisada* (o valor mais recente) e *original* (como publicado na primeira vez).

    python -m utils.peer_adquirentes atualizar
"""
from __future__ import annotations

import datetime as dt
import json
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from . import config as C

BASE_URL = "https://olinda.bcb.gov.br/olinda/servico/IFDATA/versao/v1/odata/"
COLUNAS = ["chave", "cod", "periodo", "relatorio", "conta", "nome", "valor", "safra"]
TOLERANCIA = 0.005        # R$ (meio centavo): abaixo disso não é reapresentação
INDICES = {"79659", "79660", "79661", "79662", "79664"}
CHAVE_CONTA = ["chave", "periodo", "relatorio", "conta"]


def _tolerancia(conta: str) -> float:
    # A tolerância monetária equivaleria a meio ponto percentual nas razões.
    return 1e-12 if conta in INDICES else TOLERANCIA


def _safra(base: pd.DataFrame, modo: str = "revisada") -> pd.DataFrame:
    # first/last do groupby pulam nulos e podem recuperar um saldo já retirado.
    return base.sort_values("safra", kind="stable").drop_duplicates(
        CHAVE_CONTA, keep="last" if modo == "revisada" else "first"
    )


# ---------------------------------------------------------------- períodos
def trimestres(inicio: str, fim: str) -> list[str]:
    """AnoMes de fim de trimestre entre `inicio` e `fim` (inclusive): ['202312', '202403', ...]."""
    a, m = int(inicio[:4]), int(inicio[4:])
    out = []
    while f"{a}{m:02d}" <= fim:
        if m in (3, 6, 9, 12):
            out.append(f"{a}{m:02d}")
        m += 1
        if m > 12:
            a, m = a + 1, 1
    return out


def proximo(periodo: str) -> str:
    a, m = int(periodo[:4]), int(periodo[4:])
    return f"{a + 1}03" if m == 12 else f"{a}{m + 3:02d}"


def anterior(periodo: str) -> str:
    a, m = int(periodo[:4]), int(periodo[4:])
    return f"{a - 1}12" if m == 3 else f"{a}{m - 3:02d}"


# ---------------------------------------------------------------- API
def _url(periodo: str, relatorio: str, cods: list[str]) -> str:
    filtro = " or ".join(f"CodInst eq '{c}'" for c in cods)
    return (BASE_URL + "IfDataValores(AnoMes=@AnoMes,TipoInstituicao=@TipoInstituicao,Relatorio=@Relatorio)"
            f"?@AnoMes={periodo}&@TipoInstituicao=1&@Relatorio='{relatorio}'&$format=json&$top=1000000"
            f"&$filter={urllib.parse.quote(filtro)}")


def baixar(periodo: str, relatorio: str, cods: list[str] | None = None, tentativas: int = 4) -> list[dict] | None:
    """Linhas do relatório no período para os conglomerados pedidos. [] = ainda não publicado; None = falha de rede.

    Se a API Olinda não responder, lê os arquivos do site IF.data: mesmas contas e mesmos valores (conferido conta a
    conta contra a base em jun/26, e de dez/23 a dez/24 nas cinco instituições que já vinham da Olinda)."""
    import requests

    cods = cods or [v["cod"] for v in C.INSTITUICOES.values()]
    for _ in range(tentativas):
        try:
            r = requests.get(_url(periodo, relatorio, cods), timeout=180)
            r.raise_for_status()
            return r.json().get("value", [])
        except Exception:  # noqa: BLE001 - qualquer falha de rede vira nova tentativa
            continue
    return baixar_site(periodo, relatorio, cods)


def baixar_site(periodo: str, relatorio: str, cods: list[str]) -> list[dict] | None:
    """Mesmo formato da Olinda, lido dos arquivos públicos do site IF.data."""
    try:
        from utils.ifdata_cache.ifdata_web import get_web_source

        fonte = get_web_source(periodo)
    except ValueError:
        return []                      # competência ainda não publicada no catálogo do site
    except Exception:  # noqa: BLE001 - site fora do ar: o período fica como falha
        return None
    try:
        quadro = fonte.valores(int(relatorio), 1)
    except Exception:  # noqa: BLE001
        return None
    quadro = quadro[quadro["CodInst"].isin(cods)]
    if periodo <= C.ULTIMO_LEIAUTE_ANTIGO:
        # No leiaute antigo a Olinda não traz agências (16) e postos (17), que o site lê do cadastro.
        quadro = quadro[~quadro["Conta"].isin(["16", "17"])]
    return [
        {"CodInst": x.CodInst, "AnoMes": str(x.AnoMes), "NumeroRelatorio": str(x.NumeroRelatorio),
         "Conta": str(x.Conta), "NomeColuna": x.NomeColuna, "Saldo": x.Saldo}
        for x in quadro.itertuples(index=False)
    ]


def publicado(periodo: str) -> bool | None:
    """O período já saiu no IF.data? Consulta só o Resumo (relatório 1). None quando a API não responde."""
    linhas = baixar(periodo, "1", tentativas=2)
    return None if linhas is None else bool(linhas)


def _normalizar(linhas: list[dict]) -> tuple[pd.DataFrame, list[dict]]:
    """Uma linha por (instituição, período, relatório, conta). Duplicatas idênticas (a API repete linhas em
    set/25) caem. Divergências na mesma safra ficam indisponíveis e geram alerta com os dois valores."""
    reg, alertas, vistos = [], [], {}
    for x in linhas:
        cod = x.get("CodInst")
        if cod not in C.POR_COD:
            continue
        chave = (cod, x["AnoMes"], str(x["NumeroRelatorio"]), str(x["Conta"]))
        v = x.get("Saldo")
        v = None if pd.isna(v) else float(v)
        if chave in vistos:
            posicao, anterior = vistos[chave]
            if (anterior is None) != (v is None) or (v is not None and abs(anterior - v) > _tolerancia(chave[3])):
                reg[posicao]["valor"] = None
                alertas.append({"tipo": "duplicata divergente", "cod": cod, "periodo": x["AnoMes"],
                                "relatorio": chave[2], "conta": chave[3], "valores": [anterior, v]})
            continue
        vistos[chave] = (len(reg), v)
        reg.append({"chave": C.POR_COD[cod], "cod": cod, "periodo": x["AnoMes"], "relatorio": chave[2],
                    "conta": chave[3], "nome": " ".join(str(x.get("NomeColuna") or "").split()), "valor": v})
    return pd.DataFrame(reg, columns=COLUNAS[:-1]).astype({"valor": "float64"}), alertas


# ---------------------------------------------------------------- base
def carregar_base() -> pd.DataFrame:
    if not C.BASE_CSV.exists():
        return pd.DataFrame(columns=COLUNAS)
    return pd.read_csv(C.BASE_CSV, dtype={"cod": str, "periodo": str, "relatorio": str, "conta": str, "safra": str})


def visao(base: pd.DataFrame, modo: str = "revisada") -> pd.DataFrame:
    """Um valor por instituição, período e conta. Capital usa o Relatório 5.

    O Resumo também traz PR e índices, às vezes diferentes dos do quadro de
    capital. Ele alimenta a conferência separadamente, sem completar lacunas.
    """
    chave = ["chave", "periodo", "conta"]
    if base.empty:
        return pd.DataFrame(columns=[*chave, "valor", "valor_resumo"])
    b = _safra(base, modo).sort_values(CHAVE_CONTA)
    duplicada = b.conta.isin(["79649", "79662", "79664"])
    resumo = b.loc[duplicada & b.relatorio.eq("1"), [*chave, "valor"]].rename(columns={"valor": "valor_resumo"})
    quadro = b.loc[~duplicada | b.relatorio.eq("5"), [*chave, "valor"]].drop_duplicates(chave)
    return quadro.merge(resumo, how="outer", on=chave, validate="one_to_one")


def revisoes(base: pd.DataFrame) -> pd.DataFrame:
    """Números reapresentados pelo BC entre uma safra e outra."""
    if base.empty:
        return pd.DataFrame()
    g = base.groupby(["chave", "periodo", "relatorio", "conta"])
    n = g["safra"].transform("nunique")
    r = base[n > 1].sort_values(["chave", "periodo", "relatorio", "conta", "safra"])
    return r


def atualizar(hoje: dt.date | None = None, ate: str | None = None, workers: int = 6) -> dict:
    """Baixa todos os períodos desde PRIMEIRO_PERIODO até o último publicado e grava só o que é novo ou reapresentado."""
    hoje = hoje or dt.date.today()
    safra = hoje.isoformat()
    base = carregar_base()
    ultimo_conhecido = base["periodo"].max() if not base.empty else C.ULTIMO_LEIAUTE_ANTIGO
    # o último publicado: anda trimestre a trimestre a partir do último conhecido até o primeiro vazio
    fim = ate or ultimo_conhecido
    if not ate:
        while proximo(fim) <= f"{hoje.year}{hoje.month:02d}":
            ok = publicado(proximo(fim))
            if not ok:
                break
            fim = proximo(fim)
    jobs = [(p, r) for p in trimestres(C.PRIMEIRO_PERIODO, fim) for r in C.RELATORIOS]
    with ThreadPoolExecutor(workers) as ex:
        resultados = list(ex.map(lambda a: (a, baixar(*a)), jobs))
    falhas = [f"{p}/rel.{r}" for (p, r), linhas in resultados if linhas is None]
    todas = [x for _, linhas in resultados if linhas for x in linhas]
    novo, alertas = _normalizar(todas)

    if not base.empty:
        ult = _safra(base)
        m = novo.merge(ult[[*CHAVE_CONTA, "valor"]], on=CHAVE_CONTA,
                       how="left", suffixes=("", "_ant"), indicator=True)
        inedito = m["_merge"] == "left_only"
        mudou = (m["_merge"] == "both") & (
            (m["valor"].isna() != m["valor_ant"].isna())
            | ((m["valor"] - m["valor_ant"]).abs() > m["conta"].map(_tolerancia))
        )
        entra = m[inedito | mudou][COLUNAS[:-1]].copy()
        n_rev = int(mudou.sum())
    else:
        entra, n_rev = novo.copy(), 0
    entra["safra"] = safra
    saida = pd.concat([base, entra], ignore_index=True) if not base.empty else entra
    saida = saida.sort_values(["chave", "periodo", "relatorio", "conta", "safra"], key=_ordem_chave, kind="stable")
    C.PASTA_DADOS.mkdir(parents=True, exist_ok=True)
    if len(entra):
        saida[COLUNAS].to_csv(C.BASE_CSV, index=False)
    resumo = {
        "consultado_em": dt.datetime.now().isoformat(timespec="seconds"),
        "ultimo_periodo": fim,
        "linhas_novas": int(len(entra) - n_rev),
        "reapresentadas": n_rev,
        "falhas": falhas,
        "alertas": alertas,
    }
    return resumo


def _ordem_chave(s: pd.Series) -> pd.Series:
    if s.name == "chave":
        return s.map({k: i for i, k in enumerate(C.ORDEM)})
    if s.name == "conta":
        return s.astype(int)
    return s


def gravar_situacao(resumo: dict) -> None:
    C.PASTA_DADOS.mkdir(parents=True, exist_ok=True)
    C.SITUACAO_JSON.write_text(json.dumps(resumo, ensure_ascii=False, indent=1), encoding="utf-8")


def ler_situacao() -> dict:
    try:
        return json.loads(C.SITUACAO_JSON.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
