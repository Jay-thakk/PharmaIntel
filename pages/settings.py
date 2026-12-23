"""Page 15: Application Settings & Threshold Configuration."""

from __future__ import annotations

from typing import Any

import streamlit as st

from src.analytics.core_metrics import ThresholdConfig
from src.utils.data_loader import FilterState
from src.visualization.theme import render_page_header


def render(bundle: dict[str, Any], _filters: FilterState, _dark_mode: bool, _thresholds: ThresholdConfig) -> None:
    render_page_header(
        "Settings & Configuration",
        "Customize visual theme, inventory classification thresholds, and optimization defaults",
    )

    st.subheader("Appearance")
    dark_choice = st.toggle(
        "Enable Dark Theme",
        value=st.session_state.get("dark_mode", False),
        key="settings_dark_toggle",
    )
    if dark_choice != st.session_state.get("dark_mode", False):
        st.session_state["dark_mode"] = dark_choice
        st.rerun()

    st.subheader("Inventory Classification Thresholds")
    col1, col2 = st.columns(2)
    with col1:
        low_days = st.slider("Low-Stock Threshold (Days of Cover)", 3, 30, int(st.session_state.get("low_stock_days", 10)))
        over_days = st.slider("Overstock Threshold (Days of Cover)", 30, 180, int(st.session_state.get("overstock_days", 60)))
        dead_days = st.slider("Dead-Stock Threshold (No Sales Days)", 30, 365, int(st.session_state.get("dead_stock_no_sale_days", 90)))
    with col2:
        fast_u = st.number_input("Fast-Mover Threshold (avg units/day)", 0.2, 50.0, float(st.session_state.get("fast_mover_daily_units", 1.5)), step=0.1)
        slow_u = st.number_input("Slow-Mover Threshold (avg units/day)", 0.01, 5.0, float(st.session_state.get("slow_mover_daily_units", 0.2)), step=0.05)

    if st.button("Apply Thresholds", type="primary"):
        st.session_state["low_stock_days"] = low_days
        st.session_state["overstock_days"] = over_days
        st.session_state["dead_stock_no_sale_days"] = dead_days
        st.session_state["fast_mover_daily_units"] = fast_u
        st.session_state["slow_mover_daily_units"] = slow_u
        st.success("Thresholds updated! Navigate to Overview or Inventory Analytics to view recalculated statuses.")

    st.subheader("Environment & System Information")
    dq = bundle["dq_report"]
    st.json(
        {
            "currency": "INR",
            "dataset_date_range": [str(bundle["min_date"].date()), str(bundle["max_date"].date())],
            "etl_run_id": dq["run_id"],
            "is_synthetic_data": dq.get("is_synthetic_data", True),
            "has_transaction_timestamps": bundle["has_timestamps"],
            "has_order_delivery_dates": bundle["has_order_delivery"],
        }
    )
