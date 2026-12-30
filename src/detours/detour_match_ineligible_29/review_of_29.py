"""Former [tool.pixi.tasks.review-of-29]"""


from pathlib import Path

from src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.ai_augment_config import (  # noqa: E501
    AiAugmentDetourConfig,
)
from src.detours.detour_ai_augment.protected.src.backend.helpers.vars import CONFIG_FILENAME

from .helpers.context import ReproducibleContext
from .operations.precollect import precollect

if __name__ == "__main__":
    # config originally used in former task
    config = AiAugmentDetourConfig.from_json(Path(CONFIG_FILENAME))
    precollect(ReproducibleContext(config=config))
