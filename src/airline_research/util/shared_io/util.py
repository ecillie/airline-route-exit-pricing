"""Column normalization shared by file readers."""

import re


def normalize_bts_column_name(column: object) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", str(column).strip().upper()).strip("_")
