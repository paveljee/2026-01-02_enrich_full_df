import re
from enum import StrEnum, auto
from pathlib import Path
from typing import Any, TypeAlias

from src.detours.detour_ai_augment.protected.src.backend.patch_ineligible_29 import RESOLVED_29_KEY
from src.helpers.duckdb_utils import duckdb_quote_identifier as quote
from src.helpers.schema import REGISTERED_RESOURCES_TABLE, SAMPLES_WITH_NAMES_VIEW
from src.helpers.vars import (
    DRAW_LABEL,
    KTP_FILENAME_COL,
    KTP_FIRST_NAME_COL,
    KTP_FRAGMENT_COL,
    KTP_LAST_NAME_COL,
    OPENALEX_PAPER_TITLE_LOG_KEY,
)

# src.helpers.data_models.sourcekey.SourceKey binds one registered resource to a
# string fragment. Here SSN has a composite filename and row numbers must stay
# numeric. We intentionally use this local replacement; fixing SourceKey is out of scope.
# The mask selects one source row by (filename, fragment type, fragment value).
SourceKeyMask: TypeAlias = tuple[str, str, int | str]
_DUCKDB_CONFIG: dict[str, Any] = {}  # resource greedy!

# note the below are called operations intentionally
# to disambiguate vs. the main pipeline's "steps",
# and other detours may use a subset of those steps -
# but these ops are an entirely different kind of entity.
# Also, importantly, here, "operations" can be run somewhat
# independenly of one another, which makes them even less
# of a step.


class Operation(StrEnum):
    PRECOLLECT = auto()
    COLLECT = auto()
    DRAFT = auto()
    FREEZE = auto()
    REPORT = auto()


# note this excludes report
REQUIRED_OPS = (
    Operation.PRECOLLECT,
    Operation.COLLECT,
    Operation.DRAFT,
    Operation.FREEZE
)

LOG = Path("data/openalex_author_search_log_population_20261218.jsonl")
LOG_KEY = "openalex_author_search_log_population"
TITLE_LOG_KEY = f"{OPENALEX_PAPER_TITLE_LOG_KEY}_29"
FROZEN = Path("data") / f"{RESOLVED_29_KEY}.jsonl"

# current manual_outerdict_mask
MASK_KEY = "manual_outerdict_mask"
BLUEPRINT = Path("tmp") / f"{MASK_KEY}_subset_x_29_blueprint.json"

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

# =================================
# used only in `--regression` mode
# =================================

# dir used in 2026-11-18 and 2026-11-25 AI augment runs
HOST = Path.home() / "2026-01-02_enrich_full_df_20261118"
# main "sampled" DB reproduced in the 2026-11-18 run, reused in 2026-11-25
SOURCE = "441ae9a896d021d5cd5ecce66b5aaaa318bfa2ff8ac469b1f5c34f9c3d148fae"
# main db produced in an earlier all mode3 run, e.g., see commit `f31c9d03`
DONOR = "23ec79ce41357ddfe1ebfe11e110f22b875bd533d760eb5954de24c81606a7e2"
# config used to produce the "all mode3" donor db above
MODE3 = Path("config.repl.all_mode3.json")
CONFIG_MODE3_HASH = "74ad287b3c2b46aa078d54056ca616c1dd45fa607480589b2f32b41df52bd309"
