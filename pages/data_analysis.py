import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from dotenv import load_dotenv

from src.sidebars import Navbar
from src import postgres as ps
from src import annual_history

load_dotenv()

st.set_page_config(
    page_title="Histórico Financeiro",
    layout="wide",
    page_icon="📊",
)
Navbar()

# Estilo limpo inspirado no Nimbus BI (espaçamento sutil e hierarquia tipográfica)
st.markdown(
    """
    <style>
        .block-container {
            padding-top: 2rem;
            padding-bottom: 3rem;
        }
        div[data-testid="stMetric"] {
            padding: 0.75rem 1rem;
        }
        div[data-testid="stMetricValue"] {
            font-size: 1.55rem;
            font-weight: 700;
        }
        .section-caption {
            color: #64748b;
            font-size: 0.88rem;
            margin-top: -0.5rem;
            margin-bottom: 0.75rem;
        }
    </style>
    """,
    unsafe_allow_html=True,
)

# Paleta coesa estilo BI moderno
COLORS = {
    "receita": "#10B981",        # Emerald
    "saidas": "#6366F1",         # Indigo
    "despesas": "#F97316",       # Orange
    "saldo_liquido": "#0EA5E9",  # Sky
    "invest_pos": "#10B981",     # Emerald
    "invest_neg": "#EF4444",     # Red
    "acumulado": "#1E293B",      # Slate dark
    "palette": [
        "#6366F1",
        "#0EA5E9",
        "#10B981",
        "#F59E0B",
        "#EC4899",
        "#8B5CF6",
        "#14B8A6",
        "#F97316",
    ],
}


@st.cache_data(ttl=300, show_spinner="Carregando histórico financeiro...")
def fetch_annual_data() -> pd.DataFrame:
    psql = ps.PostgresUploader()
    return annual_history.load_annual_balances(psql)


@st.cache_data(ttl=300, show_spinner=False)
def fetch_real_investments_data() -> pd.DataFrame:
    psql = ps.PostgresUploader()
    return annual_history.load_annual_investments(psql)


def apply_clean_layout(fig: go.Figure, *, height: int = 380, barmode: str = "group") -> go.Figure:
    fig.update_layout(
        template="plotly_white",
        height=height,
        barmode=barmode,
        margin=dict(l=16, r=16, t=36, b=44),
        hovermode="x unified",
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="left",
            x=0,
            title_text="",
        ),
        xaxis=dict(
            type="category",
            showgrid=False,
            linecolor="#E2E8F0",
            tickfont=dict(size=11),
            automargin=True,
        ),
        yaxis=dict(
            gridcolor="#F1F5F9",
            zerolinecolor="#CBD5E1",
            zerolinewidth=1.2,
            tickprefix="R$ ",
            separatethousands=True,
            automargin=True,
        ),
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
    )
    return fig


# --- Cabeçalho ---
head_left, head_right = st.columns([4, 1], vertical_alignment="bottom")
with head_left:
    st.title("📊 Histórico Financeiro")
    st.caption("Evolução consolidada de Receita, Saídas, Despesas, Saldo Líquido, Investimentos e Categorias.")
with head_right:
    if st.button("🔄 Atualizar Dados", use_container_width=True):
        fetch_annual_data.clear()
        fetch_real_investments_data.clear()
        st.rerun()

# --- Carga de Dados ---
try:
    df_all = fetch_annual_data()
except Exception as exc:
    st.error(f"Não foi possível conectar ao PostgreSQL para carregar `annual_balances`: {exc}")
    st.stop()

if df_all.empty:
    st.info("Nenhum dado encontrado em `financials.annual_balances`. Execute o ETL Anual no Backoffice.")
    st.stop()

available_years = sorted(df_all["ano"].unique().tolist())
latest_year = available_years[-1]

