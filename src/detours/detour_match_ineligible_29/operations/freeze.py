from collections import Counter
from collections.abc import Callable, Mapping
from pathlib import Path

import duckdb

from src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.ai_augment_registered_resource import (  # noqa: E501
    RESOURCE_DESCRIPTION_KEY,
    RESOURCE_PATH_KEY,
    RESOURCE_SHA256_KEY,
    AiAugmentRegisteredResource,
)
from src.detours.detour_ai_augment.protected.src.backend.helpers.vars import AiAugmentCohort
from src.detours.detour_ai_augment.src.backend.helpers.data_models.ai_augment_context import (
    _draw_sort_key,
)
from src.detours.detour_ai_augment.src.backend.helpers.data_models.ai_augment_singular_outer_dict import (  # noqa: E501
    AiAugmentSingularOuterDict,
)
from src.helpers.config import PipelineConfig
from src.helpers.data_models.outerdict import InnerDict, OuterDict
from src.helpers.data_models.sourcekey import FragmentType, ResourceGroup
from src.helpers.duckdb_utils import append_innerdicts_from_jsonlines_table, duckdb_string_literal
from src.helpers.files import file_sha256
from src.helpers.jsonlines import dumps_jsonlines
from src.helpers.openalex import openalex_work_title_rows_from_log
from src.helpers.procedures import DocxMatchProcedure, ParquetMatchProcedure, XlsxMatchProcedure
from src.helpers.resources import register_resource, register_ssn_parquets
from src.helpers.schema import (
    PARQUET_AUTHOR_MATCH_HIT_SELECTED_VIEW,
    PARQUET_AUTHOR_MATCH_TABLE,
    PARQUET_INNERDICT_TABLE,
)
from src.helpers.vars import (
    DRAW_LABEL,
    KTP_FIRST_NAME_COL,
    KTP_FRAGMENT_COL,
    KTP_HCR_FILENAME_COL,
    KTP_HCR_ROW_NUMBER_COL,
    KTP_LAST_NAME_COL,
    OPENALEX_PAPER_TITLE_LOG_KEY,
    OPENALEX_PAPER_TITLE_PARQUET_KEY,
    OPENALEX_TITLE_COL,
    SSNAD_AUTHORID_COL,
    SSNP_PAPERID_COL,
)
from src.steps.step_07_match_xlsx import (
    xlsx_hcr_suffixes_sql,
    xlsx_innerdict_fields_sql,
    xlsx_population_sql,
)
from src.steps.step_09_match_parquet import (
    materialize_openalex_work_titles,
    materialize_selected_ssn,
    materialize_ssn_papers,
)

from ..helpers import (
    MaskSourceKey,
    card_rows,
    mask_key,
    read_json,
    require,
    sample_path,
    sample_targets,
    source_db,
    source_key,
    ssn_filename,
    write,
)
from ..helpers.vars import AUTHOR_ID_PATTERN, BASE, FROZEN, MASK_KEY, REPL, TITLE_LOG_KEY


