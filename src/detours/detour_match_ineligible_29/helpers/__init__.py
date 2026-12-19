import json
from pathlib import Path
from typing import Any

import duckdb
from pydantic import JsonValue

from src.detours.detour_ai_augment.protected.src.backend.helpers.vars import TEXT_ENCODING
from src.helpers.files import file_sha256

from .vars import RESOURCE_POOR_DUCKDB_CONFIG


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


__all__ = ["read_json", "require", "source_db", "verify", "write"]
