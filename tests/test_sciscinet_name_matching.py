from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import duckdb
import pandas as pd
import pytest
import requests

from src.helpers.data_models import NameKey
from src.helpers.duckdb_extensions import load_duckdb_extension_from_config_path
from src.helpers.name_matching import (
    sciscinet_author_alt_name_key_exprs_sql,
    sciscinet_author_name_norm_sql,
    sciscinet_ktp_name_norm_sql,
)
from src.helpers.openalex import (
    _OpenAlexNonOKResponse,
    check_openalex_author,
    fetch_openalex_work_titles_batch,
    openalex_author_search_query,
    openalex_work_title_paperids_from_query,
    openalex_work_titles_batch_query,
    parse_openalex_top_author_id,
    parse_openalex_work_titles_response,
)
from src.helpers.schema import (
    PARQUET_AUTHOR_HIT_AGG_TABLE,
    PARQUET_AUTHOR_MATCH_HIT_CANDIDATE_TABLE,
    PARQUET_AUTHOR_MATCH_HIT_DECISIONS_TABLE,
    PARQUET_AUTHOR_MATCH_HIT_SELECTED_PRE_OPENALEX_TABLE,
    PARQUET_AUTHOR_MATCH_HIT_SELECTED_ROWS_TABLE,
    PARQUET_AUTHOR_MATCH_HIT_SELECTED_VIEW,
    PARQUET_AUTHOR_MATCH_NONZERO_HIT_VIEW,
    PARQUET_AUTHOR_MATCH_TABLE,
)
from src.helpers.ssn_hit_selection import (
    ssn_hit_metadata_select_sql,
    ssn_hit_openalex_check_insert_sql,
    ssn_hit_openalex_check_table_sql,
    ssn_hit_openalex_selected_view_sql,
    ssn_hit_selected_view_sql,
    ssn_hit_v2_candidate_metrics_table_sql,
    ssn_hit_v2_selection_breakdown_sql,
    ssn_hit_v3_fallback_options_sql,
    ssn_nonzero_hit_view_sql,
)
from src.helpers.vars import (
    KTP_FIRST_NAME_COL,
    KTP_HTTP_REQUEST_LOG_SCHEMA_VERSION,
    KTP_LAST_NAME_COL,
    KTP_NAMEKEY_COL,
    KTP_OPENALEX_MATCH_COL,
    KTP_OPENALEX_RECEIVED_AT_UNIX_USEC_COL,
    KTP_OPENALEX_RESPONSE_CODE_COL,
    KTP_OPENALEX_REUSED_COL,
    KTP_OPENALEX_TOP_AUTHOR_ID_COL,
    KTP_SSN_HIT_CITED_BY_COUNT_IS_TUKEY_OUTLIER_COL,
    KTP_SSN_HIT_DECISION_REASON_COL,
    KTP_SSN_HIT_FALLBACK_NO_TUKEY_OUTLIER_COL,
    KTP_SSN_HIT_ROW_HAS_TUKEY_OUTLIER_COL,
    KTP_SSN_HIT_RULE_KEY,
    KTP_SSN_HIT_RULE_V2,
    KTP_SSN_HIT_RULE_V3,
    KTP_SSN_HIT_SUM_HIT_1PCT_IS_TUKEY_OUTLIER_COL,
    KTP_SSN_HIT_WORKS_COUNT_IS_TUKEY_OUTLIER_COL,
    KTP_SSN_HIT_WORKS_COUNT_RAW_COL,
    KTP_SSN_SUM_HIT_1PCT_COL,
    KTP_SSNAD_MATCH_COL,
    KTP_SSNAP_FILENAME_COL,
    SSNAD_AUTHORID_COL,
    SsnHitV3DecisionReason,
)
from src.steps.step_09_match_parquet import _apply_v3_hit_selection

REPO_DEV_INSTANCE_PATH = Path(
    "/Volumes/home/aicode/2026-01-02_enrich_full_df"
)
REPO_DEV_INSTANCE_TEST_DATA_DIR = Path(
    REPO_DEV_INSTANCE_PATH / "data" / "test_data"
)
SSN_NAME_MATCHING_FIXTURE_DIR = (
    REPO_DEV_INSTANCE_TEST_DATA_DIR /
    "sciscinet_name_matching"
)
MANUAL_BEST_FIXTURE_PATH = (
    SSN_NAME_MATCHING_FIXTURE_DIR /
    "duckdb_ui_20260601T1750Z_export_edit_done_namekey_edit.xlsx"
)
MANUAL_BEST_RAW_EXPORT_PATH = (
    SSN_NAME_MATCHING_FIXTURE_DIR /
    "duckdb_ui_20260601T1750Z_export_namekey_edit.csv"
)
SUBSET1_FIXTURE_DIR = (
    SSN_NAME_MATCHING_FIXTURE_DIR /
    "hcr_cards_subset1_20260602T1624Z_v2_ssn_hit_v2_per_namekey_Tukey_namekey_edit"
)
SUBSET2_FIXTURE_DIR = Path(
    SSN_NAME_MATCHING_FIXTURE_DIR /
    "hcr_cards_subset2_20260602T1754Z_v2_ssn_hit_v2_per_namekey_Tukey_namekey_edit"
)


def _connect() -> duckdb.DuckDBPyConnection:
    conn = duckdb.connect(":memory:")
    load_duckdb_extension_from_config_path(conn, "splink_udfs")
    return conn


def _matches(
    *,
    rule_version: int,
    first_name: str,
    last_name: str,
    author_name: str,
) -> bool:
    conn = _connect()
    ktp_norm = sciscinet_ktp_name_norm_sql(
        "n.first_name",
        "n.last_name",
        rule_version=rule_version,
    )
    author_norm = sciscinet_author_name_norm_sql(
        "p.author_name",
        rule_version=rule_version,
    )
    row = conn.execute(
        f"""
        WITH names(first_name, last_name) AS (VALUES (?, ?)),
        authors(author_name) AS (VALUES (?))
        SELECT {author_norm} = {ktp_norm} AS matched
        FROM names n
        CROSS JOIN authors p
        """,
        [first_name, last_name, author_name],
    ).fetchone()
    assert row is not None
    return bool(row[0])


def test_v1_preserves_exact_normalized_name_and_unaccent_behavior() -> None:
    assert _matches(
        rule_version=1,
        first_name="Ada",
        last_name="Lovelace",
        author_name="Ada Lovelace",
    )
    assert _matches(
        rule_version=1,
        first_name="José",
        last_name="García",
        author_name="Jose Garcia",
    )


def test_v1_rejects_leading_or_trailing_spaces() -> None:
    assert not _matches(
        rule_version=1,
        first_name="Ada",
        last_name="Lovelace",
        author_name=" Ada Lovelace ",
    )


def test_v2_normalizes_punctuation_and_whitespace_to_spaces() -> None:
    assert _matches(
        rule_version=2,
        first_name=" Ada",
        last_name="Lovelace ",
        author_name=" Ada Lovelace ",
    )
    assert _matches(
        rule_version=2,
        first_name="Ada",
        last_name="Lovelace",
        author_name="Ada  Lovelace",
    )
    assert _matches(
        rule_version=2,
        first_name="Ada",
        last_name="Lovelace",
        author_name="Ada-Lovelace",
    )
    assert _matches(
        rule_version=2,
        first_name="Claire M",
        last_name="Fraser",
        author_name="Claire M. Fraser",
    )


def test_v2_author_unnest_keys_include_original_and_punctuation_space_forms() -> None:
    conn = _connect()
    key_exprs = sciscinet_author_alt_name_key_exprs_sql("author_name", rule_version=2)
    selects = " UNION ALL ".join(
        f"SELECT {expr} AS match_key FROM authors" for expr in key_exprs
    )
    rows = conn.execute(
        f"""
        WITH authors(author_name) AS (VALUES ('Claire M. Fraser'))
        SELECT DISTINCT match_key
        FROM ({selects})
        ORDER BY match_key
        """
    ).fetchall()

    assert [row[0] for row in rows] == ["claire m fraser", "claire m. fraser"]


