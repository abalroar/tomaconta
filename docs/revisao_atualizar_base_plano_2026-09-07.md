# Atualizar Base — revisão da arquitetura e plano de implementação

Data: 07/09/2026. Referência auditada: `main`, commit `73fcd8bed57c218fbf4a55ec44b8bf90008e9904`.

**Recomendação:** começar pela confiabilidade de salvamento e retomada, acompanhada de uma tela mais leve e orientada à próxima ação. O projeto já possui extratores, validações, materializadores, identidade por hash e publicação reutilizáveis. Uma reescrita do pipeline ou a contratação de infraestrutura acrescentaria custo desnecessário à primeira entrega.

Esta é uma revisão para implementação posterior. Foram examinados código, documentação e testes; reproduções controladas confirmaram defeitos específicos. Foram executados 21 testes existentes em uma cópia temporária, com rede bloqueada, todos aprovados. O aplicativo e a infraestrutura pública não foram exercitados. Não houve extração, alteração de bases, publicação, commit ou mudança de configuração. O trabalho preexistente em `tools/modelo_credito/` foi preservado.

## 1. Arquitetura atual e o que aproveitar

```mermaid
flowchart TD
    UI[Atualizar Base em app1.py] --> M[CacheManager / extratores por fonte]
    CLI[update_caches_cli.py] --> M
    BACK[refresh_cache_backend.py] --> M
    M --> R[Dados de runtime em data/cache]
    UI --> OPS[release_ops: derivados, validação, manifesto, upload]
    R --> OPS
    BACK --> DUP[Materialização e publicação próprias]
    OPS --> GH[GitHub Releases]
    DUP --> GH
    GH --> R
    B[Artefatos versionados em data/bundled] --> C[Leitores específicos + caches de memória]
    R --> C
    C --> T[Snapshot, Peers, Rankings, DRE e demais telas]
```

A rota principal ocupa aproximadamente 1.577 linhas de `app1.py`, além de helpers distribuídos pelo arquivo. Ela combina formulário, diagnóstico, execução, threads, checkpoint, gravação e publicação. O manager registra 20 caches; o seletor apresenta 15 opções de atualização. A diferença inclui caches derivados e fontes com fluxos próprios. Isso precisa aparecer como capacidade explícita no catálogo.

| Componente existente | Papel e decisão para a implementação |
| --- | --- |
| [app1.py:26602](/Users/matheusjprates/tomaconta/app1.py:26602) | Manter a rota e as chaves dos controles; retirar gradualmente regras de execução dos blocos de renderização. |
| [manager.py:443](/Users/matheusjprates/tomaconta/utils/ifdata_cache/manager.py:443) | Corrigir o contrato de extração/salvamento pela entrada pública, preservando os extratores. |
| [base.py:222](/Users/matheusjprates/tomaconta/utils/ifdata_cache/base.py:222) | Preservar a separação entre arquivos de runtime e versionados; melhorar gravação e recuperação. |
| [release_ops.py:20](/Users/matheusjprates/tomaconta/utils/ifdata_cache/release_ops.py:20) | Usar como ponto comum de dependências, qualidade e publicação; corrigir lacunas antes de conectar os dois CLIs. |
| [diagnostics.py:147](/Users/matheusjprates/tomaconta/utils/ifdata_cache/diagnostics.py:147) | Reaproveitar diagnóstico e normalização de competências; acrescentar cobertura e validação por fonte. |
| [artifact_identity.py:14](/Users/matheusjprates/tomaconta/utils/ifdata_cache/artifact_identity.py:14) | Reaproveitar SHA-256, identidade e inspeção projetada de parquet. Hash completo deve ser calculado na validação/publicação, com resultado reutilizado durante a edição do formulário. |
| [app1.py:15002](/Users/matheusjprates/tomaconta/app1.py:15002) | Estender a identificação do arquivo efetivamente lido pelas telas; hoje o helper cobre dois artefatos. |
| [refresh_cache_backend.py:157](/Users/matheusjprates/tomaconta/tools/refresh_cache_backend.py:157) | Aproveitar a ideia de snapshot e republicação. O snapshot atual cobre `data/cache`; sua restauração não abrange bundled ou release remoto. |

