"""SQLAlchemy 2.0 ORM models for PharmaIntel (PostgreSQL & SQLite compatible).

Covers all 13 normalized entities matching `sql/schema.sql`.
No customer PII (names, phone numbers, prescriptions) is stored.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Declarative base for all PharmaIntel tables."""


class Category(Base):
    __tablename__ = "categories"

    category_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    category_name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)


class Branch(Base):
    __tablename__ = "branches"

    branch_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    branch_name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    city: Mapped[str] = mapped_column(String(80), nullable=False)
    area: Mapped[str] = mapped_column(String(80), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, nullable=False)


class Supplier(Base):
    __tablename__ = "suppliers"

    supplier_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    supplier_name: Mapped[str] = mapped_column(String(150), nullable=False, unique=True)
    city: Mapped[str] = mapped_column(String(80), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, nullable=False)


class Medicine(Base):
    __tablename__ = "medicines"
    __table_args__ = (
        CheckConstraint("base_price > 0", name="chk_medicine_base_price_pos"),
        Index("idx_medicines_category", "category_id"),
        Index("idx_medicines_norm_name", "medicine_name_norm"),
    )

    medicine_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    medicine_name: Mapped[str] = mapped_column(String(200), nullable=False)
    medicine_name_norm: Mapped[str] = mapped_column(String(200), nullable=False)
    category_id: Mapped[str] = mapped_column(ForeignKey("categories.category_id"), nullable=False)
    manufacturer: Mapped[str] = mapped_column(String(150), nullable=False)
    dosage_form: Mapped[str] = mapped_column(String(60), nullable=False)
    strength: Mapped[str] = mapped_column(String(60), nullable=False)
    base_price: Mapped[float] = mapped_column(Float, nullable=False)
    is_outlier: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class MedicineBatch(Base):
    __tablename__ = "medicine_batches"
    __table_args__ = (
        CheckConstraint("initial_quantity > 0", name="chk_batch_init_qty_pos"),
        CheckConstraint("purchase_price > 0", name="chk_batch_price_pos"),
        CheckConstraint("expiry_date > manufacture_date", name="chk_batch_dates"),
        Index("idx_batches_expiry", "expiry_date"),
        Index("idx_batches_medicine", "medicine_id"),
        Index("idx_batches_supplier", "supplier_id"),
    )

    batch_id: Mapped[str] = mapped_column(String(30), primary_key=True)
    medicine_id: Mapped[str] = mapped_column(ForeignKey("medicines.medicine_id"), nullable=False)
    supplier_id: Mapped[str] = mapped_column(ForeignKey("suppliers.supplier_id"), nullable=False)
    manufacture_date: Mapped[date] = mapped_column(Date, nullable=False)
    expiry_date: Mapped[date] = mapped_column(Date, nullable=False)
    initial_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    purchase_price: Mapped[float] = mapped_column(Float, nullable=False)
    shelf_life_days: Mapped[int] = mapped_column(Integer, nullable=False)
    is_outlier: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class Purchase(Base):
    __tablename__ = "purchases"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="chk_purchase_qty_pos"),
        CheckConstraint("unit_purchase_price > 0", name="chk_purchase_price_pos"),
        CheckConstraint("total_cost > 0", name="chk_purchase_cost_pos"),
        Index("idx_purchases_date", "purchase_date"),
        Index("idx_purchases_branch_date", "branch_id", "purchase_date"),
        Index("idx_purchases_supplier_date", "supplier_id", "purchase_date"),
        Index("idx_purchases_batch", "batch_id"),
    )

    purchase_id: Mapped[str] = mapped_column(String(30), primary_key=True)
    purchase_date: Mapped[date] = mapped_column(Date, nullable=False)
    order_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    delivery_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.branch_id"), nullable=False)
    supplier_id: Mapped[str] = mapped_column(ForeignKey("suppliers.supplier_id"), nullable=False)
    medicine_id: Mapped[str] = mapped_column(ForeignKey("medicines.medicine_id"), nullable=False)
    batch_id: Mapped[str] = mapped_column(ForeignKey("medicine_batches.batch_id"), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_purchase_price: Mapped[float] = mapped_column(Float, nullable=False)
    total_cost: Mapped[float] = mapped_column(Float, nullable=False)
    is_outlier: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class Sale(Base):
    __tablename__ = "sales"
    __table_args__ = (
        UniqueConstraint("transaction_id", "medicine_id", "batch_id", name="uq_sales_txn_med_batch"),
        CheckConstraint("quantity > 0", name="chk_sales_qty_pos"),
        CheckConstraint("unit_selling_price > 0", name="chk_sales_price_pos"),
        CheckConstraint("discount >= 0", name="chk_sales_discount_nonneg"),
        CheckConstraint("total_amount > 0", name="chk_sales_total_pos"),
        Index("idx_sales_date", "transaction_date"),
        Index("idx_sales_branch_date", "branch_id", "transaction_date"),
        Index("idx_sales_medicine_date", "medicine_id", "transaction_date"),
        Index("idx_sales_batch", "batch_id"),
        Index("idx_sales_txn", "transaction_id"),
    )

    sale_line_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    transaction_id: Mapped[str] = mapped_column(String(30), nullable=False)
    transaction_date: Mapped[date] = mapped_column(Date, nullable=False)
    transaction_timestamp: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.branch_id"), nullable=False)
    medicine_id: Mapped[str] = mapped_column(ForeignKey("medicines.medicine_id"), nullable=False)
    batch_id: Mapped[str] = mapped_column(ForeignKey("medicine_batches.batch_id"), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_selling_price: Mapped[float] = mapped_column(Float, nullable=False)
    discount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    gross_amount: Mapped[float] = mapped_column(Float, nullable=False)
    discount_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_amount: Mapped[float] = mapped_column(Float, nullable=False)
    is_outlier: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class InventoryMovement(Base):
    __tablename__ = "inventory_movements"
    __table_args__ = (
        CheckConstraint(
            "movement_type IN ('OPENING_STOCK', 'PURCHASE_IN', 'SALE_OUT', "
            "'EXPIRED_WRITEOFF', 'RETURN_IN', 'RETURN_OUT', 'ADJUSTMENT')",
            name="chk_movement_type",
        ),
        Index("idx_movements_branch_batch", "branch_id", "batch_id"),
        Index("idx_movements_type_date", "movement_type", "movement_date"),
    )

    movement_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    movement_date: Mapped[date] = mapped_column(Date, nullable=False)
    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.branch_id"), nullable=False)
    medicine_id: Mapped[str] = mapped_column(ForeignKey("medicines.medicine_id"), nullable=False)
    batch_id: Mapped[str] = mapped_column(ForeignKey("medicine_batches.batch_id"), nullable=False)
    movement_type: Mapped[str] = mapped_column(String(30), nullable=False)
    quantity_delta: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_cost_inr: Mapped[float] = mapped_column(Float, nullable=False)
    reference_id: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class StockSnapshot(Base):
    __tablename__ = "stock_snapshots"
    __table_args__ = (
        UniqueConstraint("snapshot_date", "branch_id", "batch_id", name="uq_snapshot_date_branch_batch"),
        CheckConstraint("closing_stock >= 0", name="chk_snapshot_closing_nonneg"),
        Index("idx_snapshots_date_branch", "snapshot_date", "branch_id"),
        Index("idx_snapshots_medicine", "medicine_id"),
    )

    snapshot_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False)
    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.branch_id"), nullable=False)
    medicine_id: Mapped[str] = mapped_column(ForeignKey("medicines.medicine_id"), nullable=False)
    batch_id: Mapped[str] = mapped_column(ForeignKey("medicine_batches.batch_id"), nullable=False)
    supplier_id: Mapped[str] = mapped_column(ForeignKey("suppliers.supplier_id"), nullable=False)
    purchased_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    sold_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    expired_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    closing_stock: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_purchase_price: Mapped[float] = mapped_column(Float, nullable=False)
    closing_stock_value_inr: Mapped[float] = mapped_column(Float, nullable=False)
    expired_value_inr: Mapped[float] = mapped_column(Float, nullable=False)
    expiry_date: Mapped[date] = mapped_column(Date, nullable=False)
    days_to_expiry: Mapped[int] = mapped_column(Integer, nullable=False)
    is_expired: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class ReturnAdjustment(Base):
    __tablename__ = "returns_adjustments"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="chk_return_qty_pos"),
        CheckConstraint(
            "record_type IN ('SALES_RETURN', 'SUPPLIER_RETURN', 'DAMAGE_WRITEOFF', "
            "'EXPIRY_WRITEOFF', 'STOCK_CORRECTION')",
            name="chk_return_record_type",
        ),
    )

    adjustment_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_date: Mapped[date] = mapped_column(Date, nullable=False)
    record_type: Mapped[str] = mapped_column(String(30), nullable=False)
    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.branch_id"), nullable=False)
    medicine_id: Mapped[str] = mapped_column(ForeignKey("medicines.medicine_id"), nullable=False)
    batch_id: Mapped[str] = mapped_column(ForeignKey("medicine_batches.batch_id"), nullable=False)
    supplier_id: Mapped[Optional[str]] = mapped_column(ForeignKey("suppliers.supplier_id"), nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_value_inr: Mapped[float] = mapped_column(Float, nullable=False)
    total_value_inr: Mapped[float] = mapped_column(Float, nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    source_reference: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, nullable=False)


class ImportLog(Base):
    __tablename__ = "import_logs"
    __table_args__ = (Index("idx_import_logs_checksum", "sha256_checksum"),)

    import_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(40), nullable=False)
    file_name: Mapped[str] = mapped_column(String(200), nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    data_source: Mapped[str] = mapped_column(String(200), nullable=False)
    is_synthetic_data: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    rows_total: Mapped[int] = mapped_column(Integer, nullable=False)
    rows_valid: Mapped[int] = mapped_column(Integer, nullable=False)
    rows_rejected: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, nullable=False)


