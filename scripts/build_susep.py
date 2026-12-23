"""Atualiza a base de Seguros (data/bundled/susep) a partir da base completa do SES/Susep.

    python scripts/build_susep.py               lê direto do site da Susep e grava se houver mudança
    python scripts/build_susep.py --verificar   só compara a competência e a versão do arquivo (segundos, sem pandas)
    python scripts/build_susep.py --zip X.zip   usa um BaseCompleta.zip já baixado

A Susep publica um único ZIP (580 MB, 40 arquivos) sem login e sem API. O site aceita leitura por
trechos (HTTP Range), então só os arquivos usados são transferidos e nada fica em disco além do
resultado, cerca de 6 MB. O robô .github/workflows/atualizar_susep.yml roda este script nos dias
úteis; a tela Atualizar base dispara o mesmo robô.

Saídas em R$ correntes, por companhia e mês desde jan/14:
  seguros_cia        prêmio, sinistro, comissão e resseguro por grupo de ramos ("VG" = VGBL)
  seguros_ramo       o mesmo, mercado inteiro, por ramo
  balanco_cia        balanço, DRE (acumulada no ano) e capital, com o plano de contas em CONTAS
  previdencia_cia    contribuições e benefícios de VGBL, PGBL e planos tradicionais
  capitalizacao_cia  receita com títulos de capitalização
  cessoes_cia        prêmio cedido a cada resseguradora
  companhias, ramos  cadastros; meta.json traz competência, versão do ZIP e o que mudou
"""
from __future__ import annotations

import argparse
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

URL = "https://www2.susep.gov.br/download/estatisticas/BaseCompleta.zip"
SAIDA = Path(__file__).resolve().parents[1] / "data" / "bundled" / "susep"
DESDE = 201401  # primeiro ano inteiro com os conceitos atuais de prêmio emitido e sinistro ocorrido
VGBL = {"0994", "1392"}  # planos de acumulação: contam como previdência, não como seguro
TABELAS = ("seguros_cia", "seguros_ramo", "balanco_cia", "previdencia_cia", "capitalizacao_cia", "cessoes_cia",
           "companhias", "ramos")

# Plano de contas (Ses_campos.nuitem) dos quadros vigentes: 22A ativo, 22P passivo e 23 DRE. Cada linha soma
# circulante e não circulante. Resseguradoras locais usam códigos próprios na DRE; as linhas equivalentes ficam juntas.
CONTAS = {
    "ativo_total": (1039,), "disponivel": (356,), "aplicacoes": (1480, 332),
    "creditos_operacoes": (3162, 3165, 6155, 3175, 3179, 3183), "ativos_resseguro": (11142, 11169),
    "titulos_creditos": (1491, 1036), "custos_aquisicao_diferidos": (11160, 11187),
    "despesas_antecipadas": (351, 5503), "outros_valores_bens": (362, 3192), "emprestimos_compulsorios": (3170, 3185),
    "investimentos": (323,), "imobilizado": (1503,), "intangivel": (5920, 1502),
    "passivo_total": (1600,), "contas_pagar": (3205, 3277),
    "debitos_operacionais": (6073, 6088, 6091, 3282, 3287, 3289), "depositos_terceiros": (3224,),
    "outros_debitos": (5660, 6142), "pl": (3333, 6151),
    "prov_seguros": (3228, 3291), "prov_previdencia": (3251, 3306), "prov_capitalizacao": (3268, 3319),
    "prov_resseguro": (6100, 6125), "prov_sspe": (13740, 13745), "prov_vgbl": (11208, 11221),
    "premios_emitidos": (6183, 11259), "contribuicoes_risco": (7220,), "variacao_provisoes": (7139, 6564, 11231, 13753),
    "premios_ganhos": (4027, 6565), "sinistros": (11232, 11260), "resseguro": (11238, 11262),
    "aquisicao": (11237, 11261), "administrativas": (4069, 6569), "tributos": (4070, 6570),
    "outras_operacionais": (6202, 6568),
    "previdencia": (7186, 6238, 6256, 11248, 11249, 11250, 6261),
    "capitalizacao": (4059, 11329, 13582, 11256, 11257),
    "financeiro": (6322, 6571), "patrimonial": (4074, 6572), "operacional": (6331, 6573),
    "ativos_nao_correntes": (11258, 11272), "antes_impostos": (4079, 6575), "imposto_renda": (4081, 6576),
    "contribuicao_social": (4080, 6577), "participacoes": (4083, 6578), "lucro_liquido": (518, 6579),
}
SEGUROS = {
    "premio_emitido2": "premio_emitido", "premio_emitido_cap": "premio_capitalizado", "premio_ganho": "premio_ganho",
    "sinistro_ocorrido": "sinistro", "desp_com": "comissao", "receita_resseguro": "receita_resseguro",
    "despesa_resseguros": "despesa_resseguro",
}


