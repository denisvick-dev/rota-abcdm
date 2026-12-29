# Changelog — Painel ABCDM

Todas as mudanças relevantes do portal são registradas aqui. O formato segue
[Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/).

## [Não publicado]

### Alterado
- **A tela se atualiza sozinha** quando a planilha muda, sem perder filtros, aba
  aberta nem rolagem. Antes era preciso clicar em um aviso. Com o resumo do
  WhatsApp aberto, espera a janela fechar.
- **Atualizar agora** nos três painéis (antes, só no Início), com resposta: números
  novos, planilha sem mudança ou falha.
- **Horário real da planilha:** o painel e o resumo do WhatsApp mostram quando ela
  foi salva no Excel. Antes, "atualizada em" era só a hora do download. A última
  conferência aparece ao lado, e base de outro dia fica em destaque.
- **Download em segundo plano**, sem travar a tela, e arquivo igual não é lido de
  novo.
- **Versão nova do painel** passa a valer sem reiniciar o app.
- **Novos Domicílios inclui as PME.** As PME aparecem nas duas linhas, como na
  tabela dinâmica da planilha, e o total geral não muda. PME e Migração seguem
  com a mesma regra. No Backoffice e na base classificada, cada O.S. continua
  aparecendo uma vez.
- **Resumo do WhatsApp mais detalhado:** imagem com não executadas, quebra sem a
  baixa 106, O.S. por técnico, cidades, total por monitor e horário da base. No
  celular, a imagem leva a visão geral como legenda; no computador, o texto leva
  também segmentos, monitores, cidades e motivos.
- **Imagem com as fontes do painel** (Manrope e Inter), em `assets/fonts/`.

### Corrigido
- **Link publicado abria vazio**, pedindo upload, porque o servidor não tem
  `st.secrets` e o painel não sabia de onde ler a planilha master. A fonte
  (`google_drive_file_id`, aba e conta) agora também fica em
  `data/base/planilha_master.toml`, versionado e sem credencial; os secrets
  continuam tendo prioridade. Sem nenhuma das duas, o painel diz o que falta em
  vez de só pedir o arquivo.
- **Espera da primeira carga** aparece como aviso ("baixando a planilha master"),
  em vez de uma tela vazia.
- **Download do Drive** tenta também `drive.usercontent.google.com` e mostra o
  texto da página do Google quando ele devolve HTML (link sem permissão ou cota
  de downloads do arquivo).
- **Data da base** como `23/12/2026`; antes saía `2026-12-23 00:00:00` no painel e
  no resumo do WhatsApp.
- **Falha na primeira carga** se resolve sozinha, sem recarregar a página.
- **Percentuais de Novos Domicílios, PME e Migração** com a aba Base: o painel
  lia `Tipo de Atividade` ("Normal") em vez de `Tipo Atividade`, e tudo ia para
  Outros.
- **Contratos** contados pela coluna `Contrato`; `Contrato*` é um marcador, e o
  painel mostrava sempre 1.
- `Concat.Os` (lista de tipos de O.S.) deixa de ser usada como número da WO.
- **Uma regra só para todas as telas** (`services/ordens.py`): Início,
  Volumetria, Quebra Geral e WhatsApp mostram os mesmos totais. Antes, uma O.S.
  com `Improdutivo` menor que `Total` contava de formas diferentes em cada tela.
- **WO repetida conta uma vez** em todos os totais, inclusive na Volumetria.
- **Arquivo enviado vale em todas as páginas** e não some ao navegar.
- **Zeros à esquerda** de contrato, WO e CEP preservados no cache em disco;
  cidade reconhecida em CEP sem o zero inicial e nas sete cidades do ABC.
- **Data do dia no horário de Brasília**, mesmo com o servidor em UTC.
- **Sincronização:** um download a cada 120 s para todas as sessões, também
  quando falha (antes, cada interação baixava a planilha de novo).
- **Diário de Bordo:** grava só a célula alterada, localiza o técnico pela linha
  (RE repetido não altera outra pessoa), avisa se a planilha mudou no meio-tempo
  e "Recarregar da planilha" busca de fato os dados novos.
- **CI:** removida a importação de módulos que não existiam mais.

### Adicionado
- **Resumo da quebra para o WhatsApp** na página Quebra Geral, no mesmo padrão do
  Início: imagem com quebra, quebra sem a baixa 106 e projeção, tabelas por
  segmento, principais motivos e onde a quebra se concentra (técnicos).
- Férias, Licença e Suspensão no Diário de Bordo; resumo por técnico em CSV.
- Aviso na barra da página quando a planilha master muda.
- Testes das páginas, da regra de O.S. e do Diário de Bordo.

