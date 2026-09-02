#!/usr/bin/env python3
"""Build risk-set matched controls for the quarterly ULCC-exit panel."""

from __future__ import annotations

import sys

from src.ulcc.match_cli import main


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (FileNotFoundError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2)