# --- Barra Superior de Controles (Agrupamento + Período) ---
with st.container(border=True):
    ctrl_c1, ctrl_c2, ctrl_c3 = st.columns([1.1, 1.6, 2.0], vertical_alignment="bottom")

    with ctrl_c1:
        granularity = st.segmented_control(
            "Agrupar por",
            options=["Anual", "Mensal"],
            default="Anual",
            key="hist_granularity",
        ) or "Anual"

    with ctrl_c2:
        preset = st.segmented_control(
            "Atalho de Período",
            options=["Último Ano", "3 Anos", "5 Anos", "Tudo"],
            default="Tudo",
            key="hist_period_preset",
        ) or "Tudo"

    if preset == "Último Ano":
        preset_years = [latest_year]
    elif preset == "3 Anos":
        preset_years = [y for y in available_years if y >= latest_year - 2]
    elif preset == "5 Anos":
        preset_years = [y for y in available_years if y >= latest_year - 4]
    else:
        preset_years = available_years

    if st.session_state.get("_hist_last_preset") != preset:
        st.session_state["hist_selected_years"] = preset_years
        st.session_state["_hist_last_preset"] = preset

    with ctrl_c3:
        selected_years = st.multiselect(
            "Anos exibidos",
            options=available_years,
            default=st.session_state.get("hist_selected_years", preset_years),
            key="hist_selected_years",
        )

if not selected_years:
    st.warning("Selecione pelo menos um ano para visualizar o dashboard.")
    st.stop()

df_filtered = annual_history.filter_by_years(df_all, selected_years)
overview_df = annual_history.build_overview_series(df_filtered, granularity=granularity)
unit_label = "ano" if granularity == "Anual" else "mês"

# ==============================================================================
# LINHA 1: 4 KPI CARDS COM SPARKLINES
# ==============================================================================
total_receita = float(overview_df["receita"].sum())
total_saidas = float(overview_df["saidas"].sum())
total_despesas = float(overview_df["despesas"].sum())
total_saldo = float(overview_df["saldo_liquido"].sum())

avg_receita = float(overview_df["receita"].mean()) if not overview_df.empty else 0.0
avg_saidas = float(overview_df["saidas"].mean()) if not overview_df.empty else 0.0
pct_desp_rec = (total_despesas / total_receita * 100.0) if total_receita else 0.0

k1, k2, k3, k4 = st.columns(4)
with k1:
    st.metric(
        label="Receita",
        value=annual_history.format_brl(total_receita),
        delta=f"Média: {annual_history.format_brl(avg_receita)}/{unit_label}",
        delta_color="off",
        chart_data=overview_df["receita"].tolist(),
        chart_type="area",
        border=True,
    )
with k2:
    st.metric(
        label="Saídas (Despesas + Invest.)",
        value=annual_history.format_brl(total_saidas),
        delta=f"Média: {annual_history.format_brl(avg_saidas)}/{unit_label}",
        delta_color="off",
        chart_data=overview_df["saidas"].tolist(),
        chart_type="area",
        border=True,
    )
with k3:
    st.metric(
        label="Despesas",
        value=annual_history.format_brl(total_despesas),
        delta=f"{pct_desp_rec:.1f}% da Receita",
        delta_color="off",
        chart_data=overview_df["despesas"].tolist(),
        chart_type="area",
        border=True,
    )
with k4:
    st.metric(
        label="Saldo Líquido (Receita − Saídas)",
        value=annual_history.format_brl(total_saldo),
        delta="Superávit" if total_saldo >= 0 else "Déficit",
        delta_color="normal" if total_saldo >= 0 else "inverse",
        chart_data=overview_df["saldo_liquido"].tolist(),
        chart_type="bar",
        border=True,
    )