### Alterado
- Painéis mais limpos: cartões neutros, vermelho só para o que passa da meta,
  tabelas com percentuais em português e sem blocos repetidos.
- Os três painéis abrem na data mais recente; "Todas as datas" soma o período.
- "Não concluído" passa a contar como não executada também na Volumetria, e
  cancelados, suspensos e retornos ficam fora também da Quebra Geral.
- `requirements.txt` só com as dependências diretas, em UTF-8.

### Removido
- `app_pages/`, `components/graficos.py`, `assets/fonts/`, `.vscode/`,
  `requirements-test.txt` e o CSS sem uso.

### Adicionado
- **Botão "Gerar dashboard p/ WhatsApp" na Main:** gera uma imagem PNG
  única (KPIs, volumetria por monitor, quebra por segmento e principais
  motivos) para compartilhar no WhatsApp via Web Share API, com download
  da imagem e resumo em texto de fallback (`app_pages/compartilhar.py`).

### Alterado
- **Regras de segmento na Quebra Geral:** `Mudança de Pacote` com
  `GPON = Sim` → Migração; `Novos Domicílios` com `PME = Sim` → PME;
  `Novos Domicílios` sem `PME = Sim` → Novos Domicílios; demais casos →
  Outros. `Os_Migração`, `Segmento` e `Tipo O.S 1` não são fallbacks de segmento.

### Alterado
- **Planilha completa (canônicas + aba Base) no loader e nos painéis:**
  `Contrato*` é a coluna de contrato preferencial (remoção de vazios e
  contagens) mesmo com `Contrato` presente; O.S. = Σ `Total` com
  prioridade sobre `Total de tarefas`; segmento segue Tipo de Atividade/GPON/PME
  sem fallback legado; motivo de fechamento externo
  prevalece como motivo da quebra; baixa aceita `Cód de Baixa 1` quando
  falta `Cód.Baixa`; cidade derivada também de `CEP/Código Postal`;
  `Concluiu Atividade` marca conclusão no grupo de status e na quebra;
  lista de atividades ganha Login do Técnico e Motivo de fechamento.

### Alterado
- **Redução para 4 telas (Main, Volumetria, Quebra Geral, Diário de
  Bordo):** páginas de Atividades e Produção do dia extintas
  (`app_pages/atividades.py`/`producao_dia.py` removidos com elas).
  Absorvido onde fez sentido: KPIs do dia, torre de controle e overview
  foram para a Main (`app_pages/visao_dia.py`) e a lista de atividades
  filtradas para a Volumetria; projeção da rota e painéis de detalhe
  (produtividade/carga/cidade/reincidência/heatmap/resumo gerencial)
  removidos. Diário de Bordo renumerado para a página 4; fontes do
  relatório-imagem (assets/fonts) removidas com o módulo órfão.

### Alterado
- **Volumetria e Quebra Geral ganharam páginas próprias**
  (`pages/3_Volumetria.py`, `pages/4_Quebra.py`; Diário de Bordo vira a
  página 5): `render_volumetria_page` migrado de `app_pages/producao_dia.py`
  para `app_pages/volumetria.py`, aba Quebra removida de Atividades e
  título da Quebra movido para o shell (`components.layout`). Home com os
  cinco destinos em duas linhas.

### Adicionado
- **CI (`.github/workflows/quality.yml`)** espelhando o Quality do Painel
  TOTALE: `pip check`, smoke de imports, `ruff check .` e `pytest -q`.
- **`pytest.ini`, `.ruff.toml`, `requirements-test.txt` e
  `requirements-dev.txt`** no padrão do painel-totale.
- **Este `CHANGELOG.md`**.
- **Sincronização automática** da planilha master (`services/sincronizacao.py`,
  URL em secrets `planilha_master.url`, cache `data/base_sincronizada.csv`).
- **`style.css`** compartilhado (base visual do Monitoria adaptada à TOTALE).
- **Sincronização lê a aba `Base`** do arquivo Rota ABCDM
  (`planilha_master.aba = "Base"` nos secrets, prioridade sobre a aba ROTA;
  a Home mostra a aba efetivamente lida).
- **Sincronização via Google Drive:** com
  `planilha_master.google_drive_file_id` cadastrado, a planilha é baixada
  do Drive (`uc?export=download`, fonte prioritária sobre Graph/URL direta;
  a Home indica “Google Drive” na fonte).
