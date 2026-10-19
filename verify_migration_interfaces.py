"""Compare migrated package interfaces with the Phase 0 contracts."""

import argparse
import ast
import importlib
import inspect
import json
import re
from pathlib import Path


def migrated_path(root: Path, original: str) -> Path:
    path = Path(original)
    if path.parts[0] == "src":
        return root.joinpath("src", "airline_research", *path.parts[1:])
    return root.joinpath(path)


def module_name(root: Path, path: Path) -> str:
    return ".".join(path.relative_to(root.joinpath("src")).with_suffix("").parts)


def check_function(root: Path, entry: dict[str, object]) -> None:
    path = migrated_path(root, str(entry["path"]))
    tree = ast.parse(path.read_text())
    function = next(
        node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == entry["name"]
    )
    assert ast.unparse(function.args) == entry["arguments"], entry
    annotation = ast.unparse(function.returns) if function.returns else None
    assert annotation == entry["return_annotation"], entry


def check_constructor(root: Path, entry: dict[str, object]) -> None:
    path = migrated_path(root, str(entry["path"]))
    package = module_name(root, path)
    cls = getattr(importlib.import_module(package), str(entry["name"]))
    assert str(inspect.signature(cls)) == entry["signature"], entry
    match_args = getattr(cls, "__match_args__", None)
    assert (list(match_args) if match_args is not None else None) == entry[
        "match_args"
    ], entry
    parameters = dict(
        re.findall(r"(\w+)=(True|False)", str(entry["dataclass_parameters"]))
    )
    assert all(
        getattr(cls.__dataclass_params__, name) is (value == "True")
        for name, value in parameters.items()
    ), entry
    assert list(cls.__dataclass_fields__) == entry["fields"], entry


def exported_names(path: Path) -> list[str]:
    tree = ast.parse(path.read_text())
    names: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            names.extend(alias.asname or alias.name for alias in node.names)
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "__all__"
            for target in node.targets
        ):
            names.extend(ast.literal_eval(node.value))
    return sorted(set(names))


def current_parser_actions(name: str) -> list[dict[str, object]]:
    parser: argparse.ArgumentParser = importlib.import_module(name).build_parser()
    return [
        {
            "options": action.option_strings,
            "dest": action.dest,
            "default": action.default,
            "required": action.required,
            "nargs": action.nargs,
            "choices": action.choices,
            "action_class": type(action).__name__,
            "type": getattr(action.type, "__name__", str(action.type)),
            "help": action.help,
        }
        for action in parser._actions
    ]


def main() -> int:
    root = Path(__file__).resolve().parent
    baseline = root.joinpath("tests", "contracts")
    functions = json.loads(baseline.joinpath("public_functions.json").read_text())
    constructors = json.loads(
        baseline.joinpath("dataclass_constructors.json").read_text()
    )
    exports = json.loads(baseline.joinpath("reexports.json").read_text())
    parsers = json.loads(baseline.joinpath("parsers.json").read_text())
    for entry in functions:
        check_function(root, entry)
    for entry in constructors:
        check_constructor(root, entry)
    for original, names in exports.items():
        assert exported_names(migrated_path(root, original)) == names, original
    for name, contract in parsers.items():
        actions = json.loads(json.dumps(current_parser_actions(name), default=str))
        assert actions == contract["actions"], name
    print(
        f"Exact interfaces: {len(functions)} signatures, "
        f"{len(constructors)} constructors, {len(exports)} exports, "
        f"{len(parsers)} parser contracts"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
