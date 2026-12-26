"""The ``airline-research`` command: one subcommand per stage, ``all`` and ``thesis``."""

import argparse
import importlib
import importlib.util
import sys
from collections.abc import Callable
from dataclasses import dataclass
from types import ModuleType
from typing import NoReturn

from ..cleaning import run_all as cleaning
from ..ingestion import run_all as ingestion
from ..models import run_all as models
from ..robustness import run_all as robustness
from ..visualizations import run_all as visualizations
from . import topics


@dataclass(frozen=True, slots=True)
class _Stage:
    summary: str
    topics: tuple[str, ...]
    run_all: Callable[[str | None], object]


_STAGES = {
    "ingest": _Stage(
        "download each source's raw data",
        tuple(ingestion._SOURCES),
        lambda only: ingestion.run_all(only),
    ),
    "clean": _Stage(
        "clean the raw data into each topic's tables",
        tuple(cleaning._TOPICS),
        lambda only: cleaning.run_all(only),
    ),
    "model": _Stage(
        "run the models over the cleaned tables",
        tuple(models._RUNS),
        lambda only: models.run_all(only),
    ),
    "robustness": _Stage(
        "run the robustness checks over the model tables",
        tuple(robustness._CHECK_NAMES),
        lambda only: robustness.run_all(only),
    ),
    "visualize": _Stage(
        "redraw the reports from the saved tables",
        tuple(visualizations._REPORTS),
        lambda only: visualizations.run_all(only),
    ),
}


# The stages ``all`` runs, in order. None of them downloads.
_ALL_STAGES = ("clean", "model", "robustness", "visualize")

# The stages ``thesis`` runs for the thesis topic alone, the download included.
_THESIS_STAGES = ("ingest", *_ALL_STAGES)
_THESIS_TOPIC = "thesis_construction"


def _find_module(name: str) -> ModuleType | None:
    """The module ``name`` under ``topics``, or None when there is none."""
    full_name = f"{topics.__name__}.{name.replace('-', '_')}"
    if importlib.util.find_spec(full_name) is None:
        return None
    return importlib.import_module(full_name)


def _add_stage_debug(parser: argparse.ArgumentParser) -> None:
    # SUPPRESS keeps this from overwriting a --debug given before the stage.
    parser.add_argument(
        "--debug",
        action="store_true",
        default=argparse.SUPPRESS,
        help="show the traceback of a failure",
    )


def _build_parser(
    *, add_help: bool
) -> tuple[argparse.ArgumentParser, dict[str, argparse.ArgumentParser]]:
    """The command's parser and each stage's subparser, holding no topic options.

    Without ``add_help`` the parser also tolerates a missing stage, for the first look at the
    command line that decides which topic options to add.
    """
    parser = argparse.ArgumentParser(
        prog="airline-research",
        description="Run the airline research pipeline",
        add_help=add_help,
        allow_abbrev=False,
    )
    parser.add_argument("--debug", action="store_true", help="show the traceback of a failure")
    subparsers = parser.add_subparsers(dest="stage", metavar="stage", required=add_help)
    stage_parsers = {}
    for name, stage in _STAGES.items():
        stage_parser = subparsers.add_parser(
            name,
            help=stage.summary,
            description=stage.summary,
            add_help=add_help,
            allow_abbrev=False,
        )
        stage_parser.add_argument("--only", choices=stage.topics, help="run only this topic")
        _add_stage_debug(stage_parser)
        stage_parsers[name] = stage_parser
    summary = f"run {', '.join(_ALL_STAGES)} in order, stopping at the first failure"
    all_parser = subparsers.add_parser(
        "all", help=summary, description=summary, add_help=add_help, allow_abbrev=False
    )
    all_parser.set_defaults(only=None)
    _add_stage_debug(all_parser)
    stage_parsers["all"] = all_parser
    summary = f"download the thesis data, then {', '.join(_ALL_STAGES)} the thesis topic"
    thesis_parser = subparsers.add_parser(
        "thesis", help=summary, description=summary, add_help=add_help, allow_abbrev=False
    )
    thesis_parser.set_defaults(only=None)
    _add_stage_debug(thesis_parser)
    stage_parsers["thesis"] = thesis_parser
    return parser, stage_parsers


def _takes_flag(module_name: str, flag: str) -> bool:
    module = _find_module(module_name)
    if module is None:
        return False
    probe = argparse.ArgumentParser(add_help=False)
    module.add_arguments(probe)
    return flag in probe._option_string_actions


def _reject(parser: argparse.ArgumentParser, stage_name: str, unknown: list[str]) -> NoReturn:
    """Exit on unknown arguments, naming the ``--only`` a topic's option needs."""
    stage = _STAGES.get(stage_name)
    for token in unknown:
        if not token.startswith("-"):
            continue
        flag = token.split("=", 1)[0]
        needed = [
            topic
            for topic in (stage.topics if stage else ())
            if _takes_flag(f"{stage_name}_{topic}", flag)
        ]
        if needed:
            parser.error(f"{flag} needs {' or '.join(f'--only {topic}' for topic in needed)}")
    parser.error(f"unrecognized arguments: {' '.join(unknown)}")


def main(argv: list[str] | None = None) -> None:
    """Run one stage, one topic of it, ``all`` the stages or the ``thesis``, from the command line.

    A failure exits non-zero with a one-line message, or propagates with ``--debug``.
    """
    argv = sys.argv[1:] if argv is None else argv
    first_look, _ = _build_parser(add_help=False)[0].parse_known_args(argv)
    parser, stage_parsers = _build_parser(add_help=True)
    shared = topic = None
    if first_look.stage is not None:
        shared = _find_module(first_look.stage)
        if first_look.only is not None:
            topic = _find_module(f"{first_look.stage}_{first_look.only}")
        for module in (shared, topic):
            if module is not None:
                module.add_arguments(stage_parsers[first_look.stage])
    args, unknown = parser.parse_known_args(argv)
    if unknown:
        _reject(stage_parsers[args.stage], args.stage, unknown)

    if args.stage == "all":
        for stage_name in _ALL_STAGES:
            main([stage_name, "--debug"] if args.debug else [stage_name])
        return
    if args.stage == "thesis":
        for stage_name in _THESIS_STAGES:
            command = [stage_name, "--only", _THESIS_TOPIC]
            main([*command, "--debug"] if args.debug else command)
        return

    module = topic or shared
    try:
        if module is None:
            _STAGES[args.stage].run_all(args.only)
        else:
            module.run(args)
    except Exception as error:
        if args.debug:
            raise
        raise SystemExit(f"{type(error).__name__}: {' '.join(str(error).split())}") from None
