# PharmaIntel — Architecture, Methodology & User Manual

## 1. Problem Statement & Objectives

Retail and multi-branch pharmacies routinely lose margin to **two opposing problems**: stockouts on high-velocity medicines and silent expiry write-offs on slow-moving or poorly rotated batches. **PharmaIntel** transforms raw pharmacy operational tables into an integrated analytics, forecasting, and decision-support platform designed strictly for **Business Intelligence** (not billing or e-commerce).

---

## 2. Module & File Reference

| Layer | File | Responsibility |
| --- | --- | --- |
| Entry | `app.py` | Collapsible 15-page router, global filter state, date presets, Light/Dark theme toggle |
| Config | `src/utils/config.py` | `.env`-backed `Settings` loader (credentials never hardcoded) |
| Logging | `src/utils/logging_config.py` | Console/file logger factory without duplicate handlers |
| Formatters | `src/utils/formatters.py` | Indian numbering INR formatting (`Cr`, `L`, `K`), deltas, percentages |
| Cache/IO | `src/utils/data_loader.py` | `@st.cache_data` Parquet loader, joins, category downcasting, previous-period slicer |
| Theme | `src/visualization/theme.py` | Enterprise palette CSS (Light/Dark), KPI cards, Plotly layout defaults |
| Profiler | `src/preprocessing/data_profiler.py` | Read-only raw CSV inspection + SHA-256 checksums |
| ETL Schemas | `src/preprocessing/schemas.py` | Table contracts, PKs, FKs, leakage exclusions, dependency load order |
| ETL IO | `src/preprocessing/io_utils.py` | CSV/Excel reader, INR currency parser, date standardizer, product name normalizer, SHA-256 `ImportManifest` |
| Validators | `src/preprocessing/validators.py` | Vectorized validation, row quarantine (`rejection_reason`), IQR outlier flags (retained) |
| Stock Replay | `src/preprocessing/inventory_replay.py` | Chronological `(branch_id, batch_id)` stock & expiry write-off reconciliation |
| ETL CLI | `src/preprocessing/etl_pipeline.py` | Orchestrator writing Parquet, rejected CSVs, `data_quality_report.json`, `logs/etl.log` |
| DB ORM | `src/database/models.py` | SQLAlchemy 2.0 ORM definitions for all 13 normalized tables |
| DB Conn | `src/database/connection.py` | Env-var engine factory (PostgreSQL/SQLite) + parameterized `query_df()` |
| DB Loader | `src/database/loader.py` | Chunked idempotent Parquet → SQL loader |
| DB Verify | `src/database/verify_db.py` | SQL reconciliation verifier vs. Phase 2/3 numbers |
| SQL Scripts | `sql/*.sql` | PostgreSQL `schema.sql`, `indexes.sql`, `views.sql`, `analytics_queries.sql` |
| Core Metrics | `src/analytics/core_metrics.py` | Sales KPIs, 6-bucket expiry aging, product inventory health, turnover |
| Adv Analytics | `src/analytics/advanced_metrics.py` | ABC, FSN, XYZ, Product Performance, Supplier HHI/scoring, price inflation, seasonality, hypothesis tests |
| Forecasting | `src/forecasting/forecaster.py` | Chronological 6-model engine (`7/30/60/90d`), MAE/RMSE/WAPE/MAPE, uncertainty bands |
| Optimization | `src/optimization/inventory_opt.py` | Safety Stock, ROP, EOQ, stockout/overstock/expiry-overlap flags, simulator |
| BI Rules | `src/recommendations/engine.py` | 15 transparent rule-based recommendations sorted by severity & INR impact |
| Exporters | `src/reports/exporters.py` | CSV, OpenPyXL Excel (`Report_Info` + data sheets), ReportLab landscape A4 PDF |
| Pages | `pages/*.py` | All 15 Streamlit dashboard views |
| Notebooks | `notebooks/01..05_*.ipynb` | 5 executed EDA, cleaning, statistical & forecasting-readiness notebooks |
| Tests | `tests/test_*.py` | 39 pytest unit & integration tests (0 warnings) |

---

