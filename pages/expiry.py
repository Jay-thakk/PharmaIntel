"""Page 4: Expiry & Loss Analytics (Batch-Level & FEFO Prioritized)."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.express as px
import streamlit as st

from src.analytics.core_metrics import EXPIRY_BUCKET_ORDER, ThresholdConfig, build_expiry_table
from src.utils.data_loader import FilterState
from src.utils.formatters import format_inr, format_int
from src.visualization.theme import (
    COLORS,
    EXPIRY_BUCKET_COLORS,
    render_kpi_card,
    render_page_header,
    style_plotly_fig,
)


def render(bundle: dict[str, Any], filters: FilterState, dark_mode: bool, _thresholds: ThresholdConfig) -> None:
    render_page_header(
        "Expiry & Loss Analytics",
        f"Batch-level expiry aging, FEFO stock-rotation priority & recorded write-offs • Analysis Date: {filters.analysis_date.date()}",
    )

    st.warning(
        "**Safety & Compliance Rule:** Expired medicines must **never** be sold or dispensed. "
        "Review near-expiry lots for **FEFO (First Expiry, First Out)** rotation, eligible supplier returns, and reduced future order quantities."
    )

    inv_df = bundle["batch_inventory"].copy()
    if filters.branches:
        inv_df = inv_df[inv_df["branch_name"].isin(filters.branches)]
    if filters.categories:
        inv_df = inv_df[inv_df["category_name"].isin(filters.categories)]
    if filters.suppliers:
        inv_df = inv_df[inv_df["supplier_id"].isin(filters.suppliers)]
    if filters.medicines:
        inv_df = inv_df[inv_df["medicine_name"].isin(filters.medicines)]

    live_exp = build_expiry_table(inv_df.loc[inv_df["closing_stock"] > 0], filters.analysis_date)
    if filters.expiry_risks:
        live_exp = live_exp[live_exp["expiry_risk"].isin(filters.expiry_risks)]

    wo_df = bundle["expired_write_offs"].copy()
    wo_df["write_off_date"] = pd.to_datetime(wo_df["write_off_date"])
    wo_df = wo_df[(wo_df["write_off_date"] >= filters.start_date) & (wo_df["write_off_date"] <= filters.end_date)]
    if filters.branches:
        wo_df = wo_df[wo_df["branch_name"].isin(filters.branches)]
    if filters.categories:
        wo_df = wo_df[wo_df["category_name"].isin(filters.categories)]
    if filters.suppliers:
        wo_df = wo_df[wo_df["supplier_id"].isin(filters.suppliers)]
    if filters.medicines:
        wo_df = wo_df[wo_df["medicine_name"].isin(filters.medicines)]

    val_exp = float(live_exp.loc[live_exp["days_remaining"] <= 0, "value_at_risk_inr"].sum())
    val_30 = float(live_exp.loc[live_exp["days_remaining"].between(1, 30), "value_at_risk_inr"].sum())
    val_60 = float(live_exp.loc[live_exp["days_remaining"].between(31, 60), "value_at_risk_inr"].sum())
    val_90 = float(live_exp.loc[live_exp["days_remaining"].between(61, 90), "value_at_risk_inr"].sum())
    actual_loss = float(wo_df["expired_value_inr"].sum())

    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        render_kpi_card("Already Expired (On-Hand)", format_inr(val_exp, compact=True), tone="danger")
    with c2:
        render_kpi_card("Expiring 1–30 Days", format_inr(val_30, compact=True), tone="danger")
    with c3:
        render_kpi_card("Expiring 31–60 Days", format_inr(val_60, compact=True), tone="warning")
    with c4:
        render_kpi_card("Expiring 61–90 Days", format_inr(val_90, compact=True), tone="warning")
    with c5:
        render_kpi_card(
            "Actual Recorded Write-Offs",
            format_inr(actual_loss, compact=True),
            help_text=f"{format_int(wo_df['expired_qty'].sum())} units written off",
            tone="neutral",
        )

    st.caption(
        "**Distinction:** *Potential Expiry Exposure* (first 4 cards) is live unsold stock approaching expiry. "
        "*Actual Recorded Write-Offs* (last card) are historical batches that reached their expiry date and were removed from sellable stock."
    )

    col1, col2 = st.columns(2)
    with col1:
        bucket_sum = live_exp.groupby("expiry_risk", observed=False, as_index=False).agg(
            batches=("batch_id", "count"),
            units=("closing_stock", "sum"),
            value_inr=("value_at_risk_inr", "sum"),
        )
        bucket_sum["expiry_risk"] = pd.Categorical(bucket_sum["expiry_risk"], categories=list(EXPIRY_BUCKET_ORDER), ordered=True)
        bucket_sum = bucket_sum.sort_values("expiry_risk")
        fig_b = px.bar(
            bucket_sum,
            x="expiry_risk",
            y="value_inr",
            color="expiry_risk",
            color_discrete_map=EXPIRY_BUCKET_COLORS,
            title="Live Batch Value by Expiry Bucket (INR at Cost)",
        )
        fig_b.update_layout(showlegend=False, xaxis_title="", yaxis_title="Value at Risk (₹)")
        st.plotly_chart(style_plotly_fig(fig_b, dark_mode, 330), width="stretch")

    with col2:
        if len(wo_df) > 0:
            wo_cat = wo_df.groupby("category_name", as_index=False)["expired_value_inr"].sum().sort_values("expired_value_inr", ascending=True)
            fig_wo = px.bar(
                wo_cat,
                x="expired_value_inr",
                y="category_name",
                orientation="h",
                title="Recorded Expiry Losses by Category (INR)",
                color_discrete_sequence=[COLORS["danger"]],
            )
            fig_wo.update_layout(xaxis_title="Loss at Cost (₹)", yaxis_title="")
            st.plotly_chart(style_plotly_fig(fig_wo, dark_mode, 330), width="stretch")
        else:
            st.info("No recorded expiry write-offs fall within the selected date/filter window.")

    # FEFO Rotation Priority Table
    st.subheader("FEFO (First Expiry, First Out) Batch Rotation Table")
    search = st.text_input("Search medicine, batch, or supplier", "", key="exp_search")
    tbl = live_exp.sort_values(["days_remaining", "value_at_risk_inr"], ascending=[True, False]).copy()
    if search:
        mask = (
            tbl["medicine_name"].str.contains(search, case=False, na=False)
            | tbl["batch_id"].str.contains(search, case=False, na=False)
            | tbl["supplier_name"].str.contains(search, case=False, na=False)
        )
        tbl = tbl[mask]
    display_cols = [
        "medicine_name", "batch_id", "supplier_name", "branch_name", "expiry_date",
        "days_remaining", "closing_stock", "unit_purchase_price", "value_at_risk_inr", "expiry_risk",
    ]
    st.dataframe(tbl[display_cols].head(250), width="stretch", hide_index=True)
