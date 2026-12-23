import streamlit as st
import requests
import datetime
import os
import pandas as pd
from dotenv import load_dotenv
from src.sidebars import Navbar
from src import annual_history

load_dotenv()

# Configuração da API (usa FINANCAS_API_URL do .env com fallback para o servidor local)
API_URL = (os.environ.get("FINANCAS_API_URL") or "http://192.168.3.4:7555").strip().rstrip("/")

st.set_page_config(page_title="Painel de Controle ETL", layout="wide")
Navbar()

# Estilos CSS customizados minimalistas
st.markdown("""
<style>
    .api-meta-badge {
        background-color: #f0f2f6;
        padding: 0.2rem 0.5rem;
        border-radius: 0.2rem;
        font-weight: 500;
        font-size: 0.9rem;
    }
</style>
""", unsafe_allow_html=True)

st.title("Painel de Controle ETL")
st.caption("Gerenciamento e monitoramento do pipeline de extração, transformação e carga (ETL).")

# Função para testar conexão com a API e buscar metadados
@st.cache_data(ttl=10)
def check_api_connection():
    try:
        response = requests.get(API_URL + "/", timeout=3)
        if response.status_code == 200:
            return True, response.json()
    except Exception:
        pass
    return False, {}

is_online, api_meta = check_api_connection()

if not is_online:
    st.error(f"API de ETL Offline - Não foi possível conectar ao servidor {API_URL}.")
    st.info("Verifique se o servidor local na porta 7555 está ativo e acessível na rede.")
    st.stop()

# Cabeçalho de Metadados da API
col_meta1, col_meta2, col_meta3 = st.columns(3)
with col_meta1:
    st.markdown(f"Serviço: <span class='api-meta-badge'>{api_meta.get('name', 'Finanças ETL API')}</span>", unsafe_allow_html=True)
with col_meta2:
    st.markdown(f"Status: <span class='api-meta-badge' style='color:#2e7d32;'>ONLINE</span>", unsafe_allow_html=True)
with col_meta3:
    st.markdown(f"Versão: <span class='api-meta-badge'>v{api_meta.get('version', '1.0.0')}</span>", unsafe_allow_html=True)

st.divider()

from src import postgres as ps

try:
    psql = ps.PostgresUploader()
    db_conn_ok = True
    db_conn_err = ""
except Exception as e:
    psql = None
    db_conn_ok = False
    db_conn_err = str(e)

tab_etl, tab_annual, tab_ecommerce = st.tabs([
    "🔄 ETL Mensal & Banco",
    "📅 ETL Anual & Backup",
    "🛒 Sync E-commerce & Matching",
])

