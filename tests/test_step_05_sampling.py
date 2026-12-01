from types import SimpleNamespace
from typing import cast

import duckdb

from src.helpers.context import PipelineContext
from src.helpers.schema import (
    POPULATION_ECON_VIEW,
    POPULATION_TABLE,
    SAMPLES_TABLE,
    SAMPLES_VIEW,
    SAMPLES_WITH_NAMES_VIEW,
)
from src.helpers.vars import (
    HCR_CATEGORY_COL,
    HCR_FIRST_NAME_COL,
    HCR_LAST_NAME_COL,
    KTP_FILENAME_COL,
    KTP_FIRST_NAME_COL,
    KTP_FRAGMENT_COL,
    KTP_HCR_FILENAME_COL,
    KTP_HCR_ROW_NUMBER_COL,
    KTP_LAST_NAME_COL,
    KTP_POPULATION_INDEX_COL,
    PILOT_NAME_CATEGORY_TRIPLES,
)
from src.steps.step_05_sampling import run


def test_sampling_creates_string_fragments_and_preserves_numeric_row_joins() -> None:
    conn = duckdb.connect(":memory:")
    try:
        nonpilot_row = len(PILOT_NAME_CATEGORY_TRIPLES) + 1
        conn.execute(
            f'CREATE TABLE {POPULATION_TABLE} ('
            f'"{KTP_POPULATION_INDEX_COL}" BIGINT, '
            f'"{KTP_HCR_FILENAME_COL}" VARCHAR, '
            f'"{KTP_HCR_ROW_NUMBER_COL}" BIGINT, '
            f'"{HCR_FIRST_NAME_COL}" VARCHAR, '
            f'"{HCR_LAST_NAME_COL}" VARCHAR, '
            f'"{HCR_CATEGORY_COL}" VARCHAR, '
            f'"{KTP_FIRST_NAME_COL}" VARCHAR, '
            f'"{KTP_LAST_NAME_COL}" VARCHAR)'
        )
        rows = [
            (index, "pilot.xlsx", index, first, last, category, first, last)
            for index, (first, last, category) in enumerate(PILOT_NAME_CATEGORY_TRIPLES, 1)
        ]
        rows.append((
            nonpilot_row, "random.xlsx", nonpilot_row,
            "Random", "Person", "Physics", "Random", "Person",
        ))
        conn.executemany(f"INSERT INTO {POPULATION_TABLE} VALUES (?,?,?,?,?,?,?,?)", rows)
        conn.execute(f"CREATE VIEW {POPULATION_ECON_VIEW} AS SELECT * FROM {POPULATION_TABLE}")
        config = SimpleNamespace(
            total_draws=nonpilot_row,
            sample_draw_sizes=[SimpleNamespace(size=1, replace=False)],
            sample_seed=42,
            pilot_xlsx_name="pilot.xlsx",
        )

        run(cast(PipelineContext, SimpleNamespace(conn=conn, config=config, log=None)))

        column_type = conn.execute(
            f"SELECT data_type FROM information_schema.columns "
            f"WHERE table_name = '{SAMPLES_TABLE}' AND column_name = '{KTP_FRAGMENT_COL}'"
        ).fetchone()
        assert column_type == ("VARCHAR",)
        assert conn.execute(
            f'SELECT "{KTP_FILENAME_COL}", "{KTP_FRAGMENT_COL}" '
            f'FROM {SAMPLES_TABLE} WHERE "{KTP_FILENAME_COL}" = ?',
            ["random.xlsx"],
        ).fetchall() == [("random.xlsx", str(nonpilot_row))]
        assert conn.execute(f"SELECT COUNT(*) FROM {SAMPLES_VIEW}").fetchone() == (nonpilot_row,)
        assert conn.execute(f"SELECT COUNT(*) FROM {SAMPLES_WITH_NAMES_VIEW}").fetchone() == (
            nonpilot_row,
        )
    finally:
        conn.close()
