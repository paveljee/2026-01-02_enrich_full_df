import sys

from src.helpers.resource_monitor import ResourceMonitor, peak_ram_message

from .helpers import read_manual_mask, require, ssn_filename
from .helpers.vars import LOG_KEY
from .operations.collect import collect
from .operations.draft import draft, mask_ids
from .operations.freeze import freeze
from .operations.precollect import precollect
from .operations.report import report


def main(operation: str) -> None:  # entrypoint! gets argv[1:]
    require(operation in {"precollect", "collect", "draft", "freeze", "report"},
            "Expected precollect, collect, draft or freeze. An optional report is also available.")
    if operation == "precollect":
        precollect()
        return
    if operation == "collect":
        collect(operation)
        return

    monitor = ResourceMonitor()
    monitor.start()
    try:
        if operation == "freeze":
            freeze()
            return
        files, targets, ids, sample, registry = collect(operation)
        require(LOG_KEY in files, "Run collect first")
        if operation == "draft":
            draft(files, targets, ids)
            return
        original = mask_ids(
            read_manual_mask(files), targets, filename=ssn_filename(targets.values()),
        )
        report(targets, ids, original, sample, registry)
    finally:
        print(peak_ram_message(monitor.stop()))


if __name__ == "__main__":
    main(*sys.argv[1:])