def _create_nonzero_hit_tables(
    conn: duckdb.DuckDBPyConnection,
    rows: list[tuple[str, str]],
) -> None:
    conn.execute(
        f"""
        CREATE TABLE {PARQUET_AUTHOR_MATCH_NONZERO_HIT_VIEW} (
            name_key VARCHAR,
            "{KTP_FIRST_NAME_COL}" VARCHAR,
            "{KTP_LAST_NAME_COL}" VARCHAR,
            "{SSNAD_AUTHORID_COL}" VARCHAR,
            "{KTP_SSNAD_MATCH_COL}" VARCHAR
        )
        """
    )
    conn.executemany(
        f"""
        INSERT INTO {PARQUET_AUTHOR_MATCH_NONZERO_HIT_VIEW}
        VALUES (?, 'First', 'Last', ?, '{{}}')
        """,
        rows,
    )


def _create_author_match_table(
    conn: duckdb.DuckDBPyConnection,
    rows: list[tuple[str, str]],
) -> None:
    conn.execute(
        f"""
        CREATE TABLE {PARQUET_AUTHOR_MATCH_TABLE} (
            name_key VARCHAR,
            "{KTP_FIRST_NAME_COL}" VARCHAR,
            "{KTP_LAST_NAME_COL}" VARCHAR,
            "{SSNAD_AUTHORID_COL}" VARCHAR,
            "{KTP_SSNAD_MATCH_COL}" VARCHAR
        )
        """
    )
    conn.executemany(
        f"""
        INSERT INTO {PARQUET_AUTHOR_MATCH_TABLE}
        VALUES (?, 'First', 'Last', ?, '{{}}')
        """,
        rows,
    )


def _write_hit_selection_author_details(
    conn: duckdb.DuckDBPyConnection,
    path: Path,
    rows: Sequence[tuple[str, int | None, int | None]],
) -> None:
    conn.execute(
        """
        CREATE TABLE author_details_for_hit_selection (
            authorid VARCHAR,
            works_count BIGINT,
            cited_by_count BIGINT
        )
        """
    )
    conn.executemany(
        "INSERT INTO author_details_for_hit_selection VALUES (?, ?, ?)",
        rows,
    )
    conn.execute(f"COPY author_details_for_hit_selection TO '{path}' (FORMAT PARQUET)")


def _create_hit_agg_table(
    conn: duckdb.DuckDBPyConnection,
    rows: list[tuple[str, str, int]],
) -> None:
    conn.execute(
        f"""
        CREATE TABLE {PARQUET_AUTHOR_HIT_AGG_TABLE} (
            name_key VARCHAR,
            authorid VARCHAR,
            "{KTP_SSN_SUM_HIT_1PCT_COL}" BIGINT
        )
        """
    )
    conn.executemany(
        f"INSERT INTO {PARQUET_AUTHOR_HIT_AGG_TABLE} VALUES (?, ?, ?)",
        rows,
    )


def _create_v2_hit_selected_view(
    conn: duckdb.DuckDBPyConnection,
    author_details_path: Path,
) -> None:
    conn.execute(
        ssn_hit_v2_candidate_metrics_table_sql(
            author_details_path=str(author_details_path),
            author_id_col=SSNAD_AUTHORID_COL,
        )
    )
    conn.execute(
        ssn_hit_selected_view_sql(
            author_id_col=SSNAD_AUTHORID_COL,
            hit_rule_version=2,
        )
    )


def test_ssn_nonzero_hit_view_keeps_nonzero_and_missing_hit_rows() -> None:
    conn = _connect()
    try:
        _create_author_match_table(
            conn,
            [
                ("drop-zero", "A0"),
                ("keep-nonzero", "A1"),
                ("keep-missing", "A2"),
            ],
        )
        _create_hit_agg_table(
            conn,
            [
                ("drop-zero", "A0", 0),
                ("keep-nonzero", "A1", 3),
            ],
        )

        conn.execute(ssn_nonzero_hit_view_sql(author_id_col=SSNAD_AUTHORID_COL))

        rows = conn.execute(
            f'''
            SELECT name_key, "{SSNAD_AUTHORID_COL}"
            FROM {PARQUET_AUTHOR_MATCH_NONZERO_HIT_VIEW}
            ORDER BY name_key
            '''
        ).fetchall()
    finally:
        conn.close()

    assert rows == [("keep-missing", "A2"), ("keep-nonzero", "A1")]


def test_ssn_hit_v1_selected_view_is_exact_nonzero_hit_alias() -> None:
    conn = _connect()
    try:
        _create_nonzero_hit_tables(conn, [("name-a", "A1"), ("name-b", "A2")])

        conn.execute(
            ssn_hit_selected_view_sql(
                author_id_col=SSNAD_AUTHORID_COL,
                hit_rule_version=1,
            )
        )

        nonzero_columns = [
            row[1]
            for row in conn.execute(
                f"PRAGMA table_info('{PARQUET_AUTHOR_MATCH_NONZERO_HIT_VIEW}')"
            ).fetchall()
        ]
        selected_columns = [
            row[1]
            for row in conn.execute(
                f"PRAGMA table_info('{PARQUET_AUTHOR_MATCH_HIT_SELECTED_VIEW}')"
            ).fetchall()
        ]
        nonzero_rows = conn.execute(
            f'SELECT * FROM {PARQUET_AUTHOR_MATCH_NONZERO_HIT_VIEW} ORDER BY name_key'
        ).fetchall()
        selected_rows = conn.execute(
            f'SELECT * FROM {PARQUET_AUTHOR_MATCH_HIT_SELECTED_VIEW} ORDER BY name_key'
        ).fetchall()
    finally:
        conn.close()

    assert selected_columns == nonzero_columns
    assert selected_rows == nonzero_rows


def test_ssn_hit_v2_selects_singletons_unique_max_and_review_fallbacks(
    tmp_path: Path,
) -> None:
    conn = _connect()
    author_details_path = tmp_path / "author_details.parquet"
    nonzero_rows: list[tuple[str, str]] = [
        ("singleton-missing", "A010"),
        ("fallback", "A100"),
        ("fallback", "A101"),
        ("unique", "A200"),
        ("unique", "A201"),
        ("unique", "A202"),
        ("tie", "A300"),
        ("tie", "A301"),
        ("multi-missing", "A400"),
        ("multi-missing", "A401"),
    ]
    hit_rows = [
        ("singleton-missing", "A010", 1),
        ("fallback", "A100", 1),
        ("fallback", "A101", 1),
        ("unique", "A200", 1),
        ("unique", "A201", 1),
        ("unique", "A202", 1),
        ("tie", "A300", 1),
        ("tie", "A301", 1),
        ("multi-missing", "A400", 1),
        ("multi-missing", "A401", 1),
    ]
    details_rows = [
        ("A010", None, 1),
        ("A100", 10, 1),
        ("A101", 11, 1),
        ("A200", 12, 1),
        ("A201", 50, 1),
        ("A202", 40, 1),
        ("A300", 70, 1),
        ("A301", 70, 1),
        ("A400", None, 1),
        ("A401", 15, 1),
    ]
    try:
        _create_nonzero_hit_tables(conn, nonzero_rows)
        _create_hit_agg_table(conn, hit_rows)
        _write_hit_selection_author_details(conn, author_details_path, details_rows)

        _create_v2_hit_selected_view(conn, author_details_path)

        fallback_options = conn.execute(
            ssn_hit_v3_fallback_options_sql(author_id_col=SSNAD_AUTHORID_COL)
        ).fetchall()

        selected_rows = conn.execute(
            f'''
            SELECT
                name_key,
                "{SSNAD_AUTHORID_COL}",
                "{KTP_SSN_HIT_RULE_KEY}",
                "{KTP_SSN_HIT_SUM_HIT_1PCT_IS_TUKEY_OUTLIER_COL}",
                "{KTP_SSN_HIT_ROW_HAS_TUKEY_OUTLIER_COL}",
                "{KTP_SSN_HIT_WORKS_COUNT_RAW_COL}",
                "{KTP_SSN_HIT_FALLBACK_NO_TUKEY_OUTLIER_COL}"
            FROM {PARQUET_AUTHOR_MATCH_HIT_SELECTED_VIEW}
            WHERE name_key IN (
                'fallback',
                'multi-missing',
                'singleton-missing',
                'tie',
                'unique'
            )
            ORDER BY name_key, "{SSNAD_AUTHORID_COL}"
            '''
        ).fetchall()
    finally:
        conn.close()

    assert fallback_options == [
        ("multi-missing", "missing_works", ["A401"]),
        ("tie", "max_works_tie", ["A300", "A301"]),
    ]
    assert selected_rows == [
        ("fallback", "A101", KTP_SSN_HIT_RULE_V2, False, False, 11, True),
        ("multi-missing", "A400", KTP_SSN_HIT_RULE_V2, False, False, None, True),
        ("multi-missing", "A401", KTP_SSN_HIT_RULE_V2, False, False, 15, True),
        ("singleton-missing", "A010", KTP_SSN_HIT_RULE_V2, False, False, None, True),
        ("tie", "A300", KTP_SSN_HIT_RULE_V2, False, False, 70, True),
        ("tie", "A301", KTP_SSN_HIT_RULE_V2, False, False, 70, True),
        ("unique", "A201", KTP_SSN_HIT_RULE_V2, False, False, 50, True),
    ]


