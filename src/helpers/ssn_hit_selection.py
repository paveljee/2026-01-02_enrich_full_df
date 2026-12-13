from __future__ import annotations

from .duckdb_utils import duckdb_string_literal
from .schema import (
    PARQUET_AUTHOR_HIT_AGG_TABLE,
    PARQUET_AUTHOR_MATCH_HIT_CANDIDATE_TABLE,
    PARQUET_AUTHOR_MATCH_HIT_SELECTED_AUTHOR_IDS_VIEW,
    PARQUET_AUTHOR_MATCH_HIT_SELECTED_PRE_OPENALEX_TABLE,
    PARQUET_AUTHOR_MATCH_HIT_SELECTED_VIEW,
    PARQUET_AUTHOR_MATCH_NONZERO_HIT_VIEW,
    PARQUET_AUTHOR_MATCH_OPENALEX_CHECK_TABLE,
    PARQUET_AUTHOR_MATCH_TABLE,
)
from .vars import (
    KTP_FIRST_NAME_COL,
    KTP_LAST_NAME_COL,
    KTP_OPENALEX_MATCH_COL,
    KTP_OPENALEX_RECEIVED_AT_UNIX_USEC_COL,
    KTP_OPENALEX_RESPONSE_CODE_COL,
    KTP_OPENALEX_REUSED_COL,
    KTP_OPENALEX_TOP_AUTHOR_ID_COL,
    KTP_SSN_HIT_CITED_BY_COUNT_IS_TUKEY_OUTLIER_COL,
    KTP_SSN_HIT_FALLBACK_NO_TUKEY_OUTLIER_COL,
    KTP_SSN_HIT_ROW_HAS_TUKEY_OUTLIER_COL,
    KTP_SSN_HIT_RULE_KEY,
    KTP_SSN_HIT_RULE_V2,
    KTP_SSN_HIT_SUM_HIT_1PCT_IS_TUKEY_OUTLIER_COL,
    KTP_SSN_HIT_WORKS_COUNT_IS_TUKEY_OUTLIER_COL,
    KTP_SSN_HIT_WORKS_COUNT_RAW_COL,
    KTP_SSN_SUM_HIT_1PCT_COL,
    SSNAD_RAW_AUTHORID_COL,
    SSNAD_RAW_CITED_BY_COUNT_COL,
    SSNAD_RAW_WORKS_COUNT_COL,
)

_SSN_HIT_V2_INTERNAL_COLUMNS: tuple[str, ...] = (
    "ssn_hit_sum_hit_1pct_metric",
    "ssn_hit_works_count_raw",
    "ssn_hit_works_count_metric",
    "ssn_hit_cited_by_count_metric",
    "ssn_q1",
    "ssn_q3",
    "ssn_lower",
    "ssn_upper",
    "works_q1",
    "works_q3",
    "works_lower",
    "works_upper",
    "cited_q1",
    "cited_q3",
    "cited_lower",
    "cited_upper",
    "ssn_hit_sum_hit_1pct_is_tukey_outlier",
    "ssn_hit_works_count_is_tukey_outlier",
    "ssn_hit_cited_by_count_is_tukey_outlier",
    "ssn_hit_row_has_tukey_outlier",
    "ssn_hit_name_key_has_tukey_outlier",
    "ssn_hit_nonzero_pool_rows",
    "ssn_hit_name_key_has_missing_works_count",
    "ssn_hit_singleton_nonzero",
    "ssn_hit_multi_candidate_missing_works_count",
    "ssn_hit_decision_pool_row",
    "ssn_hit_decision_pool_max_works",
    "ssn_hit_decision_pool_max_works_count",
    "ssn_hit_max_works_tie",
    "ssn_hit_return_all_nonzero",
    "ssn_hit_unique_max_works_winner",
)


def _qualified_col(table_alias: str, col: str) -> str:
    return f'{table_alias}."{col}"' if table_alias else f'"{col}"'


def _ssn_hit_v2_internal_exclude_sql() -> str:
    return ",\n                ".join(_SSN_HIT_V2_INTERNAL_COLUMNS)


