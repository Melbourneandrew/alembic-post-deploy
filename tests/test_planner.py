from pathlib import Path

import pytest
from alembic.script import ScriptDirectory
from alembic.util import CommandError
from hypothesis import given
from hypothesis import strategies as st

from alembic_post_deploy.planner import plan


@pytest.fixture(scope="module")
def scripts(tmp_path_factory: pytest.TempPathFactory) -> ScriptDirectory:
    root = tmp_path_factory.mktemp("graph")
    versions = root / "versions"
    versions.mkdir()
    graph: dict[str, tuple[str | tuple[str, ...] | None, str | None]] = {
        "root": (None, None),
        "left": ("root", None),
        "right": ("root", None),
        "dependency": (None, None),
        "merged": (("left", "right"), "dependency"),
        "ordinary": ("merged", None),
        "future": ("ordinary", None),
        "broken": ("future", None),
    }
    for revision, (parents, dependency) in graph.items():
        step = "def post_deploy(): pass"
        if revision == "ordinary":
            step = ""
        elif revision == "broken":
            step = "post_deploy = 42"
        (versions / f"{revision}.py").write_text(
            f"revision = {revision!r}\ndown_revision = {parents!r}\n"
            f"depends_on = {dependency!r}\n{step}\n"
        )
    return ScriptDirectory(str(root))


def test_multiple_heads_and_bounds(scripts: ScriptDirectory) -> None:
    assert not plan(scripts, (), frozenset())
    heads = ("right", "left")
    steps = plan(scripts, heads, frozenset())
    assert steps == plan(scripts, heads[::-1], frozenset())
    assert steps[0].revision == "root"
    assert {s.revision for s in steps} == {"root", *heads}
    bounded = plan(scripts, ("ordinary",), frozenset({"right"}), "left")
    assert [s.revision for s in bounded] == ["root", "left"]


@given(st.frozensets(st.sampled_from(["root", "left", "right", "dependency", "merged"])))
def test_each_pending_step_once_after_dependencies(
    scripts: ScriptDirectory, completed: frozenset[str]
) -> None:
    heads = ("ordinary",)
    pending = plan(scripts, heads, completed)
    seen = set(completed)
    for step in pending:
        assert step.revision not in seen
        if step.revision == "merged":
            assert {"left", "right", "dependency"} <= seen
        elif step.revision in ("left", "right"):
            assert "root" in seen
        seen.add(step.revision)
    assert seen == {"root", "left", "right", "merged", "dependency"}
    assert not plan(scripts, heads, frozenset(seen))


def test_inconsistent_history(scripts: ScriptDirectory) -> None:
    for head in ("unknown", "merg", "broken"):
        with pytest.raises(CommandError):
            plan(scripts, (head,), frozenset())
    with pytest.raises(CommandError, match="no longer applied"):
        plan(scripts, ("ordinary",), frozenset({"future"}))
    with pytest.raises(CommandError, match="not applied"):
        plan(scripts, ("ordinary",), frozenset(), "future")


def test_missing_parent(tmp_path: Path) -> None:
    versions = tmp_path / "versions"
    versions.mkdir()
    (versions / "orphan.py").write_text("revision = 'orphan'\ndown_revision = 'absent'\n")
    with pytest.warns(UserWarning), pytest.raises(CommandError):
        plan(ScriptDirectory(str(tmp_path)), ("orphan",), frozenset())


@pytest.mark.parametrize("through", ["", "root@", "base", "absent"])
def test_invalid_bound(scripts: ScriptDirectory, through: str) -> None:
    with pytest.raises(CommandError):
        plan(scripts, ("ordinary",), frozenset(), through)


def test_applied_bound_includes_only_its_ancestry(scripts: ScriptDirectory) -> None:
    selected = plan(scripts, ("ordinary",), frozenset(), "right")
    assert [s.revision for s in selected] == ["root", "right"]
    dependency = plan(scripts, ("ordinary",), frozenset(), "dependency")
    assert [s.revision for s in dependency] == ["dependency"]