with tab_etl:

    # Layout em duas colunas principais
    col_left, col_right = st.columns([1, 1.2], gap="large")

    # Coluna Esquerda: GET /latest-dates (Datas Atuais de Carga)
    with col_left:
        st.subheader("Últimas Datas de Carga")
        st.write("Dados mais recentes carregados no banco de dados:")

        if st.button("Atualizar Datas", use_container_width=True):
            st.cache_data.clear()
            st.rerun()

        try:
            dates_resp = requests.get(f"{API_URL}/latest-dates", timeout=5)
            if dates_resp.status_code == 200:
                dates_data = dates_resp.json()

                # Conta Corrente
                chk = dates_data.get("checking_account", {})
                st.markdown("### Conta Corrente")
                col1, col2 = st.columns(2)
                with col1:
                    st.metric("Transação Recente", chk.get("max_data", "N/A"))
                with col2:
                    st.metric("Competência Máxima", chk.get("max_dt_competencia", "N/A"))

                created_at_chk = chk.get("max_created_at", "N/A")
                if created_at_chk != "N/A":
                    try:
                        dt_parsed = datetime.datetime.fromisoformat(created_at_chk.split('.')[0])
                        created_at_chk = dt_parsed.strftime("%d/%m/%Y %H:%M:%S")
                    except Exception:
                        pass
                st.caption(f"Última sincronização: `{created_at_chk}`")

                st.write("")

                # Cartão de Crédito
                cc = dates_data.get("credit_card", {})
                st.markdown("### Cartão de Crédito")
                col3, col4 = st.columns(2)
                with col3:
                    st.metric("Transação Recente", cc.get("max_data", "N/A"))
                with col4:
                    st.metric("Competência Máxima", cc.get("max_dt_competencia", "N/A"))

                created_at_cc = cc.get("max_created_at", "N/A")
                if created_at_cc != "N/A":
                    try:
                        dt_parsed = datetime.datetime.fromisoformat(created_at_cc.split('.')[0])
                        created_at_cc = dt_parsed.strftime("%d/%m/%Y %H:%M:%S")
                    except Exception:
                        pass
                st.caption(f"Última sincronização: `{created_at_cc}`")

            else:
                st.error(f"Falha ao obter datas: Código {dates_resp.status_code}")
        except Exception as e:
            st.error(f"Erro ao conectar com /latest-dates: {e}")

    # Coluna Direita: POST /run-etl (Executar Nova Carga)
    with col_right:
        st.subheader("Executar Processamento (ETL)")
        st.write("Selecione os parâmetros para iniciar uma nova carga:")

        with st.form("etl_form"):
            months = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]

            # Mês atual como sugestão padrão
            current_month_idx = datetime.datetime.now().month - 1
            selected_month = st.selectbox(
                "Aba / Mês de Competência",
                options=months,
                index=current_month_idx,
                help="Escolha exatamente o mesmo nome da aba do Google Sheets que você acabou de consolidar.",
            )
            st.caption(
                "💡 **Regra:** escolha o **mesmo nome da aba** consolidada no Sheets "
                "(ex.: fechou a aba **`novembro`** → rode **`novembro`**)."
            )

            block_options = {
                "both": "Todos os blocos (Google Sheets + Postgres)",
                "gsheets": "Apenas Google Sheets",
                "postgres": "Apenas Banco de Dados Postgres"
            }
            selected_block_key = st.selectbox(
                "Destino dos Blocos", 
                options=list(block_options.keys()), 
                format_func=lambda x: block_options[x]
            )

            run_background = st.toggle("Executar em segundo plano", value=True)

            submitted = st.form_submit_button("Iniciar Processamento", use_container_width=True, type="primary")

            if submitted:
                payload = {
                    "mes": selected_month,
                    "block": selected_block_key,
                    "background": run_background
                }

                try:
                    etl_resp = requests.post(f"{API_URL}/run-etl", json=payload, timeout=10)
                    if etl_resp.status_code == 200:
                        res_data = etl_resp.json()
                        st.success("Processamento de ETL iniciado com sucesso.")
                        st.json(res_data)
                        st.rerun()
                    else:
                        st.error(f"Erro {etl_resp.status_code}: {etl_resp.text}")
                except Exception as e:
                    st.error(f"Erro ao disparar ETL: {e}")

        with st.expander("📖 Pontos importantes (Competência e Reprocessamento)", expanded=False):
            st.markdown(
                """
- **Qual mês escolher:** sempre o **mesmo nome da aba** que você consolidou em `Gastos Banco_V19` (ex.: terminou **`novembro`** → rode **`novembro`**). Todos os lançamentos daquela aba recebem `dt_competencia = AAAA-MM-01`, mesmo que tenham data de compra/recebimento no mês anterior (como salário de `30/10` ou parcelas).
- **Reprocessar o mesmo mês no PostgreSQL (`Apenas Banco de Dados Postgres`):** ✅ **Seguro (idempotente)** — o backend apaga os registros antigos daquela competência antes de gravar novamente, **sem duplicar**.
- **Reprocessar o mesmo mês no Google Sheets (`Todos os blocos` ou `Apenas Google Sheets`):** ⚠️ **Duplica linhas** em `db_consumo_categorias`, pois faz append sobre o histórico existente. Se precisar corrigir/reprocessar um mês já carregado, use **`Apenas Banco de Dados Postgres`** (ou remova o mês duplicado manualmente no Sheets).
- **Virada de ano:** ao rodar **`dezembro`** estando em janeiro, o ano da competência é ajustado automaticamente para o ano anterior (`(ano - 1)-12-01`).
                """
            )

    st.divider()

    # Painel Inferior: Monitoramento em tempo real (GET /run-status)
    st.subheader("Monitoramento da Última Execução")

    @st.fragment(run_every=5)
    def render_status_monitor():
        try:
            status_resp = requests.get(f"{API_URL}/run-status", timeout=3)
            if status_resp.status_code == 200:
                status_data = status_resp.json()

                status = status_data.get("status", "unknown").lower()
                mes = status_data.get("mes", "N/A")
                block = status_data.get("block", "N/A")
                start_time = status_data.get("start_time", "N/A")
                end_time = status_data.get("end_time", "N/A")
                error = status_data.get("error")

                def format_iso_time(iso_str):
                    if not iso_str or iso_str == "N/A":
                        return "N/A"
                    try:
                        dt = datetime.datetime.fromisoformat(iso_str.split('.')[0])
                        return dt.strftime("%d/%m/%Y %H:%M:%S")
                    except Exception:
                        return iso_str

                formatted_start = format_iso_time(start_time)
                formatted_end = format_iso_time(end_time)

                # Painel com o status em destaque
                if status == "running":
                    st.info(f"Executando: O pipeline de ETL para o mês de '{mes}' está rodando.")
                elif status == "success":
                    st.success(f"Concluído: A última execução ({mes}) terminou com sucesso.")
                elif status == "failed":
                    st.error(f"Falha: Ocorreu um erro no processamento do mês '{mes}'.")
                elif status == "idle":
                    st.warning("Ocioso: Nenhum processamento ativo no momento.")
                else:
                    st.info(f"Status Atual: {status.upper()}")

                # Exibir detalhes em colunas
                col_s1, col_s2, col_s3, col_s4 = st.columns(4)
                with col_s1:
                    st.markdown(f"**Mês Alvo:** `{mes}`")
                with col_s2:
                    st.markdown(f"**Bloco:** `{block}`")
                with col_s3:
                    st.markdown(f"**Início:** `{formatted_start}`")
                with col_s4:
                    st.markdown(f"**Término:** `{formatted_end}`")

                if error:
                    st.markdown("### Erro Reportado")
                    st.error(error)

                # Exibir outros atributos dinâmicos caso existam
                extra_fields = {k: v for k, v in status_data.items() if k not in ["status", "mes", "block", "start_time", "end_time", "error"]}
                if extra_fields:
                    st.markdown("### Detalhes do Log")
                    st.json(extra_fields)

                # Indicador de refresh da tela
                now_str = datetime.datetime.now().strftime("%H:%M:%S")
                st.markdown(f"<div style='text-align: right; color: #888; font-size: 0.75rem; font-style: italic; margin-top: 10px;'>Atualização automática: 5s • Check: {now_str}</div>", unsafe_allow_html=True)

            else:
                st.error(f"Erro ao obter status: {status_resp.status_code}")
        except Exception as e:
            st.error(f"Erro ao conectar com /run-status: {e}")

    render_status_monitor()

    # --- Nova Seção: Visualização de Dados Carregados (Banco de Dados) ---
    st.divider()
    st.subheader("Visualizar Dados Carregados")


    if not db_conn_ok:
        st.warning(f"Não foi possível conectar ao banco de dados: {db_conn_err}")
    else:
        schema = psql.db_schema

        col_v1, col_v2 = st.columns(2)
        with col_v1:
            table_selected = st.selectbox(
                "Tabela",
                options=["checking_account", "credit_card"],
                format_func=lambda x: "Conta Corrente" if x == "checking_account" else "Cartão de Crédito",
                key="db_table_select"
            )

        try:
            comp_query = f"SELECT DISTINCT dt_competencia FROM {schema}.{table_selected} ORDER BY dt_competencia DESC"
            comp_df = psql.query_to_df(comp_query)

            if comp_df.empty:
                st.info("Nenhum lançamento encontrado nesta tabela.")
            else:
                comp_dates = comp_df['dt_competencia'].tolist()
                comp_options = [d.strftime("%Y-%m") for d in comp_dates if d is not None]

                with col_v2:
                    comp_selected = st.selectbox(
                        "Mês de Competência",
                        options=comp_options,
                        key="db_comp_select"
                    )

                if comp_selected:
                    tx_query = f"""
                        SELECT data, categoria, lancamento, valor, created_at, dt_competencia 
                        FROM {schema}.{table_selected} 
                        WHERE dt_competencia = '{comp_selected}-01'
                        ORDER BY data, lancamento
                    """
                    tx_df = psql.query_to_df(tx_query)

                    if tx_df.empty:
                        st.info(f"Nenhum registro encontrado para a competência {comp_selected}.")
                    else:
                        # Métricas minimalistas simples
                        total_amount = tx_df['valor'].sum()
                        total_txs = len(tx_df)

                        col_m1, col_m2 = st.columns(2)
                        with col_m1:
                            formatted_total = f"R$ {total_amount:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
                            st.metric("Valor total", formatted_total)
                        with col_m2:
                            st.metric("Qtd transações", total_txs)

                        tx_df_display = tx_df.copy()
                        tx_df_display['data'] = pd.to_datetime(tx_df_display['data']).dt.strftime('%d/%m/%Y')
                        tx_df_display['dt_competencia'] = pd.to_datetime(tx_df_display['dt_competencia']).dt.strftime('%d/%m/%Y')
                        tx_df_display['created_at'] = pd.to_datetime(tx_df_display['created_at']).dt.strftime('%d/%m/%Y %H:%M:%S')

                        st.dataframe(
                            tx_df_display, 
                            column_config={
                                "data": st.column_config.TextColumn("data", width="small"),
                                "categoria": st.column_config.TextColumn("categoria", width="medium"),
                                "lancamento": st.column_config.TextColumn("lancamento", width="large"),
                                "valor": st.column_config.NumberColumn("valor", format="%.2f", width="small"),
                                "created_at": st.column_config.TextColumn("created_at", width="medium"),
                                "dt_competencia": st.column_config.TextColumn("dt_competencia", width="small")
                            },
                            use_container_width=True, 
                            hide_index=True
                        )

        except Exception as e:
            st.error(f"Erro ao consultar dados: {e}")


