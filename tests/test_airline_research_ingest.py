import io
import re
import shutil
import zipfile
from urllib.parse import parse_qs, urlsplit

import pytest
import requests

from airline_research import cli
from airline_research.ingestion import (
    airports,
    b43,
    custom,
    db1b,
    p6,
    p10,
    p12,
    t100,
    t100_mark,
)
from airline_research.ingestion.common.manifest import read_manifest
from airline_research.ingestion.on_time.schema import MARKETING_SCHEMA

SCHEMAS = {
    "on_time": MARKETING_SCHEMA,
    "t100": t100.T100_SCHEMA,
    "t100_mark": t100_mark.T100_MARK_SCHEMA,
    "db1b": db1b.DB1B_SCHEMA,
    "p12": p12.P12_SCHEMA,
    "p6": p6.P6_SCHEMA,
    "p10": p10.P10_SCHEMA,
    "b43": b43.B43_SCHEMA,
    "airports": airports.MASTER_SCHEMA,
}
FRED_SOURCES = {"GDP": "gdp", "WPU057203": "jet_fuel"}
SOURCES = [*SCHEMAS, *FRED_SOURCES.values()]
FORM_CODES = {
    "FIM": "t100",
    "FIL": "t100_mark",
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


def fred_csv(url: str) -> str:
    """FRED's answer for a series address: one value on the first day of each month asked about."""
    query = parse_qs(urlsplit(url).query)
    series = query["id"][0]
    stamp = query.get("vintage_date", ["2026-12-01"])[0].replace("-", "")
    months = [f"{year}-{month:02d}-01" for year in (2021, 2022, 2023) for month in range(1, 13)]
    return "".join([f"observation_date,{series}_{stamp}\n", *(f"{day},1.0\n" for day in months)])


def make_zip(source: str) -> bytes:
    """A one-row archive of empty cells under the source's real header."""
    names = list(SCHEMAS[source].names)
    # DB1B and On-Time rows end in a comma, which reads as an unnamed column.
    if source in ("db1b", "on_time"):
        names.append("")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(f"{source}.csv", ",".join(names) + "\n" + "," * (len(names) - 1) + "\n")
    return buffer.getvalue()


class FakeResponse:
    def __init__(self, body: bytes = b"", text: str = "", url: str = "", status_code: int = 200):
        self.status_code = status_code
        self.body = body
        self.text = text
        self.content = text.encode()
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
        if "On_Time_Marketing" in url:
            year, month = map(int, re.search(r"_(\d{4})_(\d+)\.zip$", url).groups())
            # BTS has published up to December 2025.
            if year > 2025:
                return FakeResponse(status_code=404)
            return self._archive("on_time", f"{year}-{month:02d}")
        if "DB1BMarket_" in url:
            year, quarter = url.rsplit("DB1BMarket_", 1)[1].removesuffix(".zip").split("_")
            return self._archive("db1b", f"{year}Q{quarter}")
        if "alfredgraph" in url:
            source = FRED_SOURCES[parse_qs(urlsplit(url).query)["id"][0]]
            self.requested.append((source, source))
            return FakeResponse(text=fred_csv(url))
        return FakeResponse(text=FORM_PAGE, url=url)

    def post(self, url, **kwargs):
        source = FORM_CODES[kwargs["params"]["gnoyr_VQ"]]
        data = kwargs["data"]
        if source == "airports":
            period = "master"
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


def main(argv: list[str]) -> None:
    """The command without the volume; ``test_cli_volume.py`` covers the volume."""
    cli.main([*argv, "--local-only"])


def count_lines(capsys) -> list[str]:
    """The download counts the terminal showed since the last read, without the times."""
    lines = capsys.readouterr().err.splitlines()
    return [line.split(" ", 1)[1] for line in lines if " downloaded, " in line]


@pytest.fixture
def raw(tmp_path, monkeypatch):
    """A raw-data folder holding the hand-kept CSV the custom source reads."""
    # A folder of its own, because the commands' log file goes in tmp_path.
    root = tmp_path / "raw"
    monkeypatch.setattr("airline_research.ingestion.run_all.raw_dir", lambda: root)
    monkeypatch.setattr("airline_research.ingestion.run_all.time.sleep", lambda seconds: None)
    folder = root / "custom"
    folder.mkdir(parents=True)
    row = "AA,American,2021,DFW,1.0,10.0,21.3,note,Dallas,driving,https://example.org"
    header = ",".join(custom.CBD_SCHEMA.names)
    (folder / "airport_cbd_distances.csv").write_text(f"{header}\n{row}\n")
    return root


@pytest.fixture
def bts(monkeypatch):
    session = FakeBts()

    class Session:
        """Stays a class, as annotations naming ``requests.Session`` need."""

        def __new__(cls):
            return session

    monkeypatch.setattr(requests, "Session", Session)
    monkeypatch.setattr(
        "airline_research.ingestion.on_time.download._this_month", lambda: "2026-02"
    )
    return session


def test_ingest_downloads_every_source(raw, bts):
    main(["ingest"])

    assert {source for source, _ in bts.requested} == set(SOURCES)
    assert not (raw / "thesis_construction").exists()
    # One more than the distinct archives: On-Time asks for its newest month to find it.
    assert len(bts.requested) == len(set(bts.requested)) + 1
    assert (raw / "custom" / "airport_cbd_distances.parquet").is_file()


@pytest.mark.parametrize("source", SOURCES)
def test_only_downloads_that_source(source, raw, bts):
    main(["ingest", "--only", source])

    assert {name for name, _ in bts.requested} == {source}
    assert sorted(path.name for path in raw.iterdir()) == sorted({"custom", source})


@pytest.mark.parametrize(
    ("source", "years", "periods"),
    [
        # The newest month is asked for first, to see that BTS has published it.
        (
            "on_time",
            ["--start-year", "2022", "--end-year", "2022"],
            ["2022-12", *MONTHS_2022],
        ),
        ("db1b", ["--start-year", "2022", "--end-year", "2022"], QUARTERS_2022),
        ("t100", ["--start-year", "2022", "--end-year", "2023"], ["2022", "2023"]),
        ("t100_mark", ["--start-year", "2022", "--end-year", "2022"], ["2022"]),
        ("p12", ["--start-year", "2024"], ["2024", "2025"]),
        ("p6", ["--end-year", "2022"], ["2021", "2022"]),
        ("p10", ["--start-year", "2026", "--end-year", "2026"], ["2026"]),
        ("b43", ["--start-year", "2023", "--end-year", "2023"], ["2023"]),
    ],
)
def test_years_limit_what_is_downloaded(source, years, periods, raw, bts):
    main(["ingest", "--only", source, *years])

    assert bts.periods(source) == periods
    assert sorted(read_manifest(raw / source)) == sorted(set(periods))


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


@pytest.mark.parametrize("source", ["gdp", "jet_fuel"])
@pytest.mark.usefixtures("raw")
def test_force_downloads_a_fred_series_again(source, bts):
    main(["ingest", "--only", source])
    main(["ingest", "--only", source])
    assert bts.periods(source) == [source]

    main(["ingest", "--only", source, "--force"])

    assert bts.periods(source) == [source, source]


def test_thesis_construction_fills_its_inputs_once(raw, bts, capsys):
    main(["ingest", "--only", "thesis_construction"])
    first = list(bts.requested)
    main(["ingest", "--only", "thesis_construction"])

    assert bts.requested == first
    assert bts.periods("db1b") == ["2021Q4", *QUARTERS_2022, *(f"2023Q{q}" for q in range(1, 5))]
    assert bts.periods("t100_mark") == ["2021", "2022", "2023"]
    assert {source for source, _ in first} == {"db1b", "t100_mark", "gdp", "jet_fuel"}
    assert sorted(path.name for path in raw.iterdir()) == [
        "custom",
        "db1b",
        "gdp",
        "jet_fuel",
        "t100_mark",
    ]
    assert count_lines(capsys) == [
        "INFO ingestion/thesis_construction  14 downloaded, 0 reused",
        "INFO ingestion/thesis_construction  0 downloaded, 14 reused",
    ]


def test_thesis_retry_counts_what_the_failed_attempt_saved(raw, bts, capsys):
    bts.broken = {"2022": 1}

    main(["ingest", "--only", "thesis_construction"])

    assert bts.periods("t100_mark") == ["2021", "2022", "2022", "2023"]
    assert count_lines(capsys) == ["INFO ingestion/thesis_construction  14 downloaded, 0 reused"]


@pytest.mark.parametrize("option", [["--force"], ["--start-year", "2022"]], ids=str)
def test_thesis_construction_takes_no_force_or_years(option, raw, bts):
    with pytest.raises(SystemExit) as exit_info:
        main(["ingest", "--only", "thesis_construction", *option])

    assert "thesis_construction" in str(exit_info.value.code)
    assert bts.requested == []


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
    assert count_lines(capsys) == ["INFO ingestion/p12  5 downloaded, 0 reused"]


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

    assert sorted(path.name for path in root.iterdir()) == sorted([*SOURCES, "custom"])
    assert all(read_manifest(root / source) for source in SOURCES)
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