class ErroSusep(RuntimeError):
    """Mensagem pronta para a tela e para o resumo do robô."""


# ------------------------------------------------------------------ leitura do ZIP


def _pedido(metodo: str = "GET", **cabecalhos):
    pedido = urllib.request.Request(URL, method=metodo, headers={"User-Agent": "Mozilla/5.0", **cabecalhos})
    return urllib.request.urlopen(pedido, timeout=60)


class ZipRemoto(io.RawIOBase):
    """O ZIP da Susep como arquivo local: busca em paralelo só os trechos lidos."""

    BLOCO, FIOS = 4 << 20, 6

    def __init__(self):
        try:
            with _pedido("HEAD") as r:
                self.tamanho = int(r.headers["Content-Length"])
                self.versao = {"etag": (r.headers.get("ETag") or "").strip('"'),
                               "publicado": r.headers.get("Last-Modified") or ""}
        except (urllib.error.URLError, OSError, TypeError, ValueError) as exc:
            raise ErroSusep(f"O site da Susep não respondeu ({type(exc).__name__}).") from exc
        self._pos, self._blocos = 0, OrderedDict()
        self._fios = ThreadPoolExecutor(self.FIOS)

    def _baixar(self, inicio: int, fim: int) -> bytes:
        for tentativa in range(5):
            try:
                with _pedido(Range=f"bytes={inicio}-{fim - 1}") as r:
                    if r.status != 206 or (r.headers.get("ETag") or "").strip('"') != self.versao["etag"]:
                        raise ErroSusep("A Susep trocou o arquivo durante a leitura. Tente de novo em alguns minutos.")
                    dados = r.read()
                if len(dados) == fim - inicio:
                    return dados
            except (urllib.error.URLError, OSError):
                pass
            time.sleep(1.5 ** tentativa)
        raise ErroSusep("A conexão com a Susep caiu durante a leitura. A base atual foi mantida.")

    def _bloco(self, k: int) -> bytes:
        ultimo = (self.tamanho - 1) // self.BLOCO
        for i in range(k, min(k + self.FIOS, ultimo) + 1):
            if i not in self._blocos:
                self._blocos[i] = self._fios.submit(self._baixar, i * self.BLOCO,
                                                    min((i + 1) * self.BLOCO, self.tamanho))
        while len(self._blocos) > 3 * self.FIOS:
            self._blocos.popitem(last=False)
        return self._blocos[k].result()

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self._pos

    def seek(self, desvio, origem=0):
        self._pos = desvio + {0: 0, 1: self._pos, 2: self.tamanho}[origem]
        return self._pos

    def read(self, n=-1):
        fim = self.tamanho if n is None or n < 0 else min(self._pos + n, self.tamanho)
        # Trechos curtos (índice e cadastros) dispensam o bloco inteiro.
        if fim - self._pos < 65536 and self._pos // self.BLOCO not in self._blocos:
            dados = self._baixar(self._pos, fim) if fim > self._pos else b""
        else:
            partes, pos = [], self._pos
            while pos < fim:
                k, ini = divmod(pos, self.BLOCO)
                parte = self._bloco(k)[ini:ini + fim - pos]
                partes.append(parte)
                pos += len(parte)
            dados = b"".join(partes)
        self._pos = fim if fim > self._pos else self._pos
        return dados

    def close(self):
        if not self.closed:
            self._fios.shutdown(wait=False, cancel_futures=True)
        super().close()