def _ssn_hit_v2_candidate_projection_sql(table_alias: str) -> str:
    return f"""
            {table_alias}.* EXCLUDE (
                {_ssn_hit_v2_internal_exclude_sql()}
            ),
            '{KTP_SSN_HIT_RULE_V2}' AS "{KTP_SSN_HIT_RULE_KEY}",
            {table_alias}.ssn_hit_sum_hit_1pct_is_tukey_outlier
                AS "{KTP_SSN_HIT_SUM_HIT_1PCT_IS_TUKEY_OUTLIER_COL}",
            {table_alias}.ssn_hit_works_count_is_tukey_outlier
                AS "{KTP_SSN_HIT_WORKS_COUNT_IS_TUKEY_OUTLIER_COL}",
            {table_alias}.ssn_hit_cited_by_count_is_tukey_outlier
                AS "{KTP_SSN_HIT_CITED_BY_COUNT_IS_TUKEY_OUTLIER_COL}",
            {table_alias}.ssn_hit_row_has_tukey_outlier
                AS "{KTP_SSN_HIT_ROW_HAS_TUKEY_OUTLIER_COL}",
            {table_alias}.ssn_hit_works_count_raw AS "{KTP_SSN_HIT_WORKS_COUNT_RAW_COL}",
            NOT {table_alias}.ssn_hit_name_key_has_tukey_outlier
                AS "{KTP_SSN_HIT_FALLBACK_NO_TUKEY_OUTLIER_COL}"
    """


def ssn_sum_hit_1pct_sql(hit_1pct_expr: str) -> str:
    """Return the bounded SSN hit-count sum with a stable BIGINT result type.

    DuckDB promotes ``SUM(INTEGER)`` to ``HUGEINT`` to avoid overflow. This
    metric is bounded by the paper universe, so ``BIGINT`` is ample and keeps
    its exact integer semantics across the pandas JSONL boundary.
    """
    return f"CAST(SUM(COALESCE({hit_1pct_expr}, 0)) AS BIGINT)"


def ssn_removed_zero_hit_count_sql(*, author_id_col: str) -> str:
    return f"""
        SELECT COUNT(*)
        FROM {PARQUET_AUTHOR_MATCH_TABLE} m
        LEFT JOIN {PARQUET_AUTHOR_HIT_AGG_TABLE} agg
          ON agg.authorid = m."{author_id_col}"
         AND agg.name_key = m.name_key
        WHERE agg."{KTP_SSN_SUM_HIT_1PCT_COL}" = 0
    """


def ssn_nonzero_hit_view_sql(*, author_id_col: str) -> str:
    return f"""
        CREATE OR REPLACE VIEW {PARQUET_AUTHOR_MATCH_NONZERO_HIT_VIEW} AS
        SELECT m.*
        FROM {PARQUET_AUTHOR_MATCH_TABLE} m
        LEFT JOIN {PARQUET_AUTHOR_HIT_AGG_TABLE} agg
          ON agg.authorid = m."{author_id_col}"
         AND agg.name_key = m.name_key
        WHERE agg."{KTP_SSN_SUM_HIT_1PCT_COL}" IS NULL
           OR agg."{KTP_SSN_SUM_HIT_1PCT_COL}" <> 0
    """


def ssn_hit_selected_author_ids_view_sql(*, author_id_col: str) -> str:
    return f"""
        CREATE OR REPLACE VIEW {PARQUET_AUTHOR_MATCH_HIT_SELECTED_AUTHOR_IDS_VIEW} AS
        SELECT DISTINCT
            m."{author_id_col}" AS "{author_id_col}"
        FROM {PARQUET_AUTHOR_MATCH_HIT_SELECTED_VIEW} m
    """


