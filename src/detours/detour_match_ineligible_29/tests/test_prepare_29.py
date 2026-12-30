"""Exercise the preparation detour in isolation; no paid requests or production data."""
from __future__ import annotations

import shlex
import tomllib
from collections import defaultdict
from collections.abc import Iterator
from http import HTTPStatus
from pathlib import Path
from typing import Any

import duckdb
import pytest
import requests

from src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.ai_augment_config import (  # noqa: E501
    AiAugmentDetourConfig,
)
from src.detours.detour_ai_augment.protected.src.backend.helpers.vars import (
    CONFIG_FILENAME,
    TEXT_ENCODING,
    AiAugmentCohort,
    AiAugmentIneligibilityCategory,
)
from src.detours.detour_ai_augment.src.backend.helpers.data_models.ai_augment_singular_outer_dict import (  # noqa: E501
    AiAugmentSingularOuterDict,
)
from src.detours.detour_match_ineligible_29.__main__ import _parse_args
from src.detours.detour_match_ineligible_29.helpers import mask_row
from src.detours.detour_match_ineligible_29.helpers.context import (
    RegressionContext,
    ReproducibleContext,
)
from src.detours.detour_match_ineligible_29.helpers.vars import (
    LOG,
    OUTERDICT_MASK_EXCLUDED_TABLE,
    RESOURCE_POOR_DUCKDB_CONFIG,
    Operation,
)
from src.detours.detour_match_ineligible_29.operations.collect import searches
from src.detours.detour_match_ineligible_29.operations.draft import mask_ids, proposed_mask
from src.detours.detour_match_ineligible_29.operations.report import (
    collate,
    donor_rows,
    load_rows,
)
from src.helpers.data_models.outerdict import InnerDict, NameKey
from src.helpers.data_models.sourcekey import FragmentType
from src.helpers.duckdb_utils import duckdb_quote_identifier as quote
from src.helpers.openalex import (
    openalex_author_search_log_path,
    openalex_paper_title_log_path,
)
from src.helpers.procedures import DocxMatchProcedure, ParquetMatchProcedure, XlsxMatchProcedure
from src.helpers.schema import (
    DOCX_INNERDICT_TABLE,
    INNERDICT_TABLE_SCHEMA,
    OUTERDICT_STUB_TABLE,
    PARQUET_INNERDICT_TABLE,
    PARQUET_LEGACY_ROWS_INNERDICT_TABLE,
    POPULATION_TABLE,
    REGISTERED_RESOURCES_TABLE,
    SAMPLES_WITH_NAMES_VIEW,
    XLSX_INNERDICT_TABLE,
)
from src.helpers.vars import (
    DRAW_LABEL,
    KTP_FILENAME_COL,
    KTP_FIRST_NAME_COL,
    KTP_FRAGMENT_COL,
    KTP_FRAGMENT_TYPE_COL,
    KTP_LAST_NAME_COL,
    KTP_NAMEKEY_COL,
    OPENALEX_PAPER_TITLE_PARQUET_FILENAME,
)


@pytest.fixture(autouse=True)
def isolated_checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)


def test_prepare_29_launcher(pytestconfig: pytest.Config) -> None:
    text = (pytestconfig.rootpath / "pyproject.toml").read_text(encoding=TEXT_ENCODING)
    feature = tomllib.loads(text)["tool"]["pixi"]["feature"]
    cmd = feature["detour-ai-augment"]["tasks"]["prepare-29"]["cmd"]
    assert shlex.split(cmd) == ["python", "-m", "src.detours.detour_match_ineligible_29"]