def _work_titles(
    conn: duckdb.DuckDBPyConnection, config: PipelineConfig, title_table: str, papers_table: str,
    log_tag: Callable[[str, str], None],
) -> None:
    files = config.files_config
    meta = files[TITLE_LOG_KEY]
    path = Path(meta[RESOURCE_PATH_KEY])
    main_log = Path(files[OPENALEX_PAPER_TITLE_LOG_KEY][RESOURCE_PATH_KEY])
    require(path.resolve() != main_log.resolve(), "The 29 must use a separate work-title log")
    if not path.exists():
        path.touch(exist_ok=False)
    log = register_resource(
        path, group=ResourceGroup.KTP_PIPELINE_ARTIFACT, fragment_type=FragmentType.CSV_ROW,
        description=meta[RESOURCE_DESCRIPTION_KEY], expected_hash=meta[RESOURCE_SHA256_KEY],
    )
    print(f"Registered {path}: {log.hash}")
    meta = files[OPENALEX_PAPER_TITLE_PARQUET_KEY]
    parquet = register_resource(
        Path(meta[RESOURCE_PATH_KEY]), group=ResourceGroup.KTP_PIPELINE_ARTIFACT,
        fragment_type=FragmentType.PAPER_ID, description=meta[RESOURCE_DESCRIPTION_KEY],
        expected_hash=meta[RESOURCE_SHA256_KEY],
    )
    print(f"Registered {Path(parquet)}: {parquet.hash}")

    supplement = f"{title_table}_supplement"

    def load_supplement() -> None:
        rows = openalex_work_title_rows_from_log(path)
        conn.execute(f"""
            CREATE OR REPLACE TEMP TABLE {supplement} (
                "{SSNP_PAPERID_COL}" VARCHAR, "{OPENALEX_TITLE_COL}" VARCHAR
            )
        """)
        if rows:
            conn.executemany(f"INSERT INTO {supplement} VALUES (?, ?)",
                             [(paper, title) for paper, title, _ in rows])

    def refresh_after_append() -> None:
        print(f"{TITLE_LOG_KEY} SHA-256 for {REPL}: {file_sha256(path)}")
        load_supplement()

    load_supplement()
    # Presence, not a non-null title, means OpenAlex has already answered.
    title_source_sql = f"""(
        WITH baseline AS (
            SELECT "{SSNP_PAPERID_COL}", "{OPENALEX_TITLE_COL}"
            FROM read_parquet({duckdb_string_literal(str(Path(parquet)))})
        )
        SELECT "{SSNP_PAPERID_COL}", "{OPENALEX_TITLE_COL}" FROM baseline
        UNION ALL
        SELECT "{SSNP_PAPERID_COL}", "{OPENALEX_TITLE_COL}" FROM {supplement}
        ANTI JOIN baseline USING ("{SSNP_PAPERID_COL}")
    )"""
    materialize_openalex_work_titles(
        conn, title_table, papers_table,
        title_source_sql=title_source_sql,
        title_source_label=f"parquet ({parquet.name}) supplemented by JSONL ({log.name})",
        log_path=path,
        after_append=refresh_after_append,
        log_tag=log_tag,
    )


def _select_ids(conn: duckdb.DuckDBPyConnection, author_ids: list[str]) -> None:
    # Step 9 groups its working tables by name_key. Use the ID itself: materialization
    # drops this working column, and freeze supplies the real target names and draw.
    conn.execute(f"""
        CREATE TEMP TABLE {PARQUET_AUTHOR_MATCH_TABLE} AS
        SELECT id AS name_key, id AS "{SSNAD_AUTHORID_COL}"
        FROM unnest(?) AS ids(id)
    """, [author_ids])
    # Explicit selection supplies no name match, outlier decision or author search.
    conn.execute(f"""
        CREATE TEMP VIEW {PARQUET_AUTHOR_MATCH_HIT_SELECTED_VIEW} AS
        SELECT * FROM {PARQUET_AUTHOR_MATCH_TABLE}
    """)


def _ssn_innerdicts_by_author_id(author_ids: list[str]) -> dict[str, InnerDict]:
    config = PipelineConfig.from_json(REPL)
    for resource in register_ssn_parquets(config).values():
        print(f"Registered {Path(resource)}: {resource.hash}")

    def log_tag(tag: str, message: str) -> None:
        print(f"[{tag}] {message}")

    outer = OuterDict()
    with duckdb.connect() as conn:
        def materialize_titles(title_table: str, papers_table: str) -> None:
            _work_titles(conn, config, title_table, papers_table, log_tag)

        _select_ids(conn, author_ids)
        materialize_ssn_papers(conn, config, log_tag)
        materialize_selected_ssn(
            conn, config, print, log_tag, materialize_titles, direct_ids=True,
        )
        append_innerdicts_from_jsonlines_table(
            conn, table_name=PARQUET_INNERDICT_TABLE, outer_dict=outer,
            procedure=ParquetMatchProcedure(),
        )
    rows = [row for group in outer.values() for row in group]
    require(Counter(row.data[KTP_FRAGMENT_COL] for row in rows) == Counter(author_ids),
            f"Missing or ambiguous author records: {author_ids}")
    return {row.data[KTP_FRAGMENT_COL]: row for row in rows}


