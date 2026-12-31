import math

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import pytest

from airline_research.util import parquet_tables
from airline_research.util.parquet_tables import read_table, write_table

NA = pd.NA
NAN = float("nan")


def prep_table() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "quarter": pd.Series([2, 1, 3], dtype="int8"),
            "flights": pd.Series([7, 5, 6], dtype="int64"),
            "seats": [1.5, NAN, 0.1 + 0.2],
            "carrier": ["ZZ", "AA", "MQ"],
            "name": pd.Series(["Zed", NA, "Envoy"], dtype="string"),
            "month": pd.period_range("2021-11", periods=3, freq="M"),
            "period": pd.period_range("2021Q4", periods=3, freq="Q"),
            "distance": pd.Series([802.5, NA, NAN], dtype=object),
            "method": pd.Series(["direct", NAN, "mixed"], dtype=object),
            "city": pd.Series([NA, "Dallas", NA], dtype=object),
            "count": pd.Series([1, NA, 3], dtype=object),
            "flag": pd.Series([True, None, False], dtype=object),
            "empty": pd.Series([NA, NA, NA], dtype=object),
            "blank": pd.Series([NAN, NA, NAN], dtype=object),
        }
    )


def markers(column: pd.Series) -> list[object]:
    """Make ``pd.NA``, NaN, None and each value type compare unequal to one another."""
    return [
        "NA"
        if value is NA
        else "NaN"
        if isinstance(value, float) and math.isnan(value)
        else (type(value).__name__, value)
        for value in column
    ]


def assert_same(actual: pd.DataFrame, expected: pd.DataFrame) -> None:
    pd.testing.assert_frame_equal(actual, expected, check_exact=True, check_index_type=True)
    for name in expected.columns[expected.dtypes == np.dtype(object)]:
        assert markers(actual[name]) == markers(expected[name]), name


def test_write_table_creates_one_file_per_table(tmp_path):
    path = write_table(prep_table(), "ulcc", "markets", base_dir=tmp_path)

    assert path == tmp_path / "ulcc" / "markets.parquet"
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == [path]


def test_read_table_returns_the_written_table(tmp_path):
    frame = prep_table()

    write_table(frame, "flights", "route_quarters", base_dir=tmp_path)

    assert_same(read_table("flights", "route_quarters", base_dir=tmp_path), frame)


@pytest.mark.parametrize(
    "frame",
    [
        prep_table().iloc[0:0],
        prep_table().set_index("carrier"),
        prep_table().iloc[[2, 0]],
    ],
    ids=["no rows", "named index", "reordered rows"],
)
def test_read_table_keeps_the_shape_of_the_frame(tmp_path, frame):
    write_table(frame, "ulcc", "markets", base_dir=tmp_path)

    assert_same(read_table("ulcc", "markets", base_dir=tmp_path), frame)


@pytest.mark.parametrize("ordered", [False, True])
@pytest.mark.parametrize("rows", [0, 2])
def test_category_column_without_values_stays_a_category(tmp_path, rows, ordered):
    empty = pd.CategoricalDtype(pd.Index([], dtype=object), ordered=ordered)
    frame = pd.DataFrame(
        {
            "flights": range(rows),
            "region": pd.Series([None] * rows, dtype=empty),
            "city": pd.Series([NA] * rows, dtype=object),
        }
    )

    write_table(frame, "flights", "route_quarters", base_dir=tmp_path)

    actual = read_table("flights", "route_quarters", base_dir=tmp_path)
    assert actual["region"].dtype == empty
    assert_same(actual, frame)


def test_object_column_types_stay_readable_without_read_table(tmp_path):
    path = write_table(prep_table(), "flights", "route_quarters", base_dir=tmp_path)

    schema = pq.read_schema(path)

    assert str(schema.field("distance").type) == "double"
    assert str(schema.field("method").type) == "string"
    assert schema.names == list(prep_table().columns)


def test_second_write_replaces_the_table(tmp_path):
    write_table(prep_table(), "ulcc", "markets", base_dir=tmp_path)
    replacement = pd.DataFrame({"carrier": ["B6"]})

    write_table(replacement, "ulcc", "markets", base_dir=tmp_path)

    assert_same(read_table("ulcc", "markets", base_dir=tmp_path), replacement)


@pytest.mark.parametrize("failing", ["write_table", "replace"])
def test_failed_write_leaves_the_earlier_file(tmp_path, monkeypatch, failing):
    path = write_table(prep_table(), "ulcc", "markets", base_dir=tmp_path)
    before = path.read_bytes()

    def fail(*args, **kwargs):
        if failing == "write_table":
            args[1].write_bytes(b"partial")
        raise OSError("disk full")

    monkeypatch.setattr(
        parquet_tables.pq if failing == "write_table" else parquet_tables.os, failing, fail
    )

    with pytest.raises(OSError, match="disk full"):
        write_table(pd.DataFrame({"carrier": ["B6"]}), "ulcc", "markets", base_dir=tmp_path)

    assert path.read_bytes() == before
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.parametrize(
    "frame",
    [
        pd.DataFrame({"pair": [("AAA", "BBB")]}),
        pd.DataFrame({"pair": [frozenset({"AAA"})]}),
        pd.DataFrame({"mixed": pd.Series(["a", 1], dtype=object)}),
        pd.DataFrame({"mixed": pd.Series([1, 2.0], dtype=object)}),
        pd.DataFrame({"mixed": pd.Series(["a", None, NA], dtype=object)}),
        pd.DataFrame({"period": pd.Series([pd.Period("2021Q1"), NA], dtype=object)}),
        pd.DataFrame({"big": pd.Series([2**70], dtype=object)}),
        pd.DataFrame([[1, 2]], columns=["a", "a"]),
        pd.DataFrame({"a": [1, 2]}, index=pd.Index(["x", NAN], dtype=object)),
        pd.DataFrame({"when": np.array(["2021-01-01"], dtype="datetime64[s]")}),
    ],
    ids=[
        "tuple",
        "frozenset",
        "text and number",
        "int and float",
        "two missing kinds",
        "object periods",
        "oversized int",
        "repeated column name",
        "missing value in an object index",
        "second resolution",
    ],
)
def test_table_that_would_change_is_refused(tmp_path, frame):
    path = write_table(prep_table(), "ulcc", "markets", base_dir=tmp_path)
    before = path.read_bytes()

    with pytest.raises(ValueError, match="ulcc/markets cannot be written"):
        write_table(frame, "ulcc", "markets", base_dir=tmp_path)

    assert path.read_bytes() == before
    assert list(path.parent.iterdir()) == [path]


def test_read_back_that_differs_is_refused(tmp_path, monkeypatch):
    frame = pd.DataFrame({"count": pd.Series([1], dtype=object)})
    monkeypatch.setattr(parquet_tables, "_read", lambda path: frame.astype(float).astype(object))

    with pytest.raises(ValueError, match="changes value types"):
        write_table(frame, "ulcc", "markets", base_dir=tmp_path)

    assert list((tmp_path / "ulcc").iterdir()) == []
