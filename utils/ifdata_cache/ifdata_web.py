"""Leitura dos arquivos públicos que alimentam o site IF.data (dez/2000 a 2030).

Backend explícito para manutenção da API Olinda. Usa os valores brutos do
BCB, em R$ / decimal, antes da formatação em milhares e percentuais do site.
Não executa JavaScript nem aplica as imputações visuais do site; o único filtro de
relatório aceito é o de cadastro (`if (cad.cN == V) { return 0; } else { return 1; }`),
que o site usa no Passivo prudencial até 2024 para esconder linhas.
"""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re

import pandas as pd
import requests

BASE_URL = "https://www3.bcb.gov.br/ifdata/rest"
# O site separa o catálogo em dois arquivos: até 2024 e de 2025 em diante.
CATALOGOS = (("2000", "2024", "relatorios2000a2024"), ("2025", "2030", "relatorios2025a2030"))
FILTRO_CADASTRO = re.compile(
    r"if\s*\(\s*cad\.(c\d+)\s*==\s*'?([^)'\s]*)'?\s*\)\s*\{\s*return 0;\s*\}\s*"
    r"else\s*\{\s*return 1;\s*\}")
SELECTORS = {1: 1009, 2: 1005, 3: 1006}
REPORTS = {
    1: "Resumo", 2: "Ativo", 3: "Passivo", 4: "Demonstração de Resultado",
    5: "Informações de Capital",
    11: "Carteira de crédito ativa Pessoa Física - modalidade e prazo de vencimento",
    13: "Carteira de crédito ativa Pessoa Jurídica - modalidade e prazo de vencimento",
    16: "Carteira de crédito ativa - por carteiras de instrumentos financeiros",
}


def _leaves(columns):
    for column in columns:
        if column.get("sc"):
            yield from _leaves(column["sc"])
        else:
            yield column


