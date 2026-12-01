from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Callable, cast

import duckdb
import pandas as pd
from pytest import MonkeyPatch

from src.helpers.context import PipelineContext
from src.helpers.data_models import FragmentType, InnerDict, NameKey, OuterDict, ResourceGroup
from src.helpers.duckdb_utils import register_frame
from src.helpers.schema import (
    CARD_PARTITION_REVIEW_ROWS_TABLE,
    CARD_PARTITION_REVIEW_VIEW,
    CARD_PARTITION_TABLE,
    DOCX_OUTPUT_VIEW,
    OUTERDICT_MASK_EXCLUDED_NAME_VIEW,
    OUTERDICT_MASK_EXCLUDED_TABLE,
    PARQUET_OUTPUT_VIEW,
    XLSX_OUTPUT_VIEW,
)
from src.helpers.vars import (
    CARD_PARTITION_ARTIFACT_MODES,
    DRAW_LABEL,
    HCR_CATEGORY_COL,
    KTP_DOCX_MATCH_COL,
    KTP_ECONOMIES_COL,
    KTP_ECONOMY_MATCH_COL,
    KTP_FF_AUTHOR_ID_COL,
    KTP_FF_DISCARD_COL,
    KTP_FF_NOTE_COL,
    KTP_FILENAME_COL,
    KTP_FIRST_NAME_COL,
    KTP_FRAGMENT_COL,
    KTP_FRAGMENT_TYPE_COL,
    KTP_HCR_PRIMARY_AFFILIATIONS_COL,
    KTP_HCR_SECONDARY_AFFILIATIONS_COL,
    KTP_INNERDICT_JSONLINES_COL,
    KTP_LAST_NAME_COL,
    KTP_NAMEKEY_COL,
    KTP_PARTITION_COL,
    KTP_PARTITION_DOCX_VALUE,
    KTP_PARTITION_FLAG_DOCX_ANY_COL,
    KTP_PARTITION_FLAG_DOCX_TABLE_1_REQUIRED_ALL_COL,
    KTP_PARTITION_FLAG_SSN_COUNT_COL,
    KTP_PARTITION_FLAG_XLSX_ANY_COL,
    KTP_PARTITION_FLAG_XLSX_NON_EXACT_ANY_COL,
    KTP_PARTITION_NO_RESOLUTION_VALUE,
    KTP_PARTITION_SSN_VALUE,
    KTP_PARTITION_XLSX_VALUE,
    KTP_SSN_FIELD_DISPLAY_NAMES_LIST_COL,
    KTP_SSN_SUM_HIT_1PCT_COL,
    KTP_SSN_TOP_INSTITUTIONS_COL,
    KTP_SSNAD_FILENAME_COL,
    KTP_SSNAD_MATCH_COL,
    KTP_XLSX_MATCH_COL,
    KTP_XLSX_MATCH_FIRST_TOKENS_KEY,
    KTP_XLSX_MATCH_LAST_NAME_NORM_KEY,
    KTP_XLSX_MATCH_NAMEKEY_LAST_KEY,
    KTP_XLSX_MATCH_NAMEKEY_TOKENS_KEY,
    KTP_XLSX_MATCH_RULE_KEY,
    KTP_XLSX_MATCH_RULE_V1,
    KTP_XLSX_MATCH_RULE_V2,
    SSNAD_CITED_BY_COUNT_COL,
    SSNAD_DISPLAY_NAME_ALTERNATIVES_COL,
    SSNAD_DISPLAY_NAME_COL,
    SSNAD_WORKS_API_URL_COL,
    SSNAD_WORKS_COUNT_COL,
)
from src.steps import step_10_build_cards as step10


class DummyProcedure:
    dataset_id_field = KTP_NAMEKEY_COL


def _inner(data: dict[str, object]) -> InnerDict:
    return InnerDict.from_mapping(data, DummyProcedure())


def _name(first: str = "Ada", last: str = "Lovelace") -> NameKey:
    return NameKey(first_name=first, last_name=last)


def _xlsx_payload(*, exact: bool = True) -> str:
    return json.dumps(
        {
            KTP_XLSX_MATCH_NAMEKEY_TOKENS_KEY: ["ada"],
            KTP_XLSX_MATCH_NAMEKEY_LAST_KEY: "lovelace",
            KTP_XLSX_MATCH_FIRST_TOKENS_KEY: ["ada" if exact else "augusta"],
            KTP_XLSX_MATCH_LAST_NAME_NORM_KEY: "lovelace",
        }
    )


def _xlsx_v2_payload(*, rule: str, first_tokens: list[str] | None = None) -> str:
    return json.dumps(
        {
            KTP_XLSX_MATCH_RULE_KEY: rule,
            KTP_XLSX_MATCH_NAMEKEY_TOKENS_KEY: ["ada"],
            KTP_XLSX_MATCH_NAMEKEY_LAST_KEY: ["lovelace"],
            KTP_XLSX_MATCH_FIRST_TOKENS_KEY: first_tokens or ["ada"],
            KTP_XLSX_MATCH_LAST_NAME_NORM_KEY: ["lovelace"],
        }
    )


def _xlsx_inner(*, exact: bool = True, draw: object = 1) -> InnerDict:
    return _inner(
        {
            KTP_FILENAME_COL: "hcr.xlsx",
            KTP_FRAGMENT_COL: "11",
            KTP_FRAGMENT_TYPE_COL: "excel_row",
            DRAW_LABEL: draw,
            KTP_XLSX_MATCH_COL: _xlsx_payload(exact=exact),
        }
    )


def _docx_inner(*, complete: bool = True) -> InnerDict:
    return _inner(
        {
            KTP_FILENAME_COL: "manual.docx",
            KTP_FRAGMENT_COL: "1",
            KTP_FRAGMENT_TYPE_COL: "docx_row",
            "ktp.table_1_researcher_author": "Ada Lovelace",
            "ktp.table_1_affiliation": "Analytical Engine Lab" if complete else "",
        }
    )


def _sciscinet_inner(fragment: str = "A1") -> InnerDict:
    return _inner(
        {
            KTP_FILENAME_COL: json.dumps(["author_details.parquet"]),
            KTP_SSNAD_FILENAME_COL: "author_details.parquet",
            KTP_FRAGMENT_COL: fragment,
            KTP_FRAGMENT_TYPE_COL: "author_id",
        }
    )


def _state(*inner_dicts: InnerDict, name: NameKey | None = None) -> step10.CardPartitionRuleState:
    return step10._evaluate_card_partition_state(
        name or _name(),
        tuple(inner_dicts),
        sciscinet_filenames={"author_details.parquet"},
        docx_filenames={"manual.docx"},
    )


