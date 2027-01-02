"""The core must not know the use cases, and the use cases must not use each other's code."""

import ast
from pathlib import Path

import pytest

SOURCE = Path(__file__).parent.parent / "src"
FORBIDDEN = {"imageqa": {"eoqa", "gpuqa"}, "eoqa": {"gpuqa"}, "gpuqa": {"eoqa"}}


@pytest.mark.parametrize("package", FORBIDDEN)
def test_package_stays_within_its_boundary(package):
    files = list((SOURCE / package).rglob("*.py"))
    assert files
    for path in files:
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                names = [node.module]
            used = {name.split(".")[0] for name in names}
            assert not used & FORBIDDEN[package], f"{path.name} imports {used}"
