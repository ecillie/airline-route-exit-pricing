import pandas as pd
import pytest

from airline_research.cleaning import output
from airline_research.cleaning.output import read_table, write_table
from airline_research.util.paths import cleaned_dir


def prep_table() -> pd.DataFrame:
    return pd.DataFrame(
        {"carrier": ["ZZ", "AA"], "city": pd.Series([pd.NA, "Dallas"], dtype=object)}
    )


def test_base_dir_defaults_to_cleaned_dir(tmp_path, monkeypatch):
    assert output.cleaned_dir is cleaned_dir
    monkeypatch.setattr(output, "cleaned_dir", lambda: tmp_path)

    path = write_table(prep_table(), "ulcc", "markets")

    assert path == tmp_path / "ulcc" / "markets.parquet"
    pd.testing.assert_frame_equal(read_table("ulcc", "markets"), prep_table())


def test_given_base_dir_is_used_instead_of_cleaned_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(output, "cleaned_dir", lambda: pytest.fail("cleaned_dir was used"))

    path = write_table(prep_table(), "ulcc", "markets", base_dir=tmp_path)

    assert path == tmp_path / "ulcc" / "markets.parquet"
    pd.testing.assert_frame_equal(read_table("ulcc", "markets", base_dir=tmp_path), prep_table())