def test_partition_values_follow_subset1_complement_priority() -> None:
    subset1 = _state(_xlsx_inner(), _docx_inner(), _sciscinet_inner())
    assert subset1.subset1_ok
    assert step10._partition_value(subset1) == KTP_PARTITION_NO_RESOLUTION_VALUE

    xlsx_only = _state(_xlsx_inner(exact=False), _docx_inner(), _sciscinet_inner())
    assert xlsx_only.xlsx_any
    assert xlsx_only.xlsx_non_exact_any
    assert step10._partition_value(xlsx_only) == KTP_PARTITION_XLSX_VALUE

    sciscinet_only = _state(_xlsx_inner(), _docx_inner())
    assert sciscinet_only.sciscinet_count == 0
    assert step10._partition_value(sciscinet_only) == KTP_PARTITION_SSN_VALUE

    xlsx_plus_sciscinet = _state(
        _xlsx_inner(exact=False),
        _docx_inner(),
        _sciscinet_inner("A1"),
        _sciscinet_inner("A2"),
    )
    assert step10._partition_value(xlsx_plus_sciscinet) == KTP_PARTITION_SSN_VALUE

    docx_only = _state(_xlsx_inner(), _docx_inner(complete=False), _sciscinet_inner())
    assert step10._partition_value(docx_only) == KTP_PARTITION_DOCX_VALUE

    xlsx_docx_sciscinet = _state(_xlsx_inner(exact=False), _docx_inner(complete=False))
    assert step10._partition_value(xlsx_docx_sciscinet) == KTP_PARTITION_DOCX_VALUE


def test_flags_cover_missing_invalid_and_multi_docx_cases() -> None:
    missing_xlsx = _state(_inner({KTP_FILENAME_COL: "hcr.xlsx"}), _docx_inner(), _sciscinet_inner())
    assert not missing_xlsx.xlsx_any
    assert not missing_xlsx.xlsx_non_exact_any
    assert step10._partition_value(missing_xlsx) == KTP_PARTITION_XLSX_VALUE

    invalid_xlsx = _state(
        _inner({KTP_FILENAME_COL: "hcr.xlsx", KTP_XLSX_MATCH_COL: "not-json"}),
        _docx_inner(),
        _sciscinet_inner(),
    )
    assert invalid_xlsx.xlsx_any
    assert invalid_xlsx.xlsx_non_exact_any

    missing_docx = _state(_xlsx_inner(), _sciscinet_inner())
    assert not missing_docx.docx_any
    assert not missing_docx.docx_table_1_required_all
    assert step10._partition_value(missing_docx) == KTP_PARTITION_DOCX_VALUE

    multi_docx_one_complete = _state(
        _xlsx_inner(),
        _docx_inner(complete=False),
        _docx_inner(complete=True),
        _sciscinet_inner(),
    )
    assert multi_docx_one_complete.docx_any
    assert multi_docx_one_complete.docx_table_1_required_all
    assert multi_docx_one_complete.subset1_ok


def test_v2_xlsx_v1_rule_payload_is_non_exact_for_partitioning() -> None:
    state = _state(
        _inner(
            {
                KTP_FILENAME_COL: "hcr.xlsx",
                KTP_XLSX_MATCH_COL: _xlsx_v2_payload(
                    rule=KTP_XLSX_MATCH_RULE_V1,
                    first_tokens=["ada", "nunes"],
                ),
            }
        ),
        _docx_inner(),
        _sciscinet_inner(),
    )

    assert state.xlsx_any
    assert state.xlsx_non_exact_any
    assert step10._partition_value(state) == KTP_PARTITION_XLSX_VALUE


def test_v1_xlsx_rule_payload_preserves_legacy_exact_partitioning() -> None:
    state = _state(
        _inner(
            {
                KTP_FILENAME_COL: "hcr.xlsx",
                KTP_XLSX_MATCH_COL: json.dumps(
                    {
                        KTP_XLSX_MATCH_RULE_KEY: KTP_XLSX_MATCH_RULE_V1,
                        KTP_XLSX_MATCH_NAMEKEY_TOKENS_KEY: ["ada"],
                        KTP_XLSX_MATCH_NAMEKEY_LAST_KEY: "lovelace",
                        KTP_XLSX_MATCH_FIRST_TOKENS_KEY: ["ada"],
                        KTP_XLSX_MATCH_LAST_NAME_NORM_KEY: "lovelace",
                    }
                ),
            }
        ),
        _docx_inner(),
        _sciscinet_inner(),
    )

    assert state.xlsx_any
    assert not state.xlsx_non_exact_any
    assert state.subset1_ok


def test_v2_xlsx_v2_rule_payload_is_exact_for_partitioning() -> None:
    state = _state(
        _inner(
            {
                KTP_FILENAME_COL: "hcr.xlsx",
                KTP_XLSX_MATCH_COL: _xlsx_v2_payload(rule=KTP_XLSX_MATCH_RULE_V2),
            }
        ),
        _docx_inner(),
        _sciscinet_inner(),
    )

    assert state.xlsx_any
    assert not state.xlsx_non_exact_any
    assert state.subset1_ok


def test_partition_rows_sort_sciscinet_by_count_then_xlsx_tie_break() -> None:
    sc0_name = _name("Ada", "Zero")
    sc2_name = _name("Ada", "Two")
    sc2_xlsx_name = _name("Ada", "TwoXlsx")
    selected = [
        (
            sc2_xlsx_name,
            (
                _xlsx_inner(exact=False),
                _docx_inner(),
                _sciscinet_inner("1"),
                _sciscinet_inner("2"),
            ),
        ),
        (sc2_name, (_xlsx_inner(), _docx_inner(), _sciscinet_inner("1"), _sciscinet_inner("2"))),
        (sc0_name, (_xlsx_inner(), _docx_inner())),
    ]
    states = {
        name_key.to_json_key(): step10._evaluate_card_partition_state(
            name_key,
            tuple(inner_dicts),
            sciscinet_filenames={"author_details.parquet"},
            docx_filenames={"manual.docx"},
        )
        for name_key, inner_dicts in selected
    }

    with duckdb.connect(":memory:") as conn:
        df = step10._partition_rows_df(conn, selected, state_by_source_key=states, subset_mode=2)

    assert df[KTP_LAST_NAME_COL].tolist() == ["Zero", "Two", "TwoXlsx"]
    assert df[KTP_PARTITION_FLAG_SSN_COUNT_COL].tolist() == [0, 2, 2]
    assert df[KTP_PARTITION_COL].tolist() == [
        KTP_PARTITION_SSN_VALUE,
        KTP_PARTITION_SSN_VALUE,
        KTP_PARTITION_SSN_VALUE,
    ]


def test_partition_rows_use_sql_draw_order_not_input_order() -> None:
    selected: list[tuple[NameKey, tuple[InnerDict, ...]]] = [
        (_name("Ada", str(draw)), (_xlsx_inner(draw=draw), _docx_inner(), _sciscinet_inner()))
        for draw in ("10", "pilot.10", 2, None, "pilot.2")
    ]
    states = {
        name_key.to_json_key(): step10._evaluate_card_partition_state(
            name_key,
            inner_dicts,
            sciscinet_filenames={"author_details.parquet"},
            docx_filenames={"manual.docx"},
        )
        for name_key, inner_dicts in selected
    }

    with duckdb.connect(":memory:") as conn:
        df = step10._partition_rows_df(conn, selected, state_by_source_key=states, subset_mode=0)

    assert df[DRAW_LABEL].tolist() == ["pilot.2", "pilot.10", 2, "10", None]


