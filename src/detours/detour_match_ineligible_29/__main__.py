import sys

from src.helpers.resource_monitor import ResourceMonitor, peak_ram_message

from .helpers import require
from .helpers.vars import LOG_KEY
from .operations.collect import collect
from .operations.review import review


def main(operation: str) -> None:  # entrypoint! gets argv[1:]
    require(operation in {"collect", "review"}, "Expected collect or review")
    if operation == "collect":
        collect(operation)
        return

    monitor = ResourceMonitor()
    monitor.start()
    try:
        files, targets, ids, sample, registry = collect(operation)
        require(LOG_KEY in files, "Run collect first")
        review(files, targets, ids, sample, registry)
    finally:
        print(peak_ram_message(monitor.stop()))


if __name__ == "__main__":
    main(*sys.argv[1:])
