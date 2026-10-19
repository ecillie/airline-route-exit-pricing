"""Select control markets with global balance, reuse, and distance constraints."""

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csr_matrix, lil_matrix, vstack


@runtime_checkable
class OptimizationRiskSet(Protocol):
    @property
    def stack_id(self) -> str: ...

    @property
    def treated_feature(self) -> pd.Series: ...

    @property
    def eligible_features(self) -> pd.DataFrame: ...

    @property
    def ranked(self) -> pd.DataFrame: ...


def select_globally_balanced_controls(
    risk_sets: Sequence[OptimizationRiskSet],
    balance_tolerance: float | None,
    match_features: tuple[str, ...],
    controls_per_treated: int = 1,
    max_control_reuse: int | None = 1,
) -> dict[str, pd.DataFrame]:
    if not risk_sets:
        return {}
    if balance_tolerance is None and max_control_reuse is None:
        selected: dict[str, pd.DataFrame] = {}
        for risk_set in risk_sets:
            selected[risk_set.stack_id] = risk_set.ranked.head(
                controls_per_treated
            ).copy()
        return selected
    if balance_tolerance is not None and not 0 < balance_tolerance < 1:
        raise ValueError("balance_tolerance must lie strictly between 0 and 1.")
    if max_control_reuse is not None and max_control_reuse < 1:
        raise ValueError("max_control_reuse must be at least 1.")

    features = list(match_features)
    candidate_tables: list[pd.DataFrame] = []
    treated_rows: list[pd.Series] = []
    eligible_tables: list[pd.DataFrame] = []
    for risk_number, risk_set in enumerate(risk_sets):
        candidates = risk_set.ranked.copy()
        candidates["_risk_number"] = risk_number
        candidates["_stack_id"] = risk_set.stack_id
        candidate_tables.append(candidates)
        if balance_tolerance is not None:
            treated = risk_set.treated_feature.copy()
            treated["_risk_number"] = risk_number
            treated_rows.append(treated)
            eligible = risk_set.eligible_features.copy()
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
        eligible_mean = np.average(eligible_values, axis=0, weights=eligible_weights)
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
        lower_parts.append(np.full(len(features), -balance_tolerance * risk_count))
        upper_parts.append(np.full(len(features), balance_tolerance * risk_count))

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
        raise RuntimeError(
            "The balance optimizer did not select one control per event."
        )
    return {
        str(stack_id): group.drop(columns=["_risk_number", "_stack_id"])
        for stack_id, group in selected.groupby("_stack_id", sort=False)
    }
