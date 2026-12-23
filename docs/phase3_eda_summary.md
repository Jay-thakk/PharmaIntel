# Phase 3 Summary — Exploratory Data Analysis & Statistical Findings

**Status:** Verified (All 5 Jupyter Notebooks Executed Cleanly with Zero Errors)  
**Source:** Processed Parquet datasets from `SujalTiwari1/medstock v1.0 (Synthetic)` (`2025-01-01` → `2026-12-31`, INR)

## Executed Notebooks (`notebooks/`)

1. `notebooks/01_data_understanding.ipynb` (41 KB) — schema, grain, sample records, cardinality, gap analysis
2. `notebooks/02_data_cleaning.ipynb` (51 KB) — ETL audit, leakage exclusion, retained IQR outliers, inventory conservation proof
3. `notebooks/03_exploratory_analysis.ipynb` (366 KB) — monthly trends, categories, branches, day-of-week, Pareto 80/20, expiry aging, suppliers
4. `notebooks/04_statistical_analysis.ipynb` (229 KB) — descriptive stats, 95% CIs, Pearson/Spearman heatmaps, 4 hypothesis tests, OLS trend
5. `notebooks/05_demand_forecasting.ipynb` (682 KB) — category seasonality index heatmap, ADF stationarity test, moving averages, weekly decomposition

## Verified Headline Metrics

| Metric | Value |
| --- | ---: |
| Gross Revenue | ₹161,119,530.49 |
| Discounts Given | ₹1,914,337.78 (1.19% of gross) |
| Net Sales Revenue | ₹159,205,192.71 |
| Batch-Level COGS | ₹121,456,592.79 |
| Gross Profit (No OpEx/Tax claimed) | ₹37,748,599.92 |
| Gross Profit Margin | 23.71% |
| Total Transactions | 613,027 |
| Avg Transaction Value (ATV) | ₹259.70 |
| 2025 → 2026 YoY Revenue Growth | +1.24% (₹7.91 Cr → ₹8.01 Cr) |
| Pareto 80% Revenue Concentration | 124 / 500 medicines (24.8%) |
| Top Category / Top Branch | Cardiovascular / MedStock Harbour |
| Live Inventory Value (at cost, 2026-12-31) | ₹3,642,946.20 |
| Actual Recorded Expiry Write-Offs | ₹288,921.86 (3,599 units) |
| Near-Expiry Live Stock (0–30d / 0–90d) | ₹79,518.75 / ₹204,231.23 |

## Statistical & Forecasting-Readiness Findings

- **Weekend vs. Weekday Revenue (`H1`)**: Weekday ₹217,713 vs. Weekend ₹219,033 (`Welch p = 0.5141`, `MWU p = 0.8671`) — not significant when Sat + Sun are pooled, because Saturday peaks while Sunday dips! Always analyze individual days of the week.
- **Category Gross Margin (`H2`)**: `Kruskal-Wallis H = 707.20`, `p = 1.96e-146` — statistically significant variation across categories.
- **Discounts vs. Units per Line (`H3`)**: `1.5446` vs. `1.5482` (`MWU p = 0.1659`) — no significant increase in units sold per line on discounted rows (note: correlation ≠ causation; still flags ₹19.14L discount spend for review).
- **Daily Revenue OLS Trend (`H4`)**: `+₹3.37/day`, `R² = 0.00148`, `p = 0.2986` — stable overall baseline with seasonal variation.
- **ADF Stationarity Test**: `ADF = -2.4563`, `p = 0.1265` on 730 continuous daily observations — non-stationary at `α = 0.05`, indicating differencing (`d=1`) should be evaluated for ARIMA/SARIMA in Phase 7.