def ssn_hit_metadata_select_sql(*, hit_rule_version: int, table_alias: str = "m") -> str:
    if hit_rule_version == 1:
        return ""
    if hit_rule_version not in (2, 3):
        raise ValueError(f"Unsupported SSN hit rule version: {hit_rule_version}")

    return f""",
            {_qualified_col(table_alias, KTP_SSN_HIT_RULE_KEY)} AS "{KTP_SSN_HIT_RULE_KEY}",
            {_qualified_col(table_alias, KTP_SSN_HIT_SUM_HIT_1PCT_IS_TUKEY_OUTLIER_COL)}
                AS "{KTP_SSN_HIT_SUM_HIT_1PCT_IS_TUKEY_OUTLIER_COL}",
            {_qualified_col(table_alias, KTP_SSN_HIT_WORKS_COUNT_IS_TUKEY_OUTLIER_COL)}
                AS "{KTP_SSN_HIT_WORKS_COUNT_IS_TUKEY_OUTLIER_COL}",
            {_qualified_col(table_alias, KTP_SSN_HIT_CITED_BY_COUNT_IS_TUKEY_OUTLIER_COL)}
                AS "{KTP_SSN_HIT_CITED_BY_COUNT_IS_TUKEY_OUTLIER_COL}",
            {_qualified_col(table_alias, KTP_SSN_HIT_ROW_HAS_TUKEY_OUTLIER_COL)}
                AS "{KTP_SSN_HIT_ROW_HAS_TUKEY_OUTLIER_COL}",
            {_qualified_col(table_alias, KTP_SSN_HIT_WORKS_COUNT_RAW_COL)}
                AS "{KTP_SSN_HIT_WORKS_COUNT_RAW_COL}",
            {_qualified_col(table_alias, KTP_SSN_HIT_FALLBACK_NO_TUKEY_OUTLIER_COL)}
                AS "{KTP_SSN_HIT_FALLBACK_NO_TUKEY_OUTLIER_COL}",
            {_qualified_col(table_alias, KTP_OPENALEX_TOP_AUTHOR_ID_COL)}
                AS "{KTP_OPENALEX_TOP_AUTHOR_ID_COL}",
            {_qualified_col(table_alias, KTP_OPENALEX_MATCH_COL)}
                AS "{KTP_OPENALEX_MATCH_COL}",
            {_qualified_col(table_alias, KTP_OPENALEX_REUSED_COL)}
                AS "{KTP_OPENALEX_REUSED_COL}",
            {_qualified_col(table_alias, KTP_OPENALEX_RESPONSE_CODE_COL)}
                AS "{KTP_OPENALEX_RESPONSE_CODE_COL}",
            {_qualified_col(table_alias, KTP_OPENALEX_RECEIVED_AT_UNIX_USEC_COL)}
                AS "{KTP_OPENALEX_RECEIVED_AT_UNIX_USEC_COL}"
        """


