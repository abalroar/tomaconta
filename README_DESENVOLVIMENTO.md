# README de Desenvolvimento

## Atualização portátil e autosserviço

O [manual do autosserviço](docs/autosservico.md) descreve a API, o worker,
a fila persistente e a instalação com armazenamento oficial versionado. A configuração
é opcional; o site atual conserva o modo existente até o serviço ser instalado.
O [contrato do armazenamento](docs/armazenamento-oficial.md) detalha revisões,
integridade, publicação, restauração e backup.

## Checks rápidos antes de merge

Execute o check de unicidade dos rótulos do dispatcher de menu:

```bash
python scripts/check_menu_dispatch_uniqueness.py
```

O comando falha (`exit 1`) quando dois ramos do dispatcher têm a mesma condição, quando um ramo nunca roda porque um ramo anterior só com `menu == "X"` já captura a tela, ou quando `"DRE (Ind. e Congl.)"` ou `"Carteira 4.966"` ficam sem ramo. Uma tela pode ter um ramo por visão (por exemplo `menu == "Carteira 4.966" and carteira_4966_visao == "Estágios (4060)"`). Seletores auxiliares anteriores ao dispatcher não entram nessa contagem.

## Refresh completo de caches via backend (com snapshot/rollback)

Para reconstruir todos os caches em modo substituição (`overwrite`) sem perder a versão antiga:

```bash
python tools/refresh_cache_backend.py \
  --snapshot-label pre-refresh \
  --reason "refresh completo" \
  --ano-inicial 2021 --mes-inicial 03 \
  --ano-final 2025 --mes-final 12 \
  --mensal-inicio 202101 --mensal-fim 202512 \
  --batch-size 4 \
  --retry-max 3
```

- O estado anterior é salvo em `data/cache_versions/<timestamp>_<label>` com `manifest.json`.
- O cache novo aprovado também é salvo em `data/cache_versions/<timestamp>_post-<label>`.
- O resumo da execução fica em `data/cache_versions/last_refresh_manifest.json`.
- Cada execução ganha um manifesto próprio em `data/cache_versions/runs/<run_id>.json`.
- `data/cache_versions/` é operacional e local: snapshots e manifestos de execução não devem ser versionados no Git.
- Em caso de falha, o comando sugere automaticamente o `--restore-snapshot` da versão anterior.

Listar snapshots disponíveis:

```bash
python tools/refresh_cache_backend.py --list-snapshots
```

Rollback para uma versão específica:

```bash
python tools/refresh_cache_backend.py --restore-snapshot 20260330-220000_pre-demo-diretor
```

> Dica: rode esse refresh fora da janela após 22h para reduzir incidência de instituições com nome "IF <código>".
