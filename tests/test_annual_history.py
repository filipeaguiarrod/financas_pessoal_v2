import pandas as pd
import pytest

from src import annual_history


def _sample_df() -> pd.DataFrame:
    return pd.DataFrame(
        [
            # 2024-01
            {"data": "2024-01-01", "macro_categoria": "Recebimentos", "categoria": "Trabalho", "valor_categoria": 10000.0, "dt_competencia": "2026-12-23"},
            {"data": "2024-01-01", "macro_categoria": "Habitação", "categoria": "Aluguel", "valor_categoria": 3000.0, "dt_competencia": "2026-12-23"},
            {"data": "2024-01-01", "macro_categoria": "Lazer", "categoria": "Restaurante", "valor_categoria": 1000.0, "dt_competencia": "2026-12-23"},
            {"data": "2024-01-01", "macro_categoria": "Investimentos", "categoria": "A", "valor_categoria": 2000.0, "dt_competencia": "2026-12-23"},
            {"data": "2024-01-01", "macro_categoria": "Investimentos", "categoria": "B", "valor_categoria": 1500.0, "dt_competencia": "2026-12-23"},
            # 2024-02 (resgate parcial de investimento)
            {"data": "2024-02-01", "macro_categoria": "Recebimentos", "categoria": "Trabalho", "valor_categoria": 10000.0, "dt_competencia": "2026-12-23"},
            {"data": "2024-02-01", "macro_categoria": "Habitação", "categoria": "Aluguel", "valor_categoria": 3000.0, "dt_competencia": "2026-12-23"},
            {"data": "2024-02-01", "macro_categoria": "Lazer", "categoria": "Viagem", "valor_categoria": 8000.0, "dt_competencia": "2026-12-23"},
            {"data": "2024-02-01", "macro_categoria": "Investimentos", "categoria": "A", "valor_categoria": -1000.0, "dt_competencia": "2026-12-23"},
            # 2025-01
            {"data": "2025-01-01", "macro_categoria": "Recebimentos", "categoria": "Trabalho", "valor_categoria": 12000.0, "dt_competencia": "2026-12-23"},
            {"data": "2025-01-01", "macro_categoria": "Habitação", "categoria": "Aluguel", "valor_categoria": 3200.0, "dt_competencia": "2026-12-23"},
            {"data": "2025-01-01", "macro_categoria": "Investimentos", "categoria": "B", "valor_categoria": 4000.0, "dt_competencia": "2026-12-23"},
        ]
    )


def test_format_brl():
    assert annual_history.format_brl(1234.56) == "R$ 1.234,56"
    assert annual_history.format_brl(-9876.5) == "-R$ 9.876,50"
    assert annual_history.format_brl(0) == "R$ 0,00"


def test_summarize_loaded_years():
    summary = annual_history.summarize_loaded_years(_sample_df())
    assert list(summary["ano"]) == [2025, 2024]

    row_2024 = summary[summary["ano"] == 2024].iloc[0]
    assert row_2024["receita"] == pytest.approx(20000.0)
    assert row_2024["despesas"] == pytest.approx(15000.0)
    assert row_2024["investimentos"] == pytest.approx(2500.0)
    assert row_2024["saidas"] == pytest.approx(17500.0)
    assert row_2024["saldo_liquido"] == pytest.approx(2500.0)
    assert row_2024["ultima_carga"] == "23/12/2026"


def test_build_overview_series_annual_and_monthly():
    df = _sample_df()

    annual = annual_history.build_overview_series(df, granularity="Anual")
    assert list(annual["periodo"]) == ["2024", "2025"]
    assert annual.loc[annual["periodo"] == "2025", "saldo_liquido"].iloc[0] == pytest.approx(4800.0)

    monthly = annual_history.build_overview_series(df, granularity="Mensal")
    assert list(monthly["periodo"]) == ["2024-01", "2024-02", "2025-01"]
    feb = monthly[monthly["periodo"] == "2024-02"].iloc[0]
    assert feb["despesas"] == pytest.approx(11000.0)
    assert feb["investimentos"] == pytest.approx(-1000.0)
    assert feb["saidas"] == pytest.approx(10000.0)
    assert feb["saldo_liquido"] == pytest.approx(0.0)


def test_build_investments_series_total_and_by_category():
    df = _sample_df()

    total_m = annual_history.build_investments_series(df, granularity="Mensal", by_category=False)
    assert list(total_m["investimentos"]) == [3500.0, -1000.0, 4000.0]
    assert list(total_m["acumulado"]) == [3500.0, 2500.0, 6500.0]

    by_cat = annual_history.build_investments_series(df, granularity="Anual", by_category=True)
    # 2 anos x 2 categorias (A e B)
    assert len(by_cat) == 4
    val_2024_a = by_cat[(by_cat["periodo"] == "2024") & (by_cat["categoria"] == "A")]["valor"].iloc[0]
    val_2025_a = by_cat[(by_cat["periodo"] == "2025") & (by_cat["categoria"] == "A")]["valor"].iloc[0]
    assert val_2024_a == pytest.approx(1000.0)
    assert val_2025_a == pytest.approx(0.0)


