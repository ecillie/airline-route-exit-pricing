"""Risk-set control matching for staggered ULCC market exits.

The matcher follows the design logic of risk-set matching: for an exit in
quarter g, comparison markets must have the same ULCC carrier, satisfy the
four-quarter minimums, remain untreated throughout the treated route's full
observed absence, and retain both the ULCC and another carrier after g. Each
event uses its full consecutive pre-exit presence and post-exit absence. Only
information dated before g is used to rank eligible controls.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csr_matrix, lil_matrix, vstack

from .config import ExitRules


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

# Traffic is the strongest observed separator between exiting and continuing
# ULCC markets in this sample. These distance weights prioritize
# overlap in market scale while still requiring similarity in fares,
# competition, distance, and trends. The four added fare-trajectory features
# compare the complete strictly pretreatment path rather than only its mean
# and linear slope. The weights affect control selection only; every feature
# remains visible in the balance output.
MATCH_FEATURE_WEIGHTS = {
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
    # Event-study identification depends on comparable pre-exit fare paths, so
    # prioritize overlap in the level and each quarter-to-quarter change.
    "pre_log_fare_level": 150.0,
    "fare_change_m4_m3": 150.0,
    "fare_change_m3_m2": 150.0,
    "fare_change_m2_m1": 150.0,
}


@dataclass(frozen=True)
class MatchSettings:
    """Parameters that define the matched event-study sample."""

    controls_per_treated: int = 1
    pre_event_quarters: int = 4
    post_event_quarters: int = 4
    max_distance: float | None = None
    require_same_carrier: bool = True
    balance_tolerance: float | None = 0.05
    max_control_reuse: int | None = 1


def _as_quarters(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    if not isinstance(result["quarter"].dtype, pd.PeriodDtype):
        result["quarter"] = pd.PeriodIndex(result["quarter"], freq="Q")
    return result


def _first_market_events(events: pd.DataFrame) -> pd.DataFrame:
    if events.empty:
        return events.copy()
    result = events.copy()
    result["cohort"] = pd.PeriodIndex(result["first_treated_quarter"], freq="Q")
    return (
        result.sort_values(["market", "cohort", "event_id"])
        .drop_duplicates("market", keep="first")
        .reset_index(drop=True)
    )


def add_event_window_lengths(
    carrier_market: pd.DataFrame, events: pd.DataFrame
) -> pd.DataFrame:
    """Measure each event's consecutive presence and observed absence spells.

    Presence is counted backward from g-1 while the exiting carrier is active.
    Absence is counted forward from g while it is inactive. The flags identify
    spells that reach a sample boundary, so these are observed spell lengths
    rather than claims about service outside the data window.
    """
    carrier_market = _as_quarters(carrier_market)
    result = _first_market_events(events)
    if result.empty:
        return result.assign(
            pre_presence_quarters=pd.Series(dtype="int64"),
            absence_quarters=pd.Series(dtype="int64"),
        )
    sample_start = carrier_market["quarter"].min()
    sample_end = carrier_market["quarter"].max()
    active = carrier_market.loc[carrier_market["active"]].groupby(
        ["market", "carrier"], observed=True
    )["quarter"].agg(lambda values: frozenset(values))

    rows: list[dict] = []
    for event in result.to_dict("records"):
        cohort = event["cohort"]
        active_quarters = active.get(
            (event["market"], event["exiting_carrier"]), frozenset()
        )
        pre_length = 0
        quarter = cohort - 1
        while quarter >= sample_start and quarter in active_quarters:
            pre_length += 1
            quarter -= 1
        absence_length = 0
        quarter = cohort
        while quarter <= sample_end and quarter not in active_quarters:
            absence_length += 1
            quarter += 1
        event.update(
            {
                "pre_presence_quarters": pre_length,
                "absence_quarters": absence_length,
                "pre_window_start": str(cohort - pre_length),
                "absence_window_end": str(cohort + absence_length - 1),
                "pre_presence_left_censored": bool(
                    pre_length > 0 and cohort - pre_length == sample_start
                ),
                "absence_right_censored": bool(
                    absence_length > 0
                    and cohort + absence_length - 1 == sample_end
                ),
            }
        )
        rows.append(event)
    return pd.DataFrame(rows)


def _slope(group: pd.DataFrame, value: str) -> float:
    usable = group[["relative_pre_period", value]].dropna()
    if len(usable) < 2 or usable["relative_pre_period"].nunique() < 2:
        return np.nan
    x = usable["relative_pre_period"].to_numpy(dtype=float)
    y = usable[value].to_numpy(dtype=float)
    x = x - x.mean()
    denominator = float(np.dot(x, x))
    return float(np.dot(x, y - y.mean()) / denominator)


def _pre_features(
    panel: pd.DataFrame,
    markets: set[str],
    cohort: pd.Period,
    pre_periods: int,
) -> pd.DataFrame:
    start = cohort - pre_periods
    pre = panel.loc[
        panel["market"].isin(markets)
        & panel["quarter"].between(start, cohort - 1)
    ].copy()
    if pre.empty:
        return pd.DataFrame(columns=["market", *MATCH_FEATURES])

    pre["relative_pre_period"] = (
        pre["quarter"].astype("int64") - cohort.ordinal
    )
    pre["log_departures"] = np.log1p(pre["departures"].clip(lower=0))
    pre["log_fare"] = np.log(pre["average_fare"].where(pre["average_fare"] > 0))

    grouped = pre.groupby("market", observed=True)
    features = grouped.agg(
        pre_departures=("departures", "mean"),
        pre_seats=("seats", "mean"),
        pre_passengers=("t100_passengers", "mean"),
        route_distance=("route_distance", "mean"),
        pre_average_fare=("average_fare", "mean"),
        pre_active_carriers=("active_carriers", "mean"),
        pre_passenger_hhi=("passenger_hhi", "mean"),
        pre_panel_quarters=("quarter", "nunique"),
        pre_fare_quarters=("average_fare", "count"),
    ).reset_index()
    trends = grouped[
        ["relative_pre_period", "log_departures", "log_fare"]
    ].apply(
        lambda group: pd.Series(
            {
                "departure_trend": _slope(group, "log_departures"),
                "fare_trend": _slope(group, "log_fare"),
            }
        )
    ).reset_index()
    features = features.merge(trends, on="market", how="left", validate="one_to_one")
    fare_path = pre.pivot(
        index="market", columns="relative_pre_period", values="log_fare"
    ).reindex(columns=range(-pre_periods, 0))
    fare_path.columns = [f"fare_m{abs(int(value))}" for value in fare_path.columns]
    features = features.merge(
        fare_path.reset_index(), on="market", how="left", validate="one_to_one"
    )
    features["log_pre_departures"] = np.log1p(
        features.pop("pre_departures").clip(lower=0)
    )
    features["log_pre_seats"] = np.log1p(
        features.pop("pre_seats").clip(lower=0)
    )
    features["log_pre_passengers"] = np.log1p(
        features.pop("pre_passengers").clip(lower=0)
    )
    features["log_pre_average_fare"] = np.log(
        features.pop("pre_average_fare").where(lambda value: value > 0)
    )
    features["fare_missing"] = features["pre_fare_quarters"].eq(0).astype(float)
    fare_columns = [f"fare_m{value}" for value in range(pre_periods, 0, -1)]
    features["pre_log_fare_level"] = features[fare_columns].mean(axis=1)
    for older, newer, name in (
        ("fare_m4", "fare_m3", "fare_change_m4_m3"),
        ("fare_m3", "fare_m2", "fare_change_m3_m2"),
        ("fare_m2", "fare_m1", "fare_change_m2_m1"),
    ):
        features[name] = features[newer] - features[older]
    features = features.drop(columns=fare_columns)
    return features


def _eligible_control_markets(
    carrier_market: pd.DataFrame,
    events: pd.DataFrame,
    *,
    carrier: str,
    cohort: pd.Period,
    pre_presence_quarters: int,
    absence_quarters: int,
    rules: ExitRules,
) -> pd.DataFrame:
    """Return carrier-markets at risk at g that remain clean controls."""
    pre_start = cohort - pre_presence_quarters
    pre = carrier_market.loc[
        carrier_market["carrier"].eq(carrier)
        & carrier_market["active"]
        & carrier_market["quarter"].between(pre_start, cohort - 1)
    ]
    eligibility = pre.groupby("market", observed=True).agg(
        pre_active_quarters=("quarter", "nunique"),
        carrier_pre_departures=("departures", "sum"),
    )
    eligibility = eligibility.loc[
        eligibility["pre_active_quarters"].eq(pre_presence_quarters)
        & eligibility["carrier_pre_departures"].ge(rules.min_pre_departures)
    ].copy()
    if eligibility.empty:
        return eligibility.reset_index()

    post_end = cohort + absence_quarters - 1
    same_carrier_post = carrier_market.loc[
        carrier_market["carrier"].eq(carrier)
        & carrier_market["active"]
        & carrier_market["quarter"].between(cohort, post_end)
        & carrier_market["market"].isin(eligibility.index)
    ]
    post_counts = same_carrier_post.groupby("market", observed=True)[
        "quarter"
    ].nunique()
    eligibility["control_post_active_quarters"] = post_counts
    eligibility["control_post_active_quarters"] = eligibility[
        "control_post_active_quarters"
    ].fillna(0).astype(int)
    eligibility = eligibility.loc[
        eligibility["control_post_active_quarters"].eq(absence_quarters)
    ]

    comparison_end = cohort + rules.require_other_service_quarters - 1
    other_post = carrier_market.loc[
        carrier_market["carrier"].ne(carrier)
        & carrier_market["active"]
        & carrier_market["quarter"].between(cohort, comparison_end)
        & carrier_market["market"].isin(eligibility.index)
    ]
    other_counts = other_post.groupby("market", observed=True)["quarter"].nunique()
    eligibility["other_service_quarters"] = other_counts
    eligibility["other_service_quarters"] = eligibility[
        "other_service_quarters"
    ].fillna(0).astype(int)
    eligibility = eligibility.loc[
        eligibility["other_service_quarters"].ge(
            rules.require_other_service_quarters
        )
    ]

    if not events.empty and not eligibility.empty:
        first_treatment = _first_market_events(events).set_index("market")["cohort"]
        eligibility["control_treatment_quarter"] = first_treatment
        eligibility = eligibility.loc[
            eligibility["control_treatment_quarter"].isna()
            | eligibility["control_treatment_quarter"].gt(post_end)
        ]
    return eligibility.reset_index()


def _standardized_distance(
    treated: pd.Series,
    controls: pd.DataFrame,
    scaling_sample: pd.DataFrame,
) -> pd.Series:
    """Compute mean squared standardized distance with median imputation."""
    features = list(MATCH_FEATURES)
    medians = scaling_sample[features].median(numeric_only=True)
    scale = scaling_sample[features].std(ddof=0).replace(0, 1).fillna(1)
    treated_values = treated[features].fillna(medians).fillna(0).astype(float)
    control_values = controls[features].fillna(medians).fillna(0).astype(float)
    differences = control_values.subtract(treated_values).divide(scale)
    weights = pd.Series(MATCH_FEATURE_WEIGHTS).reindex(features).fillna(1.0)
    return np.sqrt(
        differences.pow(2).multiply(weights, axis="columns").sum(axis=1)
        / weights.sum()
    )


def _select_globally_balanced_controls(
    risk_sets: list[dict],
    balance_tolerance: float | None,
    controls_per_treated: int = 1,
    max_control_reuse: int | None = 1,
) -> dict[str, pd.DataFrame]:
    """Minimize total match distance subject to aggregate mean balance.

    Each risk set contributes exactly one control. Balance constraints use a
    fixed, event-weighted eligible-pool scale so the optimization remains a
    mixed-integer linear program. No post-treatment outcomes enter either the
    objective or the constraints.
    """
    if not risk_sets:
        return {}
    if balance_tolerance is None and max_control_reuse is None:
        selected: dict[str, pd.DataFrame] = {}
        for risk_set in risk_sets:
            selected[str(risk_set["stack_id"])] = (
                risk_set["ranked"].head(controls_per_treated).copy()
            )
        return selected
    if balance_tolerance is not None and not 0 < balance_tolerance < 1:
        raise ValueError("balance_tolerance must lie strictly between 0 and 1.")
    if max_control_reuse is not None and max_control_reuse < 1:
        raise ValueError("max_control_reuse must be at least 1.")

    features = list(MATCH_FEATURES)
    candidate_tables: list[pd.DataFrame] = []
    treated_rows: list[pd.Series] = []
    eligible_tables: list[pd.DataFrame] = []
    for risk_number, risk_set in enumerate(risk_sets):
        candidates = risk_set["ranked"].copy()
        candidates["_risk_number"] = risk_number
        candidates["_stack_id"] = str(risk_set["stack_id"])
        candidate_tables.append(candidates)
        if balance_tolerance is not None:
            treated = risk_set["treated_feature"].copy()
            treated["_risk_number"] = risk_number
            treated_rows.append(treated)
            eligible = risk_set["eligible_features"].copy()
            eligible["_risk_number"] = risk_number
            eligible["_eligible_weight"] = 1.0 / len(eligible)
            eligible_tables.append(eligible)

    candidates = pd.concat(candidate_tables, ignore_index=True)

    risk_count = len(risk_sets)
    candidate_count = len(candidates)
    assignment = lil_matrix((risk_count, candidate_count), dtype=float)
    for candidate_number, risk_number in enumerate(
        candidates["_risk_number"].to_numpy(dtype=int)
    ):
        assignment[risk_number, candidate_number] = 1.0
    constraint_parts = [assignment.tocsr()]
    lower_parts = [np.ones(risk_count)]
    upper_parts = [np.ones(risk_count)]

    if balance_tolerance is not None:
        treated = pd.DataFrame(treated_rows).set_index("_risk_number")
        eligible = pd.concat(eligible_tables, ignore_index=True)
        combined = pd.concat(
            [treated.reset_index()[features], eligible[features]], ignore_index=True
        )
        medians = combined.median(numeric_only=True).reindex(features).fillna(0)
        treated_values = treated[features].fillna(medians).to_numpy(dtype=float)
        eligible_values = eligible[features].fillna(medians).to_numpy(dtype=float)
        eligible_weights = eligible["_eligible_weight"].to_numpy(dtype=float)
        treated_sd = treated_values.std(axis=0, ddof=0)
        eligible_mean = np.average(
            eligible_values, axis=0, weights=eligible_weights
        )
        eligible_sd = np.sqrt(
            np.average(
                (eligible_values - eligible_mean) ** 2,
                axis=0,
                weights=eligible_weights,
            )
        )
        balance_scale = np.sqrt((treated_sd**2 + eligible_sd**2) / 2)
        balance_scale = np.where(
            np.isfinite(balance_scale) & (balance_scale > 0), balance_scale, 1.0
        )
        candidate_values = candidates[features].fillna(medians).to_numpy(dtype=float)
        candidate_treated = treated_values[
            candidates["_risk_number"].to_numpy(dtype=int)
        ]
        standardized_differences = (
            candidate_values - candidate_treated
        ) / balance_scale
        constraint_parts.append(csr_matrix(standardized_differences.T))
        lower_parts.append(
            np.full(len(features), -balance_tolerance * risk_count)
        )
        upper_parts.append(
            np.full(len(features), balance_tolerance * risk_count)
        )

    if max_control_reuse is not None:
        control_markets = sorted(candidates["market"].astype(str).unique())
        control_numbers = {
            market: number for number, market in enumerate(control_markets)
        }
        reuse = lil_matrix((len(control_markets), candidate_count), dtype=float)
        for candidate_number, market in enumerate(candidates["market"].astype(str)):
            reuse[control_numbers[market], candidate_number] = 1.0
        constraint_parts.append(reuse.tocsr())
        lower_parts.append(np.zeros(len(control_markets)))
        upper_parts.append(np.full(len(control_markets), max_control_reuse))

    constraint_matrix = vstack(constraint_parts, format="csr")
    lower = np.concatenate(lower_parts)
    upper = np.concatenate(upper_parts)
    objective = candidates["match_distance"].to_numpy(dtype=float) ** 2
    result = milp(
        objective,
        integrality=np.ones(candidate_count),
        bounds=Bounds(0, 1),
        constraints=LinearConstraint(constraint_matrix, lower, upper),
    )
    if not result.success:
        raise ValueError(
            "No one-control-per-event match satisfies the requested aggregate "
            "balance, reuse, and distance constraints. Relax "
            "--balance-tolerance, --max-control-reuse, or --max-distance. "
            f"Solver message: {result.message}"
        )

    selected = candidates.loc[result.x > 0.5].copy()
    if len(selected) != risk_count:
        raise RuntimeError("The balance optimizer did not select one control per event.")
    return {
        str(stack_id): group.drop(columns=["_risk_number", "_stack_id"])
        for stack_id, group in selected.groupby("_stack_id", sort=False)
    }


def select_risk_set_controls(
    carrier_market: pd.DataFrame,
    panel: pd.DataFrame,
    events: pd.DataFrame,
    rules: ExitRules,
    settings: MatchSettings = MatchSettings(),
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Match each first-treated market to contemporaneous at-risk controls.

    Returns matched pairs, feature rows used for balance assessment, and a
    cohort-level eligibility audit. Matching is with replacement across events.
    """
    if settings.controls_per_treated < 1:
        raise ValueError("controls_per_treated must be at least 1.")
    if (
        settings.balance_tolerance is not None
        or settings.max_control_reuse is not None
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
    risk_sets: list[dict] = []

    for event in event_windows.sort_values(
        ["cohort", "exiting_carrier", "event_id"]
    ).itertuples(index=False):
        cohort = event.cohort
        carrier = str(event.exiting_carrier)
        pre_length = int(event.pre_presence_quarters)
        absence_length = int(event.absence_quarters)
        required_absence = 1 + settings.post_event_quarters
        window_start = cohort - settings.pre_event_quarters
        window_end = cohort + settings.post_event_quarters
        audit_base = {
            "cohort": str(cohort),
            "exiting_carrier": carrier,
            "event_id": event.event_id,
            "treated_market": event.market,
            "pre_presence_quarters": pre_length,
            "absence_quarters": absence_length,
            "pre_presence_left_censored": event.pre_presence_left_censored,
            "absence_right_censored": event.absence_right_censored,
        }
        if pre_length < settings.pre_event_quarters:
            audits.append(
                {
                    **audit_base,
                    "eligible_controls": 0,
                    "selected_controls": 0,
                    "status": "insufficient_consecutive_pre_presence",
                }
            )
            continue
        if absence_length < required_absence:
            audits.append(
                {
                    **audit_base,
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
                    **audit_base,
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
        )
        eligible = eligible.loc[eligible["market"].ne(event.market)].copy()
        markets = set(eligible["market"]) | {event.market}
        features = _pre_features(
            panel, markets, cohort, settings.pre_event_quarters
        )
        feature_lookup = features.set_index("market", drop=False)
        eligible_features = eligible.merge(
            features, on="market", how="inner", validate="one_to_one"
        )
        eligible_features = eligible_features.loc[
            eligible_features["pre_panel_quarters"].eq(
                settings.pre_event_quarters
            )
        ].copy()
        control_window_counts = (
            panel.loc[
                panel["market"].isin(eligible_features["market"])
                & panel["quarter"].between(window_start, window_end)
            ]
            .groupby("market", observed=True)["quarter"]
            .nunique()
        )
        eligible_features = eligible_features.loc[
            eligible_features["market"].map(control_window_counts).eq(
                expected_window_rows
            )
        ].copy()

        if event.market not in feature_lookup.index or eligible_features.empty:
            audits.append(
                {
                    **audit_base,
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
                    **audit_base,
                    "eligible_controls": int(len(eligible_features)),
                    "selected_controls": 0,
                    "minimum_eligible_distance": minimum_eligible_distance,
                    "status": "no_controls_within_caliper",
                }
            )
            continue

        risk_sets.append(
            {
                "stack_id": str(event.event_id),
                "event": event,
                "cohort": cohort,
                "carrier": carrier,
                "pre_length": pre_length,
                "absence_length": absence_length,
                "expected_window_rows": expected_window_rows,
                "treated_feature": treated_feature,
                "eligible_features": eligible_features,
                "ranked": ranked,
                "minimum_eligible_distance": minimum_eligible_distance,
                "audit_base": audit_base,
            }
        )

    selected_controls = _select_globally_balanced_controls(
        risk_sets,
        settings.balance_tolerance,
        settings.controls_per_treated,
        settings.max_control_reuse,
    )
    for risk_set in risk_sets:
        event = risk_set["event"]
        cohort = risk_set["cohort"]
        carrier = risk_set["carrier"]
        pre_length = risk_set["pre_length"]
        absence_length = risk_set["absence_length"]
        expected_window_rows = risk_set["expected_window_rows"]
        treated_feature = risk_set["treated_feature"]
        eligible_features = risk_set["eligible_features"]
        selected = selected_controls[risk_set["stack_id"]]
        control_weight = 1.0 / len(selected)
        for rank, control in enumerate(selected.itertuples(index=False), start=1):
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
                **risk_set["audit_base"],
                "eligible_controls": int(len(eligible_features)),
                "selected_controls": int(len(selected)),
                "minimum_eligible_distance": risk_set[
                    "minimum_eligible_distance"
                ],
                "selected_mean_distance": float(selected["match_distance"].mean()),
                "selected_maximum_distance": float(
                    selected["match_distance"].max()
                ),
                "selected_control_markets": "|".join(
                    selected["market"].astype(str)
                ),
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
    pairs_frame = pd.DataFrame(pairs, columns=pair_columns)
    features_frame = (
        pd.concat(feature_rows, ignore_index=True)
        if feature_rows
        else pd.DataFrame(columns=["market", *MATCH_FEATURES, "stack_id", "sample"])
    )
    return pairs_frame, features_frame, pd.DataFrame(audits)


def build_stacked_panel(
    panel: pd.DataFrame,
    pairs: pd.DataFrame,
    settings: MatchSettings | None = None,
) -> pd.DataFrame:
    """Create one treated/control comparison stack per exit event."""
    panel = _as_quarters(panel)
    stacks: list[pd.DataFrame] = []
    for stack_id, group in pairs.groupby("stack_id", observed=True, sort=False):
        first = group.iloc[0]
        cohort = pd.Period(first["treatment_cohort"], freq="Q")
        market_weights = {first["treated_market"]: 1.0}
        market_weights.update(group.set_index("control_market")["control_weight"])
        pre_length = int(first["event_window_pre_quarters"])
        post_length = int(first["event_window_post_quarters"])
        start = cohort - pre_length
        end = cohort + post_length
        stack = panel.loc[
            panel["market"].isin(market_weights)
            & panel["quarter"].between(start, end)
        ].copy()
        stack["stack_id"] = stack_id
        stack["stack_cohort"] = str(cohort)
        stack["stack_exiting_carrier"] = first["exiting_carrier"]
        stack["stack_treated_market"] = first["treated_market"]
        stack["event_window_pre_quarters"] = pre_length
        stack["event_window_post_quarters"] = post_length
        stack["event_window_total_quarters"] = pre_length + 1 + post_length
        stack["is_treated_market"] = stack["market"].eq(
            first["treated_market"]
        ).astype(int)
        stack["event_time"] = stack["quarter"].astype("int64") - cohort.ordinal
        stack["stack_post"] = stack["event_time"].ge(0).astype(int)
        stack["treated_post"] = stack["is_treated_market"] * stack["stack_post"]
        stack["comparison_weight"] = stack["market"].map(market_weights)
        stacks.append(stack)
    if not stacks:
        return pd.DataFrame()
    result = pd.concat(stacks, ignore_index=True).sort_values(
        ["stack_id", "is_treated_market", "market", "quarter"],
        ascending=[True, False, True, True],
    )
    expected = 9
    counts = result.groupby(
        ["stack_id", "market"], observed=True
    )["quarter"].nunique()
    if not counts.eq(expected).all():
        raise ValueError(
            "Stacked panel is not balanced: every treated/control market must "
            "contain all nine consecutive event-window quarters."
        )
    result["event_window_is_complete"] = 1
    return result


def _weighted_stats(frame: pd.DataFrame, feature: str) -> tuple[float, float]:
    usable = frame[[feature, "match_weight"]].dropna()
    if usable.empty or usable["match_weight"].sum() <= 0:
        return np.nan, np.nan
    values = usable[feature].to_numpy(dtype=float)
    weights = usable["match_weight"].to_numpy(dtype=float)
    mean = float(np.average(values, weights=weights))
    variance = float(np.average((values - mean) ** 2, weights=weights))
    return mean, np.sqrt(variance)


def balance_diagnostics(features: pd.DataFrame) -> pd.DataFrame:
    """Summarize standardized differences before and after matching."""
    rows: list[dict] = []
    treated = features.loc[features["sample"].eq("treated")]
    eligible = features.loc[features["sample"].eq("eligible_control")]
    matched = features.loc[features["sample"].eq("matched_control")]
    for feature in MATCH_FEATURES:
        treated_mean, treated_sd = _weighted_stats(treated, feature)
        before_mean, before_sd = _weighted_stats(eligible, feature)
        after_mean, after_sd = _weighted_stats(matched, feature)

        def smd(control_mean: float, control_sd: float) -> float:
            pooled = np.sqrt((treated_sd**2 + control_sd**2) / 2)
            if not np.isfinite(pooled) or pooled == 0:
                return 0.0 if treated_mean == control_mean else np.nan
            return float((treated_mean - control_mean) / pooled)

        rows.append(
            {
                "feature": feature,
                "treated_mean": treated_mean,
                "eligible_control_mean": before_mean,
                "matched_control_mean": after_mean,
                "smd_before_matching": smd(before_mean, before_sd),
                "smd_after_matching": smd(after_mean, after_sd),
                "abs_smd_after_matching": abs(smd(after_mean, after_sd)),
                "treated_nonmissing": int(treated[feature].notna().sum()),
                "matched_control_nonmissing": int(matched[feature].notna().sum()),
            }
        )
    return pd.DataFrame(rows)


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
        audit["status"].isin(
            {"no_eligible_controls_or_features", "no_controls_within_caliper"}
        ).sum()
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
        "maximum_absolute_smd_after_matching": (
            float(balance["abs_smd_after_matching"].max())
            if not balance.empty
            else None
        ),
        "exit_rules": asdict(rules),
        "match_settings": asdict(settings),
        "matching_features": list(MATCH_FEATURES),
        "matching_feature_weights": MATCH_FEATURE_WEIGHTS,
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
            if not balance.empty
            and balance["abs_smd_after_matching"].max() > 0.1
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
                "Controls remain untreated and the matched ULCC remains active "
                "through the complete nine-quarter event window."
            ),
            "balanced_event_window": (
                "Every stack contains four consecutive pre-event quarters, "
                "event quarter zero, and four consecutive post-event quarters."
            ),
            "outcome_use": "No post-treatment outcomes enter the match distance.",
        },
    }


def read_pipeline_outputs(input_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    carrier_path = input_dir / "t100_carrier_market_quarter.csv"
    panel_path = input_dir / "market_quarter_analysis_panel.csv"
    events_path = input_dir / "ulcc_exit_events.csv"
    missing = [path for path in (carrier_path, panel_path, events_path) if not path.exists()]
    if missing:
        raise FileNotFoundError(
            "Missing required pipeline output(s): " + ", ".join(map(str, missing))
        )
    carrier_market = pd.read_csv(carrier_path, low_memory=False)
    panel = pd.read_csv(panel_path, low_memory=False)
    events = pd.read_csv(events_path)
    return carrier_market, panel, events
