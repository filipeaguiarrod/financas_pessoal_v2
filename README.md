# Finanças Pessoal v2

## Ideia Geral do Repositório

Interface Streamlit para padronizar e processar extratos e faturas (CSV, XLS e PDF) de diferentes instituições financeiras:

- XP Investimentos
- Conta Itaú (PDF exportado do app ou XLS)
- Conta Bradesco (CSV)
- Cartão Nubank

## Funcionalidades

### Aba Cartão de Crédito (`app.py`)
- **Importação flexível de faturas (XP e Nubank):**
  - Upload manual de arquivo `.csv`.
  - Busca automática via `financas_backend` (configurado em `FINANCAS_API_URL` no `.env`):
    - **XP Investimentos:** busca o `.csv` mais recente da pasta configurada no Google Drive (`GET /invoices/xp/latest`).
    - **Nubank:** busca em tempo real o anexo `.csv` do e-mail mais recente de fatura no Gmail (`GET /invoices/nubank/latest`).
- **Classificação e Enriquecimento:**
  - Classifica automaticamente as transações na ordem: **Regras do usuário** (`rules_classifier`) → **Histórico no PostgreSQL** (`primary_classifier`) → **Modelo de Machine Learning** (`secondary_classifier`, via [financial_category_model](https://github.com/filipeaguiarrod/financial_category_model)).
  - Enriquecimento opcional multi-origem de lançamentos de e-commerce (**Amazon**, **Shopee** e **Mercado Livre**) a partir da tabela `ecommerce_orders`, padronizando os nomes de forma enxuta (`AMZ - <Descrição>`, `Shopee - <Descrição>`, `MELI - <Descrição>`).
  - **Reclassificação pela descrição rica do produto:** quando ambos os toggles (*Classificar transações ?* e *Enriquecer ecommerce ?*) estão ativos — tanto no match automático quanto na resolução manual de casos ambíguos — a **descrição real do produto** (sem o prefixo/ruído da operadora) é enviada novamente para toda a cadeia de classificação (incluindo o modelo de Machine Learning), substituindo a categoria genérica pela categoria inferida do produto.
- **Conciliação Integrada com Google Sheets:**
  - Identifica automaticamente o banco (`xp` → `G4:J98` ou `nubank` → `G99:J200`) e a aba do mês atual.
  - Lê os lançamentos atuais da planilha via backend (`GET /sheets/card-block`), reconcilia mantendo a fatura oficial como verdade absoluta e exibe a comparação **Fatura Anterior (Sheets)** vs **Fatura Conciliada (Atual)** com confirmação de batimento.
  - Permite editar categorias inline na tabela e enviar o bloco reconciliado diretamente para o Google Sheets (`POST /sheets/card-block`) com confirmação explícita.

### Aba Conta Corrente (`app.py`)
- **Importação automática via Google Drive (`financas_backend`) e upload manual:**
  - Botão único **"📥 Buscar Itaú + Bradesco (Drive)"** (além de busca individual e upload manual de `.pdf`/`.xls` para Itaú e `.csv` para Bradesco):
    - **Itaú (`GET /statements/itau/latest`):** baixa o extrato `.pdf` mais recente do Google Drive e extrai apenas os lançamentos efetivados com `pdfplumber` (ignorando cabeçalho de saldos/limites, `Lançamentos futuros`, linhas de saldo diário e `Posição consolidada`), montando a descrição no formato `<Tipo> - <Descrição>`.
    - **Bradesco (`GET /statements/bradesco/latest`):** baixa o extrato `.pdf` mais recente do Bradesco Celular no Google Drive (preservando o descritivo completo de 2 linhas em `Histórico`, com fallback para `.csv`), diferenciado automaticamente dos PDFs do Itaú na mesma pasta.
- **Consolidação automática, Classificação e Conciliação com Google Sheets (`A4:E1000`):**
  - Ao carregar Itaú e Bradesco, consolida ambos automaticamente removendo rendimentos automáticos, pagamentos de fatura (XP/Nubank) e transferências internas entre as duas contas.
  - Permite definir uma **data de corte inicial**, lê o bloco atual `A4:E1000` via backend (`GET /sheets/checking-block`), realiza **união preservando lançamentos já existentes no Sheets** (inclusive os que saíram da janela móvel do extrato), oferece **checkbox `Incluir` por linha** com **memória automática no PostgreSQL** (`checking_ignored_transactions`, pré-desmarcando itens ignorados em conciliações anteriores), permite editar categorias inline e grava diretamente na aba do mês (`POST /sheets/checking-block`) com confirmação explícita ou via cópia TSV.

### Módulo de Análise de Parcelas (`pages/installments.py`)
Analisa as parcelas das faturas dos cartões (XP e Nubank), facilitando o acompanhamento de despesas parceladas:
- **Busca automática via `financas_backend`:** botões para carregar **XP + Nubank juntos**, **só XP (Drive)** ou **só Nubank (Gmail)**, além de upload manual de múltiplos CSVs.
- Gera crosstable de projeção mensal e gráficos analíticos consolidados (participação por banco, por estabelecimento e evolução mensal).

### Aba E-commerce
Processa dados de compras em lojinhas online através de HTML tabulado, ajudando na organização e categorização de gastos com e-commerce.
- Shopee
- Amazon
- Mercado Livre (não mostra preços)

Basta copiar o html nas páginas de pedidos e colar no campo indicado para gerar a tabela de compras.

### Aba Backoffice
Agrupa ferramentas administrativas integradas ao banco de dados:
- **Regras do Usuário**: Interface para cadastrar, editar ou remover regras personalizadas de classificação baseadas no nome do estabelecimento.
- **Painel de ETL (`pages/etl.py`)**: Controle integrado com a API `financas_backend` organizado em três abas:
  - **ETL Mensal & Banco**: aciona novas cargas mensais (`POST /run-etl`), monitora o status em segundo plano (`GET /run-status`) e permite visualizar os lançamentos de conta corrente e cartão de crédito salvos no PostgreSQL por mês de competência.
  - **ETL Anual & Backup**: exibe o resumo dos anos carregados em `annual_balances`, executa sincronizações anuais (`POST /sync-annual` com suporte a `drive`, `auto`, `csv`, `dry_run`, `run_backup` e opções avançadas de `IMPORTRANGE`), dispara backups anuais de `Gastos Banco_V19` no Google Drive (`POST /backup/gastos-sheet`) e permite cadastrar/atualizar o **saldo real observado de investimentos no fechamento anual (`12/YYYY`)** por carteira (`A`, `B`, `C`, `D`) na tabela `annual_investments`.
  - **Sync E-commerce & Matching**: sincroniza pedidos de e-commerce (`POST /sync-ecommerce`) e configura as regras de matching salvas no PostgreSQL.
- **Histórico Financeiro (`pages/data_analysis.py`)**: Dashboard interativo sobre `annual_balances` e `annual_investments` com agrupamento alternável entre **Anual** e **Mensal**, filtro de períodos/anos, KPIs com sparklines (**Receita**, **Saídas**, **Despesas** e **Saldo Líquido**), evolução de **Investimentos** (fluxo líquido `Aporte − Resgate` com detalhamento de aportes brutos/resgates + aba factual de **Patrimônio Real Observado (`12/YYYY`) vs Previsto na Planilha** e delta anual em R\$ por carteira `A/B/C/D`) e análise de **oscilação por Categoria ou Macro-Categoria** ao longo do tempo.

## Configuração (`.env`)
Nenhuma credencial, token ou URL privada é versionada no repositório. Configure localmente no arquivo `.env`:
- `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_SCHEMA`
- `FINANCAS_API_URL` — URL base da API `financas_backend` (ex.: `http://localhost:7555`)
- `CLASSIFICATION_MODEL_API`, `OPENAI_API_KEY`, `GOOGLE_API_KEY`
