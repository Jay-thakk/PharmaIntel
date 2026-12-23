"""Phase 9 Report Export Engine for PharmaIntel (CSV, OpenPyXL Excel, ReportLab PDF).

Generates professional, filter-aware reports with explicit provenance metadata:
- Report title, generation timestamp (UTC), reporting period, active filters
- Data source label & synthetic-data notice
- Note: ReportLab built-in fonts do not include the Unicode '₹' glyph, so PDF
  tables display 'INR' prefixes cleanly to avoid garbled characters.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


@dataclass(frozen=True)
class ReportMeta:
    """Header metadata embedded inside every CSV/Excel/PDF report."""

    title: str
    period_label: str
    data_source: str
    is_synthetic: bool
    filters_summary: str
    notes: str = ""
    generated_at_utc: str = ""

    def resolved_timestamp(self) -> str:
        return self.generated_at_utc or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _pdf_safe(text: Any) -> str:
    """Sanitize characters unsupported by ReportLab built-in Helvetica font."""
    s = str(text) if text is not None else ""
    return (
        s.replace("₹", "INR ")
        .replace("–", "-")
        .replace("—", "-")
        .replace("≤", "<=")
        .replace("≥", ">=")
        .replace("×", "x")
        .replace("•", "|")
    )


def dataframe_to_csv_bytes(df: pd.DataFrame, meta: ReportMeta | None = None) -> bytes:
    """Export DataFrame to UTF-8 CSV bytes with optional commented metadata header."""
    buf = io.StringIO()
    if meta is not None:
        buf.write(f"# PharmaIntel Report: {meta.title}\n")
        buf.write(f"# Generated (UTC): {meta.resolved_timestamp()}\n")
        buf.write(f"# Period: {meta.period_label}\n")
        buf.write(f"# Source: {meta.data_source} (Synthetic={meta.is_synthetic})\n")
        buf.write(f"# Filters: {meta.filters_summary}\n")
        if meta.notes:
            buf.write(f"# Notes: {meta.notes}\n")
    df.to_csv(buf, index=False)
    return buf.getvalue().encode("utf-8-sig")


def dataframe_to_excel_bytes(
    sheets: dict[str, pd.DataFrame],
    meta: ReportMeta,
) -> bytes:
    """Build a styled OpenPyXL Excel workbook with a Metadata sheet + formatted data sheets."""
    wb = Workbook()
    navy_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    teal_fill = PatternFill(start_color="0D9488", end_color="0D9488", fill_type="solid")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    white_bold = Font(color="FFFFFF", bold=True, size=10)
    title_font = Font(color="FFFFFF", bold=True, size=13)
    label_font = Font(color="0F172A", bold=True, size=10)

    # First sheet: Report Metadata
    ws_meta = wb.active
    ws_meta.title = "Report_Info"
    ws_meta.merge_cells("A1:B1")
    ws_meta["A1"] = f"PharmaIntel — {meta.title}"
    ws_meta["A1"].fill = navy_fill
    ws_meta["A1"].font = title_font
    ws_meta["A1"].alignment = Alignment(horizontal="left", vertical="center")
    ws_meta.row_dimensions[1].height = 28

    meta_rows = [
        ("Report Title", meta.title),
        ("Generated At (UTC)", meta.resolved_timestamp()),
        ("Reporting Period", meta.period_label),
        ("Data Source", meta.data_source),
        ("Synthetic Data Notice", "YES - Academic/portfolio synthetic dataset" if meta.is_synthetic else "NO"),
        ("Active Filters", meta.filters_summary),
        ("Currency", "INR"),
        ("Methodology / Notes", meta.notes or "Derived from validated PharmaIntel processed dataset."),
    ]
    for idx, (k, v) in enumerate(meta_rows, start=3):
        c1 = ws_meta.cell(row=idx, column=1, value=k)
        c2 = ws_meta.cell(row=idx, column=2, value=str(v))
        c1.font = label_font
        c1.fill = zebra_fill
        c2.alignment = Alignment(wrap_text=True)
    ws_meta.column_dimensions["A"].width = 26
    ws_meta.column_dimensions["B"].width = 76

    # Data sheets (Excel tab names <= 31 chars)
    for raw_name, df in sheets.items():
        sheet_name = raw_name[:31].replace("/", "_").replace("\\", "_")
        ws = wb.create_sheet(title=sheet_name)
        cols = list(df.columns)
        for col_idx, col_name in enumerate(cols, start=1):
            cell = ws.cell(row=1, column=col_idx, value=str(col_name))
            cell.fill = teal_fill
            cell.font = white_bold
            cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[1].height = 22

        # Bound Excel sheet rows safely for interactive download responsiveness
        export_df = df.head(5000)
        for r_idx, row in enumerate(export_df.itertuples(index=False, name=None), start=2):
            for c_idx, val in enumerate(row, start=1):
                if isinstance(val, pd.Timestamp):
                    cell_val: Any = val.date().isoformat()
                elif pd.isna(val):
                    cell_val = ""
                elif hasattr(val, "item"):
                    cell_val = val.item()
                else:
                    cell_val = val
                cell = ws.cell(row=r_idx, column=c_idx, value=cell_val)
                if r_idx % 2 == 1:
                    cell.fill = zebra_fill

        # Auto-fit column widths (capped neatly)
        for col_idx, col_name in enumerate(cols, start=1):
            col_letter = get_column_letter(col_idx)
            sample_vals = export_df[col_name].head(50).astype(str).tolist()
            max_len = max([len(str(col_name))] + [len(v) for v in sample_vals]) if sample_vals else len(str(col_name))
            ws.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 42)
        ws.freeze_panes = "A2"

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def dataframe_to_pdf_bytes(
    df: pd.DataFrame,
    meta: ReportMeta,
    max_rows: int = 40,
    kpis: dict[str, str] | None = None,
) -> bytes:
    """Generate a crisp, landscape A4 executive PDF report using ReportLab."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=1.2 * cm,
        rightMargin=1.2 * cm,
        topMargin=1.2 * cm,
        bottomMargin=1.2 * cm,
        title=_pdf_safe(meta.title),
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "PITitle",
        parent=styles["Heading1"],
        fontSize=15,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=4,
    )
    meta_style = ParagraphStyle(
        "PIMeta",
        parent=styles["Normal"],
        fontSize=8.5,
        textColor=colors.HexColor("#334155"),
        spaceAfter=2,
    )
    note_style = ParagraphStyle(
        "PINote",
        parent=styles["Italic"],
        fontSize=8,
        textColor=colors.HexColor("#475569"),
        spaceBefore=6,
    )

    story: list[Any] = [
        Paragraph(_pdf_safe(f"PharmaIntel Report — {meta.title}"), title_style),
        Paragraph(
            _pdf_safe(
                f"Generated: {meta.resolved_timestamp()}  |  Period: {meta.period_label}  |  "
                f"Source: {meta.data_source} (Synthetic={meta.is_synthetic})"
            ),
            meta_style,
        ),
        Paragraph(_pdf_safe(f"Active Filters: {meta.filters_summary}"), meta_style),
        Spacer(1, 0.35 * cm),
    ]

    # Optional KPI summary strip
    if kpis:
        kpi_items = list(kpis.items())
        kpi_headers = [_pdf_safe(k) for k, _ in kpi_items]
        kpi_values = [_pdf_safe(v) for _, v in kpi_items]
        kpi_tbl = Table([kpi_headers, kpi_values], repeatRows=0)
        kpi_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, 0), 7.5),
                    ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#F1F5F9")),
                    ("TEXTCOLOR", (0, 1), (-1, 1), colors.HexColor("#0F172A")),
                    ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 1), (-1, 1), 9),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.extend([kpi_tbl, Spacer(1, 0.4 * cm)])

    # Limit columns & rows neatly to fit landscape A4 cleanly
    view_df = df.head(max_rows).iloc[:, :10].copy()
    if len(view_df) > 0:
        header = [_pdf_safe(c)[:20] for c in view_df.columns]
        data_rows: list[list[str]] = [header]
        for row in view_df.itertuples(index=False, name=None):
            formatted = []
            for v in row:
                if isinstance(v, pd.Timestamp):
                    formatted.append(v.date().isoformat())
                elif isinstance(v, float):
                    formatted.append(f"{v:,.2f}")
                elif pd.isna(v):
                    formatted.append("")
                else:
                    formatted.append(_pdf_safe(v)[:28])
            data_rows.append(formatted)

        n_cols = len(header)
        avail_w = landscape(A4)[0] - 2.4 * cm
        col_w = [avail_w / n_cols] * n_cols
        tbl = Table(data_rows, colWidths=col_w, repeatRows=1)
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0D9488")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, 0), 7.2),
                    ("FONTSIZE", (0, 1), (-1, -1), 6.8),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                    ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                ]
            )
        )
        story.append(tbl)
    else:
        story.append(Paragraph("No records match the active filter selection.", meta_style))

    footer_msg = f"Showing up to {min(len(df), max_rows)} of {len(df):,} total rows (full dataset available in CSV/Excel)."
    if meta.notes:
        footer_msg = f"{meta.notes}  |  {footer_msg}"
    story.append(Paragraph(_pdf_safe(footer_msg), note_style))

    doc.build(story)
    return buf.getvalue()
