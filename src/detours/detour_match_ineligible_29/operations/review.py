import csv
import io
import json
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, TypeAlias

import duckdb

import src.helpers.openalex as ox
from src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.ai_augment_registered_resource import (  # noqa: E501
    RESOURCE_PATH_KEY,
    RESOURCE_SHA256_KEY,
)
from src.detours.detour_ai_augment.protected.src.backend.helpers.vars import (
    DRAW_PILOT_PREFIX,
    AiAugmentCohort,
)
from src.detours.detour_ai_augment.src.backend.helpers.data_models.ai_augment_context import (
    _draw_sort_key,
    _innerdict_json_rows,
)
from src.detours.detour_ai_augment.src.backend.helpers.data_models.ai_augment_singular_outer_dict import (  # noqa: E501
    AiAugmentSingularOuterDict,
)
from src.helpers.data_models.outerdict import InnerDict, MatchingProcedure, NameKey
from src.helpers.data_models.sourcekey import FragmentType
from src.helpers.duckdb_utils import duckdb_quote_identifier as quote
from src.helpers.name_matching import xlsx_v3_innerdicts
from src.helpers.outerdict_utils import serialize_outerdict_mask
from src.helpers.procedures import ParquetMatchProcedure, XlsxMatchProcedure
from src.helpers.schema import (
    DOCX_INNERDICT_TABLE,
    OUTERDICT_STUB_TABLE,
    PARQUET_INNERDICT_TABLE,
    PARQUET_LEGACY_ROWS_INNERDICT_TABLE,
    POPULATION_TABLE,
    XLSX_INNERDICT_TABLE,
)
from src.helpers.vars import (
    DRAW_LABEL,
    KTP_FILENAME_COL,
    KTP_FRAGMENT_COL,
    KTP_FRAGMENT_TYPE_COL,
    KTP_INNERDICT_JSONLINES_COL,
    KTP_NAMEKEY_COL,
    OPENALEX_PAPER_TITLE_PARQUET_FILENAME,
)

from ..helpers import read_json, require, source_db, verify, write
from ..helpers.vars import (
    AUTHOR_ID_PATTERN,
    CONFIG_MODE3_HASH,
    DONOR,
    DRAFT,
    LOG,
    MASK_FILENAME,
    MASK_KEY,
    MODE3,
    OUTERDICT_MASK_EXCLUDED_TABLE,
    REGISTRY_SQL,
    REPORT,
    SAMPLES_SQL,
    START,
)

_SourceKey: TypeAlias = tuple[str, str, int | str]
_DonorRows: TypeAlias = tuple[
    Mapping[str, list[str]],
    Mapping[str, Sequence[_SourceKey]],
    Mapping[str, tuple[InnerDict, ...]],
    Mapping[str, tuple[str, tuple[InnerDict, ...]]],
]
_ReportCell: TypeAlias = str | int | bool | None | list[_SourceKey]

_DUCKDB_CONFIG: dict[str, Any] = {}  # resource greedy!


def mask_ids(
    mask: Mapping[str, list[dict[str, Any]]], targets: Mapping[str, AiAugmentSingularOuterDict],
    *, filename: str,
) -> dict[str, str]:
    """Returns:  `k: namekey str; v: authorid str`"""
    require(mask.keys() == targets.keys(), "Mask must contain exactly the 29 original NameKeys")
    result = {}
    for key, rows in mask.items():
        author = rows[0][KTP_FRAGMENT_COL][FragmentType.AUTHOR_ID.value]
        require(rows == [{KTP_FILENAME_COL: filename,
                          KTP_FRAGMENT_COL: {"type": FragmentType.AUTHOR_ID.value,
                                             FragmentType.AUTHOR_ID.value: author}}]
                and (author == "" or AUTHOR_ID_PATTERN.fullmatch(author) is not None),
                f"Invalid mask: {key}")
        result[key] = author
    return result


