from __future__ import annotations

import duckdb

from ..helpers.context import PipelineContext, StepResult
from ..helpers.duckdb_utils import (
    append_innerdicts_from_jsonlines_table,
    materialize_innerdicts_from_rows_table,
)
from ..helpers.name_matching import xlsx_match_sql
from ..helpers.procedures import XlsxMatchProcedure
from ..helpers.schema import (
    INNERDICT_SOURCE_RELATIONS,
    OUTERDICT_NAME_VIEW,
    POPULATION_ECON_TABLE,
    POPULATION_NAMES_TABLE,
    POPULATION_TABLE,
    REGISTERED_RESOURCES_TABLE,
    SAMPLES_TABLE,
    XLSX_INNERDICT_TABLE,
    XLSX_MATCH_VIEW,
    XLSX_OUTPUT_VIEW,
)
from ..helpers.vars import (
    DRAW_LABEL,
    KTP_ECONOMIES_COL,
    KTP_ECONOMIES_INCOME_GROUP_COL,
    KTP_ECONOMY_MATCH_COL,
    KTP_FILENAME_COL,
    KTP_FIRST_NAME_COL,
    KTP_FRAGMENT_COL,
    KTP_FRAGMENT_TYPE_COL,
    KTP_HCR_FILENAME_COL,
    KTP_HCR_PRIMARY_AFFILIATIONS_COL,
    KTP_HCR_ROW_NUMBER_COL,
    KTP_HCR_SECONDARY_AFFILIATIONS_COL,
    KTP_LAST_NAME_COL,
    KTP_NAMEKEY_COL,
    KTP_POPULATION_INDEX_COL,
    KTP_PRIORITY_COL,
    KTP_PRIORITY_GROUP_COL,
    KTP_XLSX_MATCH_COL,
    KTP_XLSX_MATCH_FIRST_TOKENS_KEY,
    KTP_XLSX_MATCH_LAST_NAME_NORM_KEY,
    KTP_XLSX_MATCH_NAMEKEY_LAST_KEY,
    KTP_XLSX_MATCH_NAMEKEY_TOKENS_KEY,
    KTP_XLSX_MATCH_RULE_KEY,
    KTP_XLSX_MATCH_RULE_V1,
    KTP_XLSX_MATCH_RULE_V2,
    STEP_MATCH_XLSX,
)
from .shared import draw_sort_ctes_sql, draw_sort_order_by_sql, hcr_excluded_columns


def xlsx_hcr_suffixes_sql(hcr_payload_columns: list[str]) -> tuple[str, str]:
    hcr_payload_select = ",\n                ".join([f'p."{col}"' for col in hcr_payload_columns])
    hcr_payload_suffix = f",\n                {hcr_payload_select}" if hcr_payload_select else ""
    hcr_projection_select = ",\n            ".join([f'p."{col}"' for col in hcr_payload_columns])
    hcr_projection_suffix = (
        f",\n            {hcr_projection_select}" if hcr_projection_select else ""
    )
    return hcr_payload_suffix, hcr_projection_suffix


def xlsx_population_sql(hcr_payload_suffix: str, *, pop_names_fields: str) -> str:
    return f"""
            SELECT
                p."{KTP_HCR_FILENAME_COL}",
                p."{KTP_HCR_ROW_NUMBER_COL}",
                n."{KTP_FIRST_NAME_COL}" AS pop_first,
                n."{KTP_LAST_NAME_COL}" AS pop_last,
                {pop_names_fields}
                e."{KTP_ECONOMIES_COL}" AS "{KTP_ECONOMIES_COL}",
                e."{KTP_ECONOMIES_INCOME_GROUP_COL}" AS "{KTP_ECONOMIES_INCOME_GROUP_COL}",
                e."{KTP_ECONOMY_MATCH_COL}" AS "{KTP_ECONOMY_MATCH_COL}",
                e."{KTP_HCR_PRIMARY_AFFILIATIONS_COL}" AS "{KTP_HCR_PRIMARY_AFFILIATIONS_COL}",
                e."{KTP_HCR_SECONDARY_AFFILIATIONS_COL}" AS "{KTP_HCR_SECONDARY_AFFILIATIONS_COL}",
                e."{KTP_PRIORITY_COL}" AS "{KTP_PRIORITY_COL}",
                e."{KTP_PRIORITY_GROUP_COL}" AS "{KTP_PRIORITY_GROUP_COL}",
                rr.fragment_type AS resource_fragment_type{hcr_payload_suffix}
            FROM {POPULATION_TABLE} p
            JOIN {POPULATION_NAMES_TABLE} n
              ON p."{KTP_POPULATION_INDEX_COL}" = n."{KTP_POPULATION_INDEX_COL}"
            LEFT JOIN {POPULATION_ECON_TABLE} e
              ON p."{KTP_POPULATION_INDEX_COL}" = e."{KTP_POPULATION_INDEX_COL}"
            LEFT JOIN {REGISTERED_RESOURCES_TABLE} rr
              ON rr.resource_name = p."{KTP_HCR_FILENAME_COL}"
        """


