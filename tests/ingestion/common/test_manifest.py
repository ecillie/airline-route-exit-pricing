import json
from pathlib import Path

import pytest

from airline_research.ingestion.common import manifest
from airline_research.ingestion.common.manifest import (
    PeriodRecord,
    missing_periods,
    read_manifest,
    record_period,
)
from airline_research.ingestion.common.periods import expand, resolve


def stage(tmp_path: Path, name: str, content: bytes = b"data") -> Path:
    staged = tmp_path / "stage" / name
    staged.parent.mkdir(exist_ok=True)
    staged.write_bytes(content)
    return staged


def record(folder: Path, tmp_path: Path, period: str, content: bytes = b"data") -> PeriodRecord:
    return record_period(
        folder,
        period,
        stage(tmp_path, f"{period}.tmp", content),
        rows=3,
        url=f"https://x/{period}",
        downloaded_at="2024-01-01T00:00:00Z",
    )


def test_record_round_trips_through_manifest(tmp_path):
    folder = tmp_path / "src"
    written = record(folder, tmp_path, "2024-01", b"abc")

    assert written.file == "2024-01.parquet"
    assert (folder / "2024-01.parquet").read_bytes() == b"abc"
    assert read_manifest(folder) == {"2024-01": written}
    assert written.rows == 3
    assert written.url == "https://x/2024-01"
    assert written.downloaded_at == "2024-01-01T00:00:00Z"
    assert len(written.sha256) == 64


def test_read_manifest_empty_without_file(tmp_path):
    assert read_manifest(tmp_path) == {}


def test_manifest_write_failure_leaves_no_file_or_entry(tmp_path, monkeypatch):
    folder = tmp_path / "src"
    first = record(folder, tmp_path, "2024-01")
    before = (folder / "manifest.json").read_text()

    def boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(manifest.os, "replace", boom)
    with pytest.raises(OSError):
        record(folder, tmp_path, "2024-02")
    monkeypatch.undo()

    assert not (folder / "2024-02.parquet").exists()
    assert (folder / "manifest.json").read_text() == before
    assert read_manifest(folder) == {"2024-01": first}
    assert sorted(p.name for p in folder.iterdir()) == ["2024-01.parquet", "manifest.json"]


def fail_manifest_write(monkeypatch):
    def boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(manifest, "_write_manifest", boom)


def test_manifest_write_failure_restores_previous_period_file(tmp_path, monkeypatch):
    folder = tmp_path / "src"
    first = record(folder, tmp_path, "2024-01", b"old bytes")
    before = (folder / "manifest.json").read_text()

    fail_manifest_write(monkeypatch)
    with pytest.raises(OSError, match="disk full"):
        record(folder, tmp_path, "2024-01", b"new bytes")
    monkeypatch.undo()

    assert (folder / "2024-01.parquet").read_bytes() == b"old bytes"
    assert (folder / "manifest.json").read_text() == before
    assert read_manifest(folder) == {"2024-01": first}
    assert missing_periods(folder, ["2024-01"]) == []
    assert sorted(p.name for p in folder.iterdir()) == ["2024-01.parquet", "manifest.json"]


def test_manifest_write_failure_leaves_nothing_for_new_period(tmp_path, monkeypatch):
    folder = tmp_path / "src"

    fail_manifest_write(monkeypatch)
    with pytest.raises(OSError, match="disk full"):
        record(folder, tmp_path, "2024-01")
    monkeypatch.undo()

    assert list(folder.iterdir()) == []


def test_manifest_json_is_sorted_and_indented(tmp_path):
    folder = tmp_path / "src"
    record(folder, tmp_path, "2024-02")
    record(folder, tmp_path, "2024-01")

    text = (folder / "manifest.json").read_text()
    assert list(json.loads(text)["periods"]) == ["2024-01", "2024-02"]
    assert '\n  "periods"' in text


