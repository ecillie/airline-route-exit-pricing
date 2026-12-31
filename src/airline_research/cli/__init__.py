"""The ``airline-research`` command: one subcommand per stage, ``all`` and ``thesis``."""

import argparse
import importlib
import importlib.util
import logging
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from types import ModuleType
from typing import Any, NoReturn

from ..cleaning import run_all as cleaning
from ..cleaning.source_tables import SOURCES
from ..ingestion import run_all as ingestion
from ..models import run_all as models
from ..robustness import run_all as robustness
from ..util import log
from ..util.paths import raw_dir
from ..visualizations import run_all as visualizations
from . import topics

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class _Stage:
    summary: str
    service: str
    topics: tuple[str, ...]
    run_all: Callable[[str | None], object]


_STAGES = {
    "ingest": _Stage(
        "download each source's raw data",
        "ingestion",
        tuple(ingestion._SOURCES),
        lambda only: ingestion.run_all(only),
    ),
    "clean": _Stage(
        "clean the raw data into each topic's tables",
        "cleaning",
        (*cleaning._TOPICS, *SOURCES),
        lambda only: cleaning.run_all(only),
    ),
    "model": _Stage(
        "run the models over the cleaned tables",
        "modelling",
        tuple(models._RUNS),
        lambda only: models.run_all(only),
    ),
    "robustness": _Stage(
        "run the robustness checks over the model tables",
        "robustness",
        tuple(robustness._CHECK_NAMES),
        lambda only: robustness.run_all(only),
    ),
    "visualize": _Stage(
        "redraw the reports from the saved tables",
        "visualization",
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


class _Parser(argparse.ArgumentParser):
    """A parser that also files the command lines it rejects.

    ``argv`` is the command line being parsed and ``service`` the stage's, when the parser is
    one stage's. argparse builds subparsers of the same class, so each takes both.
    """

    def __init__(
        self, *args: Any, argv: list[str], service: str | None = None, **kwargs: Any
    ) -> None:
        super().__init__(*args, **kwargs)
        self._argv = argv
        self._service = service

    def error(self, message: str) -> NoReturn:
        log.configure()
        # argparse shows the message on the terminal.
        extra: dict[str, object] = {"arguments": self._argv, "file_only": True}
        if self._service is not None:
            extra["service"] = self._service
        logger.error(message, extra=extra)
        super().error(message)


def _add_stage_debug(parser: argparse.ArgumentParser) -> None:
    # SUPPRESS keeps this from overwriting a --debug given before the stage.
    parser.add_argument(
        "--debug",
        action="store_true",
        default=argparse.SUPPRESS,
        help="show the traceback of a failure",
    )


def _add_local_only(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--local-only",
        action="store_true",
        help="read every raw source from the raw-data folder, without the Databricks volume",
    )


def _build_parser(
    argv: list[str], *, add_help: bool
) -> tuple[argparse.ArgumentParser, dict[str, argparse.ArgumentParser]]:
    """The command's parser and each stage's subparser, holding no topic options.

    Without ``add_help`` the parser also tolerates a missing stage, for the first look at the
    command line that decides which topic options to add.
    """
    parser = _Parser(
        argv=argv,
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
            argv=argv,
            service=stage.service,
        )
        stage_parser.add_argument("--only", choices=stage.topics, help="run only this topic")
        if name == "clean":
            _add_local_only(stage_parser)
            # Read by topics/clean.py for --local-only.
            stage_parser.set_defaults(raw_folder=raw_dir())
        _add_stage_debug(stage_parser)
        stage_parsers[name] = stage_parser
    summary = f"run {', '.join(_ALL_STAGES)} in order, stopping at the first failure"
    all_parser = subparsers.add_parser(
        "all",
        help=summary,
        description=summary,
        add_help=add_help,
        allow_abbrev=False,
        argv=argv,
    )
    all_parser.set_defaults(only=None)
    _add_local_only(all_parser)
    _add_stage_debug(all_parser)
    stage_parsers["all"] = all_parser
    summary = f"download the thesis data, then {', '.join(_ALL_STAGES)} the thesis topic"
    thesis_parser = subparsers.add_parser(
        "thesis",
        help=summary,
        description=summary,
        add_help=add_help,
        allow_abbrev=False,
        argv=argv,
    )
    thesis_parser.set_defaults(only=None)
    thesis_parser.add_argument(
        "--local-only",
        action="store_true",
        help="keep the data local, without the Databricks volume",
    )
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


def _run_stage(args: argparse.Namespace, module: ModuleType | None) -> None:
    """Run the parsed stage, logging its start and how it ended."""
    stage = _STAGES[args.stage]
    with log.log_context(service=stage.service, service_type=args.only):
        started = time.perf_counter()
        logger.info("started")
        try:
            if module is not None:
                module.run(args)
            # For a ``clean`` without its topic module; topics/clean.py normally handles it.
            elif args.stage == "clean" and args.local_only:
                cleaning.run_all(args.only, raw_folder=raw_dir())
            else:
                stage.run_all(args.only)
        # A topic's parser.error and an interrupt end the command too.
        except BaseException:
            duration = time.perf_counter() - started
            # main or Python reports the failure on the terminal.
            logger.exception("failed", extra={"duration_seconds": duration, "file_only": True})
            raise
        logger.info("finished", extra={"duration_seconds": time.perf_counter() - started})


def main(argv: list[str] | None = None) -> None:
    """Run one stage, one topic of it, ``all`` the stages or the ``thesis``, from the command line.

    A failure exits non-zero with a one-line message, or propagates with ``--debug``.
    """
    argv = sys.argv[1:] if argv is None else argv
    first_look, _ = _build_parser(argv, add_help=False)[0].parse_known_args(argv)
    parser, stage_parsers = _build_parser(argv, add_help=True)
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
    log.configure(debug=args.debug)

    if args.stage == "all":
        for stage_name in _ALL_STAGES:
            command = [stage_name]
            if stage_name == "clean" and args.local_only:
                command.append("--local-only")
            main([*command, "--debug"] if args.debug else command)
        return
    if args.stage == "thesis":
        for stage_name in _THESIS_STAGES:
            command = [stage_name, "--only", _THESIS_TOPIC]
            if stage_name in ("ingest", "clean") and args.local_only:
                command.append("--local-only")
            main([*command, "--debug"] if args.debug else command)
        return

    try:
        _run_stage(args, topic or shared)
    except Exception as error:
        if args.debug:
            raise
        raise SystemExit(f"{type(error).__name__}: {' '.join(str(error).split())}") from None
