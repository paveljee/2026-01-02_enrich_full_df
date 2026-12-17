from __future__ import annotations

from typing import Final

import duckdb
import pandas as pd
from duckdb import DuckDBPyConnection

from .data_models import InnerDict, NameKey, OuterDict
from .duckdb_utils import duckdb_quote_identifier, register_frame
from .jsonlines import dumps_jsonlines, loads_jsonlines
from .schema import INNERDICT_TABLE_SCHEMA, SAMPLES_WITH_NAMES_VIEW
from .vars import (
    DRAW_LABEL,
    DRAW_PILOT_PREFIX,
    KTP_FIRST_NAME_COL,
    KTP_INNERDICT_JSONLINES_COL,
    KTP_LAST_NAME_COL,
    KTP_NAMEKEY_COL,
    VALID_DRAW_NUMBER_PATTERN,
)

_DRAW_ERROR_PREFIX: Final[str] = "Invalid draw: "


def outerdict_keys_message(key_count: int) -> str:
    return f"OuterDict keys: {key_count}"


def archived_outerdict_message(description: str, key_count: int, location: str) -> str:
    return f"Archive {description}: {key_count} key(s) in {location}."


def more_excluded_message(count: int, unit: str) -> str:
    return f"...and {count} more excluded {unit}(s)."


def excluded_name_condition_sql(first_name_expr: str, last_name_expr: str) -> str:
    return f"""{first_name_expr} IS NULL
    OR {last_name_expr} IS NULL
    OR {first_name_expr} = ''
    OR {last_name_expr} = ''"""


def draw_order_sql(draw: str) -> tuple[str, str, str]:
    """
    Build SQL expressions for sorting draw values.

    Sort `pilot.*` draws first (by numeric suffix), followed by numeric
    draws (by numeric value). Add no support for invalid draws.

    The returned expressions define three ascending ORDER BY keys:
        pilot_clause:   0 for pilot draws, 1 for numeric draws.
        numeric_clause: Numeric suffix for pilot draws, numeric value otherwise.
        text_clause:    Original draw as VARCHAR, used to break ties.

    Args:
        draw: SQL expression or column name containing the draw value.

    Returns:
        A tuple of SQL expressions (pilot_clause, numeric_clause,
        text_clause) to use in an ORDER BY clause.

    Note:
        When the generated SQL is executed, DuckDB raises
        InvalidInputException naming the draw value.
    """

    draw_as_varchar = f"CAST({draw} AS VARCHAR)"
    pilot_clause = (
        f"CASE WHEN starts_with({draw_as_varchar}, '{DRAW_PILOT_PREFIX}') THEN 0 "
        f"ELSE 1 END"
    )
    numeric_text = (
        f"CASE WHEN starts_with({draw_as_varchar}, '{DRAW_PILOT_PREFIX}') "
        f"THEN substr({draw_as_varchar}, {len(DRAW_PILOT_PREFIX) + 1}) "
        f"ELSE {draw_as_varchar} END"
    )
    numeric_clause = (
        f"CASE WHEN COALESCE(regexp_full_match({draw_as_varchar}, "
        f"'{VALID_DRAW_NUMBER_PATTERN}'), FALSE) "
        f"AND TRY_CAST({numeric_text} AS BIGINT) IS NOT NULL "
        f"THEN CAST({numeric_text} AS BIGINT) "
        f"ELSE CAST(error('{_DRAW_ERROR_PREFIX}' || "
        f"COALESCE({draw_as_varchar}, 'NULL')) AS BIGINT) END"
    )
    return pilot_clause, numeric_clause, draw_as_varchar


def ordered_sample_name_pairs_sql(*, excluded: bool = False) -> str:
    first = f'"{KTP_FIRST_NAME_COL}"'
    last = f'"{KTP_LAST_NAME_COL}"'
    invalid = excluded_name_condition_sql(first, last)
    predicate = f"({invalid})" if excluded else f"NOT ({invalid})"
    draw_order = ", ".join(draw_order_sql(f'"{DRAW_LABEL}"'))
    return f"""
        SELECT {first}, {last}
        FROM {SAMPLES_WITH_NAMES_VIEW}
        WHERE {predicate}
        QUALIFY row_number() OVER (
            PARTITION BY {first}, {last}
            ORDER BY {draw_order}
        ) = 1
        ORDER BY {draw_order}, {first}, {last}
    """


def ordered_sample_name_keys(conn: duckdb.DuckDBPyConnection) -> list[NameKey]:
    return [
        NameKey(first_name=first, last_name=last)
        for first, last in conn.execute(ordered_sample_name_pairs_sql()).fetchall()
    ]


def distinct_nonempty_name_keys(
    conn: DuckDBPyConnection, source_relation: str
) -> list[NameKey]:
    first = f'"{KTP_FIRST_NAME_COL}"'
    last = f'"{KTP_LAST_NAME_COL}"'
    rows = conn.execute(
        f"""
        SELECT DISTINCT {first}, {last}
        FROM {source_relation}
        WHERE NOT ({excluded_name_condition_sql(first, last)})
        """
    ).fetchall()
    return [NameKey(first_name=first, last_name=last) for first, last in rows]


