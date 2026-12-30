"""Synthetic 307-person sample, with no population database or author log."""
import asyncio
import json
from collections import Counter
from http import HTTPStatus
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import duckdb
import pytest
import requests
from nicegui import app

from src.detours.detour_ai_augment.protected.src.backend.helpers.api import configured_pull_lines
from src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.ai_augment_config import (  # noqa: E501
    AiAugmentDetourConfig,
)
from src.detours.detour_ai_augment.protected.src.backend.helpers.vars import (
    DOCX_COLUMNS,
    MAP_SUBSET_0_TO_BATCH_KEY,
    REPLAY_LOG_KEY,
    AiAugmentCohort,
)
from src.detours.detour_ai_augment.protected.src.backend.patch_ineligible_29 import (
    RESOLVED_29_KEY,
    STAGING_29,
    apply_resolved_29,
)
from src.detours.detour_ai_augment.protected.tests.fixtures.pytest_fixtures import source_population
from src.detours.detour_ai_augment.src.backend.helpers.data_models.ai_augment_context import (
    AiAugmentBackendContext,
)
from src.detours.detour_ai_augment.src.backend.helpers.data_models.ai_augment_singular_outer_dict import (  # noqa: E501
    AiAugmentSingularOuterDict,
)
from src.detours.detour_ai_augment.src.control_centre.dashboard.ui import _BackendDatabaseClient
from src.detours.detour_ai_augment.tests.control_centre.test_ui import controller, set_researchers
from src.detours.detour_match_ineligible_29.__main__ import _parse_args, _run_operations
from src.detours.detour_match_ineligible_29.helpers import (
    card_rows,
    mask_key,
    mask_row,
    read_json,
    source_db,
    source_key,
)
from src.detours.detour_match_ineligible_29.helpers.context import (
    MatchIneligibleContext,
    RegressionContext,
    ReproducibleContext,
)
from src.detours.detour_match_ineligible_29.helpers.vars import (
    BLUEPRINT,
    FROZEN,
    MASK_KEY,
    RESOURCE_POOR_DUCKDB_CONFIG,
    TITLE_LOG_KEY,
    Operation,
    SourceKeyMask,
)
from src.detours.detour_match_ineligible_29.operations.freeze import (
    _resolve,
    _select_ids,
    _ssn_innerdicts_by_author_id,
    _work_titles,
    freeze,
)
from src.helpers.config import PipelineConfig
from src.helpers.data_models.outerdict import InnerDict, NameKey
from src.helpers.data_models.sourcekey import FragmentType
from src.helpers.files import file_sha256
from src.helpers.jsonlines import dumps_jsonlines, loads_jsonlines
from src.helpers.openalex import (
    openalex_work_title_paperids_from_query,
    openalex_work_title_rows_from_log,
)
from src.helpers.outerdict_utils import serialize_outerdict_mask
from src.helpers.procedures import ParquetMatchProcedure, XlsxMatchProcedure
from src.helpers.schema import (
    DOCX_INNERDICT_TABLE,
    PARQUET_ALL_HITS_TABLE,
    PARQUET_AUTHOR_PAPERS_TABLE,
    PARQUET_INNERDICT_TABLE,
    POPULATION_ECON_TABLE,
    POPULATION_NAMES_TABLE,
    POPULATION_TABLE,
    REGISTERED_RESOURCES_TABLE,
)
from src.helpers.vars import (
    DRAW_LABEL,
    HCR_CATEGORY_COL,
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
    KTP_OPENALEX_MATCH_COL,
    KTP_POPULATION_INDEX_COL,
    KTP_PRIORITY_COL,
    KTP_PRIORITY_GROUP_COL,
    KTP_SSN_HIT_RULE_KEY,
    KTP_SSN_HIT_WORKS_COUNT_RAW_COL,
    KTP_SSN_SUM_HIT_1PCT_COL,
    KTP_SSN_TOP_OLDEST_PAPERS_COL,
    KTP_SSNAD_MATCH_COL,
    KTP_XLSX_MATCH_COL,
    OPENALEX_PAPER_TITLE_LOG_KEY,
    OPENALEX_PAPER_TITLE_PARQUET_KEY,
    OPENALEX_TITLE_COL,
    SSNP_DATE_COL,
    SSNP_PAPERID_COL,
)
from tests.test_step_09_match_parquet import _write_step_09_fixture_parquet

