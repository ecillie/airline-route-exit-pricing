"""Phase 3 retention and failure scenarios, using isolated real Parquet files."""

import contextlib
import importlib.util
import io
import json
import multiprocessing
import os
import time
import zipfile
from collections.abc import Callable, Generator, Iterator
from dataclasses import dataclass
from multiprocessing.context import SpawnProcess
from multiprocessing.queues import Queue
from multiprocessing.synchronize import Event
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import Mock, patch

import pandas as pd
import pyarrow as pa
import pyarrow.csv as pacsv
import pytest
import requests

import gather_data
from airline_research.bts import stream_response_to_zip
from airline_research.gathering import cache, storage
from tests.test_gathering import (
    GatheringScenario,
    assert_frames_equal,
    create_gathering_scenario,
    write_source_zip,
)


@dataclass(slots=True, kw_only=True, frozen=True)
class WorkerHandle:
    process: SpawnProcess
    ready: Event
    release: Event
    result: Queue


@dataclass(slots=True, kw_only=True, frozen=True)
class PausedReader:
    reader: pacsv.CSVStreamingReader
    ready: Event
    release: Event

    @property
    def schema(self) -> pa.Schema:
        return self.reader.schema

    def __iter__(self) -> Iterator[pa.RecordBatch]:
        for batch in self.reader:
            yield batch
            self.ready.set()
            self.release.wait(20)
            raise RuntimeError("Process should have been killed")


def finish_worker(worker: WorkerHandle) -> object:
    message = worker.result.get(timeout=25)
    worker.process.join(10)
    assert worker.process.exitcode == 0
    assert message[0] == "ok", message
    return message[1]


def kill_worker_after_ready(worker: WorkerHandle) -> None:
    assert worker.ready.wait(15)
    worker.process.kill()
    worker.process.join(10)


def _configure(root):
    cache.ROOT = Path(root)
    cache.RAW_ROOT = cache.ROOT / "data/raw"
    cache.CACHE_ROOT = cache.ROOT / "data/parquet"
    cache.RESERVE = 0


def _worker(root, source, action, ready, release, result):
    _configure(root)

    def copy_source_bytes(output: Path) -> int:
        return output.write_bytes(Path(source).read_bytes())

    try:
        if action == "read":
            frames = list(cache.read_chunks(source, chunksize=2))
            result.put(("ok", [len(f) for f in frames]))
        elif action == "hold":
            reader = cache.read_chunks(source, chunksize=2)
            first = next(reader)
            ready.set()
            if not release.wait(20):
                raise TimeoutError("Reader was not released")
            frames = [first, *reader]
            result.put(("ok", [len(f) for f in frames]))
        elif action == "maintain":
            ready.set()
            storage.maintain(clear_views=True, dry_run=False)
            result.put(("ok", "maintained"))
        elif action == "crash_before_pointer":

            def stop(folder, generation, identity):
                ready.set()
                release.wait(20)
                raise RuntimeError("Process should have been killed")

            patch.object(cache, "_publish", stop).start()
            cache.ensure(
                source,
                force=True,
                fetch=copy_source_bytes,
            )
        elif action == "crash_after_pointer":
            publish = cache._publish

            def stop(folder, generation, identity):
                publish(folder, generation, identity)
                ready.set()
                release.wait(20)
                raise RuntimeError("Process should have been killed")

            patch.object(cache, "_publish", stop).start()
            cache.ensure(
                source,
                force=True,
                fetch=copy_source_bytes,
            )
        elif action == "crash_source_build":
            original = cache._csv_reader

            def stop(*args, **kwargs):
                return PausedReader(
                    reader=original(*args, **kwargs), ready=ready, release=release
                )

            patch.object(cache, "_csv_reader", stop).start()
            cache.ensure(
                source,
                force=True,
                fetch=copy_source_bytes,
            )
        elif action == "crash_projection":
            original = pd.read_csv

            def stop(*args, **kwargs):
                if str(args[0]).endswith("projection.csv"):
                    ready.set()
                    release.wait(20)
                    raise RuntimeError("Process should have been killed")
                return original(*args, **kwargs)

            patch.object(pd, "read_csv", stop).start()
            list(cache.read_chunks(source, chunksize=3))
    except Exception as exc:
        result.put(("error", repr(exc)))


