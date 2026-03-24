# Delta Table Shrinker

Discovers Delta tables in an ADLS Gen2 folder and exports copies with schema preserved. Tables are exported **empty** (0 rows) by default, with prefix-based rules to include sampled or full rows.

## Setup

```bash
pip install -r requirements.txt
```

## Usage

1. Edit configuration variables at the top of `delta_table_shrinker.py`
2. Run:

```bash
python delta_table_shrinker.py
```

See [usage of delta table shrinker](<docs/usage of delta table shrinker.md>) for full configuration details.