## 3. Financial & Analytical Formula Glossary

- **Gross Revenue** = `Σ (quantity × unit_selling_price)`
- **Discounts** = `Σ discount` (absolute INR rupee discount per line in `medstock`)
- **Net Sales Revenue** = `Gross Revenue − Discounts`
- **COGS (Batch-Level)** = `Σ (quantity × batch purchase_price)`
- **Gross Profit** = `Net Sales Revenue − COGS` *(Net Profit intentionally omitted without OpEx/taxes)*
- **Gross Profit Margin (%)** = `(Gross Profit / Net Sales Revenue) × 100`
- **Average Transaction Value (ATV)** = `Net Sales Revenue / COUNT(DISTINCT transaction_id)`
- **Inventory Conservation Invariant** = `purchased_qty = sold_qty + expired_write_off_qty + closing_stock`
- **Days of Inventory Remaining** = `available_stock / avg_daily_demand`
- **Annualized Turnover Ratio** = `(Annualized COGS) / inventory_value_at_cost`
- **Coefficient of Variation (`XYZ`)** = `std_period_demand / mean_period_demand` (zero-demand periods included)
- **Supplier HHI** = `Σ (supplier_spend_share_pct)²` (`<1500` diversified, `1500–2500` moderate, `>2500` high)
- **WAPE (%)** = `Σ |actual − predicted| / Σ |actual| × 100`
- **MAPE (%)** = `mean(|(actual − predicted) / actual|) × 100` *(only when all `actual > 0`)*
- **Safety Stock** = `Z × σ_daily × √Lead_Time`
- **Reorder Point (ROP)** = `(avg_daily_demand × Lead_Time) + Safety Stock`
- **EOQ** = `√(2 × D_annual × S / H)`

---

## 4. User Manual (Quick Walkthrough)

1. **Global Filters (Sidebar):** Pick a date preset (*Full Dataset*, *Last 7/30/90 days*, *Current/Previous month*, *Current year*, or *Custom range*), choose an **Analysis Reference Date** (recomputes expiry aging historically!), and filter by Branch, Category, Supplier, Medicine, Inventory Status, or Expiry Risk.
2. **Dark/Light Theme:** Toggle directly at the bottom of the sidebar or inside **Settings**.
3. **Custom Thresholds:** Go to **15. Settings** to tune Low-Stock, Overstock, Dead-Stock, and Fast/Slow-Mover thresholds.
4. **Uploading Your Own CSV/Excel:** Open **13. Data Management**, pick the target entity schema, upload `.csv/.xlsx/.xls`, review valid vs. quarantined counts, and download rejected rows with explicit `rejection_reason` values.
5. **Product Drill-Down + Quick Forecast:** Open **5. Product Performance → Product Detail View** to inspect monthly revenue, FEFO batch stock, and run a 30-day demand forecast.
6. **What-If Replenishment:** Open **10. Inventory Optimization → Interactive Inventory Simulator** to seed values from any medicine and visualize the live EOQ trade-off curve.
7. **Downloading Reports:** Open **12. Reports & Exports**, choose any of the 9 reports, and download in CSV, Excel (`.xlsx`), or PDF.

---

## 5. Testing Summary (`pytest tests/ -v`)

**39 automated tests, 0 failures, 0 warnings** covering:
- Raw CSV profiler (nulls, dupes, negatives, empty CSV, SHA-256)
- ETL parsers, schema validation, quarantine reasons, INR/date/name standardization, IQR flags, empty dataset, inventory replay conservation, negative stock detection, duplicate-import guard, real 1.13M-row ETL report
- Database 13-table creation, FK & CHECK constraint enforcement, exact paisa-level SQL reconciliation
- Core KPIs, INR formatting, expiry bucket boundaries, stock status
- ABC, XYZ, ABC-FSN-XYZ, Product Performance, Supplier HHI/scoring, price inflation, seasonality & stats
- Forecasting metrics (zero-safe MAPE), insufficient-data guard, chronological multi-model output, EOQ/ROP/simulator math
- BI recommendation triggers & severity sorting
- CSV/OpenPyXL/ReportLab export validity