def proposed_mask(
    mask: Mapping[str, list[dict[str, Any]]],
    targets: Mapping[str, AiAugmentSingularOuterDict],
    ids: Mapping[str, str | None],
) -> dict[str, str]:
    original = mask_ids(mask, targets, filename=MASK_FILENAME)
    manual = {k for k, b in targets.items() if not b.ssn_innerdicts}
    require(len(manual) == 3 and manual <= {k for k in original if original[k]}
            and sum(map(bool, original.values())) == 6, "Unexpected six manually resolved IDs")
    for key, author in original.items():
        if key in manual:
            print("Manual exception:", key, author, "OpenAlex:", ids[key])
        elif author:
            require(author == ids[key], f"Vetted ID changed for {key}: {author} vs {ids[key]}")
        else:
            mask[key][0][KTP_FRAGMENT_COL][FragmentType.AUTHOR_ID.value] = ids[key] or ""
    for rows in mask.values():
        rows[0][KTP_FILENAME_COL] = LOG.name
    return original


def source_key(inner: InnerDict) -> _SourceKey:
    d = inner.data
    return d[KTP_FILENAME_COL], d[KTP_FRAGMENT_TYPE_COL], d[KTP_FRAGMENT_COL]


def load_rows(
    conn: duckdb.DuckDBPyConnection, table: str, procedure: MatchingProcedure, keys: set[str],
) -> dict[str, tuple[InnerDict, ...]]:
    if not keys:
        return {}
    rows = conn.execute(f"""
        SELECT {quote(KTP_NAMEKEY_COL)}, {quote(KTP_INNERDICT_JSONLINES_COL)} FROM {table}
        WHERE {quote(KTP_NAMEKEY_COL)} IN (SELECT unnest(?))
    """, [sorted(keys)]).fetchall()
    require(Counter(key for key, _ in rows) == Counter(keys), f"Missing or duplicate {table} keys")
    return {
        k: _innerdict_json_rows(
            data, table_name=table, namekey=NameKey.from_json_key(k), procedure=procedure,
        )
        for k, data in rows
    }


def donor_rows(
    conn: duckdb.DuckDBPyConnection,
    sample: Sequence[tuple[Any, ...]],
    registry: set[tuple[str, str]],
    ids: Mapping[str, str | None],
    approved: Mapping[str, str],
) -> _DonorRows:
    """Arguments:
    
    ```
    (
        conn,  # conn to established all mode3 DB
        sample,  # passed along from `collect`
        registry,  # passed along from `collect`
        ids,  # passed along from `collect`
        approved,  # 29 `namekey: authorid` manual, enriched with ox pop log
    ```

    Returns: 

    ```
    (
        aliases,  # k: approved authorid; 
                  # v: pop namekeys resolving to it in draft mask, in draw order
        origins,  # k: alias namekey; v: sourcekeys of its originating xlsx rows
        xlsx,  # k: alias namekey; v: all its xlsx innerdicts before v3 filtering
        donor_ssns_for_target,  # k: target namekey; v: (d, ssn[d]),
                                # where d is preferred donor namekey
    )
    ```
    """
    counts = conn.execute(f"""
        SELECT (SELECT count(*) FROM {POPULATION_TABLE}),
               (SELECT count(*) FROM {OUTERDICT_STUB_TABLE}),
               (SELECT count(*) FROM {OUTERDICT_MASK_EXCLUDED_TABLE}),
               (SELECT count(*) FROM {DOCX_INNERDICT_TABLE})
    """).fetchone()
    require(counts == (59665, 19786, 4060, 543), f"Unexpected donor: {counts}")
    registered = set(conn.execute(REGISTRY_SQL).fetchall())
    different = {name for name, digest in registry ^ registered}
    require(len(registered) == len(registry) == 34 and different == {
        ox.openalex_author_search_log_path().name, ox.openalex_paper_title_log_path().name,
        OPENALEX_PAPER_TITLE_PARQUET_FILENAME
    }, f"Unexpected resource differences: {different}")
    print("Pinned source/donor resource differences:", sorted(registry ^ registered))

    aliases: defaultdict[str, list[str]] = defaultdict(list)
    origins: defaultdict[str, list[_SourceKey]] = defaultdict(list)
    order: dict[str, str] = {}
    wanted = set(approved.values()) - {""}   # set of approved authorids
    remaining = set(sample)
    draws = conn.execute(SAMPLES_SQL).fetchall()
    require(len(draws) == 59665, "Incomplete all-mode3 population")
    for filename, fragment, draw, first, last in draws:  # go over ALL pop rows!
        if draw.startswith(DRAW_PILOT_PREFIX) or int(draw) <= 300:
            remaining.remove((filename, fragment, draw, first, last))
        if first and last:
            # first and last for row in namekey format
            key = NameKey(first_name=first, last_name=last).to_json_key()
            # always use the draw-first namekey
            order[key] = min(order.get(key, draw), draw, key=_draw_sort_key)
            # authorid from approved, or if None, then from ox pop searches
            approved_or_top_id = approved.get(key, ids[key])
            if approved_or_top_id in wanted:
                # sourcekey for each xlsx row having this authorid
                origins[key].append((filename, FragmentType.EXCEL_ROW.value, fragment))
    require(not remaining and order.keys() == ids.keys(), "Population or sample lineage mismatch")
    for k in sorted(order, key=lambda k: _draw_sort_key(order[k])):
        author = approved.get(k, ids[k])  # authorid
        if author is not None and author in wanted:
            aliases[author].append(k)  # k: preferred authorid; v: alias authorids

    xlsx = load_rows(conn, XLSX_INNERDICT_TABLE, XlsxMatchProcedure(),
                     {k for group in aliases.values() for k in group})
    # Search by fragment globally, including authors surviving only under another NameKey.
    hits = conn.execute(f"""
        SELECT DISTINCT {quote(KTP_FRAGMENT_COL)}, {quote(KTP_NAMEKEY_COL)}
        FROM {PARQUET_LEGACY_ROWS_INNERDICT_TABLE}
        WHERE {quote(KTP_FRAGMENT_COL)} IN (SELECT unnest(?))
    """, [list(approved.values())]).fetchall()
    donors: defaultdict[str, list[str]] = defaultdict(list)
    for author, key in hits:
        donors[author].append(key)  # k: authorid; v: matching namekeys
    best = {}
    for k, author in approved.items():
        if donors[author]:
            best[k] = min(donors[author], key=lambda d: (d != k, d not in aliases[author],
                                                        _draw_sort_key(order[d]), d))
    ssn = load_rows(conn, PARQUET_INNERDICT_TABLE, ParquetMatchProcedure(), set(best.values()))
    donor_ssns_for_target = {k: (d, ssn[d]) for k, d in best.items()}
    return aliases, origins, xlsx, donor_ssns_for_target