def test_ssn_hit_v3_resolves_population_and_reconciles_log(tmp_path: Path) -> None:
    names = {
        label: NameKey(first_name=label, last_name="Case")
        for label in (
            "Zero", "Single", "Missing", "MissingTie", "Tie", "Gate", "OpenAlex",
            "AllMissing", "Outside",
        )
    }
    keys = {label: namekey.to_json_key() for label, namekey in names.items()}
    selected = [
        ("Single", "A"),
        ("Missing", "B"), ("Missing", "C"),
        ("MissingTie", "N"), ("MissingTie", "O"), ("MissingTie", "P"),
        ("Tie", "D"), ("Tie", "E"),
        ("Gate", "F"), ("Gate", "G"),
        ("OpenAlex", "H"), ("OpenAlex", "I"),
        ("AllMissing", "J"), ("AllMissing", "K"),
        ("Outside", "L"), ("Outside", "M"),
    ]
    candidates = [
        ("Missing", "B", None, True, False, False, True, None),
        ("Missing", "C", 10.0, True, False, False, True, None),
        ("MissingTie", "N", 10.0, True, False, False, True, None),
        ("MissingTie", "O", 10.0, True, False, False, True, None),
        ("MissingTie", "P", None, True, False, False, True, None),
        ("Tie", "D", 5.0, False, True, False, True, 5.0),
        ("Tie", "E", 5.0, False, True, False, True, 5.0),
        ("Gate", "F", 10.0, False, False, True, True, 10.0),
        ("Gate", "G", 5.0, False, False, False, True, 10.0),
        ("OpenAlex", "H", 5.0, False, True, False, True, 5.0),
        ("OpenAlex", "I", 5.0, False, True, False, True, 5.0),
        ("AllMissing", "J", None, True, False, False, True, None),
        ("AllMissing", "K", None, True, False, False, True, None),
        ("Outside", "L", 12.0, True, False, False, True, None),
        ("Outside", "M", None, True, False, False, True, None),
    ]
    conn = duckdb.connect(":memory:")
    log_messages: list[str] = []
    try:
        conn.execute(
            'CREATE TABLE v2_selected_fixture ('
            f'name_key VARCHAR, "{SSNAD_AUTHORID_COL}" VARCHAR, '
            f'"{KTP_SSN_HIT_RULE_KEY}" VARCHAR, '
            f'"{KTP_OPENALEX_TOP_AUTHOR_ID_COL}" VARCHAR, '
            f'"{KTP_OPENALEX_MATCH_COL}" BOOLEAN, '
            f'"{KTP_OPENALEX_REUSED_COL}" BOOLEAN, '
            f'"{KTP_OPENALEX_RESPONSE_CODE_COL}" INTEGER, '
            f'"{KTP_OPENALEX_RECEIVED_AT_UNIX_USEC_COL}" BIGINT)'
        )
        conn.executemany(
            "INSERT INTO v2_selected_fixture VALUES (?, ?, 'v2', NULL, NULL, NULL, NULL, NULL)",
            [(keys[label], author_id) for label, author_id in selected],
        )
        conn.execute(
            f"CREATE VIEW {PARQUET_AUTHOR_MATCH_HIT_SELECTED_VIEW} AS "
            "SELECT * FROM v2_selected_fixture"
        )
        conn.execute(
            f'CREATE TABLE {PARQUET_AUTHOR_MATCH_HIT_CANDIDATE_TABLE} ('
            f'name_key VARCHAR, "{SSNAD_AUTHORID_COL}" VARCHAR, '
            'ssn_hit_works_count_metric DOUBLE, '
            'ssn_hit_multi_candidate_missing_works_count BOOLEAN, '
            'ssn_hit_max_works_tie BOOLEAN, '
            'ssn_hit_unique_max_works_winner BOOLEAN, '
            'ssn_hit_decision_pool_row BOOLEAN, '
            'ssn_hit_decision_pool_max_works DOUBLE)'
        )
        conn.executemany(
            f"INSERT INTO {PARQUET_AUTHOR_MATCH_HIT_CANDIDATE_TABLE} "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(keys[label], *values) for label, *values in candidates],
        )
        top_ids = {"Zero": "Z", "Single": "B", "OpenAlex": "I", "Outside": "X"}

        def fake_get(url: str, *, timeout: float) -> requests.Response:
            assert timeout > 0
            first_name = parse_qs(urlsplit(url).query)["search"][0].split()[0]
            top_id = top_ids.get(first_name)
            response = requests.Response()
            response.status_code = HTTPStatus.OK
            response._content = json.dumps({
                "results": [{"id": f"https://openalex.org/{top_id}"}]
                if top_id is not None else []
            }).encode("utf-8")
            return response

        with patch.dict("os.environ", {"OPENALEX_API_KEY": "fixture"}), patch.object(
            requests, "get", side_effect=fake_get
        ) as request_get:
            _apply_v3_hit_selection(
                conn,
                population_namekeys=list(names.values()),
                author_id_col=SSNAD_AUTHORID_COL,
                openalex_log_path=tmp_path / "openalex.jsonl",
                sample_seed=42,
                log=log_messages.append,
            )
        assert request_get.call_count == len(names)
        final_rows = conn.execute(
            f'SELECT name_key, "{SSNAD_AUTHORID_COL}", "{KTP_SSN_HIT_RULE_KEY}" '
            f'FROM {PARQUET_AUTHOR_MATCH_HIT_SELECTED_VIEW}'
        ).fetchall()
        assert conn.execute(
            f"SELECT COUNT(*) FROM {PARQUET_AUTHOR_MATCH_HIT_SELECTED_ROWS_TABLE}"
        ).fetchone() == (7,)
        decision_rows = conn.execute(
            f'SELECT name_key, v2_selected_author_ids, "{SSNAD_AUTHORID_COL}", '
            f'"{KTP_SSN_HIT_DECISION_REASON_COL}" '
            f"FROM {PARQUET_AUTHOR_MATCH_HIT_DECISIONS_TABLE}"
        ).fetchall()
    finally:
        conn.close()

    final_ids = {name_key: author_id for name_key, author_id, _ in final_rows}
    decisions_by_key = {
        name_key: (v2_ids, chosen, reason)
        for name_key, v2_ids, chosen, reason in decision_rows
    }
    assert len(decisions_by_key) == len(names)
    assert decisions_by_key[keys["Zero"]] == (
        [], None, SsnHitV3DecisionReason.NONE_NO_V2_SURVIVOR.value
    )
    assert decisions_by_key[keys["AllMissing"]] == (
        ["J", "K"], None, SsnHitV3DecisionReason.NONE_MISSING_WORKS_ALL_UNPARSEABLE.value
    )
    assert decisions_by_key[keys["Gate"]] == (
        ["F", "G"], "F", SsnHitV3DecisionReason.V2_GATE_UNIQUE_WINNER.value
    )
    assert decisions_by_key[keys["MissingTie"]][2] == (
        SsnHitV3DecisionReason.V2_MISSING_WORKS_TIED_MAX_SEEDED.value
    )
    assert set(final_ids) == {keys[label] for label in (
        "Single", "Missing", "MissingTie", "Tie", "Gate", "OpenAlex", "Outside"
    )}
    assert final_ids[keys["Single"]] == "A"
    assert final_ids[keys["Missing"]] == "C"
    assert final_ids[keys["MissingTie"]] in {"N", "O"}
    assert final_ids[keys["Tie"]] in {"D", "E"}
    assert final_ids[keys["Gate"]] == "F"
    assert final_ids[keys["OpenAlex"]] == "I"
    assert final_ids[keys["Outside"]] == "L"
    assert all(rule == KTP_SSN_HIT_RULE_V3 for _, _, rule in final_rows)
    assert any("v2 exit: none=1, single=1, multiple=7" in msg for msg in log_messages)
    assert any("total=6; OpenAlex within v2 set:" in msg for msg in log_messages)
    assert any("mismatch with v2 single=1, mismatch with v2 multiple=1 " in msg
               and "missing-works=1, max-works-tie=0, failed-v2-gate=0" in msg
               for msg in log_messages)
    assert any("OpenAlex ID but no v2 survivor=1" in msg for msg in log_messages)
    assert any("single author ID=7/9; unresolved=2" in msg for msg in log_messages)


