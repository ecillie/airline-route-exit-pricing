#!/usr/bin/env python3
"""Run explicitly selected robustness checks for matched ULCC exits."""

import sys

from airline_research.robustness.ulcc.cli import main

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (FileNotFoundError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
