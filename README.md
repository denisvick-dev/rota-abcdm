# rota-abcdm

Painel Streamlit para acompanhar as atividades da base ABCDM TOTALE.

## Executar

```powershell
streamlit run main.py
```

Para usar as páginas **Atividades** e **Acompanhamento e projeção**, use o botão
**Buscar base mais recente** da sidebar (o robô descrito abaixo copia a planilha
mais nova da pasta Base Diária do OneDrive) ou carregue manualmente a base
em CSV/XLSX. A página **Lista de ativos** já inclui um snapshot da
planilha vinculada e aceita uma exportação CSV mais recente para atualização.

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

## Robô da Base Diária

O painel usa a planilha de atividades carregada na sidebar. Para não precisar
procurar o arquivo toda vez, o script `robo.py` localiza a base mais recente na
pasta do OneDrive, copia para `data/base_diaria` e registra a escolha em
`data/base_diaria/robo_base_diaria.json`.

Pasta padrão (o `%USERPROFILE%` evita fixar o usuário do Windows):

```
%USERPROFILE%\OneDrive - TOTALE TECNOLOGIA\Área de Trabalho\Base Diária
```

### Pelo painel

Na sidebar de **Atividades** e **Acompanhamento e projeção** clique em
**Buscar base mais recente** e depois em **Carregar <arquivo>** — o mesmo
arquivo continua valendo nas duas abas. Na página **Lista de ativos**, o mesmo
botão fica em *Robô da Base Diária* e a planilha encontrada substitui o
snapshot enquanto estiver carregada.

### Pelo PowerShell / Agendador de Tarefas

```powershell
python robo.py                      # copia a base mais recente
python robo.py --sem-copiar --json  # só informa o arquivo mais novo
python robo.py --pasta "D:\Base Diária" --destino "D:\rota\data\base_diaria"
```

O `atualizar_base.bat` faz o mesmo com duplo clique. Para rodar sozinho no
login do Windows, execute uma vez o `criar_atalho_inicializacao.ps1`
(botão direito → *Executar com PowerShell*).

Regras da escolha do arquivo: entram apenas `.csv` e `.xlsx`; são ignorados
temporários do Office (`~$...`, `.tmp`, `.crdownload`) e subpastas. Vence a
maior data de modificação e, em empate, o nome do arquivo. A cópia é feita com
`shutil.copy2`, preservando as datas, e uma segunda execução sem mudanças não
copia de novo. Se nada for encontrado, o robô devolve uma mensagem clara
(arquivo inexistente, pasta vazia, OneDrive fora do ar) em vez de um traceback.

### Configuração (`st.secrets`)

A seção `[robo]` da `.streamlit/secrets.toml` permite trocar os caminhos e
listar pastas extras — o OneDrive às vezes troca "Área de Trabalho" por
"Desktop". No TOML, escreva cada barra invertida em dobro (ou use `/`):

```toml
[robo]
pasta_base_diaria = "%USERPROFILE%\\OneDrive - TOTALE TECNOLOGIA\\Área de Trabalho\\Base Diária"
pastas_extras = ["%USERPROFILE%\\OneDrive - TOTALE TECNOLOGIA\\Desktop\\Base Diária"]
pasta_destino = "data/base_diaria"
```

Também é possível usar as variáveis de ambiente `ROTA_BASE_DIARIA` e
`ROTA_BASE_DIARIA_DESTINO`, que têm precedência sobre o padrão.

### Testes

```powershell
python -m pytest tests/test_robo.py
```