@pytest.mark.parametrize("operation", [None, *Operation])
def test_prepare_29_requires_config_and_exactly_one_mode(operation: Operation | None) -> None:
    selection = [operation.value] if operation else []
    start = [] if operation is Operation.REPORT else ["--new"]
    config = ["--config", "dated.json"]
    for mode in ("--regression", "--reproducible"):
        flags = [*selection, *start, mode, *config]
        donor = ["--donor-db", "rebuilt.duckdb"]
        if operation is Operation.REPORT and mode == "--reproducible":
            with pytest.raises(SystemExit):
                _parse_args(flags)
            flags.extend(donor)
        else:
            with pytest.raises(SystemExit):
                _parse_args([*flags, *donor])
        args = _parse_args(flags)
        assert args.operation is operation and args.config == Path(config[1])
        assert args.regression is (mode == "--regression")
        assert args.donor_db == (Path(donor[1]) if "--donor-db" in flags else None)
        with pytest.raises(SystemExit):
            _parse_args([f for f in flags if f != "--new"] if start else [*flags, "--new"])
        with pytest.raises(SystemExit):
            _parse_args([*flags, "--non-interactive"])
        assert _parse_args([*flags, "--yes", "--non-interactive"]).yes
    for invalid in (config, ["--regression"], ["--reproducible"],
                    [*config, "--regression", "--reproducible"]):
        with pytest.raises(SystemExit) as exc:
            _parse_args([*selection, *start, *invalid])
        assert exc.value.code == 2