with tab_annual:
    st.subheader("📅 ETL Anual (Drive/CSV → `annual_balances`) & Backup")
    st.caption(
        "Sincronize balanços anuais via `POST /sync-annual` e crie backups da planilha `Gastos Banco_V19` via `POST /backup/gastos-sheet`."
    )

    col_ann_left, col_ann_right = st.columns([1.15, 1], gap="large")

    with col_ann_left:
        st.markdown("#### Anos Carregados no Banco")
        if st.button("🔄 Atualizar Status Anual", use_container_width=True, key="btn_refresh_annual_status"):
            st.cache_data.clear()
            st.rerun()

        if not db_conn_ok:
            st.warning(f"Não foi possível conectar ao banco de dados: {db_conn_err}")
        else:
            try:
                annual_raw_df = annual_history.load_annual_balances(psql)
                years_summary_df = annual_history.summarize_loaded_years(annual_raw_df)

                if years_summary_df.empty:
                    st.info("Nenhum ano encontrado em `annual_balances`.")
                else:
                    m_a1, m_a2, m_a3 = st.columns(3)
                    m_a1.metric("Anos carregados", len(years_summary_df))
                    m_a2.metric("Período", f"{int(years_summary_df['ano'].min())}–{int(years_summary_df['ano'].max())}")
                    m_a3.metric("Total de registros", f"{int(years_summary_df['linhas'].sum()):,}".replace(",", "."))

                    st.dataframe(
                        years_summary_df,
                        use_container_width=True,
                        hide_index=True,
                        column_config={
                            "ano": st.column_config.NumberColumn("Ano", format="%d"),
                            "linhas": st.column_config.NumberColumn("Linhas", format="%d"),
                            "receita": st.column_config.NumberColumn("Receita (R$)", format="R$ %.2f"),
                            "despesas": st.column_config.NumberColumn("Despesas (R$)", format="R$ %.2f"),
                            "investimentos": st.column_config.NumberColumn("Invest. (R$)", format="R$ %.2f"),
                            "saidas": st.column_config.NumberColumn("Saídas (R$)", format="R$ %.2f"),
                            "saldo_liquido": st.column_config.NumberColumn("Saldo Líq. (R$)", format="R$ %.2f"),
                            "ultima_carga": st.column_config.TextColumn("Últ. Carga"),
                        },
                    )
            except Exception as exc:
                st.error(f"Erro ao consultar `annual_balances`: {exc}")

    with col_ann_right:
        st.markdown("#### Executar Sincronização Anual (`POST /sync-annual`)")
        default_year = datetime.datetime.now().year
        with st.form("annual_etl_form"):
            c_yr, c_src = st.columns(2)
            with c_yr:
                annual_year = st.number_input(
                    "Ano",
                    min_value=2015,
                    max_value=2100,
                    value=default_year,
                    step=1,
                )
            with c_src:
                source_options = {
                    "drive": "Google Drive (padrão)",
                    "auto": "Automático (Drive → CSV)",
                    "csv": "CSV local no servidor",
                }
                annual_source = st.selectbox(
                    "Origem dos Dados",
                    options=list(source_options.keys()),
                    format_func=lambda x: source_options[x],
                )

            c_t1, c_t2 = st.columns(2)
            with c_t1:
                annual_dry_run = st.toggle(
                    "Dry-run (apenas validar)",
                    value=False,
                    help="Extrai e valida a planilha sem gravar no PostgreSQL.",
                )
            with c_t2:
                annual_run_backup = st.toggle(
                    "Criar backup_YYYY junto",
                    value=False,
                    help="Cria também uma cópia backup_YYYY de Gastos Banco_V19 no Drive após gravar.",
                )

            with st.expander("⚙️ Opções Avançadas (IMPORTRANGE / Reconstrução)", expanded=False):
                annual_allow_importrange = st.toggle(
                    "Permitir ano passado com IMPORTRANGE ativo",
                    value=False,
                    help="Desativa a trava de segurança que bloqueia anos anteriores com fórmulas IMPORTRANGE.",
                )
                annual_backup_sheet_id = st.text_input(
                    "Backup Sheet ID (opcional)",
                    value="",
                    placeholder="ID de uma cópia histórica de Gastos Banco_V19",
                    help="Usado apenas para reconstruir células IMPORTRANGE a partir de um backup.",
                )

            submit_annual = st.form_submit_button(
                "🚀 Sincronizar Balanço Anual",
                use_container_width=True,
                type="primary",
            )

        if submit_annual:
            payload = {
                "year": int(annual_year),
                "source": annual_source,
                "dry_run": bool(annual_dry_run),
                "allow_importrange": bool(annual_allow_importrange),
                "run_backup": bool(annual_run_backup),
            }
            if annual_backup_sheet_id.strip():
                payload["backup_sheet_id"] = annual_backup_sheet_id.strip()

            try:
                with st.spinner(f"Processando balanço anual de {int(annual_year)} ({annual_source})..."):
                    ann_resp = requests.post(f"{API_URL}/sync-annual", json=payload, timeout=120)

                if ann_resp.status_code == 200:
                    res = ann_resp.json()
                    st.success(res.get("message", f"Ano {int(annual_year)} processado com sucesso."))

                    report = res.get("report") or {}
                    r1, r2, r3, r4 = st.columns(4)
                    r1.metric("Linhas", res.get("inserted_rows", 0) if not res.get("dry_run") else report.get("row_count", 0))
                    r2.metric("Receita", annual_history.format_brl(report.get("recebimentos_sum", 0.0)))
                    r3.metric("Despesas", annual_history.format_brl(report.get("despesas_sum", 0.0)))
                    r4.metric("Investimentos", annual_history.format_brl(report.get("investimentos_sum", 0.0)))

                    warnings = report.get("warnings") or []
                    for w in warnings:
                        st.warning(w)

                    backup_info = res.get("backup")
                    if backup_info:
                        st.info(
                            f"📦 Backup no Drive: **{backup_info.get('backup_name')}** "
                            f"(substituído: {'sim' if backup_info.get('replaced_existing') else 'não'})"
                        )

                    with st.expander("📋 Detalhes do Relatório de Validação", expanded=False):
                        st.json(res)
                else:
                    try:
                        err_detail = ann_resp.json().get("detail", ann_resp.text)
                    except Exception:
                        err_detail = ann_resp.text
                    st.error(f"Erro {ann_resp.status_code}: {err_detail}")
            except Exception as exc:
                st.error(f"Erro ao chamar /sync-annual: {exc}")

        st.divider()
        st.markdown("#### 📦 Backup Avulso de `Gastos Banco_V19` (`POST /backup/gastos-sheet`)")
        with st.form("annual_backup_form"):
            b_col1, b_col2 = st.columns([1, 1.4], vertical_alignment="bottom")
            with b_col1:
                backup_year = st.number_input(
                    "Ano do Backup",
                    min_value=2015,
                    max_value=2100,
                    value=default_year,
                    step=1,
                    key="annual_backup_year",
                )
            with b_col2:
                backup_overwrite = st.toggle(
                    "Substituir backup existente",
                    value=True,
                    key="annual_backup_overwrite",
                )
            submit_backup = st.form_submit_button(
                "📦 Criar Backup Anual no Drive",
                use_container_width=True,
            )

        if submit_backup:
            try:
                with st.spinner(f"Criando backup_{int(backup_year)} no Google Drive..."):
                    bk_resp = requests.post(
                        f"{API_URL}/backup/gastos-sheet",
                        json={"year": int(backup_year), "overwrite": bool(backup_overwrite)},
                        timeout=60,
                    )
                if bk_resp.status_code == 200:
                    bk_data = bk_resp.json()
                    st.success(bk_data.get("message", "Backup concluído."))
                else:
                    try:
                        err_detail = bk_resp.json().get("detail", bk_resp.text)
                    except Exception:
                        err_detail = bk_resp.text
                    st.error(f"Erro {bk_resp.status_code}: {err_detail}")
            except Exception as exc:
                st.error(f"Erro ao chamar /backup/gastos-sheet: {exc}")

    # --- Seção: Saldos Reais de Investimentos (Fechamento 12/YYYY) ---
    st.divider()
    st.subheader("💎 Saldos Reais de Investimentos (`annual_investments` — Fechamento 12/YYYY)")
    st.caption(
        "Registre o saldo real observado na corretora/banco no mês 12 por carteira (A, B, C, D) para cruzar com os aportes e calcular o delta de juros/rendimentos no Histórico Financeiro."
    )

    if not db_conn_ok:
        st.warning(f"Não foi possível conectar ao banco de dados: {db_conn_err}")
    else:
        try:
            real_inv_df = annual_history.load_annual_investments(psql)
            piv_real_df = annual_history.pivot_annual_investments(real_inv_df)
        except Exception as exc:
            real_inv_df = pd.DataFrame()
            piv_real_df = pd.DataFrame()
            st.error(f"Erro ao carregar `annual_investments`: {exc}")

        col_inv_tbl, col_inv_form = st.columns([1.2, 1], gap="large")

        with col_inv_tbl:
            st.markdown("#### Fechamentos Cadastrados (`12/YYYY`)")
            if piv_real_df.empty:
                st.info("Nenhum saldo real cadastrado ainda.")
            else:
                st.dataframe(
                    piv_real_df,
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "ano": st.column_config.NumberColumn("Ano", format="%d"),
                        "competencia": st.column_config.TextColumn("Comp."),
                        "A": st.column_config.NumberColumn("A (Reserva)", format="R$ %.2f"),
                        "B": st.column_config.NumberColumn("B (Plano)", format="R$ %.2f"),
                        "C": st.column_config.NumberColumn("C (Viagem)", format="R$ %.2f"),
                        "D": st.column_config.NumberColumn("D (Indep.)", format="R$ %.2f"),
                        "total_real": st.column_config.NumberColumn("Total Real", format="R$ %.2f"),
                    },
                )

        with col_inv_form:
            st.markdown("#### Cadastrar / Atualizar Fechamento (`12/YYYY`)")
            inv_edit_year = st.number_input(
                "Ano do fechamento (competência 12/YYYY)",
                min_value=2015,
                max_value=2100,
                value=datetime.datetime.now().year,
                step=1,
                key="real_inv_edit_year",
            )

            # Pré-carrega valores existentes se o ano já estiver cadastrado
            existing_vals = {"A": 0.0, "B": 0.0, "C": 0.0, "D": 0.0}
            existing_obs = ""
            if not real_inv_df.empty:
                yr_rows = real_inv_df[real_inv_df["ano"] == int(inv_edit_year)]
                for _, r in yr_rows.iterrows():
                    cat_k = str(r["categoria"]).strip().upper()
                    if cat_k in existing_vals:
                        existing_vals[cat_k] = float(r["saldo_real"])
                    if r.get("observacao") and not existing_obs:
                        existing_obs = str(r["observacao"])

            with st.form(f"real_inv_form_{int(inv_edit_year)}"):
                ic1, ic2 = st.columns(2)
                with ic1:
                    val_a = st.number_input(
                        "A — Reserva de Emergência (R$)",
                        min_value=0.0,
                        value=existing_vals["A"],
                        step=100.0,
                        format="%.2f",
                    )
                    val_c = st.number_input(
                        "C — Viagem (R$)",
                        min_value=0.0,
                        value=existing_vals["C"],
                        step=100.0,
                        format="%.2f",
                    )
                with ic2:
                    val_b = st.number_input(
                        "B — Plano (R$)",
                        min_value=0.0,
                        value=existing_vals["B"],
                        step=100.0,
                        format="%.2f",
                    )
                    val_d = st.number_input(
                        "D — Independência (R$)",
                        min_value=0.0,
                        value=existing_vals["D"],
                        step=100.0,
                        format="%.2f",
                    )

                inv_obs = st.text_input(
                    "Observação (opcional)",
                    value=existing_obs,
                    placeholder="Ex.: Parcial dez/2026 após aportes do mês",
                )
                total_preview = val_a + val_b + val_c + val_d
                st.caption(f"Total informado para **12/{int(inv_edit_year)}**: **{annual_history.format_brl(total_preview)}**")

                save_real_inv = st.form_submit_button(
                    f"💾 Salvar Saldo Real 12/{int(inv_edit_year)}",
                    type="primary",
                    use_container_width=True,
                )

            if save_real_inv:
                try:
                    psql.upsert_annual_investments(
                        ano=int(inv_edit_year),
                        values_by_category={"A": val_a, "B": val_b, "C": val_c, "D": val_d},
                        observacao=inv_obs,
                    )
                    st.cache_data.clear()
                    st.success(f"Saldo real de **12/{int(inv_edit_year)}** ({annual_history.format_brl(total_preview)}) salvo com sucesso!")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Erro ao salvar em `annual_investments`: {exc}")


