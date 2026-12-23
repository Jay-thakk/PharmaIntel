"""Page 12: Reports & Exports (PDF, Excel, CSV across all 9 Required Reports)."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from src.analytics.advanced_metrics import compute_supplier_analytics
from src.analytics.core_metrics import (
    ThresholdConfig,
    build_expiry_table,
    compute_product_inventory_health,
    compute_sales_kpis,
)
from src.forecasting.forecaster import build_daily_series, run_demand_forecast
from src.optimization.inventory_opt import OptimizationParams, compute_inventory_optimization_plan
from src.recommendations.engine import generate_recommendations
from src.reports.exporters import (
    ReportMeta,
    dataframe_to_csv_bytes,
    dataframe_to_excel_bytes,
    dataframe_to_pdf_bytes,
)
from src.utils.data_loader import FilterState, apply_purchase_filters, apply_sales_filters
from src.utils.formatters import format_inr, format_int, format_pct
from src.visualization.theme import render_page_header

REPORT_TYPES = (
    "Executive Summary Report",
    "Monthly Sales Report",
    "Inventory Health Report",
    "Medicine Expiry Report",
    "Profitability Report",
    "Supplier Performance Report",
    "Demand Forecasting Report",
    "Restocking Recommendation Report",
    "Data Quality Report",
)


def _describe_filters(filters: FilterState) -> str:
    parts = [f"AnalysisDate={filters.analysis_date.date()}"]
    if filters.branches:
        parts.append(f"Branches={','.join(filters.branches)}")
    if filters.categories:
        parts.append(f"Categories={','.join(filters.categories)}")
    if filters.suppliers:
        parts.append(f"Suppliers={len(filters.suppliers)} selected")
    if filters.medicines:
        parts.append(f"Medicines={len(filters.medicines)} selected")
    if filters.inventory_statuses:
        parts.append(f"Status={','.join(filters.inventory_statuses)}")
    if filters.expiry_risks:
        parts.append(f"ExpiryRisk={','.join(filters.expiry_risks)}")
    return " | ".join(parts)


def render(bundle: dict[str, Any], filters: FilterState, _dark_mode: bool, thresholds: ThresholdConfig) -> None:
    render_page_header(
        "Reports & Exports",
        "Generate filter-aware PDF (ReportLab), Excel (OpenPyXL), and CSV exports across all 9 analytical reports",
    )

    report_name = st.selectbox("Select Report to Generate", list(REPORT_TYPES))
    dq = bundle["dq_report"]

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

    kpis = compute_sales_kpis(sales_f)
    pdf_kpis: dict[str, str] | None = None
    notes = ""
    extra_sheets: dict[str, pd.DataFrame] = {}

    if report_name == "Executive Summary Report":
        recs = generate_recommendations(
            meds_f, bundle["categories"], bundle["suppliers"], bundle["batches"],
            pur_f, sales_f, inv_f, wo_f, filters.analysis_date, thresholds=thresholds,
        )
        df = pd.DataFrame([r.to_dict() for r in recs]) if recs else pd.DataFrame(columns=["rule_id", "severity", "title", "financial_impact_inr"])
        inv_val = float(inv_f.loc[inv_f["closing_stock"] > 0, "closing_stock_value_inr"].sum())
        pdf_kpis = {
            "Net Revenue": format_inr(kpis["net_revenue"], compact=True),
            "Gross Profit": format_inr(kpis["gross_profit"], compact=True),
            "Gross Margin": format_pct(kpis["gross_margin_pct"]),
            "Transactions": format_int(kpis["transactions"]),
            "Inventory Value": format_inr(inv_val, compact=True),
            "Expiry Loss": format_inr(float(wo_f["expired_value_inr"].sum()), compact=True),
        }
        notes = "Gross profit uses batch-level COGS. Net profit omitted (no OpEx/tax data)."
        if len(sales_f) > 0:
            extra_sheets["Monthly_Summary"] = (
                sales_f.assign(year_month=sales_f["transaction_date"].dt.to_period("M").astype(str))
                .groupby("year_month", as_index=False)
                .agg(net_revenue=("total_amount", "sum"), gross_profit=("gross_profit", "sum"))
            )

    elif report_name == "Monthly Sales Report":
        if len(sales_f) > 0:
            df = (
                sales_f.assign(year_month=sales_f["transaction_date"].dt.to_period("M").astype(str))
                .groupby("year_month", as_index=False)
                .agg(
                    transactions=("transaction_id", "nunique"),
                    units_sold=("quantity", "sum"),
                    gross_revenue=("gross_amount", "sum"),
                    discounts=("discount", "sum"),
                    net_revenue=("total_amount", "sum"),
                    gross_profit=("gross_profit", "sum"),
                )
                .sort_values("year_month")
                .round(2)
            )
            df["margin_pct"] = (df["gross_profit"] / df["net_revenue"] * 100.0).round(2)
        else:
            df = pd.DataFrame()
        pdf_kpis = {"Net Revenue": format_inr(kpis["net_revenue"], compact=True), "Units Sold": format_int(kpis["units_sold"]), "ATV": format_inr(kpis["atv"])}

    elif report_name == "Inventory Health Report":
        period_days = max(int((filters.end_date - filters.start_date).days) + 1, 1)
        df = compute_product_inventory_health(meds_f, sales_f, inv_f, filters.analysis_date, thresholds=thresholds, period_days=period_days)
        df = df.merge(bundle["categories"], on="category_id", how="left").sort_values("inventory_value_inr", ascending=False)
        cols = ["medicine_id", "medicine_name", "category_name", "available_stock", "inventory_value_inr", "avg_daily_demand", "days_of_inventory", "turnover_ratio", "stock_status", "movement_class"]
        df = df[cols]
        pdf_kpis = {"Total Units": format_int(df["available_stock"].sum()), "Stock Value": format_inr(df["inventory_value_inr"].sum(), compact=True), "Low/OOS": f"{int((df['stock_status']=='Low Stock').sum())}/{int((df['stock_status']=='Out of Stock').sum())}"}

    elif report_name == "Medicine Expiry Report":
        live = inv_f.loc[inv_f["closing_stock"] > 0]
        exp_df = build_expiry_table(live, filters.analysis_date).sort_values(["days_remaining", "value_at_risk_inr"], ascending=[True, False])
        cols = ["medicine_name", "batch_id", "supplier_name", "branch_name", "expiry_date", "days_remaining", "closing_stock", "unit_purchase_price", "value_at_risk_inr", "expiry_risk"]
        df = exp_df[cols] if len(exp_df) > 0 else pd.DataFrame(columns=cols)
        pdf_kpis = {
            "0-30d Exposure": format_inr(exp_df.loc[exp_df["days_remaining"].between(1, 30), "value_at_risk_inr"].sum(), compact=True) if len(exp_df) else "INR 0",
            "31-90d Exposure": format_inr(exp_df.loc[exp_df["days_remaining"].between(31, 90), "value_at_risk_inr"].sum(), compact=True) if len(exp_df) else "INR 0",
            "Actual Write-Offs": format_inr(wo_f["expired_value_inr"].sum(), compact=True),
        }
        notes = "FEFO ordered. Expired medicines must NEVER be sold."
        if len(wo_f) > 0:
            extra_sheets["Recorded_WriteOffs"] = wo_f[["write_off_date", "branch_name", "medicine_name", "batch_id", "expired_qty", "expired_value_inr"]]

    elif report_name == "Profitability Report":
        if len(sales_f) > 0:
            df = (
                sales_f.groupby(["medicine_id", "medicine_name", "category_name"], observed=True, as_index=False)
                .agg(units=("quantity", "sum"), gross_revenue=("gross_amount", "sum"), discounts=("discount", "sum"), net_revenue=("total_amount", "sum"), cogs=("cogs", "sum"), gross_profit=("gross_profit", "sum"))
                .sort_values("gross_profit", ascending=False)
                .round(2)
            )
            df["margin_pct"] = (df["gross_profit"] / df["net_revenue"] * 100.0).round(2)
        else:
            df = pd.DataFrame()
        pdf_kpis = {"Net Revenue": format_inr(kpis["net_revenue"], compact=True), "Batch COGS": format_inr(kpis["cogs"], compact=True), "Gross Profit": format_inr(kpis["gross_profit"], compact=True), "Gross Margin": format_pct(kpis["gross_margin_pct"])}
        notes = "Batch-level costing. Net profit excluded without OpEx/taxes."

    elif report_name == "Supplier Performance Report":
        sup_df, sup_meta = compute_supplier_analytics(bundle["suppliers"], pur_f, sales_f, wo_f, bundle["batches"])
        cols = ["rank_by_score", "supplier_name", "city", "composite_score", "total_spend_inr", "spend_share_pct", "unique_medicines", "gross_margin_pct", "avg_price_cv_pct", "expired_value_inr", "expiry_loss_rate_pct"]
        df = sup_df.sort_values("rank_by_score")[cols]
        pdf_kpis = {"Suppliers": format_int(sup_meta["total_suppliers"]), "Total Spend": format_inr(sup_meta["total_spend_inr"], compact=True), "HHI": f"{sup_meta['hhi']:.0f}"}
        notes = "Delivery lead time omitted (no order_date/delivery_date in raw source)."

    elif report_name == "Demand Forecasting Report":
        horizon = st.selectbox("Forecast Horizon (Days)", [7, 30, 60, 90], index=1, key="rpt_fc_h")
        daily_s = build_daily_series(sales_f)
        cur_stk = float(inv_f.loc[inv_f["closing_stock"] > 0, "closing_stock"].sum())
        fc_res = run_demand_forecast(daily_s, horizon_days=int(horizon), include_sarima=True, current_stock=cur_stk)
        if fc_res.sufficient_data:
            df = fc_res.forecast_df
            extra_sheets["Model_Comparison"] = fc_res.model_metrics_df
            pdf_kpis = {"Best Model": fc_res.selected_model, f"{horizon}d Forecast": f"{fc_res.total_forecast_qty:,.0f} units", "Rec. PO Qty": f"{fc_res.recommended_purchase_qty:,}"}
            notes = f"Chronological split (train={fc_res.train_days}d, test={fc_res.test_days}d)."
        else:
            df = pd.DataFrame()
            st.warning(fc_res.warning_message)

    elif report_name == "Restocking Recommendation Report":
        plan = compute_inventory_optimization_plan(
            meds_f, bundle["categories"], sales_f, inv_f, filters.analysis_date,
            params=OptimizationParams(overstock_cover_days=thresholds.overstock_days),
        )
        cols = ["medicine_id", "medicine_name", "category_name", "available_stock", "avg_daily_demand", "safety_stock", "reorder_point", "eoq", "suggested_order_qty", "recommended_action"]
        df = plan[cols] if len(plan) > 0 else pd.DataFrame(columns=cols)
        pdf_kpis = {"Below ROP": format_int(int(plan["stockout_risk"].sum())) if len(plan) else "0", "Overstock": format_int(int(plan["overstock_risk"].sum())) if len(plan) else "0", "Rec. Order Units": format_int(df["suggested_order_qty"].sum()) if len(df) else "0"}

    else:  # Data Quality Report
        ov = dq["overall"]
        rows = [
            {"table": k, "total": v["total_records"], "valid": v["valid_records"], "invalid": v["invalid_records"], "duplicates": v["duplicate_pk_records"], "missing": v["missing_values_total"], "outlier_flags": sum(v["outliers_flagged_by_col"].values()), "completeness_pct": v["completeness_pct"]}
            for k, v in dq["tables"].items()
        ]
        df = pd.DataFrame(rows)
        pdf_kpis = {"Total Records": format_int(ov["total_records"]), "Valid %": format_pct(ov["data_validity_pct"]), "Completeness": format_pct(ov["data_completeness_pct"]), "Quarantined": format_int(ov["invalid_records"])}
        notes = f"ETL Run ID: {dq['run_id']} | Inventory conservation diff: {dq['inventory_reconciliation']['conservation_diff']}"

    meta = ReportMeta(
        title=report_name,
        period_label=f"{filters.start_date.date()} to {filters.end_date.date()}",
        data_source=dq["data_source"],
        is_synthetic=bool(dq.get("is_synthetic_data", True)),
        filters_summary=_describe_filters(filters),
        notes=notes,
    )

    st.subheader(f"Preview: {report_name} ({len(df):,} rows)")
    st.dataframe(df.head(50), width="stretch", hide_index=True)

    if len(df) > 0:
        slug = report_name.lower().replace(" ", "_")
        sheets = {report_name[:28]: df, **extra_sheets}

        d1, d2, d3 = st.columns(3)
        with d1:
            st.download_button(
                "Download CSV",
                data=dataframe_to_csv_bytes(df, meta=meta),
                file_name=f"pharmaintel_{slug}.csv",
                mime="text/csv",
                width="stretch",
            )
        with d2:
            st.download_button(
                "Download Excel (.xlsx)",
                data=dataframe_to_excel_bytes(sheets, meta=meta),
                file_name=f"pharmaintel_{slug}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                width="stretch",
            )
        with d3:
            st.download_button(
                "Download PDF",
                data=dataframe_to_pdf_bytes(df, meta=meta, kpis=pdf_kpis),
                file_name=f"pharmaintel_{slug}.pdf",
                mime="application/pdf",
                width="stretch",
            )
    else:
        st.info("No records available to export for this filter combination.")
