from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Protocol, cast, runtime_checkable

import pandas as pd

from .config import ExitRules
from .matching.eligibility import _eligible_control_markets
from .matching.event_windows import scan_event_window_lengths
from .matching.features import (
    build_pre_features,
    calculate_balance_diagnostics,
    standardized_distance,
)
from .matching.optimization import (
    OptimizationRiskSet,
    select_globally_balanced_controls,
)
from .matching.quarters import as_quarters as _as_quarters
from .matching.stacking import assemble_stacked_panel

MATCH_FEATURES = (
    "log_pre_departures",
    "log_pre_seats",
    "log_pre_passengers",
    "route_distance",
    "log_pre_average_fare",
    "pre_active_carriers",
    "pre_passenger_hhi",
    "departure_trend",
    "fare_trend",
    "fare_missing",
    "pre_log_fare_level",
    "fare_change_m4_m3",
    "fare_change_m3_m2",
    "fare_change_m2_m1",
)

MATCH_FEATURE_WEIGHTS = MappingProxyType(
    {
        "log_pre_departures": 20.0,
        "log_pre_seats": 20.0,
        "log_pre_passengers": 20.0,
        "pre_passenger_hhi": 10.0,
        "route_distance": 10.0,
        "log_pre_average_fare": 2.0,
        "pre_active_carriers": 2.0,
        "departure_trend": 2.0,
        "fare_trend": 10.0,
        "fare_missing": 1.0,
        "pre_log_fare_level": 150.0,
        "fare_change_m4_m3": 150.0,
        "fare_change_m3_m2": 150.0,
        "fare_change_m2_m1": 150.0,
    }
)


@dataclass(slots=True, frozen=True)
class MatchSettings:
    controls_per_treated: "int" = 1
    pre_event_quarters: "int" = 4
    post_event_quarters: "int" = 4
    max_distance: "float | None" = None
    require_same_carrier: "bool" = True
    balance_tolerance: "float | None" = 0.05
    max_control_reuse: "int | None" = 1
    require_full_sample_presence: "bool" = False

    @property
    def prospective_controls(self) -> bool:
        return False


@dataclass(slots=True, frozen=True)
class ProspectiveMatchSettings(MatchSettings):
    prospective_controls: bool = True


@runtime_checkable
class MatchingEventRow(Protocol):
    cohort: pd.Period
    exiting_carrier: str
    pre_presence_quarters: int
    absence_quarters: int
    event_id: str
    market: str
    pre_presence_left_censored: bool
    absence_right_censored: bool


@runtime_checkable
class MatchingControlRow(Protocol):
    market: str
    match_distance: float


@dataclass(slots=True, kw_only=True, frozen=True)
class MatchingAuditBase:
    cohort: str
    exiting_carrier: str
    event_id: str
    treated_market: str
    pre_presence_quarters: int
    absence_quarters: int
    pre_presence_left_censored: bool
    absence_right_censored: bool


@dataclass(slots=True, kw_only=True, frozen=True)
class MatchingRiskSet:
    stack_id: str
    event: MatchingEventRow
    cohort: pd.Period
    carrier: str
    pre_length: int
    absence_length: int
    expected_window_rows: int
    treated_feature: pd.Series
    eligible_features: pd.DataFrame
    ranked: pd.DataFrame
    minimum_eligible_distance: float
    audit_base: MatchingAuditBase


def add_event_window_lengths(
    carrier_market: pd.DataFrame, events: pd.DataFrame
) -> pd.DataFrame:
    return scan_event_window_lengths(carrier_market, events)


def _pre_features(
    panel: pd.DataFrame,
    markets: set[str],
    cohort: pd.Period,
    pre_periods: int,
) -> pd.DataFrame:
    return build_pre_features(panel, markets, cohort, pre_periods, MATCH_FEATURES)


def _standardized_distance(
    treated: pd.Series,
    controls: pd.DataFrame,
    scaling_sample: pd.DataFrame,
) -> pd.Series:
    return standardized_distance(
        treated, controls, scaling_sample, MATCH_FEATURES, MATCH_FEATURE_WEIGHTS
    )