- **Reformulação completa das páginas (refatoração sênior):** shell único
  em `components/layout.py` (boot da página, upload/sync, KPIs, fonte da
  base e download CSV padronizados); wrappers de `pages/` e Home enxutos;
  design system consolidado só em `style.css` (sai o CSS inline de
  `componentes.py`, tipografia corporativa única sem seletor); Diário de
  Bordo dividido em helpers (barra lateral, lote, indicadores, grade,
  resumo); removidos código morto (seletor de tema, `render_cartao`,
  `_status_bucket`, coordenadas por cidade sem uso, classes CSS legadas)
  e divisores redundantes entre seções. Regras e métricas inalteradas.
- **Definições da aba Base nos indicadores:** Contratos = distintos de
  `Contrato*`; O.S. = Σ `Total`; quebra = Σ `Improdutivo` ÷ Σ `Total`
  (Quebra Geral e Volumetria ponderadas, com fallback às contagens
  atuais quando as colunas não existem).
- **Derivações da aba Base p/ os dashboards:** sem colunas canônicas, o
  loader preenche `Data` com o dia corrente (arquivo do dia), `Início`
  pelo `Período` (Manhã 08h/Tarde I 13h/Tarde II 17h), `Fim` pelo
  `Fim Janela` e `Cidade` pela faixa do CEP no ABCDM.
- **Cód.Baixa e Concat.Os da aba Base:** o preparo usa `Cód.Baixa`
  (código de 3 dígitos) como fonte das descrições/status de baixa e o
  `Concat.Os` como número da WO preferencial (fallback: `Contrato*`).
- **Colunas da aba Base (Rota ABCDM) mapeadas:** o loader traduz o schema
  alternativo (`Status.2`→Status da Atividade, `Status`→Status da Baixa,
  `Monitor`→Recurso, `Endereço Completo`→Endereço, `Contrato*`→Número da WO)
  e a sincronização/preparo passam a exigir só o mínimo (status+contrato),
  completando as demais canônicas no preparo.
- **Reorganização corporativa das telas (TOTALE navy):** cabeçalho padrão
  (`render_cabecalho_pagina`) na Home e nas 3 páginas, títulos de seção
  padronizados, KPIs/métricas e abas em tons corporativos no `style.css`;
  Home com cartões de acesso e sem emojis. Sem mudanças de regras/abas.
- **Leitura tolerante a extensão:** `load_activities` detecta XLSX/XLSM/CSV
  pelo conteúdo (assinatura ZIP/texto) quando o arquivo vem sem extensão
  ou com extensão divergente (ex.: download do Google Drive); `.xlsm`
  passou a ser aceito.
- **Código e ID de correlação dos erros Microsoft no diagnóstico:**
  recusas do Entra ID/Graph (HTTP não-200) passam a mostrar código
  (ex.: AADSTS), mensagem e o ID de correlação (`x-ms-request-id`) na Home.
- **Busca do Rota ABCDM por caminho no OneDrive:** com o app Entra
  credenciado, a sincronização lista a pasta `pasta_onedrive`
  (Área de Trabalho/Totale) da conta TOTALE e baixa o arquivo
  `arquivo_onedrive` encontrado, antes de tentar `/shares`/URL direta.
- **Diagnóstico de sincronização na Home:** o motivo real da falha de
  download/leitura (HTTP, HTML de login, colunas/aba) é registrado e
  exibido, em vez do aviso genérico de “a tentar estabelecer ligação”.
- **Ligação Microsoft Graph (app-only)** para a planilha master: token do
  tenant TOTALE via Entra ID (`microsoft_graph.*` em secrets) e download
  pelo `/shares` do Graph, com fallback para a URL direta; conta
  responsável em `planilha_master.conta_email`.

### Alterado
- **Dados separados por papel:** bases de runtime em `data/base/`
  (`ativos.csv`, `baixas.tsv`) e arquivo de exemplo em `data/exemplos/`.
- **Planilha master configurada nos secrets** (`planilha_master.url`)
  para sincronização automática.
- **Multipage nativa estilo Monitoria:** Home em `streamlit_app.py` + páginas
  numeradas em `pages/` (implementação em `app_pages/`); `config/` removido.
- **Entrypoint único `streamlit_app.py`** (shim `main.py` removido).

### Removido
- **`data/base_diaria/`** (saída legada do antigo robô) — suíte 100% verde.
- **`__pycache__` versionado** no Git.

## [2026-12-22]

### Resumo
- Páginas no padrão **Resumo + Detalhe** e navegação reduzida a 3 páginas
  (Atividades com a Quebra geral absorvida, Produção do dia e Diário de
  Bordo) — PR #29.
- Reestruturação na arquitetura do Painel TOTALE (`streamlit_app.py`,
  `config/`, `components/`, `pages/`, `services/`) — PR #30.