def test_mode0_partition_rows_include_manual_review_and_subset1_entries() -> None:
    subset1_name = _name("Ada", "Complete")
    xlsx_manual_review_name = _name("Ada", "ReviewXlsx")
    selected: list[tuple[NameKey, tuple[InnerDict, ...]]] = [
        (subset1_name, (_xlsx_inner(), _docx_inner(), _sciscinet_inner())),
        (
            xlsx_manual_review_name,
            (_xlsx_inner(exact=False), _docx_inner(), _sciscinet_inner()),
        ),
    ]
    states = {
        name_key.to_json_key(): step10._evaluate_card_partition_state(
            name_key,
            tuple(inner_dicts),
            sciscinet_filenames={"author_details.parquet"},
            docx_filenames={"manual.docx"},
        )
        for name_key, inner_dicts in selected
    }

    with duckdb.connect(":memory:") as conn:
        df = step10._partition_rows_df(conn, selected, state_by_source_key=states, subset_mode=0)

    assert df[KTP_LAST_NAME_COL].tolist() == ["ReviewXlsx", "Complete"]
    assert df[KTP_PARTITION_COL].tolist() == [
        KTP_PARTITION_XLSX_VALUE,
        KTP_PARTITION_NO_RESOLUTION_VALUE,
    ]
    assert df["card_subset_mode"].tolist() == [0, 0]


def test_partition_artifact_modes_include_all_and_subset_complements() -> None:
    assert CARD_PARTITION_ARTIFACT_MODES == {0, 1, 2}


def test_run_mode4_selects_and_publishes_without_partition_db_writes(
    monkeypatch: MonkeyPatch,
) -> None:
    selected_name = _name("Ada", "Review")
    excluded_name = _name("Ada", "Complete")
    outer_dict = OuterDict.from_name_keys([selected_name, excluded_name])
    outer_dict.add_inner(selected_name, _xlsx_inner(exact=False))
    outer_dict.add_inner(excluded_name, _xlsx_inner())
    outer_dict.add_inner(excluded_name, _sciscinet_inner())

    sciscinet_resource = SimpleNamespace(
        name="author_details.parquet",
        group=ResourceGroup.SCISCINET_HF,
        fragment_type=FragmentType.AUTHOR_ID,
    )
    other_resource = SimpleNamespace(
        name="openalex_author_search_log.jsonl",
        group=ResourceGroup.KTP_PIPELINE_ARTIFACT,
        fragment_type=FragmentType.CSV_ROW,
    )
    resources = SimpleNamespace(
        parquet_resources={sciscinet_resource.name: sciscinet_resource},
        xlsx_resources={},
        world_bank_resource=other_resource,
        docx_resources={},
        openalex_author_search_log_resource=other_resource,
        openalex_paper_title_log_resource=other_resource,
    )
    config = SimpleNamespace(
        card_subset_mode=4,
        timezone="UTC",
        total_draws=1,
        files_config={"hcr_xlsx_2024": {"path": "/fake/HCR/HCR.xlsx"}},
        output_dir=Path("/no-write"),
        output_format="txt",
        pandoc_reference_docx=Path("/fake/reference.docx"),
    )
    log_messages: list[str] = []
    log_styles: list[str] = []
    zip_names: list[str] = []

    def capture_log(message: str, style: str) -> None:
        log_messages.append(message)
        log_styles.append(style)

    def fake_write_cards_zip(
        cards: dict[str, str],
        output_dir: Path,
        zip_name: str,
        *,
        output_format: str,
        reference_docx: Path,
        docx_workers: int,
        progress_callback: Callable[[int, int, str], None] | None,
    ) -> Path:
        assert len(cards) == 1
        assert output_dir == config.output_dir
        assert output_format == "txt"
        assert reference_docx == config.pandoc_reference_docx
        assert docx_workers >= 1
        assert progress_callback is not None
        progress_callback(1, 1, next(iter(cards)))
        zip_names.append(zip_name)
        return output_dir / zip_name

    monkeypatch.setattr(step10, "write_cards_zip", fake_write_cards_zip)
    conn = duckdb.connect(":memory:")
    try:
        context = cast(
            PipelineContext,
            SimpleNamespace(
                outer_dict=outer_dict,
                config=config,
                conn=conn,
                resources=resources,
                log=capture_log,
            ),
        )
        result = step10.run(context)
        mask_rows = conn.execute(f"SELECT * FROM {OUTERDICT_MASK_EXCLUDED_TABLE}").fetchall()
        mask_view_rows = conn.execute(
            f"SELECT * FROM {OUTERDICT_MASK_EXCLUDED_NAME_VIEW}"
        ).fetchall()
    finally:
        conn.close()

    cards = result.artifacts["cards"]
    assert len(cards) == 1
    assert "Review, Ada" in next(iter(cards.values()))
    assert "Subset applied: mode 4" in next(iter(cards.values()))
    assert zip_names == ["HCR_combined_cards.zip"]
    assert result.artifacts["zip_path"] == Path("/no-write/HCR_combined_cards.zip")
    assert result.artifacts["outer_dict_excluded"].to_serializable() == {}
    assert mask_rows == []
    assert mask_view_rows == []
    assert log_messages[0] == "OuterDict keys: 2"
    assert log_styles[:3] == ["green", "cyan", "cyan"]
    assert log_messages[1] == (
        "Exclude NameKeys before card build: 0 key(s) "
        "(0 with no InnerDicts; 0 with a duplicate set of InnerDicts)."
    )
    assert log_messages[2] == (
        "Archive excluded-NameKey OuterDict mask: 0 key(s) in "
        "outerdict_mask_excluded / outerdict_mask_namekeys_excluded."
    )
    assert result.messages[-2:] == [
        "Cards generated: 1",
        "Output zip: /no-write/HCR_combined_cards.zip",
    ]
    assert any(message.startswith("Card subset mode 4:") for message in log_messages)
    assert any("selected for current mode" in message for message in log_messages)
    assert "Building cards from selected subset" in log_messages
    assert any("Card build progress" in message for message in log_messages)
    assert any("Output write progress" in message for message in log_messages)