### Fontes com contratos diferentes

| Família | Unidade de trabalho | Regra a preservar |
| --- | --- | --- |
| IFData trimestral | Cache × competência | Perímetro individual/consolidado, disponibilidade temporal e histórico fora da janela selecionada. |
| BLOPRUDENCIAL | Competência mensal | Arquivos brutos e parquet persistido são etapas diferentes. |
| Taxas Histórico | Janela oficial do BCB | Staging e retomada próprios; `finalized` e janelas restantes determinam conclusão. |
| Taxas legado | Intervalo diário/produtos | Atualização pesada; sua configuração não deve ser apresentada como equivalente ao histórico em chunks. |
| SGS | Série × intervalo | Falha em uma série precisa permanecer visível. |
| SPB | Dataset | Preservar o contrato dos 12 datasets e assets adicionais. |
| SCR | Arquivos/slices próprios | Está registrado, mas não integra o seletor atual. Incluir no seletor seria escopo adicional. |

O release global padrão no código auditado é `v1.1-cache`; SCR possui padrão próprio `v1.2-scr-cache`, com override por `TOMACONTA_SCR_RELEASE_TAG`. São valores do código, sem verificação dos secrets do ambiente publicado. O diagnóstico atual atribui a tag global a todos os caches. A correção deve consultar o destino efetivo de cada fonte.

### Publicado e em uso são estados distintos

O leitor de `principal` consolidado e o de `derived_metrics` privilegiam o arquivo versionado quando disponível. O bootstrap de `critical_screens` também pode substituir o runtime pelo bundled quando identifica divergência de conteúdo. Referências: [principal.py:95](/Users/matheusjprates/tomaconta/utils/ifdata_cache/principal.py:95), [derived_metrics.py:152](/Users/matheusjprates/tomaconta/utils/ifdata_cache/derived_metrics.py:152), [critical_screens.py:424](/Users/matheusjprates/tomaconta/utils/ifdata_cache/critical_screens.py:424).

Consequência prática: enviar uma base atualizada ao GitHub pode concluir a publicação e deixar algumas telas utilizando a versão anterior. A conclusão deve registrar três identidades: **preparada localmente, publicada remotamente e efetivamente lida**. Quando a ativação depender da geração/deploy do bundle versionado, a tela deve informar essa pendência. A primeira entrega deve manter a precedência dos leitores atuais.

## 2. Problemas demonstrados e prioridade

P0 indica risco de perda, omissão de trabalho ou confirmação incorreta. P1 indica custo operacional e inconsistência de experiência. P2 indica otimização posterior.

