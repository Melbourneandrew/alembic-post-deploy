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

_TABLES = ("apd_effects", ledger.TABLE_NAME, "alembic_version")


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
                locking.exclusive(contender, None),
            ):
                pytest.fail("Lock was lost across commit")
        contender.rollback()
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
