from __future__ import annotations

from types import SimpleNamespace
from typing import cast

import duckdb
from pytest import MonkeyPatch

from src.helpers.context import PipelineContext
from src.helpers.schema import POPULATION_ECON_VIEW, POPULATION_NAMES_TABLE, POPULATION_TABLE
from src.helpers.vars import (
    HCR_CATEGORY_COL,
    HCR_XLSX_AFFILIATIONS_COLS,
    HCR_XLSX_NAME_COLS,
    KTP_FIRST_NAME_COL,
    KTP_HCR_FILENAME_COL,
    KTP_HCR_ROW_NUMBER_COL,
    KTP_LAST_NAME_COL,
    KTP_POPULATION_INDEX_COL,
)
from src.steps import step_04_add_economy_priority as step4


def test_normalized_view_uses_mapped_names_and_keeps_unnamed_data(
    monkeypatch: MonkeyPatch,
) -> None:
    conn = duckdb.connect(":memory:")
    previous_name_map = dict(HCR_XLSX_NAME_COLS)
    previous_affiliation_map = dict(HCR_XLSX_AFFILIATIONS_COLS)
    try:
        conn.execute("CREATE MACRO unaccent(x) AS x")
        conn.execute(
            f'CREATE TABLE {POPULATION_TABLE} AS SELECT '
            f'1::BIGINT AS "{KTP_POPULATION_INDEX_COL}", '
            f"'hcr.xlsx'::VARCHAR AS \"{KTP_HCR_FILENAME_COL}\", "
            f'1::BIGINT AS "{KTP_HCR_ROW_NUMBER_COL}", '
            "'Ann'::VARCHAR AS \"hcr.firstname_middlename\", "
            "'Smith'::VARCHAR AS \"hcr.familyname\", "
            f"'Chemistry'::VARCHAR AS \"{HCR_CATEGORY_COL}\", "
            "'Country'::VARCHAR AS \"hcr.primary_affiliation\", "
            "'RID'::VARCHAR AS \"hcr.researcher_id\", "
            "'unique value'::VARCHAR AS \"hcr.unnamed_6\""
        )
        conn.execute(
            f'CREATE TABLE {POPULATION_NAMES_TABLE} AS SELECT '
            f'1::BIGINT AS "{KTP_POPULATION_INDEX_COL}", '
            f"'Ann'::VARCHAR AS \"{KTP_FIRST_NAME_COL}\", "
            f"'Smith'::VARCHAR AS \"{KTP_LAST_NAME_COL}\""
        )
        HCR_XLSX_NAME_COLS.clear()
        HCR_XLSX_NAME_COLS["hcr.xlsx"] = ("hcr.firstname_middlename", "hcr.familyname")
        HCR_XLSX_AFFILIATIONS_COLS.clear()
        HCR_XLSX_AFFILIATIONS_COLS["hcr.xlsx"] = (["hcr.primary_affiliation"], [])
        monkeypatch.setattr(
            step4,
            "_load_income_labels",
            lambda _resource: (
                [{"match_name": "Country", "match_norm": "country", "country": "Country",
                  "income_label": "H"}],
                {"Country": "H"},
            ),
        )
        context = cast(PipelineContext, SimpleNamespace(
            conn=conn,
            resources=SimpleNamespace(world_bank_resource=object()),
        ))

        result = step4.run(context)

        columns = [row[0] for row in conn.execute(f"DESCRIBE {POPULATION_ECON_VIEW}").fetchall()]
        assert "hcr.firstname_middlename" not in columns
        assert "hcr.familyname" not in columns
        assert "hcr.primary_affiliation" not in columns
        assert "hcr.researcher_id" in columns
        assert "hcr.unnamed_6" in columns
        assert result.artifacts["population_with_economy_df"]["hcr.unnamed_6"].tolist() == [
            "unique value"
        ]
    finally:
        HCR_XLSX_NAME_COLS.clear()
        HCR_XLSX_NAME_COLS.update(previous_name_map)
        HCR_XLSX_AFFILIATIONS_COLS.clear()
        HCR_XLSX_AFFILIATIONS_COLS.update(previous_affiliation_map)
        conn.close()
