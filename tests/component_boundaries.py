"""The sole configuration for imports between gevanni components."""

import ast
from importlib.util import resolve_name


def resolved_imports(node, module, *, is_package, source_root):
    """Resolve module/member imports without treating local aliases as public names."""
    if isinstance(node, ast.Import):
        return [(alias.name, "") for alias in node.names]
    if not isinstance(node, ast.ImportFrom):
        return []
    base = node.module or ""
    if node.level:
        parent = module if is_package else module.rpartition(".")[0]
        base = resolve_name("." * node.level + base, parent)
    imports = []
    for alias in node.names:
        target = base + "." + alias.name
        path = source_root.joinpath(*target.split("."))
        if path.is_dir() or path.with_suffix(".py").is_file():
            imports.append((target, ""))
        else:
            imports.append((base, alias.name))
    return imports


ALLOWED_DEPENDENCIES = {
    "core": set(),
    "helper": {"core"},
    "server": {"core", "helper"},
}
# Each exception, if adopted, identifies the importing file, target and member.
IMPORT_EXCEPTIONS: tuple[tuple[str, str, str], ...] = ()
