from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd
import pytest

from src.helpers.data_models import FragmentType, ResourceGroup
from src.helpers.resources import register_resource
from src.steps.step_02_load_xlsx import (
    _build_population_table,
    _cast_population_source_columns_to_string,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (" Ada Lovelace ", " Ada Lovelace "),
        ("ALICE", "ALICE"),
        ("Müller-O'Neil", "Müller-O'Neil"),
        ("", ""),
        (None, pd.NA),
        (float("nan"), pd.NA),
        (pd.NA, pd.NA),
        (7, "7"),
        (7.0, "7.0"),
        (True, "True"),
        (pd.Timestamp("2026-12-16 13:14:15"), "2026-12-16 13:14:15"),
    ],
)
def test_population_source_string_cast(value: object, expected: object) -> None:
    frame = pd.DataFrame(
        {
            "hcr.name": pd.Series([value], dtype="object"),
            "ktp.hcr_row_number": [2],
            "ktp.population_index": [0],
        }
    )

    _cast_population_source_columns_to_string(
        frame,
        row_col="ktp.hcr_row_number",
        population_index_col="ktp.population_index",
    )

    actual = frame.at[0, "hcr.name"]
    if expected is pd.NA:
        assert pd.isna(actual)
    else:
        assert actual == expected
    assert isinstance(frame["hcr.name"].dtype, pd.StringDtype)
    assert frame.at[0, "ktp.hcr_row_number"] == 2
    assert frame.at[0, "ktp.population_index"] == 0


def test_build_population_table_preserves_string_name_text_and_nulls(
    tmp_path: Path,
) -> None:
    source = tmp_path / "hcr.xlsx"
    pd.DataFrame({"First Name": [" Ada ", None, "ALICE"]}).to_excel(
        source,
        index=False,
    )
    connection = duckdb.connect()
    try:
        _build_population_table(
            connection,
            {
                "hcr": register_resource(
                    source,
                    group=ResourceGroup.KTP_MANUAL_EXTRACTIONS,
                    fragment_type=FragmentType.EXCEL_ROW,
                )
            },
            table_name="population",
        )

        rows = connection.execute(
            'SELECT "hcr.first_name", "ktp.population_index" '
            'FROM population ORDER BY "ktp.population_index"'
        ).fetchall()
        assert rows == [(" Ada ", 0), (None, 1), ("ALICE", 2)]
    finally:
        connection.close()