def _xlsx_innerdicts_by_source_key(
    conn: duckdb.DuckDBPyConnection, keys: list[MaskSourceKey], columns: list[str],
) -> dict[MaskSourceKey, InnerDict]:
    hcr_payload_suffix, hcr_projection_suffix = xlsx_hcr_suffixes_sql(columns)
    population_sql = xlsx_population_sql(hcr_payload_suffix, pop_names_fields="")
    fields_sql = xlsx_innerdict_fields_sql(
        hcr_projection_suffix, draw_sql="NULL::VARCHAR", match_payload_sql="NULL::JSON",
    )
    # Side-by-side unnest preserves each workbook/row pair.
    cursor = conn.execute(f"""
        SELECT {fields_sql}
        FROM ({population_sql}) p
        JOIN (SELECT unnest(?) AS workbook, unnest(?) AS excel_row) wanted
          ON p."{KTP_HCR_FILENAME_COL}" = wanted.workbook
         AND p."{KTP_HCR_ROW_NUMBER_COL}" = wanted.excel_row
        WHERE p.resource_fragment_type = ?
    """, [
        [file for file, _, _ in keys],
        [row for _, _, row in keys],
        FragmentType.EXCEL_ROW.value,
    ])
    names = [column[0] for column in cursor.description]
    rows = [
        InnerDict.from_mapping(dict(zip(names, row, strict=True)), XlsxMatchProcedure())
        for row in cursor.fetchall()
    ]
    require(Counter(map(source_key, rows)) == Counter(keys),
            f"Missing or ambiguous XLSX records: {keys}")
    return {source_key(row): row for row in rows}


def _sample_rows(
    card: AiAugmentSingularOuterDict, keys: list[MaskSourceKey],
) -> dict[MaskSourceKey, InnerDict]:
    wanted = set(keys)
    found = {}
    for row in card_rows(card):
        key = source_key(row)
        if key in wanted:
            require(key not in found, f"Ambiguous source: {card.namekey.to_json_key()} {key}")
            found[key] = row
    return found