| ID | Prioridade | Evidência e efeito | Decisão proposta |
| --- | --- | --- | --- |
| A01 | P0 | [app1.py:27336](/Users/matheusjprates/tomaconta/app1.py:27336) usa `concluidos` do checkpoint global sem verificar sua identidade ao iniciar uma nova extração. Um checkpoint de principal pode omitir períodos de capital. Reproduzido com AST do código real. | Nova execução parte de estado vazio; retomada usa identificador e parâmetros persistidos. |
| A02 | P0 | [app1.py:27338](/Users/matheusjprates/tomaconta/app1.py:27338) retoma pendências antigas com total/modo provenientes do formulário atual. O checkpoint não guarda a configuração completa. | Congelar cache, modo, janela e parâmetros; alteração de configuração exige nova execução. |
| A03 | P0 | [manager.py:510](/Users/matheusjprates/tomaconta/utils/ifdata_cache/manager.py:510) ignora o retorno de salvamento parcial e [manager.py:563](/Users/matheusjprates/tomaconta/utils/ifdata_cache/manager.py:563) não verifica o sucesso do salvamento final. Double com falha de disco resultou em sucesso e mensagens “Salvos”. | Propagar falha; confirmar unidades somente após persistência validada; bloquear publicação do resultado incompleto. |
| A04 | P0 | [manager.py:484](/Users/matheusjprates/tomaconta/utils/ifdata_cache/manager.py:484) carrega histórico apenas em incremental e apenas quando existe runtime. A docstring promete `overwrite` preservador; UI e implementação atuais indicam/executam substituição total. `overwrite` curto e primeiro incremental com somente bundled excluíram histórico nas reproduções. | Harmonizar contrato e interface; resolver base de atualização legível; preservar histórico nos modos preservadores; falhar se a base existente estiver ilegível. |
| A05 | P0 | O manager pode retornar sucesso com períodos falhos; [app1.py:27863](/Users/matheusjprates/tomaconta/app1.py:27863) acrescenta todo o lote aos concluídos. | Retornar listas explícitas de unidades persistidas/falhas/pendentes. Sucesso parcial nunca conclui o lote inteiro. |
| A06 | P0 | [app1.py:27250](/Users/matheusjprates/tomaconta/app1.py:27250) bloqueia por cache selecionado; “limpar status travado” apaga o marcador sem interromper a thread. | Um bloqueio compartilhado deve proteger as mutações conflitantes e sobreviver à troca de seleção. Status antigo, isoladamente, não prova que o processo terminou. |
| A07 | P0 | [diagnostics.py:218](/Users/matheusjprates/tomaconta/utils/ifdata_cache/diagnostics.py:218) elimina competências vazias antes da comparação. Dois caches existentes, um sem competência, passaram como alinhados na reprodução. | Exigir competência válida de cada integrante obrigatório. Verificar também pendências e cobertura da janela, não só a máxima. |
| A08 | P0 | [release_ops.py:350](/Users/matheusjprates/tomaconta/utils/ifdata_cache/release_ops.py:350) filtra integrantes inelegíveis e ainda publica o restante; [app1.py:1967](/Users/matheusjprates/tomaconta/app1.py:1967) retorna sucesso com itens não publicados. | Definir previamente o pacote prometido e bloquear seu envio se qualquer integrante obrigatório falhar. Pacotes independentes têm validações próprias. |
| A09 | P1 | [app1.py:4125](/Users/matheusjprates/tomaconta/app1.py:4125) chama qualquer asset remoto existente de “Publicado”, mesmo quando antigo. O catálogo remoto em [app1.py:3344](/Users/matheusjprates/tomaconta/app1.py:3344) omite quatro opções oferecidas no seletor. | Catálogo comum e comparação de identidade; separar ausência, divergência e impossibilidade de verificação. |
| A10 | P1 | Diagnóstico canônico em [app1.py:26728](/Users/matheusjprates/tomaconta/app1.py:26728) percorre seis caches em cada rerun. A validação de token em [app1.py:27188](/Users/matheusjprates/tomaconta/app1.py:27188) faz requisições durante a edição do formulário. | Diagnóstico sob ação explícita; validação remota no momento apropriado, com reutilização por sessão/destino. |
| A11 | P1 | Background é oferecido genericamente em [app1.py:27311](/Users/matheusjprates/tomaconta/app1.py:27311), mas só o ramo trimestral o implementa. O status é encerrado antes de derivar/publicar em [app1.py:27870](/Users/matheusjprates/tomaconta/app1.py:27870). | Controles por capacidade e estado separado para cada etapa. |
| A12 | P1 | [refresh_cache_backend.py:62](/Users/matheusjprates/tomaconta/tools/refresh_cache_backend.py:62) possui configuração própria de derivados. O individual deixa ativo o default consolidado de carteira, já excluído no serviço compartilhado. | Consolidar chamadas e validadores em `release_ops`; preservar N/D onde inexiste fonte individual. |
| A13 | P1 | O mapa em [release_ops.py:100](/Users/matheusjprates/tomaconta/utils/ifdata_cache/release_ops.py:100) e a CLI simples não disparam derivados quando apenas ativo/carteira instrumentos mudam, embora o cálculo leia essas fontes. | Completar dependências reais e recalcular cada derivado afetado uma vez após terminar as bases. |
| A14 | P1 | [base.py:294](/Users/matheusjprates/tomaconta/utils/ifdata_cache/base.py:294) grava no parquet vigente e depois escreve metadata. Uma interrupção pode deixar truncamento ou gerações diferentes. | Temporários exclusivos, validação, promoção e recuperação do par dados/metadata. |
| A15 | P1 | [release_ops.py:541](/Users/matheusjprates/tomaconta/utils/ifdata_cache/release_ops.py:541) substitui assets por DELETE/POST sequenciais. Falha intermediária pode deixar release misto ou arquivo ausente. | Pré-validar todos os arquivos, registrar progresso de publicação, reconciliar respostas incertas e verificar conteúdo remoto. |
| A16 | P2 | [manager.py:490](/Users/matheusjprates/tomaconta/utils/ifdata_cache/manager.py:490) mantém frames acumulados; o final concatena novamente antes de salvar. | Remover cópias e último salvamento redundantes após testar a semântica; medir memória antes de alterar armazenamento. |

