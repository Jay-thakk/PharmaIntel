-- =============================================================================
-- PharmaIntel Performance Indexes (PostgreSQL)
-- Targeted at analytical range scans, joins, expiry aging, and basket lookups.
-- =============================================================================

SET search_path TO pharmaintel, public;

-- Sales fact table (largest table: ~1.02M+ rows)
CREATE INDEX IF NOT EXISTS idx_sales_date              ON sales (transaction_date);
CREATE INDEX IF NOT EXISTS idx_sales_branch_date       ON sales (branch_id, transaction_date);
CREATE INDEX IF NOT EXISTS idx_sales_medicine_date     ON sales (medicine_id, transaction_date);
CREATE INDEX IF NOT EXISTS idx_sales_batch             ON sales (batch_id);
CREATE INDEX IF NOT EXISTS idx_sales_txn               ON sales (transaction_id);

-- Purchases fact table
CREATE INDEX IF NOT EXISTS idx_purchases_date          ON purchases (purchase_date);
CREATE INDEX IF NOT EXISTS idx_purchases_branch_date   ON purchases (branch_id, purchase_date);
CREATE INDEX IF NOT EXISTS idx_purchases_supplier_date ON purchases (supplier_id, purchase_date);
CREATE INDEX IF NOT EXISTS idx_purchases_medicine      ON purchases (medicine_id);
CREATE INDEX IF NOT EXISTS idx_purchases_batch         ON purchases (batch_id);

-- Medicine Batches & Expiry monitoring
CREATE INDEX IF NOT EXISTS idx_batches_expiry          ON medicine_batches (expiry_date);
CREATE INDEX IF NOT EXISTS idx_batches_medicine        ON medicine_batches (medicine_id);
CREATE INDEX IF NOT EXISTS idx_batches_supplier        ON medicine_batches (supplier_id);

-- Medicines
CREATE INDEX IF NOT EXISTS idx_medicines_category      ON medicines (category_id);
CREATE INDEX IF NOT EXISTS idx_medicines_norm_name     ON medicines (medicine_name_norm);

-- Stock Snapshots
CREATE INDEX IF NOT EXISTS idx_snapshots_date_branch   ON stock_snapshots (snapshot_date, branch_id);
CREATE INDEX IF NOT EXISTS idx_snapshots_expiry        ON stock_snapshots (days_to_expiry) WHERE closing_stock > 0;
CREATE INDEX IF NOT EXISTS idx_snapshots_medicine      ON stock_snapshots (medicine_id);

-- Inventory Movements & Audit
CREATE INDEX IF NOT EXISTS idx_movements_branch_batch  ON inventory_movements (branch_id, batch_id);
CREATE INDEX IF NOT EXISTS idx_movements_type_date     ON inventory_movements (movement_type, movement_date);
CREATE INDEX IF NOT EXISTS idx_import_logs_checksum    ON import_logs (sha256_checksum);
CREATE INDEX IF NOT EXISTS idx_forecast_scope_horizon  ON forecast_results (scope_level, horizon_days, forecast_date);
