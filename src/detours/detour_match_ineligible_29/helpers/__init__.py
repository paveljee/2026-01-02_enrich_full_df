import json
from abc import ABC, abstractmethod
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, ClassVar, TypeAlias, final

import duckdb
from pydantic import JsonValue

from src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.ai_augment_config import (  # noqa: E501
    AiAugmentDetourConfig,
)
from src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.ai_augment_registered_resource import (  # noqa: E501
    RESOURCE_PATH_KEY,
    RESOURCE_SHA256_KEY,
)
from src.detours.detour_ai_augment.protected.src.backend.helpers.vars import TEXT_ENCODING
from src.detours.detour_ai_augment.protected.src.backend.patch_ineligible_29 import (
    staging_29_positions,
)
from src.detours.detour_ai_augment.src.backend.helpers.data_models.ai_augment_context import (
    _derive_ai_augment_singular_outerdicts,
    _load_release_batches,
)
from src.detours.detour_ai_augment.src.backend.helpers.data_models.ai_augment_singular_outer_dict import (  # noqa: E501
    AiAugmentSingularOuterDict,
    selected_card_outer_dict,
)
from src.helpers.architecture import FrozenStrictModel
from src.helpers.data_models.outerdict import InnerDict
from src.helpers.files import file_sha256
from src.helpers.openalex import openalex_author_search_log_path, openalex_paper_title_log_path
from src.helpers.vars import (
    KTP_FILENAME_COL,
    KTP_FRAGMENT_COL,
    KTP_FRAGMENT_TYPE_COL,
    OPENALEX_PAPER_TITLE_PARQUET_FILENAME,
)

from .locale import Locale
from .vars import (
    CONFIG_MODE3_HASH,
    DONOR,
    HOST,
    MASK_KEY,
    MODE3,
    RESOURCE_POOR_DUCKDB_CONFIG,
    SOURCE,
)

# src.helpers.data_models.sourcekey.SourceKey binds one registered resource to a
# string fragment. Here SSN has a composite filename and row numbers must stay
# numeric. We intentionally use this local replacement; fixing SourceKey is out of scope.
# The mask selects one source row by (filename, fragment type, fragment value).
SourceKeyMask: TypeAlias = tuple[str, str, int | str]
_DUCKDB_CONFIG: dict[str, Any] = {}  # resource greedy!


class MatchIneligibleContext(FrozenStrictModel, ABC):
    """Prepares the inputs of detour_match_ineligible_29 operations 
    without making them choose between `--regression` (i.e., as originally
    implemented, with the historical database hashes additionally pinned) and
    `--reproducible` (i.e., suitable for fresh runs).

    How it was intended to be used:

    - The `__main__` runner loads one AI Augment config 
      (verifies the release map and replay log) and 
      selects one of the two subclasses in `IntendedContext` once.
    - Pass that instance (`context`) through the detour's operations.
    - Use `context.config` to access the `AiAugmentDetourConfig` instance.
    - Use `with context.sample_db() as conn:` whenever you need the sampled 
      (i.e., not an "all-mode3" or "donor") main database. Only `report` uses 
      `context.donor_db()`, which prompts before opening the all-mode3 database
      (with DuckDB defaults). Both connections are read-only and opened on demand
      (not at construction).
    - In `report`, `expected_differing_resources` is `report`-operation only; 
      it is the exact set of names whose registry entries must differ:
      three OpenAlex resources for the pinned pair, none for a rebuild.
      Donor data never determines what `freeze` includes.

    Overview of the intended subclasses (also see `IntendedContext`):

    - `RegressionContext` resolves the sample relative to the November checkout
      and verifies the historical sample, donor config, and donor hashes as used.
    - `ReproducibleContext` uses `config.db_file` and, for `report` only, the
      explicit `--donor-db` path. Rebuilt databases need not match old file hashes.
    """

    config: AiAugmentDetourConfig
    auto_confirm: bool = False  # needed because used inside operations
    expected_differing_resources: ClassVar[frozenset[str]] = frozenset()

    def confirm(self, prompt: str) -> bool:
        return self.auto_confirm or input(prompt).strip().lower() == "y"

    @property
    def sample_path(self) -> Path:
        return self.config.db_file

    def sample_db(self) -> duckdb.DuckDBPyConnection:
        print(Locale.SAMPLE_DB_TEMPLATE.format(path=self.sample_path))
        return source_db(self.sample_path)

    @abstractmethod
    def donor_db(self) -> duckdb.DuckDBPyConnection: ...

    def _confirm_donor(self) -> None:
        if not self.confirm(Locale.DONOR_PROMPT):
            raise SystemExit(Locale.DONOR_CANCELLED)


