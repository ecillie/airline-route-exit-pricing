"""Exact per-source analytical summaries in the existing bounded view cache.

Consumers supply their original computation and complete pre-aggregation
settings. Chunk summaries stay separate: combining them early changes some
floating-point sums and ULCC's mean of chunk means. Custom inputs bypass reuse.
"""

import functools
import hashlib
import json
import os
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from . import cache, store
from .schemas import parse_summary_manifest

_CODE_ROOT = Path(__file__).absolute().parents[3]
_PACKAGE_ROOT = Path(__file__).absolute().parents[1]


@functools.cache
def _loaded_code_sha256() -> str:
    airport_script = _CODE_ROOT / "build_airport_locations.py"
    paths = sorted(
        [
            *_PACKAGE_ROOT.rglob("*.py"),
            *((airport_script,) if airport_script.is_file() else ()),
        ]
    )

    def source_name(path: Path) -> str:
        if path == airport_script:
            return str(path.relative_to(_CODE_ROOT))
        return f"{_PACKAGE_ROOT.name}/{path.relative_to(_PACKAGE_ROOT)}"

    return hashlib.sha256(
        b"".join(
            source_name(path).encode() + b"\0" + path.read_bytes() for path in paths
        )
    ).hexdigest()


def _canonical(value):
    if value is None or type(value) in (str, bool, int, float):
        return [type(value).__name__, value]
    if isinstance(value, Path):
        return ["path", str(value)]
    if isinstance(value, pd.Period):
        return ["period", str(value), value.freqstr]
    if isinstance(value, (list, tuple)):
        return [type(value).__name__, [_canonical(v) for v in value]]
    if isinstance(value, (set, frozenset)):
        return [type(value).__name__, sorted((_canonical(v) for v in value), key=repr)]
    if isinstance(value, dict) and all(type(k) is str for k in value):
        return ["dict", {k: _canonical(v) for k, v in sorted(value.items())}]
    raise TypeError("Unsupported summary setting")


def _null_kind(value):
    if value is pd.NA:
        return "NA"
    if value is None:
        return "None"
    if value is pd.NaT:
        return "NaT"
    return "nan"


def assert_exact(actual, expected):
    pd.testing.assert_frame_equal(
        actual,
        expected,
        check_exact=True,
        check_index_type=True,
        check_column_type=True,
    )
    for col in expected:
        if str(expected[col].dtype) == "object":
            mask = expected[col].isna()
            if [_null_kind(v) for v in actual.loc[mask, col]] != [
                _null_kind(v) for v in expected.loc[mask, col]
            ]:
                raise AssertionError(f"Object null changed: {col}")


def _write_value(value, work, parts):
    if isinstance(value, pd.DataFrame):
        if (
            isinstance(value.index, pd.MultiIndex)
            or not value.columns.is_unique
            or any(type(c) is not str for c in value.columns)
        ):
            raise TypeError("Unsupported summary schema")
        nulls = {}
        for col in value:
            if str(value[col].dtype) == "object":
                nulls[col] = {
                    str(i): _null_kind(v)
                    for i, v in enumerate(value[col])
                    if pd.isna(v)
                }
        part = {
            "file": f"part_{len(parts):05d}.parquet",
            "rows": len(value),
            "dtypes": {c: str(d) for c, d in value.dtypes.items()},
            "object_nulls": nulls,
        }
        path = work / part["file"]
        value.to_parquet(path, engine="pyarrow", compression="zstd")
        part["sha256"] = cache.sha256(path)
        assert_exact(_read_frame(path, part), value)
        parts.append(part)
        with path.open("rb") as stream:
            os.fsync(stream.fileno())
        return {"frame": len(parts) - 1}
    if isinstance(value, (tuple, list)):
        return {type(value).__name__: [_write_value(v, work, parts) for v in value]}
    if type(value) in (int, str, float, bool) or value is None:
        return {"scalar": value}
    raise TypeError("Unsupported summary return value")


def _read_frame(path, part):
    frame = pd.read_parquet(path)
    for col, dtype in part["dtypes"].items():
        frame[col] = frame[col].astype(dtype)
    nulls = {"NA": pd.NA, "None": None, "NaT": pd.NaT, "nan": np.nan}
    for col, positions in part["object_nulls"].items():
        for position, kind in positions.items():
            frame.iat[int(position), frame.columns.get_loc(col)] = nulls[kind]
    if len(frame) != part["rows"]:
        raise ValueError("Summary row count mismatch")
    return frame