def ssn_hit_v2_candidate_metrics_table_sql(
    *,
    author_details_path: str,
    author_id_col: str,
) -> str:
    author_details_literal = duckdb_string_literal(author_details_path)
    return f"""
        CREATE OR REPLACE TABLE {PARQUET_AUTHOR_MATCH_HIT_CANDIDATE_TABLE} AS
        WITH candidate_metrics AS (
            SELECT
                m.*,
                TRY_CAST(agg."{KTP_SSN_SUM_HIT_1PCT_COL}" AS DOUBLE)
                    AS ssn_hit_sum_hit_1pct_metric,
                ad."{SSNAD_RAW_WORKS_COUNT_COL}" AS ssn_hit_works_count_raw,
                TRY_CAST(ad."{SSNAD_RAW_WORKS_COUNT_COL}" AS DOUBLE)
                    AS ssn_hit_works_count_metric,
                TRY_CAST(ad."{SSNAD_RAW_CITED_BY_COUNT_COL}" AS DOUBLE)
                    AS ssn_hit_cited_by_count_metric
            FROM {PARQUET_AUTHOR_MATCH_NONZERO_HIT_VIEW} m
            LEFT JOIN {PARQUET_AUTHOR_HIT_AGG_TABLE} agg
              ON agg.authorid = m."{author_id_col}"
             AND agg.name_key = m.name_key
            LEFT JOIN (
                SELECT
                    "{SSNAD_RAW_AUTHORID_COL}",
                    "{SSNAD_RAW_WORKS_COUNT_COL}",
                    "{SSNAD_RAW_CITED_BY_COUNT_COL}"
                FROM read_parquet({author_details_literal})
            ) ad
              ON CAST(ad."{SSNAD_RAW_AUTHORID_COL}" AS VARCHAR)
               = CAST(m."{author_id_col}" AS VARCHAR)
        ),
        bounds_raw AS (
            SELECT
                name_key,
                quantile_cont(ssn_hit_sum_hit_1pct_metric, 0.25) AS ssn_q1,
                quantile_cont(ssn_hit_sum_hit_1pct_metric, 0.75) AS ssn_q3,
                quantile_cont(ssn_hit_works_count_metric, 0.25) AS works_q1,
                quantile_cont(ssn_hit_works_count_metric, 0.75) AS works_q3,
                quantile_cont(ssn_hit_cited_by_count_metric, 0.25) AS cited_q1,
                quantile_cont(ssn_hit_cited_by_count_metric, 0.75) AS cited_q3
            FROM candidate_metrics
            GROUP BY name_key
        ),
        bounds AS (
            SELECT
                name_key,
                ssn_q1,
                ssn_q3,
                ssn_q1 - 1.5 * (ssn_q3 - ssn_q1) AS ssn_lower,
                ssn_q3 + 1.5 * (ssn_q3 - ssn_q1) AS ssn_upper,
                works_q1,
                works_q3,
                works_q1 - 1.5 * (works_q3 - works_q1) AS works_lower,
                works_q3 + 1.5 * (works_q3 - works_q1) AS works_upper,
                cited_q1,
                cited_q3,
                cited_q1 - 1.5 * (cited_q3 - cited_q1) AS cited_lower,
                cited_q3 + 1.5 * (cited_q3 - cited_q1) AS cited_upper
            FROM bounds_raw
        ),
        flagged_metrics AS (
            SELECT
                c.*,
                b.* EXCLUDE (name_key),
                COALESCE(
                    c.ssn_hit_sum_hit_1pct_metric < b.ssn_lower
                    OR c.ssn_hit_sum_hit_1pct_metric > b.ssn_upper,
                    false
                ) AS ssn_hit_sum_hit_1pct_is_tukey_outlier,
                COALESCE(
                    c.ssn_hit_works_count_metric < b.works_lower
                    OR c.ssn_hit_works_count_metric > b.works_upper,
                    false
                ) AS ssn_hit_works_count_is_tukey_outlier,
                COALESCE(
                    c.ssn_hit_cited_by_count_metric < b.cited_lower
                    OR c.ssn_hit_cited_by_count_metric > b.cited_upper,
                    false
                ) AS ssn_hit_cited_by_count_is_tukey_outlier
            FROM candidate_metrics c
            JOIN bounds b
              ON b.name_key = c.name_key
        ),
        flagged AS (
            SELECT
                f.*,
                (
                    f.ssn_hit_sum_hit_1pct_is_tukey_outlier
                    OR f.ssn_hit_works_count_is_tukey_outlier
                    OR f.ssn_hit_cited_by_count_is_tukey_outlier
                ) AS ssn_hit_row_has_tukey_outlier
            FROM flagged_metrics f
        ),
        name_key_summary AS (
            SELECT
                name_key,
                COUNT(*) AS ssn_hit_nonzero_pool_rows,
                MAX(CASE WHEN ssn_hit_row_has_tukey_outlier THEN 1 ELSE 0 END) = 1
                    AS ssn_hit_name_key_has_tukey_outlier,
                MAX(CASE WHEN ssn_hit_works_count_metric IS NULL THEN 1 ELSE 0 END) = 1
                    AS ssn_hit_name_key_has_missing_works_count
            FROM flagged
            GROUP BY name_key
        ),
        name_key_flags AS (
            SELECT
                f.*,
                s.* EXCLUDE (name_key)
            FROM flagged f
            JOIN name_key_summary s
              ON s.name_key = f.name_key
        ),
        decision_pool AS (
            SELECT
                n.*,
                n.ssn_hit_nonzero_pool_rows = 1 AS ssn_hit_singleton_nonzero,
                (
                    n.ssn_hit_nonzero_pool_rows > 1
                    AND n.ssn_hit_name_key_has_missing_works_count
                ) AS ssn_hit_multi_candidate_missing_works_count,
                CASE
                    WHEN n.ssn_hit_nonzero_pool_rows = 1 THEN true
                    WHEN n.ssn_hit_name_key_has_missing_works_count THEN true
                    WHEN n.ssn_hit_name_key_has_tukey_outlier
                        THEN n.ssn_hit_row_has_tukey_outlier
                    ELSE true
                END AS ssn_hit_decision_pool_row
            FROM name_key_flags n
        ),
        decision_stats AS (
            SELECT
                d.*,
                s.ssn_hit_decision_pool_max_works
            FROM decision_pool d
            JOIN (
                SELECT
                    name_key,
                    MAX(
                        CASE
                            WHEN ssn_hit_decision_pool_row
                                THEN ssn_hit_works_count_metric
                            ELSE NULL
                        END
                    ) AS ssn_hit_decision_pool_max_works
                FROM decision_pool
                GROUP BY name_key
            ) s
              ON s.name_key = d.name_key
        ),
        final_stats AS (
            SELECT
                d.*,
                s.ssn_hit_decision_pool_max_works_count
            FROM decision_stats d
            JOIN (
                SELECT
                    name_key,
                    SUM(
                        CASE
                            WHEN ssn_hit_decision_pool_row
                                 AND ssn_hit_works_count_metric IS NOT DISTINCT FROM
                                     ssn_hit_decision_pool_max_works
                                THEN 1
                            ELSE 0
                        END
                    ) AS ssn_hit_decision_pool_max_works_count
                FROM decision_stats
                GROUP BY name_key
            ) s
              ON s.name_key = d.name_key
        )
        SELECT
            f.*,
            (
                NOT f.ssn_hit_multi_candidate_missing_works_count
                AND f.ssn_hit_nonzero_pool_rows > 1
                AND f.ssn_hit_decision_pool_max_works_count > 1
            ) AS ssn_hit_max_works_tie,
            (
                f.ssn_hit_multi_candidate_missing_works_count
                OR (
                    f.ssn_hit_nonzero_pool_rows > 1
                    AND f.ssn_hit_decision_pool_max_works_count > 1
                )
            ) AS ssn_hit_return_all_nonzero,
            (
                f.ssn_hit_decision_pool_row
                AND f.ssn_hit_nonzero_pool_rows > 1
                AND NOT f.ssn_hit_multi_candidate_missing_works_count
                AND f.ssn_hit_decision_pool_max_works_count = 1
                AND f.ssn_hit_works_count_metric IS NOT DISTINCT FROM
                    f.ssn_hit_decision_pool_max_works
            ) AS ssn_hit_unique_max_works_winner
        FROM final_stats f
    """


