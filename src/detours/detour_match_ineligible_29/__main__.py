import sys

from .helpers import require
from .helpers.vars import LOG_KEY
from .operations.collect import collect
from .operations.review import review


def main(operation: str) -> None:  # entrypoint! gets argv[1:]
    require(operation in {"collect", "review"}, "Expected collect or review")
    files, targets, ids, sample, registry = collect(operation)
    if operation == "collect":
        return
    require(LOG_KEY in files, "Run collect first")
    review(files, targets, ids, sample, registry)


if __name__ == "__main__":
    main(*sys.argv[1:])
