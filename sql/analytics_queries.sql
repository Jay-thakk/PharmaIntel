-- =============================================================================
-- PharmaIntel Analytical Queries (CTEs, Window Functions, Joins & Aggregations)
-- Designed for PostgreSQL portfolio demonstration and SQL analytics interviews.
-- =============================================================================

SET search_path TO pharmaintel, public;

-- Q1: Month-over-Month (MoM) Revenue Growth using LAG() Window Function
WITH monthly AS (
    SELECT
        year_month,
        net_revenue,
        gross_profit,
        gross_margin_pct
    FROM v_monthly_performance
)
SELECT
    year_month,
    net_revenue,
    LAG(net_revenue) OVER (ORDER BY year_month) AS prev_month_revenue,
    ROUND(
        100.0 * (net_revenue - LAG(net_revenue) OVER (ORDER BY year_month))
        / NULLIF(LAG(net_revenue) OVER (ORDER BY year_month), 0),
        2
    ) AS mom_growth_pct,
    gross_profit,
    gross_margin_pct
FROM monthly
ORDER BY year_month;

-- Q2: Product Pareto (80/20) Classification using Cumulative SUM() Window Function
WITH product_rev AS (
    SELECT
        medicine_id,
        medicine_name,
        category_name,
        ROUND(SUM(net_revenue)::NUMERIC, 2) AS net_revenue,
        ROUND(SUM(gross_profit)::NUMERIC, 2) AS gross_profit
    FROM v_sales_enriched
    GROUP BY medicine_id, medicine_name, category_name
),
ranked AS (
    SELECT
        *,
        RANK() OVER (ORDER BY net_revenue DESC) AS rev_rank,
        ROUND(
            100.0 * SUM(net_revenue) OVER (ORDER BY net_revenue DESC ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
            / NULLIF(SUM(net_revenue) OVER (), 0),
            2
        ) AS cum_rev_pct
    FROM product_rev
)
SELECT
    rev_rank,
    medicine_id,
    medicine_name,
    category_name,
    net_revenue,
    gross_profit,
    cum_rev_pct,
    CASE
        WHEN cum_rev_pct <= 80.0 THEN 'A (Top ~80% Revenue)'
        WHEN cum_rev_pct <= 95.0 THEN 'B (Next ~15% Revenue)'
        ELSE 'C (Bottom ~5% Revenue)'
    END AS abc_class
FROM ranked
ORDER BY rev_rank;

-- Q3: Top 3 Medicines per Branch by Gross Profit (PARTITION BY + ROW_NUMBER)
WITH branch_med AS (
    SELECT
        branch_id,
        branch_name,
        medicine_id,
        medicine_name,
        ROUND(SUM(net_revenue)::NUMERIC, 2)  AS net_revenue,
        ROUND(SUM(gross_profit)::NUMERIC, 2) AS gross_profit
    FROM v_sales_enriched
    GROUP BY branch_id, branch_name, medicine_id, medicine_name
),
scored AS (
    SELECT
        *,
        ROW_NUMBER() OVER (PARTITION BY branch_id ORDER BY gross_profit DESC) AS rn
    FROM branch_med
)
SELECT branch_name, rn AS rank_in_branch, medicine_name, net_revenue, gross_profit
FROM scored
WHERE rn <= 3
ORDER BY branch_name, rn;

-- Q4: FEFO (First Expiry, First Out) Rotation Priority Queue (Within 90 Days)
SELECT
    branch_name,
    medicine_name,
    batch_id,
    supplier_name,
    expiry_date,
    days_to_expiry,
    closing_stock,
    value_at_risk_inr,
    expiry_risk_status
FROM v_expiry_risk_batches
WHERE days_to_expiry BETWEEN 1 AND 90
ORDER BY days_to_expiry ASC, value_at_risk_inr DESC
LIMIT 50;

-- Q5: Supplier Concentration Risk (% Share & Cumulative Share)
WITH sup AS (
    SELECT
        supplier_id,
        supplier_name,
        total_spend_inr,
        RANK() OVER (ORDER BY total_spend_inr DESC) AS spend_rank,
        ROUND(100.0 * total_spend_inr / NULLIF(SUM(total_spend_inr) OVER (), 0), 2) AS spend_share_pct,
        ROUND(
            100.0 * SUM(total_spend_inr) OVER (ORDER BY total_spend_inr DESC ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
            / NULLIF(SUM(total_spend_inr) OVER (), 0),
            2
        ) AS cum_spend_pct
    FROM v_supplier_summary
)
SELECT * FROM sup ORDER BY spend_rank;

-- Q6: Inventory Conservation Reconciliation Check
SELECT
    snapshot_date,
    SUM(purchased_qty) AS total_purchased,
    SUM(sold_qty)      AS total_sold,
    SUM(expired_qty)   AS total_expired,
    SUM(closing_stock) AS total_closing,
    SUM(purchased_qty) - (SUM(sold_qty) + SUM(expired_qty) + SUM(closing_stock)) AS conservation_diff
FROM stock_snapshots
GROUP BY snapshot_date
ORDER BY snapshot_date DESC;