def _membro(z: zipfile.ZipFile, nome: str) -> str:
    """O nome dos arquivos varia de caixa entre versões do ZIP."""
    nomes = {n.lower(): n for n in z.namelist()}
    if nome.lower() not in nomes:
        raise ErroSusep(f"O arquivo {nome} não veio na base da Susep. O formato mudou e a base atual foi mantida.")
    return nomes[nome.lower()]


def competencia_final(z: zipfile.ZipFile) -> int:
    texto = z.read(_membro(z, "Ses_diversos.csv")).decode("cp1252")
    return int(texto.splitlines()[1].split(";")[1])


def _texto(z: zipfile.ZipFile, nome: str):
    """Cadastros: alguns vêm em UTF-8, outros em cp1252."""
    import pandas as pd

    bruto = z.read(_membro(z, nome))
    try:
        texto = bruto.decode("utf-8")
    except UnicodeDecodeError:
        texto = bruto.decode("cp1252")
    quadro = pd.read_csv(io.StringIO(texto), sep=";", dtype=str).rename(columns=lambda c: c.strip().lower())
    return quadro.apply(lambda s: s.str.strip())


def _tabela(z: zipfile.ZipFile, nome: str, colunas: dict, filtro=None):
    """Lê um CSV grande em lotes e guarda só as colunas e linhas pedidas."""
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.csv as csv

    tipos = {"t": pa.string(), "i": pa.int32(), "f": pa.float64()}
    with z.open(_membro(z, nome)) as bruto:
        cabecalho = bruto.readline().decode("cp1252").strip().split(";")
        real = {c.strip().lower(): c for c in cabecalho}
        faltam = [c for c in colunas if c.lower() not in real]
        if faltam:
            raise ErroSusep(f"{nome} veio sem {', '.join(faltam)}. O formato mudou e a base atual foi mantida.")
        leitor = csv.open_csv(
            bruto, read_options=csv.ReadOptions(column_names=cabecalho, encoding="cp1252", block_size=16 << 20),
            parse_options=csv.ParseOptions(delimiter=";"),
            convert_options=csv.ConvertOptions(decimal_point=",", include_columns=[real[c.lower()] for c in colunas],
                                               column_types={real[c.lower()]: tipos[t] for c, t in colunas.items()}))
        lotes = []
        for lote in leitor:
            quadro = pa.Table.from_batches([lote]).rename_columns(list(colunas))
            for i, (coluna, tipo) in enumerate(colunas.items()):
                if tipo == "t":
                    quadro = quadro.set_column(i, coluna, pc.utf8_trim_whitespace(quadro[coluna]))
            quadro = quadro.filter(pc.greater_equal(quadro["damesano"], DESDE))
            lotes.append(quadro.filter(filtro(quadro, pc)) if filtro else quadro)
    return pa.concat_tables(lotes).to_pandas()


# ------------------------------------------------------------------ tabelas


def _reais(quadro):
    """Centavos não mudam nenhum indicador e dobram o tamanho do arquivo."""
    numericas = quadro.select_dtypes("float").columns
    return quadro.assign(**{c: quadro[c].round(0) + 0.0 for c in numericas}).reset_index(drop=True)


def cadastros(z: zipfile.ZipFile):
    companhias = _texto(z, "Ses_cias.csv")[["coenti", "noenti"]].drop_duplicates("coenti")
    grupos = _texto(z, "Ses_grupos_economicos.csv")
    grupos = grupos[grupos["damesano"].fillna("").str.isdigit()].sort_values("damesano")
    atual = grupos.drop_duplicates("coenti", keep="last")[["coenti", "cogrupo", "nogrupo", "damesano"]]
    companhias = companhias.merge(atual.rename(columns={"damesano": "grupo_em"}), on="coenti", how="left")
    # "Independente" e "Outros grupos" não são grupos: no ranking a companhia vale por si.
    sem_grupo = companhias["nogrupo"].isna() | companhias["nogrupo"].str.upper().isin(["", "INDEPENDENTE", "OUTROS GRUPOS"])
    companhias["grupo"] = companhias["nogrupo"].where(~sem_grupo, companhias["noenti"])

    ramos = _texto(z, "Ses_ramos.csv")[["coramo", "noramo"]].drop_duplicates("coramo")
    nomes = _texto(z, "ses_gruposramos.csv").rename(columns={"gracodigo": "grupo_ramo", "granome": "nome_grupo"})
    ramos["grupo_ramo"] = ramos["coramo"].str[:2]
    return companhias, ramos.merge(nomes[["grupo_ramo", "nome_grupo"]], on="grupo_ramo", how="left")