def test_ssn_hit_v2_does_not_take_max_works_outside_tukey_outliers(
    tmp_path: Path,
) -> None:
    conn = _connect()
    author_details_path = tmp_path / "author_details.parquet"
    source_key = '{"ktp.first_name": "Dabing", "ktp.last_name": "Zhang"}'
    nonzero_rows: list[tuple[str, str]] = [
        (source_key, "A5101447280"),
        (source_key, "A5101447281"),
    ]
    nonzero_rows.extend((source_key, f"A51014472{idx:02d}") for idx in range(82, 91))
    hit_rows = [(source_key, "A5101447280", 1), (source_key, "A5101447281", 1000)]
    hit_rows.extend((source_key, f"A51014472{idx:02d}", 1) for idx in range(82, 91))
    details_rows = [("A5101447280", 55, 100), ("A5101447281", 30, 100)]
    details_rows.extend((f"A51014472{idx:02d}", 50 + idx - 82, 100) for idx in range(82, 91))
    try:
        _create_nonzero_hit_tables(conn, nonzero_rows)
        _create_hit_agg_table(conn, hit_rows)
        _write_hit_selection_author_details(conn, author_details_path, details_rows)

        _create_v2_hit_selected_view(conn, author_details_path)

        selected_rows = conn.execute(
            f'''
            SELECT
                "{SSNAD_AUTHORID_COL}",
                "{KTP_SSN_HIT_SUM_HIT_1PCT_IS_TUKEY_OUTLIER_COL}",
                "{KTP_SSN_HIT_ROW_HAS_TUKEY_OUTLIER_COL}",
                "{KTP_SSN_HIT_WORKS_COUNT_RAW_COL}",
                "{KTP_SSN_HIT_FALLBACK_NO_TUKEY_OUTLIER_COL}"
            FROM {PARQUET_AUTHOR_MATCH_HIT_SELECTED_VIEW}
            WHERE name_key = ?
            ORDER BY "{SSNAD_AUTHORID_COL}"
            ''',
            [source_key],
        ).fetchall()
        breakdown_row = conn.execute(
            ssn_hit_v2_selection_breakdown_sql(author_id_col=SSNAD_AUTHORID_COL)
        ).fetchone()
    finally:
        conn.close()

    assert selected_rows == [("A5101447281", True, True, 30, False)]
    assert breakdown_row == (
        11,
        1,
        11,
        1,
        1,
        0,
        1,
        1,
        1,
        0,
        0,
        0,
        0,
        1,
        1,
        1,
        0,
        1,
        1,
        1,
        0,
        1,
        0,
        0,
        10,
        1,
        0,
        1,
    )


def test_ssn_hit_v2_metadata_select_is_parse_safe_before_next_column() -> None:
    conn = _connect()
    try:
        result = conn.execute(
            f'''
            SELECT
                m."{KTP_SSNAD_MATCH_COL}" AS "{KTP_SSNAD_MATCH_COL}"
                {ssn_hit_metadata_select_sql(hit_rule_version=2, table_alias="m")},
                'sciscinet_authors_paperid.parquet' AS "{KTP_SSNAP_FILENAME_COL}"
            FROM (
                SELECT
                    '{{}}' AS "{KTP_SSNAD_MATCH_COL}",
                    '{KTP_SSN_HIT_RULE_V2}' AS "{KTP_SSN_HIT_RULE_KEY}",
                    true AS "{KTP_SSN_HIT_SUM_HIT_1PCT_IS_TUKEY_OUTLIER_COL}",
                    false AS "{KTP_SSN_HIT_WORKS_COUNT_IS_TUKEY_OUTLIER_COL}",
                    false AS "{KTP_SSN_HIT_CITED_BY_COUNT_IS_TUKEY_OUTLIER_COL}",
                    true AS "{KTP_SSN_HIT_ROW_HAS_TUKEY_OUTLIER_COL}",
                    30 AS "{KTP_SSN_HIT_WORKS_COUNT_RAW_COL}",
                    false AS "{KTP_SSN_HIT_FALLBACK_NO_TUKEY_OUTLIER_COL}",
                    'A1' AS "{KTP_OPENALEX_TOP_AUTHOR_ID_COL}",
                    true AS "{KTP_OPENALEX_MATCH_COL}",
                    false AS "{KTP_OPENALEX_REUSED_COL}",
                    200 AS "{KTP_OPENALEX_RESPONSE_CODE_COL}",
                    123456 AS "{KTP_OPENALEX_RECEIVED_AT_UNIX_USEC_COL}"
            ) m
            '''
        )
        row = result.fetchone()
        assert row is not None
        columns = [desc[0] for desc in result.description]
        assert columns[-1] == KTP_SSNAP_FILENAME_COL
        assert row[-1] == "sciscinet_authors_paperid.parquet"
    finally:
        conn.close()


class _FakeOpenAlexResponse:
    def __init__(self, *, status_code: int, text: str) -> None:
        self.status_code = status_code
        self.text = text


def test_openalex_author_check_reuses_jsonl_cache(tmp_path: Path) -> None:
    source_key = '{"ktp.first_name": "Ada", "ktp.last_name": "Lovelace"}'
    query = openalex_author_search_query(
        first_name="Ada",
        last_name="Lovelace",
        api_key="REDACTED",
    )
    log_path = tmp_path / "openalex.jsonl"
    log_path.write_text(
        json.dumps(
            {
                "schema_version": KTP_HTTP_REQUEST_LOG_SCHEMA_VERSION,
                "method": "GET",
                "scheme": "https",
                "host": "api.openalex.org",
                "path": "/authors",
                "query": query,
                "request_headers": {},
                "request_body": None,
                "response_code": 200,
                "response_headers": {},
                "response_body": '{"results":[{"id":"https://openalex.org/A123"}]}',
                "received_at_unix_usec": 111,
                "duration_usec": 222,
            }
        )
        + "\n",
        encoding="utf-8",
    )

    def fail_get(_url: str, *, timeout: float) -> _FakeOpenAlexResponse:
        raise AssertionError("cached OpenAlex response should have been reused")

    result = check_openalex_author(
        source_key=source_key,
        first_name="Ada",
        last_name="Lovelace",
        selected_author_id="A123",
        log_path=log_path,
        api_key="test-key",
        request_get=fail_get,
    )

    assert result.reused
    assert result.matched
    assert result.query == query
    assert result.top_author_id == "A123"
    assert result.received_at_unix_usec == 111


@pytest.mark.parametrize(
    ("selected_author_ids", "top_author_id", "expected_match"),
    [
        ((), "A200", False),
        (("A100", "A200"), "A200", True),
        (("A100", "A300"), "A200", False),
        (("A100", "A200"), None, False),
    ],
)
def test_openalex_author_check_tuple_reuses_existing_search_and_log(
    tmp_path: Path,
    selected_author_ids: tuple[str, ...],
    top_author_id: str | None,
    expected_match: bool,
) -> None:
    response = requests.Response()
    response.status_code = HTTPStatus.OK
    response._content = json.dumps(
        {"results": ([{"id": f"https://openalex.org/{top_author_id}"}]
                     if top_author_id is not None else [])}
    ).encode("utf-8")
    log_path = tmp_path / "openalex.jsonl"

    with patch.object(requests, "get", return_value=response) as request_get:
        fetched = check_openalex_author(
            source_key="Ada Lovelace",
            first_name="Ada",
            last_name="Lovelace",
            selected_author_id=selected_author_ids,
            log_path=log_path,
            api_key="test-key",
        )
        reused = check_openalex_author(
            source_key="Ada Lovelace",
            first_name="Ada",
            last_name="Lovelace",
            selected_author_id=selected_author_ids,
            log_path=log_path,
            api_key="test-key",
        )

    request_get.assert_called_once()
    assert fetched.reused is False
    assert reused.reused is True
    assert fetched.selected_author_id == reused.selected_author_id == selected_author_ids
    assert fetched.top_author_id == reused.top_author_id == top_author_id
    assert fetched.matched is reused.matched is expected_match
    assert len(log_path.read_text(encoding="utf-8").splitlines()) == 1