def collate(
    targets: Mapping[str, AiAugmentSingularOuterDict],
    ids: Mapping[str, str | None],
    original: Mapping[str, str],
    approved: Mapping[str, str],
    sample: Sequence[tuple[Any, ...]],
    data: _DonorRows,
) -> tuple[list[AiAugmentSingularOuterDict], list[list[_ReportCell]]]:
    aliases, origins, xlsx, donors = data
    # mapping from sourcekey to draw
    sample_draws = {(file, row): draw for file, row, draw, first, last in sample}
    resolved = []  # of AiAugmentSingularOuterDict
    report: list[list[_ReportCell]] = [[
        "Draw", "NameKey", "Category", "Original ID", "OpenAlex", "Selected ID", "Reason",
        "Original SSN count", "In original SSN", "SSN source", "Draw-first", "Aliases",
        "XLSX added", "XLSX removed",
    ]]
    for k, b in targets.items():  # k: namekey str, 
                                  # b: AiAugmentSingularOuterDict from the 307 database
        author = approved[k]  # authorid from draft mask file
        group = aliases[author]  # all pop namekeys resolving to approved[k]
                                 # according to draft mask, in draw order
        awards: dict[_SourceKey, InnerDict] = {}  # collect xlsx rows
        for alias in group:  # go over all pop namekeys for approved[k] above
            # filter out non-v3 xlsx matches coming from all-mode3 db
            rows = xlsx_v3_innerdicts(NameKey.from_json_key(alias), xlsx[alias])
            # cross-check these, as source keys, against all-mode3's step 5 view
            require(Counter(map(source_key, rows)) == Counter(origins[alias]),
                    f"XLSX coverage: {alias}")
            for row in rows:
                # format each row as sourcekey
                file, kind, number = source_key(row)
                require((file, kind, number) not in awards,
                        f"Conflicting XLSX source: {file}, {number}")
                # if drawn amongst 310, get it
                draw = sample_draws.get((file, number))
                awards[file, kind, number] = row.model_copy(update={
                    "data": row.data | {DRAW_LABEL: draw if draw == b.draw_number else None}
                })  # else replace all-mode3's draw with None
        prior = set(map(source_key, b.xlsx_innerdicts))
        source, candidates = donors.get(k, ("MISSING", ()))
        selected = (FragmentType.AUTHOR_ID.value, author)
        own = [r for r in b.ssn_innerdicts if source_key(r)[1:] == selected]
        matches = own or [r for r in candidates if source_key(r)[1:] == selected]
        reason = "manual" if original[k] else "OpenAlex" if author == ids[k] else "review override"
        assert b.ai_augment_ineligibility_category is not None
        report.append([b.draw_number, k, b.ai_augment_ineligibility_category.value,
                       original[k], ids[k], author, reason, len(b.ssn_innerdicts), bool(own),
                       "sample" if own else source, group[0] if group else "", json.dumps(group),
                       sorted(awards.keys() - prior), sorted(prior - awards.keys())])
        if not author or not matches:
            print("Unresolved:", k, author)
            # | Selected ID | Original SSN match | Donor SSN match | Outcome |
            # |---|---|---|---|
            # | Empty | — | — | Unresolved |
            # | Present | Yes | Not consulted | Use original |
            # | Present | No | Yes | Use donor |
            # | Present | No | No | Unresolved |
            continue
        # Multiple matching InnerDicts are a separate failure: 
        # the immediately subsequent `require(len(matches) == 1, ...)` 
        # raises an exception.
        require(len(matches) == 1, f"Ambiguous SSN evidence: {k}, {author}")
        ssn = matches[0].model_copy(update={"data": matches[0].data | {DRAW_LABEL: b.draw_number}})
        ordered = sorted(awards.values(), key=lambda r: (r.data[DRAW_LABEL] is None, source_key(r)))
        resolved.append(AiAugmentSingularOuterDict(
            namekey=b.namekey, ai_augment_rnd=b.ai_augment_rnd,
            ai_augment_cohort=AiAugmentCohort.NO_GROUND_TRUTH,
            xlsx_innerdicts=tuple(ordered), docx_innerdicts=b.docx_innerdicts,
            ssn_innerdicts=(ssn,),
        ))
    return resolved, report


