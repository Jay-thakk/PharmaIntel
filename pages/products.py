"""Page 5: Product Performance Analytics (Pareto 80/20, Growth & Detail Drill-Down)."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src.analytics.advanced_metrics import compute_product_performance
from src.analytics.core_metrics import ThresholdConfig, build_expiry_table
from src.forecasting.forecaster import build_daily_series, run_demand_forecast
from src.utils.data_loader import FilterState, apply_sales_filters
from src.utils.formatters import format_inr, format_int, format_pct
from src.visualization.theme import COLORS, render_kpi_card, render_page_header, style_plotly_fig


def render(bundle: dict[str, Any], filters: FilterState, dark_mode: bool, _thresholds: ThresholdConfig) -> None:
    render_page_header(
        "Product Performance",
        "Pareto 80/20 concentration, top/bottom performers, demand growth trends & individual product drill-down",
    )

    sales_f = apply_sales_filters(bundle["sales"], filters)
    if len(sales_f) == 0:
        st.info("No sales match the current filters.")
        return

    inv_f = bundle["batch_inventory"].copy()
    if filters.branches:
        inv_f = inv_f[inv_f["branch_name"].isin(filters.branches)]
    if filters.categories:
        inv_f = inv_f[inv_f["category_name"].isin(filters.categories)]
    if filters.suppliers:
        inv_f = inv_f[inv_f["supplier_id"].isin(filters.suppliers)]
    if filters.medicines:
        inv_f = inv_f[inv_f["medicine_name"].isin(filters.medicines)]

    meds_f = bundle["medicines"].copy()
    if filters.categories:
        cids = bundle["categories"].loc[bundle["categories"]["category_name"].isin(filters.categories), "category_id"]
        meds_f = meds_f[meds_f["category_id"].isin(cids)]
    if filters.medicines:
        meds_f = meds_f[meds_f["medicine_name"].isin(filters.medicines)]

    perf = compute_product_performance(sales_f, meds_f, bundle["categories"], inv_f)
    if len(perf) == 0:
        st.info("Insufficient product data for the active filter selection.")
        return

    n_pareto = int(perf["in_pareto_80"].sum())
    pct_pareto = n_pareto / len(perf) * 100.0 if len(perf) > 0 else 0.0
    growing = int((perf["demand_growth_pct"] > 5.0).sum()) if perf["demand_growth_pct"].notna().any() else 0
    declining = int((perf["demand_growth_pct"] < -5.0).sum()) if perf["demand_growth_pct"].notna().any() else 0
    top_med = perf.iloc[0]

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        render_kpi_card("Active Products", format_int(len(perf)), help_text=f"{int((perf['units_sold'] > 0).sum())} sold in period", tone="neutral")
    with c2:
        render_kpi_card("Pareto 80% Drivers", f"{n_pareto} ({pct_pareto:.1f}%)", help_text="Products driving ~80% of revenue", tone="accent")
    with c3:
        render_kpi_card("Top Revenue Product", str(top_med["medicine_name"])[:22], help_text=format_inr(top_med["net_revenue_inr"], compact=True), tone="success")
    with c4:
        render_kpi_card("Growing / Declining (>5%)", f"{growing} / {declining}", help_text="H2 vs H1 unit volume change", tone="warning")

    tab_overview, tab_growth, tab_detail = st.tabs(["Pareto & Top/Bottom", "Demand Growth & Decline", "Product Detail View"])

    with tab_overview:
        # Pareto 80/20 Dual-Axis Chart
        fig_p = go.Figure()
        fig_p.add_trace(
            go.Bar(
                x=list(range(1, len(perf) + 1)),
                y=perf["net_revenue_inr"],
                name="Net Revenue (₹)",
                marker_color=[COLORS["accent"] if x else "#94A3B8" for x in perf["in_pareto_80"]],
            )
        )
        fig_p.add_trace(
            go.Scatter(
                x=list(range(1, len(perf) + 1)),
                y=perf["cum_rev_pct"],
                name="Cumulative %",
                yaxis="y2",
                line=dict(color=COLORS["primary"], width=2.2),
            )
        )
        fig_p.update_layout(
            title=f"Pareto Curve — Top {n_pareto} Medicines ({pct_pareto:.1f}%) Drive ~80% of Revenue",
            xaxis_title="Product Rank (Highest → Lowest Revenue)",
            yaxis_title="Net Revenue (₹)",
            yaxis2=dict(title="Cumulative Revenue (%)", overlaying="y", side="right", range=[0, 105], showgrid=False),
        )
        fig_p.add_hline(y=80, line_dash="dash", line_color=COLORS["danger"], yref="y2", annotation_text="80% line")
        st.plotly_chart(style_plotly_fig(fig_p, dark_mode, 360), width="stretch")

        col1, col2 = st.columns(2)
        with col1:
            st.subheader("Best-Selling Products (Top 10)")
            st.dataframe(
                perf.head(10)[["medicine_name", "category_name", "units_sold", "net_revenue_inr", "rev_contribution_pct", "gross_margin_pct"]],
                width="stretch",
                hide_index=True,
            )
            st.subheader("Most Profitable Products (Top 10)")
            st.dataframe(
                perf.sort_values("gross_profit_inr", ascending=False).head(10)[["medicine_name", "gross_profit_inr", "profit_contribution_pct", "gross_margin_pct"]],
                width="stretch",
                hide_index=True,
            )
        with col2:
            st.subheader("Worst-Selling Products (Bottom 10)")
            st.dataframe(
                perf.sort_values(["units_sold", "net_revenue_inr"]).head(10)[["medicine_name", "category_name", "units_sold", "net_revenue_inr", "available_stock"]],
                width="stretch",
                hide_index=True,
            )
            st.subheader("Least Profitable Products (Bottom 10)")
            st.dataframe(
                perf.sort_values("gross_profit_inr").head(10)[["medicine_name", "gross_profit_inr", "net_revenue_inr", "gross_margin_pct"]],
                width="stretch",
                hide_index=True,
            )

    with tab_growth:
        if perf["demand_growth_pct"].notna().any():
            valid_g = perf.dropna(subset=["demand_growth_pct"]).copy()
            col_g1, col_g2 = st.columns(2)
            with col_g1:
                inc = valid_g.sort_values("demand_growth_pct", ascending=False).head(15)
                fig_inc = px.bar(
                    inc.sort_values("demand_growth_pct"),
                    x="demand_growth_pct",
                    y="medicine_name",
                    orientation="h",
                    title="Top 15 Increasing-Demand Products (H2 vs H1 %)",
                    color_discrete_sequence=[COLORS["success"]],
                )
                fig_inc.update_layout(xaxis_title="Demand Growth (%)", yaxis_title="")
                st.plotly_chart(style_plotly_fig(fig_inc, dark_mode, 390), width="stretch")
            with col_g2:
                dec = valid_g.sort_values("demand_growth_pct", ascending=True).head(15)
                fig_dec = px.bar(
                    dec.sort_values("demand_growth_pct", ascending=False),
                    x="demand_growth_pct",
                    y="medicine_name",
                    orientation="h",
                    title="Top 15 Declining-Demand Products (H2 vs H1 %)",
                    color_discrete_sequence=[COLORS["danger"]],
                )
                fig_dec.update_layout(xaxis_title="Demand Change (%)", yaxis_title="")
                st.plotly_chart(style_plotly_fig(fig_dec, dark_mode, 390), width="stretch")

            st.caption("Growth compares unit sales in the **second half** vs. **first half** of the active date range (minimum 14-day span).")
            st.dataframe(
                perf[["medicine_id", "medicine_name", "category_name", "avg_monthly_units", "h1_units", "h2_units", "demand_growth_pct", "available_stock"]].head(200),
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("Widen the date range to at least 14 days to compare first-half vs. second-half demand growth.")

    with tab_detail:
        med_options = perf["medicine_name"].tolist()
        chosen = st.selectbox("Select Medicine to Inspect", options=med_options, index=0)
        row = perf.loc[perf["medicine_name"] == chosen].iloc[0]
        med_id = row["medicine_id"]

        d1, d2, d3, d4, d5 = st.columns(5)
        with d1:
            render_kpi_card("Net Revenue", format_inr(row["net_revenue_inr"], compact=True), tone="neutral")
        with d2:
            render_kpi_card("Gross Profit", format_inr(row["gross_profit_inr"], compact=True), help_text=format_pct(row["gross_margin_pct"]) + " margin", tone="success")
        with d3:
            render_kpi_card("Avg Monthly Units", f"{row['avg_monthly_units']:.1f}", tone="accent")
        with d4:
            render_kpi_card("Available Stock", format_int(row["available_stock"]) + " units", tone="warning" if row["available_stock"] < 20 else "success")
        with d5:
            dg = row["demand_growth_pct"]
            render_kpi_card("H2 vs H1 Growth", format_pct(dg, signed=True) if pd.notna(dg) else "N/A", tone="success" if (pd.notna(dg) and dg >= 0) else "danger")

        # Historical Monthly Trend for Selected Medicine
        med_sales = sales_f.loc[sales_f["medicine_id"] == med_id].copy()
        med_monthly = (
            med_sales.assign(year_month=med_sales["transaction_date"].dt.to_period("M").astype(str))
            .groupby("year_month", as_index=False)
            .agg(units=("quantity", "sum"), net_revenue=("total_amount", "sum"), gross_profit=("gross_profit", "sum"))
            .sort_values("year_month")
        )
        fig_md = go.Figure()
        fig_md.add_trace(go.Bar(x=med_monthly["year_month"], y=med_monthly["units"], name="Units Sold", marker_color=COLORS["accent"]))
        fig_md.add_trace(go.Scatter(x=med_monthly["year_month"], y=med_monthly["net_revenue"], name="Revenue (₹)", yaxis="y2", line=dict(color=COLORS["primary"], width=2.2)))
        fig_md.update_layout(
            title=f"Monthly Sales History — {chosen}",
            yaxis_title="Units Sold",
            yaxis2=dict(title="Revenue (₹)", overlaying="y", side="right", showgrid=False),
        )
        st.plotly_chart(style_plotly_fig(fig_md, dark_mode, 330), width="stretch")

        st.markdown("**Active Batch Inventory (FEFO Ordered)**")
        med_inv = build_expiry_table(
            inv_f.loc[(inv_f["medicine_id"] == med_id) & (inv_f["closing_stock"] > 0)],
            filters.analysis_date,
        ).sort_values("days_remaining")
        if len(med_inv) > 0:
            st.dataframe(
                med_inv[["batch_id", "branch_name", "supplier_name", "expiry_date", "days_remaining", "closing_stock", "unit_purchase_price", "value_at_risk_inr", "expiry_risk"]],
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("Zero live batches currently in stock for this medicine.")
        if st.button("Run Quick 30-Day Demand Forecast for This Medicine", key=f"prod_fc_{med_id}"):
            d_series = build_daily_series(med_sales)
            fc_res = run_demand_forecast(
                d_series, horizon_days=30, include_sarima=False, current_stock=float(row["available_stock"])
            )
            if not fc_res.sufficient_data:
                st.warning(fc_res.warning_message)
            else:
                st.success(
                    f"Best model: **{fc_res.selected_model}** | Next 30d forecast: **{fc_res.total_forecast_qty:.0f} units** "
                    f"| Recommended order qty: **{fc_res.recommended_purchase_qty} units**"
                )
                fc_p = fc_res.forecast_df
                fig_fcp = go.Figure()
                fig_fcp.add_trace(go.Scatter(x=fc_res.history_df.tail(60)["date"], y=fc_res.history_df.tail(60)["actual_qty"], name="Recent Daily Actual", line=dict(color=COLORS["primary"])))
                fig_fcp.add_trace(go.Scatter(x=fc_p["forecast_date"], y=fc_p["predicted_qty"], name="30d Forecast", line=dict(color=COLORS["accent"], width=2.4)))
                fig_fcp.update_layout(title=f"30-Day Demand Forecast — {chosen}", yaxis_title="Units/Day")
                st.plotly_chart(style_plotly_fig(fig_fcp, dark_mode, 280), width="stretch")
