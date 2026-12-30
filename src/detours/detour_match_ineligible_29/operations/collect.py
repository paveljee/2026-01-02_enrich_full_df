import json
from collections import Counter
from collections.abc import Collection
from http import HTTPStatus
from pathlib import Path
from typing import Any

import requests

import src.helpers.openalex as ox
from src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.ai_augment_registered_resource import (  # noqa: E501
    RESOURCE_PATH_KEY,
    RESOURCE_SHA256_KEY,
)
from src.detours.detour_ai_augment.protected.src.backend.helpers.vars import (
    HTTP_GET_METHOD,
    TEXT_ENCODING,
)
from src.detours.detour_ai_augment.src.backend.helpers.data_models.ai_augment_singular_outer_dict import (  # noqa: E501
    AiAugmentSingularOuterDict,
)
from src.helpers.data_models.http_request_log import (
    HttpRequestLogRecord,
    append_http_request_log_record,
    redact_http_request_log_query,
)
from src.helpers.data_models.outerdict import NameKey
from src.helpers.duckdb_utils import duckdb_quote_identifier as quote
from src.helpers.schema import POPULATION_NAMES_TABLE
from src.helpers.vars import (
    KTP_FIRST_NAME_COL,
    KTP_HTTP_REQUEST_LOG_SCHEMA_VERSION,
    KTP_LAST_NAME_COL,
)

from ..helpers import require, sample_targets, verify
from ..helpers.context import MatchIneligibleContext
from ..helpers.locale import Locale
from ..helpers.vars import (
    AUTHOR_ID_PATTERN,
    LOG,
    LOG_KEY,
    REGISTRY_SQL,
    SAMPLES_SQL,
    Operation,
)


def sample_inputs(
    context: MatchIneligibleContext,
) -> tuple[
    dict[str, AiAugmentSingularOuterDict], list[str], list[tuple[Any, ...]], set[tuple[str, str]],
]:
    """at entrypoint, this is launched with the
    20261125 prod ai augment config."""
    # load main DB (from 20261118 runs)
    with context.sample_db() as conn:  # see docstring
        # regular singular outerdicts as of 20261125 prod but
        # only the 29 batch - naturally limited to sample only
        # because other namekeys would not have a category defined
        targets = sample_targets(conn, context.config)
        # to recap, population_names is ktp first, last, and pop index;
        # LENGTH(NULL) returns NULL, and WHERE retains only conditions
        # evaluating to TRUE, so this is equivalent to step 6 exclude.
        # gpt the smarty introduced some variability so paveljee spent
        # some more time on this, thanks gpt.
        pairs = conn.execute(f"""
            SELECT DISTINCT {quote(KTP_FIRST_NAME_COL)}, {quote(KTP_LAST_NAME_COL)}
            FROM {POPULATION_NAMES_TABLE}
            WHERE length({quote(KTP_FIRST_NAME_COL)}) > 0 AND length({quote(KTP_LAST_NAME_COL)}) > 0
        """).fetchall()
        # samples_with_names is the terminal view from step 5:
        # has sourcekey, namekey, and draw number
        sample = conn.execute(SAMPLES_SQL).fetchall()
        registry = set(conn.execute(REGISTRY_SQL).fetchall())
    # all 19786 pop keys sorted by ord code point
    population = sorted(
        NameKey(first_name=first, last_name=last).to_json_key() for first, last in pairs
    )
    require(len(population) == 19786 and len(sample) == 310 and targets.keys() <= set(population),
            Locale.POPULATION_INVALID)
    require(
        len(targets) == 29 and all(len(b.draw_numbers) == 1 for b in targets.values())
        and Counter(min(2, len(b.ssn_innerdicts)) for b in targets.values()) == {0: 3, 1: 6, 2: 20},
        Locale.COHORT_INVALID,
    )
    return (  # to recap:
        targets,  # the 29 ineligible namekeys as strings
        population,  # lexicographically sorted 19786 namekeys as strings
        sample,  # full samples_with_names view as list[tuple]
        registry,  # full registered_resources table as list[tuple]
    )


def top_id(record: HttpRequestLogRecord) -> str | None:
    require((record.schema_version, record.method, record.scheme, record.host, record.path) ==
            (KTP_HTTP_REQUEST_LOG_SCHEMA_VERSION, HTTP_GET_METHOD, ox.OPENALEX_SCHEME,
             ox.OPENALEX_HOST, ox.OPENALEX_AUTHOR_SEARCH_PATH), Locale.HTTP_RECORD_INVALID)
    require(record.response_code == HTTPStatus.OK,
            Locale.HTTP_STATUS_TEMPLATE.format(status=record.response_code))
    assert record.response_body is not None  # HTTP log schema v1
    results = json.loads(record.response_body)["results"]
    if results == []:
        return None
    author = ox.parse_openalex_top_author_id(record.response_body)
    require(bool(author and AUTHOR_ID_PATTERN.fullmatch(author)),
            Locale.AUTHOR_RESULT_INVALID)
    return author


