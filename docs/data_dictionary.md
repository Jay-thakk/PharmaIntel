# PharmaIntel Data Dictionary — Initial Source (`SujalTiwari1/medstock` v1.0)

> **Data Provenance Notice:** All initial datasets in `data/raw/medstock/` are **synthetically generated** from the frozen v1.0 academic repository [SujalTiwari1/medstock](https://github.com/SujalTiwari1/medstock) (random seed `42`, covering `2025-01-01` through `2026-12-31`, currency `INR`). They **do not** represent genuine pharmacy business transactions.

## 1. Raw Dataset Inventory & Checksums

| File | Rows | Columns | Size (Bytes) | Null Cells | Exact Dupes | Completeness | SHA-256 (prefix) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `categories.csv` | 10 | 2 | 228 | 0 | 0 | 100.00% | `f30bebb1c3db7fdb...` |
| `branches.csv` | 5 | 4 | 212 | 0 | 0 | 100.00% | `86b3a16b7c4133ec...` |
| `suppliers.csv` | 30 | 3 | 1,157 | 0 | 0 | 100.00% | `e862e47ffdb0cc34...` |
| `medicines.csv` | 500 | 8 | 47,525 | 0 | 0 | 100.00% | `bb5ca8b12ad3338c...` |
| `batches.csv` | 35,477 | 7 | 1,963,024 | 0 | 0 | 100.00% | `a00908c5f361417d...` |
| `purchases.csv` | 80,363 | 9 | 5,381,125 | 0 | 0 | 100.00% | `e0edec8e34c0979d...` |
| `sales.csv` | 1,022,346 | 9 | 65,333,938 | 0 | 0 | 100.00% | `3245503ec867fa62...` |
| **Total** | **1,138,731** | — | **72,727,209** | **0** | **0** | **100.00%** | Full hashes in `docs/phase1_raw_profile.json` |

All raw files remain immutable under `data/raw/medstock/`. Cleaned datasets will be written separately to `data/processed/`, and any invalid/quarantined rows to `data/rejected/`.

---

## 2. Entity Relationships

```text
categories (1) ─── (*) medicines (1) ─── (*) batches (*) ─── (1) suppliers
branches   (1) ─── (*) purchases (*) ─── (1) batches   (also carries supplier_id, medicine_id)
branches   (1) ─── (*) sales     (*) ─── (1) batches   (also carries medicine_id)
```

Key structural notes discovered during repository inspection:

- A manufacturing lot (`batch_id`) belongs to one `medicine_id` and one `supplier_id`, and may be distributed across multiple branches (one `purchases.csv` row per receiving branch).
- `sales.csv` grain is **one medicine/batch line within a transaction** (`transaction_id` repeats for multi-item baskets, and if a sale is fulfilled from two batches via FEFO, it emits two rows with the same `transaction_id` and `medicine_id`).
- There is **no pre-built inventory table** in the raw source. Current stock and expiry write-offs must be reconstructed via a chronological ledger per `(branch_id, batch_id)`: `opening + purchases - sales - expired_write_offs`.

---

## 3. Table-by-Table Column Dictionary

### 3.1 `categories.csv` (10 rows)
Grain: one row per therapeutic medicine category.

| Column | Raw Dtype | Key | Nulls | Unique | Description / Range |
| --- | --- | --- | ---: | ---: | --- |
| `category_id` | object (str) | PK | 0 | 10 | Category code (`CAT001`–`CAT010`) |
| `category_name` | object (str) | Unique | 0 | 10 | Therapeutic category (e.g., Analgesics, Antibiotics, Vitamins) |

### 3.2 `branches.csv` (5 rows)
Grain: one row per pharmacy branch.

| Column | Raw Dtype | Key | Nulls | Unique | Description / Range |
| --- | --- | --- | ---: | ---: | --- |
| `branch_id` | object (str) | PK | 0 | 5 | Branch identifier (`BR001`–`BR005`) |
| `branch_name` | object (str) | Unique | 0 | 5 | Display name (e.g., `MedStock Central`) |
| `city` | object (str) | — | 0 | 1 | City (`Mumbai` for all 5 branches) |
| `area` | object (str) | Unique | 0 | 5 | Locality (`Andheri`, `Bandra`, `Borivali`, `Chembur`, `Dadar`) |

### 3.3 `suppliers.csv` (30 rows)
Grain: one row per wholesale supplier.

| Column | Raw Dtype | Key | Nulls | Unique | Description / Range |
| --- | --- | --- | ---: | ---: | --- |
| `supplier_id` | object (str) | PK | 0 | 30 | Supplier identifier (`SUP001`–`SUP030`) |
| `supplier_name` | object (str) | Unique | 0 | 30 | Fictional supplier name |
| `city` | object (str) | — | 0 | 9 | Supplier city (Mumbai, Thane, Navi Mumbai, Pune, etc.) |

### 3.4 `medicines.csv` (500 rows)
Grain: one row per medicine SKU.

| Column | Raw Dtype | Key | Nulls | Unique | Description / Range |
| --- | --- | --- | ---: | ---: | --- |
| `medicine_id` | object (str) | PK | 0 | 500 | Medicine identifier (`MED001`–`MED500`) |
| `medicine_name` | object (str) | Unique | 0 | 500 | Medicine name with strength/form (e.g., `Paracetamol 500mg`) |
| `category_id` | object (str) | FK → `categories` | 0 | 10 | Therapeutic category |
| `manufacturer` | object (str) | — | 0 | 26 | Fictional manufacturer name |
| `dosage_form` | object (str) | — | 0 | 11 | Form (`Tablet`, `Capsule`, `Suspension`, etc.) |
| `strength` | object (str) | — | 0 | 47 | Dosage strength (`500mg`, `250mg/5ml`, etc.) |
| `base_price` | float64 | — | 0 | 483 | Reference retail price in INR (`7.21` to `481.85`, mean `105.40`) |
| `demand_profile` | object (str) | **Generator-only** | 0 | 3 | Internal generator label (`HIGH`/`MEDIUM`/`LOW`). **Excluded from ML/analytics features to avoid data leakage.** |

### 3.5 `batches.csv` (35,477 rows)
Grain: one row per manufacturing lot (`batch_id`).

| Column | Raw Dtype | Key | Nulls | Unique | Description / Range |
| --- | --- | --- | ---: | ---: | --- |
| `batch_id` | object (str) | PK | 0 | 35,477 | Batch/lot identifier (`BAT000001`–`BAT035477`) |
| `medicine_id` | object (str) | FK → `medicines` | 0 | 500 | Medicine in this lot |
| `supplier_id` | object (str) | FK → `suppliers` | 0 | 30 | Supplier delivering this lot |
| `manufacture_date` | object (date) | — | 0 | 1,749 | `2022-01-21` to `2026-12-15` (0 invalid dates) |
| `expiry_date` | object (date) | — | 0 | 1,759 | `2025-01-21` to `2029-12-15` (0 invalid dates) |
| `initial_quantity` | int64 | — | 0 | 404 | Total units received across branches (`14` to `3,491`, mean `45.99`) |
| `purchase_price` | float64 | — | 0 | 14,586 | Unit purchase cost in INR (`4.66` to `406.02`, mean `75.96`) |

### 3.6 `purchases.csv` (80,363 rows)
Grain: one row per batch receipt delivered to a branch.

| Column | Raw Dtype | Key | Nulls | Unique | Description / Range |
| --- | --- | --- | ---: | ---: | --- |
| `purchase_id` | object (str) | PK | 0 | 80,363 | Purchase receipt identifier (`PUR000001`–`PUR080363`) |
| `purchase_date` | object (date) | — | 0 | 728 | Receipt/arrival date (`2025-01-01` to `2026-12-31`, 0 invalid) |
| `branch_id` | object (str) | FK → `branches` | 0 | 5 | Receiving branch |
| `supplier_id` | object (str) | FK → `suppliers` | 0 | 30 | Supplying vendor (must match `batches.supplier_id`) |
| `medicine_id` | object (str) | FK → `medicines` | 0 | 500 | Purchased medicine (must match `batches.medicine_id`) |
| `batch_id` | object (str) | FK → `batches` | 0 | 35,477 | Batch received |
| `quantity` | int64 | — | 0 | 255 | Units received at this branch (`1` to `765`, mean `20.30`) |
| `unit_purchase_price` | float64 | — | 0 | 14,586 | Unit purchase price in INR (`4.66` to `406.02`, mean `77.48`) |
| `total_cost` | float64 | — | 0 | 47,239 | Line cost in INR (`13.71` to `65,468.70`, mean `1,560.28`) |

### 3.7 `sales.csv` (1,022,346 rows)
Grain: one row per medicine/batch line inside a sale transaction.

| Column | Raw Dtype | Key | Nulls | Unique | Description / Range |
| --- | --- | --- | ---: | ---: | --- |
| `transaction_id` | object (str) | Composite line key | 0 | 613,027 | Basket/receipt ID (`TXN...`); repeats across lines in basket |
| `transaction_date` | object (date) | — | 0 | 730 | Sale date (`2025-01-01` to `2026-12-31`, no time-of-day) |
| `branch_id` | object (str) | FK → `branches` | 0 | 5 | Selling branch |
| `medicine_id` | object (str) | FK → `medicines` | 0 | 500 | Medicine sold |
| `batch_id` | object (str) | FK → `batches` | 0 | 35,315 | Specific batch dispensed (162 batches have zero sales) |
| `quantity` | int64 | — | 0 | 9 | Units sold on this line (`1` to `9`, mean `1.55`) |
| `unit_selling_price` | float64 | — | 0 | 8,886 | Gross unit selling price in INR (`7.01` to `493.08`, mean `98.42`) |
| `discount` | float64 | — | 0 | 6,903 | **Absolute INR discount per line** (`0.00` to `423.05`; 899,793 lines = 0) |
| `total_amount` | float64 | — | 0 | 36,895 | Net line revenue in INR (`5.98` to `3,760.40`, mean `155.73`) |

---

## 4. Available vs. Missing Fields (Gap Analysis)

| Requirement Area | Required Field / Table | Present in `medstock`? | PharmaIntel Design Decision |
| --- | --- | --- | --- |
| Hourly sales analysis | `transaction_timestamp` (time of day) | **No** (date only) | Hide/disable hourly chart unless uploaded dataset contains timestamps. |
| Delivery lead time & OTD | `order_date` and `delivery_date` | **No** (`purchase_date` = receipt date) | Do not fabricate lead times from `medstock`. Calculate only when both dates are present in user uploads. |
| Sales returns & supplier returns | `returns` / `adjustments` table | **No** | Schema includes `returns_adjustments` table; starts empty for initial load and supports manual/CSV uploads. |
| Net profit | Operating expenses, taxes, rent, payroll | **No** | Report **Gross Revenue, Discounts, Net Sales Revenue, COGS, Gross Profit, Gross Profit Margin**, and recorded expiry write-offs. Never claim Net Profit without OpEx/tax inputs. |
| Inventory on-hand | `stock_snapshots` / `inventory_movements` | **No** (must be derived) | Reconstruct chronologically per `(branch_id, batch_id)` from purchases (+), sales (−), and batch expiries (−) without double counting. |
| Customer PII / prescriptions | Customer names, phone numbers, Rx data | **No** (by design) | Explicitly excluded for privacy and compliance. |
| Generator leakage columns | `medicines.demand_profile`, `ground_truth_private.json` | Present (academic ground truth) | Never load `ground_truth_private.json`; exclude `demand_profile` from predictive features and analytics classifications. |

---

## 5. Reference Generator Notes

- `data/raw/medstock_metadata/generation_metadata.json`, `quality_report.json`, and `warehouse_validation.json` are stored strictly for provenance audit.
- `ground_truth_private.json` was **intentionally not downloaded** to prevent any accidental leakage into analytics or forecasting.
