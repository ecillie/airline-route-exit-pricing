import zipfile
from collections import Counter

import pyarrow as pa
import pyarrow.parquet as pq

from airline_research.ingestion.common.typed_parquet import convert_zip_member_to_parquet
from airline_research.ingestion.on_time.schema import MARKETING_SCHEMA


def test_marketing_schema_has_the_files_119_columns():
    names = MARKETING_SCHEMA.names
    assert len(names) == len(set(names)) == 119
    assert (names[0], names[15], names[-1]) == ("Year", "Operating_Airline", "Duplicate")
    assert Counter(field.type for field in MARKETING_SCHEMA) == {
        pa.int64(): 25,
        pa.float64(): 63,
        pa.string(): 31,
    }


def test_stray_header_space_and_trailing_unnamed_column_convert(tmp_path):
    values = {pa.int64(): "7", pa.float64(): "1.50", pa.string(): '"0900"'}
    header = [
        f'"{name} "' if name == "Operating_Airline" else f'"{name}"'
        for name in MARKETING_SCHEMA.names
    ]
    row = [values[field.type] for field in MARKETING_SCHEMA]
    source = tmp_path / "marketing.zip"
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("flights.csv", f"{','.join(header)},\n{','.join(row)},\n")
    destination = tmp_path / "marketing.parquet"

    rows = convert_zip_member_to_parquet(source, destination, MARKETING_SCHEMA, ignore_columns=[""])

    table = pq.read_table(destination)
    assert rows == 1
    assert table.schema.equals(MARKETING_SCHEMA)
    assert table["Operating_Airline"].to_pylist() == ["0900"]
