"""Declarative dataset schemas for PharmaIntel's ETL pipeline.

Each TableSchema documents the exact columns, primary key, date/currency/numeric
validation rules, and foreign-key relationships verified against the real
medstock CSV files during Phase 1.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ForeignKeySpec:
    """Referential integrity rule pointing a column to a parent table's key."""

    column: str
    ref_table: str
    ref_column: str


@dataclass(frozen=True)
class TableSchema:
    """Validation contract for one logical PharmaIntel entity."""

    name: str
    file_name: str
    required_columns: tuple[str, ...]
    primary_key: tuple[str, ...]
    non_null_columns: tuple[str, ...] = ()
    string_columns: tuple[str, ...] = ()
    date_columns: tuple[str, ...] = ()
    int_positive_columns: tuple[str, ...] = ()
    float_positive_columns: tuple[str, ...] = ()
    float_non_negative_columns: tuple[str, ...] = ()
    currency_columns: tuple[str, ...] = ()
    outlier_check_columns: tuple[str, ...] = ()
    foreign_keys: tuple[ForeignKeySpec, ...] = ()
    drop_leakage_columns: tuple[str, ...] = ()
    optional_columns: tuple[str, ...] = field(default_factory=tuple)


TABLE_SCHEMAS: dict[str, TableSchema] = {
    "categories": TableSchema(
        name="categories",
        file_name="categories.csv",
        required_columns=("category_id", "category_name"),
        primary_key=("category_id",),
        non_null_columns=("category_id", "category_name"),
        string_columns=("category_id", "category_name"),
    ),
    "branches": TableSchema(
        name="branches",
        file_name="branches.csv",
        required_columns=("branch_id", "branch_name", "city", "area"),
        primary_key=("branch_id",),
        non_null_columns=("branch_id", "branch_name"),
        string_columns=("branch_id", "branch_name", "city", "area"),
    ),
    "suppliers": TableSchema(
        name="suppliers",
        file_name="suppliers.csv",
        required_columns=("supplier_id", "supplier_name", "city"),
        primary_key=("supplier_id",),
        non_null_columns=("supplier_id", "supplier_name"),
        string_columns=("supplier_id", "supplier_name", "city"),
    ),
    "medicines": TableSchema(
        name="medicines",
        file_name="medicines.csv",
        required_columns=(
            "medicine_id",
            "medicine_name",
            "category_id",
            "manufacturer",
            "dosage_form",
            "strength",
            "base_price",
        ),
        optional_columns=("demand_profile",),
        primary_key=("medicine_id",),
        non_null_columns=("medicine_id", "medicine_name", "category_id", "base_price"),
        string_columns=("medicine_id", "medicine_name", "category_id", "manufacturer", "dosage_form", "strength"),
        float_positive_columns=("base_price",),
        currency_columns=("base_price",),
        outlier_check_columns=("base_price",),
        foreign_keys=(ForeignKeySpec("category_id", "categories", "category_id"),),
        drop_leakage_columns=("demand_profile",),
    ),
    "batches": TableSchema(
        name="batches",
        file_name="batches.csv",
        required_columns=(
            "batch_id",
            "medicine_id",
            "supplier_id",
            "manufacture_date",
            "expiry_date",
            "initial_quantity",
            "purchase_price",
        ),
        primary_key=("batch_id",),
        non_null_columns=(
            "batch_id",
            "medicine_id",
            "supplier_id",
            "manufacture_date",
            "expiry_date",
            "initial_quantity",
            "purchase_price",
        ),
        string_columns=("batch_id", "medicine_id", "supplier_id"),
        date_columns=("manufacture_date", "expiry_date"),
        int_positive_columns=("initial_quantity",),
        float_positive_columns=("purchase_price",),
        currency_columns=("purchase_price",),
        outlier_check_columns=("initial_quantity", "purchase_price"),
        foreign_keys=(
            ForeignKeySpec("medicine_id", "medicines", "medicine_id"),
            ForeignKeySpec("supplier_id", "suppliers", "supplier_id"),
        ),
    ),
    "purchases": TableSchema(
        name="purchases",
        file_name="purchases.csv",
        required_columns=(
            "purchase_id",
            "purchase_date",
            "branch_id",
            "supplier_id",
            "medicine_id",
            "batch_id",
            "quantity",
            "unit_purchase_price",
            "total_cost",
        ),
        optional_columns=("order_date", "delivery_date"),
        primary_key=("purchase_id",),
        non_null_columns=(
            "purchase_id",
            "purchase_date",
            "branch_id",
            "supplier_id",
            "medicine_id",
            "batch_id",
            "quantity",
            "unit_purchase_price",
            "total_cost",
        ),
        string_columns=("purchase_id", "branch_id", "supplier_id", "medicine_id", "batch_id"),
        date_columns=("purchase_date",),
        int_positive_columns=("quantity",),
        float_positive_columns=("unit_purchase_price", "total_cost"),
        currency_columns=("unit_purchase_price", "total_cost"),
        outlier_check_columns=("quantity", "total_cost"),
        foreign_keys=(
            ForeignKeySpec("branch_id", "branches", "branch_id"),
            ForeignKeySpec("supplier_id", "suppliers", "supplier_id"),
            ForeignKeySpec("medicine_id", "medicines", "medicine_id"),
            ForeignKeySpec("batch_id", "batches", "batch_id"),
        ),
    ),
    "sales": TableSchema(
        name="sales",
        file_name="sales.csv",
        required_columns=(
            "transaction_id",
            "transaction_date",
            "branch_id",
            "medicine_id",
            "batch_id",
            "quantity",
            "unit_selling_price",
            "discount",
            "total_amount",
        ),
        optional_columns=("transaction_timestamp",),
        primary_key=("transaction_id", "medicine_id", "batch_id"),
        non_null_columns=(
            "transaction_id",
            "transaction_date",
            "branch_id",
            "medicine_id",
            "batch_id",
            "quantity",
            "unit_selling_price",
            "discount",
            "total_amount",
        ),
        string_columns=("transaction_id", "branch_id", "medicine_id", "batch_id"),
        date_columns=("transaction_date",),
        int_positive_columns=("quantity",),
        float_positive_columns=("unit_selling_price", "total_amount"),
        float_non_negative_columns=("discount",),
        currency_columns=("unit_selling_price", "discount", "total_amount"),
        outlier_check_columns=("quantity", "total_amount", "discount"),
        foreign_keys=(
            ForeignKeySpec("branch_id", "branches", "branch_id"),
            ForeignKeySpec("medicine_id", "medicines", "medicine_id"),
            ForeignKeySpec("batch_id", "batches", "batch_id"),
        ),
    ),
}

# Dependency-safe loading order (parent dimensions before child facts)
LOAD_ORDER: tuple[str, ...] = (
    "categories",
    "branches",
    "suppliers",
    "medicines",
    "batches",
    "purchases",
    "sales",
)