def seguros(z: zipfile.ZipFile):
    quadro = _tabela(z, "Ses_seguros.csv", {"damesano": "i", "coenti": "t", "coramo": "t", **dict.fromkeys(SEGUROS, "f")})
    quadro = quadro.rename(columns=SEGUROS)
    quadro["grupo_ramo"] = quadro["coramo"].str[:2].where(~quadro["coramo"].isin(VGBL), "VG")
    valores = list(SEGUROS.values())
    ramo = quadro.groupby(["damesano", "coramo", "grupo_ramo"], as_index=False)[valores].sum()
    cia = quadro.groupby(["damesano", "coenti", "grupo_ramo"], as_index=False)[valores].sum()
    return tuple(_reais(q[(q[valores] != 0).any(axis=1)]) for q in (cia, ramo))


def conciliar_margens(margens):
    """Preserva por campo os valores em que os registros da mesma competência concordam."""
    grupos = margens.groupby(["damesano", "coenti"], sort=False)
    return grupos.first().where(grupos.nunique() == 1).reset_index()


def balanco(z: zipfile.ZipFile):
    import pyarrow as pa

    linha = {codigo: nome for nome, codigos in CONTAS.items() for codigo in codigos}
    codigos = pa.array(list(linha), pa.int32())
    quadro = _tabela(z, "SES_Balanco.csv", {"coenti": "t", "damesano": "i", "cmpid": "i", "valor": "f", "quadro": "t"},
                     lambda q, pc: pc.and_(pc.is_in(q["cmpid"], codigos), pc.is_in(q["quadro"], pa.array(["22A", "22P", "23"]))))
    quadro["conta"] = quadro["cmpid"].map(linha)
    largo = quadro.groupby(["damesano", "coenti", "conta"])["valor"].sum(min_count=1).unstack("conta")
    largo = largo.reindex(columns=list(CONTAS)).reset_index()
    margens = _tabela(z, "Ses_pl_margem.csv", {"coenti": "t", "damesano": "i", "NovoPla": "f", "CMR": "f"})
    margens = conciliar_margens(margens.rename(columns={"NovoPla": "pla", "CMR": "cmr"}))
    largo = largo.merge(margens, on=["damesano", "coenti"], how="outer", validate="one_to_one")
    return _reais(largo.sort_values(["damesano", "coenti"]))


def movimentos(z: zipfile.ZipFile):
    previdencia = _tabela(z, "Ses_Contrib_Benef.csv", {"damesano": "i", "coenti": "t", "tipoProd": "t", "contrib": "f", "benef": "f"})
    previdencia = previdencia.rename(columns={"tipoProd": "produto", "contrib": "contribuicao", "benef": "beneficio"})
    capitalizacao = _tabela(z, "Ses_Dados_Cap.csv", {"damesano": "i", "coenti": "t", "receitasCap": "f"})
    capitalizacao = capitalizacao.rename(columns={"receitasCap": "receita"})
    cessoes = _tabela(z, "Ses_Cessoes_Recebidas.csv", {
        "damesano": "i", "coenti": "t", "tipo_cessao": "t", "cessao": "f", "recuperacao": "f", "comissao": "f"})
    cessoes = cessoes.rename(columns={"tipo_cessao": "tipo"})
    saida = []
    for quadro, chaves in ((previdencia, ["damesano", "coenti", "produto"]), (capitalizacao, ["damesano", "coenti"]),
                           (cessoes, ["damesano", "coenti", "tipo"])):
        soma = quadro.groupby(chaves, as_index=False).sum()
        saida.append(_reais(soma[(soma.drop(columns=chaves) != 0).any(axis=1)]))
    return saida


