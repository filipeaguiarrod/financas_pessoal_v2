"""Módulo de leitura e agregação do histórico financeiro anual (financials.annual_balances)."""

from __future__ import annotations

from typing import Any

import pandas as pd

RECEITA_MACRO = "Recebimentos"
INVESTIMENTOS_MACRO = "Investimentos"


def format_brl(value: float | int | None) -> str:
    """Formata um número em Real brasileiro (ex.: R$ 1.234,56 ou -R$ 1.234,56)."""
    if value is None or pd.isna(value):
        return "R$ 0,00"
    val = float(value)
    sign = "-" if val < 0 else ""
    formatted = f"{abs(val):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{sign}R$ {formatted}"


def normalize_annual_balances_df(df: pd.DataFrame | None) -> pd.DataFrame:
    """Padroniza tipos e colunas auxiliares (ano, mes) de annual_balances."""
    expected_cols = ["data", "macro_categoria", "categoria", "valor_categoria", "dt_competencia"]
    if df is None or df.empty:
        out = pd.DataFrame(columns=expected_cols + ["ano", "mes"])
        return out

    out = df.copy()
    for col in expected_cols:
        if col not in out.columns:
            out[col] = None

    out["data"] = pd.to_datetime(out["data"], errors="coerce")
    out = out.dropna(subset=["data"]).copy()
    out["macro_categoria"] = out["macro_categoria"].astype(str).str.strip()
    out["categoria"] = out["categoria"].astype(str).str.strip()
    out["valor_categoria"] = pd.to_numeric(out["valor_categoria"], errors="coerce").fillna(0.0).astype(float)
    out["ano"] = out["data"].dt.year.astype(int)
    out["mes"] = out["data"].dt.month.astype(int)
    return out.sort_values(["data", "macro_categoria", "categoria"]).reset_index(drop=True)


def load_annual_balances(psql: Any) -> pd.DataFrame:
    """Carrega todos os registros de {schema}.annual_balances do PostgreSQL."""
    schema = getattr(psql, "db_schema", None) or "financials"
    query = f"""
        SELECT data, macro_categoria, categoria, valor_categoria, dt_competencia
        FROM {schema}.annual_balances
        ORDER BY data, macro_categoria, categoria
    """
    raw_df = psql.query_to_df(query)
    return normalize_annual_balances_df(raw_df)


def filter_by_years(df: pd.DataFrame, years: list[int] | None) -> pd.DataFrame:
    """Filtra annual_balances pelos anos informados."""
    norm = normalize_annual_balances_df(df)
    if norm.empty or not years:
        return norm
    year_set = {int(y) for y in years}
    return norm[norm["ano"].isin(year_set)].copy().reset_index(drop=True)


def _attach_period(df: pd.DataFrame, granularity: str) -> pd.DataFrame:
    gran = (granularity or "Anual").strip().lower()
    out = df.copy()
    if gran.startswith("mens"):
        out["periodo"] = out["data"].dt.strftime("%Y-%m")
        out["periodo_dt"] = out["data"].dt.to_period("M").dt.to_timestamp()
    else:
        out["periodo"] = out["data"].dt.strftime("%Y")
        out["periodo_dt"] = pd.to_datetime(out["ano"].astype(str) + "-01-01")
    return out


def summarize_loaded_years(df: pd.DataFrame) -> pd.DataFrame:
    """Gera resumo por ano já gravado em annual_balances (para o Backoffice ETL Anual)."""
    norm = normalize_annual_balances_df(df)
    cols = [
        "ano",
        "linhas",
        "receita",
        "despesas",
        "investimentos",
        "saidas",
        "saldo_liquido",
        "ultima_carga",
    ]
    if norm.empty:
        return pd.DataFrame(columns=cols)

    records: list[dict[str, Any]] = []
    for year, grp in norm.groupby("ano", sort=True):
        receita = round(float(grp.loc[grp["macro_categoria"] == RECEITA_MACRO, "valor_categoria"].sum()), 2)
        investimentos = round(float(grp.loc[grp["macro_categoria"] == INVESTIMENTOS_MACRO, "valor_categoria"].sum()), 2)
        despesas = round(
            float(
                grp.loc[
                    ~grp["macro_categoria"].isin([RECEITA_MACRO, INVESTIMENTOS_MACRO]),
                    "valor_categoria",
                ].sum()
            ),
            2,
        )
        saidas = round(despesas + investimentos, 2)
        saldo_liquido = round(receita - saidas, 2)

        last_sync_series = pd.to_datetime(grp["dt_competencia"], errors="coerce").dropna()
        last_sync = last_sync_series.max().strftime("%d/%m/%Y") if not last_sync_series.empty else "-"

        records.append(
            {
                "ano": int(year),
                "linhas": int(len(grp)),
                "receita": receita,
                "despesas": despesas,
                "investimentos": investimentos,
                "saidas": saidas,
                "saldo_liquido": saldo_liquido,
                "ultima_carga": last_sync,
            }
        )

    return pd.DataFrame(records, columns=cols).sort_values("ano", ascending=False).reset_index(drop=True)


