import json
from collections import Counter
from collections.abc import Collection, Mapping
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
    MAP_SUBSET_0_TO_BATCH_KEY,
    TEXT_ENCODING,
)
from src.detours.detour_ai_augment.protected.src.backend.helpers.vars import (
    AiAugmentIneligibilityCategory as Category,
)
from src.detours.detour_ai_augment.src.backend.helpers.data_models.ai_augment_context import (
    _derive_ai_augment_singular_outerdicts,
    _load_release_batches,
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

from ..helpers import read_json, require, source_db, verify
from ..helpers.vars import (
    AUTHOR_ID_PATTERN,
    BASE,
    HOST,
    LOG,
    LOG_KEY,
    REGISTRY_SQL,
    REPL,
    SAMPLES_SQL,
    SOURCE,
)


def sample_inputs(
    config: Mapping[str, Any],
) -> tuple[
    dict[str, AiAugmentSingularOuterDict], list[str], list[tuple[Any, ...]], set[tuple[str, str]],
]:
    """at entrypoint, this is launched with the
    20261125 prod ai augment config."""
    resource = config["files_config"][MAP_SUBSET_0_TO_BATCH_KEY]
    batches = _load_release_batches(
        verify(Path(resource[RESOURCE_PATH_KEY]), resource[RESOURCE_SHA256_KEY])
    )
    # load main DB (from 20261118 runs)
    with source_db(verify(HOST / config["db_file"], SOURCE)) as conn:  # see docstring
        # regular singular outerdicts as of 20261125 prod
        base = _derive_ai_augment_singular_outerdicts(
            conn, batches, sample_seed=config["sample_seed"],
        )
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
    categories = {
        Category.STAGING_PARTITION_2,
        Category.STAGING_PARTITION_4_XLSX_NON_EXACT,
        Category.STAGING_PARTITION_4_MULTIPLE_SSN,
    }
    # only the 29 batch - naturally limited to sample only
    # because other namekeys would not have a category defined
    targets = {
        b.namekey.to_json_key(): b for b in base
        if b.ai_augment_ineligibility_category in categories
    }
    require(len(population) == 19786 and len(sample) == 310 and targets.keys() <= set(population),
            "Unexpected population or missing targets")
    require(
        len(targets) == 29 and all(len(b.draw_numbers) == 1 for b in targets.values())
        and Counter(min(2, len(b.ssn_innerdicts)) for b in targets.values()) == {0: 3, 1: 6, 2: 20},
        "Unexpected review-of-29 cohort",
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
             ox.OPENALEX_HOST, ox.OPENALEX_AUTHOR_SEARCH_PATH), "Unexpected HTTP record")
    require(record.response_code == HTTPStatus.OK,
            f"OpenAlex HTTP {record.response_code}; resume collect later")
    assert record.response_body is not None  # HTTP log schema v1
    results = json.loads(record.response_body)["results"]
    if results == []:
        return None
    author = ox.parse_openalex_top_author_id(record.response_body)
    require(bool(author and AUTHOR_ID_PATTERN.fullmatch(author)),
            "Malformed OpenAlex author result")
    return author


def searches(keys: Collection[str], collect: bool) -> dict[str, str | None]:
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
    if LOG.exists():  # if reading from file
        with LOG.open(encoding=TEXT_ENCODING) as stream:
            for number, line in enumerate(stream, 1):
                record = HttpRequestLogRecord.model_validate_json(line)
                require(
                    line.endswith("\n") and record.query in expected and record.query not in cache,
                    f"Unexpected or duplicate query or incomplete line {number}",
                )
                cache[record.query] = top_id(record)
    missing = len(expected) - len(cache)
    print(f"Exact NameKeys: {len(keys):,}")
    print(f"Distinct joined names: {len(joined):,} ({len(keys) - len(joined):,} merged by joining)")
    print(f"Distinct searches after trimming outer whitespace: {len(expected):,} "
          f"({len(joined) - len(expected):,} more merged)")
    print(f"Reusable in this population log: {len(cache):,}; new searches: {missing:,}", flush=True)
    require(collect or not missing, "Collection incomplete")
    if missing and input("Proceed with these OpenAlex searches? [y/N] ").strip().lower() != "y":
        raise SystemExit("Cancelled before any OpenAlex requests")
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
            raise RuntimeError(f"{type(exc).__name__} fetching {key}; resume collect") from None
        cache[redacted] = top_id(record)
        append_http_request_log_record(log_path=LOG, record=record)
        if len(cache) % 100 == 0 or len(cache) <= 29:
            print(f"{len(cache)}/{len(expected)} {key}: {cache[redacted]}", flush=True)
    answers = {k: cache[q] for k, q in queries.items()}
    print(f"{missing} fetched; {len(answers) - missing} reused; "
          f"{sum(a is None for a in answers.values())} empty; 0 outstanding")
    return answers


def collect(operation: str) -> tuple[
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
    # read 20261125 prod ai augment config
    config = read_json(BASE)  # read_json is readonly
    # read inventory of hashes from main repl config
    files: dict[str, dict[str, str]] = read_json(REPL)["files_config"]
    targets, population, sample, registry = sample_inputs(config)  # see def
    if LOG_KEY in files:  # the new population OX author search log file
        verify(LOG, files[LOG_KEY][RESOURCE_SHA256_KEY])  # require sha256 to match pinned
    # put target namekeys first
    outerdict_stub = dict.fromkeys([*targets, *population])  # full 19786
    # see def searches for the below
    ids = searches(outerdict_stub, operation == "collect")
    return files, targets, ids, sample, registry
