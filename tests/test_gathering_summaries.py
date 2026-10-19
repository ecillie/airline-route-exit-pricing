"""Exact summaries, dependency isolation and real-process publication failures."""

import multiprocessing
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from multiprocessing.context import SpawnProcess
from multiprocessing.queues import Queue
from multiprocessing.synchronize import Event
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
import pytest

from airline_research.gathering import cache, storage, summaries
from airline_research.route_exits import data as route_exits_data
from airline_research.route_exits.cli import parse_args
from airline_research.ulcc import data as ulcc_data
from tests.test_gathering import (
    GatheringScenario,
    assert_frames_equal,
    create_gathering_scenario,
    write_source_zip,
)


@dataclass(slots=True, kw_only=True, frozen=True)
class FrameBuilder:
    frame: pd.DataFrame

    def __call__(self) -> pd.DataFrame:
        return self.frame


def prepare_summary(
    case: GatheringScenario,
    build: Callable[[], object],
    parameters: Mapping[str, object] | None = None,
    path: Path | None = None,
) -> object:
    return summaries.prepared(
        case.source if path is None else path,
        "test",
        {} if parameters is None else parameters,
        build,
    )


def _worker(root, source, action, ready, release, result):
    cache.ROOT = Path(root)
    cache.RAW_ROOT = cache.ROOT / "data/raw"
    cache.CACHE_ROOT = cache.ROOT / "data/parquet"
    cache.RESERVE = 0
    try:

        def build():
            with (cache.ROOT / "builds.txt").open("a") as stream:
                stream.write("built\n")
            return pd.concat(
                list(cache.read_chunks(source, wanted_columns={"FARE"}, chunksize=2))
            )

        if action == "crash":
            write = summaries._write_value

            def stop(*args):
                value = write(*args)
                ready.set()
                release.wait(20)
                return value

            patch.object(summaries, "_write_value", stop).start()
        value = summaries.prepared(source, "test", {}, build)
        result.put(("ok", len(value)))
    except Exception as exc:
        result.put(("error", repr(exc)))


