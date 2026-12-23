"""Page 8: Demand, Seasonal, ABC-FSN-XYZ & Statistical Analytics."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src.analytics.advanced_metrics import (
    ClassificationThresholds,
    compute_abc_fsn_xyz_matrix,
    compute_seasonality_index,
    compute_statistical_diagnostics,
)
from src.analytics.core_metrics import ThresholdConfig
from src.utils.data_loader import FilterState, apply_sales_filters
from src.utils.formatters import format_inr, format_int
from src.visualization.theme import COLORS, render_kpi_card, render_page_header, style_plotly_fig


def render(bundle: dict[str, Any], filters: FilterState, dark_mode: bool, thresholds: ThresholdConfig) -> None:
    render_page_header(
        "Demand & Seasonal Analytics",
        "Seasonality indices, demand volatility, ABC-FSN-XYZ matrix, correlations & statistical hypothesis testing",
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

    meds_f = bundle["medicines"].copy()
    if filters.categories:
        cids = bundle["categories"].loc[bundle["categories"]["category_name"].isin(filters.categories), "category_id"]
        meds_f = meds_f[meds_f["category_id"].isin(cids)]
    if filters.medicines:
        meds_f = meds_f[meds_f["medicine_name"].isin(filters.medicines)]

    tab_season, tab_matrix, tab_stats = st.tabs(["Seasonality & Moving Averages", "ABC / FSN / XYZ Classification", "Statistical Analysis & Tests"])

    with tab_season:
        pivot, sum_df = compute_seasonality_index(sales_f)
        if len(sum_df) > 0:
            most_seas = sum_df.iloc[0]
            least_seas = sum_df.iloc[-1]
            c1, c2, c3 = st.columns(3)
            with c1:
                render_kpi_card("Most Seasonal Category", str(most_seas["category_name"]), help_text=f"Peak {most_seas['peak_month']} ({most_seas['peak_index']}×) vs {most_seas['lowest_month']} ({most_seas['lowest_index']}×)", tone="warning")
            with c2:
                render_kpi_card("Most Stable Category", str(least_seas["category_name"]), help_text=f"Swing amplitude: {least_seas['amplitude_pct']:.1f}%", tone="success")
            with c3:
                months_seen = int(sales_f["transaction_date"].dt.to_period("M").nunique())
                render_kpi_card("Months Observed", str(months_seen), help_text="≥12 months recommended for seasonality", tone="accent")

            month_labels = {1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr", 5: "May", 6: "Jun",
                            7: "Jul", 8: "Aug", 9: "Sep", 10: "Oct", 11: "Nov", 12: "Dec"}
            pivot_lbl = pivot.rename(columns=month_labels)
            fig_hm = px.imshow(
                pivot_lbl,
                text_auto=".2f",
                color_continuous_scale="RdYlGn",
                color_continuous_midpoint=1.0,
                title="Category Seasonality Index by Month (1.00 = Category Monthly Average)",
                labels=dict(x="Month", y="", color="Index"),
            )
            st.plotly_chart(style_plotly_fig(fig_hm, dark_mode, 390), width="stretch")

            st.subheader("High-Demand vs. Low-Demand Months by Category")
            st.dataframe(sum_df, width="stretch", hide_index=True)

        daily_u = sales_f.groupby("transaction_date", as_index=False)["quantity"].sum().sort_values("transaction_date")
        daily_u["ma7"] = daily_u["quantity"].rolling(7, min_periods=1).mean()
        daily_u["ma30"] = daily_u["quantity"].rolling(30, min_periods=1).mean()
        fig_ma = go.Figure()
        fig_ma.add_trace(go.Scatter(x=daily_u["transaction_date"], y=daily_u["quantity"], name="Daily Units", line=dict(color="#94A3B8", width=1)))
        fig_ma.add_trace(go.Scatter(x=daily_u["transaction_date"], y=daily_u["ma7"], name="7-Day MA", line=dict(color=COLORS["accent"], width=2)))
        fig_ma.add_trace(go.Scatter(x=daily_u["transaction_date"], y=daily_u["ma30"], name="30-Day MA", line=dict(color=COLORS["primary"], width=2.4)))
        fig_ma.update_layout(title="Daily Demand Volume with 7-Day & 30-Day Moving Averages", yaxis_title="Units Sold")
        st.plotly_chart(style_plotly_fig(fig_ma, dark_mode, 340), width="stretch")

    with tab_matrix:
        with st.expander("Configure ABC, FSN & XYZ Thresholds", expanded=False):
            tc1, tc2, tc3, tc4, tc5 = st.columns(5)
            abc_basis = tc1.selectbox("ABC Basis", ["cogs", "revenue"], index=0)
            a_cut = tc2.slider("ABC Class A ≤ (%)", 50, 90, 80)
            b_cut = tc3.slider("ABC Class B ≤ (%)", 85, 99, 95)
            x_cv = tc4.number_input("XYZ Class X CV ≤", 0.1, 1.0, 0.5, step=0.05)
            y_cv = tc5.number_input("XYZ Class Y CV ≤", 0.5, 2.5, 1.0, step=0.1)

        cls_cfg = ClassificationThresholds(
            abc_a_pct=float(a_cut),
            abc_b_pct=float(b_cut),
            fsn_fast_daily_units=thresholds.fast_mover_daily_units,
            fsn_slow_daily_units=thresholds.slow_mover_daily_units,
            dead_no_sale_days=thresholds.dead_stock_no_sale_days,
            xyz_x_cv=float(x_cv),
            xyz_y_cv=float(y_cv),
        )
        mat = compute_abc_fsn_xyz_matrix(
            sales_f, meds_f, bundle["categories"], inv_f, filters.analysis_date, thresholds=cls_cfg, abc_basis=abc_basis
        )

        # 3×3 ABC × XYZ Heatmap
        grid = pd.crosstab(mat["abc_class"], mat["xyz_class"]).reindex(index=["A", "B", "C"], columns=["X", "Y", "Z"], fill_value=0)
        col_m1, col_m2 = st.columns(2)
        with col_m1:
            fig_g = px.imshow(
                grid,
                text_auto=True,
                color_continuous_scale="Teal",
                title="ABC × XYZ Matrix (Product Count)",
                labels=dict(x="XYZ Variability (X=Steady, Z=Erratic)", y="ABC Value Class", color="Products"),
            )
            st.plotly_chart(style_plotly_fig(fig_g, dark_mode, 320), width="stretch")
        with col_m2:
            fsn_sum = mat.groupby("fsn_label", as_index=False)["medicine_id"].count().rename(columns={"medicine_id": "products"})
            fig_fsn = px.bar(
                fsn_sum,
                x="fsn_label",
                y="products",
                color="fsn_label",
                color_discrete_map={"Fast-Moving": COLORS["success"], "Slow-Moving": COLORS["warning"], "Non-Moving": COLORS["danger"]},
                title="FSN Velocity Distribution",
            )
            fig_fsn.update_layout(showlegend=False, xaxis_title="", yaxis_title="Products")
            st.plotly_chart(style_plotly_fig(fig_fsn, dark_mode, 320), width="stretch")

        st.caption(
            "**How to read:** `AX` = high value & steady demand (tight automated reorder). "
            "`AZ` = high value & erratic demand (needs higher safety stock & close monitoring). "
            "`CZ` = low value & erratic demand (order carefully to avoid expiry/dead stock)."
        )
        st.dataframe(
            mat[["medicine_id", "medicine_name", "category_name", "abc_class", "fsn_class", "xyz_class", "abc_xyz", "value_inr", "cum_share_pct", "avg_daily_units", "cv", "available_stock"]],
            width="stretch",
            hide_index=True,
        )

    with tab_stats:
        diag = compute_statistical_diagnostics(sales_f)
        if not diag["sufficient_data"]:
            st.warning("Need at least 10 sales records to compute reliable statistics.")
            return

        d = diag["descriptive"]
        st.subheader(f"Descriptive Statistics — Daily Net Revenue (n = {d['days']} days)")
        s1, s2, s3, s4, s5 = st.columns(5)
        with s1:
            render_kpi_card("Mean", format_inr(d["mean"], compact=True), help_text=f"95% CI: {format_inr(d['ci_95_low'], compact=True)} – {format_inr(d['ci_95_high'], compact=True)}", tone="accent")
        with s2:
            render_kpi_card("Median", format_inr(d["median"], compact=True), help_text=f"IQR: {format_inr(d['iqr'], compact=True)}", tone="neutral")
        with s3:
            render_kpi_card("Mode (nearest ₹100)", format_inr(d["mode_rounded_100"], compact=True), tone="neutral")
        with s4:
            render_kpi_card("Std Dev", format_inr(d["std_dev"], compact=True), help_text=f"Skewness: {d['skewness']:+.3f}", tone="warning")
        with s5:
            render_kpi_card("90th / 95th Pct", format_inr(d["p90"], compact=True), help_text=f"P95: {format_inr(d['p95'], compact=True)}", tone="success")

        col_c1, col_c2 = st.columns(2)
        with col_c1:
            fig_cp = px.imshow(diag["corr_pearson"].round(3), text_auto=True, color_continuous_scale="Teal", zmin=0.0, zmax=1.0, title="Pearson Correlation (Linear)")
            st.plotly_chart(style_plotly_fig(fig_cp, dark_mode, 320), width="stretch")
        with col_c2:
            fig_cs = px.imshow(diag["corr_spearman"].round(3), text_auto=True, color_continuous_scale="Teal", zmin=0.0, zmax=1.0, title="Spearman Correlation (Rank)")
            st.plotly_chart(style_plotly_fig(fig_cs, dark_mode, 320), width="stretch")
        st.caption("⚠️ **Statistical reminder:** Correlation measures association only — it **never** proves causation.")

        if diag["ols"]:
            ols = diag["ols"]
            st.markdown(
                f"**OLS Linear Trend (Daily Revenue vs. Time):** slope = `₹{ols['slope_per_day']:+.2f}/day` | "
                f"`R² = {ols['r_squared']:.5f}` | `p = {ols['p_value']:.4g}`"
            )

        st.subheader("Hypothesis Tests (α = 0.05)")
        for t in diag["tests"]:
            status = "Significant (Reject H₀)" if t["significant"] else "Not Significant (Fail to Reject H₀)"
            with st.container(border=True):
                st.markdown(f"**{t['question']}**")
                st.write(f"Test: `{t['test']}` | Statistic: `{t['statistic']}` | p-value: `{t['p_value']:.4g}` → **{status}**")
                st.write(f"Finding: {t['summary']} {t['plain_english']}")
                st.caption(f"Assumption / limitation: {t['caveat']}")
