# PharmaIntel Database ER Diagram

```mermaid
erDiagram
    CATEGORIES ||--o{ MEDICINES : classifies
    MEDICINES ||--o{ MEDICINE_BATCHES : has_lots
    SUPPLIERS ||--o{ MEDICINE_BATCHES : supplies
    BRANCHES ||--o{ PURCHASES : receives
    SUPPLIERS ||--o{ PURCHASES : fulfills
    MEDICINES ||--o{ PURCHASES : ordered_item
    MEDICINE_BATCHES ||--o{ PURCHASES : delivered_lot
    BRANCHES ||--o{ SALES : sells_at
    MEDICINES ||--o{ SALES : sold_item
    MEDICINE_BATCHES ||--o{ SALES : dispensed_lot
    BRANCHES ||--o{ STOCK_SNAPSHOTS : holds_stock
    MEDICINE_BATCHES ||--o{ STOCK_SNAPSHOTS : tracked_lot
    MEDICINES ||--o{ STOCK_SNAPSHOTS : tracked_med
    SUPPLIERS ||--o{ STOCK_SNAPSHOTS : origin_supplier
    BRANCHES ||--o{ INVENTORY_MOVEMENTS : logs
    MEDICINE_BATCHES ||--o{ INVENTORY_MOVEMENTS : adjusts_lot
    MEDICINES ||--o{ INVENTORY_MOVEMENTS : adjusts_med
    BRANCHES ||--o{ RETURNS_ADJUSTMENTS : records
    MEDICINE_BATCHES ||--o{ RETURNS_ADJUSTMENTS : affects_lot
    MEDICINES ||--o{ RETURNS_ADJUSTMENTS : affects_med
    BRANCHES ||--o{ FORECAST_RESULTS : scoped_branch
    MEDICINES ||--o{ FORECAST_RESULTS : scoped_med

    CATEGORIES {
        varchar category_id PK
        varchar category_name UK
    }
    BRANCHES {
        varchar branch_id PK
        varchar branch_name UK
        varchar city
        varchar area
    }
    SUPPLIERS {
        varchar supplier_id PK
        varchar supplier_name UK
        varchar city
    }
    MEDICINES {
        varchar medicine_id PK
        varchar medicine_name
        varchar medicine_name_norm
        varchar category_id FK
        varchar manufacturer
        varchar dosage_form
        varchar strength
        numeric base_price
    }
    MEDICINE_BATCHES {
        varchar batch_id PK
        varchar medicine_id FK
        varchar supplier_id FK
        date manufacture_date
        date expiry_date
        int initial_quantity
        numeric purchase_price
        int shelf_life_days
    }
    PURCHASES {
        varchar purchase_id PK
        date purchase_date
        date order_date
        date delivery_date
        varchar branch_id FK
        varchar supplier_id FK
        varchar medicine_id FK
        varchar batch_id FK
        int quantity
        numeric unit_purchase_price
        numeric total_cost
    }
    SALES {
        bigint sale_line_id PK
        varchar transaction_id
        date transaction_date
        timestamptz transaction_timestamp
        varchar branch_id FK
        varchar medicine_id FK
        varchar batch_id FK
        int quantity
        numeric unit_selling_price
        numeric discount
        numeric gross_amount
        numeric total_amount
    }
    STOCK_SNAPSHOTS {
        bigint snapshot_id PK
        date snapshot_date
        varchar branch_id FK
        varchar medicine_id FK
        varchar batch_id FK
        int purchased_qty
        int sold_qty
        int expired_qty
        int closing_stock
        numeric closing_stock_value_inr
    }
    INVENTORY_MOVEMENTS {
        bigint movement_id PK
        date movement_date
        varchar branch_id FK
        varchar medicine_id FK
        varchar batch_id FK
        varchar movement_type
        int quantity_delta
        numeric unit_cost_inr
    }
    RETURNS_ADJUSTMENTS {
        bigint adjustment_id PK
        date event_date
        varchar record_type
        varchar branch_id FK
        varchar medicine_id FK
        varchar batch_id FK
        int quantity
        numeric total_value_inr
    }
    IMPORT_LOGS {
        bigint import_id PK
        varchar run_id
        varchar file_name
        char sha256_checksum
        varchar status
    }
    DATA_QUALITY_REPORTS {
        bigint report_id PK
        varchar run_id UK
        int total_records
        int valid_records
        int invalid_records
        numeric data_completeness_pct
    }
    FORECAST_RESULTS {
        bigint forecast_id PK
        varchar run_id
        varchar scope_level
        int horizon_days
        date forecast_date
        varchar model_name
        numeric predicted_qty
    }
```
