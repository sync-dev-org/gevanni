"""Check the import graph rather than lists of currently known forbidden imports."""

import ast
import sys
from pathlib import Path

import pytest
from component_boundaries import ALLOWED_DEPENDENCIES, IMPORT_EXCEPTIONS, resolved_imports


@pytest.mark.req("SP-GEVANNI-111")
def test_components_use_only_public_operations_in_the_allowed_direction():
    """Core/helper stay independent; server and its modules do not import private cross-
    module names."""
    root = Path(__file__).resolve().parents[1]
    package = root / "src/gevanni"
    violations = []
    for component, allowed in ALLOWED_DEPENDENCIES.items():
        for path in (package / component).rglob("*.py"):
            module = ".".join(path.relative_to(root / "src").with_suffix("").parts)
            if module.endswith(".__init__"):
                module = module.removesuffix(".__init__")
            for node in ast.walk(ast.parse(path.read_text())):
                imports = resolved_imports(
                    node, module, is_package=path.name == "__init__.py", source_root=root / "src"
                )
                for target, name in imports:
                    if not target.startswith("gevanni."):
                        continue
                    other = target.split(".")[1]
                    same_component = other == component
                    invalid_direction = not same_component and other not in allowed
                    private = any(
                        p.startswith("_") for p in target.split(".")[2:]
                    ) or name.startswith("_")
                    # Private implementation imports stay inside their own component.
                    cross_private = private and (not same_component or component == "server")
                    exception = (path.relative_to(root).as_posix(), target, name)
                    if (invalid_direction or cross_private) and exception not in IMPORT_EXCEPTIONS:
                        violations.append(f"{exception}: forbidden dependency or private operation")
    assert not IMPORT_EXCEPTIONS, "The adopted component boundary has no exceptions"
    assert violations == [], "\n".join(violations)


@pytest.mark.req("SP-GEVANNI-111")
@pytest.mark.parametrize(
    "source,statement,rejected",
    [
        ("helper", "from gevanni import server", True),
        ("helper", "from .. import server", True),
        ("helper", "from gevanni import server as api", True),
        ("helper", "from .. import server as api", True),
        ("helper", "import gevanni.server as api", True),
        ("core", "from gevanni import helper", True),
        ("server", "from gevanni.core import _secret as value", True),
        ("server", "from ..core import _private as implementation", True),
        ("server", "import gevanni.core._private as implementation", True),
        ("helper", "from gevanni import cli as commands", True),
        ("helper", "from gevanni.core import Job as _local", False),
        ("helper", "from .. import core as provider", False),
        ("server", "import gevanni.helper as helpers", False),
        ("server", "from ..core import Job", False),
    ],
    ids=[
        "root-forbidden",
        "relative-root-forbidden",
        "root-alias-forbidden",
        "relative-root-alias-forbidden",
        "direct-alias-forbidden",
        "core-root-forbidden",
        "private-name-alias",
        "relative-private-module",
        "direct-private-module",
        "root-cli-alias",
        "public-name-private-local-alias",
        "relative-root-public-alias",
        "direct-public-alias",
        "relative-public-name",
    ],
)
def test_real_packages_resolve_import_spellings_to_the_same_boundary(
    tmp_path, monkeypatch, source, statement, rejected
):
    """Root, relative and aliased imports enforce the same public dependency boundaries."""
    package = tmp_path / "src/gevanni"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "cli.py").write_text("")
    for component in ALLOWED_DEPENDENCIES:
        folder = package / component
        folder.mkdir()
        (folder / "__init__.py").write_text("class Job: pass\n_secret = 1\n")
    (package / "core/_private.py").write_text("value = 1\n")
    (package / source / "consumer.py").write_text(statement + "\n")
    monkeypatch.setattr(sys.modules[__name__], "__file__", str(tmp_path / "tests/check.py"))
    if rejected:
        with pytest.raises(AssertionError, match="forbidden dependency or private operation"):
            test_components_use_only_public_operations_in_the_allowed_direction()
    else:
        test_components_use_only_public_operations_in_the_allowed_direction()