def ssn_hit_v2_bounds_summary_sql() -> str:
    return f"""
        SELECT
            COUNT(*) AS candidate_rows,
            COUNT(DISTINCT name_key) AS candidate_name_keys,
            COUNT(DISTINCT name_key) FILTER (WHERE ssn_hit_singleton_nonzero)
                AS singleton_nonzero_name_keys,
            COUNT(*) FILTER (WHERE ssn_hit_works_count_metric IS NULL)
                AS missing_works_count_rows,
            COUNT(DISTINCT name_key) FILTER (
                WHERE ssn_hit_multi_candidate_missing_works_count
            ) AS multi_candidate_missing_works_count_name_keys
        FROM {PARQUET_AUTHOR_MATCH_HIT_CANDIDATE_TABLE}
    """


def ssn_hit_v2_selection_breakdown_sql(*, author_id_col: str) -> str:
    return f"""
        WITH selected AS (
            SELECT
                name_key,
                "{author_id_col}" AS selected_author_id
            FROM {PARQUET_AUTHOR_MATCH_HIT_SELECTED_VIEW}
        ),
        selected_counts AS (
            SELECT
                name_key,
                COUNT(*) AS selected_rows
            FROM selected
            GROUP BY name_key
        ),
        candidate_with_selection AS (
            SELECT
                c.*,
                s.selected_author_id IS NOT NULL AS is_selected
            FROM {PARQUET_AUTHOR_MATCH_HIT_CANDIDATE_TABLE} c
            LEFT JOIN selected s
              ON s.name_key = c.name_key
             AND CAST(s.selected_author_id AS VARCHAR) = CAST(c."{author_id_col}" AS VARCHAR)
        )
        SELECT
            COUNT(*) AS candidate_rows,
            COUNT(DISTINCT name_key) AS candidate_name_keys,
            COUNT(DISTINCT "{author_id_col}") AS candidate_authors,
            COUNT(*) FILTER (WHERE ssn_hit_sum_hit_1pct_is_tukey_outlier)
                AS sum_hit_outlier_rows,
            COUNT(*) FILTER (WHERE ssn_hit_works_count_is_tukey_outlier)
                AS works_count_outlier_rows,
            COUNT(*) FILTER (WHERE ssn_hit_cited_by_count_is_tukey_outlier)
                AS cited_by_count_outlier_rows,
            COUNT(*) FILTER (WHERE ssn_hit_row_has_tukey_outlier)
                AS any_tukey_outlier_rows,
            COUNT(DISTINCT name_key) FILTER (WHERE ssn_hit_name_key_has_tukey_outlier)
                AS name_keys_with_tukey_outlier,
            COUNT(DISTINCT name_key) FILTER (
                WHERE ssn_hit_nonzero_pool_rows > 1
                  AND ssn_hit_name_key_has_tukey_outlier
                  AND NOT ssn_hit_multi_candidate_missing_works_count
            ) AS outlier_decision_pool_name_keys,
            COUNT(DISTINCT name_key) FILTER (
                WHERE ssn_hit_nonzero_pool_rows > 1
                  AND NOT ssn_hit_name_key_has_tukey_outlier
                  AND NOT ssn_hit_multi_candidate_missing_works_count
            ) AS full_nonzero_no_outlier_decision_pool_name_keys,
            COUNT(DISTINCT name_key) FILTER (WHERE ssn_hit_singleton_nonzero)
                AS singleton_nonzero_name_keys,
            COUNT(*) FILTER (WHERE ssn_hit_works_count_metric IS NULL)
                AS missing_works_count_rows,
            COUNT(DISTINCT name_key) FILTER (
                WHERE ssn_hit_multi_candidate_missing_works_count
            ) AS multi_candidate_missing_works_count_name_keys,
            COUNT(*) FILTER (WHERE ssn_hit_decision_pool_row) AS decision_pool_rows,
            COUNT(DISTINCT name_key) FILTER (WHERE ssn_hit_decision_pool_row)
                AS decision_pool_name_keys,
            COUNT(DISTINCT name_key) FILTER (WHERE ssn_hit_unique_max_works_winner)
                AS unique_max_work_winner_name_keys,
            COUNT(DISTINCT name_key) FILTER (WHERE ssn_hit_max_works_tie)
                AS max_work_tie_name_keys,
            COUNT(*) FILTER (WHERE is_selected) AS selected_rows,
            COUNT(DISTINCT name_key) FILTER (WHERE is_selected) AS selected_name_keys,
            COUNT(DISTINCT "{author_id_col}") FILTER (WHERE is_selected) AS selected_authors,
            COUNT(*) FILTER (WHERE is_selected AND ssn_hit_singleton_nonzero)
                AS selected_singleton_rows,
            COUNT(*) FILTER (WHERE is_selected AND ssn_hit_unique_max_works_winner)
                AS selected_unique_max_work_rows,
            COUNT(*) FILTER (
                WHERE is_selected AND ssn_hit_multi_candidate_missing_works_count
            ) AS selected_multi_missing_works_count_rows,
            COUNT(*) FILTER (
                WHERE is_selected AND ssn_hit_max_works_tie
            ) AS selected_max_work_tie_rows,
            COUNT(*) FILTER (
                WHERE NOT is_selected
                  AND NOT ssn_hit_return_all_nonzero
                  AND NOT ssn_hit_singleton_nonzero
            ) AS pruned_unique_max_work_rows,
            COALESCE((
                SELECT COUNT(*)
                FROM selected_counts
                WHERE selected_rows = 1
            ), 0) AS one_selected_row_name_keys,
            COALESCE((
                SELECT COUNT(*)
                FROM selected_counts
                WHERE selected_rows > 1
            ), 0) AS multi_selected_row_name_keys,
            COALESCE((
                SELECT MAX(selected_rows)
                FROM selected_counts
            ), 0) AS max_selected_rows_per_name_key
        FROM candidate_with_selection
    """


