import argparse
from pathlib import Path

import pandas as pd
import pytest

from airline_research.business_model.cli import build_parser, run
from airline_research.business_model.domain import (
    BusinessModelOptions,
    OnTimeCarrierBasis,
)
from airline_research.business_model.scoring import ScoreResults, score_business_models
from airline_research.business_model.use_cases import (
    BusinessModelDependencies,
    run_business_model_analysis,
)


@pytest.fixture
def prepared_metrics(tmp_path: Path) -> Path:
    path = tmp_path / "metrics.csv"
    pd.DataFrame(
        {
            "carrier": ["AA", "F9", "NK"],
            "year": [2021, 2021, 2021],
            "unit_cost_per_asm_cents": [20.0, 10.0, 10.0],
        }
    ).to_csv(path, index=False)
    return path


@pytest.fixture
def prepared_dependencies() -> BusinessModelDependencies:
    def unused_default_ontime() -> list[str]:
        raise AssertionError("Prepared metrics unexpectedly resolved source inputs")

    def unused_build(**kwargs: object) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, int]]:
        raise AssertionError(f"Prepared metrics unexpectedly built raw sources: {kwargs}")

    def unused_publish(frame: pd.DataFrame, output_dir: Path) -> None:
        raise AssertionError("Prepared metrics unexpectedly published a CBD template")

    return BusinessModelDependencies(
        read_prepared=pd.read_csv,
        default_ontime=unused_default_ontime,
        build_raw=unused_build,
        publish_cbd_template=unused_publish,
        score=score_business_models,
    )


def test_prepared_path_scores_without_raw_source_access(
    prepared_metrics: Path, prepared_dependencies: BusinessModelDependencies
) -> None:
    options = BusinessModelOptions(metrics_csv=prepared_metrics, strict=True)
    raw, airports, build, results = run_business_model_analysis(options, prepared_dependencies)
    assert len(raw) == 3
    assert airports.empty
    assert build == {}
    assert results.carrier_scores["score_complete"].eq(False).all()


def test_source_path_preserves_explicit_empty_ontime_and_carriers() -> None:
    raw = pd.DataFrame({"carrier": ["F9"], "year": [2021]})
    airports = pd.DataFrame({"airport": ["AAA"]})
    published: list[pd.DataFrame] = []

    def unused_read(path: Path) -> pd.DataFrame:
        raise AssertionError(f"Raw path unexpectedly read prepared metrics: {path}")

    def unused_default_ontime() -> list[str]:
        raise AssertionError("Explicit on-time selection was replaced")

    def build_raw(**kwargs: object) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, int]]:
        assert kwargs["ontime_inputs"] == ()
        assert kwargs["carriers"] == {" f9 "}
        assert type(kwargs["ontime_carrier_basis"]) is str
        assert kwargs["ontime_carrier_basis"] == "marketing"
        return raw, airports, {"t100_rows": 1}

    def score(actual_raw: pd.DataFrame, *, decimals: int, strict: bool) -> ScoreResults:
        assert actual_raw is raw
        assert decimals == 2
        assert strict is False
        assert len(published) == 1
        assert published[0] is airports
        return score_business_models(raw, decimals=decimals, strict=strict)

    def publish(frame: pd.DataFrame, output_dir: Path) -> None:
        assert frame is airports
        published.append(frame)

    dependencies = BusinessModelDependencies(
        read_prepared=unused_read,
        default_ontime=unused_default_ontime,
        build_raw=build_raw,
        publish_cbd_template=publish,
        score=score,
    )
    options = BusinessModelOptions(
        on_time=(),
        carriers=(" f9 ",),
        on_time_carrier_basis=OnTimeCarrierBasis.MARKETING,
        percentile_decimals=2,
    )
    actual_raw, actual_airports, build, _ = run_business_model_analysis(options, dependencies)
    assert actual_raw is raw
    assert actual_airports is airports
    assert build == {"t100_rows": 1}


def test_legacy_namespace_run_writes_expected_products(
    prepared_metrics: Path, tmp_path: Path
) -> None:
    output_dir = tmp_path / "results"
    args = build_parser().parse_args(
        ["--metrics-csv", str(prepared_metrics), "--output-dir", str(output_dir)]
    )
    diagnostics = run(args)
    assert diagnostics["carrier_years"] == 3
    assert {path.name for path in output_dir.iterdir()} == {
        "carrier_year_raw_metrics.csv",
        "carrier_year_metric_scores.csv",
        "carrier_year_index_scores.csv",
        "carrier_spectrum_scores.csv",
        "metric_coverage.csv",
        "metric_definitions.csv",
        "spectrum_summary.csv",
        "diagnostics.json",
    }


def test_prepared_namespace_keeps_source_fields_optional(
    prepared_metrics: Path, tmp_path: Path
) -> None:
    args = argparse.Namespace(
        output_dir=tmp_path / "partial",
        metrics_csv=prepared_metrics,
        start_year=None,
        end_year=None,
        carriers=None,
        min_departures=1_000,
        min_db1b_quarters=4,
        min_ontime_months=12,
        on_time_carrier_basis="operating",
        percentile_decimals=3,
        strict=False,
    )
    assert run(args)["carrier_years"] == 3
