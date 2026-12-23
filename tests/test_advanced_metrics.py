"""Automated unit tests for Phase 6 Advanced Analytics engine."""

from __future__ import annotations

import pandas as pd
import pytest

from src.analytics.advanced_metrics import (
    ClassificationThresholds,
    SupplierScoreWeights,
    compute_abc_analysis,
    compute_abc_fsn_xyz_matrix,
    compute_price_inflation_alerts,
    compute_product_performance,
    compute_seasonality_index,
    compute_statistical_diagnostics,
    compute_supplier_analytics,
    compute_xyz_analysis,
)


def _sample_data():
    cats = pd.DataFrame({"category_id": ["C1", "C2"], "category_name": ["Chronic", "Acute"]})
    meds = pd.DataFrame(
        {
            "medicine_id": ["M1", "M2", "M3"],
            "medicine_name": ["MedA", "MedB", "MedC"],
            "category_id": ["C1", "C1", "C2"],
            "dosage_form": ["Tab", "Tab", "Cap"],
            "strength": ["500mg", "10mg", "250mg"],
            "manufacturer": ["LabX", "LabX", "LabY"],
            "base_price": [100.0, 50.0, 10.0],
        }
    )
    sups = pd.DataFrame({"supplier_id": ["S1", "S2"], "supplier_name": ["Sup1", "Sup2"], "city": ["Mumbai", "Pune"]})
    sales = pd.DataFrame(
        {
            "transaction_id": [f"T{i}" for i in range(1, 13)],
            "transaction_date": pd.date_range("2025-01-01", periods=12, freq="MS"),
            "branch_id": ["B1"] * 12,
            "medicine_id": ["M1"] * 6 + ["M2"] * 4 + ["M3"] * 2,
            "supplier_id": ["S1"] * 8 + ["S2"] * 4,
            "category_name": ["Chronic"] * 10 + ["Acute"] * 2,
            "quantity": [10, 10, 10, 10, 10, 10, 2, 10, 2, 10, 1, 20],
            "discount": [0.0, 5.0] * 6,
            "total_amount": [1000.0, 1000.0, 1000.0, 1000.0, 1000.0, 1000.0, 200.0, 500.0, 100.0, 500.0, 10.0, 100.0],
            "cogs": [700.0, 700.0, 700.0, 700.0, 700.0, 700.0, 140.0, 350.0, 70.0, 350.0, 7.0, 80.0],
            "gross_profit": [300.0, 300.0, 300.0, 300.0, 300.0, 300.0, 60.0, 150.0, 30.0, 150.0, 3.0, 20.0],
        }
    )
    inv = pd.DataFrame(
        {
            "medicine_id": ["M1", "M2", "M3"],
            "closing_stock": [30, 10, 5],
            "closing_stock_value_inr": [2100.0, 350.0, 20.0],
        }
    )
    purchases = pd.DataFrame(
        {
            "purchase_id": ["P1", "P2", "P3"],
            "supplier_id": ["S1", "S1", "S2"],
            "batch_id": ["BT1", "BT2", "BT3"],
            "medicine_id": ["M1", "M2", "M3"],
            "quantity": [100, 50, 40],
            "unit_purchase_price": [70.0, 35.0, 4.0],
            "total_cost": [7000.0, 1750.0, 160.0],
        }
    )
    batches = pd.DataFrame(
        {
            "batch_id": ["BT1", "BT2", "BT3", "BT4"],
            "medicine_id": ["M1", "M1", "M1", "M1"],
            "supplier_id": ["S1", "S1", "S1", "S1"],
            "manufacture_date": pd.to_datetime(["2025-01-01", "2025-04-01", "2025-07-01", "2025-10-01"]),
            "purchase_price": [60.0, 65.0, 70.0, 75.0],
        }
    )
    write_offs = pd.DataFrame(
        {"supplier_id": ["S2"], "expired_qty": [5], "expired_value_inr": [20.0]}
    )
    return cats, meds, sups, sales, inv, purchases, batches, write_offs


def test_abc_analysis_and_pareto_thresholds() -> None:
    cats, meds, _, sales, *_ = _sample_data()
    abc = compute_abc_analysis(sales, meds, cats, basis="revenue", a_cutoff_pct=80.0, b_cutoff_pct=95.0)
    assert abc.iloc[0]["medicine_id"] == "M1"
    assert abc.iloc[0]["abc_class"] == "A"
    assert abc["cum_share_pct"].iloc[-1] == pytest.approx(100.0, abs=0.1)


def test_xyz_analysis_classifies_variability_correctly() -> None:
    _, meds, _, sales, *_ = _sample_data()
    xyz = compute_xyz_analysis(sales, meds, x_cv_cutoff=0.8, y_cv_cutoff=1.5).set_index("medicine_id")
    assert xyz.loc["M1", "cv"] < xyz.loc["M3", "cv"]
    assert xyz.loc["M3", "xyz_class"] == "Z"


def test_abc_fsn_xyz_matrix_combines_all_dimensions() -> None:
    cats, meds, _, sales, inv, *_ = _sample_data()
    mat = compute_abc_fsn_xyz_matrix(
        sales, meds, cats, inv, pd.Timestamp("2025-12-31"), ClassificationThresholds()
    )
    assert len(mat) == 3
    assert {"abc_class", "fsn_class", "xyz_class", "abc_xyz"}.issubset(mat.columns)


def test_product_performance_and_growth() -> None:
    cats, meds, _, sales, inv, *_ = _sample_data()
    perf = compute_product_performance(sales, meds, cats, inv)
    assert perf["rev_contribution_pct"].sum() == pytest.approx(100.0, abs=0.1)
    assert "demand_growth_pct" in perf.columns


def test_supplier_analytics_hhi_and_scoring() -> None:
    _, meds, sups, sales, _, purchases, batches, write_offs = _sample_data()
    df, meta = compute_supplier_analytics(
        sups, purchases, sales, write_offs, batches, SupplierScoreWeights()
    )
    assert meta["total_suppliers"] == 2
    assert meta["hhi"] > 0
    assert meta["has_delivery_dates"] is False
    assert df["composite_score"].between(0, 100).all()

    inf = compute_price_inflation_alerts(batches, meds, min_batches=4)
    assert inf.iloc[0]["medicine_id"] == "M1"
    assert inf.iloc[0]["price_change_pct"] == pytest.approx(25.0)


def test_seasonality_and_statistical_diagnostics() -> None:
    _, _, _, sales, *_ = _sample_data()
    pivot, summary = compute_seasonality_index(sales)
    assert len(pivot) == 2
    assert len(summary) == 2

    diag = compute_statistical_diagnostics(sales)
    assert diag["sufficient_data"] is True
    assert diag["descriptive"]["days"] == 12
    assert diag["ols"] is not None