def ssn_hit_selected_view_sql(
    *,
    author_id_col: str,
    hit_rule_version: int,
) -> str:
    if hit_rule_version == 1:
        return f"""
            CREATE OR REPLACE VIEW {PARQUET_AUTHOR_MATCH_HIT_SELECTED_VIEW} AS
            SELECT m.*
            FROM {PARQUET_AUTHOR_MATCH_NONZERO_HIT_VIEW} m
        """

    if hit_rule_version != 2:
        raise ValueError(f"Unsupported SSN hit rule version: {hit_rule_version}")

    return f"""
        CREATE OR REPLACE VIEW {PARQUET_AUTHOR_MATCH_HIT_SELECTED_VIEW} AS
        SELECT
            {_ssn_hit_v2_candidate_projection_sql("w")}
        FROM {PARQUET_AUTHOR_MATCH_HIT_CANDIDATE_TABLE} w
        WHERE w.ssn_hit_singleton_nonzero
           OR w.ssn_hit_return_all_nonzero
           OR w.ssn_hit_unique_max_works_winner
    """


def ssn_hit_v3_fallback_options_sql(*, author_id_col: str) -> str:
    return f"""
        WITH multiple AS (
            SELECT name_key
            FROM {PARQUET_AUTHOR_MATCH_HIT_SELECTED_VIEW}
            GROUP BY name_key
            HAVING COUNT(DISTINCT "{author_id_col}") > 1
        ),
        scored AS (
            SELECT c.*,
                   MAX(c.ssn_hit_works_count_metric) OVER (PARTITION BY c.name_key)
                       AS max_parseable_works,
                   BOOL_OR(c.ssn_hit_multi_candidate_missing_works_count)
                       OVER (PARTITION BY c.name_key) AS has_missing_works,
                   BOOL_OR(c.ssn_hit_max_works_tie)
                       OVER (PARTITION BY c.name_key) AS has_max_works_tie
            FROM {PARQUET_AUTHOR_MATCH_HIT_CANDIDATE_TABLE} c
            JOIN multiple m ON m.name_key = c.name_key
        ),
        eligible AS (
            SELECT
                name_key,
                CAST("{author_id_col}" AS VARCHAR) AS author_id,
                CASE
                    WHEN has_missing_works THEN 'missing_works'
                    WHEN has_max_works_tie THEN 'max_works_tie'
                    ELSE 'v2_gate_mismatch'
                END AS reason,
                CASE
                    WHEN has_missing_works THEN
                        ssn_hit_works_count_metric IS NOT NULL
                        AND ssn_hit_works_count_metric = max_parseable_works
                    WHEN has_max_works_tie THEN
                        ssn_hit_decision_pool_row
                        AND ssn_hit_works_count_metric
                            IS NOT DISTINCT FROM ssn_hit_decision_pool_max_works
                    ELSE ssn_hit_unique_max_works_winner
                END AS is_eligible
            FROM scored
        )
        SELECT name_key, reason,
               LIST(DISTINCT author_id ORDER BY author_id)
                   FILTER (WHERE is_eligible) AS eligible_ids
        FROM eligible
        GROUP BY name_key, reason
        ORDER BY name_key
    """


