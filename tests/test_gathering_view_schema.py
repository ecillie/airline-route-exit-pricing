"""Typed-view metadata validation retains offline recovery and wire values."""

import hashlib
import json
import zipfile
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import pytest

from airline_research.gathering import cache, store


@dataclass(slots=True, kw_only=True, frozen=True)
class ViewCase:
    source: Path
    view: Path
    member: dict[str, object]
    expected: tuple[pd.DataFrame, ...]


def write_view_manifest(path: Path, spec: dict[str, object]) -> None:
    spec.pop("manifest_sha256")
    spec["manifest_sha256"] = hashlib.sha256(
        json.dumps(spec, sort_keys=True).encode()
    ).hexdigest()
    store.write_json(path, spec)


class TestViewManifest:
    @pytest.fixture
    def case(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ViewCase:
        monkeypatch.setattr(cache, "ROOT", tmp_path)
        monkeypatch.setattr(cache, "RAW_ROOT", tmp_path / "data/raw")
        monkeypatch.setattr(cache, "CACHE_ROOT", tmp_path / "data/parquet")
        monkeypatch.setattr(cache, "RESERVE", 0)
        source = tmp_path / "data/raw/sample.zip"
        source.parent.mkdir(parents=True)
        with zipfile.ZipFile(source, "w") as archive:
            archive.writestr("sample.csv", "left,right\n1,2\n3,4\n")
        expected = tuple(cache.read_chunks(source, chunksize=1))
        generation, manifest = cache.ensure(source)
        view = next(generation.glob("view_*"))
        source.unlink()
        return ViewCase(
            source=source,
            view=view,
            member=manifest["members"][0],
            expected=expected,
        )

    def test_extra_fields_preserve_legacy_result(self, case: ViewCase) -> None:
        path = case.view / "manifest.json"
        spec = json.loads(path.read_text())
        spec["legacy_extra"] = {"retained": True}
        write_view_manifest(path, spec)
        key = case.view.name.removeprefix("view_")
        validated = cache._view_spec(case.view, key, case.member)
        assert validated is not None
        assert validated["legacy_extra"] == {"retained": True}

    def test_wrong_dtype_shape_rebuilds_offline(
        self, case: ViewCase, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = case.view / "manifest.json"
        spec = json.loads(path.read_text())
        spec["parts"][0]["dtypes"]["left"] = 42
        write_view_manifest(path, spec)

        def reject_fetch(logical_path: Path, destination: Path) -> None:
            raise AssertionError("network access")

        monkeypatch.setattr(cache, "_fetch", reject_fetch)
        actual = tuple(cache.read_chunks(case.source, chunksize=1))
        assert len(actual) == len(case.expected)
        for current, expected in zip(actual, case.expected, strict=True):
            pd.testing.assert_frame_equal(current, expected, check_exact=True)
        key = case.view.name.removeprefix("view_")
        assert cache._view_spec(case.view, key, case.member) is not None
