# Phase 4 Summary — Normalized Database Integration

**Status:** Verified (All 19/19 Pytest Checks Passing, Exact Paisa-Level Reconciliation)  
**Production DDL:** PostgreSQL 14+ (`sql/schema.sql`, `sql/indexes.sql`, `sql/views.sql`, `sql/analytics_queries.sql`)  
**Local Verification DB:** SQLite (`data/pharmaintel.db` via SQLAlchemy 2.0, `DB_BACKEND=sqlite`) — used because PostgreSQL/Docker are not yet installed in this environment.

## Tables (13 Normalized Entities)

| Table | Loaded Rows | Role |
| --- | ---: | --- |
| `categories` | 10 | Therapeutic category master |
| `branches` | 5 | Store locations (single or multi-branch ready) |
| `suppliers` | 30 | Wholesale vendors |
| `medicines` | 500 | Product master (`demand_profile` excluded) |
| `medicine_batches` | 35,477 | Manufacturing lots with expiry & cost |
| `purchases` | 80,363 | Branch-level batch receipts |
| `sales` | 1,022,346 | Transaction line items (grain: txn × med × batch) |
| `inventory_movements` | 829 | Derived `EXPIRED_WRITEOFF` ledger entries |
| `stock_snapshots` | 80,363 | Semi-additive batch stock snapshot (`2026-12-31`) |
| `returns_adjustments` | 0 | Ready for user-uploaded returns/adjustments |
| `import_logs` | 7 | SHA-256 file audit trail |
| `data_quality_reports` | 1 | Full Phase 2 quality report |
| `forecast_results` | 0 | Populated in Phase 7 (Demand Forecasting) |
| **Total Loaded** | **1,219,931** | Loaded in `59.35s` |

## Reconciliation Check (SQL vs. Phase 2/3 Pandas)

- Net Revenue: **₹159,205,192.71** (exact match)
- COGS (batch-level): **₹121,456,592.79** (exact match)
- Gross Profit: **₹37,748,599.92** (exact match)
- Stock Conservation Diff: **0** (`1,631,425 - (1,582,353 + 3,599 + 45,473)`)
- Closing Live Stock Value: **₹3,642,946.20** | Expired Write-Off Value: **₹288,921.86**
