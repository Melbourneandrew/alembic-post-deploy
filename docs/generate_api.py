"""Render the public API into searchable Fumadocs content before a docs build."""

import inspect
from collections.abc import Callable
from pathlib import Path
from string import Template

from annotationlib import Format

import alembic_post_deploy as package
from alembic_post_deploy import command

ROOT = Path(__file__).parent


def entry(obj: Callable[..., object], prefix: str = "") -> str:
    doc = inspect.getdoc(obj)
    if not doc:
        raise ValueError(f"Missing docstring for {obj.__name__}")
    name = prefix + obj.__name__
    signature = inspect.signature(obj, annotation_format=Format.STRING)
    if inspect.isclass(obj):
        # The constructor signature inherits __init__'s return type.
        signature = signature.replace(return_annotation=inspect.Signature.empty)
    params = signature.format(max_width=64 - len(name), quote_annotation_strings=False)
    return f"### {obj.__name__}\n\n```python\n{name}{params}\n```\n\n{doc}"


def main() -> None:
    exports = {name: entry(getattr(package, name)) for name in package.__all__}
    commands = [
        entry(fn, "command.")
        for name, fn in inspect.getmembers(command, inspect.isfunction)
        if fn.__module__ == command.__name__ and not name.startswith("_")
    ]
    template = Template((ROOT / "api.template.mdx").read_text())
    if missing := (exports.keys() | {"commands"}) - set(template.get_identifiers()):
        raise ValueError(f"Missing public API entries in the template: {sorted(missing)}")
    content = template.substitute(exports, commands="\n\n".join(commands))
    (ROOT / "content/docs/api.mdx").write_text(content)


if __name__ == "__main__":
    main()
