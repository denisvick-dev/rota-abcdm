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

O painel oferece filtros por status, tipo de atividade e cidade, busca por
técnico/endereço/ordem de serviço, indicadores, gráficos e exportação dos
resultados filtrados.