def xlsx_innerdict_fields_sql(
    hcr_projection_suffix: str, *, draw_sql: str, match_payload_sql: str,
) -> str:
    return f'''
                p."{KTP_HCR_FILENAME_COL}" AS "{KTP_FILENAME_COL}",
                p."{KTP_HCR_ROW_NUMBER_COL}" AS "{KTP_FRAGMENT_COL}",
                COALESCE(p.resource_fragment_type, 'excel_row') AS "{KTP_FRAGMENT_TYPE_COL}",
                {draw_sql} AS "{DRAW_LABEL}",
                p.pop_first AS "{KTP_FIRST_NAME_COL}",
                p.pop_last AS "{KTP_LAST_NAME_COL}",
                {match_payload_sql} AS "{KTP_XLSX_MATCH_COL}",
                p."{KTP_HCR_PRIMARY_AFFILIATIONS_COL}",
                p."{KTP_HCR_SECONDARY_AFFILIATIONS_COL}"{hcr_projection_suffix},
                p."{KTP_ECONOMIES_COL}",
                p."{KTP_ECONOMIES_INCOME_GROUP_COL}",
                p."{KTP_ECONOMY_MATCH_COL}",
                p."{KTP_PRIORITY_COL}",
                p."{KTP_PRIORITY_GROUP_COL}"'''


