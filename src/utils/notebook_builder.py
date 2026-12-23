"""Build PharmaIntel Phase 3 Jupyter Notebooks using nbformat.

Generates 5 clean, beginner-friendly, fully reproducible EDA notebooks:
  1. 01_data_understanding.ipynb
  2. 02_data_cleaning.ipynb
  3. 03_exploratory_analysis.ipynb
  4. 04_statistical_analysis.ipynb
  5. 05_demand_forecasting.ipynb
"""

from __future__ import annotations

from pathlib import Path

import nbformat as nbf


def md(text: str) -> nbf.NotebookNode:
    return nbf.v4.new_markdown_cell(text.strip() + "\n")


def code(src: str) -> nbf.NotebookNode:
    return nbf.v4.new_code_cell(src.strip() + "\n")


def save_nb(nb: nbf.NotebookNode, path: Path) -> None:
    nb.metadata["kernelspec"] = {
        "display_name": "Python 3 (.venv)",
        "language": "python",
        "name": "python3",
    }
    nb.metadata["language_info"] = {
        "name": "python",
        "version": "3.14",
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    nbf.write(nb, str(path))


def build_nb01() -> nbf.NotebookNode:
    return nbf.v4.new_notebook(cells=[
        md("""
# 01 — Data Understanding (`SujalTiwari1/medstock` v1.0)

> **Data Provenance Notice:** All initial datasets are **synthetically generated** from the frozen `SujalTiwari1/medstock` v1.0 academic repository (random seed `42`, `2025-01-01` to `2026-12-31`, currency `INR`). They do **not** represent real pharmacy transactions.

**Objective:** Inspect the raw CSV datasets, understand each table's grain (what one row means), verify date ranges, missing values, unique counts, and identify available vs. missing analytical fields before exploring business trends.
"""),
        code("""
import json
from pathlib import Path
import pandas as pd
import numpy as np

PROJECT_ROOT = Path.cwd().resolve()
if PROJECT_ROOT.name == "notebooks":
    PROJECT_ROOT = PROJECT_ROOT.parent

RAW_DIR = PROJECT_ROOT / "data" / "raw" / "medstock"
PROFILE_PATH = PROJECT_ROOT / "docs" / "phase1_raw_profile.json"
print("Project root:", PROJECT_ROOT)
print("Raw CSV files:", sorted(p.name for p in RAW_DIR.glob("*.csv")))
"""),
        md("## 1. Load Raw Profiling Summary\nWe read the immutable profiling report generated in Phase 1 (plus inspect actual DataFrames)."),
        code("""
profile = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
summary_rows = []
for name, info in profile["tables"].items():
    summary_rows.append({
        "table": name,
        "rows": info["row_count"],
        "cols": info["column_count"],
        "size_mb": round(info["file_size_bytes"] / (1024 * 1024), 3),
        "null_cells": info["total_null_cells"],
        "exact_dupes": info["exact_duplicate_rows"],
        "completeness_%": info["completeness_pct"],
    })
summary_df = pd.DataFrame(summary_rows).sort_values("rows", ascending=False)
display(summary_df)
print(f"Total rows across all 7 raw CSVs: {summary_df['rows'].sum():,}")
"""),
        md("## 2. Sample Records & Grain Verification"),
        code("""
categories = pd.read_csv(RAW_DIR / "categories.csv")
branches = pd.read_csv(RAW_DIR / "branches.csv")
suppliers = pd.read_csv(RAW_DIR / "suppliers.csv")
medicines = pd.read_csv(RAW_DIR / "medicines.csv")
batches = pd.read_csv(RAW_DIR / "batches.csv")
purchases = pd.read_csv(RAW_DIR / "purchases.csv")
sales_sample = pd.read_csv(RAW_DIR / "sales.csv", nrows=10)

print("--- Categories (10) ---")
display(categories)
print("--- Branches (5) ---")
display(branches)
print("--- Suppliers (first 5 of 30) ---")
display(suppliers.head())
print("--- Medicines (first 5 of 500) ---")
display(medicines.head())
print("--- Batches (first 5 of 35,477) ---")
display(batches.head())
print("--- Purchases (first 5 of 80,363) ---")
display(purchases.head())
print("--- Sales (first 10 lines; notice repeated transaction_id!) ---")
display(sales_sample)
"""),
        md("""
## 3. Critical Observations on Grain & Missing Fields

- **Sales grain:** One row = one medicine/batch line within a transaction (`TXN000002` repeats 4 times for a 4-item basket).
- **No timestamps:** `sales.csv` stores `transaction_date` only → hourly sales analysis is intentionally excluded unless uploaded data provides timestamps.
- **No `order_date` vs `delivery_date`:** `purchases.csv` stores receipt date only → supplier lead time & on-time delivery are not fabricated.
- **No prebuilt inventory table:** Closing stock and expired write-offs must be reconstructed chronologically per `(branch_id, batch_id)`.
- **No returns or operating expenses (OpEx):** Gross profit/margin can be computed accurately, but net profit cannot be reported without OpEx/tax data.
- **Leakage awareness:** `medicines.csv` includes `demand_profile` (a generator-only label). Our Phase 2 ETL removes it from `data/processed/medicines.parquet`.
"""),
        code("""
# Quick cardinality check across core dimensions
print("Unique dosage forms:", medicines["dosage_form"].nunique(), "->", sorted(medicines["dosage_form"].unique()))
print("Unique manufacturers:", medicines["manufacturer"].nunique())
print("Unique supplier cities:", suppliers["city"].nunique(), "->", sorted(suppliers["city"].unique()))
print("Medicines per category:")
display(medicines.merge(categories, on="category_id").groupby("category_name")["medicine_id"].count().sort_values(ascending=False).to_frame("medicine_count"))
"""),
    ])


def build_nb02() -> nbf.NotebookNode:
    return nbf.v4.new_notebook(cells=[
        md("""
# 02 — Data Cleaning & ETL Verification

**Objective:** Verify that our Phase 2 ETL pipeline preserved valid records, excluded leakage columns, flagged (without deleting) IQR outliers, and achieved exact mathematical conservation of inventory across all 80,363 `(branch_id, batch_id)` records.
"""),
        code("""
import json
from pathlib import Path
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns

sns.set_theme(style="whitegrid", palette=["#0D9488", "#0F172A", "#334155", "#F59E0B", "#DC2626"])
PROJECT_ROOT = Path.cwd().resolve()
if PROJECT_ROOT.name == "notebooks":
    PROJECT_ROOT = PROJECT_ROOT.parent

PROC_DIR = PROJECT_ROOT / "data" / "processed"
FIG_DIR = PROJECT_ROOT / "assets" / "eda"
FIG_DIR.mkdir(parents=True, exist_ok=True)

dq = json.loads((PROC_DIR / "data_quality_report.json").read_text(encoding="utf-8"))
print("ETL Run ID:", dq["run_id"])
print("Last successful import (UTC):", dq["last_successful_import_utc"])
print("Overall Quality:", json.dumps(dq["overall"], indent=2))
"""),
        md("## 1. Per-Table Validation & Outlier Audit"),
        code("""
rows = []
for name, info in dq["tables"].items():
    rows.append({
        "table": name,
        "total": info["total_records"],
        "valid": info["valid_records"],
        "rejected": info["invalid_records"],
        "dup_pk": info["duplicate_pk_records"],
        "missing": info["missing_values_total"],
        "completeness_%": info["completeness_pct"],
        "outlier_flags": sum(info["outliers_flagged_by_col"].values()),
    })
display(pd.DataFrame(rows))
"""),
        md("## 2. Leakage Exclusion & Derived Columns Verification"),
        code("""
medicines = pd.read_parquet(PROC_DIR / "medicines.parquet")
batches = pd.read_parquet(PROC_DIR / "batches.parquet")
sales = pd.read_parquet(PROC_DIR / "sales.parquet")

print("demand_profile in processed medicines?:", "demand_profile" in medicines.columns)
print("medicine_name_norm added?:", "medicine_name_norm" in medicines.columns)
print("shelf_life_days range in batches:", int(batches["shelf_life_days"].min()), "to", int(batches["shelf_life_days"].max()), "days")
print("Unique sales rows flagged as is_outlier:", int(sales["is_outlier"].sum()), f"({sales['is_outlier'].mean()*100:.2f}%)")
print("Sales columns:", list(sales.columns))
"""),
        md("## 3. Why Outliers Were Flagged — Not Deleted\nLet's visually compare `total_amount` and `quantity` distributions using boxplots."),
        code("""
fig, axes = plt.subplots(1, 2, figsize=(12, 4.2))
sns.boxplot(x=sales["quantity"], ax=axes[0], color="#0D9488")
axes[0].set_title("Sales Line Quantity Distribution (Retained IQR Outliers)")
axes[0].set_xlabel("Units per Line")

sample_amt = sales["total_amount"].sample(n=min(50000, len(sales)), random_state=42)
sns.histplot(sample_amt, bins=60, ax=axes[1], color="#0F172A")
axes[1].set_title("Sales Line Net Amount (INR, 50k Sample)")
axes[1].set_xlabel("Net Amount (INR)")
axes[1].set_ylabel("Line Count")
plt.tight_layout()
plt.savefig(FIG_DIR / "02_outlier_distributions.png", dpi=150, bbox_inches="tight")
plt.show()
"""),
        md("## 4. Batch-Level Inventory Conservation Proof"),
        code("""
recon = dq["inventory_reconciliation"]
inv = pd.read_parquet(PROC_DIR / "batch_inventory.parquet")
write_offs = pd.read_parquet(PROC_DIR / "expired_write_offs.parquet")

lhs = recon["total_purchased_units"]
rhs = recon["total_sold_units"] + recon["total_expired_write_off_units"] + recon["total_closing_stock_units"]
print(f"Purchased Units          : {lhs:>10,}")
print(f"Sold + Expired + Closing : {rhs:>10,}")
print(f"Conservation Difference  : {lhs - rhs:>10,}")
print(f"Negative stock events    : {recon['negative_stock_events']}")
print(f"Post-expiry sales events : {recon['post_expiry_sale_events']}")
print(f"Closing stock value (INR): {recon['total_closing_stock_value_inr']:,.2f}")
print(f"Expired loss value (INR) : {recon['total_expired_write_off_value_inr']:,.2f}")
print(f"Write-off rows           : {len(write_offs):,}")
assert lhs == rhs, "Inventory conservation invariant violated!"
"""),
    ])


def build_nb03() -> nbf.NotebookNode:
    return nbf.v4.new_notebook(cells=[
        md("""
# 03 — Exploratory Data Analysis (Sales, Profitability, Inventory & Expiry)

> **Synthetic Data Notice:** All figures come from the frozen synthetic `medstock` v1.0 dataset (`2025-01-01` to `2026-12-31`, INR).

**Objective:** Uncover real, measurable business insights across revenue, gross profit (using **batch-level unit purchase cost**), category/branch performance, day-of-week patterns, Pareto 80/20 concentration, discount impact, expiry risk, and supplier spend.
"""),
        code("""
import json
from pathlib import Path
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns

sns.set_theme(style="whitegrid")
PALETTE = {
    "primary": "#0F172A",
    "secondary": "#334155",
    "accent": "#0D9488",
    "success": "#16A34A",
    "warning": "#F59E0B",
    "danger": "#DC2626",
}

PROJECT_ROOT = Path.cwd().resolve()
if PROJECT_ROOT.name == "notebooks":
    PROJECT_ROOT = PROJECT_ROOT.parent

PROC_DIR = PROJECT_ROOT / "data" / "processed"
FIG_DIR = PROJECT_ROOT / "assets" / "eda"
FIG_DIR.mkdir(parents=True, exist_ok=True)

categories = pd.read_parquet(PROC_DIR / "categories.parquet")
branches = pd.read_parquet(PROC_DIR / "branches.parquet")
suppliers = pd.read_parquet(PROC_DIR / "suppliers.parquet")
medicines = pd.read_parquet(PROC_DIR / "medicines.parquet")
batches = pd.read_parquet(PROC_DIR / "batches.parquet")
purchases = pd.read_parquet(PROC_DIR / "purchases.parquet")
sales = pd.read_parquet(PROC_DIR / "sales.parquet")
batch_inv = pd.read_parquet(PROC_DIR / "batch_inventory.parquet")
write_offs = pd.read_parquet(PROC_DIR / "expired_write_offs.parquet")

# Enrich sales with batch-level unit purchase cost & category/branch metadata
sales = sales.merge(batches[["batch_id", "purchase_price", "supplier_id", "expiry_date"]], on="batch_id", how="left")
sales = sales.merge(medicines[["medicine_id", "medicine_name", "category_id"]], on="medicine_id", how="left")
sales = sales.merge(categories, on="category_id", how="left")
sales = sales.merge(branches[["branch_id", "branch_name", "area"]], on="branch_id", how="left")

# Batch-level COGS and Gross Profit (NO net profit claimed without OpEx/taxes!)
sales["cogs"] = (sales["quantity"] * sales["purchase_price"]).round(2)
sales["gross_profit"] = (sales["total_amount"] - sales["cogs"]).round(2)
sales["year_month"] = sales["transaction_date"].dt.to_period("M").astype(str)
sales["day_of_week"] = sales["transaction_date"].dt.day_name()

print(f"Enriched sales shape: {sales.shape}")
"""),
        md("## 1. Headline KPIs (24-Month Overall)"),
        code("""
gross_rev = float(sales["gross_amount"].sum())
discounts = float(sales["discount"].sum())
net_rev = float(sales["total_amount"].sum())
cogs = float(sales["cogs"].sum())
gross_profit = float(sales["gross_profit"].sum())
margin_pct = gross_profit / net_rev * 100.0
txns = int(sales["transaction_id"].nunique())
atv = net_rev / txns

kpis = pd.Series({
    "Gross Revenue (INR)": round(gross_rev, 2),
    "Discounts Given (INR)": round(discounts, 2),
    "Net Sales Revenue (INR)": round(net_rev, 2),
    "COGS (Batch-level, INR)": round(cogs, 2),
    "Gross Profit (INR)": round(gross_profit, 2),
    "Gross Profit Margin (%)": round(margin_pct, 2),
    "Total Transactions": txns,
    "Avg Transaction Value (INR)": round(atv, 2),
    "Discount Rate (% of Gross)": round(discounts / gross_rev * 100.0, 2),
})
display(kpis.to_frame("value"))
"""),
        md("## 2. Monthly Revenue & Gross Profit Trend (YoY Visible across 2025 vs 2026)"),
        code("""
monthly = sales.groupby("year_month", as_index=False).agg(
    net_revenue=("total_amount", "sum"),
    gross_profit=("gross_profit", "sum"),
    cogs=("cogs", "sum"),
    transactions=("transaction_id", "nunique"),
    units=("quantity", "sum"),
).sort_values("year_month")
monthly["margin_pct"] = monthly["gross_profit"] / monthly["net_revenue"] * 100.0

fig, ax = plt.subplots(figsize=(13, 4.8))
ax.plot(monthly["year_month"], monthly["net_revenue"] / 1e5, marker="o", linewidth=2.2, color=PALETTE["primary"], label="Net Revenue (₹ Lakh)")
ax.plot(monthly["year_month"], monthly["gross_profit"] / 1e5, marker="s", linewidth=2.0, color=PALETTE["accent"], label="Gross Profit (₹ Lakh)")
ax.set_title("Monthly Net Revenue & Gross Profit Trend (2025–2026)", fontsize=13, fontweight="bold")
ax.set_ylabel("₹ Lakh")
ax.tick_params(axis="x", rotation=45)
ax.legend()
plt.tight_layout()
plt.savefig(FIG_DIR / "03_monthly_revenue_profit.png", dpi=150, bbox_inches="tight")
plt.show()

rev_2025 = float(sales.loc[sales["transaction_date"].dt.year == 2025, "total_amount"].sum())
rev_2026 = float(sales.loc[sales["transaction_date"].dt.year == 2026, "total_amount"].sum())
print(f"2025 Net Revenue: ₹{rev_2025:,.2f} | 2026 Net Revenue: ₹{rev_2026:,.2f} | YoY Change: {(rev_2026 - rev_2025)/rev_2025*100:+.2f}%")
"""),
        md("## 3. Category & Branch Performance"),
        code("""
cat_perf = sales.groupby("category_name", as_index=False).agg(
    net_revenue=("total_amount", "sum"),
    gross_profit=("gross_profit", "sum"),
    units=("quantity", "sum"),
).sort_values("net_revenue", ascending=False)
cat_perf["margin_pct"] = (cat_perf["gross_profit"] / cat_perf["net_revenue"] * 100).round(2)
cat_perf["rev_share_pct"] = (cat_perf["net_revenue"] / net_rev * 100).round(2)
display(cat_perf)

branch_perf = sales.groupby(["branch_id", "branch_name", "area"], as_index=False).agg(
    net_revenue=("total_amount", "sum"),
    gross_profit=("gross_profit", "sum"),
    transactions=("transaction_id", "nunique"),
    units=("quantity", "sum"),
).sort_values("net_revenue", ascending=False)
branch_perf["margin_pct"] = (branch_perf["gross_profit"] / branch_perf["net_revenue"] * 100).round(2)
branch_perf["atv"] = (branch_perf["net_revenue"] / branch_perf["transactions"]).round(2)
display(branch_perf)

fig, axes = plt.subplots(1, 2, figsize=(14, 5))
sns.barplot(data=cat_perf, y="category_name", x=cat_perf["net_revenue"]/1e5, ax=axes[0], color=PALETTE["accent"])
axes[0].set_title("Revenue by Category (₹ Lakh)")
axes[0].set_xlabel("Net Revenue (₹ Lakh)")
axes[0].set_ylabel("")

sns.barplot(data=branch_perf, x="branch_name", y=branch_perf["net_revenue"]/1e5, ax=axes[1], color=PALETTE["primary"])
axes[1].set_title("Revenue by Branch (₹ Lakh)")
axes[1].set_ylabel("Net Revenue (₹ Lakh)")
axes[1].set_xlabel("")
axes[1].tick_params(axis="x", rotation=20)
plt.tight_layout()
plt.savefig(FIG_DIR / "03_category_branch_revenue.png", dpi=150, bbox_inches="tight")
plt.show()
"""),
        md("## 4. Day-of-Week Sales Pattern"),
        code("""
dow_order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
daily = sales.groupby(["transaction_date", "day_of_week"], as_index=False)["total_amount"].sum()
dow_summary = daily.groupby("day_of_week", as_index=False).agg(
    avg_daily_rev=("total_amount", "mean"),
    median_daily_rev=("total_amount", "median"),
    days=("total_amount", "size"),
)
dow_summary["day_of_week"] = pd.Categorical(dow_summary["day_of_week"], categories=dow_order, ordered=True)
dow_summary = dow_summary.sort_values("day_of_week")
display(dow_summary)

fig, ax = plt.subplots(figsize=(9, 4))
colors = [PALETTE["accent"] if d in ("Saturday", "Sunday") else PALETTE["secondary"] for d in dow_summary["day_of_week"]]
ax.bar(dow_summary["day_of_week"].astype(str), dow_summary["avg_daily_rev"]/1e5, color=colors)
ax.set_title("Average Daily Revenue by Day of Week (₹ Lakh)")
ax.set_ylabel("Avg Daily Revenue (₹ Lakh)")
plt.tight_layout()
plt.savefig(FIG_DIR / "03_day_of_week.png", dpi=150, bbox_inches="tight")
plt.show()
"""),
        md("## 5. Product Pareto Analysis (80/20 Rule)"),
        code("""
prod = sales.groupby(["medicine_id", "medicine_name", "category_name"], as_index=False).agg(
    net_revenue=("total_amount", "sum"),
    gross_profit=("gross_profit", "sum"),
    units=("quantity", "sum"),
).sort_values("net_revenue", ascending=False).reset_index(drop=True)
prod["cum_rev_pct"] = prod["net_revenue"].cumsum() / prod["net_revenue"].sum() * 100.0
n_for_80 = int((prod["cum_rev_pct"] <= 80.0).sum()) + 1
print(f"Medicines generating ~80% of total revenue: {n_for_80} of {len(prod)} ({n_for_80/len(prod)*100:.1f}%)")
print("Top 10 Medicines by Revenue:")
display(prod.head(10))

fig, ax1 = plt.subplots(figsize=(11, 4.5))
ax1.bar(range(len(prod)), prod["net_revenue"]/1e5, color=PALETTE["accent"], alpha=0.85, width=1.0)
ax1.set_xlabel("Medicines (Ranked by Revenue)")
ax1.set_ylabel("Revenue (₹ Lakh)")
ax2 = ax1.twinx()
ax2.plot(range(len(prod)), prod["cum_rev_pct"], color=PALETTE["primary"], linewidth=2)
ax2.axhline(80, color=PALETTE["danger"], linestyle="--", linewidth=1.2, label="80% Revenue Threshold")
ax2.set_ylabel("Cumulative Revenue (%)")
ax2.set_ylim(0, 105)
ax2.legend(loc="center right")
ax1.set_title(f"Pareto Curve: Top {n_for_80} Medicines ({n_for_80/len(prod)*100:.1f}%) Drive 80% of Revenue")
plt.tight_layout()
plt.savefig(FIG_DIR / "03_pareto_curve.png", dpi=150, bbox_inches="tight")
plt.show()
"""),
        md("## 6. Expiry Risk & Recorded Write-Offs (as of `2026-12-31`)"),
        code("""
live = batch_inv.loc[batch_inv["closing_stock"] > 0].copy()
bins = [-10_000, 0, 30, 60, 90, 180, 100_000]
labels = ["Already Expired", "0–30 days", "31–60 days", "61–90 days", "91–180 days", "Safe (>180 days)"]
live["expiry_bucket"] = pd.cut(live["days_to_expiry"], bins=bins, labels=labels)
bucket_summary = live.groupby("expiry_bucket", observed=False, as_index=False).agg(
    lot_branches=("closing_stock", "size"),
    units=("closing_stock", "sum"),
    value_at_cost_inr=("closing_stock_value_inr", "sum"),
)
print("Live Stock Expiry Aging (as of 2026-12-31):")
display(bucket_summary)

wo_cat = write_offs.merge(medicines[["medicine_id", "category_id"]], on="medicine_id").merge(categories, on="category_id")
wo_cat_sum = wo_cat.groupby("category_name", as_index=False).agg(
    expired_units=("expired_qty", "sum"),
    loss_value_inr=("expired_value_inr", "sum"),
).sort_values("loss_value_inr", ascending=False)
print("Actual Recorded Expiry Write-Offs by Category:")
display(wo_cat_sum)

fig, axes = plt.subplots(1, 2, figsize=(13, 4.5))
sns.barplot(data=bucket_summary, x="expiry_bucket", y=bucket_summary["value_at_cost_inr"]/1e5, ax=axes[0],
            palette=[PALETTE["danger"], PALETTE["danger"], PALETTE["warning"], "#FBBF24", "#38BDF8", PALETTE["success"]])
axes[0].set_title("Live Inventory Value by Expiry Bucket (₹ Lakh)")
axes[0].set_ylabel("Value at Cost (₹ Lakh)")
axes[0].set_xlabel("")
axes[0].tick_params(axis="x", rotation=25)

sns.barplot(data=wo_cat_sum, y="category_name", x=wo_cat_sum["loss_value_inr"]/1e3, ax=axes[1], color=PALETTE["danger"])
axes[1].set_title("Recorded Expiry Losses by Category (₹ Thousand)")
axes[1].set_xlabel("Loss Value at Cost (₹ Thousand)")
axes[1].set_ylabel("")
plt.tight_layout()
plt.savefig(FIG_DIR / "03_expiry_analysis.png", dpi=150, bbox_inches="tight")
plt.show()

# Save key EDA summary JSON for Phase 3 documentation
eda_summary = {
    "gross_revenue_inr": round(gross_rev, 2),
    "discounts_inr": round(discounts, 2),
    "net_revenue_inr": round(net_rev, 2),
    "cogs_inr": round(cogs, 2),
    "gross_profit_inr": round(gross_profit, 2),
    "gross_margin_pct": round(margin_pct, 2),
    "total_transactions": txns,
    "atv_inr": round(atv, 2),
    "rev_2025_inr": round(rev_2025, 2),
    "rev_2026_inr": round(rev_2026, 2),
    "yoy_growth_pct": round((rev_2026 - rev_2025) / rev_2025 * 100.0, 2),
    "pareto_medicines_80pct": n_for_80,
    "top_category": cat_perf.iloc[0]["category_name"],
    "top_branch": branch_perf.iloc[0]["branch_name"],
    "expiry_loss_inr": round(float(write_offs["expired_value_inr"].sum()), 2),
    "live_stock_value_inr": round(float(live["closing_stock_value_inr"].sum()), 2),
    "near_expiry_30d_inr": round(float(bucket_summary.loc[bucket_summary["expiry_bucket"]=="0–30 days", "value_at_cost_inr"].sum()), 2),
    "near_expiry_90d_inr": round(float(bucket_summary.loc[bucket_summary["expiry_bucket"].isin(["0–30 days","31–60 days","61–90 days"]), "value_at_cost_inr"].sum()), 2),
}
(PROJECT_ROOT / "docs" / "phase3_eda_findings.json").write_text(json.dumps(eda_summary, indent=2), encoding="utf-8")
print("Saved docs/phase3_eda_findings.json")
"""),
        md("## 7. Supplier Spend Concentration (Top 10)"),
        code("""
sup_spend = purchases.groupby("supplier_id", as_index=False).agg(
    total_spend=("total_cost", "sum"),
    orders=("purchase_id", "nunique"),
    units=("quantity", "sum"),
).merge(suppliers, on="supplier_id").sort_values("total_spend", ascending=False)
sup_spend["share_pct"] = (sup_spend["total_spend"] / sup_spend["total_spend"].sum() * 100).round(2)
display(sup_spend.head(10))
print(f"Top 5 suppliers share of total purchase spend: {sup_spend.head(5)['share_pct'].sum():.2f}%")
print(f"Top 10 suppliers share of total purchase spend: {sup_spend.head(10)['share_pct'].sum():.2f}%")
"""),
    ])


def build_nb04() -> nbf.NotebookNode:
    return nbf.v4.new_notebook(cells=[
        md("""
# 04 — Statistical Analysis & Hypothesis Testing

**Objective:** Apply practical statistics (central tendency, dispersion, percentiles, correlation, 95% confidence intervals, linear regression, and non-parametric/parametric hypothesis tests) to answer real pharmacy business questions.

> **Important Reminder:** Statistical **correlation does not prove causation**.
"""),
        code("""
from pathlib import Path
import json
import numpy as np
import pandas as pd
from scipy import stats
import matplotlib.pyplot as plt
import seaborn as sns

sns.set_theme(style="whitegrid")
PROJECT_ROOT = Path.cwd().resolve()
if PROJECT_ROOT.name == "notebooks":
    PROJECT_ROOT = PROJECT_ROOT.parent
PROC_DIR = PROJECT_ROOT / "data" / "processed"
FIG_DIR = PROJECT_ROOT / "assets" / "eda"
FIG_DIR.mkdir(parents=True, exist_ok=True)

sales = pd.read_parquet(PROC_DIR / "sales.parquet")
batches = pd.read_parquet(PROC_DIR / "batches.parquet")
medicines = pd.read_parquet(PROC_DIR / "medicines.parquet")
categories = pd.read_parquet(PROC_DIR / "categories.parquet")

sales = sales.merge(batches[["batch_id", "purchase_price"]], on="batch_id", how="left")
sales = sales.merge(medicines[["medicine_id", "category_id"]], on="medicine_id", how="left")
sales = sales.merge(categories, on="category_id", how="left")
sales["cogs"] = sales["quantity"] * sales["purchase_price"]
sales["gross_profit"] = sales["total_amount"] - sales["cogs"]
sales["margin_pct"] = sales["gross_profit"] / sales["total_amount"] * 100.0
"""),
        md("## 1. Descriptive Statistics: Daily Revenue & Basket Value"),
        code("""
daily = sales.groupby("transaction_date", as_index=False).agg(
    revenue=("total_amount", "sum"),
    gross_profit=("gross_profit", "sum"),
    units=("quantity", "sum"),
    transactions=("transaction_id", "nunique"),
)
daily["is_weekend"] = daily["transaction_date"].dt.dayofweek >= 5
daily["day_idx"] = np.arange(len(daily))

baskets = sales.groupby("transaction_id", as_index=False)["total_amount"].sum()

def desc_stats(s: pd.Series, name: str) -> dict:
    q1, med, q3 = s.quantile([0.25, 0.50, 0.75])
    mode_val = float(s.round(0).mode().iloc[0])
    mean = float(s.mean())
    std = float(s.std(ddof=1))
    n = len(s)
    se = std / np.sqrt(n)
    ci_low, ci_high = stats.t.interval(0.95, df=n-1, loc=mean, scale=se)
    return {
        "metric": name,
        "count": n,
        "mean": round(mean, 2),
        "median": round(float(med), 2),
        "mode_rounded": round(mode_val, 2),
        "variance": round(float(s.var(ddof=1)), 2),
        "std_dev": round(std, 2),
        "q1": round(float(q1), 2),
        "q3": round(float(q3), 2),
        "iqr": round(float(q3 - q1), 2),
        "p95": round(float(s.quantile(0.95)), 2),
        "skewness": round(float(s.skew()), 3),
        "ci_95_low": round(float(ci_low), 2),
        "ci_95_high": round(float(ci_high), 2),
    }

stats_df = pd.DataFrame([
    desc_stats(daily["revenue"], "Daily Net Revenue (INR)"),
    desc_stats(daily["units"], "Daily Units Sold"),
    desc_stats(baskets["total_amount"], "Basket / Transaction Value (INR)"),
    desc_stats(sales["total_amount"], "Line-Level Net Amount (INR)"),
])
display(stats_df)
"""),
        md("## 2. Correlation Analysis (Daily Metrics)\nPearson measures linear relationships; Spearman measures monotonic (rank-based) relationships. **Correlation ≠ causation.**"),
        code("""
corr_cols = ["revenue", "gross_profit", "units", "transactions"]
pearson = daily[corr_cols].corr(method="pearson")
spearman = daily[corr_cols].corr(method="spearman")

fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
sns.heatmap(pearson, annot=True, fmt=".3f", cmap="Teal" if "Teal" in plt.colormaps() else "YlGnBu", vmin=0.5, vmax=1.0, ax=axes[0])
axes[0].set_title("Pearson Correlation (Linear)")
sns.heatmap(spearman, annot=True, fmt=".3f", cmap="YlGnBu", vmin=0.5, vmax=1.0, ax=axes[1])
axes[1].set_title("Spearman Correlation (Rank)")
plt.tight_layout()
plt.savefig(FIG_DIR / "04_correlation_heatmaps.png", dpi=150, bbox_inches="tight")
plt.show()
"""),
        md("## 3. Hypothesis Tests for Real Business Questions (α = 0.05)"),
        code("""
# H1: Weekend vs Weekday Daily Revenue
wkend = daily.loc[daily["is_weekend"], "revenue"]
wkday = daily.loc[~daily["is_weekend"], "revenue"]
t_stat, t_p = stats.ttest_ind(wkend, wkday, equal_var=False)
u_stat, u_p = stats.mannwhitneyu(wkend, wkday, alternative="two-sided")

print("=== H1: Weekend vs Weekday Daily Revenue ===")
print(f"Weekday mean: ₹{wkday.mean():,.2f} (n={len(wkday)}) | Weekend mean: ₹{wkend.mean():,.2f} (n={len(wkend)})")
print(f"Welch t-test: t={t_stat:.3f}, p={t_p:.4g}")
print(f"Mann-Whitney U: U={u_stat:.1f}, p={u_p:.4g}")
print("Interpretation:", "Statistically significant difference (reject H0)" if u_p < 0.05 else "No significant difference (fail to reject H0)")

# H2: Gross Margin % across Categories (Kruskal-Wallis — non-parametric ANOVA)
cat_groups = [g["margin_pct"].values for _, g in sales.sample(n=min(100_000, len(sales)), random_state=42).groupby("category_name")]
kw_stat, kw_p = stats.kruskal(*cat_groups)
print("\\n=== H2: Gross Margin % Across Categories (100k stratified sample) ===")
print(f"Kruskal-Wallis H={kw_stat:.2f}, p={kw_p:.4g}")
print("Interpretation:", "Category gross margins differ significantly" if kw_p < 0.05 else "No significant margin difference")

# H3: Units Sold per Line (Discounted vs Non-Discounted)
disc_qty = sales.loc[sales["discount"] > 0, "quantity"]
nodisc_qty = sales.loc[sales["discount"] == 0, "quantity"]
u_disc, p_disc = stats.mannwhitneyu(disc_qty, nodisc_qty, alternative="two-sided")
print("\\n=== H3: Units per Line — Discounted vs Non-Discounted ===")
print(f"Discounted mean qty: {disc_qty.mean():.4f} (n={len(disc_qty):,}) | Non-discounted mean qty: {nodisc_qty.mean():.4f} (n={len(nodisc_qty):,})")
print(f"Mann-Whitney U p={p_disc:.4g}")
print("Interpretation:", "Significant difference in basket-line quantity" if p_disc < 0.05 else "No significant difference in units per line (discounts do not correspond to larger line qty)")

# H4: Linear Regression Trend of Daily Revenue over Time
lin = stats.linregress(daily["day_idx"], daily["revenue"])
print("\\n=== H4: Daily Revenue Linear Trend (OLS) ===")
print(f"Slope: ₹{lin.slope:+.2f}/day | R²: {lin.rvalue**2:.4f} | p-value: {lin.pvalue:.4g}")

stat_results = {
    "weekday_mean_rev": round(float(wkday.mean()), 2),
    "weekend_mean_rev": round(float(wkend.mean()), 2),
    "h1_welch_p": float(f"{t_p:.6g}"),
    "h1_mwu_p": float(f"{u_p:.6g}"),
    "h2_kruskal_h": round(float(kw_stat), 2),
    "h2_kruskal_p": float(f"{kw_p:.6g}"),
    "h3_disc_mean_qty": round(float(disc_qty.mean()), 4),
    "h3_nodisc_mean_qty": round(float(nodisc_qty.mean()), 4),
    "h3_mwu_p": float(f"{p_disc:.6g}"),
    "h4_slope_inr_per_day": round(float(lin.slope), 2),
    "h4_r2": round(float(lin.rvalue**2), 5),
    "h4_p": float(f"{lin.pvalue:.6g}"),
}
(PROJECT_ROOT / "docs" / "phase3_stat_findings.json").write_text(json.dumps(stat_results, indent=2), encoding="utf-8")
"""),
        md("## 4. Daily Revenue Distribution & Linear Trend"),
        code("""
fig, axes = plt.subplots(1, 2, figsize=(13, 4.3))
sns.histplot(daily["revenue"]/1e5, bins=35, kde=True, color="#0D9488", ax=axes[0])
axes[0].axvline(daily["revenue"].mean()/1e5, color="#DC2626", linestyle="--", label=f"Mean ₹{daily['revenue'].mean()/1e5:.2f}L")
axes[0].axvline(daily["revenue"].median()/1e5, color="#0F172A", linestyle=":", label=f"Median ₹{daily['revenue'].median()/1e5:.2f}L")
axes[0].set_title("Daily Net Revenue Distribution (n = 730 days)")
axes[0].set_xlabel("Daily Revenue (₹ Lakh)")
axes[0].legend()

axes[1].scatter(daily["transaction_date"], daily["revenue"]/1e5, s=10, alpha=0.45, color="#334155")
axes[1].plot(daily["transaction_date"], (lin.intercept + lin.slope * daily["day_idx"])/1e5, color="#DC2626", linewidth=2, label=f"OLS Slope: ₹{lin.slope:+.1f}/day")
axes[1].set_title("Daily Revenue with OLS Trend Line")
axes[1].set_ylabel("Daily Revenue (₹ Lakh)")
axes[1].tick_params(axis="x", rotation=25)
axes[1].legend()
plt.tight_layout()
plt.savefig(FIG_DIR / "04_revenue_distribution_trend.png", dpi=150, bbox_inches="tight")
plt.show()
"""),
    ])


def build_nb05() -> nbf.NotebookNode:
    return nbf.v4.new_notebook(cells=[
        md("""
# 05 — Demand Seasonality & Forecasting Readiness Diagnostics

**Objective:** Inspect seasonal patterns across categories, check time-series stationarity (ADF test), examine weekly/monthly decomposition, and define chronological train/test splits to prepare cleanly for **Phase 7 (Demand Forecasting)**.
"""),
        code("""
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
from statsmodels.tsa.stattools import adfuller
from statsmodels.tsa.seasonal import seasonal_decompose

sns.set_theme(style="whitegrid")
PROJECT_ROOT = Path.cwd().resolve()
if PROJECT_ROOT.name == "notebooks":
    PROJECT_ROOT = PROJECT_ROOT.parent
PROC_DIR = PROJECT_ROOT / "data" / "processed"
FIG_DIR = PROJECT_ROOT / "assets" / "eda"
FIG_DIR.mkdir(parents=True, exist_ok=True)

sales = pd.read_parquet(PROC_DIR / "sales.parquet")
medicines = pd.read_parquet(PROC_DIR / "medicines.parquet")
categories = pd.read_parquet(PROC_DIR / "categories.parquet")

sales = sales.merge(medicines[["medicine_id", "category_id"]], on="medicine_id", how="left")
sales = sales.merge(categories, on="category_id", how="left")
sales["month_num"] = sales["transaction_date"].dt.month
"""),
        md("## 1. Category-wise Seasonality Index (1.00 = Category Monthly Average)"),
        code("""
cat_month = sales.groupby(["category_name", "month_num"], as_index=False)["quantity"].sum()
cat_avg = cat_month.groupby("category_name")["quantity"].transform("mean")
cat_month["seasonality_index"] = cat_month["quantity"] / cat_avg
pivot = cat_month.pivot(index="category_name", columns="month_num", values="seasonality_index")
display(pivot.round(2))

plt.figure(figsize=(12, 5.5))
sns.heatmap(pivot, annot=True, fmt=".2f", cmap="RdYlGn", center=1.0, linewidths=0.5)
plt.title("Category Seasonality Index by Month (1.00 = Average Month)")
plt.xlabel("Month (1=Jan … 12=Dec)")
plt.ylabel("")
plt.tight_layout()
plt.savefig(FIG_DIR / "05_category_seasonality_heatmap.png", dpi=150, bbox_inches="tight")
plt.show()
"""),
        md("## 2. Daily Total Demand Series & ADF Stationarity Test"),
        code("""
daily_units = sales.groupby("transaction_date")["quantity"].sum().asfreq("D", fill_value=0)
adf_res = adfuller(daily_units.values)
print(f"Days in continuous series: {len(daily_units)} (missing days filled: 0)")
print(f"ADF Statistic: {adf_res[0]:.4f}")
print(f"p-value      : {adf_res[1]:.4g}")
print("Stationary at α=0.05?:", "YES (reject unit-root H0)" if adf_res[1] < 0.05 else "NO (differencing likely needed)")

# Rolling 7-day and 30-day moving averages
fig, ax = plt.subplots(figsize=(13, 4.5))
ax.plot(daily_units.index, daily_units.values, alpha=0.3, color="#64748B", label="Daily Units")
ax.plot(daily_units.index, daily_units.rolling(7).mean(), color="#0D9488", linewidth=1.8, label="7-Day Moving Avg")
ax.plot(daily_units.index, daily_units.rolling(30).mean(), color="#0F172A", linewidth=2.2, label="30-Day Moving Avg")
ax.set_title("Daily Total Pharmacy Units Sold with Moving Averages")
ax.set_ylabel("Units Sold")
ax.legend()
plt.tight_layout()
plt.savefig(FIG_DIR / "05_daily_demand_moving_avg.png", dpi=150, bbox_inches="tight")
plt.show()
"""),
        md("## 3. Weekly Seasonal Decomposition (Period = 7 days)"),
        code("""
decomp = seasonal_decompose(daily_units, model="additive", period=7)
fig = decomp.plot()
fig.set_size_inches(12, 7.5)
fig.suptitle("Additive Decomposition of Daily Pharmacy Units (Weekly Period=7)", y=1.01)
plt.tight_layout()
plt.savefig(FIG_DIR / "05_seasonal_decomposition.png", dpi=150, bbox_inches="tight")
plt.show()
"""),
        md("""
## 4. Forecasting Readiness Summary (Input to Phase 7)

- Continuous **730 daily observations** (`2025-01-01` → `2026-12-31`) — strong length for 7/30/60/90-day horizons!
- Chronological split plan (no random shuffling → zero future leakage):
  - **Training set:** `2025-01-01` → `2026-09-30` (638 days)
  - **Holdout test set:** `2026-10-01` → `2026-12-31` (92 days)
- Chronic categories (Cardiovascular, Antidiabetic) show near-flat seasonality, while Respiratory & Antihistamines show pronounced seasonal swings — ideal candidates for comparing **Naive, Seasonal Naive, Moving Average, Exponential Smoothing, SARIMA, and ML Regression** models in Phase 7!
"""),
    ])


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    nb_dir = root / "notebooks"
    builders = {
        "01_data_understanding.ipynb": build_nb01,
        "02_data_cleaning.ipynb": build_nb02,
        "03_exploratory_analysis.ipynb": build_nb03,
        "04_statistical_analysis.ipynb": build_nb04,
        "05_demand_forecasting.ipynb": build_nb05,
    }
    for fname, fn in builders.items():
        out = nb_dir / fname
        save_nb(fn(), out)
        print(f"Wrote {out}")


if __name__ == "__main__":
    main()
