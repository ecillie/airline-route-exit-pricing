"""Compare replay CSV, JSON, or workbook artifacts with named path exemptions."""

import argparse
import csv
import json
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum, auto
from pathlib import Path


class ArtifactKind(StrEnum):
    csv = auto()
    json = auto()
    workbook = auto()


@dataclass(slots=True, kw_only=True, frozen=True)
class ArtifactOptions:
    kind: ArtifactKind
    reference: Path
    actual: Path
    source_prefix: str | None
    reference_prefix: str | None
    csv_column: str | None
    json_list_field: str | None
    ignored_fields: tuple[str, ...]
    ignored_members: tuple[str, ...]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=tuple(ArtifactKind))
    parser.add_argument("reference", type=Path)
    parser.add_argument("actual", type=Path)
    parser.add_argument("--source-prefix")
    parser.add_argument("--reference-prefix")
    parser.add_argument("--csv-column")
    parser.add_argument("--json-list-field")
    parser.add_argument("--ignore-field", action="append", default=[])
    parser.add_argument("--ignore-member", action="append", default=[])
    return parser


def rebased(value: str, options: ArtifactOptions) -> str:
    if options.source_prefix is None or options.reference_prefix is None:
        return value
    return value.replace(options.source_prefix, options.reference_prefix)


def compare_csv(options: ArtifactOptions) -> list[str]:
    with options.reference.open(newline="") as source:
        reference_rows = list(csv.reader(source))
    with options.actual.open(newline="") as source:
        actual_rows = list(csv.reader(source))
    if options.csv_column is not None:
        column = actual_rows[0].index(options.csv_column)
        for row in actual_rows[1:]:
            row[column] = rebased(row[column], options)
    return [] if actual_rows == reference_rows else ["CSV rows differ"]


def compare_json(options: ArtifactOptions) -> list[str]:
    reference = json.loads(options.reference.read_text())
    actual = json.loads(options.actual.read_text())
    for field in options.ignored_fields:
        reference.pop(field)
        actual.pop(field)
    if options.json_list_field is not None:
        field = options.json_list_field
        actual[field] = [rebased(value, options) for value in actual[field]]
    return [] if actual == reference else ["JSON values differ"]


def compare_workbook(options: ArtifactOptions) -> list[str]:
    with zipfile.ZipFile(options.reference) as reference_zip:
        with zipfile.ZipFile(options.actual) as actual_zip:
            reference_names = set(reference_zip.namelist())
            actual_names = set(actual_zip.namelist())
            mismatches = sorted(reference_names ^ actual_names)
            mismatches.extend(
                name
                for name in sorted(reference_names & actual_names)
                if name not in options.ignored_members
                and reference_zip.read(name) != actual_zip.read(name)
            )
    return mismatches


def verify_artifact(options: ArtifactOptions) -> list[str]:
    if options.kind is ArtifactKind.csv:
        return compare_csv(options)
    if options.kind is ArtifactKind.json:
        return compare_json(options)
    return compare_workbook(options)


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    namespace = parser.parse_args(argv)
    options = ArtifactOptions(
        kind=ArtifactKind(namespace.kind),
        reference=namespace.reference,
        actual=namespace.actual,
        source_prefix=namespace.source_prefix,
        reference_prefix=namespace.reference_prefix,
        csv_column=namespace.csv_column,
        json_list_field=namespace.json_list_field,
        ignored_fields=tuple(namespace.ignore_field),
        ignored_members=tuple(namespace.ignore_member),
    )
    if (options.source_prefix is None) != (options.reference_prefix is None):
        parser.error("--source-prefix and --reference-prefix must be paired")
    mismatches = verify_artifact(options)
    print(json.dumps({"mismatches": mismatches}, indent=2))
    return int(len(mismatches) > 0)


if __name__ == "__main__":
    raise SystemExit(main())