def _read_value(tree, work, parts):
    if "frame" in tree:
        part = parts[tree["frame"]]
        return _read_frame(store.local_file(work, part["file"]), part)
    if "tuple" in tree:
        return tuple(_read_value(v, work, parts) for v in tree["tuple"])
    if "list" in tree:
        return [_read_value(v, work, parts) for v in tree["list"]]
    return tree["scalar"]


def _load(view, identity):
    try:
        if view.is_symlink():
            raise ValueError("Storage symlinks are not supported")
        spec = json.loads(store.local_file(view, "manifest.json").read_text())
        digest = spec.pop("manifest_sha256")
        if (
            hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()
            != digest
        ):
            return None
        spec = parse_summary_manifest(spec)
        if spec["summary_identity"] != identity:
            return None
        if not all(
            (path := store.local_file(view, part["file"])).name
            == f"part_{index:05d}.parquet"
            and cache.sha256(path) == part["sha256"]
            for index, part in enumerate(spec["parts"])
        ):
            return None
        value = _read_value(spec["value"], view, spec["parts"])
        os.utime(view, None)
        return (value,)
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return None


@dataclass(slots=True, kw_only=True, frozen=True)
class SummaryServices:
    source: cache.SourceBuildServices
    code_hash: Callable[[], str]
    reader_identity: Callable[[], dict]


def legacy_summary_services() -> SummaryServices:
    return SummaryServices(
        source=cache.legacy_source_build_services(),
        code_hash=_loaded_code_sha256,
        reader_identity=cache._reader_identity,
    )


def prepared(path, name, parameters, build):
    return prepared_with_services(
        legacy_summary_services(), path, name, parameters, build
    )


def prepared_with_services(
    services: SummaryServices,
    path: Path,
    name: str,
    parameters: object,
    build: Callable[[], object],
) -> object:
    path = Path(path)
    source = services.source
    if not source.paths.managed(path):
        return build()
    try:
        settings = _canonical(parameters)
        json.dumps(settings, allow_nan=False)
    except (TypeError, ValueError):
        return build()
    with source.lifecycle.lease():
        generation, manifest = cache.ensure_with_services(source, path)
        identity = {
            "summary_version": 1,
            "name": name,
            "settings": settings,
            "source_sha256": manifest["source_sha256"],
            "code": services.code_hash(),
            "reader": services.reader_identity(),
        }
        key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[
            :24
        ]
        view = generation / ("view_" + key)
        lock = generation / (".view_" + key + ".lock")
        with source.lifecycle.lock_factory(lock, shared=True):
            hit = _load(view, identity)
            if hit is not None:
                return hit[0]
        with source.lifecycle.lock_factory(generation / (".summary_" + key + ".lock")):
            with source.lifecycle.lock_factory(lock, shared=True):
                hit = _load(view, identity)
                if hit is not None:
                    return hit[0]
            with source.lifecycle.summary_build():
                value = build()
            if cache.ensure_with_services(source, path)[0] != generation:
                return value
            with source.lifecycle.lock_factory(source.paths.paths.build_lock):
                try:

                    def memory(v):
                        if isinstance(v, pd.DataFrame):
                            return (
                                int(v.memory_usage(index=True, deep=True).sum()) + 65536
                            )
                        return (
                            sum(memory(x) for x in v)
                            if isinstance(v, (tuple, list))
                            else 4096
                        )

                    reservation = 3 * memory(value)
                    source.check_headroom(generation, reservation)
                    with tempfile.TemporaryDirectory(
                        prefix=".view_", dir=generation
                    ) as temporary:
                        work = Path(temporary)
                        spec = {"summary_identity": identity, "parts": []}
                        spec["value"] = _write_value(value, work, spec["parts"])
                        spec["manifest_sha256"] = hashlib.sha256(
                            json.dumps(spec, sort_keys=True).encode()
                        ).hexdigest()
                        store.write_json(work / "manifest.json", spec)
                        store.sync_directory(work)
                        size = store.tree_bytes(work)
                        retention = source.retention
                        retention.record_operation("summary", size, reservation)
                        budget = retention.view_budget()
                        if size <= budget:
                            with source.lifecycle.lock_factory(lock):
                                if view.exists():
                                    if view.is_symlink() or not store.removable_view(
                                        view
                                    ):
                                        return value
                                    import shutil

                                    shutil.rmtree(view)
                                remaining = retention.trim_views(max(0, budget - size))
                                if remaining + size <= budget:
                                    work.rename(view)
                                    store.sync_directory(generation)
                except (OSError, ValueError, TypeError, AssertionError):
                    pass
            return value