Há também uma validação barata de entrada: o gerador mensal em [update_caches_cli.py:57](/Users/matheusjprates/tomaconta/tools/update_caches_cli.py:57) não rejeita meses inválidos. Por inspeção, uma entrada como `202413` pode impedir o avanço correto do laço. Validar datas e intervalos antes de qualquer extração resolve esse caso.

## 3. Experiência proposta

O fluxo principal deve caber em quatro etapas: **Preparar → Executar → Validar → Publicar**. O resumo final informa a versão em uso. O diagnóstico detalhado continua acessível.

| Antes | Depois | Por quê |
| --- | --- | --- |
| Status amplo, runbook e canonização antecedem a ação principal. | No topo: fonte selecionada, competência em uso, última execução e próxima ação. Diagnósticos em área secundária, executados sob demanda. | Reduzir leitura e processamento antes da operação. |
| A docstring do manager promete overwrite preservador; a UI anuncia substituição total, que a implementação efetua. | “Atualizar período selecionado” preserva o histórico. O modo legado overwrite deve ser corrigido e rotulado “Reprocessar período selecionado”. A reconstrução integral fica restrita ao fluxo avançado/CLI com backup; não criar novo botão de rebuild no pacote inicial. | Tornar previsível o efeito sobre os dados existentes. |
| Escolha manual de vários parâmetros em sequência. | Formulário com controles próprios da fonte e resumo da janela efetiva, unidades, dependências e destino. | Antecipar erros antes da execução. |
| “Publicado” por existência de arquivo remoto. | “Versão remota diferente”, “Publicação verificada”, “Verificação indisponível” e “Em uso”, conforme evidência. | Permitir decisão com base no estado real. |
| Progresso chega a 100% antes de salvar, validar ou publicar. | Exibir etapa atual, unidades persistidas/total e tempo decorrido; publicação possui progresso próprio. | Evitar falsa conclusão. |
| Retomar herda seleção atual e checkpoint global. | “Retomar execução” mostra fonte, janela original, concluídos e pendências; usa sua configuração registrada. | Recuperar trabalho com o mesmo significado. |
| Falha de publicação aparece no fluxo de extração. | “Dados preparados; publicação falhou”, com ação “Tentar publicação novamente”. | Aproveitar dados e validações já concluídos. |
| Resultados e downloads ficam dentro do bloco de um botão. | Comprovante da última execução persiste fora do botão e sobrevive a reruns. | Manter resultados e próximas ações disponíveis. |
| Publicação automática inicia marcada quando há token; a extração síncrona recalcula dependentes mesmo com publicação desmarcada. | Publicação explícita após validação por padrão; retirar o recálculo incondicional do pós-extração e oferecer “Validar e recalcular dependentes”. Automação opcional executa somente o pacote integralmente pronto. | Evitar rematerialização/publicação a cada base de uma atualização composta. |
| Background aparece para fontes sem suporte. | Mostrar apenas recursos implementados pelo adaptador. | Fazer cada controle corresponder a um efeito real. |