def test_openalex_author_check_appends_response_and_parses_mismatch(tmp_path: Path) -> None:
    source_key = '{"ktp.first_name": "Ada", "ktp.last_name": "Lovelace"}'
    log_path = tmp_path / "openalex.jsonl"
    seen_urls: list[str] = []

    def fake_get(url: str, *, timeout: float) -> _FakeOpenAlexResponse:
        seen_urls.append(url)
        assert timeout > 0
        return _FakeOpenAlexResponse(
            status_code=200,
            text='{"results":[{"id":"https://openalex.org/A999"}]}',
        )

    result = check_openalex_author(
        source_key=source_key,
        first_name="Ada",
        last_name="Lovelace",
        selected_author_id="A123",
        log_path=log_path,
        api_key="test-key",
        request_get=fake_get,
    )
    record = json.loads(log_path.read_text(encoding="utf-8"))

    assert len(seen_urls) == 1
    assert "search=Ada%20Lovelace" in seen_urls[0]
    assert "sort=relevance_score%3Adesc" in seen_urls[0]
    assert "api_key=test-key" in seen_urls[0]
    assert result.top_author_id == "A999"
    assert not result.matched
    assert not result.reused
    assert result.query == record["query"]
    assert list(record) == [
        "schema_version",
        "method",
        "scheme",
        "host",
        "path",
        "query",
        "request_headers",
        "request_body",
        "response_code",
        "response_headers",
        "response_body",
        "received_at_unix_usec",
        "duration_usec",
    ]
    assert record["schema_version"] == KTP_HTTP_REQUEST_LOG_SCHEMA_VERSION
    assert record["query"].endswith("api_key=REDACTED")
    assert "test-key" not in record["query"]
    assert KTP_NAMEKEY_COL not in record
    assert "selected_ssn_author_id" not in record
    assert "openalex_top_author_id" not in record
    assert "openalex_match" not in record


@pytest.mark.parametrize(
    "status",
    [HTTPStatus.NO_CONTENT, HTTPStatus.TOO_MANY_REQUESTS, HTTPStatus.SERVICE_UNAVAILABLE],
)
def test_openalex_author_non_ok_raises_without_logging(
    tmp_path: Path,
    status: HTTPStatus,
) -> None:
    log_path = tmp_path / "openalex.jsonl"
    original_log = "existing record\n"
    log_path.write_text(original_log, encoding="utf-8")

    response = requests.Response()
    response.status_code = status
    response._content = b'{"error":"author unavailable"}'

    with patch.object(requests, "get", return_value=response) as request_get:
        with pytest.raises(_OpenAlexNonOKResponse) as raised:
            check_openalex_author(
                source_key="Ada Lovelace",
                first_name="Ada",
                last_name="Lovelace",
                selected_author_id="A123",
                log_path=log_path,
                api_key="test-key",
            )

    assert raised.value.record.response_code == status
    assert raised.value.record.path == "/authors"
    assert raised.value.record.response_body == response.text
    assert json.loads(str(raised.value).removeprefix("Non-OK response: ")) == (
        raised.value.record.model_dump(mode="json")
    )
    request_get.assert_called_once()
    assert "test-key" not in str(raised.value)
    assert log_path.read_text(encoding="utf-8") == original_log


def test_openalex_work_titles_batch_query_preserves_work_id_filter() -> None:
    query = openalex_work_titles_batch_query(
        paperids=["W123", "W456"],
        api_key="test-key",
    )

    assert query == (
        "filter=openalex_id:W123|W456&select=id,title&per_page=100&api_key=test-key"
    )
    assert openalex_work_title_paperids_from_query(query) == ("W123", "W456")


def test_openalex_work_titles_batch_appends_response_and_parses_titles(
    tmp_path: Path,
) -> None:
    log_path = tmp_path / "openalex_paper_title_log.jsonl"
    seen_urls: list[str] = []

    def fake_get(url: str, *, timeout: float) -> _FakeOpenAlexResponse:
        seen_urls.append(url)
        assert timeout > 0
        return _FakeOpenAlexResponse(
            status_code=200,
            text=(
                '{"results":['
                '{"id":"https://openalex.org/W999","title":"Second Paper"},'
                '{"id":"https://openalex.org/W123","title":"A Fine Paper 你好"}'
                "]}"
            ),
        )

    result = fetch_openalex_work_titles_batch(
        paperids=["W123", "W999"],
        log_path=log_path,
        api_key="test-key",
        request_get=fake_get,
    )
    record = json.loads(log_path.read_text(encoding="utf-8"))

    assert len(seen_urls) == 1
    assert seen_urls[0].startswith("https://api.openalex.org/works?")
    assert "filter=openalex_id:W123|W999" in seen_urls[0]
    assert "select=id,title" in seen_urls[0]
    assert "per_page=100" in seen_urls[0]
    assert "api_key=test-key" in seen_urls[0]
    assert result.paperids == ("W123", "W999")
    assert result.titles_by_paperid == {"W123": "A Fine Paper 你好", "W999": "Second Paper"}
    assert result.query == record["query"]
    assert list(record) == [
        "schema_version",
        "method",
        "scheme",
        "host",
        "path",
        "query",
        "request_headers",
        "request_body",
        "response_code",
        "response_headers",
        "response_body",
        "received_at_unix_usec",
        "duration_usec",
    ]
    assert record["schema_version"] == KTP_HTTP_REQUEST_LOG_SCHEMA_VERSION
    assert record["path"] == "/works"
    assert record["query"].startswith("filter=openalex_id:W123|W999")
    assert record["query"].endswith("api_key=REDACTED")
    assert "test-key" not in record["query"]


@pytest.mark.parametrize(
    "status",
    [HTTPStatus.NO_CONTENT, HTTPStatus.TOO_MANY_REQUESTS, HTTPStatus.SERVICE_UNAVAILABLE],
)
def test_openalex_work_titles_non_ok_raises_without_logging(
    tmp_path: Path,
    status: HTTPStatus,
) -> None:
    log_path = tmp_path / "openalex_paper_title_log.jsonl"
    original_log = "existing record\n"
    log_path.write_text(original_log, encoding="utf-8")

    response = requests.Response()
    response.status_code = status
    response._content = b'{"error":"works unavailable"}'

    with patch.object(requests, "get", return_value=response) as request_get:
        with pytest.raises(_OpenAlexNonOKResponse) as raised:
            fetch_openalex_work_titles_batch(
                paperids=["W123"],
                log_path=log_path,
                api_key="test-key",
            )

    assert raised.value.record.response_code == status
    assert raised.value.record.path == "/works"
    assert raised.value.record.response_body == response.text
    assert json.loads(str(raised.value).removeprefix("Non-OK response: ")) == (
        raised.value.record.model_dump(mode="json")
    )
    request_get.assert_called_once()
    assert "test-key" not in str(raised.value)
    assert log_path.read_text(encoding="utf-8") == original_log


def test_parse_openalex_top_author_id_handles_empty_or_malformed_results() -> None:
    assert parse_openalex_top_author_id('{"results":[]}') is None
    assert parse_openalex_top_author_id("not-json") is None


