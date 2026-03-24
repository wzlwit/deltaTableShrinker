# Delta Table Shrinker — Usage Guide

## What it does

Discovers Delta tables in an ADLS Gen2 folder and exports local (or remote) copies with schema preserved. By default tables are exported **empty** (0 rows). You can override per-table via prefix-based rules.

## Setup

```bash
conda activate deltaTableShrinker
pip install -r requirements.txt
```

> **Note:** Conda is optional — any Python environment (venv, pyenv, system Python, etc.) will work.

## Configuration

Edit the variables at the top of `delta_table_shrinker.py`:

| Variable | Description |
|---|---|
| `SOURCE_URL` | ADLS Gen2 HTTPS URL to scan for Delta tables |
| `SOURCE_SAS_TOKEN` | SAS token for source. Empty = interactive login |
| `TO_LOCAL` | `True` → write to local folder. `False` → write to ADLS |
| `OUTPUT_PATH` | Local path (`./output`) or ADLS HTTPS URL |
| `OUTPUT_SAS_TOKEN` | SAS token for output (only when `TO_LOCAL=False` and different storage) |
| `SAMPLE_ROW_COUNT` | Number of rows for sampled tables (default: `1`) |
| `INCLUDE_SAMPLE_STARTS_WITH` | Table name prefixes → export with `SAMPLE_ROW_COUNT` rows |
| `INCLUDE_ALL_ROWS_STARTS_WITH` | Table name prefixes → export all rows |
| `EXCLUDE_STARTS_WITH` | Table name prefixes → skip entirely |
| `CACHE_LOGIN` | `True` → cache auth tokens to `.auth_cache/` |
| `LOGIN_TIMEOUT` | Seconds before interactive login times out (default: `120`) |

## Table selection precedence

1. **Exclude** — matches `EXCLUDE_STARTS_WITH` → skipped
2. **Full copy** — matches `INCLUDE_ALL_ROWS_STARTS_WITH` → all rows
3. **Sample** — matches `INCLUDE_SAMPLE_STARTS_WITH` → N rows
4. **Default** — everything else → empty (schema only, 0 rows)

## Run

```bash
python delta_table_shrinker.py
```

## Authentication

- **SAS token provided** → used directly, no prompt
- **SAS token empty** → opens browser for Microsoft sign-in
- **Cached login** (`CACHE_LOGIN=True`) → reuses token silently on subsequent runs
- Source and output authenticate separately if on different storage accounts

## Examples

Export all tables as empty to local folder:
```python
TO_LOCAL = True
OUTPUT_PATH = "./output"
```

Export to ADLS, sample `dim_` tables with 5 rows:
```python
TO_LOCAL = False
OUTPUT_PATH = "https://account.dfs.core.windows.net/container/path"
SAMPLE_ROW_COUNT = 5
INCLUDE_SAMPLE_STARTS_WITH = ["dim_"]
```