Exemplo ilustrativo de resumo, sem representar a base atual:

> Resumo consolidado · período solicitado: mar/2026 a jun/2026  
> 1 de 2 competências persistidas · jun/2026 falhou na consulta  
> Histórico anterior preservado · publicação pendente  
> **Retomar pendência** · Ver detalhes da execução

Defaults devem partir da última competência válida e da política de revisão da fonte. A disponibilidade efetiva do BCB precisa ser consultada quando houver suporte; sem essa consulta, mostrar “disponibilidade ainda não verificada”. Não inferir base atualizada apenas porque a competência selecionada é recente.

## 4. Contratos pequenos para implementar

### 4.1 Plano e resultado da execução

Criar um módulo pequeno `utils/ifdata_cache/update_state.py`, independente de Streamlit. Começar pelo IFData trimestral e envolver os demais fluxos mantendo suas implementações de ingestão. Um catálogo declarativo em `utils/ifdata_cache/update_catalog.py` deve complementar o registro existente com unidade de trabalho, modos válidos, suporte a background/retomada, política de janela e resolução de assets/destino; evitar copiar a implementação dos extratores para esse catálogo.

| Registro proposto | Campos mínimos |
| --- | --- |
| `UpdatePlan` | `schema_version`, `run_id`, fonte/cache, modo explícito, unidades normalizadas, parâmetros da fonte, dependências, destino efetivo, versão do extrator. |
| `UpdateResult` | unidades solicitadas, extraídas, persistidas, sem dados confirmado, falhas, pendentes; etapa; erro de persistência separado de erro de fonte. |
| `ArtifactRecord` | caminho, papel — candidato/publicado/em uso —, tamanho, hash, schema, competências, contagem e relação com `run_id`. |
| `PublicationResult` | pacote planejado, assets confirmados, pendências, hashes esperados/observados, destino e verificação de ativação. |

Estados estáveis: `prepared`, `extracting`, `partial`, `failed`, `saved`, `validating`, `ready_to_publish`, `publishing`, `publish_failed`, `published`. A ativação usa campo separado: `in_use`, `pending_activation` ou `unverified`. Rótulos da interface ficam em português.

Regras obrigatórias:

1. Nova execução não herda nenhuma unidade concluída de outra execução.
2. Retomada recupera integralmente o plano salvo. Um checkpoint legado incompleto fica identificado como legado; não se deve adivinhar o modo original.
3. Uma unidade só se torna concluída após gravação e validação. Checkpoint acompanha o último lote persistido; falha reabre apenas o trabalho não confirmado.
4. Erro HTTP/timeout/cadastro incompleto não equivale a “fonte sem dados”. A política dessa exceção deve ser explícita por fonte.
5. Falha parcial preserva períodos anteriores válidos e bloqueia publicação do pacote que depende deles.
6. O modo preservador parte da base adequada à atualização, inclusive bundled quando runtime não existe. A precedência de leitura das telas permanece independente.
7. Preservar `N/D`, identidade institucional e perímetro; o plano não modifica fórmulas financeiras ou taxonomias.

### 4.2 Concorrência e persistência local

Um bloqueio comum deve abranger **leitura da base → merge → gravação → confirmação**, incluindo materialização/publicação quando compartilham arquivos. No primeiro desenho, serializar mutações administrativas é mais simples que permitir concorrência por dependência. UI e CLIs devem respeitar o mesmo bloqueio.

Usar trava do sistema operacional no ambiente Linux/macOS e registro da execução para diagnóstico, sem serviço adicional. O bloqueio real deve ser liberado pelo ciclo de vida do executor. Não liberar uma execução viva apagando JSON ou por tempo decorrido; em caso de perda de observabilidade, informar estado incerto.

