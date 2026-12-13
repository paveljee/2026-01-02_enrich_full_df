from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path

from .vars import KTP_INNERDICT_JSONLINES_COL, KTP_NAMEKEY_COL

POPULATION_TABLE = "population"
POPULATION_NAMES_TABLE = "population_names"
POPULATION_NAMES_VIEW = "population_with_names"
POPULATION_ECON_TABLE = "population_economy"
POPULATION_ECON_VIEW = "population_with_names_economy"
INCOME_MAP_TABLE = "income_map"

SAMPLES_TABLE = "samples"
SAMPLES_VIEW = "samples_with_context"
SAMPLES_WITH_NAMES_VIEW = "samples_with_names"

OUTERDICT_STUB_TABLE = "outerdict_stub"
OUTERDICT_NAME_VIEW = "outerdict_namekeys"
OUTERDICT_EXCLUDED_STUB_TABLE = "outerdict_stub_excluded"
OUTERDICT_EXCLUDED_NAME_VIEW = "outerdict_namekeys_excluded"
REGISTERED_RESOURCES_TABLE = "registered_resources"

XLSX_MATCH_VIEW = "xlsx_matches"
XLSX_INNERDICT_TABLE = "xlsx_innerdicts"
XLSX_OUTPUT_VIEW = "xlsx_output"

DOCX_TABLE = "docx_rows"
DOCX_MATCH_VIEW = "docx_matches"
DOCX_INNERDICT_TABLE = "docx_innerdicts"
DOCX_OUTPUT_VIEW = "docx_output"

MISC_INNERDICT_TABLE = "misc_innerdicts"
MISC_OUTPUT_VIEW = "misc_output"

PARQUET_AUTHOR_MATCH_TABLE = "ssn_author_matches"
PARQUET_AUTHOR_MATCH_NONZERO_HIT_VIEW = "ssn_author_matches_nonzero_hit"
PARQUET_AUTHOR_MATCH_HIT_CANDIDATE_TABLE = "ssn_author_match_hit_candidates"
PARQUET_AUTHOR_MATCH_HIT_DECISIONS_TABLE = "ssn_author_match_hit_decisions"
PARQUET_AUTHOR_MATCH_HIT_SELECTED_VIEW = "ssn_author_matches_hit_selected"
PARQUET_AUTHOR_MATCH_HIT_SELECTED_ROWS_TABLE = "ssn_author_matches_hit_selected_rows"
PARQUET_AUTHOR_MATCH_HIT_SELECTED_PRE_OPENALEX_TABLE = (
    "ssn_author_matches_hit_selected_pre_openalex"
)
PARQUET_AUTHOR_MATCH_OPENALEX_CHECK_TABLE = "ssn_author_match_openalex_checks"
PARQUET_AUTHOR_MATCH_HIT_SELECTED_AUTHOR_IDS_VIEW = "ssn_author_match_hit_selected_author_ids"
PARQUET_AUTHOR_PAPERS_TABLE = "ssn_author_papers"
PARQUET_ALL_HITS_TABLE = "ssn_all_hits"
PARQUET_AUTHOR_HIT_AGG_TABLE = "ssn_author_hit_agg"
PARQUET_AUTHOR_AGG_TABLE = "ssn_author_agg"
PARQUET_INNERDICT_TABLE = "ssn_innerdicts"
PARQUET_LEGACY_ROWS_INNERDICT_TABLE = "ssn_legacy_rows_innerdicts"
PARQUET_AUTHOR_OUTPUT_TABLE = "ssn_author_output"
PARQUET_OUTPUT_VIEW = "ssn_parquet_output"
SSN_POPULATION_NAMEKEYS_TABLE = "ssn_population_namekeys"
OPENALEX_WORK_TITLES_TABLE = "openalex_work_titles"
SSN_TABLE_PREFIX = "ssn_"
SSN_SOURCE_TABLE_RESOURCE_KEYS = (
    "author_details",
    "authors",
    "paper_author_affiliation",
    "affiliations",
    "papers",
)

