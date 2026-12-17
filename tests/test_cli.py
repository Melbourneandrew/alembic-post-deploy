"""Exercise the commands against generated Alembic projects."""

import sys
from pathlib import Path
from sqlite3 import connect

import pytest
from alembic import command as alembic
from alembic.config import Config
from alembic.util import CommandError

from alembic_post_deploy import command, configure
from alembic_post_deploy.cli import main
from alembic_post_deploy.ledger import TABLE_NAME


def invoke(*args: str) -> None:
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(sys, "argv", ["alembic-pd", *args])
        main()


def init_project(template: str = "generic") -> Config:
    invoke("init_post_deploy", "-t", template, "migrations")
    url = "sqlite+aiosqlite" if template.endswith("async") else "sqlite"
    ini = Path("alembic.ini")
    ini.write_text(ini.read_text().replace("driver://user:pass@localhost/dbname", f"{url}:///db"))
    config = Config(str(ini))
    invoke("revision", "--rev-id", "abc", "-m", "test")
    script = Path("migrations/versions/abc_test.py")
    assert "# def post_deploy()" in script.read_text()
    return config


def project(template: str = "generic") -> Config:
    config = init_project(template)
    script = Path("migrations/versions/abc_test.py")
    with script.open("a") as file:
        file.write("""
def post_deploy() -> None:
    op.execute("create table if not exists effects (value integer)")
    op.execute("insert into effects values (1)")
""")
    alembic.upgrade(config, "heads")
    return config


def test_readme_revision(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text()
    examples = (block.split("```")[0] for block in readme.split("```python\n")[1:])
    example = next(block for block in examples if "def upgrade(" in block)
    monkeypatch.chdir(tmp_path)
    config = init_project()
    script = Path("migrations/versions/abc_test.py")
    script.write_text(script.read_text().split("def upgrade(")[0] + example)

    # Rollback must work on either side of the deployment boundary.
    alembic.upgrade(config, "heads")
    alembic.downgrade(config, "base")
    alembic.upgrade(config, "heads")
    assert command.post_deploy(config) == ("abc",)
    assert command.post_deploy(config) == ()
    alembic.downgrade(config, "base")
    alembic.upgrade(config, "heads")
    assert command.post_deploy_status(config) == ("abc",)


@pytest.mark.parametrize("template", ["generic", "async"])
def test_lifecycle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, template: str) -> None:
    monkeypatch.chdir(tmp_path)
    config = project(template)
    assert command.post_deploy_status(config) == ("abc",)
    invoke("-x", "through=abc", "post_deploy")
    assert command.post_deploy(config) == ()
    alembic.downgrade(config, "base")
    alembic.upgrade(config, "heads")
    assert command.post_deploy(config) == ("abc",)
    with connect("db") as db:
        assert db.execute("select count(*) from effects").fetchone() == (2,)
        assert db.execute("select version_num from alembic_version").fetchone() == ("abc",)
    assert not configure()["transaction_per_migration"]


def test_baseline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    config = project()
    with pytest.raises(CommandError):
        invoke("--raiseerr", "post_deploy_baseline")
    invoke("-x", "through=abc", "post_deploy_baseline")
    invoke("post_deploy_status")
    assert command.post_deploy_status(config) == ("abc",)
    invoke("-x", "through=abc", "-x", "apply=true", "post_deploy_baseline")
    assert command.post_deploy(config) == ()
    alembic.stamp(config, "base")
    with pytest.raises(CommandError, match="no longer applied"):
        command.post_deploy_status(config)
    alembic.stamp(config, "abc")
    assert command.post_deploy_status(config) == ()


def test_autogenerate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    config = project()
    env = Path("migrations/env.py")
    env.write_text(
        env.read_text().replace(
            "target_metadata = None",
            "from sqlalchemy import MetaData\ntarget_metadata = MetaData()",
        )
    )
    alembic.check(config)
    include = configure(include_name=lambda name, _kind, _parents: name != "ignored")[
        "include_name"
    ]
    assert not include(TABLE_NAME, "table", {})
    assert not include("ignored", "table", {})
    assert include("normal", "table", {})


def test_existing_hooks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    config = project()
    env = Path("migrations/env.py")
    env.write_text(
        env.read_text().replace(
            "**configure()", "**configure(on_version_apply=config.attributes['callbacks'])"
        )
    )
    calls: list[str] = []

    def notify(**kwargs: object) -> None:
        assert set(kwargs) == {"ctx", "step", "heads", "run_args"}
        calls.append("called")

    config.attributes["callbacks"] = [notify, notify]
    alembic.downgrade(config, "base")
    assert calls == ["called", "called"]
    env.write_text(
        env.read_text().replace(
            ", **configure(on_version_apply=config.attributes['callbacks'])", ""
        )
    )
    with pytest.raises(CommandError, match="configure"):
        command.post_deploy(config)


def test_adoption(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    config = project()
    with connect("db") as db:
        db.execute(f"drop table {TABLE_NAME}")
    invoke("revision", "--rev-id", "def", "-m", "second")
    alembic.upgrade(config, "heads")
    invoke("revision", "--head", "base", "--rev-id", "ghi", "-m", "other")
    alembic.upgrade(config, "heads")
    with pytest.raises(CommandError, match="Missing"):
        command.post_deploy(config)
    invoke("init_ledger")
    assert command.post_deploy(config) == ("abc",)
    invoke("init_ledger")
    assert command.post_deploy(config) == ()
