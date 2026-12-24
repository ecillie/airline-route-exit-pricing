"""Event-study and drop-event-period estimators on the matched treated-control cells."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import cast

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

DEFAULT_OUTCOMES = (
    "log_average_fare",
    "log1p_t100_passengers",
    "log1p_departures",
    "log1p_seats",
)


@dataclass(slots=True, frozen=True)
class EventStudySettings:
    min_event_time: "int" = -4
    max_event_time: "int" = 4
    reference_period: "int" = -1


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
            f"Outcome {outcome!r} is unavailable. Available columns include {sorted(panel.columns)}"
        )
    data = panel.loc[
        panel["event_time"].between(settings.min_event_time, settings.max_event_time)
    ].copy()
    data[outcome] = pd.to_numeric(data[outcome], errors="coerce")
    data = data.dropna(subset=[outcome, "comparison_weight"])
    data = data.loc[data["comparison_weight"].gt(0)]
    data["quarter_string"] = data["quarter"].astype(str)
    data["stack_market_fe"] = data["stack_id"].astype(str) + "::" + data["market"].astype(str)
    data["stack_quarter_fe"] = data["stack_id"].astype(str) + "::" + data["quarter_string"]
    return data


def _sorted_market_codes(values: pd.Series) -> tuple[str, ...]:
    return tuple(sorted(set(values.astype(str))))


def _collapse_to_matched_differences(data: pd.DataFrame, outcome: str) -> pd.DataFrame:
    expected_controls = (
        data.loc[data["is_treated_market"].eq(0)]
        .groupby("stack_id", observed=True)["market"]
        .agg(_sorted_market_codes)
    )
    rows: list[dict] = []
    groups = cast(
        Iterable[tuple[tuple[object, object], pd.DataFrame]],
        data.groupby(["stack_id", "quarter"], observed=True, sort=False),
    )
    for (stack_id, quarter), cell in groups:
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
    formula = f"outcome_difference ~ {' + '.join(regressors)} + C(stack_id)"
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
    if not (settings.min_event_time <= settings.reference_period <= settings.max_event_time):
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
    for event_time, column in zip(event_times, regressors, strict=True):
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
                    "reject_at_5_percent": bool(float(np.asarray(test.pvalue).squeeze()) < 0.05),
                }
            ]
        )
    else:
        parallel = pd.DataFrame(
            columns=pd.Index(
                [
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
        )
    return coefficients, parallel, result


def estimate_drop_event_period(
    panel: pd.DataFrame,
    outcome: str,
    settings: EventStudySettings,
) -> pd.DataFrame:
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