Persistir o estado em `data/cache/update_runs/<run_id>/`, com JSON escrito em temporário e substituído. Não gravar tokens, senhas ou respostas contendo credenciais. O armazenamento continua efêmero no Cloud: disponibilizar o comprovante para download e informar esse limite. Uma thread local não garante continuidade após reinício do processo.

Para parquets: escrever candidato em arquivo temporário no mesmo filesystem, validar schema/contagem/competências, preparar metadata ligada ao hash e preservar geração anterior até concluir a promoção. Dois `replace()` de dados e metadata não oferecem transação conjunta. Um registro de promoção pendente deve permitir detectar interrupção, terminar uma geração válida ou recuperar a anterior antes do consumo. Esse endurecimento exige testes de falha entre etapas; não deve ser apresentado como resolvido somente pela troca de nome do arquivo.

### 4.3 Dependências e publicação

Manter `release_ops.py` como serviço comum. Completar o mapa com fontes realmente lidas pelo cálculo, inclusive ativo/carteira instrumentos. A configuração individual deve continuar excluindo o relatório consolidado. UI e CLIs usam o mesmo plano e os mesmos validadores.

Antes de enviar:

1. Resolver pacote e destino efetivos, incluindo assets extras das fontes. Congelar os hashes dos candidatos.
2. Exigir conclusão da janela solicitada e aprovação de cada validação relevante. SGS/SPB/Taxas têm regras próprias; não devem ser bloqueados por uma DRE alheia ao pacote.
3. Conferir dados e metadata, competências e cobertura; máxima correta isoladamente não comprova integridade.
4. Fechar as fontes do pacote: cada arquivo usado na materialização deve corresponder a um hash remoto confirmado ou integrar o upload. Uma fonte local divergente que não será publicada bloqueia o pacote. Registrar a linhagem dos derivados para verificar essa condição.
5. Separar no manifesto os **assets efetivamente publicados** do diagnóstico amplo do runtime. Partir do último manifesto remoto válido, preservar entradas não alteradas e atualizar somente hashes confirmados. Avançar `expected_periods.quarterly` apenas quando o conjunto trimestral correspondente estiver pronto. Essa regra preserva consumidores que usam `manifest.caches["ativo"].sha256` em [app1.py:4561](/Users/matheusjprates/tomaconta/app1.py:4561). Manifesto remoto indisponível ou inválido bloqueia sua substituição automática; não preencher entradas globais com suposições sobre arquivos locais.
6. Verificar autorização/configuração de upload no contexto da ação; tokens não devem compor chaves públicas de cache, logs ou arquivos.

Durante/depois do envio: manter diário por asset; conferir uma resposta incerta antes de repetir; verificar tamanho/hash do conteúdo remoto; enviar o manifesto após validar os integrantes; atualizar o status remoto e invalidar somente os caches afetados. A repetição de publicação reutiliza candidatos imutáveis pelo hash; se um candidato mudou, deve passar novamente pela validação.

O uploader atual altera um release em sequência. As medidas acima reduzem falhas e tornam a recuperação verificável. A promoção remota integralmente atômica exige artefatos imutáveis e mudança coordenada dos consumidores para uma referência de versão. Isso fica fora do pacote inicial. A existência desse limite deve constar do comprovante de uma falha parcial, com quais assets foram alterados e quais restam restaurar/republicar.

## 5. Plano de entrega e esforço

Estimativas de engenharia para uma pessoa familiarizada com Python/Streamlit. São faixas para dimensionamento, sem medição de tempo de extração ou compromisso de calendário. Não incluem espera pelo BCB ou pela infraestrutura pública.

