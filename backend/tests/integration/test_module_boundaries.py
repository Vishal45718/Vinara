"""AST-based module import-boundary checks enforcing context/04-system-architecture.md."""

from __future__ import annotations

import ast
from pathlib import Path

MODULES_ROOT = Path(__file__).resolve().parents[2] / "app" / "modules"

ALLOWED_CROSS_MODULE_DEPS: dict[str, set[str]] = {
    "observability": set(),
    "search": set(),
    "users": {"auth"},
    "auth": {"users"},
    "artists": {"users", "auth"},
    "catalogue": {"artists", "users", "auth"},
    "uploads": {"catalogue", "artists", "observability", "users", "auth"},
    "streaming": {"catalogue", "uploads", "observability", "users", "auth"},
    "playlists": {"catalogue", "artists", "users", "auth"},
    "analytics": {"catalogue", "artists", "observability", "users", "auth"},
}

FORBIDDEN_CROSS_MODULE_LAYERS = {"repository", "library_repository", "router", "library_router"}


def _iter_module_imports(py_file: Path) -> list[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    imports: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module)
    return imports


def test_module_boundaries_and_forbidden_layer_imports() -> None:
    violations: list[str] = []
    for module_dir in sorted(
        p for p in MODULES_ROOT.iterdir() if p.is_dir() and not p.name.startswith("_")
    ):
        source_module = module_dir.name
        assert (
            source_module in ALLOWED_CROSS_MODULE_DEPS
        ), f"Unregistered module {source_module!r}; update ALLOWED_CROSS_MODULE_DEPS."
        allowed_targets = ALLOWED_CROSS_MODULE_DEPS[source_module]

        for py_file in sorted(module_dir.rglob("*.py")):
            rel_path = py_file.relative_to(MODULES_ROOT)
            for target in _iter_module_imports(py_file):
                if not target.startswith("app.modules."):
                    continue
                parts = target.split(".")
                if len(parts) < 3:
                    continue
                target_module = parts[2]
                if target_module == source_module:
                    continue
                if target_module not in allowed_targets:
                    violations.append(
                        f"{rel_path}: disallowed cross-module import {target!r} "
                        f"({source_module} -> {target_module})"
                    )
                if len(parts) >= 4 and parts[3] in FORBIDDEN_CROSS_MODULE_LAYERS:
                    violations.append(f"{rel_path}: forbidden cross-module layer import {target!r}")

    assert not violations, "Module boundary violations:\n" + "\n".join(violations)
