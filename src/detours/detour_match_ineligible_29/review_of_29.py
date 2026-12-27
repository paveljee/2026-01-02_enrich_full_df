"""Former [tool.pixi.tasks.review-of-29]"""


from pathlib import Path

from .operations.precollect import precollect

if __name__ == "__main__":
    # config originally used in former task
    former_config = "config_ai_augment.json"
    precollect(Path(former_config))
