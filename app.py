"""PharmaIntel — Pharmacy Business Intelligence & Inventory Optimization System.

Main Streamlit application entrypoint with:
- Collapsible 15-page enterprise sidebar navigation
- Synchronized global filters (date presets, branch, category, supplier, medicine, status, expiry risk)
- Light / Dark theme toggle
- Synthetic data provenance indicator
"""

from __future__ import annotations

from datetime import timedelta

import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="PharmaIntel — Pharmacy BI & Inventory Optimization",
    page_icon="💊",
    layout="wide",
    initial_sidebar_state="expanded",
)

from pages import (
    data_management,
    data_quality,
    demand,
    expiry,
    forecasting,
    inventory,
    optimization,
    overview,
    products,
    profitability,
    recommendations,
    reports,
    sales,
    settings as settings_page,
    suppliers,
)
from src.analytics.core_metrics import EXPIRY_BUCKET_ORDER, ThresholdConfig
from src.utils.data_loader import FilterState, load_processed_bundle
from src.visualization.theme import apply_custom_css

# Initialize session defaults
if "dark_mode" not in st.session_state:
    st.session_state["dark_mode"] = False

dark_mode: bool = bool(st.session_state["dark_mode"])
apply_custom_css(dark_mode)

# Load validated dataset once (cached)
bundle = load_processed_bundle()
min_d: pd.Timestamp = bundle["min_date"]
max_d: pd.Timestamp = bundle["max_date"]

# Navigation registry (all 15 requested modules)
PAGES = {
    "1. Overview Dashboard": overview.render,
    "2. Sales Analytics": sales.render,
    "3. Inventory Analytics": inventory.render,
    "4. Expiry & Loss Analytics": expiry.render,
    "5. Product Performance": products.render,
    "6. Profitability Analytics": profitability.render,
    "7. Supplier Analytics": suppliers.render,
    "8. Demand & Seasonal Analytics": demand.render,
    "9. Demand Forecasting": forecasting.render,
    "10. Inventory Optimization": optimization.render,
    "11. Business Recommendations": recommendations.render,
    "12. Reports & Exports": reports.render,
    "13. Data Management": data_management.render,
    "14. Data Quality": data_quality.render,
    "15. Settings": settings_page.render,
}

with st.sidebar:
    st.markdown("### 💊 **PharmaIntel**")
    st.caption("Pharmacy Business Intelligence & Inventory Optimization")
    if bundle["dq_report"].get("is_synthetic_data", True):
        st.markdown('<span class="pi-badge-synth">SYNTHETIC DATA • medstock v1.0</span>', unsafe_allow_html=True)

    st.divider()
    selected_page = st.radio("Navigation", list(PAGES.keys()), label_visibility="collapsed")
    st.divider()

    # Global Filters
    with st.expander("Global Filters", expanded=False):
        preset = st.selectbox(
            "Date Preset",
            [
                "Full Dataset",
                "Last 7 days",
                "Last 30 days",
                "Last 90 days",
                "Current month",
                "Previous month",
                "Current year",
                "Custom range",
            ],
            index=0,
        )
        if preset == "Full Dataset":
            s_def, e_def = min_d.date(), max_d.date()
        elif preset == "Last 7 days":
            s_def, e_def = (max_d - timedelta(days=6)).date(), max_d.date()
        elif preset == "Last 30 days":
            s_def, e_def = (max_d - timedelta(days=29)).date(), max_d.date()
        elif preset == "Last 90 days":
            s_def, e_def = (max_d - timedelta(days=89)).date(), max_d.date()
        elif preset == "Current month":
            s_def, e_def = max_d.replace(day=1).date(), max_d.date()
        elif preset == "Previous month":
            prev_end = max_d.replace(day=1) - timedelta(days=1)
            s_def, e_def = prev_end.replace(day=1).date(), prev_end.date()
        elif preset == "Current year":
            s_def, e_def = max_d.replace(month=1, day=1).date(), max_d.date()
        else:
            s_def, e_def = min_d.date(), max_d.date()

        if preset == "Custom range":
            picked = st.date_input("Date Range", value=(s_def, e_def), min_value=min_d.date(), max_value=max_d.date())
            if isinstance(picked, tuple) and len(picked) == 2:
                start_date, end_date = pd.Timestamp(picked[0]), pd.Timestamp(picked[1])
            else:
                start_date, end_date = pd.Timestamp(s_def), pd.Timestamp(e_def)
        else:
            start_date, end_date = pd.Timestamp(s_def), pd.Timestamp(e_def)

        analysis_date = pd.Timestamp(
            st.date_input("Analysis Reference Date", value=max_d.date(), min_value=min_d.date(), max_value=max_d.date())
        )

        branches_sel = st.multiselect("Branch", sorted(bundle["branches"]["branch_name"].unique().tolist()))
        cats_sel = st.multiselect("Category", sorted(bundle["categories"]["category_name"].unique().tolist()))

        sup_map = dict(zip(bundle["suppliers"]["supplier_name"], bundle["suppliers"]["supplier_id"]))
        sup_names_sel = st.multiselect("Supplier", sorted(sup_map.keys()))
        sups_sel = [sup_map[n] for n in sup_names_sel]

        meds_sel = st.multiselect("Medicine", sorted(bundle["medicines"]["medicine_name"].unique().tolist()))
        inv_status_sel = st.multiselect("Inventory Status", ["Healthy", "Low Stock", "Out of Stock", "Overstocked", "Dead Stock"])
        exp_risk_sel = st.multiselect("Expiry Risk", list(EXPIRY_BUCKET_ORDER))

    # Quick Theme Toggle
    quick_dark = st.toggle("Dark Mode", value=dark_mode, key="sidebar_dark_toggle")
    if quick_dark != dark_mode:
        st.session_state["dark_mode"] = quick_dark
        st.rerun()

filters = FilterState(
    start_date=start_date,
    end_date=end_date,
    branches=branches_sel,
    categories=cats_sel,
    suppliers=sups_sel,
    medicines=meds_sel,
    inventory_statuses=inv_status_sel,
    expiry_risks=exp_risk_sel,
    analysis_date=analysis_date,
)

thresholds = ThresholdConfig(
    low_stock_days=int(st.session_state.get("low_stock_days", 10)),
    overstock_days=int(st.session_state.get("overstock_days", 60)),
    dead_stock_no_sale_days=int(st.session_state.get("dead_stock_no_sale_days", 90)),
    fast_mover_daily_units=float(st.session_state.get("fast_mover_daily_units", 1.5)),
    slow_mover_daily_units=float(st.session_state.get("slow_mover_daily_units", 0.2)),
)

# Route to selected page
PAGES[selected_page](bundle, filters, dark_mode, thresholds)
