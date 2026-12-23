"""SQL reconciliation verifier comparing database aggregates vs Phase 2/3 outputs."""

from __future__ import annotations

import argparse
from typing import Any

from src.database.connection import create_db_engine, health_check, query_df


def run_db_verification(database_url: str | None = None) -> dict[str, Any]:
    """Run core SQL verification queries (joins, CTEs, aggregations) against the loaded DB."""
    engine = create_db_engine(database_url=database_url)
    hc = health_check(engine)

    financials = query_df(
        engine,
        """
        SELECT
            COUNT(*) AS sales_lines,
            COUNT(DISTINCT s.transaction_id) AS transactions,
            SUM(s.quantity) AS units_sold,
            ROUND(SUM(s.gross_amount), 2) AS gross_revenue_inr,
            ROUND(SUM(s.discount), 2) AS discounts_inr,
            ROUND(SUM(s.total_amount), 2) AS net_revenue_inr,
            ROUND(SUM(s.quantity * mb.purchase_price), 2) AS cogs_inr,
            ROUND(SUM(s.total_amount - s.quantity * mb.purchase_price), 2) AS gross_profit_inr
        FROM sales s
        JOIN medicine_batches mb ON mb.batch_id = s.batch_id
        """,
    ).iloc[0].to_dict()

    inventory = query_df(
        engine,
        """
        SELECT
            SUM(purchased_qty) AS purchased_qty,
            SUM(sold_qty) AS sold_qty,
            SUM(expired_qty) AS expired_qty,
            SUM(closing_stock) AS closing_stock,
            SUM(purchased_qty) - (SUM(sold_qty) + SUM(expired_qty) + SUM(closing_stock)) AS conservation_diff,
            ROUND(SUM(closing_stock_value_inr), 2) AS closing_value_inr,
            ROUND(SUM(expired_value_inr), 2) AS expired_value_inr
        FROM stock_snapshots
        """,
    ).iloc[0].to_dict()

    top_branches = query_df(
        engine,
        """
        SELECT
            b.branch_name,
            COUNT(DISTINCT s.transaction_id) AS transactions,
            ROUND(SUM(s.total_amount), 2) AS net_revenue_inr
        FROM sales s
        JOIN branches b ON b.branch_id = s.branch_id
        GROUP BY b.branch_name
        ORDER BY net_revenue_inr DESC
        """,
    )

    return {
        "health": hc,
        "financials": financials,
        "inventory": inventory,
        "top_branches": top_branches.to_dict(orient="records"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify PharmaIntel SQL database reconciliation")
    parser.add_argument("--db-url", type=str, default=None, help="Override SQLAlchemy DATABASE_URL")
    args = parser.parse_args()

    res = run_db_verification(database_url=args.db_url)
    print("=== DB Health ===", res["health"])
    print("\n=== SQL Financials (Batch-Level Join) ===")
    for k, v in res["financials"].items():
        print(f"  {k:20s}: {v}")
    print("\n=== SQL Stock Conservation ===")
    for k, v in res["inventory"].items():
        print(f"  {k:20s}: {v}")
    print("\n=== Branch Revenue Ranking ===")
    for row in res["top_branches"]:
        print(f"  {row['branch_name']:20s} | txns={int(row['transactions']):>7,} | net_rev=₹{row['net_revenue_inr']:>13,.2f}")


if __name__ == "__main__":
    main()