@pytest.mark.parametrize("flag", ["--continue", "--resume"])
def test_no_resume(flag: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        _parse_args(["--config", "dated.json", "--reproducible", flag])
    assert exc.value.code == 2
    assert "separately" in capsys.readouterr().err


@pytest.mark.parametrize("operation", [None, *Operation])
def test_only_report_advertises_donor_db(
    operation: Operation | None, capsys: pytest.CaptureFixture[str],
) -> None:
    selection = [operation.value] if operation else []
    with pytest.raises(SystemExit) as exc:
        _parse_args([*selection, "--help"])
    assert exc.value.code == 0
    assert ("--donor-db" in capsys.readouterr().out) == (operation is Operation.REPORT)


def test_shared_options_on_either_side_of_operation() -> None:
    common = ["--config", "dated.json", "--reproducible", "--yes"]
    donor = ["--donor-db", "rebuilt.duckdb"]
    assert _parse_args([*common, Operation.REPORT, *donor]) == _parse_args(
        [Operation.REPORT, *common, *donor]
    )
    assert _parse_args([*common, Operation.FREEZE, "--new"]).yes
    with pytest.raises(SystemExit):
        _parse_args([*common, Operation.FREEZE, "--new", "--regression"])


def responses(monkeypatch: pytest.MonkeyPatch, replies: Iterator[tuple[int, str]]) -> None:
    def get(url: str, *, timeout: float) -> requests.Response:
        assert url.startswith("https://api.openalex.org/authors?search=")
        assert "api_key=secret" in url
        response = requests.Response()
        response.status_code, body = next(replies)
        response._content = body.encode(TEXT_ENCODING)
        return response

    monkeypatch.setenv("OPENALEX_API_KEY", "secret")
    monkeypatch.setattr(requests, "get", get)


def test_collection_preview_separates_join_and_trim_before_any_request(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    ai_config: AiAugmentDetourConfig,
) -> None:
    keys = [NameKey(first_name=f, last_name=last).to_json_key() for f, last in (
        ("Mary Ann", "Lee"), ("Mary", "Ann Lee"), (" Mary", "Ann Lee"),
        ("Mary ", "Ann Lee"),
    )]
    monkeypatch.setattr("builtins.input", lambda prompt: "")
    responses(monkeypatch, iter([]))
    with pytest.raises(SystemExit, match="Cancelled"):
        searches(keys, True, context=ReproducibleContext(config=ai_config))
    preview = capsys.readouterr().out
    assert "Exact NameKeys: 4" in preview
    assert "Distinct joined names: 3 (1 merged by joining)" in preview
    assert "after trimming outer whitespace: 2 (1 more merged)" in preview
    assert "Reusable in this population log: 0; new searches: 2" in preview
    assert not LOG.exists()


def test_collection_resumes_and_replays_without_credentials(
    monkeypatch: pytest.MonkeyPatch, ai_config: AiAugmentDetourConfig,
) -> None:
    context = ReproducibleContext(config=ai_config, auto_confirm=True)
    keys = [NameKey(first_name=f, last_name="White").to_json_key()
            for f in ("Simon ", "Simon", " Simon")]
    responses(monkeypatch, iter([
        (HTTPStatus.OK, '{"results":[{"id":"https://openalex.org/A123"}]}'),
        (HTTPStatus.TOO_MANY_REQUESTS, "{}"),
        (HTTPStatus.OK, '{"results":[]}'),
    ]))
    with pytest.raises(ValueError, match="429"):
        searches(keys, True, context=context)
    with pytest.raises(ValueError, match="incomplete"):
        searches(keys, False, context=context)
    expected = dict(zip(keys, ["A123", None, None], strict=True))
    assert searches(keys, True, context=context) == expected
    monkeypatch.delenv("OPENALEX_API_KEY")
    assert searches(keys, False, context=context) == expected
    log = LOG
    assert len(log.read_text().splitlines()) == 2
    assert "secret" not in log.read_text()
    log.write_text(log.read_text() * 2)
    with pytest.raises(ValueError, match="duplicate"):
        searches(keys, False, context=context)


@pytest.mark.parametrize("body", ["{}", "invalid", '{"results":[{}]}', '{"results":null}'])
def test_malformed_search_is_not_an_empty_result(
    monkeypatch: pytest.MonkeyPatch, body: str, ai_config: AiAugmentDetourConfig,
) -> None:
    monkeypatch.setattr("builtins.input", lambda prompt: "y")
    responses(monkeypatch, iter([(HTTPStatus.OK, body)]))
    with pytest.raises((ValueError, KeyError)):
        searches([NameKey(first_name="A", last_name="B").to_json_key()], True,
                 context=RegressionContext(config=ai_config))
    assert not LOG.exists()


def test_proposals_keep_six_vetted_ids_and_flag_disagreements() -> None:
    award = InnerDict.from_mapping({}, XlsxMatchProcedure())
    filename = '["details.parquet", "authors.parquet"]'
    ssn = InnerDict.from_mapping({
        KTP_FILENAME_COL: filename, KTP_FRAGMENT_TYPE_COL: FragmentType.AUTHOR_ID.value,
        KTP_FRAGMENT_COL: "A3",
    }, ParquetMatchProcedure())
    targets = {
        str(i): AiAugmentSingularOuterDict(
            namekey=NameKey(first_name=str(i), last_name="Test"), ai_augment_rnd=i + 1,
            ai_augment_cohort=AiAugmentCohort.INELIGIBLE,
            ai_augment_ineligibility_category=AiAugmentIneligibilityCategory.STAGING_PARTITION_2,
            xlsx_innerdicts=(award,), docx_innerdicts=(), ssn_innerdicts=() if i < 3 else (ssn,),
        )
        for i in range(29)
    }
    ids = {k: None if int(k) < 3 else "A" + k for k in targets}

    def author(value: str) -> dict[str, Any]:
        return mask_row((filename, FragmentType.AUTHOR_ID.value, value))

    xlsx = mask_row(("source.xlsx", FragmentType.EXCEL_ROW.value, 9))
    docx = mask_row(("source.docx", FragmentType.DOCX_ROW.value, 2))
    mask = {k: [xlsx, docx] + ([author("A" + k)] if int(k) < 6 else []) for k in targets}
    ids["3"] = "A999"
    mask["6"] += [author("A8"), author("A6")]
    mask["7"] += [author("A10"), author("A11")]
    mask["8"] += [author("A12"), author("A13")]
    ids["8"] = None
    original = proposed_mask(mask, targets, ids)
    assert sum(map(bool, original.values())) == 6
    for k in targets:
        expected = [author("A12"), author("A13")] if k == "8" else [author("A" + k)]
        assert mask[k] == [xlsx, docx, *expected]
    assert mask_ids(mask, targets, filename=filename)["8"] == ""
    mask["0"][-1][KTP_FILENAME_COL] = LOG.name
    with pytest.raises(ValueError, match="Invalid mask"):
        mask_ids(mask, targets, filename=filename)


def create_innerdict_table(
    conn: duckdb.DuckDBPyConnection, table: str, keys: list[str],
) -> None:
    columns = ", ".join(f"{quote(name)} {dtype}" for name, dtype in INNERDICT_TABLE_SCHEMA)
    conn.execute(f"CREATE TABLE {table} ({columns})")
    conn.executemany(f"INSERT INTO {table} VALUES (?, ?)", [(k, "{}") for k in keys])


@pytest.fixture
def ai_config(pytestconfig: pytest.Config) -> AiAugmentDetourConfig:
    return AiAugmentDetourConfig.from_json(
        pytestconfig.rootpath / CONFIG_FILENAME, verify_hash_on_init=False,
    )


def test_review_donor_uses_native_duckdb_limits_read_only(
    tmp_path: Path, ai_config: AiAugmentDetourConfig, monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "donor.duckdb"
    key = NameKey(first_name="A", last_name="One").to_json_key()
    with duckdb.connect(path, config=RESOURCE_POOR_DUCKDB_CONFIG) as conn:
        create_innerdict_table(conn, PARQUET_INNERDICT_TABLE, [key])

    settings = "SELECT current_setting('memory_limit'), current_setting('threads')"
    with duckdb.connect(path, read_only=True) as conn:
        defaults = conn.execute(settings).fetchone()
    context = ReproducibleContext(config=ai_config, donor_path=path)
    monkeypatch.setattr("builtins.input", lambda _: "y")
    with context.donor_db() as conn:
        assert conn.execute(settings).fetchone() == defaults
        assert conn.execute("SELECT current_setting('access_mode')").fetchone() == ("read_only",)
        assert key in load_rows(conn, PARQUET_INNERDICT_TABLE, ParquetMatchProcedure(), {key})


def test_load_rows_rejects_duplicate_in_place_of_missing_key() -> None:
    a = NameKey(first_name="A", last_name="One").to_json_key()
    b = NameKey(first_name="B", last_name="Two").to_json_key()
    with duckdb.connect(config=RESOURCE_POOR_DUCKDB_CONFIG) as conn:
        create_innerdict_table(conn, XLSX_INNERDICT_TABLE, [a, a])
        with pytest.raises(ValueError, match="Missing or duplicate"):
            load_rows(conn, XLSX_INNERDICT_TABLE, XlsxMatchProcedure(), {a, b})


def test_all_mode3_origin_and_donor_lookup(ai_config: AiAugmentDetourConfig) -> None:
    def key(first: str) -> str:
        return NameKey(first_name=first, last_name="Person").to_json_key()

    one, two, donor = key("One"), key("Two"), key("Other")
    resources = {
        openalex_author_search_log_path().name,
        openalex_paper_title_log_path().name,
        OPENALEX_PAPER_TITLE_PARQUET_FILENAME,
    }
    shared = {(str(i), "shared") for i in range(31)}
    sample = [("file", n, str(n), "One", "Person") for n in range(1, 301)]
    with duckdb.connect(config=RESOURCE_POOR_DUCKDB_CONFIG) as conn:
        for table, size in (
            (POPULATION_TABLE, 59665), (OUTERDICT_STUB_TABLE, 19786),
            (OUTERDICT_MASK_EXCLUDED_TABLE, 4060), (DOCX_INNERDICT_TABLE, 543),
        ):
            conn.execute(f"CREATE TABLE {table} AS SELECT * FROM range({size})")
        conn.execute(
            f"CREATE TABLE {REGISTERED_RESOURCES_TABLE} "
            "(resource_name VARCHAR, resource_hash VARCHAR)"
        )
        identical = shared | {(r, "full") for r in resources}
        conn.executemany(f"INSERT INTO {REGISTERED_RESOURCES_TABLE} VALUES (?, ?)",
                         sorted(identical))
        conn.execute(f"""
            CREATE TABLE {SAMPLES_WITH_NAMES_VIEW} AS
            SELECT 'file' AS {quote(KTP_FILENAME_COL)}, i AS {quote(KTP_FRAGMENT_COL)},
                i::VARCHAR AS {quote(DRAW_LABEL)},
                CASE WHEN i <= 300 THEN 'One' WHEN i=301 THEN 'Two' WHEN i=302 THEN 'Other'
                    ELSE NULL END AS {quote(KTP_FIRST_NAME_COL)},
                'Person' AS {quote(KTP_LAST_NAME_COL)}
            FROM range(1, 59666) t(i)
        """)
        conn.execute(f"""
            CREATE TABLE {PARQUET_LEGACY_ROWS_INNERDICT_TABLE} AS
            SELECT 'A1' AS {quote(KTP_FRAGMENT_COL)}, ? AS {quote(KTP_NAMEKEY_COL)}
        """, [donor])
        create_innerdict_table(conn, XLSX_INNERDICT_TABLE, [one, two])
        create_innerdict_table(conn, PARQUET_INNERDICT_TABLE, [donor])
        ids = {one: None, two: "A1", donor: None}
        approved = {one: "A1"}
        historical = shared | {(r, "sample") for r in resources}
        pinned = RegressionContext(config=ai_config)
        rebuilt = ReproducibleContext(config=ai_config)
        groups, rows, xlsx, ssn = donor_rows(
            conn, sample, historical, ids, approved, context=pinned,
        )
        assert donor_rows(conn, sample, identical, ids, approved, context=rebuilt)[0] == groups
        with pytest.raises(ValueError, match="Unexpected resource differences"):
            donor_rows(conn, sample, historical, ids, approved, context=rebuilt)
        with pytest.raises(ValueError, match="Unexpected resource differences"):
            donor_rows(conn, sample, identical, ids, approved, context=pinned)
        changed = (identical - {("0", "shared")}) | {("0", "different")}
        with pytest.raises(ValueError, match="Unexpected resource differences"):
            donor_rows(conn, sample, changed, ids, approved, context=rebuilt)
    assert groups == {"A1": [one, two]}
    assert len(rows[one]) == 300
    assert set(xlsx) == {one, two}
    assert ssn[one][0] == donor


def test_resolved_sources_preserve_draw_and_docx_and_drop_fuzzy_matches() -> None:
    def award(first: str, n: int) -> InnerDict:
        return InnerDict.from_mapping({
            KTP_FILENAME_COL: "file", KTP_FRAGMENT_COL: n,
            KTP_FRAGMENT_TYPE_COL: FragmentType.EXCEL_ROW.value,
            KTP_FIRST_NAME_COL: first, KTP_LAST_NAME_COL: "White", DRAW_LABEL: str(n),
        }, XlsxMatchProcedure())

    def author(value: str) -> InnerDict:
        return InnerDict.from_mapping({
            KTP_FILENAME_COL: "ssn", KTP_FRAGMENT_COL: value,
            KTP_FRAGMENT_TYPE_COL: FragmentType.AUTHOR_ID.value, DRAW_LABEL: "9999",
        }, ParquetMatchProcedure())

    key = NameKey(first_name="Simon ", last_name="White")
    k = key.to_json_key()
    alias = NameKey(first_name="S.", last_name="White").to_json_key()
    target = AiAugmentSingularOuterDict(
        namekey=key, ai_augment_rnd=9, xlsx_innerdicts=(award("Simon ", 168),),
        docx_innerdicts=tuple(InnerDict.from_mapping(
            {KTP_FILENAME_COL: "RI.docx", KTP_FRAGMENT_COL: n}, DocxMatchProcedure(),
        ) for n in (3, 1)),
        ssn_innerdicts=(), ai_augment_cohort=AiAugmentCohort.INELIGIBLE,
        ai_augment_ineligibility_category=AiAugmentIneligibilityCategory.STAGING_PARTITION_2,
    )
    origins = {
        k: [("file", FragmentType.EXCEL_ROW.value, 168)],
        alias: [("file", FragmentType.EXCEL_ROW.value, 701)],
    }
    rows = {k: (award("Simon", 2), award("Simon ", 168)), alias: (award("S.", 701),)}
    sources = ({"A1": [k, alias]}, origins, rows)
    inputs = ({k: target}, {k: None}, {k: "A1"}, {k: "A1"},
              [("file", 168, "168", "Simon ", "White")])
    assert collate(*inputs, (*sources, {}))[0] == []
    donors = {k: (alias, (author("A2"), author("A1")))}
    (result,), _ = collate(*inputs, (*sources, donors))
    assert result.draw_numbers == ("168",)
    assert result.docx_innerdicts == target.docx_innerdicts
    assert [r.data[KTP_FRAGMENT_COL] for r in result.xlsx_innerdicts] == [168, 701]
    assert result.ssn_innerdicts[0].data[KTP_FRAGMENT_COL] == "A1"
    assert donors[k][1][1].data[DRAW_LABEL] == "9999"
    with pytest.raises(ValueError, match="XLSX coverage"):
        collate(*inputs, (sources[0], defaultdict(list), rows, donors))
