from pathlib import Path
from sqlite3 import connect

import pytest
from alembic import command as alembic
from alembic.config import Config
from alembic.util import CommandError

from alembic_post_deploy import StepEvent, command


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Config:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "versions").mkdir()
    config = Config(attributes={"started": [], "finished": [], "failed": [], "applied": []})
    config.set_main_option("script_location", str(tmp_path))
    Path("env.py").write_text("""
from alembic import context
from sqlalchemy import create_engine
from alembic_post_deploy import configure_context
a = context.config.attributes

def complete(event):
    a['finished'].append(event)
    raise RuntimeError("metric sink offline")

def applied(**kwargs):
    a["applied"].append(kwargs["step"].up_revision_id)

with create_engine("sqlite:///sample.db").connect() as c:
    configure_context(
        connection=c, version_table="app_schema", table_name="steps",
        on_version_apply=applied, transaction_per_migration=True,
        on_step_complete=complete, on_step_start=a["started"].append,
        on_step_error=a["failed"].append,
    )
    with context.begin_transaction():
        context.run_migrations()
""")
    for step, parent in [("a1", None), ("b2", "a1"), ("c3", "b2")]:
        Path(f"versions/{step}.py").write_text(f"""
from alembic import context
revision = {step!r}
down_revision = {parent!r}
def upgrade(): pass
def downgrade(): pass
def post_deploy():
    if context.config.attributes.get("fail") == revision:
        raise ValueError("broken migration")
""")
    alembic.upgrade(config, "heads")
    return config


def test_observers_cannot_overwrite_outcome(app: Config) -> None:
    a = app.attributes
    a["fail"] = "b2"
    with pytest.raises(CommandError, match="broken migration"):
        command.post_deploy(app)
    assert a["started"] == [StepEvent("a1"), StepEvent("b2")]
    (done,) = a["finished"]
    (failed,) = a["failed"]
    assert done.revision == "a1" and done.elapsed_seconds >= 0 and done.error is None
    assert failed.revision == "b2" and isinstance(failed.error, ValueError)
    assert command.post_deploy_status(app) == ("b2", "c3")
    a.pop("fail")
    assert command.post_deploy(app) == ("b2", "c3")
    assert command.post_deploy(app) == ()
    alembic.downgrade(app, "b2")
    alembic.upgrade(app, "heads")
    assert command.post_deploy_status(app) == ("c3",)
    assert a["applied"] == ["a1", "b2", "c3", "c3", "c3"]


def test_selective_import_is_atomic_and_idempotent(app: Config) -> None:
    with connect("sample.db") as db:
        db.execute("create table legacy (rev text)")
        db.execute("insert into legacy values ('a1'), ('c3'), ('bad')")
    with pytest.raises(CommandError, match="bad"):
        command.post_deploy_import(app, "legacy", revision_column="rev", apply=True)
    with connect("sample.db") as db:
        db.execute("delete from legacy where rev = 'bad'")
    assert command.post_deploy_import(app, "legacy", revision_column="rev") == ("a1", "c3")
    assert command.post_deploy_status(app) == ("a1", "b2", "c3")
    for expected in [("a1", "c3"), ()]:
        assert (
            command.post_deploy_import(app, "legacy", revision_column="rev", apply=True) == expected
        )
    assert app.attributes["started"] == []
    assert command.post_deploy(app) == ("b2",)
    with connect("sample.db") as db:
        assert db.execute("select count(*) from legacy").fetchone() == (2,)
        assert db.execute("select count(*) from steps where origin='imported'").fetchone() == (2,)


def test_incompatible_history_cannot_be_deleted(app: Config) -> None:
    with connect("sample.db") as db:
        db.execute("drop table steps")
        db.execute("create table steps (revision_id text primary key)")
        db.execute("insert into steps values ('c3')")
    with pytest.raises(CommandError, match="Incompatible"):
        alembic.downgrade(app, "b2")
    with connect("sample.db") as db:
        assert db.execute("select * from steps").fetchone() == ("c3",)