| Entrega | Arquivos principais | Conteúdo e dependências | Esforço indicativo |
| --- | --- | --- | --- |
| **1. Correção de integridade** | `manager.py`, `diagnostics.py`, `release_ops.py`, `update_state.py` novo, blocos de execução de `app1.py`, entradas dos CLIs, testes | A01–A08: preservação de histórico, persistência verdadeira, conclusão por unidade, retomada identificada, bloqueio comum, datas válidas e pacote obrigatório com fontes reconciliadas. Ajustar juntos os rótulos dos modos e o comportamento. | 2–4 dias |
| **2. Experiência leve** | `app1.py`, `update_catalog.py` novo, testes do renderer | Resumo no topo, diagnóstico sob demanda, nenhuma validação GitHub em cada alteração de campo, opções por fonte, comprovante persistente e estados honestos. Retirar a derivação incondicional em `app1.py:28062–28070` e vinculá-la à etapa de validação ou ao fluxo automático explicitamente selecionado. Depende da entrega 1 para anunciar conclusão confiável. | 1–2 dias |
| **3. Persistência e paridade dos caminhos** | `base.py`, `release_ops.py`, ambos os CLIs, testes de falhas | Promoção recuperável de dados/metadata, backup do conjunto alterado, mapa completo de dependências e uso dos mesmos validadores/materializadores. | 2–4 dias |
| **4. Publicação verificável** | `release_ops.py`, diagnóstico de identidade, renderer, testes HTTP simulados | Diário de assets, resultado incerto, verificação de hashes, manifesto compatível e estado em uso/ativação pendente. | 2–3 dias |

**Pacote inicial recomendado: entregas 1 e 2, aproximadamente 3–6 dias.** Entregam redução de omissões, repetição de trabalho e espera desnecessária. O ganho de latência deve ser medido; esta revisão não atribui percentual de aceleração.

As entregas 3 e 4 completam a recuperação local e a rastreabilidade de publicação. Enquanto não forem concluídas, permanece o limite de promoção por arquivos e de substituição sequencial de assets. O fluxo inicial deve refletir esse limite e conservar publicação explícita, com o pacote validado.

Adiar: banco de jobs, Redis/Celery, nova interface web, paralelismo indiscriminado de extrações, migração geral de caches, consolidação dos dois extratores e mudança de fórmulas. Jobs externos só se justificam se a continuidade após reinício se tornar requisito obrigatório ou se as medições mostrarem que lotes locais não atendem.

## 6. Critérios de aceite e testes necessários

| Cenário | Resultado obrigatório |
| --- | --- |
| Checkpoint de principal; nova extração de capital no mesmo período | Nenhum período de capital omitido. |
| Usuário altera o formulário e retoma execução antiga | Execução usa exatamente seus parâmetros registrados; UI mostra a configuração original. |
| Checkpoint legado sem modo/identidade | Estado identificado como legado; retomada automática não habilitada por inferência. |
| Dois períodos: um persiste, outro falha | `partial`; somente o persistido é concluído; publicação bloqueada; retomada solicita apenas a pendência. |
| Falha de disco ou de validação no save | Sem mensagem “salvo”; erro propagado; checkpoint não avança. |
| Somente bundled ou overwrite de janela curta | Histórico não solicitado preservado no resultado do modo preservador. |
| Base existente ilegível | Extração preservadora interrompe antes de substituir a base. |
| Cache existente sem competência ou janela com lacuna | Validação reprovada/pendente com causa específica. |
| Datas invertidas, mês 13 ou período fora do contrato | Rejeição antes de loop, rede ou escrita. |
| Troca de cache, duas sessões ou CLI durante mutação | Segunda operação conflitante bloqueada; limpar status não libera executor vivo. |
| Dependente obrigatório falha | Zero chamadas de upload para o pacote prometido. |
| Principal atualizado usa ativo local diferente da versão remota | Ativo integra o pacote com seu hash, ou a publicação é bloqueada. |
| Publicação isolada de SGS | Entradas e expectativa trimestral do manifesto anterior são preservadas. |
| Apenas ativo/carteira instrumentos é atualizado | Derivado afetado recalculado uma vez, depois das bases. |
| Materialização individual por UI e CLI | Mesmo conjunto de fontes e resultados, preservando N/D sem relatório individual. |
| Alteração simples de campo | Nenhuma chamada HTTP de pré-validação de token nem leitura do diagnóstico canônico. |
| Fonte sem background/retomada genérica | Controle ausente; staging próprio continua utilizável quando existente. |
| Rerun após extração ou falha de publicação | Comprovante e ações persistem; retry não reextrai dados. |
| Falha entre dados e metadata | Na entrega 3, detecção e recuperação para uma geração íntegra antes de consumo. |
| Segundo upload falha / POST aceito mas resposta perdida | Na entrega 4, diário identifica estado; retry reconcilia assets sem duplicação ou falsa conclusão. |
| Remoto antigo, consulta indisponível ou runtime diferente do bundled | Rótulos distintos; “em uso” depende do arquivo efetivamente lido. |
| Publicação bem-sucedida | Manifesto corresponde aos arquivos/hashes confirmados; verificação pública funcional é registrada separadamente. |