def build_overview_series(df: pd.DataFrame, granularity: str = "Anual") -> pd.DataFrame:
    """Agrega Receita, Despesas, Investimentos, Saídas e Saldo Líquido por Ano ou Mês."""
    norm = normalize_annual_balances_df(df)
    cols = ["periodo", "periodo_dt", "receita", "despesas", "investimentos", "saidas", "saldo_liquido"]
    if norm.empty:
        return pd.DataFrame(columns=cols)

    with_p = _attach_period(norm, granularity)
    periods = (
        with_p[["periodo", "periodo_dt"]]
        .drop_duplicates()
        .sort_values("periodo_dt")
        .reset_index(drop=True)
    )

    is_receita = with_p["macro_categoria"] == RECEITA_MACRO
    is_invest = with_p["macro_categoria"] == INVESTIMENTOS_MACRO
    is_despesa = ~(is_receita | is_invest)

    rec_s = with_p.loc[is_receita].groupby("periodo")["valor_categoria"].sum()
    inv_s = with_p.loc[is_invest].groupby("periodo")["valor_categoria"].sum()
    desp_s = with_p.loc[is_despesa].groupby("periodo")["valor_categoria"].sum()

    out = periods.copy()
    out["receita"] = out["periodo"].map(rec_s).fillna(0.0).round(2)
    out["despesas"] = out["periodo"].map(desp_s).fillna(0.0).round(2)
    out["investimentos"] = out["periodo"].map(inv_s).fillna(0.0).round(2)
    out["saidas"] = (out["despesas"] + out["investimentos"]).round(2)
    out["saldo_liquido"] = (out["receita"] - out["saidas"]).round(2)
    return out[cols]


def build_investments_series(
    df: pd.DataFrame,
    granularity: str = "Anual",
    by_category: bool = False,
) -> pd.DataFrame:
    """Retorna a evolução de Investimentos (aportes +, resgates -, líquido e acumulado, ou por carteira)."""
    norm = normalize_annual_balances_df(df)
    if norm.empty:
        if by_category:
            return pd.DataFrame(columns=["periodo", "periodo_dt", "categoria", "valor"])
        return pd.DataFrame(
            columns=["periodo", "periodo_dt", "aportes_pos", "resgates_neg", "investimentos", "acumulado"]
        )

    with_p = _attach_period(norm, granularity)
    periods = (
        with_p[["periodo", "periodo_dt"]]
        .drop_duplicates()
        .sort_values("periodo_dt")
        .reset_index(drop=True)
    )
    inv_df = with_p[with_p["macro_categoria"] == INVESTIMENTOS_MACRO]

    if not by_category:
        inv_s = inv_df.groupby("periodo")["valor_categoria"].sum()
        pos_s = inv_df[inv_df["valor_categoria"] > 0].groupby("periodo")["valor_categoria"].sum()
        neg_s = inv_df[inv_df["valor_categoria"] < 0].groupby("periodo")["valor_categoria"].sum()
        out = periods.copy()
        out["aportes_pos"] = out["periodo"].map(pos_s).fillna(0.0).round(2)
        out["resgates_neg"] = out["periodo"].map(neg_s).fillna(0.0).round(2)
        out["investimentos"] = out["periodo"].map(inv_s).fillna(0.0).round(2)
        out["acumulado"] = out["investimentos"].cumsum().round(2)
        return out[["periodo", "periodo_dt", "aportes_pos", "resgates_neg", "investimentos", "acumulado"]]

    if inv_df.empty:
        return pd.DataFrame(columns=["periodo", "periodo_dt", "categoria", "valor"])

    cats = sorted(inv_df["categoria"].dropna().unique().tolist())
    grouped = (
        inv_df.groupby(["periodo", "categoria"], as_index=False)["valor_categoria"]
        .sum()
        .rename(columns={"valor_categoria": "valor"})
    )

    grid = periods.assign(_k=1).merge(pd.DataFrame({"categoria": cats, "_k": 1}), on="_k").drop(columns=["_k"])
    out = grid.merge(grouped, on=["periodo", "categoria"], how="left")
    out["valor"] = out["valor"].fillna(0.0).round(2)
    return out.sort_values(["periodo_dt", "categoria"]).reset_index(drop=True)


