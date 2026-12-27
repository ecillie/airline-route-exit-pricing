import json
from pathlib import Path

import pandas as pd
import pytest

from airline_research.util import log
from airline_research.util.parquet_tables import write_table


def entries(path: Path | None) -> list[dict]:
    assert path is not None
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_writing_a_table_records_where_it_went_and_its_size(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    log_file = log.configure()
    frame = pd.DataFrame({"route": ["BOS-MCO", "DEN-LAS", "JFK-LAX"], "exits": [0, 1, 0]})

    written = write_table(frame, "route_exits", "events", base_dir=tmp_path)

    [entry] = entries(log_file)
    assert entry["level"] == "DEBUG"
    assert entry["path"] == str(written)
    assert (entry["rows"], entry["columns"]) == (3, 2)
    assert (entry["topic"], entry["table"]) == ("route_exits", "events")
    assert capsys.readouterr().err == ""


def test_a_refused_write_records_no_table(tmp_path: Path) -> None:
    log_file = log.configure()
    mixed = pd.DataFrame({"value": pd.Series(["a", 1], dtype=object)})

    with pytest.raises(ValueError):
        write_table(mixed, "route_exits", "events", base_dir=tmp_path)

    assert entries(log_file) == []