class DataQualityReport(Base):
    __tablename__ = "data_quality_reports"

    report_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    total_records: Mapped[int] = mapped_column(Integer, nullable=False)
    valid_records: Mapped[int] = mapped_column(Integer, nullable=False)
    invalid_records: Mapped[int] = mapped_column(Integer, nullable=False)
    duplicate_records: Mapped[int] = mapped_column(Integer, nullable=False)
    missing_values: Mapped[int] = mapped_column(Integer, nullable=False)
    outliers_flagged: Mapped[int] = mapped_column(Integer, nullable=False)
    data_completeness_pct: Mapped[float] = mapped_column(Float, nullable=False)
    data_validity_pct: Mapped[float] = mapped_column(Float, nullable=False)
    reconciliation_passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    report_json: Mapped[str] = mapped_column(Text, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, nullable=False)


class ForecastResult(Base):
    __tablename__ = "forecast_results"
    __table_args__ = (
        CheckConstraint("horizon_days IN (7, 30, 60, 90)", name="chk_forecast_horizon"),
        Index("idx_forecast_scope_horizon", "scope_level", "horizon_days", "forecast_date"),
    )

    forecast_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(40), nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, nullable=False)
    branch_id: Mapped[Optional[str]] = mapped_column(ForeignKey("branches.branch_id"), nullable=True)
    medicine_id: Mapped[Optional[str]] = mapped_column(ForeignKey("medicines.medicine_id"), nullable=True)
    scope_level: Mapped[str] = mapped_column(String(20), nullable=False)
    horizon_days: Mapped[int] = mapped_column(Integer, nullable=False)
    forecast_date: Mapped[date] = mapped_column(Date, nullable=False)
    model_name: Mapped[str] = mapped_column(String(60), nullable=False)
    predicted_qty: Mapped[float] = mapped_column(Float, nullable=False)
    lower_bound_qty: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    upper_bound_qty: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    mae: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    rmse: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    wape: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    mape: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