def test_equal_source_sets_keep_first_outerdict_namekey_and_exclude_empty_keys() -> None:
    first = _name("Ada", "First")
    later = _name("Ada", "Later")
    different = _name("Ada", "Different")
    empty = _name("Ada", "Empty")
    outer = OuterDict.from_name_keys([first, different, later, empty])

    for namekey, draw in ((first, "pilot.2"), (later, "pilot.10"), (different, "1")):
        outer.add_inner(namekey, _inner({
            KTP_FILENAME_COL: "hcr.xlsx",
            KTP_FRAGMENT_TYPE_COL: "excel_row",
            KTP_FRAGMENT_COL: "11",
            DRAW_LABEL: draw,
        }))
    for namekey, draw in ((first, "pilot.2"), (later, "pilot.10")):
        outer.add_inner(namekey, _inner({
            KTP_FILENAME_COL: "extra.docx",
            KTP_FRAGMENT_TYPE_COL: "docx_row",
            KTP_FRAGMENT_COL: "7",
            DRAW_LABEL: draw,
        }))

    messages: list[str] = []
    active, excluded = step10._exclude_later_equal_source_sets(outer, messages.append)

    assert list(active.keys()) == [first.to_json_key(), different.to_json_key()]
    assert list(excluded.keys()) == [later.to_json_key(), empty.to_json_key()]
    assert excluded.to_serializable() == {
        later.to_json_key(): [
            {
                KTP_FILENAME_COL: "hcr.xlsx",
                KTP_FRAGMENT_COL: {"type": "excel_row", "excel_row": "11"},
            },
            {
                KTP_FILENAME_COL: "extra.docx",
                KTP_FRAGMENT_COL: {"type": "docx_row", "docx_row": "7"},
            },
        ],
        empty.to_json_key(): [],
    }
    assert messages == [
        "Exclude NameKeys before card build: 2 key(s) "
        "(1 with no InnerDicts; 1 with a duplicate set of InnerDicts).",
        "Excluded NameKey: first=Ada, last=Later; kept NameKey: first=Ada, last=First",
        "Excluded NameKey: first=Ada, last=Empty; no InnerDicts",
    ]

    conn = duckdb.connect(":memory:")
    try:
        step10._persist_excluded_mask(conn, excluded)
        row = conn.execute(
            f'SELECT "{KTP_INNERDICT_JSONLINES_COL}" FROM {OUTERDICT_MASK_EXCLUDED_TABLE} '
            f'WHERE "{KTP_NAMEKEY_COL}" = ?',
            [later.to_json_key()],
        ).fetchone()
        assert row is not None
        assert [json.loads(line) for line in row[0].splitlines()] == (
            excluded.to_serializable()[later.to_json_key()]
        )
        assert conn.execute(
            f'SELECT "{KTP_FIRST_NAME_COL}", "{KTP_LAST_NAME_COL}" '
            f'FROM {OUTERDICT_MASK_EXCLUDED_NAME_VIEW} '
            f'ORDER BY "{KTP_LAST_NAME_COL}"'
        ).fetchall() == [("Ada", "Empty"), ("Ada", "Later")]
    finally:
        conn.close()


def test_equal_source_sets_keep_earlier_namekey_when_innerdict_draws_tie() -> None:
    first = _name("Gaoquan ", "Shi")
    later = _name("Gaoquan", "Shi")
    outer = OuterDict.from_name_keys([first, later])
    for namekey in (first, later):
        outer.add_inner(namekey, _inner({
            KTP_FILENAME_COL: "2016_HCR.xlsx",
            KTP_FRAGMENT_TYPE_COL: "excel_row",
            KTP_FRAGMENT_COL: "494",
            DRAW_LABEL: "120",
        }))

    active, excluded = step10._exclude_later_equal_source_sets(outer, lambda _message: None)

    assert list(active.keys()) == [first.to_json_key()]
    assert list(excluded.keys()) == [later.to_json_key()]


def _create_relation(
    conn: duckdb.DuckDBPyConnection,
    name: str,
    rows: list[dict[str, object]],
    columns: list[str],
) -> None:
    df = pd.DataFrame(rows, columns=columns)
    register_frame(conn, f"{name}_frame", df)
    conn.execute(f"CREATE OR REPLACE VIEW {name} AS SELECT * FROM {name}_frame")


