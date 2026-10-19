"""Compatibility imports for the historical src package."""

import importlib
import importlib.abc
import importlib.util
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from importlib.machinery import ModuleSpec
from types import CodeType, ModuleType


@dataclass(slots=True, kw_only=True, frozen=True)
class LegacyModuleLoader(importlib.abc.Loader):
    canonical_name: str
    canonical_spec: ModuleSpec

    def create_module(self, spec: ModuleSpec) -> ModuleType:
        return importlib.import_module(self.canonical_name)

    def exec_module(self, module: ModuleType) -> None:
        module.__spec__ = self.canonical_spec
        module.__loader__ = self.canonical_spec.loader

    def get_code(self, fullname: str) -> CodeType | None:
        canonical_loader = self.canonical_spec.loader
        if isinstance(canonical_loader, importlib.abc.InspectLoader):
            return canonical_loader.get_code(self.canonical_name)
        return None


class LegacyModuleFinder(importlib.abc.MetaPathFinder):
    def find_spec(
        self,
        fullname: str,
        path: Sequence[str] | None = None,
        target: ModuleType | None = None,
    ) -> ModuleSpec | None:
        if not fullname.startswith("src."):
            return None
        canonical_name = fullname.replace("src.", "airline_research.", 1)
        canonical_spec = importlib.util.find_spec(canonical_name)
        if canonical_spec is None:
            return None
        return importlib.util.spec_from_loader(
            fullname,
            LegacyModuleLoader(
                canonical_name=canonical_name,
                canonical_spec=canonical_spec,
            ),
            is_package=canonical_spec.submodule_search_locations is not None,
            origin=canonical_spec.origin,
        )


def install_legacy_imports() -> None:
    if any(isinstance(finder, LegacyModuleFinder) for finder in sys.meta_path):
        return
    sys.meta_path.insert(0, LegacyModuleFinder())
