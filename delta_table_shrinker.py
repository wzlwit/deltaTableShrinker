"""Delta Table Shrinker — ADLS/Blob → shrunk Delta copies (empty, sampled, or full)."""

import sys
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from pathlib import Path
from urllib.parse import urlparse

from azure.identity import AuthenticationRecord, InteractiveBrowserCredential, TokenCachePersistenceOptions
from azure.storage.filedatalake import DataLakeServiceClient
from deltalake import DeltaTable, write_deltalake

# ── Configuration ────────────────────────────────────────────────────────────
SOURCE_URL = "https://rsoadlsgen2.dfs.core.windows.net/emptylocalization/CCAAnalytics/zwDelta/weeklyregressiontestorg0302/deltalake260319"
SOURCE_URL = "https://aeth1eda766701054290abb0.dfs.core.windows.net/aeth-c0290e7e-b217-403f-9a4c-c514cc250d8e/c5cc7766-58a6-45c6-afd5-d3316a4ff307"
SOURCE_SAS_TOKEN = \
""

TO_LOCAL = False  # True → write to local folder; False → write back to ADLS

# Local path when TO_LOCAL=True, support both absolute and relative paths; ignored when TO_LOCAL=False
OUTPUT_PATH = "https://rsoadlsgen2.dfs.core.windows.net/emptylocalization/CCAAnalytics/UnifiedContactCenter/wip/deltatable"
OUTPUT_SAS_TOKEN = ""

SAMPLE_ROW_COUNT = 1
INCLUDE_SAMPLE_STARTS_WITH = []
INCLUDE_ALL_ROWS_STARTS_WITH = []
EXCLUDE_STARTS_WITH = ["Helper", "intsys_"]

CACHE_LOGIN = True  # True → cache tokens locally; False → always prompt fresh login
LOGIN_TIMEOUT = 120  # Seconds to wait for interactive login before aborting
# ─────────────────────────────────────────────────────────────────────────────


def parse_source_url(url):
    """Parse ADLS URL into account_url, hostname, container, and path."""
    parsed = urlparse(url)
    account_url = f"{parsed.scheme}://{parsed.hostname}"
    hostname = parsed.hostname
    parts = parsed.path.strip("/").split("/", 1)
    container = parts[0]
    path = parts[1] if len(parts) > 1 else ""
    return account_url, hostname, container, path


def _cache_dir():
    """Return the auth cache directory next to main.py."""
    return Path(__file__).parent / ".auth_cache"


def _load_auth_record(cache_path):
    """Load a cached AuthenticationRecord, or return None."""
    if cache_path.exists():
        try:
            return AuthenticationRecord.deserialize(cache_path.read_text())
        except Exception:
            cache_path.unlink(missing_ok=True)
    return None


def _save_auth_record(cache_path, record):
    """Save an AuthenticationRecord to disk."""
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(record.serialize())


def authenticate(account_url, sas_token, purpose="Source"):
    """Return (DataLakeServiceClient, storage_options dict for deltalake)."""
    if sas_token:
        print(f"[Auth:{purpose}] Using SAS token")
        service_client = DataLakeServiceClient(account_url, credential=sas_token)
        storage_options = {"sas_token": sas_token}
    else:
        auth_record = None
        cache_path = _cache_dir() / f"{urlparse(account_url).hostname}.json"

        if CACHE_LOGIN:
            auth_record = _load_auth_record(cache_path)

        if auth_record:
            print(f"[Auth:{purpose}] Using cached login for {auth_record.username}")
        else:
            print(f"[Auth:{purpose}] Launching interactive Microsoft sign-in...")

        cred_kwargs = {"authentication_record": auth_record}
        if CACHE_LOGIN:
            cache_name = urlparse(account_url).hostname.replace(".", "_")
            cred_kwargs["cache_persistence_options"] = TokenCachePersistenceOptions(
                name=cache_name,
                allow_unencrypted_storage=True,
            )

        credential = InteractiveBrowserCredential(**cred_kwargs)

        # If no cached record, force interactive login with timeout
        if not auth_record:
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(credential.authenticate, scopes=["https://storage.azure.com/.default"])
                try:
                    auth_record = future.result(timeout=LOGIN_TIMEOUT)
                except TimeoutError:
                    print(f"[Auth:{purpose}] Login timed out after {LOGIN_TIMEOUT}s")
                    sys.exit(1)
            if CACHE_LOGIN:
                _save_auth_record(cache_path, auth_record)

        service_client = DataLakeServiceClient(account_url, credential=credential)
        storage_options = {
            "use_azure_cli": "false",
            "use_fabric_endpoint": "false",
        }
        token = credential.get_token("https://storage.azure.com/.default")
        storage_options["bearer_token"] = token.token

    return service_client, storage_options


def discover_tables(service_client, container, root_path):
    """Find Delta tables by looking for _delta_log/ directories."""
    fs_client = service_client.get_file_system_client(container)
    delta_tables = {}

    for path_item in fs_client.get_paths(path=root_path or "/", recursive=True):
        if path_item.is_directory and path_item.name.endswith("_delta_log"):
            table_path = path_item.name.rsplit("/_delta_log", 1)[0]
            table_name = table_path.rsplit("/", 1)[-1]
            if table_name and table_name not in delta_tables:
                delta_tables[table_name] = table_path

    print(f"[Discovery] Found {len(delta_tables)} Delta table(s)")
    return delta_tables


