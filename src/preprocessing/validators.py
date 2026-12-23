"""Vectorized schema, data-quality, outlier, and referential-integrity validators.

Design principle: NEVER silently delete or alter invalid business rows.
Every rejected row is quarantined into `rejected_df` with an explicit
`rejection_reason` column. Statistical outliers are FLAGGED (`is_outlier`),
not deleted, because high-volume medicine spikes can be genuine business events.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from src.preprocessing.io_utils import (
    build_product_match_key,
    parse_inr_currency,
    standardize_dates,
    standardize_product_name_series,
)
from src.preprocessing.schemas import TableSchema


MONEY_TOLERANCE = 0.01  # INR rounding tolerance (1 paisa)


@dataclass
class ValidationResult:
    """Output container returned after validating a single table."""

    table_name: str
    total_input_rows: int
    valid_df: pd.DataFrame
    rejected_df: pd.DataFrame
    missing_values_by_col: dict[str, int]
    duplicate_exact_count: int
    duplicate_pk_count: int
    outlier_counts_by_col: dict[str, int]
    cleaning_actions: list[str] = field(default_factory=list)
    schema_warnings: list[str] = field(default_factory=list)
    referential_errors: dict[str, int] = field(default_factory=dict)

    @property
    def valid_count(self) -> int:
        return int(len(self.valid_df))

    @property
    def rejected_count(self) -> int:
        return int(len(self.rejected_df))

    @property
    def total_missing_cells(self) -> int:
        return int(sum(self.missing_values_by_col.values()))

    @property
    def total_outliers_flagged(self) -> int:
        return int(sum(self.outlier_counts_by_col.values()))

    def to_summary_dict(self, total_cols: int) -> dict[str, Any]:
        total_cells = self.total_input_rows * total_cols if self.total_input_rows and total_cols else 0
        completeness_pct = (
            round(((total_cells - self.total_missing_cells) / total_cells) * 100.0, 2)
            if total_cells > 0
            else 100.0
        )
        return {
            "table_name": self.table_name,
            "total_records": self.total_input_rows,
            "valid_records": self.valid_count,
            "invalid_records": self.rejected_count,
            "duplicate_exact_records": self.duplicate_exact_count,
            "duplicate_pk_records": self.duplicate_pk_count,
            "missing_values_total": self.total_missing_cells,
            "missing_values_by_col": self.missing_values_by_col,
            "outliers_flagged_by_col": self.outlier_counts_by_col,
            "referential_errors": self.referential_errors,
            "completeness_pct": completeness_pct,
            "validity_pct": (
                round((self.valid_count / self.total_input_rows) * 100.0, 2)
                if self.total_input_rows > 0
                else 100.0
            ),
            "cleaning_actions": self.cleaning_actions,
            "schema_warnings": self.schema_warnings,
        }


def _append_reason(reasons: pd.Series, mask: pd.Series, label: str) -> None:
    """Append a rejection reason label to every row where mask is True (vectorized)."""
    if not mask.any():
        return
    current = reasons.loc[mask]
    updated = np.where(current == "", label, current + "; " + label)
    reasons.loc[mask] = updated


def detect_iqr_outliers(series: pd.Series, factor: float = 1.5) -> tuple[pd.Series, float, float]:
    """Identify numeric outliers using the Tukey IQR rule (Q1 - factor*IQR, Q3 + factor*IQR)."""
    numeric = pd.to_numeric(series, errors="coerce")
    non_null = numeric.dropna()
    if len(non_null) < 4:
        return pd.Series(False, index=series.index), float("nan"), float("nan")

    q1 = float(non_null.quantile(0.25))
    q3 = float(non_null.quantile(0.75))
    iqr = q3 - q1
    if iqr == 0:
        return pd.Series(False, index=series.index), q1, q3

    lower = q1 - factor * iqr
    upper = q3 + factor * iqr
    flag = (numeric < lower) | (numeric > upper)
    return flag.fillna(False), round(lower, 4), round(upper, 4)


def validate_and_clean_table(
    raw_df: pd.DataFrame,
    schema: TableSchema,
    reference_tables: dict[str, pd.DataFrame] | None = None,
    money_tolerance: float = MONEY_TOLERANCE,
) -> ValidationResult:
    """Validate, standardize, flag outliers, and quarantine invalid rows for one table."""
    reference_tables = reference_tables or {}
    df = raw_df.copy()
    total_input = int(len(df))
    actions: list[str] = []
    warnings: list[str] = []
    ref_errors: dict[str, int] = {}

    # 1. Schema validation (fail loudly if required columns are missing)
    missing_cols = [c for c in schema.required_columns if c not in df.columns]
    if missing_cols:
        raise ValueError(
            f"Schema validation failed for '{schema.name}': "
            f"missing required columns {missing_cols}. Found columns: {list(df.columns)}"
        )

    known_cols = set(schema.required_columns) | set(schema.optional_columns)
    extra_cols = [c for c in df.columns if c not in known_cols]
    if extra_cols:
        warnings.append(f"Unexpected extra columns retained for audit: {extra_cols}")

    # 2. Record raw missing values BEFORE coercion/cleaning
    raw_missing = {
        str(col): int(df[col].isna().sum())
        for col in df.columns
        if int(df[col].isna().sum()) > 0
    }

    # 3. Drop generator-only leakage columns (document explicitly)
    for col in schema.drop_leakage_columns:
        if col in df.columns:
            df = df.drop(columns=[col])
            actions.append(
                f"Excluded generator-only column '{col}' from processed table to prevent analytics/ML leakage."
            )

    # Handle empty table cleanly
    if total_input == 0:
        actions.append("Input table is empty (0 rows); returned empty schema-valid DataFrame.")
        return ValidationResult(
            table_name=schema.name,
            total_input_rows=0,
            valid_df=df,
            rejected_df=df.assign(rejection_reason=pd.Series(dtype="object")),
            missing_values_by_col=raw_missing,
            duplicate_exact_count=0,
            duplicate_pk_count=0,
            outlier_counts_by_col={},
            cleaning_actions=actions,
            schema_warnings=warnings,
        )

    # Prepare rejection tracker aligned to df.index
    reasons = pd.Series("", index=df.index, dtype="object")

    # 4. String trimming and medicine name standardization
    for col in schema.string_columns:
        if col in df.columns:
            # Preserve nulls instead of turning NaN into literal "nan"
            s = df[col].astype("string").str.strip()
            s = s.replace({"": pd.NA})
            df[col] = s

    if schema.name == "medicines" and "medicine_name" in df.columns:
        raw_names = df["medicine_name"].copy()
        df["medicine_name"] = standardize_product_name_series(df["medicine_name"])
        changed = int((raw_names.fillna("") != df["medicine_name"].fillna("")).sum())
        df["medicine_name_norm"] = build_product_match_key(df["medicine_name"])
        actions.append(
            f"Standardized 'medicine_name' whitespace/dosage units ({changed} changed) and added 'medicine_name_norm'."
        )
        # Flag potential near-duplicate product names for human review
        norm_dupes = int(df["medicine_name_norm"].duplicated(keep=False).sum())
        if norm_dupes > 0:
            warnings.append(f"Detected {norm_dupes} rows sharing a normalized medicine name key.")

    # 5. Date standardization & invalid date detection
    for col in schema.date_columns:
        if col in df.columns:
            was_present = df[col].notna()
            parsed = standardize_dates(df[col])
            bad_date_mask = was_present & parsed.isna()
            _append_reason(reasons, bad_date_mask, f"invalid_date:{col}")
            bad_count = int(bad_date_mask.sum())
            if bad_count > 0:
                actions.append(f"Flagged {bad_count} unparseable dates in '{col}'.")
            df[col] = parsed

    # 6. Currency standardization to INR & numeric coercion
    for col in schema.currency_columns:
        if col in df.columns:
            was_present = df[col].notna()
            converted = parse_inr_currency(df[col])
            bad_num_mask = was_present & converted.isna()
            _append_reason(reasons, bad_num_mask, f"invalid_currency_or_number:{col}")
            df[col] = converted
            actions.append(f"Standardized '{col}' to numeric INR (float64).")

    # 7. Positive integer columns (e.g., quantity, initial_quantity)
    for col in schema.int_positive_columns:
        if col in df.columns:
            was_present = df[col].notna()
            num = pd.to_numeric(df[col], errors="coerce")
            bad_type = was_present & num.isna()
            _append_reason(reasons, bad_type, f"invalid_number:{col}")
            non_int = num.notna() & ((num % 1) != 0)
            _append_reason(reasons, non_int, f"non_integer_quantity:{col}")
            non_pos = num.notna() & (num <= 0)
            _append_reason(reasons, non_pos, f"invalid_quantity_non_positive:{col}")
            df[col] = num

    # 8. Positive float columns (prices, totals)
    for col in schema.float_positive_columns:
        if col in df.columns:
            num = pd.to_numeric(df[col], errors="coerce")
            non_pos = num.notna() & (num <= 0)
            _append_reason(reasons, non_pos, f"non_positive_value:{col}")
            df[col] = num

    # 9. Non-negative float columns (discounts)
    for col in schema.float_non_negative_columns:
        if col in df.columns:
            num = pd.to_numeric(df[col], errors="coerce")
            neg = num.notna() & (num < 0)
            _append_reason(reasons, neg, f"negative_value:{col}")
            df[col] = num

    # 10. Non-null required checks (after coercion so coerced NaNs are caught)
    for col in schema.non_null_columns:
        if col in df.columns:
            _append_reason(reasons, df[col].isna(), f"missing_required:{col}")

    # 11. Exact & Primary Key duplicate detection (keep first valid occurrence)
    exact_dupe_mask = df.duplicated(keep="first")
    exact_dupe_count = int(exact_dupe_mask.sum())
    pk_cols = [c for c in schema.primary_key if c in df.columns]
    if pk_cols:
        pk_dupe_mask = df.duplicated(subset=pk_cols, keep="first")
        pk_dupe_count = int(pk_dupe_mask.sum())
        _append_reason(reasons, pk_dupe_mask, "duplicate_primary_key")
        if pk_dupe_count > 0:
            actions.append(
                f"Quarantined {pk_dupe_count} duplicate rows on key {pk_cols} (retained first occurrence)."
            )
    else:
        pk_dupe_count = exact_dupe_count

    # 12. Business rule & arithmetic consistency checks
    if schema.name == "batches":
        bad_dates = (
            df["manufacture_date"].notna()
            & df["expiry_date"].notna()
            & (df["expiry_date"] <= df["manufacture_date"])
        )
        _append_reason(reasons, bad_dates, "expiry_not_after_manufacture")

    elif schema.name == "purchases":
        expected_cost = df["quantity"] * df["unit_purchase_price"]
        calc_mismatch = (
            df["total_cost"].notna()
            & expected_cost.notna()
            & ((df["total_cost"] - expected_cost).abs() > money_tolerance)
        )
        _append_reason(reasons, calc_mismatch, "total_cost_arithmetic_mismatch")
        if "batches" in reference_tables and "batch_id" in df.columns:
            b_lookup = reference_tables["batches"][
                ["batch_id", "medicine_id", "supplier_id", "manufacture_date", "expiry_date"]
            ].rename(
                columns={
                    "medicine_id": "_batch_med",
                    "supplier_id": "_batch_sup",
                    "manufacture_date": "_batch_mfg",
                    "expiry_date": "_batch_exp",
                }
            )
            merged = df[["batch_id", "medicine_id", "supplier_id", "purchase_date"]].merge(
                b_lookup, on="batch_id", how="left"
            )
            merged.index = df.index
            med_mismatch = merged["_batch_med"].notna() & (merged["medicine_id"] != merged["_batch_med"])
            sup_mismatch = merged["_batch_sup"].notna() & (merged["supplier_id"] != merged["_batch_sup"])
            exp_before_pur = merged["_batch_exp"].notna() & merged["purchase_date"].notna() & (
                merged["purchase_date"] >= merged["_batch_exp"]
            )
            mfg_after_pur = merged["_batch_mfg"].notna() & merged["purchase_date"].notna() & (
                merged["purchase_date"] < merged["_batch_mfg"]
            )
            _append_reason(reasons, med_mismatch, "batch_medicine_mismatch")
            _append_reason(reasons, sup_mismatch, "batch_supplier_mismatch")
            _append_reason(reasons, exp_before_pur, "purchase_on_or_after_expiry")
            _append_reason(reasons, mfg_after_pur, "purchase_before_manufacture")
            for label, mask in [
                ("batch_medicine_mismatch", med_mismatch),
                ("batch_supplier_mismatch", sup_mismatch),
                ("purchase_on_or_after_expiry", exp_before_pur),
                ("purchase_before_manufacture", mfg_after_pur),
            ]:
                if int(mask.sum()) > 0:
                    ref_errors[label] = int(mask.sum())

    elif schema.name == "sales":
        gross = df["quantity"] * df["unit_selling_price"]
        disc_exceeds = gross.notna() & df["discount"].notna() & (df["discount"] >= gross)
        expected_net = gross - df["discount"]
        net_mismatch = (
            df["total_amount"].notna()
            & expected_net.notna()
            & ((df["total_amount"] - expected_net).abs() > money_tolerance)
        )
        _append_reason(reasons, disc_exceeds, "discount_exceeds_or_equals_gross")
        _append_reason(reasons, net_mismatch, "total_amount_arithmetic_mismatch")

        if "batches" in reference_tables and "batch_id" in df.columns:
            b_lookup = reference_tables["batches"][
                ["batch_id", "medicine_id", "expiry_date"]
            ].rename(columns={"medicine_id": "_batch_med", "expiry_date": "_batch_exp"})
            merged = df[["batch_id", "medicine_id", "transaction_date"]].merge(
                b_lookup, on="batch_id", how="left"
            )
            merged.index = df.index
            med_mismatch = merged["_batch_med"].notna() & (merged["medicine_id"] != merged["_batch_med"])
            sold_expired = merged["_batch_exp"].notna() & merged["transaction_date"].notna() & (
                merged["transaction_date"] >= merged["_batch_exp"]
            )
            _append_reason(reasons, med_mismatch, "batch_medicine_mismatch")
            _append_reason(reasons, sold_expired, "sale_on_or_after_expiry")
            if int(med_mismatch.sum()) > 0:
                ref_errors["batch_medicine_mismatch"] = int(med_mismatch.sum())
            if int(sold_expired.sum()) > 0:
                ref_errors["sale_on_or_after_expiry"] = int(sold_expired.sum())

    # 13. Referential integrity checks (FK must exist in parent table)
    for fk in schema.foreign_keys:
        if fk.ref_table in reference_tables and fk.column in df.columns:
            valid_keys = set(reference_tables[fk.ref_table][fk.ref_column].dropna().astype(str))
            col_str = df[fk.column].astype("string")
            orphan_mask = col_str.notna() & (~col_str.isin(valid_keys))
            orphan_count = int(orphan_mask.sum())
            if orphan_count > 0:
                _append_reason(reasons, orphan_mask, f"orphan_fk:{fk.column}->{fk.ref_table}")
                ref_errors[f"{fk.column}->{fk.ref_table}"] = orphan_count

    # 14. Partition into valid vs quarantined rows (never silently drop!)
    is_rejected = reasons != ""
    rejected_df = df.loc[is_rejected].copy()
    rejected_df["rejection_reason"] = reasons.loc[is_rejected]
    valid_df = df.loc[~is_rejected].copy()

    # Cast positive integer columns cleanly to int64 on valid rows
    for col in schema.int_positive_columns:
        if col in valid_df.columns and len(valid_df) > 0:
            valid_df[col] = valid_df[col].astype("int64")

    # 15. IQR outlier detection on VALID rows (FLAG ONLY, DO NOT DELETE)
    outlier_counts: dict[str, int] = {}
    any_outlier = pd.Series(False, index=valid_df.index)
    for col in schema.outlier_check_columns:
        if col in valid_df.columns and len(valid_df) >= 4:
            flag, lower, upper = detect_iqr_outliers(valid_df[col])
            count = int(flag.sum())
            outlier_counts[col] = count
            any_outlier = any_outlier | flag
            if count > 0:
                actions.append(
                    f"Flagged {count:,} IQR outliers in '{col}' "
                    f"(bounds [{lower}, {upper}]) — retained without deletion."
                )
    if schema.outlier_check_columns:
        valid_df["is_outlier"] = any_outlier.values

    # 16. Add derived revenue metrics on sales (gross_amount & discount_pct)
    if schema.name == "sales" and len(valid_df) > 0:
        valid_df["gross_amount"] = (valid_df["quantity"] * valid_df["unit_selling_price"]).round(2)
        valid_df["discount_pct"] = np.where(
            valid_df["gross_amount"] > 0,
            (valid_df["discount"] / valid_df["gross_amount"] * 100.0).round(2),
            0.0,
        )
        actions.append("Computed derived columns 'gross_amount' and 'discount_pct' on valid sales.")

    # Add shelf_life_days on batches
    if schema.name == "batches" and len(valid_df) > 0:
        valid_df["shelf_life_days"] = (
            valid_df["expiry_date"] - valid_df["manufacture_date"]
        ).dt.days.astype("int64")
        actions.append("Computed derived column 'shelf_life_days' on valid batches.")

    return ValidationResult(
        table_name=schema.name,
        total_input_rows=total_input,
        valid_df=valid_df,
        rejected_df=rejected_df,
        missing_values_by_col=raw_missing,
        duplicate_exact_count=exact_dupe_count,
        duplicate_pk_count=pk_dupe_count,
        outlier_counts_by_col=outlier_counts,
        cleaning_actions=actions,
        schema_warnings=warnings,
        referential_errors=ref_errors,
    )
