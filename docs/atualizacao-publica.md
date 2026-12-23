# Atualizar base no Streamlit público

A tela fica em **Ajuda e dados → Atualizar Base**. Todas as pessoas podem consultar as datas em uso. A atualização é feita por quem tem acesso à operação. O processamento acontece no GitHub. Pode fechar a página e voltar mais tarde.

## Como atualizar

1. Entre com a senha da equipe. Selecione **Análise financeira** para balanços, DRE, IF.data, capital e carteiras. Para as demais fontes, escolha o nome da base.
2. Clique em **Consultar BCB**. Anote o número do pedido. O site continua mostrando a versão atual. Para retomar, use **Histórico de consultas e publicações → Abrir pedido**.
3. Confira as competências e a quantidade de registros incluídos, alterados e removidos. Havendo revisão de períodos conhecidos, baixe **Comparar registros no Excel** e confira os pares anterior e prévia. No arquivo, N/D indica dado ausente. Um zero é um valor publicado. As unidades são as da fonte.
4. Para deixar a versão em uso como está, escolha **Manter versão atual**. A prévia ainda poderá ser aberta no histórico. Para aplicar a atualização, confirme a revisão quando solicitado e clique em **Publicar … no site**. Essa ação afeta todos os visitantes.
5. Aguarde a confirmação **Versão … em uso**. Se aparecer leitura pendente, use **Conferir leitura no site** após alguns minutos. O GitHub pode levar algum tempo para entregar a nova referência. Abra a tela afetada e confira a data e um indicador de referência. Guarde o comprovante do pedido. Encerre o acesso.

**Exemplo de decisão.** O resumo de crédito pode continuar com a mesma data e a mesma quantidade de registros, mesmo quando a fonte corrige valores anteriores. Confira a série e a unidade no Excel. Em Meios de pagamento, as fontes podem rever um trimestre e incluir um mês na mesma consulta. Onde não há chave única, a planilha mostra as linhas que saíram e entraram.

| O que apareceu | O que fazer |
| --- | --- |
| Sem alteração | Encerrar. Não há pacote a publicar. |
| Faltam segmentos do SCR | Confira os meses excluídos. Só as competências completas entram na prévia. |
| Avisos | Abra as conferências. Veja o tipo e a quantidade de ocorrências antes de decidir. |
| Revisão contábil | Confira as contas e leve o comprovante ao responsável pela regra. A publicação fica bloqueada. |
| Prévia vencida, código alterado ou outra publicação | Faça uma consulta nova. A prévia vale por até 24 horas. |
| Pedido sem resposta | Consulte o histórico antes de clicar de novo. Verifique se o número já aparece no GitHub. |
| GitHub confirmou, leitura pendente | Consulte o pacote e a versão em uso. Repetir o envio não acelera a leitura. |
| Falha de leitura | O site informa se manteve a última versão verificada ou recorreu à base de referência. Acione o mantenedor se persistir. |

## Ativação pelo responsável pelo site

O arquivo [atualizar-base.yml](../.github/workflows/atualizar-base.yml) precisa estar na branch padrão `main` de `abalroar/tomaconta`. Habilite o GitHub Actions e confira se as regras permitem ao job de publicação criar releases, tags `tc-base-*` e atualizar a branch `dados-tomaconta`. Mantenha protegidas a branch principal e as alterações na automação. O fluxo de dados não exige uma alteração na `main`.

**Primeiro teste sem mudar os dados.** No GitHub, em **Actions → Atualizar base → Run workflow**, escolha `main`, `financeiro` e `consultar`. Deixe a confirmação vazia. Confira o resumo e os anexos. A consulta tem permissão somente para ler o conteúdo do repositório. Se for preciso ensaiar com uma fonte menor, use `imobiliario`.

Para liberar os botões na página, adicione os dois nomes abaixo no nível principal de [Settings → Secrets do Streamlit](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management). Preserve as demais configurações. Use um gerenciador de senhas. Nunca copie valores reais para o código, para o Git, para um chamado ou para uma conversa.

| Nome | Configuração |
| --- | --- |
| `TOMACONTA_ADMIN_PASSWORD` | Senha longa, aleatória e exclusiva para os responsáveis. Substitua qualquer senha antiga que tenha aparecido no código, em logs ou em capturas. |
| `TOMACONTA_ACTIONS_TOKEN` | Token de acesso granular de uma conta autorizada, com expiração e acesso somente a `abalroar/tomaconta`. Conceda **Actions → Read and write**. Deixe **Contents** sem escrita. O GitHub inclui leitura de metadados. |

