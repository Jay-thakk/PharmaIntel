"""Automated tests for Phase 4 SQLAlchemy schema, constraints, and queries."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.database.connection import create_db_engine, health_check, init_schema, query_df
from src.database.models import Branch, Category, Medicine, MedicineBatch, Sale, Supplier
from src.database.verify_db import run_db_verification


def test_schema_creates_all_13_tables(tmp_path: Path) -> None:
    db_url = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    engine = create_db_engine(db_url)
    init_schema(engine)
    hc = health_check(engine)
    assert hc["connected"] is True

    tables_df = query_df(engine, "SELECT name FROM sqlite_master WHERE type='table'")
    names = set(tables_df["name"].tolist())
    expected = {
        "categories",
        "branches",
        "suppliers",
        "medicines",
        "medicine_batches",
        "purchases",
        "sales",
        "inventory_movements",
        "stock_snapshots",
        "returns_adjustments",
        "import_logs",
        "data_quality_reports",
        "forecast_results",
    }
    assert expected.issubset(names)


def test_foreign_key_and_check_constraints_enforced(tmp_path: Path) -> None:
    db_url = f"sqlite:///{(tmp_path / 'constraints.db').as_posix()}"
    engine = create_db_engine(db_url)
    init_schema(engine)

    with Session(engine) as session:
        session.add(Category(category_id="CAT1", category_name="Analgesics"))
        session.add(Branch(branch_id="BR1", branch_name="Main", city="Mumbai", area="Andheri"))
        session.add(Supplier(supplier_id="SUP1", supplier_name="Sup One", city="Mumbai"))
        session.commit()

        # Orphan category FK should fail
        session.add(
            Medicine(
                medicine_id="MED1",
                medicine_name="Test Med",
                medicine_name_norm="test med",
                category_id="BAD_CAT",
                manufacturer="Lab",
                dosage_form="Tablet",
                strength="500mg",
                base_price=20.0,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Valid medicine, but expiry <= manufacture should fail CHECK constraint
        session.add(
            Medicine(
                medicine_id="MED1",
                medicine_name="Test Med",
                medicine_name_norm="test med",
                category_id="CAT1",
                manufacturer="Lab",
                dosage_form="Tablet",
                strength="500mg",
                base_price=20.0,
            )
        )
        session.commit()
        session.add(
            MedicineBatch(
                batch_id="BAT1",
                medicine_id="MED1",
                supplier_id="SUP1",
                manufacture_date=date(2025, 6, 1),
                expiry_date=date(2025, 1, 1),
                initial_quantity=50,
                purchase_price=10.0,
                shelf_life_days=10,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Valid batch, but non-positive sale quantity should fail CHECK constraint
        session.add(
            MedicineBatch(
                batch_id="BAT1",
                medicine_id="MED1",
                supplier_id="SUP1",
                manufacture_date=date(2024, 1, 1),
                expiry_date=date(2026, 1, 1),
                initial_quantity=50,
                purchase_price=10.0,
                shelf_life_days=730,
            )
        )
        session.commit()
        session.add(
            Sale(
                transaction_id="T1",
                transaction_date=date(2025, 1, 10),
                branch_id="BR1",
                medicine_id="MED1",
                batch_id="BAT1",
                quantity=0,
                unit_selling_price=20.0,
                discount=0.0,
                gross_amount=0.0,
                discount_pct=0.0,
                total_amount=0.0,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()


def test_loaded_database_matches_phase3_financials_and_inventory() -> None:
    db_path = Path("data/pharmaintel.db")
    if not db_path.exists():
        pytest.skip("Local SQLite database not yet loaded")

    res = run_db_verification("sqlite:///data/pharmaintel.db")
    fin = res["financials"]
    inv = res["inventory"]

    assert fin["sales_lines"] == 1_022_346
    assert fin["transactions"] == 613_027
    assert fin["net_revenue_inr"] == pytest.approx(159_205_192.71, abs=0.05)
    assert fin["cogs_inr"] == pytest.approx(121_456_592.79, abs=0.05)
    assert fin["gross_profit_inr"] == pytest.approx(37_748_599.92, abs=0.05)
    assert inv["conservation_diff"] == 0
    assert inv["purchased_qty"] == 1_631_425
    assert inv["sold_qty"] == 1_582_353
    assert inv["expired_qty"] == 3_599
    assert inv["closing_stock"] == 45_473