BASE = Path("config_ai_augment_prod_20261125.json")
_MASK_FILENAME = f"{MASK_KEY}.json"


@pytest.fixture
def ai_config(pytestconfig: pytest.Config) -> AiAugmentDetourConfig:
    return AiAugmentDetourConfig.from_json(pytestconfig.rootpath / BASE, verify_hash_on_init=False)


@pytest.fixture
def title_inputs(
    tmp_path: Path, ai_config: AiAugmentDetourConfig, monkeypatch: pytest.MonkeyPatch,
) -> AiAugmentDetourConfig:
    monkeypatch.chdir(tmp_path)
    config = ai_config
    main = tmp_path / "pipeline.jsonl"
    main.write_text("must not change")
    private = tmp_path / "separate.jsonl"
    private.touch()
    parquet = tmp_path / "titles.parquet"
    with duckdb.connect(config=RESOURCE_POOR_DUCKDB_CONFIG) as conn:
        _write_step_09_fixture_parquet(
            conn, parquet, f'"{SSNP_PAPERID_COL}" VARCHAR, "{OPENALEX_TITLE_COL}" VARCHAR',
            [("W1", "Cached"), ("W2", None)],
        )
    for key, path in ((TITLE_LOG_KEY, private), (OPENALEX_PAPER_TITLE_LOG_KEY, main),
                      (OPENALEX_PAPER_TITLE_PARQUET_KEY, parquet)):
        config.files_config[key] = {"path": str(path), "desc": key, "sha256": file_sha256(path)}

    def get(url: str, *, timeout: float) -> requests.Response:
        assert urlsplit(url).path == "/works"
        assert openalex_work_title_paperids_from_query(urlsplit(url).query) == ("W3",)
        response = requests.Response()
        response.status_code = HTTPStatus.OK
        response._content = b'{"results":[{"id":"https://openalex.org/W3","title":"Fetched"}]}'
        return response

    monkeypatch.setenv("OPENALEX_API_KEY", "test-secret")
    monkeypatch.setattr(requests, "get", get)
    return config


def test_titles_reuse_nulls_and_log_only_missing_to_private_resource(
    title_inputs: PipelineConfig, monkeypatch: pytest.MonkeyPatch,
) -> None:
    files = title_inputs.files_config
    log = Path(files[TITLE_LOG_KEY]["path"])
    with duckdb.connect(config=RESOURCE_POOR_DUCKDB_CONFIG) as conn:
        _select_ids(conn, ["A1", "A2"])
        conn.execute(f"""
            CREATE TABLE {PARQUET_AUTHOR_PAPERS_TABLE} AS SELECT * FROM (VALUES
            ('A1', 'A1', 'W1'), ('A1', 'A1', 'W2'), ('A2', 'A2', 'W3')
            ) t(name_key, authorid, paperid);
            CREATE TABLE {PARQUET_ALL_HITS_TABLE} AS SELECT 'W1' AS paperid, 1 AS hit_1pct;
            CREATE TABLE papers AS SELECT paperid AS "{SSNP_PAPERID_COL}",
                '2020-01-01' AS "{SSNP_DATE_COL}" FROM {PARQUET_AUTHOR_PAPERS_TABLE}
        """)
        for table in ("first_lookup", "repeat_lookup"):
            _work_titles(conn, title_inputs, table, "papers", print)
            assert conn.execute(f"SELECT * FROM {table} ORDER BY paperid").fetchall() == [
                ("W1", "Cached"), ("W2", None), ("W3", "Fetched"),
            ]
            files[TITLE_LOG_KEY]["sha256"] = file_sha256(log)
            monkeypatch.delenv("OPENALEX_API_KEY", raising=False)
    assert len(log.read_text().splitlines()) == 1
    assert "test-secret" not in log.read_text()
    assert openalex_work_title_rows_from_log(log)[0][:2] == ("W3", "Fetched")
    for key in (OPENALEX_PAPER_TITLE_LOG_KEY, OPENALEX_PAPER_TITLE_PARQUET_KEY):
        assert file_sha256(Path(files[key]["path"])) == files[key]["sha256"]


