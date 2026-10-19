"""Validate BTS form responses and publish ZIP archives."""

import html
import re
import zipfile
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

WEBFORM_STATE_FIELDS = (
    "__VIEWSTATE",
    "__VIEWSTATEGENERATOR",
    "__EVENTVALIDATION",
)


@runtime_checkable
class ZipResponse(Protocol):
    @property
    def headers(self) -> Mapping[str, str]: ...

    @property
    def text(self) -> str: ...

    def raise_for_status(self) -> None: ...

    def iter_content(self, chunk_size: int) -> Iterator[bytes]: ...


@runtime_checkable
class DownloadGuard(Protocol):
    def __call__(self, destination: Path, additional: int) -> None: ...


@runtime_checkable
class ValidateArchive(Protocol):
    def __call__(self, path: Path) -> bool: ...


@dataclass(slots=True, kw_only=True, frozen=True)
class TransportDependencies:
    guard_download: DownloadGuard
    valid_zip: ValidateArchive


def valid_zip_archive(path: Path) -> bool:
    if not path.exists() or path.stat().st_size == 0:
        return False
    try:
        with zipfile.ZipFile(path) as archive:
            return bool(archive.namelist()) and archive.testzip() is None
    except zipfile.BadZipFile:
        return False


def extract_webform_state(
    page: str,
    *,
    form_name: str = "BTS form",
    field_names: tuple[str, ...] = WEBFORM_STATE_FIELDS,
) -> dict[str, str]:
    fields: dict[str, str] = {}
    for name in field_names:
        patterns = (
            rf'name="{re.escape(name)}"[^>]*value="([^"]*)"',
            rf'id="{re.escape(name)}"[^>]*value="([^"]*)"',
        )
        match = next(
            (
                found
                for pattern in patterns
                if (found := re.search(pattern, page, flags=re.IGNORECASE))
            ),
            None,
        )
        if match is None:
            raise RuntimeError(f"Could not find {name} on the {form_name}.")
        fields[name] = html.unescape(match.group(1))
    return fields


def stream_zip_response(
    response: ZipResponse,
    destination: Path,
    dependencies: TransportDependencies,
) -> None:
    response.raise_for_status()
    if "text/html" in response.headers.get("Content-Type", "").lower():
        preview = response.text[:300].replace("\n", " ")
        raise RuntimeError(
            f"BTS returned HTML instead of a ZIP for {destination.name}: {preview}"
        )
    temporary = destination.with_suffix(destination.suffix + ".part")
    with temporary.open("wb") as output:
        for chunk in response.iter_content(chunk_size=1024 * 1024):
            if chunk:
                dependencies.guard_download(destination, len(chunk))
                output.write(chunk)
    if not dependencies.valid_zip(temporary):
        temporary.unlink(missing_ok=True)
        raise RuntimeError(f"Downloaded file is not a valid ZIP: {destination.name}")
    temporary.replace(destination)
