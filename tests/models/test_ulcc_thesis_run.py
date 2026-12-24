"""The ulcc thesis adaptation run over the earlier runs' tables, and its command."""

import pytest
from test_ulcc_followup_run import TREATED, write_matching

from airline_research.cli import main
from airline_research.models.ulcc.followup import run_ulcc_followup
from airline_research.models.ulcc.thesis_adaptation import run, run_ulcc_thesis_adaptation
from airline_research.util.parquet_tables import read_table

TABLES = (
    "fare_analysis_cells",
    "fare_trends",
    "fare_event_study",
    "fare_joint_leads",
    "fare_buildup",
    "airport_demand_cells",
    "airport_demand_trends",
    "adjacent_route_post_effect",
    "selected_sample_event_time_counts",
)
# Every exit keeps all nine quarters around it.
FARE_CELLS = 9 * len(TREATED)
COMMAND = ["model", "--only", "ulcc_thesis_adaptation"]


def write_followup(tmp_path):
    models = write_matching(tmp_path)
    run_ulcc_followup(base_dir=models)
    return models


def shrink_the_fixed_sample(monkeypatch, models):
    monkeypatch.setattr(run, "models_dir", lambda: models)
    monkeypatch.setattr(run, "_SELECTED_EXITS", len(TREATED))
    monkeypatch.setattr(run, "_FARE_CELLS", FARE_CELLS)


def test_writes_every_table_without_csv(tmp_path, monkeypatch):
    models = write_followup(tmp_path)
    shrink_the_fixed_sample(monkeypatch, models)

    paths = run_ulcc_thesis_adaptation()

    output = models / "ulcc" / "thesis_adaptation"
    assert paths == {name: output / f"{name}.parquet" for name in TABLES}
    assert set(output.iterdir()) == set(paths.values())
    assert not list(models.rglob("*.csv"))
    cells = read_table("ulcc/thesis_adaptation", "fare_analysis_cells", base_dir=models)
    assert len(cells) == FARE_CELLS
    assert cells[["passenger_difference", "seat_difference"]].notna().all().all()
    demand = read_table("ulcc/thesis_adaptation", "airport_demand_cells", base_dir=models)
    assert len(demand) == FARE_CELLS
    assert (demand["national_passengers"] > 0).all()
    counts = read_table(
        "ulcc/thesis_adaptation", "selected_sample_event_time_counts", base_dir=models
    )
    assert counts.equals(read_table("ulcc/followup", "event_time_counts", base_dir=models))


def test_command_replaces_results_and_prints_the_sample(tmp_path, monkeypatch, capsys):
    models = write_followup(tmp_path)
    shrink_the_fixed_sample(monkeypatch, models)
    trends = models / "ulcc" / "thesis_adaptation" / "fare_trends.parquet"
    trends.parent.mkdir()
    trends.write_text("stale")

    main(COMMAND)

    assert len(read_table("ulcc/thesis_adaptation", "fare_trends", base_dir=models)) == 9
    chosen = read_table("ulcc/followup", "preselected_controls", base_dir=models)
    assert capsys.readouterr().out == (
        f"Selected {len(TREATED)} exits, {chosen['market'].nunique()} distinct controls, "
        f"{FARE_CELLS} fare cells, {FARE_CELLS} demand cells.\n"
    )


@pytest.mark.parametrize(
    ("missing", "command"),
    [
        ("market_quarter_panel", "uv run airline-research model --only ulcc_exits"),
        ("matched_control_pairs", "uv run airline-research model --only ulcc_matching"),
        (
            "followup/cell_audit",
            "uv run airline-research model --only ulcc_followup",
        ),
    ],
)
def test_command_before_an_earlier_stage_says_what_to_run(tmp_path, monkeypatch, missing, command):
    models = write_followup(tmp_path)
    (models / "ulcc" / f"{missing}.parquet").unlink()
    shrink_the_fixed_sample(monkeypatch, models)

    with pytest.raises(SystemExit) as raised:
        main(COMMAND)

    message = str(raised.value)
    assert str(models / "ulcc" / f"{missing}.parquet") in message
    assert command in message
    assert not (models / "ulcc" / "thesis_adaptation").exists()


def test_rejects_a_sample_other_than_the_fixed_one(tmp_path):
    models = write_followup(tmp_path)

    with pytest.raises(ValueError, match="87 exits"):
        run_ulcc_thesis_adaptation(base_dir=models)

    assert not (models / "ulcc" / "thesis_adaptation").exists()


@pytest.mark.parametrize(
    "option", ["--input-dir", "--followup-dir", "--risk-set-dir", "--output-dir"]
)
def test_command_rejects_folder_options(option, capsys):
    with pytest.raises(SystemExit):
        main([*COMMAND, option, "x"])

    assert "unrecognized arguments" in capsys.readouterr().err
