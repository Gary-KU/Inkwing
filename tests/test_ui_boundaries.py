"""Enforce runtime dependency direction without opening a window or reading preferences."""

import ast
import unittest
from graphlib import TopologicalSorter
from importlib.util import resolve_name
from pathlib import Path

from crow_overlay_app.ui.overlay.controller import OverlayController


class Imports(ast.NodeVisitor):
    """Include imports inside callbacks, excluding static typing references."""

    def __init__(self, package: str) -> None:
        self.package = package
        self.targets: set[str] = set()

    def visit_If(self, node: ast.If) -> None:
        if ast.unparse(node.test) in {"TYPE_CHECKING", "typing.TYPE_CHECKING"}:
            for item in node.orelse:
                self.visit(item)
        else:
            self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        target = resolve_name("." * node.level + (node.module or ""), self.package)
        self.targets.add(target)
        self.targets.update(f"{target}.{alias.name}" for alias in node.names)

    def visit_Import(self, node: ast.Import) -> None:
        self.targets.update(alias.name for alias in node.names)


class BoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        root = Path(__file__).resolve().parents[1]
        files = {
            ".".join(path.relative_to(root).with_suffix("").parts).removesuffix(".__init__"): path
            for path in (root / "crow_overlay_app").rglob("*.py")
        }
        cls.graph = {}
        for name, path in files.items():
            package = name if path.stem == "__init__" else name.rpartition(".")[0]
            visitor = Imports(package)
            visitor.visit(ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path)))
            cls.graph[name] = visitor.targets.intersection(files)

    def test_no_runtime_import_cycle(self) -> None:
        self.assertEqual(set(TopologicalSorter(self.graph).static_order()), set(self.graph))

    def test_shared_controls_do_not_import_feature_packages(self) -> None:
        for source, targets in self.graph.items():
            if source.startswith("crow_overlay_app.ui.core."):
                for target in targets:
                    if target.startswith("crow_overlay_app.ui."):
                        self.assertTrue(target.startswith("crow_overlay_app.ui.core"), (source, target))

    def test_overlay_views_are_peers(self) -> None:
        views = {f"crow_overlay_app.ui.overlay.{name}" for name in (
            "selection", "surface", "toolbar", "card"
        )}
        self.assertTrue(views.issubset(self.graph[OverlayController.__module__]))
        for source in views:
            self.assertFalse(self.graph[source] & (views | {OverlayController.__module__}), source)
