-- =============================================================================
-- PharmaIntel Normalized PostgreSQL Database Schema (3NF + Batch-Level Ledger)
-- Compatible with PostgreSQL 14+
-- Note: Initial source (SujalTiwari1/medstock v1.0) is synthetic academic data.
-- Customer PII (names, phone numbers, prescriptions) is intentionally excluded.
-- =============================================================================

CREATE SCHEMA IF NOT EXISTS pharmaintel;
SET search_path TO pharmaintel, public;

-- 1. Therapeutic Categories
CREATE TABLE IF NOT EXISTS categories (
    category_id     VARCHAR(20)     PRIMARY KEY,
    category_name   VARCHAR(100)    NOT NULL UNIQUE
);

-- 2. Pharmacy Branches (supports single-store or multi-branch deployments)
CREATE TABLE IF NOT EXISTS branches (
    branch_id       VARCHAR(20)     PRIMARY KEY,
    branch_name     VARCHAR(120)    NOT NULL UNIQUE,
    city            VARCHAR(80)     NOT NULL,
    area            VARCHAR(80)     NOT NULL,
    created_at      TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

-- 3. Wholesale Suppliers
CREATE TABLE IF NOT EXISTS suppliers (
    supplier_id     VARCHAR(20)     PRIMARY KEY,
    supplier_name   VARCHAR(150)    NOT NULL UNIQUE,
    city            VARCHAR(80)     NOT NULL,
    created_at      TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

-- 4. Medicines Master (excludes generator-only demand_profile to prevent leakage)
CREATE TABLE IF NOT EXISTS medicines (
    medicine_id         VARCHAR(20)     PRIMARY KEY,
    medicine_name       VARCHAR(200)    NOT NULL,
    medicine_name_norm  VARCHAR(200)    NOT NULL,
    category_id         VARCHAR(20)     NOT NULL REFERENCES categories(category_id),
    manufacturer        VARCHAR(150)    NOT NULL,
    dosage_form         VARCHAR(60)     NOT NULL,
    strength            VARCHAR(60)     NOT NULL,
    base_price          NUMERIC(12, 2)  NOT NULL CHECK (base_price > 0),
    is_outlier          BOOLEAN         NOT NULL DEFAULT FALSE
);

-- 5. Medicine Batches (manufacturing lots; one batch can ship to multiple branches)
CREATE TABLE IF NOT EXISTS medicine_batches (
    batch_id            VARCHAR(30)     PRIMARY KEY,
    medicine_id         VARCHAR(20)     NOT NULL REFERENCES medicines(medicine_id),
    supplier_id         VARCHAR(20)     NOT NULL REFERENCES suppliers(supplier_id),
    manufacture_date    DATE            NOT NULL,
    expiry_date         DATE            NOT NULL,
    initial_quantity    INTEGER         NOT NULL CHECK (initial_quantity > 0),
    purchase_price      NUMERIC(12, 2)  NOT NULL CHECK (purchase_price > 0),
    shelf_life_days     INTEGER         NOT NULL CHECK (shelf_life_days > 0),
    is_outlier          BOOLEAN         NOT NULL DEFAULT FALSE,
    CONSTRAINT chk_batch_dates CHECK (expiry_date > manufacture_date)
);

-- 6. Purchase Transactions (branch-level batch receipts)
CREATE TABLE IF NOT EXISTS purchases (
    purchase_id         VARCHAR(30)     PRIMARY KEY,
    purchase_date       DATE            NOT NULL,
    order_date          DATE            NULL,          -- Optional: only populated if source includes order date
    delivery_date       DATE            NULL,          -- Optional: only populated if source includes delivery date
    branch_id           VARCHAR(20)     NOT NULL REFERENCES branches(branch_id),
    supplier_id         VARCHAR(20)     NOT NULL REFERENCES suppliers(supplier_id),
    medicine_id         VARCHAR(20)     NOT NULL REFERENCES medicines(medicine_id),
    batch_id            VARCHAR(30)     NOT NULL REFERENCES medicine_batches(batch_id),
    quantity            INTEGER         NOT NULL CHECK (quantity > 0),
    unit_purchase_price NUMERIC(12, 2)  NOT NULL CHECK (unit_purchase_price > 0),
    total_cost          NUMERIC(14, 2)  NOT NULL CHECK (total_cost > 0),
    is_outlier          BOOLEAN         NOT NULL DEFAULT FALSE,
    CONSTRAINT chk_purchase_order_delivery CHECK (
        order_date IS NULL OR delivery_date IS NULL OR delivery_date >= order_date
    )
);

-- 7. Sales Transactions (grain: one medicine/batch line within a transaction basket)
CREATE TABLE IF NOT EXISTS sales (
    sale_line_id            BIGSERIAL       PRIMARY KEY,
    transaction_id          VARCHAR(30)     NOT NULL,
    transaction_date        DATE            NOT NULL,
    transaction_timestamp   TIMESTAMPTZ     NULL,      -- Optional: hidden in hourly chart when NULL
    branch_id               VARCHAR(20)     NOT NULL REFERENCES branches(branch_id),
    medicine_id             VARCHAR(20)     NOT NULL REFERENCES medicines(medicine_id),
    batch_id                VARCHAR(30)     NOT NULL REFERENCES medicine_batches(batch_id),
    quantity                INTEGER         NOT NULL CHECK (quantity > 0),
    unit_selling_price      NUMERIC(12, 2)  NOT NULL CHECK (unit_selling_price > 0),
    discount                NUMERIC(12, 2)  NOT NULL DEFAULT 0 CHECK (discount >= 0),
    gross_amount            NUMERIC(14, 2)  NOT NULL CHECK (gross_amount > 0),
    discount_pct            NUMERIC(6, 2)   NOT NULL DEFAULT 0 CHECK (discount_pct >= 0 AND discount_pct < 100),
    total_amount            NUMERIC(14, 2)  NOT NULL CHECK (total_amount > 0),
    is_outlier              BOOLEAN         NOT NULL DEFAULT FALSE,
    CONSTRAINT uq_sales_txn_med_batch UNIQUE (transaction_id, medicine_id, batch_id)
);

-- 8. Inventory Movements Ledger (single source of truth for expiry write-offs & adjustments)
-- Note: Purchases & sales live in their own fact tables; this ledger captures
-- derived write-offs/adjustments and optional opening stock so nothing is double-counted.
CREATE TABLE IF NOT EXISTS inventory_movements (
    movement_id     BIGSERIAL       PRIMARY KEY,
    movement_date   DATE            NOT NULL,
    branch_id       VARCHAR(20)     NOT NULL REFERENCES branches(branch_id),
    medicine_id     VARCHAR(20)     NOT NULL REFERENCES medicines(medicine_id),
    batch_id        VARCHAR(30)     NOT NULL REFERENCES medicine_batches(batch_id),
    movement_type   VARCHAR(30)     NOT NULL CHECK (
                        movement_type IN ('OPENING_STOCK', 'PURCHASE_IN', 'SALE_OUT',
                                          'EXPIRED_WRITEOFF', 'RETURN_IN', 'RETURN_OUT', 'ADJUSTMENT')
                    ),
    quantity_delta  INTEGER         NOT NULL,
    unit_cost_inr   NUMERIC(12, 2)  NOT NULL CHECK (unit_cost_inr >= 0),
    reference_id    VARCHAR(50)     NULL,
    notes           TEXT            NULL
);

-- 9. Batch-Level Stock Snapshots (semi-additive: sum across branches/medicines, NEVER across dates)
CREATE TABLE IF NOT EXISTS stock_snapshots (
    snapshot_id             BIGSERIAL       PRIMARY KEY,
    snapshot_date           DATE            NOT NULL,
    branch_id               VARCHAR(20)     NOT NULL REFERENCES branches(branch_id),
    medicine_id             VARCHAR(20)     NOT NULL REFERENCES medicines(medicine_id),
    batch_id                VARCHAR(30)     NOT NULL REFERENCES medicine_batches(batch_id),
    supplier_id             VARCHAR(20)     NOT NULL REFERENCES suppliers(supplier_id),
    purchased_qty           INTEGER         NOT NULL CHECK (purchased_qty >= 0),
    sold_qty                INTEGER         NOT NULL CHECK (sold_qty >= 0),
    expired_qty             INTEGER         NOT NULL CHECK (expired_qty >= 0),
    closing_stock           INTEGER         NOT NULL CHECK (closing_stock >= 0),
    unit_purchase_price     NUMERIC(12, 2)  NOT NULL CHECK (unit_purchase_price > 0),
    closing_stock_value_inr NUMERIC(14, 2)  NOT NULL CHECK (closing_stock_value_inr >= 0),
    expired_value_inr       NUMERIC(14, 2)  NOT NULL CHECK (expired_value_inr >= 0),
    expiry_date             DATE            NOT NULL,
    days_to_expiry          INTEGER         NOT NULL,
    is_expired              BOOLEAN         NOT NULL DEFAULT FALSE,
    CONSTRAINT uq_snapshot_date_branch_batch UNIQUE (snapshot_date, branch_id, batch_id)
);

-- 10. Returns & Manual Adjustments (empty on initial medstock load; supports user uploads)
CREATE TABLE IF NOT EXISTS returns_adjustments (
    adjustment_id       BIGSERIAL       PRIMARY KEY,
    event_date          DATE            NOT NULL,
    record_type         VARCHAR(30)     NOT NULL CHECK (
                            record_type IN ('SALES_RETURN', 'SUPPLIER_RETURN', 'DAMAGE_WRITEOFF',
                                            'EXPIRY_WRITEOFF', 'STOCK_CORRECTION')
                        ),
    branch_id           VARCHAR(20)     NOT NULL REFERENCES branches(branch_id),
    medicine_id         VARCHAR(20)     NOT NULL REFERENCES medicines(medicine_id),
    batch_id            VARCHAR(30)     NOT NULL REFERENCES medicine_batches(batch_id),
    supplier_id         VARCHAR(20)     NULL REFERENCES suppliers(supplier_id),
    quantity            INTEGER         NOT NULL CHECK (quantity > 0),
    unit_value_inr      NUMERIC(12, 2)  NOT NULL CHECK (unit_value_inr >= 0),
    total_value_inr     NUMERIC(14, 2)  NOT NULL CHECK (total_value_inr >= 0),
    reason              VARCHAR(255)    NULL,
    source_reference    VARCHAR(60)     NULL,
    created_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

-- 11. ETL Import Logs (duplicate-import tracking & audit trail)
CREATE TABLE IF NOT EXISTS import_logs (
    import_id           BIGSERIAL       PRIMARY KEY,
    run_id              VARCHAR(40)     NOT NULL,
    file_name           VARCHAR(200)    NOT NULL,
    sha256_checksum     CHAR(64)        NOT NULL,
    data_source         VARCHAR(200)    NOT NULL,
    is_synthetic_data   BOOLEAN         NOT NULL DEFAULT TRUE,
    rows_total          INTEGER         NOT NULL CHECK (rows_total >= 0),
    rows_valid          INTEGER         NOT NULL CHECK (rows_valid >= 0),
    rows_rejected       INTEGER         NOT NULL CHECK (rows_rejected >= 0),
    status              VARCHAR(20)     NOT NULL CHECK (status IN ('SUCCESS', 'FAILED', 'SKIPPED_DUPLICATE')),
    error_message       TEXT            NULL,
    imported_at         TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

-- 12. Data Quality Reports
CREATE TABLE IF NOT EXISTS data_quality_reports (
    report_id               BIGSERIAL       PRIMARY KEY,
    run_id                  VARCHAR(40)     NOT NULL UNIQUE,
    total_records           INTEGER         NOT NULL,
    valid_records           INTEGER         NOT NULL,
    invalid_records         INTEGER         NOT NULL,
    duplicate_records       INTEGER         NOT NULL,
    missing_values          INTEGER         NOT NULL,
    outliers_flagged        INTEGER         NOT NULL,
    data_completeness_pct   NUMERIC(5, 2)   NOT NULL,
    data_validity_pct       NUMERIC(5, 2)   NOT NULL,
    reconciliation_passed   BOOLEAN         NOT NULL,
    report_json             TEXT            NOT NULL,
    generated_at            TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

-- 13. Demand Forecast Results (populated in Phase 7)
CREATE TABLE IF NOT EXISTS forecast_results (
    forecast_id         BIGSERIAL       PRIMARY KEY,
    run_id              VARCHAR(40)     NOT NULL,
    generated_at        TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    branch_id           VARCHAR(20)     NULL REFERENCES branches(branch_id),
    medicine_id         VARCHAR(20)     NULL REFERENCES medicines(medicine_id),
    scope_level         VARCHAR(20)     NOT NULL CHECK (scope_level IN ('OVERALL', 'CATEGORY', 'BRANCH', 'MEDICINE')),
    horizon_days        INTEGER         NOT NULL CHECK (horizon_days IN (7, 30, 60, 90)),
    forecast_date       DATE            NOT NULL,
    model_name          VARCHAR(60)     NOT NULL,
    predicted_qty       NUMERIC(12, 2)  NOT NULL CHECK (predicted_qty >= 0),
    lower_bound_qty     NUMERIC(12, 2)  NULL,
    upper_bound_qty     NUMERIC(12, 2)  NULL,
    mae                 NUMERIC(12, 4)  NULL,
    rmse                NUMERIC(12, 4)  NULL,
    wape                NUMERIC(8, 4)   NULL,
    mape                NUMERIC(8, 4)   NULL
);
