"""Exercise recovery in a different process, including a real abrupt exit."""

import os
import subprocess
import sys
from pathlib import Path
from sqlite3 import connect

import pytest
from alembic import command as alembic
from alembic.config import Config
from alembic.util import CommandError
from sqlalchemy import create_engine

from alembic_post_deploy import command
from alembic_post_deploy.locking import exclusive


def test_crash_and_resume(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    command.init_post_deploy(Config("alembic.ini"), "migrations")
    ini = Path("alembic.ini")
    ini.write_text(ini.read_text().replace("driver://user:pass@localhost/dbname", "sqlite:///db"))
    config = Config(str(ini))
    versions = Path("migrations/versions")
    (versions / "first.py").write_text("""
from alembic import op
revision = "rev1"
down_revision = None
def upgrade():
    op.execute("CREATE TABLE audit (id INTEGER PRIMARY KEY)")
def post_deploy():
    op.execute("INSERT INTO audit VALUES (1)")
""")
    (versions / "second.py").write_text("""
from alembic import op
import os
revision = "rev2"
down_revision = "rev1"
def upgrade():
    pass
def post_deploy():
    with op.get_context().autocommit_block():
        op.execute("INSERT OR IGNORE INTO audit VALUES (2)")
    if os.environ.get("APD_CRASH_TEST"):
        os._exit(42)
    op.execute("INSERT INTO audit VALUES (3)")
""")
    alembic.upgrade(config, "heads")
    engine = create_engine("sqlite:///db")
    try:
        with (
            engine.connect() as owner,
            exclusive(owner, None),
            pytest.raises(CommandError, match="Another post-deploy"),
        ):
            command.post_deploy(config)
    finally:
        engine.dispose()
    result = subprocess.run(
        [sys.executable, "-c", "from alembic_post_deploy.cli import main; main()", "post_deploy"],
        env={**os.environ, "APD_CRASH_TEST": "1"},
        timeout=30,
        check=False,
    )
    assert result.returncode == 42
    with connect("db") as db:
        assert db.execute("SELECT id FROM audit ORDER BY id").fetchall() == [(1,), (2,)]
    assert command.post_deploy_status(config) == ("rev2",)
    assert command.post_deploy(config) == ("rev2",)
    assert command.post_deploy(config) == ()
    with connect("db") as db:
        assert db.execute("SELECT id FROM audit ORDER BY id").fetchall() == [(1,), (2,), (3,)]


@pytest.mark.parametrize("body", ["async def post_deploy(): pass", "def post_deploy(): yield 1"])
def test_never_record_unevaluated_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str
) -> None:
    monkeypatch.chdir(tmp_path)
    command.init_post_deploy(Config("alembic.ini"), "migrations")
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", "sqlite:///db")
    Path("migrations/versions/lazy.py").write_text(
        "revision = 'lazy'\ndown_revision = None\ndef upgrade(): pass\n" + body
    )
    alembic.upgrade(config, "heads")
    with pytest.raises(CommandError, match="synchronous"):
        command.post_deploy(config)
    assert command.post_deploy_status(config) == ("lazy",)
