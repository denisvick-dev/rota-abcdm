# rota-abcdm

Painel Streamlit para acompanhar as atividades da base ABCDM TOTALE.

O painel tem cinco páginas — **Atividades**, **Produção do dia**,
**Volumetria**, **Quebra Geral** e **Diário de Bordo** — e segue o padrão
**Resumo + Detalhe**: a aba **Resumo** concentra os indicadores principais
do dia e as abas de **Detalhe** empilham os painéis completos (tabelas,
gráficos e downloads), sem seletores escondendo conteúdo.
Em **Atividades** são três abas — **Resumo** (torre de controle e visão
geral), **Detalhe — Equipe e cidade** (produtividade, carga, cidade e resumo
gerencial) e **Detalhe — Operação** (quebras, reincidência, demanda e lista
de O.S.). **Produção do dia** traz, nas abas **Resumo** e **Detalhe**, o
acompanhamento da rota e a projeção de O.S.; a **Volumetria** (indicadores,
comparativo Escalados × Montados e detalhamentos do dia) e a **Quebra
Geral** (matriz executiva, análise detalhada e auditoria) têm páginas
próprias; o **Diário de Bordo** mantém os indicadores sempre visíveis e as
abas **Resumo**/**Detalhe**.

## Executar

```powershell
streamlit run streamlit_app.py
```

## Estrutura

Usa como base operacional o [Monitoria](https://github.com/elcioflaviano-dev/monitoria):
multipage nativa do Streamlit — `streamlit_app.py` é a Home (status da
sincronização) e cada painel é um script numerado em `pages/`
(`1_Atividades.py`, `2_Produção_do_dia.py`, `3_Volumetria.py`,
`4_Quebra.py`, `5_Diário_de_Bordo.py`) que
chama a implementação correspondente em `app_pages/`. A base diária pode
vir do upload manual (sidebar) ou da **sincronização automática** da
planilha master — arquivo **Rota ABCDM**, cuja aba **Base** é a lida
por padrão (`planilha_master.aba` nos secrets; fallback: aba ROTA) —
(`services/sincronizacao.py`): configure
`planilha_master.url` nos secrets e o painel baixa/atualiza a base sozinho
Se o arquivo estiver no **Google Drive**, basta cadastrar
`planilha_master.google_drive_file_id` (o ID do link de compartilhamento):
a sincronização baixa via `uc?export=download` como fonte prioritária —
o arquivo precisa estar compartilhado como “qualquer pessoa com o link”.
Com o app cadastrado, a sincronização localiza o arquivo
`arquivo_onedrive` (padrão: **Rota ABCDM**) na pasta `pasta_onedrive`
(padrão: **Área de Trabalho/Totale** — a pasta local
`C:\Users\<usuário>\OneDrive - TOTALE TECNOLOGIA\Área de Trabalho\Totale`
vista da nuvem) do OneDrive da conta responsável e baixa de lá; se não
encontrar, cai para o link compartilhado (`/shares`) e a URL direta.
Para links que exigem login TOTALE, cadastre também um app no Microsoft
Entra (tenant da conta `planilha_master.conta_email`) com a permissão de
aplicação **Files.Read.All** e preencha `microsoft_graph.tenant_id`,
`client_id` e `client_secret`: a sincronização passa a baixar via
Microsoft Graph (`/shares`, fallback para a URL direta). O e-mail é só o
responsável identificado — nunca coloque a senha da conta Microsoft nos
secrets.
(cache em `data/base_sincronizada.csv`, auto-refresh de 60s nas páginas de
dados). Dados ficam em `services/`, componentes visuais em
`components/` e o CSS compartilhado em `style.css`.

Para usar as páginas de dados (**Atividades**, **Produção do dia**,
**Volumetria** e **Quebra Geral**), carregue
a base diária em CSV ou XLSX pela sidebar — ou configure a sincronização
automática da planilha master nos secrets (`planilha_master.url`), caso em
que a base é baixada/atualizada automaticamente (cache local em
`data/base_sincronizada.csv`). A página **Lista de ativos** já inclui
um snapshot da planilha vinculada e aceita uma exportação CSV mais recente para
atualização.

A página **Volumetria** mostra o painel consolidado do dia, com a faixa da base
ativa (região e registros), os **Indicadores Gerais** (total alocado, executadas,
projeção final, meta, não executadas, baixadas e pendentes) e o comparativo
**Escalados × Montados**, que confronta os técnicos da base importada com a
escala fixa ajustável na própria página. A projeção final extrapola a taxa de
execução atual (executadas sobre baixadas) para todas as O.S. alocadas. Na aba **Detalhe** ficam empilhados Volumetria por equipe (monitor),
Volumetria por técnico, Detalhe por Monitor e Base Consolidada, todas com
download em CSV. Em todo o painel, O.S. são contadas pelo Número da WO distinta;
retornos, cancelados, suspensos e não concluídos ficam fora dos indicadores.

O painel oferece filtros por status, tipo de atividade, cidade, código e situação
da baixa, busca por técnico/endereço/contrato/ordem de serviço, indicadores,
gráficos, total de O.S. distintas e exportação dos resultados filtrados. A
referência de códigos e situações de baixa está em `data/base/baixas.tsv`; linhas
sem contrato preenchido são removidas antes da análise sempre que o CSV inclui
uma coluna cujo nome contém “contrato”.

As abas **Produtividade por técnico** e **Desempenho por cidade** mostram
indicadores, gráficos, mapa por cidade e um resumo exportável em CSV.

No resumo por técnico, cada técnico das OS é cruzado com `data/base/ativos.csv` pelo
nome, pelo login ou pelo RE, ignorando acento, caixa e pontuação. A tabela e o
CSV passam a mostrar RE, login, monitor, base e situação, e quem não aparece na
lista é sinalizado como **Fora da lista** (com um aviso e o indicador “Fora da
lista”). Quando o mesmo nome aparece duas vezes na lista, vale o cadastro ativo.

A navegação também inclui a **Lista de ativos**, com filtro padrão para técnicos
ativos, pesquisa por RE/login/nome e filtros por situação, base, unidade e monitor.
A lista inicial é um snapshot da aba vinculada e pode ser atualizada na própria
página enviando a exportação CSV mais recente da planilha.

A página **Quebra Geral** segue o layout da página de mesmo nome do Painel
TOTALE e é dividida em três seções: **Resumo executivo** (matriz de quebra por
monitor × segmento — Novos Domicílios, PME, Migração e Outros — com meta de 20%
e 25% para migração, linha TOTAL GERAL e quebra detalhada por monitor, técnico,
cidade ou base), **Análise detalhada** (cenários otimista/base/pessimista,
projeção personalizada com conversão necessária, rankings, Pareto de motivos de
baixa e fila priorizada de backoffice) e **Auditoria** (como as linhas
carregadas viraram O.S. classificadas, com conferência da coluna de status da
planilha). A aba usa fonte única de dados: a base diária já carregada, com o
segmento vindo da coluna **Tipo O.S 1** e o cálculo feito em **tarefas** (coluna
`Total de tarefas`, contada uma única vez por contrato). A quebra é sempre
**Σ Improdutivo ÷ Σ Total** (ponderada pelas colunas da aba Base) —
pendentes em rota entram apenas nas projeções.

A nomenclatura segue as definições da aba Base: **Contratos** = valores
distintos de `Contrato*` e **O.S.** = soma da coluna `Total` (nas bases
canônicas, `Total de tarefas`). Por isso a matriz mostra as colunas
“Tarefas” e “Contratos”, e a quebra é sempre percentual de tarefas (O.S.),
nunca de contratos. Toda seção permite baixar o resultado em CSV.

A seção de acompanhamento da página **Produção do dia** usa a mesma base de atividades diária,
com data selecionável, projeção configurável por técnico, comparação de entrada e
saída de contratos entre datas, quebra por tipo e resumo por monitor. A projeção
padrão usa média prevista de 5,3 O.S. por técnico e meta de quebra de 20%; ambos
os parâmetros podem ser ajustados na interface.