def run(context: PipelineContext) -> StepResult:
    if context.outer_dict is None:
        raise ValueError("OuterDict not initialized. Run build_outerdict first.")
    if context.resources is None:
        raise ValueError("Resources not initialized. Run register_resources first.")

    conn: duckdb.DuckDBPyConnection = context.conn
    population_columns = [row[0] for row in conn.execute(f"DESCRIBE {POPULATION_TABLE}").fetchall()]
    hcr_excluded = hcr_excluded_columns(population_columns)
    hcr_payload_columns = [
        col for col in population_columns if col.startswith("hcr.") and col not in hcr_excluded
    ]
    hcr_payload_suffix, hcr_projection_suffix = xlsx_hcr_suffixes_sql(hcr_payload_columns)
    use_name_tokens_v2 = context.config.match_rule_version.xlsx_name == 2
    match_sql = xlsx_match_sql(
        use_v2=use_name_tokens_v2,
        source_first_expr=f'nk."{KTP_FIRST_NAME_COL}"',
        source_last_expr=f'nk."{KTP_LAST_NAME_COL}"',
        target_first_expr=f'n."{KTP_FIRST_NAME_COL}"',
        target_last_expr=f'n."{KTP_LAST_NAME_COL}"',
        rule_key=KTP_XLSX_MATCH_RULE_KEY,
        rule_v1=KTP_XLSX_MATCH_RULE_V1,
        rule_v2=KTP_XLSX_MATCH_RULE_V2,
    )
    match_path_priority_select = ""
    if match_sql.match_path_priority_expr:
        match_path_priority_select = (
            f",\n                {match_sql.match_path_priority_expr} AS xlsx_match_path_priority"
        )
    match_payload_sql = f"""json_object(
                    {match_sql.rule_payload_entry}
                    '{KTP_XLSX_MATCH_NAMEKEY_TOKENS_KEY}', to_json(nd.nd_first_tokens),
                    '{KTP_XLSX_MATCH_NAMEKEY_LAST_KEY}', {match_sql.source_last_payload_expr},
                    '{KTP_XLSX_MATCH_FIRST_TOKENS_KEY}', to_json(p.pop_first_tokens),
                    '{KTP_XLSX_MATCH_LAST_NAME_NORM_KEY}', {match_sql.target_last_payload_expr}
                )"""
    fields_sql = xlsx_innerdict_fields_sql(
        hcr_projection_suffix, draw_sql=f's."{DRAW_LABEL}"', match_payload_sql=match_payload_sql,
    )
    base_select_sql = f"""
            {match_sql.base_select_keyword}
                nd."{KTP_NAMEKEY_COL}",{fields_sql}{match_path_priority_select}
            FROM {match_sql.pop_names_relation} p
            JOIN {match_sql.name_draws_relation} nd
              ON {match_sql.condition}
            LEFT JOIN {SAMPLES_TABLE} s
              ON s."{KTP_FILENAME_COL}" = p."{KTP_HCR_FILENAME_COL}"
             AND s."{KTP_FRAGMENT_COL}" = p."{KTP_HCR_ROW_NUMBER_COL}"
            WHERE p."{KTP_HCR_FILENAME_COL}" IS NOT NULL
    """
    if match_sql.match_path_priority_expr:
        base_ctes_sql = f"""
        base_candidates AS (
            {base_select_sql}
        ),
        base_min_priority AS (
            SELECT
                "{KTP_NAMEKEY_COL}",
                "{KTP_FILENAME_COL}",
                "{KTP_FRAGMENT_COL}",
                MIN(xlsx_match_path_priority) AS xlsx_match_path_priority
            FROM base_candidates
            GROUP BY
                "{KTP_NAMEKEY_COL}",
                "{KTP_FILENAME_COL}",
                "{KTP_FRAGMENT_COL}"
        ),
        base AS (
            SELECT bc.* EXCLUDE (xlsx_match_path_priority)
            FROM base_candidates bc
            JOIN base_min_priority bp
              ON bc."{KTP_NAMEKEY_COL}" = bp."{KTP_NAMEKEY_COL}"
             AND bc."{KTP_FILENAME_COL}" = bp."{KTP_FILENAME_COL}"
             AND bc."{KTP_FRAGMENT_COL}" = bp."{KTP_FRAGMENT_COL}"
             AND bc.xlsx_match_path_priority = bp.xlsx_match_path_priority
        )
        """
    else:
        base_ctes_sql = f"""
        base AS (
            {base_select_sql}
        )
        """
    population_sql = xlsx_population_sql(
        hcr_payload_suffix, pop_names_fields=match_sql.pop_names_fields,
    )
    conn.execute(
        f"""
        CREATE OR REPLACE VIEW {XLSX_MATCH_VIEW} AS
        WITH name_draws AS (
            SELECT nk."{KTP_NAMEKEY_COL}" as "{KTP_NAMEKEY_COL}",
                   nk."{KTP_FIRST_NAME_COL}" AS "{KTP_FIRST_NAME_COL}",
                   nk."{KTP_LAST_NAME_COL}" AS "{KTP_LAST_NAME_COL}",
                   {match_sql.name_draws_fields}
            FROM {OUTERDICT_NAME_VIEW} nk
        ),
        pop_names AS ({population_sql}){match_sql.extra_ctes},
        {base_ctes_sql},
        {draw_sort_ctes_sql(draw_col=DRAW_LABEL, source_key_col=KTP_NAMEKEY_COL)}
        SELECT * EXCLUDE (row_draw_group, row_draw_num, source_draw_group, source_draw_num)
        FROM ranked
        ORDER BY
            {draw_sort_order_by_sql(
                source_key_col=KTP_NAMEKEY_COL,
                filename_col=KTP_FILENAME_COL,
                fragment_col=KTP_FRAGMENT_COL,
            )}
        """
    )

    _innerdict_keys, matched_rows = materialize_innerdicts_from_rows_table(
        conn,
        source_relation=INNERDICT_SOURCE_RELATIONS[XLSX_INNERDICT_TABLE],
        table_name=XLSX_INNERDICT_TABLE,
    )

    append_innerdicts_from_jsonlines_table(
        conn,
        table_name=XLSX_INNERDICT_TABLE,
        outer_dict=context.outer_dict,
        procedure=XlsxMatchProcedure(),
        required_columns={KTP_FILENAME_COL, KTP_FRAGMENT_COL},
    )

    conn.execute(
        f"""
        CREATE OR REPLACE VIEW {XLSX_OUTPUT_VIEW} AS
        WITH base AS (
            SELECT *
            FROM {XLSX_MATCH_VIEW}
            WHERE "{KTP_FILENAME_COL}" IS NOT NULL
        ),
        {draw_sort_ctes_sql(draw_col=DRAW_LABEL, source_key_col=KTP_NAMEKEY_COL)}
        SELECT * EXCLUDE (row_draw_group, row_draw_num, source_draw_group, source_draw_num)
        FROM ranked
        ORDER BY
            {draw_sort_order_by_sql(
                source_key_col=KTP_NAMEKEY_COL,
                filename_col=KTP_FILENAME_COL,
                fragment_col=KTP_FRAGMENT_COL,
            )}
        """
    )

    output_df = conn.execute(f"SELECT * FROM {XLSX_OUTPUT_VIEW}").df()

    return StepResult(
        step_id=STEP_MATCH_XLSX,
        artifacts={"xlsx_matches_df": output_df},
        messages=[f"Matched XLSX rows: {matched_rows}"],
        diagnostics=[f"Matched XLSX rows: {matched_rows}"],
    )
