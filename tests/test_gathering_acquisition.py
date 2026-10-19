"""Raw-source recipe selection uses injected downloaders without network I/O."""

import io
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import pytest
import requests

from airline_research.gathering import cache
from airline_research.gathering.acquisition import (
    FormArchiveRecipe,
    RawSourceDependencies,
    acquire_raw_source,
)


@dataclass(slots=True, kw_only=True)
class RecordingDownloads:
    calls: list[tuple[object, ...]] = field(default_factory=list)

    def db1b(
        self,
        session: requests.Session,
        destination: Path,
        *,
        year: int,
        quarter: int,
        force: bool,
    ) -> str:
        self.calls.append(
            ("db1b", destination, year, quarter, force, session.headers["User-Agent"])
        )
        return "downloaded"

    def t100(self, session: requests.Session, directory: Path, year: int) -> None:
        self.calls.append(("t100", directory, year, session.headers["User-Agent"]))

    def marketing(
        self, session: requests.Session, directory: Path, year: int, month: int
    ) -> None:
        self.calls.append(
            ("marketing", directory, year, month, session.headers["User-Agent"])
        )

    def master(self, destination: Path, *, refresh: bool) -> str:
        self.calls.append(("master", destination, refresh))
        return "downloaded"

    def form(
        self,
        session: requests.Session,
        key: str,
        destination: Path,
        *,
        year: int,
        month: int | None,
        force: bool,
    ) -> str:
        self.calls.append(
            (
                "form",
                key,
                destination,
                year,
                month,
                force,
                session.headers["User-Agent"],
            )
        )
        return "downloaded"


@dataclass(slots=True, kw_only=True, frozen=True)
class FalsyFetcher:
    archive: bytes

    def __len__(self) -> int:
        return 0

    def __call__(self, destination: Path) -> None:
        destination.write_bytes(self.archive)


class TestRawSourceAcquisition:
    recipes = (
        FormArchiveRecipe(
            key="t100", filename="T100_Domestic_Segment_{year}.zip", monthly=False
        ),
        FormArchiveRecipe(
            key="on_time",
            filename="Marketing_Carrier_On_Time_Full_{year}_{month}.zip",
            monthly=True,
        ),
        FormArchiveRecipe(key="p12", filename="Schedule_P12_{year}.zip", monthly=False),
    )
    user_agent = "EconResearch-ParquetGathering/1.0 (BTS public data)"

    @pytest.fixture
    def downloads(self) -> RecordingDownloads:
        return RecordingDownloads()

    def dependencies(self, downloads: RecordingDownloads) -> RawSourceDependencies:
        return RawSourceDependencies(
            open_session=requests.Session,
            db1b=downloads.db1b,
            t100=downloads.t100,
            marketing=downloads.marketing,
            master=downloads.master,
            form=downloads.form,
            form_recipes=self.recipes,
        )

    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            pytest.param("DB1BMarket_2022Q3.zip", ("db1b", 2022, 3, True), id="db1b"),
            pytest.param(
                "T100_Domestic_Segment_2022.zip",
                ("t100", 2022),
                id="t100-precedes-form",
            ),
            pytest.param(
                "Marketing_Carrier_On_Time_2022_7.zip",
                ("marketing", 2022, 7),
                id="marketing",
            ),
            pytest.param("bts_master_coordinate.zip", ("master", True), id="master"),
            pytest.param(
                "Marketing_Carrier_On_Time_Full_2022_7.zip",
                ("form", "on_time", 2022, 7, True),
                id="monthly-form",
            ),
            pytest.param(
                "Schedule_P12_2022.zip",
                ("form", "p12", 2022, None, True),
                id="annual-form",
            ),
        ],
    )
    def test_dispatches_official_recipe(
        self,
        tmp_path: Path,
        downloads: RecordingDownloads,
        name: str,
        expected: tuple[object, ...],
    ) -> None:
        logical = tmp_path / name
        destination = tmp_path / "work" / name

        acquire_raw_source(logical, destination, self.dependencies(downloads))

        call = downloads.calls[0]
        assert call[0] == expected[0]
        if expected[0] == "db1b":
            assert call == ("db1b", destination, *expected[1:], self.user_agent)
        if expected[0] == "t100":
            assert call == ("t100", destination.parent, expected[1], self.user_agent)
        if expected[0] == "marketing":
            assert call == (
                "marketing",
                destination.parent,
                *expected[1:],
                self.user_agent,
            )
        if expected[0] == "master":
            assert call == ("master", destination, expected[1])
        if expected[0] == "form":
            assert call == (
                "form",
                expected[1],
                destination,
                *expected[2:],
                self.user_agent,
            )
        assert len(downloads.calls) == 1

    def test_unknown_recipe_raises_without_downloading(
        self,
        tmp_path: Path,
        downloads: RecordingDownloads,
    ) -> None:
        logical = tmp_path / "unknown.zip"

        with pytest.raises(FileNotFoundError, match="No official download recipe"):
            acquire_raw_source(
                logical,
                tmp_path / "work" / logical.name,
                self.dependencies(downloads),
            )

        assert downloads.calls == []

    def test_explicit_falsy_fetcher_is_honored(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        root = tmp_path.resolve()
        monkeypatch.setattr(cache, "ROOT", root)
        monkeypatch.setattr(cache, "RAW_ROOT", root / "data/raw")
        monkeypatch.setattr(cache, "CACHE_ROOT", root / "data/parquet")
        monkeypatch.setattr(cache, "RESERVE", 0)
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr("table.csv", "CODE\n001\n")
        logical = root / "data/raw/db1b/DB1BMarket_2022Q3.zip"

        generation, manifest = cache.ensure(
            logical,
            fetch=FalsyFetcher(archive=stream.getvalue()),
        )

        assert generation.is_dir()
        assert manifest["source_path"] == "data/raw/db1b/DB1BMarket_2022Q3.zip"
