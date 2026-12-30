"""The simulation core must never import UI code (D-003)."""

import support

import ast
import unittest
from pathlib import Path

import aiquarium

SRC = Path(aiquarium.__file__).resolve().parent
CORE_PACKAGES = ("world", "agents", "llm", "sim")


def imported_names(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            names.append(module)
            names.extend(f"{module}.{alias.name}" if module else alias.name for alias in node.names)
    return names


def touches_ui(name: str) -> bool:
    return name == "ui" or name.startswith("ui.") or name == "aiquarium.ui" or name.startswith("aiquarium.ui.")


class CoreIndependenceTests(unittest.TestCase):
    def test_core_packages_never_import_ui(self):
        files = [p for pkg in CORE_PACKAGES for p in sorted((SRC / pkg).rglob("*.py"))]
        self.assertGreater(len(files), 10)  # sanity: we really scanned the core
        offenders = [(str(p.relative_to(SRC)), n) for p in files for n in imported_names(p) if touches_ui(n)]
        self.assertEqual(offenders, [])

    def test_villager_facing_code_never_imports_the_chronicler(self):
        # D-029: the chronicler is an observer; nothing it writes may reach prompts or memory.
        files = [p for pkg in CORE_PACKAGES for p in sorted((SRC / pkg).rglob("*.py"))]
        offenders = [(str(p.relative_to(SRC)), n) for p in files for n in imported_names(p) if "chronicler" in n]
        self.assertEqual(offenders, [])

    def test_ui_module_lives_outside_the_core(self):
        self.assertTrue((SRC / "ui" / "terminal.py").is_file())
        for pkg in CORE_PACKAGES:
            self.assertFalse((SRC / pkg / "terminal.py").exists())
            self.assertFalse((SRC / pkg / "ui").exists())

    def test_detector_would_catch_a_violation(self):
        # guard against a silently broken test: the detector flags the import forms a violation could take
        for name in ("ui", "ui.terminal", "aiquarium.ui", "aiquarium.ui.terminal"):
            self.assertTrue(touches_ui(name), msg=name)
        for name in ("aiquarium.world.model", "aiquarium.sim.events", "json", "aiquarium.llm.terminal"):
            self.assertFalse(touches_ui(name), msg=name)


if __name__ == "__main__":
    unittest.main()
