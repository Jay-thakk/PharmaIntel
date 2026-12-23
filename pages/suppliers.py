"""Page 7: Supplier Analytics & Configurable Scorecard."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src.analytics.advanced_metrics import (
    SupplierScoreWeights,
    compute_price_inflation_alerts,
    compute_supplier_analytics,
)
from src.analytics.core_metrics import ThresholdConfig
from src.utils.data_loader import FilterState, apply_purchase_filters, apply_sales_filters
from src.utils.formatters import format_inr, format_int, format_pct
from src.visualization.theme import COLORS, render_kpi_card, render_page_header, style_plotly_fig


def render(bundle: dict[str, Any], filters: FilterState, dark_mode: bool, _thresholds: ThresholdConfig) -> None:
    render_page_header(
        "Supplier Analytics",
        "Purchase expenditure, batch-attributed profitability, price variation, concentration risk (HHI) & configurable scoring",
    )

    pur_f = apply_purchase_filters(bundle["purchases"], filters)
    sal_f = apply_sales_filters(bundle["sales"], filters)
    wo_f = bundle["expired_write_offs"].copy()
    wo_f["write_off_date"] = pd.to_datetime(wo_f["write_off_date"])
    wo_f = wo_f[(wo_f["write_off_date"] >= filters.start_date) & (wo_f["write_off_date"] <= filters.end_date)]
    if filters.branches:
        wo_f = wo_f[wo_f["branch_name"].isin(filters.branches)]
    if filters.categories:
        wo_f = wo_f[wo_f["category_name"].isin(filters.categories)]
    if filters.suppliers:
        wo_f = wo_f[wo_f["supplier_id"].isin(filters.suppliers)]

    batches_f = bundle["batches"].copy()
    if filters.suppliers:
        batches_f = batches_f[batches_f["supplier_id"].isin(filters.suppliers)]

    if len(pur_f) == 0:
        st.info("No purchase receipts match the active filters.")
        return

    with st.expander("Configure Supplier Score Weights (auto-normalized to 100%)", expanded=False):
        wc1, wc2, wc3, wc4 = st.columns(4)
        w_prof = wc1.slider("Profitability Margin", 0, 100, 35)
        w_price = wc2.slider("Price Stability (Low CV)", 0, 100, 25)
        w_exp = wc3.slider("Expiry Quality (Low Loss %)", 0, 100, 25)
        w_cov = wc4.slider("Catalog Coverage", 0, 100, 15)
        st.caption("Lead time & on-time delivery are excluded automatically when `order_date` / `delivery_date` are unavailable.")

    weights = SupplierScoreWeights(
        profitability=float(w_prof),
        price_stability=float(w_price),
        expiry_quality=float(w_exp),
        catalog_coverage=float(w_cov),
    )
    sup_df, meta = compute_supplier_analytics(
        bundle["suppliers"], pur_f, sal_f, wo_f, batches_f, weights=weights
    )

    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        render_kpi_card("Active Suppliers", format_int(meta["total_suppliers"]), tone="neutral")
    with c2:
        render_kpi_card("Total Purchase Spend", format_inr(meta["total_spend_inr"], compact=True), tone="accent")
    with c3:
        render_kpi_card("Top-5 Spend Share", format_pct(meta["top5_share_pct"]), help_text="Share of total procurement", tone="warning")
    with c4:
        render_kpi_card("Concentration (HHI)", f"{meta['hhi']:,.0f}", help_text=meta["concentration_level"], tone="success" if meta["hhi"] < 1500 else "warning")
    with c5:
        render_kpi_card(
            "Delivery Lead Time",
            "N/A" if not meta["has_delivery_dates"] else "Active",
            help_text="No order_date/delivery_date in source",
            tone="neutral",
        )

    if not meta["has_delivery_dates"]:
        st.caption(
            "ℹ️ **On-Time Delivery & Lead Time Notice:** Raw `medstock` purchases record receipt date (`purchase_date`) only. "
            "Upload purchase records containing both `order_date` and `delivery_date` to enable lead-time scoring. "
            "Supplier returns are also absent from initial raw data."
        )

    col1, col2 = st.columns(2)
    with col1:
        top_sup = sup_df.head(15)
        fig_s = go.Figure()
        fig_s.add_trace(go.Bar(x=top_sup["supplier_name"], y=top_sup["total_spend_inr"], name="Spend (₹)", marker_color=COLORS["primary"]))
        fig_s.add_trace(go.Scatter(x=top_sup["supplier_name"], y=top_sup["cum_spend_pct"], name="Cumulative %", yaxis="y2", line=dict(color=COLORS["accent"], width=2.2)))
        fig_s.update_layout(
            title="Top 15 Suppliers by Purchase Spend (with Cumulative %)",
            yaxis_title="Spend (₹)",
            yaxis2=dict(title="Cumulative %", overlaying="y", side="right", range=[0, 105], showgrid=False),
            xaxis_tickangle=-30,
        )
        st.plotly_chart(style_plotly_fig(fig_s, dark_mode, 360), width="stretch")

    with col2:
        fig_sc = px.scatter(
            sup_df[sup_df["total_spend_inr"] > 0],
            x="expiry_loss_rate_pct",
            y="gross_margin_pct",
            size="total_spend_inr",
            color="composite_score",
            color_continuous_scale="Teal",
            hover_name="supplier_name",
            title="Supplier Quality Map: Margin % vs Expiry Loss Rate %",
            labels={"expiry_loss_rate_pct": "Expiry Loss Rate (% of Spend)", "gross_margin_pct": "Attributed Gross Margin (%)"},
        )
        st.plotly_chart(style_plotly_fig(fig_sc, dark_mode, 360), width="stretch")

    st.subheader("Ranked Supplier Scorecard")
    score_cols = [
        "rank_by_score", "supplier_name", "city", "composite_score", "total_spend_inr",
        "spend_share_pct", "unique_medicines", "gross_profit_inr", "gross_margin_pct",
        "avg_price_cv_pct", "expired_value_inr", "expiry_loss_rate_pct",
    ]
    st.dataframe(
        sup_df.sort_values("rank_by_score")[score_cols],
        width="stretch",
        hide_index=True,
    )

    st.subheader("Purchase Price Change Alerts (Early vs. Recent Batches)")
    inf_df = compute_price_inflation_alerts(batches_f, bundle["medicines"], min_batches=4)
    if len(inf_df) > 0:
        col_i1, col_i2 = st.columns(2)
        with col_i1:
            fig_inf = px.bar(
                inf_df.head(12).sort_values("price_change_pct"),
                x="price_change_pct",
                y="medicine_name",
                orientation="h",
                title="Largest Unit Purchase Price Increases (%)",
                color_discrete_sequence=[COLORS["danger"]],
            )
            fig_inf.update_layout(xaxis_title="Price Change (%)", yaxis_title="")
            st.plotly_chart(style_plotly_fig(fig_inf, dark_mode, 340), width="stretch")
        with col_i2:
            st.dataframe(
                inf_df.head(15)[["medicine_name", "batch_count", "early_avg_price", "recent_avg_price", "price_change_pct"]],
                width="stretch",
                hide_index=True,
            )