@pytest.fixture
def ssn_parquets(title_inputs: PipelineConfig) -> list[str]:
    inputs: dict[str, tuple[str, list[tuple[Any, ...]]]] = {
        "author_details": ("authorid VARCHAR, works_count BIGINT", [("A1", 1), ("A2", 1)]),
        "authors": ("authorid VARCHAR", [("A1",), ("A2",)]),
        "authors_paper": ("authorid VARCHAR, paperid VARCHAR", [("A1", "W1"), ("A2", "W3")]),
        "paper_author_affiliation": (
            "authorid VARCHAR, paperid VARCHAR, institutionid VARCHAR", [],
        ),
        "affiliations": ("institution_id VARCHAR, display_name VARCHAR", []),
        "hit_papers_0": ("paperid VARCHAR, fieldid VARCHAR, Hit_1pct INTEGER", [("W1", "F1", 1)]),
        "hit_papers_1": ("paperid VARCHAR, fieldid VARCHAR, Hit_1pct INTEGER", []),
        "fields": ("fieldid VARCHAR, display_name VARCHAR", [("F1", "Field")]),
        "papers": ("paperid VARCHAR, date VARCHAR", [("W1", "2000-01-01"), ("W3", "2010-01-01")]),
    }
    with duckdb.connect(config=RESOURCE_POOR_DUCKDB_CONFIG) as conn:
        for key, (columns, rows) in inputs.items():
            path = Path(f"{key}.parquet")
            _write_step_09_fixture_parquet(conn, path, columns, rows)
            path.chmod(0o400)
            title_inputs.files_config[key] = {
                "path": str(path), "desc": key, "sha256": file_sha256(path),
            }
    return [f"{key}.parquet" for key in inputs]


def test_direct_id_batch_keeps_zero_hits(
    ssn_parquets: list[str], title_inputs: PipelineConfig,
) -> None:
    retrieved = _ssn_innerdicts_by_author_id(["A1", "A2"], config=title_inputs)
    for row in retrieved.values():
        assert row.data[KTP_SSNAD_MATCH_COL] is None
        assert row.data[KTP_SSN_HIT_RULE_KEY] is None
        assert row.data[KTP_OPENALEX_MATCH_COL] is None
        assert row.data[KTP_SSN_HIT_WORKS_COUNT_RAW_COL] == 1
    assert retrieved["A1"].data[KTP_SSN_SUM_HIT_1PCT_COL] == 1
    zero = retrieved["A2"].data
    assert zero[KTP_SSN_SUM_HIT_1PCT_COL] == 0
    assert json.loads(zero[KTP_FILENAME_COL]) == ssn_parquets
    assert json.loads(zero[KTP_SSN_TOP_OLDEST_PAPERS_COL])[0][OPENALEX_TITLE_COL] == "Fetched"


def _entry(path: Path) -> dict[str, str]:
    return {"path": str(path), "sha256": file_sha256(path), "desc": path.name}


def _context(path: Path) -> AiAugmentBackendContext:
    return AiAugmentBackendContext(
        pipeline_config=AiAugmentDetourConfig.from_json(path, verify_hash_on_init=False)
    )