def _resolve(
    targets: Mapping[str, AiAugmentSingularOuterDict],
    keys: Mapping[str, list[MaskSourceKey]],
    db_path: Path,
    conn: duckdb.DuckDBPyConnection,
) -> list[AiAugmentSingularOuterDict]:
    require(keys.keys() == targets.keys(), "Mask must contain exactly the 29 original NameKeys")
    found = {k: _sample_rows(targets[k], rows) for k, rows in keys.items()}
    missing = [(k, key) for k, rows in keys.items() for key in rows if key not in found[k]]
    if missing:
        print("NameKey–SourceKey pairs not resolved against sampled cards in", db_path)
        xlsx_pairs = []
        ssn_pairs = []
        for k, key in missing:
            print(k, key)
            _, kind, value = key
            if kind == FragmentType.EXCEL_ROW.value and isinstance(value, int):
                xlsx_pairs.append((k, key))
            elif kind == FragmentType.AUTHOR_ID.value:
                ssn_pairs.append((k, key))
        require(len(xlsx_pairs) + len(ssn_pairs) == len(missing),
                "Only XLSX excel_row and SSN author_id SourceKeys can be retrieved")
        sources = []
        if xlsx_pairs:
            sources.append("the sample database population using _xlsx_innerdicts_by_source_key()")
        if ssn_pairs:
            filename = ssn_filename(targets.values())
            author_ids = [
                author for _, (file, _, author) in ssn_pairs
                if file == filename and isinstance(author, str)
                and AUTHOR_ID_PATTERN.fullmatch(author)
            ]
            require(len(author_ids) == len(ssn_pairs),
                    "Only SSN author_id SourceKeys from the sampled Parquets can be retrieved")
            sources.append("the original SSN v2 Parquets using _ssn_innerdicts_by_author_id()")
        answer = input(f"Attempt resolution against {' and '.join(sources)}? [y/N] ")
        if answer.strip().lower() != "y":
            raise SystemExit("Cancelled before retrieval")

        if xlsx_pairs:
            first_namekey, _ = xlsx_pairs[0]
            sample = targets[first_namekey].xlsx_innerdicts[0]
            columns = [col for col in sample.data if col.startswith("hcr.")]
            xlsx_keys = list(dict.fromkeys(key for _, key in xlsx_pairs))
            awards = _xlsx_innerdicts_by_source_key(conn, xlsx_keys, columns)
            for k, key in xlsx_pairs:
                found[k][key] = awards[key]
            print(f"Retrieved {len(awards)} XLSX InnerDicts for {len(xlsx_pairs)} missing pairs")
        if ssn_pairs:
            retrieved = _ssn_innerdicts_by_author_id(list(dict.fromkeys(author_ids)))
            for (k, key), author in zip(ssn_pairs, author_ids, strict=True):
                card = targets[k]
                row = retrieved[author]
                found[k][key] = row.model_copy(update={"data": row.data | {
                    KTP_FIRST_NAME_COL: card.namekey.first_name,
                    KTP_LAST_NAME_COL: card.namekey.last_name,
                    DRAW_LABEL: card.draw_number,
                }})
            print(f"Retrieved {len(retrieved)} SSN InnerDicts for {len(ssn_pairs)} missing pairs")

    resolved = []
    for k, requested in keys.items():
        card = targets[k]
        rows = [found[k][key] for key in requested]
        replacement = AiAugmentSingularOuterDict(
            namekey=card.namekey, ai_augment_rnd=card.ai_augment_rnd,
            ai_augment_cohort=AiAugmentCohort.NO_GROUND_TRUTH,
            xlsx_innerdicts=tuple(r for r in rows if isinstance(r.procedure, XlsxMatchProcedure)),
            docx_innerdicts=tuple(r for r in rows if isinstance(r.procedure, DocxMatchProcedure)),
            ssn_innerdicts=tuple(r for r in rows if isinstance(r.procedure, ParquetMatchProcedure)),
        )
        # The card representation groups sections by source. Never silently reorder the mask.
        require(list(map(source_key, card_rows(replacement))) == requested,
                f"Cannot reproduce ordered SourceKeys: {k}")
        print(card.draw_number, k, card.ai_augment_ineligibility_category,
              f"resolved {len(rows)} SourceKeys")
        resolved.append(replacement)
    return resolved


def freeze() -> None:
    entry = read_json(REPL)["files_config"][MASK_KEY]
    mask = AiAugmentRegisteredResource.from_config_entry(
        entry, resource_key=MASK_KEY, fragment_type=FragmentType.LINE_NUMBER,
        verify_hash_on_init=True,
    )
    print(f"Registered {Path(mask)}: {mask.hash}")
    keys = {k: list(map(mask_key, rows)) for k, rows in read_json(Path(mask)).items()}
    print(f"{len(keys)} NameKeys; {sum(map(len, keys.values()))} SourceKeys")
    answer = input("Has the manual OuterDict mask been reviewed and finalized? [y/N] ")
    if answer.strip().lower() != "y":
        raise SystemExit("Cancelled before opening the sample database")

    config = read_json(BASE)
    path = sample_path(config)
    print("Verified sample database:", path)
    with source_db(path) as conn:
        targets = sample_targets(conn, config)
        resolved = _resolve(targets, keys, path, conn)
    write(FROZEN, dumps_jsonlines(card.serialize() for card in resolved) + "\n")
    print(f"Froze {len(resolved)} researchers in {FROZEN}; SHA-256: {file_sha256(FROZEN)}")
    queue = sorted((c.draw_number for c in resolved), key=_draw_sort_key)
    print("Release queue:", ", ".join(queue))
