# Painel ABCDM

Painel Streamlit que acompanha as atividades da operação ABCDM TOTALE.

| Página | O que mostra |
| --- | --- |
| **Início** | Números do dia, O.S. por monitor, motivos de quebra e resumo para o WhatsApp |
| **Volumetria** | Volume e projeção por equipe e técnico, Escalados × Montados e lista de atividades |
| **Quebra Geral** | Quebra por monitor e segmento, causas, projeção do fechamento, backoffice, auditoria e resumo da quebra para o WhatsApp |
| **Diário de Bordo** | Status diário da equipe, gravado na planilha do Google |

## Executar

Requer Python 3.12.

```powershell
pip install -r requirements.txt
streamlit run streamlit_app.py
```

Para desenvolver:

```powershell
pip install -r requirements-dev.txt
pytest
ruff check .
ruff format .
```

## De onde vêm os dados

1. **Arquivo enviado** pela barra lateral (CSV, XLSX ou XLSM). Vale em todas as
   páginas até você escolher "Voltar à planilha sincronizada".
2. **Planilha master**, conferida a cada 120 segundos em segundo plano (um
   download para todos os usuários). Se a nuvem falhar, o painel avisa e usa a
   última base salva em `data/base_sincronizada.csv`.

A planilha master é encontrada pelo `google_drive_file_id` de
`data/base/planilha_master.toml`, que fica no repositório justamente para o app
publicado (onde não há `st.secrets`). O que estiver em `.streamlit/secrets.toml`
tem prioridade sobre esse arquivo, que não guarda credencial nenhuma.

Quando a planilha muda, a tela se atualiza sozinha em até 15 segundos depois do
download, sem perder filtros, aba aberta nem rolagem. Com o resumo do WhatsApp
aberto, ela espera a janela fechar. **Atualizar agora**, no topo dos painéis,
baixa a planilha na hora.

A linha do topo mostra dois horários: **salva** é o último salvamento da planilha
no Excel, ou seja, de quando são os números; **conferida** é a última vez que o
painel a baixou. Se a base for de outro dia, a data aparece em destaque.

Os três painéis abrem na data mais recente da base. Linhas sem contrato são
descartadas. As referências ficam em `data/base/`: `baixas.tsv` (códigos de
baixa), `ativos.csv` (técnicos, monitores e bases) e `planilha_master.toml`
(de onde vem a planilha master).

## Regras de cálculo

Todas as páginas usam a mesma base classificada, em `services/ordens.py`.

- **O.S.** = soma da coluna `Total` (ou `Total de tarefas`). Cada Número da WO
  conta uma vez, mesmo repetido na planilha; sem a coluna, vale 1.
- **Contratos** = valores distintos de `Contrato`. Na aba Base, `Contrato*` é só
  um marcador (1 por linha) e não serve para contar.
- **Quebra** = `Improdutivo` ÷ (`Total` − pendentes). Meta: 20%; 25% em Migração.
- **Projeção** = total de O.S. × taxa de execução atual.
- **Quebra sem a baixa 106** (resumo do WhatsApp) = igual à quebra, sem contar
  cliente ausente entre as não executadas.
- Canceladas, suspensas e retornos ficam fora da conta.

| Segmento | Regra |
| --- | --- |
| Novos Domicílios | Tipo Atividade = Novos Domicílios, inclusive as PME |
| PME | Tipo Atividade = Novos Domicílios e PME = Sim |
| Migração | Tipo Atividade = Mudança de Pacote e GPON = Sim |
| Outros | Todo o resto |

O tipo vem da coluna `Tipo Atividade`. A coluna `Tipo de Atividade`, do TOA, traz
"Normal" e só é usada quando a primeira não existe.

As PME aparecem nas duas primeiras linhas, então os segmentos somam mais que o
total. No Backoffice e na base classificada cada O.S. aparece uma vez, e as PME
saem como PME.

## Configuração

Duas fontes, nesta ordem: `.streamlit/secrets.toml` e, para o que falta,
`data/base/planilha_master.toml` (versionado, só identificação — sem credencial).
O arquivo do repositório é o que faz o link publicado abrir com os dados do dia.
Nunca coloque a senha da conta Microsoft nos secrets.

| Chave | Uso |
| --- | --- |
| `planilha_master.google_drive_file_id` | ID do arquivo no Google Drive, compartilhado com "qualquer pessoa com o link". Tem prioridade |
| `planilha_master.url` | Link do OneDrive/SharePoint, ou do Drive |
| `planilha_master.aba` | Aba a ler. Padrão: `Base`; depois, `ROTA` |
| `planilha_master.conta_email`, `pasta_onedrive`, `arquivo_onedrive` | Onde procurar o arquivo no OneDrive |
| `microsoft_graph.tenant_id`, `client_id`, `client_secret` | App do Microsoft Entra com `Files.Read.All`, para links que exigem login |
| `gcp_service_account` | Conta de serviço com acesso de edição ao Diário de Bordo |

Se o painel abrir vazio dizendo que não sabe de onde ler a planilha master, falta
preencher `data/base/planilha_master.toml` (ou a seção `[planilha_master]` dos
secrets) no servidor onde ele está publicado.

## Estrutura

- `streamlit_app.py` e `pages/`: as quatro páginas
- `components/`: barra lateral, carga da base, tabelas, cartões e gráficos
- `services/`: leitura, sincronização, regras e tabelas, sem elementos de tela
- `assets/fonts/`: Inter e Manrope para a imagem do WhatsApp (licença OFL),
  reduzidas ao alfabeto latino e com algarismos de mesma largura
- `style.css` e `.streamlit/config.toml`: visual
- `tests/`: não acessam a rede