@pytest.mark.parametrize("context_type", [RegressionContext, ReproducibleContext])
def test_sample_to_frozen_backend(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pytestconfig: pytest.Config,
    context_type: type[MatchIneligibleContext],
) -> None:
    monkeypatch.chdir(tmp_path)
    source, batches = tmp_path / "source.duckdb", tmp_path / "map.csv"
    source_population(source, batches)
    ssn_file = '["one.parquet", "two.parquet"]'
    with duckdb.connect(source, config=RESOURCE_POOR_DUCKDB_CONFIG) as conn:
        # The startup fixture only needs partition flags; Dashboard Query also
        # requires a complete DOCX row for each ground-truth researcher.
        complete = json.dumps(dict.fromkeys(DOCX_COLUMNS, "NR"))
        conn.executemany(f"INSERT INTO {DOCX_INNERDICT_TABLE} VALUES (?, ?)", [
            (NameKey(first_name=f"Case {index:03}", last_name="Startup").to_json_key(), complete)
            for index in range(207)
        ])
        for index in range(278, 307):
            key = NameKey(first_name=f"Case {index:03}", last_name="Startup").to_json_key()
            conn.execute(f"INSERT INTO {DOCX_INNERDICT_TABLE} VALUES (?, ?)", [
                key, dumps_jsonlines([
                    {KTP_FILENAME_COL: "a.docx", KTP_FRAGMENT_TYPE_COL: FragmentType.DOCX_ROW.value,
                     KTP_FRAGMENT_COL: number} for number in (4, 2)
                ]),
            ])
            if index >= 281:
                conn.execute(f"INSERT INTO {PARQUET_INNERDICT_TABLE} VALUES (?, ?)", [
                    key, dumps_jsonlines([
                        {KTP_FILENAME_COL: ssn_file,
                         KTP_FRAGMENT_TYPE_COL: FragmentType.AUTHOR_ID.value,
                         KTP_FRAGMENT_COL: f"A{index}{number}"}
                        for number in range(1 if index < 287 else 2)
                    ]),
                ])
    source.chmod(0o400)
    if context_type is RegressionContext:
        monkeypatch.setattr("src.detours.detour_match_ineligible_29.helpers.context.HOST", tmp_path)
        monkeypatch.setattr("src.detours.detour_match_ineligible_29.helpers.context.SOURCE",
                            file_sha256(source))
    replay = tmp_path / "replay.jsonl"
    replay.touch()
    config = read_json(pytestconfig.rootpath / BASE)
    config["db_file"] = source.name
    files = config["files_config"]
    files[MAP_SUBSET_0_TO_BATCH_KEY] = _entry(batches)
    files[REPLAY_LOG_KEY] = _entry(replay)
    BASE.write_text(json.dumps(config))
    before = _context(BASE).ai_augment_singular_outerdict_blueprints
    mode = "--regression" if context_type is RegressionContext else "--reproducible"
    flags = ["--config", str(BASE), mode, "--new"]
    prompts: list[str] = []

    def stop(prompt: str) -> str:
        prompts.append(prompt)
        return ""

    monkeypatch.setattr("builtins.input", stop)
    _run_operations(_parse_args(flags), context_type(config=AiAugmentDetourConfig.from_json(BASE)))
    assert prompts == ["Continue to next operation? [y/N]\n> "]
    assert not FROZEN.exists()
    mask = read_json(BLUEPRINT)
    assert len(mask) == 29
    for entry in mask.values():
        assert [mask_key(row)[2] for row in entry[1:3]] == [4, 2]
        entry[1:3] = entry[2:3]  # the finalized mask, not the sample, decides DOCX membership
        entry[2:] = reversed(entry[2:])
    manual = tmp_path / _MASK_FILENAME
    manual.write_text(serialize_outerdict_mask(mask))
    files[MASK_KEY] = _entry(manual)
    BASE.write_text(json.dumps(config))
    args = _parse_args([Operation.FREEZE.value, *flags, "--yes", "--non-interactive"])
    context = context_type(config=AiAugmentDetourConfig.from_json(BASE), auto_confirm=args.yes)
    _run_operations(args, context)
    assert len(prompts) == 1
    files[RESOLVED_29_KEY] = _entry(FROZEN)
    BASE.write_text(json.dumps(config))
    after = _context(BASE)
    cards = after.ai_augment_singular_outerdict_blueprints
    assert Counter(c.ai_augment_cohort for c in cards) == {
        AiAugmentCohort.INELIGIBLE: 4, AiAugmentCohort.GROUND_TRUTH: 207,
        AiAugmentCohort.NO_GROUND_TRUTH: 96,
    }
    monkeypatch.setattr(app.storage, "_general", {})
    dashboard = controller(seed=False)
    set_researchers(dashboard, cards)
    client = _BackendDatabaseClient(
        socket_path=tmp_path / "unused", pipeline_config=after.pipeline_config,
    )
    for a, b in zip(before, cards, strict=True):
        if a.ai_augment_ineligibility_category not in STAGING_29:
            assert a.serialize() == b.serialize()
            continue
        assert after.blueprint_for_namekey(a.namekey) == b
        asyncio.run(dashboard.queue(namekey=b.namekey))
        assert b.draw_numbers == a.draw_numbers and b.ai_augment_rnd == a.ai_augment_rnd
        assert [mask_row(source_key(row)) for row in card_rows(b)] == mask[b.namekey.to_json_key()]
        sections = client.card(b).split("\n#### ")[1:]
        assert len(sections) == len(card_rows(b))
        for section, row in zip(sections, card_rows(b), strict=True):
            assert source_key(row)[0] in section.splitlines()[0]
        pull = [json.loads(line) for line in configured_pull_lines(b)]
        assert pull[:-1] == [r.data for r in (*b.xlsx_innerdicts, *b.ssn_innerdicts)]
    frozen = FROZEN.read_text()
    records = loads_jsonlines(frozen)
    records[0]["xlsx_innerdicts"][0][DRAW_LABEL] = "different"
    FROZEN.write_text(dumps_jsonlines(records))
    with pytest.raises(ValueError, match="Invalid"):
        apply_resolved_29(before, _entry(FROZEN))
    records = loads_jsonlines(frozen)
    FROZEN.write_text(dumps_jsonlines(records[:-1]))
    with pytest.raises(ValueError):
        _context(BASE)  # hash verification even when disabled for the managed launch
    with pytest.raises(ValueError, match="Missing"):
        apply_resolved_29(before, _entry(FROZEN))
    excluded = next(c for c in cards if c.ai_augment_cohort is AiAugmentCohort.INELIGIBLE)
    records[0]["namekey"] = excluded.serialize()["namekey"]
    FROZEN.write_text(dumps_jsonlines(records))
    with pytest.raises(ValueError, match="Invalid"):
        apply_resolved_29(before, _entry(FROZEN))


