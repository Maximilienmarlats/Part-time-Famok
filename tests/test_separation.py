"""Garde-fou : le service Famoco ne doit jamais importer le code de l'API EPITECH fictive."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def imported_modules(package):
    for path in (ROOT / package).rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Import):
                yield from (alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                yield node.module


def test_famoco_does_not_import_epitech():
    assert not [m for m in imported_modules("famoco_api") if m.startswith("epitech_api")]


def test_epitech_does_not_import_famoco():
    assert not [m for m in imported_modules("epitech_api") if m.startswith("famoco_api")]


def test_common_has_no_business_code():
    assert not [m for m in imported_modules("common") if m.startswith(("famoco_api", "epitech_api"))]
