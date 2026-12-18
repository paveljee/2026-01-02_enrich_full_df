from __future__ import annotations

from ..helpers.outerdict_utils import (
    draw_sort_ctes_sql,
    draw_sort_order_by_sql,
)
from ..helpers.vars import (
    HCR_FIRST_NAME_COL,
    HCR_LAST_NAME_COL,
    HCR_XLSX_AFFILIATIONS_COLS,
    HCR_XLSX_NAME_COLS,
    KTP_HCR_FILENAME_COL,
    KTP_HCR_ROW_NUMBER_COL,
)


def hcr_excluded_columns(population_columns: list[str]) -> set[str]:
    excluded = {KTP_HCR_FILENAME_COL, KTP_HCR_ROW_NUMBER_COL, HCR_FIRST_NAME_COL, HCR_LAST_NAME_COL}
    for first_col, last_col in HCR_XLSX_NAME_COLS.values():
        excluded.add(first_col)
        excluded.add(last_col)
    for primary_cols, secondary_cols in HCR_XLSX_AFFILIATIONS_COLS.values():
        excluded.update(primary_cols)
        excluded.update(secondary_cols)
    excluded.update(
        col
        for col in population_columns
        if col.startswith("hcr.") and "affiliation" in col.lower()
    )
    return excluded


__all__ = [
    "hcr_excluded_columns",
    "draw_sort_ctes_sql",
    "draw_sort_order_by_sql",
]
