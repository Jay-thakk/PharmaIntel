"""Automated tests for Phase 9 CSV, Excel (OpenPyXL), and PDF (ReportLab) exporters."""

from __future__ import annotations

import io

import pandas as pd
from openpyxl import load_workbook

from src.reports.exporters import (
    ReportMeta,
    dataframe_to_csv_bytes,
    dataframe_to_excel_bytes,
    dataframe_to_pdf_bytes,
)


def _sample_report():
    df = pd.DataFrame(
        {
            "medicine_name": ["Paracetamol 500mg", "Metformin 500mg"],
            "units_sold": [120, 85],
            "net_revenue_inr": [3000.50, 2720.00],
            "note": ["₹3,000.50 — OK", "≤90d expiry"],
        }
    )
    meta = ReportMeta(
        title="Executive Summary Test",
        period_label="2025-01-01 to 2026-12-31",
        data_source="Test Source",
        is_synthetic=True,
        filters_summary="Branch=All",
        notes="Unit test report",
    )
    return df, meta


def test_csv_export_contains_metadata_and_rows() -> None:
    df, meta = _sample_report()
    raw = dataframe_to_csv_bytes(df, meta=meta).decode("utf-8-sig")
    assert "# PharmaIntel Report: Executive Summary Test" in raw
    assert "Paracetamol 500mg" in raw
    assert "Metformin 500mg" in raw


def test_excel_export_creates_metadata_and_data_sheets() -> None:
    df, meta = _sample_report()
    xlsx_bytes = dataframe_to_excel_bytes({"Summary": df}, meta=meta)
    wb = load_workbook(io.BytesIO(xlsx_bytes))
    assert "Report_Info" in wb.sheetnames
    assert "Summary" in wb.sheetnames
    ws = wb["Summary"]
    assert ws.cell(row=2, column=1).value == "Paracetamol 500mg"
    assert ws.cell(row=3, column=2).value == 85


def test_pdf_export_returns_valid_pdf_bytes() -> None:
    df, meta = _sample_report()
    pdf_bytes = dataframe_to_pdf_bytes(
        df,
        meta=meta,
        kpis={"Net Revenue": "₹5,720.50", "Units": "205"},
    )
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 1000
