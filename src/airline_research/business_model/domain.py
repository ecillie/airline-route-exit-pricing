"""Typed options for business-model spectrum scoring."""

import argparse
from dataclasses import dataclass
from enum import StrEnum, auto
from pathlib import Path


class OnTimeCarrierBasis(StrEnum):
    OPERATING = auto()
    MARKETING = auto()


@dataclass(slots=True, kw_only=True, frozen=True)
class BusinessModelOptions:
    t100: tuple[str, ...] = ("data/raw/t100",)
    db1b: tuple[str, ...] = ("data/raw/db1b",)
    on_time: tuple[str, ...] | None = None
    p12: tuple[str, ...] = ("data/raw/business_model/p12",)
    p6: tuple[str, ...] = ("data/raw/business_model/p6",)
    p10: tuple[str, ...] = ("data/raw/business_model/p10",)
    b43: tuple[str, ...] = ("data/raw/business_model/b43",)
    cbd_distances: Path = Path("data/manual/airport_cbd_distances.csv")
    metrics_csv: Path | None = None
    start_year: int | None = None
    end_year: int | None = None
    carriers: tuple[str, ...] | None = None
    min_departures: float = 1_000
    min_db1b_quarters: int = 4
    min_ontime_months: int = 12
    on_time_carrier_basis: OnTimeCarrierBasis = OnTimeCarrierBasis.OPERATING
    percentile_decimals: int = 3
    strict: bool = False
    output_dir: Path = Path("output/business_model_spectrum")


def business_model_options_from_namespace(
    args: argparse.Namespace,
) -> BusinessModelOptions:
    defaults = BusinessModelOptions()
    prepared = args.metrics_csv is not None
    t100 = getattr(args, "t100", defaults.t100) if prepared else args.t100
    db1b = getattr(args, "db1b", defaults.db1b) if prepared else args.db1b
    on_time = getattr(args, "on_time", defaults.on_time) if prepared else args.on_time
    p12 = getattr(args, "p12", defaults.p12) if prepared else args.p12
    p6 = getattr(args, "p6", defaults.p6) if prepared else args.p6
    p10 = getattr(args, "p10", defaults.p10) if prepared else args.p10
    b43 = getattr(args, "b43", defaults.b43) if prepared else args.b43
    cbd_distances = (
        getattr(args, "cbd_distances", defaults.cbd_distances)
        if prepared
        else args.cbd_distances
    )
    return BusinessModelOptions(
        t100=tuple(t100),
        db1b=tuple(db1b),
        on_time=tuple(on_time) if on_time is not None else None,
        p12=tuple(p12),
        p6=tuple(p6),
        p10=tuple(p10),
        b43=tuple(b43),
        cbd_distances=cbd_distances,
        metrics_csv=args.metrics_csv,
        start_year=args.start_year,
        end_year=args.end_year,
        carriers=tuple(args.carriers) if args.carriers is not None else None,
        min_departures=args.min_departures,
        min_db1b_quarters=args.min_db1b_quarters,
        min_ontime_months=args.min_ontime_months,
        on_time_carrier_basis=OnTimeCarrierBasis(args.on_time_carrier_basis),
        percentile_decimals=args.percentile_decimals,
        strict=args.strict,
        output_dir=args.output_dir,
    )
