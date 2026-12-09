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
`data/base_diaria/robo_base_diaria.json` (com histórico no
`data/base_diaria/robo_base_diaria.log`).

Pasta padrão (o `%USERPROFILE%` evita fixar o usuário do Windows):

```
%USERPROFILE%\OneDrive - TOTALE TECNOLOGIA\Área de Trabalho\Base Diária
```

### Automático no painel (sem cliques)

Com `atualizacao_automatica = true` na `[robo]` da `secrets.toml`, o painel:

1. na abertura, carrega a base mais recente que o robô já copiou;
2. confere a pasta a cada `intervalo_painel` segundos e recarrega sozinho
   quando o robô copia uma planilha mais nova;
3. mostra no rodapé da sidebar o arquivo em uso; se você enviar um arquivo
   manualmente, ele vale até a próxima base do robô aparecer.

Na página **Lista de ativos** o mesmo comportamento vale para o CSV de ativos.
Os botões **Buscar base mais recente** e **Carregar <arquivo>** continuam lá
para forçar uma atualização imediata.

### Já configurado nesta máquina

A `secrets.toml` já aponta para a pasta real:

```
C:\Users\denis.vick\OneDrive - TOTALE TECNOLOGIA\Área de Trabalho\Base Diária
```

e o painel está em `sincronizar_na_origem = true`: **ele mesmo copia a base**
da pasta do OneDrive ao abrir e a cada 60 s, sem depender da tarefa agendada.
O `configurar_base_diaria.bat` faz a instalação completa com duplo clique:
encontra o Python, instala as bibliotecas que faltarem, confere a pasta, copia a
base, cria a tarefa do Windows e abre o painel. O Python é procurado no PATH,
no launcher `py`, em `%LocalAppData%\Programs\Python`, `Program Files`,
Anaconda e `.venv` do projeto; se não achar, o próprio `.bat` mostra como
instalar (`instalar_python.bat` usa o `winget`).

Se o Python estiver em outro lugar, não precisa mexer no PATH:

```powershell
configurar_base_diaria.bat "C:\Python313\python.exe"
```

### Configurar a máquina (recomendado)

Um único comando encontra a pasta real do OneDrive, copia a base mais recente,
grava a seção `[robo]` da `secrets.toml` e cria a tarefa agendada:

```powershell
# na pasta do projeto
.\configurar_windows.ps1
# ou, se o Windows bloquear scripts:
powershell -ExecutionPolicy Bypass -File .\configurar_windows.ps1
```

O script pede o caminho só quando não encontra sozinho. Para simular a
descoberta sem alterar nada: `python robo.py --configurar --sem-copiar --json`
(mostra a pasta que seria usada). Dá para apontar tudo:

```powershell
.\configurar_windows.ps1 -Pasta "D:\Base Diária" -IntervaloMinutos 15 -IntervaloPainel 120
.\configurar_windows.ps1 -SemTarefa     # só copia e grava a configuração do painel
```

O equivalente sem tarefa agendada é `python robo.py --configurar`
(`--pasta`, `--destino`, `--intervalo-painel`, `--sem-copiar`, `--json`).
A busca automática entende `Área de Trabalho`/`Area de Trabalho`/`Desktop`,
OneDrive de outra conta (`OneDrive - Contoso`) e pastas extras.

### Automático no Windows

| Arquivo | O que faz | Quando usar |
| --- | --- | --- |
| `configurar_base_diaria.bat` | Duplo clique: configura a pasta já definida, cria a tarefa e abre o painel | Uso do dia a dia |
| `configurar_windows.ps1` | Faz tudo acima de uma vez (pasta + cópia + painel + tarefa) | Primeira configuração |
| `instalar_tarefa_windows.ps1` | Cria a tarefa **Robô Base Diária** no Agendador: roda no logon e repete a cada 30 min | Só a tarefa (pasta já configurada) |
| `criar_atalho_inicializacao.ps1` | Atalho na pasta Iniciar: roda `pythonw robo.py --automatico --intervalo 300` a cada login | Alternativa sem tarefa agendada |
| `robo_automatico.bat` | Inicia o modo automático agora, em segundo plano | Teste rápido |

Todos usam `pythonw`, então nenhuma janela preta fica aberta; o resultado
fica em `data/base_diaria/robo_base_diaria.log`. Para mudar o intervalo da
tarefa antes de instalar: `$env:ROTA_INTERVALO_MIN = 15`. Para remover:
`Unregister-ScheduledTask -TaskName "Robô Base Diária" -Confirm:$false`.

### Pelo PowerShell / manual

```powershell
python robo.py                      # copia a base mais recente
python robo.py --sem-copiar --json  # só informa o arquivo mais novo
python robo.py --configurar                   # acha a pasta, copia e grava a secrets.toml
python robo.py --automatico --intervalo 300   # fica vigiando a pasta
python robo.py --pasta "D:\Base Diária" --destino "D:\rota\data\base_diaria"
```

O `atualizar_base.bat` faz uma cópia com duplo clique.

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

```toml
# Automático no painel
atualizacao_automatica = true
intervalo_painel = 60   # segundos entre as verificações (mínimo 15)
sincronizar_na_origem = true  # o painel roda o robô sozinho
```

Também é possível usar as variáveis de ambiente `ROTA_BASE_DIARIA`,
`ROTA_BASE_DIARIA_DESTINO`, `ROTA_BASE_DIARIA_EXTRAS` (pastas separadas por
`;`) e `ROTA_BASE_DIARIA_INTERVALO`, que têm precedência sobre o padrão.

### Testes

```powershell
python -m pytest tests/test_robo.py
```