def classify_table(table_name):
    """Return action for a table: 'exclude', 'full', 'sample', or 'empty'."""
    for prefix in EXCLUDE_STARTS_WITH:
        if table_name.startswith(prefix):
            return "exclude"
    for prefix in INCLUDE_ALL_ROWS_STARTS_WITH:
        if table_name.startswith(prefix):
            return "full"
    for prefix in INCLUDE_SAMPLE_STARTS_WITH:
        if table_name.startswith(prefix):
            return "sample"
    return "empty"


def _resolve_adls_base(hostname, container, root_path):
    """Resolve OUTPUT_PATH to an abfss:// base URI (without table name)."""
    if OUTPUT_PATH.startswith("https://"):
        parsed = urlparse(OUTPUT_PATH)
        out_host = parsed.hostname
        parts = parsed.path.strip("/").split("/", 1)
        out_container = parts[0]
        out_path = parts[1] if len(parts) > 1 else ""
        return f"abfss://{out_container}@{out_host}/{out_path}"
    if OUTPUT_PATH.startswith("/"):
        return f"abfss://{container}@{hostname}/{OUTPUT_PATH.strip('/')}"
    return f"abfss://{container}@{hostname}/{root_path}/{OUTPUT_PATH}"


def resolve_output_path(table_name, hostname, container, root_path):
    """Build the write path based on TO_LOCAL flag."""
    if TO_LOCAL:
        return f"{OUTPUT_PATH}/{table_name}", None
    return f"{_resolve_adls_base(hostname, container, root_path)}/{table_name}", True


def export_table(table_name, table_path, action, hostname, container, root_path, src_storage_options, out_storage_options):
    """Read from source and write a local/ADLS Delta table."""
    source_uri = f"abfss://{container}@{hostname}/{table_path}"
    dt = DeltaTable(source_uri, storage_options=src_storage_options)
    schema = dt.schema().to_arrow()
    write_path, is_adls = resolve_output_path(table_name, hostname, container, root_path)
    write_opts = out_storage_options if is_adls else None

    if action == "empty":
        empty_table = schema.empty_table()
        write_deltalake(write_path, empty_table, mode="overwrite", storage_options=write_opts)

    elif action == "sample":
        dataset = dt.to_pyarrow_dataset()
        rows = dataset.head(SAMPLE_ROW_COUNT)
        write_deltalake(write_path, rows, mode="overwrite", storage_options=write_opts)

    elif action == "full":
        table_data = dt.to_pyarrow_table()
        write_deltalake(write_path, table_data, mode="overwrite", storage_options=write_opts)

    return write_path


def _same_storage(source_url, output_path):
    """Check if source and output are on the same storage account."""
    if not output_path.startswith("https://"):
        return True  # relative/absolute path → same account
    src_host = urlparse(source_url).hostname
    out_host = urlparse(output_path).hostname
    return src_host == out_host


def main():
    account_url, hostname, container, root_path = parse_source_url(SOURCE_URL)
    service_client, src_storage_options = authenticate(account_url, SOURCE_SAS_TOKEN, purpose="Source")

    tables = discover_tables(service_client, container, root_path)
    if not tables:
        print("[Done] No Delta tables found.")
        return

    # Resolve output auth
    if TO_LOCAL:
        out_storage_options = None
    elif _same_storage(SOURCE_URL, OUTPUT_PATH):
        print("[Auth:Output] Same storage account as source — reusing credentials")
        out_storage_options = src_storage_options
    else:
        out_account_url = f"https://{urlparse(OUTPUT_PATH).hostname}"
        _, out_storage_options = authenticate(out_account_url, OUTPUT_SAS_TOKEN, purpose="Output")

    # If writing to ADLS, confirm with user
    if not TO_LOCAL:
        base = _resolve_adls_base(hostname, container, root_path)
        print(f"\n[Output] Writing to ADLS: {base}/")
        confirm = input("Proceed? (y/n): ").strip().lower()
        if confirm != "y":
            print("[Aborted]")
            return

    # Classify
    plan = {name: classify_table(name) for name, _ in tables.items()}

    # Summary counters
    counts = {"exclude": 0, "empty": 0, "sample": 0, "full": 0, "error": 0}
    errors = []

    for table_name, table_path in tables.items():
        action = plan[table_name]
        if action == "exclude":
            counts["exclude"] += 1
            print(f"  [Skip] {table_name}")
            continue

        try:
            write_path = export_table(table_name, table_path, action, hostname, container, root_path, src_storage_options, out_storage_options)
            counts[action] += 1
            label = {"empty": "Empty", "sample": f"Sample({SAMPLE_ROW_COUNT})", "full": "Full"}[action]
            print(f"  [{label}] {table_name} → {write_path}/")
        except Exception as e:
            counts["error"] += 1
            errors.append((table_name, str(e)))
            print(f"  [ERROR] {table_name} — {e}")

    # Final summary
    print("\n── Summary ────────────────────────────────────")
    print(f"  Discovered : {len(tables)}")
    print(f"  Excluded   : {counts['exclude']}")
    print(f"  Empty      : {counts['empty']}")
    print(f"  Sampled    : {counts['sample']}")
    print(f"  Full copy  : {counts['full']}")
    print(f"  Errors     : {counts['error']}")
    if errors:
        print("\n  Failed tables:")
        for name, reason in errors:
            print(f"    - {name}: {reason}")
    print("───────────────────────────────────────────────")


if __name__ == "__main__":
    main()
