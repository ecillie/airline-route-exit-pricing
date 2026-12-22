"""Resolve project paths for checkout and installed command execution."""

from pathlib import Path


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