# ==============================================================================
# BLOCO 2: RECEITA, SAÍDAS, DESPESAS E SALDO LÍQUIDO NO TEMPO
# ==============================================================================
with st.container(border=True):
    ov_head_l, ov_head_r = st.columns([2.2, 1.3], vertical_alignment="bottom")
    with ov_head_l:
        st.subheader(f"📈 Fluxo Financeiro ({granularity})")
        st.markdown(
            '<div class="section-caption">Compare Receita, Saídas, Despesas e Saldo Líquido no período selecionado.</div>',
            unsafe_allow_html=True,
        )
    with ov_head_r:
        chart_style = st.segmented_control(
            "Visualização",
            options=["Barras", "Linhas"],
            default="Barras",
            key="hist_overview_style",
        ) or "Barras"

    series_map = {
        "Receita": ("receita", COLORS["receita"]),
        "Saídas": ("saidas", COLORS["saidas"]),
        "Despesas": ("despesas", COLORS["despesas"]),
        "Saldo Líquido": ("saldo_liquido", COLORS["saldo_liquido"]),
    }
    selected_series = st.pills(
        "Séries exibidas",
        options=list(series_map.keys()),
        default=list(series_map.keys()),
        selection_mode="multi",
        key="hist_overview_series",
    )

    if not selected_series:
        st.info("Selecione ao menos uma série acima para exibir o gráfico.")
    else:
        fig_ov = go.Figure()
        for label in selected_series:
            col_key, color = series_map[label]
            if label == "Saldo Líquido" and chart_style == "Barras" and len(selected_series) > 1:
                fig_ov.add_trace(
                    go.Scatter(
                        x=overview_df["periodo"],
                        y=overview_df[col_key],
                        name=label,
                        mode="lines+markers",
                        line=dict(color=color, width=2.8),
                        marker=dict(size=7),
                        hovertemplate="<b>%{fullData.name}</b>: R$ %{y:,.2f}<extra></extra>",
                    )
                )
            elif chart_style == "Barras":
                fig_ov.add_trace(
                    go.Bar(
                        x=overview_df["periodo"],
                        y=overview_df[col_key],
                        name=label,
                        marker_color=color,
                        hovertemplate="<b>%{fullData.name}</b>: R$ %{y:,.2f}<extra></extra>",
                    )
                )
            else:
                fig_ov.add_trace(
                    go.Scatter(
                        x=overview_df["periodo"],
                        y=overview_df[col_key],
                        name=label,
                        mode="lines+markers",
                        line=dict(color=color, width=2.5),
                        marker=dict(size=6),
                        hovertemplate="<b>%{fullData.name}</b>: R$ %{y:,.2f}<extra></extra>",
                    )
                )

        apply_clean_layout(fig_ov, height=400, barmode="group")
        st.plotly_chart(fig_ov, use_container_width=True)

    with st.expander("📋 Ver tabela consolidada do período", expanded=False):
        tbl_ov = overview_df[["periodo", "receita", "saidas", "despesas", "investimentos", "saldo_liquido"]].copy()
        st.dataframe(
            tbl_ov,
            use_container_width=True,
            hide_index=True,
            column_config={
                "periodo": st.column_config.TextColumn("Período"),
                "receita": st.column_config.NumberColumn("Receita (R$)", format="R$ %.2f"),
                "saidas": st.column_config.NumberColumn("Saídas (R$)", format="R$ %.2f"),
                "despesas": st.column_config.NumberColumn("Despesas (R$)", format="R$ %.2f"),
                "investimentos": st.column_config.NumberColumn("Investimentos (R$)", format="R$ %.2f"),
                "saldo_liquido": st.column_config.NumberColumn("Saldo Líquido (R$)", format="R$ %.2f"),
            },
        )
        st.download_button(
            "📥 Exportar CSV",
            data=tbl_ov.to_csv(index=False).encode("utf-8"),
            file_name=f"historico_financeiro_{granularity.lower()}.csv",
            mime="text/csv",
        )