def ssn_hit_openalex_check_candidates_sql(*, author_id_col: str) -> str:
    return f"""
        SELECT
            c.name_key,
            c."{KTP_FIRST_NAME_COL}",
            c."{KTP_LAST_NAME_COL}",
            c."{author_id_col}"
        FROM {PARQUET_AUTHOR_MATCH_HIT_CANDIDATE_TABLE} c
        WHERE c.ssn_hit_unique_max_works_winner
        ORDER BY c.name_key
    """


def ssn_hit_openalex_check_table_sql(*, author_id_col: str) -> str:
    return f"""
        CREATE OR REPLACE TABLE {PARQUET_AUTHOR_MATCH_OPENALEX_CHECK_TABLE} (
            name_key VARCHAR,
            "{author_id_col}" VARCHAR,
            "{KTP_OPENALEX_TOP_AUTHOR_ID_COL}" VARCHAR,
            "{KTP_OPENALEX_MATCH_COL}" BOOLEAN,
            "{KTP_OPENALEX_REUSED_COL}" BOOLEAN,
            "{KTP_OPENALEX_RESPONSE_CODE_COL}" INTEGER,
            "{KTP_OPENALEX_RECEIVED_AT_UNIX_USEC_COL}" BIGINT
        )
    """


def ssn_hit_openalex_check_insert_sql(*, author_id_col: str) -> str:
    return f"""
        INSERT INTO {PARQUET_AUTHOR_MATCH_OPENALEX_CHECK_TABLE}
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """


def ssn_hit_openalex_selected_view_sql(*, author_id_col: str) -> str:
    return f"""
        CREATE OR REPLACE VIEW {PARQUET_AUTHOR_MATCH_HIT_SELECTED_VIEW} AS
        WITH failed_openalex AS (
            SELECT *
            FROM {PARQUET_AUTHOR_MATCH_OPENALEX_CHECK_TABLE}
            WHERE NOT "{KTP_OPENALEX_MATCH_COL}"
        ),
        kept_pre_openalex AS (
            SELECT
                p.*,
                c."{KTP_OPENALEX_TOP_AUTHOR_ID_COL}" AS "{KTP_OPENALEX_TOP_AUTHOR_ID_COL}",
                c."{KTP_OPENALEX_MATCH_COL}" AS "{KTP_OPENALEX_MATCH_COL}",
                c."{KTP_OPENALEX_REUSED_COL}" AS "{KTP_OPENALEX_REUSED_COL}",
                c."{KTP_OPENALEX_RESPONSE_CODE_COL}" AS "{KTP_OPENALEX_RESPONSE_CODE_COL}",
                c."{KTP_OPENALEX_RECEIVED_AT_UNIX_USEC_COL}"
                    AS "{KTP_OPENALEX_RECEIVED_AT_UNIX_USEC_COL}"
            FROM {PARQUET_AUTHOR_MATCH_HIT_SELECTED_PRE_OPENALEX_TABLE} p
            LEFT JOIN {PARQUET_AUTHOR_MATCH_OPENALEX_CHECK_TABLE} c
              ON c.name_key = p.name_key
             AND CAST(c."{author_id_col}" AS VARCHAR) = CAST(p."{author_id_col}" AS VARCHAR)
            WHERE c.name_key IS NULL
               OR c."{KTP_OPENALEX_MATCH_COL}"
        ),
        failed_full_nonzero_pool AS (
            SELECT
                {_ssn_hit_v2_candidate_projection_sql("w")},
                c."{KTP_OPENALEX_TOP_AUTHOR_ID_COL}" AS "{KTP_OPENALEX_TOP_AUTHOR_ID_COL}",
                c."{KTP_OPENALEX_MATCH_COL}" AS "{KTP_OPENALEX_MATCH_COL}",
                c."{KTP_OPENALEX_REUSED_COL}" AS "{KTP_OPENALEX_REUSED_COL}",
                c."{KTP_OPENALEX_RESPONSE_CODE_COL}" AS "{KTP_OPENALEX_RESPONSE_CODE_COL}",
                c."{KTP_OPENALEX_RECEIVED_AT_UNIX_USEC_COL}"
                    AS "{KTP_OPENALEX_RECEIVED_AT_UNIX_USEC_COL}"
            FROM {PARQUET_AUTHOR_MATCH_HIT_CANDIDATE_TABLE} w
            JOIN failed_openalex c
              ON c.name_key = w.name_key
        )
        SELECT * FROM kept_pre_openalex
        UNION ALL
        SELECT * FROM failed_full_nonzero_pool
    """