class TestStorage:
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

    @pytest.fixture
    def start_worker(
        self, gathering_scenario: GatheringScenario
    ) -> Generator[Callable[[str], WorkerHandle], None, None]:
        context = multiprocessing.get_context("spawn")
        handles: list[WorkerHandle] = []

        def start(action: str) -> WorkerHandle:
            ready, release, result = context.Event(), context.Event(), context.Queue()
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
            handle = WorkerHandle(
                process=process, ready=ready, release=release, result=result
            )
            handles.append(handle)
            process.start()
            return handle

        yield start
        for handle in handles:
            if handle.process.is_alive():
                handle.process.kill()
            handle.process.join(5)

    def test_lru_budget_and_exact_rebuild_preserve_all_protected_bytes(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        source = gathering_scenario.source
        first = list(cache.read_chunks(source, chunksize=2))
        generation, manifest = cache.ensure(source)
        view = next(generation.glob("view_*"))
        size = storage.tree_bytes(view)
        protected = {
            path: cache.sha256(path)
            for path in (
                source,
                generation.joinpath("manifest.json"),
                generation.joinpath(manifest["members"][0]["file"]),
            )
        }
        manual = gathering_scenario.root.joinpath("data/manual/CBD.csv")
        manual.parent.mkdir(parents=True)
        manual.write_text("manual")
        export = gathering_scenario.root.joinpath("output/existing.csv")
        export.parent.mkdir()
        export.write_text("research")
        protected.update({manual: cache.sha256(manual), export: cache.sha256(export)})
        storage.maintain(budget=size + 100, dry_run=False)
        list(cache.read_chunks(source, chunksize=3))
        assert not view.exists()
        assert storage.report()["cache"]["reader_view_bytes"] <= size + 100
        source.unlink()
        with patch.object(cache, "_fetch", side_effect=AssertionError("network")):
            assert_frames_equal(list(cache.read_chunks(source, chunksize=2)), first)
        protected.pop(source)
        assert {path: cache.sha256(path) for path in protected} == protected

    def test_zero_budget_serves_ephemeral_views_and_cleans_abandoned_work(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        expected = list(
            pd.read_csv(
                io.BytesIO(gathering_scenario.csv), chunksize=2, low_memory=False
            )
        )
        storage.maintain(budget=0, dry_run=False)
        assert_frames_equal(
            list(cache.read_chunks(gathering_scenario.source, chunksize=2)), expected
        )
        generation, _ = cache.ensure(gathering_scenario.source)
        assert not list(generation.glob("view_*"))
        assert not list(generation.glob(".view_*[!.lock]"))
        abandoned = generation.joinpath(".view_abandoned")
        abandoned.mkdir()
        abandoned.joinpath("projection.csv").write_text("staging")
        plan = storage.maintain(dry_run=True)
        assert abandoned.exists()
        assert len(plan["abandoned_removed"]) == 1
        storage.maintain(dry_run=False)
        assert not abandoned.exists()
        assert generation.joinpath("member_000.parquet").exists()

    def test_source_revision_with_preserved_stat_and_partition_isolation(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        source = gathering_scenario.source
        old, _ = cache.ensure(source)
        other = source.with_name("DB1BMarket_2021Q2.zip")
        write_source_zip(other, gathering_scenario.csv)
        unrelated, _ = cache.ensure(other)

        def write_stored_zip(payload: bytes) -> None:
            with zipfile.ZipFile(
                source, "w", compression=zipfile.ZIP_STORED
            ) as archive:
                archive.writestr("records.csv", payload)

        write_stored_zip(gathering_scenario.csv)
        old, _ = cache.ensure(source)
        stat = source.stat()
        write_stored_zip(gathering_scenario.csv.replace(b"X03", b"X99"))
        assert source.stat().st_size == stat.st_size
        os.utime(source, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        new, _ = cache.ensure(source)
        assert new != old
        assert old.exists()
        assert cache.ensure(other)[0] == unrelated
        frame = list(cache.read_chunks(source, chunksize=None))[0]
        assert "X99" in frame["CODE"].tolist()

    def test_offline_explicit_recovery_and_rejection_of_bad_generations(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        source = gathering_scenario.source
        expected = list(cache.read_chunks(source, chunksize=2))
        generation, _ = cache.ensure(source)
        source.unlink()
        pointer = cache.bundle(source).joinpath("current.json")
        pointer.write_text("interrupted or damaged")
        with patch.object(cache, "_fetch", side_effect=AssertionError("network")):
            assert storage.recover(source, generation.name)["verified"]
            assert_frames_equal(list(cache.read_chunks(source, chunksize=2)), expected)
        pointer_bytes = pointer.read_bytes()
        for bad in ("../escape", "generation_" + "0" * 32):
            with pytest.raises(ValueError):
                storage.recover(source, bad)
        assert pointer.read_bytes() == pointer_bytes
        generation.joinpath("member_000.parquet").write_bytes(b"broken")
        with pytest.raises(ValueError):
            storage.recover(source, generation.name)
        assert pointer.read_bytes() == pointer_bytes

    def test_dependency_and_code_changes_build_new_views_without_download(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        source = gathering_scenario.source
        expected = list(cache.read_chunks(source, chunksize=2))
        generation, _ = cache.ensure(source)
        source.unlink()
        identity = cache._reader_identity()
        for dependency in ("pandas", "arrow", "numpy", "reader_code", "version"):
            with (
                patch.object(
                    cache,
                    "_reader_identity",
                    return_value={**identity, dependency: "changed"},
                ),
                patch.object(cache, "_fetch", side_effect=AssertionError("network")),
            ):
                assert_frames_equal(
                    list(cache.read_chunks(source, chunksize=2)), expected
                )
        assert len(list(generation.glob("view_*"))) == 6

    def test_loaded_reader_identity_stays_stable_when_source_file_changes(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        path = gathering_scenario.root.joinpath("reader/cache.py")
        path.parent.mkdir()
        path.write_bytes(Path(cache.__file__).read_bytes())

        def load():
            spec = importlib.util.spec_from_file_location(
                "src.gathering.isolated_reader", path
            )
            assert spec is not None and spec.loader is not None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module

        old_reader = load()
        identity = old_reader._reader_identity()
        path.write_text(path.read_text() + "\n# New reader revision\n")
        assert old_reader._reader_identity() == identity
        assert load()._reader_identity()["reader_code"] != identity["reader_code"]

    def test_actual_simultaneous_processes_publish_one_generation_and_view(
        self,
        gathering_scenario: GatheringScenario,
        start_worker: Callable[[str], WorkerHandle],
    ) -> None:
        workers = [start_worker("read") for _ in range(4)]
        for worker in workers:
            assert finish_worker(worker) == [2, 2]
        folder = cache.bundle(gathering_scenario.source)
        assert len(list(folder.glob("generation_*"))) == 1
        assert len(list(folder.glob("generation_*/view_*"))) == 1

    def test_maintenance_waits_for_active_iterator(
        self,
        gathering_scenario: GatheringScenario,
        start_worker: Callable[[str], WorkerHandle],
    ) -> None:
        list(cache.read_chunks(gathering_scenario.source, chunksize=2))
        reader = start_worker("hold")
        assert reader.ready.wait(15)
        maintenance = start_worker("maintain")
        assert maintenance.ready.wait(15)
        time.sleep(0.2)
        assert maintenance.process.is_alive()
        reader.release.set()
        assert finish_worker(reader) == [2, 2]
        assert finish_worker(maintenance) == "maintained"
        assert not list(
            cache.bundle(gathering_scenario.source).glob("generation_*/view_*")
        )

    def test_readers_closed_out_of_order_keep_shared_lease(
        self,
        gathering_scenario: GatheringScenario,
        start_worker: Callable[[str], WorkerHandle],
    ) -> None:
        first = cache.read_chunks(gathering_scenario.source, chunksize=2)
        second = cache.read_chunks(gathering_scenario.source, chunksize=2)
        next(first)
        next(second)
        first.close()
        maintenance = start_worker("maintain")
        assert maintenance.ready.wait(15)
        time.sleep(0.2)
        assert maintenance.process.is_alive()
        assert [len(frame) for frame in second] == [2]
        assert finish_worker(maintenance) == "maintained"

    def test_sigkill_before_pointer_preserves_committed_source_and_retains_orphan(
        self,
        gathering_scenario: GatheringScenario,
        start_worker: Callable[[str], WorkerHandle],
    ) -> None:
        source = gathering_scenario.source
        generation, _ = cache.ensure(source)
        kill_worker_after_ready(start_worker("crash_before_pointer"))
        assert cache.ensure(source)[0] == generation
        assert len(list(cache.bundle(source).glob("generation_*"))) == 2
        storage.maintain(dry_run=False)
        assert len(list(cache.bundle(source).glob("generation_*"))) == 2
        assert not list(cache.bundle(source).glob(".download_*"))

    def test_sigkill_during_projection_recovers_offline_and_reclaims_staging(
        self,
        gathering_scenario: GatheringScenario,
        start_worker: Callable[[str], WorkerHandle],
    ) -> None:
        source = gathering_scenario.source
        cache.ensure(source)
        source.unlink()
        kill_worker_after_ready(start_worker("crash_projection"))
        plan = storage.maintain(dry_run=True)
        assert plan["abandoned_removed"]
        storage.maintain(dry_run=False)
        with patch.object(cache, "_fetch", side_effect=AssertionError("network")):
            assert [len(frame) for frame in cache.read_chunks(source, chunksize=3)] == [
                3,
                1,
            ]

    def test_sigkill_during_source_build_leaves_old_source_readable(
        self,
        gathering_scenario: GatheringScenario,
        start_worker: Callable[[str], WorkerHandle],
    ) -> None:
        source = gathering_scenario.source
        generation, _ = cache.ensure(source)
        kill_worker_after_ready(start_worker("crash_source_build"))
        assert cache.ensure(source)[0] == generation
        plan = storage.maintain(dry_run=True)
        assert len(plan["abandoned_removed"]) == 2
        storage.maintain(dry_run=False)
        assert cache.ensure(source)[0] == generation

    def test_sigkill_after_pointer_leaves_new_generation_complete(
        self,
        gathering_scenario: GatheringScenario,
        start_worker: Callable[[str], WorkerHandle],
    ) -> None:
        source = gathering_scenario.source
        generation, _ = cache.ensure(source)
        kill_worker_after_ready(start_worker("crash_after_pointer"))
        new, _ = cache.ensure(source)
        assert new != generation
        assert all(
            item["current_valid"] for item in storage.report(verify=True)["sources"]
        )
        storage.maintain(dry_run=False)
        assert generation.exists()

    def test_dotted_source_names_are_included_in_budget_and_maintenance(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        source = gathering_scenario.source.with_name("custom.period.zip")
        write_source_zip(source, gathering_scenario.csv)
        list(cache.read_chunks(source, chunksize=2))
        storage.maintain(clear_views=True, dry_run=False)
        generation, _ = cache.ensure(source)
        assert not list(generation.glob("view_*"))
        assert str(source.relative_to(gathering_scenario.root)) in [
            item["source"] for item in storage.report()["sources"]
        ]

    def test_storage_cli_is_offline_and_maintenance_defaults_to_dry_run(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        source = gathering_scenario.source
        list(cache.read_chunks(source, chunksize=2))
        generation, _ = cache.ensure(source)
        with (
            patch.object(
                gather_data, "ensure", side_effect=AssertionError("gathered data")
            ),
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            assert gather_data.main(["--maintain", "--clear-views"]) == 0
        assert json.loads(output.getvalue())["dry_run"]
        assert list(generation.glob("view_*"))
        with contextlib.redirect_stdout(io.StringIO()) as output:
            assert gather_data.main(["--storage-report", "--verify"]) == 0
        assert json.loads(output.getvalue())["checksums_verified"]
        with contextlib.redirect_stdout(io.StringIO()):
            gather_data.main([str(source), "--recover", generation.name])
        with (
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            for arguments in (
                ["--apply"],
                ["--verify"],
                ["--maintain", "--view-budget-mib", "-1"],
                ["--storage-report", "--force"],
                ["--recover", generation.name],
            ):
                with pytest.raises(SystemExit):
                    gather_data.main(arguments)

    def test_refresh_keeps_active_reader_on_original_revision(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        source = gathering_scenario.source
        old_frames = list(cache.read_chunks(source, chunksize=2))
        reader = cache.read_chunks(source, chunksize=2)
        first = next(reader)
        revised = gathering_scenario.csv.replace(b"X03", b"X99")

        def download(destination: Path) -> None:
            with zipfile.ZipFile(destination, "w") as archive:
                archive.writestr("records.csv", revised)

        new, _ = cache.ensure(source, force=True, fetch=download)
        assert cache.ensure(source)[0] == new
        assert_frames_equal([first, *reader], old_frames)
        expected = list(pd.read_csv(io.BytesIO(revised), chunksize=2, low_memory=False))
        assert_frames_equal(list(cache.read_chunks(source, chunksize=2)), expected)

    def test_corrupt_view_manifest_rebuilds_instead_of_losing_rows(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        source = gathering_scenario.source
        expected = list(cache.read_chunks(source, chunksize=2))
        generation, _ = cache.ensure(source)
        manifest = next(generation.glob("view_*/manifest.json"))
        spec = json.loads(manifest.read_text())
        spec["parts"] = []
        manifest.write_text(json.dumps(spec))
        source.unlink()
        with patch.object(cache, "_fetch", side_effect=AssertionError("network")):
            assert_frames_equal(list(cache.read_chunks(source, chunksize=2)), expected)

    def test_download_space_guard_preserves_published_revision(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        source = gathering_scenario.source
        generation, _ = cache.ensure(source)
        response = Mock(headers={}, iter_content=Mock(return_value=iter([b"too big"])))

        def fetch(destination: Path) -> None:
            with patch.object(
                cache.shutil, "disk_usage", return_value=SimpleNamespace(free=1)
            ):
                stream_response_to_zip(cast(requests.Response, response), destination)

        with pytest.raises(OSError):
            cache.ensure(source, force=True, fetch=fetch)
        assert cache.ensure(source)[0] == generation
        assert not list(cache.bundle(source).glob(".download_*"))

    def test_pinned_view_forces_new_view_ephemeral_without_exceeding_budget(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        source = gathering_scenario.source
        list(cache.read_chunks(source, chunksize=2))
        generation, _ = cache.ensure(source)
        original = next(generation.glob("view_*"))
        storage.maintain(budget=storage.tree_bytes(original), dry_run=False)
        reader = cache.read_chunks(source, chunksize=2)
        next(reader)
        try:
            assert [len(frame) for frame in cache.read_chunks(source, chunksize=3)] == [
                3,
                1,
            ]
            assert original.exists()
            assert len(list(generation.glob("view_*"))) == 1
        finally:
            reader.close()

    def test_low_space_projection_preflight_preserves_warm_views(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        source = gathering_scenario.source
        list(cache.read_chunks(source, chunksize=2))
        generation, _ = cache.ensure(source)
        original = next(generation.glob("view_*"))
        with patch.object(
            cache.shutil, "disk_usage", return_value=SimpleNamespace(free=1)
        ):
            with pytest.raises(OSError):
                list(cache.read_chunks(source, chunksize=3))
        assert original.exists()
        assert not list(generation.glob(".view_*[!.lock]"))

    def test_storage_report_balances_and_protects_symlinks(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        source = gathering_scenario.source
        list(cache.read_chunks(source, chunksize=2))
        before = storage.report(verify=True)
        assert before["total_cache_bytes"] == storage.tree_bytes(cache.CACHE_ROOT)
        assert all(item["current_valid"] for item in before["sources"])
        assert before["observed_builds"]["view"]["last_temporary_peak_bytes"] > 0
        generation, _ = cache.ensure(source)
        external = gathering_scenario.root.joinpath("keep")
        external.mkdir()
        sentinel = external.joinpath("keep.txt")
        sentinel.write_text("protected")
        generation.joinpath("view_" + "a" * 24).symlink_to(
            external, target_is_directory=True
        )
        storage.maintain(clear_views=True, dry_run=False)
        assert sentinel.read_text() == "protected"
        with pytest.raises(ValueError):
            cache._local_file(generation, "../keep")

    def test_malformed_and_incompatible_generation_cannot_be_recovered(
        self, gathering_scenario: GatheringScenario
    ) -> None:
        source = gathering_scenario.source
        generation, _ = cache.ensure(source)
        manifest = generation.joinpath("manifest.json")
        spec = json.loads(manifest.read_text())
        spec["version"] += 1
        manifest.write_text(json.dumps(spec))
        with pytest.raises(ValueError):
            storage.recover(source, generation.name)
        assert not storage.report(verify=True)["sources"][0]["current_valid"]
