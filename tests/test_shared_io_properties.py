"""Property checks for shared BTS identifiers and airport pairs."""

import gzip
import tempfile
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
from hypothesis import given
from hypothesis import strategies as st

from airline_research.bts import canonical_airport_pair
from airline_research.shared_io.services import read_source_table_chunks
from airline_research.shared_io.util import normalize_bts_column_name


@dataclass(slots=True, kw_only=True, frozen=True)
class UnmanagedStore:
    cache_root: Path

    def registered(self, directory: Path) -> list[Path]:
        return []

    def managed(self, path: Path) -> bool:
        return False

    def read_chunks(
        self,
        path: Path,
        *,
        wanted_columns: set[str] | None,
        chunksize: int,
    ) -> Iterable[pd.DataFrame]:
        raise AssertionError("unmanaged test sources must use the shared reader")


@given(st.text())
def test_bts_column_normalization_is_idempotent(column: str) -> None:
    normalized = normalize_bts_column_name(column)
    assert normalize_bts_column_name(normalized) == normalized
    assert set(normalized) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")


@given(
    origin=st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ", min_size=3, max_size=3),
    destination=st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ", min_size=3, max_size=3),
)
def test_undirected_airport_pair_is_symmetric(origin: str, destination: str) -> None:
    forward = canonical_airport_pair(pd.Series([origin]), pd.Series([destination]))
    reversed_pair = canonical_airport_pair(
        pd.Series([destination]), pd.Series([origin])
    )
    for left, right in zip(forward, reversed_pair, strict=True):
        pd.testing.assert_series_equal(left, right)
    assert forward[0].iloc[0] <= forward[1].iloc[0]


@given(st.lists(st.integers(min_value=0, max_value=999), min_size=1, max_size=10))
def test_source_formats_preserve_integer_rows(values: list[int]) -> None:
    expected = pd.DataFrame({"VALUE": values})
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        csv = root / "values.csv"
        compressed = root / "values.csv.gz"
        archive = root / "values.zip"
        parquet = root / "values.parquet"
        csv_bytes = expected.to_csv(index=False).encode()
        csv.write_bytes(csv_bytes)
        with gzip.open(compressed, "wb") as stream:
            stream.write(csv_bytes)
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("values.csv", csv_bytes)
        expected.to_parquet(parquet, index=False)
        store = UnmanagedStore(cache_root=root / "cache")
        for path in (csv, compressed, archive, parquet):
            actual = pd.concat(
                read_source_table_chunks(
                    path,
                    wanted_columns={"VALUE"},
                    chunksize=3,
                    store=store,
                ),
                ignore_index=True,
            )
            pd.testing.assert_frame_equal(actual, expected)
