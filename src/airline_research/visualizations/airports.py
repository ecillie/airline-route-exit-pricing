"""Write the airport-location workbook and diagnostics from raw data already on disk."""

import json
import logging
from pathlib import Path

from ..airports import dimension, observations, source_service
from ..airports.domain import AirportLocationOptions
from ..airports.policy import AirportChunkPolicy
from ..airports.use_cases import AirportDependencies, run_airport_location_analysis
from ..ingestion.airports.download import PERIOD as MASTER_PERIOD
from ..ingestion.common.manifest import read_manifest

logger = logging.getLogger(__name__)


def _require_master(folder: Path) -> None:
    record = read_manifest(folder).get(MASTER_PERIOD)
    if record is None or not (folder / record.file).is_file():
        raise FileNotFoundError(
            f"The BTS airport master table is not in {folder}; "
            "run `uv run airline-research ingest --only airports`"
        )


def _report_discovery(file_count: int) -> None:
    logger.info("Found %d input period files.", file_count)


def write_airport_reports(options: AirportLocationOptions) -> tuple[Path, Path]:
    """Write the locations workbook and diagnostics; return their paths. Downloads nothing.

    A master table that is not on disk raises ``FileNotFoundError``. With ``options.strict``,
    a location that is not matched raises ``RuntimeError`` after both files are written.
    """
    if violation := AirportChunkPolicy(options=options).find_violation():
        raise violation
    _require_master(options.master_folder)
    dependencies = AirportDependencies(
        discover=source_service.discover_airport_sources,
        collect=observations.collect_observed_airports,
        load_master=source_service.load_master_coordinate,
        retrieved_at=source_service.master_retrieved_at,
        build_dimension=dimension.build_airport_dimension,
        report_discovery=_report_discovery,
    )
    airports, file_count, rows_scanned = run_airport_location_analysis(options, dependencies)

    options.output.parent.mkdir(parents=True, exist_ok=True)
    options.diagnostics.parent.mkdir(parents=True, exist_ok=True)
    airports.to_excel(options.output, index=False, engine="openpyxl")
    status_counts = {
        str(key): int(value) for key, value in airports["location_status"].value_counts().items()
    }
    diagnostics = {
        "airport_rows": int(len(airports)),
        "input_files": file_count,
        "input_rows_scanned": int(rows_scanned),
        "location_status": status_counts,
        "master_coordinate_folder": str(options.master_folder.resolve()),
        "output": str(options.output.resolve()),
        "note": (
            "source_record_count counts endpoint rows in source files; it is an "
            "audit statistic, not a passenger or flight measure."
        ),
    }
    options.diagnostics.write_text(
        json.dumps(diagnostics, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    logger.info("%s", json.dumps(diagnostics, indent=2, sort_keys=True))
    if options.strict and status_counts.get("matched", 0) != len(airports):
        raise RuntimeError("At least one airport lacks a validated location.")
    return options.output, options.diagnostics
