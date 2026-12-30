from collections.abc import Mapping
from typing import Any

from src.detours.detour_ai_augment.src.backend.helpers.data_models.ai_augment_singular_outer_dict import (  # noqa: E501
    AiAugmentSingularOuterDict,
)
from src.helpers.data_models.sourcekey import FragmentType
from src.helpers.outerdict_utils import serialize_outerdict_mask

from ..helpers import mask_key, mask_row, read_manual_mask, require, ssn_filename, write
from ..helpers.locale import Locale
from ..helpers.vars import AUTHOR_ID_PATTERN, DRAFT


def mask_ids(
    mask: Mapping[str, list[dict[str, Any]]], targets: Mapping[str, AiAugmentSingularOuterDict],
    *, filename: str,
) -> dict[str, str]:
    """Returns:  `k: namekey str; v: authorid str`"""
    require(mask.keys() == targets.keys(), Locale.MASK_NAMEKEYS_INVALID)
    result = {}
    for key, rows in mask.items():
        authors = []
        for file, kind, value in map(mask_key, rows):
            if kind == FragmentType.AUTHOR_ID.value:
                require(file == filename and isinstance(value, str)
                        and (not value or AUTHOR_ID_PATTERN.fullmatch(value) is not None),
                        Locale.INVALID_MASK_TEMPLATE.format(key=key))
                authors.append(str(value))
        result[key] = authors[0] if len(authors) == 1 else ""
    return result


def proposed_mask(
    mask: Mapping[str, list[dict[str, Any]]],
    targets: Mapping[str, AiAugmentSingularOuterDict],
    ids: Mapping[str, str | None],
) -> dict[str, str]:
    filename = ssn_filename(targets.values())
    # original contains 29 `namekey: authorid` manually vetted or empty str
    original = mask_ids(mask, targets, filename=filename)
    for key, author in original.items():
        if author:
            if author != ids[key]:
                print(Locale.MANUAL_EXCEPTION_TEMPLATE.format(
                    key=key, author=author, suggestion=ids[key],
                ))
            continue
        suggestion = ids[key]
        if not suggestion:
            print(Locale.NO_SUGGESTION_TEMPLATE.format(key=key))
            continue
        rows = mask[key]
        selected = mask_row((filename, FragmentType.AUTHOR_ID.value, suggestion))
        rows[:] = [row for row in rows
                   if mask_key(row)[1] != FragmentType.AUTHOR_ID.value or row == selected]
        if selected not in rows:
            print(Locale.SUGGESTION_ABSENT_TEMPLATE.format(key=key, suggestion=suggestion))
            rows.append(selected)
    return original


def draft(
    files: Mapping[str, Mapping[str, str]],
    targets: Mapping[str, AiAugmentSingularOuterDict],
    ids: Mapping[str, str | None],
) -> None:
    """See `collect` for provenance and description of inputs."""
    mask = read_manual_mask(files)
    proposed_mask(mask, targets, ids)
    if not DRAFT.exists():
        write(DRAFT, serialize_outerdict_mask(mask))