def test_partition_review_view_has_specified_order_and_placeholders() -> None:
    conn = duckdb.connect(":memory:")
    partition_rows = pd.DataFrame(
        [
            {
                KTP_NAMEKEY_COL: "xlsx-source",
                KTP_PARTITION_COL: KTP_PARTITION_XLSX_VALUE,
                KTP_PARTITION_FLAG_XLSX_NON_EXACT_ANY_COL: True,
                KTP_PARTITION_FLAG_XLSX_ANY_COL: True,
                KTP_PARTITION_FLAG_SSN_COUNT_COL: 1,
                KTP_PARTITION_FLAG_DOCX_TABLE_1_REQUIRED_ALL_COL: True,
                KTP_PARTITION_FLAG_DOCX_ANY_COL: True,
                "card_subset_mode": 2,
                DRAW_LABEL: "1",
                KTP_FIRST_NAME_COL: "Ada",
                KTP_LAST_NAME_COL: "Xlsx",
            },
            {
                KTP_NAMEKEY_COL: "sc-zero-source",
                KTP_PARTITION_COL: KTP_PARTITION_SSN_VALUE,
                KTP_PARTITION_FLAG_XLSX_NON_EXACT_ANY_COL: False,
                KTP_PARTITION_FLAG_XLSX_ANY_COL: True,
                KTP_PARTITION_FLAG_SSN_COUNT_COL: 0,
                KTP_PARTITION_FLAG_DOCX_TABLE_1_REQUIRED_ALL_COL: True,
                KTP_PARTITION_FLAG_DOCX_ANY_COL: True,
                "card_subset_mode": 2,
                DRAW_LABEL: "2",
                KTP_FIRST_NAME_COL: "Ada",
                KTP_LAST_NAME_COL: "ScZero",
            },
            {
                KTP_NAMEKEY_COL: "sc-one-source",
                KTP_PARTITION_COL: KTP_PARTITION_SSN_VALUE,
                KTP_PARTITION_FLAG_XLSX_NON_EXACT_ANY_COL: False,
                KTP_PARTITION_FLAG_XLSX_ANY_COL: True,
                KTP_PARTITION_FLAG_SSN_COUNT_COL: 2,
                KTP_PARTITION_FLAG_DOCX_TABLE_1_REQUIRED_ALL_COL: True,
                KTP_PARTITION_FLAG_DOCX_ANY_COL: True,
                "card_subset_mode": 2,
                DRAW_LABEL: "2",
                KTP_FIRST_NAME_COL: "Ada",
                KTP_LAST_NAME_COL: "ScOne",
            },
            {
                KTP_NAMEKEY_COL: "docx-source",
                KTP_PARTITION_COL: KTP_PARTITION_DOCX_VALUE,
                KTP_PARTITION_FLAG_XLSX_NON_EXACT_ANY_COL: False,
                KTP_PARTITION_FLAG_XLSX_ANY_COL: True,
                KTP_PARTITION_FLAG_SSN_COUNT_COL: 1,
                KTP_PARTITION_FLAG_DOCX_TABLE_1_REQUIRED_ALL_COL: False,
                KTP_PARTITION_FLAG_DOCX_ANY_COL: True,
                "card_subset_mode": 2,
                DRAW_LABEL: "3",
                KTP_FIRST_NAME_COL: "Ada",
                KTP_LAST_NAME_COL: "Docx",
            },
        ]
    )
    step10._materialize_partition_table(conn, partition_rows)

    _create_relation(
        conn,
        XLSX_OUTPUT_VIEW,
        [
            {
                KTP_NAMEKEY_COL: "xlsx-source",
                KTP_FILENAME_COL: "hcr.xlsx",
                KTP_FRAGMENT_COL: "11",
                KTP_FRAGMENT_TYPE_COL: "excel_row",
                DRAW_LABEL: "1",
                KTP_FIRST_NAME_COL: "Ada",
                KTP_LAST_NAME_COL: "Xlsx",
                HCR_CATEGORY_COL: "Highly Cited",
                KTP_ECONOMIES_COL: "United Kingdom",
                KTP_ECONOMY_MATCH_COL: "exact",
                KTP_HCR_PRIMARY_AFFILIATIONS_COL: "Analytical Engine Lab",
                KTP_HCR_SECONDARY_AFFILIATIONS_COL: "Royal Society",
                KTP_XLSX_MATCH_COL: _xlsx_payload(exact=False),
            },
            {
                KTP_NAMEKEY_COL: "sc-zero-source",
                KTP_FILENAME_COL: "hcr.xlsx",
                KTP_FRAGMENT_COL: "12",
                KTP_FRAGMENT_TYPE_COL: "excel_row",
                DRAW_LABEL: "2",
                KTP_FIRST_NAME_COL: "Ada",
                KTP_LAST_NAME_COL: "ScZero",
                HCR_CATEGORY_COL: "ScZero HCR",
                KTP_ECONOMIES_COL: "France",
                KTP_ECONOMY_MATCH_COL: "singleton xlsx",
                KTP_HCR_PRIMARY_AFFILIATIONS_COL: "ScZero Xlsx Lab",
                KTP_HCR_SECONDARY_AFFILIATIONS_COL: "",
                KTP_XLSX_MATCH_COL: _xlsx_payload(),
            },
            {
                KTP_NAMEKEY_COL: "sc-one-source",
                KTP_FILENAME_COL: "hcr.xlsx",
                KTP_FRAGMENT_COL: "13",
                KTP_FRAGMENT_TYPE_COL: "excel_row",
                DRAW_LABEL: "2",
                KTP_FIRST_NAME_COL: "Ada",
                KTP_LAST_NAME_COL: "ScOne",
                HCR_CATEGORY_COL: "ScOne HCR",
                KTP_ECONOMIES_COL: "Canada",
                KTP_ECONOMY_MATCH_COL: "singleton xlsx",
                KTP_HCR_PRIMARY_AFFILIATIONS_COL: "ScOne Xlsx Lab",
                KTP_HCR_SECONDARY_AFFILIATIONS_COL: "",
                KTP_XLSX_MATCH_COL: _xlsx_payload(),
            },
        ],
        [
            KTP_NAMEKEY_COL,
            KTP_FILENAME_COL,
            KTP_FRAGMENT_COL,
            KTP_FRAGMENT_TYPE_COL,
            DRAW_LABEL,
            KTP_FIRST_NAME_COL,
            KTP_LAST_NAME_COL,
            HCR_CATEGORY_COL,
            KTP_ECONOMIES_COL,
            KTP_ECONOMY_MATCH_COL,
            KTP_HCR_PRIMARY_AFFILIATIONS_COL,
            KTP_HCR_SECONDARY_AFFILIATIONS_COL,
            KTP_XLSX_MATCH_COL,
        ],
    )
    _create_relation(
        conn,
        PARQUET_OUTPUT_VIEW,
        [
            {
                KTP_NAMEKEY_COL: "xlsx-source",
                KTP_FILENAME_COL: "author_details.parquet",
                KTP_FRAGMENT_COL: "A-xlsx",
                KTP_FRAGMENT_TYPE_COL: "author_id",
                KTP_FIRST_NAME_COL: "Ada",
                KTP_LAST_NAME_COL: "Xlsx",
                SSNAD_DISPLAY_NAME_COL: "Ada Xlsx OpenAlex",
                SSNAD_DISPLAY_NAME_ALTERNATIVES_COL: "[]",
                KTP_SSN_FIELD_DISPLAY_NAMES_LIST_COL: "['Math']",
                KTP_SSNAD_MATCH_COL: "xlsx-ssn-match",
                KTP_SSN_SUM_HIT_1PCT_COL: 2,
                KTP_SSN_TOP_INSTITUTIONS_COL: "Xlsx Singleton Institution",
                SSNAD_WORKS_COUNT_COL: 10,
                SSNAD_CITED_BY_COUNT_COL: 20,
                SSNAD_WORKS_API_URL_COL: "https://api.openalex.org/authors/A-xlsx",
            },
            {
                KTP_NAMEKEY_COL: "sc-one-source",
                KTP_FILENAME_COL: "author_details.parquet",
                KTP_FRAGMENT_COL: "A-sc-one",
                KTP_FRAGMENT_TYPE_COL: "author_id",
                KTP_FIRST_NAME_COL: "Ada",
                KTP_LAST_NAME_COL: "ScOne",
                SSNAD_DISPLAY_NAME_COL: "Ada ScOne OpenAlex",
                SSNAD_DISPLAY_NAME_ALTERNATIVES_COL: "[]",
                KTP_SSN_FIELD_DISPLAY_NAMES_LIST_COL: "['Physics']",
                KTP_SSNAD_MATCH_COL: "sc-one-ssn-match",
                KTP_SSN_SUM_HIT_1PCT_COL: 5,
                KTP_SSN_TOP_INSTITUTIONS_COL: "ScOne Singleton Institution",
                SSNAD_WORKS_COUNT_COL: 30,
                SSNAD_CITED_BY_COUNT_COL: 40,
                SSNAD_WORKS_API_URL_COL: "https://api.openalex.org/authors/A-sc-one",
            },
            {
                KTP_NAMEKEY_COL: "docx-source",
                KTP_FILENAME_COL: "author_details.parquet",
                KTP_FRAGMENT_COL: "A-docx",
                KTP_FRAGMENT_TYPE_COL: "author_id",
                KTP_FIRST_NAME_COL: "Ada",
                KTP_LAST_NAME_COL: "Docx",
                SSNAD_DISPLAY_NAME_COL: "Ada Docx OpenAlex",
                SSNAD_DISPLAY_NAME_ALTERNATIVES_COL: "[]",
                KTP_SSN_FIELD_DISPLAY_NAMES_LIST_COL: "['Biology']",
                KTP_SSNAD_MATCH_COL: "docx-ssn-match",
                KTP_SSN_SUM_HIT_1PCT_COL: 7,
                KTP_SSN_TOP_INSTITUTIONS_COL: "Docx Singleton Institution",
                SSNAD_WORKS_COUNT_COL: 50,
                SSNAD_CITED_BY_COUNT_COL: 60,
                SSNAD_WORKS_API_URL_COL: "https://api.openalex.org/authors/A-docx",
            },
        ],
        [
            KTP_NAMEKEY_COL,
            KTP_FILENAME_COL,
            KTP_FRAGMENT_COL,
            KTP_FRAGMENT_TYPE_COL,
            KTP_FIRST_NAME_COL,
            KTP_LAST_NAME_COL,
            SSNAD_DISPLAY_NAME_COL,
            SSNAD_DISPLAY_NAME_ALTERNATIVES_COL,
            KTP_SSN_FIELD_DISPLAY_NAMES_LIST_COL,
            KTP_SSNAD_MATCH_COL,
            KTP_SSN_SUM_HIT_1PCT_COL,
            KTP_SSN_TOP_INSTITUTIONS_COL,
            SSNAD_WORKS_COUNT_COL,
            SSNAD_CITED_BY_COUNT_COL,
            SSNAD_WORKS_API_URL_COL,
        ],
    )
    _create_relation(
        conn,
        DOCX_OUTPUT_VIEW,
        [
            {
                KTP_NAMEKEY_COL: "docx-source",
                KTP_FILENAME_COL: "manual.docx",
                KTP_FRAGMENT_COL: "7",
                KTP_FRAGMENT_TYPE_COL: "docx_row",
                DRAW_LABEL: "3",
                KTP_FIRST_NAME_COL: "Ada",
                KTP_LAST_NAME_COL: "Docx",
                KTP_DOCX_MATCH_COL: "docx-primary-match",
                "ktp.table_1_researcher_author": "Ada Docx",
                "ktp.table_1_affiliation": "Difference Institute",
            },
            {
                KTP_NAMEKEY_COL: "xlsx-source",
                KTP_FILENAME_COL: "manual.docx",
                KTP_FRAGMENT_COL: "8",
                KTP_FRAGMENT_TYPE_COL: "docx_row",
                DRAW_LABEL: "1",
                KTP_FIRST_NAME_COL: "Ada",
                KTP_LAST_NAME_COL: "Xlsx",
                KTP_DOCX_MATCH_COL: "xlsx-docx-match",
                "ktp.table_1_researcher_author": "Ada Xlsx Docx",
                "ktp.table_1_affiliation": "Xlsx Singleton Institute",
            },
            {
                KTP_NAMEKEY_COL: "sc-zero-source",
                KTP_FILENAME_COL: "manual.docx",
                KTP_FRAGMENT_COL: "9",
                KTP_FRAGMENT_TYPE_COL: "docx_row",
                DRAW_LABEL: "2",
                KTP_FIRST_NAME_COL: "Ada",
                KTP_LAST_NAME_COL: "ScZero",
                KTP_DOCX_MATCH_COL: "sc-zero-docx-match",
                "ktp.table_1_researcher_author": "Ada ScZero Docx",
                "ktp.table_1_affiliation": "ScZero Singleton Institute",
            },
            {
                KTP_NAMEKEY_COL: "sc-one-source",
                KTP_FILENAME_COL: "manual.docx",
                KTP_FRAGMENT_COL: "10",
                KTP_FRAGMENT_TYPE_COL: "docx_row",
                DRAW_LABEL: "2",
                KTP_FIRST_NAME_COL: "Ada",
                KTP_LAST_NAME_COL: "ScOne",
                KTP_DOCX_MATCH_COL: "sc-one-docx-match",
                "ktp.table_1_researcher_author": "Ada ScOne Docx",
                "ktp.table_1_affiliation": "ScOne Singleton Institute",
            },
        ],
        [
            KTP_NAMEKEY_COL,
            KTP_FILENAME_COL,
            KTP_FRAGMENT_COL,
            KTP_FRAGMENT_TYPE_COL,
            DRAW_LABEL,
            KTP_FIRST_NAME_COL,
            KTP_LAST_NAME_COL,
            KTP_DOCX_MATCH_COL,
            "ktp.table_1_researcher_author",
            "ktp.table_1_affiliation",
        ],
    )

    review_columns = step10._create_partition_review_view(conn)
    review_df = conn.execute(f"SELECT * FROM {CARD_PARTITION_REVIEW_VIEW}").df()

    assert conn.execute(f"SELECT COUNT(*) FROM {CARD_PARTITION_TABLE}").fetchone() == (4,)
    assert conn.execute(
        f"SELECT COUNT(*) FROM {CARD_PARTITION_REVIEW_ROWS_TABLE}"
    ).fetchone() == (4,)
    assert review_df.columns.tolist() == review_columns
    assert review_df.columns.tolist() == [
        KTP_NAMEKEY_COL,
        KTP_PARTITION_COL,
        KTP_FILENAME_COL,
        KTP_FRAGMENT_COL,
        KTP_FRAGMENT_TYPE_COL,
        DRAW_LABEL,
        KTP_FF_AUTHOR_ID_COL,
        KTP_FF_DISCARD_COL,
        KTP_FF_NOTE_COL,
        KTP_FIRST_NAME_COL,
        KTP_LAST_NAME_COL,
        SSNAD_DISPLAY_NAME_COL,
        SSNAD_DISPLAY_NAME_ALTERNATIVES_COL,
        HCR_CATEGORY_COL,
        KTP_SSN_FIELD_DISPLAY_NAMES_LIST_COL,
        KTP_ECONOMIES_COL,
        KTP_ECONOMY_MATCH_COL,
        KTP_HCR_PRIMARY_AFFILIATIONS_COL,
        KTP_HCR_SECONDARY_AFFILIATIONS_COL,
        KTP_SSN_TOP_INSTITUTIONS_COL,
        KTP_PARTITION_FLAG_XLSX_NON_EXACT_ANY_COL,
        KTP_PARTITION_FLAG_XLSX_ANY_COL,
        KTP_XLSX_MATCH_COL,
        KTP_PARTITION_FLAG_SSN_COUNT_COL,
        KTP_SSNAD_MATCH_COL,
        KTP_SSN_SUM_HIT_1PCT_COL,
        SSNAD_WORKS_COUNT_COL,
        SSNAD_CITED_BY_COUNT_COL,
        SSNAD_WORKS_API_URL_COL,
        KTP_PARTITION_FLAG_DOCX_TABLE_1_REQUIRED_ALL_COL,
        KTP_PARTITION_FLAG_DOCX_ANY_COL,
        KTP_DOCX_MATCH_COL,
        "ktp.table_1_researcher_author",
        "ktp.table_1_affiliation",
    ]
    assert review_df[KTP_NAMEKEY_COL].tolist() == [
        "xlsx-source",
        "sc-zero-source",
        "sc-one-source",
        "docx-source",
    ]
    assert review_df[KTP_FF_DISCARD_COL].isna().all()
    assert review_df[KTP_FF_NOTE_COL].isna().all()

    xlsx_row = review_df[review_df[KTP_NAMEKEY_COL] == "xlsx-source"].iloc[0]
    assert xlsx_row[KTP_FILENAME_COL] == "hcr.xlsx\nauthor_details.parquet\nmanual.docx"
    assert xlsx_row[KTP_FF_AUTHOR_ID_COL] == "A-xlsx"
    assert xlsx_row[SSNAD_DISPLAY_NAME_COL] == "Ada Xlsx OpenAlex"
    assert xlsx_row[KTP_DOCX_MATCH_COL] == "xlsx-docx-match"
    assert xlsx_row["ktp.table_1_affiliation"] == "Xlsx Singleton Institute"

    sc_placeholder = review_df[review_df[KTP_NAMEKEY_COL] == "sc-zero-source"].iloc[0]
    assert sc_placeholder[KTP_FILENAME_COL] == "hcr.xlsx\nmanual.docx"
    assert pd.isna(sc_placeholder[KTP_FF_AUTHOR_ID_COL])
    assert pd.isna(sc_placeholder[SSNAD_DISPLAY_NAME_COL])
    assert sc_placeholder[HCR_CATEGORY_COL] == "ScZero HCR"
    assert sc_placeholder[KTP_DOCX_MATCH_COL] == "sc-zero-docx-match"
    assert sc_placeholder[KTP_PARTITION_FLAG_SSN_COUNT_COL] == 0

    sc_row = review_df[review_df[KTP_NAMEKEY_COL] == "sc-one-source"].iloc[0]
    assert sc_row[KTP_FRAGMENT_COL] == "13\nA-sc-one\n10"
    assert sc_row[KTP_FF_AUTHOR_ID_COL] == "A-sc-one"
    assert sc_row[HCR_CATEGORY_COL] == "ScOne HCR"
    assert sc_row["ktp.table_1_affiliation"] == "ScOne Singleton Institute"

    docx_row = review_df[review_df[KTP_NAMEKEY_COL] == "docx-source"].iloc[0]
    assert docx_row[KTP_FILENAME_COL] == "author_details.parquet\nmanual.docx"
    assert docx_row["ktp.table_1_affiliation"] == "Difference Institute"
    assert docx_row[KTP_FF_AUTHOR_ID_COL] == "A-docx"
    assert docx_row[SSNAD_DISPLAY_NAME_COL] == "Ada Docx OpenAlex"
    assert pd.isna(docx_row[HCR_CATEGORY_COL])


