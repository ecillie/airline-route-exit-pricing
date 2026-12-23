import io
import zipfile

import pyarrow as pa
import pytest

from airline_research.business_model import download as business_download
from airline_research.ingestion.b43.schema import B43_SCHEMA
from airline_research.ingestion.common.manifest import read_manifest
from airline_research.ingestion.p6.schema import P6_SCHEMA
from airline_research.ingestion.p10.schema import P10_SCHEMA
from airline_research.ingestion.p12.schema import P12_SCHEMA

SCHEMAS = {"p12": P12_SCHEMA, "p6": P6_SCHEMA, "p10": P10_SCHEMA, "b43": B43_SCHEMA}
FORM_CODES = {"p12": "FMI", "p6": "FME", "p10": "GDF", "b43": "GEH"}

FORM_PAGE = (
    '<form name="Form1">'
    '<input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="vs" />'
    '<input type="hidden" name="__VIEWSTATEGENERATOR" id="__VIEWSTATEGENERATOR" value="gen" />'
    '<input type="hidden" name="__EVENTVALIDATION" id="__EVENTVALIDATION" value="ev" />'
    "</form>"
)


def make_zip(code: str, year: int) -> bytes:
    schema = next(SCHEMAS[key] for key, form_code in FORM_CODES.items() if form_code == code)
    row = [
        str(year)
        if field.name == "YEAR"
        else "1"
        if pa.types.is_integer(field.type) or pa.types.is_floating(field.type)
        else "X"
        for field in schema
    ]
    text = ",".join(schema.names) + "\r\n" + ",".join(row) + "\r\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("form41.csv", text)
    return buffer.getvalue()


class FakeResponse:
    def __init__(self, body: bytes = b"", text: str = "", url: str = ""):
        self.body = body
        self.text = text
        self.url = url

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        return None

    def iter_content(self, size):
        for i in range(0, len(self.body), size):
            yield self.body[i : i + size]


class FakeSession:
    def __init__(self):
        self.requests: list[tuple[str, int]] = []
        self.headers: dict[str, str] = {}

    def get(self, url, **kwargs):
        return FakeResponse(text=FORM_PAGE, url=url)

    def post(self, url, **kwargs):
        code = kwargs["params"]["gnoyr_VQ"]
        year = int(kwargs["data"]["cboYear"])
        self.requests.append((code, year))
        return FakeResponse(body=make_zip(code, year))


def files(path):
    return sorted(p.name for p in path.iterdir())


@pytest.mark.parametrize("key", ["p12", "p6", "p10", "b43"])
def test_collect_writes_only_into_the_dataset_folder_and_counts_reuse(key, tmp_path, monkeypatch):
    session = FakeSession()
    monkeypatch.setattr(business_download.requests, "Session", lambda: session)

    def run(**kwargs):
        return business_download.collect(
            root=tmp_path, start_year=2021, end_year=2022, datasets=[key], **kwargs
        )

    first = run()

    assert first == {"downloaded": 2, "reused": 0}
    assert session.requests == [(FORM_CODES[key], 2021), (FORM_CODES[key], 2022)]
    assert files(tmp_path) == [key]
    assert files(tmp_path / key) == ["2021.parquet", "2022.parquet", "manifest.json"]
    assert sorted(read_manifest(tmp_path / key)) == ["2021", "2022"]

    second = run()

    assert second == {"downloaded": 0, "reused": 2}
    assert len(session.requests) == 2

    forced = run(force=True)

    assert forced == {"downloaded": 2, "reused": 0}
    assert session.requests[2:] == [(FORM_CODES[key], 2021), (FORM_CODES[key], 2022)]
    assert files(tmp_path) == [key]
    assert files(tmp_path / key) == ["2021.parquet", "2022.parquet", "manifest.json"]


def test_collect_fetches_every_form_dataset_from_its_own_downloader(tmp_path, monkeypatch):
    session = FakeSession()
    monkeypatch.setattr(business_download.requests, "Session", lambda: session)

    counts = business_download.collect(
        root=tmp_path,
        start_year=2021,
        end_year=2021,
        datasets=["p12", "p6", "p10", "b43"],
    )

    assert counts == {"downloaded": 4, "reused": 0}
    assert session.requests == [("FMI", 2021), ("FME", 2021), ("GDF", 2021), ("GEH", 2021)]
    assert files(tmp_path) == ["b43", "p10", "p12", "p6"]


def test_collect_names_an_unknown_dataset(tmp_path):
    with pytest.raises(ValueError, match=r"Unknown datasets: \['custom'\]"):
        business_download.collect(
            root=tmp_path, start_year=2021, end_year=2021, datasets=["p12", "custom"]
        )

    assert list(tmp_path.iterdir()) == []


def test_collect_rejects_an_end_year_before_the_start_year(tmp_path):
    with pytest.raises(ValueError, match="end year must not precede start year"):
        business_download.collect(root=tmp_path, start_year=2022, end_year=2021, datasets=["p12"])