def build_category_series(
    df: pd.DataFrame,
    level: str,
    selected_items: list[str],
    granularity: str = "Anual",
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Retorna série temporal preenchida e estatísticas para categorias ou macro-categorias."""
    col_name = "macro_categoria" if level == "macro_categoria" else "categoria"
    norm = normalize_annual_balances_df(df)
    items = [str(item).strip() for item in (selected_items or []) if str(item).strip()]

    empty_stats = {
        "total": 0.0,
        "media": 0.0,
        "max_val": 0.0,
        "max_periodo": "-",
        "min_val": 0.0,
        "min_periodo": "-",
        "period_count": 0,
    }
    if norm.empty or not items:
        return pd.DataFrame(columns=["periodo", "periodo_dt", "item", "valor"]), empty_stats

    with_p = _attach_period(norm, granularity)
    periods = (
        with_p[["periodo", "periodo_dt"]]
        .drop_duplicates()
        .sort_values("periodo_dt")
        .reset_index(drop=True)
    )

    sub = with_p[with_p[col_name].isin(items)]
    grouped = (
        sub.groupby(["periodo", col_name], as_index=False)["valor_categoria"]
        .sum()
        .rename(columns={col_name: "item", "valor_categoria": "valor"})
    )

    grid = periods.assign(_k=1).merge(pd.DataFrame({"item": items, "_k": 1}), on="_k").drop(columns=["_k"])
    series_df = grid.merge(grouped, on=["periodo", "item"], how="left")
    series_df["valor"] = series_df["valor"].fillna(0.0).round(2)
    series_df = series_df.sort_values(["periodo_dt", "item"]).reset_index(drop=True)

    # Estatísticas sobre a soma dos itens selecionados por período
    by_period = series_df.groupby(["periodo", "periodo_dt"], as_index=False)["valor"].sum().sort_values("periodo_dt")
    total = round(float(by_period["valor"].sum()), 2)
    media = round(float(by_period["valor"].mean()), 2) if not by_period.empty else 0.0
    max_row = by_period.loc[by_period["valor"].idxmax()]
    min_row = by_period.loc[by_period["valor"].idxmin()]

    stats = {
        "total": total,
        "media": media,
        "max_val": round(float(max_row["valor"]), 2),
        "max_periodo": str(max_row["periodo"]),
        "min_val": round(float(min_row["valor"]), 2),
        "min_periodo": str(min_row["periodo"]),
        "period_count": int(len(by_period)),
    }
    return series_df, stats


INVESTMENT_CATEGORIES = ("A", "B", "C", "D")
INVESTMENT_CATEGORY_LABELS = {
    "A": "A — Reserva de Emergência",
    "B": "B — Plano",
    "C": "C — Viagem",
    "D": "D — Independência Financeira",
}

HISTORICAL_ANNUAL_INVESTMENTS_SEED: list[dict[str, Any]] = [
    {"ano": 2018, "categoria": "A", "saldo_real": 15976.15, "observacao": "Fechamento auditado"},
    {"ano": 2018, "categoria": "B", "saldo_real": 2000.00, "observacao": "Fechamento auditado"},
    {"ano": 2018, "categoria": "C", "saldo_real": 0.00, "observacao": "Fechamento auditado"},
    {"ano": 2018, "categoria": "D", "saldo_real": 0.00, "observacao": "Fechamento auditado"},
    {"ano": 2019, "categoria": "A", "saldo_real": 23019.63, "observacao": "Fechamento auditado"},
    {"ano": 2019, "categoria": "B", "saldo_real": 13750.00, "observacao": "Fechamento auditado"},
    {"ano": 2019, "categoria": "C", "saldo_real": 0.00, "observacao": "Fechamento auditado"},
    {"ano": 2019, "categoria": "D", "saldo_real": 9317.00, "observacao": "Fechamento auditado"},
    {"ano": 2020, "categoria": "A", "saldo_real": 30521.82, "observacao": "Fechamento auditado"},
    {"ano": 2020, "categoria": "B", "saldo_real": 13450.00, "observacao": "Fechamento auditado"},
    {"ano": 2020, "categoria": "C", "saldo_real": 700.00, "observacao": "Fechamento auditado"},
    {"ano": 2020, "categoria": "D", "saldo_real": 31365.89, "observacao": "Fechamento auditado"},
    {"ano": 2021, "categoria": "A", "saldo_real": 37821.82, "observacao": "Fechamento auditado"},
    {"ano": 2021, "categoria": "B", "saldo_real": 13450.00, "observacao": "Fechamento auditado"},
    {"ano": 2021, "categoria": "C", "saldo_real": 3428.51, "observacao": "Fechamento auditado"},
    {"ano": 2021, "categoria": "D", "saldo_real": 61360.49, "observacao": "Fechamento auditado"},
    {"ano": 2022, "categoria": "A", "saldo_real": 39062.64, "observacao": "Fechamento auditado"},
    {"ano": 2022, "categoria": "B", "saldo_real": 0.00, "observacao": "Fechamento auditado"},
    {"ano": 2022, "categoria": "C", "saldo_real": 0.00, "observacao": "Fechamento auditado"},
    {"ano": 2022, "categoria": "D", "saldo_real": 66882.66, "observacao": "Fechamento auditado"},
    {"ano": 2023, "categoria": "A", "saldo_real": 77837.61, "observacao": "Fechamento auditado"},
    {"ano": 2023, "categoria": "B", "saldo_real": 0.00, "observacao": "Fechamento auditado"},
    {"ano": 2023, "categoria": "C", "saldo_real": 3821.54, "observacao": "Fechamento auditado"},
    {"ano": 2023, "categoria": "D", "saldo_real": 85959.69, "observacao": "Fechamento auditado"},
    {"ano": 2024, "categoria": "A", "saldo_real": 77511.40, "observacao": "Fechamento auditado"},
    {"ano": 2024, "categoria": "B", "saldo_real": 0.00, "observacao": "Fechamento auditado"},
    {"ano": 2024, "categoria": "C", "saldo_real": 614.30, "observacao": "Fechamento auditado"},
    {"ano": 2024, "categoria": "D", "saldo_real": 85397.43, "observacao": "Fechamento auditado"},
    {"ano": 2025, "categoria": "A", "saldo_real": 78799.85, "observacao": "Fechamento auditado"},
    {"ano": 2025, "categoria": "B", "saldo_real": 1043.46, "observacao": "Fechamento auditado"},
    {"ano": 2025, "categoria": "C", "saldo_real": 0.00, "observacao": "Fechamento auditado"},
    {"ano": 2025, "categoria": "D", "saldo_real": 94271.60, "observacao": "Fechamento auditado"},
]


def load_annual_investments(psql: Any) -> pd.DataFrame:
    """Garante tabela annual_investments, aplica seed 2018-2025 se vazia e retorna saldos reais."""
    psql.seed_annual_investments_if_empty(HISTORICAL_ANNUAL_INVESTMENTS_SEED)
    return psql.get_annual_investments()


def pivot_annual_investments(real_df: pd.DataFrame) -> pd.DataFrame:
    """Gera visão pivô (Ano | Competência | A | B | C | D | Total Real) para exibição."""
    cols = ["ano", "competencia", "A", "B", "C", "D", "total_real"]
    if real_df is None or real_df.empty:
        return pd.DataFrame(columns=cols)

    df = real_df.copy()
    df["ano"] = df["ano"].astype(int)
    df["categoria"] = df["categoria"].astype(str).str.strip().str.upper()
    df["saldo_real"] = pd.to_numeric(df["saldo_real"], errors="coerce").fillna(0.0).astype(float)

    piv = df.pivot_table(index="ano", columns="categoria", values="saldo_real", aggfunc="sum", fill_value=0.0)
    for cat in INVESTMENT_CATEGORIES:
        if cat not in piv.columns:
            piv[cat] = 0.0
    piv = piv[list(INVESTMENT_CATEGORIES)].reset_index()
    piv["competencia"] = piv["ano"].map(lambda y: f"12/{int(y)}")
    piv["total_real"] = piv[list(INVESTMENT_CATEGORIES)].sum(axis=1).round(2)
    return piv[cols].sort_values("ano", ascending=False).reset_index(drop=True)


def build_investment_performance(
    balances_df: pd.DataFrame,
    real_investments_df: pd.DataFrame,
    categories: list[str] | None = None,
) -> pd.DataFrame:
    """Cruza aportes líquidos (annual_balances) com saldos reais 12/YYYY (annual_investments).

    Retorna métricas estritamente factuais ano a ano:
    saldo_inicial, aportes_pos, resgates_neg, aporte_liquido (Aporte - Resgate),
    aporte_acumulado, saldo_previsto (Saldo Inicial + Líquido), saldo_real (12/YYYY)
    e delta_real_previsto (Observado - Previsto).
    """
    cols = [
        "ano",
        "competencia",
        "saldo_inicial",
        "aportes_pos",
        "resgates_neg",
        "aporte_liquido",
        "aporte_acumulado",
        "saldo_previsto",
        "saldo_real",
        "delta_real_previsto",
        "has_prev_year",
    ]
    if real_investments_df is None or real_investments_df.empty:
        return pd.DataFrame(columns=cols)

    selected_cats = (
        [str(c).strip().upper() for c in categories if str(c).strip()]
        if categories
        else list(INVESTMENT_CATEGORIES)
    )
    if not selected_cats:
        return pd.DataFrame(columns=cols)

    rdf = real_investments_df.copy()
    rdf["ano"] = rdf["ano"].astype(int)
    rdf["categoria"] = rdf["categoria"].astype(str).str.strip().str.upper()
    rdf["saldo_real"] = pd.to_numeric(rdf["saldo_real"], errors="coerce").fillna(0.0).astype(float)
    real_by_year = (
        rdf[rdf["categoria"].isin(selected_cats)]
        .groupby("ano")["saldo_real"]
        .sum()
        .to_dict()
    )

    years = sorted(int(y) for y in rdf["ano"].unique())
    if not years:
        return pd.DataFrame(columns=cols)

    norm_bal = normalize_annual_balances_df(balances_df)
    inv_bal = norm_bal[norm_bal["macro_categoria"] == INVESTIMENTOS_MACRO].copy()
    pos_by_year: dict[int, float] = {}
    neg_by_year: dict[int, float] = {}
    liq_by_year: dict[int, float] = {}

    if not inv_bal.empty:
        inv_bal["cat_up"] = inv_bal["categoria"].str.upper()
        sub_bal = inv_bal[inv_bal["cat_up"].isin(selected_cats)]
        liq_by_year = sub_bal.groupby("ano")["valor_categoria"].sum().to_dict()
        pos_by_year = sub_bal[sub_bal["valor_categoria"] > 0].groupby("ano")["valor_categoria"].sum().to_dict()
        neg_by_year = sub_bal[sub_bal["valor_categoria"] < 0].groupby("ano")["valor_categoria"].sum().to_dict()

    records: list[dict[str, Any]] = []
    cum_aporte = 0.0

    for yr in years:
        saldo_real = round(float(real_by_year.get(yr, 0.0)), 2)
        aportes_pos = round(float(pos_by_year.get(yr, 0.0)), 2)
        resgates_neg = round(float(neg_by_year.get(yr, 0.0)), 2)
        aporte_liquido = round(float(liq_by_year.get(yr, 0.0)), 2)
        cum_aporte = round(cum_aporte + aporte_liquido, 2)

        has_prev = (yr - 1) in real_by_year
        if has_prev:
            saldo_ini = round(float(real_by_year[yr - 1]), 2)
            saldo_previsto: float | None = round(saldo_ini + aporte_liquido, 2)
            delta_rp: float | None = round(saldo_real - saldo_previsto, 2)
        else:
            saldo_ini = 0.0
            saldo_previsto = None
            delta_rp = None

        records.append(
            {
                "ano": yr,
                "competencia": f"12/{yr}",
                "saldo_inicial": saldo_ini,
                "aportes_pos": aportes_pos,
                "resgates_neg": resgates_neg,
                "aporte_liquido": aporte_liquido,
                "aporte_acumulado": cum_aporte,
                "saldo_previsto": saldo_previsto,
                "saldo_real": saldo_real,
                "delta_real_previsto": delta_rp,
                "has_prev_year": has_prev,
            }
        )

    return pd.DataFrame(records, columns=cols)
