"""Page 13: Data Management (Upload Validator, Provenance & Import Manifest)."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from src.analytics.core_metrics import ThresholdConfig
from src.preprocessing.io_utils import load_tabular_file
from src.preprocessing.schemas import TABLE_SCHEMAS
from src.preprocessing.validators import validate_and_clean_table
from src.utils.config import get_settings
from src.utils.data_loader import FilterState
from src.visualization.theme import render_page_header


def render(bundle: dict[str, Any], _filters: FilterState, _dark_mode: bool, _thresholds: ThresholdConfig) -> None:
    render_page_header(
        "Data Management",
        "Dataset provenance, SHA-256 import history, and CSV / Excel validation uploader",
    )

    dq = bundle["dq_report"]
    st.info(
        f"**Active Dataset Source:** `{dq['data_source']}`  \n"
        f"**Synthetic Data Flag:** `{'YES — academic/portfolio dataset (not real transactions)' if dq.get('is_synthetic_data') else 'NO'}`  \n"
        f"**Currency:** `{dq.get('currency', 'INR')}` | **Privacy:** No customer names, phone numbers, or prescriptions stored."
    )

    st.subheader("Validate & Inspect a New CSV / Excel File")
    col_t, col_u = st.columns([1, 2])
    with col_t:
        target_table = st.selectbox("Target Entity Schema", options=list(TABLE_SCHEMAS.keys()), index=6)
    with col_u:
        uploaded = st.file_uploader(
            "Upload CSV or Excel file (.csv, .xlsx, .xls)",
            type=["csv", "xlsx", "xls"],
        )

    if uploaded is not None:
        suffix = Path(uploaded.name).suffix.lower()
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(uploaded.getbuffer())
                tmp_path = Path(tmp.name)

            raw_df = load_tabular_file(tmp_path)
            tmp_path.unlink(missing_ok=True)

            st.caption(f"Loaded `{uploaded.name}`: **{len(raw_df):,} rows × {len(raw_df.columns)} columns**")
            schema = TABLE_SCHEMAS[target_table]

            # Validate against currently loaded reference dimensions
            ref_tables = {
                "categories": bundle["categories"],
                "branches": bundle["branches"],
                "suppliers": bundle["suppliers"],
                "medicines": bundle["medicines"],
                "batches": bundle["batches"],
            }
            res = validate_and_clean_table(raw_df, schema, reference_tables=ref_tables)

            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Input Rows", f"{res.total_input_rows:,}")
            m2.metric("Valid Rows", f"{res.valid_count:,}")
            m3.metric("Quarantined Rows", f"{res.rejected_count:,}")
            m4.metric("Duplicates (PK)", f"{res.duplicate_pk_count:,}")

            if res.schema_warnings:
                for w in res.schema_warnings:
                    st.warning(w)
            if res.valid_count > 0:
                st.write("**Valid Preview (first 20 rows)**")
                st.dataframe(res.valid_df.head(20), width="stretch", hide_index=True)
            if res.rejected_count > 0:
                st.error(f"{res.rejected_count:,} invalid rows were quarantined (not silently deleted).")
                st.dataframe(res.rejected_df.head(50), width="stretch", hide_index=True)
                st.download_button(
                    "Download Quarantined Rows (CSV)",
                    data=res.rejected_df.to_csv(index=False).encode("utf-8"),
                    file_name=f"{target_table}_rejected.csv",
                    mime="text/csv",
                )
        except Exception as exc:
            st.error(f"Validation failed: {exc}")

    st.subheader("Expected Schema Reference")
    sel_schema = TABLE_SCHEMAS[target_table]
    st.code(
        f"Table: {sel_schema.name}\n"
        f"Required columns: {', '.join(sel_schema.required_columns)}\n"
        f"Optional columns: {', '.join(sel_schema.optional_columns) or 'None'}\n"
        f"Primary key: {', '.join(sel_schema.primary_key)}",
        language="text",
    )

    st.subheader("SHA-256 Import Manifest (Duplicate Protection)")
    manifest_path = get_settings().processed_data_dir / "import_manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        rows = [
            {"File": v["file_name"], "Size (Bytes)": v["file_size_bytes"], "Run ID": v["run_id"], "Imported At (UTC)": v["imported_at_utc"][:19], "SHA-256 (prefix)": k[:16]}
            for k, v in manifest.get("files", {}).items()
        ]
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    else:
        st.caption("No import manifest found yet.")
