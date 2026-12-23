"""Page 11: Automated Business Recommendations."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from src.analytics.core_metrics import ThresholdConfig
from src.optimization.inventory_opt import OptimizationParams
from src.recommendations.engine import SEVERITY_ORDER, generate_recommendations
from src.utils.data_loader import FilterState, apply_purchase_filters, apply_sales_filters
from src.utils.formatters import format_inr, format_int
from src.visualization.theme import COLORS, render_kpi_card, render_page_header

SEVERITY_COLORS = {
    "Critical": COLORS["danger"],
    "High": "#EA580C",
    "Medium": COLORS["warning"],
    "Low": "#0284C7",
    "Informational": COLORS["accent"],
}


def render(bundle: dict[str, Any], filters: FilterState, _dark_mode: bool, thresholds: ThresholdConfig) -> None:
    render_page_header(
        "Business Recommendations",
        "Transparent, rule-based decision engine generated strictly from your live filtered pharmacy metrics",
    )

    sales_f = apply_sales_filters(bundle["sales"], filters)
    pur_f = apply_purchase_filters(bundle["purchases"], filters)

    inv_f = bundle["batch_inventory"].copy()
    wo_f = bundle["expired_write_offs"].copy()
    wo_f["write_off_date"] = pd.to_datetime(wo_f["write_off_date"])
    wo_f = wo_f[(wo_f["write_off_date"] >= filters.start_date) & (wo_f["write_off_date"] <= filters.end_date)]
    if filters.branches:
        inv_f = inv_f[inv_f["branch_name"].isin(filters.branches)]
        wo_f = wo_f[wo_f["branch_name"].isin(filters.branches)]
    if filters.categories:
        inv_f = inv_f[inv_f["category_name"].isin(filters.categories)]
        wo_f = wo_f[wo_f["category_name"].isin(filters.categories)]
    if filters.suppliers:
        inv_f = inv_f[inv_f["supplier_id"].isin(filters.suppliers)]
        wo_f = wo_f[wo_f["supplier_id"].isin(filters.suppliers)]
    if filters.medicines:
        inv_f = inv_f[inv_f["medicine_name"].isin(filters.medicines)]
        wo_f = wo_f[wo_f["medicine_name"].isin(filters.medicines)]

    meds_f = bundle["medicines"].copy()
    if filters.categories:
        cids = bundle["categories"].loc[bundle["categories"]["category_name"].isin(filters.categories), "category_id"]
        meds_f = meds_f[meds_f["category_id"].isin(cids)]
    if filters.medicines:
        meds_f = meds_f[meds_f["medicine_name"].isin(filters.medicines)]

    batches_f = bundle["batches"].copy()
    if filters.suppliers:
        batches_f = batches_f[batches_f["supplier_id"].isin(filters.suppliers)]

    recs = generate_recommendations(
        medicines_df=meds_f,
        categories_df=bundle["categories"],
        suppliers_df=bundle["suppliers"],
        batches_df=batches_f,
        purchases_df=pur_f,
        sales_df=sales_f,
        batch_inv_df=inv_f,
        write_offs_df=wo_f,
        analysis_date=filters.analysis_date,
        thresholds=thresholds,
        opt_params=OptimizationParams(overstock_cover_days=thresholds.overstock_days),
    )

    if not recs:
        st.info("No recommendations generated for the current empty filter selection.")
        return

    crit_n = sum(1 for r in recs if r.severity == "Critical")
    high_n = sum(1 for r in recs if r.severity == "High")
    med_n = sum(1 for r in recs if r.severity == "Medium")
    other_n = len(recs) - crit_n - high_n - med_n
    total_exp = sum(r.financial_impact_inr for r in recs if r.financial_impact_inr is not None)

    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        render_kpi_card("Total Insights", format_int(len(recs)), tone="neutral")
    with c2:
        render_kpi_card("Critical", format_int(crit_n), tone="danger" if crit_n > 0 else "success")
    with c3:
        render_kpi_card("High Priority", format_int(high_n), tone="warning" if high_n > 0 else "success")
    with c4:
        render_kpi_card("Medium / Low / Info", f"{med_n} / {other_n}", tone="accent")
    with c5:
        render_kpi_card("Quantified Exposure", format_inr(total_exp, compact=True), help_text="Sum of measurable rule impacts", tone="danger")

    f1, f2 = st.columns(2)
    with f1:
        sev_sel = st.multiselect("Filter by Severity", list(SEVERITY_ORDER.keys()))
    with f2:
        dom_sel = st.multiselect("Filter by Domain", sorted({r.domain for r in recs}))

    shown = [
        r for r in recs
        if (not sev_sel or r.severity in sev_sel) and (not dom_sel or r.domain in dom_sel)
    ]

    for r in shown:
        col_hex = SEVERITY_COLORS.get(r.severity, COLORS["accent"])
        impact_txt = f" • **Measurable Financial Impact:** {format_inr(r.financial_impact_inr)}" if r.financial_impact_inr is not None else ""
        st.markdown(
            f"""
            <div style="border-left: 4px solid {col_hex}; padding: 0.75rem 1rem; margin-bottom: 0.75rem; border-radius: 6px; background: rgba(148,163,184,0.08);">
                <div style="font-size:0.74rem; font-weight:700; text-transform:uppercase; color:{col_hex}; letter-spacing:0.05em;">
                    {r.severity} &nbsp;|&nbsp; {r.domain} &nbsp;|&nbsp; {r.rule_id} &nbsp;|&nbsp; {r.generated_at}
                </div>
                <div style="font-size:1.05rem; font-weight:700; margin:0.2rem 0;">{r.title}</div>
                <div style="font-size:0.89rem; margin-bottom:0.25rem;"><b>Problem:</b> {r.problem}</div>
                <div style="font-size:0.87rem; margin-bottom:0.25rem;"><b>Evidence:</b> {r.supporting_data}{impact_txt}</div>
                <div style="font-size:0.89rem;"><b>Recommended Action:</b> {r.recommended_action}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    rec_df = pd.DataFrame([r.to_dict() for r in shown])
    st.download_button(
        "Download Recommendations (CSV)",
        data=rec_df.to_csv(index=False).encode("utf-8"),
        file_name="pharmaintel_recommendations.csv",
        mime="text/csv",
    )
    st.caption("Note: Quantified exposures sum individual risk lenses (e.g., 30-day expiry + dead stock) and may partially overlap on the same batch — review individual rule evidence before budgeting.")
