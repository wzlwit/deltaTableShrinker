# Delta Table Shrinker (ADLS Gen2 → Local or ADLS)

*   Configuration inputs
    *   `SOURCE_URL` — ADLS Gen2 HTTPS URL to scan for Delta tables
    *   `SOURCE_SAS_TOKEN` — SAS token for source (string; optional)
    *   `TO_LOCAL` — boolean; `True` → write to local folder, `False` → write back to ADLS
    *   `OUTPUT_PATH` — local path or ADLS HTTPS URL for output
    *   `OUTPUT_SAS_TOKEN` — SAS token for output (only when writing to a different storage account)
    *   `SAMPLE_ROW_COUNT` — integer; number of rows for sampled tables (default: 1)
    *   `INCLUDE_SAMPLE_STARTS_WITH` — list of prefixes; matching tables export N sample rows
    *   `INCLUDE_ALL_ROWS_STARTS_WITH` — list of prefixes; matching tables export all rows
    *   `EXCLUDE_STARTS_WITH` — list of prefixes; matching tables are skipped entirely
    *   `CACHE_LOGIN` — boolean; `True` → cache auth tokens locally for reuse
    *   `LOGIN_TIMEOUT` — integer; seconds to wait for interactive login before aborting (default: 120)

*   Authentication behavior
    *   If SAS token is provided
        *   Authenticate using SAS token without prompting
    *   If SAS token is empty
        *   If cached login exists (`CACHE_LOGIN = True`)
            *   Reuse cached credentials silently
        *   Otherwise
            *   Launch interactive Microsoft browser sign-in with timeout
            *   Cache the authentication record for future runs
    *   Source and output authenticate separately if on different storage accounts
    *   If same storage account, source credentials are reused for output

*   Source discovery (Delta tables under URL/folder)
    *   Parse source URL into account, container, and path
    *   Enumerate all paths recursively under the source folder
    *   Identify Delta tables by presence of `_delta_log/` directories
    *   Derive table name from the folder path

*   Output behavior (per table)
    *   Save a Delta table copy with schema preserved
    *   Default behavior writes 0 rows (empty table) unless overridden by inclusion controls
    *   Output destination depends on `TO_LOCAL`:
        *   `True` → write to `OUTPUT_PATH/{table_name}` on local filesystem
        *   `False` → write to resolved `abfss://` URI on ADLS
    *   ADLS output path resolution for `OUTPUT_PATH`:
        *   Full `https://` URL → parsed into `abfss://` URI
        *   Starts with `/` → absolute path within source container
        *   Otherwise → relative to source root path

*   User confirmation (ADLS output only)
    *   When `TO_LOCAL = False`, before exporting:
        *   Print the resolved ADLS output base path
        *   Prompt user to confirm (y/n)
        *   Abort if not confirmed

*   Table selection controls (prefix-based)
    *   Exclusion list: `EXCLUDE_STARTS_WITH`
        *   For tables whose names start with any of these values
            *   Do not read or save
    *   Full-copy list: `INCLUDE_ALL_ROWS_STARTS_WITH`
        *   For tables whose names start with any of these values
            *   Read all rows from source
            *   Save Delta table with all rows
    *   Sampled tables list: `INCLUDE_SAMPLE_STARTS_WITH`
        *   For tables whose names start with any of these values
            *   Read `SAMPLE_ROW_COUNT` rows from source
            *   Save Delta table with those rows

*   Precedence rules
    *   Apply in order:
        1.  Exclude list (skip entirely)
        2.  Full-copy list (all rows)
        3.  Sample list (`SAMPLE_ROW_COUNT` rows)
        4.  Default (empty / 0 rows)

*   User feedback and logging
    *   Report authentication method used (SAS vs interactive vs cached)
    *   Per-table status line with action taken and output path
    *   Summary output:
        *   Tables discovered
        *   Tables excluded
        *   Tables exported as empty
        *   Tables exported with sampled rows
        *   Tables exported with all rows
        *   Errors
    *   Error handling:
        *   Capture and display failures per table (name + reason) and continue processing remaining tables
