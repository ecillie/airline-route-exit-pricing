#!/usr/bin/env python3
"""Compatibility entry point for the modular monthly route-exit pipeline."""

import sys
import zipfile

import requests

from airline_research.ingestion.common.bts import SUPPORTED_SUFFIXES as SUPPORTED_SUFFIXES
from airline_research.ingestion.common.bts import webform_state
from airline_research.models.route_exits import EVENT_COLUMNS as EVENT_COLUMNS
from airline_research.models.route_exits import identify_exit_episodes as identify_exit_episodes
from airline_research.route_exits.cli import build_parser as build_parser
from airline_research.route_exits.cli import main
from airline_research.route_exits.cli import parse_args as parse_args
from airline_research.route_exits.config import *  # noqa: F401,F403
from airline_research.route_exits.data import *  # noqa: F401,F403
from airline_research.route_exits.download import *  # noqa: F401,F403
from airline_research.visualizations.route_exits.reporting import *  # noqa: F401,F403


def hidden_fields(page: str) -> dict[str, str]:
    return webform_state(page, form_name="BTS download form")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        FileNotFoundError,
        ValueError,
        KeyError,
        RuntimeError,
        requests.RequestException,
        zipfile.BadZipFile,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
