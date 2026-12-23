"""Comprehensive automated tests for Phase 2 ETL Pipeline."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from src.preprocessing.inventory_replay import reconcile_inventory
from src.preprocessing.etl_pipeline import run_etl
from src.preprocessing.io_utils import (
    ImportManifest,
    load_tabular_file,
    parse_inr_currency,
    standardize_dates,
    standardize_product_name,
)
from src.preprocessing.schemas import TABLE_SCHEMAS
from src.preprocessing.validators import detect_iqr_outliers, validate_and_clean_table


def test_parse_inr_currency_standardizes_symbols_and_commas() -> None:
    s = pd.Series(["₹1,250.50", "INR 99.00", "Rs. 40", "  75.25  ", "invalid", None])
    out = parse_inr_currency(s)
    assert out.iloc[0] == pytest.approx(1250.50)
    assert out.iloc[1] == pytest.approx(99.00)
    assert out.iloc[2] == pytest.approx(40.00)
    assert out.iloc[3] == pytest.approx(75.25)
    assert pd.isna(out.iloc[4])
    assert pd.isna(out.iloc[5])


def test_standardize_dates_handles_multiple_formats_and_invalid() -> None:
    s = pd.Series(["2025-01-15", "15/01/2025", "15-01-2025", "not-a-date", None])
    out = standardize_dates(s)
    expected = pd.Timestamp("2025-01-15")
    assert out.iloc[0] == expected
    assert out.iloc[1] == expected
    assert out.iloc[2] == expected
    assert pd.isna(out.iloc[3])
    assert pd.isna(out.iloc[4])


def test_standardize_product_name_normalizes_whitespace_and_units() -> None:
    assert standardize_product_name("  Paracetamol   500 MG  ") == "Paracetamol 500mg"
    assert standardize_product_name("Amoxicillin  250  ML") == "Amoxicillin 250ml"
    assert standardize_product_name("Vitamin D3 1000 iu") == "Vitamin D3 1000IU"


def test_load_tabular_file_supports_csv_and_excel(tmp_path: Path) -> None:
    df = pd.DataFrame({"Medicine ID": ["MED001"], "Base Price": [25.5]})
    csv_path = tmp_path / "meds.csv"
    xlsx_path = tmp_path / "meds.xlsx"
    df.to_csv(csv_path, index=False)
    df.to_excel(xlsx_path, index=False)

    csv_loaded = load_tabular_file(csv_path)
    xlsx_loaded = load_tabular_file(xlsx_path)

    assert list(csv_loaded.columns) == ["medicine_id", "base_price"]
    assert list(xlsx_loaded.columns) == ["medicine_id", "base_price"]
    assert xlsx_loaded.loc[0, "base_price"] == pytest.approx(25.5)


def test_schema_validation_fails_on_missing_required_columns() -> None:
    bad_df = pd.DataFrame({"category_id": ["CAT001"]})  # missing category_name
    with pytest.raises(ValueError, match="missing required columns"):
        validate_and_clean_table(bad_df, TABLE_SCHEMAS["categories"])


def test_medicines_validation_drops_leakage_column_and_quarantines_bad_rows() -> None:
    cats = pd.DataFrame({"category_id": ["CAT001"], "category_name": ["Analgesics"]})
    raw_meds = pd.DataFrame(
        {
            "medicine_id": ["MED001", "MED001", "MED002", "MED003", "MED004"],
            "medicine_name": ["  Paracetamol 500 MG ", "Dup Name", "BadCat", "NegPrice", "Valid 10 mg"],
            "category_id": ["CAT001", "CAT001", "CAT999", "CAT001", "CAT001"],
            "manufacturer": ["LabA"] * 5,
            "dosage_form": ["Tablet"] * 5,
            "strength": ["500mg"] * 5,
            "base_price": ["₹25.00", "25.00", "30.00", "-10.00", "40.00"],
            "demand_profile": ["HIGH", "HIGH", "LOW", "LOW", "MEDIUM"],
        }
    )
    res = validate_and_clean_table(raw_meds, TABLE_SCHEMAS["medicines"], {"categories": cats})

    # demand_profile excluded to prevent leakage
    assert "demand_profile" not in res.valid_df.columns
    assert res.valid_count == 2  # MED001 (first) + MED004
    assert res.rejected_count == 3  # dup PK, orphan FK, negative price
    assert "Paracetamol 500mg" in res.valid_df["medicine_name"].tolist()
    assert res.duplicate_pk_count == 1
    assert res.referential_errors.get("category_id->categories") == 1

    reasons = " | ".join(res.rejected_df["rejection_reason"].tolist())
    assert "duplicate_primary_key" in reasons
    assert "orphan_fk:category_id->categories" in reasons
    assert "non_positive_value:base_price" in reasons


def test_sales_validation_catches_negatives_discounts_arithmetic_and_expired_sales() -> None:
    branches = pd.DataFrame({"branch_id": ["BR001"], "branch_name": ["Main"], "city": ["M"], "area": ["A"]})
    meds = pd.DataFrame({"medicine_id": ["MED001"]})
    batches = pd.DataFrame(
        {
            "batch_id": ["BAT1", "BAT2"],
            "medicine_id": ["MED001", "MED001"],
            "supplier_id": ["SUP1", "SUP1"],
            "manufacture_date": [pd.Timestamp("2024-01-01"), pd.Timestamp("2024-01-01")],
            "expiry_date": [pd.Timestamp("2025-06-01"), pd.Timestamp("2025-01-05")],
            "initial_quantity": [100, 100],
            "purchase_price": [10.0, 10.0],
        }
    )
    sales_raw = pd.DataFrame(
        {
            "transaction_id": ["T1", "T2", "T3", "T4", "T5"],
            "transaction_date": ["2025-01-10", "2025-01-10", "2025-01-10", "2025-01-10", "2025-01-10"],
            "branch_id": ["BR001"] * 5,
            "medicine_id": ["MED001"] * 5,
            "batch_id": ["BAT1", "BAT1", "BAT1", "BAT1", "BAT2"],  # T5 is sold after BAT2 expiry!
            "quantity": [2, 0, 2, 2, 1],
            "unit_selling_price": [20.0, 20.0, 20.0, 20.0, 20.0],
            "discount": [5.0, 0.0, 50.0, -1.0, 0.0],
            "total_amount": [35.0, 0.0, 10.0, 41.0, 20.0],
        }
    )
    res = validate_and_clean_table(
        sales_raw,
        TABLE_SCHEMAS["sales"],
        {"branches": branches, "medicines": meds, "batches": batches},
    )
    assert res.valid_count == 1
    assert res.valid_df.iloc[0]["transaction_id"] == "T1"
    assert res.valid_df.iloc[0]["gross_amount"] == pytest.approx(40.0)
    assert res.valid_df.iloc[0]["discount_pct"] == pytest.approx(12.5)
    assert res.rejected_count == 4
    reasons = " | ".join(res.rejected_df["rejection_reason"].tolist())
    assert "invalid_quantity_non_positive:quantity" in reasons
    assert "discount_exceeds_or_equals_gross" in reasons
    assert "negative_value:discount" in reasons
    assert "sale_on_or_after_expiry" in reasons


def test_iqr_outlier_detection_flags_without_deleting() -> None:
    s = pd.Series([10, 11, 10, 12, 11, 10, 12, 11, 100])
    flags, lower, upper = detect_iqr_outliers(s)
    assert flags.sum() == 1
    assert bool(flags.iloc[-1]) is True
    assert lower < upper


def test_empty_dataset_handled_cleanly() -> None:
    empty = pd.DataFrame(columns=list(TABLE_SCHEMAS["categories"].required_columns))
    res = validate_and_clean_table(empty, TABLE_SCHEMAS["categories"])
    assert res.total_input_rows == 0
    assert res.valid_count == 0
    assert res.rejected_count == 0


def test_inventory_replay_conservation_and_expiry_write_off() -> None:
    batches = pd.DataFrame(
        {
            "batch_id": ["B1", "B2"],
            "medicine_id": ["M1", "M1"],
            "supplier_id": ["S1", "S1"],
            "manufacture_date": [pd.Timestamp("2024-01-01"), pd.Timestamp("2024-06-01")],
            "expiry_date": [pd.Timestamp("2025-01-31"), pd.Timestamp("2026-06-01")],
            "initial_quantity": [50, 40],
            "purchase_price": [10.0, 12.0],
        }
    )
    purchases = pd.DataFrame(
        {
            "purchase_id": ["P1", "P2"],
            "purchase_date": [pd.Timestamp("2025-01-01"), pd.Timestamp("2025-01-05")],
            "branch_id": ["BR1", "BR1"],
            "supplier_id": ["S1", "S1"],
            "medicine_id": ["M1", "M1"],
            "batch_id": ["B1", "B2"],
            "quantity": [50, 40],
            "unit_purchase_price": [10.0, 12.0],
            "total_cost": [500.0, 480.0],
        }
    )
    sales = pd.DataFrame(
        {
            "transaction_id": ["T1", "T2"],
            "transaction_date": [pd.Timestamp("2025-01-10"), pd.Timestamp("2025-02-10")],
            "branch_id": ["BR1", "BR1"],
            "medicine_id": ["M1", "M1"],
            "batch_id": ["B1", "B2"],
            "quantity": [30, 15],
            "unit_selling_price": [20.0, 22.0],
            "discount": [0.0, 0.0],
            "total_amount": [600.0, 330.0],
        }
    )
    recon = reconcile_inventory(batches, purchases, sales, as_of_date="2025-03-01")
    assert recon.summary["reconciliation_passed"] is True
    assert recon.summary["total_purchased_units"] == 90
    assert recon.summary["total_sold_units"] == 45
    assert recon.summary["total_expired_write_off_units"] == 20  # B1 expired on 2025-01-31
    assert recon.summary["total_closing_stock_units"] == 25  # B2 has 40 - 15 live
    assert recon.summary["total_expired_write_off_value_inr"] == pytest.approx(200.0)
    assert recon.summary["total_closing_stock_value_inr"] == pytest.approx(300.0)
    assert recon.conservation_diff == 0


def test_inventory_replay_detects_negative_stock() -> None:
    batches = pd.DataFrame(
        {
            "batch_id": ["B1"],
            "medicine_id": ["M1"],
            "supplier_id": ["S1"],
            "manufacture_date": [pd.Timestamp("2024-01-01")],
            "expiry_date": [pd.Timestamp("2026-01-01")],
            "initial_quantity": [5],
            "purchase_price": [10.0],
        }
    )
    purchases = pd.DataFrame(
        {
            "purchase_id": ["P1"],
            "purchase_date": [pd.Timestamp("2025-01-10")],  # arrives AFTER sale!
            "branch_id": ["BR1"],
            "supplier_id": ["S1"],
            "medicine_id": ["M1"],
            "batch_id": ["B1"],
            "quantity": [5],
            "unit_purchase_price": [10.0],
            "total_cost": [50.0],
        }
    )
    sales = pd.DataFrame(
        {
            "transaction_id": ["T1"],
            "transaction_date": [pd.Timestamp("2025-01-05")],
            "branch_id": ["BR1"],
            "medicine_id": ["M1"],
            "batch_id": ["B1"],
            "quantity": [3],
            "unit_selling_price": [20.0],
            "discount": [0.0],
            "total_amount": [60.0],
        }
    )
    recon = reconcile_inventory(batches, purchases, sales, as_of_date="2025-01-20")
    assert recon.negative_stock_events == 1
    assert recon.summary["reconciliation_passed"] is False


def test_duplicate_import_protection(tmp_path: Path) -> None:
    f = tmp_path / "sample.csv"
    f.write_text("a,b\n1,2\n", encoding="utf-8")
    manifest = ImportManifest(tmp_path / "manifest.json")
    assert manifest.check_batch_duplicates([f]) == []
    manifest.record_import([f], run_id="run1")
    assert manifest.check_batch_duplicates([f]) == ["sample.csv"]


def test_processed_etl_outputs_reconcile_if_present() -> None:
    """Integration check against the real processed medstock quality report."""
    report_path = Path("data/processed/data_quality_report.json")
    if not report_path.exists():
        pytest.skip("ETL outputs not yet generated")
    import json

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["overall"]["total_records"] == 1_138_731
    assert report["overall"]["invalid_records"] == 0
    assert report["overall"]["data_completeness_pct"] == 100.0
    assert report["inventory_reconciliation"]["reconciliation_passed"] is True
    assert report["inventory_reconciliation"]["conservation_diff"] == 0
    assert report["inventory_reconciliation"]["negative_stock_events"] == 0
    assert report["inventory_reconciliation"]["post_expiry_sale_events"] == 0
