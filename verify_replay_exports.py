"""Check replay exports against the saved exact hash and size manifest."""

import argparse
import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True, kw_only=True, frozen=True)
class ReplayOptions:
    manifest: Path
    output_root: Path
    case: str | None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output_root", type=Path)
    parser.add_argument("--case")
    return parser


def expected_exports(options: ReplayOptions) -> list[dict[str, object]]:
    manifest = json.loads(options.manifest.read_text())
    cases = manifest.get("cases")
    if cases is None:
        records = manifest["exports"]
    else:
        if options.case is None:
            raise ValueError("--case is required for a manifest with cases")
        selected = cases[options.case]
        records = selected["exports"] if isinstance(selected, dict) else selected
    if not isinstance(records, list):
        raise ValueError("Manifest exports must be a list")
    return records


def verify_exports(
    options: ReplayOptions, records: list[dict[str, object]]
) -> list[str]:
    mismatches: list[str] = []
    for record in records:
        name = str(record["path"])
        path = options.output_root / name
        if not path.is_file():
            mismatches.append(name)
            continue
        with path.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
        if (
            digest != record["expected_sha256"]
            or path.stat().st_size != record["expected_bytes"]
        ):
            mismatches.append(name)
    return mismatches


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    namespace = parser.parse_args(argv)
    options = ReplayOptions(
        manifest=namespace.manifest,
        output_root=namespace.output_root,
        case=namespace.case,
    )
    records = expected_exports(options)
    mismatches = verify_exports(options, records)
    print(json.dumps({"checked": len(records), "mismatches": mismatches}, indent=2))
    return int(len(mismatches) > 0)


if __name__ == "__main__":
    raise SystemExit(main())