class IFDataWeb:
    def __init__(self, periodo: str, root: Path):
        if not re.fullmatch(r"(?:20[0-2]\d|2030)(?:03|06|09|12)", str(periodo)):
            raise ValueError("Backend IF.data web suporta trimestres de 2000 a 2030")
        self.periodo = str(periodo)
        self.root = Path(root) / self.periodo
        self.root.mkdir(parents=True, exist_ok=True)
        self.sources = {}
        nome = next(n for inicio, fim, n in CATALOGOS if inicio <= self.periodo[:4] <= fim)
        arquivo = f"{nome}.json"
        existente = (self.root / arquivo).exists()
        catalog = self._read(arquivo, f"{BASE_URL}/{nome}")
        matches = [item for item in catalog if str(item.get("dt")) == self.periodo]
        # Uma consulta anterior à divulgação pode ter guardado um catálogo defasado.
        if existente and not matches:
            catalog = self._read(arquivo, f"{BASE_URL}/{nome}", refresh=True)
            matches = [item for item in catalog if str(item.get("dt")) == self.periodo]
        if len(matches) != 1:
            raise ValueError(f"Competência {periodo} não publicada no catálogo IF.data")
        self.catalog = matches[0]
        self.files = {Path(item["f"]).name: item for item in self.catalog["files"]}
        self.info = {item["id"]: item for item in self._file(f"info{periodo}.json")}
        self._cadastros = {}
        self._areas = {}

    def _read(self, name, url, params=None, *, refresh=False):
        path = self.root / name
        if refresh or not path.exists():
            response = requests.get(url, params=params, timeout=(15, 90))
            response.raise_for_status()
            response.json()  # Não persistir páginas de erro como fonte.
            temp = path.with_suffix(path.suffix + ".tmp")
            temp.write_bytes(response.content)
            temp.replace(path)
        content = path.read_bytes()
        payload = json.loads(content)
        self.sources[name] = {
            "url": requests.Request("GET", url, params=params).prepare().url,
            "sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content),
        }
        (self.root / "sources.json").write_text(json.dumps({
            "periodo": self.periodo, "source": "ifdata_web", "unit": "R$; ratios in decimal",
            "verified_at_utc": datetime.now(timezone.utc).isoformat(), "files": self.sources,
        }, ensure_ascii=False, indent=2) + "\n")
        return payload

    def _file(self, name):
        if name not in self.files:
            raise ValueError(f"Arquivo obrigatório ausente do catálogo: {name}")
        return self._read(name, f"{BASE_URL}/arquivos", {"nomeArquivo": self.files[name]["f"]})

    def cadastro(self, tipo):
        selector = SELECTORS[tipo]
        if selector not in self._cadastros:
            rows = self._file(f"cadastro{self.periodo}_{selector}.json")
            if not rows or any(str(row["c1"]) != self.periodo for row in rows):
                raise ValueError("Cadastro vazio ou com competência divergente")
            for row in rows:
                if "c33" not in row:
                    # Leiaute até set/24, sem CodInst (c33) nem perímetro (c34). No cadastro de dez/24, que traz os
                    # dois leiautes, c33 é sempre o fim de c0, e c34 = 4 exatamente quando c0 tem 10 dígitos
                    # (1 + código do conglomerado prudencial). O cadastro financeiro não tem regra equivalente.
                    if selector == SELECTORS[2]:
                        raise ValueError("Cadastro financeiro anterior a dez/24 não suportado pelo backend web")
                    row["c33"] = str(row["c0"]).zfill(8)[-8:]
                    row["c34"] = "4" if selector == SELECTORS[1] and len(str(row["c0"])) == 10 else "1"
                # Arquivos históricos codificam o conglomerado sem C.
                # c34=4/5 identifica o perímetro prudencial/financeiro; c0 preserva a chave
                # interna de leitura dos valores e nunca é substituído.
                if row.get("c34") in {"4", "5"} and re.fullmatch(r"0\d{7}", row["c33"]):
                    row["c33"] = "C" + row["c33"][1:]
            codes = [row["c33"] for row in rows]
            if len(set(codes)) != len(codes) or any(not re.fullmatch(r"(?:\d{8}|C\d{7})", code) for code in codes):
                raise ValueError("CodInst ausente, duplicado ou inválido no cadastro IF.data")
            self._cadastros[selector] = rows
        return self._cadastros[selector]

    def cadastro_frame(self, tipo=None):
        # O cadastro geral mantém o perímetro prudencial e o individual.
        # O financeiro é consultado separadamente: pode compartilhar CodInst
        # com o prudencial e apresentar outro nome oficial.
        selectors = (1, 3) if tipo is None else (tipo,)
        rows = [{"CodInst": row["c33"], "NomeInstituicao": row["c2"]}
                for kind in selectors
                if f"cadastro{self.periodo}_{SELECTORS[kind]}.json" in self.files
                for row in self.cadastro(kind)]
        data = pd.DataFrame(rows).drop_duplicates()
        if data["CodInst"].duplicated().any():
            raise ValueError("Nomes conflitantes entre cadastros IF.data para o mesmo CodInst")
        return data

    def _area(self, number):
        if number not in self._areas:
            payload = self._file(f"dados{self.periodo}_{number}.json")
            if payload.get("id") != number:
                raise ValueError("Área IF.data diferente da solicitada")
            values = {}
            for entity in payload["values"]:
                for cell in entity["v"]:
                    key = (str(entity["e"]), int(cell["i"]))
                    if key in values:
                        raise ValueError("Chave entidade/conta duplicada no arquivo IF.data")
                    values[key] = cell["v"]
            self._areas[number] = values
        return self._areas[number]

    def valores(self, relatorio: int, tipo: int):
        name, selector = REPORTS[relatorio], SELECTORS[tipo]
        # Os catálogos antigos trazem nomes com espaço no fim ("Resumo ").
        reports = [item["trel"] for item in self.catalog["files"]
                   if str(item.get("trel", {}).get("n", "")).strip() == name
                   and {"id": selector} in item["trel"].get("s", [])]
        if len(reports) != 1:
            raise ValueError("Relatório/perímetro ausente ou ambíguo")
        entities = self.cadastro(tipo)
        if reports[0].get("fx"):
            regra = FILTRO_CADASTRO.fullmatch(reports[0]["fx"].strip())
            if not regra:
                raise ValueError("Relatório com filtro não suportado")
            campo, oculto = regra.groups()
            entities = [e for e in entities if str(e.get(campo)) != oculto]
        rows = []
        for column in _leaves(reports[0]["c"]):
            info = self.info[column["ifd"]]
            if info.get("ty") != 1 or info["td"] not in (1, 3):
                continue
            # O cadastro marca alguns rótulos textuais (ex.: conglomerado) como
            # numéricos. Apenas as contagens de agências/postos são medidas.
            if info["td"] == 1 and info["lid"] not in (16, 17):
                continue
            values = self._area(info["a"]) if info["td"] == 3 else None
            for entity in entities:
                value = (values.get((entity["c0"], info["lid"])) if values is not None
                         else entity.get(f"c{info['lid']}"))
                # Omitir célula ausente impede o pivot histórico de convertê-la em zero.
                if value is None or value == "":
                    continue
                number = float(value)
                rows.append({
                    "TipoInstituicao": tipo, "CodInst": entity["c33"], "AnoMes": self.periodo,
                    "NomeRelatorio": name, "NumeroRelatorio": str(relatorio), "Grupo": None,
                    "Conta": str(info["lid"]), "NomeColuna": info["n"],
                    "DescricaoColuna": info["d"], "Saldo": number,
                })
        data = pd.DataFrame(rows)
        if data.empty or data.duplicated(["CodInst", "Conta", "NomeColuna"]).any():
            raise ValueError("Relatório IF.data vazio ou com contas duplicadas")
        return data


@lru_cache(maxsize=1)
def get_web_source(periodo: str):
    root = Path(os.getenv("TOMACONTA_IFDATA_WEB_DIR") or
                Path(__file__).resolve().parents[2] / "data/cache/bcb_ifdata_web")
    return IFDataWeb(periodo, root)
