"""Normalize quarterly matching inputs without changing row order."""

import pandas as pd


def as_quarters(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    if not isinstance(result["quarter"].dtype, pd.PeriodDtype):
        result["quarter"] = pd.PeriodIndex(result["quarter"], freq="Q")
    return result
