"""Generate real migration directories and compare Alembic's walk to the declared edges."""

import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from alembic.script import ScriptDirectory
from hypothesis import given, settings
from hypothesis import strategies as st

from alembic_post_deploy.planner import history, plan

Edges = tuple[tuple[str, ...], tuple[str, ...]]
Graph = dict[str, Edges]


@st.composite
def dags(draw: st.DrawFn) -> Graph:
    graph: Graph = {}
    # Choose edges from the immediately preceding layer to prevent redundant
    # dependencies and cycles, while allowing forks, merges and disconnected roots.
    layer = ["r0"]
    graph["r0"] = (), ()
    for width in draw(st.lists(st.integers(1, 4), min_size=1, max_size=5)):
        next_layer: list[str] = []
        for _ in range(width):
            edges = draw(st.lists(st.sampled_from(layer), unique=True))
            split = draw(st.integers(1, len(edges))) if edges else 0
            revision = f"r{len(graph)}"
            graph[revision] = tuple(edges[:split]), tuple(edges[split:])
            next_layer.append(revision)
        layer = next_layer
    return graph


def write_graph(path: Path, graph: Graph) -> None:
    versions = path / "versions"
    versions.mkdir()
    for revision, (parents, dependencies) in graph.items():
        (versions / f"{revision}.py").write_text(
            f"revision = {revision!r}\n"
            f"down_revision = {parents or None!r}\n"
            f"depends_on = {dependencies or None!r}\n"
            "def post_deploy(): pass\n"
        )


def ancestry(graph: Graph, revision: str) -> set[str]:
    parents, dependencies = graph[revision]
    result = {revision}
    for prev in parents + dependencies:
        result.update(ancestry(graph, prev))
    return result


@settings(max_examples=70, deadline=None)
@given(dags(), st.data())
def test_generated_graphs(graph: Graph, data: st.DataObject) -> None:
    # Sample a subset of terminal revisions. Incomplete sibling branches should
    # never leak into the result, even if they share several ancestors.
    terminals = set(graph)
    for parents, deps in graph.values():
        terminals.difference_update(parents, deps)
    heads = tuple(data.draw(st.lists(st.sampled_from(sorted(terminals)), unique=True, min_size=1)))
    applied = {rev for head in heads for rev in ancestry(graph, head)}
    completed = data.draw(st.frozensets(st.sampled_from(sorted(applied))))
    through = data.draw(st.none() | st.sampled_from(sorted(applied)))
    eligible = applied if through is None else ancestry(graph, through)
    with TemporaryDirectory() as root:
        write_graph(Path(root), graph)
        scripts = ScriptDirectory(root)
        walk = [step.revision for step in history(scripts, heads)]
        assert set(walk) == applied
        assert len(walk) == len(applied)
        for revision in applied:
            parents, deps = graph[revision]
            for parent in parents + deps:
                assert walk.index(parent) < walk.index(revision)

        result = plan(scripts, heads, completed, through)
        seen = set(completed)
        for step in result:
            assert step.revision not in seen
            assert ancestry(graph, step.revision) - {step.revision} <= seen
            seen.add(step.revision)
        assert seen - completed == eligible - completed
        assert plan(scripts, heads, frozenset(seen), through) == ()


def test_across_hash_seeds(tmp_path: Path) -> None:
    graph: Graph = {
        "root": ((), ()),
        "left": (("root",), ()),
        "right": (("root",), ()),
        "a": ((), ()),
        "b": ((), ()),
        "c": ((), ()),
        "merge": (("left", "right"), ("a", "b", "c")),
    }
    write_graph(tmp_path, graph)
    probe = """
from alembic.script import ScriptDirectory
from alembic_post_deploy.planner import plan
import sys
print(*(s.revision for s in plan(ScriptDirectory(sys.argv[1]), ('merge',), frozenset())))
"""
    for seed in ("1", "11", "42"):
        result = subprocess.check_output(
            [sys.executable, "-c", probe, str(tmp_path)],
            env={**os.environ, "PYTHONHASHSEED": seed},
            text=True,
            timeout=20,
        ).split()
        # Alembic guarantees dependency order. Never promise sibling order.
        assert len(result) == len(graph)
        assert set(result) == set(graph)
        assert result[-1] == "merge"
        assert result.index("root") < min(result.index("left"), result.index("right"))
