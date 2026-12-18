from __future__ import annotations

from typing import Any, Final


class AgGrid:
    COLUMN_DEFINITIONS_OPTION: Final = "columnDefs"
    ROW_DATA_OPTION: Final = "rowData"
    DEFAULT_COLUMN_DEFINITION_OPTION: Final = "defaultColDef"
    GET_ROW_ID_OPTION: Final = ":getRowId"
    ENABLE_CELL_TEXT_SELECTION_OPTION: Final = "enableCellTextSelection"
    ENSURE_DOM_ORDER_OPTION: Final = "ensureDomOrder"
    ROW_SELECTION_OPTION: Final = "rowSelection"
    ROW_SELECTION_MODE: Final = "mode"
    ROW_SELECTION_MODE_SINGLE: Final = "singleRow"
    ROW_SELECTION_CHECKBOXES: Final = "checkboxes"
    ROW_SELECTION_ENABLE_CLICK: Final = "enableClickSelection"
    ROW_SELECTION_ENABLE_ONLY: Final = "enableSelection"

    SET_GRID_OPTION_METHOD: Final = "setGridOption"
    UPDATE_DATA_METHOD: Final = "updateData"

    COLUMN_FIELD: Final = "field"
    COLUMN_HEADER_NAME: Final = "headerName"
    COLUMN_WIDTH: Final = "width"
    COLUMN_COMPARATOR: Final = ":comparator"
    COLUMN_WRAP_TEXT: Final = "wrapText"
    COLUMN_AUTO_HEIGHT: Final = "autoHeight"
    COLUMN_RESIZABLE: Final = "resizable"
    COLUMN_SORTABLE: Final = "sortable"
    COLUMN_FILTER: Final = "filter"

    CELL_CLICKED_EVENT: Final = "cellClicked"
    EVENT_DATA: Final = "data"
    GET_ROW_ID_TEMPLATE: Final = "params => params.data.{row_id_field}"

    @classmethod
    def column(
        cls,
        *,
        field: str,
        header: str,
        width: int,
        comparator: str | None = None,
        wrap_text: bool = False,
    ) -> dict[str, object]:
        result: dict[str, object] = {
            cls.COLUMN_FIELD: field,
            cls.COLUMN_HEADER_NAME: header,
            cls.COLUMN_WIDTH: width,
        }
        if comparator is not None:
            result[cls.COLUMN_COMPARATOR] = comparator
        if wrap_text:
            result[cls.COLUMN_WRAP_TEXT] = True
            result[cls.COLUMN_AUTO_HEIGHT] = True
        return result

    @classmethod
    def options(
        cls,
        *,
        columns: list[dict[str, Any]],
        rows: list[dict[str, Any]],
        row_id_field: str,
    ) -> dict[str, Any]:
        return {
            cls.COLUMN_DEFINITIONS_OPTION: columns,
            cls.ROW_DATA_OPTION: rows,
            cls.DEFAULT_COLUMN_DEFINITION_OPTION: {
                cls.COLUMN_RESIZABLE: True,
                cls.COLUMN_SORTABLE: True,
                cls.COLUMN_FILTER: True,
            },
            cls.GET_ROW_ID_OPTION: cls.GET_ROW_ID_TEMPLATE.format(
                row_id_field=row_id_field
            ),
            cls.ENABLE_CELL_TEXT_SELECTION_OPTION: True,
            cls.ENSURE_DOM_ORDER_OPTION: True,
            cls.ROW_SELECTION_OPTION: {
                cls.ROW_SELECTION_MODE: cls.ROW_SELECTION_MODE_SINGLE,
                cls.ROW_SELECTION_CHECKBOXES: False,
                cls.ROW_SELECTION_ENABLE_CLICK: cls.ROW_SELECTION_ENABLE_ONLY,
            },
        }
