# Painel ABCDM

Painel Streamlit que acompanha as atividades da operação ABCDM TOTALE.

| Página | O que mostra |
| --- | --- |
| **Início** | Números do dia, O.S. por monitor, motivos de quebra e resumo para o WhatsApp |
| **Volumetria** | Volume e projeção por equipe e técnico, Escalados × Montados e lista de atividades |
| **Quebra Geral** | Quebra por monitor e segmento, causas, projeção do fechamento, backoffice e auditoria |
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
2. **Planilha master**, baixada a cada 120 segundos (um download para todos os
   usuários). Se a nuvem falhar, o painel usa a última base salva em
   `data/base_sincronizada.csv`.

Os três painéis abrem na data mais recente da base. Linhas sem contrato são
descartadas. As referências ficam em `data/base/`: `baixas.tsv` (códigos de
baixa) e `ativos.csv` (técnicos, monitores e bases).

## Regras de cálculo

Todas as páginas usam a mesma base classificada, em `services/ordens.py`.

- **O.S.** = soma da coluna `Total` (ou `Total de tarefas`). Cada Número da WO
  conta uma vez, mesmo repetido na planilha; sem a coluna, vale 1.
- **Contratos** = valores distintos de `Contrato*` (ou `Contrato`).
- **Quebra** = `Improdutivo` ÷ (`Total` − pendentes). Meta: 20%; 25% em Migração.
- **Projeção** = total de O.S. × taxa de execução atual.
- Canceladas, suspensas e retornos ficam fora da conta.

| Segmento | Regra |
| --- | --- |
| PME | Tipo de Atividade = Novos Domicílios e PME = Sim |
| Novos Domicílios | Tipo de Atividade = Novos Domicílios, sem PME = Sim |
| Migração | Tipo de Atividade = Mudança de Pacote e GPON = Sim |
| Outros | Todo o resto |

## Configuração (`.streamlit/secrets.toml`)

Nunca coloque a senha da conta Microsoft nos secrets.

| Chave | Uso |
| --- | --- |
| `planilha_master.google_drive_file_id` | ID do arquivo no Google Drive, compartilhado com "qualquer pessoa com o link". Tem prioridade |
| `planilha_master.url` | Link do OneDrive/SharePoint, ou do Drive |
| `planilha_master.aba` | Aba a ler. Padrão: `Base`; depois, `ROTA` |
| `planilha_master.conta_email`, `pasta_onedrive`, `arquivo_onedrive` | Onde procurar o arquivo no OneDrive |
| `microsoft_graph.tenant_id`, `client_id`, `client_secret` | App do Microsoft Entra com `Files.Read.All`, para links que exigem login |
| `gcp_service_account` | Conta de serviço com acesso de edição ao Diário de Bordo |

## Estrutura

- `streamlit_app.py` e `pages/`: as quatro páginas
- `components/`: barra lateral, carga da base, tabelas, cartões e gráficos
- `services/`: leitura, sincronização, regras e tabelas, sem elementos de tela
- `style.css` e `.streamlit/config.toml`: visual
- `tests/`: não acessam a rede