def review(
    files: Mapping[str, Mapping[str, str]],
    targets: Mapping[str, AiAugmentSingularOuterDict],
    ids: Mapping[str, str | None],
    sample: Sequence[tuple[Any, ...]],
    registry: set[tuple[str, str]],
) -> None:
    """See `collect` for provenance and description of inputs."""
    entry = files[MASK_KEY]
    mask_path = verify(Path(entry[RESOURCE_PATH_KEY]), entry[RESOURCE_SHA256_KEY])
    mask = read_json(mask_path)
    require(entry[RESOURCE_SHA256_KEY] == START, "Expected the six-ID starting mask")
    # original contains 29 `namekey: authorid` manually vetted or empty str
    original = proposed_mask(mask, targets, ids)
    if not DRAFT.exists():
        write(DRAFT, serialize_outerdict_mask(mask))
    # approved contains 29 `namekey: authorid` from ox pop search log
    approved = mask_ids(read_json(DRAFT), targets, filename=LOG.name)
    # the below safeguards against approved differing from original
    require(all(not a or a == approved[k] for k, a in original.items()), "Vetted ID overwritten")
    require(len({a for a in approved.values() if a}) == sum(map(bool, approved.values())),
            "Conflicting targets share an author ID; review the draft")
    # hardcoded hash sum of mode 3 config file
    source = read_json(verify(MODE3, CONFIG_MODE3_HASH))
    # codex added below a prompt to user that warns 
    # this is resource greedy, do they wish to proceed
    if input(
        "Reading the all-mode3 donor database with DuckDB defaults may use substantial "
        "memory and CPU. Proceed? [y/N] "
    ).strip().lower() != "y":
        raise SystemExit("Cancelled before opening the all-mode3 donor database")
    with source_db(
        path=verify(Path(source["db_file"]), DONOR),
        duckdb_config=_DUCKDB_CONFIG,
    ) as conn:
        data = donor_rows(conn, sample, registry, ids, approved)
    resolved, report = collate(targets, ids, original, approved, sample, data)
    buffer = io.StringIO()
    csv.writer(buffer, delimiter="\t", lineterminator="\n").writerows(report)
    text = buffer.getvalue()
    print(f"{len(resolved)}/29 resolved; draft: {DRAFT}; report: {REPORT}")
    write(REPORT, text)
    print("Review the report and draft. After any draft edits rerun review before freeze.")