O [disparo pela API do GitHub](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event) requer escrita em Actions. O token fica no servidor e também lê os resultados. Esse escopo abrange as automações do repositório. O cliente limita os pedidos ao fluxo de atualização na `main`. A aba ignora os tokens usados pelo Cockpit e por Grandes Bancos. O trabalho que publica usa a [credencial temporária do GitHub Actions](https://docs.github.com/en/actions/concepts/security/github_token), com escrita em conteúdo e leitura em Actions. Revogue e substitua qualquer credencial exposta. A sessão da tela dura 30 minutos. Há um limite de oito falhas de acesso por minuto por processo.

**Conferência da instalação.** Entre com uma sessão nova, envie somente uma consulta e veja se o pedido aparece no histórico. Compare o número e a prévia com o GitHub. Confira se uma janela anônima mostra as datas e exige a senha para operar pelo site. Para validar a primeira troca real, aprove uma prévia revisada, confira a sequência em uma sessão nova e abra os painéis afetados. Uma senha compartilhada identifica a integração no GitHub. A autoria individual requer identidade própria.

### Se o site ainda estiver sem os dois segredos

Quem já tem [acesso de escrita no GitHub](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow) pode fazer a consulta pelo menu Actions. Quando houver uma prévia pronta, leia os avisos, confira o Excel de revisões quando disponível e copie a confirmação do resumo. Rode a mesma automação na `main`, com a mesma base e a operação `publicar`. Cole a confirmação no campo `confirmacao`. Esse código identifica a prévia, sem conceder permissão de acesso. A leitura da versão pública funciona sem token do Streamlit.

## Cobertura

| Seleção | Rotina e limite |
| --- | --- |
| Análise financeira | Reconferência do último mês e dos meses seguintes, até doze meses pendentes. Balancetes prudenciais e individuais, cinco grupos do 4010 mensal, dez relatórios trimestrais do IF.data e tabelas calculadas. O mês e o trimestre podem avançar em datas distintas. |
| Mercado de crédito | Séries do SGS pela rotina de crédito do projeto. |
| Mercado imobiliário | Janela da rotina imobiliária da Olinda. |
| Meios de pagamento | Doze tabelas do SPB em cópia isolada. Cada tabela precisa manter os períodos anteriores. |
| Inadimplência | SCR.data com histórico preservado. Confere os arquivos anuais do ano vigente e anterior. |
| Crédito por porte | SCR por segmento, mesmos anos. Informa meses incompletos. |
| Taxas de juros | Janela dos últimos 90 dias. O histórico anterior é preservado. |

Cada consulta é independente. Os comparativos cobrem os períodos de fato reconsultados. Uma revisão fora da janela exige manutenção. O Excel cobre períodos revistos e sinaliza amostras quando há mais de 10 mil registros de uma tabela. O comprovante registra as contagens. Mudanças cadastrais também contam. No SCR, os números do resumo regional e do detalhe por UF são apresentados separadamente. O cálculo das fórmulas continua com os módulos atuais.

O robô de [Grandes Bancos](grandes_bancos.md) segue com os arquivos de RI. As atualizações de insumos específicos do FGC e outras rotinas manuais continuam separadas. Não há conector geral de CVM neste fluxo.

## Seguros (Susep)

**Seguros (Susep)** fica na mesma lista de bases, com um caminho mais curto, sem prévia para aprovar. A tela compara a base em uso com o site da Susep e diz se há mês novo. **Atualizar seguros** aciona o robô [atualizar_susep.yml](../.github/workflows/atualizar_susep.yml), que lê a base completa (sem baixar os 580 MB inteiros), confere e publica. Ele também confere o site sozinho, em dias úteis às 9h.

A conferência faz o papel da revisão. A base nova só entra se todos os meses vierem, se o balanço do mercado fechar, se ao menos 80% das companhias do mês anterior tiverem entregado o último balanço e se nenhum ano encerrado mudar mais de 2%. Se algo falhar, a base em uso é mantida e a tela mostra o motivo. Uma revisão grande da própria Susep entra com a opção **Aceitar a revisão dos anos encerrados**. Revisões menores entram direto e ficam listadas na tela.

| Situação | Detalhe |
| --- | --- |
| Onde fica a base | `data/bundled/susep`, na `main`, fora do pacote `base.zip`. Voltar uma versão é reverter o commit do robô. |
| Como o robô publica | Abre e mescla um pull request do ramo `robo/susep`, que só altera essa pasta. Funciona como o robô de Grandes Bancos: usa o segredo `GDES_ACTIONS_TOKEN`, se existir, ou a credencial do próprio GitHub Actions. |
| Botão da tela | Usa o `TOMACONTA_ACTIONS_TOKEN` dos Secrets do Streamlit, o mesmo das demais bases. |
| Instalação local | A tela de manutenção tem o mesmo botão, e a leitura roda na própria máquina. Na linha de comando: `python scripts/build_susep.py`. |

## Onde ficam os dados

- Na primeira consulta, o programa compara a cópia do Git com o inventário de `v1.1-cache`, incluindo os resumos SHA-256. O SCR vem de `v1.2-scr-cache`. Após a ativação, as consultas usam a última versão indicada por `dados-tomaconta/ativa.json`. Atualizar somente a release antiga deixa de mudar essas telas.
- Cada consulta bem-sucedida com mudanças gera um ZIP completo. O pedido guarda o número da execução, a tentativa, o código usado, a referência de partida e o SHA-256 do pacote. O GitHub mantém o ZIP da prévia e o Excel por até dois dias e o comprovante por até 30 dias, sujeitos à política de retenção. O histórico da tela lista os últimos 20 pedidos.
- A confirmação usa exatamente o ZIP revisado. O processo cria uma pré-release própria `tc-base-<pedido>-<tentativa>` com `base.zip`, confere o resumo do anexo e baixa os bytes públicos antes de ativar. Uma versão enviada pode ficar sem ativação se o envio for interrompido. A referência da branch de dados determina o que vale.
- A atualização da referência usa um novo commit sem forçar a troca de histórico. Uma publicação concorrente ou revisão de código invalida uma prévia antiga. O Streamlit consulta a referência com intervalo de cache de três minutos. Cada renderização usa uma versão fixa. A leitura local verifica o pacote e as bases antes da troca.
- A senha controla o comando. O conteúdo do repositório, das releases, dos logs e dos artefatos deve ser tratado como público. Mantenha dados internos, informações de clientes, comentários e carteiras fora deles. HTTPS protege o transporte. SHA-256 detecta alterações em relação ao resumo de referência. Quem controla simultaneamente o código, as releases e a referência pode mudar os três. Restrinja escrita, proteja contas com segundo fator e mantenha uma cópia independente das versões importantes.

## Recuperação

1. Confira a sequência em uso e o resumo da última ativação no GitHub. Se a troca foi confirmada mas o site ainda não a abriu, confira o aviso de leitura antes de decidir.
2. Para desfazer a **última troca do pacote inteiro**, um mantenedor com acesso ao GitHub escolhe `restaurar` na `main`, a base indicada no resumo da última ativação e a confirmação específica de restauração. A automação aceita somente o pacote imediatamente anterior. Ela verifica o arquivo, valida a leitura e cria uma nova sequência. As duas versões ficam preservadas.
3. Na primeira publicação ainda não existe um pacote anterior nesse histórico. Em emergência, use `TOMACONTA_PUBLIC_UPDATES = "0"` nos Secrets para pausar a integração no site e voltar às fontes de referência. Isso não altera o GitHub. Para travar também os disparos manuais, desative a automação no GitHub. Para retomar, confira primeiro a referência ativa, reative a automação e retire a pausa.
4. A cópia de trabalho do Streamlit é descartável e mantém revisões locais durante a vida do processo. Se houver falha por espaço ou corrupção, confira primeiro o ZIP da release e a referência. Reinicie a aplicação em um ambiente limpo. Preserve as releases e o histórico da branch.

No ambiente interno, configure o [serviço de atualização](autosservico.md) com armazenamento persistente e identidade institucional. A conexão pública é separada. A opção `TOMACONTA_LOCAL_MAINTENANCE=1` devolve os controles antigos ao mantenedor em instalação local. Mantenha essa opção desligada no site público.
