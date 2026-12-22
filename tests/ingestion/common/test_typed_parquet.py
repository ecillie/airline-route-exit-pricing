import zipfile
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.ingestion.common.typed_parquet import convert_zip_member_to_parquet

SCHEMA = pa.schema([("id", pa.int64()), ("fare", pa.float64()), ("carrier", pa.string())])


def make_zip(path: Path, members: dict[str, str]) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in members.items():
            archive.writestr(name, text)
    return path


def test_writes_one_file_with_exact_schema(tmp_path):
    source = make_zip(tmp_path / "a.zip", {"a.csv": "id,fare,carrier\n1,2.5,NK\n2,,F9\n"})
    destination = tmp_path / "out" / "a.parquet"

    rows = convert_zip_member_to_parquet(source, destination, SCHEMA)

    table = pq.read_table(destination)
    assert rows == 2
    assert table.schema.equals(SCHEMA)
    assert table.to_pylist() == [
        {"id": 1, "fare": 2.5, "carrier": "NK"},
        {"id": 2, "fare": None, "carrier": "F9"},
    ]
    assert [p.name for p in destination.parent.iterdir()] == ["a.parquet"]


def test_output_follows_schema_column_order(tmp_path):
    source = make_zip(tmp_path / "a.zip", {"a.csv": "carrier,id,fare\nNK,1,2.5\n"})
    destination = tmp_path / "a.parquet"

    convert_zip_member_to_parquet(source, destination, SCHEMA)

    assert pq.read_table(destination).schema.equals(SCHEMA)


@pytest.mark.parametrize(
    ("header", "named"),
    [("id,fare,carrier,extra", "extra"), ("id,fare", "carrier")],
)
def test_column_mismatch_names_column_and_leaves_nothing(tmp_path, header, named):
    row = ",".join("1" for _ in header.split(","))
    source = make_zip(tmp_path / "a.zip", {"a.csv": f"{header}\n{row}\n"})
    destination = tmp_path / "out" / "a.parquet"

    with pytest.raises(ValueError, match=named):
        convert_zip_member_to_parquet(source, destination, SCHEMA)

    assert list(destination.parent.iterdir()) == []


def test_late_conversion_error_leaves_no_partial_file(tmp_path):
    lines = [f"{i},1.5,NK" for i in range(5000)] + ["notanint,1.5,NK"]
    source = make_zip(tmp_path / "a.zip", {"a.csv": "id,fare,carrier\n" + "\n".join(lines) + "\n"})
    destination = tmp_path / "out" / "a.parquet"

    with pytest.raises(pa.ArrowInvalid):
        convert_zip_member_to_parquet(source, destination, SCHEMA, block_bytes=4096)

    assert list(destination.parent.iterdir()) == []


def test_failure_keeps_existing_destination(tmp_path):
    destination = tmp_path / "a.parquet"
    good = make_zip(tmp_path / "good.zip", {"a.csv": "id,fare,carrier\n1,2.5,NK\n"})
    bad = make_zip(tmp_path / "bad.zip", {"a.csv": "id,fare\n1,2.5\n"})
    convert_zip_member_to_parquet(good, destination, SCHEMA)

    with pytest.raises(ValueError):
        convert_zip_member_to_parquet(bad, destination, SCHEMA)

    assert pq.read_table(destination).num_rows == 1


def test_large_csv_streams_in_batches_and_matches_source(tmp_path):
    expected = [(i, i / 4, f"C{i % 7}") for i in range(20000)]
    text = "id,fare,carrier\n" + "".join(f"{i},{f},{c}\n" for i, f, c in expected)
    source = make_zip(tmp_path / "a.zip", {"a.csv": text})
    destination = tmp_path / "a.parquet"

    rows = convert_zip_member_to_parquet(source, destination, SCHEMA, block_bytes=16 * 1024)

    parquet = pq.ParquetFile(destination)
    assert rows == 20000
    assert parquet.metadata.num_row_groups > 1
    got = pq.read_table(destination).to_pydict()
    assert list(zip(got["id"], got["fare"], got["carrier"], strict=True)) == expected


def test_member_selection(tmp_path):
    csv = "id,fare,carrier\n1,2.5,NK\n"
    two = make_zip(tmp_path / "two.zip", {"a.csv": csv, "b.csv": csv})
    none = make_zip(tmp_path / "none.zip", {"readme.pdf": "x"})
    destination = tmp_path / "a.parquet"

    with pytest.raises(ValueError):
        convert_zip_member_to_parquet(two, destination, SCHEMA)
    with pytest.raises(ValueError):
        convert_zip_member_to_parquet(none, destination, SCHEMA)
    assert convert_zip_member_to_parquet(two, destination, SCHEMA, member="b.csv") == 1
    with pytest.raises(ValueError):
        convert_zip_member_to_parquet(two, destination, SCHEMA, member="c.csv")


TRAILING = "id,fare,carrier,\n1,2.5,NK,\n2,,F9,\n"


def test_ignore_columns_skips_unnamed_trailing_column(tmp_path):
    source = make_zip(tmp_path / "a.zip", {"a.csv": TRAILING})
    destination = tmp_path / "a.parquet"

    rows = convert_zip_member_to_parquet(source, destination, SCHEMA, ignore_columns=[""])

    table = pq.read_table(destination)
    assert rows == 2
    assert table.schema.equals(SCHEMA)
    assert table.to_pylist() == [
        {"id": 1, "fare": 2.5, "carrier": "NK"},
        {"id": 2, "fare": None, "carrier": "F9"},
    ]


def test_trailing_column_without_ignore_still_fails_naming_it(tmp_path):
    source = make_zip(tmp_path / "a.zip", {"a.csv": TRAILING})
    destination = tmp_path / "out" / "a.parquet"

    with pytest.raises(ValueError, match=r"unexpected \['']"):
        convert_zip_member_to_parquet(source, destination, SCHEMA)

    assert list(destination.parent.iterdir()) == []


def test_ignore_does_not_relax_other_unexpected_columns(tmp_path):
    source = make_zip(tmp_path / "a.zip", {"a.csv": "id,fare,carrier,extra,\n1,2.5,NK,x,\n"})
    destination = tmp_path / "a.parquet"

    with pytest.raises(ValueError, match="extra"):
        convert_zip_member_to_parquet(source, destination, SCHEMA, ignore_columns=[""])


@pytest.mark.parametrize("ignored", ["absent", "fare"])
def test_ignore_of_missing_or_required_column_raises(tmp_path, ignored):
    source = make_zip(tmp_path / "a.zip", {"a.csv": TRAILING})
    destination = tmp_path / "out" / "a.parquet"

    with pytest.raises(ValueError, match=ignored):
        convert_zip_member_to_parquet(source, destination, SCHEMA, ignore_columns=["", ignored])

    assert list(destination.parent.iterdir()) == []
