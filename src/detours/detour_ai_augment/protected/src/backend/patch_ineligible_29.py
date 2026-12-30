from collections.abc import Iterable, Mapping
from pathlib import Path

from src.detours.detour_ai_augment.src.backend.helpers.data_models.ai_augment_singular_outer_dict import (  # noqa: E501
    AiAugmentSingularOuterDict,
)
from src.helpers.data_models.sourcekey import FragmentType
from src.helpers.jsonlines import loads_jsonlines

from .helpers.data_models.ai_augment_registered_resource import AiAugmentRegisteredResource
from .helpers.vars import TEXT_ENCODING, AiAugmentIneligibilityCategory

RESOLVED_29_KEY = "resolved_singular_outerdicts_20261218"
STAGING_29 = {
    AiAugmentIneligibilityCategory.STAGING_PARTITION_2,
    AiAugmentIneligibilityCategory.STAGING_PARTITION_4_XLSX_NON_EXACT,
    AiAugmentIneligibilityCategory.STAGING_PARTITION_4_MULTIPLE_SSN,
}


def staging_29_positions(
    blueprints: tuple[AiAugmentSingularOuterDict, ...],
) -> dict[str, int]:
    return {
        b.namekey.to_json_key(): i for i, b in enumerate(blueprints)
        if b.ai_augment_ineligibility_category in STAGING_29
    }


def _apply_checked_replacements(
    blueprints: tuple[AiAugmentSingularOuterDict, ...],
    replacements: Iterable[AiAugmentSingularOuterDict],
) -> tuple[AiAugmentSingularOuterDict, ...]:
    """Make the 29 reviewed researchers eligible for AI augmentation at Backend
    startup without modifying the sample database.

    `apply_resolved_29` passes the original `blueprints` derived from the sample
    database and the `replacements` read from the JSONL written by `prepare-29 freeze`.
    Each replacement already contains the InnerDicts selected by the manual
    OuterDict mask and assigns the researcher to `AiAugmentCohort.NO_GROUND_TRUTH`.

    The returned tuple preserves the original order. Each replacement takes the
    position of the blueprint with the same NameKey; all other blueprints are unchanged.

    Raises ValueError unless the replacements cover exactly the NameKeys whose
    original ineligibility category is in `STAGING_29`, once each, and preserve
    the draw numbers for each NameKey in the sample database the Backend loaded.
    """
    targets = staging_29_positions(blueprints)
    result = list(blueprints)
    for replacement in replacements:
        key = replacement.namekey.to_json_key()
        position = targets.pop(key, None)
        if position is None or replacement.draw_numbers != blueprints[position].draw_numbers:
            raise ValueError(f"Invalid {RESOLVED_29_KEY} replacement: {key}")
        result[position] = replacement
    if targets:
        raise ValueError(f"Missing {RESOLVED_29_KEY} replacements: {list(targets)}")
    return tuple(result)


def apply_resolved_29(
    blueprints: tuple[AiAugmentSingularOuterDict, ...],
    entry: Mapping[str, str],
) -> tuple[AiAugmentSingularOuterDict, ...]:
    resource = AiAugmentRegisteredResource.from_config_entry(
        entry, resource_key=RESOLVED_29_KEY,
        fragment_type=FragmentType.LINE_NUMBER,
        verify_hash_on_init=True,
    )
    records = loads_jsonlines(Path(resource).read_text(encoding=TEXT_ENCODING))
    return _apply_checked_replacements(
        blueprints, map(AiAugmentSingularOuterDict.from_serialized, records),
    )


__all__ = ["RESOLVED_29_KEY", "STAGING_29", "apply_resolved_29", "staging_29_positions"]
