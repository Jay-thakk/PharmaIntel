"""Automated tests for Phase 5 core dashboard metrics and formatting helpers."""

from __future__ import annotations

import pandas as pd
import pytest

from src.analytics.core_metrics import (
    ThresholdConfig,
    build_expiry_table,
    classify_expiry_bucket,
    compute_product_inventory_health,
    compute_sales_kpis,
)
from src.utils.formatters import format_delta, format_inr, format_pct


def test_format_inr_compact_and_standard() -> None:
    assert format_inr(159_205_192.71, compact=True) == "₹15.92 Cr"
    assert format_inr(3_642_946.20, compact=True) == "₹36.43 L"
    assert format_inr(25_400, compact=True) == "₹25.4 K"
    assert format_inr(-500.5, compact=False) == "-₹500.50"
    assert format_pct(23.71, signed=True) == "+23.71%"
    txt, pos = format_delta(120, 100)
    assert txt == "+20.0% vs prev period" and pos is True
    assert format_delta(100, 0) == (None, True)


def test_compute_sales_kpis_empty_and_valid() -> None:
    empty = compute_sales_kpis(pd.DataFrame())
    assert empty["net_revenue"] == 0.0
    assert empty["transactions"] == 0

    df = pd.DataFrame(
        {
            "transaction_id": ["T1", "T1", "T2"],
            "quantity": [2, 1, 1],
            "gross_amount": [200.0, 100.0, 50.0],
            "discount": [20.0, 0.0, 0.0],
            "total_amount": [180.0, 100.0, 50.0],
            "cogs": [120.0, 70.0, 30.0],
            "gross_profit": [60.0, 30.0, 20.0],
        }
    )
    k = compute_sales_kpis(df)
    assert k["gross_revenue"] == pytest.approx(350.0)
    assert k["discounts"] == pytest.approx(20.0)
    assert k["net_revenue"] == pytest.approx(330.0)
    assert k["cogs"] == pytest.approx(220.0)
    assert k["gross_profit"] == pytest.approx(110.0)
    assert k["gross_margin_pct"] == pytest.approx(33.33)
    assert k["transactions"] == 2
    assert k["atv"] == pytest.approx(165.0)


def test_classify_expiry_bucket_boundaries() -> None:
    days = pd.Series([-5, 0, 1, 30, 31, 60, 61, 90, 91, 180, 181])
    out = classify_expiry_bucket(days).astype(str).tolist()
    assert out == [
        "Already Expired",
        "Already Expired",
        "0–30 days",
        "0–30 days",
        "31–60 days",
        "31–60 days",
        "61–90 days",
        "61–90 days",
        "91–180 days",
        "91–180 days",
        "Safe (>180 days)",
    ]


def test_build_expiry_table_and_inventory_health() -> None:
    meds = pd.DataFrame(
        {
            "medicine_id": ["M1", "M2", "M3"],
            "medicine_name": ["FastMed", "OosMed", "DeadMed"],
            "category_id": ["C1", "C1", "C1"],
            "dosage_form": ["Tab", "Tab", "Tab"],
            "base_price": [10.0, 10.0, 10.0],
        }
    )
    sales = pd.DataFrame(
        {
            "medicine_id": ["M1", "M3"],
            "transaction_date": [pd.Timestamp("2026-12-30"), pd.Timestamp("2026-08-01")],
            "quantity": [100, 10],
            "total_amount": [1000.0, 100.0],
            "cogs": [700.0, 70.0],
        }
    )
    inv = pd.DataFrame(
        {
            "branch_id": ["B1", "B1"],
            "batch_id": ["BT1", "BT2"],
            "medicine_id": ["M1", "M3"],
            "closing_stock": [20, 50],
            "closing_stock_value_inr": [140.0, 350.0],
            "unit_purchase_price": [7.0, 7.0],
            "expiry_date": [pd.Timestamp("2027-01-20"), pd.Timestamp("2027-12-31")],
        }
    )
    exp = build_expiry_table(inv, pd.Timestamp("2026-12-31"))
    assert exp.loc[exp["batch_id"] == "BT1", "days_remaining"].iloc[0] == 20
    assert str(exp.loc[exp["batch_id"] == "BT1", "expiry_risk"].iloc[0]) == "0–30 days"

    health = compute_product_inventory_health(
        meds, sales, inv, pd.Timestamp("2026-12-31"),
        thresholds=ThresholdConfig(low_stock_days=10, dead_stock_no_sale_days=90),
        period_days=10,
    ).set_index("medicine_id")
    assert health.loc["M1", "stock_status"] == "Low Stock"
    assert health.loc["M2", "stock_status"] == "Out of Stock"
    assert health.loc["M3", "stock_status"] == "Dead Stock"


def test_empty_expiry_and_empty_sales_inventory_health() -> None:
    empty_inv = pd.DataFrame(
        columns=["branch_id", "batch_id", "medicine_id", "closing_stock", "closing_stock_value_inr", "unit_purchase_price", "expiry_date"]
    )
    exp = build_expiry_table(empty_inv, pd.Timestamp("2026-12-31"))
    assert "value_at_risk_inr" in exp.columns
    assert "days_remaining" in exp.columns
    assert "expiry_risk" in exp.columns
    assert float(exp["value_at_risk_inr"].sum()) == 0.0

    meds = pd.DataFrame(
        {"medicine_id": ["M1"], "medicine_name": ["Med1"], "category_id": ["C1"], "dosage_form": ["Tab"], "base_price": [10.0]}
    )
    empty_sales = pd.DataFrame(columns=["medicine_id", "transaction_date", "quantity", "total_amount", "cogs"])
    health = compute_product_inventory_health(meds, empty_sales, empty_inv, pd.Timestamp("2026-12-31"))
    assert len(health) == 1
    assert health.loc[0, "stock_status"] == "Out of Stock"
    assert health.loc[0, "net_revenue_inr"] == 0.0