with tab_ecommerce:
    st.subheader("🛒 Sincronização E-commerce (Sheets → DB) & Regras de Matching")
    st.caption("Ingestão via API Backend (`POST /sync-ecommerce`) e configuração das regras usadas pelo motor de de/para na aba Bancos.")

    col_ec1, col_ec2 = st.columns([1, 1.3], gap="large")

    with col_ec1:
        if st.button("🔄 Sincronizar Pedidos E-commerce", use_container_width=True, key="btn_etl_sync_ecommerce"):
            try:
                with st.spinner("Sincronizando Pedidos_Ecommerce via API Backend..."):
                    sync_resp = requests.post(f"{API_URL}/sync-ecommerce", timeout=30)
                if sync_resp.status_code == 200:
                    payload = sync_resp.json()
                    st.success(
                        f"Sync concluído: **{payload.get('total_sheet', 0)}** pedido(s) lido(s), "
                        f"**{payload.get('inserted', 0)}** novo(s) inserido(s)."
                    )
                else:
                    st.error(f"Falha no sync ({sync_resp.status_code}): {sync_resp.text}")
            except Exception as e:
                st.error(f"Erro ao chamar /sync-ecommerce: {e}")

        if db_conn_ok:
            try:
                ec_orders = psql.get_ecommerce_orders(days=120)
                if ec_orders.empty:
                    st.info("📦 **0 pedidos** em `ecommerce_orders` (últimos 120 dias).")
                else:
                    by_origin = ec_orders["origem"].value_counts().to_dict()
                    origin_summary = " • ".join(f"{orig}: **{cnt}**" for orig, cnt in by_origin.items())
                    st.info(f"📦 **{len(ec_orders)} pedido(s)** em `ecommerce_orders` (120d) — {origin_summary}")
                    with st.expander("Visualizar pedidos sincronizados", expanded=False):
                        st.dataframe(
                            ec_orders[["data", "origem", "pedido_id", "descricao", "valor"]],
                            use_container_width=True,
                            hide_index=True,
                        )
            except Exception as e:
                st.warning(f"Não foi possível consultar ecommerce_orders: {e}")

    with col_ec2:
        if db_conn_ok:
            cfg = psql.get_ecommerce_matching_config()
            with st.form("ecommerce_matching_rules_form"):
                st.markdown("**Regras de Matching (Motor em `src/ecommerce_enrichment.py`)**")
                r1, r2 = st.columns(2)
                with r1:
                    cfg_days_before = st.number_input("Dias antes do pedido", min_value=0, max_value=15, value=int(cfg["days_before"]))
                    cfg_val_tol = st.number_input("Tolerância valor direto (R$)", min_value=0.0, max_value=5.0, value=float(cfg["value_tolerance"]), step=0.01)
                with r2:
                    cfg_days_after = st.number_input("Dias após o pedido", min_value=0, max_value=30, value=int(cfg["days_after"]))
                    cfg_inst_tol = st.number_input("Tolerância valor parcelado (R$)", min_value=0.0, max_value=5.0, value=float(cfg["installment_tolerance"]), step=0.05)

                cfg_patterns = st.text_input(
                    "Padrões de estabelecimento (separados por vírgula)",
                    value=cfg["store_patterns"],
                    help="Termos buscados no lançamento da fatura para acionar o de/para.",
                )
                if st.form_submit_button("💾 Salvar Regras de Matching", use_container_width=True):
                    psql.save_ecommerce_matching_config(
                        days_before=int(cfg_days_before),
                        days_after=int(cfg_days_after),
                        value_tolerance=float(cfg_val_tol),
                        installment_tolerance=float(cfg_inst_tol),
                        store_patterns=cfg_patterns,
                    )
                    st.success("Regras de matching salvas no banco de dados!")
