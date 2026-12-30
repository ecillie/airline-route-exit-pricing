"""Which sources each cleaning topic needs, and when a published source is complete."""

import pytest

from airline_research.cleaning.raw_sources import (
    REQUIRED_THROUGH,
    TOPIC_SOURCES,
    IncompleteSourceError,
    periods_to_fetch,
)

YEARS = ["2021", "2022", "2023", "2024", "2025"]
MONTHS = [f"{year}-{month:02d}" for year in YEARS for month in range(1, 13)]
DB1B_QUARTERS = [f"{year}Q{q}" for year in YEARS for q in range(1, 5)][:18]  # to 2025Q2
THESIS_QUARTERS = DB1B_QUARTERS[3:12]  # 2021Q4 to 2023Q4
COMPLETE = {
    "t100": YEARS,
    "db1b": DB1B_QUARTERS,
    "on_time": MONTHS,
    "p12": YEARS,
    "p6": YEARS,
    "p10": YEARS,
    "b43": YEARS,
    "custom": ["airport_cbd_distances"],
}


def error_for(topic: str, source: str, published: list[str]) -> str:
    with pytest.raises(IncompleteSourceError) as raised:
        periods_to_fetch(topic, source, published)
    return str(raised.value)


def test_each_topic_needs_the_sources_of_the_readme_table():
    assert {topic: set(sources) for topic, sources in TOPIC_SOURCES.items()} == {
        "route_exits": {"t100", "on_time"},
        "ulcc": {"t100", "db1b"},
        "business_model": {"t100", "db1b", "on_time", "p12", "p6", "p10", "b43", "custom"},
        "thesis_construction": {"db1b", "t100_mark", "gdp", "jet_fuel"},
    }


@pytest.mark.parametrize("source", COMPLETE)
def test_a_complete_source_gives_every_published_period_sorted(source):
    published = list(reversed(COMPLETE[source]))

    assert periods_to_fetch("business_model", source, published) == COMPLETE[source]


@pytest.mark.parametrize("source", COMPLETE)
def test_every_missing_period_is_named_with_the_source_and_the_ingest_command(source):
    complete = COMPLETE[source]
    absent = sorted({complete[0], complete[len(complete) // 2], complete[-1]})

    message = error_for("business_model", source, [p for p in complete if p not in absent])

    assert f"{source} periods {', '.join(absent)};" in message
    assert f"airline-research ingest --only {source}`" in message


@pytest.mark.parametrize(
    ("source", "later", "gap"),
    [
        ("t100", "2027", "2026"),
        ("db1b", "2025Q4", "2025Q3"),
        ("on_time", "2026-02", "2026-01"),
    ],
)
def test_a_gap_before_the_newest_published_period_is_missing(source, later, gap):
    message = error_for("business_model", source, [*COMPLETE[source], later])

    assert f"{source} periods {gap};" in message


def test_periods_outside_the_default_range_are_fetched_too():
    published = ["2019", *YEARS, "2026"]

    assert periods_to_fetch("ulcc", "t100", published) == published


def test_on_time_is_required_through_december_2025():
    assert REQUIRED_THROUGH == "2025-12"


def test_volume_without_2025q1_is_complete_for_the_thesis_but_not_for_ulcc():
    published = [quarter for quarter in DB1B_QUARTERS if quarter != "2025Q1"]

    assert periods_to_fetch("thesis_construction", "db1b", published) == THESIS_QUARTERS
    assert "db1b periods 2025Q1;" in error_for("ulcc", "db1b", published)


@pytest.mark.parametrize(
    ("source", "published", "expected"),
    [
        ("t100_mark", YEARS, ["2021", "2022", "2023"]),
        ("gdp", ["gdp"], ["gdp"]),
        ("jet_fuel", ["jet_fuel"], ["jet_fuel"]),
    ],
)
def test_the_thesis_gets_only_its_own_periods(source, published, expected):
    assert periods_to_fetch("thesis_construction", source, published) == expected


@pytest.mark.parametrize(
    ("source", "published", "missing"),
    [
        ("db1b", THESIS_QUARTERS[1:], "2021Q4"),
        ("t100_mark", ["2021", "2022"], "2023"),
        ("gdp", [], "gdp"),
        ("jet_fuel", [], "jet_fuel"),
    ],
)
def test_the_thesis_fails_when_one_of_its_periods_is_missing(source, published, missing):
    message = error_for("thesis_construction", source, published)

    assert f"{source} periods {missing};" in message
    assert f"ingest --only {source}`" in message


def test_missing_airport_distances_say_how_to_publish_or_to_make_the_template():
    message = error_for("business_model", "custom", [])

    assert "hand-made CSV" in message
    assert "ingest --only custom" in message
    assert "airport template" in message
    assert "--local-only" in message


def test_other_sources_do_not_mention_the_template():
    assert "template" not in error_for("business_model", "p12", [])
