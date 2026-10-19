"""Injected ZIP transport preserves publication and failure behavior."""

import io
import zipfile
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from airline_research.shared_io.transport import (
    TransportDependencies,
    extract_webform_state,
    stream_zip_response,
    valid_zip_archive,
)


@dataclass(slots=True, kw_only=True, frozen=True)
class ExampleResponse:
    chunks: tuple[bytes, ...] = ()
    content_type: str = "application/zip"
    body_text: str = ""
    status_error: bool = False

    @property
    def headers(self) -> Mapping[str, str]:
        return {"Content-Type": self.content_type}

    @property
    def text(self) -> str:
        return self.body_text

    def raise_for_status(self) -> None:
        if self.status_error:
            raise RuntimeError("HTTP failed")

    def iter_content(self, chunk_size: int) -> Iterator[bytes]:
        assert chunk_size == 1024 * 1024
        return iter(self.chunks)


@dataclass(slots=True, kw_only=True)
class RecordingGuard:
    calls: list[tuple[Path, int]] = field(default_factory=list)
    failure: OSError | None = None

    def __call__(self, destination: Path, additional: int) -> None:
        self.calls.append((destination, additional))
        if self.failure is not None:
            raise self.failure


class TestSharedTransport:
    @pytest.fixture
    def zip_bytes(self) -> bytes:
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr("table.csv", "CODE\n001\n")
        return stream.getvalue()

    def test_valid_download_replaces_destination_after_guarding_chunks(
        self,
        tmp_path: Path,
        zip_bytes: bytes,
    ) -> None:
        destination = tmp_path / "table.zip"
        destination.write_bytes(b"previous")
        first, second = zip_bytes[:15], zip_bytes[15:]
        guard = RecordingGuard()

        stream_zip_response(
            ExampleResponse(chunks=(first, b"", second)),
            destination,
            TransportDependencies(guard_download=guard, valid_zip=valid_zip_archive),
        )

        assert destination.read_bytes() == zip_bytes
        assert guard.calls == [(destination, len(first)), (destination, len(second))]
        assert not (tmp_path / "table.zip.part").exists()

    def test_invalid_zip_discards_part_and_preserves_existing_file(
        self,
        tmp_path: Path,
    ) -> None:
        destination = tmp_path / "table.zip"
        destination.write_bytes(b"previous")

        with pytest.raises(RuntimeError, match="Downloaded file is not a valid ZIP"):
            stream_zip_response(
                ExampleResponse(chunks=(b"bad archive",)),
                destination,
                TransportDependencies(
                    guard_download=RecordingGuard(), valid_zip=valid_zip_archive
                ),
            )

        assert destination.read_bytes() == b"previous"
        assert not (tmp_path / "table.zip.part").exists()

    def test_guard_error_leaves_destination_unchanged(
        self,
        tmp_path: Path,
        zip_bytes: bytes,
    ) -> None:
        destination = tmp_path / "table.zip"
        destination.write_bytes(b"previous")
        guard = RecordingGuard(failure=OSError("low space"))

        with pytest.raises(OSError, match="low space"):
            stream_zip_response(
                ExampleResponse(chunks=(zip_bytes,)),
                destination,
                TransportDependencies(
                    guard_download=guard, valid_zip=valid_zip_archive
                ),
            )

        assert destination.read_bytes() == b"previous"
        assert guard.calls == [(destination, len(zip_bytes))]
        assert (tmp_path / "table.zip.part").exists()

    def test_html_and_status_fail_before_writing(self, tmp_path: Path) -> None:
        destination = tmp_path / "table.zip"
        dependencies = TransportDependencies(
            guard_download=RecordingGuard(), valid_zip=valid_zip_archive
        )

        with pytest.raises(RuntimeError, match="BTS returned HTML instead of a ZIP"):
            stream_zip_response(
                ExampleResponse(content_type="text/html", body_text="error\npage"),
                destination,
                dependencies,
            )
        with pytest.raises(RuntimeError, match="HTTP failed"):
            stream_zip_response(
                ExampleResponse(status_error=True), destination, dependencies
            )

        assert not destination.exists()
        assert not (tmp_path / "table.zip.part").exists()

    def test_form_fields_and_archive_validation(self, tmp_path: Path) -> None:
        page = (
            '<input name="__VIEWSTATE" value="a&amp;b">'
            '<input id="__VIEWSTATEGENERATOR" value="c">'
            '<input name="__EVENTVALIDATION" value="d">'
        )
        assert extract_webform_state(page) == {
            "__VIEWSTATE": "a&b",
            "__VIEWSTATEGENERATOR": "c",
            "__EVENTVALIDATION": "d",
        }
        with pytest.raises(RuntimeError, match="Could not find __VIEWSTATE"):
            extract_webform_state("", form_name="example")
        invalid = tmp_path / "bad.zip"
        invalid.write_bytes(b"bad")
        assert not valid_zip_archive(invalid)
