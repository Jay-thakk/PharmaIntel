"""Page 14: Data Quality Dashboard."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.express as px
import streamlit as st

from src.analytics.core_metrics import ThresholdConfig
from src.utils.data_loader import FilterState
from src.utils.formatters import format_int, format_pct
from src.visualization.theme import COLORS, render_kpi_card, render_page_header, style_plotly_fig


def render(bundle: dict[str, Any], _filters: FilterState, dark_mode: bool, _thresholds: ThresholdConfig) -> None:
    dq = bundle["dq_report"]
    ov = dq["overall"]
    rc = dq["inventory_reconciliation"]

    render_page_header(
        "Data Quality Dashboard",
        f"Latest ETL audit run `{dq['run_id']}` • Source: {dq['data_source']}",
        badge="Reconciled" if rc["reconciliation_passed"] else "Check Required",
    )

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        render_kpi_card("Total Records", format_int(ov["total_records"]), tone="neutral")
    with c2:
        render_kpi_card("Valid Records", format_int(ov["valid_records"]), help_text=format_pct(ov["data_validity_pct"]) + " valid", tone="success")
    with c3:
        render_kpi_card("Invalid (Quarantined)", format_int(ov["invalid_records"]), tone="danger" if ov["invalid_records"] > 0 else "success")
    with c4:
        render_kpi_card("Duplicate Records (PK)", format_int(ov["duplicate_records"]), tone="warning" if ov["duplicate_records"] > 0 else "success")

    c5, c6, c7, c8 = st.columns(4)
    with c5:
        render_kpi_card("Missing Values", format_int(ov["missing_values"]), tone="warning" if ov["missing_values"] > 0 else "success")
    with c6:
        render_kpi_card("Data Completeness", format_pct(ov["data_completeness_pct"]), tone="accent")
    with c7:
        render_kpi_card("IQR Outlier Flags", format_int(ov["outliers_flagged"]), help_text="Per-column flags (retained, not deleted)", tone="warning")
    with c8:
        ts = dq.get("last_successful_import_utc", "")[:19].replace("T", " ")
        render_kpi_card("Last Successful Import", ts, help_text="UTC timestamp", tone="neutral")

    # Per-table summary table & chart
    rows = []
    for name, info in dq["tables"].items():
        rows.append({
            "Table": name,
            "Total": info["total_records"],
            "Valid": info["valid_records"],
            "Invalid": info["invalid_records"],
            "Duplicates (PK)": info["duplicate_pk_records"],
            "Missing Cells": info["missing_values_total"],
            "Outlier Flags": sum(info["outliers_flagged_by_col"].values()),
            "Completeness (%)": info["completeness_pct"],
            "SHA-256 (prefix)": info["sha256"][:16],
        })
    tbl_df = pd.DataFrame(rows)

    col1, col2 = st.columns(2)
    with col1:
        fig_rec = px.bar(
            tbl_df.sort_values("Total", ascending=True),
            x="Total",
            y="Table",
            orientation="h",
            title="Records Validated per Table",
            color_discrete_sequence=[COLORS["primary"]],
        )
        st.plotly_chart(style_plotly_fig(fig_rec, dark_mode, 320), width="stretch")
    with col2:
        fig_out = px.bar(
            tbl_df.sort_values("Outlier Flags", ascending=True),
            x="Outlier Flags",
            y="Table",
            orientation="h",
            title="Retained IQR Outlier Flags per Table (Across Checked Columns)",
            color_discrete_sequence=[COLORS["warning"]],
        )
        st.plotly_chart(style_plotly_fig(fig_out, dark_mode, 320), width="stretch")

    st.subheader("Per-Table Quality Breakdown")
    st.dataframe(tbl_df, width="stretch", hide_index=True)

    st.subheader("Batch-Level Inventory Reconciliation Proof")
    rc_cols = st.columns(5)
    with rc_cols[0]:
        st.metric("Purchased Units", format_int(rc["total_purchased_units"]))
    with rc_cols[1]:
        st.metric("Sold Units", format_int(rc["total_sold_units"]))
    with rc_cols[2]:
        st.metric("Expired Write-Offs", format_int(rc["total_expired_write_off_units"]))
    with rc_cols[3]:
        st.metric("Closing Stock", format_int(rc["total_closing_stock_units"]))
    with rc_cols[4]:
        st.metric("Conservation Diff", str(rc["conservation_diff"]))

    with st.expander("Documented Cleaning & Governance Decisions"):
        for name, info in dq["tables"].items():
            if info["cleaning_actions"]:
                st.markdown(f"**{name}**")
                for act in info["cleaning_actions"]:
                    st.write(f"- {act}")
