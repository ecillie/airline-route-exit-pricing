"""Construct pretreatment features, match distance, and balance summaries."""

from collections.abc import Mapping

import numpy as np
import pandas as pd


def _slope(group: pd.DataFrame, value: str) -> float:
    usable = group[["relative_pre_period", value]].dropna()
    if len(usable) < 2 or usable["relative_pre_period"].nunique() < 2:
        return np.nan
    x = usable["relative_pre_period"].to_numpy(dtype=float)
    y = usable[value].to_numpy(dtype=float)
    x = x - x.mean()
    denominator = float(np.dot(x, x))
    return float(np.dot(x, y - y.mean()) / denominator)


def _pre_trends(group: pd.DataFrame) -> pd.Series:
    return pd.Series(
        {
            "departure_trend": _slope(group, "log_departures"),
            "fare_trend": _slope(group, "log_fare"),
        }
    )


def _positive_values(values: pd.Series) -> pd.Series:
    return values > 0


def build_pre_features(
    panel: pd.DataFrame,
    markets: set[str],
    cohort: pd.Period,
    pre_periods: int,
    match_features: tuple[str, ...],
) -> pd.DataFrame:
    start = cohort - pre_periods
    pre = panel.loc[
        panel["market"].isin(markets) & panel["quarter"].between(start, cohort - 1)
    ].copy()
    if pre.empty:
        return pd.DataFrame(columns=pd.Index(["market", *match_features]))

    pre["relative_pre_period"] = pre["quarter"].astype("int64") - cohort.ordinal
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
    trends = (
        grouped[["relative_pre_period", "log_departures", "log_fare"]]
        .apply(_pre_trends)
        .reset_index()
    )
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
    features["log_pre_seats"] = np.log1p(features.pop("pre_seats").clip(lower=0))
    features["log_pre_passengers"] = np.log1p(
        features.pop("pre_passengers").clip(lower=0)
    )
    features["log_pre_average_fare"] = np.log(
        features.pop("pre_average_fare").where(_positive_values)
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


def standardized_distance(
    treated: pd.Series,
    controls: pd.DataFrame,
    scaling_sample: pd.DataFrame,
    match_features: tuple[str, ...],
    match_feature_weights: Mapping[str, float],
) -> pd.Series:
    features = list(match_features)
    medians = scaling_sample[features].median(numeric_only=True)
    scale = scaling_sample[features].std(ddof=0).replace(0, 1).fillna(1)
    treated_values = treated[features].astype(float).fillna(medians).fillna(0)
    control_values = controls[features].astype(float).fillna(medians).fillna(0)
    differences = control_values.subtract(treated_values).divide(scale)
    weights = pd.Series(match_feature_weights).reindex(features).fillna(1.0)
    return np.sqrt(
        differences.pow(2).multiply(weights, axis="columns").sum(axis=1) / weights.sum()
    )


def _weighted_stats(frame: pd.DataFrame, feature: str) -> tuple[float, float]:
    usable = frame[[feature, "match_weight"]].dropna()
    if usable.empty or usable["match_weight"].sum() <= 0:
        return np.nan, np.nan
    values = usable[feature].to_numpy(dtype=float)
    weights = usable["match_weight"].to_numpy(dtype=float)
    mean = float(np.average(values, weights=weights))
    variance = float(np.average((values - mean) ** 2, weights=weights))
    return mean, np.sqrt(variance)


def _standardized_mean_difference(
    treated_mean: float,
    treated_sd: float,
    control_mean: float,
    control_sd: float,
) -> float:
    pooled = np.sqrt((treated_sd**2 + control_sd**2) / 2)
    if not np.isfinite(pooled) or pooled == 0:
        return 0.0 if treated_mean == control_mean else np.nan
    return float((treated_mean - control_mean) / pooled)


def calculate_balance_diagnostics(
    features: pd.DataFrame, match_features: tuple[str, ...]
) -> pd.DataFrame:
    rows: list[dict] = []
    treated = features.loc[features["sample"].eq("treated")]
    eligible = features.loc[features["sample"].eq("eligible_control")]
    matched = features.loc[features["sample"].eq("matched_control")]
    for feature in match_features:
        treated_mean, treated_sd = _weighted_stats(treated, feature)
        before_mean, before_sd = _weighted_stats(eligible, feature)
        after_mean, after_sd = _weighted_stats(matched, feature)

        rows.append(
            {
                "feature": feature,
                "treated_mean": treated_mean,
                "eligible_control_mean": before_mean,
                "matched_control_mean": after_mean,
                "smd_before_matching": _standardized_mean_difference(
                    treated_mean, treated_sd, before_mean, before_sd
                ),
                "smd_after_matching": _standardized_mean_difference(
                    treated_mean, treated_sd, after_mean, after_sd
                ),
                "abs_smd_after_matching": abs(
                    _standardized_mean_difference(
                        treated_mean, treated_sd, after_mean, after_sd
                    )
                ),
                "treated_nonmissing": int(treated[feature].notna().sum()),
                "matched_control_nonmissing": int(matched[feature].notna().sum()),
            }
        )
    return pd.DataFrame(rows)
