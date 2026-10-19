"""Injected source conversion publishes under its project root."""

import os
import threading
import zipfile
from dataclasses import dataclass, replace
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
import pytest

from airline_research.gathering import cache, store, summaries
from airline_research.gathering.domain import GatheringPaths
from airline_research.gathering.services import LeaseLifecycle, SourcePathService
from airline_research.gathering.source_adapter import (
    GatheringSourceStore,
    gathering_source_store_with_services,
)
from airline_research.shared_io.domain import TableReaderOptions
from airline_research.shared_io.services import (
    discover_source_files,
    read_source_table_chunks,
)


@dataclass(slots=True, kw_only=True, frozen=True)
class ConversionCase:
    services: cache.SourceBuildServices
    source: Path


@dataclass(slots=True, kw_only=True, frozen=True)
class MissingSourceCase:
    services: cache.SourceBuildServices
    warm_services: cache.SourceBuildServices
    source: Path


@dataclass(slots=True, kw_only=True, frozen=True)
class WarmViewCase:
    services: cache.SourceBuildServices
    source: Path
    expected: tuple[pd.DataFrame, ...]
    view: Path


@dataclass(slots=True, kw_only=True, frozen=True)
class SharedReaderCase:
    adapter: GatheringSourceStore
    source: Path
    raw_root: Path
    selected: tuple[Path, ...]
    first: tuple[pd.DataFrame, ...]
    options: TableReaderOptions


@dataclass(slots=True, kw_only=True, frozen=True)
class SummaryCase:
    services: summaries.SummaryServices
    source: Path
    expected: pd.DataFrame
    view: Path


