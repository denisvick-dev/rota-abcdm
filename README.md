# rota-abcdm

Painel Streamlit para acompanhar as atividades da base ABCDM TOTALE.

## Executar

```powershell
streamlit run main.py
```

Por padrão, o painel procura `Atividades-ABCDM-TOTALE_05_12_26.csv` em
`OneDrive - TOTALE TECNOLOGIA/Área de Trabalho/Base Diária`, dentro da pasta
do usuário. Para usar outro arquivo, carregue um CSV na página ou defina a
variável de ambiente `ACTIVITIES_CSV_PATH` antes de iniciar o app.

O painel oferece filtros por status, tipo de atividade, cidade, código e situação
da baixa, busca por técnico/endereço/contrato/ordem de serviço, indicadores,
gráficos, total de O.S. distintas e exportação dos resultados filtrados. A
referência de códigos e situações de baixa está em `data/baixas.tsv`; linhas sem
contrato preenchido são
removidas antes da análise sempre que o CSV inclui uma coluna cujo nome contém
“contrato”.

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
