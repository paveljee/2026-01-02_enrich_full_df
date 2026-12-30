import argparse
import sys
from pathlib import Path

from src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.ai_augment_config import (  # noqa: E501
    AiAugmentDetourConfig,
)
from src.helpers.resource_monitor import ResourceMonitor, peak_ram_message

from .helpers import (
    IntendedContext,
    MatchIneligibleContext,
    RegressionContext,
    ReproducibleContext,
    read_manual_mask,
    require,
    ssn_filename,
)
from .helpers.locale import Locale
from .helpers.vars import DRAFT, LOG_KEY, Operation
from .operations.collect import collect
from .operations.draft import draft, mask_ids
from .operations.freeze import freeze
from .operations.precollect import precollect
from .operations.report import report

# note the below are called operations intentionally
# to disambiguate vs. the main pipeline's "steps",
# and other detours may use a subset of those steps -
# but these ops are an entirely different kind of entity.
# Also, importantly, here, "operations" can be run somewhat
# independenly of one another, which makes them even less
# of a step.
_OPERATIONS = (Operation.PRECOLLECT, Operation.COLLECT, Operation.DRAFT, Operation.FREEZE)


def _parse_args(argv: list[str]) -> argparse.Namespace:
    common = argparse.ArgumentParser(
        add_help=False,
        argument_default=argparse.SUPPRESS,
        allow_abbrev=False,  # enforce flags as defined
    )
    common.add_argument("--config", type=Path, help=Locale.CONFIG_HELP)
    common.add_argument("--new", action="store_true", help=Locale.NEW_HELP)
    common.add_argument("--yes", action="store_true", help=Locale.YES_HELP)
    common.add_argument(
        "--non-interactive", action="store_true", help=Locale.NON_INTERACTIVE_HELP,
    )
    mode = common.add_argument_group(Locale.MODE_REQUIRED)
    # regression mode means as originally developed, with hashed main pipeline state
    mode.add_argument("--regression", action="store_true", help=Locale.REGRESSION_HELP)
    # reproducible mode means compatible with fresh main pipeline reruns
    mode.add_argument("--reproducible", action="store_true", help=Locale.REPRODUCIBLE_HELP)

    # Shared flags may precede or follow the operation. A child must not reset an
    # option already parsed by its parent.
    parser = argparse.ArgumentParser(parents=[common], allow_abbrev=False)
    operations = parser.add_subparsers(  # optional per-operation invocation
        help=Locale.OPERATION_HELP,
    )
    for operation in Operation:
        command = operations.add_parser(operation.value, parents=[common], allow_abbrev=False)
        command.set_defaults(operation=operation)
        if operation is Operation.REPORT:
            command.add_argument("--donor-db", type=Path, help=Locale.DONOR_DB_HELP)

    if "--resume" in argv or "--continue" in argv:
        parser.error(Locale.RESUME_UNSUPPORTED)
    # init as interactive but user must pass everything else
    args = parser.parse_args(argv, namespace=argparse.Namespace(
        operation=None,
        config=None,
        new=False,
        yes=False,
        non_interactive=False,
        regression=False,
        reproducible=False,
        donor_db=None,
    ))
    if args.config is None:
        parser.error(Locale.CONFIG_REQUIRED)
    if args.regression == args.reproducible:
        parser.error(Locale.MODE_REQUIRED)
    if args.operation is Operation.REPORT:
        if args.new:
            parser.error(Locale.REPORT_NEW_UNSUPPORTED)
        if args.reproducible and args.donor_db is None:
            parser.error(Locale.DONOR_DB_REQUIRED)
        if args.regression and args.donor_db is not None:
            parser.error(Locale.DONOR_DB_UNSUPPORTED)
    elif not args.new:
        parser.error(Locale.NEW_REQUIRED)
    if args.non_interactive and not args.yes:
        parser.error(Locale.YES_REQUIRED)
    return args


def _run_operations(args: argparse.Namespace, context: MatchIneligibleContext) -> None:
    operations: tuple[Operation, ...] = (args.operation,) if args.operation else _OPERATIONS
    collected = None
    for index, operation in enumerate(operations):
        if index and not context.auto_confirm:
            if not context.confirm(Locale.CONTINUE_PROMPT):
                break
            # The operator can update the manual mask and its pin between operations.
            config = AiAugmentDetourConfig.from_json(args.config)
            if config.model_dump() != context.config.model_dump():
                context = context.model_copy(update={"config": config})
                collected = None
        print(Locale.RUNNING_TEMPLATE.format(operation=operation))
        if operation is Operation.PRECOLLECT:
            precollect(context)
        elif operation is Operation.FREEZE:
            freeze(context)
        elif operation is Operation.COLLECT:
            collected = collect(operation, context)
        else:
            files, targets, ids, sample, registry = collected or collect(operation, context)
            require(LOG_KEY in files, Locale.COLLECT_REQUIRED)
            if operation is Operation.DRAFT:
                draft(files, targets, ids)
                print(Locale.DRAFT_TEMPLATE.format(path=DRAFT))
            else:
                original = mask_ids(
                    read_manual_mask(files), targets, filename=ssn_filename(targets.values()),
                )
                report(targets, ids, original, sample, registry, context=context)


def main(argv: list[str]) -> None:
    args = _parse_args(argv)
    config = AiAugmentDetourConfig.from_json(args.config)
    context: IntendedContext = (
        RegressionContext(config=config, auto_confirm=args.yes) if args.regression
        else ReproducibleContext(config=config, donor_path=args.donor_db, auto_confirm=args.yes)
    )
    monitor = ResourceMonitor()
    monitor.start()
    try:
        _run_operations(args, context)
    finally:
        print(peak_ram_message(monitor.stop()))


if __name__ == "__main__":
    main(sys.argv[1:])
