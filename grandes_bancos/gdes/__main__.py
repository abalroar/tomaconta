"""python -m grandes_bancos.gdes [atualizar|acervo|extrair|saidas|agenda]

atualizar [--todos] [--acervo]
                     agenda decide quais bancos consultar hoje (--todos ignora a agenda); baixa o que for novo ou
                     republicado, extrai, confere e regenera as saídas. Sem nada novo, não escreve nada.
                     --acervo também baixa os arquivos antigos do painel de crédito (config/fontes.yaml, `acervo`)
acervo               baixa só o acervo (planilha e relatório desde acervo.inicio) e refaz a base
extrair              relê os arquivos já baixados em data/cache/grandes_bancos/raw, confere e regenera as saídas
saidas               só regenera Excel e painel a partir de data/bundled/grandes_bancos/base.csv
agenda               mostra quais bancos seriam consultados hoje e por quê
(conferência contra a planilha manual: python -m grandes_bancos.gdes.validar)

O núcleo não sabe onde roda: lê e grava nas pastas de caminhos.py (OUT, RAW). Quem roda (GitHub Actions, ECS na AWS)
cuida de trazer e levar os arquivos e de mandar os avisos de OUT/avisos.json (ver docs/grandes_bancos.md).
"""
import datetime as dt
import sys

import yaml

from . import agenda, conferir, extrair, fetch, guidance, saida_excel, saida_html
from .periodo import ordem


def baixar_novos(bancos: list[str], acervo: bool = False) -> tuple[int, dict]:
    """Baixa o que é novo ou foi republicado, do trimestre `inicio` (config/fontes.yaml) até hoje.
    Com `acervo`, os bancos de `acervo.bancos` começam em `acervo.inicio`, só com os tipos de `acervo.tipos`.
    Um banco com site fora do ar não para os outros: a falha vai para a situação do banco."""
    cfg = yaml.safe_load((extrair.CFG / "fontes.yaml").read_text())
    inicio, ac = cfg.get("inicio", "4T25"), cfg.get("acervo") or {}
    n, falhas = 0, {}
    for banco in bancos:
        desde = ac.get("inicio", inicio) if acervo and banco in (ac.get("bancos") or []) else inicio
        try:
            for ano in range(ordem(desde)[0], dt.date.today().year + 1):
                for d in fetch.listar(banco, ano):
                    if ordem(d["periodo"]) < ordem(desde):
                        continue
                    if ordem(d["periodo"]) < ordem(inicio) and d["tipo"] not in (ac.get("tipos") or []):
                        continue
                    motivo = fetch.precisa_baixar(d)
                    if motivo is None:
                        continue
                    print(f"  {motivo}: {banco} {d['periodo']} {d['tipo']} ({d['data']})")
                    fetch.baixar(d, forcar=True)
                    n += 1
        except Exception as e:   # noqa: BLE001 — registra e segue para o próximo banco
            falhas[banco] = f"consulta ao site falhou: {type(e).__name__}: {str(e)[:160]}"
            print(f"  ! {banco}: {falhas[banco]}")
    return n, falhas


def faltando_no_disco(plano: dict | None = None) -> dict:
    """A base é refeita a partir de data/cache/grandes_bancos/raw. Banco cuja última safra da base não está no disco (cache do Actions
    expirado, volume novo na AWS) entra na rodada para baixar de novo; senão ele sumiria da base."""
    ult = agenda.ultimos()
    return {b: "arquivos ausentes no disco (baixar de novo)" for b in fetch.fontes()
            if b not in (plano or {}) and b in ult and ult[b] not in extrair.safras(b)}


def processar(plano: dict | None = None, falhas: dict | None = None) -> None:
    base, erros = extrair.montar_base()
    extrair.gravar(base)
    (extrair.OUT / "erros.txt").write_text("\n".join(erros))
    print(f"{len(base)} registros ({len(extrair.revisoes(base))} revisões), {len(erros)} regra(s) sem resultado")
    sit = conferir.situacao(base, erros, plano, falhas)
    conferir.gravar(sit)
    pend = sum(len([x for x in s["a_conferir"] if x["tipo"] != "salto"]) + len(s["sem_resultado"]) for s in sit["bancos"].values())
    print(f"conferência: {pend} ponto(s) a conferir")
    saidas(base, erros)


def saidas(base=None, erros=None) -> None:
    base = base if base is not None else extrair.ler()
    if erros is None:
        arq = extrair.OUT / "erros.txt"
        erros = arq.read_text().splitlines() if arq.exists() else []
    print("excel ->", saida_excel.gerar(base))
    print("painel ->", saida_html.gerar(base, erros))
    for banco, chave, _, esp, ach in [r for r in guidance.conferir() if r[2] == "MUDOU"]:
        print(f"  ! guidance {banco}/{chave}: yaml={esp} pdf={ach} -> revisar config/guidance.yaml")


def main() -> None:
    acao = sys.argv[1] if len(sys.argv) > 1 else "extrair"
    if acao == "agenda":
        agenda.main()
    elif acao == "acervo":
        cfg = yaml.safe_load((extrair.CFG / "fontes.yaml").read_text()).get("acervo") or {}
        n, falhas = baixar_novos([b for b in cfg.get("bancos") or [] if b in fetch.fontes()], acervo=True)
        print(f"{n} arquivo(s) do acervo baixado(s)")
        processar({b: "acervo do painel de crédito" for b in cfg.get("bancos") or []}, falhas)
    elif acao == "atualizar":
        plano = {b: "consulta manual" for b in fetch.fontes()} if "--todos" in sys.argv else agenda.plano()
        plano |= faltando_no_disco(plano)
        if not plano:
            print("Agenda: nada devido hoje; nenhum site consultado.")
            return
        for b, motivo in plano.items():
            print(f"{b:10} {motivo}")
        n, falhas = baixar_novos([b for b in plano if b in fetch.fontes()], acervo="--acervo" in sys.argv)
        extrair.OUT.mkdir(parents=True, exist_ok=True)   # o app mostra essa data; o commit mantém o agendamento vivo
        (extrair.OUT / "ultima_verificacao.txt").write_text(dt.date.today().isoformat() + "\n")
        print(f"{n} arquivo(s) novo(s) ou republicado(s)")
        if faltando_no_disco():
            sys.exit(f"Base mantida: ainda faltam arquivos no disco de {', '.join(faltando_no_disco())}; "
                     "refazer a base agora tiraria esses bancos. Ver falhas acima.")
        if n or falhas or "--todos" in sys.argv:
            processar(plano, falhas)
    elif acao == "extrair":
        processar()
    elif acao == "saidas":
        saidas()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
