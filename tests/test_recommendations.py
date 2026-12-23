"""Automated tests for Phase 8 Rule-Based Recommendations Engine."""

from __future__ import annotations

import pandas as pd
import pytest

from src.recommendations.engine import SEVERITY_ORDER, generate_recommendations


def test_recommendations_empty_data_returns_empty_list() -> None:
    empty = pd.DataFrame()
    assert (
        generate_recommendations(
            empty, empty, empty, empty, empty, empty, empty, empty, pd.Timestamp("2026-12-31")
        )
        == []
    )


def test_recommendations_trigger_critical_expiry_oos_and_inflation() -> None:
    cats = pd.DataFrame({"category_id": ["C1"], "category_name": ["Cat1"]})
    sups = pd.DataFrame({"supplier_id": ["S1"], "supplier_name": ["Sup1"], "city": ["Mumbai"]})
    meds = pd.DataFrame(
        {
            "medicine_id": ["M1", "M2"],
            "medicine_name": ["ExpMed", "OosMed"],
            "category_id": ["C1", "C1"],
            "dosage_form": ["Tab", "Tab"],
            "strength": ["500mg", "10mg"],
            "manufacturer": ["LabA", "LabA"],
            "base_price": [100.0, 50.0],
        }
    )
    batches = pd.DataFrame(
        {
            "batch_id": ["B1", "B2", "B3", "B4"],
            "medicine_id": ["M1"] * 4,
            "supplier_id": ["S1"] * 4,
            "manufacture_date": pd.to_datetime(["2025-01-01", "2025-04-01", "2025-07-01", "2025-10-01"]),
            "purchase_price": [50.0, 55.0, 60.0, 70.0],  # +40% price increase!
        }
    )
    purchases = pd.DataFrame(
        {
            "purchase_id": ["P1"],
            "supplier_id": ["S1"],
            "batch_id": ["B1"],
            "medicine_id": ["M1"],
            "quantity": [100],
            "unit_purchase_price": [50.0],
            "total_cost": [5000.0],
        }
    )
    sales = pd.DataFrame(
        {
            "transaction_id": ["T1", "T2"],
            "transaction_date": pd.to_datetime(["2026-11-01", "2026-12-20"]),
            "branch_id": ["BR1", "BR1"],
            "medicine_id": ["M1", "M2"],
            "supplier_id": ["S1", "S1"],
            "quantity": [2, 10],
            "gross_amount": [200.0, 500.0],
            "discount": [20.0, 0.0],
            "total_amount": [180.0, 500.0],
            "cogs": [100.0, 350.0],
            "gross_profit": [80.0, 150.0],
            "purchase_price": [50.0, 35.0],
        }
    )
    inv = pd.DataFrame(
        {
            "batch_id": ["B1", "B2"],
            "medicine_id": ["M1", "M1"],
            "medicine_name": ["ExpMed", "ExpMed"],
            "closing_stock": [100, 500],
            "closing_stock_value_inr": [5000.0, 30000.0],
            "unit_purchase_price": [50.0, 60.0],
            "expiry_date": pd.to_datetime(["2026-12-20", "2027-01-15"]),  # 1 expired + 1 expiring in 15d (₹30,000 -> Critical!)
        }
    )
    wo = pd.DataFrame({"expired_qty": [10], "expired_value_inr": [500.0], "supplier_id": ["S1"]})

    recs = generate_recommendations(
        meds, cats, sups, batches, purchases, sales, inv, wo, pd.Timestamp("2026-12-31")
    )
    ids = {r.rule_id for r in recs}
    assert "EXP-01" in ids
    assert "EXP-02" in ids
    assert "INV-01" in ids
    assert "PRC-01" in ids
    # Verify sorted strictly by severity priority
    ranks = [SEVERITY_ORDER[r.severity] for r in recs]
    assert ranks == sorted(ranks)
    exp2 = next(r for r in recs if r.rule_id == "EXP-02")
    assert exp2.severity == "Critical"
    assert exp2.financial_impact_inr == pytest.approx(30000.0)
