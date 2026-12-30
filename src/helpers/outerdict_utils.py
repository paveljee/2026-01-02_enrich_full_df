import json
from collections.abc import Mapping
from typing import Any

from .vars import COMPACT_JSON_SEPARATORS


def serialize_outerdict_mask(result: Mapping[str, list[dict[str, Any]]]) -> str:
    """Keep one compact entry per NameKey, in input order."""
    return (
        "{\n" + ",\n".join(
            f"  {json.dumps(k, ensure_ascii=False)}: "
            f"{json.dumps(v, separators=COMPACT_JSON_SEPARATORS, ensure_ascii=False)}"
            for k, v in result.items()
        ) + "\n}\n"
    )


__all__ = ["serialize_outerdict_mask"]
