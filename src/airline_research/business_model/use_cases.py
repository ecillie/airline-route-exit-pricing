"""Injected loading and scoring for business-model analysis."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

import pandas as pd

from .domain import BusinessModelOptions
from .scoring import ScoreResults


@runtime_checkable
class RawMetricBuilder(Protocol):
    def __call__(
        self,
        *,
        t100_inputs: Sequence[str | Path],
        db1b_inputs: Sequence[str | Path] | None,
        ontime_inputs: Sequence[str | Path] | None,
        p12_inputs: Sequence[str | Path] | None,
        p6_inputs: Sequence[str | Path] | None,
        p10_inputs: Sequence[str | Path] | None,
        b43_inputs: Sequence[str | Path] | None,
        cbd_path: str | Path | None,
        start_year: int | None,
        end_year: int | None,
        carriers: set[str] | None,
        min_departures: float,
        min_db1b_quarters: int,
        min_ontime_months: int,
        ontime_carrier_basis: str,
    ) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, int]]: ...


@runtime_checkable
class SpectrumScorer(Protocol):
    def __call__(
        self, raw_metrics: pd.DataFrame, /, *, decimals: int | None, strict: bool
    ) -> ScoreResults: ...


@dataclass(slots=True, kw_only=True, frozen=True)
class BusinessModelDependencies:
    read_prepared: Callable[[Path], pd.DataFrame]
    default_ontime: Callable[[], list[str]]
    build_raw: RawMetricBuilder
    publish_cbd_template: Callable[[pd.DataFrame, Path], None]
    score: SpectrumScorer


def run_business_model_analysis(
    options: BusinessModelOptions, dependencies: BusinessModelDependencies
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, int], ScoreResults]:
    build_diagnostics: dict[str, int] = {}
    if options.metrics_csv is not None:
        raw_metrics = dependencies.read_prepared(options.metrics_csv.expanduser())
        top_airports = pd.DataFrame()
    else:
        ontime_inputs = (
            options.on_time
            if options.on_time is not None
            else dependencies.default_ontime()
        )
        carriers = (
            set(options.carriers)
            if options.carriers is not None and len(options.carriers) > 0
            else None
        )
        raw_metrics, top_airports, build_diagnostics = dependencies.build_raw(
            t100_inputs=options.t100,
            db1b_inputs=options.db1b,
            ontime_inputs=ontime_inputs,
            p12_inputs=options.p12,
            p6_inputs=options.p6,
            p10_inputs=options.p10,
            b43_inputs=options.b43,
            cbd_path=options.cbd_distances,
            start_year=options.start_year,
            end_year=options.end_year,
            carriers=carriers,
            min_departures=options.min_departures,
            min_db1b_quarters=options.min_db1b_quarters,
            min_ontime_months=options.min_ontime_months,
            ontime_carrier_basis=options.on_time_carrier_basis.value,
        )
        if not top_airports.empty:
            dependencies.publish_cbd_template(
                top_airports, options.output_dir.expanduser()
            )
    results = dependencies.score(
        raw_metrics,
        decimals=options.percentile_decimals,
        strict=options.strict,
    )
    return raw_metrics, top_airports, build_diagnostics, results
