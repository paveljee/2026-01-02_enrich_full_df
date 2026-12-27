import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, TypeAlias

import duckdb
from pydantic import JsonValue

from src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.ai_augment_registered_resource import (  # noqa: E501
    RESOURCE_PATH_KEY,
    RESOURCE_SHA256_KEY,
)
from src.detours.detour_ai_augment.protected.src.backend.helpers.vars import (
    MAP_SUBSET_0_TO_BATCH_KEY,
    TEXT_ENCODING,
)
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
from src.helpers.data_models.outerdict import InnerDict
from src.helpers.files import file_sha256
from src.helpers.vars import KTP_FILENAME_COL, KTP_FRAGMENT_COL, KTP_FRAGMENT_TYPE_COL

from .vars import HOST, MASK_KEY, RESOURCE_POOR_DUCKDB_CONFIG, SOURCE

# src.helpers.data_models.sourcekey.SourceKey binds one registered resource to a
# string fragment. Here SSN has a composite filename and row numbers must stay
# numeric. We intentionally use this local replacement; fixing SourceKey is out of scope.
MaskSourceKey: TypeAlias = tuple[str, str, int | str]


def source_key(inner: InnerDict) -> MaskSourceKey:
    d = inner.data
    return d[KTP_FILENAME_COL], d[KTP_FRAGMENT_TYPE_COL], d[KTP_FRAGMENT_COL]


def mask_row(key: MaskSourceKey) -> dict[str, Any]:
    filename, kind, value = key
    return {KTP_FILENAME_COL: filename, KTP_FRAGMENT_COL: {"type": kind, kind: value}}


def mask_key(row: Mapping[str, Any]) -> MaskSourceKey:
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
    require(file_sha256(path) == expected, f"SHA-256 mismatch: {path}")
    return path


def read_json(path: Path) -> dict[str, Any]:
    def unique(pairs: list[tuple[str, JsonValue]]) -> dict[str, JsonValue]:
        require(len(dict(pairs)) == len(pairs), f"Duplicate JSON key in {path}")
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


def sample_path(config: Mapping[str, Any]) -> Path:
    return verify(HOST / config["db_file"], SOURCE)


def sample_targets(
    conn: duckdb.DuckDBPyConnection, config: Mapping[str, Any],
) -> dict[str, AiAugmentSingularOuterDict]:
    resource = config["files_config"][MAP_SUBSET_0_TO_BATCH_KEY]
    batches = _load_release_batches(
        verify(Path(resource[RESOURCE_PATH_KEY]), resource[RESOURCE_SHA256_KEY])
    )
    base = _derive_ai_augment_singular_outerdicts(conn, batches, sample_seed=config["sample_seed"])
    return {key: base[i] for key, i in staging_29_positions(base).items()}


__all__ = [
    "MaskSourceKey", "card_rows", "mask_key", "mask_row", "read_json", "read_manual_mask",
    "require", "sample_path", "sample_targets", "source_db", "source_key", "ssn_filename",
    "verify", "write",
]
