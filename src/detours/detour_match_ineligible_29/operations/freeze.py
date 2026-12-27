from collections import Counter
from collections.abc import Mapping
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
from src.helpers.duckdb_utils import append_innerdicts_from_jsonlines_table
from src.helpers.files import file_sha256
from src.helpers.jsonlines import dumps_jsonlines
from src.helpers.openalex import (
    chunk_openalex_work_title_paperids,
    fetch_openalex_work_titles_batch,
    openalex_work_title_rows_from_log,
)
from src.helpers.procedures import DocxMatchProcedure, ParquetMatchProcedure, XlsxMatchProcedure
from src.helpers.resources import register_resource, register_ssn_parquets
from src.helpers.schema import (
    PARQUET_ALL_HITS_TABLE,
    PARQUET_AUTHOR_MATCH_HIT_SELECTED_VIEW,
    PARQUET_AUTHOR_MATCH_TABLE,
    PARQUET_AUTHOR_PAPERS_TABLE,
    PARQUET_INNERDICT_TABLE,
)
from src.helpers.vars import (
    DRAW_LABEL,
    KTP_FIRST_NAME_COL,
    KTP_FRAGMENT_COL,
    KTP_LAST_NAME_COL,
    KTP_OPENALEX_MATCH_COL,
    KTP_OPENALEX_RECEIVED_AT_UNIX_USEC_COL,
    KTP_OPENALEX_RESPONSE_CODE_COL,
    KTP_OPENALEX_REUSED_COL,
    KTP_OPENALEX_TOP_AUTHOR_ID_COL,
    KTP_SSN_HIT_CITED_BY_COUNT_IS_TUKEY_OUTLIER_COL,
    KTP_SSN_HIT_FALLBACK_NO_TUKEY_OUTLIER_COL,
    KTP_SSN_HIT_ROW_HAS_TUKEY_OUTLIER_COL,
    KTP_SSN_HIT_RULE_KEY,
    KTP_SSN_HIT_SUM_HIT_1PCT_IS_TUKEY_OUTLIER_COL,
    KTP_SSN_HIT_WORKS_COUNT_IS_TUKEY_OUTLIER_COL,
    KTP_SSN_HIT_WORKS_COUNT_RAW_COL,
    KTP_SSNAD_MATCH_COL,
    OPENALEX_PAPER_TITLE_LOG_KEY,
    OPENALEX_PAPER_TITLE_PARQUET_KEY,
    OPENALEX_TITLE_COL,
    SSNAD_AUTHORID_COL,
    SSNAD_WORKS_COUNT_COL,
    SSNP_DATE_COL,
    SSNP_PAPERID_COL,
    TOP_K_WORKS,
)
from src.steps.step_09_match_parquet import (
    _openalex_work_title_needed_paperids_sql,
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
    needed = _openalex_work_title_needed_paperids_sql(
        author_papers_table=PARQUET_AUTHOR_PAPERS_TABLE,
        all_hits_table=PARQUET_ALL_HITS_TABLE,
        selected_author_view=PARQUET_AUTHOR_MATCH_HIT_SELECTED_VIEW,
        papers_table=papers_table, author_id_col=SSNAD_AUTHORID_COL,
        paperid_col=SSNP_PAPERID_COL, date_col=SSNP_DATE_COL, top_k_works=TOP_K_WORKS,
    )
    # Presence, not a non-null title, means OpenAlex has already answered.
    titles = {paper: title for paper, title, _ in openalex_work_title_rows_from_log(path)}
    rows = conn.execute(f"""
        SELECT n.paperid, t."{SSNP_PAPERID_COL}", t."{OPENALEX_TITLE_COL}"
        FROM ({needed}) n LEFT JOIN read_parquet(?) t
          ON n.paperid = CAST(t."{SSNP_PAPERID_COL}" AS VARCHAR)
        ORDER BY n.paperid
    """, [str(Path(parquet))]).fetchall()
    titles.update({paper: title for paper, cached, title in rows if cached is not None})
    missing = [paper for paper, _, _ in rows if paper not in titles]
    print(f"Work titles: {len(rows)} required; {len(missing)} to fetch")
    try:
        for batch in chunk_openalex_work_title_paperids(missing):
            result = fetch_openalex_work_titles_batch(paperids=batch, log_path=path)
            titles.update(result.titles_by_paperid)
    finally:
        if missing:
            print(f"{TITLE_LOG_KEY} SHA-256 for {REPL}: {file_sha256(path)}")
    conn.execute(f"CREATE TEMP TABLE {title_table} (paperid VARCHAR, title VARCHAR)")
    if rows:
        conn.executemany(f"INSERT INTO {title_table} VALUES (?, ?)",
                         [(paper, titles[paper]) for paper, _, _ in rows])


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
        SELECT *,
            NULL::VARCHAR AS "{KTP_FIRST_NAME_COL}",
            NULL::VARCHAR AS "{KTP_LAST_NAME_COL}",
            NULL::VARCHAR AS "{KTP_SSNAD_MATCH_COL}",
            NULL::VARCHAR AS "{KTP_SSN_HIT_RULE_KEY}",
            NULL::BOOLEAN AS "{KTP_SSN_HIT_SUM_HIT_1PCT_IS_TUKEY_OUTLIER_COL}",
            NULL::BOOLEAN AS "{KTP_SSN_HIT_WORKS_COUNT_IS_TUKEY_OUTLIER_COL}",
            NULL::BOOLEAN AS "{KTP_SSN_HIT_CITED_BY_COUNT_IS_TUKEY_OUTLIER_COL}",
            NULL::BOOLEAN AS "{KTP_SSN_HIT_ROW_HAS_TUKEY_OUTLIER_COL}",
            NULL::BIGINT AS "{KTP_SSN_HIT_WORKS_COUNT_RAW_COL}",
            NULL::BOOLEAN AS "{KTP_SSN_HIT_FALLBACK_NO_TUKEY_OUTLIER_COL}",
            NULL::VARCHAR AS "{KTP_OPENALEX_TOP_AUTHOR_ID_COL}",
            NULL::BOOLEAN AS "{KTP_OPENALEX_MATCH_COL}",
            NULL::BOOLEAN AS "{KTP_OPENALEX_REUSED_COL}",
            NULL::INTEGER AS "{KTP_OPENALEX_RESPONSE_CODE_COL}",
            NULL::BIGINT AS "{KTP_OPENALEX_RECEIVED_AT_UNIX_USEC_COL}"
        FROM {PARQUET_AUTHOR_MATCH_TABLE}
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
            _work_titles(conn, config, title_table, papers_table)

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
    for row in rows:
        row.data[KTP_SSN_HIT_WORKS_COUNT_RAW_COL] = row.data[SSNAD_WORKS_COUNT_COL]
    return {row.data[KTP_FRAGMENT_COL]: row for row in rows}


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
) -> list[AiAugmentSingularOuterDict]:
    require(keys.keys() == targets.keys(), "Mask must contain exactly the 29 original NameKeys")
    found = {k: _sample_rows(targets[k], rows) for k, rows in keys.items()}
    missing = [(k, key) for k, rows in keys.items() for key in rows if key not in found[k]]
    if missing:
        print("NameKey–SourceKey pairs not resolved against", db_path)
        filename = ssn_filename(targets.values())
        author_ids = []
        for k, key in missing:
            print(k, key)
            file, kind, author = key
            if (file == filename and kind == FragmentType.AUTHOR_ID.value
                    and isinstance(author, str) and AUTHOR_ID_PATTERN.fullmatch(author)):
                author_ids.append(author)
        require(len(author_ids) == len(missing),
                "Only SSN author_id SourceKeys from the sampled Parquets can be retrieved")
        if input(
            "Attempt resolution against the original SSN v2 Parquets using "
            "_ssn_innerdicts_by_author_id()? [y/N] "
        ).strip().lower() != "y":
            raise SystemExit("Cancelled before Parquet retrieval")
        retrieved = _ssn_innerdicts_by_author_id(list(dict.fromkeys(author_ids)))
        for (k, key), author in zip(missing, author_ids, strict=True):
            card = targets[k]
            row = retrieved[author]
            found[k][key] = row.model_copy(update={"data": row.data | {
                KTP_FIRST_NAME_COL: card.namekey.first_name,
                KTP_LAST_NAME_COL: card.namekey.last_name,
                DRAW_LABEL: card.draw_number,
            }})
        print(f"Retrieved {len(retrieved)} SSN InnerDicts for {len(missing)} missing pairs")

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
    resolved = _resolve(targets, keys, path)
    write(FROZEN, dumps_jsonlines(card.serialize() for card in resolved) + "\n")
    print(f"Froze {len(resolved)} researchers in {FROZEN}; SHA-256: {file_sha256(FROZEN)}")
    queue = sorted((c.draw_number for c in resolved), key=_draw_sort_key)
    print("Release queue:", ", ".join(queue))