def test_build_category_series_fills_missing_periods_and_computes_stats():
    df = _sample_df()

    series, stats = annual_history.build_category_series(
        df,
        level="categoria",
        selected_items=["Viagem"],
        granularity="Mensal",
    )
    assert list(series["periodo"]) == ["2024-01", "2024-02", "2025-01"]
    assert list(series["valor"]) == [0.0, 8000.0, 0.0]
    assert stats["total"] == pytest.approx(8000.0)
    assert stats["max_val"] == pytest.approx(8000.0)
    assert stats["max_periodo"] == "2024-02"
    assert stats["min_val"] == pytest.approx(0.0)
    assert stats["period_count"] == 3


def test_build_category_series_macro_level_multiple():
    df = _sample_df()
    series, stats = annual_history.build_category_series(
        df,
        level="macro_categoria",
        selected_items=["Habitação", "Lazer"],
        granularity="Anual",
    )
    assert len(series) == 4
    assert stats["total"] == pytest.approx(18200.0)
    assert stats["max_periodo"] == "2024"


def test_pivot_annual_investments():
    real_df = pd.DataFrame(annual_history.HISTORICAL_ANNUAL_INVESTMENTS_SEED)
    piv = annual_history.pivot_annual_investments(real_df)
    assert list(piv["ano"])[0] == 2025
    assert list(piv["ano"])[-1] == 2018
    row_2025 = piv[piv["ano"] == 2025].iloc[0]
    assert row_2025["competencia"] == "12/2025"
    assert row_2025["total_real"] == pytest.approx(174114.91)


def test_build_investment_performance_global_and_filtered():
    balances = pd.DataFrame(
        [
            {"data": "2023-01-01", "macro_categoria": "Investimentos", "categoria": "A", "valor_categoria": 10000.0},
            {"data": "2023-06-01", "macro_categoria": "Investimentos", "categoria": "D", "valor_categoria": 20000.0},
            {"data": "2024-03-01", "macro_categoria": "Investimentos", "categoria": "A", "valor_categoria": 7000.0},
            {"data": "2024-04-01", "macro_categoria": "Investimentos", "categoria": "A", "valor_categoria": -2000.0},
            {"data": "2024-07-01", "macro_categoria": "Investimentos", "categoria": "D", "valor_categoria": 10000.0},
            {"data": "2024-09-01", "macro_categoria": "Investimentos", "categoria": "B", "valor_categoria": 2000.0},
        ]
    )
    real_df = pd.DataFrame(
        [
            {"ano": 2023, "categoria": "A", "saldo_real": 10000.0},
            {"ano": 2023, "categoria": "B", "saldo_real": 0.0},
            {"ano": 2023, "categoria": "C", "saldo_real": 0.0},
            {"ano": 2023, "categoria": "D", "saldo_real": 20000.0},
            {"ano": 2024, "categoria": "A", "saldo_real": 16500.0},  # previsto 15000 -> +1500
            {"ano": 2024, "categoria": "B", "saldo_real": 0.0},
            {"ano": 2024, "categoria": "C", "saldo_real": 0.0},
            {"ano": 2024, "categoria": "D", "saldo_real": 32500.0},  # previsto 30000 -> +2500
        ]
    )

    perf_ad = annual_history.build_investment_performance(balances, real_df, categories=["A", "D"])
    r23 = perf_ad[perf_ad["ano"] == 2023].iloc[0]
    assert bool(r23["has_prev_year"]) is False
    assert pd.isna(r23["saldo_previsto"])

    r24 = perf_ad[perf_ad["ano"] == 2024].iloc[0]
    assert bool(r24["has_prev_year"]) is True
    assert r24["saldo_inicial"] == pytest.approx(30000.0)
    assert r24["aportes_pos"] == pytest.approx(17000.0)
    assert r24["resgates_neg"] == pytest.approx(-2000.0)
    assert r24["aporte_liquido"] == pytest.approx(15000.0)
    assert r24["saldo_previsto"] == pytest.approx(45000.0)
    assert r24["saldo_real"] == pytest.approx(49000.0)
    assert r24["delta_real_previsto"] == pytest.approx(4000.0)

    perf_a = annual_history.build_investment_performance(balances, real_df, categories=["A"])
    r24_a = perf_a[perf_a["ano"] == 2024].iloc[0]
    assert r24_a["aportes_pos"] == pytest.approx(7000.0)
    assert r24_a["resgates_neg"] == pytest.approx(-2000.0)
    assert r24_a["delta_real_previsto"] == pytest.approx(1500.0)
