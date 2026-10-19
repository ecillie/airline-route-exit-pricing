"""Realistic source/parser parity, fallback, publication and corruption checks."""

import io
import os
import zipfile
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from airline_research.gathering import cache
from build_airport_locations import read_input_chunks


@dataclass(slots=True, kw_only=True, frozen=True)
class GatheringScenario:
    root: Path
    source: Path
    csv: bytes


def create_gathering_scenario(root: Path) -> GatheringScenario:
    source = root.joinpath("data/raw/db1b/DB1BMarket_2021Q1.zip")
    source.parent.mkdir(parents=True)
    csv = (
        b"CODE,NUMBER,FARE,NAME,EMPTY\n"
        b'001,1,0.2625033196997355,"a,b",\n'
        b'002,2,123.45678901234567,"line\nbreak",NA\n'
        b"X03,3.5,0.10000000000000001,plain,\n"
        b"004,,1e-17,NaN,\n"
    )
    write_source_zip(source, csv)
    return GatheringScenario(root=root, source=source, csv=csv)


def write_source_zip(path: Path, csv: bytes) -> None:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("records.csv", csv)


def assert_frames_equal(
    actual: list[pd.DataFrame], expected: list[pd.DataFrame]
) -> None:
    assert len(actual) == len(expected)
    for left, right in zip(actual, expected, strict=True):
        pd.testing.assert_frame_equal(left, right, check_exact=True)


class TestGathering:
    @pytest.fixture
    def gathering_scenario(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> GatheringScenario:
        case = create_gathering_scenario(tmp_path.resolve())
        monkeypatch.setattr(cache, "ROOT", case.root)
        monkeypatch.setattr(cache, "RAW_ROOT", case.root.joinpath("data/raw"))
        monkeypatch.setattr(cache, "CACHE_ROOT", case.root.joinpath("data/parquet"))
        monkeypatch.setattr(cache, "RESERVE", 0)
        return case

    def test_whole_and_chunked_inference_remain_distinct_and_exact(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        for chunksize in [None, 2, 3]:
            expected = pd.read_csv(
                io.BytesIO(gathering_scenario.csv),
                chunksize=chunksize,
                low_memory=False,
            )
            expected = [expected] if chunksize is None else list(expected)
            assert_frames_equal(
                list(cache.read_chunks(gathering_scenario.source, chunksize=chunksize)),
                expected,
            )
            gathering_scenario.source.unlink(missing_ok=True)
            with (
                patch(
                    "requests.sessions.Session.request",
                    side_effect=AssertionError("network"),
                ),
                patch.object(pd, "read_csv", side_effect=AssertionError("CSV")),
            ):
                assert_frames_equal(
                    list(
                        cache.read_chunks(
                            gathering_scenario.source, chunksize=chunksize
                        )
                    ),
                    expected,
                )

    def test_missing_source_downloaded_once_then_offline(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        gathering_scenario.source.unlink()

        def write_fetched_zip(logical: Path, output: Path) -> None:
            write_source_zip(output, gathering_scenario.csv)

        with patch.object(cache, "_fetch", side_effect=write_fetched_zip) as fetch:
            first = list(cache.read_chunks(gathering_scenario.source, chunksize=2))
            second = list(cache.read_chunks(gathering_scenario.source, chunksize=2))
            assert fetch.call_count == 1
        assert not gathering_scenario.source.exists()
        assert_frames_equal(first, second)

    def test_failed_download_does_not_publish_or_remove_existing_generation(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        generation, _ = cache.ensure(gathering_scenario.source)
        with pytest.raises(RuntimeError):
            cache.ensure(
                gathering_scenario.source,
                force=True,
                fetch=Mock(side_effect=RuntimeError("offline")),
            )
        assert cache.ensure(gathering_scenario.source)[0] == generation
        assert gathering_scenario.source.exists()
        assert not list(cache.bundle(gathering_scenario.source).glob(".download_*"))

    def test_corrupt_typed_view_rebuilt_from_source_parquet_without_network(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        expected = list(cache.read_chunks(gathering_scenario.source, chunksize=2))
        gathering_scenario.source.unlink()
        generation, _ = cache.ensure(gathering_scenario.source)
        next(generation.glob("view_*/part_*.parquet")).write_bytes(b"broken")
        with patch(
            "requests.sessions.Session.request", side_effect=AssertionError("network")
        ):
            assert_frames_equal(
                list(cache.read_chunks(gathering_scenario.source, chunksize=2)),
                expected,
            )

    def test_low_space_fails_before_publication_and_preserves_zip(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        with patch.object(cache, "RESERVE", 10**30), pytest.raises(OSError):
            cache.ensure(gathering_scenario.source)
        assert gathering_scenario.source.exists()
        assert (
            not cache.bundle(gathering_scenario.source)
            .joinpath("current.json")
            .exists()
        )

    @pytest.fixture
    def airport_source(
        self, gathering_scenario: GatheringScenario
    ) -> tuple[Path, bytes]:
        csv = b"Year,OriginAirportID,OriginAirportSeqID,Origin\n2021,123,456,AAA\n"
        write_source_zip(gathering_scenario.source, csv)
        return gathering_scenario.source, csv

    def test_airport_reader_retains_original_camel_case_identifiers(
        self, airport_source: tuple[Path, bytes]
    ) -> None:
        source, csv = airport_source
        expected = list(
            pd.read_csv(
                io.BytesIO(csv),
                chunksize=2,
                low_memory=False,
            )
        )
        assert_frames_equal(list(read_input_chunks(source, chunksize=2)), expected)

    def test_valid_parquet_with_changed_timestamp_stays_available_offline(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        expected = list(cache.read_chunks(gathering_scenario.source, chunksize=2))
        generation, manifest = cache.ensure(gathering_scenario.source)
        gathering_scenario.source.unlink()
        file = generation / manifest["members"][0]["file"]
        os.utime(file, ns=(file.stat().st_atime_ns, file.stat().st_mtime_ns + 1000000))
        with patch.object(cache, "_fetch", side_effect=AssertionError("network")):
            assert_frames_equal(
                list(cache.read_chunks(gathering_scenario.source, chunksize=2)),
                expected,
            )
