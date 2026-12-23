"""Automated tests for Phase 7 Forecasting & Inventory Optimization engines."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.forecasting.forecaster import (
    compute_forecast_metrics,
    run_demand_forecast,
)
from src.optimization.inventory_opt import (
    OptimizationParams,
    compute_eoq,
    compute_inventory_optimization_plan,
    service_level_to_z,
    simulate_single_sku,
)


def test_forecast_metrics_handles_zeros_in_mape() -> None:
    actual = np.array([10.0, 0.0, 20.0])
    pred = np.array([12.0, 2.0, 18.0])
    m = compute_forecast_metrics(actual, pred)
    assert m["mae"] == pytest.approx(2.0)
    assert m["wape"] == pytest.approx(20.0)
    assert m["mape"] is None  # mathematically undefined when actual contains 0

    m_pos = compute_forecast_metrics(np.array([10.0, 20.0]), np.array([12.0, 18.0]))
    assert m_pos["mape"] == pytest.approx(15.0)


def test_insufficient_history_returns_warning_not_fake_forecast() -> None:
    dates = pd.date_range("2026-01-01", periods=15, freq="D")
    s = pd.Series(np.full(15, 5.0), index=dates)
    res = run_demand_forecast(s, horizon_days=7)
    assert res.sufficient_data is False
    assert res.warning_message is not None
    assert len(res.forecast_df) == 0


def test_multi_model_forecast_chronological_and_non_negative() -> None:
    rng = np.random.default_rng(42)
    dates = pd.date_range("2025-01-01", periods=140, freq="D")
    seasonal = 20 + 5 * np.sin(2 * np.pi * np.arange(140) / 7.0) + rng.normal(0, 1.5, 140)
    s = pd.Series(np.maximum(seasonal, 1.0), index=dates)

    res = run_demand_forecast(s, horizon_days=30, include_sarima=True, current_stock=100)
    assert res.sufficient_data is True
    assert len(res.forecast_df) == 30
    assert len(res.model_metrics_df) >= 5
    assert (res.forecast_df["predicted_qty"] >= 0).all()
    assert (res.forecast_df["lower_bound_qty"] <= res.forecast_df["predicted_qty"]).all()
    assert (res.forecast_df["upper_bound_qty"] >= res.forecast_df["predicted_qty"]).all()
    assert res.forecast_df["forecast_date"].min() > s.index.max()
    assert res.recommended_purchase_qty is not None


def test_eoq_rop_and_simulator_textbook_math() -> None:
    # Classic EOQ example: D=1000, S=50, H=4 -> sqrt(2*1000*50/4) = sqrt(25000) = 158.11
    assert compute_eoq(1000.0, 50.0, 4.0) == pytest.approx(158.1139, abs=0.01)
    assert compute_eoq(0.0, 50.0, 4.0) == 0.0
    assert service_level_to_z(95.0) == pytest.approx(1.6449, abs=0.001)

    sim = simulate_single_sku(
        avg_daily_demand=10.0,
        demand_std_daily=2.0,
        lead_time_days=4.0,
        service_level_pct=95.0,
        ordering_cost_inr=200.0,
        holding_cost_per_unit_yr=10.0,
    )
    # SS = 1.6449 * 2 * sqrt(4) = 6.58 -> ROP = 40 + 6.58 = 46.6
    assert sim["calculated_safety_stock"] == pytest.approx(6.6, abs=0.2)
    assert sim["reorder_point"] == pytest.approx(46.6, abs=0.2)
    assert len(sim["cost_curve_df"]) == 40


def test_inventory_optimization_plan_flags_stockout_and_overstock() -> None:
    cats = pd.DataFrame({"category_id": ["C1"], "category_name": ["Cat1"]})
    meds = pd.DataFrame(
        {
            "medicine_id": ["M1", "M2"],
            "medicine_name": ["LowMed", "OverMed"],
            "category_id": ["C1", "C1"],
            "base_price": [100.0, 100.0],
        }
    )
    dates = pd.date_range("2026-11-01", periods=30, freq="D")
    sales = pd.concat(
        [
            pd.DataFrame({"medicine_id": "M1", "transaction_date": dates, "quantity": 5, "purchase_price": 70.0, "total_amount": 500.0}),
            pd.DataFrame({"medicine_id": "M2", "transaction_date": dates, "quantity": 1, "purchase_price": 70.0, "total_amount": 100.0}),
        ],
        ignore_index=True,
    )
    inv = pd.DataFrame(
        {
            "medicine_id": ["M1", "M2"],
            "closing_stock": [5, 500],
            "closing_stock_value_inr": [350.0, 35000.0],
            "expiry_date": [pd.Timestamp("2027-12-31"), pd.Timestamp("2027-02-01")],
        }
    )
    plan = compute_inventory_optimization_plan(
        meds, cats, sales, inv, pd.Timestamp("2026-12-01"), OptimizationParams(lead_time_days=5.0, overstock_cover_days=60)
    ).set_index("medicine_id")
    assert bool(plan.loc["M1", "stockout_risk"]) is True
    assert plan.loc["M1", "suggested_order_qty"] > 0
    assert bool(plan.loc["M2", "overstock_risk"]) is True
    assert bool(plan.loc["M2", "expiry_overlap_risk"]) is True
