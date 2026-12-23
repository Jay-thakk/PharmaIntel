# PharmaIntel — Pharmacy Business Intelligence & Inventory Optimization System

**An end-to-end, portfolio-ready pharmacy analytics platform** that turns raw sales, purchases, batch, supplier, and medicine records into executive KPIs, batch-level profitability, expiry-risk intelligence, demand forecasts, inventory optimization policies, automated business recommendations, and downloadable PDF/Excel/CSV reports.

> **Data Provenance Notice:** The initial development dataset (`1,138,731` records across 7 CSV files) comes from the frozen **synthetic** academic repository [SujalTiwari1/medstock](https://github.com/SujalTiwari1/medstock) (v1.0, seed `42`, `2025-01-01` → `2026-12-31`, INR). It does **not** represent real pharmacy transactions. No customer names, phone numbers, or prescriptions are stored.

---

## Key Verified Metrics (Synthetic `medstock` v1.0, 24 Months)

| Metric | Value |
| --- | ---: |
| Validated Raw Records | **1,138,731** (100.00% completeness, 0 quarantined) |
| Net Sales Revenue (INR) | **₹15.92 Cr** (`₹159,205,192.71`) |
| Discounts Given | **₹19.14 L** (`1.19%` of gross revenue) |
| Batch-Level Gross Profit | **₹3.77 Cr** (**`23.71%`** gross margin) |
| Total Transactions / ATV | **613,027** / **₹259.70** |
| YoY Growth (2025 → 2026) | **+1.24%** |
| Pareto 80% Revenue Drivers | **124 / 500 medicines (24.8%)** |
| Closing Stock Value *(2026-12-31, at cost)* | **₹36.43 L** (`45,473` units) |
| Actual Expiry Write-Offs | **₹2.89 L** (`3,599` units, conservation diff = `0`) |
| Near-Expiry Exposure *(1–30d / 31–90d)* | **₹79.5 K** / **₹1.25 L** |
| Best 30-Day Forecast Model | **Holt-Winters ETS (`3.33% WAPE` vs `12.35%` Naive)** |
| Automated Pytest Suite | **39 passed, 0 warnings** |

---

## System Architecture

```mermaid
flowchart LR
    A["Raw CSV / Excel\n(data/raw/medstock)"] --> B["Phase 2 ETL Pipeline\n(Validate, Standardize, Quarantine)"]
    B --> C["Processed Parquet\n(data/processed/)"]
    B --> D["Quarantined Rows\n(data/rejected/)"]
    C --> E["PostgreSQL / SQLAlchemy DB\n(13 Normalized Tables + Views)"]
    C --> F["Jupyter EDA Notebooks\n(5 Executed Notebooks)"]
    C --> G["Analytics, Forecasting,\nOptimization & BI Rules"]
    E --> G
    G --> H["Streamlit BI Platform\n(15 Interactive Pages + Light/Dark)"]
    H --> I["PDF / Excel / CSV Exports\n(9 Filter-Aware Reports)"]
```

---

## Application Modules (All 15 Live Pages)

1. **Overview Dashboard** — 13 KPI cards (with previous-period comparisons) & 8 interactive Plotly charts
2. **Sales Analytics** — Daily/Weekly/Monthly/Quarterly/Yearly switcher, YoY, day-of-week, treemap, DoW × Month heatmap, discount effectiveness
3. **Inventory Analytics** — Available stock, value at cost, low/out-of-stock/overstock/dead/fast/slow/non-moving status, turnover, ageing, ABC class
4. **Expiry & Loss Analytics** — Dynamic analysis date, 6-bucket aging, *potential exposure vs. actual write-offs*, FEFO rotation queue
5. **Product Performance** — Pareto 80/20 curve, best/worst/most/least profitable, H2-vs-H1 growth/decline, **Product Detail Drill-Down** with quick 30d forecast
6. **Profitability Analytics** — Gross Revenue → Discounts → Net Revenue → Batch COGS → Gross Profit waterfall & category/branch margins
7. **Supplier Analytics** — HHI concentration risk, spend Pareto, batch-attributed profitability, price inflation alerts, configurable weighted scorecard
8. **Demand & Seasonal Analytics** — Category seasonality heatmap, high/low months, moving averages, interactive ABC-FSN-XYZ matrix, correlation & live hypothesis tests
9. **Demand Forecasting** — Chronological `7/30/60/90d` forecasts comparing Naive, Seasonal Naive, MA, ETS, SARIMA & ML Ridge Regression (MAE/RMSE/WAPE/MAPE + 95% uncertainty bands + DB save)
10. **Inventory Optimization** — Safety Stock, ROP, EOQ, stockout/overstock/expiry-overlap flags, downloadable restocking plan & **Interactive What-If Simulator**
11. **Business Recommendations** — 15 transparent rule-based insights ranked `Critical → Informational` with evidence, INR impact & recommended actions
12. **Reports & Exports** — All 9 filter-aware reports downloadable in **PDF** (ReportLab), **Excel** (OpenPyXL styled), and **CSV**
13. **Data Management** — CSV/Excel upload validator, preview, rejected-row CSV download, schema reference, SHA-256 import manifest
14. **Data Quality** — Record counts, validity/completeness %, duplicates, missing cells, retained IQR outlier flags, inventory conservation proof
15. **Settings** — Light/Dark theme toggle, configurable low-stock/overstock/dead-stock/movement thresholds, environment info

---

## Tech Stack

- **Data Engineering:** Python 3.14, NumPy, Pandas, PyArrow (Parquet), SHA-256 manifest, CSV/Excel I/O
- **Database:** PostgreSQL 14+ (DDL, indexes, views, CTE/window queries), SQLAlchemy 2.0 (with local SQLite fallback)
- **Analytics & ML:** SciPy, Scikit-learn (Ridge Regression), Statsmodels (Holt-Winters ETS, SARIMA, ADF, seasonal decomposition)
- **Visualization & UI:** Streamlit, Plotly, Matplotlib, Seaborn (custom enterprise Light/Dark theme)
- **Reporting:** ReportLab (PDF), OpenPyXL (Excel)
- **Quality & DevOps:** Jupyter Notebooks (5 executed), Pytest (39 tests), Git, Docker & Docker Compose

---

## Quickstart (Local Virtual Environment)

```powershell
# 1. Create and activate virtual environment (or use existing .venv)
python -m venv .venv
.venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Copy environment template (never commit .env!)
copy .env.example .env

# 4. Run ETL pipeline (writes data/processed/*.parquet & data_quality_report.json)
python -m src.preprocessing.etl_pipeline --force

# 5. Load normalized database (local SQLite verification fallback)
python -m src.database.loader --db-url sqlite:///data/pharmaintel.db
python -m src.database.verify_db --db-url sqlite:///data/pharmaintel.db

# 6. Run automated test suite (39 tests)
pytest tests/ -v

# 7. Launch PharmaIntel BI Platform
streamlit run app.py
```

### Optional: Docker Compose (PostgreSQL 16 + PharmaIntel)

```bash
cp .env.example .env   # set POSTGRES_PASSWORD
docker compose up -d --build
```

Then run `python -m src.database.loader` inside the app container or from your host pointing `.env` at `DB_BACKEND=postgresql`.

---

## Key Analytical Insights Discovered

1. **Discounts did not lift line volume (`H3`):** ₹19.14 L given in discounts showed no significant increase in units per line (`1.545` vs `1.548`, Mann-Whitney `p = 0.166`).
2. **Hidden weekend effect (`H1`):** Pooling Saturday + Sunday shows no significant difference vs. weekdays (`p = 0.867`), because Saturday peaks while Sunday dips — demonstrating why granular day-of-week analysis matters.
3. **Strong seasonality beats Naive baselines:** Holt-Winters ETS reduced 30-day holdout error from `12.35% WAPE` (Naive) to **`3.33% WAPE`**.
4. **Expiry-overlap purchasing trap:** `50` medicines simultaneously held `>30` days of cover **and** batches expiring within `90` days — flagging immediate PO holds before fresh deliveries push stock into expiry.

---

## Known Limitations & Future Enhancements

- **Synthetic source:** Initial `medstock` dataset lacks transaction timestamps (no hourly analysis), separate order/delivery dates (no lead-time/OTD metrics), returns records, and operating expenses/taxes (no net profit reported).
- **Local DB note:** PostgreSQL DDL/views/Compose are ready; local verification ran on SQLite because Docker/PostgreSQL weren't pre-installed.
- **Future enhancements:** User authentication/RBAC, automated scheduled ingestion (Airflow/cron), association-rule basket cross-sell module, and cloud deployment (Streamlit Community Cloud / AWS / GCP).

---

## Documentation Index

- [Data Dictionary & Gap Analysis](docs/data_dictionary.md)
- [Database ER Diagram](docs/database_er_diagram.md)
- [Architecture, Metric Definitions & User Manual](docs/architecture_and_manual.md)
- [Presentation & Interview Guide](docs/presentation_guide.md)
- Phase Summaries: [Phase 1](docs/phase1_setup_summary.md) · [Phase 2](docs/phase2_etl_summary.md) · [Phase 3](docs/phase3_eda_summary.md) · [Phase 4](docs/phase4_database_summary.md)
