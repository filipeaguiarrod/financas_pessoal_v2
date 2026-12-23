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
    """Retorna a evolução de Investimentos (total + acumulado, ou quebrado por categoria)."""
    norm = normalize_annual_balances_df(df)
    if norm.empty:
        if by_category:
            return pd.DataFrame(columns=["periodo", "periodo_dt", "categoria", "valor"])
        return pd.DataFrame(columns=["periodo", "periodo_dt", "investimentos", "acumulado"])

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
        out = periods.copy()
        out["investimentos"] = out["periodo"].map(inv_s).fillna(0.0).round(2)
        out["acumulado"] = out["investimentos"].cumsum().round(2)
        return out[["periodo", "periodo_dt", "investimentos", "acumulado"]]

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