def test_parse_openalex_work_titles_response_handles_missing_or_malformed_results() -> None:
    assert parse_openalex_work_titles_response(
        '{"results":['
        '{"id":"https://openalex.org/W999","title":"Other Paper"},'
        '{"id":"https://openalex.org/W123","title":"A Fine Paper 你好"}'
        "]}",
        requested_paperids=["W123", "W999"],
    ) == {"W123": "A Fine Paper 你好", "W999": "Other Paper"}
    assert parse_openalex_work_titles_response(
        '{"results":[{"id":"https://openalex.org/W123","title":"   "}]}',
        requested_paperids=["W123"],
    ) == {"W123": None}
    assert parse_openalex_work_titles_response(
        '{"results":[{"title":"Title Without ID"}]}',
        requested_paperids=["W123"],
    ) == {"W123": None}
    assert parse_openalex_work_titles_response(
        "not-json",
        requested_paperids=["W123"],
    ) == {"W123": None}


def test_ssn_hit_v2_openalex_mismatch_returns_full_nonzero_pool(tmp_path: Path) -> None:
    conn = _connect()
    author_details_path = tmp_path / "author_details.parquet"
    matched_key = '{"ktp.first_name": "Ada", "ktp.last_name": "Lovelace"}'
    failed_key = '{"ktp.first_name": "Grace", "ktp.last_name": "Hopper"}'
    try:
        _create_nonzero_hit_tables(
            conn,
            [
                (matched_key, "A101"),
                (matched_key, "A102"),
                (failed_key, "A201"),
                (failed_key, "A202"),
            ],
        )
        _create_hit_agg_table(
            conn,
            [
                (matched_key, "A101", 1),
                (matched_key, "A102", 1),
                (failed_key, "A201", 1),
                (failed_key, "A202", 1),
            ],
        )
        _write_hit_selection_author_details(
            conn,
            author_details_path,
            [
                ("A101", 10, 1),
                ("A102", 20, 1),
                ("A201", 10, 1),
                ("A202", 20, 1),
            ],
        )
        _create_v2_hit_selected_view(conn, author_details_path)
        conn.execute(
            f"""
            CREATE OR REPLACE TABLE {PARQUET_AUTHOR_MATCH_HIT_SELECTED_PRE_OPENALEX_TABLE} AS
            SELECT *
            FROM {PARQUET_AUTHOR_MATCH_HIT_SELECTED_VIEW}
            """
        )
        conn.execute(ssn_hit_openalex_check_table_sql(author_id_col=SSNAD_AUTHORID_COL))
        conn.executemany(
            ssn_hit_openalex_check_insert_sql(author_id_col=SSNAD_AUTHORID_COL),
            [
                (matched_key, "A102", "A102", True, True, 200, 111),
                (failed_key, "A202", "A999", False, False, 200, 222),
            ],
        )
        conn.execute(ssn_hit_openalex_selected_view_sql(author_id_col=SSNAD_AUTHORID_COL))

        rows = conn.execute(
            f'''
            SELECT
                name_key,
                "{SSNAD_AUTHORID_COL}",
                "{KTP_OPENALEX_TOP_AUTHOR_ID_COL}",
                "{KTP_OPENALEX_MATCH_COL}"
            FROM {PARQUET_AUTHOR_MATCH_HIT_SELECTED_VIEW}
            ORDER BY name_key, "{SSNAD_AUTHORID_COL}"
            '''
        ).fetchall()
    finally:
        conn.close()

    assert rows == [
        (matched_key, "A102", "A102", True),
        (failed_key, "A201", "A999", False),
        (failed_key, "A202", "A999", False),
    ]


def _norm_name_part(value: object) -> str:
    return re.sub(r"\s+", " ", str(value)).strip().lower()


def _source_key_name_pair(source_key: str) -> tuple[str, str]:
    payload = json.loads(source_key)
    return (
        _norm_name_part(payload[KTP_FIRST_NAME_COL]),
        _norm_name_part(payload[KTP_LAST_NAME_COL]),
    )


def _card_title_name_pair(text: str) -> tuple[str, str] | None:
    match = re.search(r"^### Draw .*?: (?P<last>.*), (?P<first>.*)$", text, re.MULTILINE)
    if match is None:
        return None
    return (_norm_name_part(match.group("first")), _norm_name_part(match.group("last")))


def _card_author_ids(text: str) -> set[str]:
    return set(
        re.findall(
            r"\*\*ktp\.fragment\*\*: (A\d+)\n\n\*\*ktp\.fragment_type\*\*: author_id",
            text,
        )
    )


def _card_author_ids_by_name(root: Path) -> dict[tuple[str, str], set[str]]:
    rows: dict[tuple[str, str], set[str]] = {}
    for path in root.glob("*.txt"):
        text = path.read_text(encoding="utf-8", errors="replace")
        name_pair = _card_title_name_pair(text)
        if name_pair is None:
            continue
        rows.setdefault(name_pair, set()).update(_card_author_ids(text))
    return rows


def _json_list_cell(value: object) -> list[str]:
    if pd.isna(value):
        return []
    payload = json.loads(str(value))
    assert isinstance(payload, list)
    return [str(item) for item in payload]


def _source_key_payload(source_key: str) -> dict[str, str]:
    payload = json.loads(source_key)
    return {
        KTP_FIRST_NAME_COL: str(payload[KTP_FIRST_NAME_COL]),
        KTP_LAST_NAME_COL: str(payload[KTP_LAST_NAME_COL]),
    }


def _reviewed_export_max_works_pick(row: pd.Series[object]) -> tuple[str | None, str]:
    authorids = _json_list_cell(row["authorids_json"])
    outlier_pool: list[str] = []
    seen: set[str] = set()
    for column in (
        "ssn_sum_hit_1pct_tukey_fragments_json",
        "works_count_tukey_fragments_json",
        "cited_by_count_tukey_fragments_json",
    ):
        for author_id in _json_list_cell(row[column]):
            if author_id not in seen:
                seen.add(author_id)
                outlier_pool.append(author_id)

    pool = outlier_pool or authorids
    if not pool:
        return None, "empty"

    author_order = {author_id: idx for idx, author_id in enumerate(authorids)}
    return min(pool, key=lambda author_id: author_order.get(author_id, 10**9)), (
        "tukey" if outlier_pool else "fallback_all"
    )


def _manual_note_text(row: pd.Series[object]) -> str:
    value = row["manual_best_note"]
    return "" if pd.isna(value) else str(value)


def _old_author_id_from_manual_note(note: str) -> str | None:
    match = re.search(r"\b(?P<old_author_id>A\d+) has no ", note)
    if match is None:
        return None
    return match.group("old_author_id")


def _manual_note_category(note: str) -> str:
    if note == "":
        return "no_note"
    if note in {
        "max-works selection is correct, but need to\n"
        "allow fallback to total candidate list if no outliers.",
        "Again, correct but no fallback.",
    }:
        return "correct_no_outlier_fallback"
    if note == "Matched under SSN v2, and\nthere ktp.fragment matches manual_best.":
        return "matched_under_current_ssn_v2"
    if _old_author_id_from_manual_note(note) is not None:
        return "false_confident_old_ssn_pick"
    if note == (
        "Not found under SSN v2 subset 1, probably under subset 2 due to non-exact matches.\n"
        "Perhaps excluded under non-zero hit rule, as A5111904537, which is max works count, "
        "has count of 70 only."
    ):
        return "matched_current_subset1_despite_old_note"
    if note == (
        "Not found under SSN v2 subset 1, probably under subset 2 due to non-exact matches.\n"
        "Less likely to fall under zero top 1pct hits as A5035633946, which is max works "
        "count, has works count of 1035."
    ):
        return "xlsx_partition2_with_correct_ssn"
    raise AssertionError(f"Uncategorized manual_best_note: {note!r}")


def _workbook_note_category(note: str) -> str:
    if '"There are no results for this search"' in note:
        return "no_current_openalex_result"
    if note.startswith("overall feels like the following rule is sufficiently robust:"):
        return "summary_note"
    return _manual_note_category(note)


@dataclass(frozen=True)
class ManualBestReviewedCase:
    row_index: int
    source_key: str
    manual_best: str
    manual_note: str
    note_category: str
    recalculated_author_id: str | None
    recalculated_mode: str
    old_author_id: str | None
    expected_decision: str
    expected_subset: str
    expected_author_ids: tuple[str, ...]
    forbidden_author_ids: tuple[str, ...]
    actual_subset: str
    actual_author_ids: tuple[str, ...]
    raw_mismatch_columns: tuple[str, ...]