@final
class RegressionContext(MatchIneligibleContext):
    expected_differing_resources: ClassVar[frozenset[str]] = frozenset({
        openalex_author_search_log_path().name, openalex_paper_title_log_path().name,
        OPENALEX_PAPER_TITLE_PARQUET_FILENAME,
    })

    @property
    def sample_path(self) -> Path:
        return HOST / self.config.db_file

    def sample_db(self) -> duckdb.DuckDBPyConnection:
        path = verify(self.sample_path, SOURCE)
        print(Locale.VERIFIED_SAMPLE_DB_TEMPLATE.format(path=path))
        return source_db(path)

    def donor_db(self) -> duckdb.DuckDBPyConnection:
        # hardcoded hash sum of mode 3 config file
        source = read_json(verify(MODE3, CONFIG_MODE3_HASH))
        self._confirm_donor()
        return source_db(verify(Path(source["db_file"]), DONOR), _DUCKDB_CONFIG)


@final
class ReproducibleContext(MatchIneligibleContext):
    donor_path: Path | None = None

    def donor_db(self) -> duckdb.DuckDBPyConnection:
        assert self.donor_path is not None
        self._confirm_donor()
        return source_db(self.donor_path, _DUCKDB_CONFIG)


IntendedContext: TypeAlias = RegressionContext | ReproducibleContext


def source_key(inner: InnerDict) -> SourceKeyMask:
    d = inner.data
    return d[KTP_FILENAME_COL], d[KTP_FRAGMENT_TYPE_COL], d[KTP_FRAGMENT_COL]


def mask_row(key: SourceKeyMask) -> dict[str, Any]:
    filename, kind, value = key
    return {KTP_FILENAME_COL: filename, KTP_FRAGMENT_COL: {"type": kind, kind: value}}


def mask_key(row: Mapping[str, Any]) -> SourceKeyMask:
    fragment = row[KTP_FRAGMENT_COL]
    kind = fragment["type"]
    return row[KTP_FILENAME_COL], kind, fragment[kind]


def card_rows(card: AiAugmentSingularOuterDict) -> tuple[InnerDict, ...]:
    return selected_card_outer_dict(card).get_inner_by_key(card.namekey.to_json_key())


def ssn_filename(cards: Iterable[AiAugmentSingularOuterDict]) -> str:
    # The pinned sample already contains Step 9's exact JSON-encoded filename.
    return next(source_key(row)[0] for card in cards for row in card.ssn_innerdicts)


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def verify(path: Path, expected: str) -> Path:
    require(file_sha256(path) == expected, Locale.HASH_MISMATCH_TEMPLATE.format(path=path))
    return path


def read_json(path: Path) -> dict[str, Any]:
    def unique(pairs: list[tuple[str, JsonValue]]) -> dict[str, JsonValue]:
        require(len(dict(pairs)) == len(pairs),
                Locale.DUPLICATE_JSON_KEY_TEMPLATE.format(path=path))
        return dict(pairs)
    data: dict[str, Any] = json.loads(
        path.read_text(encoding=TEXT_ENCODING), object_pairs_hook=unique,
    )
    return data


def read_manual_mask(files: Mapping[str, Mapping[str, str]]) -> dict[str, list[dict[str, Any]]]:
    entry = files[MASK_KEY]
    mask_path = verify(Path(entry[RESOURCE_PATH_KEY]), entry[RESOURCE_SHA256_KEY])
    return read_json(mask_path)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".new")
    with temporary.open("x", encoding=TEXT_ENCODING) as f:
        f.write(text)
    temporary.replace(path)


def source_db(
        path: Path,
        duckdb_config: dict[str, Any] = RESOURCE_POOR_DUCKDB_CONFIG,
    ) -> duckdb.DuckDBPyConnection:
    """is readonly and mindful of resources
    
    DuckDB 1.5.1 rejects explicit config=None, so 
    pass `duckdb_config={}` to use its defaults."""
    return duckdb.connect(str(path), read_only=True, config=duckdb_config)


def sample_targets(
    conn: duckdb.DuckDBPyConnection, config: AiAugmentDetourConfig,
) -> dict[str, AiAugmentSingularOuterDict]:
    batches = _load_release_batches(Path(config.release_map))
    base = _derive_ai_augment_singular_outerdicts(conn, batches, sample_seed=config.sample_seed)
    return {key: base[i] for key, i in staging_29_positions(base).items()}


__all__ = [
    "SourceKeyMask", "card_rows", "mask_key", "mask_row", "read_json", "read_manual_mask",
    "require", "sample_targets", "source_db", "source_key", "ssn_filename", "verify", "write",
    "MatchIneligibleContext", "RegressionContext", "ReproducibleContext", "IntendedContext",
]