def test_partition_review_view_merges_all_available_context_values() -> None:
    conn = duckdb.connect(":memory:")
    partition_rows = pd.DataFrame(
        [
            {
                KTP_NAMEKEY_COL: "xlsx-source",
                KTP_PARTITION_COL: KTP_PARTITION_XLSX_VALUE,
                KTP_PARTITION_FLAG_XLSX_NON_EXACT_ANY_COL: True,
                KTP_PARTITION_FLAG_XLSX_ANY_COL: True,
                KTP_PARTITION_FLAG_SSN_COUNT_COL: 2,
                KTP_PARTITION_FLAG_DOCX_TABLE_1_REQUIRED_ALL_COL: True,
                KTP_PARTITION_FLAG_DOCX_ANY_COL: True,
                "card_subset_mode": 2,
                DRAW_LABEL: "1",
                KTP_FIRST_NAME_COL: "Ada",
                KTP_LAST_NAME_COL: "Merged",
            }
        ]
    )
    step10._materialize_partition_table(conn, partition_rows)

    _create_relation(
        conn,
        XLSX_OUTPUT_VIEW,
        [
            {
                KTP_NAMEKEY_COL: "xlsx-source",
                KTP_FILENAME_COL: "hcr.xlsx",
                KTP_FRAGMENT_COL: "11",
                KTP_FRAGMENT_TYPE_COL: "excel_row",
                DRAW_LABEL: "1",
                KTP_FIRST_NAME_COL: "Ada",
                KTP_LAST_NAME_COL: "Merged",
                HCR_CATEGORY_COL: "Highly Cited",
                KTP_XLSX_MATCH_COL: _xlsx_payload(exact=False),
            }
        ],
        [
            KTP_NAMEKEY_COL,
            KTP_FILENAME_COL,
            KTP_FRAGMENT_COL,
            KTP_FRAGMENT_TYPE_COL,
            DRAW_LABEL,
            KTP_FIRST_NAME_COL,
            KTP_LAST_NAME_COL,
            HCR_CATEGORY_COL,
            KTP_XLSX_MATCH_COL,
        ],
    )
    _create_relation(
        conn,
        PARQUET_OUTPUT_VIEW,
        [
            {
                KTP_NAMEKEY_COL: "xlsx-source",
                KTP_FILENAME_COL: "author_details.parquet",
                KTP_FRAGMENT_COL: "A-1",
                KTP_FRAGMENT_TYPE_COL: "author_id",
                SSNAD_DISPLAY_NAME_COL: "Ada One",
            },
            {
                KTP_NAMEKEY_COL: "xlsx-source",
                KTP_FILENAME_COL: "author_details.parquet",
                KTP_FRAGMENT_COL: "A-2",
                KTP_FRAGMENT_TYPE_COL: "author_id",
                SSNAD_DISPLAY_NAME_COL: "Ada Two",
            },
        ],
        [
            KTP_NAMEKEY_COL,
            KTP_FILENAME_COL,
            KTP_FRAGMENT_COL,
            KTP_FRAGMENT_TYPE_COL,
            SSNAD_DISPLAY_NAME_COL,
        ],
    )
    _create_relation(
        conn,
        DOCX_OUTPUT_VIEW,
        [
            {
                KTP_NAMEKEY_COL: "xlsx-source",
                KTP_FILENAME_COL: "manual.docx",
                KTP_FRAGMENT_COL: "1",
                KTP_FRAGMENT_TYPE_COL: "docx_row",
                KTP_DOCX_MATCH_COL: "docx-one\nline",
            },
            {
                KTP_NAMEKEY_COL: "xlsx-source",
                KTP_FILENAME_COL: "manual.docx",
                KTP_FRAGMENT_COL: "2",
                KTP_FRAGMENT_TYPE_COL: "docx_row",
                KTP_DOCX_MATCH_COL: "docx-two",
            },
        ],
        [
            KTP_NAMEKEY_COL,
            KTP_FILENAME_COL,
            KTP_FRAGMENT_COL,
            KTP_FRAGMENT_TYPE_COL,
            KTP_DOCX_MATCH_COL,
        ],
    )

    step10._create_partition_review_view(conn)
    review_row = conn.execute(f"SELECT * FROM {CARD_PARTITION_REVIEW_VIEW}").df().iloc[0]

    assert review_row[KTP_FF_AUTHOR_ID_COL] == "A-1\nA-2"
    assert review_row[SSNAD_DISPLAY_NAME_COL] == "Ada One\nAda Two"
    assert review_row[KTP_DOCX_MATCH_COL] == "docx-one\nline\n-----\ndocx-two"


