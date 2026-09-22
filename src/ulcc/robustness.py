"""Robustness checks for the matched ULCC-exit event-study design.

This module deliberately performs no work on import. Expensive operations run
only when requested by the robustness CLI.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf


DEFAULT_OUTCOMES = (
    "log_average_fare",
    "log1p_t100_passengers",
    "log1p_departures",
    "log1p_seats",
)

SPECIFICATION_STABILITY_ORDER = (
    "basic_matched_sample",
    "stack_and_event_time_fe",
    "stack_event_time_and_pre_treatment_controls",
    "stack_market_and_event_time_fe",
    "stack_market_and_calendar_time_fe",
    "preferred_stack_market_and_stack_time_fe",
)

PRE_TREATMENT_CONTROLS = (
    "pre_mean_outcome",
    "pre_outcome_trend",
    "pre_log_departures",
    "pre_active_carriers",
    "pre_passenger_hhi",
    "route_distance_baseline",
)


@dataclass(frozen=True)
class EventStudySettings:
    min_event_time: int = -4
    max_event_time: int = 4
    reference_period: int = -1


def read_stacked_panel(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Stacked panel not found: {path}")
    panel = pd.read_csv(path, low_memory=False)
    required = {
        "stack_id",
        "market",
        "quarter",
        "is_treated_market",
        "event_time",
        "comparison_weight",
    }
    missing = required.difference(panel.columns)
    if missing:
        raise ValueError(f"Stacked panel is missing columns: {sorted(missing)}")
    panel["quarter"] = pd.PeriodIndex(panel["quarter"], freq="Q")
    return add_outcome_transforms(panel)


def add_outcome_transforms(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    for source, target in (
        ("departures", "log1p_departures"),
        ("seats", "log1p_seats"),
        ("t100_passengers", "log1p_t100_passengers"),
        ("sampled_passengers", "log1p_sampled_passengers"),
    ):
        if source in result:
            values = pd.to_numeric(result[source], errors="coerce").clip(lower=0)
            result[target] = np.log1p(values)
    if "log_average_fare" not in result and "average_fare" in result:
        fares = pd.to_numeric(result["average_fare"], errors="coerce")
        result["log_average_fare"] = np.log(fares.where(fares > 0))
    return result


def _prepare_model_data(
    panel: pd.DataFrame,
    outcome: str,
    settings: EventStudySettings,
) -> pd.DataFrame:
    if outcome not in panel:
        raise ValueError(
            f"Outcome {outcome!r} is unavailable. Available columns include "
            f"{sorted(panel.columns)}"
        )
    data = panel.loc[
        panel["event_time"].between(
            settings.min_event_time, settings.max_event_time
        )
    ].copy()
    data[outcome] = pd.to_numeric(data[outcome], errors="coerce")
    data = data.dropna(subset=[outcome, "comparison_weight"])
    data = data.loc[data["comparison_weight"].gt(0)]
    data["quarter_string"] = data["quarter"].astype(str)
    data["stack_market_fe"] = (
        data["stack_id"].astype(str) + "::" + data["market"].astype(str)
    )
    data["stack_quarter_fe"] = (
        data["stack_id"].astype(str) + "::" + data["quarter_string"]
    )
    return data


def _collapse_to_matched_differences(
    data: pd.DataFrame, outcome: str
) -> pd.DataFrame:
    """Collapse each stack-quarter to treated minus weighted-control outcome.

    This is algebraically equivalent to the individual-level model with
    stack-by-market and stack-by-quarter fixed effects, but it avoids the rank
    deficiency caused by disconnected fixed-effect components across stacks.
    Cells missing either the treated outcome or any matched-control outcome are
    excluded rather than identified from a singleton observation.
    """
    expected_controls = (
        data.loc[data["is_treated_market"].eq(0)]
        .groupby("stack_id", observed=True)["market"]
        .agg(lambda values: tuple(sorted(set(values.astype(str)))))
    )
    rows: list[dict] = []
    for (stack_id, quarter), cell in data.groupby(
        ["stack_id", "quarter"], observed=True, sort=False
    ):
        treated = cell.loc[cell["is_treated_market"].eq(1), outcome].dropna()
        controls = cell.loc[
            cell["is_treated_market"].eq(0),
            ["market", outcome, "comparison_weight"],
        ].dropna(subset=[outcome, "comparison_weight"])
        expected = expected_controls.get(stack_id, ())
        if len(treated) != 1 or set(controls["market"].astype(str)) != set(expected):
            continue
        if controls.empty or controls["comparison_weight"].sum() <= 0:
            continue
        control_mean = float(
            np.average(
                controls[outcome].to_numpy(dtype=float),
                weights=controls["comparison_weight"].to_numpy(dtype=float),
            )
        )
        first = cell.iloc[0]
        rows.append(
            {
                "stack_id": str(stack_id),
                "quarter": quarter,
                "event_time": int(first["event_time"]),
                "outcome_difference": float(treated.iloc[0]) - control_mean,
                "control_cluster": "|".join(expected),
            }
        )
    return pd.DataFrame(rows)


def _fit_difference_model(data: pd.DataFrame, regressors: list[str]):
    if data.empty:
        raise ValueError("No complete treated/control cells remain for estimation.")
    formula = (
        f"outcome_difference ~ {' + '.join(regressors)} + C(stack_id)"
    )
    stack_codes = pd.factorize(data["stack_id"])[0]
    control_codes = pd.factorize(data["control_cluster"])[0]
    cluster_groups = np.column_stack([stack_codes, control_codes])
    return smf.ols(
        formula=formula,
        data=data,
    ).fit(
        cov_type="cluster",
        cov_kwds={"groups": cluster_groups, "use_correction": True},
    )


def _event_column(event_time: int) -> str:
    return f"event_m{abs(event_time)}" if event_time < 0 else f"event_p{event_time}"


def estimate_event_study(
    panel: pd.DataFrame,
    outcome: str,
    settings: EventStudySettings,
) -> tuple[pd.DataFrame, pd.DataFrame, object]:
    """Estimate dynamic effects and a joint test of all included leads."""
    if not (
        settings.min_event_time
        <= settings.reference_period
        <= settings.max_event_time
    ):
        raise ValueError("The reference period must lie inside the event window.")
    if settings.reference_period >= 0:
        raise ValueError("The event-study reference period must be pretreatment.")
    individual_data = _prepare_model_data(panel, outcome, settings)
    data = _collapse_to_matched_differences(individual_data, outcome)
    event_times = [
        value
        for value in range(settings.min_event_time, settings.max_event_time + 1)
        if value != settings.reference_period
    ]
    regressors: list[str] = []
    for event_time in event_times:
        column = _event_column(event_time)
        data[column] = data["event_time"].eq(event_time).astype(int)
        regressors.append(column)
    result = _fit_difference_model(data, regressors)
    confidence = result.conf_int()
    rows = [
        {
            "outcome": outcome,
            "event_time": settings.reference_period,
            "coefficient": 0.0,
            "standard_error": 0.0,
            "ci_lower": 0.0,
            "ci_upper": 0.0,
            "reference_period": True,
            "observations": int(result.nobs),
            "clusters": int(data["stack_id"].nunique()),
        }
    ]
    for event_time, column in zip(event_times, regressors):
        rows.append(
            {
                "outcome": outcome,
                "event_time": event_time,
                "coefficient": float(result.params[column]),
                "standard_error": float(result.bse[column]),
                "ci_lower": float(confidence.loc[column, 0]),
                "ci_upper": float(confidence.loc[column, 1]),
                "reference_period": False,
                "observations": int(result.nobs),
                "clusters": int(data["stack_id"].nunique()),
            }
        )
    coefficients = pd.DataFrame(rows).sort_values("event_time")

    pretreatment_periods = [value for value in event_times if value < 0]
    lead_columns = [_event_column(value) for value in pretreatment_periods]
    if lead_columns:
        test = result.f_test(" = 0, ".join(lead_columns) + " = 0")
        parallel = pd.DataFrame(
            [
                {
                    "outcome": outcome,
                    "null_hypothesis": "All included pretreatment leads equal zero",
                    "lead_periods": "|".join(map(str, pretreatment_periods)),
                    "f_statistic": float(np.asarray(test.fvalue).squeeze()),
                    "p_value": float(np.asarray(test.pvalue).squeeze()),
                    "df_numerator": float(test.df_num),
                    "df_denominator": float(test.df_denom),
                    "reject_at_5_percent": bool(
                        float(np.asarray(test.pvalue).squeeze()) < 0.05
                    ),
                }
            ]
        )
    else:
        parallel = pd.DataFrame(
            columns=[
                "outcome",
                "null_hypothesis",
                "lead_periods",
                "f_statistic",
                "p_value",
                "df_numerator",
                "df_denominator",
                "reject_at_5_percent",
            ]
        )
    return coefficients, parallel, result


def plot_event_study(
    coefficients: pd.DataFrame, output_path: Path, *, title: str
) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ordered = coefficients.sort_values("event_time")
    x = ordered["event_time"].to_numpy()
    y = ordered["coefficient"].to_numpy()
    lower = ordered["ci_lower"].to_numpy()
    upper = ordered["ci_upper"].to_numpy()
    figure, axis = plt.subplots(figsize=(8, 5))
    axis.errorbar(
        x,
        y,
        yerr=np.vstack([y - lower, upper - y]),
        fmt="o-",
        capsize=3,
        color="#1f5a94",
    )
    axis.axhline(0, color="black", linewidth=1)
    axis.axvline(-0.5, color="#9b2c2c", linestyle="--", linewidth=1)
    axis.set_xlabel("Quarters relative to ULCC exit")
    axis.set_ylabel("Estimated treatment effect")
    axis.set_title(title)
    axis.grid(axis="y", alpha=0.25)
    figure.tight_layout()
    figure.savefig(output_path, dpi=180)
    plt.close(figure)


def estimate_drop_event_period(
    panel: pd.DataFrame,
    outcome: str,
    settings: EventStudySettings,
) -> pd.DataFrame:
    """Compare the average post effect with and without event quarter zero."""
    individual_data = _prepare_model_data(panel, outcome, settings)
    base = _collapse_to_matched_differences(individual_data, outcome)
    rows: list[dict] = []
    for specification, drop_zero, post_start in (
        ("includes_event_period", False, 0),
        ("drops_event_period", True, 1),
    ):
        data = base.loc[base["event_time"].ne(0)].copy() if drop_zero else base.copy()
        data["treated_post"] = data["event_time"].ge(post_start).astype(int)
        result = _fit_difference_model(data, ["treated_post"])
        confidence = result.conf_int().loc["treated_post"]
        rows.append(
            {
                "outcome": outcome,
                "specification": specification,
                "event_period_dropped": drop_zero,
                "post_period_begins": post_start,
                "coefficient": float(result.params["treated_post"]),
                "standard_error": float(result.bse["treated_post"]),
                "p_value": float(result.pvalues["treated_post"]),
                "ci_lower": float(confidence.iloc[0]),
                "ci_upper": float(confidence.iloc[1]),
                "observations": int(result.nobs),
                "clusters": int(data["stack_id"].nunique()),
            }
        )
    return pd.DataFrame(rows)


def _significance_stars(p_value: float) -> str:
    if p_value < 0.01:
        return "***"
    if p_value < 0.05:
        return "**"
    if p_value < 0.10:
        return "*"
    return ""


def _significance_level(p_value: float) -> str:
    if p_value < 0.01:
        return "1 percent"
    if p_value < 0.05:
        return "5 percent"
    if p_value < 0.10:
        return "10 percent"
    return "not significant at 10 percent"


def _pre_treatment_slope(group: pd.DataFrame, outcome: str) -> float:
    usable = group[["event_time", outcome]].dropna()
    if len(usable) < 2 or usable["event_time"].nunique() < 2:
        return 0.0
    x = usable["event_time"].to_numpy(dtype=float)
    y = usable[outcome].to_numpy(dtype=float)
    x = x - x.mean()
    denominator = float(np.dot(x, x))
    if denominator == 0:
        return 0.0
    return float(np.dot(x, y - y.mean()) / denominator)


def _prepare_specification_stability_data(
    panel: pd.DataFrame,
    outcome: str,
    settings: EventStudySettings,
) -> pd.DataFrame:
    """Return complete matched cells with strictly pretreatment covariates."""
    data = _prepare_model_data(panel, outcome, settings)
    required_controls = {
        "departures",
        "route_distance",
        "active_carriers",
        "passenger_hhi",
    }
    missing = required_controls.difference(data.columns)
    if missing:
        raise ValueError(
            "Specification stability requires panel columns: "
            f"{sorted(missing)}"
        )

    collapsed = _collapse_to_matched_differences(data, outcome)
    complete_cells = collapsed[["stack_id", "quarter"]]
    data = data.merge(
        complete_cells,
        on=["stack_id", "quarter"],
        how="inner",
        validate="many_to_one",
    )
    cluster_map = collapsed.drop_duplicates("stack_id").set_index("stack_id")[
        "control_cluster"
    ]
    data["control_cluster"] = data["stack_id"].map(cluster_map)
    data["treated_post"] = (
        data["is_treated_market"].eq(1) & data["event_time"].ge(0)
    ).astype(int)
    data["log_departures"] = np.log1p(
        pd.to_numeric(data["departures"], errors="coerce").clip(lower=0)
    )

    pre = data.loc[data["event_time"].lt(0)].copy()
    grouped = pre.groupby("stack_market_fe", observed=True)
    baseline = grouped.agg(
        pre_mean_outcome=(outcome, "mean"),
        pre_log_departures=("log_departures", "mean"),
        pre_active_carriers=("active_carriers", "mean"),
        pre_passenger_hhi=("passenger_hhi", "mean"),
        route_distance_baseline=("route_distance", "mean"),
    )
    slopes = grouped[["event_time", outcome]].apply(
        lambda group: _pre_treatment_slope(group, outcome)
    ).rename("pre_outcome_trend")
    baseline = baseline.join(slopes).reset_index()
    data = data.merge(
        baseline,
        on="stack_market_fe",
        how="left",
        validate="many_to_one",
    )
    missing_baseline = data[list(PRE_TREATMENT_CONTROLS)].isna().any(axis=1)
    if missing_baseline.any():
        raise ValueError(
            "Specification stability could not construct complete pretreatment "
            "controls for every matched market."
        )
    return data


def _fit_weighted_clustered_model(data: pd.DataFrame, formula: str):
    stack_codes = pd.factorize(data["stack_id"])[0]
    control_codes = pd.factorize(data["control_cluster"])[0]
    cluster_groups = np.column_stack([stack_codes, control_codes])
    return smf.wls(
        formula=formula,
        data=data,
        weights=data["comparison_weight"],
    ).fit(
        cov_type="cluster",
        cov_kwds={"groups": cluster_groups, "use_correction": True},
    )


def estimate_specification_stability(
    panel: pd.DataFrame,
    outcome: str,
    settings: EventStudySettings,
) -> pd.DataFrame:
    """Estimate an ordered specification ladder on the existing matched panel."""
    data = _prepare_specification_stability_data(panel, outcome, settings)
    active_controls = list(PRE_TREATMENT_CONTROLS)
    if outcome == "log1p_departures":
        active_controls.remove("pre_log_departures")
    control_formula = " + ".join(active_controls)
    specifications = (
        (
            "basic_matched_sample",
            f"{outcome} ~ treated_post",
            "none",
            "none",
        ),
        (
            "stack_and_event_time_fe",
            f"{outcome} ~ treated_post + C(stack_id) + C(event_time)",
            "matched stack; relative event time",
            "none",
        ),
        (
            "stack_event_time_and_pre_treatment_controls",
            f"{outcome} ~ treated_post + C(stack_id) + C(event_time) + "
            f"{control_formula}",
            "matched stack; relative event time",
            "|".join(active_controls),
        ),
        (
            "stack_market_and_event_time_fe",
            f"{outcome} ~ treated_post + C(stack_market_fe) + C(event_time)",
            "stack-by-market; relative event time",
            "none (pretreatment levels absorbed by market fixed effects)",
        ),
        (
            "stack_market_and_calendar_time_fe",
            f"{outcome} ~ treated_post + C(stack_market_fe) + C(quarter_string)",
            "stack-by-market; calendar quarter",
            "none (pretreatment levels absorbed by market fixed effects)",
        ),
        (
            "preferred_stack_market_and_stack_time_fe",
            f"{outcome} ~ treated_post + C(stack_market_fe) + C(stack_quarter_fe)",
            "stack-by-market; stack-by-quarter",
            "none (pretreatment levels absorbed by market fixed effects)",
        ),
    )
    rows: list[dict] = []
    for number, (name, formula, fixed_effects, controls) in enumerate(
        specifications, start=1
    ):
        if name == "preferred_stack_market_and_stack_time_fe":
            model_data = _collapse_to_matched_differences(data, outcome)
            model_data["treated_post"] = model_data["event_time"].ge(0).astype(int)
            result = _fit_difference_model(model_data, ["treated_post"])
            treatment_clusters = int(model_data["stack_id"].nunique())
            control_clusters = int(model_data["control_cluster"].nunique())
        else:
            model_data = data
            result = _fit_weighted_clustered_model(model_data, formula)
            treatment_clusters = int(model_data["stack_id"].nunique())
            control_clusters = int(model_data["control_cluster"].nunique())
        coefficient = float(result.params["treated_post"])
        standard_error = float(result.bse["treated_post"])
        p_value = float(result.pvalues["treated_post"])
        confidence = result.conf_int().loc["treated_post"]
        rows.append(
            {
                "outcome": outcome,
                "specification_number": number,
                "specification": name,
                "coefficient": coefficient,
                "standard_error": standard_error,
                "t_statistic": coefficient / standard_error,
                "p_value": p_value,
                "ci_lower": float(confidence.iloc[0]),
                "ci_upper": float(confidence.iloc[1]),
                "significance_stars": _significance_stars(p_value),
                "significance_level": _significance_level(p_value),
                "observations": int(result.nobs),
                "treatment_event_clusters": treatment_clusters,
                "matched_control_clusters": control_clusters,
                "r_squared": float(result.rsquared),
                "adjusted_r_squared": float(result.rsquared_adj),
                "fixed_effects": fixed_effects,
                "controls": controls,
                "clustered_by": "treatment event and matched-control set",
                "preferred_specification": name
                == "preferred_stack_market_and_stack_time_fe",
            }
        )
    return pd.DataFrame(rows)


def summarize_specification_stability(results: pd.DataFrame) -> pd.DataFrame:
    """Add cross-specification evidence without declaring robustness."""
    if results.empty:
        raise ValueError("No specification-stability results are available.")
    summaries: list[pd.DataFrame] = []
    for outcome, group in results.groupby("outcome", observed=True, sort=False):
        ordered = group.sort_values("specification_number").copy()
        preferred = ordered.loc[ordered["preferred_specification"]]
        if len(preferred) != 1:
            raise ValueError(
                f"Expected one preferred specification for outcome {outcome!r}."
            )
        preferred_coefficient = float(preferred.iloc[0]["coefficient"])
        nonzero_signs = np.sign(ordered["coefficient"])
        sign_preserved = bool(nonzero_signs.nunique() == 1)
        if preferred_coefficient == 0:
            percent_difference = pd.Series(np.nan, index=ordered.index)
        else:
            percent_difference = (
                (ordered["coefficient"] - preferred_coefficient).abs()
                / abs(preferred_coefficient)
                * 100
            )
        ordered = ordered[[
            "outcome",
            "specification_number",
            "specification",
            "coefficient",
            "p_value",
            "significance_stars",
            "significance_level",
            "preferred_specification",
        ]]
        ordered["coefficient_sign_preserved"] = sign_preserved
        ordered["minimum_coefficient"] = float(group["coefficient"].min())
        ordered["maximum_coefficient"] = float(group["coefficient"].max())
        ordered["preferred_model_coefficient"] = preferred_coefficient
        ordered["percent_difference_from_preferred"] = percent_difference
        summaries.append(ordered)
    return pd.concat(summaries, ignore_index=True)


def plot_specification_stability(
    results: pd.DataFrame, output_path: Path, *, title: str
) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ordered = results.sort_values("specification_number")
    x = ordered["specification_number"].to_numpy()
    y = ordered["coefficient"].to_numpy()
    lower = ordered["ci_lower"].to_numpy()
    upper = ordered["ci_upper"].to_numpy()
    labels = [
        f"{number}. {name.replace('_', ' ')}"
        for number, name in zip(x, ordered["specification"])
    ]
    figure, axis = plt.subplots(figsize=(11, 6))
    axis.errorbar(
        x,
        y,
        yerr=np.vstack([y - lower, upper - y]),
        fmt="o",
        capsize=4,
        color="#1f5a94",
    )
    axis.axhline(0, color="black", linewidth=1)
    axis.set_xticks(x, labels, rotation=35, ha="right")
    axis.set_xlabel("Regression specification")
    axis.set_ylabel("Estimated treatment effect")
    axis.set_title(title)
    axis.grid(axis="y", alpha=0.25)
    figure.tight_layout()
    figure.savefig(output_path, dpi=180)
    plt.close(figure)


def build_spillover_panel(
    market_panel_path: Path,
    pairs_path: Path,
) -> pd.DataFrame:
    """Aggregate routes sharing an endpoint with each treated/control route.

    The anchor route itself is subtracted. A positive post-exit passenger or
    departure effect in the treated anchor's neighboring-route network is
    consistent with demand substitution. This is a diagnostic, not a separate
    source of causal identification.
    """
    if not market_panel_path.exists():
        raise FileNotFoundError(f"Market panel not found: {market_panel_path}")
    if not pairs_path.exists():
        raise FileNotFoundError(f"Matched-pairs file not found: {pairs_path}")
    panel = pd.read_csv(market_panel_path, low_memory=False)
    pairs = pd.read_csv(pairs_path)
    required = {
        "market",
        "airport_1",
        "airport_2",
        "quarter",
        "departures",
        "seats",
        "t100_passengers",
        "sampled_passengers",
        "average_fare",
    }
    missing = required.difference(panel.columns)
    if missing:
        raise ValueError(f"Market panel is missing columns: {sorted(missing)}")
    pair_required = {
        "stack_id",
        "treated_market",
        "control_market",
        "treatment_cohort",
        "event_window_pre_quarters",
        "event_window_post_quarters",
        "control_weight",
    }
    pair_missing = pair_required.difference(pairs.columns)
    if pair_missing:
        raise ValueError(f"Matched-pairs file is missing: {sorted(pair_missing)}")

    panel["quarter"] = pd.PeriodIndex(panel["quarter"], freq="Q")
    numeric_sums = ["departures", "seats", "t100_passengers"]
    for column in [*numeric_sums, "sampled_passengers", "average_fare"]:
        panel[column] = pd.to_numeric(panel[column], errors="coerce")
    panel["fare_weight"] = panel["sampled_passengers"].where(
        panel["average_fare"].notna(), 0
    ).fillna(0)
    panel["fare_numerator"] = (
        panel["average_fare"].fillna(0) * panel["fare_weight"]
    )
    panel["route_observed"] = 1.0

    endpoint_columns = [
        *numeric_sums,
        "fare_weight",
        "fare_numerator",
        "route_observed",
    ]
    endpoint_long = pd.concat(
        [
            panel[["market", "quarter", "airport_1", *endpoint_columns]].rename(
                columns={"airport_1": "endpoint"}
            ),
            panel[["market", "quarter", "airport_2", *endpoint_columns]].rename(
                columns={"airport_2": "endpoint"}
            ),
        ],
        ignore_index=True,
    )
    endpoint_quarter = endpoint_long.groupby(
        ["endpoint", "quarter"], observed=True, as_index=False
    )[endpoint_columns].sum()
    identities = panel.drop_duplicates("market").set_index("market")[[
        "airport_1",
        "airport_2",
    ]]
    direct = panel.set_index(["market", "quarter"])
    output: list[pd.DataFrame] = []

    for stack_id, group in pairs.groupby("stack_id", observed=True, sort=False):
        first = group.iloc[0]
        cohort = pd.Period(first["treatment_cohort"], freq="Q")
        pre_length = int(first["event_window_pre_quarters"])
        post_length = int(first["event_window_post_quarters"])
        quarters = pd.period_range(
            cohort - pre_length,
            cohort + post_length,
            freq="Q",
        )
        anchors = [(first["treated_market"], 1, 1.0)] + [
            (row.control_market, 0, float(row.control_weight))
            for row in group.itertuples(index=False)
        ]
        for anchor, treated, weight in anchors:
            if anchor not in identities.index:
                continue
            airport_1, airport_2 = identities.loc[anchor]
            adjacent = endpoint_quarter.loc[
                endpoint_quarter["endpoint"].isin([airport_1, airport_2])
                & endpoint_quarter["quarter"].isin(quarters)
            ].groupby("quarter", observed=True)[endpoint_columns].sum()
            adjacent = adjacent.reindex(quarters, fill_value=0)
            adjacent.index.name = "quarter"
            anchor_index = pd.MultiIndex.from_product(
                [[anchor], quarters], names=["market", "quarter"]
            )
            anchor_rows = direct.reindex(anchor_index)
            for column in endpoint_columns:
                direct_values = pd.to_numeric(
                    anchor_rows[column], errors="coerce"
                ).fillna(0).to_numpy()
                adjacent[column] = np.maximum(
                    adjacent[column].to_numpy() - 2 * direct_values,
                    0,
                )
            spillover = adjacent.reset_index().rename(
                columns={
                    "departures": "spillover_departures",
                    "seats": "spillover_seats",
                    "t100_passengers": "spillover_t100_passengers",
                    "route_observed": "spillover_route_count",
                }
            )
            spillover["spillover_average_fare"] = np.divide(
                spillover["fare_numerator"],
                spillover["fare_weight"],
                out=np.full(len(spillover), np.nan),
                where=spillover["fare_weight"].to_numpy() > 0,
            )
            spillover["stack_id"] = stack_id
            spillover["market"] = anchor
            spillover["anchor_airport_1"] = airport_1
            spillover["anchor_airport_2"] = airport_2
            spillover["is_treated_market"] = treated
            spillover["comparison_weight"] = weight
            spillover["event_time"] = (
                spillover["quarter"].astype("int64") - cohort.ordinal
            )
            output.append(spillover)
    if not output:
        return pd.DataFrame()
    result = pd.concat(output, ignore_index=True)
    result["log_spillover_average_fare"] = np.log(
        result["spillover_average_fare"].where(
            result["spillover_average_fare"] > 0
        )
    )
    for source in (
        "spillover_departures",
        "spillover_seats",
        "spillover_t100_passengers",
        "spillover_route_count",
    ):
        result[f"log1p_{source}"] = np.log1p(result[source].clip(lower=0))
    return result
