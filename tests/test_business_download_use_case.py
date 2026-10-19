"""Behavior tests for the typed business-model collection boundary."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from airline_research.business_model.downloading.domain import (
    DownloadDataset,
    DownloadOptions,
)
from airline_research.business_model.downloading.use_cases import (
    DownloadDependencies,
    run_business_model_collection,
)


@dataclass(slots=True, kw_only=True)
class RecordingCollector:
    calls: list[dict[str, object]] = field(default_factory=list)

    def __call__(
        self,
        *,
        root: Path,
        start_year: int,
        end_year: int,
        datasets: Iterable[str],
        force: bool = False,
    ) -> dict[str, int]:
        self.calls.append(
            {
                "root": root,
                "start_year": start_year,
                "end_year": end_year,
                "datasets": tuple(datasets),
                "force": force,
            }
        )
        return {"downloaded": 1, "reused": 2}


class TestBusinessDownloadUseCase:
    request = DownloadOptions(
        root=Path("fixtures/raw"),
        start_year=2022,
        end_year=2023,
        datasets=(DownloadDataset.T100, DownloadDataset.DB1B),
        force=True,
    )

    def test_passes_typed_request_to_collector(self) -> None:
        collector = RecordingCollector()

        counts = run_business_model_collection(
            self.request, DownloadDependencies(collect=collector)
        )

        assert counts == {"downloaded": 1, "reused": 2}
        assert collector.calls == [
            {
                "root": Path("fixtures/raw"),
                "start_year": 2022,
                "end_year": 2023,
                "datasets": (DownloadDataset.T100, DownloadDataset.DB1B),
                "force": True,
            }
        ]

    def test_invalid_year_range_has_no_side_effect(self) -> None:
        collector = RecordingCollector()
        request = DownloadOptions(start_year=2023, end_year=2022)

        with pytest.raises(ValueError, match="end year must not precede start year"):
            run_business_model_collection(
                request, DownloadDependencies(collect=collector)
            )

        assert collector.calls == []
