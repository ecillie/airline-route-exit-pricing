"""Robustness checks for the matched ULCC-exit event-study design.

This module deliberately performs no work on import. Expensive operations run
only when requested by the robustness CLI.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, cast, runtime_checkable

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

from ..models.ulcc.event_study import (
    EventStudySettings,
    _collapse_to_matched_differences,
    _fit_difference_model,
    _prepare_model_data,
    add_outcome_transforms,
)
from ..util.parquet_tables import read_table

_TOPIC = "ulcc"
_EXITS_COMMAND = "uv run python expand_ulcc_dataset.py"
_MATCHING_COMMAND = "uv run python match_ulcc_controls.py"
# Exits tables come first, so that a fresh folder is told to run the exits stage first.
_INPUT_STAGES = {
    "market_quarter_panel": ("Exits", "exits", _EXITS_COMMAND),
    "stacked_event_study_panel": ("Matching", "matching", _MATCHING_COMMAND),
    "matched_control_pairs": ("Matching", "matching", _MATCHING_COMMAND),
}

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


def require_input_tables(tables: Iterable[str], base_dir: Path) -> None:
    """Raise ``FileNotFoundError`` naming the stage to run for the first missing input table."""
    wanted = set(tables)
    for table, (title, stage, command) in _INPUT_STAGES.items():
        path = base_dir / _TOPIC / f"{table}.parquet"
        if table in wanted and not path.is_file():
            raise FileNotFoundError(
                f"{title} table {path} is missing; run the {stage} stage first with `{command}`."
            )


def read_stacked_panel(base_dir: Path) -> pd.DataFrame:
    panel = read_table(_TOPIC, "stacked_event_study_panel", base_dir=base_dir)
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
    return add_outcome_transforms(panel)


@runtime_checkable
class MatchedControlRow(Protocol):
    control_market: str
    control_weight: float


def plot_event_study(coefficients: pd.DataFrame, output_path: Path, *, title: str) -> None:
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


@dataclass(slots=True, frozen=True)
class PreTreatmentSlope:
    outcome: str

    def __call__(self, group: pd.DataFrame) -> float:
        return _pre_treatment_slope(group, self.outcome)


def _prepare_specification_stability_data(
    panel: pd.DataFrame,
    outcome: str,
    settings: EventStudySettings,
) -> pd.DataFrame:
    data = _prepare_model_data(panel, outcome, settings)
    required_controls = {
        "departures",
        "route_distance",
        "active_carriers",
        "passenger_hhi",
    }
    missing = required_controls.difference(data.columns)
    if missing:
        raise ValueError(f"Specification stability requires panel columns: {sorted(missing)}")

    collapsed = _collapse_to_matched_differences(data, outcome)
    complete_cells = collapsed[["stack_id", "quarter"]]
    data = data.merge(
        complete_cells,
        on=["stack_id", "quarter"],
        how="inner",
        validate="many_to_one",
    )
    cluster_map = collapsed.drop_duplicates("stack_id").set_index("stack_id")["control_cluster"]
    data["control_cluster"] = data["stack_id"].map(cluster_map)
    data["treated_post"] = (data["is_treated_market"].eq(1) & data["event_time"].ge(0)).astype(int)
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
    slopes = (
        grouped[["event_time", outcome]]
        .apply(PreTreatmentSlope(outcome=outcome))
        .rename("pre_outcome_trend")
    )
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
            f"{outcome} ~ treated_post + C(stack_id) + C(event_time) + {control_formula}",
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
    for number, (name, formula, fixed_effects, controls) in enumerate(specifications, start=1):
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
                "preferred_specification": name == "preferred_stack_market_and_stack_time_fe",
            }
        )
    return pd.DataFrame(rows)


def summarize_specification_stability(results: pd.DataFrame) -> pd.DataFrame:
    if results.empty:
        raise ValueError("No specification-stability results are available.")
    summaries: list[pd.DataFrame] = []
    for outcome, group in results.groupby("outcome", observed=True, sort=False):
        ordered = group.sort_values("specification_number").copy()
        preferred = ordered.loc[ordered["preferred_specification"]]
        if len(preferred) != 1:
            raise ValueError(f"Expected one preferred specification for outcome {outcome!r}.")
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
        ordered = ordered[
            [
                "outcome",
                "specification_number",
                "specification",
                "coefficient",
                "p_value",
                "significance_stars",
                "significance_level",
                "preferred_specification",
            ]
        ]
        ordered["coefficient_sign_preserved"] = sign_preserved
        ordered["minimum_coefficient"] = float(group["coefficient"].min())
        ordered["maximum_coefficient"] = float(group["coefficient"].max())
        ordered["preferred_model_coefficient"] = preferred_coefficient
        ordered["percent_difference_from_preferred"] = percent_difference
        summaries.append(ordered)
    return pd.concat(summaries, ignore_index=True)


def plot_specification_stability(results: pd.DataFrame, output_path: Path, *, title: str) -> None:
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
        for number, name in zip(x, ordered["specification"], strict=True)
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


def build_spillover_panel(base_dir: Path) -> pd.DataFrame:
    panel = read_table(_TOPIC, "market_quarter_panel", base_dir=base_dir)
    pairs = read_table(_TOPIC, "matched_control_pairs", base_dir=base_dir)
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

    numeric_sums = ["departures", "seats", "t100_passengers"]
    for column in [*numeric_sums, "sampled_passengers", "average_fare"]:
        panel[column] = pd.to_numeric(panel[column], errors="coerce")
    panel["fare_weight"] = (
        panel["sampled_passengers"].where(panel["average_fare"].notna(), 0).fillna(0)
    )
    panel["fare_numerator"] = panel["average_fare"].fillna(0) * panel["fare_weight"]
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
    identities = panel.drop_duplicates("market").set_index("market")[
        [
            "airport_1",
            "airport_2",
        ]
    ]
    direct = panel.set_index(["market", "quarter"])
    output: list[pd.DataFrame] = []

    for stack_id, group in pairs.groupby("stack_id", observed=True, sort=False):
        first = group.iloc[0]
        cohort = cast(pd.Period, pd.Period(first["treatment_cohort"], freq="Q"))
        pre_length = int(first["event_window_pre_quarters"])
        post_length = int(first["event_window_post_quarters"])
        quarters = pd.period_range(
            pd.Period(ordinal=cohort.ordinal - pre_length, freq="Q"),
            pd.Period(ordinal=cohort.ordinal + post_length, freq="Q"),
            freq="Q",
        )
        anchors = [(first["treated_market"], 1, 1.0)] + [
            (row.control_market, 0, float(row.control_weight))
            for row in cast(Iterable[MatchedControlRow], group.itertuples(index=False))
        ]
        for anchor, treated, weight in anchors:
            if anchor not in identities.index:
                continue
            airport_1, airport_2 = identities.loc[anchor]
            adjacent = (
                endpoint_quarter.loc[
                    endpoint_quarter["endpoint"].isin([airport_1, airport_2])
                    & endpoint_quarter["quarter"].isin(quarters)
                ]
                .groupby("quarter", observed=True)[endpoint_columns]
                .sum()
            )
            adjacent = adjacent.reindex(quarters, fill_value=0)
            adjacent.index.name = "quarter"
            anchor_index = pd.MultiIndex.from_product(
                [[anchor], quarters], names=["market", "quarter"]
            )
            anchor_rows = direct.reindex(anchor_index)
            for column in endpoint_columns:
                direct_values = (
                    pd.to_numeric(anchor_rows[column], errors="coerce").fillna(0).to_numpy()
                )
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
            spillover["event_time"] = spillover["quarter"].astype("int64") - cohort.ordinal
            output.append(spillover)
    if not output:
        return pd.DataFrame()
    result = pd.concat(output, ignore_index=True)
    result["log_spillover_average_fare"] = np.log(
        result["spillover_average_fare"].where(result["spillover_average_fare"] > 0)
    )
    for source in (
        "spillover_departures",
        "spillover_seats",
        "spillover_t100_passengers",
        "spillover_route_count",
    ):
        result[f"log1p_{source}"] = np.log1p(result[source].clip(lower=0))
    return result
