"""Log to the terminal as text and to a dated file as one JSON object per line.

Modules log through ``logging.getLogger(__name__)``. Importing this module gives the package
logger its terminal output, on stderr; ``configure`` adds the file.
"""

import json
import logging
import os
import sys
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path

from . import paths

LOG_DIR_VARIABLE = "AIRLINE_RESEARCH_LOG_DIR"

_RUN_ID = uuid.uuid4().hex
_RECORD_ATTRIBUTES = frozenset(vars(logging.makeLogRecord({}))) | {"message", "asctime"}
# Routing flags passed as ``extra``; the file does not record them.
_ROUTING_ATTRIBUTES = frozenset({"file_only"})
_context: ContextVar[tuple[str | None, str | None]] = ContextVar(
    "log_context", default=(None, None)
)


def _service_of(record: logging.LogRecord) -> tuple[str | None, str | None]:
    """The record's ``service`` and ``service_type``, where ``extra`` wins over the context."""
    service, service_type = _context.get()
    return getattr(record, "service", service), getattr(record, "service_type", service_type)


class _TerminalHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        try:
            # Looked up on each record, so that a redirected stream receives it.
            sys.stderr.write(self.format(record) + "\n")
            sys.stderr.flush()
        except Exception:
            self.handleError(record)


class _TextFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        head = [self.formatTime(record, "%H:%M:%S"), record.levelname]
        if service := "/".join(str(part) for part in _service_of(record) if part):
            head.append(service)
        return f"{' '.join(head)}  {record.getMessage()}"


def _encodable(value: object) -> object:
    try:
        json.dumps(value, default=str, allow_nan=False)
    except (TypeError, ValueError):
        return str(value)
    return value


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        service, service_type = _service_of(record)
        entry = {
            key: _encodable(value)
            for key, value in vars(record).items()
            if key not in _RECORD_ATTRIBUTES | _ROUTING_ATTRIBUTES
        }
        entry |= {
            "time": datetime.fromtimestamp(record.created)
            .astimezone()
            .isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "service": service,
            "service_type": service_type,
            "msg": record.getMessage(),
            "run_id": _RUN_ID,
            "logger": record.name,
            "line": record.lineno,
        }
        if record.exc_info and (error_type := record.exc_info[0]) is not None:
            entry["error_type"] = error_type.__name__
            entry["traceback"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


class _RootHandler(logging.Handler):
    """Stands on the root logger so that ``logging.debug`` and its siblings add no other there.

    The Databricks SDK calls them, and the handler they add would print every package message a
    second time. A handler there also silences Python's fallback, so this one calls it for the
    warnings and errors of other libraries.
    """

    def emit(self, record: logging.LogRecord) -> None:
        ours = record.name == _warnings_logger.name or (
            record.name.partition(".")[0] == _package_logger.name
        )
        if not ours and logging.lastResort is not None:
            logging.lastResort.handle(record)


_package_logger = logging.getLogger(__name__.partition(".")[0])
_warnings_logger = logging.getLogger("py.warnings")
_root_guard = _RootHandler(logging.WARNING)

_terminal = _TerminalHandler(logging.INFO)
_terminal.setFormatter(_TextFormatter())
_terminal.addFilter(lambda record: not getattr(record, "file_only", False))
# The handlers filter, so that the file receives debug records the terminal leaves out.
_package_logger.setLevel(logging.DEBUG)
_package_logger.addHandler(_terminal)

_file: logging.FileHandler | None = None
_file_failed = False


def configure(*, debug: bool = False) -> Path | None:
    """Add the log file and route Python warnings to the log; return the file's path.

    ``debug`` shows debug messages on the terminal until ``reset``. None means the file could
    not be opened; that is warned about once and the terminal output carries on.
    """
    global _file, _file_failed
    if debug:
        _terminal.setLevel(logging.DEBUG)
    logging.root.addHandler(_root_guard)
    logging.captureWarnings(True)
    _warnings_logger.addHandler(_terminal)
    if _file is None and not _file_failed:
        directory = Path(os.environ.get(LOG_DIR_VARIABLE) or paths.default_project_root() / ".logs")
        path = directory / f"airline-research-{datetime.now():%Y-%m-%d}.log"
        try:
            directory.mkdir(parents=True, exist_ok=True)
            _file = logging.FileHandler(path, encoding="utf-8")
        except OSError as error:
            _file_failed = True
            _package_logger.warning("No log file for this run: %s", error)
        else:
            _file.setFormatter(_JsonFormatter())
            _package_logger.addHandler(_file)
            _warnings_logger.addHandler(_file)
    return None if _file is None else Path(_file.baseFilename)


def reset() -> None:
    """Close and remove everything ``configure`` added. For tests."""
    global _file, _file_failed
    logging.root.removeHandler(_root_guard)
    logging.captureWarnings(False)
    _warnings_logger.removeHandler(_terminal)
    if _file is not None:
        _package_logger.removeHandler(_file)
        _warnings_logger.removeHandler(_file)
        _file.close()
    _file = None
    _file_failed = False
    _terminal.setLevel(logging.INFO)


@contextmanager
def log_context(service: str | None = None, service_type: str | None = None) -> Generator[None]:
    """Name the service of every message logged inside; an omitted value is inherited."""
    outer_service, outer_type = _context.get()
    token = _context.set(
        (
            outer_service if service is None else service,
            outer_type if service_type is None else service_type,
        )
    )
    try:
        yield
    finally:
        _context.reset(token)