def test_missing_periods_empty_when_all_intact(tmp_path):
    folder = tmp_path / "src"
    record(folder, tmp_path, "2024-01")
    record(folder, tmp_path, "2024-02")

    assert missing_periods(folder, ["2024-01", "2024-02"]) == []


def test_missing_periods_flags_no_entry_missing_file_and_bad_hash_in_order(tmp_path):
    folder = tmp_path / "src"
    for period in ("2024-01", "2024-02", "2024-03", "2024-04"):
        record(folder, tmp_path, period)
    (folder / "2024-02.parquet").unlink()
    (folder / "2024-03.parquet").write_bytes(b"tampered")
    (folder / "2024-06.parquet").write_bytes(b"orphan file, no entry")

    wanted = ["2024-06", "2024-04", "2024-03", "2024-02", "2024-01", "2024-05"]
    assert missing_periods(folder, wanted) == ["2024-06", "2024-03", "2024-02", "2024-05"]


def test_missing_periods_all_wanted_when_no_manifest(tmp_path):
    assert missing_periods(tmp_path, ["2024"]) == ["2024"]


def test_rerun_overwrites_orphan_file(tmp_path):
    folder = tmp_path / "src"
    folder.mkdir()
    (folder / "2024-01.parquet").write_bytes(b"orphan")

    record(folder, tmp_path, "2024-01", b"fresh")

    assert (folder / "2024-01.parquet").read_bytes() == b"fresh"
    assert missing_periods(folder, ["2024-01"]) == []


def test_expand_inclusive_month_across_year_boundary():
    assert expand("month", "2023-11", "2024-02") == ["2023-11", "2023-12", "2024-01", "2024-02"]


def test_expand_inclusive_quarter_across_year_boundary():
    assert expand("quarter", "2023Q3", "2024Q1") == ["2023Q3", "2023Q4", "2024Q1"]


def test_expand_inclusive_year_and_single_period():
    assert expand("year", "2022", "2024") == ["2022", "2023", "2024"]
    assert expand("month", "2024-03", "2024-03") == ["2024-03"]


@pytest.mark.parametrize(
    ("kind", "start", "end"),
    [
        ("month", "2024-13", "2024-14"),
        ("month", "2024-1", "2024-03"),
        ("month", "2024-03", "2024-01"),
        ("quarter", "2024Q5", "2025Q1"),
        ("quarter", "2024-01", "2024Q2"),
        ("quarter", "2024Q2", "2024Q1"),
        ("year", "24", "2025"),
        ("year", "2025", "2024"),
    ],
)
def test_expand_rejects_malformed_or_reversed(kind, start, end):
    with pytest.raises(ValueError):
        expand(kind, start, end)


def test_resolve_override_replaces_default():
    assert resolve("year", ("2020", "2022"), ("2024", "2025")) == ["2024", "2025"]


def test_resolve_uses_default_without_override():
    assert resolve("quarter", ("2024Q1", "2024Q2"), None) == ["2024Q1", "2024Q2"]


def test_manifest_without_source_sha256_reads_back_empty(tmp_path):
    folder = tmp_path / "src"
    folder.mkdir()
    entry = {
        "file": "p.parquet",
        "rows": 1,
        "sha256": "abc",
        "url": "u",
        "downloaded_at": "2024-01-01T00:00:00Z",
    }
    (folder / "manifest.json").write_text(json.dumps({"periods": {"p": entry}}))

    assert read_manifest(folder)["p"].source_sha256 == ""


def test_source_sha256_round_trips_through_manifest(tmp_path):
    folder = tmp_path / "src"
    written = record_period(
        folder,
        "p",
        stage(tmp_path, "p.tmp"),
        rows=1,
        url="u",
        downloaded_at="2024-01-01T00:00:00Z",
        source_sha256="f" * 64,
    )

    assert written.source_sha256 == "f" * 64
    assert read_manifest(folder)["p"].source_sha256 == "f" * 64
