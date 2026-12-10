# rota-abcdm

Painel Streamlit para acompanhar as atividades da base ABCDM TOTALE.

## Executar

```powershell
streamlit run main.py
```

Para usar as páginas **Atividades** e **Acompanhamento e projeção**, carregue
a base diária em CSV ou XLSX pela sidebar. A página **Lista de ativos** já inclui
um snapshot da planilha vinculada e aceita uma exportação CSV mais recente para
atualização.

A página **Volumetria** mostra o painel consolidado do dia, com a faixa da base
ativa (região e registros), os **Indicadores Gerais** (total alocado, executadas,
projeção final, meta, não executadas, baixadas e pendentes) e o comparativo
**Escalados × Montados**, que confronta os técnicos da base importada com a
escala fixa ajustável na própria página. A projeção final extrapola a taxa de
execução atual (executadas sobre baixadas) para todas as O.S. alocadas. Nas
**Análises Detalhadas** ficam as abas Equipes (volumetria por monitor), Técnicos
(Escalados × Montados), Detalhe por Monitor e Base Consolidada, todas com
download em CSV. Em todo o painel, O.S. são contadas pelo Número da WO distinta;
retornos, cancelados, suspensos e não concluídos ficam fora dos indicadores.

O painel oferece filtros por status, tipo de atividade, cidade, código e situação
da baixa, busca por técnico/endereço/contrato/ordem de serviço, indicadores,
gráficos, total de O.S. distintas e exportação dos resultados filtrados. A
referência de códigos e situações de baixa está em `data/baixas.tsv`; linhas
sem contrato preenchido são removidas antes da análise sempre que o CSV inclui
uma coluna cujo nome contém “contrato”.

As abas **Produtividade por técnico** e **Desempenho por cidade** mostram
indicadores, gráficos, mapa por cidade e um resumo exportável em CSV.

No resumo por técnico, cada técnico das OS é cruzado com `data/ativos.csv` pelo
nome, pelo login ou pelo RE, ignorando acento, caixa e pontuação. A tabela e o
CSV passam a mostrar RE, login, monitor, base e situação, e quem não aparece na
lista é sinalizado como **Fora da lista** (com um aviso e o indicador “Fora da
lista”). Quando o mesmo nome aparece duas vezes na lista, vale o cadastro ativo.

A navegação também inclui a **Lista de ativos**, com filtro padrão para técnicos
ativos, pesquisa por RE/login/nome e filtros por situação, base, unidade e monitor.
A lista inicial é um snapshot da aba vinculada e pode ser atualizada na própria
página enviando a exportação CSV mais recente da planilha.

O painel **Acompanhamento e projeção** usa a mesma base de atividades diária,
com data selecionável, projeção configurável por técnico, comparação de entrada e
saída de contratos entre datas, quebra por tipo e resumo por monitor. A projeção
padrão usa média prevista de 5,3 O.S. por técnico e meta de quebra de 20%; ambos
os parâmetros podem ser ajustados na interface.
