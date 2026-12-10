"""Model classes keep their docstrings, which the REST API's schema uses as descriptions."""

import ast
from pathlib import Path

import pytest

PROVIDERS = Path(__file__).parent.parent / "src" / "gevanni" / "core" / "providers"


def _stray_strings() -> list[str]:
    stray = []
    for path in sorted(PROVIDERS.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.ClassDef):
                continue
            stray.extend(
                f"{path.name}:{statement.lineno} {node.name}"
                for statement in node.body[1:]
                if isinstance(statement, ast.Expr)
                and isinstance(statement.value, ast.Constant)
                and isinstance(statement.value.value, str)
            )
    return stray


@pytest.mark.req("SP-GEVANNI-64")
def test_no_class_has_a_string_after_its_first_statement():
    """A string after another statement is not a docstring, so the schema loses its description."""
    assert _stray_strings() == []
