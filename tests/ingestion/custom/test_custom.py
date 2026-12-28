import hashlib
import json

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.ingestion.common.manifest import read_manifest
from airline_research.ingestion.custom import CBD_SCHEMA, ingest_custom, read_custom

EXPECTED_TYPES = {
    "carrier": pa.string(),
    "carrier_name": pa.string(),
    "year": pa.int32(),
    "airport": pa.string(),
    "airport_rank": pa.float64(),
    "departures": pa.float64(),
    "distance_to_cbd_miles": pa.float64(),
    "notes": pa.string(),
    "cbd_name": pa.string(),
    "distance_method": pa.string(),
    "source_url": pa.string(),
}
HEADER = list(EXPECTED_TYPES)
ROW_A = (
    'AA,American Airlines Inc.,2021,DFW,1.0,127812.0,21.3,"OSM point, rounded.","Dallas, Texas",'
    "OSRM driving distance,https://example.org/a?x=1%2C2"
)
ROW_B = (
    'DL,Delta Air Lines Inc.,2022,ATL,1.0,200000.0,10.5,"note","Atlanta, Georgia",'
    "OSRM driving distance,https://example.org/b"
)


def write_csv(path, rows=(ROW_A, ROW_B), header=HEADER):
    path.write_text("\n".join([",".join(header), *rows]) + "\n")
    return path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def listing(folder):
    return sorted(p.name for p in folder.iterdir())


def test_schema_pins_every_name_and_type_in_order():
    assert CBD_SCHEMA.names == HEADER
    assert {f.name: f.type for f in CBD_SCHEMA} == EXPECTED_TYPES


def test_ingest_writes_parquet_and_manifest_and_leaves_csv_alone(tmp_path):
    folder = tmp_path / "data"
    folder.mkdir()
    csv = write_csv(folder / "airport_cbd_distances.csv")
    before = csv.read_bytes()

    period = ingest_custom(csv, folder)

    assert period == "airport_cbd_distances"
    assert csv.read_bytes() == before
    assert listing(folder) == [
        "airport_cbd_distances.csv",
        "airport_cbd_distances.parquet",
        "manifest.json",
    ]
    record = read_manifest(folder)[period]
    assert record.rows == 2
    assert record.source_sha256 == sha(csv)
    assert record.url == "airport_cbd_distances.csv"
    assert record.sha256 == sha(folder / "airport_cbd_distances.parquet")
    table = pq.read_table(folder / "airport_cbd_distances.parquet")
    assert table.schema.equals(CBD_SCHEMA)
    assert table.column("cbd_name").to_pylist() == ["Dallas, Texas", "Atlanta, Georgia"]


def test_read_returns_only_requested_columns_in_schema_types(tmp_path):
    csv = write_csv(tmp_path / "airport_cbd_distances.csv")
    ingest_custom(csv, tmp_path)

    frame = read_custom(tmp_path, ["year", "distance_to_cbd_miles"])

    assert list(frame.columns) == ["year", "distance_to_cbd_miles"]
    assert frame["year"].dtype == "int32"
    assert frame["distance_to_cbd_miles"].dtype == "float64"
    assert frame["year"].tolist() == [2021, 2022]
    assert list(read_custom(tmp_path).columns) == HEADER


def test_read_refuses_when_not_ingested(tmp_path):
    with pytest.raises(
        ValueError, match=r"not in the manifest.*uv run airline-research ingest --only custom"
    ):
        read_custom(tmp_path)


def test_read_refuses_when_csv_changed_since_ingest(tmp_path):
    csv = write_csv(tmp_path / "airport_cbd_distances.csv")
    ingest_custom(csv, tmp_path)
    write_csv(csv, rows=(ROW_A,))

    with pytest.raises(
        ValueError,
        match=r"changed since it was ingested.*uv run airline-research ingest --only custom",
    ):
        read_custom(tmp_path)


def test_read_accepts_again_after_reingest(tmp_path):
    csv = write_csv(tmp_path / "airport_cbd_distances.csv")
    ingest_custom(csv, tmp_path)
    write_csv(csv, rows=(ROW_A,))
    ingest_custom(csv, tmp_path)

    assert len(read_custom(tmp_path)) == 1


def test_read_accepts_the_parquet_when_csv_is_gone(tmp_path):
    csv = write_csv(tmp_path / "airport_cbd_distances.csv")
    ingest_custom(csv, tmp_path)
    csv.unlink()

    assert len(read_custom(tmp_path)) == 2


@pytest.mark.parametrize("damage", [lambda p: p.unlink(), lambda p: p.write_bytes(b"other")])
def test_read_refuses_a_missing_or_damaged_parquet_without_csv(tmp_path, damage):
    csv = write_csv(tmp_path / "airport_cbd_distances.csv")
    ingest_custom(csv, tmp_path)
    csv.unlink()
    damage(tmp_path / "airport_cbd_distances.parquet")

    with pytest.raises(
        ValueError, match=r"missing or damaged.*uv run airline-research ingest --only custom"
    ):
        read_custom(tmp_path)


def test_csv_outside_folder_is_found_by_relative_url(tmp_path):
    source = tmp_path / "manual"
    source.mkdir()
    csv = write_csv(source / "airport_cbd_distances.csv")
    out = tmp_path / "raw"
    ingest_custom(csv, out)

    assert len(read_custom(out)) == 2
    assert listing(out) == ["airport_cbd_distances.parquet", "manifest.json"]


@pytest.mark.parametrize(
    ("header", "rows", "message"),
    [
        (HEADER[:-1], (ROW_A.rsplit(",", 1)[0],), r"missing \['source_url'\]"),
        ([*HEADER, "extra"], (ROW_A + ",x",), r"unexpected \['extra'\]"),
    ],
)
def test_bad_header_names_the_column_and_writes_nothing(tmp_path, header, rows, message):
    csv = write_csv(tmp_path / "in.csv", rows=rows, header=header)
    folder = tmp_path / "out"

    with pytest.raises(ValueError, match=message):
        ingest_custom(csv, folder)

    assert listing(folder) == []


def test_unparseable_value_names_the_column_and_keeps_earlier_ingest(tmp_path):
    folder = tmp_path / "data"
    folder.mkdir()
    csv = write_csv(folder / "airport_cbd_distances.csv")
    ingest_custom(csv, folder)
    parquet_before = (folder / "airport_cbd_distances.parquet").read_bytes()
    manifest_before = (folder / "manifest.json").read_text()
    bad = write_csv(tmp_path / "bad.csv", rows=(ROW_A.replace(",21.3,", ",far,"),))

    with pytest.raises(ValueError, match="distance_to_cbd_miles"):
        ingest_custom(bad, folder)

    assert (folder / "airport_cbd_distances.parquet").read_bytes() == parquet_before
    assert (folder / "manifest.json").read_text() == manifest_before
    assert listing(folder) == [
        "airport_cbd_distances.csv",
        "airport_cbd_distances.parquet",
        "manifest.json",
    ]


def test_unparseable_value_on_first_ingest_writes_no_manifest_entry(tmp_path):
    folder = tmp_path / "out"
    bad = write_csv(tmp_path / "bad.csv", rows=(ROW_A.replace(",2021,", ",twenty,"),))

    with pytest.raises(ValueError, match="year"):
        ingest_custom(bad, folder)

    assert listing(folder) == []
    assert (
        not (folder / "manifest.json").exists()
        or not json.loads((folder / "manifest.json").read_text())["periods"]
    )
