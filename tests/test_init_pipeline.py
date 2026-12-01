from __future__ import annotations

import argparse
import json
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import duckdb

from src.helpers.context import PipelineContext
from src.helpers.data_models import NameKey
from src.helpers.init_pipeline import _load_outerdict_stub, init_pipeline
from src.helpers.jsonlines import dumps_jsonlines
from src.helpers.schema import (
    OUTERDICT_STUB_TABLE,
    PARQUET_INNERDICT_TABLE,
    PARQUET_LEGACY_ROWS_INNERDICT_TABLE,
    SAMPLES_WITH_NAMES_VIEW,
)
from src.helpers.vars import (
    DRAW_LABEL,
    KTP_FILENAME_COL,
    KTP_FIRST_NAME_COL,
    KTP_FRAGMENT_COL,
    KTP_INNERDICT_JSONLINES_COL,
    KTP_LAST_NAME_COL,
    KTP_NAMEKEY_COL,
    STEP_BUILD_OUTERDICT,
    STEP_MATCH_PARQUET,
)
from src.steps.step_06_build_outerdict_stub import run as run_step_06


def test_resume_hydrates_parquet_from_jsonlines_innerdict_table(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import src.helpers.init_pipeline as init_module
    import src.helpers.pipeline_manager as pipeline_manager_module

    source_key = NameKey(
        **{"ktp.first_name": "Ada", "ktp.last_name": "Lovelace"}
    ).to_json_key()
    db_file = tmp_path / "pipeline.duckdb"
    state_file = tmp_path / "pipeline_state.json"
    config_path = tmp_path / "config.json"
    config_path.write_text("{}", encoding="utf-8")
    state_file.write_text(
        json.dumps({"steps_completed": [STEP_BUILD_OUTERDICT, STEP_MATCH_PARQUET]}),
        encoding="utf-8",
    )

    conn = duckdb.connect(str(db_file))
    try:
        conn.execute(
            f'CREATE TABLE {SAMPLES_WITH_NAMES_VIEW} '
            f'("{KTP_FIRST_NAME_COL}" VARCHAR, "{KTP_LAST_NAME_COL}" VARCHAR, '
            f'"{DRAW_LABEL}" VARCHAR)'
        )
        conn.execute(
            f"INSERT INTO {SAMPLES_WITH_NAMES_VIEW} VALUES (?, ?, ?)",
            ["Ada", "Lovelace", "pilot.1"],
        )
        conn.execute(
            f'CREATE TABLE {OUTERDICT_STUB_TABLE} '
            f'("{KTP_NAMEKEY_COL}" VARCHAR)'
        )
        conn.execute(f"INSERT INTO {OUTERDICT_STUB_TABLE} VALUES (?)", [source_key])
        conn.execute(
            f'''
            CREATE TABLE {PARQUET_INNERDICT_TABLE} (
                "{KTP_NAMEKEY_COL}" VARCHAR,
                "{KTP_INNERDICT_JSONLINES_COL}" VARCHAR
            )
            '''
        )
        conn.execute(
            f"INSERT INTO {PARQUET_INNERDICT_TABLE} VALUES (?, ?)",
            [source_key, dumps_jsonlines([{KTP_FRAGMENT_COL: "A123"}])],
        )
        conn.execute(
            f'''
            CREATE TABLE {PARQUET_LEGACY_ROWS_INNERDICT_TABLE} (
                "{KTP_NAMEKEY_COL}" VARCHAR,
                "{KTP_FRAGMENT_COL}" VARCHAR
            )
            '''
        )
        conn.execute(
            f'INSERT INTO {PARQUET_LEGACY_ROWS_INNERDICT_TABLE} VALUES (?, ?)',
            [source_key, "legacy-value"],
        )
    finally:
        conn.close()

    config = SimpleNamespace(
        state_file=state_file,
        db_file=db_file,
        duckdb_extensions={},
    )
    monkeypatch.setattr(init_module.PipelineConfig, "from_json", staticmethod(lambda _path: config))
    monkeypatch.setattr(init_module, "register_pipeline_resources", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        pipeline_manager_module,
        "load_duckdb_extension",
        lambda *_args, **_kwargs: None,
    )

    result = init_pipeline(
        argparse.Namespace(config=config_path, new=False),
        interactive=False,
        reset_confirmed=False,
    )
    try:
        assert result.context.outer_dict is not None
        innerdicts = result.context.outer_dict.get_inner_by_key(source_key)
        assert len(innerdicts) == 1
        assert innerdicts[0].data == {KTP_FRAGMENT_COL: "A123"}
    finally:
        result.monitor.stop()
        result.context.manager.close()


def test_step_06_and_stub_loader_keep_first_draw_order() -> None:
    conn = duckdb.connect(":memory:")
    try:
        conn.execute(
            f'CREATE TABLE {SAMPLES_WITH_NAMES_VIEW} ('
            f'"{KTP_FILENAME_COL}" VARCHAR, "{KTP_FRAGMENT_COL}" VARCHAR, '
            f'"{DRAW_LABEL}" VARCHAR, "{KTP_FIRST_NAME_COL}" VARCHAR, '
            f'"{KTP_LAST_NAME_COL}" VARCHAR)'
        )
        conn.executemany(
            f"INSERT INTO {SAMPLES_WITH_NAMES_VIEW} VALUES (?, ?, ?, ?, ?)",
            [
                ("2020_HCR.xlsx", "520", "1811", "Gaoquan", "Shi"),
                ("2016_HCR.xlsx", "494", "120", "Gaoquan ", "Shi"),
                ("pilot.xlsx", "10", "pilot.10", "Pilot10", "A"),
                ("pilot.xlsx", "2", "pilot.2", "Pilot2", "A"),
                ("2020_HCR.xlsx", "521", "2200", "Gaoquan", "Shi"),
                ("unknown.xlsx", "99", "99", None, "Excluded"),
            ],
        )
        context = SimpleNamespace(conn=conn, log=None)
        run_step_06(cast(PipelineContext, context))
        expected = [
            NameKey(first_name=first, last_name=last).to_json_key()
            for first, last in (
                ("Pilot2", "A"),
                ("Pilot10", "A"),
                ("Gaoquan ", "Shi"),
                ("Gaoquan", "Shi"),
            )
        ]
        assert list(context.outer_dict.keys()) == expected

        rows = conn.execute(
            f'SELECT "{KTP_NAMEKEY_COL}", "{KTP_INNERDICT_JSONLINES_COL}" '
            f'FROM {OUTERDICT_STUB_TABLE}'
        ).fetchall()
        conn.execute(f"DELETE FROM {OUTERDICT_STUB_TABLE}")
        conn.executemany(
            f"INSERT INTO {OUTERDICT_STUB_TABLE} VALUES (?, ?)",
            list(reversed(rows)),
        )
        assert list(_load_outerdict_stub(conn, OUTERDICT_STUB_TABLE).keys()) == expected
    finally:
        conn.close()
