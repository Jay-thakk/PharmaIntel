"""Page 10: Inventory Optimization & Interactive Replenishment Simulator."""

from __future__ import annotations

from typing import Any

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src.analytics.advanced_metrics import compute_abc_fsn_xyz_matrix
from src.analytics.core_metrics import ThresholdConfig
from src.optimization.inventory_opt import (
    OptimizationParams,
    compute_inventory_optimization_plan,
    simulate_single_sku,
)
from src.utils.data_loader import FilterState, apply_sales_filters
from src.utils.formatters import format_inr, format_int
from src.visualization.theme import COLORS, render_kpi_card, render_page_header, style_plotly_fig


def render(bundle: dict[str, Any], filters: FilterState, dark_mode: bool, thresholds: ThresholdConfig) -> None:
    render_page_header(
        "Inventory Optimization",
        "Safety Stock, Reorder Point (ROP), EOQ, stockout/overstock risk detection & interactive simulator",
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

    with st.expander("Global Replenishment Policy Assumptions", expanded=False):
        p1, p2, p3, p4, p5 = st.columns(5)
        lead_time = p1.number_input("Lead Time (Days)", 1.0, 45.0, 5.0, step=1.0)
        service_lvl = p2.slider("Service Level (%)", 80.0, 99.5, 95.0, step=0.5)
        order_cost = p3.number_input("Ordering Cost (₹/order)", 50.0, 5000.0, 250.0, step=50.0)
        hold_pct = p4.slider("Holding Cost (%/yr)", 5.0, 50.0, 20.0, step=1.0)
        target_cover = p5.number_input("Target Cover (Days)", 7, 120, 30, step=5)
        st.caption("Lead time & ordering/holding costs are user-adjustable planning assumptions because raw `medstock` lacks order dates and warehouse holding ledgers.")

    params = OptimizationParams(
        lead_time_days=float(lead_time),
        service_level_pct=float(service_lvl),
        ordering_cost_inr=float(order_cost),
        holding_cost_pct=float(hold_pct),
        overstock_cover_days=thresholds.overstock_days,
        target_cover_days=int(target_cover),
    )

    plan = compute_inventory_optimization_plan(
        meds_f, bundle["categories"], sales_f, inv_f, filters.analysis_date, params=params
    )
    abc_xyz = compute_abc_fsn_xyz_matrix(sales_f, meds_f, bundle["categories"], inv_f, filters.analysis_date)
    plan = plan.merge(abc_xyz[["medicine_id", "abc_class", "xyz_class", "abc_xyz"]], on="medicine_id", how="left")

    reorder_cnt = int(plan["stockout_risk"].sum())
    oos_cnt = int((plan["available_stock"] == 0).sum())
    over_cnt = int(plan["overstock_risk"].sum())
    exp_ov_cnt = int(plan["expiry_overlap_risk"].sum())
    total_order_val = float((plan["suggested_order_qty"] * plan["avg_unit_cost"]).sum())

    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        render_kpi_card("Below Reorder Point", format_int(reorder_cnt), help_text=f"{oos_cnt} completely out of stock", tone="danger" if reorder_cnt > 0 else "success")
    with c2:
        render_kpi_card("Overstock Risk", format_int(over_cnt), help_text=f"> {params.overstock_cover_days} days cover", tone="warning")
    with c3:
        render_kpi_card("Expiry-Overlap SKUs", format_int(exp_ov_cnt), help_text="Expiring ≤90d with >30d cover", tone="warning")
    with c4:
        render_kpi_card("Suggested Order Spend", format_inr(total_order_val, compact=True), help_text="At avg unit purchase cost", tone="accent")
    with c5:
        render_kpi_card("Target Service Level", f"{service_lvl:.1f}%", help_text=f"Lead time: {lead_time:.0f} days", tone="neutral")

    tab_plan, tab_sim = st.tabs(["Replenishment Recommendations", "Interactive Inventory Simulator"])

    with tab_plan:
        act_sum = plan.groupby("recommended_action", as_index=False)["medicine_id"].count().rename(columns={"medicine_id": "products"})
        fig_act = px.bar(
            act_sum.sort_values("products"),
            x="products",
            y="recommended_action",
            orientation="h",
            title="Products by Recommended Inventory Action",
            color_discrete_sequence=[COLORS["accent"]],
        )
        fig_act.update_layout(xaxis_title="Number of Products", yaxis_title="")
        st.plotly_chart(style_plotly_fig(fig_act, dark_mode, 300), width="stretch")

        action_filter = st.multiselect(
            "Filter by Action",
            options=sorted(plan["recommended_action"].unique().tolist()),
        )
        show = plan[plan["recommended_action"].isin(action_filter)] if action_filter else plan
        cols = [
            "medicine_id", "medicine_name", "category_name", "abc_xyz", "available_stock",
            "avg_daily_demand", "safety_stock", "reorder_point", "eoq", "days_of_cover",
            "suggested_order_qty", "recommended_action",
        ]
        st.dataframe(show[cols], width="stretch", hide_index=True)

        st.download_button(
            "Download Restocking Plan (CSV)",
            data=show[cols].to_csv(index=False).encode("utf-8"),
            file_name="pharmaintel_restocking_plan.csv",
            mime="text/csv",
        )

    with tab_sim:
        st.subheader("What-If Inventory Policy Simulator")
        st.caption("Adjust assumptions below (or seed from any real medicine) to see recalculated Safety Stock, Reorder Point, EOQ & Annual Cost Curve.")

        med_list = ["Custom Inputs"] + sorted(plan["medicine_name"].tolist())
        seed_med = st.selectbox("Seed values from medicine (optional)", options=med_list, index=0)
        if seed_med != "Custom Inputs":
            mr = plan.loc[plan["medicine_name"] == seed_med].iloc[0]
            def_d = float(max(mr["avg_daily_demand"], 0.1))
            def_sd = float(max(mr["std_daily_demand"], 0.05))
            def_uc = float(max(mr["avg_unit_cost"], 1.0))
        else:
            def_d, def_sd, def_uc = 12.0, 4.0, 60.0

        sc1, sc2, sc3 = st.columns(3)
        with sc1:
            sim_demand = st.number_input("Avg Daily Demand (units/day)", 0.1, 500.0, def_d, step=0.5)
            sim_std = st.number_input("Daily Demand Std Dev (σ)", 0.0, 200.0, def_sd, step=0.2)
        with sc2:
            sim_lt = st.slider("Supplier Lead Time (days)", 1, 30, int(lead_time))
            sim_sl = st.slider("Desired Service Level (%)", 80.0, 99.5, float(service_lvl), step=0.5)
        with sc3:
            sim_ord = st.number_input("Ordering Cost (₹/order)", 10.0, 10000.0, float(order_cost), step=25.0)
            sim_hold_unit = st.number_input(
                "Annual Holding Cost (₹/unit/yr)",
                0.5,
                500.0,
                round(def_uc * (float(hold_pct) / 100.0), 2),
                step=1.0,
            )

        use_manual_ss = st.checkbox("Override Safety Stock manually?", value=False)
        manual_ss = st.number_input("Manual Safety Stock (units)", 0.0, 5000.0, 20.0, step=1.0) if use_manual_ss else None

        sim = simulate_single_sku(
            avg_daily_demand=sim_demand,
            demand_std_daily=sim_std,
            lead_time_days=float(sim_lt),
            service_level_pct=sim_sl,
            ordering_cost_inr=sim_ord,
            holding_cost_per_unit_yr=sim_hold_unit,
            manual_safety_stock=manual_ss,
        )

        m1, m2, m3, m4, m5 = st.columns(5)
        with m1:
            render_kpi_card("Safety Stock", f"{sim['safety_stock_used']:.1f} units", help_text=f"Z = {sim['z_score']:.2f}", tone="accent")
        with m2:
            render_kpi_card("Reorder Point (ROP)", f"{sim['reorder_point']:.1f} units", tone="warning")
        with m3:
            render_kpi_card("Optimal EOQ", f"{sim['eoq_units']:.1f} units", help_text=f"Cycle: {sim['cycle_length_days']:.1f} days", tone="success")
        with m4:
            render_kpi_card("Orders / Year", f"{sim['orders_per_year']:.1f}", tone="neutral")
        with m5:
            render_kpi_card("Total Annual Cost", format_inr(sim["total_annual_cost_inr"], compact=True), help_text="Ordering + Holding (incl. SS)", tone="neutral")

        if len(sim["cost_curve_df"]) > 0:
            cdf = sim["cost_curve_df"]
            fig_eoq = go.Figure()
            fig_eoq.add_trace(go.Scatter(x=cdf["order_qty"], y=cdf["ordering_cost_inr"], name="Ordering Cost", line=dict(color=COLORS["warning"], width=2)))
            fig_eoq.add_trace(go.Scatter(x=cdf["order_qty"], y=cdf["holding_cost_inr"], name="Holding Cost", line=dict(color=COLORS["accent"], width=2)))
            fig_eoq.add_trace(go.Scatter(x=cdf["order_qty"], y=cdf["total_relevant_cost_inr"], name="Total Relevant Cost", line=dict(color=COLORS["primary"], width=2.6)))
            fig_eoq.add_vline(x=sim["eoq_units"], line_dash="dash", line_color=COLORS["danger"], annotation_text=f"EOQ ≈ {sim['eoq_units']:.0f}")
            fig_eoq.update_layout(title="EOQ Trade-Off Curve: Ordering vs. Holding Cost", xaxis_title="Order Quantity (Units)", yaxis_title="Annual Cost (₹)")
            st.plotly_chart(style_plotly_fig(fig_eoq, dark_mode, 340), width="stretch")

    with st.expander("Optimization Formulas & Assumptions"):
        st.markdown(
            """
            - **Safety Stock (`SS`)** = `Z × σ_daily × √Lead_Time` *(assumes independent, approximately normal lead-time demand)*
            - **Reorder Point (`ROP`)** = `(Avg Daily Demand × Lead Time) + Safety Stock`
            - **Economic Order Quantity (`EOQ`)** = `√(2 × Annual Demand × Ordering Cost / Annual Unit Holding Cost)` *(assumes steady demand, fixed ordering cost, no quantity discounts or shelf-life caps — always cross-check with **Expiry Risk**!)*
            """
        )