def _select_globally_balanced_controls(
    risk_sets: Sequence[OptimizationRiskSet],
    balance_tolerance: float | None,
    controls_per_treated: int = 1,
    max_control_reuse: int | None = 1,
) -> dict[str, pd.DataFrame]:
    return select_globally_balanced_controls(
        risk_sets,
        balance_tolerance,
        MATCH_FEATURES,
        controls_per_treated,
        max_control_reuse,
    )


def select_risk_set_controls(
    carrier_market: pd.DataFrame,
    panel: pd.DataFrame,
    events: pd.DataFrame,
    rules: ExitRules,
    settings: MatchSettings = MatchSettings(),  # noqa: B008 -- frozen legacy default preserves the public signature
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    if settings.controls_per_treated < 1:
        raise ValueError("controls_per_treated must be at least 1.")
    if (
        settings.balance_tolerance is not None or settings.max_control_reuse is not None
    ) and settings.controls_per_treated != 1:
        raise ValueError(
            "Aggregate matching constraints currently require exactly one "
            "control per treated event. Set balance_tolerance=None and "
            "max_control_reuse=None for multi-control sensitivity checks."
        )
    if settings.pre_event_quarters != 4 or settings.post_event_quarters != 4:
        raise ValueError(
            "This design requires exactly four pre-event and four post-event "
            "quarters around event quarter zero."
        )

    carrier_market = _as_quarters(carrier_market)
    panel = _as_quarters(panel)
    event_windows = add_event_window_lengths(carrier_market, events)
    pairs: list[dict] = []
    feature_rows: list[pd.DataFrame] = []
    audits: list[dict] = []
    risk_sets: list[MatchingRiskSet] = []

    for event in event_windows.sort_values(
        ["cohort", "exiting_carrier", "event_id"]
    ).itertuples(index=False):
        event = cast(MatchingEventRow, event)
        cohort = event.cohort
        carrier = str(event.exiting_carrier)
        pre_length = int(event.pre_presence_quarters)
        absence_length = int(event.absence_quarters)
        required_absence = 1 + settings.post_event_quarters
        window_start = cohort - settings.pre_event_quarters
        window_end = cohort + settings.post_event_quarters
        audit_base = MatchingAuditBase(
            cohort=str(cohort),
            exiting_carrier=carrier,
            event_id=event.event_id,
            treated_market=event.market,
            pre_presence_quarters=pre_length,
            absence_quarters=absence_length,
            pre_presence_left_censored=event.pre_presence_left_censored,
            absence_right_censored=event.absence_right_censored,
        )
        if pre_length < settings.pre_event_quarters:
            audits.append(
                {
                    **asdict(audit_base),
                    "eligible_controls": 0,
                    "selected_controls": 0,
                    "status": "insufficient_consecutive_pre_presence",
                }
            )
            continue
        if absence_length < required_absence:
            audits.append(
                {
                    **asdict(audit_base),
                    "eligible_controls": 0,
                    "selected_controls": 0,
                    "status": "insufficient_observed_absence",
                }
            )
            continue

        treated_window_rows = panel.loc[
            panel["market"].eq(event.market)
            & panel["quarter"].between(window_start, window_end),
            "quarter",
        ].nunique()
        expected_window_rows = (
            settings.pre_event_quarters + 1 + settings.post_event_quarters
        )
        if treated_window_rows != expected_window_rows:
            audits.append(
                {
                    **asdict(audit_base),
                    "eligible_controls": 0,
                    "selected_controls": 0,
                    "status": "incomplete_treated_nine_quarter_window",
                }
            )
            continue

        eligible = _eligible_control_markets(
            carrier_market,
            events,
            carrier=carrier,
            cohort=cohort,
            pre_presence_quarters=settings.pre_event_quarters,
            absence_quarters=required_absence,
            rules=rules,
            prospective=settings.prospective_controls,
            require_full_sample_presence=settings.require_full_sample_presence,
        )
        eligible = eligible.loc[eligible["market"].ne(event.market)].copy()
        markets = set(eligible["market"]) | {event.market}
        features = _pre_features(panel, markets, cohort, settings.pre_event_quarters)
        feature_lookup = features.set_index("market", drop=False)
        eligible_features = eligible.merge(
            features, on="market", how="inner", validate="one_to_one"
        )
        eligible_features = eligible_features.loc[
            eligible_features["pre_panel_quarters"].eq(settings.pre_event_quarters)
        ].copy()
        if settings.prospective_controls:
            eligible_features = eligible_features.loc[
                eligible_features["pre_fare_quarters"].eq(settings.pre_event_quarters)
            ].copy()
        if not settings.prospective_controls:
            control_window_counts = (
                panel.loc[
                    panel["market"].isin(eligible_features["market"])
                    & panel["quarter"].between(window_start, window_end)
                ]
                .groupby("market", observed=True)["quarter"]
                .nunique()
            )
            eligible_features = eligible_features.loc[
                eligible_features["market"]
                .map(control_window_counts)
                .eq(expected_window_rows)
            ].copy()

        if event.market not in feature_lookup.index or eligible_features.empty:
            audits.append(
                {
                    **asdict(audit_base),
                    "eligible_controls": int(len(eligible_features)),
                    "selected_controls": 0,
                    "status": "no_eligible_controls_or_features",
                }
            )
            continue
        treated_feature = feature_lookup.loc[event.market]
        distances = _standardized_distance(
            treated_feature,
            eligible_features,
            pd.concat(
                [pd.DataFrame([treated_feature]), eligible_features],
                ignore_index=True,
            ),
        )
        ranked = eligible_features.assign(match_distance=distances).sort_values(
            ["match_distance", "market"]
        )
        minimum_eligible_distance = float(ranked["match_distance"].min())
        if settings.max_distance is not None:
            ranked = ranked.loc[ranked["match_distance"].le(settings.max_distance)]
        if ranked.empty:
            audits.append(
                {
                    **asdict(audit_base),
                    "eligible_controls": int(len(eligible_features)),
                    "selected_controls": 0,
                    "minimum_eligible_distance": minimum_eligible_distance,
                    "status": "no_controls_within_caliper",
                }
            )
            continue

        risk_sets.append(
            MatchingRiskSet(
                stack_id=str(event.event_id),
                event=event,
                cohort=cohort,
                carrier=carrier,
                pre_length=pre_length,
                absence_length=absence_length,
                expected_window_rows=expected_window_rows,
                treated_feature=treated_feature,
                eligible_features=eligible_features,
                ranked=ranked,
                minimum_eligible_distance=minimum_eligible_distance,
                audit_base=audit_base,
            )
        )

    selected_controls = _select_globally_balanced_controls(
        risk_sets,
        settings.balance_tolerance,
        settings.controls_per_treated,
        settings.max_control_reuse,
    )
    for risk_set in risk_sets:
        event = risk_set.event
        cohort = risk_set.cohort
        carrier = risk_set.carrier
        pre_length = risk_set.pre_length
        absence_length = risk_set.absence_length
        expected_window_rows = risk_set.expected_window_rows
        treated_feature = risk_set.treated_feature
        eligible_features = risk_set.eligible_features
        selected = selected_controls[risk_set.stack_id]
        control_weight = 1.0 / len(selected)
        for rank, control in enumerate(selected.itertuples(index=False), start=1):
            control = cast(MatchingControlRow, control)
            pairs.append(
                {
                    "stack_id": event.event_id,
                    "treated_event_id": event.event_id,
                    "treated_market": event.market,
                    "control_market": control.market,
                    "treatment_cohort": str(cohort),
                    "exiting_carrier": carrier,
                    "pre_presence_quarters": pre_length,
                    "absence_quarters": absence_length,
                    "event_window_pre_quarters": settings.pre_event_quarters,
                    "event_window_post_quarters": settings.post_event_quarters,
                    "event_window_total_quarters": expected_window_rows,
                    "pre_presence_left_censored": event.pre_presence_left_censored,
                    "absence_right_censored": event.absence_right_censored,
                    "match_rank": rank,
                    "match_distance": float(control.match_distance),
                    "control_weight": control_weight,
                }
            )

        common_assignments = {
            "stack_id": event.event_id,
            "pre_presence_quarters": pre_length,
            "absence_quarters": absence_length,
            "event_window_pre_quarters": settings.pre_event_quarters,
            "event_window_post_quarters": settings.post_event_quarters,
            "event_window_total_quarters": expected_window_rows,
            "eligible_pool_size": len(eligible_features),
        }
        treated_long = pd.DataFrame([treated_feature]).assign(
            **common_assignments, sample="treated", match_weight=1.0
        )
        control_long = selected.assign(
            **common_assignments,
            sample="matched_control",
            match_weight=control_weight,
        )
        eligible_long = eligible_features.assign(
            **common_assignments,
            sample="eligible_control",
            match_weight=1.0 / len(eligible_features),
        )
        feature_rows.extend([treated_long, control_long, eligible_long])
        audits.append(
            {
                **asdict(risk_set.audit_base),
                "eligible_controls": int(len(eligible_features)),
                "selected_controls": int(len(selected)),
                "minimum_eligible_distance": risk_set.minimum_eligible_distance,
                "selected_mean_distance": float(selected["match_distance"].mean()),
                "selected_maximum_distance": float(selected["match_distance"].max()),
                "selected_control_markets": "|".join(selected["market"].astype(str)),
                "status": "matched",
            }
        )

    pair_columns = [
        "stack_id",
        "treated_event_id",
        "treated_market",
        "control_market",
        "treatment_cohort",
        "exiting_carrier",
        "pre_presence_quarters",
        "absence_quarters",
        "event_window_pre_quarters",
        "event_window_post_quarters",
        "event_window_total_quarters",
        "pre_presence_left_censored",
        "absence_right_censored",
        "match_rank",
        "match_distance",
        "control_weight",
    ]
    pairs_frame = pd.DataFrame(pairs, columns=pd.Index(pair_columns))
    features_frame = (
        pd.concat(feature_rows, ignore_index=True)
        if feature_rows
        else pd.DataFrame(
            columns=pd.Index(["market", *MATCH_FEATURES, "stack_id", "sample"])
        )
    )
    return pairs_frame, features_frame, pd.DataFrame(audits)


def build_stacked_panel(
    panel: pd.DataFrame,
    pairs: pd.DataFrame,
    settings: MatchSettings | None = None,
) -> pd.DataFrame:
    return assemble_stacked_panel(
        panel,
        pairs,
        allow_incomplete=settings.prospective_controls if settings else False,
    )


def balance_diagnostics(features: pd.DataFrame) -> pd.DataFrame:
    return calculate_balance_diagnostics(features, MATCH_FEATURES)


def matching_summary(
    pairs: pd.DataFrame,
    stacked_panel: pd.DataFrame,
    balance: pd.DataFrame,
    audit: pd.DataFrame,
    rules: ExitRules,
    settings: MatchSettings,
) -> dict:
    matched_events = int(pairs["stack_id"].nunique()) if not pairs.empty else 0
    excluded_short_pre = int(
        audit["status"].eq("insufficient_consecutive_pre_presence").sum()
    )
    excluded_short_absence = int(
        audit["status"].eq("insufficient_observed_absence").sum()
    )
    excluded_incomplete_window = int(
        audit["status"].eq("incomplete_treated_nine_quarter_window").sum()
    )
    eligible_unmatched = int(
        audit["status"]
        .isin({"no_eligible_controls_or_features", "no_controls_within_caliper"})
        .sum()
    )
    closest_distances = pd.to_numeric(
        audit.get("minimum_eligible_distance", pd.Series(dtype=float)),
        errors="coerce",
    ).dropna()
    return {
        "input_first_treatment_events": int(len(audit)),
        "eligible_treatment_events": int(
            len(audit)
            - excluded_short_pre
            - excluded_short_absence
            - excluded_incomplete_window
        ),
        "matched_events": matched_events,
        "eligible_events_without_match": eligible_unmatched,
        "events_excluded_for_short_pre_presence": excluded_short_pre,
        "events_excluded_for_short_absence": excluded_short_absence,
        "events_excluded_for_incomplete_nine_quarter_window": (
            excluded_incomplete_window
        ),
        "matched_pairs": int(len(pairs)),
        "mean_match_distance": (
            float(pairs["match_distance"].mean()) if not pairs.empty else None
        ),
        "maximum_match_distance": (
            float(pairs["match_distance"].max()) if not pairs.empty else None
        ),
        "maximum_control_reuse_observed": (
            int(pairs["control_market"].value_counts().max())
            if not pairs.empty
            else None
        ),
        "minimum_eligible_distance_quantiles": (
            {
                "p50": float(closest_distances.quantile(0.50)),
                "p90": float(closest_distances.quantile(0.90)),
                "p95": float(closest_distances.quantile(0.95)),
                "maximum": float(closest_distances.max()),
            }
            if not closest_distances.empty
            else None
        ),
        "unique_control_markets": (
            int(pairs["control_market"].nunique()) if not pairs.empty else 0
        ),
        "stacked_panel_rows": int(len(stacked_panel)),
        "incomplete_control_windows": (
            int(
                stacked_panel.loc[stacked_panel["is_treated_market"].eq(0)]
                .groupby(["stack_id", "market"], observed=True)[
                    "event_window_is_complete"
                ]
                .first()
                .eq(0)
                .sum()
            )
            if not stacked_panel.empty
            else 0
        ),
        "maximum_absolute_smd_after_matching": (
            float(balance["abs_smd_after_matching"].max())
            if not balance.empty
            else None
        ),
        "exit_rules": asdict(rules),
        "match_settings": asdict(settings),
        "matching_features": list(MATCH_FEATURES),
        "matching_feature_weights": dict(MATCH_FEATURE_WEIGHTS),
        "matching_method": (
            "globally_balanced_integer_program_without_replacement"
            if settings.balance_tolerance is not None
            and settings.max_control_reuse == 1
            else (
                "globally_balanced_integer_program"
                if settings.balance_tolerance is not None
                else (
                    "minimum_distance_integer_program_with_reuse_cap"
                    if settings.max_control_reuse is not None
                    else "independent_nearest_neighbor"
                )
            )
        ),
        "matched_pre_presence_range": (
            [
                int(pairs["pre_presence_quarters"].min()),
                int(pairs["pre_presence_quarters"].max()),
            ]
            if not pairs.empty
            else None
        ),
        "matched_absence_range": (
            [
                int(pairs["absence_quarters"].min()),
                int(pairs["absence_quarters"].max()),
            ]
            if not pairs.empty
            else None
        ),
        "balance_flag": (
            "review"
            if not balance.empty and balance["abs_smd_after_matching"].max() > 0.1
            else "acceptable"
        ),
        "notes": {
            "replacement": (
                "Control markets are not reused across treated events."
                if settings.max_control_reuse == 1
                else (
                    "Each control market may be assigned to at most "
                    f"{settings.max_control_reuse} treated events."
                    if settings.max_control_reuse is not None
                    else "Controls may be reused across treated events."
                )
            ),
            "selection": (
                "The primary one-to-one controls minimize total squared "
                "within-risk-set distance subject to aggregate pretreatment "
                "balance constraints."
                if settings.balance_tolerance is not None
                else "Controls are selected independently by within-risk-set distance."
            ),
            "balance_constraint": (
                "The optimizer bounds each event-weighted mean difference "
                "using the pretreatment treated/eligible pooled scale; the "
                "reported post-match SMD recomputes its denominator on the "
                "selected sample."
                if settings.balance_tolerance is not None
                else "No aggregate balance constraint is imposed."
            ),
            "clean_control_window": (
                "Prospective controls are chosen using pre-exit information; "
                "later service and treatment are not eligibility filters."
                if settings.prospective_controls
                else "Controls remain untreated and the matched ULCC remains active "
                "through the complete nine-quarter event window."
            ),
            "balanced_event_window": (
                "Every stack contains four consecutive pre-event quarters; "
                "subsequent control observations may be incomplete."
                if settings.prospective_controls
                else "Every stack contains four consecutive pre-event quarters, "
                "event quarter zero, and four consecutive post-event quarters."
            ),
            "full_sample_presence": (
                "Controls require the exiting ULCC active in every sample quarter."
                if settings.require_full_sample_presence
                else "No full-sample ULCC presence requirement."
            ),
            "outcome_use": "No post-treatment outcomes enter the match distance.",
        },
    }


def read_pipeline_outputs(
    input_dir: Path,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    carrier_path = input_dir / "t100_carrier_market_quarter.csv"
    panel_path = input_dir / "market_quarter_analysis_panel.csv"
    events_path = input_dir / "ulcc_exit_events.csv"
    missing = [
        path for path in (carrier_path, panel_path, events_path) if not path.exists()
    ]
    if missing:
        raise FileNotFoundError(
            "Missing required pipeline output(s): " + ", ".join(map(str, missing))
        )
    carrier_market = pd.read_csv(carrier_path, low_memory=False)
    panel = pd.read_csv(panel_path, low_memory=False)
    events = pd.read_csv(events_path)
    return carrier_market, panel, events
