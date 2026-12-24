# Grandes Bancos

Tela que compara os maiores bancos pelo que cada um divulga no próprio site de relações com
investidores (RI): máscara de resultado, rentabilidade, capital, inadimplência, cobertura, custo de
crédito, carteira e guidance. Cobre Itaú, Bradesco, Santander, Banco do Brasil, Caixa, Nubank e BTG
Pactual, do 4T25 em diante (o BTG e o Nubank trazem histórico mais longo na própria planilha). Para o
painel de crédito, os quatro maiores têm também o acervo de 3T22 a 3T25.

Até dez/26 isto era um repositório à parte (`abalroar/gdes-bancos`). Veio para cá para morar no
mesmo repositório, na mesma ferramenta e no mesmo esquema de pastas das bases do BC, mas como
**módulo separável**: o tombamento pode levar só a parte de dados públicos do BC e ligar esta tela
depois, sem mexer no resto.

## Onde está cada coisa

| Caminho | O que é |
| --- | --- |
| `grandes_bancos/gdes/` | O motor (cerca de 3,4 mil linhas, sem IA): listagem e download dos RIs, leitura de planilha e PDF, âncora, conferência, base de safras, exportação para Excel e PowerPoint |
| `grandes_bancos/gdes/caminhos.py` | O único lugar com caminhos de disco (ver "Pastas e variáveis") |
| `grandes_bancos/config/` | Uma regra por número e por banco (`bancos/<banco>.yaml`), plataformas de RI (`fontes.yaml`), guidance, correções manuais e bancos em reserva |
| `grandes_bancos/requirements.txt` | Dependências do robô (inclui `pdfplumber`, que a tela não usa) |
| `data/bundled/grandes_bancos/` | A base publicada, versionada no Git: `base.csv` (cerca de 0,7 MB), `revisoes.csv`, `situacao.json`, `avisos.json/md`, `erros.txt`, `ultima_verificacao.txt` |
| `data/cache/grandes_bancos/raw/` | PDFs e planilhas baixados (cerca de 200 MB por ano), fora do Git; no Actions, ficam no cache do runner |
| `tabs/grandes_bancos.py` | A tela. Única ponte entre o TomaConta e o motor |
| `.github/workflows/grandes_bancos.yml` | O robô agendado |
| `tests/grandes_bancos/` | Regressão sobre os arquivos baixados, âncora, identidades, agenda, abertura de todas as vistas, fronteira do módulo e conferência do painel de crédito com o slide de referência |

## Como o dado chega à tela

```text
 sites de RI (API JSON da MZ Group e da Solutions IR)
      │  listagem de arquivos por banco e ano
      ▼
 robô  python -m grandes_bancos.gdes atualizar          (GitHub Actions; fora do Streamlit)
      │  baixa o que é novo ou republicado  → data/cache/grandes_bancos/raw/<banco>/<trimestre>/
      │  lê planilha (openpyxl) e PDF (pdfplumber), âncora pelo histórico, confere identidades
      ▼
 data/bundled/grandes_bancos/base.csv   (PR do ramo robo/grandes-bancos, mesclado pelo robô; o Streamlit Cloud pega no merge)
      ▼
 tabs/grandes_bancos.py   lê a base (cache por data do arquivo) e monta tabelas, gráficos, Excel e PowerPoint
```

A regra é a mesma do resto do app: **a extração pesada acontece fora da tela.** Ler um relatório
de resultado em PDF leva segundos e pede algumas centenas de MB de memória; sete bancos com quatro
arquivos cada, no servidor de 2 GB do Streamlit Cloud, competiriam com as outras telas e com outros
usuários, e o disco do Streamlit Cloud se apaga a cada reinício. A tela só lê o CSV pronto: a
primeira carga, módulos incluídos, chega a cerca de 25 MB e leva menos de 1 s, e o objeto é
compartilhado entre usuários (`st.cache_resource`).

## Atualização automática, em três camadas