class TestSummaries:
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

    def test_typed_admission_keeps_summaries_and_falls_back_ephemerally(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        frame = pd.DataFrame({"x": [1]})
        prepare_summary(gathering_scenario, FrameBuilder(frame=frame))
        generation, manifest = cache.ensure(gathering_scenario.source)
        summary = next(generation.glob("view_*"))
        original_source = cache.sha256(generation / manifest["members"][0]["file"])
        expected = list(cache.read_chunks(gathering_scenario.source, chunksize=2))
        typed = next(p for p in generation.glob("view_*") if p != summary)
        budget = storage.tree_bytes(summary) + storage.tree_bytes(typed) - 1
        storage.maintain(budget=budget, dry_run=False)
        assert summary.exists()
        assert not typed.exists()
        assert_frames_equal(
            list(cache.read_chunks(gathering_scenario.source, chunksize=2)), expected
        )
        assert not typed.exists()
        with patch.object(pd, "read_csv", side_effect=AssertionError("raw parse")):
            summaries.assert_exact(
                prepare_summary(
                    gathering_scenario,
                    Mock(side_effect=AssertionError("summary rebuild")),
                ),
                frame,
            )
        assert storage.report()["cache"]["reader_view_bytes"] <= budget
        assert (
            cache.sha256(generation / manifest["members"][0]["file"]) == original_source
        )
        storage.maintain(clear_views=True, dry_run=False)
        assert not list(generation.glob("view_*"))

    def test_summary_admission_evicts_newer_typed_before_old_summary(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        frame = pd.DataFrame({"x": [1]})
        prepare_summary(gathering_scenario, FrameBuilder(frame=frame), {"key": 1})
        generation, _ = cache.ensure(gathering_scenario.source)
        first = next(generation.glob("view_*"))
        prepare_summary(gathering_scenario, FrameBuilder(frame=frame), {"key": 2})
        second = next(p for p in generation.glob("view_*") if p != first)
        list(cache.read_chunks(gathering_scenario.source, chunksize=2))
        typed = next(p for p in generation.glob("view_*") if p not in {first, second})
        os.utime(first, ns=(1, 1))
        os.utime(second, ns=(2, 2))
        os.utime(typed, ns=(3, 3))
        budget = storage.tree_bytes(first) + storage.tree_bytes(second)
        storage.maintain(budget=budget, dry_run=False)
        assert first.exists()
        assert second.exists()
        assert not typed.exists()
        prepare_summary(gathering_scenario, FrameBuilder(frame=frame), {"key": 3})
        assert not first.exists()
        assert second.exists()
        assert storage.report()["cache"]["reader_view_bytes"] <= budget

    def test_pinned_summary_survives_competing_summary_admission(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        frame = pd.DataFrame({"x": [1]})
        prepare_summary(gathering_scenario, FrameBuilder(frame=frame), {"key": 1})
        generation, _ = cache.ensure(gathering_scenario.source)
        first = next(generation.glob("view_*"))
        storage.maintain(budget=storage.tree_bytes(first), dry_run=False)
        lock = generation / ("." + first.name + ".lock")
        with cache._lock(lock, shared=True):
            summaries.assert_exact(
                prepare_summary(
                    gathering_scenario, FrameBuilder(frame=frame), {"key": 2}
                ),
                frame,
            )
            assert list(generation.glob("view_*")) == [first]
        prepare_summary(gathering_scenario, FrameBuilder(frame=frame), {"key": 2})
        assert not first.exists()
        assert len(list(generation.glob("view_*"))) == 1

    def test_exact_periods_indexes_nullable_types_and_distinct_object_nulls(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        frame = pd.DataFrame(
            {
                "object": pd.Series([None, pd.NA, pd.NaT, np.nan, "001"], dtype=object),
                "period": pd.period_range("2021-01", periods=5, freq="M"),
                "nullable": pd.Series([1, pd.NA, 3, 4, 5], dtype="Int64"),
                "float": [0.2625033196997355, np.nan, 1e-17, -0.0, 123.45678901234567],
            }
        )
        frame.index = pd.Index([7, 7, 3, 0, -1], name="original")
        build = Mock(return_value=([frame, frame.iloc[:0]], 91))
        first = prepare_summary(gathering_scenario, build)
        second = prepare_summary(gathering_scenario, build)
        assert build.call_count == 1
        assert isinstance(first, tuple)
        assert isinstance(second, tuple)
        assert second[1] == 91
        assert isinstance(first[0], list)
        assert isinstance(second[0], list)
        for actual, expected in zip(second[0], first[0], strict=True):
            summaries.assert_exact(actual, expected)
        second[0][0].iloc[0, 0] = "user mutation"
        restored = prepare_summary(gathering_scenario, build)
        assert isinstance(restored, tuple)
        assert isinstance(restored[0], list)
        summaries.assert_exact(restored[0][0], frame)

    def test_configuration_code_and_dependency_changes_do_not_reuse(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        build = Mock(return_value=pd.DataFrame({"x": [1]}))
        for parameters in [
            {"fare": 20},
            {"fare": 20.0},
            {"fare": 100},
            {"carriers": None},
            {"carriers": set()},
            {"carriers": {"NK", "F9"}},
        ]:
            prepare_summary(gathering_scenario, build, parameters)
            prepare_summary(gathering_scenario, build, parameters)
        assert build.call_count == 6
        prepare_summary(gathering_scenario, build, {"carriers": {"F9", "NK"}})
        assert build.call_count == 6
        prepare_summary(gathering_scenario, build)
        with patch.object(summaries, "_loaded_code_sha256", return_value="new code"):
            prepare_summary(gathering_scenario, build)
        with patch.object(
            cache, "_reader_identity", return_value={"pandas": "new version"}
        ):
            prepare_summary(gathering_scenario, build)
        assert build.call_count == 9

    def test_revision_invalidates_one_partition_and_all_sources_remain(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        other = gathering_scenario.source.with_name("DB1BMarket_2021Q2.zip")
        write_source_zip(other, gathering_scenario.csv)
        build = Mock(return_value=pd.DataFrame({"x": [1]}))
        prepare_summary(gathering_scenario, build)
        prepare_summary(gathering_scenario, build, path=other)
        original, _ = cache.ensure(gathering_scenario.source)
        stat = gathering_scenario.source.stat()
        write_source_zip(
            gathering_scenario.source,
            gathering_scenario.csv.replace(b"X03", b"X99"),
        )
        os.utime(
            gathering_scenario.source,
            ns=(stat.st_atime_ns, stat.st_mtime_ns),
        )
        prepare_summary(gathering_scenario, build)
        prepare_summary(gathering_scenario, build, path=other)
        assert build.call_count == 3
        assert original.exists()
        assert cache.ensure(gathering_scenario.source)[0] != original

    def test_corruption_rebuilds_and_zero_budget_preserves_source(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        build = Mock(return_value=pd.DataFrame({"x": [1]}))
        prepare_summary(gathering_scenario, build)
        generation, manifest = cache.ensure(gathering_scenario.source)
        source_hash = cache.sha256(generation / manifest["members"][0]["file"])
        gathering_scenario.source.unlink()
        with patch.object(cache, "_fetch", side_effect=AssertionError("network")):
            part = next(generation.glob("view_*/part_*.parquet"))
            part.write_bytes(b"corrupt")
            prepare_summary(gathering_scenario, build)
            assert build.call_count == 2
            plan = storage.maintain(budget=0)
            assert plan["views_removed"]
            assert list(generation.glob("view_*"))
            storage.maintain(budget=0, dry_run=False)
            prepare_summary(gathering_scenario, build)
            prepare_summary(gathering_scenario, build)
            assert build.call_count == 4
        assert not list(generation.glob("view_*"))
        assert cache.sha256(generation / manifest["members"][0]["file"]) == source_hash
        report = storage.report()
        assert report["cache"]["unclassified_bytes"] == 0
        assert report["cache"]["temporary_bytes"] == 0

    def test_unsupported_inputs_and_settings_keep_original_execution(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        build = Mock(return_value=pd.DataFrame({"x": [1]}))
        for parameters in [{"x": object()}, {"x": np.nan}]:
            prepare_summary(gathering_scenario, build, parameters)
            prepare_summary(gathering_scenario, build, parameters)
        custom = gathering_scenario.root.joinpath("custom.csv")
        prepare_summary(gathering_scenario, build, path=custom)
        prepare_summary(gathering_scenario, build, path=custom)
        assert build.call_count == 6
        assert not cache.CACHE_ROOT.exists()

    def test_empty_pieces_and_build_errors_are_not_confused_with_hits(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        build = Mock(return_value=([], 50))
        assert prepare_summary(gathering_scenario, build) == ([], 50)
        assert prepare_summary(gathering_scenario, build) == ([], 50)
        assert build.call_count == 1
        bad = Mock(side_effect=ValueError("original input error"))
        for _ in range(2):
            with pytest.raises(ValueError, match="original input error"):
                prepare_summary(gathering_scenario, bad, {"bad": True})
        assert bad.call_count == 2

    def test_failed_roundtrip_and_low_space_return_original_result(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        frame = pd.DataFrame({"x": [1]})
        build = Mock(return_value=frame)
        cache.ensure(gathering_scenario.source)
        with patch.object(
            summaries, "assert_exact", side_effect=AssertionError("inexact")
        ):
            assert prepare_summary(gathering_scenario, build) is frame
        with patch.object(cache, "_headroom", side_effect=OSError("low space")):
            assert prepare_summary(gathering_scenario, build) is frame
        generation, _ = cache.ensure(gathering_scenario.source)
        assert not list(generation.glob("view_*"))

    def test_summary_intermediates_do_not_displace_unsummarized_typed_inputs(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        frame = pd.DataFrame({"x": [1]})
        prepare_summary(gathering_scenario, FrameBuilder(frame=frame))
        generation, _ = cache.ensure(gathering_scenario.source)
        summary_size = storage.tree_bytes(next(generation.glob("view_*")))
        storage.maintain(clear_views=True, dry_run=False)
        expected = list(cache.read_chunks(gathering_scenario.source, chunksize=2))
        original = next(generation.glob("view_*"))
        budget = storage.tree_bytes(original) + summary_size + 256
        storage.maintain(budget=budget, dry_run=False)

        def producer() -> pd.DataFrame:
            assert [
                len(frame)
                for frame in cache.read_chunks(gathering_scenario.source, chunksize=3)
            ] == [3, 1]
            assert original.exists()
            return frame

        summaries.assert_exact(prepare_summary(gathering_scenario, producer), frame)
        assert original.exists()
        with patch.object(
            pd, "read_csv", side_effect=AssertionError("typed input evicted")
        ):
            assert_frames_equal(
                list(cache.read_chunks(gathering_scenario.source, chunksize=2)),
                expected,
            )
        assert len(list(generation.glob("view_*"))) == 2
        assert storage.report()["cache"]["reader_view_bytes"] <= budget
        with pytest.raises(ValueError, match="producer failure"):
            prepare_summary(
                gathering_scenario,
                Mock(side_effect=ValueError("producer failure")),
                {"bad": True},
            )
        assert getattr(cache._LEASE_STATE, "summary_depth", 0) == 0

    def test_consumer_rediscovers_source_set_and_preserves_validation(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        csv = (
            b"YEAR,QUARTER,ORIGIN,DEST,TKCARRIER,PASSENGERS,MKTFARE,MKTDISTANCE\n"
            b"2021,1,AAA,BBB,NK,2,123.45678901234567,500\n"
        )
        write_source_zip(gathering_scenario.source, csv)
        other = gathering_scenario.source.with_name("DB1BMarket_2021Q2.zip")
        write_source_zip(other, csv)
        first, rows = ulcc_data.load_db1b_aggregated(
            [str(gathering_scenario.source)], None, None, 20, 5000
        )
        combined, double_rows = ulcc_data.load_db1b_aggregated(
            [str(gathering_scenario.source), str(other)], None, None, 20, 5000
        )
        assert double_rows == 2 * rows
        assert (
            combined["sampled_passengers"].iloc[0]
            == 2 * first["sampled_passengers"].iloc[0]
        )
        with patch.object(
            ulcc_data, "_db1b_source_pieces", side_effect=AssertionError("rebuild")
        ):
            again, count = ulcc_data.load_db1b_aggregated(
                [str(gathering_scenario.source)], None, None, 20, 5000
            )
            summaries.assert_exact(again, first)
            assert count == rows
        with pytest.raises(ValueError, match="No usable DB1B"):
            ulcc_data.load_db1b_aggregated(
                [str(gathering_scenario.source)], None, None, 500, 1000
            )
        with pytest.raises(FileNotFoundError, match="overlap"):
            ulcc_data.load_db1b_aggregated(
                [str(gathering_scenario.source)], "2025Q1", "2025Q2", 20, 5000
            )
        write_source_zip(gathering_scenario.source, b"YEAR,QUARTER,FARE\n2021,1,123\n")
        with pytest.raises(ValueError, match="origin"):
            ulcc_data.load_db1b_aggregated(
                [str(gathering_scenario.source)], None, None, 20, 5000
            )

    def test_monthly_threshold_recomputes_after_reusing_service_summary(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        source = gathering_scenario.root.joinpath(
            "data/raw/marketing_on_time/Marketing_Carrier_On_Time_2021_1.zip"
        )
        source.parent.mkdir(parents=True)
        csv = (
            b"YEAR,MONTH,MARKETING_AIRLINE_NETWORK,OPERATING_AIRLINE,ORIGIN,DEST,CANCELLED\n"
            b"2021,1,AA,OH,AAA,BBB,0\n2021,1,AA,OH,BBB,AAA,1\n"
        )
        write_source_zip(source, csv)
        args = parse_args([])
        args.marketing_data = source
        args.min_active_departures = 1
        first, operators, rows = route_exits_data.load_marketing_monthly_routes(args)
        assert first["active"].all()
        args.min_active_departures = 2
        with patch.object(
            route_exits_data,
            "_marketing_source_pieces",
            side_effect=AssertionError("rebuild"),
        ):
            second, detail, count = route_exits_data.load_marketing_monthly_routes(args)
        assert not second["active"].any()
        summaries.assert_exact(detail, operators)
        assert count == rows
        args.directional = True
        directed, _, _ = route_exits_data.load_marketing_monthly_routes(args)
        assert len(directed) == 2

    def test_concurrent_builders_and_sigkill_before_summary_publication(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        context = multiprocessing.get_context("spawn")
        processes: list[SpawnProcess] = []
        handles: list[tuple[Event, Event, Queue]] = []
        try:

            def start(action: str) -> tuple[SpawnProcess, Event, Event, Queue]:
                ready, release, result = (
                    context.Event(),
                    context.Event(),
                    context.Queue(),
                )
                process = context.Process(
                    target=_worker,
                    args=(
                        str(gathering_scenario.root),
                        str(gathering_scenario.source),
                        action,
                        ready,
                        release,
                        result,
                    ),
                )
                processes.append(process)
                handles.append((ready, release, result))
                process.start()
                return process, ready, release, result

            workers = [start("read") for _ in range(3)]
            for process, _, _, result in workers:
                assert result.get(timeout=25) == ("ok", 4)
                process.join(10)
                assert process.exitcode == 0
            assert gathering_scenario.root.joinpath(
                "builds.txt"
            ).read_text().splitlines() == ["built"]
            generation, _ = cache.ensure(gathering_scenario.source)
            protected = {
                p: cache.sha256(p) for p in generation.glob("member_*.parquet")
            }
            storage.maintain(clear_views=True, dry_run=False)
            process, ready, _, _ = start("crash")
            assert ready.wait(20)
            process.kill()
            process.join(10)
            assert not storage.report()["prepared_summaries"]["entries"]
            assert {p: cache.sha256(p) for p in protected} == protected
            assert storage.maintain()["abandoned_removed"]
            storage.maintain(dry_run=False)
            process, _, _, result = start("read")
            assert result.get(timeout=25) == ("ok", 4)
            process.join(10)
            assert process.exitcode == 0
        finally:
            for process in processes:
                if process.is_alive():
                    process.kill()
                process.join(5)