def test_partition_review_view_includes_no_resolution_partition_context() -> None:
    conn = duckdb.connect(":memory:")
    partition_rows = pd.DataFrame(
        [
            {
                KTP_NAMEKEY_COL: "subset1-source",
                KTP_PARTITION_COL: KTP_PARTITION_NO_RESOLUTION_VALUE,
                KTP_PARTITION_FLAG_XLSX_NON_EXACT_ANY_COL: False,
                KTP_PARTITION_FLAG_XLSX_ANY_COL: True,
                KTP_PARTITION_FLAG_SSN_COUNT_COL: 1,
                KTP_PARTITION_FLAG_DOCX_TABLE_1_REQUIRED_ALL_COL: True,
                KTP_PARTITION_FLAG_DOCX_ANY_COL: True,
                "card_subset_mode": 1,
                DRAW_LABEL: "1",
                KTP_FIRST_NAME_COL: "Ada",
                KTP_LAST_NAME_COL: "Subset",
            }
        ]
    )
    step10._materialize_partition_table(conn, partition_rows)

    _create_relation(
        conn,
        XLSX_OUTPUT_VIEW,
        [
            {
                KTP_NAMEKEY_COL: "subset1-source",
                KTP_FILENAME_COL: "hcr.xlsx",
                KTP_FRAGMENT_COL: "21",
                KTP_FRAGMENT_TYPE_COL: "excel_row",
                HCR_CATEGORY_COL: "Highly Cited",
                KTP_XLSX_MATCH_COL: _xlsx_payload(),
            }
        ],
        [
            KTP_NAMEKEY_COL,
            KTP_FILENAME_COL,
            KTP_FRAGMENT_COL,
            KTP_FRAGMENT_TYPE_COL,
            HCR_CATEGORY_COL,
            KTP_XLSX_MATCH_COL,
        ],
    )
    _create_relation(
        conn,
        PARQUET_OUTPUT_VIEW,
        [
            {
                KTP_NAMEKEY_COL: "subset1-source",
                KTP_FILENAME_COL: "author_details.parquet",
                KTP_FRAGMENT_COL: "A-subset",
                KTP_FRAGMENT_TYPE_COL: "author_id",
                SSNAD_DISPLAY_NAME_COL: "Ada Subset OpenAlex",
                KTP_SSNAD_MATCH_COL: "ssn-match",
            }
        ],
        [
            KTP_NAMEKEY_COL,
            KTP_FILENAME_COL,
            KTP_FRAGMENT_COL,
            KTP_FRAGMENT_TYPE_COL,
            SSNAD_DISPLAY_NAME_COL,
            KTP_SSNAD_MATCH_COL,
        ],
    )
    _create_relation(
        conn,
        DOCX_OUTPUT_VIEW,
        [
            {
                KTP_NAMEKEY_COL: "subset1-source",
                KTP_FILENAME_COL: "manual.docx",
                KTP_FRAGMENT_COL: "4",
                KTP_FRAGMENT_TYPE_COL: "docx_row",
                KTP_DOCX_MATCH_COL: "docx-match",
                "ktp.table_1_affiliation": "Subset Institute",
            }
        ],
        [
            KTP_NAMEKEY_COL,
            KTP_FILENAME_COL,
            KTP_FRAGMENT_COL,
            KTP_FRAGMENT_TYPE_COL,
            KTP_DOCX_MATCH_COL,
            "ktp.table_1_affiliation",
        ],
    )

    step10._create_partition_review_view(conn)
    review_df = conn.execute(f"SELECT * FROM {CARD_PARTITION_REVIEW_VIEW}").df()

    assert len(review_df) == 1
    review_row = review_df.iloc[0]
    assert review_row[KTP_PARTITION_COL] == KTP_PARTITION_NO_RESOLUTION_VALUE
    assert review_row[KTP_FILENAME_COL] == "hcr.xlsx\nauthor_details.parquet\nmanual.docx"
    assert review_row[KTP_FF_AUTHOR_ID_COL] == "A-subset"
    assert review_row[HCR_CATEGORY_COL] == "Highly Cited"
    assert review_row[SSNAD_DISPLAY_NAME_COL] == "Ada Subset OpenAlex"
    assert review_row["ktp.table_1_affiliation"] == "Subset Institute"


