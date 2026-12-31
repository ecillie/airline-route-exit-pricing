"""Resolve project paths for checkout and installed command execution."""

import re
from pathlib import Path

# The Databricks volume shared with flight-delay-prediction; see docs/shared-raw-data.md.
VOLUME_ROOT = "/Volumes/workspace/raw/bts"
# This project's own volumes, for the tables it derives from the raw data.
CLEANED_ROOT = "/Volumes/workspace/airline_route_exit/cleaned"
DATASETS_ROOT = "/Volumes/workspace/airline_route_exit/datasets"


def checkout_project_root(package_root: Path) -> Path | None:
    source_parent = package_root.parent
    if source_parent.name == "src" and source_parent.parent.joinpath("pyproject.toml").is_file():
        return source_parent.parent
    return None


def resolve_project_root(package_root: Path, working_directory: Path) -> Path:
    if (checkout_root := checkout_project_root(package_root)) is not None:
        return checkout_root
    return working_directory


def default_project_root() -> Path:
    return resolve_project_root(Path(__file__).resolve().parent.parent, Path.cwd())


def raw_dir() -> Path:
    return default_project_root() / "data" / "raw"


def cleaned_dir() -> Path:
    return default_project_root() / "data" / "cleaned"


def models_dir() -> Path:
    return default_project_root() / "data" / "models"


def outputs_dir() -> Path:
    return default_project_root() / "outputs"


def is_checkout_package() -> bool:
    return checkout_project_root(Path(__file__).resolve().parent.parent) is not None


def resolve_legacy_default_path(
    path: str | Path, legacy_default: Path, *relative_parts: str
) -> Path:
    selected = Path(path)
    if selected != legacy_default:
        return selected
    return default_project_root().joinpath(*relative_parts)


def volume_dir(source: str, period: str) -> str:
    """The volume folder of one period of ``source``; On-Time uses ``on_time_volume_dir``."""
    return f"{VOLUME_ROOT}/{source}/period={period}"


def on_time_volume_dir(period: str) -> str:
    """The volume folder of one On-Time month, given as ``YYYY-MM``."""
    if (match := re.fullmatch(r"([0-9]{4})-(0[1-9]|1[0-2])", period)) is None:
        raise ValueError(f"Not a YYYY-MM period: {period!r}")
    year, month = match.groups()
    return f"{VOLUME_ROOT}/on_time/year={year}/month={month}"


def cleaned_table_dir(source: str, period: str | None = None) -> str:
    """The volume folder of a cleaned table of ``source``, or of one of its periods."""
    if period is None:
        _check_names(source)
        return f"{CLEANED_ROOT}/{source}"
    _check_names(source, period)
    return f"{CLEANED_ROOT}/{source}/period={period}"


def dataset_table_dir(dataset: str, table: str) -> str:
    """The volume folder of one table of ``dataset``."""
    _check_names(dataset, table)
    return f"{DATASETS_ROOT}/{dataset}/{table}"


def _check_names(*names: str) -> None:
    for name in names:
        if re.fullmatch(r"[A-Za-z0-9_-]+", name) is None:
            raise ValueError(f"Not a folder name of letters, digits, _ or -: {name!r}")
