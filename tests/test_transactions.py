"""Check transaction boundaries using an injected, reusable SQLAlchemy connection."""

from collections.abc import Iterator
from pathlib import Path
from textwrap import indent

import pytest
from alembic import command as alembic
from alembic.config import Config
from alembic.util import CommandError
from sqlalchemy import Connection, create_engine, event
from sqlalchemy.pool import PoolProxiedConnection

from alembic_post_deploy import command


@pytest.fixture
def session(tmp_path: Path) -> Iterator[tuple[Config, Connection]]:
    config = Config()
    config.set_main_option("script_location", str(tmp_path))
    (tmp_path / "versions").mkdir()
    (tmp_path / "env.py").write_text("""
from alembic import context
from alembic_post_deploy import configure

connection = context.config.attributes["conn"]
context.configure(connection=connection, version_table="custom_versions", **configure())
if context.config.attributes.get("late_begin"):
    connection.begin()
    connection.exec_driver_sql("INSERT INTO audit VALUES (42)")
with context.begin_transaction():
    context.run_migrations()
""")
    engine = create_engine(f"sqlite:///{tmp_path / 'db'}", pool_size=1, max_overflow=0)
    try:
        with engine.connect() as conn:
            config.attributes["conn"] = conn
            yield config, conn
    finally:
        engine.dispose()


def install(config: Config, body: str = "pass") -> None:
    versions = Path(config.get_main_option("script_location") or "") / "versions"
    (versions / "step.py").write_text(f"""
from alembic import op
revision = "custom"
down_revision = None
def upgrade():
    op.execute("CREATE TABLE audit (id INTEGER PRIMARY KEY)")
def post_deploy():
    op.execute("INSERT INTO audit VALUES (1)")
{indent(body, "    ")}
""")
    alembic.upgrade(config, "heads")


def test_external_transaction_untouched(session: tuple[Config, Connection]) -> None:
    config, conn = session
    install(config)
    with conn.begin() as owner:
        conn.exec_driver_sql("INSERT INTO audit VALUES (42)")
        with pytest.raises(CommandError, match="transaction"):
            command.post_deploy(config)
        assert owner.is_active
        assert conn.exec_driver_sql("SELECT id FROM audit").scalars().all() == [42]
        owner.rollback()
    assert command.post_deploy(config) == ("custom",)


def test_autocommit_exception_recovers(session: tuple[Config, Connection]) -> None:
    config, conn = session
    install(
        config,
        """
with op.get_context().autocommit_block():
    op.execute("INSERT INTO audit VALUES (2)")
    raise RuntimeError("interrupted")
""",
    )
    with pytest.raises(CommandError, match="interrupted"):
        command.post_deploy(config)
    assert not conn.in_transaction()
    assert command.post_deploy_status(config) == ("custom",)
    with conn.begin() as transaction:
        conn.exec_driver_sql("INSERT INTO audit VALUES (3)")
        transaction.rollback()
    assert conn.exec_driver_sql("SELECT id FROM audit ORDER BY id").scalars().all() == [1, 2]


def test_interrupted_commit(session: tuple[Config, Connection]) -> None:
    config, conn = session
    install(config)

    def fail(connection: Connection) -> None:
        raise RuntimeError("interrupted commit")

    event.listen(conn, "commit", fail)
    try:
        with pytest.raises(CommandError, match="interrupted commit"):
            command.post_deploy(config)
    finally:
        event.remove(conn, "commit", fail)
    assert not conn.in_transaction()
    assert command.post_deploy_status(config) == ("custom",)
    assert command.post_deploy(config) == ("custom",)


@pytest.mark.parametrize("end", ["commit()", "rollback()", "rollback(); op.execute('SELECT 1')"])
def test_manually_ending_transaction_must_not_claim_success(
    session: tuple[Config, Connection], end: str
) -> None:
    config, conn = session
    install(config, f"op.get_bind().{end}")
    # A later idle check is too late. The completion observer may already have fired.
    with pytest.raises(CommandError, match="ended or replaced the managed transaction"):
        command.post_deploy(config)
    conn.rollback()
    assert command.post_deploy_status(config) == ("custom",)


def test_transaction_started_after_configure(session: tuple[Config, Connection]) -> None:
    config, conn = session
    install(config)
    config.attributes["late_begin"] = True
    with pytest.raises(CommandError, match="transaction"):
        command.post_deploy(config)
    assert conn.in_transaction()
    assert conn.exec_driver_sql("SELECT id FROM audit").scalars().all() == [42]
    conn.rollback()


def test_missing_target_leaves_idle_connection(session: tuple[Config, Connection]) -> None:
    config, conn = session
    install(config)
    with pytest.raises(CommandError):
        command.post_deploy(config, through="absent")
    assert not conn.in_transaction()
    assert command.post_deploy(config) == ("custom",)


def test_invalidated_session_never_records_success(session: tuple[Config, Connection]) -> None:
    config, conn = session
    install(config, "op.get_bind().invalidate()")
    with pytest.raises(CommandError):
        command.post_deploy(config)
    conn.close()
    with conn.engine.connect() as fresh:
        config.attributes["conn"] = fresh
        assert command.post_deploy_status(config) == ("custom",)
        assert fresh.exec_driver_sql("SELECT id FROM audit").all() == []


def test_reuse_same_pooled_session(session: tuple[Config, Connection]) -> None:
    config, conn = session
    install(config, 'raise ValueError("failed")')
    original = conn.connection.driver_connection
    with pytest.raises(CommandError, match="failed"):
        command.post_deploy(config)
    conn.close()
    with conn.engine.connect() as next_conn:
        assert next_conn.connection.driver_connection is original
        config.attributes["conn"] = next_conn
        assert command.post_deploy_status(config) == ("custom",)
        assert next_conn.exec_driver_sql("SELECT id FROM audit").all() == []


@pytest.mark.parametrize("scope", ["connection", "engine"])
def test_reject_autocommit_before_execution(session: tuple[Config, Connection], scope: str) -> None:
    config, conn = session
    install(config)
    url = conn.engine.url
    conn.close()
    options = {"isolation_level": "AUTOCOMMIT"} if scope == "engine" else {}
    engine = create_engine(url, **options)
    try:
        with engine.connect() as candidate:
            if scope == "connection":
                candidate = candidate.execution_options(isolation_level="AUTOCOMMIT")
            config.attributes["conn"] = candidate
            with pytest.raises(CommandError, match=r"(?i)autocommit"):
                command.post_deploy(config)
            assert candidate.exec_driver_sql("SELECT id FROM audit").all() == []
    finally:
        engine.dispose()


def test_lost_commit_response_does_not_replay(
    session: tuple[Config, Connection], monkeypatch: pytest.MonkeyPatch
) -> None:
    config, conn = session
    install(config)
    driver = conn.connection.driver_connection
    original = conn.dialect.do_commit

    def commit_then_disconnect(dbapi_connection: PoolProxiedConnection) -> None:
        original(dbapi_connection)
        raise RuntimeError("lost commit response")

    with monkeypatch.context() as patch:
        patch.setattr(conn.dialect, "do_commit", commit_then_disconnect)
        with pytest.raises(CommandError, match="lost commit response"):
            command.post_deploy(config)
    conn.close()
    with conn.engine.connect() as next_conn:
        assert next_conn.connection.driver_connection is not driver
        config.attributes["conn"] = next_conn
        assert command.post_deploy(config) == ()
        assert next_conn.exec_driver_sql("SELECT id FROM audit").scalars().all() == [1]
