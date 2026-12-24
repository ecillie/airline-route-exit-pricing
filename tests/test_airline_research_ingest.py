import io
import shutil
import zipfile

import pytest
import requests

from airline_research.cli import main
from airline_research.ingestion import airports, b43, custom, db1b, on_time, p6, p10, p12, t100
from airline_research.ingestion.common.manifest import read_manifest

SCHEMAS = {
    "on_time": on_time.ON_TIME_SCHEMA,
    "t100": t100.T100_SCHEMA,
    "db1b": db1b.DB1B_SCHEMA,
    "p12": p12.P12_SCHEMA,
    "p6": p6.P6_SCHEMA,
    "p10": p10.P10_SCHEMA,
    "b43": b43.B43_SCHEMA,
    "airports": airports.MASTER_SCHEMA,
}
FORM_CODES = {
    "FGK": "on_time",
    "FIM": "t100",
    "FMI": "p12",
    "FME": "p6",
    "GDF": "p10",
    "GEH": "b43",
    "FLL": "airports",
}
YEARS = ["2021", "2022", "2023", "2024", "2025"]
MONTHS_2022 = [f"2022-{month:02d}" for month in range(1, 13)]
QUARTERS_2022 = [f"2022Q{quarter}" for quarter in range(1, 5)]
FORM_PAGE = "".join(
    f'<input type="hidden" name="{name}" value="x" />'
    for name in ("__VIEWSTATE", "__VIEWSTATEGENERATOR", "__EVENTVALIDATION")
)


def make_zip(source: str) -> bytes:
    """A one-row archive of empty cells under the source's real header."""
    names = list(SCHEMAS[source].names)
    # DB1B rows end in a comma, which reads as an unnamed column.
    if source == "db1b":
        names.append("")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(f"{source}.csv", ",".join(names) + "\n" + "," * (len(names) - 1) + "\n")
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
        yield self.body


class FakeBts:
    """Serves every source; ``requested`` lists each archive asked for as (source, period).

    A period in ``broken`` fails that many of its next requests.
    """

    def __init__(self):
        self.headers: dict[str, str] = {}
        self.requested: list[tuple[str, str]] = []
        self.broken: dict[str, int] = {}

    def get(self, url, **kwargs):
        if "DB1BMarket_" in url:
            year, quarter = url.rsplit("DB1BMarket_", 1)[1].removesuffix(".zip").split("_")
            return self._archive("db1b", f"{year}Q{quarter}")
        return FakeResponse(text=FORM_PAGE, url=url)

    def post(self, url, **kwargs):
        source = FORM_CODES[kwargs["params"]["gnoyr_VQ"]]
        data = kwargs["data"]
        if source == "airports":
            period = "master"
        elif source == "on_time":
            period = f"{data['cboYear']}-{int(data['cboPeriod']):02d}"
        else:
            period = data["cboYear"]
        return self._archive(source, period)

    def periods(self, source: str) -> list[str]:
        return [period for name, period in self.requested if name == source]

    def _archive(self, source: str, period: str) -> FakeResponse:
        self.requested.append((source, period))
        if self.broken.get(period):
            self.broken[period] -= 1
            raise requests.ConnectionError("reset")
        return FakeResponse(body=make_zip(source))


@pytest.fixture
def raw(tmp_path, monkeypatch):
    """A raw-data folder holding the hand-kept CSV the custom source reads."""
    monkeypatch.setattr("airline_research.ingestion.run_all.raw_dir", lambda: tmp_path)
    monkeypatch.setattr("airline_research.ingestion.run_all.time.sleep", lambda seconds: None)
    folder = tmp_path / "custom"
    folder.mkdir()
    row = "AA,American,2021,DFW,1.0,10.0,21.3,note,Dallas,driving,https://example.org"
    header = ",".join(custom.CBD_SCHEMA.names)
    (folder / "airport_cbd_distances.csv").write_text(f"{header}\n{row}\n")
    return tmp_path


@pytest.fixture
def bts(monkeypatch):
    session = FakeBts()

    class Session:
        """Stays a class, as annotations naming ``requests.Session`` need."""

        def __new__(cls):
            return session

    monkeypatch.setattr(requests, "Session", Session)
    return session


def test_ingest_downloads_every_source(raw, bts):
    main(["ingest"])

    assert list(dict.fromkeys(source for source, _ in bts.requested)) == list(SCHEMAS)
    assert (raw / "custom" / "airport_cbd_distances.parquet").is_file()


@pytest.mark.parametrize("source", SCHEMAS)
def test_only_downloads_that_source(source, raw, bts):
    main(["ingest", "--only", source])

    assert {name for name, _ in bts.requested} == {source}
    assert sorted(path.name for path in raw.iterdir()) == sorted({"custom", source})


