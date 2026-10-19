"""Keep checkout tests bound to the checkout's maintained package."""

from pathlib import Path

import pytest

import airline_research


def pytest_sessionstart(session: pytest.Session) -> None:
    checkout_package = Path(__file__).resolve().parents[1] / "src/airline_research"
    imported_package = Path(airline_research.__file__).resolve().parent
    if imported_package != checkout_package:
        raise pytest.UsageError(
            "Checkout tests imported airline_research from an installed wheel; "
            "run uv sync --locked before pytest."
        )