INNERDICT_TABLE_SCHEMA: tuple[tuple[str, str], ...] = (
    (KTP_NAMEKEY_COL, "VARCHAR"),
    (KTP_INNERDICT_JSONLINES_COL, "VARCHAR"),
)
INNERDICT_SOURCE_RELATIONS: dict[str, str] = {
    XLSX_INNERDICT_TABLE: XLSX_MATCH_VIEW,
    DOCX_INNERDICT_TABLE: DOCX_MATCH_VIEW,
    PARQUET_INNERDICT_TABLE: PARQUET_LEGACY_ROWS_INNERDICT_TABLE,
}

CARD_PARTITION_TABLE = "card_partitions"
CARD_PARTITION_REVIEW_ROWS_TABLE = "card_partition_review_rows"
CARD_PARTITION_REVIEW_VIEW = "card_partition_review"

RESET_TABLES = (
    REGISTERED_RESOURCES_TABLE,
    POPULATION_TABLE,
    POPULATION_NAMES_TABLE,
    INCOME_MAP_TABLE,
    POPULATION_ECON_TABLE,
    SAMPLES_TABLE,
    OUTERDICT_STUB_TABLE,
    OUTERDICT_EXCLUDED_STUB_TABLE,
    XLSX_INNERDICT_TABLE,
    DOCX_TABLE,
    DOCX_INNERDICT_TABLE,
    PARQUET_AUTHOR_MATCH_TABLE,
    PARQUET_AUTHOR_MATCH_HIT_CANDIDATE_TABLE,
    PARQUET_AUTHOR_MATCH_HIT_DECISIONS_TABLE,
    PARQUET_AUTHOR_MATCH_HIT_SELECTED_ROWS_TABLE,
    PARQUET_AUTHOR_MATCH_HIT_SELECTED_PRE_OPENALEX_TABLE,
    PARQUET_AUTHOR_MATCH_OPENALEX_CHECK_TABLE,
    PARQUET_AUTHOR_PAPERS_TABLE,
    PARQUET_ALL_HITS_TABLE,
    PARQUET_AUTHOR_HIT_AGG_TABLE,
    PARQUET_AUTHOR_AGG_TABLE,
    PARQUET_INNERDICT_TABLE,
    PARQUET_LEGACY_ROWS_INNERDICT_TABLE,
    PARQUET_AUTHOR_OUTPUT_TABLE,
    SSN_POPULATION_NAMEKEYS_TABLE,
    OPENALEX_WORK_TITLES_TABLE,
    CARD_PARTITION_TABLE,
    CARD_PARTITION_REVIEW_ROWS_TABLE,
)
RESET_VIEWS = (
    POPULATION_NAMES_VIEW,
    POPULATION_ECON_VIEW,
    SAMPLES_VIEW,
    SAMPLES_WITH_NAMES_VIEW,
    OUTERDICT_NAME_VIEW,
    OUTERDICT_EXCLUDED_NAME_VIEW,
    XLSX_MATCH_VIEW,
    XLSX_OUTPUT_VIEW,
    DOCX_MATCH_VIEW,
    DOCX_OUTPUT_VIEW,
    PARQUET_AUTHOR_MATCH_NONZERO_HIT_VIEW,
    PARQUET_AUTHOR_MATCH_HIT_SELECTED_VIEW,
    PARQUET_AUTHOR_MATCH_HIT_SELECTED_AUTHOR_IDS_VIEW,
    PARQUET_OUTPUT_VIEW,
    CARD_PARTITION_REVIEW_VIEW,
)


def safe_identifier(value: str) -> str:
    cleaned = re.sub(r"[^0-9A-Za-z_]+", "_", value)
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    return cleaned.lower() or "unnamed"


def ssn_source_table_name(path: str | Path) -> str:
    return SSN_TABLE_PREFIX + safe_identifier(Path(path).stem)


def ssn_source_table_names(files_config: Mapping[str, Mapping[str, str]]) -> tuple[str, ...]:
    return tuple(
        ssn_source_table_name(files_config[key]["path"])
        for key in SSN_SOURCE_TABLE_RESOURCE_KEYS
    )