# ==============================================================================
# BLOCO 3: INVESTIMENTOS AO LONGO DO TEMPO (APORTES + PATRIMÔNIO REAL VS PREVISTO)
# ==============================================================================
with st.container(border=True):
    st.subheader(f"💰 Investimentos ({granularity})")
    st.markdown(
        '<div class="section-caption">Acompanhe o fluxo líquido (Aporte − Resgate) e compare o saldo previsto pela planilha com o saldo real observado na conta em 12/YYYY.</div>',
        unsafe_allow_html=True,
    )

    tab_inv_flow, tab_inv_perf = st.tabs([
        f"📊 Fluxo de Aportes ({granularity})",
        "🎯 Patrimônio Real vs Previsto (Anual)",
    ])

    with tab_inv_flow:
        inv_series = annual_history.build_investments_series(df_filtered, granularity=granularity, by_category=False)
        inv_total = float(inv_series["investimentos"].sum()) if not inv_series.empty else 0.0
        inv_pos_tot = float(inv_series["aportes_pos"].sum()) if not inv_series.empty else 0.0
        inv_neg_tot = float(inv_series["resgates_neg"].sum()) if not inv_series.empty else 0.0
        inv_avg = float(inv_series["investimentos"].mean()) if not inv_series.empty else 0.0
        inv_pct_rec = (inv_total / total_receita * 100.0) if total_receita else 0.0

        inv_h1, inv_h2, inv_h3 = st.columns([1.8, 1.0, 1.0], vertical_alignment="bottom")
        with inv_h1:
            st.caption("Cada barra mostra o **Aporte Líquido (`Aporte − Resgate`)** da aba `Previsão` (verde = líquido positivo, vermelho = resgate líquido).")
        with inv_h2:
            show_inv_cum = st.toggle("Mostrar acumulado", value=True, key="hist_inv_cum")
        with inv_h3:
            split_inv_cat = st.toggle("Quebrar por carteira", value=False, key="hist_inv_split")

        im1, im2, im3, im4 = st.columns(4)
        im1.metric("Aporte Líquido (Ap − Resg)", annual_history.format_brl(inv_total))
        im2.metric("Aportes Brutos (+)", annual_history.format_brl(inv_pos_tot))
        im3.metric("Resgates Brutos (−)", annual_history.format_brl(inv_neg_tot))
        im4.metric(f"Média Líquida / {unit_label.capitalize()}", annual_history.format_brl(inv_avg), delta=f"{inv_pct_rec:.1f}% da Receita", delta_color="off")

        if split_inv_cat:
            inv_cat_df = annual_history.build_investments_series(df_filtered, granularity=granularity, by_category=True)
            fig_inv = make_subplots(specs=[[{"secondary_y": True}]])
            for idx, cat_name in enumerate(sorted(inv_cat_df["categoria"].unique().tolist())):
                sub_c = inv_cat_df[inv_cat_df["categoria"] == cat_name]
                fig_inv.add_trace(
                    go.Bar(
                        x=sub_c["periodo"],
                        y=sub_c["valor"],
                        name=cat_name,
                        marker_color=COLORS["palette"][idx % len(COLORS["palette"])],
                        hovertemplate="<b>%{fullData.name}</b>: R$ %{y:,.2f}<extra></extra>",
                    ),
                    secondary_y=False,
                )
            if show_inv_cum and not inv_series.empty:
                fig_inv.add_trace(
                    go.Scatter(
                        x=inv_series["periodo"],
                        y=inv_series["acumulado"],
                        name="Acumulado no Período",
                        mode="lines+markers",
                        line=dict(color=COLORS["acumulado"], width=2.5, dash="dot"),
                        marker=dict(size=5),
                        hovertemplate="<b>Acumulado</b>: R$ %{y:,.2f}<extra></extra>",
                    ),
                    secondary_y=True,
                )
            apply_clean_layout(fig_inv, height=390, barmode="relative")
            if show_inv_cum:
                fig_inv.update_yaxes(
                    title_text="Acumulado (R$)",
                    tickprefix="R$ ",
                    separatethousands=True,
                    showgrid=False,
                    secondary_y=True,
                )
            st.plotly_chart(fig_inv, use_container_width=True)
        else:
            fig_inv = make_subplots(specs=[[{"secondary_y": True}]])
            bar_colors = [
                COLORS["invest_pos"] if v >= 0 else COLORS["invest_neg"]
                for v in inv_series["investimentos"]
            ]
            custom_ap = inv_series[["aportes_pos", "resgates_neg"]].to_numpy()
            fig_inv.add_trace(
                go.Bar(
                    x=inv_series["periodo"],
                    y=inv_series["investimentos"],
                    name="Aporte Líquido (Ap − Resg)",
                    marker_color=bar_colors,
                    customdata=custom_ap,
                    hovertemplate=(
                        "<b>Líquido (Ap − Resg)</b>: R$ %{y:,.2f}<br>"
                        "Aportes (+): R$ %{customdata[0]:,.2f}<br>"
                        "Resgates (−): R$ %{customdata[1]:,.2f}<extra></extra>"
                    ),
                ),
                secondary_y=False,
            )
            if show_inv_cum:
                fig_inv.add_trace(
                    go.Scatter(
                        x=inv_series["periodo"],
                        y=inv_series["acumulado"],
                        name="Acumulado no Período",
                        mode="lines+markers",
                        line=dict(color=COLORS["acumulado"], width=2.5),
                        marker=dict(size=5),
                        hovertemplate="<b>Acumulado</b>: R$ %{y:,.2f}<extra></extra>",
                    ),
                    secondary_y=True,
                )
            apply_clean_layout(fig_inv, height=390, barmode="group")
            if show_inv_cum:
                fig_inv.update_yaxes(
                    title_text="Acumulado (R$)",
                    tickprefix="R$ ",
                    separatethousands=True,
                    showgrid=False,
                    secondary_y=True,
                )
            st.plotly_chart(fig_inv, use_container_width=True)

    with tab_inv_perf:
        try:
            real_inv_df = fetch_real_investments_data()
        except Exception as exc:
            real_inv_df = pd.DataFrame()
            st.warning(f"Não foi possível carregar `annual_investments`: {exc}")

        if real_inv_df.empty:
            st.info("Nenhum fechamento real cadastrado em `annual_investments`. Cadastre em Backoffice → ETL → ETL Anual & Backup.")
        else:
            pf_c1, pf_c2 = st.columns([2.2, 1.3], vertical_alignment="bottom")
            with pf_c1:
                inv_preset = st.segmented_control(
                    "Carteiras analisadas",
                    options=["Todas (A+B+C+D)", "Investimentos (A+D)", "Reserva (A)", "Independência (D)", "Personalizar"],
                    default="Todas (A+B+C+D)",
                    key="hist_inv_perf_preset",
                ) or "Todas (A+B+C+D)"

            preset_cat_map = {
                "Todas (A+B+C+D)": ["A", "B", "C", "D"],
                "Investimentos (A+D)": ["A", "D"],
                "Reserva (A)": ["A"],
                "Independência (D)": ["D"],
            }
            if inv_preset == "Personalizar":
                with pf_c2:
                    perf_cats = st.pills(
                        "Escolha as carteiras",
                        options=list(annual_history.INVESTMENT_CATEGORIES),
                        default=["A", "D"],
                        selection_mode="multi",
                        key="hist_inv_perf_custom_cats",
                    ) or []
            else:
                perf_cats = preset_cat_map[inv_preset]
                with pf_c2:
                    show_cum_pocket = st.toggle(
                        "Mostrar Aporte Acumulado (sem juros)",
                        value=False,
                        key="hist_inv_show_cum_pocket",
                    )

            if inv_preset == "Personalizar":
                show_cum_pocket = st.toggle(
                    "Mostrar Aporte Acumulado (sem juros)",
                    value=False,
                    key="hist_inv_show_cum_pocket_custom",
                )

            if not perf_cats:
                st.info("Selecione pelo menos uma carteira para exibir a comparação.")
            else:
                perf_all_df = annual_history.build_investment_performance(df_all, real_inv_df, categories=perf_cats)
                perf_df = perf_all_df[perf_all_df["ano"].isin(selected_years)].copy().reset_index(drop=True)
                # Anos que possuem fechamento do ano anterior (para comparar Previsto vs Observado)
                perf_comp_df = perf_df[perf_df["has_prev_year"] == True].copy().reset_index(drop=True)

                if perf_df.empty:
                    st.info("Os anos selecionados no filtro superior ainda não possuem fechamento real cadastrado em `annual_investments`.")
                else:
                    last_row = perf_comp_df.iloc[-1] if not perf_comp_df.empty else perf_df.iloc[-1]
                    last_real = float(last_row["saldo_real"])
                    last_prev = float(last_row["saldo_previsto"]) if pd.notna(last_row["saldo_previsto"]) else None
                    last_delta = float(last_row["delta_real_previsto"]) if pd.notna(last_row["delta_real_previsto"]) else None
                    sum_deltas = round(float(perf_comp_df["delta_real_previsto"].sum()), 2) if not perf_comp_df.empty else 0.0

                    pm1, pm2, pm3, pm4 = st.columns(4)
                    pm1.metric(
                        f"Observado na Conta ({last_row['competencia']})",
                        annual_history.format_brl(last_real),
                    )
                    pm2.metric(
                        f"Previsto na Planilha ({last_row['competencia']})",
                        annual_history.format_brl(last_prev) if last_prev is not None else "—",
                    )
                    pm3.metric(
                        f"Delta em {int(last_row['ano'])} (Obs − Prev)",
                        annual_history.format_brl(last_delta) if last_delta is not None else "—",
                        delta="Acima do previsto" if (last_delta or 0) >= 0 else "Abaixo do previsto",
                        delta_color="normal" if (last_delta or 0) >= 0 else "inverse",
                    )
                    pm4.metric(
                        "Soma dos Deltas no Período",
                        annual_history.format_brl(sum_deltas),
                        delta=f"{len(perf_comp_df)} fechamento(s) comparados",
                        delta_color="off",
                    )

                    g_left, g_right = st.columns([1.15, 1], gap="medium")

                    with g_left:
                        st.markdown("**📈 Observado na Conta vs Previsto na Planilha (`12/YY`)**")
                        plot_pat = perf_comp_df if not perf_comp_df.empty else perf_df
                        fig_pat = go.Figure()
                        fig_pat.add_trace(
                            go.Scatter(
                                x=plot_pat["ano"].astype(str),
                                y=plot_pat["saldo_real"],
                                name="Observado na Conta (12/YY)",
                                mode="lines+markers",
                                line=dict(color=COLORS["receita"], width=3),
                                marker=dict(size=7),
                                fill="tozeroy",
                                fillcolor="rgba(16, 185, 129, 0.08)",
                                hovertemplate="<b>Observado Conta</b>: R$ %{y:,.2f}<extra></extra>",
                            )
                        )
                        if not perf_comp_df.empty:
                            fig_pat.add_trace(
                                go.Scatter(
                                    x=perf_comp_df["ano"].astype(str),
                                    y=perf_comp_df["saldo_previsto"],
                                    name="Previsto Planilha (12/YY)",
                                    mode="lines+markers",
                                    line=dict(color=COLORS["saidas"], width=2.5, dash="dot"),
                                    marker=dict(size=6),
                                    hovertemplate="<b>Previsto Planilha</b>: R$ %{y:,.2f}<extra></extra>",
                                )
                            )
                        if show_cum_pocket:
                            fig_pat.add_trace(
                                go.Scatter(
                                    x=plot_pat["ano"].astype(str),
                                    y=plot_pat["aporte_acumulado"],
                                    name="Aporte Acumulado (sem juros)",
                                    mode="lines+markers",
                                    line=dict(color="#94A3B8", width=2, dash="dash"),
                                    marker=dict(size=5),
                                    hovertemplate="<b>Aporte Acumulado</b>: R$ %{y:,.2f}<extra></extra>",
                                )
                            )
                        apply_clean_layout(fig_pat, height=360)
                        st.plotly_chart(fig_pat, use_container_width=True)

                    with g_right:
                        st.markdown("**📊 Delta Anual: Observado − Previsto (`R$`)**")
                        fig_delta = go.Figure()
                        d_colors = [
                            COLORS["invest_pos"] if v >= 0 else COLORS["invest_neg"]
                            for v in perf_comp_df["delta_real_previsto"]
                        ]
                        fig_delta.add_trace(
                            go.Bar(
                                x=perf_comp_df["ano"].astype(str),
                                y=perf_comp_df["delta_real_previsto"],
                                name="Delta (Obs − Prev)",
                                marker_color=d_colors,
                                hovertemplate="<b>Delta (Obs − Prev)</b>: R$ %{y:,.2f}<extra></extra>",
                            )
                        )
                        apply_clean_layout(fig_delta, height=360)
                        fig_delta.update_layout(showlegend=False)
                        st.plotly_chart(fig_delta, use_container_width=True)

                    with st.expander("📋 Tabela Factual Ano a Ano (Aportes, Resgates, Previsto vs Observado)", expanded=True):
                        disp_perf = perf_comp_df[
                            [
                                "ano",
                                "saldo_inicial",
                                "aportes_pos",
                                "resgates_neg",
                                "aporte_liquido",
                                "saldo_previsto",
                                "saldo_real",
                                "delta_real_previsto",
                            ]
                        ].copy()
                        st.dataframe(
                            disp_perf,
                            use_container_width=True,
                            hide_index=True,
                            column_config={
                                "ano": st.column_config.NumberColumn("Ano", format="%d"),
                                "saldo_inicial": st.column_config.NumberColumn("Saldo Inicial", format="R$ %.2f"),
                                "aportes_pos": st.column_config.NumberColumn("Aportes (+)", format="R$ %.2f"),
                                "resgates_neg": st.column_config.NumberColumn("Resgates (−)", format="R$ %.2f"),
                                "aporte_liquido": st.column_config.NumberColumn("Líquido (Ap − Resg)", format="R$ %.2f"),
                                "saldo_previsto": st.column_config.NumberColumn("Previsto Planilha (12/YY)", format="R$ %.2f"),
                                "saldo_real": st.column_config.NumberColumn("Observado Conta (12/YY)", format="R$ %.2f"),
                                "delta_real_previsto": st.column_config.NumberColumn("Delta (Obs − Prev)", format="R$ %.2f"),
                            },
                        )
                        st.caption(
                            "💡 **Previsto Planilha (`12/YY`)** = `Saldo Inicial + Aportes (+) + Resgates (−)` — corresponde exatamente ao saldo acumulado da aba `Investimentos` antes da atualização real de virada de ano."
                        )
                        st.download_button(
                            "📥 Exportar Tabela CSV",
                            data=disp_perf.to_csv(index=False).encode("utf-8"),
                            file_name=f"patrimonio_real_vs_previsto_{'_'.join(perf_cats).lower()}.csv",
                            mime="text/csv",
                            key="btn_dl_inv_perf_csv",
                        )

