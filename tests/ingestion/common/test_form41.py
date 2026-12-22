import io
import zipfile

import pytest
import requests

from airline_research.ingestion.common.form41 import FORM_URL, Form41Request, fetch_form41

LANDING_URL = FORM_URL + "?QO_fu146_anzr=Nv4+yvr14&gnoyr_VQ=FIL"
LANDING_PAGE = (
    '<form name="Form1">'
    '<input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="vs&amp;1" />'
    '<input type="hidden" name="__VIEWSTATEGENERATOR" id="__VIEWSTATEGENERATOR" value="gen" />'
    '<input type="hidden" name="__EVENTVALIDATION" id="__EVENTVALIDATION" value="ev" />'
    "</form>"
)
REQUEST = Form41Request(
    key="t_f41_demo",
    form_code="XYZ",
    table_parameter="Nv4+yvr14",
    fields=("AIRLINE_ID", "OP_REVENUES"),
)


def zip_bytes() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("data.csv", "A,B\n1,2\n")
    return buffer.getvalue()


class FakeResponse:
    def __init__(
        self,
        *,
        body: bytes = b"",
        text: str = "",
        url: str = "",
        status: int = 200,
        fail_after_first_chunk: bool = False,
    ):
        self.body = body
        self.text = text
        self.url = url
        self.status = status
        self.fail_after_first_chunk = fail_after_first_chunk
        self.chunk_sizes: list[int] = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        if self.status >= 400:
            raise requests.HTTPError(f"{self.status} Server Error")

    def iter_content(self, size):
        self.chunk_sizes.append(size)
        yield self.body[:3]
        if self.fail_after_first_chunk:
            raise requests.ConnectionError("connection reset")
        yield self.body[3:]


class FakeSession:
    def __init__(self, landing: FakeResponse, posted: FakeResponse):
        self.landing = landing
        self.posted = posted
        self.calls: list[tuple[str, str, dict]] = []

    def get(self, url, **kwargs):
        self.calls.append(("GET", url, kwargs))
        return self.landing

    def post(self, url, **kwargs):
        self.calls.append(("POST", url, kwargs))
        return self.posted


def session(
    *, body: bytes | None = None, landing: FakeResponse | None = None, **post_kwargs
) -> FakeSession:
    landing = landing or FakeResponse(text=LANDING_PAGE, url=LANDING_URL)
    return FakeSession(
        landing, FakeResponse(body=zip_bytes() if body is None else body, **post_kwargs)
    )


def test_fetch_sends_one_get_and_one_post_with_the_form_values(tmp_path):
    fake = session()
    destination = tmp_path / "out.zip"

    source = fetch_form41(fake, REQUEST, 2021, destination)

    assert source == FORM_URL
    assert [(method, url) for method, url, _ in fake.calls] == [
        ("GET", FORM_URL),
        ("POST", FORM_URL),
    ]
    params = {"QO_fu146_anzr": "Nv4+yvr14", "gnoyr_VQ": "XYZ"}
    get_kwargs, post_kwargs = fake.calls[0][2], fake.calls[1][2]
    assert get_kwargs["params"] == params
    assert post_kwargs["params"] == params
    data = post_kwargs["data"]
    assert data["__VIEWSTATE"] == "vs&1"
    assert data["__VIEWSTATEGENERATOR"] == "gen"
    assert data["__EVENTVALIDATION"] == "ev"
    assert data["btnDownload"] == "Download"
    assert data["cboGeography"] == "All"
    assert data["cboYear"] == "2021"
    assert data["cboPeriod"] == "All"
    assert data["AIRLINE_ID"] == "on"
    assert data["OP_REVENUES"] == "on"
    assert post_kwargs["headers"] == {"Referer": LANDING_URL}
    assert "headers" not in get_kwargs
    assert zipfile.is_zipfile(destination)
    assert destination.read_bytes() == zip_bytes()


def test_fetch_streams_in_one_mebibyte_chunks(tmp_path):
    fake = session()

    fetch_form41(fake, REQUEST, 2021, tmp_path / "out.zip")

    assert fake.posted.chunk_sizes == [1024 * 1024]
    assert fake.calls[1][2]["stream"] is True


def test_fetch_uses_the_requests_own_form_code_and_fields(tmp_path):
    other = Form41Request(key="t_f41_other", form_code="QQQ", table_parameter="tp", fields=("F",))
    fake = session()

    fetch_form41(fake, other, 2022, tmp_path / "out.zip")

    post_kwargs = fake.calls[1][2]
    assert post_kwargs["params"] == {"QO_fu146_anzr": "tp", "gnoyr_VQ": "QQQ"}
    assert post_kwargs["data"]["cboYear"] == "2022"
    assert post_kwargs["data"]["F"] == "on"
    assert "AIRLINE_ID" not in post_kwargs["data"]


def test_html_body_raises_naming_form_and_year_and_leaves_no_file(tmp_path):
    destination = tmp_path / "out.zip"
    fake = session(body=b"<html>Please try again</html>")

    with pytest.raises(
        RuntimeError, match="BTS returned something other than a zip for t_f41_demo 2021"
    ):
        fetch_form41(fake, REQUEST, 2021, destination)

    assert not destination.exists()


def test_html_body_leaves_the_destination_directory_empty(tmp_path):
    fake = session(body=b"<html></html>")

    with pytest.raises(RuntimeError):
        fetch_form41(fake, REQUEST, 2021, tmp_path / "out.zip")

    assert list(tmp_path.iterdir()) == []


def test_landing_without_form_state_raises_and_sends_no_post(tmp_path):
    fake = session(landing=FakeResponse(text="<html>maintenance</html>", url=LANDING_URL))
    destination = tmp_path / "out.zip"

    with pytest.raises(RuntimeError, match="Could not find __VIEWSTATE on the BTS t_f41_demo form"):
        fetch_form41(fake, REQUEST, 2021, destination)

    assert [method for method, _, _ in fake.calls] == ["GET"]
    assert not destination.exists()


def test_landing_http_error_raises_and_sends_no_post(tmp_path):
    fake = session(landing=FakeResponse(text=LANDING_PAGE, url=LANDING_URL, status=503))
    destination = tmp_path / "out.zip"

    with pytest.raises(requests.HTTPError, match="503 Server Error"):
        fetch_form41(fake, REQUEST, 2021, destination)

    assert [method for method, _, _ in fake.calls] == ["GET"]
    assert not destination.exists()


def test_post_http_error_raises_and_leaves_no_file(tmp_path):
    fake = session(status=500)
    destination = tmp_path / "out.zip"

    with pytest.raises(requests.HTTPError, match="500 Server Error"):
        fetch_form41(fake, REQUEST, 2021, destination)

    assert not destination.exists()


def test_stream_interrupted_midway_leaves_no_partial_file(tmp_path):
    fake = session(fail_after_first_chunk=True)
    destination = tmp_path / "out.zip"

    with pytest.raises(requests.ConnectionError, match="connection reset"):
        fetch_form41(fake, REQUEST, 2021, destination)

    assert not destination.exists()
