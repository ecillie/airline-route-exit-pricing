#!/usr/bin/env python3
"""Run explicitly selected robustness checks for matched ULCC exits."""

from __future__ import annotations

import sys

from src.ulcc.robustness_cli import main


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (FileNotFoundError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2)
