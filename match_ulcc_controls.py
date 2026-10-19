#!/usr/bin/env python3
"""Build risk-set matched controls for the quarterly ULCC-exit panel."""

import sys

from airline_research.ulcc.match_cli import main

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (FileNotFoundError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
