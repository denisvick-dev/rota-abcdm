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
gráficos e exportação dos resultados filtrados. A referência de códigos e
situações de baixa está em `data/baixas.tsv`; linhas sem contrato preenchido são
removidas antes da análise sempre que o CSV inclui uma coluna cujo nome contém
“contrato”.