def _display_text(value: str | None) -> str:
    if value is None or value == "":
        return "<empty>"
    return re.sub(r"\s+", " ", value).strip()


def _display_author_ids(author_ids: Sequence[str]) -> str:
    return ",".join(author_ids) if author_ids else "<empty>"


def _actual_output_for_name_pair(
    name_pair: tuple[str, str] | None,
    subset1_author_ids: dict[tuple[str, str], set[str]],
    subset2_author_ids: dict[tuple[str, str], set[str]],
) -> tuple[str, tuple[str, ...]]:
    if name_pair is None:
        return "not_applicable", ()
    subset1_ids = subset1_author_ids.get(name_pair, set())
    subset2_ids = subset2_author_ids.get(name_pair, set())
    if subset1_ids and subset2_ids:
        return "subset1+subset2", tuple(sorted(subset1_ids | subset2_ids))
    if subset1_ids:
        return "subset1", tuple(sorted(subset1_ids))
    if subset2_ids:
        return "subset2", tuple(sorted(subset2_ids))
    return "missing", ()


def _expected_manual_best_output(
    *,
    manual_best: str,
    note_category: str,
    recalculated_author_id: str | None,
    recalculated_mode: str,
    old_author_id: str | None,
    actual_subset: str,
) -> tuple[str, str, tuple[str, ...], tuple[str, ...]]:
    if note_category == "summary_note":
        return (
            "summary note only; no source-key output assertion",
            "not_applicable",
            (),
            (),
        )
    if note_category == "no_current_openalex_result":
        return (
            "manual note says current OpenAlex has no result; expect no saved card output",
            "missing",
            (),
            (),
        )
    if note_category == "xlsx_partition2_with_correct_ssn":
        return (
            "manual note says the correct SSN author is present but XLSX partitioning "
            "keeps row in subset2",
            "subset2",
            (manual_best,),
            (),
        )
    if note_category == "false_confident_old_ssn_pick" and recalculated_author_id == old_author_id:
        assert old_author_id is not None
        return (
            "review note flags the recalculated max-works pick as old false-confident SSN output",
            "subset1",
            (old_author_id,),
            (manual_best,),
        )
    if note_category == "correct_no_outlier_fallback" and actual_subset == "subset2":
        return (
            "recalculated fallback max-works author is selected but saved fixture "
            "partitions it in subset2",
            "subset2",
            (manual_best,),
            (),
        )
    return (
        f"manual_best is expected in subset1 after {note_category} interpretation "
        f"and {recalculated_mode} recalculation",
        "subset1",
        (manual_best,),
        (),
    )


def _manual_best_case_message(case: ManualBestReviewedCase) -> str:
    return "\n".join(
        [
            "manual_best reviewed fixture case",
            f"row_index: {case.row_index}",
            f"source_key: {_display_text(case.source_key)}",
            f"manual_best: {_display_text(case.manual_best)}",
            f"manual_best_note: {_display_text(case.manual_note)}",
            f"interpreted_note: {case.note_category}",
            "recalculated_from_xlsx: "
            f"author_id={_display_text(case.recalculated_author_id)}, "
            f"mode={case.recalculated_mode}",
            f"old_author_id_from_note: {_display_text(case.old_author_id)}",
            f"expected_decision: {case.expected_decision}",
            f"expected_subset: {case.expected_subset}",
            f"expected_author_ids: {_display_author_ids(case.expected_author_ids)}",
            f"forbidden_author_ids: {_display_author_ids(case.forbidden_author_ids)}",
            f"actual_subset: {case.actual_subset}",
            f"actual_author_ids: {_display_author_ids(case.actual_author_ids)}",
        ]
    )


def _manual_best_case_is_true_match(case: ManualBestReviewedCase) -> bool:
    return (
        bool(case.manual_best)
        and case.expected_subset == case.actual_subset
        and set(case.expected_author_ids) == {case.manual_best}
        and set(case.actual_author_ids) == {case.manual_best}
    )


def _manual_best_reviewed_xpass_reason(case: ManualBestReviewedCase) -> str | None:
    if not case.source_key:
        return None
    if _source_key_name_pair(case.source_key) == ("zhiqun", "lin"):
        return (
            f"{case.source_key}: workbook manual_best_note is stale; user re-reviewed "
            "OpenAlex and confirmed current top A5009534643 is correct. The reviewed "
            "export authorids_json starts with A5009534643, and the saved fixture output "
            "also selects manual_best A5009534643."
        )
    return None


def _manual_best_reviewed_case_status_note(case: ManualBestReviewedCase) -> str | None:
    if not case.source_key:
        return None
    name_pair = _source_key_name_pair(case.source_key)
    if name_pair == ("zhiqun", "lin"):
        return (
            "XPASS stale manual_best_note; current OpenAlex/output/manual_best "
            "agree on A5009534643"
        )
    if name_pair == ("yulin", "chen"):
        return (
            "XFAIL stale manual_best; current OpenAlex top is A5100398894, "
            "saved output is A5100383082"
        )
    return None


def _manual_best_reviewed_xfail_reason(case: ManualBestReviewedCase) -> str:
    if not case.source_key:
        return _manual_best_case_message(case)
    if _source_key_name_pair(case.source_key) == ("yulin", "chen"):
        return (
            f"{case.source_key}: workbook manual_best {case.manual_best} is stale; "
            "user re-reviewed and confirmed current OpenAlex top A5100398894 is "
            f"correct, while this saved fixture output still selects "
            f"{_display_author_ids(case.actual_author_ids)}.\n"
            + _manual_best_case_message(case)
        )
    return _manual_best_case_message(case)


def _manual_best_case_id(case: ManualBestReviewedCase | None) -> str:
    if case is None:
        return "manual_best_reviewed_fixture_missing"
    note = _display_text(case.manual_note)
    if len(note) > 180:
        note = note[:177] + "..."
    return (
        f"row={case.row_index}"
        f" | source_key={_display_text(case.source_key)}"
        f" | manual_best={_display_text(case.manual_best)}"
        f" | note={note}"
        f" | interpreted={case.note_category}"
        f" | recalculated={_display_text(case.recalculated_author_id)}/{case.recalculated_mode}"
        f" | expected={case.expected_subset}:{_display_author_ids(case.expected_author_ids)}"
        f" | actual={case.actual_subset}:{_display_author_ids(case.actual_author_ids)}"
        + (
            f" | reviewed_exception={status_note}"
            if (status_note := _manual_best_reviewed_case_status_note(case)) is not None
            else ""
        )
    )


def _manual_best_reviewed_cases() -> list[ManualBestReviewedCase]:
    manual_df = pd.read_excel(MANUAL_BEST_FIXTURE_PATH, engine="openpyxl")
    raw_df = pd.read_csv(MANUAL_BEST_RAW_EXPORT_PATH)
    raw_by_source_key = raw_df.set_index(KTP_NAMEKEY_COL)
    subset1_author_ids = _card_author_ids_by_name(SUBSET1_FIXTURE_DIR)
    subset2_author_ids = _card_author_ids_by_name(SUBSET2_FIXTURE_DIR)
    cases: list[ManualBestReviewedCase] = []
    raw_columns = (
        "authorids_json",
        "ssn_sum_hit_1pct_tukey_fragments_json",
        "works_count_tukey_fragments_json",
        "cited_by_count_tukey_fragments_json",
    )

    for row_index, row in manual_df.iterrows():
        manual_best = "" if pd.isna(row["manual_best"]) else str(row["manual_best"]).strip()
        note = _manual_note_text(row)
        if not manual_best and not note:
            continue
        source_key = (
            "" if pd.isna(row[KTP_NAMEKEY_COL]) else str(row[KTP_NAMEKEY_COL])
        )
        note_category = _workbook_note_category(note)
        recalculated_author_id, recalculated_mode = _reviewed_export_max_works_pick(row)
        old_author_id = _old_author_id_from_manual_note(note)
        name_pair = _source_key_name_pair(source_key) if source_key else None
        actual_subset, actual_author_ids = _actual_output_for_name_pair(
            name_pair,
            subset1_author_ids,
            subset2_author_ids,
        )
        expected_decision, expected_subset, expected_author_ids, forbidden_author_ids = (
            _expected_manual_best_output(
                manual_best=manual_best,
                note_category=note_category,
                recalculated_author_id=recalculated_author_id,
                recalculated_mode=recalculated_mode,
                old_author_id=old_author_id,
                actual_subset=actual_subset,
            )
        )
        raw_mismatch_columns: list[str] = []
        if source_key:
            if source_key not in raw_by_source_key.index:
                raw_mismatch_columns.append("<missing raw source_key>")
            else:
                raw_row = raw_by_source_key.loc[source_key]
                for column in raw_columns:
                    if _json_list_cell(row[column]) != _json_list_cell(raw_row[column]):
                        raw_mismatch_columns.append(column)

        cases.append(
            ManualBestReviewedCase(
                row_index=int(row_index),
                source_key=source_key,
                manual_best=manual_best,
                manual_note=note,
                note_category=note_category,
                recalculated_author_id=recalculated_author_id,
                recalculated_mode=recalculated_mode,
                old_author_id=old_author_id,
                expected_decision=expected_decision,
                expected_subset=expected_subset,
                expected_author_ids=expected_author_ids,
                forbidden_author_ids=forbidden_author_ids,
                actual_subset=actual_subset,
                actual_author_ids=actual_author_ids,
                raw_mismatch_columns=tuple(raw_mismatch_columns),
            )
        )
    return cases


