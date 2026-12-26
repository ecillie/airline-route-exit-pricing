import pytest
import requests

from airline_research.ingestion.thesis_construction import download, download_thesis_construction

INPUTS = ["db1b", "t100_mark", "gdp", "jet_fuel"]


@pytest.fixture
def calls(monkeypatch):
    """Replace the four downloads; ``errors`` maps an input to what its download raises."""
    made: dict[str, tuple] = {}
    errors: dict[str, Exception] = {}

    def fake(name):
        def run(folder, *, session=None, **kwargs):
            made[name] = (folder, kwargs)
            if name in errors:
                raise errors[name]
            return [name]

        return run

    for name in INPUTS:
        monkeypatch.setattr(download, f"download_{name}", fake(name))
    return made, errors


def test_each_input_goes_to_the_folder_of_its_source(tmp_path, calls):
    made, _ = calls

    fetched = download_thesis_construction(tmp_path / "thesis_construction")

    assert fetched == [f"{name}/{name}" for name in INPUTS]
    assert {name: folder for name, (folder, _) in made.items()} == {
        name: tmp_path / name for name in INPUTS
    }
    assert made["db1b"][1] == {"start": "2021Q4", "end": "2023Q4"}
    assert made["t100_mark"][1] == {"start": "2021", "end": "2023"}
    assert not (tmp_path / "thesis_construction").exists()


@pytest.mark.parametrize(
    ("error", "raised"),
    [(requests.ConnectionError("reset"), RuntimeError), (ValueError("columns"), ValueError)],
)
def test_a_failed_input_is_named_after_the_others_run(tmp_path, calls, error, raised):
    made, errors = calls
    errors["db1b"] = error

    with pytest.raises(raised, match=rf"db1b \({type(error).__name__}: {error}\)"):
        download_thesis_construction(tmp_path / "thesis_construction")

    assert list(made) == INPUTS