class TestSourceConversionServices:
    @pytest.fixture
    def case(self, tmp_path: Path) -> ConversionCase:
        root = tmp_path.joinpath("external-project")
        paths = GatheringPaths(
            root=root,
            raw_root=root.joinpath("data", "raw"),
            cache_root=root.joinpath("data", "parquet"),
        )
        source = paths.raw_root.joinpath("db1b", "DB1BMarket_2021Q1.zip")
        source.parent.mkdir(parents=True)
        with zipfile.ZipFile(source, "w") as archive:
            archive.writestr("records.csv", "CODE,VALUE\n001,2\n002,3\n")

        def read_inventory() -> str:
            return "[]"

        def check_headroom(path: Path, _additional: int) -> None:
            assert path.is_relative_to(paths.cache_root)

        def clock_ns() -> int:
            return 42

        def generation_name() -> str:
            return "generation_" + "a" * 32

        def reject_fetch(_logical: Path, _destination: Path) -> None:
            raise AssertionError("Unexpected source fetch")

        source_paths = SourcePathService(paths=paths, read_inventory=read_inventory)
        lifecycle = LeaseLifecycle(
            state=threading.local(),
            cache_root=paths.cache_root,
            lock_factory=store.file_lock,
            process_id=os.getpid,
        )
        return ConversionCase(
            services=cache.SourceBuildServices(
                paths=source_paths,
                lifecycle=lifecycle,
                generations=cache.generation_store_with_paths(source_paths),
                retention=store.RetentionStore(
                    root=paths.root,
                    cache_root=paths.cache_root,
                    view_budget_default=cache.VIEW_BUDGET,
                    managed=source_paths.managed,
                    resolve_bundle=source_paths.bundle,
                    clock_ns=clock_ns,
                ),
                check_headroom=check_headroom,
                publish=store.publish_generation,
                clock_ns=clock_ns,
                generation_name=generation_name,
                fetch_raw=reject_fetch,
            ),
            source=source,
        )

    def test_external_root_publishes_verified_generation(
        self, case: ConversionCase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        original = case.source.read_bytes()

        generation, manifest = cache.convert_with_services(case.services, case.source)

        assert generation.is_relative_to(case.services.paths.paths.cache_root)
        assert manifest["source_path"] == "data/raw/db1b/DB1BMarket_2021Q1.zip"
        assert manifest["created_ns"] == 42
        assert case.source.read_bytes() == original
        assert case.services.generations.existing(case.source) is not None
        assert (
            case.services.generations.validate(
                case.source, generation.name, verify=True
            )
            is not None
        )
        assert pq.read_table(generation.joinpath("member_000.parquet"))[
            "CODE"
        ].to_pylist() == ["001", "002"]
        assert (
            store.read_operation_records(
                case.services.paths.paths.cache_root.joinpath("operations.json")
            )["source"]["last_finished_ns"]
            == 42
        )

    def test_external_root_admits_local_source_once(self, case: ConversionCase) -> None:
        first = cache.ensure_with_services(case.services, case.source)
        second = cache.ensure_with_services(case.services, case.source)

        assert second == first
        assert first[0].is_relative_to(case.services.paths.paths.cache_root)
        assert case.source.exists()

    @pytest.fixture
    def missing_case(self, case: ConversionCase) -> MissingSourceCase:
        payload = case.source.read_bytes()
        case.source.unlink()

        def fetch_source(logical: Path, destination: Path) -> None:
            assert logical == case.source
            destination.write_bytes(payload)

        def reject_fetch(_logical: Path, _destination: Path) -> None:
            raise AssertionError("Warm source unexpectedly fetched")

        return MissingSourceCase(
            services=replace(case.services, fetch_raw=fetch_source),
            warm_services=replace(case.services, fetch_raw=reject_fetch),
            source=case.source,
        )

    def test_external_root_fetches_once_then_reuses_offline(
        self, missing_case: MissingSourceCase
    ) -> None:
        first = cache.ensure_with_services(missing_case.services, missing_case.source)
        second = cache.ensure_with_services(
            missing_case.warm_services, missing_case.source
        )

        assert second == first
        assert first[1]["logical_source_sha256"] is None
        assert not missing_case.source.exists()

    def test_external_root_failed_refresh_keeps_current(
        self, case: ConversionCase
    ) -> None:
        generation, _ = cache.ensure_with_services(case.services, case.source)

        with pytest.raises(AssertionError, match="Unexpected source fetch"):
            cache.ensure_with_services(case.services, case.source, force=True)

        assert cache.ensure_with_services(case.services, case.source)[0] == generation

    @pytest.fixture
    def warm_view(self, case: ConversionCase) -> WarmViewCase:
        expected = tuple(
            cache.read_chunks_with_services(case.services, case.source, chunksize=1)
        )
        generation, _ = cache.ensure_with_services(case.services, case.source)
        view = next(generation.glob("view_*"))
        case.source.unlink()
        return WarmViewCase(
            services=case.services,
            source=case.source,
            expected=expected,
            view=view,
        )

    @pytest.fixture
    def warm_no_csv(
        self, warm_view: WarmViewCase, monkeypatch: pytest.MonkeyPatch
    ) -> WarmViewCase:
        def reject_csv(*_args: object, **_kwargs: object) -> None:
            raise AssertionError("Warm view parsed CSV")

        monkeypatch.setattr(pd, "read_csv", reject_csv)
        return warm_view

    def test_external_root_warm_view_needs_no_zip_or_csv(
        self, warm_no_csv: WarmViewCase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)

        actual = tuple(
            cache.read_chunks_with_services(
                warm_no_csv.services, warm_no_csv.source, chunksize=1
            )
        )

        assert warm_no_csv.view.is_relative_to(
            warm_no_csv.services.paths.paths.cache_root
        )
        assert cache.columns_with_services(
            warm_no_csv.services, warm_no_csv.source
        ) == [
            "CODE",
            "VALUE",
        ]
        assert len(actual) == len(warm_no_csv.expected)
        for current, expected in zip(actual, warm_no_csv.expected, strict=True):
            pd.testing.assert_frame_equal(current, expected, check_exact=True)
        assert (
            store.read_operation_records(
                warm_no_csv.services.paths.paths.cache_root.joinpath("operations.json")
            )["view"]["last_finished_ns"]
            == 42
        )

    @pytest.fixture
    def corrupt_view(self, warm_view: WarmViewCase) -> WarmViewCase:
        warm_view.view.joinpath("part_00000.parquet").write_bytes(b"broken")
        return warm_view

    def test_external_root_rebuilds_corrupt_view_offline(
        self, corrupt_view: WarmViewCase
    ) -> None:
        actual = tuple(
            cache.read_chunks_with_services(
                corrupt_view.services, corrupt_view.source, chunksize=1
            )
        )

        assert len(actual) == len(corrupt_view.expected)
        for current, expected in zip(actual, corrupt_view.expected, strict=True):
            pd.testing.assert_frame_equal(current, expected, check_exact=True)

    @pytest.fixture
    def shared_reader_case(
        self, case: ConversionCase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> SharedReaderCase:
        monkeypatch.chdir(tmp_path)
        adapter = gathering_source_store_with_services(case.services)
        raw_root = case.services.paths.paths.raw_root
        options = TableReaderOptions()
        selected = tuple(
            discover_source_files(
                [raw_root], label="source", store=adapter, options=options
            )
        )
        first = tuple(
            read_source_table_chunks(
                selected[0], wanted_columns={"CODE"}, chunksize=1, store=adapter
            )
        )
        case.source.unlink()
        return SharedReaderCase(
            adapter=adapter,
            source=case.source,
            raw_root=raw_root,
            selected=selected,
            first=first,
            options=options,
        )

    def test_shared_reader_uses_one_external_root_for_discovery_and_reads(
        self, shared_reader_case: SharedReaderCase
    ) -> None:
        retained = discover_source_files(
            [shared_reader_case.raw_root],
            label="source",
            store=shared_reader_case.adapter,
            options=shared_reader_case.options,
        )
        second = tuple(
            read_source_table_chunks(
                retained[0],
                wanted_columns={"CODE"},
                chunksize=1,
                store=shared_reader_case.adapter,
            )
        )

        assert (
            shared_reader_case.selected
            == tuple(retained)
            == (shared_reader_case.source,)
        )
        assert len(shared_reader_case.first) == len(second) == 2
        for current, expected in zip(second, shared_reader_case.first, strict=True):
            pd.testing.assert_frame_equal(current, expected, check_exact=True)

    @pytest.fixture
    def warm_summary(self, case: ConversionCase) -> SummaryCase:
        def code_hash() -> str:
            return "external-code"

        services = summaries.SummaryServices(
            source=case.services,
            code_hash=code_hash,
            reader_identity=cache._reader_identity,
        )

        def build() -> pd.DataFrame:
            return pd.DataFrame({"CODE": ["001", "002"]})

        expected = summaries.prepared_with_services(
            services, case.source, "external-summary", {"mode": "exact"}, build
        )
        assert isinstance(expected, pd.DataFrame)
        generation, _ = cache.ensure_with_services(case.services, case.source)
        view = next(generation.glob("view_*"))
        case.source.unlink()
        return SummaryCase(
            services=services,
            source=case.source,
            expected=expected,
            view=view,
        )

    def test_external_root_reuses_summary_offline(
        self, warm_summary: SummaryCase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)

        def reject_build() -> pd.DataFrame:
            raise AssertionError("Warm summary unexpectedly rebuilt")

        actual = summaries.prepared_with_services(
            warm_summary.services,
            warm_summary.source,
            "external-summary",
            {"mode": "exact"},
            reject_build,
        )

        assert isinstance(actual, pd.DataFrame)
        pd.testing.assert_frame_equal(actual, warm_summary.expected, check_exact=True)
        assert warm_summary.view.is_relative_to(
            warm_summary.services.source.paths.paths.cache_root
        )
