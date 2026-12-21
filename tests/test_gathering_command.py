from pathlib import Path
from typing import Any

import pytest

from airline_research.gathering.domain import GatheringAction, GatheringOptions
from airline_research.gathering.policy import GatheringRequestPolicy
from airline_research.gathering.use_cases import (
    GatheringDependencies,
    run_gathering_command,
)

type GatheringCase = tuple[GatheringDependencies, list[tuple[Any, ...]], Path, Path]


@pytest.fixture
def gathering_case(tmp_path: Path) -> GatheringCase:
    first = tmp_path / "data/raw/first.zip"
    second = tmp_path / "data/reference/second.zip"
    calls: list[tuple[Any, ...]] = []

    def registered(directory: Path) -> list[Path]:
        calls.append(("registered", directory))
        return [second, first] if directory.name == "raw" else [first]

    def ensure(path: Path, *, force: bool = False) -> tuple[Path, dict]:
        calls.append(("ensure", path, force))
        return tmp_path / "generation", {"source_path": str(path)}

    def report(*, verify: bool = False) -> dict:
        calls.append(("report", verify))
        return {"checksums_verified": verify}

    def maintain(
        *, budget: int | None = None, clear_views: bool = False, dry_run: bool = True
    ) -> dict:
        calls.append(("maintain", budget, clear_views, dry_run))
        return {"dry_run": dry_run}

    def recover(path: Path, generation: str) -> dict:
        calls.append(("recover", path, generation))
        return {"generation": generation}

    def display_storage(value: dict) -> None:
        calls.append(("display_storage", value))

    def display_progress(index: int, total: int, source: Path) -> None:
        calls.append(("display_progress", index, total, source))

    def display_source(generation: Path, manifest: dict) -> None:
        calls.append(("display_source", generation, manifest))

    dependencies = GatheringDependencies(
        root=tmp_path,
        registered=registered,
        ensure=ensure,
        report=report,
        maintain=maintain,
        recover=recover,
        display_storage=display_storage,
        display_progress=display_progress,
        display_source=display_source,
    )
    return dependencies, calls, first, second


@pytest.mark.parametrize(
    "force",
    [pytest.param(False, id="cached"), pytest.param(True, id="refresh")],
)
def test_default_gathering_deduplicates_and_orders_sources(
    gathering_case: GatheringCase, force: bool
) -> None:
    dependencies, calls, first, second = gathering_case
    assert run_gathering_command(GatheringOptions(force=force), dependencies) is None
    assert [call[1] for call in calls if call[0] == "ensure"] == [first, second]
    assert [call[2] for call in calls if call[0] == "ensure"] == [force, force]
    assert [call[1:3] for call in calls if call[0] == "display_progress"] == [
        (1, 2),
        (2, 2),
    ]


def test_maintenance_is_dry_run_unless_apply_is_selected(gathering_case: GatheringCase) -> None:
    dependencies, calls, _, _ = gathering_case
    options = GatheringOptions(maintain=True, clear_views=True, view_budget_mib=16)
    assert options.action == GatheringAction.MAINTAIN
    assert run_gathering_command(options, dependencies) is None
    assert calls == [
        ("maintain", 16 * 1024**2, True, True),
        ("display_storage", {"dry_run": True}),
    ]


@pytest.mark.parametrize(
    ("options", "message"),
    [
        pytest.param(
            GatheringOptions(force=True, storage_report=True),
            "--force is only valid when gathering sources",
            id="force-report",
        ),
        pytest.param(
            GatheringOptions(verify=True),
            "--verify requires --storage-report",
            id="verify-alone",
        ),
        pytest.param(
            GatheringOptions(apply=True),
            "--apply, --clear-views and --view-budget-mib require --maintain",
            id="apply-alone",
        ),
        pytest.param(
            GatheringOptions(maintain=True, view_budget_mib=-1),
            "--view-budget-mib must be nonnegative",
            id="negative-budget",
        ),
    ],
)
def test_gathering_request_policy(options: GatheringOptions, message: str) -> None:
    violation = GatheringRequestPolicy(options=options).find_violation()
    assert violation is not None
    assert str(violation) == message