def test_freeze_verifies_mask_before_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ai_config: AiAugmentDetourConfig,
) -> None:
    monkeypatch.chdir(tmp_path)
    path = tmp_path / _MASK_FILENAME
    path.write_text("{}")
    ai_config.files_config[MASK_KEY] = _entry(path)
    context = RegressionContext(config=ai_config)
    path.write_text("changed")
    with pytest.raises(ValueError, match=MASK_KEY):
        freeze(context)
    path.write_text("{}")
    monkeypatch.setattr("builtins.input", lambda _: "")
    with pytest.raises(SystemExit, match="Cancelled"):
        freeze(context)
    assert not FROZEN.exists()


@pytest.fixture
def award_source(tmp_path: Path) -> Path:
    path = tmp_path / "sample.duckdb"
    with duckdb.connect(path, config=RESOURCE_POOR_DUCKDB_CONFIG) as conn:
        conn.execute(f"""
            CREATE TABLE {POPULATION_TABLE} AS SELECT * FROM (VALUES
                (1, 'a.xlsx', 2, 'first'), (2, 'b.xlsx', 3, 'second'),
                (3, 'a.xlsx', 3, 'decoy'), (4, 'b.xlsx', 2, 'decoy'),
                (5, 'a.xlsx', 4, 'duplicate'), (6, 'a.xlsx', 4, 'duplicate'),
                (7, 'other.xlsx', 2, 'unregistered')
            ) p("{KTP_POPULATION_INDEX_COL}", "{KTP_HCR_FILENAME_COL}",
                "{KTP_HCR_ROW_NUMBER_COL}", "{HCR_CATEGORY_COL}");
            CREATE TABLE {POPULATION_NAMES_TABLE} AS
                SELECT "{KTP_POPULATION_INDEX_COL}", 'Rasmus' AS "{KTP_FIRST_NAME_COL}",
                       'Nielsen' AS "{KTP_LAST_NAME_COL}" FROM {POPULATION_TABLE};
            CREATE TABLE {POPULATION_ECON_TABLE} AS
                SELECT "{KTP_POPULATION_INDEX_COL}", '[]' AS "{KTP_ECONOMIES_COL}",
                       NULL AS "{KTP_ECONOMIES_INCOME_GROUP_COL}",
                       NULL AS "{KTP_ECONOMY_MATCH_COL}",
                       'Berkeley' AS "{KTP_HCR_PRIMARY_AFFILIATIONS_COL}",
                       '' AS "{KTP_HCR_SECONDARY_AFFILIATIONS_COL}",
                       5 AS "{KTP_PRIORITY_COL}", 'test' AS "{KTP_PRIORITY_GROUP_COL}"
                FROM {POPULATION_TABLE};
            CREATE TABLE {REGISTERED_RESOURCES_TABLE} AS
                SELECT unnest(['a.xlsx', 'b.xlsx']) AS resource_name,
                       '{FragmentType.EXCEL_ROW.value}' AS fragment_type
        """)
    path.chmod(0o400)
    return path


