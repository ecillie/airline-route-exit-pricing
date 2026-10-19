"""Summary metadata rejects invalid frame references and recomputes results."""

import hashlib
import json
import zipfile
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import pytest

from airline_research.gathering import cache, store, summaries


@dataclass(slots=True, kw_only=True, frozen=True)
class SummaryCase:
    source: Path
    manifest: Path


class TestSummaryManifest:
    @pytest.fixture
    def case(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SummaryCase:
        monkeypatch.setattr(cache, "ROOT", tmp_path)
        monkeypatch.setattr(cache, "RAW_ROOT", tmp_path / "data/raw")
        monkeypatch.setattr(cache, "CACHE_ROOT", tmp_path / "data/parquet")
        monkeypatch.setattr(cache, "RESERVE", 0)
        source = tmp_path / "data/raw/sample.zip"
        source.parent.mkdir(parents=True)
        with zipfile.ZipFile(source, "w") as archive:
            archive.writestr("sample.csv", "field\nvalue\n")

        def initial_result() -> pd.DataFrame:
            return pd.DataFrame({"field": ["original"]})

        summaries.prepared(source, "sample", {}, initial_result)
        generation, _ = cache.ensure(source)
        manifest = next(generation.glob("view_*/manifest.json"))
        source.unlink()
        return SummaryCase(source=source, manifest=manifest)

    def test_negative_frame_reference_recomputes(self, case: SummaryCase) -> None:
        spec = json.loads(case.manifest.read_text())
        spec["value"]["frame"] = -1
        write_summary_manifest(case.manifest, spec)

        def refreshed_result() -> pd.DataFrame:
            return pd.DataFrame({"field": ["refreshed"]})

        actual = summaries.prepared(case.source, "sample", {}, refreshed_result)
        pd.testing.assert_frame_equal(actual, refreshed_result(), check_exact=True)

    def test_extra_fields_keep_cached_result(self, case: SummaryCase) -> None:
        spec = json.loads(case.manifest.read_text())
        spec["legacy_extra"] = {"retained": True}
        write_summary_manifest(case.manifest, spec)

        def reject_rebuild() -> pd.DataFrame:
            raise AssertionError("summary rebuilt")

        actual = summaries.prepared(case.source, "sample", {}, reject_rebuild)
        pd.testing.assert_frame_equal(
            actual, pd.DataFrame({"field": ["original"]}), check_exact=True
        )


def write_summary_manifest(path: Path, spec: dict[str, object]) -> None:
    spec.pop("manifest_sha256")
    spec["manifest_sha256"] = hashlib.sha256(
        json.dumps(spec, sort_keys=True).encode()
    ).hexdigest()
    store.write_json(path, spec)
