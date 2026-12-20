"""Fit sparse simplex weights using only pretreatment risk-set features."""

from typing import cast

import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, minimize

from ..control_matching import MATCH_FEATURE_WEIGHTS, MATCH_FEATURES
from ..matching.features import calculate_balance_diagnostics, standardized_distance
from .domain import FollowupOptions


def fit_simplex_weights(
    candidates: np.ndarray,
    treated: np.ndarray,
    priorities: np.ndarray,
    squared_distances: np.ndarray,
    running_gap: np.ndarray,
    running_priorities: np.ndarray,
    options: FollowupOptions,
) -> np.ndarray:
    count = len(candidates)
    running_penalty = options.running_penalty if options.sequential_calibration else 0.0
    constraint = LinearConstraint(np.ones((1, count)), 1.0, 1.0)

    def objective(weights: np.ndarray) -> float:
        difference = candidates.T @ weights - treated
        return float(
            np.dot(priorities, difference**2)
            + running_penalty
            * np.dot(running_priorities, (running_gap + difference) ** 2)
            + options.distance_penalty * np.dot(weights, squared_distances)
            + options.concentration_penalty * np.dot(weights, weights)
        )

    def gradient(weights: np.ndarray) -> np.ndarray:
        difference = candidates.T @ weights - treated
        return (
            2 * candidates @ (priorities * difference)
            + 2
            * running_penalty
            * candidates
            @ (running_priorities * (running_gap + difference))
            + options.distance_penalty * squared_distances
            + 2 * options.concentration_penalty * weights
        )

    def hessian(weights: np.ndarray) -> np.ndarray:
        diagonal = priorities + running_penalty * running_priorities
        return 2 * (
            candidates * diagonal
        ) @ candidates.T + 2 * options.concentration_penalty * np.eye(count)

    initial = np.ones(count) / count
    result = minimize(
        objective,
        initial,
        jac=gradient,
        bounds=Bounds(0, 1),
        constraints=constraint,
        method="SLSQP",
        options={"maxiter": 500, "ftol": 1e-7},
    )
    if not result.success:
        result = minimize(
            objective,
            initial,
            jac=gradient,
            hess=hessian,
            bounds=Bounds(0, 1),
            constraints=constraint,
            method="trust-constr",
            options={"maxiter": 1000, "gtol": 1e-8},
        )
    if not result.success:
        raise ValueError(f"Pretreatment weight optimization failed: {result.message}")
    return result.x / result.x.sum()


def select_event_controls(
    group: pd.DataFrame,
    cumulative_gap: np.ndarray,
    options: FollowupOptions,
) -> tuple[pd.DataFrame, pd.DataFrame, np.ndarray]:
    treated = group.loc[group["sample"].eq("treated")].iloc[0]
    eligible = group.loc[group["sample"].eq("eligible_control")].copy()
    scaling = pd.concat([treated.to_frame().T, eligible], ignore_index=True)
    eligible["match_distance"] = standardized_distance(
        treated, eligible, scaling, MATCH_FEATURES, MATCH_FEATURE_WEIGHTS
    )
    candidate = eligible.sort_values(["match_distance", "market"]).head(
        options.candidate_count
    )
    features = list(MATCH_FEATURES)
    medians = scaling[features].median(numeric_only=True).fillna(0)
    scale = scaling[features].astype(float).std(ddof=0)
    scale = scale.where(scale.gt(0), 1.0).fillna(1.0)
    candidate_values = candidate[features].astype(float).fillna(medians).to_numpy()
    treated_values = treated[features].astype(float).fillna(medians).to_numpy()
    standardized = candidate_values / scale.to_numpy()
    target = treated_values / scale.to_numpy()
    screened = {
        "log_pre_passengers",
        "log_pre_departures",
        "pre_log_fare_level",
        "fare_change_m4_m3",
        "fare_change_m3_m2",
        "fare_change_m2_m1",
    }
    priorities = np.array([5.0 if feature in screened else 1.0 for feature in features])
    running_priorities = np.array(
        [5.0 if feature in screened else 0.0 for feature in features]
    )
    distances = candidate["match_distance"].to_numpy(dtype=float) ** 2
    weights = fit_simplex_weights(
        standardized,
        target,
        priorities,
        distances,
        cumulative_gap / scale.to_numpy(),
        running_priorities,
        options,
    )
    retained_indices = np.argsort(-weights)[: options.control_count]
    retained = candidate.iloc[retained_indices].copy()
    weights = fit_simplex_weights(
        standardized[retained_indices],
        target,
        priorities,
        distances[retained_indices],
        cumulative_gap / scale.to_numpy(),
        running_priorities,
        options,
    )
    retained["match_weight"] = weights
    retained = retained.loc[retained["match_weight"].gt(1e-6)].copy()
    retained["match_weight"] /= retained["match_weight"].sum()
    selected_values = retained[features].astype(float).fillna(medians).to_numpy()
    event_gap = selected_values.T @ retained["match_weight"].to_numpy() - treated_values
    return retained, eligible, cumulative_gap + event_gap


def select_followup_controls(
    features: pd.DataFrame,
    pairs: pd.DataFrame,
    options: FollowupOptions,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    order = (
        pairs[["stack_id", "treatment_cohort"]]
        .drop_duplicates()
        .sort_values(["treatment_cohort", "stack_id"])
    )
    grouped = features.groupby("stack_id", sort=False)
    cumulative_gap = np.zeros(len(MATCH_FEATURES))
    controls: list[pd.DataFrame] = []
    balance_rows: list[pd.DataFrame] = []
    for stack in order["stack_id"]:
        group = cast(pd.DataFrame, grouped.get_group(stack))
        selected, eligible, cumulative_gap = select_event_controls(
            group, cumulative_gap, options
        )
        selected["stack_id"] = stack
        controls.append(selected)
        balance_rows.extend(
            [
                group.loc[group["sample"].eq("treated")],
                eligible,
                selected.assign(sample="matched_control"),
            ]
        )
    chosen = pd.concat(controls, ignore_index=True)
    balance = calculate_balance_diagnostics(
        pd.concat(balance_rows, ignore_index=True), MATCH_FEATURES
    )
    return chosen, balance