def test_partition_review_view_merges_json_typed_context_values_as_display_text() -> None:
    conn = duckdb.connect(":memory:")
    partition_rows = pd.DataFrame(
        [
            {
                KTP_NAMEKEY_COL: "sc-source",
                KTP_PARTITION_COL: KTP_PARTITION_SSN_VALUE,
                KTP_PARTITION_FLAG_XLSX_NON_EXACT_ANY_COL: False,
                KTP_PARTITION_FLAG_XLSX_ANY_COL: True,
                KTP_PARTITION_FLAG_SSN_COUNT_COL: 0,
                KTP_PARTITION_FLAG_DOCX_TABLE_1_REQUIRED_ALL_COL: True,
                KTP_PARTITION_FLAG_DOCX_ANY_COL: True,
                "card_subset_mode": 2,
                DRAW_LABEL: "1",
                KTP_FIRST_NAME_COL: "Ada",
                KTP_LAST_NAME_COL: "Json",
            }
        ]
    )
    step10._materialize_partition_table(conn, partition_rows)
    conn.execute(
        f"""
        CREATE OR REPLACE VIEW {XLSX_OUTPUT_VIEW} AS
        SELECT
            'sc-source' AS "{KTP_NAMEKEY_COL}",
            'hcr.xlsx' AS "{KTP_FILENAME_COL}",
            '1' AS "{KTP_FRAGMENT_COL}",
            'excel_row' AS "{KTP_FRAGMENT_TYPE_COL}",
            json('["United States"]') AS "{KTP_ECONOMIES_COL}"
        UNION ALL
        SELECT
            'sc-source' AS "{KTP_NAMEKEY_COL}",
            'hcr.xlsx' AS "{KTP_FILENAME_COL}",
            '2' AS "{KTP_FRAGMENT_COL}",
            'excel_row' AS "{KTP_FRAGMENT_TYPE_COL}",
            json('["Canada"]') AS "{KTP_ECONOMIES_COL}"
        """
    )
    conn.execute(
        f"""
        CREATE OR REPLACE VIEW {PARQUET_OUTPUT_VIEW} AS
        SELECT CAST(NULL AS VARCHAR) AS "{KTP_NAMEKEY_COL}"
        WHERE FALSE
        """
    )
    conn.execute(
        f"""
        CREATE OR REPLACE VIEW {DOCX_OUTPUT_VIEW} AS
        SELECT CAST(NULL AS VARCHAR) AS "{KTP_NAMEKEY_COL}"
        WHERE FALSE
        """
    )

    step10._create_partition_review_view(conn)
    review_row = conn.execute(f"SELECT * FROM {CARD_PARTITION_REVIEW_VIEW}").df().iloc[0]

    assert review_row[KTP_ECONOMIES_COL] == '["United States"]\n["Canada"]'
