# PharmaIntel — Project Presentation & Data Analyst Interview Guide

## 1. 5-Minute Live Demo Flow

1. **Problem Framing (30s):** Explain the dual pharmacy problem — stockouts lose revenue, expired slow-movers destroy margin. Emphasize synthetic provenance (`medstock` v1.0, 1.13M rows).
2. **Data Quality & ETL (45s):** Open **14. Data Quality** → show `1,138,731` records, `0` conservation diff, retained IQR outliers (never deleted!), and SHA-256 manifest in **13. Data Management**.
3. **Executive Overview (45s):** Show **1. Overview Dashboard** → highlight `₹15.92 Cr` net revenue, `23.71%` batch-level gross margin, `₹36.43 L` live stock, and `₹2.89 L` recorded expiry losses. Change a Branch filter to show instant reactivity!
4. **Analytical Depth (60s):**
   - **4. Expiry & Loss:** Show *potential exposure* vs *actual recorded write-offs* + FEFO queue.
   - **8. Demand & Seasonal:** Show the Category Seasonality Heatmap, ABC-XYZ matrix, and live hypothesis test finding (`Discounts did not lift line qty`, `p = 0.166`).
5. **Predictive & Prescriptive BI (75s):**
   - **9. Demand Forecasting:** Run 30-day Overall forecast → show **ETS (`3.33% WAPE`) vs. Naive (`12.35%`)**.
   - **10. Inventory Optimization:** Open the **What-If Simulator** and drag Lead Time or Service Level to watch Safety Stock, ROP, and the EOQ curve update live!
   - **11. Business Recommendations:** Point to the `[Critical] ₹79.5 K expiring ≤30d` and `[High] 50 expiry-overlap SKUs` alerts.
6. **Delivery (15s):** Export an **Executive Summary PDF** & **Excel workbook** from **12. Reports & Exports**.

---

## 2. Top 5 Interview Q&A Talking Points

**Q1: Why didn't you just delete outliers during data cleaning?**  
> Because extreme sales quantities or bulk purchase orders are often *real business events* (fever outbreaks, bulk replenishments), not data errors. I flagged them using Tukey's IQR rule (`is_outlier = True`) and retained them while quarantining truly invalid rows (negative prices, post-expiry sales, broken FKs) into `data/rejected/` with explicit reasons.

**Q2: How did you avoid double-counting inventory without an inventory table?**  
> I replayed purchases (`+`) and sales (`−`) chronologically per `(branch_id, batch_id)`, wrote off unsold balances on each batch's `expiry_date`, and enforced the conservation invariant `purchased = sold + expired + closing`. Verified difference = `0` across all `1,631,425` purchased units.

**Q3: Why did you report Gross Profit instead of Net Profit?**  
> Because the raw source has batch-level purchase costs and net selling prices, so COGS and Gross Profit are exact — but it has no operating expenses (rent, payroll, utilities, GST/taxes). Reporting a made-up "net profit" would mislead decision-makers.

**Q4: How did you prevent data leakage in forecasting?**  
> Three safeguards: (1) excluded the generator-only `demand_profile` column during ETL and never downloaded `ground_truth_private.json`; (2) used strictly chronological train/test splits; (3) engineered ML Ridge features solely from past lags/rolling means and predicted recursively forward.

**Q5: What surprised you most in the statistical analysis?**  
> Two things! First, pooling Saturday and Sunday showed no significant difference vs. weekdays (`p = 0.867`), because Saturday peaks while Sunday dips — proving why day-of-week granularity matters. Second, ₹19.14 L in discounts showed no significant lift in units per line (`p = 0.166`), flagging a clear pricing policy review opportunity.