def test_mixed_retrieval_preserves_award_names_and_mask_order(
    award_source: Path, ssn_parquets: list[str], monkeypatch: pytest.MonkeyPatch,
    title_inputs: AiAugmentDetourConfig,
) -> None:
    name = NameKey(first_name="Rasmus", last_name="Nielsenlo")
    k = name.to_json_key()
    kind = FragmentType.EXCEL_ROW.value
    ssn_file = json.dumps(ssn_parquets)
    sampled = InnerDict.from_mapping({
        KTP_FILENAME_COL: "drawn.xlsx", KTP_FRAGMENT_TYPE_COL: kind,
        KTP_FRAGMENT_COL: 10, DRAW_LABEL: "175", HCR_CATEGORY_COL: "drawn",
    }, XlsxMatchProcedure())
    card = AiAugmentSingularOuterDict(
        namekey=name, ai_augment_cohort=AiAugmentCohort.NO_GROUND_TRUTH, ai_augment_rnd=1,
        xlsx_innerdicts=(sampled,), docx_innerdicts=(),
        ssn_innerdicts=(InnerDict.from_mapping({
            KTP_FILENAME_COL: ssn_file, KTP_FRAGMENT_TYPE_COL: FragmentType.AUTHOR_ID.value,
            KTP_FRAGMENT_COL: "A1",
        }, ParquetMatchProcedure()),),
    )
    keys: list[SourceKeyMask] = [
        source_key(sampled), ("b.xlsx", kind, 3), ("a.xlsx", kind, 2),
        (ssn_file, FragmentType.AUTHOR_ID.value, "A2"),
    ]
    prompts: list[str] = []

    def confirm(prompt: str) -> str:
        prompts.append(prompt)
        return "y"

    monkeypatch.setattr("builtins.input", confirm)
    before = file_sha256(award_source)
    context = ReproducibleContext(config=title_inputs)
    with source_db(award_source) as conn:
        (result,) = _resolve({k: card}, {k: keys}, award_source, conn, context=context)
        with pytest.raises(ValueError, match="Draw mismatch.*175"):
            _resolve({k: result}, {k: keys[1:3]}, award_source, conn, context=context)
    assert len(prompts) == 1 and "population" in prompts[0] and "Parquets" in prompts[0]
    assert file_sha256(award_source) == before
    assert [source_key(row) for row in card_rows(result)] == keys
    assert result.draw_numbers == ("175",)
    assert result.xlsx_innerdicts[0] == sampled
    assert [r.data[HCR_CATEGORY_COL] for r in result.xlsx_innerdicts] == [
        "drawn", "second", "first",
    ]
    for row in result.xlsx_innerdicts[1:]:
        assert row.data[KTP_LAST_NAME_COL] == "Nielsen"
        assert row.data[KTP_HCR_PRIMARY_AFFILIATIONS_COL] == "Berkeley"
        assert row.data[DRAW_LABEL] is None and row.data[KTP_XLSX_MATCH_COL] is None
    assert result.ssn_innerdicts[0].data[KTP_LAST_NAME_COL] == "Nielsenlo"


