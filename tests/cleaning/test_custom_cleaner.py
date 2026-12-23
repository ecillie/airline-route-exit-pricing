import pytest

from airline_research.cleaning.custom import load_cbd_distances
from airline_research.ingestion.custom import ingest_custom, read_custom

NAMES = (
    "carrier carrier_name year airport airport_rank departures distance_to_cbd_miles notes "
    "cbd_name distance_method source_url"
).split()

# Padded, lowercase, blank and repeated rows: all of them must come back untouched.
ROWS = [
    " aa ,american,2021, dfw ,1.0,127812.0,21.3,note,Dallas,driving,https://example.org/a",
    ",,2021,ATL,,,,,,,",
    ",,2021,ATL,,,,,,,",
]


def snapshot(folder):
    return {path.name: path.read_bytes() for path in folder.iterdir()}


@pytest.fixture
def folder(tmp_path):
    csv = tmp_path / "airport_cbd_distances.csv"
    csv.write_text("\n".join([",".join(NAMES), *ROWS]) + "\n")
    ingest_custom(csv, tmp_path)
    return tmp_path


def test_returns_every_row_untouched_and_writes_nothing(folder):
    before = snapshot(folder)

    frame = load_cbd_distances(folder)

    assert snapshot(folder) == before
    assert list(frame.columns) == NAMES
    assert len(frame) == 3
    assert frame["carrier"].tolist() == [" aa ", "", ""]
    assert frame.loc[0, "airport"] == " dfw "
    assert frame["distance_to_cbd_miles"].isna().tolist() == [False, True, True]


def test_keeps_ingested_types(folder):
    frame = load_cbd_distances(folder)

    assert frame.dtypes.tolist() == read_custom(folder).dtypes.tolist()
    assert str(frame["year"].dtype) == "int32"
    assert str(frame["departures"].dtype) == "float64"


def test_returns_requested_columns_in_the_requested_order(folder):
    frame = load_cbd_distances(folder, columns=["year", "airport"])

    assert list(frame.columns) == ["year", "airport"]
    assert frame.loc[0].tolist() == [2021, " dfw "]


@pytest.mark.parametrize("name", ["CARRIER", "nope"])
def test_unknown_column_name_raises(folder, name):
    with pytest.raises(ValueError, match=name):
        load_cbd_distances(folder, columns=["year", name])


def test_distances_not_in_manifest_raise_the_reader_error(tmp_path):
    with pytest.raises(ValueError) as expected:
        read_custom(tmp_path)
    before = snapshot(tmp_path)

    with pytest.raises(ValueError) as raised:
        load_cbd_distances(tmp_path)

    assert str(raised.value) == str(expected.value)
    assert snapshot(tmp_path) == before
