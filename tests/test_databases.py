"""Live matrix. APD_TEST_URL must point to an exclusive, disposable database."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command as alembic
from alembic.config import Config
from alembic.util import CommandError
from sqlalchemy import Engine, MetaData, Table, create_engine, inspect, text

from alembic_post_deploy import command, ledger, locking

_TABLES = (
    "apd_effects",
    ledger.TABLE_NAME,
    "alembic_version",
    "apd_custom",
    "apd_versions",
)


@pytest.fixture
def database() -> Iterator[Engine]:
    url = os.environ.get("APD_TEST_URL")
    if not url:
        pytest.skip("Set APD_TEST_URL to exercise a disposable database")
    engine = create_engine(url)
    try:
        if any(inspect(engine).has_table(name) for name in _TABLES):
            pytest.fail("APD_TEST_URL must point to a disposable database without migration tables")
        try:
            yield engine
        finally:
            with engine.begin() as connection:
                for name in _TABLES:
                    Table(name, MetaData()).drop(connection, checkfirst=True)
    finally:
        engine.dispose()


def test_session_lock(database: Engine) -> None:
    with database.connect() as owner, database.connect() as contender:
        with locking.exclusive(owner, None):
            owner.commit()
            with (
                pytest.raises(CommandError, match="Another post-deploy"),
                locking.exclusive(owner, None),
            ):
                pytest.fail("A session-level lock must not allow a second runner to enter")
            with (
                pytest.raises(CommandError, match="Another post-deploy"),
                locking.exclusive(contender, None),
            ):
                pytest.fail("Lock was lost across commit")
        contender.rollback()
        with locking.exclusive(contender, None):
            contender.commit()


@pytest.mark.parametrize("invalidate", [True, False])
def test_lost_session_releases_lock(database: Engine, invalidate: bool) -> None:
    with database.connect() as owner, database.connect() as contender:
        # Hold a strong reference so garbage collection cannot mask a leaked lock.
        driver = owner.connection.dbapi_connection
        with pytest.raises(CommandError, match="Lost"), locking.exclusive(owner, None):
            if invalidate:
                owner.invalidate()
            else:
                owner.close()
        assert driver is not None
        with locking.exclusive(contender, None):
            contender.commit()


def test_publish_and_resume(
    database: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    command.init_post_deploy(Config("alembic.ini"), "migrations")
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", os.environ["APD_TEST_URL"].replace("%", "%%"))
    versions = Path("migrations/versions")
    (versions / "first.py").write_text("""
from alembic import op
import sqlalchemy as sa
revision = "first"
down_revision = None

def upgrade():
    op.create_table("apd_effects", sa.Column("step_id", sa.Integer, nullable=False))

def post_deploy():
    op.execute("INSERT INTO apd_effects (step_id) VALUES (1)")

def downgrade():
    op.drop_table("apd_effects")
""")
    (versions / "second.py").write_text("""
from alembic import op, context
revision = "second"
down_revision = "first"

def upgrade():
    pass

def post_deploy():
    op.execute("INSERT INTO apd_effects (step_id) VALUES (2)")
    if context.config.attributes.get("fail"):
        raise RuntimeError("injected failure")

def downgrade():
    op.execute("DELETE FROM apd_effects WHERE step_id = 2")
""")
    alembic.upgrade(config, "heads")
    assert command.post_deploy_status(config) == ("first", "second")
    with (
        database.connect() as owner,
        locking.exclusive(owner, None),
        pytest.raises(CommandError, match="Another post-deploy"),
    ):
        command.post_deploy(config)
    config.attributes["fail"] = True
    with pytest.raises(CommandError, match=r"second.*injected failure"):
        command.post_deploy(config)
    assert command.post_deploy_status(config) == ("second",)
    config.attributes["fail"] = False
    assert command.post_deploy(config) == ("second",)
    assert command.post_deploy(config) == ()
    effects = text("SELECT step_id FROM apd_effects ORDER BY step_id")
    with database.connect() as connection:
        assert connection.scalars(effects).all() == [1, 2]
    alembic.downgrade(config, "first")
    assert command.post_deploy_status(config) == ()
    alembic.upgrade(config, "heads")
    assert command.post_deploy(config) == ("second",)
    with database.connect() as connection:
        assert connection.scalars(effects).all() == [1, 2]
    alembic.downgrade(config, "base")


def test_independent_ledgers_and_autocommit(database: Engine, tmp_path: Path) -> None:
    """Two applications share one database and revision ID, but not history."""
    (tmp_path / "versions").mkdir()
    (tmp_path / "env.py").write_text("""
from alembic import context
from alembic_post_deploy import configure

config = context.config
engine = config.attributes["engine"]
with engine.connect() as connection:
    context.configure(connection=connection,
                      version_table=config.attributes["versions"],
                      **configure(table_name=config.attributes["ledger"]))
    with context.begin_transaction():
        context.run_migrations()
""")
    (tmp_path / "versions" / "shared.py").write_text("""
from alembic import context, op
revision = "one"
down_revision = None

def upgrade():
    pass

def post_deploy():
    with op.get_context().autocommit_block():
        op.execute("UPDATE apd_effects SET step_id = 2 WHERE step_id = 1")
    op.execute("INSERT INTO apd_effects (step_id) VALUES (3)")
    if context.config.attributes.get("fail"):
        raise RuntimeError("after commit")

def downgrade():
    pass
""")

    def app(versions: str, name: str) -> Config:
        config = Config(attributes={"engine": database, "versions": versions, "ledger": name})
        config.set_main_option("script_location", str(tmp_path))
        alembic.upgrade(config, "heads")
        return config

    with database.begin() as connection:
        connection.execute(text("CREATE TABLE apd_effects (step_id INTEGER NOT NULL)"))
        connection.execute(text("INSERT INTO apd_effects (step_id) VALUES (1)"))
    primary = app("alembic_version", ledger.TABLE_NAME)
    secondary = app("apd_versions", "apd_custom")
    assert command.post_deploy_baseline(primary, "one", apply=True) == ("one",)
    assert command.post_deploy_status(secondary) == ("one",)
    secondary.attributes["fail"] = True
    with pytest.raises(CommandError, match="after commit"):
        command.post_deploy(secondary)
    effects = text("SELECT step_id FROM apd_effects ORDER BY step_id")
    with database.connect() as connection:
        assert connection.scalars(effects).all() == [2]
    secondary.attributes["fail"] = False
    assert command.post_deploy(secondary) == ("one",)
    assert command.post_deploy(secondary) == ()
    with database.connect() as connection:
        assert connection.scalars(effects).all() == [2, 3]
    alembic.downgrade(secondary, "base")
    alembic.upgrade(secondary, "heads")
    assert command.post_deploy_status(primary) == ()
    assert command.post_deploy_status(secondary) == ("one",)
    # Import can acknowledge the first application's known completion,
    # but a preview must leave both ledgers untouched.
    assert command.post_deploy_import(secondary, ledger.TABLE_NAME) == ("one",)
    assert command.post_deploy_status(secondary) == ("one",)
    assert command.post_deploy_import(secondary, ledger.TABLE_NAME, apply=True) == ("one",)
    assert command.post_deploy(secondary) == ()
    assert command.post_deploy_status(primary) == ()
