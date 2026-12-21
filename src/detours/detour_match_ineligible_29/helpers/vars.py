import re
from pathlib import Path
from typing import Any

from src.helpers.duckdb_utils import duckdb_quote_identifier as quote
from src.helpers.schema import REGISTERED_RESOURCES_TABLE, SAMPLES_WITH_NAMES_VIEW
from src.helpers.vars import (
    DRAW_LABEL,
    KTP_FILENAME_COL,
    KTP_FIRST_NAME_COL,
    KTP_FRAGMENT_COL,
    KTP_LAST_NAME_COL,
)

BASE = Path("config_ai_augment_prod_20261125.json")
REPL = Path("config.repl.json")
MODE3 = Path("config.repl.all_mode3.json")
CONFIG_MODE3_HASH = "74ad287b3c2b46aa078d54056ca616c1dd45fa607480589b2f32b41df52bd309"
HOST = Path.home() / "2026-01-02_enrich_full_df_20261118"
LOG = Path("data/openalex_author_search_log_population_20261218.jsonl")
LOG_KEY = "openalex_author_search_log_population"
MASK_KEY = "manual_outerdict_mask"
MASK_FILENAME = f"{MASK_KEY}.json"
# current manual_outerdict_mask
START = "7213cd9362e820afefdfbbcf7bfae96279825d2f8215709338ec9e2eac4fd89e"
# main DB from 2026-01-02_enrich_full_df_20261118
SOURCE = "441ae9a896d021d5cd5ecce66b5aaaa318bfa2ff8ac469b1f5c34f9c3d148fae"
# established all mode3 DB
DONOR = "23ec79ce41357ddfe1ebfe11e110f22b875bd533d760eb5954de24c81606a7e2"
DRAFT = Path("tmp/manual_outerdict_mask_20261218.json")
REPORT = Path("tmp/review_20261218.tsv")
AUTHOR_ID_PATTERN = re.compile("A[0-9]+")

# Step 10 in b01f73b, not the Step 6 excluded-name stub.
OUTERDICT_MASK_EXCLUDED_TABLE = "outerdict_mask_excluded"
SAMPLES_SQL = f"""
    SELECT {quote(KTP_FILENAME_COL)}, {quote(KTP_FRAGMENT_COL)}, {quote(DRAW_LABEL)},
           {quote(KTP_FIRST_NAME_COL)}, {quote(KTP_LAST_NAME_COL)}
    FROM {SAMPLES_WITH_NAMES_VIEW}
"""
REGISTRY_SQL = f"SELECT resource_name, resource_hash FROM {REGISTERED_RESOURCES_TABLE}"

RESOURCE_POOR_DUCKDB_CONFIG: dict[str, Any] = {"threads": 1, "memory_limit": "128MB"}