@pytest.mark.parametrize(
    ("source", "years", "periods"),
    [
        ("on_time", ["--start-year", "2022", "--end-year", "2022"], MONTHS_2022),
        ("db1b", ["--start-year", "2022", "--end-year", "2022"], QUARTERS_2022),
        ("t100", ["--start-year", "2022", "--end-year", "2023"], ["2022", "2023"]),
        ("p12", ["--start-year", "2024"], ["2024", "2025"]),
        ("p6", ["--end-year", "2022"], ["2021", "2022"]),
        ("p10", ["--start-year", "2026", "--end-year", "2026"], ["2026"]),
        ("b43", ["--start-year", "2023", "--end-year", "2023"], ["2023"]),
    ],
)
def test_years_limit_what_is_downloaded(source, years, periods, raw, bts):
    main(["ingest", "--only", source, *years])

    assert bts.periods(source) == periods
    assert sorted(read_manifest(raw / source)) == periods


@pytest.mark.parametrize("source", ["p12", "p6", "p10", "b43"])
def test_force_downloads_again_only_the_years_asked_for(source, raw, bts):
    main(["ingest", "--only", source])
    main(["ingest", "--only", source])
    assert bts.periods(source) == YEARS
    bts.requested.clear()

    main(["ingest", "--only", source, "--start-year", "2022", "--end-year", "2023", "--force"])

    assert bts.periods(source) == ["2022", "2023"]
    assert sorted(read_manifest(raw / source)) == YEARS
    assert all((raw / source / f"{year}.parquet").is_file() for year in YEARS)


@pytest.mark.usefixtures("raw")
def test_force_without_years_downloads_the_whole_default_range_again(bts):
    main(["ingest", "--only", "t100"])
    bts.requested.clear()

    main(["ingest", "--only", "t100", "--force"])

    assert bts.periods("t100") == YEARS


@pytest.mark.usefixtures("raw")
def test_force_refetches_the_airport_master_table(bts):
    main(["ingest", "--only", "airports"])
    main(["ingest", "--only", "airports"])
    assert bts.periods("airports") == ["master"]

    main(["ingest", "--only", "airports", "--force"])

    assert bts.periods("airports") == ["master", "master"]


def test_forced_retry_does_not_repeat_the_periods_already_refetched(raw, bts, capsys):
    main(["ingest", "--only", "p12"])
    bts.requested.clear()
    bts.broken = {"2023": 1}
    capsys.readouterr()

    main(["ingest", "--only", "p12", "--force"])

    assert bts.periods("p12") == ["2021", "2022", "2023", "2023", "2024", "2025"]
    assert capsys.readouterr().out.splitlines()[-1] == "p12: 5 downloaded, 0 reused"


def test_failed_force_keeps_the_files_of_the_periods_not_yet_reached(raw, bts):
    main(["ingest", "--only", "p12"])
    bts.broken = {"2022": 3}

    with pytest.raises(SystemExit):
        main(["ingest", "--only", "p12", "--force"])

    kept = [year for year in YEARS if (raw / "p12" / f"{year}.parquet").is_file()]
    assert kept == ["2021", "2023", "2024", "2025"]


def test_root_writes_the_raw_data_under_that_folder(raw, bts, tmp_path_factory):
    root = tmp_path_factory.mktemp("elsewhere")

    main(["ingest", "--only", "p12", "--root", str(root)])

    assert sorted(read_manifest(root / "p12")) == YEARS
    assert [path.name for path in raw.iterdir()] == ["custom"]


def test_root_without_only_writes_every_source_under_that_folder(raw, bts, tmp_path_factory):
    root = tmp_path_factory.mktemp("elsewhere")
    shutil.copytree(raw / "custom", root / "custom")

    main(["ingest", "--root", str(root)])

    assert sorted(path.name for path in root.iterdir()) == sorted([*SCHEMAS, "custom"])
    assert all(read_manifest(root / source) for source in SCHEMAS)
    assert (root / "custom" / "airport_cbd_distances.parquet").is_file()
    assert [path.relative_to(raw).as_posix() for path in sorted(raw.rglob("*"))] == [
        "custom",
        "custom/airport_cbd_distances.csv",
    ]


@pytest.mark.parametrize(
    "option", [["--start-year", "2022"], ["--end-year=2022"], ["--force"]], ids=str
)
def test_option_without_only_is_rejected(option, raw, bts, capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["ingest", *option])

    assert exit_info.value.code != 0
    flag = option[0].split("=")[0]
    assert f"{flag} needs --only with a source name" in capsys.readouterr().err
    assert bts.requested == []


@pytest.mark.parametrize("source", ["airports", "custom"])
@pytest.mark.parametrize("flag", ["--start-year", "--end-year"])
def test_year_on_a_source_without_periods_is_rejected_in_one_line(source, flag, raw, bts):
    with pytest.raises(SystemExit) as exit_info:
        main(["ingest", "--only", source, flag, "2022"])

    message = exit_info.value.code
    assert isinstance(message, str)
    assert f"not '{source}'" in message
    assert "\n" not in message
    assert bts.requested == []
    assert [path.name for path in raw.iterdir()] == ["custom"]


@pytest.mark.parametrize("force", [[], ["--force"]], ids=["plain", "forced"])
def test_end_year_before_the_start_year_downloads_nothing(force, raw, bts):
    with pytest.raises(SystemExit) as exit_info:
        main(["ingest", "--only", "p12", "--start-year", "2023", "--end-year", "2022", *force])

    assert "Reversed year range" in str(exit_info.value.code)
    assert bts.requested == []