Preferir testes pela entrada pública do manager, helpers de estado puros e renderer pequeno com adaptadores falsos. Evitar depender do import completo do monólito e de chamadas reais ao BCB/GitHub na suíte. Os testes existentes de precedência bundled e perímetro individual devem continuar passando.

## 7. Evidência produzida nesta revisão

Foram executados em cópia temporária, com socket bloqueado por fixture, os arquivos:

- `tests/test_runtime_diagnostics.py`
- `tests/test_release_ops.py`
- `tests/test_release_config.py`
- `tests/test_refresh_cache_backend.py`
- `tests/test_derived_bundle_precedence.py`

Resultado: **21 passed in 0.61s**. Trata-se de validação da linha de base desses componentes; a suíte não cobre todos os defeitos encontrados.

Reproduções adicionais:

| Procedimento isolado | Resultado observado no código atual |
| --- | --- |
| AST de `_status_cache_atualizacao`: local novo e remoto antigo existente | Retorna `Publicado`. |
| AST do planejamento: checkpoint de outro cache com `202603` concluído; seleção `202603, 202606` | Planeja somente `202606`. |
| AST da retomada com seleção atual menor que a original | Unidades executadas e total declarado ficam diferentes. |
| Doubles de manager: base antiga e `overwrite` curto | Histórico antigo não chega ao salvamento. |
| Doubles de manager: somente base legível bundled | Incremental não carrega o histórico. |
| Double de `salvar_local` retornando falha | Manager retorna sucesso e callbacks de salvamento. |
| Gate com dois caches existentes, um em `202603` e outro sem competência | Retorna `success=True`, “alinhado em 202603”. |

Não foi realizado benchmark de interface, carga real de atualização, simulação de interrupção de upload em serviço público ou inspeção dos secrets. O plano transforma essas verificações em critérios de aceite da implementação.

## 8. Implementação e liberação

Preparar cada entrega em branch/worktree isolado da base remota atualizada, preservando trabalho concorrente. Antes de implementar, conferir se os trechos auditados mudaram desde o commit registrado. Os arquivos propostos são locais do projeto; nenhuma nova dependência ou serviço é requisito do pacote inicial.

Usar primeiro fixtures e bases temporárias. Depois validar uma atualização curta em ambiente isolado, com falha de fonte, falha de gravação e retomada. Exercitar o caminho de publicação contra mocks antes de usar um destino de teste. Verificar a tela em viewport comum e por teclado, com rótulos claros e sem resultado sustentado apenas por cor ou toast.

Na liberação, registrar separadamente: código testado, integração em Git, artefatos publicados e versão realmente usada no app público. Um HTTP 200 ou upload concluído não prova que Snapshot/Peers/Rankings carregaram o novo artefato. A verificação final deve incluir competência e identidade do arquivo lido em nova sessão.

Atualizar o [runbook](/Users/matheusjprates/tomaconta/docs/runbook_cache_release.md) e o [mapa de fontes](/Users/matheusjprates/tomaconta/docs/diagnostico_fontes_aba_atualizar_base.md) junto com cada alteração de contrato. Há descrições antigas nesses documentos, inclusive a precedência genérica de runtime; o código atual é a referência desta revisão.