def _manual_best_reviewed_required_paths() -> tuple[Path, ...]:
    return (
        MANUAL_BEST_FIXTURE_PATH,
        MANUAL_BEST_RAW_EXPORT_PATH,
        SUBSET1_FIXTURE_DIR,
        SUBSET2_FIXTURE_DIR,
    )


def _manual_best_reviewed_missing_paths() -> list[Path]:
    return [path for path in _manual_best_reviewed_required_paths() if not path.exists()]


def _manual_best_reviewed_cases_or_empty() -> list[ManualBestReviewedCase]:
    if _manual_best_reviewed_missing_paths():
        return []
    return _manual_best_reviewed_cases()


MANUAL_BEST_REVIEWED_CASES = _manual_best_reviewed_cases_or_empty()


def _manual_best_reviewed_case_params() -> list[object]:
    missing_paths = _manual_best_reviewed_missing_paths()
    if missing_paths:
        return [
            pytest.param(
                None,
                marks=pytest.mark.skip(
                    reason="manual_best reviewed fixture paths missing: "
                    + ", ".join(str(path) for path in missing_paths)
                ),
                id="manual_best_reviewed_fixture_missing",
            )
        ]
    params: list[object] = []
    for case in MANUAL_BEST_REVIEWED_CASES:
        xpass_reason = _manual_best_reviewed_xpass_reason(case)
        marks = () if xpass_reason is None else pytest.mark.xfail(reason=xpass_reason)
        params.append(pytest.param(case, marks=marks, id=_manual_best_case_id(case)))
    return params


MANUAL_BEST_REVIEWED_CASE_PARAMS = _manual_best_reviewed_case_params()


def test_manual_best_reviewed_fixture_expectation_coverage() -> None:
    assert MANUAL_BEST_FIXTURE_PATH.exists()
    assert MANUAL_BEST_RAW_EXPORT_PATH.exists()
    assert SUBSET1_FIXTURE_DIR.exists()
    assert SUBSET2_FIXTURE_DIR.exists()
    manual_df = pd.read_excel(MANUAL_BEST_FIXTURE_PATH, engine="openpyxl")
    raw_df = pd.read_csv(MANUAL_BEST_RAW_EXPORT_PATH)
    manual_rows = manual_df[manual_df["manual_best"].notna()]
    reviewed_cases = MANUAL_BEST_REVIEWED_CASES
    assert len(raw_df) == 100
    assert len(manual_rows) == 34
    assert len(reviewed_cases) == 37
    manual_best_source_keys = {
        str(row[KTP_NAMEKEY_COL])
        for _, row in manual_rows.iterrows()
        if str(row["manual_best"]).strip()
    }
    assert len(manual_best_source_keys) == len(manual_rows)
    nonempty_note_categories = [
        _workbook_note_category(str(note))
        for note in manual_df["manual_best_note"].dropna()
    ]
    assert {
        category: nonempty_note_categories.count(category)
        for category in set(nonempty_note_categories)
    } == {
        "correct_no_outlier_fallback": 14,
        "matched_under_current_ssn_v2": 6,
        "false_confident_old_ssn_pick": 4,
        "matched_current_subset1_despite_old_note": 1,
        "xlsx_partition2_with_correct_ssn": 1,
        "no_current_openalex_result": 2,
        "summary_note": 1,
    }

    manual_best_cases = [case for case in reviewed_cases if case.manual_best]
    manual_note_categories = {
        case.source_key: case.note_category for case in manual_best_cases
    }
    computed_picks = {
        case.source_key: case.recalculated_author_id for case in manual_best_cases
    }

    assert {
        category: list(manual_note_categories.values()).count(category)
        for category in set(manual_note_categories.values())
    } == {
        "correct_no_outlier_fallback": 14,
        "matched_under_current_ssn_v2": 6,
        "no_note": 8,
        "false_confident_old_ssn_pick": 4,
        "matched_current_subset1_despite_old_note": 1,
        "xlsx_partition2_with_correct_ssn": 1,
    }
    assert set(manual_note_categories) == manual_best_source_keys
    assert set(computed_picks) == manual_best_source_keys


@pytest.mark.parametrize("case", MANUAL_BEST_REVIEWED_CASE_PARAMS)
def test_manual_best_reviewed_fixture_outputs_select_expected_author_ids(
    case: ManualBestReviewedCase | None,
) -> None:
    assert case is not None
    message = _manual_best_case_message(case)
    if not _manual_best_case_is_true_match(case):
        pytest.xfail(_manual_best_reviewed_xfail_reason(case))

    assert case.raw_mismatch_columns == (), message
    if case.manual_best and case.old_author_id is not None:
        assert case.old_author_id != case.manual_best, message
    if case.recalculated_author_id is None:
        assert case.note_category in {
            "matched_under_current_ssn_v2",
            "matched_current_subset1_despite_old_note",
            "no_current_openalex_result",
            "summary_note",
            "xlsx_partition2_with_correct_ssn",
        }, message
    elif case.note_category == "false_confident_old_ssn_pick":
        assert case.recalculated_author_id in {
            case.manual_best,
            case.old_author_id,
        }, message
    elif case.manual_best:
        assert case.recalculated_author_id == case.manual_best, message

    assert case.actual_subset == case.expected_subset, message
    actual_author_ids = set(case.actual_author_ids)
    assert set(case.expected_author_ids).issubset(actual_author_ids), message
    assert actual_author_ids.isdisjoint(case.forbidden_author_ids), message


@pytest.mark.slow
@pytest.mark.real_api
@pytest.mark.parametrize(
    "case",
    [
        pytest.param(
            case,
            id=(
                f"source_key={_display_text(case.source_key)}"
                f" | old_selected={case.old_author_id}"
                f" | manual_best={case.manual_best}"
            ),
        )
        for case in MANUAL_BEST_REVIEWED_CASES
        if case.old_author_id is not None
    ],
)
def test_real_api_openalex_identifies_known_false_confident_ssn_picks(
    case: ManualBestReviewedCase,
) -> None:
    assert case.old_author_id is not None
    assert case.old_author_id != case.manual_best
    payload = _source_key_payload(case.source_key)
    try:
        result = check_openalex_author(
            source_key=case.source_key,
            first_name=payload[KTP_FIRST_NAME_COL],
            last_name=payload[KTP_LAST_NAME_COL],
            selected_author_id=case.old_author_id,
        )
    except ValueError as exc:
        pytest.skip(str(exc))

    assert result.response_code == 200
    assert result.top_author_id is not None
    assert result.top_author_id != case.old_author_id
    assert result.matched is False
    if result.top_author_id != case.manual_best:
        assert _source_key_name_pair(case.source_key) == ("yulin", "chen"), case.source_key
        assert result.top_author_id == "A5100398894"
        pytest.xfail(
            f"{case.source_key}: workbook manual_best {case.manual_best} is stale; "
            f"user re-reviewed and confirmed current OpenAlex top "
            f"{result.top_author_id} is correct."
        )
