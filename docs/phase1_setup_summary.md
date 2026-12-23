# Phase 1 Summary — Project Setup, Dataset Acquisition & Data Understanding

**Status:** Verified and Ready for Phase 2  
**Date:** 2026-12-22

## Environment Verification

- **OS:** Windows (PowerShell 5.1)
- **Git:** `2.53.0.windows.2` (initialized local repo on branch `main`)
- **Python:** `3.14.2` inside project virtual environment `.venv/`
- **Package Manager:** `uv 0.12.1` (all 139 dependencies from `requirements.txt` resolved and installed cleanly)
- **Key Installed Versions:** `numpy 2.5.5`, `pandas 2.3.3`, `SQLAlchemy 2.1.10`, `psycopg2-binary 2.9.13`, `streamlit 1.69.0`, `plotly 6.9.0`, `matplotlib 3.11.2`, `seaborn 0.13.2`, `scipy 1.18.1`, `scikit-learn 1.10.0`, `statsmodels 0.15.0`, `openpyxl 3.1.5`, `reportlab 4.5.1`, `pytest 9.2.0`
- **Database Note (Disclosure):** PostgreSQL (`psql`/`postgres`) and Docker Desktop are **not currently installed** in this environment. For Phase 4, SQLAlchemy is designed to target PostgreSQL via environment variables (`.env`), with Docker Compose configuration provided and an optional SQLite fallback for local testing until PostgreSQL/Docker is installed.

## Files Created in Phase 1

- Project directory scaffold (`pages/`, `src/*`, `data/raw|processed|rejected`, `notebooks/`, `sql/`, `tests/`, `assets/`, `docs/`, `models/`, `.streamlit/`)
- `.streamlit/config.toml` — PharmaIntel theme palette (`#0F172A`, `#0D9488`, `#F8FAFC`, `#FFFFFF`) and upload settings
- `.env.example` — environment-variable template for database credentials and paths
- `.gitignore` — protects `.env`, local DBs, venv, generated artifacts, and caches
- `requirements.txt` — mutually compatible dependency ranges for PharmaIntel
- `src/utils/config.py` — centralized Settings loader using `python-dotenv`
- `src/utils/logging_config.py` — structured console/file logger helper
- `src/preprocessing/data_profiler.py` — immutable raw CSV profiler with SHA-256 checksums, schema, nulls, duplicates, negatives, zeros, and date validation
- `tests/test_data_profiler.py` — 3 unit tests covering anomalies, empty tables, and directory aggregation
- `docs/data_dictionary.md` — full schema, grain, relationships, provenance, and gap analysis
- `docs/phase1_raw_profile.json` — machine-readable profiling report of all 7 raw CSV files (1,138,731 rows)
- `data/raw/medstock/*.csv` — 7 frozen synthetic raw CSV files from `SujalTiwari1/medstock`
- `data/raw/medstock_metadata/*.json` — source generation metadata (excluding `ground_truth_private.json`)
- `docs/medstock_reference/*` — key repository docs and generator source files for schema verification
