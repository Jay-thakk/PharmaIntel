-- =============================================================================
-- PharmaIntel Analytical SQL Views (PostgreSQL)
-- Provides reusable, consistent business metric definitions across dashboards.
-- =============================================================================

SET search_path TO pharmaintel, public;

-- 1. Enriched sales with batch-level purchase cost, COGS & gross profit
CREATE OR REPLACE VIEW v_sales_enriched AS
SELECT
    s.sale_line_id,
    s.transaction_id,
    s.transaction_date,
    EXTRACT(YEAR FROM s.transaction_date)::INT          AS sale_year,
    EXTRACT(MONTH FROM s.transaction_date)::INT         AS sale_month,
    TO_CHAR(s.transaction_date, 'YYYY-MM')              AS year_month,
    s.branch_id,
    b.branch_name,
    b.area                                              AS branch_area,
    s.medicine_id,
    m.medicine_name,
    c.category_id,
    c.category_name,
    s.batch_id,
    mb.supplier_id,
    mb.expiry_date,
    s.quantity,
    s.unit_selling_price,
    mb.purchase_price                                   AS unit_purchase_price,
    s.gross_amount,
    s.discount,
    s.total_amount                                      AS net_revenue,
    ROUND((s.quantity * mb.purchase_price)::NUMERIC, 2) AS cogs,
    ROUND((s.total_amount - (s.quantity * mb.purchase_price))::NUMERIC, 2) AS gross_profit
FROM sales s
JOIN medicine_batches mb ON mb.batch_id = s.batch_id
JOIN medicines m         ON m.medicine_id = s.medicine_id
JOIN categories c        ON c.category_id = m.category_id
JOIN branches b          ON b.branch_id = s.branch_id;

-- 2. Monthly financial & sales performance
CREATE OR REPLACE VIEW v_monthly_performance AS
SELECT
    year_month,
    COUNT(DISTINCT transaction_id)                      AS transactions,
    COUNT(*)                                            AS sales_lines,
    SUM(quantity)                                       AS units_sold,
    ROUND(SUM(gross_amount)::NUMERIC, 2)                AS gross_revenue,
    ROUND(SUM(discount)::NUMERIC, 2)                    AS total_discounts,
    ROUND(SUM(net_revenue)::NUMERIC, 2)                 AS net_revenue,
    ROUND(SUM(cogs)::NUMERIC, 2)                        AS cogs,
    ROUND(SUM(gross_profit)::NUMERIC, 2)                AS gross_profit,
    ROUND(100.0 * SUM(gross_profit) / NULLIF(SUM(net_revenue), 0), 2) AS gross_margin_pct
FROM v_sales_enriched
GROUP BY year_month
ORDER BY year_month;

-- 3. Branch-wise performance summary
CREATE OR REPLACE VIEW v_branch_performance AS
SELECT
    branch_id,
    branch_name,
    branch_area,
    COUNT(DISTINCT transaction_id)                      AS transactions,
    SUM(quantity)                                       AS units_sold,
    ROUND(SUM(net_revenue)::NUMERIC, 2)                 AS net_revenue,
    ROUND(SUM(cogs)::NUMERIC, 2)                        AS cogs,
    ROUND(SUM(gross_profit)::NUMERIC, 2)                AS gross_profit,
    ROUND(100.0 * SUM(gross_profit) / NULLIF(SUM(net_revenue), 0), 2) AS gross_margin_pct,
    ROUND(SUM(net_revenue) / NULLIF(COUNT(DISTINCT transaction_id), 0), 2) AS avg_transaction_value
FROM v_sales_enriched
GROUP BY branch_id, branch_name, branch_area
ORDER BY net_revenue DESC;

-- 4. Category-wise profitability summary
CREATE OR REPLACE VIEW v_category_performance AS
SELECT
    category_id,
    category_name,
    COUNT(DISTINCT medicine_id)                         AS active_medicines,
    SUM(quantity)                                       AS units_sold,
    ROUND(SUM(net_revenue)::NUMERIC, 2)                 AS net_revenue,
    ROUND(SUM(gross_profit)::NUMERIC, 2)                AS gross_profit,
    ROUND(100.0 * SUM(gross_profit) / NULLIF(SUM(net_revenue), 0), 2) AS gross_margin_pct
FROM v_sales_enriched
GROUP BY category_id, category_name
ORDER BY net_revenue DESC;

-- 5. Latest live batch-level expiry risk view (FEFO prioritized)
CREATE OR REPLACE VIEW v_expiry_risk_batches AS
WITH latest_date AS (
    SELECT MAX(snapshot_date) AS max_date FROM stock_snapshots
)
SELECT
    ss.snapshot_date,
    ss.branch_id,
    b.branch_name,
    ss.medicine_id,
    m.medicine_name,
    c.category_name,
    ss.batch_id,
    ss.supplier_id,
    sup.supplier_name,
    ss.expiry_date,
    ss.days_to_expiry,
    ss.closing_stock,
    ss.unit_purchase_price,
    ss.closing_stock_value_inr                          AS value_at_risk_inr,
    CASE
        WHEN ss.days_to_expiry <= 0   THEN 'Already Expired'
        WHEN ss.days_to_expiry <= 30  THEN 'Expiring 0-30 Days'
        WHEN ss.days_to_expiry <= 60  THEN 'Expiring 31-60 Days'
        WHEN ss.days_to_expiry <= 90  THEN 'Expiring 61-90 Days'
        WHEN ss.days_to_expiry <= 180 THEN 'Expiring 91-180 Days'
        ELSE 'Safe (>180 Days)'
    END                                                 AS expiry_risk_status
FROM stock_snapshots ss
JOIN latest_date ld ON ss.snapshot_date = ld.max_date
JOIN branches b     ON b.branch_id = ss.branch_id
JOIN medicines m    ON m.medicine_id = ss.medicine_id
JOIN categories c   ON c.category_id = m.category_id
JOIN suppliers sup  ON sup.supplier_id = ss.supplier_id
WHERE ss.closing_stock > 0
ORDER BY ss.days_to_expiry ASC, ss.closing_stock_value_inr DESC;

-- 6. Supplier purchase spend summary
CREATE OR REPLACE VIEW v_supplier_summary AS
SELECT
    p.supplier_id,
    sup.supplier_name,
    sup.city                                            AS supplier_city,
    COUNT(DISTINCT p.purchase_id)                       AS purchase_receipts,
    COUNT(DISTINCT p.batch_id)                          AS batches_supplied,
    COUNT(DISTINCT p.medicine_id)                       AS unique_medicines,
    SUM(p.quantity)                                     AS total_units_purchased,
    ROUND(SUM(p.total_cost)::NUMERIC, 2)                AS total_spend_inr,
    ROUND(AVG(p.unit_purchase_price)::NUMERIC, 2)       AS avg_unit_cost_inr
FROM purchases p
JOIN suppliers sup ON sup.supplier_id = p.supplier_id
GROUP BY p.supplier_id, sup.supplier_name, sup.city
ORDER BY total_spend_inr DESC;