def test_missing_pairs_stay_under_exact_name_and_prompt_once(
    monkeypatch: pytest.MonkeyPatch, award_source: Path, capsys: pytest.CaptureFixture[str],
    ai_config: AiAugmentDetourConfig,
) -> None:
    def card(first: str, draw: str, author: str) -> AiAugmentSingularOuterDict:
        return AiAugmentSingularOuterDict(
            namekey=NameKey(first_name=first, last_name="White"),
            ai_augment_cohort=AiAugmentCohort.NO_GROUND_TRUTH, ai_augment_rnd=1,
            xlsx_innerdicts=(InnerDict.from_mapping({
                KTP_FILENAME_COL: "award", KTP_FRAGMENT_TYPE_COL: FragmentType.EXCEL_ROW.value,
                KTP_FRAGMENT_COL: int(draw), DRAW_LABEL: draw,
            }, XlsxMatchProcedure()),),
            docx_innerdicts=(),
            ssn_innerdicts=(InnerDict.from_mapping({
                KTP_FILENAME_COL: "ssn", KTP_FRAGMENT_TYPE_COL: FragmentType.AUTHOR_ID.value,
                KTP_FRAGMENT_COL: author,
            }, ParquetMatchProcedure()),),
        )

    a, b = card("Simon", "1", "A1"), card("Simon ", "2", "A2")
    one, two = a.namekey.to_json_key(), b.namekey.to_json_key()
    targets = {one: a, two: b}
    keys = {
        one: [source_key(a.xlsx_innerdicts[0]), source_key(b.ssn_innerdicts[0])],
        two: [source_key(b.xlsx_innerdicts[0]), source_key(a.ssn_innerdicts[0])],
    }
    context = ReproducibleContext(config=ai_config)
    with source_db(award_source) as conn:
        monkeypatch.setattr("builtins.input", lambda _: "n")
        with pytest.raises(SystemExit, match="Cancelled"):
            _resolve(targets, keys, award_source, conn, context=context)
        printed = capsys.readouterr().out
        assert all(item in printed for item in (str(award_source), one, two, "A1", "A2"))
        with pytest.raises(ValueError, match="Ambiguous"):
            _resolve({one: a.model_copy(update={"xlsx_innerdicts": a.xlsx_innerdicts * 2}), two: b},
                     keys, award_source, conn, context=context)
        wrong_ssn = ("wrong", FragmentType.AUTHOR_ID.value, "A1")
        with pytest.raises(ValueError, match="Only SSN"):
            _resolve(targets, keys | {one: [wrong_ssn]}, award_source, conn, context=context)
        with pytest.raises(ValueError, match="Only XLSX"):
            _resolve(targets, keys | {one: [("x", FragmentType.DOCX_ROW.value, 1)]},
                     award_source, conn, context=context)
        monkeypatch.setattr("builtins.input", lambda _: "y")
        kind = FragmentType.EXCEL_ROW.value
        for missing in (keys[two][0], ("a.xlsx", kind, 4), ("other.xlsx", kind, 2)):
            with pytest.raises(ValueError, match="Missing or ambiguous XLSX"):
                _resolve(targets, keys | {one: [missing]}, award_source, conn, context=context)
