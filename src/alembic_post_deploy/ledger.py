"""Completion records bound to the caller's connection and transaction."""

from enum import StrEnum
from typing import Final

from alembic.util import CommandError
from sqlalchemy import Column, Connection, DateTime, MetaData, String, Table, func, inspect, select

from .planner import POST_DEPLOY

TABLE_NAME: Final = POST_DEPLOY.table_name


class _Origin(StrEnum):
    BASELINE = "baseline"
    EXECUTED = "executed"


def _table(schema: str | None) -> Table:
    return Table(
        TABLE_NAME,
        MetaData(schema=schema),
        Column("revision_id", String(255), primary_key=True),
        Column("origin", String(16), nullable=False),
        Column("completed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    )


def initialize(connection: Connection, schema: str | None) -> None:
    """Create an empty ledger on adoption. Never infer historical completion."""
    _table(schema).create(connection, checkfirst=True)


def recorded(
    connection: Connection, schema: str | None, *, allow_missing: bool = False
) -> frozenset[str]:
    """Read completion history without silently recreating a missing table."""
    if not inspect(connection).has_table(TABLE_NAME, schema=schema):
        raise CommandError(
            f"Missing {TABLE_NAME} table. Check setup or restore completion history."
        )
    table = _table(schema)
    return frozenset(connection.scalars(select(table.c.revision_id)))


def record(connection: Connection, schema: str | None, revision: str, *, baseline: bool) -> None:
    """Insert one record. Duplicate completion is an error."""
    origin = _Origin.BASELINE if baseline else _Origin.EXECUTED
    connection.execute(_table(schema).insert().values(revision_id=revision, origin=origin.value))


def invalidate(connection: Connection, schema: str | None, revisions: tuple[str, ...]) -> None:
    """Forget only downgraded revisions, tolerating databases predating installation."""
    if revisions and inspect(connection).has_table(TABLE_NAME, schema=schema):
        table = _table(schema)
        connection.execute(table.delete().where(table.c.revision_id.in_(revisions)))