def materialize_innerdicts_from_rows_table(
    conn: duckdb.DuckDBPyConnection,
    *,
    source_relation: str,
    table_name: str,
) -> tuple[int, int]:
    """Persist ordered flat rows under the common two-column JSONL contract.

    DuckDB exposes ``SUM(INTEGER)`` as ``HUGEINT``, which pandas converts to a
    float. Producers must cast domain-bounded aggregates to ``BIGINT`` before
    this boundary so integer payloads remain integers. Other pandas missing
    values are normalized to JSON ``null`` here.

    Returns ``(source_key_count, innerdict_record_count)``.
    """
    source_schema = conn.execute(
        f"DESCRIBE SELECT * FROM {source_relation}"
    ).fetchall()
    source_columns = [str(row[0]) for row in source_schema]
    if KTP_NAMEKEY_COL not in source_columns:
        raise ValueError(
            f"Innerdict source relation '{source_relation}' is missing "
            f"'{KTP_NAMEKEY_COL}'."
        )

    hugeint_columns = [
        str(row[0]) for row in source_schema if str(row[1]).upper() == "HUGEINT"
    ]
    if hugeint_columns:
        columns = ", ".join(hugeint_columns)
        raise ValueError(
            f"Innerdict source relation '{source_relation}' contains HUGEINT "
            f"column(s): {columns}. Cast domain-bounded values to BIGINT in "
            "the producing SQL before JSONL materialization."
        )

    ordered_rows = conn.execute(f"SELECT * FROM {source_relation}").df()
    if ordered_rows[KTP_NAMEKEY_COL].isna().any():
        raise ValueError(
            f"Innerdict source relation '{source_relation}' contains a NULL "
            f"'{KTP_NAMEKEY_COL}'."
        )

    inner_rows: list[dict[str, str]] = []
    for source_key, group in ordered_rows.groupby(
        KTP_NAMEKEY_COL,
        dropna=False,
        sort=False,
    ):
        payload_df = group.drop(columns=[KTP_NAMEKEY_COL]).astype(object)
        payload_df = payload_df.where(pd.notna(payload_df), None)
        inner_rows.append(
            {
                KTP_NAMEKEY_COL: str(source_key),
                KTP_INNERDICT_JSONLINES_COL: dumps_jsonlines(
                    payload_df.to_dict("records")
                ),
            }
        )

    schema_columns = [name for name, _data_type in INNERDICT_TABLE_SCHEMA]
    if not inner_rows:
        definitions = ", ".join(
            f"{duckdb_quote_identifier(name)} {data_type}"
            for name, data_type in INNERDICT_TABLE_SCHEMA
        )
        conn.execute(f"CREATE OR REPLACE TABLE {table_name} ({definitions})")
    else:
        frame_name = f"{table_name}_frame"
        inner_df = pd.DataFrame(inner_rows, columns=schema_columns)
        register_frame(conn, frame_name, inner_df)
        try:
            projection = ", ".join(
                f"CAST({duckdb_quote_identifier(name)} AS {data_type}) "
                f"AS {duckdb_quote_identifier(name)}"
                for name, data_type in INNERDICT_TABLE_SCHEMA
            )
            conn.execute(
                f"CREATE OR REPLACE TABLE {table_name} AS "
                f"SELECT {projection} FROM {frame_name}"
            )
        finally:
            conn.execute(f"DROP TABLE IF EXISTS {frame_name}")

    return len(inner_rows), len(ordered_rows)


def append_innerdicts_from_jsonlines_table(
    conn: duckdb.DuckDBPyConnection,
    *,
    table_name: str,
    outer_dict: OuterDict,
    procedure,
    required_columns: set[str] | None = None,
) -> None:
    rows = conn.execute(
        f"SELECT {duckdb_quote_identifier(KTP_NAMEKEY_COL)}, "
        f"{duckdb_quote_identifier(KTP_INNERDICT_JSONLINES_COL)} "
        f"FROM {table_name}"
    ).fetchall()
    required = required_columns or set()
    for name_key, payload in rows:
        for record in loads_jsonlines(payload or ""):
            for col in required:
                if col not in record:
                    raise ValueError(f"Innerdict missing required column '{col}'")
            inner = InnerDict.from_mapping(record, procedure)
            outer_dict.add_inner_by_key(str(name_key), inner)


__all__ = [
    "outerdict_keys_message",
    "archived_outerdict_message",
    "more_excluded_message",
    "excluded_name_condition_sql",
    "ordered_sample_name_keys",
    "ordered_sample_name_pairs_sql",
    "draw_order_sql",
    "distinct_nonempty_name_keys",
    "materialize_innerdicts_from_rows_table",
    "append_innerdicts_from_jsonlines_table",
]