# ==============================================================================
# BLOCO 4: OSCILAÇÃO POR CATEGORIA / MACRO-CATEGORIA
# ==============================================================================
with st.container(border=True):
    st.subheader(f"🔍 Oscilação por Categoria ({granularity})")
    st.markdown(
        '<div class="section-caption">Acompanhe como uma ou mais categorias (ou macro-categorias) variaram ao longo dos meses ou anos.</div>',
        unsafe_allow_html=True,
    )

    cat_c1, cat_c2, cat_c3 = st.columns([1.2, 2.5, 1.0], vertical_alignment="bottom")
    with cat_c1:
        cat_level_label = st.segmented_control(
            "Nível",
            options=["Categoria", "Macro-Categoria"],
            default="Categoria",
            key="hist_cat_level",
        ) or "Categoria"
    level_col = "macro_categoria" if cat_level_label == "Macro-Categoria" else "categoria"

    # Ordena opções pelo maior volume absoluto no período para facilitar a escolha
    ranked_options = (
        df_filtered.groupby(level_col)["valor_categoria"]
        .sum()
        .abs()
        .sort_values(ascending=False)
        .index.tolist()
    )
    default_cat = [ranked_options[0]] if ranked_options else []

    with cat_c2:
        selected_items = st.multiselect(
            f"Selecionar {cat_level_label}(s)",
            options=ranked_options,
            default=default_cat,
            key=f"hist_cat_items_{level_col}",
            placeholder="Escolha uma ou mais opções para comparar...",
        )
    with cat_c3:
        cat_chart_style = st.segmented_control(
            "Gráfico",
            options=["Linhas", "Barras"],
            default="Linhas",
            key="hist_cat_chart_style",
        ) or "Linhas"

    if not selected_items:
        st.info(f"Selecione pelo menos uma {cat_level_label.lower()} para visualizar a oscilação.")
    else:
        cat_series_df, cat_stats = annual_history.build_category_series(
            df_filtered,
            level=level_col,
            selected_items=selected_items,
            granularity=granularity,
        )

        cm1, cm2, cm3, cm4 = st.columns(4)
        cm1.metric("Total no Período", annual_history.format_brl(cat_stats["total"]))
        cm2.metric(f"Média por {unit_label.capitalize()}", annual_history.format_brl(cat_stats["media"]))
        cm3.metric(
            "Pico (Máximo)",
            annual_history.format_brl(cat_stats["max_val"]),
            delta=cat_stats["max_periodo"],
            delta_color="off",
        )
        cm4.metric(
            "Mínimo",
            annual_history.format_brl(cat_stats["min_val"]),
            delta=cat_stats["min_periodo"],
            delta_color="off",
        )

        fig_cat = go.Figure()
        for idx, item_name in enumerate(selected_items):
            sub_item = cat_series_df[cat_series_df["item"] == item_name]
            color = COLORS["palette"][idx % len(COLORS["palette"])]
            if cat_chart_style == "Barras":
                fig_cat.add_trace(
                    go.Bar(
                        x=sub_item["periodo"],
                        y=sub_item["valor"],
                        name=item_name,
                        marker_color=color,
                        hovertemplate="<b>%{fullData.name}</b>: R$ %{y:,.2f}<extra></extra>",
                    )
                )
            else:
                fig_cat.add_trace(
                    go.Scatter(
                        x=sub_item["periodo"],
                        y=sub_item["valor"],
                        name=item_name,
                        mode="lines+markers",
                        line=dict(color=color, width=2.5),
                        marker=dict(size=6),
                        hovertemplate="<b>%{fullData.name}</b>: R$ %{y:,.2f}<extra></extra>",
                    )
                )

        # Linha tracejada de média quando apenas 1 item está selecionado
        if len(selected_items) == 1:
            fig_cat.add_hline(
                y=cat_stats["media"],
                line_dash="dash",
                line_color="#94A3B8",
                annotation_text=f"Média: {annual_history.format_brl(cat_stats['media'])}",
                annotation_position="top right",
            )

        apply_clean_layout(fig_cat, height=380, barmode="group")
        st.plotly_chart(fig_cat, use_container_width=True)
