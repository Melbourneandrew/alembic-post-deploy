from collections.abc import Iterator

import pytest
from alembic.util import CommandError
from sqlalchemy import Connection, create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from alembic_post_deploy import ledger


@pytest.fixture
def db() -> Iterator[Connection]:
    with create_engine("sqlite://").connect() as connection:
        yield connection


def test_missing_ledger_is_not_empty(db: Connection) -> None:
    ledger.invalidate(db, None, ("old",))
    with pytest.raises(CommandError, match="Missing"):
        ledger.recorded(db, None)
    assert not inspect(db).has_table(ledger.TABLE_NAME)


def test_schema_and_origin(db: Connection) -> None:
    db.execute(text("ATTACH DATABASE ':memory:' AS tenant"))
    ledger.initialize(db, None)
    ledger.initialize(db, "tenant")
    ledger.record(db, "tenant", ("a",), origin=ledger.Origin.BASELINE)
    ledger.record(db, "tenant", ("b",), origin=ledger.Origin.EXECUTED)
    ledger.initialize(db, "tenant")
    assert not ledger.recorded(db, None)
    assert ledger.recorded(db, "tenant") == {"a", "b"}
    assert db.execute(
        text(
            "SELECT revision_id, origin FROM tenant.alembic_post_deploy "
            "WHERE completed_at IS NOT NULL ORDER BY revision_id"
        )
    ).all() == [("a", "baseline"), ("b", "executed")]
    with pytest.raises(IntegrityError):
        ledger.record(db, "tenant", ("a",), origin=ledger.Origin.EXECUTED)


def test_callers_transaction_controls_completion_and_downgrade(db: Connection) -> None:
    ledger.initialize(db, None)
    ledger.record(db, None, ("a", "b"), origin=ledger.Origin.EXECUTED)
    db.commit()
    ledger.invalidate(db, None, ("b", "c"))
    assert ledger.recorded(db, None) == {"a"}
    ledger.record(db, None, ("c",), origin=ledger.Origin.EXECUTED)
    db.rollback()
    assert ledger.recorded(db, None) == {"a", "b"}