1. **Agenda** (`grandes_bancos/gdes/agenda.py`, só biblioteca padrão). O workflow dispara em dia
   útil às 8h e às 20h30 de Brasília. A agenda decide se vale consultar os sites: um banco fica
   *devido* 20 dias depois do fim do trimestre e continua devido até divulgar; depois de 100 dias,
   vira aviso de atraso. Fora disso, só a varredura de segunda-feira, que pega arquivo republicado.
   Fora da temporada a rodada termina em segundos, antes de instalar dependências.
2. **Checagem a cada acesso.** A tela consulta a listagem de arquivos dos sete RIs (as mesmas APIs
   do robô, cerca de 2 s no total) no máximo uma vez por hora, em cache compartilhado entre os
   usuários. Se um banco publicou trimestre que a base ainda não tem, a tela avisa ("Itaú publicou
   o 4T26 em 05/02…") e, havendo token, **dispara o robô na hora** (`workflow_dispatch`). O mesmo
   trimestre novo não dispara de novo por 6 horas; o workflow tem `concurrency`, então dois
   disparos nunca rodam juntos. A base nova entra sozinha em cerca de 15 minutos.
3. **Botão "Atualizar agora"** em Fontes e atualização, para rodar fora de hora (por exemplo,
   depois de corrigir uma regra). Sem token, a tela mostra o link do workflow no GitHub.

Por que não baixar e ler os arquivos no próprio acesso, como foi pedido de início: além da memória
e do disco efêmero, o primeiro usuário depois da divulgação ficaria minutos esperando, dois usuários
ao mesmo tempo leriam os mesmos PDFs, e uma falha de leitura apareceria na tela em vez de virar um
aviso para quem mantém. A checagem no acesso dá o mesmo efeito prático (o trimestre entra no dia da
divulgação, sem ninguém apertar botão), com o trabalho pesado num lugar só.

## Como cada número é lido

O motor é determinístico: nenhum número passa por modelo de linguagem.

- **Listagem e download** (`fetch.py`). Seis bancos usam a plataforma da MZ Group
  (`POST apicatalog.mziq.com/filemanager/company/{id}/filter/categories/year/meta`); o BTG usa a
  Solutions IR (`GET api.solutions-ir.com/v2/files/{empresa}`). Cada arquivo baixado ganha um
  `.meta.json` com SHA-256, link e data de publicação. Link ou data diferente do que já temos conta
  como **republicado**: baixa de novo e guarda o anterior no histórico.
- **Planilha** (`planilha.py`). Um "Ctrl+F": aba e rótulo da linha por expressão regular; o
  cabeçalho de períodos é reconhecido em qualquer grafia (3T26, 3Q26, set/26, datas, anos, 9M26).
  Planilha que só traz acumulado do ano vira trimestre por diferença.
- **PDF** (`pdftexto.py`, `pdfgrafico.py`). Texto com leiaute preservado (o `.txt` fica em cache ao
  lado do PDF), rótulo da linha mais os números, com conserto de espaçamento. Números que só existem
  em gráfico são lidos pelas palavras e cores do PDF: eixo, coluna pela posição e série pela cor.
- **Âncora** (`ancora.py`). Se a regra não acha (o banco renomeou a linha ou a aba), procura a
  linha cujos trimestres anteriores batem com a base (pelo menos 3 em planilha, 2 em PDF, candidato
  único). Acha o número e marca a regra para ajuste.
- **Correção manual** (`config/manual.yaml`), último recurso, sempre com a origem anotada.
- **Base de safras** (`extrair.py`). Cada número guarda o trimestre do arquivo de onde saiu. A
  visão *revisada* usa a planilha mais recente (com as reapresentações); a *original*, o número
  como foi divulgado na época.
- **Conferência** (`conferir.py`). Resultado antes de IR calculado × divulgado, ROE calculado ×
  divulgado, soma dos segmentos × carteira total, as identidades próprias de cada banco no YAML,
  saltos fora do padrão e erro de escala (×1.000). O que não fecha vai para `situacao.json` (tela
  Fontes e atualização) e para `avisos.json`, que o workflow transforma em issues com o rótulo
  `gdes-aviso`, abertas e fechadas sozinhas.

## Painel de crédito e o histórico antes da Res. CMN 4.966

Vista **Inadimplência → Painel de crédito**: quatro quadros (carteira renegociada em barras empilhadas, NPL acima
de 90 dias de PF e de PMEs, custo de crédito sobre o produto bancário e cobertura do NPL acima de 90 dias)
para os bancos escolhidos, com banco em foco (padrão Bradesco), trimestre final (padrão o mais novo da base),
janela de 8 a 20 trimestres (padrão 12) e números revisados ou como divulgados. A tabela embaixo traz os
valores brutos; `N/D` onde o banco não divulga. Excel com os quatro gráficos nativos e uma aba larga por
métrica; PowerPoint com um slide 2×2.

- **Metadados num lugar só** (`gdes/painel.py`, `METRICAS`): unidade, casas, tipo de variação (% ou p.p.),
  definição em uma frase, eixo de referência e de onde sai o número de cada banco. A tela, o Excel e o
  PowerPoint usam a mesma escala de eixo (`painel.escala`).
- **Custo de crédito / PB** é o `cc_pb` da máscara de resultado: numerador e denominador da base, a conta
  feita na hora.
- **Dois critérios.** Até 4T24 os bancos publicavam pelo critério anterior à 4.966; a partir de 1T25, pelo
  novo, e as planilhas passaram a trazer o histórico antigo em abas "descontinuadas". Esses números entram na
  base com o sufixo `_ant` (por exemplo `custo_credito_ant`), valem só até `CORTE_4966` (4T24, em
  `extrair.py`) e o painel junta as duas séries com uma linha tracejada entre 4T24 e 1T25.
- **Acervo.** `config/fontes.yaml`, bloco `acervo`, diz desde quando (`inicio: 3T22`), quais bancos e quais
  tipos de arquivo (planilha e relatório) entram para trás do `inicio` geral. Em cada `bancos/<banco>.yaml`,
  `acervo.itens` traz as regras dos arquivos antigos (`principal` = a mesma regra do item principal;
  `safras: [...]` restringe uma regra a alguns trimestres) e `acervo.depois_do_corte` lista os itens que os
  arquivos de 1T25 a 3T25 trazem pelo critério novo. Falha de leitura no acervo não para a rodada: conta
  como lacuna.
- **O acervo não é baixado de novo.** As rodadas normais baixam do 4T25 em diante; os números do acervo
  seguem da base publicada quando os arquivos não estão no disco. `python -m grandes_bancos.gdes acervo`
  (ou a opção *acervo* do Run workflow) baixa os arquivos antigos e relê tudo, só necessário depois de mudar
  uma regra do acervo (cerca de 400 MB a mais no cache).
- **Conferência.** `tests/grandes_bancos/slide_painel.yaml` guarda os rótulos do slide de referência
  (3T22–2T25) e a tabela de divergências documentadas; `test_painel.py` exige que só essas divergências
  existam, sem ajustar o dado.

**Quando sair o 4T26.** A agenda marca o banco como devido 20 dias depois do fim do trimestre e a tela
dispara o robô quando vê o arquivo no site. O robô baixa os arquivos do 4T26 e as mesmas regras leem tudo,
inclusive a carteira renegociada (gráfico do relatório no Bradesco e no Itaú, planilha no Santander, tabela do
relatório no BB) e a frase de MPME do BB. O acervo vem da base publicada. O PR da base é mesclado sozinho e
o painel passa a terminar no 4T26, com a janela de 12 trimestres andando um trimestre. Nada é manual,
a menos que um banco mude o leiaute: aí a âncora tenta achar o número e o aviso chega como issue.

## Carteira por setor: exposição e ativos problemáticos

A seção **Carteira por setor (empresas)** lê a tabela CRB do Relatório de Pilar 3 de cinco bancos: Itaú, Bradesco, BB, Santander e BTG.
Sete vistas: comparativo entre bancos (o mesmo desenho do comparativo da carteira por produto), panorama, por banco (com os nomes que ele
publica), por setor, evolução por setor, mapa de calor e o que entra na CRB.

- **Porte.** A tabela reúne empresas de todos os portes, porque nenhum banco cruza setor com porte. Por isso a seção não se chama "grandes
  empresas": em set/26, os 14 setores somam R$ 942 bi no Itaú, contra R$ 479 bi na linha Grandes Empresas da carteira por produto.
- **O que o número mede.** Saldo líquido de provisões de empréstimos, títulos de dívida na carteira bancária, garantias prestadas e limites
  que o banco não pode cancelar (Res. BCB 54, art. 11, § 2º). FIDC, CRI, CRA, cotas de fundos, ações e derivativos ficam fora. A tabela
  completa, com o artigo de cada regra, está no bloco `escopo` de `config/crb.yaml` e aparece na vista *O que entra na CRB*.
- **Setores comuns.** Cada banco usa a própria lista. O bloco `setores` do mesmo arquivo diz quais linhas formam cada um dos 14 setores
  corporativos; `outros` traz financeiro, setor público, pessoa física e o que o banco não abre. As seis famílias só agrupam o gráfico.
- **Base.** Em `data/bundled/grandes_bancos`: `crb_setor.csv` (nome original, R$ milhões), `crb_perimetro.csv` (CR1, CR4, SEC1 e OV1 do
  mesmo relatório) e `crb_arquivos.csv` (de onde saiu cada trimestre).
- **Frequência.** Itaú e Bradesco publicam todo trimestre. BB, Santander e BTG publicam uma vez por ano, com data-base de dezembro, em até
  90 dias. O BTG abre por setor desde dez/24. O gráfico de evolução deixa de fora o banco com série mais curta e diz isso no título
  (*ex-BTG*).
- **Robô.** `python -m grandes_bancos.gdes.crb` busca os trimestres que faltam e roda junto com o robô dos resultados. Só entra trimestre em
  que os setores somam o total (tolerância de 0,5%) e em que todo nome está no de-para; nome novo barra o arquivo e vira aviso no log.
  `--todos` relê a série.
- **Itaú.** O robô lê o relatório em PDF. A planilha de anexos, que traz a série desde 2020 já revisada, só sai pela página do site; para
  usá-la: `python -m grandes_bancos.gdes.crb --itau-planilha arquivo.xlsx`. Comparados linha a linha, PDF e planilha são iguais desde
  1T24, com uma exceção: em 2T25 a planilha não fecha com a CR1 dela mesma, e esse trimestre fica com o PDF (regra automática). Em 4T23 a
  planilha traz saldos revistos pelo banco. Antes de 4T23 o texto do PDF não é legível por máquina e a planilha é a única leitura.
- **Quebras.** `problematicos_desde` (até 4T21 era atraso acima de 90 dias), `corte_4966` e `quebras` (nova lista do Bradesco em set/25).
  Variação que atravessa a troca de lista de um banco não inclui esse banco. `alertas` guarda movimentos que parecem reclassificação:
  a variação aparece, com a ressalva embaixo. Os textos seguem o formato "Termo: explicação", com o termo no campo `chave`.
- **PowerPoint.** `slides_setor.py` segue o padrão de comitê do Itaú BBA (título com a conclusão, quadros arredondados, tabela com cabeçalho
  #000512, nada abaixo de 9 pt). O template do banco não fica neste repositório: o espaço do logo e do rodapé sai livre, e a fonte Itau
  Display Pro precisa estar instalada em quem abre o arquivo. As outras seções continuam com o modelo de `exportar.py`.

O IF.data (Relatório 12) deixou de ser usado: cobre só empréstimos, com setores amplos demais e trimestres com saldo sem classificação.

## Números revisados

A vista compara a primeira versão de cada número com a atual e mostra o crescimento em um ano com cada uma. O crescimento exibido
nas demais telas usa sempre a versão revisada nas duas pontas.

## Como a base chega ao main

O `main` só aceita mudança por pull request (regra `padrao` do repositório). O robô grava a base,
e, se algo além da data da consulta mudou, sobe um commit no ramo `robo/grandes-bancos`, abre o PR
e o mescla (squash) na mesma rodada. Rodada que não muda número nenhum não gera PR, para não encher o
histórico de commits só com a data. Para abrir o PR, o robô usa o secret `GDES_ACTIONS_TOKEN`, se
existir; senão, o `GITHUB_TOKEN`, que exige ligar *Settings → Actions → General → Allow GitHub
Actions to create and approve pull requests*.

## Pastas e variáveis

| Nome | Para quê | Padrão |
| --- | --- | --- |
| `GDES_OUT` | Onde o robô grava e a tela lê a base | `data/bundled/grandes_bancos` |
| `GDES_RAW` | Onde ficam os arquivos baixados | `data/cache/grandes_bancos/raw` |
| `GDES_DADOS` | Compatibilidade com o repositório antigo: `<GDES_DADOS>/out` e `<GDES_DADOS>/raw` | não usado |
| `TOMACONTA_GRANDES_BANCOS` | `0` tira a tela do menu | ligada |
| `TOMACONTA_GDES_AUTODISPARO` | `0` mantém o aviso de trimestre novo, mas não dispara o robô | ligado |
| `GDES_ACTIONS_TOKEN` (ou `GITHUB_PAT`, `GH_TOKEN`, `GITHUB_TOKEN`) | Na tela, disparar o workflow: token *fine-grained* com **Actions: read and write**. No Actions, o mesmo token (secret do repositório) abre e mescla o PR da base se tiver também **Contents** e **Pull requests: read and write** | tela: só aviso e link; Actions: `GITHUB_TOKEN` |
| `TOMACONTA_GDES_REPO`, `TOMACONTA_GDES_RAMO` | Repositório e ramo do workflow | `abalroar/tomaconta`, `main` |
| `HTTPS_PROXY` | Rede corporativa | sem proxy |

Domínios que o robô e a checagem da tela precisam alcançar: `apicatalog.mziq.com`, `api.mziq.com`
e os domínios de arquivo que a MZ devolve, `api.solutions-ir.com`, `d169uzu5o4xu1k.cloudfront.net`.

## Tombamento em duas etapas

**Etapa 1, só dados públicos do BC.** Definir `TOMACONTA_GRANDES_BANCOS=0` e não agendar o
workflow `grandes_bancos.yml`. Nada mais muda: o resto do app não importa o motor (o teste
`tests/grandes_bancos/test_fronteira.py` garante), e a pasta pode até ser removida da imagem.

**Etapa 2, grandes bancos.** Ligar a variável e agendar o robô no ambiente do banco. Nada no código
muda; só quem chama:

| Papel | GitHub hoje | AWS |
| --- | --- | --- |
| Relógio | `schedule` do Actions | EventBridge Scheduler, mesmo cron (`cron(0 11,23 ? * MON-FRI *)`, UTC) |
| Execução | runner `ubuntu-latest` | ECS Fargate (tarefa agendada), mesma imagem, `python -m grandes_bancos.gdes atualizar` |
| Arquivos | cache do runner + commit da base | EFS compartilhado com o app (`GDES_OUT` e `GDES_RAW` apontando para ele) ou S3 com `sync` |
| Avisos | issues (`python -m grandes_bancos.gdes.avisos github`) | SNS (`python -m grandes_bancos.gdes.avisos sns --topico <arn>`, com `boto3`) |
| Disparo pela tela | `workflow_dispatch` | trocar `disparar()` em `tabs/grandes_bancos.py` por `ecs.run_task` (ou desligar com `TOMACONTA_GDES_AUTODISPARO=0`) |

A agenda cabe num Lambda (só biblioteca padrão) que só sobe a tarefa quando há banco devido.

## Manutenção

- **Banco mudou o leiaute.** A âncora costuma achar o número e marca a regra; o aviso chega como
  issue. Ajustar o YAML do banco, rodar `python -m grandes_bancos.gdes extrair` e os testes.
- **Banco novo.** `config/reserva/` traz Inter, Banrisul, ABC, PagBank e Banco da Amazônia já
  mapeados; mover o YAML para `config/bancos/` e o bloco de `reserva/fontes.yaml` para `fontes.yaml`.
- **Mudou a leitura de PDF.** Trocar o prefixo da chave de cache no workflow (`gdes-raw2-`), porque
  os `.txt` em cache ficariam velhos.
- **Testes.** `python -m pytest tests/grandes_bancos`. Sem os arquivos baixados ou sem `pdfplumber`,
  a regressão é pulada; com eles (`pip install -r grandes_bancos/requirements.txt` e uma rodada do
  robô), ela reextrai tudo e compara com a base publicada número a número.
