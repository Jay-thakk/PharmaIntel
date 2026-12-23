# Phase 2 Summary — Reusable ETL Pipeline & Data Quality Report

**Status:** Verified and Ready for Phase 3  
**Run ID:** `20261222T174544Z`  
**Duration:** `17.60 s` (all 1,138,731 records)  
**Source:** `SujalTiwari1/medstock v1.0 (Synthetic)`

## Pipeline Modules Created

- `src/preprocessing/schemas.py` — declarative schemas, primary/foreign keys, validation rules, leakage exclusions
- `src/preprocessing/io_utils.py` — CSV/Excel reader, INR currency parser, multi-format date standardizer, medicine name normalizer, SHA-256 `ImportManifest`
- `src/preprocessing/validators.py` — vectorized validator with explicit row quarantine (`rejection_reason`), IQR outlier flagging (retained, never deleted), and cross-table batch integrity checks
- `src/preprocessing/inventory_replay.py` — vectorized chronological batch-level ledger replay computing closing stock and expired write-offs with exact conservation checks
- `src/preprocessing/etl_pipeline.py` — end-to-end CLI orchestrator writing Parquet outputs, quarantine CSVs, `data_quality_report.json`, and `logs/etl.log`
- `tests/test_etl_pipeline.py` — 13 unit & integration tests (16/16 total tests passing with Phase 1)

## Key Verified Metrics

| Metric | Value |
| --- | ---: |
| Total input records | 1,138,731 |
| Valid records | 1,138,731 (100.00%) |
| Quarantined / invalid records | 0 |
| Duplicate PK records | 0 |
| Missing values | 0 |
| IQR outlier flags (across checked columns, retained) | 129,418 |
| Data completeness | 100.00% |
| Total Net Sales Revenue (24 months) | ₹159,205,192.71 |
| Total Discounts Given | ₹1,914,337.78 |
| Total Purchased Units | 1,631,425 |
| Total Sold Units | 1,582,353 |
| Expired Write-Off Units (829 branch-batch lots) | 3,599 (₹288,921.86 at cost) |
| Closing Live Stock (as of 2026-12-31, 5,500 lots) | 45,473 (₹3,642,946.20 at cost) |
| Inventory Conservation Diff (`purchased - sold - expired - closing`) | **0** |
| Negative Stock / Post-Expiry Sale / Batch Mismatch Events | **0 / 0 / 0** |

## Notable Cleaning & Governance Actions

1. Excluded generator-only column `demand_profile` from `data/processed/medicines.parquet` to prevent analytics/ML leakage.
2. Standardized all monetary columns to numeric `float64` INR and date columns to normalized `datetime64[ns]`.
3. Retained all IQR outliers (flagged with `is_outlier=True`) rather than silently deleting legitimate high-volume pharmacy orders.
4. Verified SHA-256 duplicate-import protection (re-running without `--force` refuses cleanly).
5. Compressed `sales.csv` from **65.33 MB** CSV to **13.64 MB** Parquet (~4.8× reduction).
