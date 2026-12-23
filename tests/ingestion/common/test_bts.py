import zipfile
from pathlib import Path

import pytest

from airline_research.ingestion.common.bts import (
    SUPPORTED_SUFFIXES,
    WEBFORM_STATE_FIELDS,
    normalize_column_name,
    valid_zip,
    webform_state,
)


def _page(**values: str) -> str:
    return "".join(
        f'<input type="hidden" name="{name}" id="{name}" value="{value}" />'
        for name, value in values.items()
    )


def test_webform_state_extracts_and_unescapes_the_three_fields() -> None:
    page = _page(__VIEWSTATE="a&amp;b", __VIEWSTATEGENERATOR="gen", __EVENTVALIDATION="ev")

    assert webform_state(page) == {
        "__VIEWSTATE": "a&b",
        "__VIEWSTATEGENERATOR": "gen",
        "__EVENTVALIDATION": "ev",
    }


def test_webform_state_reads_a_field_located_by_id_only() -> None:
    page = _page(__VIEWSTATE="v", __VIEWSTATEGENERATOR="g") + (
        '<input id="__EVENTVALIDATION" type="hidden" value="by-id" />'
    )

    assert webform_state(page)["__EVENTVALIDATION"] == "by-id"


def test_webform_state_names_the_missing_field_and_form() -> None:
    page = _page(__VIEWSTATE="v", __EVENTVALIDATION="e")

    with pytest.raises(
        RuntimeError, match=r"^Could not find __VIEWSTATEGENERATOR on the BTS test form\.$"
    ):
        webform_state(page, form_name="BTS test form")


def test_webform_state_default_form_name() -> None:
    with pytest.raises(RuntimeError, match=r"^Could not find __VIEWSTATE on the BTS form\.$"):
        webform_state("")


def test_valid_zip_accepts_a_good_archive(tmp_path: Path) -> None:
    path = tmp_path / "good.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("a.csv", "x\n1\n")

    assert valid_zip(path) is True


def test_valid_zip_rejects_missing_empty_and_empty_archive(tmp_path: Path) -> None:
    empty_file = tmp_path / "empty.zip"
    empty_file.write_bytes(b"")
    no_members = tmp_path / "no_members.zip"
    with zipfile.ZipFile(no_members, "w"):
        pass

    assert valid_zip(tmp_path / "missing.zip") is False
    assert valid_zip(empty_file) is False
    assert valid_zip(no_members) is False


def test_valid_zip_rejects_a_corrupt_archive(tmp_path: Path) -> None:
    path = tmp_path / "corrupt.zip"
    path.write_bytes(b"this is not a zip archive")

    assert valid_zip(path) is False


def test_valid_zip_rejects_an_archive_with_a_damaged_member(tmp_path: Path) -> None:
    path = tmp_path / "damaged.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("a.csv", "payload-payload-payload")
    raw = bytearray(path.read_bytes())
    raw[raw.index(b"payload")] ^= 0xFF
    path.write_bytes(bytes(raw))

    assert valid_zip(path) is False


def test_normalize_column_name_and_constants() -> None:
    assert normalize_column_name(" Dest-Airport (ID) ") == "DEST_AIRPORT_ID"
    assert normalize_column_name("OriginCity") == "ORIGINCITY"
    assert SUPPORTED_SUFFIXES == (".csv", ".csv.gz", ".zip", ".parquet")
    assert WEBFORM_STATE_FIELDS == ("__VIEWSTATE", "__VIEWSTATEGENERATOR", "__EVENTVALIDATION")
