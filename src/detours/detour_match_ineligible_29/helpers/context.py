from abc import ABC, abstractmethod
from pathlib import Path
from typing import ClassVar, TypeAlias, final

import duckdb

from src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.ai_augment_config import (  # noqa: E501
    AiAugmentDetourConfig,
)
from src.helpers.architecture import FrozenStrictModel
from src.helpers.openalex import openalex_author_search_log_path, openalex_paper_title_log_path
from src.helpers.vars import OPENALEX_PAPER_TITLE_PARQUET_FILENAME

from . import read_json, source_db, verify
from .locale import Locale
from .vars import _DUCKDB_CONFIG, CONFIG_MODE3_HASH, DONOR, HOST, MODE3, SOURCE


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
      (i.e., not an "all-mode3" or "donor") main database. The connection
      is read-only and opened on demand (not at construction).
      
    Features only used by the optional `report` operation:

    - `context.donor_db()`, which prompts before opening an "all-mode3" database
      (with DuckDB defaults). The connection is read-only and opened on demand 
      (not at construction).
    - `context.expected_differing_resources`: it is the exact set of names 
      whose registry entries must differ: three OpenAlex resources.

    Overview of the intended subclasses (also see `IntendedContext`):

    - `RegressionContext` resolves the sample relative to the 2026-11-18
      production checkout (`release-batch-9`, commit `6b9b0a2f`)
      and verifies the historical sample, donor config, and donor hashes as used;
      see also: `tasks/tasks-20261104-post-prod/var/verify_prepare_29.py`.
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
    """See `tasks/tasks-20261104-post-prod/var/verify_prepare_29.py`
    for some more details."""

    # the three OpenAlex resources that the regression pinned
    expected_differing_resources: ClassVar[frozenset[str]] = frozenset({
        openalex_author_search_log_path().name,
        openalex_paper_title_log_path().name,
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

__all__ = ["MatchIneligibleContext", "RegressionContext", "ReproducibleContext", "IntendedContext"]