def montar(z: zipfile.ZipFile, avisar=print) -> dict:
    fim = competencia_final(z)
    avisar(f"Susep com dados até {fim % 100:02d}/{fim // 100}")
    companhias, ramos = cadastros(z)
    cia, ramo = seguros(z)
    avisar("Prêmios e sinistros lidos")
    contas = balanco(z)
    avisar("Balanços e DRE lidos")
    previdencia, capitalizacao, cessoes = movimentos(z)
    avisar("Previdência, capitalização e resseguro lidos")
    quadros = dict(zip(TABELAS, (cia, ramo, contas, previdencia, capitalizacao, cessoes, companhias, ramos)))
    for nome, quadro in quadros.items():
        if "damesano" in quadro:
            quadros[nome] = quadro[quadro["damesano"] <= fim].reset_index(drop=True)
    return {**quadros, "competencia": fim}


# ------------------------------------------------------------------ conferência


def _premio_anual(cia) -> dict:
    base = cia[cia["grupo_ramo"] != "VG"]
    soma = (base["premio_emitido"] + base["premio_capitalizado"]).groupby(base["damesano"] // 100).sum()
    return {int(ano): float(valor) for ano, valor in soma.items()}


def conferir(novo: dict, anterior: dict | None, *, aceitar_revisao: bool = False) -> dict:
    """Barra uma carga incompleta e resume o que mudou. Devolve o texto para a tela e o meta.json."""
    fim, problemas = novo["competencia"], []
    meses = {a * 100 + m for a in range(DESDE // 100, fim // 100 + 1) for m in range(1, 13) if a * 100 + m <= fim}
    for nome in TABELAS[:-2]:
        # As cessões só existem a partir de 2015; nas demais, a série começa em DESDE.
        esperados = {m for m in meses if m >= 201501} if nome == "cessoes_cia" else meses
        faltam = sorted(esperados - set(novo[nome]["damesano"]))
        if faltam:
            problemas.append(f"{nome} sem {len(faltam)} mês(es), o primeiro {faltam[0]}")
    contas = novo["balanco_cia"].dropna(subset=["ativo_total"])
    por_mes = contas.groupby("damesano").size()
    if len(por_mes) > 1 and por_mes.iloc[-1] < .8 * por_mes.iloc[-2]:
        problemas.append(f"só {por_mes.iloc[-1]} companhias entregaram o balanço do último mês, contra {por_mes.iloc[-2]} no anterior")
    # A própria Susep publica alguns balanços com diferença pequena; o que barra é o mercado não fechar.
    mercado = contas.groupby("damesano")[["ativo_total", "passivo_total"]].sum()
    if ((mercado["ativo_total"] / mercado["passivo_total"] - 1).abs() > .002).any():
        problemas.append("o ativo do mercado não fecha com o passivo")
    premios, revisoes = _premio_anual(novo["seguros_cia"]), []
    if anterior:
        if fim < anterior["competencia"]:
            problemas.append(f"a base da Susep voltou para {fim}")
        antes = _premio_anual(anterior["seguros_cia"])
        for ano in sorted(antes):
            if ano < anterior["competencia"] // 100 and antes[ano]:
                variacao = premios.get(ano, 0) / antes[ano] - 1
                if abs(variacao) >= 5e-4:
                    revisoes.append({"ano": ano, "antes": antes[ano], "depois": premios.get(ano, 0.0)})
                if abs(variacao) > .02 and not aceitar_revisao:
                    problemas.append(f"o prêmio de {ano} mudou {variacao:+.1%}".replace(".", ","))
    if problemas:
        raise ErroSusep("A base nova não passou na conferência e a atual foi mantida: " + "; ".join(problemas) + ".")
    return {"competencia_anterior": anterior["competencia"] if anterior else None, "revisoes": revisoes,
            "companhias_ultimo_mes": int(por_mes.iloc[-1])}


def ler(pasta: Path = SAIDA) -> dict | None:
    import pandas as pd

    try:
        meta = json.loads((pasta / "meta.json").read_text(encoding="utf-8"))
        return {**{nome: pd.read_parquet(pasta / f"{nome}.parquet") for nome in TABELAS}, "meta": meta,
                "competencia": int(meta["competencia_final"])}
    except (OSError, KeyError, ValueError):
        return None


def _iguais(novo: dict, anterior: dict) -> bool:
    from pandas.testing import assert_frame_equal

    try:
        for nome in TABELAS:
            assert_frame_equal(novo[nome], anterior[nome], check_dtype=False, check_exact=True)
    except AssertionError:
        return False
    return True


def gravar(novo: dict, meta: dict, pasta: Path = SAIDA) -> None:
    """Grava tudo ao lado e só então troca os arquivos; o meta.json, que versiona a tela, entra por último."""
    pasta.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=pasta.parent, prefix=".susep-") as provisoria:
        provisoria = Path(provisoria)
        for nome in TABELAS:
            novo[nome].to_parquet(provisoria / f"{nome}.parquet", index=False, compression="zstd", compression_level=19)
        (provisoria / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for nome in [f"{t}.parquet" for t in TABELAS] + ["meta.json"]:
            os.replace(provisoria / nome, pasta / nome)


# ------------------------------------------------------------------ operação


def verificar(pasta: Path = SAIDA) -> dict:
    """Compara o site com a base em uso sem baixar os dados. Usa só a biblioteca padrão."""
    try:
        em_uso = json.loads((pasta / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        em_uso = {}
    with ZipRemoto() as remoto, zipfile.ZipFile(remoto) as z:
        site = {"competencia": competencia_final(z), **remoto.versao}
    return {"em_uso": em_uso.get("competencia_final"), "site": site,
            "mes_novo": site["competencia"] > int(em_uso.get("competencia_final") or 0),
            "arquivo_novo": site["etag"] != em_uso.get("etag")}


def atualizar(origem: Path | None = None, pasta: Path = SAIDA, *, aceitar_revisao: bool = False, avisar=print) -> dict:
    """Lê, confere e grava. ``status``: 'atualizada', 'igual' (nada mudou) — ou ErroSusep, com a base atual intacta."""
    arquivo = open(origem, "rb") if origem else ZipRemoto()
    try:
        with arquivo, zipfile.ZipFile(arquivo) as z:
            novo = montar(z, avisar)
            versao = getattr(arquivo, "versao", {"etag": "", "publicado": ""})
    except zipfile.BadZipFile as exc:
        raise ErroSusep("O arquivo recebido da Susep está incompleto. A base atual foi mantida.") from exc
    anterior = ler(pasta)
    resumo = conferir(novo, anterior, aceitar_revisao=aceitar_revisao)
    if anterior and _iguais(novo, anterior):
        avisar("Nenhum número mudou")
        return {"status": "igual", "competencia": novo["competencia"], **resumo}
    meta = {"fonte": URL, "competencia_final": novo["competencia"], "desde": DESDE, **versao,
            "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"), **resumo,
            "linhas": {nome: len(novo[nome]) for nome in TABELAS}}
    gravar(novo, meta, pasta)
    avisar(f"Base gravada em {pasta}")
    return {"status": "atualizada", "competencia": novo["competencia"], **resumo}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Atualiza a base de Seguros (SES/Susep)")
    ap.add_argument("--zip", type=Path, help="BaseCompleta.zip já baixado; sem ele, lê direto do site")
    ap.add_argument("--saida", type=Path, default=SAIDA)
    ap.add_argument("--verificar", action="store_true", help="só informa se há base nova")
    ap.add_argument("--aceitar-revisao", action="store_true",
                    help="grava mesmo que a Susep tenha revisado um ano fechado em mais de 2%%")
    a = ap.parse_args(argv)
    try:
        if a.verificar:
            estado = verificar(a.saida)
            print(json.dumps(estado, ensure_ascii=False))
            if os.environ.get("GITHUB_OUTPUT"):
                with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
                    print(f"rodar={str(estado['mes_novo'] or estado['arquivo_novo']).lower()}", file=f)
            return 0
        print(json.dumps(atualizar(a.zip, a.saida, aceitar_revisao=a.aceitar_revisao), ensure_ascii=False))
        return 0
    except ErroSusep as exc:
        print(f"::error::{exc}" if os.environ.get("GITHUB_ACTIONS") else f"ERRO: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