def searches(
    keys: Collection[str], collect: bool, log_path: Path = LOG, *, context: MatchIneligibleContext,
) -> dict[str, str | None]:
    queries = {}  # k: namekey string; v: redacted query
    joined = set()
    for key in keys:
        nk = NameKey.from_json_key(key)
        joined.add(f"{nk.first_name} {nk.last_name}")
        q = ox.openalex_author_search_query(
            first_name=nk.first_name, last_name=nk.last_name, api_key="REDACTED",
        )
        queries[key] = redact_http_request_log_query(q)
    cache: dict[str, str | None] = {}  # k: redacted query; v: top authorid
    expected = set(queries.values())
    if log_path.exists():  # if reading from file
        with log_path.open(encoding=TEXT_ENCODING) as stream:
            for number, line in enumerate(stream, 1):
                record = HttpRequestLogRecord.model_validate_json(line)
                require(
                    line.endswith("\n") and record.query in expected and record.query not in cache,
                    Locale.QUERY_INVALID_TEMPLATE.format(number=number),
                )
                cache[record.query] = top_id(record)
    missing = len(expected) - len(cache)
    print(Locale.EXACT_NAMES_TEMPLATE.format(count=len(keys)))
    print(Locale.JOINED_NAMES_TEMPLATE.format(count=len(joined), merged=len(keys) - len(joined)))
    print(Locale.SEARCHES_TEMPLATE.format(count=len(expected), merged=len(joined) - len(expected)))
    print(Locale.REUSABLE_TEMPLATE.format(cached=len(cache), new=missing), flush=True)
    require(collect or not missing, Locale.COLLECTION_INCOMPLETE)
    if missing and not context.confirm(Locale.SEARCH_PROMPT):
        raise SystemExit(Locale.SEARCH_CANCELLED)
    api_key = ox._api_key_from_env(Path(".env")) if missing else None
    for key, redacted in queries.items():  # will make live OX requests
        if redacted in cache:
            continue
        nk = NameKey.from_json_key(key)
        assert api_key is not None
        query = ox.openalex_author_search_query(
            first_name=nk.first_name, last_name=nk.last_name, api_key=api_key,
        )
        try:
            record = ox.request_openalex_author_search_record(query=query, redacted_query=redacted)
        except requests.RequestException as exc:
            raise RuntimeError(Locale.SEARCH_FAILED_TEMPLATE.format(
                error=type(exc).__name__, key=key,
            )) from None
        cache[redacted] = top_id(record)
        append_http_request_log_record(log_path=log_path, record=record)
        if len(cache) % 100 == 0 or len(cache) <= 29:
            print(Locale.SEARCH_PROGRESS_TEMPLATE.format(
                done=len(cache), total=len(expected), key=key, author=cache[redacted],
            ), flush=True)
    answers = {k: cache[q] for k, q in queries.items()}
    print(Locale.SEARCH_SUMMARY_TEMPLATE.format(
        fetched=missing, reused=len(answers) - missing,
        empty=sum(a is None for a in answers.values()),
    ))
    return answers


def collect(operation: Operation, context: MatchIneligibleContext) -> tuple[
    dict[str, dict[str, str]],
    dict[str, AiAugmentSingularOuterDict],
    dict[str, str | None],
    list[tuple[Any, ...]],
    set[tuple[str, str]],
]:
    """Returns:
    
    ```
    (
        files,  # inventory of hashes from main repl config
        targets,  # the 29 ineligible namekeys as strings
        ids,  # full 19710 (distinct queries from 19786);
              # k: namekey str; v: top id str | None
        sample,  # full samples_with_names view as list[tuple];
                 # it has: sourcekey, namekey, draw number
        registry,  # full registered_resources table as list[tuple]
    )
    ```"""
    # Historical inputs, now combined in the supplied AI Augment config:
    # read 20261125 prod ai augment config
    # read_json is readonly
    # read inventory of hashes from main repl config
    files = context.config.files_config
    targets, population, sample, registry = sample_inputs(context)  # see def
    log_path = LOG
    if LOG_KEY in files:  # the new population OX author search log file
        entry = files[LOG_KEY]
        log_path = Path(entry[RESOURCE_PATH_KEY])
        verify(log_path, entry[RESOURCE_SHA256_KEY])  # require sha256 to match pinned
    # put target namekeys first
    outerdict_stub = dict.fromkeys([*targets, *population])  # full 19786
    # see def searches for the below
    ids = searches(outerdict_stub, operation is Operation.COLLECT, log_path, context=context)
    return files, targets, ids, sample, registry
